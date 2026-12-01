"""Update aus Home Assistant: Ablauf, Fortschritt und alle Fehlerwege (Portainer und DSM als Attrappen)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest
from ha_attrappe import UHR
from portainer_updates.api import DsmAnmeldungFehler, DsmFehler, PortainerFehler
from portainer_updates.installation import Installation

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
    def __init__(self, portainer: Portainer, dsm: Dsm | None, snapshot: bool = True, **werte: Any) -> None:
        self.meldungen: list[dict[str, Any]] = []
        self.pausen: list[float] = []

        async def schlafen(sekunden: float) -> None:
            self.pausen.append(sekunden)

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


async def test_dsm_anmeldung_vorab_abgelehnt() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["anmelden"] = [DsmAnmeldungFehler("die DSM verlangt den 2-Faktor-Code", 403)]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fehler" and status(lauf)["pruefen"] == "fehler"
    assert lauf["meldung"].startswith("Anmeldung an der DSM: die DSM verlangt den 2-Faktor-Code – bitte in den")
    assert "stoppen" not in portainer.protokoll and dsm.protokoll == ["anmelden"]  # kein zweiter Versuch


async def test_snapshot_paket_fehlt() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["verfuegbar"] = [DsmFehler("Die DSM kennt SYNO.Core.Share.Snapshot nicht")]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fehler"
    assert lauf["meldung"].startswith("DSM: Die DSM kennt SYNO.Core.Share.Snapshot nicht.")
    assert "stoppen" not in portainer.protokoll and dsm.protokoll[-1] == "abmelden"


async def test_snapshot_sitzung_abgelaufen_einmal_neu_anmelden() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("Sitzung abgelaufen", 106)]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fertig"
    assert dsm.protokoll == ["anmelden", "verfuegbar", "snapshot docker", "anmelden", "snapshot docker", "abmelden"]


async def test_snapshot_fehlgeschlagen_stack_wieder_gestartet() -> None:
    portainer, dsm = Portainer(), Dsm()
    dsm.fehler["snapshot docker"] = [DsmFehler("Snapshot abgelehnt (Fehler 3300)", 3300)]
    lauf = await Lauf(portainer, dsm).ausfuehren()
    assert lauf["status"] == "fehler" and status(lauf)["snapshot"] == "fehler"
    assert portainer.protokoll[-1] == "starten" and portainer.laeuft
    assert lauf["meldung"].endswith("Es wurde nichts geändert, die App läuft wie bisher.")
    assert portainer.datei == STACK_DATEI


async def test_ohne_snapshot() -> None:
    portainer = Portainer()
    lauf = await Lauf(portainer, None, snapshot=False).ausfuehren()
    assert lauf["status"] == "fertig"
    schritt = next(s for s in lauf["schritte"] if s["id"] == "snapshot")
    assert schritt == {"id": "snapshot", "text": "Snapshot – übersprungen (abgewählt)", "status": "uebersprungen"}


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
