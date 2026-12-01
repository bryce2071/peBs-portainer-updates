"""Nachbau der benötigten Teile von aiohttp und einer HTTP-Sitzung – für Tests ohne Netz und ohne aiohttp."""

from __future__ import annotations

import json
import sys
import types
from typing import Any


class ClientError(Exception):
    pass


class ClientConnectionError(ClientError):
    pass


class ClientTimeout:
    def __init__(self, total: float | None = None) -> None:
        self.total = total


class ClientSession:  # nur als Typ
    pass


def installieren() -> None:
    if "aiohttp" in sys.modules and getattr(sys.modules["aiohttp"], "_attrappe", False):
        return
    modul = types.ModuleType("aiohttp")
    modul.ClientError = ClientError
    modul.ClientConnectionError = ClientConnectionError
    modul.ClientTimeout = ClientTimeout
    modul.ClientSession = ClientSession
    modul._attrappe = True
    sys.modules["aiohttp"] = modul


class Antwort:
    def __init__(self, status: int, daten: Any = None, headers: dict[str, str] | None = None, roh: str | None = None):
        self.status = status
        self._text = roh if roh is not None else json.dumps(daten)
        self.headers = headers or {}

    async def json(self, content_type: Any = None) -> Any:
        return json.loads(self._text)

    async def __aenter__(self) -> Antwort:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


class Sitzung:
    """Antwortet je URL-Pfad mit einer vorbereiteten Antwort und merkt sich die Anfragen."""

    def __init__(self) -> None:
        self.antworten: dict[str, Any] = {}
        self.anfragen: list[dict[str, Any]] = []

    def get(self, url: str, *, params: dict[str, str] | None = None, headers: dict[str, str], timeout: Any) -> Antwort:
        self.anfragen.append({"url": url, "params": params, "headers": dict(headers)})
        for pfad, antwort in self.antworten.items():
            if url.endswith(pfad):
                if isinstance(antwort, BaseException):
                    raise antwort
                if callable(antwort):
                    return antwort(headers)
                return antwort
        return Antwort(404, {"message": "Not Found"})
