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
    assert menue["type"] == "menu" and menue["menu_options"] == ["allgemein", "app_waehlen", "dsm", "speichern"]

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

    form = await flow.async_step_allgemein()
    assert form["data_schema"].felder == ["portainer_minuten", "github_stunden", "selbst_starten_minuten"]
    await flow.async_step_allgemein({"portainer_minuten": 30, "github_stunden": 12, "selbst_starten_minuten": 10})
    ende = await flow.async_step_speichern()
    assert ende["type"] == "create_entry"
    assert ende["data"] == {
        "portainer_minuten": 30,
        "github_stunden": 12,
        "selbst_starten_minuten": 10,
        "apps": {
            "2_eigenbau": {"repo": "ich/werkzeug", "hinweis": "Vorher sichern"},
            "2_paperlessngx": {"aus": True},
        },
    }


def dsm_antworten(nas: Nas, snapshot_paket: bool = True) -> list[dict]:
    """DSM mit 2-Faktor-Anmeldung: Code 123456 oder Gerätefreigabe did-1; merkt sich die Anmeldungen."""
    anmeldungen: list[dict] = []

    def info(anfrage: dict) -> Antwort:
        name = anfrage["data"]["query"]
        bekannt = name == "SYNO.API.Auth" or (snapshot_paket and name == "SYNO.Core.Share.Snapshot")
        daten = {name: {"path": "entry.cgi", "maxVersion": 7}} if bekannt else {}
        return Antwort(200, {"success": True, "data": daten})

    def entry(anfrage: dict) -> Antwort:
        daten = anfrage["data"]
        if daten.get("method") != "login":
            return Antwort(200, {"success": True})
        anmeldungen.append(daten)
        if daten["account"] == "gesperrt":
            return Antwort(200, {"success": False, "error": {"code": 407}})
        if daten["passwd"] != "richtig":
            return Antwort(200, {"success": False, "error": {"code": 400}})
        if daten.get("otp_code") == "123456" or daten.get("device_id") == "did-1":
            return Antwort(200, {"success": True, "data": {"sid": "s", "synotoken": "t", "did": "did-1"}})
        return Antwort(200, {"success": False, "error": {"code": 404 if daten.get("otp_code") else 403}})

    nas.sitzung.antworten["POST /webapi/query.cgi"] = info
    nas.sitzung.antworten["POST /webapi/entry.cgi"] = entry
    return anmeldungen


async def test_dsm_zugang() -> None:
    nas = Nas()
    anmeldungen = dsm_antworten(nas)
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    flow = PortainerUpdatesOptionsFlow()
    flow.hass = hass
    flow.config_entry = eintrag

    form = await flow.async_step_dsm()
    assert form["step_id"] == "dsm" and "entfernen" not in form["data_schema"].felder
    assert form["description_placeholders"]["stand"] == "Noch nicht eingerichtet."
    eingabe = {"dsm_url": "192.168.178.2:7106", "dsm_benutzer": "admin", "dsm_ssl": False}

    assert (await flow.async_step_dsm(eingabe))["errors"] == {"dsm_passwort": "passwort_fehlt"}
    assert anmeldungen == []  # ohne Passwort kein Versuch
    form = await flow.async_step_dsm({**eingabe, "dsm_passwort": "falsch"})
    assert form["errors"] == {"base": "dsm_zugang"}
    form = await flow.async_step_dsm({**eingabe, "dsm_passwort": "richtig"})
    assert form["errors"] == {"code": "code_noetig"}
    assert form["description_placeholders"]["details"] == "die DSM verlangt den 2-Faktor-Code"
    form = await flow.async_step_dsm({**eingabe, "dsm_passwort": "richtig", "code": "000000"})
    assert form["errors"] == {"code": "code_falsch"}
    assert "richtig" not in repr(form)  # Passwort nicht wieder vorausgefüllt
    assert len(anmeldungen) == 3  # je Absenden genau eine Anmeldung

    ende = await flow.async_step_dsm({**eingabe, "dsm_passwort": "richtig", "code": " 123456 "})
    assert ende["type"] == "create_entry"
    assert anmeldungen[-1]["otp_code"] == "123456" and anmeldungen[-1]["enable_device_token"] == "yes"
    assert {k: v for k, v in eintrag.data.items() if k.startswith("dsm_")} == {
        "dsm_url": "https://192.168.178.2:7106",
        "dsm_benutzer": "admin",
        "dsm_passwort": "richtig",
        "dsm_geraet": "did-1",
        "dsm_ssl": False,
    }
    assert kern.dsm_bereit

    # erneut öffnen: ohne Passwort und Code – gespeichertes Passwort und Gerätefreigabe genügen
    form = await flow.async_step_dsm()
    assert "mit Gerätefreigabe" in form["description_placeholders"]["stand"]
    assert "entfernen" in form["data_schema"].felder
    ende = await flow.async_step_dsm({**eingabe, "dsm_url": "https://192.168.178.2:7106"})
    assert ende["type"] == "create_entry" and anmeldungen[-1]["device_id"] == "did-1"

    # anderer Benutzer: gespeichertes Passwort gilt nicht
    assert (await flow.async_step_dsm({**eingabe, "dsm_benutzer": "gesperrt"}))["errors"] == {
        "dsm_passwort": "passwort_fehlt"
    }
    form = await flow.async_step_dsm({**eingabe, "dsm_benutzer": "gesperrt", "dsm_passwort": "x"})
    assert form["errors"] == {"base": "dsm_gesperrt"}

    # entfernen
    ende = await flow.async_step_dsm({**eingabe, "entfernen": True})
    assert ende["type"] == "create_entry" and not any(k.startswith("dsm_") for k in eintrag.data)
    assert eintrag.data[CONF_URL] == URL and not kern.dsm_bereit


async def test_dsm_ohne_snapshot_paket() -> None:
    nas = Nas()
    dsm_antworten(nas, snapshot_paket=False)
    hass, eintrag, kern = kern_bauen(nas)
    flow = PortainerUpdatesOptionsFlow()
    flow.hass = hass
    flow.config_entry = eintrag
    form = await flow.async_step_dsm(
        {"dsm_url": "https://nas:7106", "dsm_benutzer": "admin", "dsm_passwort": "richtig", "code": "123456"}
    )
    assert form["errors"] == {"base": "dsm_fehler"}
    assert "Snapshot Replication" in form["description_placeholders"]["details"]
    assert not any(k.startswith("dsm_") for k in eintrag.data)
