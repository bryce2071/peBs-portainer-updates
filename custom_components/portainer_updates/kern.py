"""Abgleich: Portainer (was läuft) und GitHub (was es Neues gibt) – regelmäßig, als DataUpdateCoordinator.

- Portainer alle ``portainer_minuten`` (Standard 15): Umgebungen, Stacks, Container → Apps (siehe logik.apps_bilden).
- GitHub je App höchstens alle ``github_stunden`` (Standard 6), mit ETag. Beim Abfragelimit pausiert die Abfrage
  bis zum Zeitpunkt, den GitHub nennt; bis dahin gelten die zuletzt geholten Versionen.
- „Jetzt prüfen“ (Dienst ``portainer_updates.pruefen``) fragt Portainer und GitHub sofort.
- Gibt es ein Update: Release-Notes aller Zwischenversionen (für Notizen und Abhängigkeitsprüfung), dazu je Begleiter
  die neueste Hauptversion auf Docker Hub (alle 24 Stunden).
- Installieren (Dienst ``portainer_updates.installieren`` bzw. Update-Dialog): siehe installation.py; immer nur ein
  Update gleichzeitig, der Fortschritt steht in ``laeufe`` und damit in den Attributen der Update-Entität.
  Während Portainer sich selbst aktualisiert, ruht der Abgleich (sonst wären alle Apps kurz „nicht verfügbar“).
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import logik
from .installation import Installation, PortainerInstallation
from .api import DockerHubApi, DsmApi, GitHubApi, PortainerAnmeldungFehler, PortainerApi, PortainerFehler
from .const import (
    CONF_DSM_BENUTZER,
    CONF_DSM_GERAET,
    CONF_DSM_PASSWORT,
    CONF_DSM_SSL,
    CONF_DSM_URL,
    CONF_SCHLUESSEL,
    CONF_SSL_PRUEFEN,
    CONF_URL,
    DOMAIN,
    HUB_ABSTAND_H,
    LAUF_ANZEIGEN_H,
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
        self.hub = DockerHubApi(async_get_clientsession(hass))
        self._github_abstand = timedelta(hours=max(1, int(entry.options.get(OPT_GITHUB_STD, STANDARD_GITHUB_STD))))
        self._releases: dict[str, dict[str, Any]] = {}  # je Repo: release, etag, geholt, fehler
        self._github_pause_bis: datetime | None = None
        self._erzwingen = False
        self._release_listen: dict[str, dict[str, Any]] = {}  # je Repo: daten, etag, geholt
        self._installiert_notizen: dict[str, dict[str, Any]] = {}  # je „Repo@Version“: release, geholt
        self._hub: dict[str, dict[str, Any]] = {}  # je Image-Repository: wert, geholt
        self.laeufe: dict[str, dict[str, Any]] = {}  # je App: Fortschritt bzw. Ergebnis des letzten Updates
        self._installation: asyncio.Task[Any] | None = None
        self._aktiv: Installation | PortainerInstallation | None = None  # für die Antwort auf eine Rückfrage
        self.schlafen = asyncio.sleep  # Pausen zwischen den Prüfungen während eines Updates (in Tests austauschbar)
        self.start_optionen = deepcopy(dict(entry.options))
        self.zustand: Any = None  # „Läuft alles?“ (zustand.ZustandKern), wird beim Einrichten gesetzt

    # ---------- peBs-Verbund (ab 1.16.0) ----------

    def verbund_melden(self, meldung: dict[str, Any]) -> None:
        """peBs-Verbund (ab 1.16.0): Meldung an die Zentrale im peBs Assistenten (verbund_status) – ohne sie nichts."""
        if not self.hass.services.has_service("pebs_assistent", "verbund_status"):
            return

        async def melden() -> None:
            try:
                async with asyncio.timeout(30):
                    await self.hass.services.async_call("pebs_assistent", "verbund_status",
                                                        {"herkunft": DOMAIN, **meldung}, blocking=True)
            except Exception as err:  # noqa: BLE001 – ohne Zentrale bleibt alles hier, wie es ist
                _LOGGER.debug("Portainer-Updates: Meldung an den peBs-Verbund fehlgeschlagen: %s", err)

        self.hass.async_create_task(melden())

    # ---------- DSM ----------

    @property
    def dsm_bereit(self) -> bool:
        daten = self.config_entry.data
        return bool(daten.get(CONF_DSM_URL) and daten.get(CONF_DSM_BENUTZER) and daten.get(CONF_DSM_PASSWORT))

    def _dsm(self) -> DsmApi | None:
        if not self.dsm_bereit:
            return None
        daten = self.config_entry.data
        return DsmApi(
            async_get_clientsession(self.hass, verify_ssl=bool(daten.get(CONF_DSM_SSL, False))),
            daten[CONF_DSM_URL],
            daten[CONF_DSM_BENUTZER],
            daten[CONF_DSM_PASSWORT],
            daten.get(CONF_DSM_GERAET),
        )

    @property
    def app_optionen(self) -> dict[str, dict[str, Any]]:
        return dict(self.config_entry.options.get(OPT_APPS) or {})

    async def async_pruefen(self) -> None:
        """Sofort bei Portainer und GitHub nachsehen (GitHub auch vor Ablauf des Abstands) – und ob alles läuft."""
        self._erzwingen = True
        await self.async_refresh()
        if self.zustand is not None:
            await self.zustand.async_refresh()

    async def _async_update_data(self) -> dict[str, Any]:
        if self._portainer_aktualisiert_sich and self.data is not None:
            return self.data
        try:
            umgebungen = await self.portainer.umgebungen()
        except PortainerAnmeldungFehler as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PortainerFehler as err:
            raise UpdateFailed(f"Portainer nicht erreichbar: {err}") from err

        vollstaendig = True
        try:
            stack_ids = logik.stack_ids_bilden(await self.portainer.stacks())
        except PortainerFehler:
            stack_ids = {}
            vollstaendig = False

        container: list[dict[str, Any]] = []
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
            for c in liste:
                if str(c.get("Image") or "").startswith("sha256:") and c.get("Id"):
                    c["Image"] = await self.portainer.image_name(umgebung.get("Id"), c["Id"]) or c["Image"]
            container.extend({"umgebung": info, "daten": c} for c in liste)
        if not container and not vollstaendig:
            raise UpdateFailed("Portainer hat keine Container geliefert")

        apps = logik.apps_bilden(container, self.app_optionen)
        logik.gestoppte_behalten(apps, (self.data or {}).get("apps") or {}, stack_ids, self._laufende_apps())
        logik.portainer_version_einsetzen(apps, await self.portainer.version())
        repos = {a["repo"] for a in apps.values() if a.get("repo") and not a.get("ausgeblendet")}
        erzwingen = self._erzwingen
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
            stack = (app.get("umgebung_id"), str(app.get("stack")))
            app["stack_id"] = stack_ids.get(stack) if app.get("stack") else None

        aktiv = [a for a in apps.values() if not a.get("ausgeblendet")]
        await self._zwischen_holen([a for a in aktiv if a.get("update")], erzwingen)
        await self._hub_holen(aktiv)
        hauptversionen = {k: v.get("wert") for k, v in self._hub.items()}
        hub_tags = {k: v.get("tags") for k, v in self._hub.items()}
        for app in apps.values():
            zwischen: list[dict[str, Any]] = []
            app["zwischen_unvollstaendig"] = False
            if app.get("update") and app.get("repo") in self._release_listen:
                daten = self._release_listen[app["repo"]].get("daten")
                zwischen = logik.zwischen_releases(daten, app.get("installiert"), app.get("neueste"))
                app["zwischen_unvollstaendig"] = logik.release_liste_unvollstaendig(daten, app.get("installiert"))
            if zwischen:
                app["notizen"] = logik.notizen_zusammenfassen(zwischen)
            app["zwischenversionen"] = [r["version"] for r in zwischen]
            release = self._releases.get(app.get("repo") or "", {}).get("release")
            pruefen = zwischen or ([release] if app.get("update") and release else [])
            app["abhaengigkeiten"] = logik.abhaengigkeiten_pruefen(pruefen) if app.get("update") else []
            app["hauptversionssprung"] = bool(
                app.get("update") and logik.ist_hauptversionssprung(app.get("installiert"), app.get("neueste"))
            )
            logik.begleiter_bewerten(app.get("weitere") or [], hauptversionen, app.get("image"))
            # Was die Release-Notes von Datenbank, Redis & Co. verlangen – gegen die laufenden Begleiter geprüft
            app["begleiter_pruefung"] = (
                logik.begleiter_pruefen(pruefen, app.get("weitere") or []) if app.get("update") else []
            )
            logik.begleiter_planen(app["begleiter_pruefung"], hub_tags)
            logik.install_planen(app, self.dsm_bereit)
        self._laeufe_aufraeumen()
        return {"apps": apps, "geprueft": dt_util.utcnow().isoformat(), "vollstaendig": vollstaendig}

    async def _zwischen_holen(self, apps: list[dict[str, Any]], erzwingen: bool = False) -> None:
        """Release-Listen der Apps mit Update (für Notizen und Abhängigkeiten aller Zwischenversionen)."""
        jetzt = dt_util.utcnow()
        if self._github_pause_bis and jetzt < self._github_pause_bis:
            return
        for repo in sorted({a["repo"] for a in apps if a.get("repo")}):
            alt = self._release_listen.get(repo)
            if alt and not erzwingen and jetzt - alt["geholt"] < self._github_abstand:
                # noch frisch – außer die neueste Version fehlt darin (gerade erschienen): dann gleich nachholen,
                # sonst fehlten ihre Notizen und Anforderungen bis zur nächsten Abfrage
                daten = alt.get("daten")
                neueste = {a.get("neueste") for a in apps if a.get("repo") == repo}
                vorhanden = {r["version"] for r in map(logik.release_auswerten, daten or []) if r}
                if not isinstance(daten, list) or neueste <= vorhanden:
                    continue
            antwort = await self.github.releases(repo, alt.get("etag") if alt else None)
            if antwort.status == 304 and alt:
                alt["geholt"] = jetzt
            elif antwort.status == 200:
                self._release_listen[repo] = {"daten": antwort.daten, "etag": antwort.etag, "geholt": jetzt}
            elif antwort.limit_erreicht:
                return
            else:
                # keine Releases (404) oder vorübergehender Fehler: alten Stand behalten, erst nach dem Abstand wieder
                alt = alt or {}
                self._release_listen[repo] = {"daten": alt.get("daten"), "etag": alt.get("etag"), "geholt": jetzt}

    async def _hub_holen(self, apps: list[dict[str, Any]]) -> None:
        """Neueste Hauptversion der Begleiter-Images mit Hauptversions-Tag (postgres:16, redis:8 …) auf Docker Hub."""
        jetzt = dt_util.utcnow()
        abstand = timedelta(hours=HUB_ABSTAND_H)
        repos: set[str] = set()
        for app in apps:
            for c in app.get("weitere") or []:
                bild = logik.image_zerlegen(c.get("image"))
                if bild.get("registry") == "docker.io" and logik.hauptversion_aus_tag(bild.get("tag")) is not None:
                    repos.add(str(bild["repository"]))
        for repo in sorted(repos):
            alt = self._hub.get(repo)
            if alt and jetzt - alt["geholt"] < abstand:
                continue
            tags = await self.hub.tags(repo)
            wert = logik.hoechste_hauptversion(tags)
            self._hub[repo] = {
                "wert": wert if wert is not None else (alt or {}).get("wert"),
                "tags": tags if tags is not None else (alt or {}).get("tags"),
                "geholt": jetzt,
            }

    def _laeufe_aufraeumen(self) -> None:
        grenze = dt_util.utcnow() - timedelta(hours=LAUF_ANZEIGEN_H)
        for app_id, lauf in list(self.laeufe.items()):
            ende = dt_util.parse_datetime(lauf["ende"]) if lauf.get("ende") else None
            if ende is not None and ende < grenze:
                del self.laeufe[app_id]

    # ---------- Installieren ----------

    @property
    def installation_laeuft(self) -> bool:
        return bool(self._laufende_apps())

    @property
    def _portainer_aktualisiert_sich(self) -> bool:
        return any(
            lauf.get("status") == "laeuft" and lauf.get("aktion") == "portainer" for lauf in self.laeufe.values()
        )

    def _laufende_apps(self) -> set[str]:
        return {app_id for app_id, lauf in self.laeufe.items() if lauf.get("status") in ("laeuft", "wartet")}

    def lauf(self, app_id: str) -> dict[str, Any] | None:
        """Kopie – das Original ändert sich während des Updates, der Zustand in HA muss den alten Stand behalten."""
        lauf = self.laeufe.get(app_id)
        return deepcopy(lauf) if lauf is not None else None

    async def async_installieren(
        self,
        app_id: str,
        version: str | None = None,
        snapshot: bool = True,
        bestaetigt: bool = False,
        warten: bool = True,
        begleiter_uebergehen: bool = False,
    ) -> None:
        """Update (oder feste Version) für eine App starten – mit den Sicherungen aus der Karte."""
        if self.installation_laeuft:
            raise HomeAssistantError("Es läuft schon ein Update – bitte warten, bis es fertig ist.")
        if self.zustand is not None and self.zustand.start_aktiv:
            # Starten oder Neustart-Regel umstellen: nicht gleichzeitig am selben Stack arbeiten
            raise HomeAssistantError(self.zustand.beschaeftigt())
        app = ((self.data or {}).get("apps") or {}).get(app_id)
        if not app:
            raise HomeAssistantError("Diese App gibt es in Portainer nicht (mehr).")
        if not app.get("installierbar"):
            raise HomeAssistantError(app.get("install_grund") or "Für diese App gibt es nichts zu installieren.")
        if version and logik.version_normal(version) != app.get("install_ziel"):
            raise HomeAssistantError(
                f"Version {version} passt nicht zur Anzeige ({app.get('install_ziel')}) – bitte die Karte neu laden."
            )
        if app.get("hauptversionssprung") and not bestaetigt:
            raise HomeAssistantError("Das ist eine neue Hauptversion – bitte in der Karte prüfen und bestätigen.")
        if app.get("install_sperre") and not begleiter_uebergehen:
            raise HomeAssistantError(
                f"{app['install_sperre']} Wer sicher ist, dass es nicht nötig ist, kann die Sperre in der Karte "
                "bewusst übergehen."
            )
        if any(b.get("ergebnis") == "unklar" for b in app.get("begleiter_pruefung") or []) and not bestaetigt:
            raise HomeAssistantError(
                "Die Release-Notes nennen Anforderungen an Datenbank & Co., die sich nicht sicher prüfen ließen – "
                "bitte in der Karte prüfen und bestätigen."
            )
        braucht_snapshot = snapshot and app.get("install_aktion") in ("update", "portainer")
        snapshot_aus = (
            None if snapshot or self.dsm_bereit else "nicht eingerichtet (Optionen der Integration → Snapshot vor Updates)"
        )
        if braucht_snapshot and not self.dsm_bereit:
            raise HomeAssistantError(
                "Für den Snapshot fehlt der Zugang zur DSM (Optionen der Integration) – oder ohne Snapshot starten."
            )
        installation: Installation | PortainerInstallation
        if app.get("install_aktion") == "portainer":
            installation = PortainerInstallation(
                app=dict(app, snapshot_aus=snapshot_aus),
                portainer=self.portainer,
                hub=self.hub,
                dsm=self._dsm() if braucht_snapshot else None,
                snapshot=braucht_snapshot,
                melden=self.async_update_listeners,
                jetzt=dt_util.utcnow,
                schlafen=self.schlafen,
            )
        else:
            installation = Installation(
                app=dict(app, snapshot_aus=snapshot_aus),
                portainer=self.portainer,
                dsm=self._dsm() if braucht_snapshot else None,
                snapshot=braucht_snapshot,
                melden=self.async_update_listeners,
                jetzt=dt_util.utcnow,
                schlafen=self.schlafen,
            )
        self.laeufe[app_id] = installation.lauf
        self._aktiv = installation
        self.async_update_listeners()
        self._installation = self.hass.async_create_background_task(
            self._installation_ausfuehren(installation), f"portainer_updates installieren {app_id}"
        )
        if warten:
            await self._installation

    def antworten(self, app_id: str, fortsetzen: bool) -> None:
        """Antwort auf die Rückfrage eines laufenden Updates (Snapshot ging nicht): fortsetzen oder abbrechen."""
        aktiv = self._aktiv
        if aktiv is None or aktiv.lauf.get("app_id") != app_id or not aktiv.antworten(fortsetzen):
            raise HomeAssistantError("Für diese App wartet gerade keine Frage.")
        self.async_update_listeners()

    async def _installation_ausfuehren(self, installation: Installation | PortainerInstallation) -> None:
        try:
            lauf = await installation.ausfuehren()
        finally:
            if self._aktiv is installation:
                self._aktiv = None
        if lauf.get("status") == "fehler":
            _LOGGER.warning("Update von %s abgebrochen: %s", lauf.get("name"), lauf.get("meldung"))
        else:
            _LOGGER.info("Update von %s: %s", lauf.get("name"), lauf.get("meldung"))
        geraet = installation.dsm.geraet if installation.dsm else None
        if geraet and geraet != self.config_entry.data.get(CONF_DSM_GERAET):
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_DSM_GERAET: geraet}
            )
        await self.async_refresh()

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

    async def installierte_notizen(self, app_id: str) -> dict[str, Any] | None:
        """Release der installierten Version (Name, Link, Datum, Notizen) – für die Karte.

        Zuerst aus dem, was ohnehin da ist (neueste Version, Liste der letzten Releases). Sonst einmal gezielt bei
        GitHub nach dem Tag gefragt und gemerkt; ohne Treffer erst nach dem GitHub-Abstand wieder.
        """
        app = ((self.data or {}).get("apps") or {}).get(app_id) or {}
        repo, installiert = app.get("repo"), logik.version_normal(app.get("installiert"))
        if not repo or not installiert:
            return None
        neueste = (self._releases.get(repo) or {}).get("release")
        if neueste and neueste.get("version") == installiert:
            return neueste
        gefunden = logik.release_zu_version((self._release_listen.get(repo) or {}).get("daten"), installiert)
        if gefunden:
            return gefunden
        schluessel = f"{repo}@{installiert}"
        jetzt = dt_util.utcnow()
        gemerkt = self._installiert_notizen.get(schluessel)
        if gemerkt and (gemerkt["release"] or jetzt - gemerkt["geholt"] < self._github_abstand):
            return gemerkt["release"]
        if self._github_pause_bis and jetzt < self._github_pause_bis:
            return None
        for tag in logik.tag_kandidaten(app.get("tag"), installiert):
            antwort = await self.github.release_zu_tag(repo, tag)
            if antwort.status == 200:
                gefunden = logik.release_auswerten(antwort.daten)
                if gefunden:
                    break
            elif antwort.limit_erreicht:
                self._github_pause_bis = (
                    dt_util.utc_from_timestamp(antwort.reset) if antwort.reset else jetzt + timedelta(hours=1)
                )
                return None
            elif antwort.status != 404:
                return None  # vorübergehender Fehler: nichts merken, beim nächsten Öffnen erneut fragen
        self._installiert_notizen[schluessel] = {"release": gefunden, "geholt": jetzt}
        return gefunden
