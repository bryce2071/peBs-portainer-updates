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

Ohne Home Assistant testbar: Portainer, DSM, Uhr und Warten kommen von außen.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
import logging
import re
from typing import Any

from . import logik
from .api import DsmAnmeldungFehler, DsmApi, DsmFehler, PortainerAnmeldungFehler, PortainerApi, PortainerFehler

_LOGGER = logging.getLogger(__name__)

SCHRITTE = (
    ("pruefen", "Vorab prüfen"),
    ("laden", "Neues Image laden"),
    ("stoppen", "Stack stoppen"),
    ("snapshot", "Snapshot vom docker-Ordner"),
    ("starten", "Neue Version eintragen und starten"),
    ("warten", "Warten, bis alles läuft"),
)
STACK_INAKTIV = 2
DSM_SITZUNG_WEG = (106, 107, 119)  # Sitzung abgelaufen, unterbrochen oder ungültig → einmal neu anmelden


class Abbruch(Exception):
    """Geplanter Abbruch mit verständlicher Meldung."""


class Installation:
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
        self.app = app
        self.portainer = portainer
        self.dsm = dsm
        self.festschreiben = app.get("install_aktion") == "festschreiben"
        self.snapshot = snapshot and not self.festschreiben
        self._melden = melden
        self._jetzt = jetzt
        self._schlafen = schlafen
        self._stopp_zeit_s = stopp_zeit_s
        self._start_zeit_s = start_zeit_s
        self._takt_s = takt_s
        self._gestoppt = False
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
            "schritte": [{"id": k, "text": t, "status": "offen"} for k, t in SCHRITTE],
        }
        if self.festschreiben:
            self.lauf["schritte"][4]["text"] = "Feste Version eintragen und starten"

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
        if self.snapshot:
            if self.dsm is None:
                raise Abbruch("Für den Snapshot fehlt der Zugang zur DSM (Optionen der Integration).")
            if not freigaben:
                raise Abbruch(
                    "Die App speichert nichts in einem freigegebenen Ordner – ein Snapshot ist nicht möglich. "
                    "Ohne Snapshot starten?"
                )
            self._setzen("pruefen", "laeuft", "Vorab prüfen – Anmeldung an der DSM")
            await self.dsm.anmelden()
            self._angemeldet = True
            await self.dsm.snapshot_verfuegbar()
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
        if not self.snapshot:
            text = "Snapshot – nicht nötig" if self.festschreiben else "Snapshot – übersprungen (abgewählt)"
            self._setzen("snapshot", "uebersprungen", text)
        else:
            self._setzen("snapshot", "laeuft", f"Snapshot von {', '.join(freigaben)}")
            await self._snapshot(freigaben)
            self._setzen("snapshot", "fertig", f"Snapshot von {', '.join(freigaben)} angelegt")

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

    async def _abbrechen(self, meldung: str) -> None:
        """Fehlerfall: Schritt markieren, gestoppten Stack wieder starten, Rückweg beschreiben."""
        schritt = self._laufender_schritt()
        if schritt:
            self._setzen(schritt, "fehler")
        self.lauf["status"] = "fehler"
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
        if self.lauf["snapshots"]:
            meldung += f" Snapshot: {', '.join(self.lauf['snapshots'])}."
        self.lauf["meldung"] = meldung
        if self._geaendert:
            snapshot = ", ".join(self.lauf["snapshots"]) or "keiner angelegt"
            self.lauf["rueckweg"] = (
                f"Zurück: im Stack-Editor wieder „{self.app.get('image')}“ eintragen und „Update the stack“. Hat die "
                "neue Version die Datenbank schon umgebaut, vorher den App-Ordner aus dem Snapshot zurückholen "
                f"({snapshot})."
            )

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
