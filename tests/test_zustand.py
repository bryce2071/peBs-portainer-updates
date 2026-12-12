"""Läuft alles? – Prüfen, Starten von Hand und selbst starten (Portainer, DSM und Home Assistant als Attrappen)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from aiohttp_attrappe import Antwort, ClientConnectionError
from ha_attrappe import UHR, HomeAssistantError
from nas import Nas, container
from portainer_updates import binary_sensor, button, logik, sensor, switch
from portainer_updates.const import (
    CONF_DSM_BENUTZER,
    CONF_DSM_GERAET,
    CONF_DSM_PASSWORT,
    CONF_DSM_URL,
    DOMAIN,
    OPT_APPS,
    OPT_SELBST_STARTEN_MIN,
)
from portainer_updates.zustand import HAND, SELBST, ZustandKern
from test_kern import ALLE, kern_bauen

# ---------------------------------------------------------------- Attrappen


class Speicher:
    def __init__(self, daten: dict[str, Any] | None = None) -> None:
        self.daten = daten

    async def async_load(self) -> dict[str, Any] | None:
        return self.daten

    async def async_save(self, daten: dict[str, Any]) -> None:
        self.daten = dict(daten)


def nas_mit_ids() -> Nas:
    nas = Nas()
    for c in nas.container:
        c["Id"] = "id-" + c["Names"][0].lstrip("/")
    return nas


def beenden(nas: Nas, projekt: str, status: str = "Exited (0) 2 hours ago") -> None:
    for c in nas.container:
        if c["Labels"].get("com.docker.compose.project") == projekt:
            c["State"], c["Status"] = "exited", status


def starten_erlauben(nas: Nas, danach: dict[str, tuple[str, str]] | None = None) -> list[str]:
    """POST …/containers/<id>/start und …/stacks/<id>/start wie bei Portainer; ``danach``: Zustand nach dem Start."""
    gestartet: list[str] = []

    def start(anfrage: dict[str, Any]) -> Antwort:
        teile = anfrage["url"].split("/")
        if "stacks" in teile:
            stack_id = int(teile[-2])
            gestartet.append(f"stack {stack_id} {anfrage['params']}")
            for s in nas.stacks:
                if s["Id"] == stack_id:
                    s["Status"] = 1
                    neu = container(s["Name"], "freshrss/freshrss:1.31.0", s["Name"], s["Name"])
                    neu["Id"] = f"id-{s['Name']}"
                    nas.container.append(neu)
            return Antwort(200, {"Id": stack_id})
        cid = teile[-2]
        gestartet.append(cid)
        for c in nas.container:
            if c.get("Id") == cid:
                c["State"], c["Status"] = (danach or {}).get(cid, ("running", "Up 1 second"))
        return Antwort(204, roh="")

    nas.sitzung.antworten["POST /start"] = start
    return gestartet


async def schnell(sekunden: float) -> None:
    UHR.vor(seconds=sekunden)
    await asyncio.sleep(0)


def zustand_bauen(
    nas: Nas, optionen: dict[str, Any] | None = None, dsm: bool = False, speicher: Speicher | None = None
) -> tuple[Any, Any, Any, ZustandKern, Speicher]:
    hass, eintrag, kern = kern_bauen(nas, optionen)
    if dsm:
        eintrag.data.update(
            {
                CONF_DSM_URL: "https://192.168.178.2:7106",
                CONF_DSM_BENUTZER: "admin",
                CONF_DSM_PASSWORT: "richtig",
                CONF_DSM_GERAET: "did-1",
            }
        )
    speicher = speicher or Speicher()
    z = ZustandKern(hass, eintrag, kern, speicher)
    z.schlafen = schnell
    kern.zustand = z
    return hass, eintrag, kern, z, speicher


def posts(nas: Nas) -> list[str]:
    return [a["url"].split("/api/")[-1] for a in nas.sitzung.anfragen if a.get("methode") == "POST" and "/api/" in a["url"]]


# ---------------------------------------------------------------- reine Logik


def eintraege(*container_daten: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"umgebung": {"id": 2, "name": "local"}, "daten": c} for c in container_daten]


def c_mit(name: str, image: str, projekt: str | None, zustand: str, status: str, **labels: str) -> dict[str, Any]:
    daten = container(name, image, projekt, name, **labels)
    daten.update(Id=f"id-{name}", State=zustand, Status=status)
    return daten


def test_einheiten_laufen_und_reihenfolge() -> None:
    nas = nas_mit_ids()
    einheiten = logik.einheiten_bilden(eintraege(*nas.container), nas.stacks)
    assert sorted(einheiten) == ALLE
    assert all(e["zustand"] == "laeuft" and not e["startbar"] for e in einheiten.values())
    assert einheiten["2_paperlessngx"]["name"] == "Paperless-ngx" and einheiten["2_paperlessngx"]["stack_id"] == 7

    beenden(nas, "paperlessngx")
    e = logik.einheiten_bilden(eintraege(*nas.container), nas.stacks)["2_paperlessngx"]
    assert e["zustand"] == "beendet" and e["startbar"]
    # Datenbank zuerst, die App zuletzt
    assert [c["name"] for c in e["zu_starten"]] == ["paperlessngx-db-1", "paperlessngx-webserver-1"]
    assert e["grund"] == "paperlessngx-db-1 und paperlessngx-webserver-1 beendet"


def test_einmalige_aufgabe_datenbank_und_hilfscontainer() -> None:
    laeuft = ("running", "Up 1 hour")
    app = c_mit("immich_server", "ghcr.io/immich-app/immich-server:v3.4.2", "immich", *laeuft)
    migration = c_mit("immich_migration", "ghcr.io/immich-app/immich-server:v3.4.2", "immich", "exited", "Exited (0) 1 hour ago")
    db = c_mit("immich_postgres", "postgres:16", "immich", "exited", "Exited (0) 5 minutes ago")
    redis = c_mit("immich_redis", "redis:8", "immich", "exited", "Exited (137) 5 minutes ago")
    updater = c_mit("pebs-portainer-updater-1a2b", "portainer/portainer-updater:2.33.3", None, "exited", "Exited (0)")
    updater["Labels"]["pebs.portainer-updates.helfer"] = "true"
    werkzeug = c_mit("volcheck_tmp3", "ghcr.io/mealie-recipes/mealie:v3.32.0", None, "created", "Created")

    # sauber beendete Migration, während die App läuft: zählt nicht
    einheiten = logik.einheiten_bilden(eintraege(app, migration, updater, werkzeug))
    assert list(einheiten) == ["2_immich"] and einheiten["2_immich"]["zustand"] == "laeuft"

    # Datenbank und Redis müssen laufen – auch mit Exit-Code 0
    e = logik.einheiten_bilden(eintraege(app, migration, db, redis))["2_immich"]
    assert e["zustand"] == "teilweise" and e["startbar"]
    assert [c["name"] for c in e["zu_starten"]] == ["immich_postgres", "immich_redis"]
    assert e["grund"] == "immich_postgres beendet · immich_redis beendet (Code 137)"

    # ständig neu gestartet: Starten hilft nicht
    schleife = c_mit("immich_server", "ghcr.io/immich-app/immich-server:v3.4.2", "immich", "restarting", "Restarting (1)")
    e = logik.einheiten_bilden(eintraege(schleife))["2_immich"]
    assert e["zustand"] == "startet_neu" and not e["startbar"] and e["grund"] == "immich_server startet ständig neu"


def test_gestoppte_stacks_und_optionen() -> None:
    nas = nas_mit_ids()
    stacks = [*nas.stacks, {"Id": 9, "Name": "freshrss", "EndpointId": 2, "Status": 2}]
    einheiten = logik.einheiten_bilden(eintraege(*nas.container), stacks, namen={"2_freshrss": "FreshRSS (alt)"})
    fresh = einheiten["2_freshrss"]
    assert fresh["zustand"] == "gestoppt" and fresh["startbar"] and fresh["stack_id"] == 9
    assert fresh["name"] == "FreshRSS (alt)" and fresh["grund"] == "in Portainer gestoppt"
    # ohne bekannten Namen: aus dem Stack-Namen
    assert logik.einheiten_bilden([], stacks)["2_freshrss"]["name"] == "FreshRSS"

    optionen = {"2_freshrss": {"gestoppt_ok": True}, "2_mealie": {"aus": True}}
    einheiten = logik.einheiten_bilden(eintraege(*nas.container), stacks, optionen)
    assert einheiten["2_freshrss"]["ueberwacht"] is False and "2_mealie" not in einheiten


def test_dsm_portainer_und_meldungen() -> None:
    liste = [
        {"name": "Mealie", "image": "ghcr.io/mealie-recipes/mealie:v3.32.0", "status": "running"},
        {"name": "portainer-neu", "image": "portainer/portainer-ce:2.45.5", "status": "stopped"},
    ]
    assert logik.dsm_portainer(liste)["name"] == "portainer-neu"  # über das Image
    assert logik.dsm_portainer(liste, "Mealie")["name"] == "Mealie"  # über den Namen
    assert logik.dsm_laeuft(liste[1]) is False and logik.dsm_laeuft({"State": {"Running": True}}) is True
    assert logik.dsm_laeuft({}) is None

    status, meldung = logik.start_meldung([{"name": "Mealie", "ok": True}, {"name": "Immich", "ok": True}])
    assert (status, meldung) == ("erfolgreich", "Mealie und Immich laufen wieder.")
    status, meldung = logik.start_meldung(
        [{"name": "Mealie", "ok": True}, {"name": "Immich", "ok": False, "text": "immich_server beendet (Code 1)."}]
    )
    assert status == "teilweise" and meldung == "Mealie läuft wieder. Immich: immich_server beendet (Code 1)."
    assert logik.start_meldung([{"name": "A", "ok": False}])[0] == "fehlgeschlagen"
    assert logik.exit_code("Exited (137) 2 hours ago") == 137 and logik.exit_code("Up 3 hours") is None


# ---------------------------------------------------------------- Prüfen und selbst starten


async def test_alles_laeuft() -> None:
    nas = nas_mit_ids()
    _, _, _, z, speicher = zustand_bauen(nas)
    await z.async_refresh()
    assert z.data["status"] == "ok" and z.data["erreichbar"] and z.data["nicht_gestartet"] == 0
    assert sorted(z.data["einheiten"]) == ALLE
    assert speicher.daten["portainer_name"] == "portainer"  # gemerkt für den Start über die DSM


async def test_selbst_starten_nach_15_minuten() -> None:
    nas = nas_mit_ids()
    beenden(nas, "paperlessngx")
    gestartet = starten_erlauben(nas)
    hass, _, kern, z, speicher = zustand_bauen(nas)
    beginn = UHR.jetzt
    await z.async_refresh()
    e = z.data["einheiten"]["2_paperlessngx"]
    assert e["zustand"] == "beendet" and e["selbst"] and z.data["nicht_gestartet"] == 1
    assert e["seit"] == beginn.isoformat() and e["naechster_versuch"] == (beginn + timedelta(minutes=15)).isoformat()

    UHR.vor(minutes=14)
    await z.async_refresh()
    assert not gestartet and not z.start_aktiv

    UHR.vor(minutes=1)
    await z.async_refresh()
    assert z.start_aktiv and z.start_laeuft["ausloeser"] == SELBST
    await z._aufgabe
    assert gestartet == ["id-paperlessngx-db-1", "id-paperlessngx-webserver-1"]
    lauf = z.letzter_start
    assert lauf["status"] == "erfolgreich" and lauf["meldung"] == "Paperless-ngx läuft wieder."
    assert lauf["apps"] == [{"id": "2_paperlessngx", "name": "Paperless-ngx", "ok": True, "text": "läuft wieder"}]
    assert z.start_laeuft is None and z.data["nicht_gestartet"] == 0
    assert speicher.daten["letzter_start"]["status"] == "erfolgreich"
    art, daten = hass.bus.ereignisse[-1]
    assert art == "portainer_updates_gestartet" and daten["ausloeser"] == "selbst" and daten["status"] == "erfolgreich"
    # die Update-Entitäten haben den neuen Zustand (Abgleich nachgezogen)
    assert kern.data["apps"]["2_paperlessngx"]["zustand"] == "running"
    assert z.letzter_start_sichtbar() is lauf
    UHR.vor(hours=25)
    assert z.letzter_start_sichtbar() is None  # nach 24 Stunden nicht mehr in der Karte


async def test_flatternde_app_hoechstens_dreimal() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie")
    gestartet = starten_erlauben(nas, {"id-mealie": ("exited", "Exited (1) 1 second ago")})
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    for versuch in (1, 2, 3):
        UHR.vor(minutes=15)
        await z.async_refresh()
        assert z.start_aktiv, versuch
        await z._aufgabe
        assert z.letzter_start["status"] == "fehlgeschlagen"
        assert "beendet (Code 1)" in z.letzter_start["apps"][0]["text"]
    assert len(gestartet) == 3
    UHR.vor(minutes=30)
    await z.async_refresh()
    assert len(gestartet) == 3 and not z.start_aktiv  # aufgegeben, bis die App wieder lief
    e = z.data["einheiten"]["2_mealie"]
    assert e["aufgegeben"] and e["versuche"] == 3 and e["naechster_versuch"] is None

    # von Hand geht es weiterhin
    nas.sitzung.antworten.pop("POST /start")
    gestartet = starten_erlauben(nas)
    assert await z.async_starten(warten=True)
    assert gestartet == ["id-mealie"] and z.letzter_start["ausloeser"] == HAND
    assert z.letzter_start["status"] == "erfolgreich"


async def test_kurz_gelaufen_zaehlt_als_derselbe_ausfall() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie")
    starten_erlauben(nas)
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    UHR.vor(minutes=15)
    await z.async_refresh()
    await z._aufgabe
    assert z._ausfall["2_mealie"]["versuche"] == 1
    UHR.vor(minutes=5)  # lief 5 Minuten, dann wieder weg
    beenden(nas, "mealie", "Exited (137) 1 second ago")
    await z.async_refresh()
    assert z._ausfall["2_mealie"]["versuche"] == 1  # zählt weiter
    assert z.data["einheiten"]["2_mealie"]["seit"] == UHR.jetzt.isoformat()
    # läuft es so lange wie die Ausfallzeit (mindestens 10 Minuten), beginnt ein neuer Ausfall bei null
    for c in nas.container:
        if c["Labels"].get("com.docker.compose.project") == "mealie":
            c["State"], c["Status"] = "running", "Up 1 second"
    await z.async_refresh()
    UHR.vor(minutes=15)
    await z.async_refresh()
    assert "2_mealie" not in z._ausfall


async def test_nicht_waehrend_update_und_ohne_automatik() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie")
    gestartet = starten_erlauben(nas)
    _, _, kern, z, speicher = zustand_bauen(nas)
    await z.async_refresh()
    kern.laeufe["2_dawarich"] = {"status": "laeuft", "aktion": "update"}
    UHR.vor(minutes=20)
    await z.async_refresh()
    assert not gestartet  # während eines Updates nicht
    with pytest.raises(HomeAssistantError, match="läuft gerade ein Update"):
        await z.async_starten("2_dawarich")
    del kern.laeufe["2_dawarich"]

    await z.async_automatik(False)
    assert speicher.daten["automatik"] is False
    await z.async_refresh()
    assert not gestartet and z.data["einheiten"]["2_mealie"]["naechster_versuch"] is None

    # nach einem Neustart von Home Assistant bleibt der Schalter aus
    _, _, _, z2, _ = zustand_bauen(nas, speicher=speicher)
    await z2.async_laden()
    assert z2.automatik is False

    # 0 Minuten = nie selbst starten
    _, _, _, z3, _ = zustand_bauen(nas, {OPT_SELBST_STARTEN_MIN: 0})
    await z3.async_refresh()
    UHR.vor(hours=2)
    await z3.async_refresh()
    assert not gestartet and z3.minuten == 0


async def test_gestoppter_stack_nur_von_hand() -> None:
    nas = nas_mit_ids()
    nas.stacks.append({"Id": 9, "Name": "freshrss", "EndpointId": 2, "Status": 2})
    gestartet = starten_erlauben(nas)
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    e = z.data["einheiten"]["2_freshrss"]
    assert e["zustand"] == "gestoppt" and not e["selbst"] and z.data["nicht_gestartet"] == 1
    UHR.vor(hours=1)
    await z.async_refresh()
    assert not gestartet  # in Portainer bewusst gestoppt → nicht von selbst

    assert await z.async_starten(warten=True)
    assert gestartet == ["stack 9 {'endpointId': '2'}"]
    assert z.letzter_start["status"] == "erfolgreich" and z.letzter_start["meldung"] == "FreshRSS läuft wieder."
    assert z.data["nicht_gestartet"] == 0
    # nichts mehr zu starten
    assert await z.async_starten() is False


async def test_darf_gestoppt_sein() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie")
    gestartet = starten_erlauben(nas)
    _, _, _, z, _ = zustand_bauen(nas, {OPT_APPS: {"2_mealie": {"gestoppt_ok": True}}})
    await z.async_refresh()
    assert z.data["nicht_gestartet"] == 0 and "2_mealie" not in z._ausfall
    UHR.vor(hours=1)
    await z.async_refresh()
    assert await z.async_starten() is False and not gestartet  # „alle“ lässt sie aus
    assert await z.async_starten("2_mealie", warten=True)  # ausdrücklich gewählt: ja
    assert gestartet == ["id-mealie"]


async def test_startfehler_von_portainer() -> None:
    nas = nas_mit_ids()
    beenden(nas, "paperlessngx")

    def start(anfrage: dict[str, Any]) -> Antwort:
        if anfrage["url"].endswith("id-paperlessngx-db-1/start"):
            return Antwort(500, {"message": "driver failed programming external connectivity"})
        return Antwort(204, roh="")

    nas.sitzung.antworten["POST /start"] = start
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    assert await z.async_starten(warten=True)
    app = z.letzter_start["apps"][0]
    assert app["ok"] is False and "paperlessngx-db-1: HTTP 500: driver failed" in app["text"]
    assert z.letzter_start["status"] == "fehlgeschlagen"


async def test_zweimal_gleichzeitig_geht_nicht() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie")
    starten_erlauben(nas)
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    assert await z.async_starten()
    with pytest.raises(HomeAssistantError, match="schon gestartet"):
        await z.async_starten()
    await z._aufgabe


# ---------------------------------------------------------------- Portainer antwortet nicht


def dsm_container_manager(nas: Nas, portainer_status: str = "stopped", anmeldung: bool = True) -> list[dict[str, Any]]:
    """DSM mit Container Manager: Anmeldung über die Gerätefreigabe; „start“ bringt Portainer zurück."""
    anfragen: list[dict[str, Any]] = []
    alt = nas.sitzung.antworten["/api/endpoints"]

    def info(anfrage: dict[str, Any]) -> Antwort:
        name = anfrage["data"]["query"]
        return Antwort(200, {"success": True, "data": {name: {"path": "entry.cgi", "maxVersion": 1}}})

    def entry(anfrage: dict[str, Any]) -> Antwort:
        daten = anfrage["data"]
        anfragen.append(daten)
        if daten.get("method") == "login":
            if not anmeldung:
                return Antwort(200, {"success": False, "error": {"code": 400}})
            assert daten.get("device_id") == "did-1"
            return Antwort(200, {"success": True, "data": {"sid": "s", "synotoken": "t", "did": "did-1"}})
        if daten.get("api") == "SYNO.Docker.Container" and daten.get("method") == "list":
            liste = [{"name": "portainer", "image": "portainer/portainer-ce:2.33.3", "status": portainer_status}]
            return Antwort(200, {"success": True, "data": {"containers": liste, "total": 1}})
        if daten.get("api") == "SYNO.Docker.Container" and daten.get("method") == "start":
            assert daten["name"] == "portainer"
            nas.sitzung.antworten["/api/endpoints"] = alt
            return Antwort(200, {"success": True})
        return Antwort(200, {"success": True})

    nas.sitzung.antworten["POST /webapi/query.cgi"] = info
    nas.sitzung.antworten["POST /webapi/entry.cgi"] = entry
    return anfragen


async def test_portainer_weg_start_ueber_dsm() -> None:
    nas = nas_mit_ids()
    anfragen = dsm_container_manager(nas)
    _, _, _, z, _ = zustand_bauen(nas, dsm=True)
    await z.async_refresh()  # einmal da: Name des Containers gemerkt
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    UHR.vor(minutes=1)
    weg = UHR.jetzt
    await z.async_refresh()
    assert z.data["erreichbar"] is True  # eine einzelne Zeitüberschreitung zählt noch nicht
    UHR.vor(minutes=1)
    await z.async_refresh()
    assert z.data["erreichbar"] is False and z.data["nicht_gestartet"] is None
    info = z.portainer_info()
    assert info["seit"] == weg.isoformat() and info["naechster_versuch"] == (weg + timedelta(minutes=15)).isoformat()
    assert info["dsm_bereit"] and info["container"] == "portainer"
    UHR.vor(minutes=14)
    await z.async_refresh()
    assert z.start_aktiv
    await z._aufgabe
    methoden = [(a.get("api"), a.get("method")) for a in anfragen]
    assert methoden == [
        ("SYNO.API.Auth", "login"),
        ("SYNO.Docker.Container", "list"),
        ("SYNO.Docker.Container", "start"),
        ("SYNO.API.Auth", "logout"),
    ]
    assert z.letzter_start["status"] == "erfolgreich" and z.letzter_start["meldung"] == "Portainer läuft wieder."
    assert z.data["erreichbar"] is True and z.portainer_info()["seit"] is None


async def test_portainer_laeuft_laut_dsm_antwortet_aber_nicht() -> None:
    nas = nas_mit_ids()
    anfragen = dsm_container_manager(nas, portainer_status="running")
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    _, _, _, z, _ = zustand_bauen(nas, dsm=True)
    await z.async_refresh()
    assert await z.async_starten(warten=True)
    assert not any(a.get("method") == "start" for a in anfragen)  # läuft schon – Starten hilft nicht
    assert "läuft laut DSM" in z.letzter_start["apps"][0]["text"] and z.letzter_start["status"] == "fehlgeschlagen"


async def test_portainer_weg_dsm_lehnt_ab() -> None:
    nas = nas_mit_ids()
    anfragen = dsm_container_manager(nas, anmeldung=False)
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    _, eintrag, _, z, _ = zustand_bauen(nas, dsm=True)
    await z.async_refresh()
    UHR.vor(minutes=15)
    await z.async_refresh()
    await z._aufgabe
    assert "lehnt die Anmeldung ab" in z.letzter_start["apps"][0]["text"]
    assert z.portainer_info()["dsm_gesperrt"] == "Benutzername oder Passwort falsch"
    UHR.vor(hours=1)
    await z.async_refresh()
    assert len([a for a in anfragen if a.get("method") == "login"]) == 1  # nicht selbst wiederholen
    # neue Anmeldung in den Optionen → wieder selbst versuchen
    eintrag.data[CONF_DSM_PASSWORT] = "neu"
    await z.async_refresh()
    assert z.portainer_info()["dsm_gesperrt"] is None and z.start_aktiv
    await z._aufgabe


async def test_portainer_weg_ohne_dsm() -> None:
    nas = nas_mit_ids()
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    UHR.vor(hours=1)
    await z.async_refresh()
    assert not z.start_aktiv and z.portainer_info()["naechster_versuch"] is None
    with pytest.raises(HomeAssistantError, match="Zugang zur DSM"):
        await z.async_starten()


async def test_schluessel_abgelehnt() -> None:
    nas = nas_mit_ids()
    _, _, _, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    nas.sitzung.antworten["/api/endpoints"] = Antwort(401, {"message": "Unauthorized"})
    await z.async_refresh()
    assert z.data["status"] == "anmeldung" and z.data["erreichbar"] and z.data["nicht_gestartet"] is None


# ---------------------------------------------------------------- Entitäten


async def test_entitaeten() -> None:
    nas = nas_mit_ids()
    beenden(nas, "mealie", "Exited (137) 3 minutes ago")
    starten_erlauben(nas)
    hass, eintrag, kern, z, speicher = zustand_bauen(nas)
    eintrag.runtime_data = kern
    hass.entitaeten.eintraege[("switch", DOMAIN, "e1_zustand_selbst_starten")] = "switch.pebs_automatisch_starten"
    await z.async_refresh()
    neu: list[Any] = []
    for plattform in (binary_sensor, sensor, button, switch):
        await plattform.async_setup_entry(hass, eintrag, neu.extend)
    erreichbar, nicht, knopf, schalter = neu
    for e in neu:
        e.hass = hass
    assert {e._attr_unique_id for e in neu} == {
        "e1_zustand_portainer_erreichbar",
        "e1_zustand_nicht_gestartet",
        "e1_zustand_starten",
        "e1_zustand_selbst_starten",
    }
    assert erreichbar.is_on is True and erreichbar.available
    assert erreichbar._attr_device_info["identifiers"] == {(DOMAIN, "zustand")}
    assert nicht.native_value == 1 and nicht.icon == "mdi:alert-circle-outline"
    a = nicht.extra_state_attributes
    assert a["portainer_updates_zustand"] is True and a["anzahl_apps"] == 5 and a["laufen"] == 4
    assert a["schalter"] == "switch.pebs_automatisch_starten" and a["knopf"] is None
    mealie = a["nicht_laufend"][0]
    assert mealie["id"] == "2_mealie" and mealie["grund"] == "mealie beendet (Code 137)" and mealie["selbst"]
    assert mealie["portainer_url"] == "http://192.168.178.2:9000/#!/2/docker/stacks"
    assert a["selbst_starten"] is True and a["selbst_starten_minuten"] == 15 and a["versuche_hoechstens"] == 3

    await knopf.async_press()
    assert z.start_aktiv
    await z._aufgabe
    assert nicht.native_value == 0 and nicht.extra_state_attributes["letzter_start"]["status"] == "erfolgreich"

    assert schalter.is_on is True
    await schalter.async_turn_off()
    assert schalter.is_on is False and speicher.daten["automatik"] is False
    await schalter.async_turn_on()
    assert schalter.is_on is True

    # Portainer weg (zweimal in Folge): Sensor ohne Zahl, „erreichbar“ aus
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    weg = UHR.jetzt
    await z.async_refresh()
    UHR.vor(minutes=1)
    await z.async_refresh()
    assert erreichbar.is_on is False and nicht.native_value is None and nicht.icon == "mdi:lan-disconnect"
    assert erreichbar.extra_state_attributes["nicht_erreichbar_seit"] == weg.isoformat()


async def test_geraet_bleibt_beim_aufraeumen() -> None:
    from portainer_updates import update as update_plattform

    nas = nas_mit_ids()
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    hass.geraete.anlegen(eintrag.entry_id, {(DOMAIN, "zustand")})

    def hinzufuegen(neue: list[Any]) -> None:
        for e in neue:
            hass.geraete.anlegen(eintrag.entry_id, e._attr_device_info["identifiers"])

    await update_plattform.async_setup_entry(hass, eintrag, hinzufuegen)
    await kern.async_refresh()
    kennungen = {k for g in hass.geraete.geraete.values() for _, k in g.identifiers}
    assert "zustand" in kennungen and "2_mealie" in kennungen


async def test_einzelne_zeitueberschreitung_zaehlt_nicht() -> None:
    nas = nas_mit_ids()
    _, _, kern, z, _ = zustand_bauen(nas)
    await z.async_refresh()
    alt = nas.sitzung.antworten["/api/endpoints"]
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("Zeitüberschreitung")
    UHR.vor(minutes=1)
    await z.async_refresh()
    assert z.data["erreichbar"] is True and z.data["nicht_gestartet"] == 0 and z.portainer_info()["seit"] is None
    nas.sitzung.antworten["/api/endpoints"] = alt
    UHR.vor(minutes=1)
    await z.async_refresh()
    UHR.vor(minutes=1)
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("Zeitüberschreitung")
    await z.async_refresh()  # wieder nur einmal – der Zähler fing nach der Antwort von vorn an
    assert z.data["erreichbar"] is True


# ---------------------------------------------------------------- Neustart-Regel


def regeln_beantworten(nas: Nas, regeln: dict[str, str]) -> list[str]:
    """docker inspect je Container (GET …/containers/<id>/json) mit der Neustart-Regel; merkt sich die Abfragen."""
    gefragt: list[str] = []

    def antwort(cid: str, regel: str):
        def inspect(anfrage: dict[str, Any]) -> Antwort:
            gefragt.append(cid)
            return Antwort(200, {"Id": cid, "HostConfig": {"RestartPolicy": {"Name": regel, "MaximumRetryCount": 0}}})

        return inspect

    for c in nas.container:
        cid = c["Id"]
        nas.sitzung.antworten[f"/api/endpoints/2/docker/containers/{cid}/json"] = antwort(cid, regeln.get(cid, "always"))
    return gefragt


async def test_neustart_regel() -> None:
    nas = nas_mit_ids()
    gefragt = regeln_beantworten(
        nas,
        {
            "id-mealie": "on-failure",
            "id-paperlessngx-webserver-1": "unless-stopped",
            "id-paperlessngx-db-1": "",  # keine Regel
            "id-eigenbau": "always",
        },
    )
    hass, eintrag, kern, z, _ = zustand_bauen(nas)
    eintrag.runtime_data = kern
    await z.async_refresh()
    einheiten = z.data["einheiten"]
    assert einheiten["2_mealie"]["ohne_neustart"] == [{"name": "mealie", "regel": "on-failure", "cid": "id-mealie"}]
    assert einheiten["2_paperlessngx"]["ohne_neustart"] == [
        {"name": "paperlessngx-db-1", "regel": "no", "cid": "id-paperlessngx-db-1"}
    ]
    assert all(e["regel_offen"] == 0 for e in einheiten.values())
    assert einheiten["2_portainer"]["ohne_neustart"] == [] and einheiten["2_eigenbau"]["ohne_neustart"] == []
    assert len(gefragt) == len(nas.container)

    # nur neue Container werden nachgeschlagen
    UHR.vor(minutes=1)
    await z.async_refresh()
    assert len(gefragt) == len(nas.container)
    nas.container[2]["Id"] = "id-mealie-neu"  # Stack neu bereitgestellt → neuer Container
    nas.sitzung.antworten["/api/endpoints/2/docker/containers/id-mealie-neu/json"] = Antwort(
        200, {"HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}}}
    )
    UHR.vor(minutes=1)
    await z.async_refresh()
    assert z.data["einheiten"]["2_mealie"]["ohne_neustart"] == [] and "id-mealie" not in z._regeln

    # im Sensor nur Apps, die überwacht werden
    neu: list[Any] = []
    await sensor.async_setup_entry(hass, eintrag, neu.extend)
    neu[0].hass = hass
    attribute = neu[0].extra_state_attributes
    assert attribute["ohne_neustart"] == [
        {
            "id": "2_paperlessngx",
            "name": "Paperless-ngx",
            "art": "stack",
            "stack": "paperlessngx",
            "container": [{"name": "paperlessngx-db-1", "regel": "no"}],
            "nicht_umstellbar": None,
        }
    ]


def test_ohne_neustart_einmalige_aufgabe() -> None:
    app = c_mit("immich_server", "ghcr.io/immich-app/immich-server:v3.4.2", "immich", "running", "Up 1 hour")
    migration = c_mit("immich_migration", "ghcr.io/immich-app/immich-server:v3.4.2", "immich", "exited", "Exited (0) 1 hour ago")
    regeln = {"id-immich_server": "unless-stopped", "id-immich_migration": "no"}
    e = logik.einheiten_bilden(eintraege(app, migration), regeln=regeln)["2_immich"]
    assert e["ohne_neustart"] == []  # die Migration soll gar nicht wieder starten
    # unbekannte Regel (noch nicht nachgeschlagen): keine Warnung
    assert logik.einheiten_bilden(eintraege(app))["2_immich"]["ohne_neustart"] == []
