"""Reine Logik: Images, Versionen, Apps aus Portainer, GitHub-Antworten, Hinweise und Anleitung."""

from __future__ import annotations

from typing import Any

import pytest
from portainer_updates import logik

UMGEBUNG = {"id": 2, "name": "local"}


def container(name: str, image: str, projekt: str | None = None, dienst: str | None = None, **labels: str) -> dict:
    alle = dict(labels)
    if projekt:
        alle["com.docker.compose.project"] = projekt
        alle["com.docker.compose.service"] = dienst or name
    return {"umgebung": UMGEBUNG, "daten": {"Names": [f"/{name}"], "Image": image, "Labels": alle, "State": "running"}}


def quelle(url: str) -> dict[str, str]:
    return {"org.opencontainers.image.source": url}


def mit_labels(eintrag: dict, labels: dict[str, str]) -> dict:
    eintrag["daten"]["Labels"].update(labels)
    return eintrag


# ---------------------------------------------------------------- Versionen


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("v3.5.1", "3.5.1"),
        ("3.5.1", "3.5.1"),
        ("1.24.0", "1.24.0"),
        ("v3.31.0", "3.31.0"),
        ("2.20", "2.20"),
        ("3.6.0-beta.1", "3.6.0-beta.1"),
        ("1.2.3+build.5", "1.2.3"),
        ("latest", None),
        ("16", None),
        ("", None),
        (None, None),
        ("nightly", None),
    ],
)
def test_version_normal(text: Any, erwartet: str | None) -> None:
    assert logik.version_normal(text) == erwartet


@pytest.mark.parametrize(
    ("neu", "alt", "erwartet"),
    [
        ("3.5.2", "3.5.1", True),
        ("v3.5.2", "3.5.1", True),
        ("3.5.1", "v3.5.1", False),
        ("1.15.10", "1.15.3", True),
        ("1.15.3", "1.15.10", False),
        ("3.31.0", "3.4.0", True),
        ("3.6.0", "3.6.0-beta.1", True),
        ("3.6.0-beta.1", "3.6.0", False),
        ("3.6.0-beta.2", "3.6.0-beta.1", True),
        ("3.6.0-rc.1", "3.6.0-beta.9", True),
        ("1.31.0-ls1000", "1.31.0-ls999", True),
        ("1.31.0-ls334", "1.31.0-ls335", False),
        ("2.20.0", "2.20", False),
        ("latest", "3.5.1", False),
        ("3.5.1", None, False),
    ],
)
def test_ist_neuer(neu: Any, alt: Any, erwartet: bool) -> None:
    assert logik.ist_neuer(neu, alt) is erwartet


# ---------------------------------------------------------------- Images


@pytest.mark.parametrize(
    ("image", "registry", "repository", "tag", "basis"),
    [
        (
            "ghcr.io/paperless-ngx/paperless-ngx:3.5.1",
            "ghcr.io",
            "paperless-ngx/paperless-ngx",
            "3.5.1",
            "ghcr.io/paperless-ngx/paperless-ngx",
        ),
        ("postgres:17", "docker.io", "library/postgres", "17", "postgres"),
        ("docker.io/library/redis:8", "docker.io", "library/redis", "8", "docker.io/library/redis"),
        ("freikin/dawarich", "docker.io", "freikin/dawarich", "latest", "freikin/dawarich"),
        (
            "registry.local:5000/team/app:1.2.3",
            "registry.local:5000",
            "team/app",
            "1.2.3",
            "registry.local:5000/team/app",
        ),
        ("localhost/app", "localhost", "app", "latest", "localhost/app"),
    ],
)
def test_image_zerlegen(image: str, registry: str, repository: str, tag: str, basis: str) -> None:
    bild = logik.image_zerlegen(image)
    assert (bild["registry"], bild["repository"], bild["tag"], bild["basis"]) == (registry, repository, tag, basis)


def test_image_mit_digest_und_image_id() -> None:
    bild = logik.image_zerlegen("ghcr.io/a/b@sha256:abc")
    assert bild["tag"] is None and bild["digest"] == "sha256:abc" and bild["repository"] == "a/b"
    unbekannt = logik.image_zerlegen("sha256:1234")
    assert unbekannt["repository"] is None and unbekannt["tag"] is None


def test_installierte_version() -> None:
    assert logik.installierte_version("3.5.1", {}) == ("3.5.1", "tag")
    assert logik.installierte_version("latest", {"org.opencontainers.image.version": "v3.31.0"}) == ("3.31.0", "label")
    assert logik.installierte_version("3", {"org.opencontainers.image.version": "3.5.1"}) == ("3.5.1", "label")
    assert logik.installierte_version("2.20", {}) == ("2.20", "tag")
    assert logik.installierte_version("latest", {"org.opencontainers.image.version": "dev"}) == (None, None)
    assert logik.installierte_version("latest", None) == (None, None)


def test_github_repo() -> None:
    bild = logik.image_zerlegen("ghcr.io/immich-app/immich-server:v2.0.0")
    assert logik.github_repo(bild, quelle("https://github.com/immich-app/immich")) == ("immich-app/immich", "label")
    assert logik.github_repo(bild, {}) == ("immich-app/immich-server", "ghcr")
    assert logik.github_repo(logik.image_zerlegen("freikin/dawarich:latest"), {}) == ("Freika/dawarich", "tabelle")
    assert logik.github_repo(logik.image_zerlegen("postgres:16"), {}) == (None, None)
    assert logik.github_repo(
        logik.image_zerlegen("x/y"), {"org.label-schema.vcs-url": "git@github.com:Owner/Repo.git"}
    ) == ("Owner/Repo", "label")


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("Freika/dawarich", "Freika/dawarich"),
        (" https://github.com/FreshRSS/FreshRSS/releases ", "FreshRSS/FreshRSS"),
        ("https://github.com/a/b.git", "a/b"),
        ("nur-ein-name", None),
        ("", None),
        (None, None),
    ],
)
def test_repo_normal(text: Any, erwartet: str | None) -> None:
    assert logik.repo_normal(text) == erwartet


def test_neues_tag_schreibweise() -> None:
    assert logik.neues_tag("3.5.1", "3.5.2", "v3.5.2", "paperless-ngx/paperless-ngx") == "3.5.2"
    assert logik.neues_tag("v3.31.0", "3.32.0", "v3.32.0", "mealie-recipes/mealie") == "v3.32.0"
    # ohne festes Tag im Stack: Tabelle, sonst Schreibweise von GitHub
    assert logik.neues_tag(None, "3.5.2", "v3.5.2", "paperless-ngx/paperless-ngx") == "3.5.2"
    assert logik.neues_tag(None, "3.32.0", "v3.32.0", "mealie-recipes/mealie") == "v3.32.0"
    assert logik.neues_tag(None, "1.25.0", "1.25.0", "Freika/dawarich") == "1.25.0"


# ---------------------------------------------------------------- Apps


def portainer_beispiel() -> list[dict]:
    return [
        container(
            "paperlessngx-webserver-1",
            "ghcr.io/paperless-ngx/paperless-ngx:3.5.1",
            "paperlessngx",
            "webserver",
            **quelle("https://github.com/paperless-ngx/paperless-ngx"),
        ),
        container("paperlessngx-broker-1", "docker.io/library/redis:8", "paperlessngx", "broker"),
        container("paperlessngx-db-1", "docker.io/library/postgres:17", "paperlessngx", "db"),
        container("paperlessngx-gotenberg-1", "docker.io/gotenberg/gotenberg:8.20", "paperlessngx", "gotenberg"),
        mit_labels(
            container("mealie", "ghcr.io/mealie-recipes/mealie:latest", "mealie", "mealie"),
            {"org.opencontainers.image.version": "v3.31.0", **quelle("https://github.com/mealie-recipes/mealie")},
        ),
        container("mealie-postgres", "postgres:latest", "mealie", "postgres"),
        container("dawarich_app", "freikin/dawarich:latest", "dawarich", "dawarich_app"),
        container("dawarich_sidekiq", "freikin/dawarich:latest", "dawarich", "dawarich_sidekiq"),
        container("dawarich_db", "postgis/postgis:17-3.5-alpine", "dawarich", "dawarich_db"),
        container("dawarich_redis", "redis:7.4-alpine", "dawarich", "dawarich_redis"),
        container("freshrss", "freshrss/freshrss:1.31.0", "freshrss", "freshrss"),
        container("portainer", "portainer/portainer-ce:2.33.3"),
    ]


def test_apps_bilden() -> None:
    apps = logik.apps_bilden(portainer_beispiel())
    assert sorted(apps) == ["2_dawarich", "2_freshrss", "2_mealie", "2_paperlessngx", "2_portainer"]

    paperless = apps["2_paperlessngx"]
    assert paperless["name"] == "Paperless-ngx"
    assert paperless["container"] == "paperlessngx-webserver-1"
    assert paperless["installiert"] == "3.5.1" and paperless["fest"] and not paperless["beweglich"]
    assert paperless["repo"] == "paperless-ngx/paperless-ngx"
    assert [c["name"] for c in paperless["weitere"]] == [
        "paperlessngx-broker-1",
        "paperlessngx-db-1",
        "paperlessngx-gotenberg-1",
    ]
    assert paperless["weitere"][1]["datenbank"] and not paperless["weitere"][1]["beweglich"]

    mealie = apps["2_mealie"]
    assert mealie["installiert"] == "3.31.0" and mealie["installiert_quelle"] == "label"
    assert mealie["beweglich"] and not mealie["fest"]

    dawarich = apps["2_dawarich"]
    assert dawarich["container"] == "dawarich_app"
    assert dawarich["repo"] == "Freika/dawarich" and dawarich["installiert"] is None

    portainer = apps["2_portainer"]
    assert portainer["art"] == "container" and portainer["stack"] is None
    assert portainer["name"] == "Portainer" and portainer["installiert"] == "2.33.3"


def test_optionen_ueberschreiben() -> None:
    optionen = {
        "2_dawarich": {"haupt": "dawarich_sidekiq", "name": "Standortverlauf", "hinweis": "Erst Sidekiq prüfen"},
        "2_freshrss": {"repo": "https://github.com/FreshRSS/FreshRSS", "aus": True},
    }
    apps = logik.apps_bilden(portainer_beispiel(), optionen)
    assert apps["2_dawarich"]["container"] == "dawarich_sidekiq"
    assert apps["2_dawarich"]["name"] == "Standortverlauf"
    assert apps["2_dawarich"]["hinweis"] == "Erst Sidekiq prüfen"
    assert apps["2_freshrss"]["repo"] == "FreshRSS/FreshRSS" and apps["2_freshrss"]["repo_quelle"] == "option"
    assert apps["2_freshrss"]["ausgeblendet"] is True


def test_nur_helfer_im_stack() -> None:
    apps = logik.apps_bilden([container("db", "postgres:16", "nurdb", "db")])
    assert apps["2_nurdb"]["container"] == "db" and apps["2_nurdb"]["repo"] is None


def mit_zustand(eintrag: dict, zustand: str) -> dict:
    eintrag["daten"]["State"] = zustand
    return eintrag


def test_nie_gestartete_einzel_container_sind_keine_app() -> None:
    # Hilfs-Container mit dem Image von Mealie, nie gestartet (z. B. um in ein Volume zu schauen)
    hilfe = mit_zustand(container("volcheck_tmp3", "ghcr.io/mealie-recipes/mealie:v3.32.0"), "created")
    apps = logik.apps_bilden(portainer_beispiel() + [hilfe])
    assert sorted(apps) == ["2_dawarich", "2_freshrss", "2_mealie", "2_paperlessngx", "2_portainer"]
    assert [a["name"] for a in apps.values()].count("Mealie") == 1

    # lief schon einmal (gestoppt) → bleibt eine App, mit Hinweis
    gestoppt = mit_zustand(container("tool", "example/tool:1.0.0"), "exited")
    assert logik.apps_bilden([gestoppt])["2_tool"]["zustand"] == "exited"

    # Container eines Stacks zählen auch, solange sie erst angelegt sind
    neu = [
        mit_zustand(container("neu-app-1", "ghcr.io/a/neu:1.0.0", "neu", "app"), "created"),
        mit_zustand(container("neu-db-1", "postgres:16", "neu", "db"), "created"),
    ]
    assert logik.apps_bilden(neu)["2_neu"]["container"] == "neu-app-1"


# ---------------------------------------------------------------- GitHub


def test_release_auswerten() -> None:
    daten = {
        "tag_name": "v3.5.2",
        "name": "Paperless-ngx v3.5.2",
        "html_url": "https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.5.2",
        "published_at": "2026-12-02T08:00:00Z",
        "body": "## Fixes\n- etwas",
        "draft": False,
        "prerelease": False,
    }
    release = logik.release_auswerten(daten)
    assert release["version"] == "3.5.2" and release["tag"] == "v3.5.2" and release["notizen"].startswith("## Fixes")
    assert logik.release_auswerten({**daten, "draft": True}) is None
    assert logik.release_auswerten({**daten, "tag_name": "nightly"}) is None
    assert logik.release_auswerten("Fehler") is None


def test_tags_auswerten() -> None:
    tags = [{"name": "v2.0.0-beta.1"}, {"name": "v1.10.0"}, {"name": "v1.9.3"}, {"name": "latest"}]
    release = logik.tags_auswerten(tags, "a/b")
    assert release["tag"] == "v1.10.0" and release["version"] == "1.10.0"
    assert release["url"] == "https://github.com/a/b/releases/tag/v1.10.0"
    assert logik.tags_auswerten([{"name": "latest"}], "a/b") is None
    assert logik.tags_auswerten({"message": "Not Found"}, "a/b") is None


# ---------------------------------------------------------------- Ergebnis je App


def release(tag: str, repo: str) -> dict:
    return logik.release_auswerten(
        {"tag_name": tag, "html_url": f"https://github.com/{repo}/releases/tag/{tag}", "body": "Notizen"}
    )


def test_update_mit_neuem_image() -> None:
    app = logik.apps_bilden(portainer_beispiel())["2_paperlessngx"]
    logik.release_einbauen(app, release("v3.5.2", "paperless-ngx/paperless-ngx"))
    assert app["update"] is True and app["neueste"] == "3.5.2"
    assert app["neues_image"] == "ghcr.io/paperless-ngx/paperless-ngx:3.5.2"
    alt, neu = "ghcr.io/paperless-ngx/paperless-ngx:3.5.1", "ghcr.io/paperless-ngx/paperless-ngx:3.5.2"
    assert f"{alt} auf {neu}" in app["anleitung"][2]
    assert app["hinweise"] == []
    assert "ohne „v“" in app["tipp"]


def test_aktuell_ohne_update() -> None:
    app = logik.apps_bilden(portainer_beispiel())["2_freshrss"]
    logik.release_einbauen(app, release("1.31.0", "FreshRSS/FreshRSS"))
    assert app["update"] is False and app["neues_image"] == "freshrss/freshrss:1.31.0"
    assert "die Versionsnummer im Image ändern" in app["anleitung"][2]
    assert len(app["anleitung"]) == 5


def test_hinweise_latest_und_datenbank() -> None:
    app = logik.apps_bilden(portainer_beispiel())["2_mealie"]
    logik.release_einbauen(app, release("v3.31.0", "mealie-recipes/mealie"))
    assert app["update"] is False
    assert any("ghcr.io/mealie-recipes/mealie:v3.31.0" in h for h in app["hinweise"])
    assert any("mealie-postgres" in h and "postgres:16" in h for h in app["hinweise"])


def test_hinweise_ohne_version_und_ohne_repo() -> None:
    apps = logik.apps_bilden(portainer_beispiel())
    dawarich = logik.release_einbauen(apps["2_dawarich"], release("1.24.0", "Freika/dawarich"))
    assert dawarich["update"] is False and dawarich["neueste"] == "1.24.0"
    assert any("verrät seine Version nicht" in h for h in dawarich["hinweise"])

    unbekannt = logik.apps_bilden([container("tool", "example/tool:1.0.0", "tool")])["2_tool"]
    logik.release_einbauen(unbekannt, None)
    assert any("Kein GitHub-Repo" in h for h in unbekannt["hinweise"])
    assert unbekannt["update"] is False and unbekannt["neueste"] is None


def test_github_fehler_als_hinweis() -> None:
    app = logik.apps_bilden(portainer_beispiel())["2_freshrss"]
    logik.release_einbauen(app, None, github_fehler="Abfragelimit erreicht")
    assert app["hinweise"] == ["GitHub: Abfragelimit erreicht"]


def test_container_ohne_stack_anleitung() -> None:
    eintrag = container("jellyfin", "jellyfin/jellyfin:10.10.0")
    app = logik.apps_bilden([eintrag])["2_jellyfin"]
    logik.release_einbauen(app, release("v10.11.0", "jellyfin/jellyfin"))
    assert app["update"] is True and app["art"] == "container"
    assert app["anleitung"][1].startswith("Einen Snapshot")
    assert "Duplicate/Edit" in app["anleitung"][2] and "jellyfin/jellyfin:10.11.0" in app["anleitung"][2]


def test_portainer_selbst() -> None:
    app = logik.apps_bilden(portainer_beispiel())["2_portainer"]
    logik.release_einbauen(app, release("2.34.0", "portainer/portainer") | {"name": "Release 2.34.0 STS"})
    assert app["update"] is True
    assert "Container Manager" in app["anleitung"][2] and "portainer/portainer-ce:2.34.0" in app["anleitung"][2]
    assert "offiziellen Updater" in app["tipp"]
    assert any("STS-Version" in h for h in app["hinweise"])
    logik.install_planen(app, False)
    assert app["installierbar"] and app["install_aktion"] == "portainer"
    assert (app["install_ziel"], app["install_image"]) == ("2.34.0", "portainer/portainer-ce:2.34.0")


def test_portainer_link() -> None:
    apps = logik.apps_bilden(portainer_beispiel())
    ids = logik.stack_ids_bilden([{"Id": 7, "Name": "paperlessngx", "EndpointId": 2}, {"kaputt": True}])
    assert logik.portainer_link("http://nas:9000/", apps["2_paperlessngx"], ids).startswith(
        "http://nas:9000/#!/2/docker/stacks/paperlessngx?id=7"
    )
    assert logik.portainer_link("http://nas:9000", apps["2_mealie"], ids) == "http://nas:9000/#!/2/docker/stacks"
    assert logik.portainer_link("http://nas:9000", apps["2_portainer"], ids) == "http://nas:9000/#!/2/docker/containers"


def test_anzeigename() -> None:
    assert logik.anzeigename("paperless-ngx/paperless-ngx", "paperlessngx") == "Paperless-ngx"
    assert logik.anzeigename("linuxserver/docker-freshrss", "freshrss") == "FreshRSS"
    assert logik.anzeigename("linuxserver/docker-bookstack", "bookstack") == "Bookstack"
    assert logik.anzeigename("Owner/meinTool", "stack") == "MeinTool"
    assert logik.anzeigename(None, "werkzeug") == "Werkzeug"


def test_portainer_version_einsetzen() -> None:
    apps = logik.apps_bilden(
        [container("portainer", "portainer/portainer-ce"), container("app", "example/app:latest", "app")]
    )
    logik.portainer_version_einsetzen(apps, "2.33.3")
    assert apps["2_portainer"]["installiert"] == "2.33.3" and apps["2_portainer"]["installiert_quelle"] == "portainer"
    assert apps["2_app"]["installiert"] is None
    logik.portainer_version_einsetzen(apps, None)  # ohne Antwort bleibt alles, wie es ist
    assert apps["2_portainer"]["installiert"] == "2.33.3"


# ---------------------------------------------------------------- Zwischenversionen und Abhängigkeiten


def gh_release(tag: str, body: str = "", vorab: bool = False, entwurf: bool = False) -> dict:
    return {
        "tag_name": tag,
        "name": tag,
        "body": body,
        "prerelease": vorab,
        "draft": entwurf,
        "html_url": f"https://github.com/x/y/releases/tag/{tag}",
        "published_at": "2026-11-20T10:00:00Z",
    }


LISTE = [
    gh_release("1.25.0-rc.1", vorab=True),
    gh_release("1.24.0", "## Breaking changes\n- New config format"),
    gh_release("1.23.2", "- Requires PostgreSQL 17 or newer\n- chore(deps): bump redis from 7 to 8"),
    gh_release("1.23.1", "Fixes"),
    gh_release("1.23.1", "doppelt"),
    gh_release("1.23.0", "läuft"),
    gh_release("1.22.0", "alt"),
    gh_release("entwurf", entwurf=True),
]


def test_zwischen_releases() -> None:
    zwischen = logik.zwischen_releases(LISTE, "1.23.0", "1.24.0")
    assert [r["version"] for r in zwischen] == ["1.24.0", "1.23.2", "1.23.1"]
    assert logik.zwischen_releases(None, "1.0", "2.0") == []
    notizen = logik.notizen_zusammenfassen(zwischen)
    assert notizen.index("## 1.24.0") < notizen.index("## 1.23.2") < notizen.index("## 1.23.1")
    assert "_veröffentlicht 2026-11-20_" in notizen and "\n\n---\n\n" in notizen


def test_release_liste_unvollstaendig() -> None:
    viele = [gh_release(f"2.{i}.0") for i in range(50, 0, -1)]
    assert logik.release_liste_unvollstaendig(viele, "1.0.0") is True
    assert logik.release_liste_unvollstaendig(viele, "2.10.0") is False
    assert logik.release_liste_unvollstaendig(viele[:10], "1.0.0") is False  # weniger als eine volle Seite


def test_abhaengigkeiten_pruefen() -> None:
    funde = logik.abhaengigkeiten_pruefen(logik.zwischen_releases(LISTE, "1.23.0", "1.24.0"))
    # nur noch „Breaking“ – was Begleiter brauchen, prüft begleiter_pruefen
    assert funde == [{"version": "1.24.0", "text": "Breaking changes", "art": "breaking", "sperrt": False}]
    ruhig = [{"version": "2.0.0", "notizen": "Faster Redis cache\nBump postgres driver (requires nothing)"}]
    assert logik.abhaengigkeiten_pruefen(ruhig) == []
    doppelt = [{"version": "2.0.0", "notizen": "* Breaking: requires PostgreSQL 15\n* Breaking: new API"}]
    assert [f["text"] for f in logik.abhaengigkeiten_pruefen(doppelt)] == ["Breaking: new API"]


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("Requires PostgreSQL 17 or newer", [("postgres", (17,), "mindestens")]),
        ("Minimum PostgreSQL version is now 14", [("postgres", (14,), "mindestens")]),
        ("PostgreSQL (>=15) is required", [("postgres", (15,), "mindestens")]),
        ("Support for PostgreSQL 13 has been dropped", [("postgres", (14,), "mindestens")]),
        ("PostgreSQL 13 is no longer supported", [("postgres", (14,), "mindestens")]),
        ("Redis 7.2+ needed for streams", [("redis", (7, 2), "mindestens")]),
        ("Upgrade Redis to 7.4", [("redis", (7, 4), "mindestens")]),
        ("* Benötigt mindestens MariaDB 11", [("mariadb", (11,), "mindestens")]),
        ("Requires PostgreSQL 14+ and Redis 6.2+", [("postgres", (14,), "mindestens"), ("redis", (6, 2), "mindestens")]),
        ("Requires Redis", [("redis", None, "mindestens")]),
        ("PostgreSQL 14 support is deprecated", [("postgres", (14,), "veraltet")]),
        ("Faster Redis cache", []),
        ("chore(deps): bump redis from 7 to 8", []),
        ("Requires redis-py client 5.0", []),
        ("PostgreSQL 14, 15, 16 and 17 are supported", []),
    ],
)
def test_anforderungen_lesen(text: str, erwartet: list[Any]) -> None:
    funde = logik.anforderungen_lesen(text)
    assert [(f["familie"], f["noetig"], f["art"]) for f in funde] == erwartet


def test_anforderungen_postgis() -> None:
    assert logik.anforderungen_lesen("Requires PostGIS 3.5")[0]["postgis"] is True
    assert logik.anforderungen_lesen("Requires PostGIS 17")[0]["postgis"] is False  # Version des Images
    assert logik.begleiter_version("17-3.5-alpine") == (17,)
    assert logik.begleiter_version("17-3.5-alpine", postgis=True) == (3, 5)
    assert logik.begleiter_version("16.4-alpine") == (16, 4)
    assert logik.begleiter_version("pg16-v0.2.0") == (16,)
    assert logik.begleiter_version("latest") is None


def test_begleiter_familie() -> None:
    assert logik.begleiter_familie("postgres:16") == "postgres"
    assert logik.begleiter_familie("postgis/postgis:17-3.5-alpine") == "postgres"
    assert logik.begleiter_familie("tensorchord/pgvecto-rs:pg16-v0.2.0") == "postgres"
    assert logik.begleiter_familie("docker.io/library/redis:8") == "redis"
    assert logik.begleiter_familie("valkey/valkey:8") == "redis"
    assert logik.begleiter_familie("ghcr.io/paperless-ngx/tika:latest") == "tika"
    assert logik.begleiter_familie("freikin/dawarich:1.24.0") is None


def _weitere(*images: str) -> list[dict[str, Any]]:
    return [{"name": f"c{i}", "image": image, "gleiches_image": False} for i, image in enumerate(images)]


def test_begleiter_pruefen() -> None:
    releases = [
        {"version": "1.24.0", "notizen": "- Requires PostgreSQL 17 or newer\n- Redis 7.2+ is required"},
        {"version": "1.23.2", "notizen": "- Requires PostgreSQL 15"},
    ]
    # Datenbank zu alt → muss (zuerst umziehen), Redis zu alt → muss (mitziehen); höchste Anforderung zählt
    ergebnis = logik.begleiter_pruefen(releases, _weitere("postgres:16", "redis:7.0-alpine"))
    kurz = [(b["name"], b["container"], b["laeuft"], b["noetig"], b["ergebnis"], b["aktion"]) for b in ergebnis]
    assert kurz == [
        ("PostgreSQL", "c0", "16", "17", "muss", "datenbank_zuerst"),
        ("Redis", "c1", "7.0", "7.2", "muss", "mitziehen"),
    ]
    assert ergebnis[0]["quelle"] == {"version": "1.24.0", "text": "Requires PostgreSQL 17 or newer"}

    # alles neu genug → erfüllt (ein Tag nur mit Hauptversion folgt deren neuester Unterversion)
    ergebnis = logik.begleiter_pruefen(releases, _weitere("postgres:17", "redis:7"))
    assert [(b["ergebnis"], b["noetig"]) for b in ergebnis] == [("erfuellt", "17"), ("erfuellt", "7.2")]

    # Version nicht lesbar (latest) → unklar; kein Redis im Stack → betrifft diese Installation nicht
    ergebnis = logik.begleiter_pruefen(releases, _weitere("postgres:latest"))
    assert [(b["name"], b["ergebnis"], b["laeuft"]) for b in ergebnis] == [
        ("PostgreSQL", "unklar", "latest"),
        ("Redis", "nicht_genutzt", None),
    ]
    # nur „deprecated“ → Hinweis; Begleiter mit dem Image der App zählen nicht
    hinweis = [{"version": "2.0.0", "notizen": "PostgreSQL 14 support is deprecated"}]
    assert logik.begleiter_pruefen(hinweis, _weitere("postgres:14"))[0]["ergebnis"] == "hinweis"
    gleich = [{"name": "sidekiq", "image": "postgres:9", "gleiches_image": True}]
    assert logik.begleiter_pruefen(releases[1:], gleich)[0]["ergebnis"] == "nicht_genutzt"
    # PostGIS-Version im Tag
    postgis = [{"version": "1.0.0", "notizen": "Requires PostGIS 3.5 or newer"}]
    b = logik.begleiter_pruefen(postgis, _weitere("postgis/postgis:17-3.4-alpine"))[0]
    assert (b["name"], b["laeuft"], b["noetig"], b["ergebnis"]) == ("PostGIS", "3.4", "3.5", "muss")


def test_begleiter_tag_und_planen() -> None:
    tags = ["8.2-alpine", "8-alpine", "7.4-alpine", "7.4.5-alpine", "7.2-alpine", "7.0-alpine", "7.4", "7.4-rc1-alpine"]
    assert logik.begleiter_tag("7.0-alpine", (7, 2), tags) == "7.4-alpine"
    assert logik.begleiter_tag("7-alpine", (8,), tags) == "8-alpine"
    assert logik.begleiter_tag("7.0-alpine", (9,), tags) is None
    assert logik.begleiter_tag("latest", (8,), tags) is None

    pruefung = logik.begleiter_pruefen(
        [{"version": "2.0.0", "notizen": "Requires Redis 7.2"}], _weitere("redis:7.0-alpine")
    )
    logik.begleiter_planen(pruefung, {"library/redis": tags})
    assert pruefung[0]["neues_image"] == "redis:7.4-alpine"

    app = {"name": "Paperless-ngx", "neueste": "3.6.0", "begleiter_pruefung": pruefung}
    logik.begleiter_einplanen(app)
    assert app["install_begleiter"] == [
        {"container": "c0", "name": "Redis", "alt": "redis:7.0-alpine", "neu": "redis:7.4-alpine"}
    ]
    assert app["install_sperre"] is None

    # Datenbank zu alt → gesperrt, mit klarer Begründung; Redis ohne passendes Image → auch gesperrt
    app["begleiter_pruefung"] = logik.begleiter_pruefen(
        [{"version": "3.6.0", "notizen": "Requires PostgreSQL 17 or newer\nRequires Redis 9"}],
        _weitere("postgres:16", "redis:7.0-alpine"),
    )
    logik.begleiter_planen(app["begleiter_pruefung"], {"library/redis": tags})
    logik.begleiter_einplanen(app)
    assert app["install_begleiter"] == []
    assert app["install_sperre"].startswith(
        "Erst die Datenbank aktualisieren: Paperless-ngx 3.6.0 braucht PostgreSQL 17 oder neuer, c0 läuft mit 16."
    )
    assert "Redis (c1) muss mindestens 9 sein, läuft aber mit 7.0" in app["install_sperre"]


@pytest.mark.parametrize(
    ("alt", "neu", "erwartet"),
    [
        ("3.5.1", "4.0.0", True),
        ("3.5.1", "3.6.0", False),
        ("0.36.4", "0.37.0", True),
        ("0.36.4", "0.36.5", False),
        ("1.23.0", "1.24.0", False),
        (None, "2.0.0", False),
    ],
)
def test_hauptversionssprung(alt: Any, neu: Any, erwartet: bool) -> None:
    assert logik.ist_hauptversionssprung(alt, neu) is erwartet


def test_hauptversionen_der_begleiter() -> None:
    assert logik.hauptversion_aus_tag("16") == 16
    assert logik.hauptversion_aus_tag("17-3.5-alpine") == 17
    assert logik.hauptversion_aus_tag("7.4-alpine") == 7
    assert logik.hauptversion_aus_tag("latest") is None
    assert logik.hauptversion_aus_tag("2024.11.0") is None
    tags = ["18beta1", "19-rc1-bookworm", "18-bookworm", "17", "latest", "9.0-rc1"]
    assert logik.hoechste_hauptversion(tags) == 18
    assert logik.hoechste_hauptversion(["latest", "alpine"]) is None

    weitere = [
        {"name": "db", "image": "postgres:16", "datenbank": True},
        {"name": "redis", "image": "redis:latest"},
        {"name": "sidekiq", "image": "freikin/dawarich:0.36.1"},
        {"name": "gotenberg", "image": "gotenberg/gotenberg:8.7"},
    ]
    hub = {"library/postgres": 18, "freikin/dawarich": 1, "gotenberg/gotenberg": 8}
    logik.begleiter_bewerten(weitere, hub, "freikin/dawarich:0.36.1")
    assert (weitere[0]["hauptversion"], weitere[0]["neue_hauptversion"]) == (16, 18)
    assert weitere[1]["hauptversion"] is None and weitere[1]["neue_hauptversion"] is None
    # gleiches Image wie die App (Sidekiq) → kein eigener Hinweis
    assert weitere[2]["gleiches_image"] is True and weitere[2]["neue_hauptversion"] is None
    assert weitere[3]["neue_hauptversion"] is None  # schon die neueste Hauptversion


# ---------------------------------------------------------------- Installieren


def install_app(**werte: Any) -> dict[str, Any]:
    app = {
        "id": "2_dawarich",
        "art": "stack",
        "stack": "dawarich",
        "stack_id": 5,
        "image": "freikin/dawarich:1.23.0",
        "image_name": "freikin/dawarich",
        "installiert": "1.23.0",
        "neueste": "1.24.0",
        "neuestes_tag": "1.24.0",
        "update": True,
        "neues_image": "freikin/dawarich:1.24.0",
        "beweglich": False,
        "repo": "Freika/dawarich",
        "zustand": "running",
    }
    app.update(werte)
    return app


def test_install_planen() -> None:
    app = install_app()
    logik.install_planen(app, True)
    assert app["installierbar"] and app["install_aktion"] == "update" and app["install_ziel"] == "1.24.0"
    assert app["install_image"] == "freikin/dawarich:1.24.0" and app["snapshot_bereit"] is True

    # läuft mit latest, Version bekannt → feste Version eintragen
    app = install_app(
        image="freshrss/freshrss:latest",
        image_name="freshrss/freshrss",
        installiert="1.24.3",
        neueste="1.24.3",
        neuestes_tag="1.24.3",
        update=False,
        neues_image=None,
        beweglich=True,
        repo="FreshRSS/FreshRSS",
    )
    logik.install_planen(app, False)
    assert app["install_aktion"] == "festschreiben" and app["install_image"] == "freshrss/freshrss:1.24.3"

    for werte, grund in [
        ({"art": "container", "stack_id": None}, "Nur Stacks"),
        ({"stack_id": None}, "Nur Stacks"),
        ({"installiert": None}, "unbekannt"),
        ({"zustand": "gestoppt"}, "gestoppt"),
    ]:
        app = install_app(**werte)
        logik.install_planen(app, True)
        assert not app["installierbar"] and grund in app["install_grund"], werte

    # nichts zu tun: aktuell und feste Version
    app = install_app(update=False, neues_image=None)
    logik.install_planen(app, True)
    assert not app["installierbar"] and app["install_grund"] is None


def test_image_ersetzen() -> None:
    datei = (
        "services:\n"
        "  app:\n"
        "    image: freikin/dawarich:1.23.0\n"
        "  sidekiq:\n"
        '    image: "freikin/dawarich:1.23.0"  # gleiches Image\n'
        "  alt:\n"
        "    image: freikin/dawarich:1.23.0-rc.1\n"
        "  db:\n"
        "    image: postgis/postgis:17-3.5-alpine\n"
    )
    neu, anzahl = logik.image_ersetzen(datei, "freikin/dawarich:1.23.0", "freikin/dawarich:1.24.0")
    assert anzahl == 2
    assert neu.count("freikin/dawarich:1.24.0") == 2 and "freikin/dawarich:1.23.0-rc.1" in neu
    assert "postgis/postgis:17-3.5-alpine" in neu

    # latest: mit und ohne Tag geschrieben, nicht in längeren Namen
    datei = (
        "a:\n  image: freshrss/freshrss\n"
        "b:\n  image: 'freshrss/freshrss:latest'\n"
        "c:\n  image: freshrss/freshrss-extra:latest\n"
    )
    neu, anzahl = logik.image_ersetzen(datei, "freshrss/freshrss:latest", "freshrss/freshrss:1.24.3")
    assert anzahl == 2 and "freshrss/freshrss-extra:latest" in neu
    assert "image: freshrss/freshrss:1.24.3\n" in neu and "'freshrss/freshrss:1.24.3'" in neu

    # Registry davor geschrieben → passt nicht (dann bricht das Update vor jeder Änderung ab)
    assert logik.image_ersetzen("image: docker.io/freikin/dawarich:1.23.0\n", "freikin/dawarich:1.23.0", "x")[1] == 0
    assert logik.image_ersetzen("image: x\n", "sha256:abc", "y") == ("image: x\n", 0)


def test_freigaben_und_bereit() -> None:
    container = [
        {"Mounts": [{"Type": "bind", "Source": "/volume1/docker/dawarich/db"}]},
        {"Mounts": [{"Type": "bind", "Source": "/volume2/fotos"}, {"Type": "volume", "Source": "/volume1/@docker/x"}]},
        {"Mounts": [{"Type": "bind", "Source": "/etc/localtime"}]},
    ]
    assert logik.freigaben_aus_mounts(container) == ["docker", "fotos"]

    def c(name: str, zustand: str, status: str, image: str = "x") -> dict[str, Any]:
        return {"Names": [f"/{name}"], "State": zustand, "Status": status, "Image": image}

    assert logik.container_bereit([]) == ("wartet", "noch keine Container")
    assert logik.container_bereit([c("app", "running", "Up 5 seconds")])[0] == "bereit"
    assert logik.container_bereit([c("app", "running", "Up 5 seconds (health: starting)")])[0] == "wartet"
    assert logik.container_bereit([c("app", "running", "Up 1 minute (unhealthy)")])[0] == "wartet"
    assert logik.container_bereit([c("app", "created", "Created")])[0] == "wartet"
    assert logik.container_bereit([c("app", "exited", "Exited (1) 3 seconds ago")])[0] == "fehler"
    # einmalige Aufgabe (Migration), sauber beendet → in Ordnung; die App selbst nicht
    fertig = [c("app", "running", "Up 1 minute"), c("migrate", "exited", "Exited (0) 30 seconds ago")]
    assert logik.container_bereit(fertig, "app")[0] == "bereit"
    assert logik.container_bereit([c("app", "exited", "Exited (0) 1 second ago")], "app")[0] == "fehler"

    assert logik.gleiches_image("docker.io/freshrss/freshrss:1.24.3", "freshrss/freshrss:1.24.3")
    assert logik.gleiches_image("freshrss/freshrss", "freshrss/freshrss:latest")
    assert not logik.gleiches_image("freshrss/freshrss:1.24.2", "freshrss/freshrss:1.24.3")


def test_gestoppte_behalten() -> None:
    vorher = {
        "2_dawarich": {**install_app(), "notizen": "alt", "zustand": "running"},
        "2_weg": {"id": "2_weg", "art": "stack", "stack": "weg", "umgebung_id": 2},
        "2_einzeln": {"id": "2_einzeln", "art": "container", "umgebung_id": 2},
    }
    vorher["2_dawarich"]["umgebung_id"] = 2
    apps: dict[str, dict[str, Any]] = {}
    logik.gestoppte_behalten(apps, vorher, {(2, "dawarich"): 5}, set())
    assert list(apps) == ["2_dawarich"]
    assert apps["2_dawarich"]["zustand"] == "gestoppt" and "notizen" not in apps["2_dawarich"]
    # mitten im Update bleibt die App auch ohne Stack-Eintrag
    apps = {}
    logik.gestoppte_behalten(apps, vorher, {}, {"2_einzeln"})
    assert list(apps) == ["2_einzeln"]
    app = logik.release_einbauen(apps["2_einzeln"] | {"image_name": "x", "container": "c"}, None)
    assert "Der Container c ist gestoppt." in app["hinweise"]
    app = logik.release_einbauen(vorher["2_dawarich"] | {"zustand": "gestoppt"}, None)
    assert "Der Stack dawarich ist gestoppt." in app["hinweise"]


# ---------------------------------------------------------------- Portainer selbst


def test_portainer_server_finden() -> None:
    def c(name: str, image: str, zustand: str = "running", **labels: str) -> dict[str, Any]:
        return {"Names": [f"/{name}"], "Image": image, "State": zustand, "Labels": labels}

    server = c("portainer", "portainer/portainer-ce", **{"io.portainer.server": "true"})
    updater = c("pebs-portainer-updater-1", "portainer/portainer-updater:2.45.4", **{"io.portainer.updater": "true"})
    assert logik.portainer_server([updater, server]) == (server, None)
    # nur über das Image-Kennzeichen – nie nach dem Namen raten (der Updater heißt auch „portainer/portainer…“)
    ohne = c("portainer", "portainer/portainer-ce")
    assert logik.portainer_server([ohne, updater])[1].startswith("Kein laufender Portainer-Container")
    gestoppt = c("portainer", "portainer/portainer-ce", "exited", **{"io.portainer.server": "true"})
    assert logik.portainer_server([gestoppt])[0] is None
    zwei = [server, c("portainer2", "portainer/portainer-ee:2.45.3", **{"io.portainer.server": "true"})]
    assert logik.portainer_server(zwei)[1].startswith("Mehrere")
    fremd = c("x", "ich/eigenbau:1", **{"io.portainer.server": "true"})
    assert "unbekannten Image" in logik.portainer_server([fremd])[1]


def test_updater_tag() -> None:
    tags = ["latest", "2.45.4", "2.45.3", "2.39.1", "2.46.0", "2.45.4-alpine", "develop"]
    assert logik.updater_tag(tags, "2.45.4") == "2.45.4"
    assert logik.updater_tag(["latest", "2.45.3", "2.39.1", "2.46.0"], "2.45.4") == "2.45.3"
    assert logik.updater_tag(["latest", "2.46.0"], "2.45.4") is None
    assert logik.updater_tag(None, "2.45.4") is None


def test_updater_meldung() -> None:
    logs = (
        '{"level":"info","message":"Updating Portainer on standalone environment"}\r\n'
        '{"level":"error","error":"no such image","message":"Unable to pull image"}\r\n'
        '{"level":"info","message":"Successfully restarted old container and cleaned up temporary container"}\r\n'
    )
    assert logik.updater_meldung(logs) == "Unable to pull image (no such image)"
    assert logik.updater_meldung('{"level":"info","message":"Update process completed"}') == "Update process completed"
    assert logik.updater_meldung("panic: kaputt\n") == "panic: kaputt"
    assert logik.updater_meldung("") is None


def test_docker_socket() -> None:
    assert logik.docker_socket({"Mounts": [{"Source": "/run/docker.sock", "Destination": "/var/run/docker.sock"}]}) == (
        "/run/docker.sock"
    )
    assert logik.docker_socket({"Mounts": [{"Source": "/volume1/docker/portainer", "Destination": "/data"}]}) == (
        "/var/run/docker.sock"
    )


def test_release_zu_version_und_tag_kandidaten() -> None:
    liste = [{"tag_name": "v3.5.2", "body": "neu"}, {"tag_name": "v3.5.1", "body": "alt"}, {"tag_name": "nightly"}]
    assert logik.release_zu_version(liste, "3.5.1")["notizen"] == "alt"
    assert logik.release_zu_version(liste, "v3.5.2")["tag"] == "v3.5.2"
    assert logik.release_zu_version(liste, "3.4.0") is None
    assert logik.release_zu_version(None, "3.5.1") is None
    assert logik.release_zu_version(liste, None) is None

    assert logik.tag_kandidaten("3.5.1", "3.5.1") == ["3.5.1", "v3.5.1"]
    assert logik.tag_kandidaten("v3.31.0", "3.31.0") == ["v3.31.0", "3.31.0"]
    assert logik.tag_kandidaten("latest", "2.1.0") == ["2.1.0", "v2.1.0"]
    assert logik.tag_kandidaten(None, "2.1.0") == ["2.1.0", "v2.1.0"]
    assert logik.tag_kandidaten("1.31.0-ls334", "1.31.0-ls334") == ["1.31.0-ls334", "v1.31.0-ls334"]
    assert logik.tag_kandidaten("latest", None) == []
