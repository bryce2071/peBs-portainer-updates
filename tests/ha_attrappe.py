"""Attrappen der benötigten Home-Assistant-Schnittstellen (und voluptuous) für Tests ohne Home Assistant.

Nachgebildet ist nur, was die Integration nutzt – so lassen sich Abgleich, Entitäten und Einrichtungsseiten
durchspielen. Ob die echte Home-Assistant-API genau so aussieht, prüfen diese Tests nicht.
"""

from __future__ import annotations

import asyncio
import sys
import types
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import Enum, IntFlag, StrEnum
from typing import Any
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")


class Uhr:
    def __init__(self) -> None:
        self.jetzt = datetime(2026, 12, 1, 19, 0, tzinfo=UTC)

    def vor(self, **dauer: float) -> None:
        self.jetzt += timedelta(**dauer)


UHR = Uhr()


def _modul(name: str, **inhalt: Any) -> types.ModuleType:
    modul = sys.modules.get(name) or types.ModuleType(name)
    for schluessel, wert in inhalt.items():
        setattr(modul, schluessel, wert)
    sys.modules[name] = modul
    if "." in name:
        eltern, _, kurz = name.rpartition(".")
        setattr(_modul(eltern), kurz, modul)
    else:
        modul.__path__ = []  # type: ignore[attr-defined]
    return modul


# ---------------------------------------------------------------- voluptuous


class Marker:
    def __init__(self, schema: str, default: Any = None, description: Any = None, msg: Any = None) -> None:
        self.schema = schema
        self.default = default
        self.description = description

    def __hash__(self) -> int:
        return hash(self.schema)

    def __eq__(self, anderes: object) -> bool:
        return str(anderes) == self.schema if not isinstance(anderes, Marker) else anderes.schema == self.schema

    def __str__(self) -> str:
        return self.schema


class Required(Marker):
    pass


class Optional(Marker):
    pass


class Schema:
    def __init__(self, schema: dict[Any, Any], extra: Any = None) -> None:
        self.schema = schema

    def extend(self, weitere: dict[Any, Any]) -> Schema:
        return Schema({**self.schema, **weitere})

    def __call__(self, daten: Any) -> Any:
        return daten

    @property
    def felder(self) -> list[str]:
        return [str(k) for k in self.schema]


# ---------------------------------------------------------------- Home Assistant


def callback(funktion: Callable[..., Any]) -> Callable[..., Any]:
    return funktion


class HomeAssistantError(Exception):
    def __init__(self, *args: Any, translation_domain: str | None = None, translation_key: str | None = None) -> None:
        super().__init__(*args)
        self.translation_key = translation_key


class ConfigEntryAuthFailed(HomeAssistantError):
    pass


class ConfigEntryNotReady(HomeAssistantError):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class UpdateFailed(Exception):
    pass


class DataUpdateCoordinator[T]:
    def __init__(
        self, hass: Any, logger: Any, *, config_entry: Any = None, name: str, update_interval: timedelta | None = None
    ) -> None:
        self.hass = hass
        self.logger = logger
        self.config_entry = config_entry
        self.name = name
        self.update_interval = update_interval
        self.data: Any = None
        self.last_update_success = True
        self.last_exception: BaseException | None = None
        self._zuhoerer: list[Callable[[], None]] = []

    async def async_refresh(self) -> None:
        try:
            self.data = await self._async_update_data()  # type: ignore[attr-defined]
            self.last_update_success = True
        except UpdateFailed as err:
            self.last_update_success = False
            self.last_exception = err
        for zuhoerer in list(self._zuhoerer):
            zuhoerer()

    def async_set_updated_data(self, data: Any) -> None:
        self.data = data
        self.last_update_success = True
        for zuhoerer in list(self._zuhoerer):
            zuhoerer()

    def async_add_listener(self, zuhoerer: Callable[[], None]) -> Callable[[], None]:
        self._zuhoerer.append(zuhoerer)
        return lambda: self._zuhoerer.remove(zuhoerer)

    def async_update_listeners(self) -> None:
        for zuhoerer in list(self._zuhoerer):
            zuhoerer()

    async def async_request_refresh(self) -> None:
        await self.async_refresh()


class CoordinatorEntity[T]:
    def __init__(self, coordinator: Any) -> None:
        self.coordinator = coordinator
        self.entity_id: str | None = None
        self.geschrieben = 0

    def _handle_coordinator_update(self) -> None:
        self.geschrieben += 1

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class UpdateEntityFeature(IntFlag):
    INSTALL = 1
    SPECIFIC_VERSION = 2
    PROGRESS = 4
    BACKUP = 8
    RELEASE_NOTES = 16


class UpdateEntity:
    pass


class BinarySensorDeviceClass(StrEnum):
    CONNECTIVITY = "connectivity"


class BinarySensorEntity:
    pass


class SensorStateClass(StrEnum):
    MEASUREMENT = "measurement"


class SensorEntity:
    pass


class ButtonEntity:
    pass


class SwitchEntity:
    pass


class EntitaetenRegister:
    """Entitäten-Register: nur die Suche nach einer Entitäts-ID (Tests legen Einträge in ``eintraege`` an)."""

    def __init__(self) -> None:
        self.eintraege: dict[tuple[str, str, str], str] = {}

    def async_get_entity_id(self, plattform: str, domain: str, unique_id: str) -> str | None:
        return self.eintraege.get((plattform, domain, unique_id))


class DeviceEntryType(StrEnum):
    SERVICE = "service"


class DeviceInfo(dict):
    def __init__(self, **werte: Any) -> None:
        super().__init__(**werte)


class Geraet:
    def __init__(self, geraet_id: str, identifiers: set[tuple[str, str]], eintraege: set[str]) -> None:
        self.id = geraet_id
        self.identifiers = identifiers
        self.config_entries = eintraege


class GeraeteRegister:
    def __init__(self) -> None:
        self.geraete: dict[str, Geraet] = {}

    def anlegen(self, eintrag_id: str, identifiers: set[tuple[str, str]]) -> Geraet:
        geraet = Geraet(f"g{len(self.geraete) + 1}", identifiers, {eintrag_id})
        self.geraete[geraet.id] = geraet
        return geraet

    def async_update_device(self, geraet_id: str, remove_config_entry_id: str | None = None) -> None:
        geraet = self.geraete[geraet_id]
        geraet.config_entries.discard(remove_config_entry_id)
        if not geraet.config_entries:
            del self.geraete[geraet_id]


def async_entries_for_config_entry(register: GeraeteRegister, eintrag_id: str) -> list[Geraet]:
    return [g for g in register.geraete.values() if eintrag_id in g.config_entries]


class ConfigEntryState(Enum):
    LOADED = "loaded"
    NOT_LOADED = "not_loaded"


class ConfigEntry[T]:
    def __init__(self, data: dict[str, Any], options: dict[str, Any] | None = None, entry_id: str = "e1") -> None:
        self.data = data
        self.options = options or {}
        self.entry_id = entry_id
        self.state = ConfigEntryState.LOADED
        self.runtime_data: Any = None
        self._beim_entladen: list[Callable[[], Any]] = []

    def async_on_unload(self, funktion: Callable[[], Any]) -> None:
        self._beim_entladen.append(funktion)


class _Ablauf:
    def async_show_form(self, **werte: Any) -> dict[str, Any]:
        return {"type": "form", **werte}

    def async_show_menu(self, **werte: Any) -> dict[str, Any]:
        return {"type": "menu", **werte}

    def async_create_entry(self, **werte: Any) -> dict[str, Any]:
        return {"type": "create_entry", **werte}

    def async_abort(self, reason: str) -> dict[str, Any]:
        return {"type": "abort", "reason": reason}


class ConfigFlow(_Ablauf):
    def __init_subclass__(cls, domain: str | None = None, **weitere: Any) -> None:
        super().__init_subclass__(**weitere)
        cls.domain = domain

    eintrag: Any = None

    def _get_reauth_entry(self) -> Any:
        return self.eintrag

    def _get_reconfigure_entry(self) -> Any:
        return self.eintrag

    def async_update_reload_and_abort(self, eintrag: Any, data_updates: dict[str, Any] | None = None) -> dict:
        eintrag.data = {**eintrag.data, **(data_updates or {})}
        return {"type": "abort", "reason": "aktualisiert"}


class OptionsFlow(_Ablauf):
    config_entry: Any = None


class _Selektor:
    def __init__(self, config: Any = None) -> None:
        self.config = config


class _Konfig:
    def __init__(self, **werte: Any) -> None:
        self.werte = werte


class Eintraege:
    """hass.config_entries – nur async_update_entry (merkt sich die Aufrufe)."""

    def __init__(self) -> None:
        self.aenderungen: list[dict[str, Any]] = []

    def async_update_entry(self, eintrag: Any, *, data: Any = None, options: Any = None) -> bool:
        if data is not None:
            eintrag.data = dict(data)
        if options is not None:
            eintrag.options = dict(options)
        self.aenderungen.append({"data": data, "options": options})
        return True


class Bus:
    def __init__(self) -> None:
        self.ereignisse: list[tuple[str, dict[str, Any]]] = []

    def async_fire(self, art: str, daten: dict[str, Any] | None = None) -> None:
        self.ereignisse.append((art, dict(daten or {})))


class FakeHass:
    def __init__(self, sitzung: Any) -> None:
        self.sitzung = sitzung
        self.geraete = GeraeteRegister()
        self.entitaeten = EntitaetenRegister()
        self.data: dict[str, Any] = {}
        self.config_entries = Eintraege()
        self.aufgaben: list[asyncio.Task[Any]] = []
        self.bus = Bus()

    def async_create_background_task(self, coro: Any, name: str) -> asyncio.Task[Any]:
        aufgabe = asyncio.get_running_loop().create_task(coro, name=name)
        self.aufgaben.append(aufgabe)
        return aufgabe

    def async_create_task(self, coro: Any, name: str | None = None) -> asyncio.Task[Any]:
        return self.async_create_background_task(coro, name or "aufgabe")


def _datum_lesen(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def installieren() -> None:
    _modul(
        "voluptuous", Schema=Schema, Required=Required, Optional=Optional, ALLOW_EXTRA="allow_extra", Invalid=Exception
    )
    _modul("homeassistant")
    _modul("homeassistant.core", HomeAssistant=FakeHass, callback=callback, ServiceCall=object)
    _modul(
        "homeassistant.exceptions",
        HomeAssistantError=HomeAssistantError,
        ConfigEntryAuthFailed=ConfigEntryAuthFailed,
        ConfigEntryNotReady=ConfigEntryNotReady,
        ServiceValidationError=ServiceValidationError,
    )
    _modul(
        "homeassistant.util.dt",
        utcnow=lambda: UHR.jetzt,
        as_local=lambda d: d.astimezone(ZEITZONE),
        utc_from_timestamp=lambda ts: datetime.fromtimestamp(ts, tz=UTC),
        parse_datetime=_datum_lesen,
    )
    _modul("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass, verify_ssl=True: hass.sitzung)
    _modul(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator,
        UpdateFailed=UpdateFailed,
        CoordinatorEntity=CoordinatorEntity,
    )
    _modul("homeassistant.components.update", UpdateEntity=UpdateEntity, UpdateEntityFeature=UpdateEntityFeature)
    _modul(
        "homeassistant.components.binary_sensor",
        BinarySensorEntity=BinarySensorEntity,
        BinarySensorDeviceClass=BinarySensorDeviceClass,
    )
    _modul("homeassistant.components.sensor", SensorEntity=SensorEntity, SensorStateClass=SensorStateClass)
    _modul("homeassistant.components.button", ButtonEntity=ButtonEntity)
    _modul("homeassistant.components.switch", SwitchEntity=SwitchEntity)
    _modul("homeassistant.helpers.entity_registry", async_get=lambda hass: hass.entitaeten)
    _modul(
        "homeassistant.helpers.device_registry",
        DeviceEntryType=DeviceEntryType,
        DeviceInfo=DeviceInfo,
        async_get=lambda hass: hass.geraete,
        async_entries_for_config_entry=async_entries_for_config_entry,
    )
    _modul("homeassistant.helpers.entity_platform", AddEntitiesCallback=Any)
    _modul(
        "homeassistant.config_entries",
        ConfigEntry=ConfigEntry,
        ConfigEntryState=ConfigEntryState,
        ConfigFlow=ConfigFlow,
        ConfigFlowResult=dict,
        OptionsFlow=OptionsFlow,
    )
    _modul(
        "homeassistant.helpers.selector",
        BooleanSelector=_Selektor,
        NumberSelector=_Selektor,
        NumberSelectorConfig=_Konfig,
        NumberSelectorMode=StrEnum("NumberSelectorMode", {"BOX": "box", "SLIDER": "slider"}),
        SelectOptionDict=dict,
        SelectSelector=_Selektor,
        SelectSelectorConfig=_Konfig,
        SelectSelectorMode=StrEnum("SelectSelectorMode", {"DROPDOWN": "dropdown", "LIST": "list"}),
        TextSelector=_Selektor,
        TextSelectorConfig=_Konfig,
        TextSelectorType=StrEnum("TextSelectorType", {"URL": "url", "PASSWORD": "password", "TEXT": "text"}),
    )
