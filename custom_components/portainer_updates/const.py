"""Konstanten von peBs Portainer-Updates."""

from __future__ import annotations

DOMAIN = "portainer_updates"
NAME = "peBs Portainer-Updates"
VERSION = "1.10.0"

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
OPT_APPS = "apps"  # je App-ID: {"name", "repo", "haupt", "aus", "hinweis"}
STANDARD_PORTAINER_MIN = 15
STANDARD_GITHUB_STD = 6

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

# Installieren
LAUF_ANZEIGEN_H = 12  # so lange steht ein abgeschlossenes Update noch in der Karte
HUB_ABSTAND_H = 24  # so oft je Begleiter-Image bei Docker Hub nach neuen Hauptversionen fragen
