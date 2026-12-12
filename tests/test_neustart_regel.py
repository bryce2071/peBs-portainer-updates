"""Neustart-Regel umstellen: Stack-Datei zeilenweise anpassen, Stack neu bereitstellen, einzelne Container umstellen."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from aiohttp_attrappe import Antwort
from ha_attrappe import HomeAssistantError
from nas import Nas
from portainer_updates import logik, sensor
from test_zustand import nas_mit_ids, regeln_beantworten, zustand_bauen

PAPERLESS = """services:
  redis:
    image: redis:8
    command:
      - /bin/sh
      - -c
      - redis-server --requirepass redispass
    container_name: PaperlessNGX-REDIS
    healthcheck:
      test: ["CMD-SHELL", "redis-cli ping || exit 1"]
    restart: on-failure:5

  db:
    image: postgres:17
    container_name: PaperlessNGX-DB   # Datenbank
    environment:
      POSTGRES_DB: paperless
      POSTGRES_PASSWORD: geheim
    restart: on-failure:5 # wie im Guide

  paperless:
    image: ghcr.io/paperless-ngx/paperless-ngx:3.6.0
    container_name: PaperlessNGX
    labels:
      restart: "nicht gemeint"
    depends_on:
      db:
        condition: service_healthy
    restart: "on-failure:5"

  tika:
    image: ghcr.io/paperless-ngx/tika:latest
    container_name: PaperlessNGX-TIKA

  gotenberg:
    image: gotenberg/gotenberg:8
    restart: unless-stopped
"""


# ---------------------------------------------------------------- Stack-Datei


def geaenderte_zeilen(alt: str, neu: str) -> list[tuple[str, str]]:
    a, n = alt.split("\n"), neu.split("\n")
    return [(x, y) for x, y in zip(a, n, strict=True) if x != y]


def test_stack_datei_umstellen() -> None:
    neu, dienste = logik.neustart_regel_setzen(PAPERLESS)
    assert dienste == ["redis", "db", "paperless", "tika"]
    zeilen = neu.split("\n")
    assert "    restart: unless-stopped  # wie im Guide" in zeilen  # Kommentar bleibt
    assert '      restart: "nicht gemeint"' in zeilen  # tiefer eingerückt: kein Dienst-Schlüssel
    assert neu.count("restart: unless-stopped") == 5  # 4 umgestellt, gotenberg hatte es schon
    # tika hatte keine Regel: direkt unter dem Namen ergänzt
    assert zeilen[zeilen.index("  tika:") + 1] == "    restart: unless-stopped"
    # sonst bleibt alles, wie es war – Zeile für Zeile
    ohne_tika = neu.replace("  tika:\n    restart: unless-stopped\n", "  tika:\n")
    assert [(a.strip(), b.strip()) for a, b in geaenderte_zeilen(PAPERLESS, ohne_tika)] == [
        ("restart: on-failure:5", "restart: unless-stopped"),
        ("restart: on-failure:5 # wie im Guide", "restart: unless-stopped  # wie im Guide"),
        ('restart: "on-failure:5"', "restart: unless-stopped"),
    ]
    # zweimal umstellen ändert nichts mehr
    assert logik.neustart_regel_setzen(neu) == (neu, [])


def test_stack_datei_sonderfaelle() -> None:
    # Windows-Zeilenenden bleiben
    neu, dienste = logik.neustart_regel_setzen("services:\r\n  app:\r\n    image: x\r\n    restart: no\r\n")
    assert neu == "services:\r\n  app:\r\n    image: x\r\n    restart: unless-stopped\r\n" and dienste == ["app"]
    # Dienstnamen in Anführungszeichen, always bleibt
    neu, dienste = logik.neustart_regel_setzen('services:\n  "app":\n    image: x\n  b:\n    restart: always\n')
    assert dienste == ["app"] and neu.startswith('services:\n  "app":\n    restart: unless-stopped\n')
    # Vorlage per Anker: die eigene Regel geht vor, außer ihr bleibt alles gleich
    datei = "x-basis: &basis\n  restart: on-failure\nservices:\n  app:\n    <<: *basis\n    image: x\nvolumes:\n  daten:\n"
    neu, dienste = logik.neustart_regel_setzen(datei)
    assert dienste == ["app"] and "  app:\n    restart: unless-stopped\n    <<: *basis\n" in neu
    assert neu.endswith("volumes:\n  daten:\n")
    # deploy.restart_policy mit „any“ (= always): passt schon
    datei = "services:\n  app:\n    image: x\n    deploy:\n      restart_policy:\n        condition: any\n"
    assert logik.neustart_regel_setzen(datei) == (datei, [])


@pytest.mark.parametrize(
    ("datei", "teil"),
    [
        ("version: '3'\n", "kein Abschnitt „services:“"),
        ("services:\n\tapp:\n\t\timage: x\n", "Tabs"),
        ("services:\n  app: {image: x}\n", "kann ich nicht lesen"),
        ("services:\n  app:\n    image: x\n    restart: &r on-failure\n", "kann ich nicht lesen"),
        ("services:\n  app: &app\n    image: x\n", "kann ich nicht lesen"),
        ("services:\n  app:\n  b:\n    image: x\n", "steht nichts darunter"),
        (
            "services:\n  app:\n    image: x\n    deploy:\n      restart_policy:\n        condition: on-failure\n",
            "deploy: restart_policy",
        ),
        ("services:\n  app:\n    image: x\n    deploy:\n      restart_policy:\n        delay: 5s\n", "deploy"),
    ],
)
def test_stack_datei_unklar_abgebrochen(datei: str, teil: str) -> None:
    with pytest.raises(ValueError, match=teil):
        logik.neustart_regel_setzen(datei)


def test_wert_in_der_naechsten_zeile_abgebrochen() -> None:
    with pytest.raises(ValueError, match="kann ich nicht lesen"):
        logik.neustart_regel_setzen("services:\n  app:\n    image: x\n    restart:\n      on-failure\n")


def test_gegenpruefung_mit_yaml() -> None:
    pytest.importorskip("yaml")  # in Home Assistant immer da
    # zeilenweise unauffällig, aber doppelt: YAML nimmt den letzten Wert → mehr als nur die Regel geändert
    with pytest.raises(ValueError, match="mehr als die Neustart-Regel"):
        logik.neustart_regel_setzen("services:\n  app:\n    restart: no\n    image: x\n    restart: on-failure\n")


def test_umstellbar_und_meldung() -> None:
    assert logik.regel_umstellbar({"art": "stack", "stack_id": 7}) is None
    assert logik.regel_umstellbar({"art": "container", "stack_id": None}) is None
    assert "nicht Portainer" in str(logik.regel_umstellbar({"art": "stack", "stack_id": None}))
    status, meldung = logik.regel_meldung(
        [{"name": "Mealie", "ok": True}, {"name": "FreshRSS", "ok": True}, {"name": "Immich", "ok": False, "text": "x."}]
    )
    assert status == "teilweise"
    assert meldung == "Mealie und FreshRSS starten jetzt auch nach einem Neustart der NAS von selbst. Immich: x."
    assert logik.regel_meldung([{"name": "Mealie", "ok": True}]) == (
        "erfolgreich",
        "Mealie startet jetzt auch nach einem Neustart der NAS von selbst.",
    )


# ---------------------------------------------------------------- Ablauf mit Portainer


MEALIE = "services:\n  mealie:\n    image: ghcr.io/mealie-recipes/mealie:latest\n    restart: on-failure:5\n"


def stack_einrichten(
    nas: Nas,
    stack_id: int,
    name: str,
    datei: str,
    neue_regel: str | None = "unless-stopped",
    neu_anlegen: bool = True,
    **daten: Any,
) -> list[dict[str, Any]]:
    """Portainer-Stack mit Datei; „Update the stack“ legt die Container neu an (neue IDs, Regel ``neue_regel`` –
    None: docker inspect der neuen Container schlägt fehl). ``neu_anlegen=False``: Docker Compose behält sie."""
    nas.stacks[:] = [s for s in nas.stacks if s["Id"] != stack_id]
    nas.stacks.append({"Id": stack_id, "Name": name, "EndpointId": 2, "Status": 1})
    stack = {"Id": stack_id, "Name": name, "Type": 2, "Status": 1, "Env": [{"name": "TZ", "value": "Europe/Berlin"}]}
    stack.update(daten)
    a = nas.sitzung.antworten
    a[f"/api/stacks/{stack_id}"] = lambda anfrage: Antwort(200, stack)
    a[f"/api/stacks/{stack_id}/file"] = lambda anfrage: Antwort(200, {"StackFileContent": datei})
    puts: list[dict[str, Any]] = []

    def put(anfrage: dict[str, Any]) -> Antwort:
        puts.append(anfrage)
        if not neu_anlegen:
            return Antwort(200, {"Id": stack_id})
        for c in nas.container:
            if c["Labels"].get("com.docker.compose.project") == name:
                c["Id"] = f"{c['Id']}-neu"
                c["State"], c["Status"] = "running", "Up 2 seconds"
                if neue_regel is None:
                    continue
                a[f"/api/endpoints/2/docker/containers/{c['Id']}/json"] = Antwort(
                    200, {"Id": c["Id"], "HostConfig": {"RestartPolicy": {"Name": neue_regel}}}
                )
        return Antwort(200, {"Id": stack_id})

    a[f"PUT /api/stacks/{stack_id}"] = put
    a["GET /api/endpoints/2/docker/containers/json"] = stack_liste(nas)
    return puts


def stack_liste(nas: Nas):
    """GET …/containers/json mit Filter auf das Compose-Projekt (wie stack_container)."""

    def liste(anfrage: dict[str, Any]) -> Antwort:
        filter_ = json.loads((anfrage.get("params") or {}).get("filters") or "{}")
        projekte = [w.split("=", 1)[1] for w in filter_.get("label") or [] if w.startswith("com.docker.compose.project=")]
        return Antwort(200, [c for c in nas.container if c["Labels"].get("com.docker.compose.project") in projekte])

    return liste


async def bereit(regeln: dict[str, str] | None = None) -> tuple[Nas, Any, Any, Any]:
    nas = nas_mit_ids()
    regeln_beantworten(nas, regeln or {"id-mealie": "on-failure"})
    hass, eintrag, kern, z, _ = zustand_bauen(nas)
    eintrag.runtime_data = kern
    return nas, hass, kern, z


async def sensor_bauen(hass: Any, kern: Any) -> Any:
    neu: list[Any] = []
    await sensor.async_setup_entry(hass, kern.config_entry, neu.extend)
    neu[0].hass = hass
    return neu[0]


async def test_stack_umstellen() -> None:
    nas, hass, kern, z = await bereit()
    puts = stack_einrichten(nas, 10, "mealie", MEALIE)
    await z.async_refresh()
    assert z.data["einheiten"]["2_mealie"]["ohne_neustart"][0]["regel"] == "on-failure"
    s = await sensor_bauen(hass, kern)
    assert s.extra_state_attributes["ohne_neustart"][0]["nicht_umstellbar"] is None

    assert await z.async_neustart_regel(app_id="2_mealie", warten=True) is True
    (put,) = puts
    assert put["params"] == {"endpointId": "2"}
    assert put["json"]["stackFileContent"] == MEALIE.replace("on-failure:5", "unless-stopped")
    assert put["json"]["env"] == [{"name": "TZ", "value": "Europe/Berlin"}]
    assert put["json"]["pullImage"] is False and put["json"]["prune"] is False
    lauf = z.letzter_start
    assert lauf["aktion"] == "regel" and lauf["status"] == "erfolgreich"
    assert lauf["meldung"] == "Mealie startet jetzt auch nach einem Neustart der NAS von selbst."
    assert lauf["apps"] == [
        {
            "id": "2_mealie",
            "name": "Mealie",
            "ok": True,
            "text": "startet jetzt auch nach einem Neustart der NAS von selbst",
            "bericht": "Stack-Datei geändert (mealie: on-failure:5 → unless-stopped) · Container neu angelegt: 1 von 1",
        }
    ]
    assert z.data["einheiten"]["2_mealie"]["ohne_neustart"] == [] and z.start_laeuft is None
    assert not [e for e in hass.bus.ereignisse if e[0] == "portainer_updates_gestartet"]  # kein „gestartet“
    assert s.extra_state_attributes["ohne_neustart"] == []
    assert s.extra_state_attributes["letzter_start"]["aktion"] == "regel"
    # nichts mehr umzustellen
    assert await z.async_neustart_regel(app_id="2_mealie") is False
    assert await z.async_neustart_regel() is False


async def test_alle_nacheinander_und_einzelner_container() -> None:
    nas, hass, kern, z = await bereit({"id-mealie": "on-failure", "id-paperlessngx-db-1": "no", "id-portainer": "no"})
    mealie = stack_einrichten(nas, 10, "mealie", MEALIE)
    paperless_datei = "services:\n  webserver:\n    image: p\n    restart: unless-stopped\n  db:\n    image: postgres:17\n"
    paperless = stack_einrichten(nas, 7, "paperlessngx", paperless_datei)
    updates: list[dict[str, Any]] = []

    def update(anfrage: dict[str, Any]) -> Antwort:
        updates.append(anfrage)
        nas.sitzung.antworten["/api/endpoints/2/docker/containers/id-portainer/json"] = Antwort(
            200, {"HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}}}
        )
        return Antwort(200, {"Warnings": []})

    nas.sitzung.antworten["POST /api/endpoints/2/docker/containers/id-portainer/update"] = update
    await z.async_refresh()
    assert sorted(i for i, e in z.data["einheiten"].items() if e["ohne_neustart"]) == [
        "2_mealie",
        "2_paperlessngx",
        "2_portainer",
    ]
    assert await z.async_neustart_regel(warten=True) is True
    # Reihenfolge nach Namen, eine App nach der anderen
    assert [a["name"] for a in z.letzter_start["apps"]] == ["Mealie", "Paperless-ngx", "Portainer"]
    assert z.letzter_start["status"] == "erfolgreich", z.letzter_start
    assert len(mealie) == 1 and len(paperless) == 1
    assert paperless[0]["json"]["stackFileContent"].endswith("  db:\n    restart: unless-stopped\n    image: postgres:17\n")
    # einzelner Container: direkt umgestellt, kein Neustart
    (u,) = updates
    assert u["json"] == {"RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0}}
    assert not [a for a in nas.sitzung.anfragen if a["url"].endswith("/containers/id-portainer/start")]
    assert all(not e["ohne_neustart"] for e in z.data["einheiten"].values())


async def test_nicht_umstellbar_und_fehlerwege() -> None:
    nas, hass, kern, z = await bereit()
    await z.async_refresh()
    # Mealie ist ein Stack, den Portainer nicht kennt (z. B. aus dem Container Manager)
    with pytest.raises(HomeAssistantError, match="nicht Portainer"):
        await z.async_neustart_regel(app_id="2_mealie")
    with pytest.raises(HomeAssistantError, match="nicht Portainer"):
        await z.async_neustart_regel()
    with pytest.raises(HomeAssistantError, match="gibt es in Portainer nicht"):
        await z.async_neustart_regel(app_id="2_gibtsnicht")
    assert z.start_laeuft is None and z.letzter_start is None
    s = await sensor_bauen(hass, kern)
    assert "nicht Portainer" in s.extra_state_attributes["ohne_neustart"][0]["nicht_umstellbar"]


async def test_deploy_regel_und_git_abgebrochen() -> None:
    nas, hass, kern, z = await bereit()
    datei = "services:\n  mealie:\n    image: m\n    deploy:\n      restart_policy:\n        condition: on-failure\n"
    puts = stack_einrichten(nas, 10, "mealie", datei)
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    assert puts == [] and z.letzter_start["status"] == "fehlgeschlagen"
    assert "deploy: restart_policy" in z.letzter_start["meldung"]

    nas2, hass2, kern2, z2 = await bereit()
    puts2 = stack_einrichten(nas2, 10, "mealie", MEALIE, GitConfig={"URL": "https://github.com/ich/stacks"})
    await z2.async_refresh()
    await z2.async_neustart_regel(app_id="2_mealie", warten=True)
    assert puts2 == [] and "Git-Repository" in z2.letzter_start["meldung"]


def direkt_erlauben(nas: Nas, cid: str, status: int = 200) -> list[dict[str, Any]]:
    """POST …/containers/<cid>/update (docker update): danach meldet docker inspect „unless-stopped“."""
    aufrufe: list[dict[str, Any]] = []

    def update(anfrage: dict[str, Any]) -> Antwort:
        aufrufe.append(anfrage)
        if status >= 400:
            return Antwort(status, {"message": "kaputt"})
        nas.sitzung.antworten[f"/api/endpoints/2/docker/containers/{cid}/json"] = Antwort(
            200, {"HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}}}
        )
        return Antwort(200, {"Warnings": []})

    nas.sitzung.antworten[f"POST /api/endpoints/2/docker/containers/{cid}/update"] = update
    return aufrufe


async def test_nicht_neu_angelegt_direkt_umgestellt() -> None:
    # Docker Compose sah keine Änderung und behielt den Container → Regel direkt am Container
    nas, hass, kern, z = await bereit()
    puts = stack_einrichten(nas, 10, "mealie", MEALIE, neu_anlegen=False)
    updates = direkt_erlauben(nas, "id-mealie")
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    assert len(puts) == 1 and len(updates) == 1
    (app,) = z.letzter_start["apps"]
    assert app["ok"] is True and z.letzter_start["status"] == "erfolgreich"
    assert app["text"].endswith("(Regel direkt am Container gesetzt, Portainer hatte ihn nicht neu angelegt)")
    assert app["bericht"].endswith("Container neu angelegt: 0 von 1")
    assert z.data["einheiten"]["2_mealie"]["ohne_neustart"] == []


async def test_neu_angelegt_aber_alte_regel_direkt_umgestellt() -> None:
    # neuer Container, aber Docker meldet die alte Regel: direkt umgestellt, mit Hinweis auf die Stack-Datei
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE, neue_regel="on-failure")
    direkt_erlauben(nas, "id-mealie-neu")
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    lauf = z.letzter_start
    assert lauf["status"] == "erfolgreich"
    assert "Hinweis zu Mealie: die Regel ist jetzt direkt an mealie gesetzt" in lauf["meldung"]
    assert "bitte die Stack-Datei in Portainer prüfen" in lauf["apps"][0]["hinweis"]


async def test_direkt_umstellen_geht_nicht() -> None:
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE, neu_anlegen=False)
    direkt_erlauben(nas, "id-mealie", status=500)
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    (app,) = z.letzter_start["apps"]
    assert app["ok"] is False and app["text"].startswith("Portainer meldet: HTTP 500")


async def test_portainer_lehnt_bereitstellen_ab() -> None:
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE)
    nas.sitzung.antworten["PUT /api/stacks/10"] = Antwort(500, {"message": "compose up failed"})
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    assert z.letzter_start["apps"][0]["ok"] is False
    assert "compose up failed" in z.letzter_start["apps"][0]["text"]


async def test_nicht_gleichzeitig_mit_update_oder_start() -> None:
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE)
    await z.async_refresh()
    # während eines Updates nicht
    kern.laeufe["2_dawarich"] = {"status": "laeuft", "app_id": "2_dawarich"}
    with pytest.raises(HomeAssistantError, match="Update"):
        await z.async_neustart_regel(app_id="2_mealie")
    kern.laeufe.clear()
    # Portainer weg: nicht
    z._status = "weg"
    with pytest.raises(HomeAssistantError, match="antwortet gerade nicht"):
        await z.async_neustart_regel()
    z._status = "ok"
    # während des Umstellens: kein Start, kein Update, kein zweites Umstellen
    halt = asyncio.Event()
    alt = z.portainer.stack_aktualisieren

    async def langsam(*args: Any, **kwargs: Any) -> None:
        await halt.wait()
        await alt(*args, **kwargs)

    z.portainer.stack_aktualisieren = langsam
    assert await z.async_neustart_regel(app_id="2_mealie") is True
    for _ in range(5):
        await asyncio.sleep(0)
    assert z.regel_laeuft and z.start_laeuft["aktion"] == "regel"
    with pytest.raises(HomeAssistantError, match="Neustart-Regel umgestellt"):
        await z.async_starten()
    with pytest.raises(HomeAssistantError, match="Neustart-Regel umgestellt"):
        await z.async_neustart_regel()
    with pytest.raises(HomeAssistantError, match="Neustart-Regel umgestellt"):
        await kern.async_installieren("2_paperlessngx")
    halt.set()
    await z._aufgabe
    assert not z.regel_laeuft and z.letzter_start["status"] == "erfolgreich"


async def test_neue_regel_nicht_nachlesbar() -> None:
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE, neue_regel=None)
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    (app,) = z.letzter_start["apps"]
    assert app["ok"] is False and app["text"] == "umgestellt – die neue Neustart-Regel ließ sich aber nicht nachlesen"


def test_bericht_und_merkmale() -> None:
    vorher: dict[str, str] = {}
    _, dienste = logik.neustart_regel_setzen(PAPERLESS, vorher=vorher)
    assert vorher == {
        "redis": "on-failure:5",
        "db": "on-failure:5",
        "paperless": "on-failure:5",
        "tika": "",
        "gotenberg": "unless-stopped",
    }
    info = {"vorher": vorher, "dienste": dienste, "ids_vorher": ["a", "b"], "ids_nachher": ["a", "c"]}
    assert logik.regel_bericht(info) == (
        "Stack-Datei geändert (redis: on-failure:5 → unless-stopped, db: on-failure:5 → unless-stopped, "
        "paperless: on-failure:5 → unless-stopped, tika: keine → unless-stopped) · Container neu angelegt: 1 von 2"
    )
    assert logik.regel_bericht({"dienste": [], "ids_vorher": ["a"], "ids_nachher": ["a"]}) == (
        "Stack-Datei stimmte schon · Container neu angelegt: 0 von 1"
    )
    assert logik.regel_bericht(None) == ""
    assert logik.datei_merkmale(PAPERLESS) == []
    assert logik.datei_merkmale("services:\n  a:\n    <<: *x\n    restart: ${R}\n    deploy:\n      x: 1\n") == [
        "deploy",
        "Anker (<<:)",
        "Variablen (${…})",
    ]


async def test_portainer_stellt_im_hintergrund_bereit() -> None:
    # PUT kommt sofort zurück, die Container ersetzt Portainer erst etwas später – darauf wird gewartet
    nas, hass, kern, z = await bereit()
    stack_einrichten(nas, 10, "mealie", MEALIE, neu_anlegen=False)
    updates = direkt_erlauben(nas, "id-mealie")
    liste = nas.sitzung.antworten["GET /api/endpoints/2/docker/containers/json"]
    aufrufe = {"n": 0}

    def spaeter(anfrage: dict[str, Any]) -> Antwort:
        aufrufe["n"] += 1
        if aufrufe["n"] == 4:  # vorher, direkt nach dem PUT, dann zweimal gewartet
            for c in nas.container:
                if c["Labels"].get("com.docker.compose.project") == "mealie":
                    c["Id"] = "id-mealie-neu"
                    nas.sitzung.antworten["/api/endpoints/2/docker/containers/id-mealie-neu/json"] = Antwort(
                        200, {"HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}}}
                    )
        return liste(anfrage)

    nas.sitzung.antworten["GET /api/endpoints/2/docker/containers/json"] = spaeter
    texte: list[str] = []
    alt = z._veroeffentlichen

    def merken() -> None:
        if z.start_laeuft:
            texte.append(z.start_laeuft["apps"][0]["text"])
        alt()

    z._veroeffentlichen = merken
    await z.async_refresh()
    await z.async_neustart_regel(app_id="2_mealie", warten=True)
    (app,) = z.letzter_start["apps"]
    assert app["ok"] is True and app["text"] == "startet jetzt auch nach einem Neustart der NAS von selbst"
    assert app["bericht"].endswith("Container neu angelegt: 1 von 1") and updates == []
    assert "Portainer stellt neu bereit – 0 von 1 Container ersetzt …" in texte
