"""„Portainer erreichbar“ – an, solange Portainer antwortet (auch wenn er den Zugriffsschlüssel ablehnt)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .zustand import ZustandEntitaet, ZustandKern


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([PortainerErreichbar(entry.runtime_data.zustand)])


class PortainerErreichbar(ZustandEntitaet, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, zustand: ZustandKern) -> None:
        super().__init__(zustand, "portainer_erreichbar")

    @property
    def is_on(self) -> bool | None:
        daten = self.coordinator.data
        return None if daten is None else bool(daten.get("erreichbar"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        daten = self.coordinator.data or {}
        info = self.coordinator.portainer_info()
        return {
            "nicht_erreichbar_seit": info["seit"],
            "fehler": daten.get("fehler"),
            "zugriffsschluessel_abgelehnt": daten.get("status") == "anmeldung",
            "start_ueber_dsm": info["dsm_bereit"],
        }
