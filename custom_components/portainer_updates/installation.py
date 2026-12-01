"""Update einer App aus Home Assistant heraus – Schritt für Schritt, mit Fortschritt für die Karte.

Ablauf beim Update:
1. Vorab prüfen: Stack aus Portainer (Compose, nicht aus Git), Image-Zeile in der Stack-Datei, Ordner für den
   Snapshot, Anmeldung an der DSM – alles, bevor etwas angehalten wird.
2. Neues Image laden – solange die App noch läuft. Schlägt das fehl, bleibt alles, wie es ist.
3. Stack stoppen (damit die Datenbank im Snapshot in sich stimmig ist)
4. Snapshot der freigegebenen Ordner mit den Daten der App (DSM, Snapshot Replication)
5. Neue Version in die Stack-Datei eintragen und starten („Update the stack“)
6. Warten, bis alle Container laufen (und gesund sind) und die App das neue Image hat

Begleiter (Datenbank, Redis …) werden nicht angefasst – genau wie beim Update von Hand.
Beim Festschreiben (läuft mit latest → genau diese Version fest eintragen) entfallen Stoppen und Snapshot.
Geht vor Schritt 5 etwas schief, startet die App wieder mit der alten Version. Ab Schritt 5 steht im Ergebnis der
Rückweg (alte Image-Zeile, Snapshot); Daten zurückholen bleibt Handarbeit.

Portainer selbst (PortainerInstallation) kann sich nicht über die eigene Schnittstelle neu erstellen – der Befehl
würde mitten im Ablauf abreißen. Das übernimmt Portainers offizieller Updater (portainer/portainer-updater) als
Hilfs-Container: er übernimmt alle Einstellungen, startet die neue Version und bei einem Fehler wieder die alte.

Ohne Home Assistant testbar: Portainer, DSM, Docker Hub, Uhr und Warten kommen von außen.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
import logging
import re
import secrets
from typing import Any

from . import logik
from .api import (
    DockerHubApi,
    DsmAnmeldungFehler,
    DsmApi,
    DsmFehler,
    PortainerAnmeldungFehler,
    PortainerApi,
    PortainerFehler,
)

_LOGGER = logging.getLogger(__name__)

SCHRITTE = (
    ("pruefen", "Vorab prüfen"),
    ("laden", "Neues Image laden"),
    ("stoppen", "Stack stoppen"),
    ("snapshot", "Snapshot vom docker-Ordner"),
    ("starten", "Neue Version eintragen und starten"),
    ("warten", "Warten, bis alles läuft"),
)
SCHRITTE_PORTAINER = (
    ("pruefen", "Vorab prüfen"),
    ("laden", "Neue Images laden"),
    ("snapshot", "Snapshot vom docker-Ordner"),
    ("starten", "Portainer-Updater starten"),
    ("warten", "Warten, bis Portainer mit der neuen Version läuft"),
    ("aufraeumen", "Aufräumen"),
)
STACK_INAKTIV = 2
DSM_SITZUNG_WEG = (106, 107, 119)  # Sitzung abgelaufen, unterbrochen oder ungültig → einmal neu anmelden
HELFER_LABEL = "pebs.portainer-updates.helfer"


class Abbruch(Exception):
    """Geplanter Abbruch mit verständlicher Meldung."""


class _Ablauf:
    """Gemeinsamer Teil: Fortschritt, Fehlerbehandlung, Anmeldung an der DSM und Snapshot."""

    SCHRITTE: tuple[tuple[str, str], ...] = SCHRITTE

    def __init__(
        self,
        app: dict[str, Any],
        portainer: PortainerApi,
        dsm: DsmApi | None,
        snapshot: bool,
        melden: Callable[[], None],
        jetzt: Callable[[], datetime],
        schlafen: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        start_zeit_s: float = 900,
        takt_s: float = 5,
    ) -> None:
        self.app = app
        self.portainer = portainer
        self.dsm = dsm
        self.snapshot = snapshot
        self._melden = melden
        self._jetzt = jetzt
        self._schlafen = schlafen
        self._start_zeit_s = start_zeit_s
        self._takt_s = takt_s
        self._geaendert = False
        self._angemeldet = False
        self.lauf: dict[str, Any] = {
            "app_id": app.get("id"),
            "name": app.get("name"),
            "aktion": app.get("install_aktion"),
            "von": app.get("installiert"),
            "ziel": app.get("install_ziel"),
            "altes_image": app.get("image"),
            "neues_image": app.get("install_image"),
            "status": "laeuft",
            "meldung": "",
            "rueckweg": None,
            "snapshots": [],
            "prozent": 0,
            "start": jetzt().isoformat(),
            "ende": None,
            "schritte": [{"id": k, "text": t, "status": "offen"} for k, t in self.SCHRITTE],
        }

    # ---------- Fortschritt ----------

    def _setzen(self, schritt: str, status: str, text: str | None = None) -> None:
        for s in self.lauf["schritte"]:
            if s["id"] == schritt:
                s["status"] = status
                if text:
                    s["text"] = text
        schritte = self.lauf["schritte"]
        erledigt = sum(1 for s in schritte if s["status"] in ("fertig", "uebersprungen"))
        laufend = sum(1 for s in schritte if s["status"] == "laeuft")
        self.lauf["prozent"] = round(100 * (erledigt + 0.5 * laufend) / len(schritte))
        self._melden()

    def _laufender_schritt(self) -> str | None:
        return next((s["id"] for s in self.lauf["schritte"] if s["status"] == "laeuft"), None)

    # ---------- Ablauf ----------

    async def ausfuehren(self) -> dict[str, Any]:
        try:
            await self._ablauf()
        except asyncio.CancelledError:
            await self._abbrechen("Abgebrochen, weil Home Assistant beendet wurde.")
            raise
        except Abbruch as err:
            await self._abbrechen(str(err))
        except PortainerAnmeldungFehler:
            await self._abbrechen("Portainer hat den Zugriffsschlüssel abgelehnt.")
        except PortainerFehler as err:
            await self._abbrechen(f"Portainer: {err}.")
        except DsmAnmeldungFehler as err:
            await self._abbrechen(f"Anmeldung an der DSM: {err} – bitte in den Optionen der Integration neu anmelden.")
        except DsmFehler as err:
            await self._abbrechen(f"DSM: {err}.")
        except Exception as err:  # noqa: BLE001 – die App darf nie gestoppt liegen bleiben
            _LOGGER.exception("Unerwarteter Fehler beim Update von %s", self.app.get("name"))
            await self._abbrechen(f"Unerwarteter Fehler ({type(err).__name__}: {err}).")
        finally:
            await self._dsm_abmelden()
            self.lauf["ende"] = self._jetzt().isoformat()
            self._melden()
        return self.lauf

    async def _ablauf(self) -> None:
        raise NotImplementedError

    async def _abbrechen(self, meldung: str) -> None:
        """Fehlerfall: laufenden Schritt markieren, aufräumen (je Art), Snapshot und Rückweg nennen."""
        schritt = self._laufender_schritt()
        if schritt:
            self._setzen(schritt, "fehler")
        self.lauf["status"] = "fehler"
        try:
            meldung = await self._nach_fehler(meldung)
        except Exception:  # noqa: BLE001 – die Meldung muss trotzdem ankommen
            _LOGGER.exception("Aufräumen nach dem Fehler beim Update von %s fehlgeschlagen", self.app.get("name"))
        if self.lauf["snapshots"]:
            meldung += f" Snapshot: {', '.join(self.lauf['snapshots'])}."
        self.lauf["meldung"] = meldung

    async def _nach_fehler(self, meldung: str) -> str:
        return meldung

    async def _dsm_vorbereiten(self, freigaben: list[str], ohne_freigabe: str) -> None:
        """Vorab: Zugang zur DSM und Snapshot-Schnittstelle prüfen – bevor irgendetwas angehalten wird."""
        if not self.snapshot:
            return
        if self.dsm is None:
            raise Abbruch("Für den Snapshot fehlt der Zugang zur DSM (Optionen der Integration).")
        if not freigaben:
            raise Abbruch(f"{ohne_freigabe} – ein Snapshot ist nicht möglich. Ohne Snapshot starten?")
        self._setzen("pruefen", "laeuft", "Vorab prüfen – Anmeldung an der DSM")
        await self.dsm.anmelden()
        self._angemeldet = True
        await self.dsm.snapshot_verfuegbar()

    async def _snapshot_schritt(self, freigaben: list[str], nicht_noetig: bool = False) -> None:
        if not self.snapshot:
            text = "Snapshot – nicht nötig" if nicht_noetig else "Snapshot – übersprungen (abgewählt)"
            self._setzen("snapshot", "uebersprungen", text)
            return
        self._setzen("snapshot", "laeuft", f"Snapshot von {', '.join(freigaben)}")
        await self._snapshot(freigaben)
        self._setzen("snapshot", "fertig", f"Snapshot von {', '.join(freigaben)} angelegt")

    async def _snapshot(self, freigaben: list[str]) -> None:
        assert self.dsm is not None
        beschreibung = (
            f"Vor Update {self.app.get('name')} {self.lauf.get('von')} → {self.lauf.get('ziel')} (Home Assistant)"
        )
        for freigabe in freigaben:
            try:
                name = await self.dsm.snapshot_anlegen(freigabe, beschreibung)
            except DsmAnmeldungFehler:
                raise
            except DsmFehler as err:
                if err.code not in DSM_SITZUNG_WEG:
                    raise
                await self.dsm.anmelden()  # das Laden kann dauern – die Sitzung ist dann abgelaufen
                name = await self.dsm.snapshot_anlegen(freigabe, beschreibung)
            self.lauf["snapshots"].append(f"{freigabe}: {name}")

    async def _dsm_abmelden(self) -> None:
        if self._angemeldet and self.dsm is not None:
            self._angemeldet = False
            try:
                await self.dsm.abmelden()
            except Exception:  # noqa: BLE001 – Abmelden ist nur Aufräumen
                _LOGGER.debug("Abmelden an der DSM fehlgeschlagen", exc_info=True)


class Installation(_Ablauf):
    """Update (oder feste Version) einer App aus einem Portainer-Stack."""

    def __init__(
        self,
        app: dict[str, Any],
        portainer: PortainerApi,
        dsm: DsmApi | None,
        snapshot: bool,
        melden: Callable[[], None],
        jetzt: Callable[[], datetime],
        schlafen: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        stopp_zeit_s: float = 180,
        start_zeit_s: float = 900,
        takt_s: float = 5,
    ) -> None:
        self.festschreiben = app.get("install_aktion") == "festschreiben"
        super().__init__(
            app,
            portainer,
            dsm,
            snapshot and not self.festschreiben,
            melden,
            jetzt,
            schlafen,
            start_zeit_s,
            takt_s,
        )
        self._stopp_zeit_s = stopp_zeit_s
        self._gestoppt = False
        if self.festschreiben:
            self.lauf["schritte"][4]["text"] = "Feste Version eintragen und starten"

    async def _ablauf(self) -> None:
        app = self.app
        stack_id, umgebung, projekt = app.get("stack_id"), app.get("umgebung_id"), str(app.get("stack") or "")
        altes, neues = str(app.get("image") or ""), str(app.get("install_image") or "")

        # 1. Vorab prüfen – noch läuft alles wie bisher
        self._setzen("pruefen", "laeuft")
        if not neues or stack_id is None:
            raise Abbruch("Für diese App ist kein Update vorbereitet.")
        stack = await self.portainer.stack(stack_id)
        if stack.get("GitConfig"):
            raise Abbruch("Der Stack kommt aus einem Git-Repository – die Version bitte dort ändern.")
        if stack.get("Type") not in (2, None):
            raise Abbruch("Nur Compose-Stacks lassen sich von hier aus aktualisieren.")
        datei = await self.portainer.stack_datei(stack_id)
        neue_datei, anzahl = logik.image_ersetzen(datei, altes, neues)
        if anzahl == 0:
            raise Abbruch(f"Die Zeile „image: {altes}“ steht so nicht in der Stack-Datei.")
        container = await self.portainer.stack_container(umgebung, projekt)
        freigaben = logik.freigaben_aus_mounts(container)
        await self._dsm_vorbereiten(freigaben, "Die App speichert nichts in einem freigegebenen Ordner")
        self._setzen("pruefen", "fertig", "Vorab prüfen")

        # 2. Neues Image laden (die App läuft noch)
        self._setzen("laden", "laeuft", f"Neues Image laden ({neues})")
        await self.portainer.image_laden(umgebung, neues)
        self._setzen("laden", "fertig", f"Neues Image geladen ({neues})")

        # 3. Stack stoppen
        if self.festschreiben:
            self._setzen("stoppen", "uebersprungen", "Stack stoppen – nicht nötig, die Version bleibt gleich")
        else:
            self._setzen("stoppen", "laeuft")
            self._gestoppt = True
            await self.portainer.stack_stoppen(stack_id, umgebung)
            await self._warten_bis_gestoppt(umgebung, projekt)
            self._setzen("stoppen", "fertig", "Stack gestoppt")

        # 4. Snapshot
        await self._snapshot_schritt(freigaben, nicht_noetig=self.festschreiben)

        # 5. Neue Version eintragen und starten
        self._setzen("starten", "laeuft")
        env = stack.get("Env") or []
        try:
            await self.portainer.stack_aktualisieren(stack_id, umgebung, neue_datei, env)
        except PortainerAnmeldungFehler:
            raise
        except PortainerFehler:
            if not self._gestoppt:
                raise
            # ein gestoppter Stack lässt sich nicht in jeder Portainer-Version aktualisieren: erst starten
            await self.portainer.stack_starten(stack_id, umgebung)
            self._gestoppt = False
            await self.portainer.stack_aktualisieren(stack_id, umgebung, neue_datei, env)
        self._geaendert = True
        nachher = await self.portainer.stack(stack_id)
        if nachher.get("Status") == STACK_INAKTIV:
            await self.portainer.stack_starten(stack_id, umgebung)
        self._gestoppt = False
        self._setzen("starten", "fertig")

        # 6. Warten, bis alles läuft
        self._setzen("warten", "laeuft")
        await self._warten_bis_bereit(umgebung, projekt)
        self._setzen("warten", "fertig", "Alles läuft")

        self.lauf["status"] = "fertig"
        self.lauf["prozent"] = 100
        if self.festschreiben:
            self.lauf["meldung"] = f"{app.get('name')} läuft jetzt mit der festen Version {neues}."
        else:
            self.lauf["meldung"] = f"{app.get('name')} läuft jetzt mit Version {self.lauf['ziel']}."

    async def _nach_fehler(self, meldung: str) -> str:
        """Gestoppten Stack wieder starten, Rückweg beschreiben."""
        neu_gestartet = True
        if self._gestoppt:
            try:
                await self.portainer.stack_starten(self.app.get("stack_id"), self.app.get("umgebung_id"))
                self._gestoppt = False
            except Exception as err:  # noqa: BLE001
                neu_gestartet = False
                meldung += f" Achtung: Der Stack ließ sich nicht wieder starten ({err}) – bitte in Portainer starten."
        if not self._geaendert and neu_gestartet:
            meldung += " Es wurde nichts geändert, die App läuft wie bisher."
        if self._geaendert:
            snapshot = ", ".join(self.lauf["snapshots"]) or "keiner angelegt"
            self.lauf["rueckweg"] = (
                f"Zurück: im Stack-Editor wieder „{self.app.get('image')}“ eintragen und „Update the stack“. Hat die "
                "neue Version die Datenbank schon umgebaut, vorher den App-Ordner aus dem Snapshot zurückholen "
                f"({snapshot})."
            )
        return meldung

    async def _warten_bis_gestoppt(self, umgebung: Any, projekt: str) -> None:
        versuche = max(1, int(self._stopp_zeit_s / self._takt_s))
        for _ in range(versuche):
            container = await self.portainer.stack_container(umgebung, projekt)
            if not any(c.get("State") == "running" for c in container):
                return
            await self._schlafen(self._takt_s)
        raise Abbruch("Der Stack ließ sich nicht stoppen.")

    async def _warten_bis_bereit(self, umgebung: Any, projekt: str) -> None:
        versuche = max(1, int(self._start_zeit_s / self._takt_s))
        fehler_in_folge = 0
        text: str | None = None
        haupt, neues = self.app.get("container"), self.lauf["neues_image"]
        zuletzt = ""
        for _ in range(versuche):
            container = await self.portainer.stack_container(umgebung, projekt)
            zustand, text = logik.container_bereit(container, haupt)
            if zustand == "bereit":
                haupt_c = next((c for c in container if logik.container_name(c) == haupt), None)
                if haupt_c is not None and not logik.gleiches_image(haupt_c.get("Image"), neues):
                    zustand, text = "wartet", f"Container {haupt} läuft noch mit {haupt_c.get('Image')}"
                elif haupt_c is None and not any(logik.gleiches_image(c.get("Image"), neues) for c in container):
                    zustand, text = "wartet", f"noch kein Container mit {neues}"
            if zustand == "bereit":
                return
            # nur melden, wenn sich mehr als die Laufzeit („Up 12 seconds“) geändert hat
            if re.sub(r"\d+", "#", str(text)) != zuletzt:
                zuletzt = re.sub(r"\d+", "#", str(text))
                self._setzen("warten", "laeuft", f"Warten, bis alles läuft – {text}")
            fehler_in_folge = fehler_in_folge + 1 if zustand == "fehler" else 0
            if fehler_in_folge >= 3:
                raise Abbruch(f"Die App startet nicht: {text}.")
            await self._schlafen(self._takt_s)
        minuten = round(self._start_zeit_s / 60)
        dauer = "1 Minute" if minuten == 1 else f"{minuten} Minuten"
        raise Abbruch(f"Nach {dauer} läuft noch nicht alles ({text}) – bitte in Portainer nachsehen.")


class PortainerInstallation(_Ablauf):
    """Portainer selbst aktualisieren – mit Portainers offiziellem Updater als Hilfs-Container.

    Der Updater (portainer/portainer-updater, Befehl „portainer --image …“) sucht den Container mit dem Kennzeichen
    io.portainer.server, legt daneben einen neuen mit denselben Einstellungen und dem neuen Image an, stoppt den
    alten, startet den neuen und entfernt den alten erst, wenn der neue läuft – sonst startet er den alten wieder.
    Home Assistant wartet, bis Portainer mit der neuen Version antwortet, und entfernt danach den Hilfs-Container.
    """

    SCHRITTE = SCHRITTE_PORTAINER

    def __init__(
        self,
        app: dict[str, Any],
        portainer: PortainerApi,
        hub: DockerHubApi,
        dsm: DsmApi | None,
        snapshot: bool,
        melden: Callable[[], None],
        jetzt: Callable[[], datetime],
        schlafen: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        start_zeit_s: float = 600,
        takt_s: float = 5,
    ) -> None:
        super().__init__(app, portainer, dsm, snapshot, melden, jetzt, schlafen, start_zeit_s, takt_s)
        self.hub = hub
        self.updater: str | None = None
        self._helfer: str | None = None
        self._helfer_name: str | None = None

    async def _ablauf(self) -> None:
        umgebung = self.app.get("umgebung_id")
        ziel, neues = str(self.lauf.get("ziel") or ""), str(self.lauf.get("neues_image") or "")

        # 1. Vorab prüfen
        self._setzen("pruefen", "laeuft")
        if not ziel or not neues:
            raise Abbruch("Für Portainer ist kein Update vorbereitet.")
        version = await self.portainer.version()
        if version is None:
            raise Abbruch("Portainer antwortet nicht.")
        if logik.version_normal(version) == ziel:
            raise Abbruch(f"Portainer läuft schon mit Version {ziel}.")
        alle = await self.portainer.container(umgebung)
        server, grund = logik.portainer_server(alle)
        if server is None:
            raise Abbruch(str(grund))
        await self._alte_helfer_entfernen(umgebung, alle)
        tag = logik.updater_tag(await self.hub.tags(logik.UPDATER_REPOSITORY), ziel)
        if tag is None:
            raise Abbruch(
                "Auf Docker Hub ist keine passende Version von portainer/portainer-updater zu finden "
                "(oder Docker Hub ist gerade nicht erreichbar)."
            )
        self.updater = f"{logik.UPDATER_REPOSITORY}:{tag}"
        socket = logik.docker_socket(server)
        freigaben = logik.freigaben_aus_mounts([server])
        await self._dsm_vorbereiten(
            freigaben, "Portainer speichert seine Daten nicht in einem freigegebenen Ordner, sondern in einem Volume"
        )
        self._setzen("pruefen", "fertig", f"Vorab prüfen – Container {logik.container_name(server)}, Updater {tag}")

        # 2. Neue Images laden (Portainer läuft noch)
        for nummer, image in enumerate((neues, self.updater), 1):
            self._setzen("laden", "laeuft", f"Neue Images laden ({nummer}/2: {image})")
            await self.portainer.image_laden(umgebung, image)
        self._setzen("laden", "fertig", "Neue Images geladen")

        # 3. Snapshot (Portainer läuft weiter, die Datenbank sichert Portainer vor dem Umbau zusätzlich selbst)
        await self._snapshot_schritt(freigaben)

        # 4. Updater starten – ab hier arbeitet er unabhängig von Portainer
        self._setzen("starten", "laeuft")
        self._helfer_name = f"pebs-portainer-updater-{secrets.token_hex(4)}"
        konfig = {
            "Image": self.updater,
            "Cmd": ["portainer", "--image", neues, "--env-type", "standalone"],
            "Labels": {"io.portainer.updater": "true", "io.portainer.hideStack": "true", HELFER_LABEL: "true"},
            "Tty": True,  # Protokoll als reiner Text (ohne Docker-Steuerbytes)
            "HostConfig": {
                "Binds": [f"{socket}:/var/run/docker.sock"],
                "AutoRemove": False,  # danach Protokoll lesen, dann selbst entfernen
                "RestartPolicy": {"Name": "no"},
            },
        }
        self._helfer = await self.portainer.container_anlegen(umgebung, self._helfer_name, konfig)
        await self.portainer.container_starten(umgebung, self._helfer)
        self._geaendert = True
        self._setzen("starten", "fertig", f"Portainer-Updater gestartet ({self._helfer_name})")

        # 5. Warten, bis Portainer mit der neuen Version antwortet – und der Updater fertig ist (er entfernt danach
        #    noch den alten Container und gibt dem neuen den alten Namen; vorher darf er nicht weg)
        self._setzen("warten", "laeuft")
        await self._warten_auf_portainer(umgebung, ziel)
        self._setzen("warten", "laeuft", "Warten – der Updater räumt den alten Container weg …")
        code = await self._warten_auf_helfer(umgebung)
        self._setzen("warten", "fertig", f"Portainer läuft mit Version {ziel}")

        # 6. Aufräumen
        self._setzen("aufraeumen", "laeuft")
        meldung = f"Portainer läuft jetzt mit Version {ziel} ({neues})."
        if code is None:
            self._setzen(
                "aufraeumen",
                "uebersprungen",
                f"Aufräumen – der Updater ist noch nicht fertig; {self._helfer_name} später im Container Manager "
                "löschen",
            )
        else:
            if code != 0:
                grund = logik.updater_meldung(await self._helfer_logs(umgebung)) or f"Exit-Code {code}"
                meldung += f" Der Updater meldete zum Schluss: {grund}."
            try:
                await self.portainer.container_entfernen(umgebung, self._helfer)
                self._setzen("aufraeumen", "fertig", "Updater-Container entfernt")
            except PortainerFehler:
                self._setzen(
                    "aufraeumen",
                    "uebersprungen",
                    f"Aufräumen – den Container {self._helfer_name} bitte im Container Manager löschen",
                )
        self.lauf["status"] = "fertig"
        self.lauf["prozent"] = 100
        self.lauf["meldung"] = meldung

    async def _alte_helfer_entfernen(self, umgebung: Any, alle: list[dict[str, Any]]) -> None:
        """Reste früherer Läufe wegräumen; läuft noch ein Updater, lieber abbrechen."""
        for c in alle:
            if str((c.get("Labels") or {}).get(HELFER_LABEL, "")).lower() != "true":
                continue
            if c.get("State") == "running":
                raise Abbruch(f"Es läuft noch ein Portainer-Updater ({logik.container_name(c)}) – bitte warten.")
            try:
                await self.portainer.container_entfernen(umgebung, str(c.get("Id")))
            except PortainerFehler:
                _LOGGER.debug("Alter Updater-Container %s ließ sich nicht entfernen", c.get("Id"))

    async def _warten_auf_portainer(self, umgebung: Any, ziel: str) -> None:
        versuche = max(1, int(self._start_zeit_s / self._takt_s))
        weg = False
        for _ in range(versuche):
            await self._schlafen(self._takt_s)
            version = await self.portainer.version()
            if version is None:
                if not weg:
                    weg = True
                    self._setzen("warten", "laeuft", "Warten – Portainer startet mit der neuen Version …")
                continue
            if logik.version_normal(version) == ziel:
                return
            # Portainer antwortet mit der alten Version: läuft der Updater noch?
            info = await self._helfer_info(umgebung)
            zustand = (info or {}).get("State") or {}
            if info is not None and zustand.get("Status") in ("exited", "dead"):
                grund = logik.updater_meldung(await self._helfer_logs(umgebung))
                grund = grund or f"Exit-Code {zustand.get('ExitCode')}"
                if weg:
                    raise Abbruch(
                        "Die neue Version ist nicht angelaufen – der Updater hat wieder Portainer "
                        f"{version} gestartet. Grund: {grund}."
                    )
                raise Abbruch(f"Der Portainer-Updater hat abgebrochen: {grund}.")
        minuten = round(self._start_zeit_s / 60)
        dauer = "1 Minute" if minuten == 1 else f"{minuten} Minuten"
        raise Abbruch(f"Portainer meldet sich nach {dauer} nicht mit Version {ziel}.")

    async def _warten_auf_helfer(self, umgebung: Any, zeit_s: float = 180) -> int | None:
        """Exit-Code des Updaters, sobald er fertig ist – None, wenn er nach drei Minuten noch läuft."""
        for _ in range(max(1, int(zeit_s / self._takt_s))):
            info = await self._helfer_info(umgebung)
            if info is None:
                return None
            zustand = info.get("State") or {}
            if zustand.get("Status") in ("exited", "dead"):
                try:
                    return int(zustand.get("ExitCode") or 0)
                except (TypeError, ValueError):
                    return 1
            await self._schlafen(self._takt_s)
        return None

    async def _helfer_info(self, umgebung: Any) -> dict[str, Any] | None:
        if not self._helfer:
            return None
        try:
            return await self.portainer.container_details(umgebung, self._helfer)
        except PortainerFehler:
            return None

    async def _helfer_logs(self, umgebung: Any) -> str:
        try:
            return await self.portainer.container_logs(umgebung, str(self._helfer))
        except PortainerFehler:
            return ""

    async def _nach_fehler(self, meldung: str) -> str:
        if not self._geaendert:
            return meldung + " Es wurde nichts geändert, Portainer läuft wie bisher."
        umgebung = self.app.get("umgebung_id")
        version = await self.portainer.version()
        if version is None:
            self.lauf["rueckweg"] = (
                "Portainer antwortet nicht: im Container Manager nachsehen. Der Updater lässt den alten Container "
                "„portainer“ stehen, bis der neue läuft – ihn dort starten (und einen übrig gebliebenen "
                "„portainer-update“ löschen)."
            )
            return meldung
        info = await self._helfer_info(umgebung)
        if info is not None and ((info.get("State") or {}).get("Status") in ("exited", "dead")):
            try:
                await self.portainer.container_entfernen(umgebung, str(self._helfer))
            except PortainerFehler:
                meldung += f" Den Container {self._helfer_name} bitte im Container Manager löschen."
        return meldung
