"""Konstanten von peBs Portainer-Updates."""

from __future__ import annotations

DOMAIN = "portainer_updates"
NAME = "peBs Portainer-Updates"
VERSION = "1.13.3"

# Einrichtung (data)
CONF_URL = "url"
CONF_SCHLUESSEL = "api_key"
CONF_SSL_PRUEFEN = "verify_ssl"
STANDARD_URL = "http://192.168.178.2:9000"

# Zugang zur DSM für den Snapshot vor einem Update (data)
CONF_DSM_URL = "dsm_url"
CONF_DSM_BENUTZER = "dsm_benutzer"
CONF_DSM_PASSWORT = "dsm_passwort"
CONF_DSM_GERAET = "dsm_geraet"  # Gerätefreigabe der DSM (statt 2FA-Code)
CONF_DSM_SSL = "dsm_ssl"
STANDARD_DSM_URL = "https://192.168.178.2:7106"
DSM_SCHLUESSEL = (CONF_DSM_URL, CONF_DSM_BENUTZER, CONF_DSM_PASSWORT, CONF_DSM_GERAET, CONF_DSM_SSL)

# Optionen
OPT_PORTAINER_MIN = "portainer_minuten"  # so oft Portainer fragen
OPT_GITHUB_STD = "github_stunden"  # so oft je App bei GitHub nach einer neuen Version fragen
OPT_APPS = "apps"  # je App-ID: {"name", "repo", "haupt", "aus", "hinweis", "gestoppt_ok"}
OPT_SELBST_STARTEN_MIN = "selbst_starten_minuten"  # nach so vielen Minuten Ausfall selbst starten (0 = nie)
STANDARD_PORTAINER_MIN = 15
STANDARD_GITHUB_STD = 6
STANDARD_SELBST_STARTEN_MIN = 15
APP_GESTOPPT_OK = "gestoppt_ok"  # je App: darf gestoppt sein – nicht prüfen, nicht starten

# Abfragen
ZEITLIMIT_S = 20
GITHUB_API = "https://api.github.com"
USER_AGENT = f"peBs-Portainer-Updates/{VERSION}"

# Kennzeichen an den Update-Entitäten, an dem die Karte sie findet
MARKER = "portainer_updates"

# Karte (wird auf allen Dashboards automatisch geladen)
STATIC_URL = "/portainer_updates_dateien"
KARTE_DATEI = "portainer-updates-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"

# Dienste
DIENST_PRUEFEN = "pruefen"
DIENST_ANTWORTEN = "antworten"
DIENST_INSTALLIEREN = "installieren"
DIENST_STARTEN = "starten"
DIENST_NEUSTART_REGEL = "neustart_regel"

# Installieren
LAUF_ANZEIGEN_H = 12  # so lange steht ein abgeschlossenes Update noch in der Karte
HUB_ABSTAND_H = 24  # so oft je Begleiter-Image bei Docker Hub nach neuen Hauptversionen fragen

# Läuft alles? – Portainer, Stacks und Container prüfen und bei Bedarf starten
ZUSTAND_TAKT_S = 60  # so oft nachsehen, ob alles läuft
WEG_NACH_FEHLSCHLAEGEN = 2  # erst nach so vielen Fehlschlägen in Folge gilt Portainer als nicht erreichbar
NEUSTART_REGEL_JE_ABFRAGE = 20  # höchstens so viele Container je Prüfung nach ihrer Neustart-Regel fragen
SELBST_STARTEN_VERSUCHE = 3  # so oft je Ausfall selbst starten – danach erst wieder, wenn es zwischendurch lief
START_PRUEFEN_S = 90  # so lange nach dem Starten prüfen, ob alles läuft
START_TAKT_S = 5  # in diesem Abstand
START_MINDESTENS_S = 15  # erst nach dieser Zeit gilt ein gestarteter Container als „läuft“ (stürzt nicht gleich ab)
START_ANZEIGEN_H = 24
REGEL_NEU_ANLEGEN_S = 480  # so lange auf das Neu-Anlegen warten (Portainer stellt im Hintergrund bereit)  # so lange steht das Ergebnis eines Starts oben in der Karte
GERAET_ZUSTAND = "zustand"  # Kennung des Geräts „peBs Portainer-Updates“ mit Schalter, Knopf und Sensoren
ZUSTAND_MARKER = "portainer_updates_zustand"  # Kennzeichen am Sensor „Nicht gestartet“, an dem ihn die Karte findet
EREIGNIS_GESTARTET = "portainer_updates_gestartet"  # nach jedem Start (Knopf, Dienst oder selbst)
