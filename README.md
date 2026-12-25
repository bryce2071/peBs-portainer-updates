# peBs Portainer-Updates für Home Assistant

Zeigt für **jede App in Portainer**, welche Version läuft und ob es auf GitHub eine **neuere stabile Version**
gibt – als Update-Entität (Einstellungen → Updates, mit Release-Notes und „Überspringen“) und in einer eigenen
**Karte**: je App ein Aufklapp-Bereich untereinander, aufgeklappt nur, wenn eine neuere Version da ist. Die
Update-Anleitung mit der konkreten neuen Image-Zeile steht immer drin. Neue Stacks in Portainer erscheinen von selbst.
Gibt es neue Versionen, steht ihre **Anzahl im Tab-Titel** des Dashboards, auf dem die Karte liegt – so sieht man sie
auch von den anderen Tabs aus.

**Läuft alles?** Jede Minute prüft die Integration, ob Portainer antwortet und alle Stacks und Container laufen. Oben
in der Karte steht „Alles läuft“ oder wie viele Apps nicht gestartet sind (rot, auch im Tab-Titel) – mit **Starten**
je App, **Alle starten** und dem Knopf **Gestoppte starten** für Automationen. Ist etwas 15 Minuten lang ausgefallen,
**startet die Integration es selbst** (höchstens 3-mal je Ausfall); ob das geklappt hat, steht oben in der Karte.
Antwortet Portainer selbst nicht, startet sie ihn über die DSM.

Das **Update selbst** startest du nur in der Karte (unter Einstellungen → Updates steht ein Link dorthin): neues Image laden,
Stack stoppen, **Snapshot** vom docker-Ordner (Synology Snapshot Replication), neue Version eintragen, starten und
warten, bis alles läuft – mit Fortschrittsbalken, Startzeit und mitlaufender Uhr, der laufende Schritt blinkt. Vorher prüft die Integration die
Release-Notes **aller Zwischenversionen** auf Anforderungen an Datenbank, Redis & Co. und zeigt neuere
Hauptversionen der Begleiter-Container.

*English: Shows for every app in Portainer which version is running and whether GitHub has a newer stable
release – as update entities (with release notes and skip) and in a card with one collapsible section per app,
expanded only when an update is available; the number of available updates is shown in the dashboard tab title.
Every minute it also checks whether Portainer responds and all stacks and containers are running, offers start
buttons, and restarts apps that have been down for 15 minutes by itself (at most 3 times per outage; Portainer itself
via Synology DSM); the result is shown at the top of the card.
Updates are installed from the card only (pull, stop, Synology
snapshot, change the image line, redeploy, wait) with a progress display; Portainer itself is updated through
Portainer's official updater container. Release notes of all intermediate versions are scanned for
database/companion requirements. New Portainer stacks appear automatically. German user interface.*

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
   zuerst“), `nur_updates: true` (nur Apps mit neuer Version), `anzahl_im_tab: false` (keine Zahl der Updates im
   Tab-Titel), `gestoppte_im_tab: false` (keine rote Zahl nicht gestarteter Apps im Tab-Titel). Alles auch im
   visuellen Editor.

   **Anzahl im Tab-Titel:** Gibt es neue Versionen, steht ihre Zahl als kleine Farbfläche hinter dem Titel des Tabs,
   auf dem die Karte liegt – blau, magenta, sobald eine neue Hauptversion dabei ist. Davor steht rot die Zahl der
   Apps, die nicht laufen („!“, wenn Portainer selbst nicht antwortet). Beide erscheinen und verschwinden von selbst,
   auch während ein anderer Tab offen ist; im Bearbeiten-Modus des Dashboards werden sie nicht angezeigt.

## So arbeitet die Integration

| Schritt | Wie |
| --- | --- |
| Apps finden | Alle 15 Minuten fragt sie Portainer nach allen Containern (auch gestoppten). Je Compose-Stack entsteht eine App, Container ohne Stack sind je eine eigene App – außer sie wurden nie gestartet (Zustand „created“, z. B. ein kurz angelegter Hilfs-Container, um in ein Volume zu schauen). |
| Haupt-Container | Datenbanken, Caches und Hilfsdienste (postgres, redis, gotenberg, tika …) zählen als Begleiter. Haupt-Container ist der Container mit GitHub-Repo, der nach App klingt (`…app`, `webserver` …). In den Optionen änderbar. |
| Installierte Version | Aus dem Image-Tag (`3.5.1`, `v3.31.0`). Bei `latest` oder nur Hauptversion (`:3`) aus dem Image-Label `org.opencontainers.image.version`. |
| GitHub-Repo | Aus dem Image-Label `org.opencontainers.image.source`, sonst aus einer eingebauten Liste (Dawarich, FreshRSS, Portainer …) oder der Adresse bei `ghcr.io`. In den Optionen änderbar. |
| Neueste Version | Je App alle 6 Stunden von GitHub (`/releases/latest`, ohne Vorabversionen; ohne Releases das höchste Versions-Tag). Ohne Anmeldung, mit ETag – eine unveränderte Antwort zählt nicht gegen das Limit von 60 Abfragen je Stunde. |
| Zwischenversionen | Gibt es ein Update, holt sie die letzten 50 Releases und zeigt die Release-Notes aller Versionen seit der installierten. |
| Begleiter-Prüfung | Aus den Release-Notes aller Zwischenversionen liest sie, was die neue Version von Begleitern verlangt („Requires PostgreSQL 17 or newer“, „Redis 7.2+“, „PostgreSQL 13 is no longer supported“ …), und vergleicht es mit der Version im Image-Tag des laufenden Containers. Die Karte sagt klar: **muss vorher aktualisiert werden**, **wird mit aktualisiert**, **passt** oder **bitte prüfen** (keine Versionsnummer, Version nicht lesbar) – oder dass kein Begleiter aktualisiert werden muss. Client-Bibliotheken und Bot-Updates zählen nicht. |
| Mitziehen | Muss Redis & Co. neuer sein, stellt das Update deren Image-Zeile gleich mit um – auf die neueste passende Version in der verlangten Hauptversion, in derselben Form (`redis:7.0-alpine` → `redis:7.4-alpine`, Tags von Docker Hub). |
| Datenbank zuerst | Muss eine Datenbank (PostgreSQL, MariaDB, MySQL, MongoDB …) neuer sein, ist das Update **gesperrt**: dafür müssen die Daten umziehen, das macht die Integration (noch) nicht. Wer sicher ist, dass es nicht nötig ist, kann die Sperre in der Karte bewusst übergehen. |
| Hinweise | „Breaking changes“ stehen als Hinweis dabei, ebenso eine neue Hauptversion der App (muss bestätigt werden). |
| Hauptversionen | Für Begleiter mit Hauptversion im Tag (`postgres:16`, `redis:7`) fragt sie einmal am Tag Docker Hub nach der neuesten Hauptversion und zeigt sie an. |
| Gestoppte Stacks | Portainer entfernt beim Stoppen die Container; die App bleibt trotzdem sichtbar, solange der Stack existiert. |
| Läuft alles? | Jede Minute, unabhängig vom Abgleich – siehe unten. |
| Aufräumen | Verschwindet ein Stack aus Portainer oder blendest du eine App aus, entfernt die Integration ihr Gerät – aber nur, wenn alle Portainer-Umgebungen geantwortet haben. |

## Läuft alles? – prüfen und starten

Jede Minute fragt die Integration Portainer, ob er antwortet und ob alle Stacks und Container laufen – unabhängig vom
Abgleich der Versionen.

| Was | Wie |
| --- | --- |
| Läuft nicht | Eine App läuft nicht, wenn einer ihrer Container nicht läuft – Datenbank, Redis & Co. eingeschlossen – oder ihr Stack in Portainer gestoppt ist. Ein Begleiter, der sich sauber beendet hat (`Exited (0)`), während die App läuft, war eine einmalige Aufgabe (z. B. eine Migration) und zählt nicht; Datenbanken & Co. zählen immer. Pausierte Container gelten als bewusst angehalten. Portainers Updater und nie gestartete Hilfs-Container ohne Stack zählen nicht. |
| Anzeige | Oben in der Karte „Alles läuft“ (grün) oder „2 nicht gestartet“ (rot) mit Grund (z. B. „Mealie-DB und Mealie beendet“, „beendet (Code 137)“, „startet ständig neu“), seit wann und wann die Integration selbst startet. Die rote Zahl steht auch im Tab-Titel. In den App-Bereichen steht der aktuelle Stand samt „Starten“. |
| Starten | **Starten** je App, **Alle starten** (ab zwei Apps), der Knopf **Gestoppte starten** oder der Dienst `portainer_updates.starten`: beendete Container in der richtigen Reihenfolge – Datenbank, Redis & Co. zuerst, die App zuletzt –, in Portainer gestoppte Stacks über Portainer („Start this stack“). Danach prüft die Integration bis zu 90 Sekunden, ob alles läuft (frühestens nach 15 Sekunden gilt es – stürzt nichts gleich wieder ab). |
| Selbst starten | Läuft eine App 15 Minuten lang nicht (Optionen → „Wie oft nachsehen und selbst starten“, 0 = nie), startet die Integration sie selbst – höchstens **3-mal je Ausfall**, danach wartet sie auf dich. Ein neuer Ausfall beginnt erst, wenn die App zwischendurch so lange lief (mindestens 10 Minuten) – eine flatternde App startet so nicht endlos neu. Nicht während eines Updates, nicht bei Stacks, die in Portainer gestoppt wurden (die hat jemand bewusst angehalten), und nicht, solange der Schalter **Automatisch starten** aus ist. |
| Ergebnis | Oben in der Karte: „Gestartet – Mealie läuft wieder.“ (grün), „Teilweise gestartet“ (orange) oder „Starten hat nicht geklappt“ (rot) mit Grund, dazu ob von Hand oder selbst. Bleibt 24 Stunden oder bis du es wegklickst. Nach jedem Start kommt das Ereignis `portainer_updates_gestartet` (`ausloeser`, `status`, `meldung`, `apps`). |
| Portainer antwortet nicht | Mit dem Zugang zur DSM (Optionen → Snapshot vor Updates) startet die Integration den Portainer-Container über den Container Manager (`SYNO.Docker.Container`) – selbst nach der Ausfallzeit oder mit dem Knopf. Läuft der Container laut DSM, antwortet aber nicht, sagt sie das (dann hilft nur Neustarten in der DSM). Lehnt die DSM die Anmeldung ab, versucht sie es nicht selbst wieder, bis du dich in den Optionen neu anmeldest – sonst sperrt die DSM die Adresse von Home Assistant. Ohne Zugang zur DSM meldet sie nur, dass Portainer nicht antwortet. |
| Bewusst gestoppt | Optionen → App anpassen → **Darf gestoppt sein**: die App zählt nicht mit und wird nicht gestartet (ausdrücklich gewählt per Dienst oder „Starten“ schon). |
| Neustart-Regel | Je Container liest die Integration einmal die Neustart-Regel (`docker inspect`, neu nur bei neuer Container-ID). Nach einem Neustart der NAS – auch nach einem Stromausfall – startet Docker nur Container mit `always` oder `unless-stopped` von selbst. Bei `on-failure` (greift nur nach einem Absturz; beim Herunterfahren beenden sich die Container sauber) oder ganz ohne Regel bleiben sie aus. Solche Apps stehen oben in der Karte als Warnung, mit den Containern und je App dem Knopf **Umstellen** (siehe unten). Einmalige Aufgaben (sauber beendet, während die App läuft) zählen nicht. |
| Umstellen | **Umstellen** je App, **Alle umstellen** (ab zwei Apps) – in der Warnung oder im Bereich der App, immer mit Rückfrage – oder der Dienst `portainer_updates.neustart_regel`: Bei Stacks aus Portainer trägt die Integration in der Stack-Datei bei jedem Dienst `restart: unless-stopped` ein (eine vorhandene Regel wird ersetzt, eine fehlende ergänzt; `always` und `unless-stopped` bleiben) und stellt den Stack neu bereit wie „Update the stack“, ohne Images neu zu laden – die App startet dabei einmal kurz neu, mehrere Apps nacheinander. Die Datei wird Zeile für Zeile geändert, Kommentare und Reihenfolge bleiben; eine Gegenprüfung stellt sicher, dass sich sonst nichts ändert. Einzelne Container stellt sie direkt um (wie `docker update --restart`), die laufen weiter. Portainer legt die Container teils erst im Hintergrund neu an – die Integration wartet bis zu 8 Minuten, bis die mit der alten Regel ersetzt sind, und prüft dann bis zu 90 Sekunden, ob alles läuft und Docker die neue Regel meldet. Meldet Docker noch die alte – etwa weil Docker Compose einen Container behalten hat –, stellt sie die Regel direkt am Container um (der läuft weiter) und sagt, falls die Stack-Datei die Regel offenbar noch woanders festlegt. Das Ergebnis steht oben wie beim Starten; im Attribut `letzter_start` steht je App ein `bericht` (welche Dienste in der Stack-Datei geändert wurden, wie viele Container neu angelegt wurden). Nicht während eines Updates oder Starts. Nicht umgestellt werden Stacks aus einem Git-Repository, Stacks mit `deploy: restart_policy` (die ginge vor), Dateien mit unklarem Aufbau (Tabs, Kurzschreibweise …) und Stacks, die nicht Portainer verwaltet (z. B. Projekte aus dem Container Manager) – dort steht, warum. |
| Kurze Aussetzer | Nicht erreichbar ist Portainer erst, wenn er zweimal in Folge nicht antwortet – eine einzelne Zeitüberschreitung (NAS gerade stark ausgelastet) zählt nicht. |
| Last | Je Minute drei kleine Leseabfragen an Portainer (Umgebungen ohne Portainers Momentaufnahmen, Stacks, Container), dazu einmalig je neuem Container die Neustart-Regel. Die Datenbank von Home Assistant schreibt nur, wenn sich etwas ändert; die DSM wird nur gefragt, wenn Portainer nicht antwortet. |

Antwortet Portainer beim Start von Home Assistant nicht, lädt die Integration trotzdem: „Läuft alles?“ meldet das,
und die Apps erscheinen, sobald Portainer wieder antwortet.

## Update aus Home Assistant

Geht für Apps aus einem **in Portainer angelegten Compose-Stack** (nicht aus Git) – und für Portainer selbst (siehe
unten):

1. **Vorab prüfen** – Stack lesen, die Image-Zeile muss genau so in der Stack-Datei stehen, Anmeldung an der DSM.
2. **Neues Image laden** – die App läuft dabei noch. Schlägt das fehl, bleibt alles, wie es ist.
3. **Stack stoppen** – damit die Datenbank im Snapshot in sich stimmig ist.
4. **Snapshot** der freigegebenen Ordner mit den Daten der App (meist `docker`), wahlweise.
5. **Neue Version eintragen und starten** – wie „Update the stack“: die Image-Zeile(n) der App ändern sich
   (auch Dienste mit demselben Image, z. B. Sidekiq) und die von Begleitern, die laut Release-Notes neuer sein
   müssen (Redis & Co., siehe oben). Alle anderen Begleiter bleiben unangetastet.
6. **Warten, bis alles läuft** – alle Container laufen (und sind gesund), die App hat das neue Image. Dafür sind
   15 Minuten Zeit (Portainer selbst: 10), gerechnet ab diesem Schritt.

In der Überschrift der App steht währenddessen „Läuft seit 13:28 Uhr · 3:12“, bei Schritt 6 zusätzlich die Restzeit bis
zum Limit (orange in den letzten 3 Minuten). Nach dem Ende stehen Startzeit und Dauer im Ergebnis.

**Geht der Snapshot nicht** (DSM nicht erreichbar, Anmeldung abgelehnt – Passwort falsch, 2-Faktor-Code nötig,
Adresse gesperrt –, Snapshot Replication fehlt, Snapshot abgelehnt …), **hält das Update an und fragt**: in der Karte
steht der Grund und was zu tun ist, dazu „Update abbrechen“ oder „Ohne Snapshot fortsetzen“. Die App läuft solange
mit der alten Version (ein schon gestoppter Stack wird dafür wieder gestartet). Ohne Antwort wird nach 15 Minuten
abgebrochen.

Geht vor Schritt 5 etwas schief, startet die App wieder mit der alten Version. Danach steht in der Karte der
Rückweg (alte Image-Zeile, Name des Snapshots). Es läuft immer nur ein Update gleichzeitig; das Ergebnis bleibt
12 Stunden in der Karte (wegklickbar).

Läuft eine App mit `:latest`, trägt **„Feste Version eintragen“** genau die laufende Version fest ein – ohne
Stoppen und Snapshot, weil sich die Version nicht ändert. Danach lassen sich Updates gezielt einspielen.

### Portainer selbst

Portainer kann sich nicht über die eigene Schnittstelle neu erstellen – der Befehl würde mitten im Ablauf abreißen.
Das übernimmt **Portainers offizieller Updater** (`portainer/portainer-updater`, derselbe Mechanismus wie Portainers
eingebaute Updates), den die Integration als kurzlebigen Hilfs-Container startet:

1. **Vorab prüfen** – laufende Version, den Portainer-Container (Kennzeichen `io.portainer.server`), die passende
   Version des Updaters auf Docker Hub (genau die Zielversion, sonst die höchste darunter – nie `latest`, das ist
   veraltet), Anmeldung an der DSM.
2. **Neue Images laden** – Portainer und Updater; Portainer läuft dabei noch.
3. **Snapshot** des Ordners mit Portainers Daten (meist `docker`), wahlweise.
4. **Portainer-Updater starten** – er übernimmt alle Einstellungen des Containers (Ports, Ordner, Netzwerke,
   Neustart-Regel), startet die neue Version und erst danach entfernt er den alten Container. Läuft die neue Version
   nicht an, startet er wieder die alte.
5. **Warten**, bis Portainer mit der neuen Version antwortet (der Abgleich der Apps ruht so lange).
6. **Aufräumen** – den Hilfs-Container entfernen, sobald der Updater fertig ist.

Danach läuft Portainer mit fester Version (z. B. `portainer/portainer-ce:2.45.4`).

**Gestartet wird ein Update nur in der Karte.** Unter Einstellungen → Updates stehen die Updates mit Release-Notes
und „Überspringen“ – statt „Installieren“ steht dort oben ein Link zur Karte. Die Karte meldet dafür einmal je
Aufruf, auf welcher Seite sie steht. Eine neue Hauptversion, unklare Anforderungen an Begleiter und „Datenbank
zuerst“ werden in der Karte bestätigt.

**Snapshot einrichten:** Optionen → **Snapshot vor Updates**: Adresse der DSM (z. B. `https://192.168.178.2:5001`),
Benutzer mit Administratorrechten, Passwort und – bei 2-Faktor-Anmeldung – einmal der aktuelle Code. Die DSM gibt
dafür eine Gerätefreigabe zurück, danach ist kein Code mehr nötig. Jeder Versuch ist genau eine Anmeldung ohne
Wiederholung, denn nach 5 Fehlversuchen sperrt die DSM die Adresse (automatische Blockierung). Das Paket
**Snapshot Replication** muss installiert sein.

## Entitäten

Gerät **peBs Portainer-Updates** (Läuft alles?):

- `binary_sensor.pebs_portainer_updates_portainer_erreichbar` – **Portainer erreichbar** (an, solange Portainer
  antwortet; Attribute `nicht_erreichbar_seit`, `fehler`).
- `sensor.pebs_portainer_updates_nicht_gestartet` – **Nicht gestartet**: Zahl der Apps, die nicht laufen (ohne
  „Darf gestoppt sein“; leer, solange Portainer nicht antwortet). Attribute: `nicht_laufend` (je App Grund, seit,
  nächster Versuch, Versuche, Link), `ausgenommen`, `ohne_neustart` (Apps, die nach einem Neustart der NAS nicht von
  selbst starten, mit Containern und Regel; `nicht_umstellbar` nennt den Grund, falls „Umstellen“ nicht geht), `anzahl_apps`, `laufen`, `portainer`, `start_laeuft`, `letzter_start`,
  `selbst_starten`, `selbst_starten_minuten`.
- `button.pebs_portainer_updates_gestoppte_starten` – **Gestoppte starten**.
- `switch.pebs_portainer_updates_automatisch_starten` – **Automatisch starten** (selbst starten an/aus; bleibt nach
  einem Neustart erhalten).

Je App ein Gerät (Hersteller „Portainer“, Link zum Stack in Portainer) mit der Update-Entität **App-Update**,
z. B. `update.paperless_ngx_app_update`:

- Zustand `on` = neuere Version da, `off` = aktuell oder übersprungen, `unknown` = Version oder Repo unbekannt.
- `installed_version`, `latest_version`, `release_url`, Release-Notes im Update-Dialog.
- Fortschritt eines laufenden Updates (`in_progress`, `update_percentage`). Installieren geht nur über die Karte –
  im Update-Dialog von Home Assistant steht oben ein Link dorthin.
- Attribute für die Karte: `image`, `neues_image`, `stack`, `container`, `repo`, `veroeffentlicht`, `weitere`
  (Begleiter samt Hauptversionen), `hinweise`, `anleitung`, `tipp`, `eigener_hinweis`, `portainer_url`, `geprueft`,
  `installierbar`, `install_aktion` (`update`, `festschreiben` oder `portainer`), `install_ziel`, `install_image`,
  `install_grund`, `install_sperre`, `install_begleiter`, `begleiter_pruefung`, `abhaengigkeiten`,
  `hauptversionssprung`, `zwischenversionen`, `lauf` (Fortschritt, Rückfrage bzw. Ergebnis).

Dienste:

- **`portainer_updates.pruefen`** – fragt Portainer und GitHub sofort (in der Karte der Knopf oben rechts).
- **`portainer_updates.installieren`** – `entity_id`, optional `version` (zur Kontrolle), `snapshot` (Standard
  `true`), `bestaetigt` (nötig bei neuer Hauptversion oder Anforderungen an Begleiter, die sich nicht sicher prüfen
  ließen), `begleiter_uebergehen` (startet trotz „Datenbank zuerst“). Startet im Hintergrund.
- **`portainer_updates.antworten`** – `entity_id`, `fortsetzen`: Antwort, wenn ein Update angehalten hat, weil der
  Snapshot nicht ging (`true` = ohne Snapshot weiter, `false` = abbrechen).
- **`portainer_updates.starten`** – ohne Angabe alles, was nicht läuft (wie der Knopf); mit `entity_id` (Update-Entität)
  oder `app_id` (z. B. `2_mealie`) nur diese App. `warten: true` kehrt erst zurück, wenn das Starten fertig ist.
- **`portainer_updates.neustart_regel`** – stellt die Neustart-Regel auf `unless-stopped` um: ohne Angabe alle Apps aus
  der Warnung (nacheinander), mit `entity_id` oder `app_id` nur diese App. `warten: true` kehrt erst zurück, wenn das
  Umstellen fertig ist.

## Optionen

**Einstellungen → Geräte & Dienste → peBs Portainer-Updates → Konfigurieren**

- **Wie oft nachsehen und selbst starten:** Portainer (Standard 15 min), GitHub je App (Standard 6 h) und nach wie
  vielen Minuten Ausfall die Integration selbst startet (Standard 15, 0 = nie).
- **App anpassen:** Anzeigename, GitHub-Repo (`Besitzer/Repo` oder Adresse), Haupt-Container, eigener Hinweis
  (steht in der Karte), darf gestoppt sein (nicht prüfen, nicht starten) oder ausblenden.
- **Snapshot vor Updates:** Zugang zur DSM (siehe oben) – wird gespeichert, sobald die Anmeldung klappt.

Lehnt Portainer den Zugriffsschlüssel ab, meldet Home Assistant das unter Einstellungen; dort trägst du einen neuen
ein. Adresse und Schlüssel lassen sich über **⋮ → Neu konfigurieren** ändern.

## Datenschutz

Der Zugriffsschlüssel geht nur als Kopfzeile `X-API-Key` an Portainer – nie in Attribute, Meldungen oder ins Log.
Passwort und Gerätefreigabe der DSM liegen wie der Zugriffsschlüssel im Konfigurationseintrag von Home Assistant
und gehen nur an die DSM. An GitHub gehen nur die Namen der öffentlichen Repos, an Docker Hub nur die Namen der
Begleiter-Images.

## Lizenz

MIT

## Haftungsausschluss

Privates Hobbyprojekt – kostenlos und ohne Gewähr. Die Nutzung erfolgt auf eigene Gefahr; prüfe Ergebnisse und
Einstellungen selbst, bevor du dich darauf verlässt. Container-Updates können Dienste unterbrechen – vorher ein Backup bzw. einen
Snapshot anlegen.

*Private hobby project, provided free of charge and without any warranty – use at your own risk.*
