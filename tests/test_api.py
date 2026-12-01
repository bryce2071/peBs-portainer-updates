"""Abfragen bei Portainer und GitHub mit nachgebauter Sitzung: Kopfzeilen, Fehlerfälle, ETag, Limit."""

from __future__ import annotations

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
