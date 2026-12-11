"""„Automatisch starten“ – ob die Integration ausgefallene Apps nach der Ausfallzeit selbst startet.

Gemerkt im Speicher der Integration (nicht in den Optionen): Umschalten lädt nichts neu, ein laufendes Update bleibt.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SELBST_STARTEN_VERSUCHE
from .zustand import ZustandEntitaet, ZustandKern


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([AutomatischStarten(entry.runtime_data.zustand)])


class AutomatischStarten(ZustandEntitaet, SwitchEntity):
    _attr_icon = "mdi:restart"

    def __init__(self, zustand: ZustandKern) -> None:
        super().__init__(zustand, "selbst_starten")

    @property
    def is_on(self) -> bool:
        return self.coordinator.automatik

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"nach_minuten": self.coordinator.minuten, "versuche_hoechstens": SELBST_STARTEN_VERSUCHE}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_automatik(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_automatik(False)
