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
    app = logik.apps_bilden(portainer_beispiel())["2_portainer"]
    logik.release_einbauen(app, release("2.34.0", "portainer/portainer"))
    assert app["update"] is True
    assert app["anleitung"][1].startswith("Einen Snapshot")
    assert "portainer/portainer-ce:2.34.0" in app["anleitung"][2]
    assert "Container Manager" in app["tipp"]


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
