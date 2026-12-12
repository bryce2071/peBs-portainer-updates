"""peBs Portainer-Updates – zeigt für jede App in Portainer, welche Version läuft und ob es eine neuere gibt.

Aufbau
- Portainer (Adresse + Zugriffsschlüssel): Stacks und Container, daraus die installierte Version (Image-Tag oder
  Image-Label) und das GitHub-Repo der App.
- GitHub: neueste stabile Version samt Release-Notes (ohne Anmeldung, mit ETag).
- Je App eine Update-Entität (Einstellungen → Updates) und die Karte ``custom:portainer-updates-karte``, die
  automatisch auf allen Dashboards geladen wird: je App ein Aufklapp-Bereich, aufgeklappt nur bei neuer Version.
- Dienst ``portainer_updates.pruefen``: sofort nachsehen.
- Dienst ``portainer_updates.installieren``: Update (bzw. feste Version) einer App starten – Ablauf in installation.py.
  Läuft im Hintergrund; der Fortschritt steht an der Update-Entität und in der Karte.
- Dienst ``portainer_updates.antworten``: geht der Snapshot nicht, hält das Update an und fragt – ohne Snapshot
  fortsetzen oder abbrechen (ohne Antwort nach 15 Minuten abgebrochen).
- Läuft alles? (zustand.py): jede Minute prüfen, ob Portainer antwortet und alle Stacks und Container laufen; Knopf
  „Gestoppte starten“, Dienst ``portainer_updates.starten`` und selbst starten nach der Ausfallzeit (Standard 15
  Minuten). Gerät „peBs Portainer-Updates“ mit „Portainer erreichbar“, „Nicht gestartet“, „Gestoppte starten“ und
  „Automatisch starten“.
"""

from __future__ import annotations

import logging
from pathlib import Path
import re
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    DIENST_ANTWORTEN,
    DIENST_INSTALLIEREN,
    DIENST_NEUSTART_REGEL,
    DIENST_PRUEFEN,
    DIENST_STARTEN,
    DOMAIN,
    GERAET_ZUSTAND,
    KARTE_URL,
    STATIC_URL,
)
from .kern import PortainerUpdatesKern
from .zustand import HAND, ZustandKern

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.UPDATE, Platform.BINARY_SENSOR, Platform.SENSOR, Platform.BUTTON, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type PortainerUpdatesConfigEntry = ConfigEntry[PortainerUpdatesKern]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienst „Jetzt prüfen“ einmalig anmelden (greift auf den geladenen Eintrag zu)."""

    async def _pruefen(call: ServiceCall) -> None:
        geladen = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
        if not geladen:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_eingerichtet")
        for eintrag in geladen:
            await eintrag.runtime_data.async_pruefen()

    async def _installieren(call: ServiceCall) -> None:
        entity_id = call.data["entity_id"]
        eintrag_reg = er.async_get(hass).async_get(entity_id)
        if eintrag_reg is None or eintrag_reg.platform != DOMAIN or not eintrag_reg.config_entry_id:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="keine_app", translation_placeholders={"entity": entity_id}
            )
        eintrag = hass.config_entries.async_get_entry(eintrag_reg.config_entry_id)
        if eintrag is None or eintrag.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_eingerichtet")
        app_id = str(eintrag_reg.unique_id).removeprefix(f"{eintrag.entry_id}_")
        await eintrag.runtime_data.async_installieren(
            app_id,
            version=call.data.get("version"),
            snapshot=call.data["snapshot"],
            bestaetigt=call.data["bestaetigt"],
            warten=False,
            begleiter_uebergehen=call.data["begleiter_uebergehen"],
        )

    async def _antworten(call: ServiceCall) -> None:
        entity_id = call.data["entity_id"]
        eintrag_reg = er.async_get(hass).async_get(entity_id)
        if eintrag_reg is None or eintrag_reg.platform != DOMAIN or not eintrag_reg.config_entry_id:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="keine_app", translation_placeholders={"entity": entity_id}
            )
        eintrag = hass.config_entries.async_get_entry(eintrag_reg.config_entry_id)
        if eintrag is None or eintrag.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_eingerichtet")
        app_id = str(eintrag_reg.unique_id).removeprefix(f"{eintrag.entry_id}_")
        try:
            eintrag.runtime_data.antworten(app_id, call.data["fortsetzen"])
        except HomeAssistantError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="keine_frage", translation_placeholders={"entity": entity_id}
            ) from err

    async def _starten(call: ServiceCall) -> None:
        """Gestoppte starten: alles, was nicht läuft – oder nur eine App (über ihre Update-Entität oder App-ID)."""
        app_id = call.data.get("app_id") or None
        geladen = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
        if call.data.get("entity_id"):
            eintrag, app_id = _app_finden(hass, call.data["entity_id"])
            if eintrag is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="keine_app",
                    translation_placeholders={"entity": call.data["entity_id"]},
                )
            geladen = [eintrag]
        if not geladen:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_eingerichtet")
        for eintrag in geladen:
            zustand = getattr(eintrag.runtime_data, "zustand", None)
            if zustand is not None:
                await zustand.async_starten(app_id=app_id, ausloeser=HAND, warten=bool(call.data.get("warten")))

    async def _neustart_regel(call: ServiceCall) -> None:
        """Neustart-Regel auf „unless-stopped“: alle Apps aus der Warnung – oder nur eine (Entität oder App-ID)."""
        app_id = call.data.get("app_id") or None
        geladen = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
        if call.data.get("entity_id"):
            eintrag, app_id = _app_finden(hass, call.data["entity_id"])
            if eintrag is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="keine_app",
                    translation_placeholders={"entity": call.data["entity_id"]},
                )
            geladen = [eintrag]
        if not geladen:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_eingerichtet")
        for eintrag in geladen:
            zustand = getattr(eintrag.runtime_data, "zustand", None)
            if zustand is not None:
                await zustand.async_neustart_regel(app_id=app_id, warten=bool(call.data.get("warten")))

    # Wo die Karte steht (meldet sie selbst) – für den Link im Update-Dialog von Home Assistant
    ort: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.karte")
    merker = hass.data.setdefault(DOMAIN, {})
    merker["karte_store"] = ort
    merker["karte_pfad"] = ((await ort.async_load()) or {}).get("pfad")
    websocket_api.async_register_command(hass, _ws_notizen_installiert)
    websocket_api.async_register_command(hass, _ws_notizen_neu)
    websocket_api.async_register_command(hass, _ws_karte_ort)
    hass.services.async_register(DOMAIN, DIENST_PRUEFEN, _pruefen, schema=vol.Schema({}))
    hass.services.async_register(
        DOMAIN,
        DIENST_INSTALLIEREN,
        _installieren,
        schema=vol.Schema(
            {
                vol.Required("entity_id"): cv.entity_id,
                vol.Optional("version"): cv.string,
                vol.Optional("snapshot", default=True): cv.boolean,
                vol.Optional("bestaetigt", default=False): cv.boolean,
                vol.Optional("begleiter_uebergehen", default=False): cv.boolean,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        DIENST_ANTWORTEN,
        _antworten,
        schema=vol.Schema({vol.Required("entity_id"): cv.entity_id, vol.Optional("fortsetzen", default=False): cv.boolean}),
    )
    hass.services.async_register(
        DOMAIN,
        DIENST_STARTEN,
        _starten,
        schema=vol.Schema(
            {
                vol.Optional("entity_id"): cv.entity_id,
                vol.Optional("app_id"): cv.string,
                vol.Optional("warten", default=False): cv.boolean,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        DIENST_NEUSTART_REGEL,
        _neustart_regel,
        schema=vol.Schema(
            {
                vol.Optional("entity_id"): cv.entity_id,
                vol.Optional("app_id"): cv.string,
                vol.Optional("warten", default=False): cv.boolean,
            }
        ),
    )
    return True


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/notizen_installiert", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def _ws_notizen_installiert(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Release-Notes der installierten Version einer App – für die Karte (null, wenn es keine gibt)."""
    eintrag, app_id = _app_finden(hass, msg["entity_id"])
    if eintrag is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Keine App von peBs Portainer-Updates")
        return
    connection.send_result(msg["id"], await eintrag.runtime_data.installierte_notizen(app_id))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/notizen_neu", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def _ws_notizen_neu(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Release-Notes der neuen Version (bzw. aller seit der installierten) – für die Karte, ohne den Hinweis, der
    im Update-Dialog von Home Assistant oben steht."""
    eintrag, app_id = _app_finden(hass, msg["entity_id"])
    if eintrag is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Keine App von peBs Portainer-Updates")
        return
    connection.send_result(msg["id"], {"notizen": eintrag.runtime_data.release_notizen(app_id)})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/karte_ort", vol.Required("pfad"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def _ws_karte_ort(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Die Karte meldet, auf welcher Seite sie steht (z. B. /lovelace/portainer-updates) – Ziel des Links im
    Update-Dialog von Home Assistant."""
    pfad = str(msg["pfad"]).split("?")[0].split("#")[0]
    if pfad.startswith("//") or not re.fullmatch(r"/[A-Za-z0-9_\-./%]{1,200}", pfad):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Ungültiger Pfad")
        return
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.get("karte_pfad") != pfad:
        merker["karte_pfad"] = pfad
        if store := merker.get("karte_store"):
            await store.async_save({"pfad": pfad})
    connection.send_result(msg["id"], {"pfad": pfad})


def _app_finden(hass: HomeAssistant, entity_id: str) -> tuple[ConfigEntry | None, str]:
    """Eintrag (geladen) und App-ID zu einer Update-Entität dieser Integration."""
    eintrag_reg = er.async_get(hass).async_get(entity_id)
    if eintrag_reg is None or eintrag_reg.platform != DOMAIN or not eintrag_reg.config_entry_id:
        return None, ""
    eintrag = hass.config_entries.async_get_entry(eintrag_reg.config_entry_id)
    if eintrag is None or eintrag.state is not ConfigEntryState.LOADED:
        return None, ""
    return eintrag, str(eintrag_reg.unique_id).removeprefix(f"{eintrag.entry_id}_")


async def async_setup_entry(hass: HomeAssistant, entry: PortainerUpdatesConfigEntry) -> bool:
    kern = PortainerUpdatesKern(hass, entry)
    try:
        await kern.async_config_entry_first_refresh()
    except ConfigEntryNotReady as err:
        # Portainer antwortet gerade nicht: trotzdem laden – „Läuft alles?“ meldet das (und startet Portainer über die
        # DSM, falls eingerichtet); die Apps erscheinen, sobald Portainer wieder antwortet
        _LOGGER.warning("Portainer antwortet beim Start nicht (%s) – die Apps erscheinen, sobald er da ist", err.__cause__)
    entry.runtime_data = kern
    zustand = ZustandKern(hass, entry, kern, Store(hass, 1, f"{DOMAIN}.zustand"))
    await zustand.async_laden()
    await zustand.async_refresh()
    kern.zustand = zustand
    # auch ohne Entitäten weiter prüfen (sonst stünde das selbst Starten, wenn alle Entitäten deaktiviert sind)
    entry.async_on_unload(zustand.async_add_listener(lambda: None))
    entry.async_on_unload(zustand.async_beenden)
    await _frontend_anmelden(hass)
    entry.async_on_unload(lambda: _frontend_abmelden(hass))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_optionen_geaendert))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PortainerUpdatesConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: PortainerUpdatesConfigEntry, geraet: dr.DeviceEntry
) -> bool:
    """Ein Gerät lässt sich von Hand löschen, wenn es die App in Portainer nicht mehr gibt – das Gerät
    „peBs Portainer-Updates“ (Läuft alles?) bleibt."""
    kern = getattr(entry, "runtime_data", None)
    apps = ((getattr(kern, "data", None) or {}).get("apps") or {}) if kern else {}
    return not any(
        domain == DOMAIN and (kennung in apps or kennung == GERAET_ZUSTAND) for domain, kennung in geraet.identifiers
    )


async def _optionen_geaendert(hass: HomeAssistant, entry: PortainerUpdatesConfigEntry) -> None:
    """Geänderte Optionen → neu laden. Nur der DSM-Zugang geändert → kein Neuladen (ein laufendes Update bleibt
    sichtbar), nur neu abgleichen; die Integration liest den Zugang bei jedem Update frisch."""
    kern = entry.runtime_data
    if dict(entry.options) != kern.start_optionen:
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        await kern.async_request_refresh()


async def _frontend_anmelden(hass: HomeAssistant) -> None:
    """Karte ausliefern und auf allen Dashboards laden (keine Dashboard-Ressource nötig)."""
    merker = hass.data.setdefault(DOMAIN, {})
    if not merker.get("statisch"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
        )
        merker["statisch"] = True
    if not merker.get("karte"):
        frontend.add_extra_js_url(hass, KARTE_URL)
        merker["karte"] = True


def _frontend_abmelden(hass: HomeAssistant) -> None:
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.pop("karte", False):
        frontend.remove_extra_js_url(hass, KARTE_URL)
