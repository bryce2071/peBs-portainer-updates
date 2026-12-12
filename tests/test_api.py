"""Abfragen bei Portainer und GitHub mit nachgebauter Sitzung: Kopfzeilen, Fehlerfälle, ETag, Limit."""

from __future__ import annotations

import json
from typing import Any

import pytest
from aiohttp_attrappe import Antwort, ClientConnectionError, Sitzung
from portainer_updates import api

SCHLUESSEL = "ptr_geheim_123"


def portainer(sitzung: Sitzung) -> api.PortainerApi:
    return api.PortainerApi(sitzung, "192.168.178.2:9000/", SCHLUESSEL)


async def test_umgebungen_und_container() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/api/endpoints"] = Antwort(
        200, [{"Id": 2, "Name": "local", "Type": 1}, {"Id": 5, "Name": "k8s", "Type": 5}, "kaputt"]
    )
    sitzung.antworten["/api/endpoints/2/docker/containers/json"] = Antwort(200, [{"Names": ["/a"]}, 3])
    p = portainer(sitzung)
    assert p.url == "http://192.168.178.2:9000"
    umgebungen = await p.umgebungen()
    assert [u["Id"] for u in umgebungen] == [2]
    # ohne Portainers Momentaufnahmen – die Antwort bleibt klein, auch bei der Prüfung jede Minute
    assert sitzung.anfragen[-1]["params"] == {"excludeSnapshots": "true"}
    assert await p.container(2) == [{"Names": ["/a"]}]
    anfrage = sitzung.anfragen[-1]
    assert anfrage["headers"]["X-API-Key"] == SCHLUESSEL and anfrage["params"] == {"all": "1"}


async def test_schluessel_abgelehnt() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/api/endpoints"] = Antwort(401, {"message": "Unauthorized"})
    with pytest.raises(api.PortainerAnmeldungFehler) as fehler:
        await portainer(sitzung).umgebungen()
    assert SCHLUESSEL not in str(fehler.value)


async def test_portainer_nicht_erreichbar() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    with pytest.raises(api.PortainerFehler, match="keine Verbindung"):
        await portainer(sitzung).umgebungen()
    sitzung.antworten["/api/endpoints"] = Antwort(500, {})
    with pytest.raises(api.PortainerFehler, match="HTTP 500"):
        await portainer(sitzung).umgebungen()
    sitzung.antworten["/api/endpoints"] = Antwort(200, roh="<html>")
    with pytest.raises(api.PortainerFehler, match="kein JSON"):
        await portainer(sitzung).umgebungen()


async def test_stacks_unerwartet_leer() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/api/stacks"] = Antwort(200, {"message": "?"})
    assert await portainer(sitzung).stacks() == []


async def test_github_mit_etag() -> None:
    sitzung = Sitzung()

    def antwort(kopf: dict[str, str]) -> Antwort:
        if kopf.get("If-None-Match") == '"abc"':
            return Antwort(304, None, {"ETag": '"abc"', "X-RateLimit-Remaining": "59"})
        return Antwort(200, {"tag_name": "v1.0.0"}, {"ETag": '"abc"', "X-RateLimit-Remaining": "58"})

    sitzung.antworten["/repos/a/b/releases/latest"] = antwort
    gh = api.GitHubApi(sitzung)
    erste = await gh.neueste("a/b")
    assert erste.status == 200 and erste.daten == {"tag_name": "v1.0.0"} and erste.etag == '"abc"' and erste.rest == 58
    zweite = await gh.neueste("a/b", erste.etag)
    assert zweite.status == 304 and zweite.daten is None
    kopf = sitzung.anfragen[-1]["headers"]
    assert kopf["User-Agent"].startswith("peBs-Portainer-Updates/") and kopf["If-None-Match"] == '"abc"'


async def test_github_limit_und_fehler() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/repos/a/b/releases/latest"] = Antwort(
        403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"}
    )
    gh = api.GitHubApi(sitzung)
    limit = await gh.neueste("a/b")
    assert limit.limit_erreicht and limit.reset == 1800000000
    sitzung.antworten["/repos/a/b/releases/latest"] = ClientConnectionError("weg")
    weg = await gh.neueste("a/b")
    assert weg.status is None and weg.fehler == "keine Verbindung" and not weg.limit_erreicht
    nicht_da = await gh.tags("x/y")
    assert nicht_da.status == 404 and nicht_da.daten is None


async def test_portainer_version() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/api/status"] = Antwort(200, {"Version": "2.33.3", "InstanceID": "x"})
    assert await portainer(sitzung).version() == "2.33.3"  # /api/system/status fehlt → ältere Adresse
    sitzung.antworten["/api/system/status"] = Antwort(200, {"Version": "2.34.0"})
    assert await portainer(sitzung).version() == "2.34.0"
    leer = Sitzung()
    assert await portainer(leer).version() is None


# ---------------------------------------------------------------- Schreiben (Installieren)


async def test_stack_lesen_und_aktualisieren() -> None:
    sitzung = Sitzung()
    sitzung.antworten["GET /api/stacks/5"] = Antwort(200, {"Id": 5, "Type": 2, "Status": 1, "Env": []})
    sitzung.antworten["GET /api/stacks/5/file"] = Antwort(200, {"StackFileContent": "services: {}\n"})
    sitzung.antworten["PUT /api/stacks/5"] = Antwort(200, {"Id": 5})
    sitzung.antworten["POST /api/stacks/5/stop"] = Antwort(200, {"Id": 5})
    sitzung.antworten["POST /api/stacks/5/start"] = Antwort(400, {"message": "Stack is already active"})
    p = portainer(sitzung)
    assert (await p.stack(5))["Status"] == 1
    assert await p.stack_datei(5) == "services: {}\n"
    await p.stack_aktualisieren(5, 2, "services: {a: 1}\n", [{"name": "A", "value": "1"}])
    put = sitzung.anfragen[-1]
    assert put["methode"] == "PUT" and put["params"] == {"endpointId": "2"}
    assert put["json"] == {
        "stackFileContent": "services: {a: 1}\n",
        "env": [{"name": "A", "value": "1"}],
        "prune": False,
        "pullImage": False,
    }
    assert put["headers"]["X-API-Key"] == SCHLUESSEL
    await p.stack_stoppen(5, 2)
    assert sitzung.anfragen[-1]["url"].endswith("/api/stacks/5/stop")
    with pytest.raises(api.PortainerFehler, match="HTTP 400: Stack is already active"):
        await p.stack_starten(5, 2)


async def test_stack_fehler_ohne_schluessel() -> None:
    sitzung = Sitzung()
    sitzung.antworten["GET /api/stacks/5"] = Antwort(401, {"message": "Unauthorized"})
    sitzung.antworten["GET /api/stacks/6/file"] = Antwort(200, {"anders": 1})
    p = portainer(sitzung)
    with pytest.raises(api.PortainerAnmeldungFehler) as fehler:
        await p.stack(5)
    assert SCHLUESSEL not in str(fehler.value)
    with pytest.raises(api.PortainerFehler, match="nicht lesbar"):
        await p.stack_datei(6)
    sitzung.antworten["GET /api/stacks/7"] = ClientConnectionError("weg")
    with pytest.raises(api.PortainerFehler, match="keine Verbindung"):
        await p.stack(7)


async def test_image_laden_fehler_im_datenstrom() -> None:
    sitzung = Sitzung()
    gut = '{"status":"Pulling from freikin/dawarich"}\n{"status":"Download complete"}\n'
    sitzung.antworten["POST /api/endpoints/2/docker/images/create"] = Antwort(200, roh=gut)
    p = portainer(sitzung)
    await p.image_laden(2, "freikin/dawarich:1.24.0")
    assert sitzung.anfragen[-1]["params"] == {"fromImage": "freikin/dawarich", "tag": "1.24.0"}
    await p.image_laden(2, "ghcr.io/paperless-ngx/paperless-ngx")
    assert sitzung.anfragen[-1]["params"] == {"fromImage": "ghcr.io/paperless-ngx/paperless-ngx", "tag": "latest"}

    kaputt = '{"status":"Pulling"}\n{"errorDetail":{"message":"manifest unknown"},"error":"manifest unknown"}\n'
    sitzung.antworten["POST /api/endpoints/2/docker/images/create"] = Antwort(200, roh=kaputt)
    with pytest.raises(api.PortainerFehler, match="manifest unknown"):
        await p.image_laden(2, "freikin/dawarich:9.9.9")
    with pytest.raises(api.PortainerFehler, match="unbekannt"):
        await p.image_laden(2, "sha256:abc")


async def test_stack_container_und_image_name() -> None:
    sitzung = Sitzung()
    sitzung.antworten["GET /api/endpoints/2/docker/containers/json"] = Antwort(200, [{"Names": ["/a"]}, "x"])
    sitzung.antworten["/api/endpoints/2/docker/containers/abc/json"] = Antwort(
        200, {"Config": {"Image": "freshrss/freshrss:latest"}}
    )
    sitzung.antworten["/api/endpoints/2/docker/containers/def/json"] = Antwort(200, {"Config": {"Image": "sha256:1"}})
    p = portainer(sitzung)
    assert await p.stack_container(2, "dawarich") == [{"Names": ["/a"]}]
    assert sitzung.anfragen[-1]["params"]["filters"] == '{"label": ["com.docker.compose.project=dawarich"]}'
    assert await p.image_name(2, "abc") == "freshrss/freshrss:latest"
    assert await p.image_name(2, "def") is None
    assert await p.image_name(2, "fehlt") is None


# ---------------------------------------------------------------- DSM


def dsm_info(anfrage: dict[str, Any]) -> Antwort:
    """SYNO.API.Info: kennt Anmeldung und Snapshot."""
    name = anfrage["data"]["query"]
    bekannt = name in ("SYNO.API.Auth", "SYNO.Core.Share.Snapshot")
    return Antwort(200, {"success": True, "data": {name: {"path": "entry.cgi", "maxVersion": 7}} if bekannt else {}})


def dsm_sitzung(entry: Any) -> Sitzung:
    sitzung = Sitzung()
    sitzung.antworten["POST /webapi/query.cgi"] = dsm_info
    sitzung.antworten["POST /webapi/entry.cgi"] = entry
    return sitzung


async def test_dsm_anmeldung_mit_code_und_geraetefreigabe() -> None:
    def entry(anfrage: dict[str, Any]) -> Antwort:
        daten = anfrage["data"]
        if daten["api"] == "SYNO.API.Auth" and daten["method"] == "login":
            if daten.get("otp_code") == "123456" or daten.get("device_id") == "did-xyz":
                return Antwort(200, {"success": True, "data": {"sid": "s1", "synotoken": "t1", "did": "did-xyz"}})
            return Antwort(200, {"success": False, "error": {"code": 403}})
        if daten["api"] == "SYNO.Core.Share.Snapshot":
            assert anfrage["headers"]["X-SYNO-TOKEN"] == "t1" and daten["_sid"] == "s1"
            assert daten["name"] == "docker"
            assert json.loads(daten["snapinfo"]) == {"desc": "Vor Update", "lock": False}
            return Antwort(200, {"success": True, "data": "GMT+01-2026.12.01-20.31.05"})
        return Antwort(200, {"success": True})

    sitzung = dsm_sitzung(entry)
    dsm = api.DsmApi(sitzung, "192.168.178.2:7106/", "admin", "geheimes-passwort")
    assert dsm.url == "https://192.168.178.2:7106"
    with pytest.raises(api.DsmAnmeldungFehler) as fehler:
        await dsm.anmelden()
    assert fehler.value.code == 403 and str(fehler.value) == "die DSM verlangt den 2-Faktor-Code"
    assert await dsm.anmelden("123456") == "did-xyz"
    login = [a for a in sitzung.anfragen if a["data"].get("method") == "login"][-1]["data"]
    assert login["version"] == "6" and login["enable_device_token"] == "yes" and login["format"] == "sid"
    assert login["session"] == "webui"
    assert login["device_name"] == api.DsmApi.GERAET and "device_id" not in login
    await dsm.snapshot_verfuegbar()
    assert await dsm.snapshot_anlegen("docker", "Vor Update") == "GMT+01-2026.12.01-20.31.05"
    await dsm.abmelden()
    assert sitzung.anfragen[-1]["data"]["method"] == "logout"

    # später: nur mit Gerätefreigabe, ohne Code
    spaeter = api.DsmApi(sitzung, "https://192.168.178.2:7106", "admin", "geheimes-passwort", "did-xyz")
    await spaeter.anmelden()
    login = [a for a in sitzung.anfragen if a["data"].get("method") == "login"][-1]["data"]
    assert login["device_id"] == "did-xyz" and "otp_code" not in login
    # das Passwort taucht in keiner Fehlermeldung auf
    assert "geheimes-passwort" not in str(fehler.value)


async def test_dsm_fehler() -> None:
    sitzung = dsm_sitzung(lambda anfrage: Antwort(200, {"success": False, "error": {"code": 407}}))
    dsm = api.DsmApi(sitzung, "https://nas:7106", "admin", "pw")
    with pytest.raises(api.DsmAnmeldungFehler, match="gesperrt"):
        await dsm.anmelden()
    with pytest.raises(api.DsmFehler, match="nicht angemeldet"):
        await dsm.snapshot_anlegen("docker", "x")

    # Paket fehlt → Schnittstelle unbekannt
    ohne = Sitzung()
    ohne.antworten["POST /webapi/query.cgi"] = Antwort(200, {"success": True, "data": {}})
    with pytest.raises(api.DsmFehler, match="Snapshot Replication"):
        await api.DsmApi(ohne, "https://nas:7106", "admin", "pw").snapshot_verfuegbar()

    weg = Sitzung()
    weg.antworten["POST /webapi/query.cgi"] = ClientConnectionError("weg")
    with pytest.raises(api.DsmFehler, match="nicht erreichbar"):
        await api.DsmApi(weg, "https://nas:7106", "admin", "pw").anmelden()


async def test_dsm_container_manager() -> None:
    """Liste und Starten über SYNO.Docker.Container – lehnt die DSM den Namen als Text ab, als JSON noch einmal."""
    namen: list[str] = []

    def info(anfrage: dict[str, Any]) -> Antwort:
        name = anfrage["data"]["query"]
        return Antwort(200, {"success": True, "data": {name: {"path": "entry.cgi", "maxVersion": 1}}})

    def entry(anfrage: dict[str, Any]) -> Antwort:
        daten = anfrage["data"]
        if daten["api"] == "SYNO.API.Auth":
            return Antwort(200, {"success": True, "data": {"sid": "s1", "synotoken": "t1"}})
        assert daten["api"] == "SYNO.Docker.Container" and daten["_sid"] == "s1" and daten["version"] == "1"
        if daten["method"] == "list":
            assert (daten["limit"], daten["type"]) == ("-1", "all")
            return Antwort(200, {"success": True, "data": {"containers": [{"name": "portainer"}, "kaputt"], "total": 2}})
        namen.append(daten["name"])
        ok = daten["name"] == '"portainer"'
        return Antwort(200, {"success": True} if ok else {"success": False, "error": {"code": 120}})

    sitzung = Sitzung()
    sitzung.antworten["POST /webapi/query.cgi"] = info
    sitzung.antworten["POST /webapi/entry.cgi"] = entry
    dsm = api.DsmApi(sitzung, "https://nas:7106", "admin", "pw")
    with pytest.raises(api.DsmFehler, match="nicht angemeldet"):
        await dsm.docker_container()
    await dsm.anmelden()
    assert await dsm.docker_container() == [{"name": "portainer"}]
    await dsm.docker_starten("portainer")
    assert namen == ["portainer", '"portainer"']

    # beide Schreibweisen abgelehnt → Fehler mit Nummer; Rechte fehlen → nicht noch einmal versuchen
    namen.clear()
    with pytest.raises(api.DsmFehler, match="ließ sich nicht starten") as fehler:
        await dsm.docker_starten("gibtsnicht")
    assert fehler.value.code == 120 and namen == ["gibtsnicht", '"gibtsnicht"']

    def ohne_rechte(anfrage: dict[str, Any]) -> Antwort:
        if anfrage["data"]["api"] == "SYNO.API.Auth":
            return Antwort(200, {"success": True, "data": {"sid": "s1"}})
        namen.append(anfrage["data"].get("name"))
        return Antwort(200, {"success": False, "error": {"code": 105}})

    namen.clear()
    sitzung.antworten["POST /webapi/entry.cgi"] = ohne_rechte
    with pytest.raises(api.DsmFehler, match="Administrator"):
        await dsm.docker_starten("portainer")
    assert namen == ["portainer"]

    # Container Manager fehlt
    ohne = Sitzung()
    ohne.antworten["POST /webapi/query.cgi"] = lambda anfrage: Antwort(
        200,
        {"success": True, "data": {"SYNO.API.Auth": {"path": "entry.cgi", "maxVersion": 7}}}
        if anfrage["data"]["query"] == "SYNO.API.Auth"
        else {"success": True, "data": {}},
    )
    ohne.antworten["POST /webapi/entry.cgi"] = Antwort(200, {"success": True, "data": {"sid": "s"}})
    dsm = api.DsmApi(ohne, "https://nas:7106", "admin", "pw")
    await dsm.anmelden()
    with pytest.raises(api.DsmFehler, match="Container Manager"):
        await dsm.docker_container()


async def test_docker_hub_hauptversion() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/v2/repositories/library/postgres/tags"] = Antwort(
        200, {"results": [{"name": "18beta1"}, {"name": "17.2"}, {"name": "17"}, {"name": "latest"}]}
    )
    hub = api.DockerHubApi(sitzung)
    assert await hub.hauptversion("library/postgres") == 17
    assert await hub.hauptversion("gibts/nicht") is None
    sitzung.antworten["/v2/repositories/x/y/tags"] = ClientConnectionError("weg")
    assert await hub.hauptversion("x/y") is None


async def test_container_fuer_den_updater() -> None:
    sitzung = Sitzung()
    sitzung.antworten["POST /api/endpoints/2/docker/containers/create"] = Antwort(201, {"Id": "abc", "Warnings": []})
    sitzung.antworten["POST /api/endpoints/2/docker/containers/abc/start"] = Antwort(204, roh="")
    sitzung.antworten["GET /api/endpoints/2/docker/containers/abc/json"] = Antwort(200, {"State": {"Status": "exited"}})
    sitzung.antworten["GET /api/endpoints/2/docker/containers/abc/logs"] = Antwort(200, roh='{"message":"ok"}\r\n')
    sitzung.antworten["DELETE /api/endpoints/2/docker/containers/abc"] = Antwort(204, roh="")
    p = portainer(sitzung)
    assert await p.container_anlegen(2, "pebs-portainer-updater-1", {"Image": "x"}) == "abc"
    anlegen = sitzung.anfragen[-1]
    assert anlegen["params"] == {"name": "pebs-portainer-updater-1"} and anlegen["json"] == {"Image": "x"}
    await p.container_starten(2, "abc")
    assert (await p.container_details(2, "abc"))["State"]["Status"] == "exited"
    assert await p.container_details(2, "fehlt") is None  # 404
    assert await p.container_logs(2, "abc") == '{"message":"ok"}\r\n'
    assert sitzung.anfragen[-1]["params"] == {"stdout": "1", "stderr": "1", "tail": "50"}
    await p.container_entfernen(2, "abc")
    assert sitzung.anfragen[-1]["methode"] == "DELETE" and sitzung.anfragen[-1]["params"] == {"force": "1"}
    sitzung.antworten["POST /api/endpoints/2/docker/containers/create"] = Antwort(200, {"Warnings": []})
    with pytest.raises(api.PortainerFehler, match="nicht angelegt"):
        await p.container_anlegen(2, "x", {})


async def test_docker_hub_tags() -> None:
    sitzung = Sitzung()
    sitzung.antworten["/v2/repositories/portainer/portainer-updater/tags"] = Antwort(
        200, {"results": [{"name": "2.45.4"}, {"name": "latest"}, {"kaputt": 1}]}
    )
    hub = api.DockerHubApi(sitzung)
    assert await hub.tags("portainer/portainer-updater") == ["2.45.4", "latest"]
    assert await hub.tags("gibts/nicht") is None
