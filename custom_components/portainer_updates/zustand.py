"""Läuft alles? – Portainer, Stacks und Container prüfen und bei Bedarf starten.

- Jede Minute (ZUSTAND_TAKT_S): Antwortet Portainer? Welche Apps (Stacks und Container) laufen nicht? Eine App läuft
  nicht, wenn einer ihrer Container nicht läuft (Datenbank & Co. eingeschlossen) oder ihr Stack in Portainer gestoppt
  ist. Ein Begleiter, der sich sauber beendet hat, während die App läuft, war eine einmalige Aufgabe und zählt nicht
  (siehe logik.einheit_bewerten).
- Starten (Knopf „Gestoppte starten“, Dienst ``portainer_updates.starten``, Karte oder selbst): beendete Container
  starten – Datenbank & Co. zuerst, die App zuletzt –, in Portainer gestoppte Stacks über Portainer. Antwortet
  Portainer selbst nicht, startet die Integration den Portainer-Container über die DSM (Zugang aus „Snapshot vor
  Updates“). Danach bis zu 90 Sekunden prüfen, ob alles läuft; das Ergebnis steht oben in der Karte (24 Stunden).
- Selbst starten: Läuft etwas ``selbst_starten_minuten`` (Standard 15) lang nicht, startet die Integration es selbst –
  höchstens 3-mal je Ausfall; ein neuer Ausfall beginnt erst, wenn die App zwischendurch so lange lief. Nicht während
  eines Updates, nicht bei in Portainer gestoppten Stacks (die hat jemand bewusst angehalten), nicht bei Apps mit
  „Darf gestoppt sein“ und nicht, solange der Schalter „Automatisch starten“ aus ist.
- Lehnt die DSM die Anmeldung ab, versucht die Integration es nicht mehr selbst (sonst sperrt die DSM die Adresse von
  Home Assistant) – erst wieder nach einer neuen Anmeldung in den Optionen oder auf Knopfdruck.
- Nicht erreichbar ist Portainer erst nach 2 Fehlschlägen in Folge – eine einzelne Zeitüberschreitung (NAS gerade stark
  ausgelastet) löst noch nichts aus.
- Neustart-Regel: je Container einmal nachgeschlagen (docker inspect, neu nur bei neuer Container-ID). Ohne „always“
  oder „unless-stopped“ startet Docker den Container nach einem Neustart der NAS nicht von selbst – das steht als
  Warnung in der Karte.
- Neustart-Regel umstellen (Dienst ``portainer_updates.neustart_regel``, Knopf in der Warnung): bei Stacks in der
  Stack-Datei bei jedem Dienst ``restart: unless-stopped`` eintragen und den Stack neu bereitstellen (wie „Update the
  stack“ – die App startet dabei kurz neu, Images werden nicht neu geladen); bei einzelnen Containern die Regel direkt
  am Container ändern (der läuft weiter). Danach nachsehen, ob alles läuft und Docker die neue Regel meldet. Nicht
  während eines Updates oder Starts; das Ergebnis steht wie beim Starten oben in der Karte.

Ohne Home Assistant testbar: Portainer, DSM, Speicher, Uhr und Warten kommen von außen.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import logik
from .api import DsmAnmeldungFehler, DsmFehler, PortainerAnmeldungFehler, PortainerFehler
from .const import (
    NEUSTART_REGEL_JE_ABFRAGE,
    REGEL_NEU_ANLEGEN_S,
    WEG_NACH_FEHLSCHLAEGEN,
    CONF_DSM_BENUTZER,
    CONF_DSM_GERAET,
    CONF_DSM_PASSWORT,
    CONF_DSM_URL,
    DOMAIN,
    EREIGNIS_GESTARTET,
    GERAET_ZUSTAND,
    NAME,
    OPT_SELBST_STARTEN_MIN,
    SELBST_STARTEN_VERSUCHE,
    STANDARD_SELBST_STARTEN_MIN,
    START_ANZEIGEN_H,
    START_MINDESTENS_S,
    START_PRUEFEN_S,
    START_TAKT_S,
    VERSION,
    ZUSTAND_TAKT_S,
)

_LOGGER = logging.getLogger(__name__)

HAND = "hand"  # Knopf, Dienst oder Karte
SELBST = "selbst"  # automatisch nach der Ausfallzeit
STARTEN = "starten"  # Art des Laufs: Apps starten …
REGEL = "regel"  # … oder die Neustart-Regel umstellen


def _iso(wert: datetime | None) -> str | None:
    return wert.isoformat() if wert else None


class ZustandKern(DataUpdateCoordinator[dict[str, Any]]):
    """Daten: {"status": "ok" | "weg" | "anmeldung", "erreichbar", "fehler", "einheiten": {app_id: einheit},
    "nicht_gestartet": Anzahl (None, solange Portainer nichts verrät), "geprueft", "stand"}."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, kern: Any, speicher: Any = None) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{NAME} (läuft alles?)",
            update_interval=timedelta(seconds=ZUSTAND_TAKT_S),
        )
        self.kern = kern
        self.portainer = kern.portainer
        self._speicher = speicher  # Store von Home Assistant: {"automatik", "letzter_start", "portainer_name"}
        self.automatik = True
        self.letzter_start: dict[str, Any] | None = None
        self.start_laeuft: dict[str, Any] | None = None  # während eines Starts: das Ergebnis im Aufbau
        self._aufgabe: asyncio.Task[Any] | None = None
        self._status = "ok"
        self._fehler: str | None = None
        self._einheiten: dict[str, dict[str, Any]] = {}
        self._stand: datetime | None = None  # wann die Einheiten zuletzt frisch von Portainer kamen
        self._ausfall: dict[str, dict[str, Any]] = {}  # je App: seit, versuche, letzter_versuch, laeuft_seit
        self._portainer_weg: dict[str, Any] | None = None  # seit, versuche, letzter_versuch
        self._portainer_name: str | None = None
        self._dsm_gesperrt: dict[str, Any] | None = None  # {"text", "zugang"} nach abgelehnter Anmeldung
        self._fehlschlaege = 0  # Abfragen in Folge, auf die Portainer nicht geantwortet hat
        self._erster_fehlschlag: datetime | None = None
        self._regeln: dict[str, str] = {}  # Container-ID → Neustart-Regel (always, unless-stopped, on-failure, no)
        self.schlafen = asyncio.sleep  # in Tests austauschbar
        self.start_pruefen_s: float = START_PRUEFEN_S
        self.start_takt_s: float = START_TAKT_S
        self.start_mindestens_s: float = START_MINDESTENS_S
        self.neu_anlegen_s: float = REGEL_NEU_ANLEGEN_S

    # ---------- Einstellungen und Speicher ----------

    @property
    def minuten(self) -> int:
        """Nach so vielen Minuten Ausfall selbst starten (0 = nie)."""
        try:
            return max(0, int(self.config_entry.options.get(OPT_SELBST_STARTEN_MIN, STANDARD_SELBST_STARTEN_MIN)))
        except (TypeError, ValueError):
            return STANDARD_SELBST_STARTEN_MIN

    @property
    def start_aktiv(self) -> bool:
        """Läuft gerade ein Start oder eine Umstellung der Neustart-Regel?"""
        return self._aufgabe is not None and not self._aufgabe.done()

    @property
    def regel_laeuft(self) -> bool:
        return self.start_aktiv and (self.start_laeuft or {}).get("aktion") == REGEL

    def beschaeftigt(self) -> str:
        """Text, wenn gerade schon etwas läuft."""
        if self.regel_laeuft:
            return "Gerade wird die Neustart-Regel umgestellt – bitte warten, bis das fertig ist."
        return "Es wird gerade schon gestartet – bitte einen Moment warten."

    async def async_laden(self) -> None:
        if self._speicher is None:
            return
        gespeichert = await self._speicher.async_load() or {}
        self.automatik = bool(gespeichert.get("automatik", True))
        self.letzter_start = gespeichert.get("letzter_start") or None
        self._portainer_name = gespeichert.get("portainer_name") or None

    async def _speichern(self) -> None:
        if self._speicher is None:
            return
        await self._speicher.async_save(
            {"automatik": self.automatik, "letzter_start": self.letzter_start, "portainer_name": self._portainer_name}
        )

    async def async_automatik(self, an: bool) -> None:
        """Schalter „Automatisch starten“."""
        self.automatik = bool(an)
        await self._speichern()
        self._veroeffentlichen()

    def letzter_start_sichtbar(self) -> dict[str, Any] | None:
        """Das Ergebnis des letzten Starts – 24 Stunden lang, danach nicht mehr in der Karte."""
        lauf = self.letzter_start
        ende = dt_util.parse_datetime(str(lauf.get("ende") or "")) if lauf else None
        if lauf is None or ende is None or dt_util.utcnow() - ende > timedelta(hours=START_ANZEIGEN_H):
            return None
        return lauf

    # ---------- Abfrage ----------

    def _namen(self) -> dict[str, str]:
        apps = (getattr(self.kern, "data", None) or {}).get("apps") or {}
        return {app_id: str(app.get("name")) for app_id, app in apps.items() if app.get("name")}

    async def _abfragen(self) -> tuple[str, dict[str, dict[str, Any]] | None, str | None]:
        """("ok" | "weg" | "anmeldung", Einheiten, Fehlertext) – frisch von Portainer."""
        try:
            umgebungen = await self.portainer.umgebungen()
            try:
                stacks: Any = await self.portainer.stacks()
            except PortainerAnmeldungFehler:
                raise
            except PortainerFehler:
                stacks = None  # ohne Stack-Liste fehlen nur die in Portainer gestoppten Stacks
            container: list[dict[str, Any]] = []
            fehlend: set[Any] = set()
            for umgebung in umgebungen:
                try:
                    liste = await self.portainer.container(umgebung.get("Id"))
                except PortainerAnmeldungFehler:
                    raise
                except PortainerFehler as err:
                    _LOGGER.debug("Umgebung %s nicht abrufbar: %s", umgebung.get("Name"), err)
                    fehlend.add(umgebung.get("Id"))
                    continue
                info = {"id": umgebung.get("Id"), "name": umgebung.get("Name")}
                container.extend({"umgebung": info, "daten": c} for c in liste)
        except PortainerAnmeldungFehler as err:
            return "anmeldung", None, str(err)
        except PortainerFehler as err:
            return "weg", None, str(err)
        if fehlend and not container:
            return "weg", None, "Portainer hat keine Container geliefert"
        try:
            await self._regeln_holen(container)
        except PortainerAnmeldungFehler as err:
            return "anmeldung", None, str(err)
        einheiten = logik.einheiten_bilden(container, stacks, self.kern.app_optionen, self._namen(), self._regeln)
        # Umgebungen, die gerade nicht geantwortet haben: letzter Stand
        for app_id, e in self._einheiten.items():
            if e.get("umgebung_id") in fehlend and app_id not in einheiten:
                einheiten[app_id] = e
        name = logik.portainer_container_name(container)
        if name and name != self._portainer_name:
            self._portainer_name = name
            await self._speichern()
        return "ok", einheiten, None

    async def _regeln_holen(self, container: list[dict[str, Any]]) -> None:
        """Neustart-Regel je Container – die ändert sich nur mit dem Container, also nur neue IDs nachschlagen."""
        da: set[str] = set()
        neu = 0
        for eintrag in container:
            daten = eintrag.get("daten") or {}
            cid = daten.get("Id")
            if not cid:
                continue
            da.add(cid)
            if cid in self._regeln or neu >= NEUSTART_REGEL_JE_ABFRAGE:
                continue
            neu += 1
            try:
                details = await self.portainer.container_details((eintrag.get("umgebung") or {}).get("id"), cid)
            except PortainerAnmeldungFehler:
                raise
            except PortainerFehler as err:
                _LOGGER.debug("Neustart-Regel von %s nicht lesbar: %s", logik.container_name(daten), err)
                continue
            if details is None:
                continue
            regel = ((details.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name")
            self._regeln[cid] = str(regel or "no")
        for cid in [c for c in self._regeln if c not in da]:
            del self._regeln[cid]

    async def _async_update_data(self) -> dict[str, Any]:
        jetzt = dt_util.utcnow()
        status, einheiten, fehler = await self._abfragen()
        self._uebernehmen(status, einheiten, fehler, jetzt)
        if self._dsm_gesperrt and self._dsm_gesperrt["zugang"] != self._dsm_zugang():
            self._dsm_gesperrt = None  # neu angemeldet (Optionen) → wieder selbst versuchen
        self._selbst_starten(jetzt)
        return self._daten(jetzt)

    def _uebernehmen(
        self, status: str, einheiten: dict[str, dict[str, Any]] | None, fehler: str | None, jetzt: datetime
    ) -> None:
        vorher = self._status
        if status == "weg":
            self._fehlschlaege += 1
            if self._fehlschlaege == 1:
                self._erster_fehlschlag = jetzt
            if self._fehlschlaege < WEG_NACH_FEHLSCHLAEGEN and self._stand is not None and vorher != "weg":
                # eine einzelne Zeitüberschreitung – bei viel Last auf der NAS kommt das vor – zählt noch nicht
                _LOGGER.debug("Portainer hat einmal nicht geantwortet: %s", fehler)
                return
            self._status, self._fehler = status, fehler
            if self._portainer_weg is None:
                self._portainer_weg = {"seit": self._erster_fehlschlag or jetzt, "versuche": 0, "letzter_versuch": None}
                _LOGGER.warning("Portainer antwortet nicht: %s", fehler)
            return
        self._fehlschlaege = 0
        self._erster_fehlschlag = None
        self._status, self._fehler = status, fehler
        if self._portainer_weg is not None:
            _LOGGER.info("Portainer antwortet wieder")
            self._portainer_weg = None
        if einheiten is None:  # Schlüssel abgelehnt: Portainer läuft, verrät aber nichts
            return
        self._einheiten = einheiten
        self._stand = jetzt
        self._ausfaelle_nachfuehren(jetzt)
        if vorher != "ok" or not getattr(self.kern, "last_update_success", True):
            # Portainer ist wieder da (oder war beim Start von Home Assistant weg): Apps gleich nachziehen
            self.hass.async_create_task(self.kern.async_request_refresh())

    def _ausfaelle_nachfuehren(self, jetzt: datetime) -> None:
        """Seit wann läuft eine App nicht? Versuche zählen je Ausfall – vorbei ist er erst, wenn die App so lange
        wieder lief wie die Ausfallzeit (mindestens 10 Minuten), sonst startete eine flatternde App endlos neu."""
        stabil = timedelta(minutes=max(10, self.minuten))
        for app_id, e in self._einheiten.items():
            a = self._ausfall.get(app_id)
            if e["zustand"] != "laeuft" and e["ueberwacht"]:
                if a is None:
                    self._ausfall[app_id] = {"seit": jetzt, "versuche": 0, "letzter_versuch": None, "laeuft_seit": None}
                elif a["seit"] is None:
                    a.update(seit=jetzt, laeuft_seit=None)
            elif a is not None:
                if e["zustand"] != "laeuft":  # „Darf gestoppt sein“ eingeschaltet
                    del self._ausfall[app_id]
                    continue
                a["seit"] = None
                a["laeuft_seit"] = a["laeuft_seit"] or jetzt
                if jetzt - a["laeuft_seit"] >= stabil:
                    del self._ausfall[app_id]
        for app_id in [i for i in self._ausfall if i not in self._einheiten]:
            del self._ausfall[app_id]

    # ---------- Ergebnis für Entitäten und Karte ----------

    def _naechster_versuch(self, e: dict[str, Any], a: dict[str, Any] | None) -> datetime | None:
        if not self._selbst_moeglich() or not self._selbst_startbar(e) or a is None or a["seit"] is None:
            return None
        if a["versuche"] >= SELBST_STARTEN_VERSUCHE:
            return None
        grenze = timedelta(minutes=self.minuten)
        zeit = a["seit"] + grenze
        if a["letzter_versuch"]:
            zeit = max(zeit, a["letzter_versuch"] + grenze)
        return zeit

    def _daten(self, jetzt: datetime | None = None) -> dict[str, Any]:
        jetzt = jetzt or dt_util.utcnow()
        einheiten: dict[str, dict[str, Any]] = {}
        for app_id, e in self._einheiten.items():
            a = self._ausfall.get(app_id)
            laeuft_nicht = e["zustand"] != "laeuft"
            einheiten[app_id] = {
                **e,
                "seit": _iso(a["seit"]) if a and laeuft_nicht else None,
                "versuche": a["versuche"] if a else 0,
                "naechster_versuch": _iso(self._naechster_versuch(e, a)) if laeuft_nicht else None,
                "aufgegeben": bool(
                    laeuft_nicht and a and self._selbst_startbar(e) and a["versuche"] >= SELBST_STARTEN_VERSUCHE
                ),
                "selbst": laeuft_nicht and self._selbst_startbar(e),
            }
        nicht = [e for e in einheiten.values() if e["ueberwacht"] and e["zustand"] != "laeuft"]
        return {
            "status": self._status,
            "erreichbar": self._status != "weg",
            "fehler": self._fehler,
            "einheiten": einheiten,
            "nicht_gestartet": len(nicht) if self._status == "ok" else None,
            "geprueft": jetzt.isoformat(),
            "stand": _iso(self._stand),
        }

    def portainer_info(self) -> dict[str, Any]:
        """Für Sensor und Karte: seit wann Portainer nicht antwortet und was die Integration dagegen tut."""
        w = self._portainer_weg
        naechster = None
        if w is not None and self._portainer_selbst_moeglich() and w["versuche"] < SELBST_STARTEN_VERSUCHE:
            grenze = timedelta(minutes=self.minuten)
            naechster = w["seit"] + grenze
            if w["letzter_versuch"]:
                naechster = max(naechster, w["letzter_versuch"] + grenze)
        return {
            "seit": _iso(w["seit"]) if w else None,
            "versuche": w["versuche"] if w else 0,
            "naechster_versuch": _iso(naechster),
            "aufgegeben": bool(w and w["versuche"] >= SELBST_STARTEN_VERSUCHE),
            "dsm_bereit": bool(self.kern.dsm_bereit),
            "dsm_gesperrt": self._dsm_gesperrt["text"] if self._dsm_gesperrt else None,
            "container": self._portainer_name,
        }

    def _veroeffentlichen(self) -> None:
        """Neuen Stand an Entitäten und Karte – ohne Portainer erneut zu fragen."""
        self.async_set_updated_data(self._daten())

    # ---------- Selbst starten ----------

    def _selbst_moeglich(self) -> bool:
        return self.automatik and self.minuten > 0

    @staticmethod
    def _selbst_startbar(e: dict[str, Any]) -> bool:
        return bool(e.get("ueberwacht") and e.get("startbar") and e.get("zustand") in logik.SELBST_STARTBAR)

    def _dsm_zugang(self) -> tuple[Any, ...]:
        daten = self.config_entry.data
        return tuple(daten.get(k) for k in (CONF_DSM_URL, CONF_DSM_BENUTZER, CONF_DSM_PASSWORT))

    def _portainer_selbst_moeglich(self) -> bool:
        return self._selbst_moeglich() and bool(self.kern.dsm_bereit) and self._dsm_gesperrt is None

    def _selbst_starten(self, jetzt: datetime) -> None:
        """Fällig ist, was die Ausfallzeit lang nicht läuft – nicht während eines Updates oder eines anderen Starts."""
        if not self._selbst_moeglich() or self.start_aktiv or self.kern.installation_laeuft:
            return
        grenze = timedelta(minutes=self.minuten)
        if self._status == "weg":
            w = self._portainer_weg
            if (
                w is not None
                and self._portainer_selbst_moeglich()
                and w["versuche"] < SELBST_STARTEN_VERSUCHE
                and jetzt - w["seit"] >= grenze
                and (w["letzter_versuch"] is None or jetzt - w["letzter_versuch"] >= grenze)
            ):
                _LOGGER.info("Portainer antwortet seit %s Minuten nicht – starte ihn über die DSM", self.minuten)
                self._beginnen([], SELBST, portainer=True, melden=False)
            return
        if self._status != "ok":
            return
        faellig = []
        for app_id, a in self._ausfall.items():
            e = self._einheiten.get(app_id)
            if e is None or a["seit"] is None or not self._selbst_startbar(e):
                continue
            if a["versuche"] >= SELBST_STARTEN_VERSUCHE or jetzt - a["seit"] < grenze:
                continue
            if a["letzter_versuch"] is not None and jetzt - a["letzter_versuch"] < grenze:
                continue
            faellig.append(e)
        if faellig:
            _LOGGER.info(
                "%s %s seit %s Minuten nicht – starte selbst",
                logik.namen_liste([e["name"] for e in faellig]),
                "läuft" if len(faellig) == 1 else "laufen",
                self.minuten,
            )
            self._beginnen(faellig, SELBST, melden=False)

    # ---------- Starten ----------

    async def async_starten(self, app_id: str | None = None, ausloeser: str = HAND, warten: bool = False) -> bool:
        """Starten von Hand: eine App oder alles, was nicht läuft (ohne Apps mit „Darf gestoppt sein“).

        Antwortet Portainer nicht, startet die Integration ihn über die DSM. False, wenn nichts zu starten war.
        """
        if self.start_aktiv:
            raise HomeAssistantError(self.beschaeftigt())
        if self.kern._portainer_aktualisiert_sich:
            raise HomeAssistantError("Portainer wird gerade aktualisiert – danach läuft er von selbst wieder.")
        if self._status == "weg":
            if app_id is not None:
                raise HomeAssistantError("Portainer antwortet gerade nicht – erst Portainer starten.")
            if not self.kern.dsm_bereit:
                raise HomeAssistantError(
                    "Portainer antwortet nicht. Starten lässt er sich von hier nur mit dem Zugang zur DSM (Optionen "
                    "der Integration → Snapshot vor Updates) – sonst bitte in der DSM im Container Manager starten."
                )
            self._dsm_gesperrt = None  # Knopfdruck = ein bewusster Versuch
            self._beginnen([], ausloeser, portainer=True)
        else:
            laufend = self.kern._laufende_apps()
            if app_id is not None:
                e = self._einheiten.get(app_id)
                if e is None:
                    raise HomeAssistantError("Diese App gibt es in Portainer nicht (mehr).")
                if app_id in laufend:
                    raise HomeAssistantError("Für diese App läuft gerade ein Update – das startet sie danach selbst.")
                if e["zustand"] == "laeuft":
                    return False
                if not e["startbar"]:
                    raise HomeAssistantError(
                        f"{e['name']}: {e['grund']} – Starten hilft da nicht, bitte das Protokoll in Portainer ansehen."
                    )
                kandidaten = [e]
            else:
                kandidaten = [
                    e
                    for e in self._einheiten.values()
                    if e["zustand"] != "laeuft" and e["startbar"] and e["ueberwacht"] and e["id"] not in laufend
                ]
            if not kandidaten:
                return False
            self._beginnen(sorted(kandidaten, key=lambda e: str(e["name"]).lower()), ausloeser)
        if warten and self._aufgabe is not None:
            await self._aufgabe
        return True

    def _beginnen(
        self,
        einheiten: list[dict[str, Any]],
        ausloeser: str,
        portainer: bool = False,
        melden: bool = True,
        aktion: str = STARTEN,
    ) -> None:
        jetzt = dt_util.utcnow()
        if aktion == REGEL:
            apps = [{"id": e["id"], "name": e["name"], "ok": None, "text": "wartet …"} for e in einheiten]
        elif portainer:
            apps = [{"id": "portainer", "name": "Portainer", "ok": None, "text": "wird über die DSM gestartet …"}]
            if self._portainer_weg is not None:
                self._portainer_weg["letzter_versuch"] = jetzt
                if ausloeser == SELBST:
                    self._portainer_weg["versuche"] += 1
        else:
            apps = [{"id": e["id"], "name": e["name"], "ok": None, "text": "wird gestartet …"} for e in einheiten]
            for e in einheiten:
                a = self._ausfall.setdefault(
                    e["id"], {"seit": jetzt, "versuche": 0, "letzter_versuch": None, "laeuft_seit": None}
                )
                a["letzter_versuch"] = jetzt
                if ausloeser == SELBST:
                    a["versuche"] += 1
        lauf = {
            "start": jetzt.isoformat(),
            "ende": None,
            "aktion": aktion,
            "ausloeser": ausloeser,
            "status": "laeuft",
            "meldung": "",
            "apps": apps,
        }
        self.start_laeuft = lauf
        self._aufgabe = self.hass.async_create_background_task(
            self._ausfuehren(lauf, einheiten, portainer),
            "portainer_updates neustart_regel" if aktion == REGEL else "portainer_updates starten",
        )
        if melden:
            self._veroeffentlichen()

    async def _ausfuehren(self, lauf: dict[str, Any], einheiten: list[dict[str, Any]], portainer: bool) -> None:
        regel = lauf.get("aktion") == REGEL
        try:
            if regel:
                await self._regel_umstellen(lauf, einheiten)
            elif portainer:
                await self._portainer_starten(lauf)
            else:
                await self._einheiten_starten(lauf, einheiten)
        except Exception as err:  # noqa: BLE001 – das Ergebnis muss immer ankommen
            _LOGGER.exception("Neustart-Regel umstellen fehlgeschlagen" if regel else "Starten fehlgeschlagen")
            for app in lauf["apps"]:
                if app["ok"] is None:
                    app.update(ok=False, text=f"unerwarteter Fehler ({type(err).__name__}: {err})")
        finally:
            for app in lauf["apps"]:
                if app["ok"] is None:
                    app.update(ok=False, text="abgebrochen")
            lauf["status"], lauf["meldung"] = (logik.regel_meldung if regel else logik.start_meldung)(lauf["apps"])
            lauf["ende"] = dt_util.utcnow().isoformat()
            self.start_laeuft = None
            self.letzter_start = lauf
            await self._speichern()
            (_LOGGER.info if lauf["status"] == "erfolgreich" else _LOGGER.warning)(
                "%s (%s): %s",
                "Neustart-Regel umstellen" if regel else "Starten",
                "selbst" if lauf["ausloeser"] == SELBST else "von Hand",
                lauf["meldung"],
            )
            if not regel:
                self.hass.bus.async_fire(
                    EREIGNIS_GESTARTET,
                    {
                        "ausloeser": lauf["ausloeser"],
                        "status": lauf["status"],
                        "meldung": lauf["meldung"],
                        "apps": [{"id": a["id"], "name": a["name"], "ok": a["ok"]} for a in lauf["apps"]],
                    },
                )
            self._veroeffentlichen()
        if any(a.get("ok") for a in lauf["apps"]):
            await self.kern.async_request_refresh()  # Zustand der Apps in den Update-Entitäten nachziehen

    async def _einheiten_starten(self, lauf: dict[str, Any], einheiten: list[dict[str, Any]]) -> None:
        fehler: dict[str, list[str]] = {}
        for e in einheiten:
            try:
                if e["zustand"] == "gestoppt":
                    if e.get("stack_id") is None:
                        fehler[e["id"]] = ["Portainer kennt den Stack nicht (mehr)"]
                        continue
                    await self.portainer.stack_starten(e["stack_id"], e["umgebung_id"])
                    continue
                for c in e["zu_starten"]:
                    try:
                        await self.portainer.container_starten(e["umgebung_id"], c["id"])
                    except PortainerAnmeldungFehler:
                        raise
                    except PortainerFehler as err:
                        fehler.setdefault(e["id"], []).append(f"{c['name']}: {err}")
            except PortainerAnmeldungFehler:
                for app in lauf["apps"]:
                    app.update(ok=False, text="Portainer lehnt den Zugriffsschlüssel ab")
                return
            except PortainerFehler as err:
                fehler.setdefault(e["id"], []).append(str(err))
        await self._pruefen_nach_start(lauf, einheiten, fehler)

    async def _pruefen_nach_start(
        self, lauf: dict[str, Any], einheiten: list[dict[str, Any]], fehler: dict[str, list[str]]
    ) -> None:
        """Bis zu 90 Sekunden nachsehen, ob alles läuft – frühestens nach 15 Sekunden gilt es (stürzt nichts ab)."""
        ids = {e["id"] for e in einheiten}
        runden = max(1, math.ceil(self.start_pruefen_s / self.start_takt_s))
        mindestens = max(1, math.ceil(self.start_mindestens_s / self.start_takt_s))
        neu: dict[str, dict[str, Any]] = {}
        for runde in range(1, runden + 1):
            await self.schlafen(self.start_takt_s)
            status, frisch, text = await self._abfragen()
            self._uebernehmen(status, frisch, text, dt_util.utcnow())
            if status != "ok" or frisch is None:
                continue
            neu = frisch
            laufen = {i for i in ids if (neu.get(i) or {}).get("zustand") == "laeuft"}
            for app in lauf["apps"]:
                e = neu.get(app["id"])
                app["text"] = "läuft" if app["id"] in laufen else (e or {}).get("grund") or "wird gestartet …"
            self._veroeffentlichen()
            if runde < mindestens:
                continue
            if laufen == ids or not any(self._startet_noch(neu.get(i)) for i in ids - laufen):
                break
        for app in lauf["apps"]:
            e = neu.get(app["id"])
            if e is not None and e["zustand"] == "laeuft":
                app.update(ok=True, text="läuft wieder")
                continue
            teile = list(fehler.get(app["id"]) or [])
            if e is None and not neu:
                teile.append("Portainer hat danach nicht mehr geantwortet")
            elif e is None:
                teile.append("in Portainer nicht mehr zu finden")
            elif e.get("grund") and not teile:
                teile.append(f"{e['grund']}")
            app.update(ok=False, text=" · ".join(teile) or "läuft noch nicht")

    @staticmethod
    def _startet_noch(e: dict[str, Any] | None) -> bool:
        """Kann es noch werden? Ein Container läuft schon, wird angelegt oder von Docker neu gestartet."""
        if e is None:
            return False
        return any(c.get("zustand") in ("running", "created", "restarting") for c in e.get("container") or [])

    async def _portainer_starten(self, lauf: dict[str, Any]) -> None:
        """Portainer antwortet nicht: den Container über die DSM (Container Manager) starten und auf Antwort warten."""
        app = lauf["apps"][0]
        dsm = self.kern._dsm()
        if dsm is None:
            app.update(ok=False, text="kein Zugang zur DSM eingerichtet – bitte in der DSM im Container Manager starten")
            return
        try:
            await dsm.anmelden()
            try:
                treffer = logik.dsm_portainer(await dsm.docker_container(), self._portainer_name)
                if treffer is None:
                    raise DsmFehler("den Portainer-Container kennt der Container Manager nicht")
                name = str(treffer.get("name") or self._portainer_name or "portainer").lstrip("/")
                if logik.dsm_laeuft(treffer):
                    app.update(
                        ok=False,
                        text=f"der Container {name} läuft laut DSM, Portainer antwortet aber nicht – bitte in der DSM "
                        "im Container Manager neu starten",
                    )
                    return
                await dsm.docker_starten(name)
                app["text"] = f"Container {name} gestartet – warte auf Portainer …"
                self._veroeffentlichen()
            finally:
                await dsm.abmelden()
                geraet = getattr(dsm, "geraet", None)
                if geraet and geraet != self.config_entry.data.get(CONF_DSM_GERAET):
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, data={**self.config_entry.data, CONF_DSM_GERAET: geraet}
                    )
        except DsmAnmeldungFehler as err:
            self._dsm_gesperrt = {"text": str(err), "zugang": self._dsm_zugang()}
            app.update(
                ok=False,
                text=f"die DSM lehnt die Anmeldung ab ({err}) – selbst versuche ich es nicht mehr, bis du dich in den "
                "Optionen der Integration neu anmeldest",
            )
            return
        except DsmFehler as err:
            app.update(ok=False, text=f"DSM: {err}")
            return
        runden = max(1, math.ceil(self.start_pruefen_s / self.start_takt_s))
        for _ in range(runden):
            await self.schlafen(self.start_takt_s)
            status, frisch, text = await self._abfragen()
            self._uebernehmen(status, frisch, text, dt_util.utcnow())
            if status != "weg":
                app.update(ok=True, text="läuft wieder")
                self._veroeffentlichen()
                return
        app.update(ok=False, text="der Container ist gestartet, aber Portainer antwortet noch nicht")

    # ---------- Neustart-Regel umstellen ----------

    async def async_neustart_regel(self, app_id: str | None = None, warten: bool = False) -> bool:
        """Neustart-Regel auf „unless-stopped“ umstellen – eine App oder alle aus der Warnung in der Karte.

        False, wenn nichts umzustellen war. Fehler, die vorab feststehen, kommen als HomeAssistantError.
        """
        if self.start_aktiv:
            raise HomeAssistantError(self.beschaeftigt())
        if self.kern.installation_laeuft:
            raise HomeAssistantError("Gerade läuft ein Update – bitte warten, bis es fertig ist.")
        if self._status != "ok":
            raise HomeAssistantError("Portainer antwortet gerade nicht – erst wenn er wieder da ist.")
        if app_id is not None:
            e = self._einheiten.get(app_id)
            if e is None:
                raise HomeAssistantError("Diese App gibt es in Portainer nicht (mehr).")
            if not e.get("ohne_neustart"):
                return False
            grund = logik.regel_umstellbar(e)
            if grund:
                raise HomeAssistantError(f"{e['name']}: {grund}.")
            kandidaten = [e]
        else:
            alle = [e for e in self._einheiten.values() if e.get("ohne_neustart") and e.get("ueberwacht")]
            kandidaten = [e for e in alle if logik.regel_umstellbar(e) is None]
            if alle and not kandidaten:
                e = alle[0]
                raise HomeAssistantError(f"{e['name']}: {logik.regel_umstellbar(e)}.")
        if not kandidaten:
            return False
        self._beginnen(sorted(kandidaten, key=lambda e: str(e["name"]).lower()), HAND, aktion=REGEL)
        if warten and self._aufgabe is not None:
            await self._aufgabe
        return True

    async def _regel_umstellen(self, lauf: dict[str, Any], einheiten: list[dict[str, Any]]) -> None:
        """Eine App nach der anderen – so startet nie mehr als eine gleichzeitig neu."""
        for e in einheiten:
            app = next(a for a in lauf["apps"] if a["id"] == e["id"])
            try:
                info = await self._regel_stack(app, e) if e.get("art") == "stack" else await self._regel_container(app, e)
                await self._regel_pruefen(app, e, info)
            except PortainerAnmeldungFehler:
                for a in lauf["apps"]:
                    if a["ok"] is None:
                        a.update(ok=False, text="Portainer lehnt den Zugriffsschlüssel ab")
                return
            except PortainerFehler as err:
                app.update(ok=False, text=f"Portainer meldet: {err} – bitte in Portainer nachsehen")
            except ValueError as err:  # Stack-Datei: Aufbau nicht sicher erkannt
                app.update(ok=False, text=str(err))
            self._veroeffentlichen()

    async def _regel_stack(self, app: dict[str, Any], e: dict[str, Any]) -> dict[str, Any]:
        """Stack-Datei anpassen und neu bereitstellen – wie „Update the stack“ in Portainer, ohne Images neu zu laden.

        Ergebnis für Prüfung und Bericht: bisherige Regel je Dienst, umgestellte Dienste, Container-IDs vorher/nachher.
        """
        app["text"] = "Stack-Datei wird geprüft …"
        self._veroeffentlichen()
        stack_id, umgebung, projekt = e["stack_id"], e["umgebung_id"], str(e.get("stack") or "")
        stack = await self.portainer.stack(stack_id)
        if stack.get("GitConfig"):
            raise ValueError(
                "der Stack kommt aus einem Git-Repository – bitte dort bei jedem Dienst „restart: unless-stopped“ "
                "eintragen"
            )
        if stack.get("Type") not in (2, None):
            raise ValueError("das ist kein Compose-Stack – bitte in Portainer von Hand umstellen")
        datei = await self.portainer.stack_datei(stack_id)
        vorher: dict[str, str] = {}
        neu, dienste = logik.neustart_regel_setzen(datei, vorher=vorher)
        info: dict[str, Any] = {"vorher": vorher, "dienste": dienste, "merkmale": logik.datei_merkmale(datei)}
        info["ids_vorher"] = sorted(str(c.get("Id")) for c in await self.portainer.stack_container(umgebung, projekt))
        app["text"] = "wird neu bereitgestellt – die App startet kurz neu …"
        self._veroeffentlichen()
        await self.portainer.stack_aktualisieren(stack_id, umgebung, neu, stack.get("Env") or [])
        if (await self.portainer.stack(stack_id)).get("Status") == logik.STACK_INAKTIV:
            await self.portainer.stack_starten(stack_id, umgebung)
        alte = {str(c.get("cid")) for c in e.get("ohne_neustart") or [] if c.get("cid")}
        info["ids_nachher"] = await self._warten_auf_neu(app, e, alte, lange=bool(dienste))
        for cid in info["ids_vorher"]:
            self._regeln.pop(cid, None)  # falls Docker Container behalten hat: neu nachschlagen
        app["bericht"] = logik.regel_bericht(info)
        _LOGGER.info("Neustart-Regel von %s: %s", e["name"], app["bericht"])
        return info

    async def _warten_auf_neu(self, app: dict[str, Any], e: dict[str, Any], alte: set[str], lange: bool) -> list[str]:
        """Portainer stellt den Stack teils im Hintergrund bereit: warten, bis die Container mit der alten Regel ersetzt
        sind – höchstens ``neu_anlegen_s`` (stand die Regel schon richtig in der Datei, nur kurz). → Container-IDs."""
        projekt, umgebung = str(e.get("stack") or ""), e["umgebung_id"]
        grenze = self.neu_anlegen_s if lange else 2 * self.start_mindestens_s
        runden = max(1, math.ceil(grenze / self.start_takt_s))
        ids: list[str] = []
        for runde in range(runden):
            if runde:
                await self.schlafen(self.start_takt_s)
            ids = sorted(str(c.get("Id")) for c in await self.portainer.stack_container(umgebung, projekt))
            noch = alte & set(ids)
            if not noch:
                break
            app["text"] = (
                f"Portainer stellt neu bereit – {len(alte) - len(noch)} von {len(alte)} "
                f"{'Container' if len(alte) == 1 else 'Containern'} ersetzt …"
            )
            self._veroeffentlichen()
        return ids

    async def _regel_container(self, app: dict[str, Any], e: dict[str, Any]) -> dict[str, Any] | None:
        """Einzelner Container: die Regel direkt ändern (docker update) – er läuft dabei weiter."""
        app["text"] = "wird umgestellt …"
        self._veroeffentlichen()
        await self._regel_direkt(e)
        return None

    async def _regel_direkt(self, e: dict[str, Any]) -> list[str]:
        """Neustart-Regel der Container aus ``ohne_neustart`` direkt ändern (docker update) → ihre Namen."""
        namen = []
        for c in e.get("ohne_neustart") or []:
            if not c.get("cid"):
                raise ValueError(f"den Container {c.get('name')} finde ich nicht mehr")
            try:
                await self.portainer.container_regel_setzen(e["umgebung_id"], c["cid"], logik.NEUSTART_ZIEL)
            except PortainerAnmeldungFehler:
                raise
            except PortainerFehler as err:
                if not str(err).startswith("HTTP 404"):
                    raise
                continue  # gerade ersetzt – der neue kommt mit der Regel aus der Stack-Datei
            finally:
                self._regeln.pop(c["cid"], None)
            namen.append(str(c.get("name")))
        return namen

    async def _neu_abfragen(self, e: dict[str, Any]) -> tuple[bool, dict[str, Any] | None]:
        """Einmal frisch nachsehen → (Portainer hat geantwortet, Einheit)."""
        status, frisch, text = await self._abfragen()
        self._uebernehmen(status, frisch, text, dt_util.utcnow())
        if status != "ok" or frisch is None:
            return False, None
        return True, frisch.get(e["id"])

    async def _regel_pruefen(self, app: dict[str, Any], e: dict[str, Any], info: dict[str, Any] | None = None) -> None:
        """Nachsehen, ob die App läuft und Docker die neue Regel meldet – bis zu 90 Sekunden.

        Meldet Docker bei einem Stack danach noch die alte Regel (Docker Compose hat einen Container nicht neu angelegt,
        weil es keine Änderung sah, oder die Stack-Datei legt die Regel noch woanders fest), stellt die Integration sie
        direkt am Container um – der läuft dabei weiter.
        """
        app["text"] = "prüfe, ob alles läuft …"
        self._veroeffentlichen()
        runden = max(1, math.ceil(self.start_pruefen_s / self.start_takt_s))
        mindestens = max(1, math.ceil(self.start_mindestens_s / self.start_takt_s))
        neu: dict[str, Any] | None = None
        geantwortet = False
        for runde in range(1, runden + 1):
            await self.schlafen(self.start_takt_s)
            antwort, einheit = await self._neu_abfragen(e)
            if not antwort:
                continue
            geantwortet, neu = True, einheit
            if neu is None or neu.get("regel_offen"):
                continue
            if neu["zustand"] == "laeuft" and not neu.get("ohne_neustart"):
                break
            if runde >= mindestens and (neu["zustand"] == "laeuft" or not self._startet_noch(neu)):
                break
        direkt: list[str] = []
        if info is not None and neu is not None and not neu.get("regel_offen") and neu.get("ohne_neustart"):
            app["text"] = "Docker meldet noch die alte Regel – stelle sie direkt am Container um …"
            self._veroeffentlichen()
            behalten = [c["name"] for c in neu["ohne_neustart"] if c.get("cid") in set(info.get("ids_vorher") or [])]
            alt = ", ".join(f"{c['name']} ({c['regel']})" for c in neu["ohne_neustart"])
            direkt = await self._regel_direkt(neu)
            _LOGGER.warning(
                "Neustart-Regel von %s: Docker meldete nach dem Bereitstellen noch %s – direkt am Container umgestellt "
                "(%s; nicht neu angelegt: %s; in der Stack-Datei: %s)",
                e["name"],
                alt,
                app.get("bericht") or "–",
                ", ".join(behalten) or "keiner",
                ", ".join(info.get("merkmale") or []) or "nichts Besonderes",
            )
            antwort, einheit = await self._neu_abfragen(e)
            if antwort:
                geantwortet, neu = True, einheit
            info["behalten"] = behalten
        bericht = app.get("bericht")
        if neu is None:
            app.update(
                ok=False,
                text="in Portainer danach nicht mehr zu finden" if geantwortet else "Portainer hat danach nicht mehr geantwortet",
            )
        elif neu.get("regel_offen"):
            app.update(ok=False, text="umgestellt – die neue Neustart-Regel ließ sich aber nicht nachlesen")
        elif neu.get("ohne_neustart"):
            liste = ", ".join(f"{c['name']} ({c['regel']})" for c in neu["ohne_neustart"])
            text = f"Docker meldet noch {liste}"
            app.update(ok=False, text=f"{text} ({bericht}) – bitte in Portainer nachsehen" if bericht else f"{text} – bitte in Portainer nachsehen")
        elif neu["zustand"] != "laeuft":
            app.update(ok=False, text=f"Neustart-Regel umgestellt, aber {neu.get('grund') or 'die App läuft nicht'}")
        else:
            app.update(ok=True, text="startet jetzt auch nach einem Neustart der NAS von selbst")
            if direkt and info is not None:
                if info.get("behalten") and len(info["behalten"]) == len(direkt):
                    # Docker Compose hatte die Container behalten – mit der neuen Stack-Datei bleibt es so
                    app["text"] += " (Regel direkt am Container gesetzt, Portainer hatte ihn nicht neu angelegt)"
                else:
                    merkmale = ", ".join(info.get("merkmale") or [])
                    app["hinweis"] = (
                        f"die Regel ist jetzt direkt an {logik.namen_liste(direkt)} gesetzt – die Stack-Datei legt aber "
                        f"wohl noch etwas anderes fest{f' ({merkmale})' if merkmale else ''}; beim nächsten Bereitstellen "
                        "käme die alte Regel zurück, bitte die Stack-Datei in Portainer prüfen"
                    )

    async def async_beenden(self) -> None:
        """Beim Entladen: einen laufenden Start abbrechen (die Container laufen trotzdem an)."""
        if self.start_aktiv and self._aufgabe is not None:
            self._aufgabe.cancel()


# ---------------------------------------------------------------- Entitäten (Gerät „peBs Portainer-Updates“)


class ZustandEntitaet(CoordinatorEntity[ZustandKern]):
    """Gemeinsam für Schalter, Knopf und Sensoren: ein Gerät „peBs Portainer-Updates“, immer verfügbar (auch wenn
    Portainer nicht antwortet – genau das melden sie ja)."""

    _attr_has_entity_name = True

    def __init__(self, zustand: ZustandKern, schluessel: str) -> None:
        super().__init__(zustand)
        self._attr_translation_key = schluessel
        self._attr_unique_id = f"{zustand.config_entry.entry_id}_zustand_{schluessel}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, GERAET_ZUSTAND)},
            name=NAME,
            manufacturer="Portainer",
            model="Läuft alles?",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=zustand.portainer.url,
        )

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None
