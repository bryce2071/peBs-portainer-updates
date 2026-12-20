"""Je App eine Update-Entität: installierte Version (Portainer) und neueste Version (GitHub).

Home Assistant zeigt sie unter Einstellungen → Updates – mit Release-Notes und „Überspringen“. Apps aus einem
Portainer-Stack lassen sich auch dort installieren (mit Fortschritt; „Sicherung“ = Snapshot über die DSM). Eine neue
Hauptversion oder Anforderungen an Datenbank & Co. muss man in der Karte bestätigen.
Neue Stacks in Portainer bekommen automatisch eine Entität; verschwundene oder ausgeblendete Apps werden samt Gerät
entfernt, sobald alle Umgebungen von Portainer geantwortet haben.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import logik
from .const import DOMAIN, GERAET_ZUSTAND, MARKER
from .kern import PortainerUpdatesKern

# Attribute, die nur die Karte braucht – nicht in der Datenbank speichern
_NICHT_SPEICHERN = frozenset(
    {
        "anleitung",
        "hinweise",
        "zustand_hinweis",
        "weitere",
        "eigener_hinweis",
        "tipp",
        "container_namen",
        "abhaengigkeiten",
        "zwischenversionen",
        "lauf",
        "install_grund",
        "begleiter_pruefung",
        "install_begleiter",
        "install_sperre",
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    kern: PortainerUpdatesKern = entry.runtime_data
    bekannt: set[str] = set()

    @callback
    def _abgleichen() -> None:
        apps = (kern.data or {}).get("apps") or {}
        aktiv = {app_id for app_id, app in apps.items() if not app.get("ausgeblendet")}
        neue = [AppUpdate(kern, app_id) for app_id in sorted(aktiv - bekannt)]
        bekannt.update(aktiv)
        if neue:
            async_add_entities(neue)
        if kern.last_update_success and (kern.data or {}).get("vollstaendig"):
            for app_id in _aufraeumen(hass, entry, aktiv):
                bekannt.discard(app_id)

    _abgleichen()
    entry.async_on_unload(kern.async_add_listener(_abgleichen))


def _aufraeumen(hass: HomeAssistant, entry: ConfigEntry, aktiv: set[str]) -> set[str]:
    """Geräte von Apps entfernen, die es in Portainer nicht mehr gibt oder die ausgeblendet sind – das Gerät
    „peBs Portainer-Updates“ (Läuft alles?) bleibt."""
    registry = dr.async_get(hass)
    entfernt: set[str] = set()
    for geraet in dr.async_entries_for_config_entry(registry, entry.entry_id):
        app_ids = {kennung for domain, kennung in geraet.identifiers if domain == DOMAIN and kennung != GERAET_ZUSTAND}
        if app_ids and not app_ids & aktiv:
            registry.async_update_device(geraet.id, remove_config_entry_id=entry.entry_id)
            entfernt |= app_ids
    return entfernt


class AppUpdate(CoordinatorEntity[PortainerUpdatesKern], UpdateEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "app"
    _unrecorded_attributes = _NICHT_SPEICHERN

    def __init__(self, kern: PortainerUpdatesKern, app_id: str) -> None:
        super().__init__(kern)
        self._app_id = app_id
        app = self._app or {}
        self._attr_unique_id = f"{kern.config_entry.entry_id}_{app_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, app_id)},
            name=app.get("name") or app_id,
            manufacturer="Portainer",
            model=app.get("image_name"),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=app.get("portainer_url"),
        )

    @property
    def _app(self) -> dict[str, Any] | None:
        return ((self.coordinator.data or {}).get("apps") or {}).get(self._app_id)

    @property
    def available(self) -> bool:
        app = self._app
        return super().available and app is not None and not app.get("ausgeblendet")

    @callback
    def _handle_coordinator_update(self) -> None:
        # peBs-Verbund (ab 1.16.0): Ist die Version installiert, auf die das Update wartete, schließt die Zentrale im
        # peBs Assistenten Aufgaben und Claude-Fragen aus „Vor dem Update prüfen“ (Schlüssel aus „Weitergeben“).
        installiert, neueste = self.installed_version, self.latest_version
        wartet = getattr(self, "_vb_wartet", None)
        if self.entity_id and logik.installiert_jetzt(wartet, installiert):
            self.coordinator.verbund_melden(logik.verbund_meldung(self.entity_id, str(wartet), self.title or ""))
        self._vb_wartet = neueste if neueste and installiert and neueste != installiert else None
        super()._handle_coordinator_update()

    @property
    def installed_version(self) -> str | None:
        return (self._app or {}).get("installiert")

    @property
    def latest_version(self) -> str | None:
        return (self._app or {}).get("neueste")

    @property
    def release_url(self) -> str | None:
        return (self._app or {}).get("release_url")

    @property
    def release_summary(self) -> str | None:
        name = (self._app or {}).get("release_name")
        return str(name)[:255] if name else None

    @property
    def title(self) -> str | None:
        return (self._app or {}).get("name")

    @property
    def entity_picture(self) -> str | None:
        """Bild des GitHub-Kontos der App (bei Paperless-ngx, Mealie … deren Logo)."""
        repo = (self._app or {}).get("repo")
        return f"https://github.com/{repo.split('/', 1)[0]}.png?size=96" if repo else None

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Release-Notes und Fortschritt – aber kein Installieren im Update-Dialog von Home Assistant.

        Updates starten nur in der Karte (mit Snapshot, Begleiter-Prüfung und Rückfrage). Der Dialog zeigt oben
        einen Link dorthin (async_release_notes); „Überspringen“ geht dort weiterhin.
        """
        app = self._app or {}
        merkmale = UpdateEntityFeature.RELEASE_NOTES
        if (app.get("installierbar") and app.get("install_aktion") in ("update", "portainer")) or self.in_progress:
            merkmale |= UpdateEntityFeature.PROGRESS
        return merkmale

    @property
    def in_progress(self) -> bool:
        lauf = self.coordinator.lauf(self._app_id)
        return bool(lauf and lauf.get("status") in ("laeuft", "wartet"))

    @property
    def update_percentage(self) -> int | None:
        lauf = self.coordinator.lauf(self._app_id)
        return int(lauf.get("prozent") or 0) if lauf and lauf.get("status") in ("laeuft", "wartet") else None

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """Wird nicht angeboten (kein Merkmal „Installieren“) – Updates starten nur in der Karte."""
        raise HomeAssistantError("Updates von Portainer-Apps startest du in der Karte „App-Updates“.")

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Gleicher Vergleich wie in der Logik – auch für Build-Nummern wie 1.31.0-ls334."""
        return logik.ist_neuer(latest_version, installed_version)

    async def async_release_notes(self) -> str | None:
        """Im Update-Dialog von Home Assistant: oben der Weg zur Karte (installiert wird nur dort), dann die Notizen.

        Die Karte selbst holt die Notizen ohne diesen Hinweis (portainer_updates/notizen_neu)."""
        notizen = self.coordinator.release_notizen(self._app_id)
        pfad = (self.coordinator.hass.data.get(DOMAIN) or {}).get("karte_pfad")
        hinweis = "**Updates startest du in der Karte „App-Updates“** – mit Snapshot, Begleiter-Prüfung und Rückfrage."
        hinweis += f" [Zur Karte →]({pfad})" if pfad else " Du findest sie im Dashboard."
        return f"{hinweis}\n\n---\n\n{notizen}" if notizen else hinweis

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        app = self._app or {}
        return {
            MARKER: True,
            "app_id": self._app_id,
            "art": app.get("art"),
            "stack": app.get("stack"),
            "umgebung": app.get("umgebung"),
            "container": app.get("container"),
            "container_namen": app.get("container_namen"),
            "zustand": app.get("zustand"),
            "image": app.get("image"),
            "tag": app.get("tag"),
            "feste_version": app.get("fest"),
            "installiert_aus": app.get("installiert_quelle"),
            "repo": app.get("repo"),
            "repo_aus": app.get("repo_quelle"),
            "neuestes_tag": app.get("neuestes_tag"),
            "neues_image": app.get("neues_image"),
            "veroeffentlicht": app.get("veroeffentlicht"),
            "update_verfuegbar": app.get("update"),
            "portainer_url": app.get("portainer_url"),
            "weitere": app.get("weitere"),
            "hinweise": app.get("hinweise"),
            "zustand_hinweis": app.get("zustand_hinweis"),
            "anleitung": app.get("anleitung"),
            "tipp": app.get("tipp"),
            "eigener_hinweis": app.get("hinweis"),
            "stack_id": app.get("stack_id"),
            "installierbar": app.get("installierbar"),
            "install_aktion": app.get("install_aktion"),
            "install_ziel": app.get("install_ziel"),
            "install_image": app.get("install_image"),
            "install_grund": app.get("install_grund"),
            "snapshot_bereit": app.get("snapshot_bereit"),
            "hauptversionssprung": app.get("hauptversionssprung"),
            "abhaengigkeiten": app.get("abhaengigkeiten"),
            "begleiter_pruefung": app.get("begleiter_pruefung"),
            "install_begleiter": app.get("install_begleiter"),
            "install_sperre": app.get("install_sperre"),
            "zwischenversionen": app.get("zwischenversionen"),
            "zwischen_unvollstaendig": app.get("zwischen_unvollstaendig"),
            "lauf": self.coordinator.lauf(self._app_id),
            "installation_laeuft": self.coordinator.installation_laeuft,
            "geprueft": (self.coordinator.data or {}).get("geprueft"),
        }
