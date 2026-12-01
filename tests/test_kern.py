"""Abgleich Portainer ↔ GitHub und die Update-Entitäten (mit Attrappen von Home Assistant, Portainer und GitHub)."""

from __future__ import annotations

from typing import Any

import pytest
from aiohttp_attrappe import Antwort, ClientConnectionError
from ha_attrappe import UHR, ConfigEntry, ConfigEntryAuthFailed, FakeHass
from nas import SCHLUESSEL, URL, Nas, container
from portainer_updates import update as update_plattform
from portainer_updates.const import CONF_SCHLUESSEL, CONF_SSL_PRUEFEN, CONF_URL, OPT_APPS
from portainer_updates.kern import PortainerUpdatesKern

ALLE = ["2_dawarich", "2_eigenbau", "2_mealie", "2_paperlessngx", "2_portainer"]


def kern_bauen(
    nas: Nas, optionen: dict[str, Any] | None = None, schluessel: str = SCHLUESSEL
) -> tuple[FakeHass, ConfigEntry, PortainerUpdatesKern]:
    hass = FakeHass(nas.sitzung)
    eintrag = ConfigEntry({CONF_URL: URL, CONF_SCHLUESSEL: schluessel, CONF_SSL_PRUEFEN: True}, optionen or {})
    kern = PortainerUpdatesKern(hass, eintrag)
    eintrag.runtime_data = kern
    return hass, eintrag, kern


async def test_abgleich() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert kern.last_update_success and kern.data["vollstaendig"]
    apps = kern.data["apps"]
    assert sorted(apps) == ALLE

    paperless = apps["2_paperlessngx"]
    assert paperless["update"] and paperless["installiert"] == "3.5.1" and paperless["neueste"] == "3.5.2"
    assert paperless["neues_image"] == "ghcr.io/paperless-ngx/paperless-ngx:3.5.2"
    assert paperless["portainer_url"].startswith(URL + "/#!/2/docker/stacks/paperlessngx?id=7")
    assert paperless["notizen"] == "## Fixes"

    assert apps["2_mealie"]["update"] is False and apps["2_mealie"]["installiert"] == "3.31.0"
    assert apps["2_dawarich"]["update"] and apps["2_dawarich"]["neues_image"] == "freikin/dawarich:1.24.0"
    assert apps["2_eigenbau"]["repo"] is None
    assert any("Kein GitHub-Repo" in h for h in apps["2_eigenbau"]["hinweise"])
    assert len(nas.github_anfragen()) == 4
    assert apps["2_portainer"]["installiert"] == "2.33.3" and apps["2_portainer"]["update"]
    # der Zugriffsschlüssel steht nirgends in den Daten
    assert SCHLUESSEL not in repr(kern.data)


async def test_github_nur_im_abstand_und_mit_etag() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert len(nas.github_anfragen()) == 4
    UHR.vor(minutes=15)
    await kern.async_refresh()
    assert len(nas.github_anfragen()) == 4  # noch keine 6 Stunden her
    UHR.vor(hours=6)
    await kern.async_refresh()
    anfragen = nas.github_anfragen()
    assert len(anfragen) == 8 and all(a["headers"].get("If-None-Match") for a in anfragen[4:])
    assert kern.data["apps"]["2_paperlessngx"]["neueste"] == "3.5.2"  # 304 = unverändert, alte Version bleibt

    nas.releases["paperless-ngx/paperless-ngx"] = {"tag_name": "v3.5.3", "body": "neu"}
    await kern.async_pruefen()  # „Jetzt prüfen“ fragt sofort
    assert kern.data["apps"]["2_paperlessngx"]["neueste"] == "3.5.3"
    assert kern.data["apps"]["2_paperlessngx"]["notizen"] == "neu"


async def test_github_limit_pausiert() -> None:
    nas = Nas()
    nas.limit = True
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert kern.last_update_success
    paperless = kern.data["apps"]["2_paperlessngx"]
    assert paperless["neueste"] is None and any("Abfragelimit" in h for h in paperless["hinweise"])
    anzahl = len(nas.github_anfragen())
    assert anzahl == 1  # nach der ersten Ablehnung nicht weiter fragen
    UHR.vor(minutes=15)
    await kern.async_refresh()
    assert len(nas.github_anfragen()) == anzahl  # Pause bis zum genannten Zeitpunkt
    nas.limit = False
    UHR.vor(hours=1)
    await kern.async_refresh()
    assert kern.data["apps"]["2_paperlessngx"]["neueste"] == "3.5.2"


async def test_ohne_releases_versions_tags() -> None:
    nas = Nas()
    del nas.releases["Freika/dawarich"]
    nas.sitzung.antworten["/repos/Freika/dawarich/tags?per_page=100"] = Antwort(
        200, [{"name": "1.25.0-rc.1"}, {"name": "1.24.1"}, {"name": "1.9.0"}]
    )
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    dawarich = kern.data["apps"]["2_dawarich"]
    assert dawarich["neueste"] == "1.24.1" and dawarich["update"]


async def test_github_voruebergehend_weg() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    nas.sitzung.antworten["/repos/paperless-ngx/paperless-ngx/releases/latest"] = ClientConnectionError("weg")
    UHR.vor(hours=7)
    await kern.async_refresh()
    paperless = kern.data["apps"]["2_paperlessngx"]
    assert paperless["neueste"] == "3.5.2" and paperless["github_fehler"] is None  # alte Version bleibt


async def test_anmeldung_abgelehnt() -> None:
    _, _, kern = kern_bauen(Nas(), schluessel="falsch")
    with pytest.raises(ConfigEntryAuthFailed):
        await kern._async_update_data()


async def test_portainer_nicht_erreichbar() -> None:
    nas = Nas()
    nas.sitzung.antworten["/api/endpoints"] = ClientConnectionError("weg")
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert kern.last_update_success is False


async def test_entitaeten_neu_und_aufraeumen() -> None:
    nas = Nas()
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    entitaeten: list[Any] = []

    def hinzufuegen(neue: list[Any]) -> None:
        entitaeten.extend(neue)
        for e in neue:  # Geräte anlegen wie Home Assistant
            hass.geraete.anlegen(eintrag.entry_id, e._attr_device_info["identifiers"])

    await update_plattform.async_setup_entry(hass, eintrag, hinzufuegen)
    assert sorted(e._app_id for e in entitaeten) == ALLE

    paperless = next(e for e in entitaeten if e._app_id == "2_paperlessngx")
    assert paperless._attr_unique_id == "e1_2_paperlessngx"
    assert (paperless.installed_version, paperless.latest_version) == ("3.5.1", "3.5.2")
    assert paperless.release_url.endswith("/v3.5.2") and paperless.title == "Paperless-ngx"
    assert paperless.entity_picture == "https://github.com/paperless-ngx.png?size=96"
    assert paperless.available
    attribute = paperless.extra_state_attributes
    assert attribute["portainer_updates"] is True and attribute["neues_image"].endswith(":3.5.2")
    assert attribute["anleitung"] and attribute["update_verfuegbar"] is True
    assert await paperless.async_release_notes() == "## Fixes"

    # ein Stack verschwindet aus Portainer → Gerät weg
    nas.container = [c for c in nas.container if c["Labels"].get("com.docker.compose.project") != "eigenbau"]
    await kern.async_refresh()
    kennungen = {k for g in hass.geraete.geraete.values() for _, k in g.identifiers}
    assert "2_eigenbau" not in kennungen and "2_paperlessngx" in kennungen

    # ein neuer Stack erscheint von selbst
    nas.container.append(container("freshrss", "freshrss/freshrss:1.31.0", "freshrss", "freshrss"))
    nas.releases["FreshRSS/FreshRSS"] = {"tag_name": "1.31.0", "body": ""}
    nas.sitzung.antworten["/repos/FreshRSS/FreshRSS/releases/latest"] = nas._github("FreshRSS/FreshRSS")
    await kern.async_refresh()
    freshrss = next(e for e in entitaeten if e._app_id == "2_freshrss")
    assert freshrss.installed_version == freshrss.latest_version == "1.31.0"

    # ausgeblendet → Gerät weg, Entität nicht mehr verfügbar
    eintrag.options = {OPT_APPS: {"2_mealie": {"aus": True}}}
    await kern.async_refresh()
    mealie = next(e for e in entitaeten if e._app_id == "2_mealie")
    assert not mealie.available
    kennungen = {k for g in hass.geraete.geraete.values() for _, k in g.identifiers}
    assert "2_mealie" not in kennungen

    # eine Umgebung antwortet nicht → nichts entfernen
    nas.sitzung.antworten["/api/endpoints/2/docker/containers/json"] = Antwort(500, {})
    vorher = len(hass.geraete.geraete)
    await kern.async_refresh()
    assert len(hass.geraete.geraete) == vorher
