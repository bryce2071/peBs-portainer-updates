"""Abfragen bei Portainer und GitHub (asynchron über die HTTP-Sitzung von Home Assistant).

- Portainer: Zugriffsschlüssel nur als Kopfzeile ``X-API-Key``, nie in Antworten, Fehlertexten oder im Log.
- GitHub: ohne Anmeldung (60 Abfragen je Stunde). Mit ETag fragt die Integration nur nach Änderungen; eine Antwort
  „unverändert“ (304) zählt nicht gegen das Limit.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import aiohttp

from .const import GITHUB_API, USER_AGENT, ZEITLIMIT_S

UMGEBUNGS_TYPEN = (1, 2, 4)  # Docker lokal, Docker über Agent, Edge-Agent (Kubernetes wird nicht unterstützt)


class PortainerFehler(Exception):
    """Portainer nicht erreichbar oder unerwartete Antwort."""


class PortainerAnmeldungFehler(PortainerFehler):
    """Zugriffsschlüssel abgelehnt (HTTP 401/403)."""


def fehlertext(err: BaseException) -> str:
    if isinstance(err, (TimeoutError, asyncio.TimeoutError)):
        return "keine Antwort (Zeitüberschreitung)"
    if isinstance(err, aiohttp.ClientConnectionError):
        return "keine Verbindung"
    return type(err).__name__


def adresse_normal(url: str) -> str:
    """'192.168.178.2:9000/' → 'http://192.168.178.2:9000'."""
    wert = str(url or "").strip().rstrip("/")
    if wert and "://" not in wert:
        wert = "http://" + wert
    return wert


class PortainerApi:
    def __init__(self, sitzung: aiohttp.ClientSession, url: str, schluessel: str) -> None:
        self._sitzung = sitzung
        self.url = adresse_normal(url)
        self._schluessel = schluessel

    async def _holen(self, pfad: str, params: dict[str, str] | None = None) -> Any:
        try:
            async with self._sitzung.get(
                self.url + pfad,
                params=params,
                headers={"X-API-Key": self._schluessel, "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=ZEITLIMIT_S),
            ) as antwort:
                if antwort.status in (401, 403):
                    raise PortainerAnmeldungFehler(f"Zugriffsschlüssel abgelehnt (HTTP {antwort.status})")
                if antwort.status != 200:
                    raise PortainerFehler(f"HTTP {antwort.status}")
                try:
                    return await antwort.json(content_type=None)
                except ValueError as err:
                    raise PortainerFehler("Antwort ist kein JSON") from err
        except PortainerFehler:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise PortainerFehler(fehlertext(err)) from err

    async def umgebungen(self) -> list[dict[str, Any]]:
        """Docker-Umgebungen von Portainer (ohne Kubernetes)."""
        daten = await self._holen("/api/endpoints")
        if not isinstance(daten, list):
            raise PortainerFehler("unerwartete Antwort auf /api/endpoints")
        return [u for u in daten if isinstance(u, dict) and u.get("Type") in UMGEBUNGS_TYPEN]

    async def stacks(self) -> list[dict[str, Any]]:
        daten = await self._holen("/api/stacks")
        return daten if isinstance(daten, list) else []

    async def version(self) -> str | None:
        """Version von Portainer selbst (für den Portainer-Container, der meist mit „latest“ läuft)."""
        for pfad in ("/api/system/status", "/api/status"):
            try:
                daten = await self._holen(pfad)
            except PortainerFehler:
                continue
            if isinstance(daten, dict) and daten.get("Version"):
                return str(daten["Version"])
        return None

    async def container(self, umgebung_id: Any) -> list[dict[str, Any]]:
        """Alle Container einer Umgebung, auch gestoppte."""
        daten = await self._holen(f"/api/endpoints/{umgebung_id}/docker/containers/json", {"all": "1"})
        if not isinstance(daten, list):
            raise PortainerFehler("unerwartete Antwort auf /docker/containers/json")
        return [c for c in daten if isinstance(c, dict)]


@dataclass
class GitHubAntwort:
    status: int | None
    daten: Any = None
    etag: str | None = None
    rest: int | None = None  # verbleibende Abfragen in dieser Stunde
    reset: int | None = None  # Unix-Zeit, ab der das Limit wieder voll ist
    fehler: str | None = None

    @property
    def limit_erreicht(self) -> bool:
        return self.status in (403, 429) and (self.rest == 0 or self.status == 429)


def _zahl(wert: Any) -> int | None:
    try:
        return int(wert)
    except (TypeError, ValueError):
        return None


class GitHubApi:
    def __init__(self, sitzung: aiohttp.ClientSession) -> None:
        self._sitzung = sitzung

    async def _holen(self, pfad: str, etag: str | None = None) -> GitHubAntwort:
        kopf = {
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if etag:
            kopf["If-None-Match"] = etag
        try:
            async with self._sitzung.get(
                GITHUB_API + pfad, headers=kopf, timeout=aiohttp.ClientTimeout(total=ZEITLIMIT_S)
            ) as antwort:
                ergebnis = GitHubAntwort(
                    status=antwort.status,
                    etag=antwort.headers.get("ETag"),
                    rest=_zahl(antwort.headers.get("X-RateLimit-Remaining")),
                    reset=_zahl(antwort.headers.get("X-RateLimit-Reset")),
                )
                if antwort.status == 200:
                    try:
                        ergebnis.daten = await antwort.json(content_type=None)
                    except ValueError:
                        ergebnis.status = None
                        ergebnis.fehler = "Antwort ist kein JSON"
                return ergebnis
        except (aiohttp.ClientError, TimeoutError) as err:
            return GitHubAntwort(status=None, fehler=fehlertext(err))

    async def neueste(self, repo: str, etag: str | None = None) -> GitHubAntwort:
        """Neueste stabile Version (ohne Vorabversionen und Entwürfe)."""
        return await self._holen(f"/repos/{repo}/releases/latest", etag)

    async def tags(self, repo: str) -> GitHubAntwort:
        """Für Projekte ohne Releases: die Tags."""
        return await self._holen(f"/repos/{repo}/tags?per_page=100")
