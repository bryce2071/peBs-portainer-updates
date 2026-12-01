# peBs Portainer-Updates für Home Assistant

Zeigt für **jede App in Portainer**, welche Version läuft und ob es auf GitHub eine **neuere stabile Version**
gibt – als Update-Entität (Einstellungen → Updates, mit Release-Notes und „Überspringen“) und in einer eigenen
**Karte**: je App ein Aufklapp-Bereich untereinander, aufgeklappt nur, wenn eine neuere Version da ist. Die
Update-Anleitung mit der konkreten neuen Image-Zeile steht immer drin. Neue Stacks in Portainer erscheinen von selbst.

*English: Shows for every app in Portainer which version is running and whether GitHub has a newer stable
release – as update entities (with release notes and skip) and in a card with one collapsible section per app,
expanded only when an update is available. New Portainer stacks appear automatically. German user interface.*

## Voraussetzungen

- Home Assistant 2025.1 oder neuer.
- Portainer (CE oder BE, 2.x) im Heimnetz und dort ein **Zugriffsschlüssel** (Access token).
- Die Apps laufen mit **fester Versionsnummer** im Image (z. B. `ghcr.io/paperless-ngx/paperless-ngx:3.5.1`).
  Bei `:latest` liest die Integration die Version aus dem Image, sofern das Image sie verrät, und weist darauf hin,
  eine feste Version einzutragen.

## Installation

1. **Einstellungen → Marketplace → ⋮ → Benutzerdefinierte Repositories** und
   `https://github.com/bryce2071/peBs-portainer-updates` als **Integration** hinzufügen.
2. „peBs Portainer-Updates“ installieren und Home Assistant neu starten.
3. In Portainer den Zugriffsschlüssel anlegen: oben rechts auf deinen Benutzer → **My account** → **Access tokens**
   → **Add access token**, Namen wie „Home Assistant“ vergeben. Portainer zeigt den Schlüssel nur einmal an.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → peBs Portainer-Updates**: Adresse von Portainer
   (z. B. `http://192.168.178.2:9000`) und den Zugriffsschlüssel eintragen.
5. Karte auf ein Dashboard legen (sie wird automatisch geladen, eine Ressource ist nicht nötig):

   ```yaml
   type: custom:portainer-updates-karte
   titel: App-Updates
   ```

   Optional: `icon`, `stil: subtitle` (kleinere App-Überschriften), `sortierung: name` (statt „Apps mit Update
   zuerst“), `nur_updates: true` (nur Apps mit neuer Version). Alles auch im visuellen Editor.

## So arbeitet die Integration

| Schritt | Wie |
| --- | --- |
| Apps finden | Alle 15 Minuten fragt sie Portainer nach allen Containern (auch gestoppten). Je Compose-Stack entsteht eine App, Container ohne Stack sind je eine eigene App. |
| Haupt-Container | Datenbanken, Caches und Hilfsdienste (postgres, redis, gotenberg, tika …) zählen als Begleiter. Haupt-Container ist der Container mit GitHub-Repo, der nach App klingt (`…app`, `webserver` …). In den Optionen änderbar. |
| Installierte Version | Aus dem Image-Tag (`3.5.1`, `v3.31.0`). Bei `latest` oder nur Hauptversion (`:3`) aus dem Image-Label `org.opencontainers.image.version`. |
| GitHub-Repo | Aus dem Image-Label `org.opencontainers.image.source`, sonst aus einer eingebauten Liste (Dawarich, FreshRSS, Portainer …) oder der Adresse bei `ghcr.io`. In den Optionen änderbar. |
| Neueste Version | Je App alle 6 Stunden von GitHub (`/releases/latest`, ohne Vorabversionen; ohne Releases das höchste Versions-Tag). Ohne Anmeldung, mit ETag – eine unveränderte Antwort zählt nicht gegen das Limit von 60 Abfragen je Stunde. |
| Aufräumen | Verschwindet ein Stack aus Portainer oder blendest du eine App aus, entfernt die Integration ihr Gerät – aber nur, wenn alle Portainer-Umgebungen geantwortet haben. |

## Entitäten

Je App ein Gerät (Hersteller „Portainer“, Link zum Stack in Portainer) mit der Update-Entität **App-Update**,
z. B. `update.paperless_ngx_app_update`:

- Zustand `on` = neuere Version da, `off` = aktuell oder übersprungen, `unknown` = Version oder Repo unbekannt.
- `installed_version`, `latest_version`, `release_url`, Release-Notes im Update-Dialog.
- Attribute für die Karte: `image`, `neues_image`, `stack`, `container`, `repo`, `veroeffentlicht`, `weitere`
  (Begleiter), `hinweise`, `anleitung`, `tipp`, `eigener_hinweis`, `portainer_url`, `geprueft`.

Dienst **`portainer_updates.pruefen`**: fragt Portainer und GitHub sofort (in der Karte der Knopf oben rechts).

## Optionen

**Einstellungen → Geräte & Dienste → peBs Portainer-Updates → Konfigurieren**

- **Wie oft nachsehen:** Portainer (Standard 15 min) und GitHub je App (Standard 6 h).
- **App anpassen:** Anzeigename, GitHub-Repo (`Besitzer/Repo` oder Adresse), Haupt-Container, eigener Hinweis
  (steht in der Karte) oder ausblenden.

Lehnt Portainer den Zugriffsschlüssel ab, meldet Home Assistant das unter Einstellungen; dort trägst du einen neuen
ein. Adresse und Schlüssel lassen sich über **⋮ → Neu konfigurieren** ändern.

## Datenschutz

Der Zugriffsschlüssel geht nur als Kopfzeile `X-API-Key` an Portainer – nie in Attribute, Meldungen oder ins Log.
An GitHub gehen nur die Namen der öffentlichen Repos.

## Lizenz

MIT
