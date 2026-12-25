"""Update aus Home Assistant: Ablauf, Fortschritt und alle Fehlerwege (Portainer und DSM als Attrappen)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import re
from typing import Any

import pytest
from ha_attrappe import UHR
from portainer_updates.api import DsmAnmeldungFehler, DsmFehler, PortainerFehler
from portainer_updates.installation import HELFER_LABEL, Installation, PortainerInstallation

STACK_DATEI = (
    "services:\n"
    "  dawarich_app:\n"
    "    image: freikin/dawarich:1.23.0\n"
    "    volumes:\n"
    "      - /volume1/docker/dawarich/public:/var/app/public\n"
    "  dawarich_sidekiq:\n"
    "    image: freikin/dawarich:1.23.0\n"
    "  dawarich_db:\n"
    "    image: postgis/postgis:17-3.5-alpine\n"
)


class Portainer:
    """Stack „dawarich“ (ID 5) mit App, Sidekiq und Datenbank – merkt sich jeden Aufruf."""

    def __init__(self, datei: str = STACK_DATEI) -> None:
        self.datei = datei
        self.daten: dict[str, Any] = {"Id": 5, "Name": "dawarich", "Type": 2, "Status": 1, "Env": [{"name": "A"}]}
        self.laeuft = True
        self.protokoll: list[str] = []
        self.fehler: dict[str, BaseException | list[BaseException]] = {}
        self.app_zustand = ("running", "Up 3 seconds")

    def _schritt(self, name: str) -> None:
        self.protokoll.append(name)
        fehler = self.fehler.get(name)
        if isinstance(fehler, list):
            if fehler:
                raise fehler.pop(0)
        elif fehler is not None:
            raise fehler

    def _images(self) -> dict[str, str]:
        return dict(re.findall(r"  (\w+):\n    image: (\S+)", self.datei))

    async def stack(self, stack_id: Any) -> dict[str, Any]:
        self._schritt("stack")
        return dict(self.daten)

    async def stack_datei(self, stack_id: Any) -> str:
        self._schritt("datei")
        return self.datei

    async def stack_container(self, umgebung: Any, projekt: str) -> list[dict[str, Any]]:
        self._schritt("container")
        if not self.laeuft:
            return []
        liste = []
        for name, image in self._images().items():
            zustand, status = self.app_zustand if name == "dawarich_app" else ("running", "Up 1 hour")
            mounts = [{"Type": "bind", "Source": "/volume1/docker/dawarich/public"}] if name == "dawarich_app" else []
            liste.append({"Names": [f"/{name}"], "Image": image, "State": zustand, "Status": status, "Mounts": mounts})
        return liste

    async def image_laden(self, umgebung: Any, image: str) -> None:
        self._schritt(f"laden {image}")

    async def stack_stoppen(self, stack_id: Any, umgebung: Any) -> None:
        self._schritt("stoppen")
        self.laeuft = False
        self.daten["Status"] = 2

    async def stack_starten(self, stack_id: Any, umgebung: Any) -> None:
        self._schritt("starten")
        self.laeuft = True
        self.daten["Status"] = 1

    async def stack_aktualisieren(self, stack_id: Any, umgebung: Any, datei: str, env: list[Any]) -> None:
        self._schritt("aktualisieren")
        assert env == [{"name": "A"}]
        self.datei = datei
        self.laeuft = True  # Portainer stellt bereit – der Status kann trotzdem „gestoppt“ bleiben


class Dsm:
    def __init__(self) -> None:
        self.geraet = "did-1"
        self.protokoll: list[str] = []
        self.fehler: dict[str, list[BaseException]] = {}

    def _schritt(self, name: str) -> None:
        self.protokoll.append(name)
        if self.fehler.get(name):
            raise self.fehler[name].pop(0)

    async def anmelden(self, code: str | None = None) -> str:
        self._schritt("anmelden")
        return self.geraet

    async def snapshot_verfuegbar(self) -> None:
        self._schritt("verfuegbar")

    async def snapshot_anlegen(self, freigabe: str, beschreibung: str) -> str:
        self._schritt(f"snapshot {freigabe}")
        assert "1.23.0 → 1.24.0" in beschreibung
        return "GMT+01-2026.12.01-20.31.05"

    async def abmelden(self) -> None:
        self._schritt("abmelden")


def app(**werte: Any) -> dict[str, Any]:
    daten = {
        "id": "2_dawarich",
        "name": "Dawarich",
        "stack": "dawarich",
        "stack_id": 5,
        "umgebung_id": 2,
        "container": "dawarich_app",
        "image": "freikin/dawarich:1.23.0",
        "installiert": "1.23.0",
        "install_aktion": "update",
        "install_ziel": "1.24.0",
        "install_image": "freikin/dawarich:1.24.0",
    }
    daten.update(werte)
    return daten


class Lauf:
    def __init__(
        self, portainer: Portainer, dsm: Dsm | None, snapshot: bool = True, antwort: bool | None = None, **werte: Any
    ) -> None:
        self.meldungen: list[dict[str, Any]] = []
        self.pausen: list[float] = []
        self.fragen: list[dict[str, Any]] = []  # Rückfragen, wie die Karte sie sieht
        self.beim_fragen: list[str] = []  # was Portainer zum Zeitpunkt der Frage zuletzt tat

        async def schlafen(sekunden: float) -> None:
            self.pausen.append(sekunden)
            lauf = self.installation.lauf
            if lauf["status"] == "wartet":
                if not self.fragen or self.fragen[-1] != lauf["frage"]:
                    self.fragen.append(dict(lauf["frage"]))
                    self.beim_fragen.append(portainer.protokoll[-1] if portainer.protokoll else "")
                if antwort is not None:
                    assert self.installation.antworten(antwort)

        self.installation = Installation(
            app=app(**werte),
            portainer=portainer,  # type: ignore[arg-type]
            dsm=dsm,  # type: ignore[arg-type]
            snapshot=snapshot,
            melden=self._melden,
            jetzt=lambda: UHR.jetzt,
            schlafen=schlafen,
            stopp_zeit_s=20,
            start_zeit_s=60,
            takt_s=5,
        )

    def _melden(self) -> None:
        lauf = self.installation.lauf
        self.meldungen.append({"prozent": lauf["prozent"], "laeuft": self.laufender()})

    def laufender(self) -> str | None:
        return next((s["id"] for s in self.installation.lauf["schritte"] if s["status"] == "laeuft"), None)

    async def ausfuehren(self) -> dict[str, Any]:
        return await self.installation.ausfuehren()


def status(lauf: dict[str, Any]) -> dict[str, str]:
    return {s["id"]: s["status"] for s in lauf["schritte"]}


async def test_update_komplett() -> None:
    portainer, dsm = Portainer(), Dsm()
    lauf_ = Lauf(portainer, dsm)
    assert lauf_.installation.lauf["status"] == "laeuft" and lauf_.installation.lauf["prozent"] == 0
    lauf = await lauf_.ausfuehren()

    assert lauf["status"] == "fertig" and lauf["prozent"] == 100
    assert lauf["meldung"] == "Dawarich läuft jetzt mit Version 1.24.0."
    assert set(status(lauf).values()) == {"fertig"}
    assert lauf["snapshots"] == ["docker: GMT+01-2026.12.01-20.31.05"] and lauf["rueckweg"] is None
    assert lauf["start"] and lauf["ende"]
    # Reihenfolge: erst alles prüfen und laden (App läuft noch), dann stoppen, Snapshot, eintragen, starten
    assert portainer.protokoll == [
        "stack",
        "datei",
        "container",
        "laden freikin/dawarich:1.24.0",
        "stoppen",
        "container",
        "aktualisieren",
        "stack",
        "starten",  # Portainer meldete den Stack nach dem Aktualisieren noch als gestoppt
        "container",
    ]
    assert dsm.protokoll == ["anmelden", "verfuegbar", "snapshot docker", "abmelden"]
    # App und Sidekiq auf der neuen Version, Datenbank unverändert
    assert portainer.datei.count("freikin/dawarich:1.24.0") == 2 and "postgis/postgis:17-3.5-alpine" in portainer.datei

    # Fortschritt: der laufende Schritt wandert weiter, der Balken steigt nie
    laufende = [m["laeuft"] for m in lauf_.meldungen if m["laeuft"]]
    assert list(dict.fromkeys(laufende)) == ["pruefen", "laden", "stoppen", "snapshot", "starten", "warten"]
    prozente = [m["prozent"] for m in lauf_.meldungen]
    assert prozente == sorted(prozente) and prozente[-1] == 100


async def test_laden_fehlgeschlagen_nichts_geaendert() -> None:
    portainer, dsm = Portainer(), Dsm()
    portainer.fehler["laden freikin/dawarich:1.24.0"] = PortainerFehler("manifest unknown")
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fehler"
    assert status(lauf) == {
        "pruefen": "fertig",
        "laden": "fehler",
        "stoppen": "offen",
        "snapshot": "offen",
        "starten": "offen",
        "warten": "offen",
    }
    assert lauf["meldung"] == "Portainer: manifest unknown. Es wurde nichts geändert, die App läuft wie bisher."
    assert "stoppen" not in portainer.protokoll and portainer.datei == STACK_DATEI
    assert dsm.protokoll == ["anmelden", "verfuegbar", "abmelden"]  # trotzdem sauber abgemeldet


async def test_dsm_anmeldung_vorab_abgelehnt_ohne_antwort_abgebrochen() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["anmelden"] = [DsmAnmeldungFehler("die DSM verlangt den 2-Faktor-Code", 403)]
    lauf_ = Lauf(portainer, dsm)
    lauf = await lauf_.ausfuehren()
    # erst gefragt – mit Grund und dem, was zu tun ist –, dann nach 15 Minuten ohne Antwort abgebrochen
    grund = (
        "Die DSM lehnt die Anmeldung ab: die DSM verlangt den 2-Faktor-Code – in den Optionen der Integration mit "
        "dem aktuellen 2-Faktor-Code neu anmelden"
    )
    assert [(f["art"], f["grund"]) for f in lauf_.fragen] == [("snapshot", grund)]
    assert lauf_.fragen[0]["bis"] == (UHR.jetzt + timedelta(minutes=15)).isoformat()
    assert len(lauf_.pausen) == 180  # 15 Minuten im Takt von 5 Sekunden
    assert lauf["status"] == "fehler" and status(lauf)["pruefen"] == "fehler" and lauf["frage"] is None
    assert lauf["meldung"] == (
        f"Abgebrochen, weil der Snapshot nicht ging ({grund}) und 15 Minuten keine Antwort kam. "
        "Es wurde nichts geändert, die App läuft wie bisher."
    )
    assert "stoppen" not in portainer.protokoll and dsm.protokoll == ["anmelden"]  # kein zweiter Versuch


async def test_snapshot_paket_fehlt_abgebrochen() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["verfuegbar"] = [DsmFehler("Die DSM kennt SYNO.Core.Share.Snapshot nicht")]
    lauf = await Lauf(portainer, dsm, antwort=False).ausfuehren()
    assert lauf["status"] == "fehler"
    assert lauf["meldung"].startswith(
        "Abgebrochen, weil der Snapshot nicht ging: Die DSM kennt SYNO.Core.Share.Snapshot nicht."
    )
    assert "stoppen" not in portainer.protokoll and dsm.protokoll[-1] == "abmelden"


async def test_dsm_nicht_erreichbar_ohne_snapshot_fortgesetzt() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["anmelden"] = [DsmFehler("DSM nicht erreichbar (keine Verbindung)")]
    lauf_ = Lauf(portainer, dsm, antwort=True)
    lauf = await lauf_.ausfuehren()
    assert [f["grund"] for f in lauf_.fragen] == ["DSM nicht erreichbar (keine Verbindung)"]
    assert lauf["status"] == "fertig" and lauf["ohne_snapshot"] == "DSM nicht erreichbar (keine Verbindung)"
    schritt = next(s for s in lauf["schritte"] if s["id"] == "snapshot")
    assert schritt == {
        "id": "snapshot",
        "text": "Snapshot – ausgelassen, auf deinen Wunsch ohne Snapshot (DSM nicht erreichbar (keine Verbindung))",
        "status": "uebersprungen",
    }
    assert lauf["snapshots"] == [] and portainer.datei.count("freikin/dawarich:1.24.0") == 2
    assert dsm.protokoll == ["anmelden"]


async def test_snapshot_sitzung_abgelaufen_einmal_neu_anmelden() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("Sitzung abgelaufen", 106)]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fertig"
    assert dsm.protokoll == ["anmelden", "verfuegbar", "snapshot docker", "anmelden", "snapshot docker", "abmelden"]


async def test_snapshot_fehlgeschlagen_abgebrochen() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("Snapshot abgelehnt (Fehler 3300)", 3300)]
    lauf_ = Lauf(portainer, dsm, antwort=False)
    lauf = await lauf_.ausfuehren()
    # während der Frage läuft die App wieder (alte Version)
    assert lauf_.beim_fragen == ["starten"]
    assert lauf["status"] == "fehler" and status(lauf)["snapshot"] == "fehler"
    assert portainer.protokoll[-1] == "starten" and portainer.laeuft
    assert lauf["meldung"] == (
        "Abgebrochen, weil der Snapshot nicht ging: Snapshot abgelehnt (Fehler 3300). "
        "Es wurde nichts geändert, die App läuft wie bisher."
    )
    assert portainer.datei == STACK_DATEI


async def test_snapshot_fehlgeschlagen_ohne_snapshot_fortgesetzt() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("Snapshot abgelehnt (Fehler 3300)", 3300)]
    lauf_ = Lauf(portainer, dsm, antwort=True)
    lauf = await lauf_.ausfuehren()
    assert lauf["status"] == "fertig" and lauf["ohne_snapshot"] == "Snapshot abgelehnt (Fehler 3300)"
    assert status(lauf)["snapshot"] == "uebersprungen"
    # gestoppt → für die Frage wieder gestartet → nach „fortsetzen“ erneut gestoppt → aktualisiert
    assert portainer.protokoll[3:10] == [
        "laden freikin/dawarich:1.24.0",
        "stoppen",
        "container",
        "starten",
        "stoppen",
        "container",
        "aktualisieren",
    ]
    assert portainer.datei.count("freikin/dawarich:1.24.0") == 2
    assert dsm.protokoll == ["anmelden", "verfuegbar", "snapshot docker", "abmelden"]


async def test_begleiter_werden_mit_umgestellt() -> None:
    datei = STACK_DATEI + "  dawarich_redis:\n    image: redis:7.0-alpine\n"
    portainer, dsm = Portainer(datei), Dsm()
    begleiter = [{"container": "dawarich_redis", "name": "Redis", "alt": "redis:7.0-alpine", "neu": "redis:7.4-alpine"}]
    lauf = await Lauf(portainer, dsm, install_begleiter=begleiter).ausfuehren()
    assert lauf["status"] == "fertig" and lauf["begleiter"] == begleiter
    assert "laden redis:7.4-alpine" in portainer.protokoll
    assert "image: redis:7.4-alpine" in portainer.datei and "redis:7.0-alpine" not in portainer.datei
    assert "postgis/postgis:17-3.5-alpine" in portainer.datei  # die Datenbank bleibt

    # steht die Zeile des Begleiters nicht so in der Datei: vorab abgebrochen, nichts geändert
    portainer = Portainer()
    lauf = await Lauf(portainer, Dsm(), install_begleiter=begleiter).ausfuehren()
    assert lauf["status"] == "fehler" and "redis:7.0-alpine" in lauf["meldung"]
    assert portainer.datei == STACK_DATEI and "stoppen" not in portainer.protokoll


async def test_ohne_snapshot() -> None:
    portainer = Portainer()
    lauf = await Lauf(portainer, None, snapshot=False).ausfuehren()
    assert lauf["status"] == "fertig"
    schritt = next(s for s in lauf["schritte"] if s["id"] == "snapshot")
    assert schritt == {"id": "snapshot", "text": "Snapshot – ausgelassen (beim Start abgewählt)", "status": "uebersprungen"}


async def test_vorab_pruefungen() -> None:
    # Image-Zeile steht anders in der Datei
    portainer = Portainer(STACK_DATEI.replace("freikin/dawarich:1.23.0", "docker.io/freikin/dawarich:1.23.0"))
    lauf = await Lauf(portainer, Dsm()).ausfuehren()
    assert "steht so nicht in der Stack-Datei" in lauf["meldung"] and portainer.protokoll == ["stack", "datei"]

    # Stack aus Git
    portainer = Portainer()
    portainer.daten["GitConfig"] = {"URL": "https://example.org/repo.git"}
    lauf = await Lauf(portainer, Dsm()).ausfuehren()
    assert "Git-Repository" in lauf["meldung"]

    # Snapshot gewünscht, aber kein Zugang zur DSM
    lauf = await Lauf(Portainer(), None, snapshot=True).ausfuehren()
    assert "Zugang zur DSM" in lauf["meldung"]

    # Snapshot gewünscht, aber keine Daten in einem freigegebenen Ordner
    portainer = Portainer(STACK_DATEI.replace("/volume1/docker/dawarich/public", "/tmp/x"))

    async def ohne_mounts(umgebung: Any, projekt: str) -> list[dict[str, Any]]:
        return [{"Names": ["/dawarich_app"], "Image": "freikin/dawarich:1.23.0", "State": "running", "Mounts": []}]

    portainer.stack_container = ohne_mounts  # type: ignore[method-assign]
    lauf = await Lauf(portainer, Dsm()).ausfuehren()
    assert "ein Snapshot ist nicht möglich" in lauf["meldung"]


async def test_aktualisieren_im_gestoppten_zustand_abgelehnt() -> None:
    portainer, dsm = Portainer(), Dsm()
    portainer.fehler["aktualisieren"] = [PortainerFehler("HTTP 400: stack is inactive")]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fertig"
    assert portainer.protokoll[6:10] == ["aktualisieren", "starten", "aktualisieren", "stack"]


async def test_app_startet_nicht_rueckweg() -> None:
    portainer, dsm = Portainer(), Dsm()
    portainer.app_zustand = ("exited", "Exited (1) 2 seconds ago")
    lauf_ = Lauf(portainer, dsm)
    lauf = await lauf_.ausfuehren()
    assert lauf["status"] == "fehler" and status(lauf)["warten"] == "fehler"
    assert lauf["meldung"].startswith("Die App startet nicht: Container dawarich_app ist beendet")
    assert "nichts geändert" not in lauf["meldung"]
    assert "freikin/dawarich:1.23.0" in lauf["rueckweg"] and "GMT+01-2026.12.01-20.31.05" in lauf["rueckweg"]
    assert lauf_.pausen == [5, 5]  # dreimal in Folge beendet → Abbruch


async def test_frist_beim_warten_gilt_nach_der_uhr() -> None:
    # das Limit zählt ab „Warten, bis alles läuft“ und nach der Uhr, auch wenn Portainer langsam antwortet
    portainer, dsm = Portainer(), Dsm()
    portainer.app_zustand = ("running", "Up 8 seconds (health: starting)")
    lauf_ = Lauf(portainer, dsm)
    inst, beginn, gesehen, pausen = lauf_.installation, UHR.jetzt, [], []
    uhr = {"jetzt": beginn}
    inst._jetzt = lambda: uhr["jetzt"]

    async def schlafen(sekunden: float) -> None:
        if inst.lauf["frist"]:
            gesehen.append(dict(inst.lauf["frist"]))
            pausen.append(sekunden)
            uhr["jetzt"] += timedelta(seconds=20)
        else:
            uhr["jetzt"] += timedelta(seconds=sekunden)

    inst._schlafen = schlafen
    lauf = await lauf_.ausfuehren()
    assert lauf["status"] == "fehler" and lauf["meldung"].startswith("Nach 1 Minute läuft noch nicht alles")
    assert len(pausen) == 3  # 3 × 20 s = 1 Minute, nicht 12 Versuche
    seit = datetime.fromisoformat(gesehen[0]["seit"])
    assert gesehen[0] == {"seit": seit.isoformat(), "bis": (seit + timedelta(minutes=1)).isoformat(), "minuten": 1}
    assert lauf["frist"] is None and lauf["ende"]


async def test_app_braucht_zu_lange() -> None:
    portainer, dsm = Portainer(), Dsm()
    portainer.app_zustand = ("running", "Up 8 seconds (health: starting)")
    lauf_ = Lauf(portainer, dsm)
    lauf = await lauf_.ausfuehren()
    assert lauf["status"] == "fehler"
    assert lauf["meldung"].startswith("Nach 1 Minute läuft noch nicht alles (Container dawarich_app: Up")
    assert len(lauf_.pausen) == 12
    # die Laufzeit im Status („Up 8 seconds“) erzeugt keine neue Meldung je Durchgang
    wartend = [m for m in lauf_.meldungen if m["laeuft"] == "warten"]
    assert len(wartend) <= 3


async def test_unerwarteter_fehler_stack_laeuft_wieder() -> None:
    portainer, dsm = Portainer(), Dsm()
    portainer.fehler["aktualisieren"] = KeyError("Kaputt")
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fehler" and lauf["meldung"].startswith("Unerwarteter Fehler (KeyError")
    assert portainer.protokoll[-1] == "starten" and portainer.laeuft


async def test_neustart_fehlgeschlagen() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("weg", 1)]
    portainer.fehler["starten"] = PortainerFehler("HTTP 500: kaputt")
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert "Achtung: Der Stack ließ sich nicht wieder starten" in lauf["meldung"]
    assert "nichts geändert" not in lauf["meldung"]


async def test_abbruch_beim_beenden_startet_stack() -> None:
    portainer, dsm = Portainer(), Dsm()
    angehalten = asyncio.Event()

    async def haengt(freigabe: str, beschreibung: str) -> str:
        angehalten.set()
        await asyncio.sleep(3600)
        return ""

    dsm.snapshot_anlegen = haengt  # type: ignore[method-assign]
    lauf_ = Lauf(portainer, dsm)
    aufgabe = asyncio.get_running_loop().create_task(lauf_.ausfuehren())
    await angehalten.wait()
    aufgabe.cancel()
    with pytest.raises(asyncio.CancelledError):
        await aufgabe
    lauf = lauf_.installation.lauf
    assert lauf["status"] == "fehler" and "Home Assistant beendet" in lauf["meldung"]
    assert portainer.protokoll[-1] == "starten" and dsm.protokoll[-1] == "abmelden"


async def test_feste_version_eintragen() -> None:
    datei = "services:\n  freshrss:\n    image: freshrss/freshrss\n"
    portainer = Portainer(datei)
    portainer.daten["Name"] = "freshrss"
    lauf_ = Lauf(
        portainer,
        None,
        snapshot=True,  # beim Festschreiben ohne Bedeutung
        container="freshrss",
        image="freshrss/freshrss:latest",
        installiert="1.24.3",
        install_aktion="festschreiben",
        install_ziel="1.24.3",
        install_image="freshrss/freshrss:1.24.3",
    )
    lauf = await lauf_.ausfuehren()
    assert lauf["status"] == "fertig" and lauf["aktion"] == "festschreiben"
    assert lauf["meldung"] == "Dawarich läuft jetzt mit der festen Version freshrss/freshrss:1.24.3."
    assert portainer.datei == "services:\n  freshrss:\n    image: freshrss/freshrss:1.24.3\n"
    assert status(lauf)["stoppen"] == status(lauf)["snapshot"] == "uebersprungen"
    assert "stoppen" not in portainer.protokoll
    assert lauf["schritte"][4]["text"] == "Feste Version eintragen und starten"


# ---------------------------------------------------------------- Portainer selbst (über Portainers Updater)

UPDATER_FERTIG = '{"level":"info","message":"Update process completed"}\r\n'


class PortainerServer:
    """Portainer, der sich vom Updater ersetzen lässt: nach dem Start des Updaters antwortet version() der Reihe
    nach mit ``nach_start`` (None = gerade nicht erreichbar); der Updater meldet ``helfer`` (Status, Exit-Code)."""

    def __init__(
        self,
        nach_start: list[str | None] | None = None,
        helfer: list[tuple[str, int]] | None = None,
        mounts: list[dict[str, Any]] | None = None,
    ) -> None:
        self.nach_start = list(nach_start if nach_start is not None else [None, None, "2.45.4"])
        self.helfer = list(helfer if helfer is not None else [("running", 0), ("exited", 0)])
        self.gestartet = False
        self.protokoll: list[str] = []
        self.konfig: dict[str, Any] | None = None
        self.logs = UPDATER_FERTIG
        server = {
            "Id": "p1",
            "Names": ["/portainer"],
            "Image": "portainer/portainer-ce",
            "State": "running",
            "Labels": {"io.portainer.server": "true"},
            "Mounts": mounts
            if mounts is not None
            else [
                {"Type": "bind", "Source": "/var/run/docker.sock"},
                {"Type": "bind", "Source": "/volume1/docker/portainer"},
            ],
        }
        self.liste: list[dict[str, Any]] = [server]

    @staticmethod
    def _naechste(folge: list[Any]) -> Any:
        return folge.pop(0) if len(folge) > 1 else folge[0]

    async def version(self) -> str | None:
        return self._naechste(self.nach_start) if self.gestartet else "2.45.3"

    async def container(self, umgebung: Any) -> list[dict[str, Any]]:
        self.protokoll.append("container")
        return list(self.liste)

    async def image_laden(self, umgebung: Any, image: str) -> None:
        self.protokoll.append(f"laden {image}")

    async def container_anlegen(self, umgebung: Any, name: str, konfig: dict[str, Any]) -> str:
        self.protokoll.append(f"anlegen {name.rsplit('-', 1)[0]}")
        self.konfig = konfig
        return "helfer1"

    async def container_starten(self, umgebung: Any, container_id: str) -> None:
        self.protokoll.append(f"starten {container_id}")
        self.gestartet = True

    async def container_details(self, umgebung: Any, container_id: str) -> dict[str, Any] | None:
        if container_id != "helfer1":
            return None
        status, code = self._naechste(self.helfer)
        return {"State": {"Status": status, "ExitCode": code}}

    async def container_logs(self, umgebung: Any, container_id: str, zeilen: int = 50) -> str:
        return self.logs

    async def container_entfernen(self, umgebung: Any, container_id: str) -> None:
        self.protokoll.append(f"entfernen {container_id}")


class Hub:
    def __init__(self, tags: list[str] | None = None) -> None:
        self.liste = tags

    async def tags(self, repository: str) -> list[str] | None:
        assert repository == "portainer/portainer-updater"
        return self.liste


def portainer_lauf(
    server: PortainerServer, dsm: Dsm | None = None, snapshot: bool = False, hub: Hub | None = None, **werte: Any
) -> tuple[PortainerInstallation, list[float]]:
    pausen: list[float] = []

    async def schlafen(sekunden: float) -> None:
        pausen.append(sekunden)

    app = {
        "id": "2_portainer",
        "name": "Portainer",
        "art": "container",
        "umgebung_id": 2,
        "container": "portainer",
        "image": "portainer/portainer-ce",
        "installiert": "2.45.3",
        "install_aktion": "portainer",
        "install_ziel": "2.45.4",
        "install_image": "portainer/portainer-ce:2.45.4",
    }
    app.update(werte)
    installation = PortainerInstallation(
        app=app,
        portainer=server,  # type: ignore[arg-type]
        hub=hub or Hub(["latest", "2.45.4", "2.45.3", "2.39.1"]),  # type: ignore[arg-type]
        dsm=dsm,  # type: ignore[arg-type]
        snapshot=snapshot,
        melden=lambda: None,
        jetzt=lambda: UHR.jetzt,
        schlafen=schlafen,
        start_zeit_s=60,
        takt_s=5,
    )
    return installation, pausen


class SnapshotDsm(Dsm):
    async def snapshot_anlegen(self, freigabe: str, beschreibung: str) -> str:
        self._schritt(f"snapshot {freigabe}")
        assert "2.45.3 → 2.45.4" in beschreibung
        return "GMT+01-2026.12.01-21.40.00"


async def test_portainer_update_komplett() -> None:
    server, dsm = PortainerServer(), SnapshotDsm()
    installation, pausen = portainer_lauf(server, dsm, snapshot=True)
    lauf = await installation.ausfuehren()
    assert lauf["status"] == "fertig" and lauf["prozent"] == 100
    assert lauf["meldung"] == "Portainer läuft jetzt mit Version 2.45.4 (portainer/portainer-ce:2.45.4)."
    assert [s["id"] for s in lauf["schritte"]] == ["pruefen", "laden", "snapshot", "starten", "warten", "aufraeumen"]
    assert set(status(lauf).values()) == {"fertig"}
    assert lauf["snapshots"] == ["docker: GMT+01-2026.12.01-21.40.00"]
    assert server.protokoll == [
        "container",
        "laden portainer/portainer-ce:2.45.4",
        "laden portainer/portainer-updater:2.45.4",
        "anlegen pebs-portainer-updater",
        "starten helfer1",
        "entfernen helfer1",
    ]
    assert dsm.protokoll == ["anmelden", "verfuegbar", "snapshot docker", "abmelden"]
    # genau so, wie Portainer seinen Updater selbst startet – plus Kennzeichen und TTY für das Protokoll
    assert server.konfig == {
        "Image": "portainer/portainer-updater:2.45.4",
        "Cmd": ["portainer", "--image", "portainer/portainer-ce:2.45.4", "--env-type", "standalone"],
        "Labels": {"io.portainer.updater": "true", "io.portainer.hideStack": "true", HELFER_LABEL: "true"},
        "Tty": True,
        "HostConfig": {
            "Binds": ["/var/run/docker.sock:/var/run/docker.sock"],
            "AutoRemove": False,
            "RestartPolicy": {"Name": "no"},
        },
    }
    assert len(pausen) == 4  # 3× auf Portainer warten, 1× auf das Ende des Updaters


async def test_portainer_update_zurueckgenommen() -> None:
    server = PortainerServer(nach_start=[None, "2.45.3"], helfer=[("exited", 1)])
    server.logs = (
        '{"level":"info","message":"Starting new container"}\r\n'
        '{"level":"error","error":"Container exited unexpectedly","message":"Unable to monitor container health"}\r\n'
        '{"level":"info","message":"Successfully restarted old container and cleaned up temporary container"}\r\n'
    )
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert lauf["status"] == "fehler" and status(lauf)["warten"] == "fehler"
    assert lauf["meldung"] == (
        "Die neue Version ist nicht angelaufen – der Updater hat wieder Portainer 2.45.3 gestartet. "
        "Grund: Unable to monitor container health (Container exited unexpectedly)."
    )
    assert server.protokoll[-1] == "entfernen helfer1" and lauf["rueckweg"] is None


async def test_portainer_updater_bricht_sofort_ab() -> None:
    server = PortainerServer(nach_start=["2.45.3"], helfer=[("exited", 1)])
    server.logs = '{"level":"error","message":"failed finding container"}\r\n'
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert lauf["meldung"] == "Der Portainer-Updater hat abgebrochen: failed finding container."


async def test_portainer_meldet_sich_nicht_mehr() -> None:
    server = PortainerServer(nach_start=[None])
    installation, pausen = portainer_lauf(server)
    lauf = await installation.ausfuehren()
    assert lauf["status"] == "fehler"
    assert lauf["meldung"] == "Portainer meldet sich nach 1 Minute nicht mit Version 2.45.4."
    assert "Container Manager" in lauf["rueckweg"] and "entfernen helfer1" not in server.protokoll
    assert len(pausen) == 12


async def test_portainer_updater_noch_nicht_fertig() -> None:
    server = PortainerServer(nach_start=["2.45.4"], helfer=[("running", 0)])
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert lauf["status"] == "fertig" and status(lauf)["aufraeumen"] == "uebersprungen"
    assert "später im Container Manager löschen" in lauf["schritte"][5]["text"]
    assert "entfernen helfer1" not in server.protokoll  # nie mitten im Ablauf wegnehmen


async def test_portainer_vorab_pruefungen() -> None:
    # ohne Kennzeichen io.portainer.server: gar nicht erst anfangen
    server = PortainerServer()
    server.liste[0]["Labels"] = {}
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert lauf["meldung"].startswith("Kein laufender Portainer-Container mit dem Kennzeichen")
    assert lauf["meldung"].endswith("Es wurde nichts geändert, Portainer läuft wie bisher.")
    assert server.protokoll == ["container"]

    # kein passender Updater auf Docker Hub (oder Docker Hub weg)
    for hub in (Hub(None), Hub(["latest", "2.46.0"])):
        lauf = await portainer_lauf(PortainerServer(), hub=hub)[0].ausfuehren()
        assert "portainer/portainer-updater" in lauf["meldung"]

    # schon aktuell
    lauf = await portainer_lauf(PortainerServer(), install_ziel="2.45.3")[0].ausfuehren()
    assert lauf["meldung"].startswith("Portainer läuft schon mit Version 2.45.3.")

    # Daten im Docker-Volume: Snapshot nicht möglich
    server = PortainerServer(mounts=[{"Type": "volume", "Source": "/volume1/@docker/volumes/portainer_data/_data"}])
    lauf = await portainer_lauf(server, SnapshotDsm(), snapshot=True)[0].ausfuehren()
    assert "nicht in einem freigegebenen Ordner, sondern in einem Volume" in lauf["meldung"]

    # ein Updater läuft noch → abbrechen; Reste früherer Läufe → wegräumen
    server = PortainerServer()
    rest = {"Id": "alt", "Names": ["/pebs-portainer-updater-0"], "State": "running", "Labels": {HELFER_LABEL: "true"}}
    server.liste.append(rest)
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert "Es läuft noch ein Portainer-Updater" in lauf["meldung"]
    rest["State"] = "exited"
    lauf = await portainer_lauf(server)[0].ausfuehren()
    assert lauf["status"] == "fertig" and "entfernen alt" in server.protokoll
