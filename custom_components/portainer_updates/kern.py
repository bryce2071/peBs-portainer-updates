"""Abgleich: Portainer (was läuft) und GitHub (was es Neues gibt) – regelmäßig, als DataUpdateCoordinator.

- Portainer alle ``portainer_minuten`` (Standard 15): Umgebungen, Stacks, Container → Apps (siehe logik.apps_bilden).
- GitHub je App höchstens alle ``github_stunden`` (Standard 6), mit ETag. Beim Abfragelimit pausiert die Abfrage
  bis zum Zeitpunkt, den GitHub nennt; bis dahin gelten die zuletzt geholten Versionen.
- „Jetzt prüfen“ (Dienst ``portainer_updates.pruefen``) fragt Portainer und GitHub sofort.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import logik
from .api import GitHubApi, PortainerAnmeldungFehler, PortainerApi, PortainerFehler
from .const import (
    CONF_SCHLUESSEL,
    CONF_SSL_PRUEFEN,
    CONF_URL,
    NAME,
    OPT_APPS,
    OPT_GITHUB_STD,
    OPT_PORTAINER_MIN,
    STANDARD_GITHUB_STD,
    STANDARD_PORTAINER_MIN,
)

_LOGGER = logging.getLogger(__name__)
_NIE = datetime.min.replace(tzinfo=UTC)  # „noch nie erfolgreich geholt“ → beim nächsten Durchlauf fragen


class PortainerUpdatesKern(DataUpdateCoordinator[dict[str, Any]]):
    """Daten: {"apps": {app_id: app}, "geprueft": ISO-Zeit, "vollstaendig": alle Umgebungen haben geantwortet}."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        minuten = int(entry.options.get(OPT_PORTAINER_MIN, STANDARD_PORTAINER_MIN))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=NAME,
            update_interval=timedelta(minutes=max(1, minuten)),
        )
        self.portainer = PortainerApi(
            async_get_clientsession(hass, verify_ssl=bool(entry.data.get(CONF_SSL_PRUEFEN, True))),
            entry.data[CONF_URL],
            entry.data[CONF_SCHLUESSEL],
        )
        self.github = GitHubApi(async_get_clientsession(hass))
        self._github_abstand = timedelta(hours=max(1, int(entry.options.get(OPT_GITHUB_STD, STANDARD_GITHUB_STD))))
        self._releases: dict[str, dict[str, Any]] = {}  # je Repo: release, etag, geholt, fehler
        self._github_pause_bis: datetime | None = None
        self._erzwingen = False

    @property
    def app_optionen(self) -> dict[str, dict[str, Any]]:
        return dict(self.config_entry.options.get(OPT_APPS) or {})

    async def async_pruefen(self) -> None:
        """Sofort bei Portainer und GitHub nachsehen (GitHub auch vor Ablauf des Abstands)."""
        self._erzwingen = True
        await self.async_refresh()

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            umgebungen = await self.portainer.umgebungen()
        except PortainerAnmeldungFehler as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PortainerFehler as err:
            raise UpdateFailed(f"Portainer nicht erreichbar: {err}") from err

        try:
            stack_ids = logik.stack_ids_bilden(await self.portainer.stacks())
        except PortainerFehler:
            stack_ids = {}

        container: list[dict[str, Any]] = []
        vollstaendig = True
        for umgebung in umgebungen:
            try:
                liste = await self.portainer.container(umgebung.get("Id"))
            except PortainerAnmeldungFehler as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except PortainerFehler as err:
                _LOGGER.warning("Umgebung %s in Portainer nicht abrufbar: %s", umgebung.get("Name"), err)
                vollstaendig = False
                continue
            info = {"id": umgebung.get("Id"), "name": umgebung.get("Name")}
            container.extend({"umgebung": info, "daten": c} for c in liste)
        if not container and not vollstaendig:
            raise UpdateFailed("Portainer hat keine Container geliefert")

        apps = logik.apps_bilden(container, self.app_optionen)
        logik.portainer_version_einsetzen(apps, await self.portainer.version())
        repos = {a["repo"] for a in apps.values() if a.get("repo") and not a.get("ausgeblendet")}
        try:
            await self._github_holen(repos)
        finally:
            self._erzwingen = False

        for app in apps.values():
            eintrag = self._releases.get(app["repo"]) if app.get("repo") else None
            logik.release_einbauen(
                app,
                eintrag.get("release") if eintrag else None,
                github_fehler=eintrag.get("fehler") if eintrag else None,
            )
            app["portainer_url"] = logik.portainer_link(self.portainer.url, app, stack_ids)
        return {"apps": apps, "geprueft": dt_util.utcnow().isoformat(), "vollstaendig": vollstaendig}

    async def _github_holen(self, repos: set[str]) -> None:
        jetzt = dt_util.utcnow()
        if self._github_pause_bis and jetzt < self._github_pause_bis:
            return
        self._github_pause_bis = None
        for repo in sorted(repos):
            alt = self._releases.get(repo)
            if alt and not self._erzwingen and jetzt - alt["geholt"] < self._github_abstand:
                continue
            antwort = await self.github.neueste(repo, alt.get("etag") if alt else None)
            if antwort.status == 304 and alt:
                alt.update(geholt=jetzt, fehler=None)
            elif antwort.status == 200:
                release = logik.release_auswerten(antwort.daten)
                if release is None:
                    release = await self._tags_holen(repo)
                self._releases[repo] = {
                    "release": release,
                    "etag": antwort.etag,
                    "geholt": jetzt,
                    "fehler": None if release else "keine Version mit Versionsnummer gefunden",
                }
            elif antwort.status == 404:
                release = await self._tags_holen(repo)
                self._releases[repo] = {
                    "release": release,
                    "etag": None,
                    "geholt": jetzt,
                    "fehler": None if release else "weder Releases noch Versions-Tags gefunden",
                }
            elif antwort.limit_erreicht:
                bis = dt_util.utc_from_timestamp(antwort.reset) if antwort.reset else jetzt + timedelta(hours=1)
                self._github_pause_bis = bis
                text = f"Abfragelimit erreicht, nächster Versuch um {dt_util.as_local(bis):%H:%M} Uhr"
                _LOGGER.info("GitHub: %s", text)
                for r in repos:
                    eintrag = self._releases.setdefault(r, {"release": None, "etag": None, "geholt": _NIE})
                    if eintrag.get("release") is None:
                        eintrag["fehler"] = text
                return
            else:
                # vorübergehender Fehler: alte Version behalten, beim nächsten Durchlauf erneut fragen
                text = antwort.fehler or f"HTTP {antwort.status}"
                _LOGGER.debug("GitHub %s: %s", repo, text)
                if alt:
                    alt["fehler"] = None if alt.get("release") else text
                else:
                    self._releases[repo] = {"release": None, "etag": None, "geholt": _NIE, "fehler": text}

    async def _tags_holen(self, repo: str) -> dict[str, Any] | None:
        antwort = await self.github.tags(repo)
        if antwort.status != 200:
            return None
        return logik.tags_auswerten(antwort.daten, repo)

    def release_notizen(self, app_id: str) -> str | None:
        app = ((self.data or {}).get("apps") or {}).get(app_id) or {}
        return app.get("notizen") or None
