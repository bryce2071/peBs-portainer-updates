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
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import DIENST_ANTWORTEN, DIENST_INSTALLIEREN, DIENST_PRUEFEN, DOMAIN, KARTE_URL, STATIC_URL
from .kern import PortainerUpdatesKern

PLATFORMS = [Platform.UPDATE]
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

    websocket_api.async_register_command(hass, _ws_notizen_installiert)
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
    return True


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/notizen_installiert", vol.Required("entity_id"): cv.entity_id}
)
@websocket_api.async_response
async def _ws_notizen_installiert(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Release-Notes der installierten Version einer App – für die Karte (null, wenn es keine gibt)."""
    eintrag_reg = er.async_get(hass).async_get(msg["entity_id"])
    eintrag = (
        hass.config_entries.async_get_entry(eintrag_reg.config_entry_id)
        if eintrag_reg is not None and eintrag_reg.platform == DOMAIN and eintrag_reg.config_entry_id
        else None
    )
    if eintrag is None or eintrag.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Keine App von peBs Portainer-Updates")
        return
    app_id = str(eintrag_reg.unique_id).removeprefix(f"{eintrag.entry_id}_")
    connection.send_result(msg["id"], await eintrag.runtime_data.installierte_notizen(app_id))


async def async_setup_entry(hass: HomeAssistant, entry: PortainerUpdatesConfigEntry) -> bool:
    kern = PortainerUpdatesKern(hass, entry)
    await kern.async_config_entry_first_refresh()
    entry.runtime_data = kern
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
    """Ein Gerät lässt sich von Hand löschen, wenn es die App in Portainer nicht mehr gibt."""
    kern = getattr(entry, "runtime_data", None)
    apps = ((getattr(kern, "data", None) or {}).get("apps") or {}) if kern else {}
    return not any(domain == DOMAIN and kennung in apps for domain, kennung in geraet.identifiers)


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
