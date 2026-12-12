"""„Nicht gestartet“ – wie viele Apps (Stacks und Container) gerade nicht laufen; die Liste steht in den Attributen.

Die Karte liest daraus alles für „Läuft alles?“: welche Apps nicht laufen und warum, wann die Integration sie selbst
startet, ob gerade gestartet wird und wie der letzte Start ausging.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import logik
from .const import DOMAIN, SELBST_STARTEN_VERSUCHE, ZUSTAND_MARKER
from .zustand import ZustandEntitaet, ZustandKern

# groß und nur für die Karte – nicht in der Datenbank speichern. Bewusst ohne Prüfzeit: die Attribute ändern sich nur,
# wenn sich etwas tut – sonst schriebe die Datenbank jede Minute einen neuen Zustand.
_NICHT_SPEICHERN = frozenset(
    {"nicht_laufend", "ausgenommen", "ohne_neustart", "start_laeuft", "letzter_start", "portainer", "schalter", "knopf"}
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([NichtGestartet(entry.runtime_data.zustand)])


def _einheit_kurz(e: dict[str, Any], basis_url: str) -> dict[str, Any]:
    stack_ids = {(e.get("umgebung_id"), str(e.get("stack"))): e["stack_id"]} if e.get("stack_id") is not None else {}
    return {
        "id": e["id"],
        "name": e["name"],
        "art": e["art"],
        "stack": e.get("stack"),
        "zustand": e["zustand"],
        "grund": e.get("grund"),
        # ohne Docker-Status („Exited (0) 2 hours ago“): der ändert sich mit der Zeit und schriebe ständig neu
        "aus": [{"name": c.get("name"), "text": c.get("text")} for c in e.get("aus") or []],
        "startbar": e.get("startbar"),
        "seit": e.get("seit"),
        "versuche": e.get("versuche"),
        "naechster_versuch": e.get("naechster_versuch"),
        "aufgegeben": e.get("aufgegeben"),
        "selbst": e.get("selbst"),
        "portainer_url": logik.portainer_link(basis_url, e, stack_ids),
    }


class NichtGestartet(ZustandEntitaet, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = _NICHT_SPEICHERN

    def __init__(self, zustand: ZustandKern) -> None:
        super().__init__(zustand, "nicht_gestartet")

    @property
    def native_value(self) -> int | None:
        return (self.coordinator.data or {}).get("nicht_gestartet")

    @property
    def icon(self) -> str:
        daten = self.coordinator.data or {}
        if not daten.get("erreichbar", True):
            return "mdi:lan-disconnect"
        return "mdi:check-circle-outline" if daten.get("nicht_gestartet") == 0 else "mdi:alert-circle-outline"

    def _geschwister(self, plattform: str, schluessel: str) -> str | None:
        """Entitäts-ID von Schalter bzw. Knopf – für die Karte."""
        unique_id = f"{self.coordinator.config_entry.entry_id}_zustand_{schluessel}"
        try:
            return er.async_get(self.hass).async_get_entity_id(plattform, DOMAIN, unique_id)
        except Exception:  # noqa: BLE001 – nur eine Bequemlichkeit für die Karte
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        z = self.coordinator
        daten = z.data or {}
        einheiten = list((daten.get("einheiten") or {}).values())
        url = z.portainer.url
        ueberwacht = [e for e in einheiten if e.get("ueberwacht")]
        nicht = sorted(
            (e for e in ueberwacht if e["zustand"] != "laeuft"), key=lambda e: str(e.get("name")).lower()
        )
        ausgenommen = sorted(
            (e for e in einheiten if not e.get("ueberwacht") and e["zustand"] != "laeuft"),
            key=lambda e: str(e.get("name")).lower(),
        )
        return {
            ZUSTAND_MARKER: True,
            "portainer_erreichbar": daten.get("erreichbar"),
            "portainer_status": daten.get("status"),
            "portainer_fehler": daten.get("fehler"),
            "portainer": z.portainer_info(),
            "anzahl_apps": len(ueberwacht),
            "laufen": sum(1 for e in ueberwacht if e["zustand"] == "laeuft"),
            "nicht_laufend": [_einheit_kurz(e, url) for e in nicht],
            "ausgenommen": [
                {"id": e["id"], "name": e["name"], "zustand": e["zustand"], "grund": e.get("grund")} for e in ausgenommen
            ],
            # starten nach einem Neustart der NAS nicht von selbst (Neustart-Regel nicht always/unless-stopped)
            "ohne_neustart": [
                {
                    "id": e["id"],
                    "name": e["name"],
                    "art": e.get("art"),
                    "stack": e.get("stack"),
                    "container": [{"name": c["name"], "regel": c["regel"]} for c in e["ohne_neustart"]],
                    # None: lässt sich von hier umstellen (Knopf in der Karte), sonst der Grund
                    "nicht_umstellbar": logik.regel_umstellbar(e),
                }
                for e in sorted(ueberwacht, key=lambda e: str(e.get("name")).lower())
                if e.get("ohne_neustart")
            ],
            "selbst_starten": z.automatik,
            "selbst_starten_minuten": z.minuten,
            "versuche_hoechstens": SELBST_STARTEN_VERSUCHE,
            "start_laeuft": z.start_laeuft,
            "letzter_start": z.letzter_start_sichtbar(),
            "schalter": self._geschwister("switch", "selbst_starten"),
            "knopf": self._geschwister("button", "starten"),
        }
