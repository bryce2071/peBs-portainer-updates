"""peBs Portainer-Updates – zeigt für jede App in Portainer, welche Version läuft und ob es eine neuere gibt.

Aufbau
- Portainer (Adresse + Zugriffsschlüssel): Stacks und Container, daraus die installierte Version (Image-Tag oder
  Image-Label) und das GitHub-Repo der App.
- GitHub: neueste stabile Version samt Release-Notes (ohne Anmeldung, mit ETag).
- Je App eine Update-Entität (Einstellungen → Updates) und die Karte ``custom:portainer-updates-karte``, die
  automatisch auf allen Dashboards geladen wird: je App ein Aufklapp-Bereich, aufgeklappt nur bei neuer Version.
- Dienst ``portainer_updates.pruefen``: sofort nachsehen.
"""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DIENST_PRUEFEN, DOMAIN, KARTE_URL, STATIC_URL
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

    hass.services.async_register(DOMAIN, DIENST_PRUEFEN, _pruefen, schema=vol.Schema({}))
    return True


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
    await hass.config_entries.async_reload(entry.entry_id)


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
