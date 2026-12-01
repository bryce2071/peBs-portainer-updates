"""Nachbau von Portainer, GitHub und Docker Hub für die Tests: Container wie auf der NAS, Releases wie auf GitHub."""

from __future__ import annotations

from typing import Any

from aiohttp_attrappe import Antwort, Sitzung
from ha_attrappe import UHR

URL = "http://192.168.178.2:9000"
SCHLUESSEL = "ptr_geheim_123"


def container(name: str, image: str, projekt: str | None = None, dienst: str | None = None, **labels: str) -> dict:
    alle = dict(labels)
    if projekt:
        alle["com.docker.compose.project"] = projekt
        alle["com.docker.compose.service"] = dienst or name
    return {"Names": [f"/{name}"], "Image": image, "Labels": alle, "State": "running", "Status": "Up 2 hours"}


def nas_container() -> list[dict[str, Any]]:
    quelle = "org.opencontainers.image.source"
    return [
        container(
            "paperlessngx-webserver-1",
            "ghcr.io/paperless-ngx/paperless-ngx:3.5.1",
            "paperlessngx",
            "webserver",
            **{quelle: "https://github.com/paperless-ngx/paperless-ngx"},
        ),
        container("paperlessngx-db-1", "docker.io/library/postgres:17", "paperlessngx", "db"),
        container(
            "mealie",
            "ghcr.io/mealie-recipes/mealie:latest",
            "mealie",
            "mealie",
            **{quelle: "https://github.com/mealie-recipes/mealie", "org.opencontainers.image.version": "v3.31.0"},
        ),
        container("dawarich_app", "freikin/dawarich:1.23.0", "dawarich", "dawarich_app"),
        container("dawarich_db", "postgis/postgis:17-3.5-alpine", "dawarich", "dawarich_db"),
        container("eigenbau", "registry.local:5000/ich/werkzeug:2.0.0", "eigenbau", "eigenbau"),
        container("portainer", "portainer/portainer-ce", **{"io.portainer.server": "true"}),
    ]


class Nas:
    """Portainer mit einer Umgebung und GitHub mit Releases – Antworten lassen sich je Test ändern."""

    def __init__(self) -> None:
        self.sitzung = Sitzung()
        self.container = nas_container()
        self.releases: dict[str, Any] = {
            "paperless-ngx/paperless-ngx": {"tag_name": "v3.5.2", "body": "## Fixes"},
            "mealie-recipes/mealie": {"tag_name": "v3.31.0", "body": "Mealie"},
            "Freika/dawarich": {"tag_name": "1.24.0", "body": "Dawarich"},
            "portainer/portainer": {"tag_name": "2.45.4", "body": "Portainer"},
        }
        self.limit = False
        # Liste der letzten Releases (für Zwischenversionen); fehlt ein Repo, antwortet GitHub mit 404
        self.release_listen: dict[str, list[dict[str, Any]]] = {}
        # Tags auf Docker Hub je Image-Repository
        self.hub_tags: dict[str, list[str]] = {}
        self.stacks = [
            {"Id": 7, "Name": "paperlessngx", "EndpointId": 2},
            {"Id": 5, "Name": "dawarich", "EndpointId": 2},
        ]
        a = self.sitzung.antworten
        a["/api/endpoints"] = lambda kopf: self._portainer(kopf, [{"Id": 2, "Name": "local", "Type": 1}])
        a["/api/stacks"] = lambda kopf: self._portainer(kopf, self.stacks)
        a["/api/endpoints/2/docker/containers/json"] = lambda kopf: self._portainer(kopf, self.container)
        a["/api/system/status"] = lambda kopf: Antwort(200, {"Version": "2.33.3", "InstanceID": "x"})
        for repo in ("paperless-ngx/paperless-ngx", "mealie-recipes/mealie", "Freika/dawarich", "portainer/portainer"):
            a[f"/repos/{repo}/releases/latest"] = self._github(repo)
            a[f"/repos/{repo}/releases?per_page=50"] = self._github_liste(repo)
        for repo in ("library/postgres", "postgis/postgis", "portainer/portainer-updater"):
            a[f"/v2/repositories/{repo}/tags"] = self._hub(repo)

    def _portainer(self, kopf: dict[str, str], daten: Any) -> Antwort:
        if kopf.get("X-API-Key") != SCHLUESSEL:
            return Antwort(401, {"message": "Unauthorized"})
        return Antwort(200, daten)

    def _github(self, repo: str):
        def antwort(kopf: dict[str, str]) -> Antwort:
            if self.limit:
                reset = str(int(UHR.jetzt.timestamp()) + 3600)
                return Antwort(
                    403, {"message": "rate limit"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": reset}
                )
            daten = self.releases.get(repo)
            if daten is None:
                return Antwort(404, {"message": "Not Found"})
            etag = '"' + str(daten["tag_name"]) + '"'
            if kopf.get("If-None-Match") == etag:
                return Antwort(304, None, {"ETag": etag})
            voll = {
                "html_url": f"https://github.com/{repo}/releases/tag/{daten['tag_name']}",
                "name": daten["tag_name"],
            }
            return Antwort(200, {**voll, **daten}, {"ETag": etag, "X-RateLimit-Remaining": "50"})

        return antwort

    def _github_liste(self, repo: str):
        def antwort(kopf: dict[str, str]) -> Antwort:
            liste = self.release_listen.get(repo)
            if liste is None:
                return Antwort(404, {"message": "Not Found"})
            etag = '"liste-' + str(len(liste)) + '"'
            if kopf.get("If-None-Match") == etag:
                return Antwort(304, None, {"ETag": etag})
            return Antwort(200, liste, {"ETag": etag})

        return antwort

    def _hub(self, repo: str):
        def antwort(kopf: dict[str, str]) -> Antwort:
            tags = self.hub_tags.get(repo)
            if tags is None:
                return Antwort(404, {"message": "Not Found"})
            return Antwort(200, {"results": [{"name": n} for n in tags]})

        return antwort

    def github_anfragen(self, teil: str = "") -> list[dict[str, Any]]:
        return [a for a in self.sitzung.anfragen if "api.github.com" in a["url"] and teil in a["url"]]

    def hub_anfragen(self) -> list[dict[str, Any]]:
        return [a for a in self.sitzung.anfragen if "hub.docker.com" in a["url"]]
