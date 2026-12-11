"""Einrichtung (Portainer-Adresse und Zugriffsschlüssel), neue Anmeldung, Neukonfiguration und Optionen.

Optionen als Menü: „Allgemein“ (wie oft fragen, nach wie vielen Minuten Ausfall selbst starten), „App anpassen“
(Name, GitHub-Repo, Haupt-Container, eigener Hinweis, darf gestoppt sein, ausblenden), „Snapshot vor Updates“ (Zugang
zur DSM) und „Speichern“. Die App-Liste kommt aus der laufenden Integration – samt in Portainer gestoppten Stacks.

Zugang zur DSM: Benutzer und Passwort, bei 2-Faktor-Anmeldung einmal der Code – die DSM gibt dafür eine Gerätefreigabe
zurück, mit der später kein Code mehr nötig ist. Jeder Versuch ist genau eine Anmeldung, ohne automatische
Wiederholung (nach 5 Fehlversuchen sperrt die DSM die Adresse).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    DsmAnmeldungFehler,
    DsmApi,
    DsmFehler,
    PortainerAnmeldungFehler,
    PortainerApi,
    PortainerFehler,
    adresse_normal,
    dsm_adresse,
)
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
    APP_GESTOPPT_OK,
    NAME,
    OPT_APPS,
    OPT_GITHUB_STD,
    OPT_PORTAINER_MIN,
    OPT_SELBST_STARTEN_MIN,
    STANDARD_GITHUB_STD,
    STANDARD_PORTAINER_MIN,
    STANDARD_SELBST_STARTEN_MIN,
    STANDARD_DSM_URL,
    STANDARD_URL,
)
from .logik import repo_normal

_PASSWORT = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_DSM_FEHLER_FELD = {403: ("code", "code_noetig"), 404: ("code", "code_falsch"), 400: ("base", "dsm_zugang")}
_DSM_FEHLER_SCHLUESSEL = {407: "dsm_gesperrt", 406: "dsm_2fa_einrichten", 105: "dsm_kein_admin"}


async def _pruefen(hass: HomeAssistant, url: str, schluessel: str, ssl: bool) -> str | None:
    """Verbindung testen → Fehlerschlüssel oder None."""
    api = PortainerApi(async_get_clientsession(hass, verify_ssl=ssl), url, schluessel)
    try:
        umgebungen = await api.umgebungen()
    except PortainerAnmeldungFehler:
        return "anmeldung"
    except PortainerFehler:
        return "keine_verbindung"
    if not umgebungen:
        return "keine_umgebung"
    return None


def _zugang_schema(werte: Mapping[str, Any], mit_schluessel: bool = True) -> vol.Schema:
    felder: dict[Any, Any] = {
        vol.Required(CONF_URL, default=werte.get(CONF_URL, STANDARD_URL)): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
    }
    if mit_schluessel:
        felder[vol.Required(CONF_SCHLUESSEL)] = _PASSWORT
    felder[vol.Required(CONF_SSL_PRUEFEN, default=werte.get(CONF_SSL_PRUEFEN, True))] = BooleanSelector()
    return vol.Schema(felder)


class PortainerUpdatesConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = adresse_normal(user_input[CONF_URL])
            ssl = bool(user_input.get(CONF_SSL_PRUEFEN, True))
            fehler = await _pruefen(self.hass, url, user_input[CONF_SCHLUESSEL], ssl)
            if fehler is None:
                return self.async_create_entry(
                    title=NAME,
                    data={CONF_URL: url, CONF_SCHLUESSEL: user_input[CONF_SCHLUESSEL], CONF_SSL_PRUEFEN: ssl},
                )
            errors["base"] = fehler
        werte = {k: v for k, v in (user_input or {}).items() if k != CONF_SCHLUESSEL}
        return self.async_show_form(step_id="user", data_schema=_zugang_schema(werte), errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        eintrag = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            fehler = await _pruefen(
                self.hass,
                eintrag.data[CONF_URL],
                user_input[CONF_SCHLUESSEL],
                bool(eintrag.data.get(CONF_SSL_PRUEFEN, True)),
            )
            if fehler is None:
                return self.async_update_reload_and_abort(
                    eintrag, data_updates={CONF_SCHLUESSEL: user_input[CONF_SCHLUESSEL]}
                )
            errors["base"] = fehler
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_SCHLUESSEL): _PASSWORT}),
            description_placeholders={"url": eintrag.data[CONF_URL]},
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        eintrag = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            url = adresse_normal(user_input[CONF_URL])
            ssl = bool(user_input.get(CONF_SSL_PRUEFEN, True))
            schluessel = str(user_input.get(CONF_SCHLUESSEL) or "") or eintrag.data[CONF_SCHLUESSEL]
            fehler = await _pruefen(self.hass, url, schluessel, ssl)
            if fehler is None:
                return self.async_update_reload_and_abort(
                    eintrag, data_updates={CONF_URL: url, CONF_SCHLUESSEL: schluessel, CONF_SSL_PRUEFEN: ssl}
                )
            errors["base"] = fehler
        werte = {**eintrag.data, **{k: v for k, v in (user_input or {}).items() if k != CONF_SCHLUESSEL}}
        schema = _zugang_schema(werte, mit_schluessel=False).extend({vol.Optional(CONF_SCHLUESSEL): _PASSWORT})
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PortainerUpdatesOptionsFlow()


class PortainerUpdatesOptionsFlow(OptionsFlow):
    def __init__(self) -> None:
        self._optionen: dict[str, Any] | None = None
        self._app_id: str | None = None

    @property
    def _opt(self) -> dict[str, Any]:
        if self._optionen is None:
            self._optionen = dict(self.config_entry.options)
            self._optionen[OPT_APPS] = {k: dict(v) for k, v in (self._optionen.get(OPT_APPS) or {}).items()}
        return self._optionen

    def _apps(self) -> dict[str, dict[str, Any]]:
        """Apps aus dem letzten Abgleich – dazu in Portainer gestoppte Stacks, die dort (noch) fehlen."""
        kern = getattr(self.config_entry, "runtime_data", None)
        daten = getattr(kern, "data", None) or {}
        apps = dict(daten.get("apps") or {})
        zustand = getattr(kern, "zustand", None)
        for app_id, e in ((getattr(zustand, "data", None) or {}).get("einheiten") or {}).items():
            apps.setdefault(
                app_id,
                {
                    "name": e.get("name"),
                    "stack": e.get("stack"),
                    "container": e.get("haupt"),
                    "container_namen": [c.get("name") for c in e.get("container") or []],
                },
            )
        return apps

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["allgemein", "app_waehlen", "dsm", "speichern"])

    async def async_step_speichern(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(data=self._opt)

    async def async_step_allgemein(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._opt[OPT_PORTAINER_MIN] = int(user_input[OPT_PORTAINER_MIN])
            self._opt[OPT_GITHUB_STD] = int(user_input[OPT_GITHUB_STD])
            self._opt[OPT_SELBST_STARTEN_MIN] = int(
                user_input.get(OPT_SELBST_STARTEN_MIN, STANDARD_SELBST_STARTEN_MIN)
            )
            return await self.async_step_init()
        schema = vol.Schema(
            {
                vol.Required(
                    OPT_PORTAINER_MIN, default=self._opt.get(OPT_PORTAINER_MIN, STANDARD_PORTAINER_MIN)
                ): NumberSelector(
                    NumberSelectorConfig(min=5, max=240, step=5, unit_of_measurement="min", mode=NumberSelectorMode.BOX)
                ),
                vol.Required(
                    OPT_GITHUB_STD, default=self._opt.get(OPT_GITHUB_STD, STANDARD_GITHUB_STD)
                ): NumberSelector(
                    NumberSelectorConfig(min=1, max=48, step=1, unit_of_measurement="h", mode=NumberSelectorMode.BOX)
                ),
                vol.Required(
                    OPT_SELBST_STARTEN_MIN,
                    default=self._opt.get(OPT_SELBST_STARTEN_MIN, STANDARD_SELBST_STARTEN_MIN),
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=240, step=1, unit_of_measurement="min", mode=NumberSelectorMode.BOX)
                ),
            }
        )
        return self.async_show_form(step_id="allgemein", data_schema=schema)

    async def async_step_app_waehlen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        apps = self._apps()
        if not apps:
            return self.async_abort(reason="keine_apps")
        if user_input is not None:
            self._app_id = user_input["app"]
            return await self.async_step_app()
        optionen = [
            SelectOptionDict(
                value=app_id,
                label=f"{app['name']} ({app.get('stack') or app.get('container')})"
                + (" – ausgeblendet" if app.get("ausgeblendet") else "")
                + (" – darf gestoppt sein" if (self._opt[OPT_APPS].get(app_id) or {}).get(APP_GESTOPPT_OK) else ""),
            )
            for app_id, app in sorted(apps.items(), key=lambda e: str(e[1].get("name")).lower())
        ]
        schema = vol.Schema(
            {
                vol.Required("app"): SelectSelector(
                    SelectSelectorConfig(options=optionen, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="app_waehlen", data_schema=schema)

    async def async_step_app(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        app_id = self._app_id or ""
        app = self._apps().get(app_id) or {}
        alt = self._opt[OPT_APPS].get(app_id, {})
        errors: dict[str, str] = {}
        if user_input is not None:
            repo_text = str(user_input.get("repo") or "").strip()
            repo = repo_normal(repo_text)
            if repo_text and repo is None:
                errors["repo"] = "repo_ungueltig"
            else:
                neu = {
                    "name": str(user_input.get("name") or "").strip(),
                    "repo": repo or "",
                    "haupt": str(user_input.get("haupt") or ""),
                    "hinweis": str(user_input.get("hinweis") or "").strip(),
                    APP_GESTOPPT_OK: bool(user_input.get(APP_GESTOPPT_OK)),
                    "aus": bool(user_input.get("aus")),
                }
                neu = {k: v for k, v in neu.items() if v}
                if neu:
                    self._opt[OPT_APPS][app_id] = neu
                else:
                    self._opt[OPT_APPS].pop(app_id, None)
                return await self.async_step_init()

        def vorschlag(wert: Any) -> dict[str, Any]:
            return {"suggested_value": wert} if wert else {}

        container = [SelectOptionDict(value=n, label=n) for n in app.get("container_namen") or []]
        felder: dict[Any, Any] = {
            vol.Optional("name", description=vorschlag(alt.get("name"))): TextSelector(),
            vol.Optional("repo", description=vorschlag(alt.get("repo"))): TextSelector(),
        }
        if len(container) > 1:
            felder[vol.Optional("haupt", description=vorschlag(alt.get("haupt") or app.get("container")))] = (
                SelectSelector(SelectSelectorConfig(options=container, mode=SelectSelectorMode.DROPDOWN))
            )
        felder[vol.Optional("hinweis", description=vorschlag(alt.get("hinweis")))] = TextSelector(
            TextSelectorConfig(multiline=True)
        )
        felder[vol.Optional(APP_GESTOPPT_OK, default=bool(alt.get(APP_GESTOPPT_OK)))] = BooleanSelector()
        felder[vol.Optional("aus", default=bool(alt.get("aus")))] = BooleanSelector()
        return self.async_show_form(
            step_id="app",
            data_schema=vol.Schema(felder),
            errors=errors,
            description_placeholders={
                "app": str(app.get("name") or app_id),
                "image": str(app.get("image") or "–"),
                "repo": str(app.get("repo") or "keins gefunden"),
                "quelle": {
                    "label": "aus dem Image",
                    "tabelle": "aus der eingebauten Liste",
                    "ghcr": "aus der Image-Adresse",
                    "option": "von dir eingetragen",
                }.get(str(app.get("repo_quelle")), "–"),
            },
        )

    async def async_step_dsm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Zugang zur DSM für den Snapshot vor einem Update – wird nach erfolgreicher Anmeldung sofort gespeichert."""
        daten = dict(self.config_entry.data)
        errors: dict[str, str] = {}
        details = ""
        if user_input is not None:
            if user_input.get("entfernen"):
                neu = {k: v for k, v in daten.items() if not k.startswith("dsm_")}
                self.hass.config_entries.async_update_entry(self.config_entry, data=neu)
                return self.async_create_entry(data=self._opt)
            url = dsm_adresse(user_input[CONF_DSM_URL])
            benutzer = str(user_input[CONF_DSM_BENUTZER]).strip()
            gleich = url == daten.get(CONF_DSM_URL) and benutzer == daten.get(CONF_DSM_BENUTZER)
            passwort = str(user_input.get(CONF_DSM_PASSWORT) or "") or (daten.get(CONF_DSM_PASSWORT) if gleich else "")
            code = str(user_input.get("code") or "").strip() or None
            ssl = bool(user_input.get(CONF_DSM_SSL, False))
            if not passwort:
                errors[CONF_DSM_PASSWORT] = "passwort_fehlt"
            else:
                api = DsmApi(
                    async_get_clientsession(self.hass, verify_ssl=ssl),
                    url,
                    benutzer,
                    passwort,
                    None if code or not gleich else daten.get(CONF_DSM_GERAET),
                )
                try:
                    geraet = await api.anmelden(code)
                    try:
                        await api.snapshot_verfuegbar()
                    finally:
                        await api.abmelden()
                except DsmAnmeldungFehler as err:
                    feld, schluessel = _DSM_FEHLER_FELD.get(
                        err.code or 0, ("base", _DSM_FEHLER_SCHLUESSEL.get(err.code or 0, "dsm_anmeldung"))
                    )
                    errors[feld] = schluessel
                    details = str(err)
                except DsmFehler as err:
                    errors["base"] = "dsm_fehler"
                    details = str(err)
                else:
                    neu = {
                        **daten,
                        CONF_DSM_URL: url,
                        CONF_DSM_BENUTZER: benutzer,
                        CONF_DSM_PASSWORT: passwort,
                        CONF_DSM_GERAET: geraet,
                        CONF_DSM_SSL: ssl,
                    }
                    self.hass.config_entries.async_update_entry(self.config_entry, data=neu)
                    return self.async_create_entry(data=self._opt)
        werte = {**daten, **{k: v for k, v in (user_input or {}).items() if k not in (CONF_DSM_PASSWORT, "code")}}
        felder: dict[Any, Any] = {
            vol.Required(CONF_DSM_URL, default=werte.get(CONF_DSM_URL) or STANDARD_DSM_URL): TextSelector(
                TextSelectorConfig(type=TextSelectorType.URL)
            ),
            vol.Required(CONF_DSM_BENUTZER, default=werte.get(CONF_DSM_BENUTZER) or ""): TextSelector(
                TextSelectorConfig(autocomplete="username")
            ),
            vol.Optional(CONF_DSM_PASSWORT): _PASSWORT,
            vol.Optional("code"): TextSelector(TextSelectorConfig(autocomplete="one-time-code")),
            vol.Required(CONF_DSM_SSL, default=bool(werte.get(CONF_DSM_SSL, False))): BooleanSelector(),
        }
        if daten.get(CONF_DSM_URL):
            felder[vol.Optional("entfernen", default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id="dsm",
            data_schema=vol.Schema(felder),
            errors=errors,
            description_placeholders={
                "stand": (
                    f"Eingerichtet für {daten.get(CONF_DSM_BENUTZER)} an {daten.get(CONF_DSM_URL)}"
                    + (" (mit Gerätefreigabe)." if daten.get(CONF_DSM_GERAET) else ".")
                    if daten.get(CONF_DSM_URL)
                    else "Noch nicht eingerichtet."
                ),
                "details": details or "–",
            },
        )
