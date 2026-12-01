"""Einrichtung, neue Anmeldung, Neukonfiguration und Optionen (mit Attrappen)."""

from __future__ import annotations

from aiohttp_attrappe import Antwort, ClientConnectionError
from ha_attrappe import ConfigEntry, FakeHass
from nas import SCHLUESSEL, URL, Nas
from portainer_updates.config_flow import PortainerUpdatesConfigFlow, PortainerUpdatesOptionsFlow
from portainer_updates.const import CONF_SCHLUESSEL, CONF_SSL_PRUEFEN, CONF_URL
from test_kern import kern_bauen


def ablauf(nas: Nas) -> PortainerUpdatesConfigFlow:
    flow = PortainerUpdatesConfigFlow()
    flow.hass = FakeHass(nas.sitzung)
    return flow


async def test_einrichtung() -> None:
    flow = ablauf(Nas())
    form = await flow.async_step_user()
    assert form["type"] == "form" and form["errors"] == {}
    assert form["data_schema"].felder == [CONF_URL, CONF_SCHLUESSEL, CONF_SSL_PRUEFEN]
    ergebnis = await flow.async_step_user(
        {CONF_URL: "192.168.178.2:9000/", CONF_SCHLUESSEL: SCHLUESSEL, CONF_SSL_PRUEFEN: True}
    )
    assert ergebnis["type"] == "create_entry"
    assert ergebnis["data"] == {CONF_URL: URL, CONF_SCHLUESSEL: SCHLUESSEL, CONF_SSL_PRUEFEN: True}


async def test_einrichtung_fehler() -> None:
    nas = Nas()
    flow = ablauf(nas)
    eingabe = {CONF_URL: URL, CONF_SCHLUESSEL: "falsch", CONF_SSL_PRUEFEN: True}
    assert (await flow.async_step_user(eingabe))["errors"] == {"base": "anmeldung"}
    nas.sitzung.antworten["/api/endpoints"] = Antwort(200, [{"Id": 9, "Type": 5}])
    assert (await flow.async_step_user({**eingabe, CONF_SCHLUESSEL: SCHLUESSEL}))["errors"] == {
        "base": "keine_umgebung"
    }
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    form = await flow.async_step_user({**eingabe, CONF_SCHLUESSEL: SCHLUESSEL})
    assert form["errors"] == {"base": "keine_verbindung"}
    # der eingegebene Schlüssel wird nicht wieder vorausgefüllt
    assert SCHLUESSEL not in repr(form)


async def test_neue_anmeldung_und_neukonfiguration() -> None:
    flow = ablauf(Nas())
    flow.eintrag = ConfigEntry({CONF_URL: URL, CONF_SCHLUESSEL: "alt", CONF_SSL_PRUEFEN: True})
    form = await flow.async_step_reauth(flow.eintrag.data)
    assert form["step_id"] == "reauth_confirm" and form["description_placeholders"] == {"url": URL}
    assert (await flow.async_step_reauth_confirm({CONF_SCHLUESSEL: "immer-noch-falsch"}))["errors"] == {
        "base": "anmeldung"
    }
    assert (await flow.async_step_reauth_confirm({CONF_SCHLUESSEL: SCHLUESSEL}))["type"] == "abort"
    assert flow.eintrag.data[CONF_SCHLUESSEL] == SCHLUESSEL

    # Neukonfiguration ohne neuen Schlüssel behält den bisherigen
    form = await flow.async_step_reconfigure()
    assert form["step_id"] == "reconfigure"
    ergebnis = await flow.async_step_reconfigure({CONF_URL: "http://192.168.178.2:9000/", CONF_SSL_PRUEFEN: False})
    assert ergebnis["type"] == "abort"
    assert flow.eintrag.data == {CONF_URL: URL, CONF_SCHLUESSEL: SCHLUESSEL, CONF_SSL_PRUEFEN: False}


async def test_optionen() -> None:
    nas = Nas()
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    flow = PortainerUpdatesOptionsFlow()
    flow.hass = hass
    flow.config_entry = eintrag

    menue = await flow.async_step_init()
    assert menue["type"] == "menu" and menue["menu_options"] == ["allgemein", "app_waehlen", "speichern"]

    auswahl = await flow.async_step_app_waehlen()
    werte = [
        o["value"]
        for o in auswahl["data_schema"].schema[next(iter(auswahl["data_schema"].schema))].config.werte["options"]
    ]
    assert werte == ["2_dawarich", "2_eigenbau", "2_mealie", "2_paperlessngx", "2_portainer"]

    form = await flow.async_step_app_waehlen({"app": "2_eigenbau"})
    assert form["step_id"] == "app" and form["description_placeholders"]["repo"] == "keins gefunden"
    assert "haupt" not in form["data_schema"].felder  # nur ein Container im Stack

    fehler = await flow.async_step_app({"repo": "kein repo"})
    assert fehler["errors"] == {"repo": "repo_ungueltig"}
    menue = await flow.async_step_app(
        {"repo": "https://github.com/ich/werkzeug", "hinweis": " Vorher sichern ", "name": "", "aus": False}
    )
    assert menue["type"] == "menu"

    form = await flow.async_step_app_waehlen({"app": "2_paperlessngx"})
    assert "haupt" in form["data_schema"].felder
    await flow.async_step_app({"aus": True})

    await flow.async_step_allgemein({"portainer_minuten": 30, "github_stunden": 12})
    ende = await flow.async_step_speichern()
    assert ende["type"] == "create_entry"
    assert ende["data"] == {
        "portainer_minuten": 30,
        "github_stunden": 12,
        "apps": {
            "2_eigenbau": {"repo": "ich/werkzeug", "hinweis": "Vorher sichern"},
            "2_paperlessngx": {"aus": True},
        },
    }
