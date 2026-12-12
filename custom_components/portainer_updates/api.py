"""Abfragen bei Portainer und GitHub (asynchron über die HTTP-Sitzung von Home Assistant).

- Portainer: Zugriffsschlüssel nur als Kopfzeile ``X-API-Key``, nie in Antworten, Fehlertexten oder im Log.
- GitHub: ohne Anmeldung (60 Abfragen je Stunde). Mit ETag fragt die Integration nur nach Änderungen; eine Antwort
  „unverändert“ (304) zählt nicht gegen das Limit.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.parse import quote

import aiohttp

from . import logik
from .const import GITHUB_API, USER_AGENT, ZEITLIMIT_S

UMGEBUNGS_TYPEN = (1, 2, 4)  # Docker lokal, Docker über Agent, Edge-Agent (Kubernetes wird nicht unterstützt)


class PortainerFehler(Exception):
    """Portainer nicht erreichbar oder unerwartete Antwort."""


class PortainerAnmeldungFehler(PortainerFehler):
    """Zugriffsschlüssel abgelehnt (HTTP 401/403)."""


def fehlertext(err: BaseException) -> str:
    if isinstance(err, TimeoutError):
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
        """Docker-Umgebungen von Portainer (ohne Kubernetes) – ohne Portainers gespeicherte Momentaufnahmen (Images,
        Volumes …), die sonst bei jeder Abfrage mitkämen; ältere Portainer-Versionen übergehen den Zusatz."""
        daten = await self._holen("/api/endpoints", {"excludeSnapshots": "true"})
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

    async def image_name(self, umgebung_id: Any, container_id: str) -> str | None:
        """Image, mit dem ein Container angelegt wurde – falls die Liste nur „sha256:…“ zeigt."""
        try:
            daten = await self._holen(f"/api/endpoints/{umgebung_id}/docker/containers/{container_id}/json")
        except PortainerFehler:
            return None
        image = ((daten or {}).get("Config") or {}).get("Image") if isinstance(daten, dict) else None
        return str(image) if image and not str(image).startswith("sha256:") else None

    # ---------- Schreiben (Installieren) ----------

    async def _senden(
        self,
        methode: str,
        pfad: str,
        params: dict[str, str] | None = None,
        daten: Any = None,
        zeitlimit: float = ZEITLIMIT_S,
        text: bool = False,
    ) -> Any:
        try:
            async with self._sitzung.request(
                methode,
                self.url + pfad,
                params=params,
                json=daten,
                headers={"X-API-Key": self._schluessel, "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=zeitlimit),
            ) as antwort:
                if antwort.status == 401:
                    raise PortainerAnmeldungFehler("Zugriffsschlüssel abgelehnt (HTTP 401)")
                inhalt = await antwort.text()
                if antwort.status >= 400:
                    raise PortainerFehler(f"HTTP {antwort.status}: {_portainer_meldung(inhalt)}")
                if text:
                    return inhalt
                try:
                    return json.loads(inhalt) if inhalt.strip() else None
                except ValueError as err:
                    raise PortainerFehler("Antwort ist kein JSON") from err
        except PortainerFehler:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise PortainerFehler(fehlertext(err)) from err

    async def stack(self, stack_id: Any) -> dict[str, Any]:
        daten = await self._senden("GET", f"/api/stacks/{stack_id}")
        if not isinstance(daten, dict):
            raise PortainerFehler("unerwartete Antwort auf /api/stacks")
        return daten

    async def stack_datei(self, stack_id: Any) -> str:
        daten = await self._senden("GET", f"/api/stacks/{stack_id}/file")
        if not isinstance(daten, dict) or not isinstance(daten.get("StackFileContent"), str):
            raise PortainerFehler("Stack-Datei nicht lesbar")
        return daten["StackFileContent"]

    async def stack_stoppen(self, stack_id: Any, umgebung_id: Any) -> None:
        await self._senden("POST", f"/api/stacks/{stack_id}/stop", {"endpointId": str(umgebung_id)}, zeitlimit=300)

    async def stack_starten(self, stack_id: Any, umgebung_id: Any) -> None:
        await self._senden("POST", f"/api/stacks/{stack_id}/start", {"endpointId": str(umgebung_id)}, zeitlimit=600)

    async def stack_aktualisieren(
        self, stack_id: Any, umgebung_id: Any, datei: str, env: list[Any], neu_laden: bool = False
    ) -> None:
        """Wie „Update the stack“ in Portainer: neue Stack-Datei speichern und bereitstellen."""
        await self._senden(
            "PUT",
            f"/api/stacks/{stack_id}",
            {"endpointId": str(umgebung_id)},
            {"stackFileContent": datei, "env": env, "prune": False, "pullImage": neu_laden},
            zeitlimit=1800,
        )

    async def image_laden(self, umgebung_id: Any, image: str) -> None:
        """Image holen (docker pull). Docker meldet Fehler mitten im Datenstrom, deshalb wird jede Zeile geprüft."""
        bild = logik.image_zerlegen(image)
        if not bild.get("basis"):
            raise PortainerFehler(f"Image {image} unbekannt")
        params = {"fromImage": str(bild["basis"]), "tag": str(bild.get("tag") or "latest")}
        if bild.get("digest") and not bild.get("tag"):
            params = {"fromImage": f"{bild['basis']}@{bild['digest']}"}
        inhalt = await self._senden(
            "POST", f"/api/endpoints/{umgebung_id}/docker/images/create", params, zeitlimit=1800, text=True
        )
        for zeile in str(inhalt or "").splitlines():
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                continue
            if isinstance(eintrag, dict) and eintrag.get("error"):
                raise PortainerFehler(str(eintrag.get("error"))[:200])

    # ---------- Container (für Portainers eigenen Updater) ----------

    def _docker(self, umgebung_id: Any, pfad: str) -> str:
        return f"/api/endpoints/{umgebung_id}/docker{pfad}"

    async def container_details(self, umgebung_id: Any, container_id: str) -> dict[str, Any] | None:
        """docker inspect – None, wenn es den Container nicht (mehr) gibt."""
        try:
            daten = await self._senden("GET", self._docker(umgebung_id, f"/containers/{container_id}/json"))
        except PortainerAnmeldungFehler:
            raise
        except PortainerFehler as err:
            if str(err).startswith("HTTP 404"):
                return None
            raise
        return daten if isinstance(daten, dict) else None

    async def container_anlegen(self, umgebung_id: Any, name: str, konfig: dict[str, Any]) -> str:
        daten = await self._senden(
            "POST", self._docker(umgebung_id, "/containers/create"), {"name": name}, konfig, zeitlimit=60
        )
        if not isinstance(daten, dict) or not daten.get("Id"):
            raise PortainerFehler("Container wurde nicht angelegt")
        return str(daten["Id"])

    async def container_starten(self, umgebung_id: Any, container_id: str) -> None:
        await self._senden("POST", self._docker(umgebung_id, f"/containers/{container_id}/start"), zeitlimit=60)

    async def container_regel_setzen(self, umgebung_id: Any, container_id: str, regel: str) -> None:
        """Neustart-Regel eines Containers ändern (wie docker update --restart) – der Container läuft einfach weiter."""
        await self._senden(
            "POST",
            self._docker(umgebung_id, f"/containers/{container_id}/update"),
            None,
            {"RestartPolicy": {"Name": regel, "MaximumRetryCount": 0}},
            zeitlimit=60,
        )

    async def container_entfernen(self, umgebung_id: Any, container_id: str) -> None:
        await self._senden(
            "DELETE", self._docker(umgebung_id, f"/containers/{container_id}"), {"force": "1"}, zeitlimit=60
        )

    async def container_logs(self, umgebung_id: Any, container_id: str, zeilen: int = 50) -> str:
        """Protokoll eines Containers mit TTY (ohne TTY mischt Docker Steuerbytes in den Text)."""
        params = {"stdout": "1", "stderr": "1", "tail": str(zeilen)}
        return str(
            await self._senden("GET", self._docker(umgebung_id, f"/containers/{container_id}/logs"), params, text=True)
            or ""
        )

    async def stack_container(self, umgebung_id: Any, projekt: str) -> list[dict[str, Any]]:
        filter_ = json.dumps({"label": [f"com.docker.compose.project={projekt}"]})
        daten = await self._senden(
            "GET", f"/api/endpoints/{umgebung_id}/docker/containers/json", {"all": "1", "filters": filter_}
        )
        return [c for c in daten or [] if isinstance(c, dict)]


def _portainer_meldung(inhalt: str) -> str:
    """Fehlermeldung von Portainer (message/details) kurz und ohne Schlüssel."""
    try:
        daten = json.loads(inhalt)
    except ValueError:
        return inhalt.strip()[:200] or "keine Details"
    if isinstance(daten, dict):
        teile = [str(daten.get(k)) for k in ("message", "details") if daten.get(k)]
        return " – ".join(teile)[:300] or "keine Details"
    return str(daten)[:200]


# ---------------------------------------------------------------- DSM (Snapshot vor dem Update)

DSM_FEHLER = {
    400: "Benutzername oder Passwort falsch",
    401: "Konto deaktiviert",
    402: "keine Berechtigung",
    403: "die DSM verlangt den 2-Faktor-Code",
    404: "2-Faktor-Code falsch",
    406: "2-Faktor-Anmeldung muss erst eingerichtet werden",
    407: "diese Adresse ist in der DSM gesperrt (automatische Blockierung)",
    408: "Passwort abgelaufen",
    409: "Passwort abgelaufen",
    410: "Passwort muss geändert werden",
    105: "keine Berechtigung (Administrator nötig)",
    106: "Sitzung abgelaufen",
    119: "Sitzung ungültig",
}


def dsm_adresse(url: str) -> str:
    """'192.168.178.2:7106/' → 'https://192.168.178.2:7106' (die DSM läuft hier über https)."""
    wert = str(url or "").strip().rstrip("/")
    if wert and "://" not in wert:
        wert = "https://" + wert
    return wert


class DsmFehler(Exception):
    def __init__(self, text: str, code: int | None = None) -> None:
        super().__init__(text)
        self.code = code


class DsmAnmeldungFehler(DsmFehler):
    """Anmeldung abgelehnt – nicht wiederholen (sonst greift die automatische Blockierung der DSM)."""


class DsmApi:
    """Anmeldung mit Gerätefreigabe (2FA-Code nur bei der Einrichtung) und Snapshot eines freigegebenen Ordners."""

    GERAET = "peBs Portainer-Updates (Home Assistant)"

    def __init__(
        self, sitzung: aiohttp.ClientSession, url: str, benutzer: str, passwort: str, geraet: str | None = None
    ) -> None:
        self._sitzung = sitzung
        self.url = dsm_adresse(url)
        self._benutzer = benutzer
        self._passwort = passwort
        self.geraet = geraet
        self._sid: str | None = None
        self._token: str | None = None
        self._apis: dict[str, dict[str, Any]] = {}

    async def _anfrage(self, pfad: str, daten: dict[str, Any]) -> dict[str, Any]:
        kopf = {"Accept": "application/json"}
        if self._token:
            kopf["X-SYNO-TOKEN"] = self._token
        try:
            async with self._sitzung.request(
                "POST",
                f"{self.url}/webapi/{pfad}",
                data=daten,
                headers=kopf,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as antwort:
                if antwort.status != 200:
                    raise DsmFehler(f"DSM antwortet mit HTTP {antwort.status}")
                try:
                    ergebnis = await antwort.json(content_type=None)
                except ValueError as err:
                    raise DsmFehler("Antwort der DSM ist kein JSON") from err
        except DsmFehler:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DsmFehler(f"DSM nicht erreichbar ({fehlertext(err)})") from err
        if not isinstance(ergebnis, dict):
            raise DsmFehler("unerwartete Antwort der DSM")
        return ergebnis

    async def _api(self, name: str, paket: str = "Snapshot Replication") -> tuple[str, int]:
        if name not in self._apis:
            ergebnis = await self._anfrage(
                "query.cgi", {"api": "SYNO.API.Info", "version": "1", "method": "query", "query": name}
            )
            info = (ergebnis.get("data") or {}).get(name)
            if not ergebnis.get("success") or not isinstance(info, dict):
                raise DsmFehler(f"Die DSM kennt {name} nicht – ist {paket} installiert?")
            self._apis[name] = info
        info = self._apis[name]
        return str(info.get("path") or "entry.cgi"), int(info.get("maxVersion") or 1)

    async def anmelden(self, code: str | None = None) -> str | None:
        """Anmelden; mit 2FA-Code (Einrichtung) gibt die DSM eine Gerätefreigabe zurück, die danach reicht."""
        pfad, hoechste = await self._api("SYNO.API.Auth")
        daten: dict[str, Any] = {
            "api": "SYNO.API.Auth",
            "version": str(min(6, hoechste)),
            "method": "login",
            "account": self._benutzer,
            "passwd": self._passwort,
            "session": "webui",  # wie die DSM-Oberfläche – dann sind auch die SYNO.Core-Schnittstellen erlaubt
            "format": "sid",
            "enable_syno_token": "yes",
            "enable_device_token": "yes",
            "device_name": self.GERAET,
        }
        if code:
            daten["otp_code"] = str(code).strip()
        elif self.geraet:
            daten["device_id"] = self.geraet
        ergebnis = await self._anfrage(pfad, daten)
        if not ergebnis.get("success"):
            nummer = int(((ergebnis.get("error") or {}).get("code")) or 0)
            raise DsmAnmeldungFehler(DSM_FEHLER.get(nummer, f"Anmeldung abgelehnt (Fehler {nummer})"), nummer)
        data = ergebnis.get("data") or {}
        self._sid = data.get("sid")
        self._token = data.get("synotoken")
        neu = data.get("did") or data.get("device_id")
        if neu:
            self.geraet = str(neu)
        return self.geraet

    async def abmelden(self) -> None:
        if not self._sid:
            return
        try:
            pfad, _ = await self._api("SYNO.API.Auth")
            daten = {"api": "SYNO.API.Auth", "version": "6", "method": "logout", "session": "webui", "_sid": self._sid}
            await self._anfrage(pfad, daten)
        except DsmFehler:
            pass
        finally:
            self._sid = None
            self._token = None

    async def snapshot_verfuegbar(self) -> None:
        """Vorab: gibt es die Snapshot-Schnittstelle (Paket Snapshot Replication)? Sonst DsmFehler."""
        await self._api("SYNO.Core.Share.Snapshot")

    async def snapshot_anlegen(self, freigabe: str, beschreibung: str) -> str:
        """Snapshot eines freigegebenen Ordners → Name des Snapshots (z. B. GMT+01-2026.12.01-20.31.05)."""
        if not self._sid:
            raise DsmFehler("nicht angemeldet")
        pfad, _ = await self._api("SYNO.Core.Share.Snapshot")
        ergebnis = await self._anfrage(
            pfad,
            {
                "api": "SYNO.Core.Share.Snapshot",
                "version": "1",
                "method": "create",
                "name": freigabe,  # wie in synology-api: Name als Text, snapinfo als JSON
                "snapinfo": json.dumps({"desc": beschreibung[:120], "lock": False}),
                "_sid": self._sid,
            },
        )
        if not ergebnis.get("success"):
            nummer = int(((ergebnis.get("error") or {}).get("code")) or 0)
            raise DsmFehler(DSM_FEHLER.get(nummer, f"Snapshot abgelehnt (Fehler {nummer})"), nummer)
        return str(ergebnis.get("data") or "")

    # ---------- Container Manager (Portainer starten, wenn er nicht antwortet) ----------

    DOCKER = "SYNO.Docker.Container"

    async def docker_container(self) -> list[dict[str, Any]]:
        """Alle Container laut Container Manager (auch gestoppte)."""
        if not self._sid:
            raise DsmFehler("nicht angemeldet")
        pfad, _ = await self._api(self.DOCKER, "Container Manager")
        ergebnis = await self._anfrage(
            pfad,
            {
                "api": self.DOCKER,
                "version": "1",
                "method": "list",
                "limit": "-1",
                "offset": "0",
                "type": "all",
                "_sid": self._sid,
            },
        )
        if not ergebnis.get("success"):
            nummer = int(((ergebnis.get("error") or {}).get("code")) or 0)
            raise DsmFehler(DSM_FEHLER.get(nummer, f"Container-Liste abgelehnt (Fehler {nummer})"), nummer)
        daten = ergebnis.get("data")
        liste = daten.get("containers") if isinstance(daten, dict) else daten
        return [c for c in liste or [] if isinstance(c, dict)]

    async def docker_starten(self, name: str) -> None:
        """Container starten. Den Namen erst als Text, dann (falls abgelehnt) als JSON – beide Schreibweisen kommen
        in der DSM vor; ein zweites Starten schadet nicht (läuft er schon, ändert sich nichts)."""
        if not self._sid:
            raise DsmFehler("nicht angemeldet")
        pfad, _ = await self._api(self.DOCKER, "Container Manager")
        nummer = 0
        for wert in (name, json.dumps(name)):
            ergebnis = await self._anfrage(
                pfad, {"api": self.DOCKER, "version": "1", "method": "start", "name": wert, "_sid": self._sid}
            )
            if ergebnis.get("success"):
                return
            nummer = int(((ergebnis.get("error") or {}).get("code")) or 0)
            if nummer in (105, 106, 107, 119):  # Rechte oder Sitzung – eine andere Schreibweise hilft nicht
                break
        raise DsmFehler(DSM_FEHLER.get(nummer, f"Container {name} ließ sich nicht starten (Fehler {nummer})"), nummer)


# ---------------------------------------------------------------- Docker Hub (Hauptversionen der Begleiter)


class DockerHubApi:
    def __init__(self, sitzung: aiohttp.ClientSession) -> None:
        self._sitzung = sitzung

    async def tags(self, repository: str) -> list[str] | None:
        """Die zuletzt aktualisierten Tags eines Images auf Docker Hub; Fehler → None."""
        try:
            async with self._sitzung.get(
                f"https://hub.docker.com/v2/repositories/{repository}/tags",
                params={"page_size": "100", "ordering": "last_updated"},
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=ZEITLIMIT_S),
            ) as antwort:
                if antwort.status != 200:
                    return None
                daten = await antwort.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None
        if not isinstance(daten, dict):
            return None
        return [str(t["name"]) for t in daten.get("results") or [] if isinstance(t, dict) and t.get("name")]

    async def hauptversion(self, repository: str) -> int | None:
        """Höchste Hauptversion eines Images auf Docker Hub ('library/postgres' → 18); Fehler → None."""
        return logik.hoechste_hauptversion(await self.tags(repository))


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

    async def releases(self, repo: str, etag: str | None = None) -> GitHubAntwort:
        """Die letzten Releases – für die Notizen und Abhängigkeiten aller Zwischenversionen."""
        return await self._holen(f"/repos/{repo}/releases?per_page=50", etag)

    async def release_zu_tag(self, repo: str, tag: str) -> GitHubAntwort:
        """Ein bestimmtes Release über seinen Tag – für die Notizen der installierten Version."""
        return await self._holen(f"/repos/{repo}/releases/tags/{quote(tag, safe='')}")
