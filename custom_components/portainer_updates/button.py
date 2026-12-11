"""„Gestoppte starten“ – startet alles, was nicht läuft (ohne Apps mit „Darf gestoppt sein“); antwortet Portainer
selbst nicht, den Portainer-Container über die DSM. Läuft im Hintergrund, das Ergebnis steht oben in der Karte."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .zustand import HAND, ZustandEntitaet, ZustandKern


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([GestoppteStarten(entry.runtime_data.zustand)])


class GestoppteStarten(ZustandEntitaet, ButtonEntity):
    _attr_icon = "mdi:play-circle-outline"

    def __init__(self, zustand: ZustandKern) -> None:
        super().__init__(zustand, "starten")

    async def async_press(self) -> None:
        await self.coordinator.async_starten(ausloeser=HAND)
