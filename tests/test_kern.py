"""Abgleich Portainer ↔ GitHub und die Update-Entitäten (mit Attrappen von Home Assistant, Portainer und GitHub)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from aiohttp_attrappe import Antwort, ClientConnectionError
from ha_attrappe import UHR, ConfigEntry, ConfigEntryAuthFailed, FakeHass, HomeAssistantError, UpdateEntityFeature
from nas import SCHLUESSEL, URL, Nas, container
from portainer_updates import update as update_plattform
from portainer_updates.const import (
    CONF_DSM_BENUTZER,
    CONF_DSM_GERAET,
    CONF_DSM_PASSWORT,
    CONF_DSM_URL,
    CONF_SCHLUESSEL,
    CONF_SSL_PRUEFEN,
    CONF_URL,
    DOMAIN,
    OPT_APPS,
)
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
    assert len(nas.github_anfragen("/releases/latest")) == 4
    # für Apps mit Update zusätzlich die Liste der letzten Releases (Paperless, Dawarich, Portainer)
    assert len(nas.github_anfragen("/releases?per_page=50")) == 3
    assert apps["2_portainer"]["installiert"] == "2.33.3" and apps["2_portainer"]["update"]
    # der Zugriffsschlüssel steht nirgends in den Daten
    assert SCHLUESSEL not in repr(kern.data)


async def test_github_nur_im_abstand_und_mit_etag() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert len(nas.github_anfragen()) == 7
    UHR.vor(minutes=15)
    await kern.async_refresh()
    assert len(nas.github_anfragen()) == 7  # noch keine 6 Stunden her – auch nicht für die Listen (404)
    UHR.vor(hours=6)
    await kern.async_refresh()
    anfragen = nas.github_anfragen("/releases/latest")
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
    assert (await paperless.async_release_notes()).endswith("\n\n---\n\n## Fixes")  # oben der Weg zur Karte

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


# ---------------------------------------------------------------- Zwischenversionen, Begleiter, Installieren


def gh(tag: str, body: str) -> dict[str, Any]:
    return {"tag_name": tag, "name": tag, "body": body, "html_url": f"https://github.com/x/releases/tag/{tag}"}


async def test_zwischenversionen_und_begleiter() -> None:
    nas = Nas()
    nas.release_listen["Freika/dawarich"] = [
        gh("1.24.0", "## Breaking changes\n- new env names"),
        gh("1.23.1", "- Requires PostgreSQL 17 or newer"),
        gh("1.23.0", "läuft schon"),
    ]
    nas.hub_tags["postgis/postgis"] = ["18-3.6-alpine", "17-3.5-alpine", "18beta1-3.6"]
    nas.hub_tags["library/postgres"] = ["17", "16"]
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    dawarich = kern.data["apps"]["2_dawarich"]
    assert dawarich["zwischenversionen"] == ["1.24.0", "1.23.1"]
    assert dawarich["notizen"].startswith("## 1.24.0") and "Requires PostgreSQL 17" in dawarich["notizen"]
    assert [(f["version"], f["art"], f["sperrt"]) for f in dawarich["abhaengigkeiten"]] == [
        ("1.24.0", "breaking", False),
    ]
    # „Requires PostgreSQL 17“ – die Datenbank (PostGIS 17) reicht schon
    assert [
        (b["name"], b["container"], b["laeuft"], b["noetig"], b["ergebnis"]) for b in dawarich["begleiter_pruefung"]
    ] == [("PostgreSQL", "dawarich_db", "17", "17", "erfuellt")]
    assert dawarich["install_sperre"] is None and dawarich["install_begleiter"] == []
    assert dawarich["hauptversionssprung"] is False
    db = dawarich["weitere"][0]
    assert (db["hauptversion"], db["neue_hauptversion"]) == (17, 18)
    paperless_db = kern.data["apps"]["2_paperlessngx"]["weitere"][0]
    assert (paperless_db["hauptversion"], paperless_db["neue_hauptversion"]) == (17, None)
    # Paperless ohne Release-Liste (404): Prüfung mit den Notizen der neuesten Version
    assert kern.data["apps"]["2_paperlessngx"]["zwischenversionen"] == []

    # Docker Hub nur einmal am Tag, die Listen nur im GitHub-Abstand
    anzahl_hub, anzahl_listen = len(nas.hub_anfragen()), len(nas.github_anfragen("per_page=50"))
    UHR.vor(hours=7)
    await kern.async_refresh()
    assert len(nas.hub_anfragen()) == anzahl_hub
    assert len(nas.github_anfragen("per_page=50")) == anzahl_listen + 3
    UHR.vor(hours=18)
    await kern.async_refresh()
    assert len(nas.hub_anfragen()) == anzahl_hub + 2


async def test_gestoppter_stack_bleibt() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert kern.data["apps"]["2_dawarich"]["installierbar"]
    # Portainer entfernt beim Stoppen die Container – der Stack bleibt in der Liste
    nas.container = [c for c in nas.container if c["Labels"].get("com.docker.compose.project") != "dawarich"]
    await kern.async_refresh()
    dawarich = kern.data["apps"]["2_dawarich"]
    assert dawarich["zustand"] == "gestoppt" and dawarich["installiert"] == "1.23.0"
    assert "Der Stack dawarich ist gestoppt." in dawarich["hinweise"]
    assert not dawarich["installierbar"] and "erst in Portainer starten" in dawarich["install_grund"]
    # Stack gelöscht → App weg
    nas.stacks = [s for s in nas.stacks if s["Name"] != "dawarich"]
    await kern.async_refresh()
    assert "2_dawarich" not in kern.data["apps"]


async def test_hilfs_container_wird_keine_app() -> None:
    """Nie gestarteter Container ohne Stack (z. B. zum Nachsehen in einem Volume) – keine zweite „Mealie“."""
    nas = Nas()
    hilfe = container("volcheck_tmp3", "ghcr.io/mealie-recipes/mealie:v3.32.0")
    hilfe.update(State="created", Status="Created")
    nas.container.append(hilfe)
    hass, eintrag, kern = kern_bauen(nas)
    # Gerät, das eine ältere Version für ihn angelegt hatte
    hass.geraete.anlegen(eintrag.entry_id, {(DOMAIN, "2_volcheck_tmp3")})
    await kern.async_refresh()
    assert sorted(kern.data["apps"]) == ALLE
    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    assert sorted(e._app_id for e in entitaeten) == ALLE
    kennungen = {k for g in hass.geraete.geraete.values() for _, k in g.identifiers}
    assert "2_volcheck_tmp3" not in kennungen  # beim ersten vollständigen Abgleich aufgeräumt


class SchreibPortainer:
    """Liest über die nachgebaute Portainer-API, schreibt in die Attrappe aus test_installation."""

    SCHREIBEN = {
        "stack",
        "stack_datei",
        "stack_container",
        "image_laden",
        "stack_stoppen",
        "stack_starten",
        "stack_aktualisieren",
    }

    def __init__(self, echt: Any, attrappe: Any) -> None:
        self._echt = echt
        self._attrappe = attrappe

    def __getattr__(self, name: str) -> Any:
        return getattr(self._attrappe if name in self.SCHREIBEN else self._echt, name)


def mit_dsm(eintrag: ConfigEntry, geraet: str | None = "did-1") -> None:
    eintrag.data = {
        **eintrag.data,
        CONF_DSM_URL: "https://192.168.178.2:7106",
        CONF_DSM_BENUTZER: "nutzer",
        CONF_DSM_PASSWORT: "pw",
        CONF_DSM_GERAET: geraet,
    }


async def test_installieren_pruefungen() -> None:
    nas = Nas()
    _, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    dawarich = kern.data["apps"]["2_dawarich"]
    assert dawarich["installierbar"] and dawarich["install_aktion"] == "update"
    assert dawarich["snapshot_bereit"] is False

    with pytest.raises(HomeAssistantError, match="nicht"):
        await kern.async_installieren("2_gibtsnicht")
    # Portainer selbst: über Portainers eigenen Updater
    portainer = kern.data["apps"]["2_portainer"]
    assert portainer["install_aktion"] == "portainer" and portainer["install_image"] == "portainer/portainer-ce:2.45.4"
    with pytest.raises(HomeAssistantError, match="Zugang zur DSM"):
        await kern.async_installieren("2_portainer")
    with pytest.raises(HomeAssistantError, match="Nur Stacks"):
        await kern.async_installieren("2_mealie")  # Stack nicht in Portainer angelegt
    with pytest.raises(HomeAssistantError, match="passt nicht"):
        await kern.async_installieren("2_dawarich", version="1.25.0")
    with pytest.raises(HomeAssistantError, match="Zugang zur DSM"):
        await kern.async_installieren("2_dawarich", snapshot=True)

    dawarich["hauptversionssprung"] = True
    with pytest.raises(HomeAssistantError, match="Hauptversion"):
        await kern.async_installieren("2_dawarich", snapshot=False)
    dawarich["hauptversionssprung"] = False
    dawarich["begleiter_pruefung"] = [{"name": "Redis", "ergebnis": "unklar", "aktion": None}]
    with pytest.raises(HomeAssistantError, match="bestätigen"):
        await kern.async_installieren("2_dawarich", snapshot=False)
    dawarich["begleiter_pruefung"] = []
    dawarich["install_sperre"] = "Erst die Datenbank aktualisieren: Dawarich 1.24.0 braucht PostgreSQL 18 oder neuer."
    with pytest.raises(HomeAssistantError, match="Erst die Datenbank aktualisieren.*bewusst übergehen"):
        await kern.async_installieren("2_dawarich", snapshot=False, bestaetigt=True)
    assert kern.laeufe == {}
    with pytest.raises(HomeAssistantError, match="Für diese App wartet gerade keine Frage"):
        kern.antworten("2_dawarich", True)


async def test_installieren_ueber_kern() -> None:
    from test_installation import Dsm, Portainer

    nas = Nas()
    hass, eintrag, kern = kern_bauen(nas)
    mit_dsm(eintrag)
    await kern.async_refresh()
    attrappe, dsm = Portainer(), Dsm()
    dsm.geraet = "did-neu"  # die DSM vergibt eine neue Gerätefreigabe → wird gespeichert
    kern.portainer = SchreibPortainer(kern.portainer, attrappe)  # type: ignore[assignment]
    kern._dsm = lambda: dsm  # type: ignore[method-assign]

    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    entitaet = next(e for e in entitaeten if e._app_id == "2_dawarich")
    merkmale = entitaet.supported_features
    # Installieren nur in der Karte: im Update-Dialog von Home Assistant kein „Installieren“ (und keine Sicherung)
    assert not merkmale & UpdateEntityFeature.INSTALL and merkmale & UpdateEntityFeature.PROGRESS
    assert not merkmale & UpdateEntityFeature.BACKUP and merkmale & UpdateEntityFeature.RELEASE_NOTES
    with pytest.raises(HomeAssistantError, match="in der Karte"):
        await entitaet.async_install("1.24.0", backup=True)
    mealie = next(e for e in entitaeten if e._app_id == "2_mealie")  # latest → nur festschreiben, kein HA-Update
    assert mealie.supported_features == UpdateEntityFeature.RELEASE_NOTES

    # Fortschritt während des Laufs
    gesehen: list[tuple[bool, int | None]] = []
    kern.async_add_listener(lambda: gesehen.append((entitaet.in_progress, entitaet.update_percentage)))
    await kern.async_installieren("2_dawarich", version="1.24.0", snapshot=True)  # aus der Karte

    lauf = kern.laeufe["2_dawarich"]
    assert lauf["status"] == "fertig" and lauf["snapshots"] == ["docker: GMT+01-2026.12.01-20.31.05"]
    assert (True, 0) in gesehen and any(laeuft and 0 < (p or 0) < 100 for laeuft, p in gesehen)
    assert entitaet.in_progress is False and entitaet.update_percentage is None
    attribute = entitaet.extra_state_attributes
    assert attribute["lauf"]["status"] == "fertig" and attribute["lauf"] is not kern.laeufe["2_dawarich"]
    assert attribute["installation_laeuft"] is False
    assert eintrag.data[CONF_DSM_GERAET] == "did-neu"
    assert "freikin/dawarich:1.24.0" in attrappe.datei

    # nach 12 Stunden verschwindet das Ergebnis
    UHR.vor(hours=13)
    await kern.async_refresh()
    assert kern.laeufe == {}


async def test_nur_ein_update_gleichzeitig_und_ha_dialog() -> None:
    from test_installation import Portainer

    nas = Nas()
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    attrappe = Portainer()
    weiter = asyncio.Event()
    laden = attrappe.image_laden

    async def langsam(umgebung: Any, image: str) -> None:
        await weiter.wait()
        await laden(umgebung, image)

    attrappe.image_laden = langsam  # type: ignore[method-assign]
    kern.portainer = SchreibPortainer(kern.portainer, attrappe)  # type: ignore[assignment]
    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    entitaet = next(e for e in entitaeten if e._app_id == "2_dawarich")
    assert not entitaet.supported_features & UpdateEntityFeature.BACKUP  # kein DSM-Zugang

    await kern.async_installieren("2_dawarich", snapshot=False, warten=False)  # aus der Karte: im Hintergrund
    await asyncio.sleep(0)
    assert kern.installation_laeuft and entitaet.in_progress
    assert entitaet.extra_state_attributes["installation_laeuft"] is True
    with pytest.raises(HomeAssistantError, match="schon ein Update"):
        await kern.async_installieren("2_paperlessngx", snapshot=False)
    weiter.set()
    await hass.aufgaben[-1]
    assert kern.laeufe["2_dawarich"]["status"] == "fertig" and not kern.installation_laeuft
    schritt = next(s for s in kern.laeufe["2_dawarich"]["schritte"] if s["id"] == "snapshot")
    assert schritt["text"] == "Snapshot – nicht eingerichtet (Optionen der Integration → Snapshot vor Updates)"

    with pytest.raises(HomeAssistantError, match="Nur Stacks"):  # Stack nicht in Portainer angelegt
        await kern.async_installieren("2_mealie", snapshot=False)
    kern.data["apps"]["2_paperlessngx"]["hauptversionssprung"] = True
    with pytest.raises(HomeAssistantError, match="in der Karte prüfen und bestätigen"):
        await kern.async_installieren("2_paperlessngx", snapshot=False)


class SelbstPortainer:
    """Echte (nachgebaute) Portainer-API, aber Version, Images und Container über die Attrappe aus test_installation."""

    UEBER_ATTRAPPE = {
        "version",
        "image_laden",
        "container_anlegen",
        "container_starten",
        "container_details",
        "container_logs",
        "container_entfernen",
    }

    def __init__(self, echt: Any, attrappe: Any) -> None:
        self._echt = echt
        self._attrappe = attrappe

    def __getattr__(self, name: str) -> Any:
        return getattr(self._attrappe if name in self.UEBER_ATTRAPPE else self._echt, name)


async def test_portainer_aktualisiert_sich_selbst() -> None:
    from test_installation import PortainerServer

    nas = Nas()
    nas.hub_tags["portainer/portainer-updater"] = ["latest", "2.45.4", "2.39.1"]
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    assert kern.data["apps"]["2_portainer"]["install_aktion"] == "portainer"

    server = PortainerServer()
    weiter = asyncio.Event()
    starten = server.container_starten

    async def starten_wenn_erlaubt(umgebung: Any, container_id: str) -> None:
        await weiter.wait()
        await starten(umgebung, container_id)

    async def schnell(sekunden: float) -> None:
        await asyncio.sleep(0)

    server.container_starten = starten_wenn_erlaubt  # type: ignore[method-assign]
    kern.portainer = SelbstPortainer(kern.portainer, server)  # type: ignore[assignment]
    kern.schlafen = schnell  # type: ignore[assignment]
    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    entitaet = next(e for e in entitaeten if e._app_id == "2_portainer")
    assert entitaet.supported_features & UpdateEntityFeature.PROGRESS

    await kern.async_installieren("2_portainer", snapshot=False, warten=False)
    await asyncio.sleep(0)
    assert kern.laeufe["2_portainer"]["aktion"] == "portainer" and entitaet.in_progress

    # solange Portainer sich erneuert, ruht der Abgleich – sonst wären alle Apps kurz „nicht verfügbar“
    vorher = kern.data
    nas.sitzung.antworten["/api/endpoints"] = Antwort(502, {})
    await kern.async_refresh()
    assert kern.last_update_success and kern.data is vorher

    nas.sitzung.antworten["/api/endpoints"] = lambda kopf: Antwort(200, [{"Id": 2, "Name": "local", "Type": 1}])
    weiter.set()
    await hass.aufgaben[-1]
    lauf = kern.laeufe["2_portainer"]
    assert lauf["status"] == "fertig", lauf["meldung"]
    assert server.konfig["Image"] == "portainer/portainer-updater:2.45.4"
    # danach wieder normal abgeglichen: Portainer meldet die neue Version
    portainer = kern.data["apps"]["2_portainer"]
    assert portainer["installiert"] == "2.45.4" and not portainer["update"] and not entitaet.in_progress


async def test_notizen_der_installierten_version() -> None:
    nas = Nas()
    nas.release_listen["Freika/dawarich"] = [gh("1.24.0", "neu"), gh("1.23.0", "## Aus der Liste")]
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    anzahl = len(nas.github_anfragen())

    # aktuell (Mealie 3.31.0 ist die neueste): aus der neuesten Version, ohne weitere Anfrage
    mealie = await kern.installierte_notizen("2_mealie")
    assert (mealie["version"], mealie["notizen"]) == ("3.31.0", "Mealie")
    # Update da (Dawarich 1.23.0 → 1.24.0), 1.23.0 steht in der Liste der letzten Releases
    dawarich = await kern.installierte_notizen("2_dawarich")
    assert (dawarich["version"], dawarich["notizen"]) == ("1.23.0", "## Aus der Liste")
    assert len(nas.github_anfragen()) == anzahl

    # Paperless 3.5.1 steht in keiner Liste: gezielt nach dem Tag fragen – erst 3.5.1, dann v3.5.1 – und merken
    nas.sitzung.antworten["/repos/paperless-ngx/paperless-ngx/releases/tags/v3.5.1"] = Antwort(
        200, gh("v3.5.1", "## Alte Fixes")
    )
    paperless = await kern.installierte_notizen("2_paperlessngx")
    assert (paperless["version"], paperless["notizen"]) == ("3.5.1", "## Alte Fixes")
    assert paperless["url"] == "https://github.com/x/releases/tag/v3.5.1"
    assert [a["url"].rsplit("/", 1)[1] for a in nas.github_anfragen("/releases/tags/")] == ["3.5.1", "v3.5.1"]
    await kern.installierte_notizen("2_paperlessngx")
    assert len(nas.github_anfragen("/releases/tags/")) == 2

    # ohne Repo oder unbekannte App: nichts
    assert await kern.installierte_notizen("2_eigenbau") is None
    assert await kern.installierte_notizen("gibt_es_nicht") is None


async def test_notizen_der_installierten_version_ohne_treffer_und_limit() -> None:
    nas = Nas()
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()

    # kein Release zu 3.5.1: None, gemerkt bis zum GitHub-Abstand
    assert await kern.installierte_notizen("2_paperlessngx") is None
    assert len(nas.github_anfragen("/releases/tags/")) == 2
    UHR.vor(hours=1)
    assert await kern.installierte_notizen("2_paperlessngx") is None
    assert len(nas.github_anfragen("/releases/tags/")) == 2
    UHR.vor(hours=6)

    # Abfragelimit: nichts merken, bis zum genannten Zeitpunkt pausieren
    reset = str(int(UHR.jetzt.timestamp()) + 3600)
    nas.sitzung.antworten["/repos/paperless-ngx/paperless-ngx/releases/tags/3.5.1"] = Antwort(
        403, {"message": "rate limit"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": reset}
    )
    assert await kern.installierte_notizen("2_paperlessngx") is None
    anzahl = len(nas.github_anfragen("/releases/tags/"))
    assert await kern.installierte_notizen("2_paperlessngx") is None
    assert len(nas.github_anfragen("/releases/tags/")) == anzahl
    UHR.vor(hours=2)
    del nas.sitzung.antworten["/repos/paperless-ngx/paperless-ngx/releases/tags/3.5.1"]
    nas.sitzung.antworten["/repos/paperless-ngx/paperless-ngx/releases/tags/v3.5.1"] = Antwort(
        200, gh("v3.5.1", "jetzt da")
    )
    assert (await kern.installierte_notizen("2_paperlessngx"))["notizen"] == "jetzt da"


async def test_begleiter_aus_den_release_notes() -> None:
    nas = Nas()
    nas.container.append(container("dawarich_redis", "redis:7.0-alpine", "dawarich", "dawarich_redis"))
    nas.release_listen["Freika/dawarich"] = [gh("1.24.0", "- Redis 7.2 or newer is required"), gh("1.23.0", "alt")]
    nas.hub_tags["library/redis"] = ["8.2-alpine", "7.4-alpine", "7.2-alpine", "7.0-alpine", "7.4.1-alpine"]
    nas.sitzung.antworten["/v2/repositories/library/redis/tags"] = nas._hub("library/redis")
    _, _, kern = kern_bauen(nas)
    await kern.async_refresh()
    dawarich = kern.data["apps"]["2_dawarich"]
    # Redis zu alt → wird mit dem Update umgestellt (neueste 7.x mit -alpine), keine Sperre
    assert [(b["name"], b["laeuft"], b["noetig"], b["ergebnis"], b["aktion"]) for b in dawarich["begleiter_pruefung"]] == [
        ("Redis", "7.0", "7.2", "muss", "mitziehen")
    ]
    assert dawarich["install_begleiter"] == [
        {"container": "dawarich_redis", "name": "Redis", "alt": "redis:7.0-alpine", "neu": "redis:7.4-alpine"}
    ]
    assert dawarich["install_sperre"] is None and dawarich["installierbar"]

    # die Datenbank muss neuer sein → gesperrt, mit klarer Begründung
    nas.release_listen["Freika/dawarich"] = [
        gh("1.24.0", "Requires PostgreSQL 18 or newer"),
        gh("1.23.1", "Fixes"),
        gh("1.23.0", "alt"),
    ]
    await kern.async_pruefen()
    dawarich = kern.data["apps"]["2_dawarich"]
    assert dawarich["install_sperre"] == (
        "Erst die Datenbank aktualisieren: Dawarich 1.24.0 braucht PostgreSQL 18 oder neuer, dawarich_db läuft mit "
        "17. Dafür müssen die Daten umziehen – das macht die Integration noch nicht selbst."
    )
    with pytest.raises(HomeAssistantError, match="Erst die Datenbank"):
        await kern.async_installieren("2_dawarich", snapshot=False)


async def test_update_dialog_zeigt_weg_zur_karte() -> None:
    nas = Nas()
    nas.release_listen["Freika/dawarich"] = [gh("1.24.0", "## Neu"), gh("1.23.0", "alt")]
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    entitaet = next(e for e in entitaeten if e._app_id == "2_dawarich")

    # noch nicht bekannt, wo die Karte steht: Hinweis ohne Link
    notizen = await entitaet.async_release_notes()
    hinweis, rest = notizen.split("\n\n---\n\n", 1)
    assert hinweis == (
        "**Updates startest du in der Karte „App-Updates“** – mit Snapshot, Begleiter-Prüfung und Rückfrage. "
        "Du findest sie im Dashboard."
    )
    assert rest == kern.release_notizen("2_dawarich")
    # die Karte hat ihren Ort gemeldet: mit Link
    hass.data.setdefault("portainer_updates", {})["karte_pfad"] = "/lovelace/portainer-updates"
    notizen = await entitaet.async_release_notes()
    assert notizen.split("\n\n---\n\n", 1)[0].endswith("Rückfrage. [Zur Karte →](/lovelace/portainer-updates)")
    # die Karte holt die Notizen ohne den Hinweis
    assert "Updates startest du" not in kern.release_notizen("2_dawarich")


async def test_verbund_meldet_installierte_version() -> None:
    """peBs-Verbund (ab 1.16.0): Ist die Version installiert, auf die das Update wartete, geht eine Meldung mit dem
    Schlüssel aus „Weitergeben“ („Vor dem Update prüfen“) an die Zentrale im peBs Assistenten."""
    from types import SimpleNamespace

    from portainer_updates import logik

    nas = Nas()
    hass, eintrag, kern = kern_bauen(nas)
    await kern.async_refresh()
    gemeldet: list[dict[str, Any]] = []

    async def aufrufen(domain: str, dienst: str, daten: dict[str, Any], blocking: bool = False) -> None:
        gemeldet.append({"dienst": f"{domain}.{dienst}", **daten})

    hass.services = SimpleNamespace(has_service=lambda d, s: (d, s) == ("pebs_assistent", "verbund_status"),
                                    async_call=aufrufen)
    entitaeten: list[Any] = []
    await update_plattform.async_setup_entry(hass, eintrag, entitaeten.extend)
    paperless = next(e for e in entitaeten if e._app_id == "2_paperlessngx")
    paperless.entity_id = "update.paperless_ngx"
    paperless._handle_coordinator_update()  # wartet auf 3.5.2
    assert gemeldet == [] and paperless.geschrieben == 1
    kern.data["apps"]["2_paperlessngx"]["installiert"] = "3.5.2"
    paperless._handle_coordinator_update()
    await asyncio.gather(*hass.aufgaben)
    assert len(gemeldet) == 1
    m = gemeldet[0]
    assert m["dienst"] == "pebs_assistent.verbund_status" and m["herkunft"] == "portainer_updates"
    assert m["id"] == "pruefen:update.paperless_ngx:3.5.2" and m["status"] == "erledigt"
    assert m["schluessel"] == logik.wg_schluessel("peBs Portainer-Updates", "pruefen:update.paperless_ngx:3.5.2")
    paperless._handle_coordinator_update()  # nichts wartet mehr – keine zweite Meldung
    await asyncio.gather(*hass.aufgaben)
    assert len(gemeldet) == 1
    assert logik.wg_schluessel("peBs Kontoauszüge", "hinweis:neu:777e94a5") == "w1hgpxyn"

