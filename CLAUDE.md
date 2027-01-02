# Hinweise für Claude

**Erster Schritt bei jeder Änderung** (Regel des Nutzers vom 2.1.2027): die Prüfliste durchgehen – `docs/pruefliste.md` im Repo
peBs-ha-assistent. Sind alle festen Regeln in dieser Karte enthalten und richtig umgesetzt, und stimmen die Hilfetexte hinter dem
Fragezeichen noch? Was fehlt oder falsch ist, gleich mit ändern und ihm danach sagen. Schnellprüfung (zeigt nur Abweichungen):
`python werkzeuge/karten_pruefen.py <Repo-Ordner>` im Repo peBs-ha-assistent.

## Überblick

Domain `portainer_updates`, Karte `custom:portainer-updates-karte`.

- Je App in Portainer die installierte und die neueste Version samt Release-Notes, als Update-Entität.
- Updates aus Home Assistant mit Fortschritt, vorher ein Snapshot; geht der nicht, Rückfrage (Dienst `antworten`).
- „Läuft alles?“: jede Minute prüfen, Gestopptes starten, auf Wunsch von selbst; Neustart-Regel umstellen.

## Thema → Datei

Zuerst hier nachsehen und nur die genannten Dateien öffnen. Pfade unter `custom_components/portainer_updates/`; „Karte“ =
`frontend/portainer-updates-karte.js`. „Einstieg“ sind Klassen und Funktionen
zum Suchen mit `grep`. Kommt eine Funktion dazu oder zieht sie um, Überblick und Tabelle mitpflegen.

| Thema | Dateien | Einstieg |
| --- | --- | --- |
| Apps, Versionen und Updates abgleichen | `kern.py` | `PortainerUpdatesKern`, `_async_update_data`, `_github_holen` |
| Versionen vergleichen, Apps aus Containern bilden | `logik.py` | `apps_bilden`, `version_normal`, `ist_neuer`, `installierte_version` |
| Release-Notes zusammenfassen | `logik.py`, `kern.py` | `notizen_zusammenfassen`, `release_notizen` |
| Begleiter-Container (z. B. Datenbanken) mitnehmen | `logik.py` | `begleiter_planen`, `begleiter_pruefen` |
| Update ausführen | `installation.py` | `Installation`, `_snapshot`, `_rueckfrage` |
| Portainer selbst aktualisieren | `installation.py` | `PortainerInstallation`, `_warten_auf_helfer` |
| Zugriff auf Portainer, DSM, GitHub, Docker Hub | `api.py` | `PortainerApi`, `DsmApi`, `GitHubApi`, `DockerHubApi` |
| Läuft alles? – prüfen und starten | `zustand.py` | `ZustandKern`, `_selbst_starten`, `async_starten` |
| Apps im Update nicht als „nicht gestartet“ zählen | `zustand.py`, `sensor.py`, Karte | `_im_update`, `kern_geaendert`, `im_update`, `_laeuftZeile` |
| Läuft alles? – Bewertung der Container | `logik.py` | `einheiten_bilden`, `einheit_bewerten`, `ohne_neustart`, `start_meldung` |
| Neustart-Regel umstellen (Stack-Datei, docker update) | `zustand.py`, `logik.py`, `api.py`, Karte | `async_neustart_regel`, `neustart_regel_setzen`, `_warten_auf_neu`, `container_regel_setzen`, `_regelKnopf` |
| Entitäten | `update.py`, `sensor.py`, `binary_sensor.py`, `button.py`, `switch.py` | `AppUpdate`, `NichtGestartet`, `PortainerErreichbar`, `GestoppteStarten`, `AutomatischStarten` |
| Release-Notes für die Karte (Websocket) | `__init__.py` | `_ws_notizen_neu`, `_ws_notizen_installiert` |
| Einrichtung, App anpassen, DSM-Zugang | `config_flow.py` | `async_step_app`, `async_step_dsm` |
| Karte: Läuft alles? | Karte | `_laeuftSetzen`, `_regelKnopf` |
| Startzeit, Uhr und Restzeit eines Updates | `installation.py`, Karte | `_frist_setzen`, `PortainerUpdatesLaufzeit`, `dauerText` |
| Karte: App-Bereich, Fortschritt, Rückfrage | Karte | `_bereichAktualisieren`, `_laufAktualisieren`, `_frageAufbau` |
| ✕ zum Leeren im Textfeld von „Claude fragen“ (gemeinsamer Baustein) | Karte | `PebsLeeren`, `PebsLeeren.anbinden` |

Zugriffsschlüssel nie in Antworten, Fehlertexte oder ins Log. Änderungen an `installation.py` immer mit den Tests prüfen – der Ablauf stoppt und startet echte Stacks.

Tests: `python -m pytest -q tests`.

## Versionsnummern und Releases

- Umbenannt am 28.12.2026: Das Repo hieß bis dahin `peBs-portainer-updates`. GitHub leitet alte Adressen weiter; der Marketplace
  behält in Home Assistant Ordner, Domain und Karten-Adresse unverändert – dort heißt also nichts neu.
- Jede Änderung an `custom_components/` bekommt eine neue Versionsnummer `x.y.z`: Fehlerbehebung → z, neue Funktion → y, große Umstellung → x.
- Die Nummer steht an diesen Stellen und muss überall gleich sein:
  - `custom_components/portainer_updates/manifest.json` („version“)
  - `custom_components/portainer_updates/const.py` (`VERSION`)
  - `custom_components/portainer_updates/frontend/portainer-updates-karte.js` (`VERSION`)
- Nach dem Push auf `main` legt die Action „Release“ (`.github/workflows/release.yml`) Tag und GitHub-Release mit dieser Nummer an (ohne „v“, z. B. `1.4.0`). Die Commit-Texte seit dem letzten Release werden zu den Release-Notes, die Home Assistant im Update-Dialog zeigt – deshalb als Betreff „x.y.z: Was ist neu“ und darunter kurz auf Deutsch, was sich ändert.
- Ohne neue Nummer gibt es kein Release, und der Marketplace in Home Assistant bietet kein Update an; die Action schlägt dann fehl. Tags und Releases nicht von Hand anlegen oder verschieben.
- Schlägt in „Prüfen“ nur die Marketplace-Prüfung fehl („invalid 'hacs.json'“), ohne dass `hacs.json` geändert wurde: den Job erneut ausführen (`gh run rerun <id> --failed`) – am 28.12.2026 war das ein Aussetzer.
- In Home Assistant installieren: warten, bis GitHub das Release in der Liste zeigt (`gh api repos/bryce2071/peBs-ha-portainer-updates/releases --jq '.[0].tag_name'` ergibt `x.y.z`; das dauert manchmal einige Minuten, vorher sieht es der Marketplace nicht), dann im Marketplace `update_information` und `download` für dieses Repo. Den Neustart nie selbst auslösen, sondern in die Neustart-Zentrale eintragen (`pebs_logs_auswertung.neustart`: vor der Installation `aktion: arbeite`, danach `aktion: wunsch`; Regel seit 29.12.2026).

## Erklärungen in der Karte

- Jede neue oder geänderte Funktion auch in den zugeklappten Erklärungen der Karte beschreiben – „Wichtig zu wissen“ (`_hilfeAllgemein`), „So funktioniert's“ zum Update (`_hilfeUpdate`) und „Läuft alles? – prüfen und starten“ (`_hilfeLaeuft`) –, damit man sie später nachlesen kann.
- Auf jeder beteiligten Seite: Nutzt eine Funktion eine andere peBs-Integration, auch dort in deren Karte erklären.
- Baustein `_hilfe(key, titel, punkte, nachsatz)`: `<details class="pebs-hilfe" data-hilfe="…">`, leere Punkte fallen weg; Aufgeklapptes bleibt beim Neuzeichnen offen (`_hilfeOffen`). Eingebaut am 7.12.2026 (1.7.0). Die Erklärungen stehen im Bereich `this._hilfen` (angelegt in `_aufbauen()`).

## Position halten (gemeinsamer Baustein)

- `PebsPosition` steht vor den übrigen gemeinsamen Bausteinen und ist in allen peBs-Karten gleich (zuletzt aus peBs
  Einkäufe, Stand 28.12.2026) – Änderungen in allen Karten mitziehen. Eingebunden mit `PebsPosition.anbinden(this.shadowRoot)`
  direkt nach `attachShadow`: Was angetippt wurde, bleibt beim Neuzeichnen an seiner Stelle (verschwindet es, rückt das
  Nächste nach); ohne Tippen bleibt stehen, was oben im Bild ist. Eigenes Rollen, Mausrad, Tasten und eine Größenänderung
  des Bildes (Handy-Tastatur) beenden den Halt.
- Von selbst rollt die Karte nur über `PebsPosition.zeigen(el)`: nur so weit, dass der Anfang zu sehen ist
  (`{ ganz: true }`: das ganze Element, wenn es passt) – kein `scrollIntoView` mit `block: "start"`/`"center"`, nie von
  selbst ganz nach oben. `{ oben: true }` nur für Sprünge aus einer anderen Karte (Link mit Parameter).
- `PebsPosition` ab 1.16.1: fängt `wurzel.innerHTML = …` ab und hält die Höhe der Karte, bis die neue `ha-card` ihren
  Inhalt zeigt (Lit zeichnet erst im nächsten Microtask – vorher rollte die Seite beim Tippen ganz nach oben); beim
  Tippen gelten zuerst Elemente mit `data-…`/`id`, dann erst Klassen. Gleich in allen peBs-Karten (seit 24.12.2026).
- `PebsPosition` ab 1.20.1 (28.12.2026) wieder gleich wie in allen peBs-Karten (aus peBs Einkäufe): kennt „Weitere zeigen“-Knöpfe: Mit dem Attribut `data-pebs-weiter` am Knopf (bei Umschaltern nur zugeklappt) hält er fest, was über dem Knopf steht, und neue Zeilen wachsen nach unten.

## ✕ zum Leeren (ab 1.20.0, gemeinsamer Baustein)

- Wunsch des Nutzers (8.12.2026): in jedem Eingabe- und Suchfeld ein ✕ zum Löschen des Eingetippten; hier
  nachgerüstet am 28.12.2026 (sein „Ja“ vom 27.12.2026) – einziges Eingabefeld der Karte ist das Textfeld von
  „Claude fragen“ bzw. „Antworten“ (Baustein „Weitergeben“). `PebsLeeren` in
  `custom_components/portainer_updates/frontend/portainer-updates-karte.js` steht vor „Markieren und kopieren“ und ist in allen peBs-Karten mit Eingabefeldern gleich (am
  8.12.2026 in 14 Repos eingebaut, am 28.12.2026 in Portainer-Updates, Warmwasser, Leasingrechner, Diabetes-Live
  und Diabetes-Auswertung) – Änderungen in allen Karten mitziehen; für neue Karten unverändert aus einer
  bestehenden nehmen.
  Eingebunden mit `PebsLeeren.anbinden(this.shadowRoot)` direkt nach `new PebsMarkieren(…)`. Neue Felder brauchen nichts: Der Baustein kennzeichnet sie selbst (MutationObserver, Attribut `data-pebs-x`).
- Verhalten: Steht etwas im Feld, zeigt es rechts ein ✕ – in Suchfeldern immer (`type="search"` oder „such“, „search“,
  „filter“ in Name, Klasse, Platzhalter bzw. `data-*` → `data-pebs-x="suche"`), in anderen Feldern nur mit Fokus, am
  Rechner auch beim Darüberfahren. Schmale Felder (unter 110 px, `data-pebs-x-eng`) bekommen ein kleineres ✕,
  mehrzeilige eins oben rechts (links vom Rollbalken). Tipp aufs ✕: Feld leer, `input` sofort, `change` beim Verlassen
  des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt war; ein nicht ausgewähltes Suchfeld bekommt dabei
  keinen Fokus (am Handy geht keine Tastatur auf). Strg+Z gleich danach holt den Text zurück.
- Technik: Das ✕ ist ein Hintergrundbild im Feld (kein zusätzliches Element, das Layout bleibt); der Tipp in seinen
  Bereich wird in der Capture-Phase der Wurzel abgefangen (`pointerdown`, `mousedown`, `click`). Felder ohne Platzhalter
  bekommen `placeholder=" "`, damit `:placeholder-shown` „leer“ erkennt.
- Neu im Baustein (28.12.2026): Kommt kein `pointerdown` an, prüft `mousedown` den Tipp.
  Grund: Am Handy schluckt der Griff zum Vergrößern eines Textfelds (unten rechts, für Finger rund 30 px groß)
  die Berührung; bei niedrigen Textfeldern (etwa 2 Zeilen ohne `min-height`) liegt das ✕ darin, nur
  `mousedown` und `click` kommen an. Das Textfeld von „Claude fragen“ (`min-height:54px`) war nicht betroffen.
  Seit 28.12.2026 in allen peBs-Karten mit dem Baustein.
- Ohne ✕ bleiben Datum und Uhrzeit, Haken, Schieber und Dateiauswahl, schreibgeschützte Felder und Felder mit
  `data-pebs-x="aus"` – für Felder mit eigenem Knopf zum Leeren (hier keins).
- Erklärt zugeklappt unter „Wichtig zu wissen“ (Punkt „✕ zum Leeren“).

## peBs-Verbund (ab 1.16.0)

- Zentrale im peBs Assistenten (ab 1.69.0, Beschreibung dort in `docs/verbund.md`). Keine eigenen Einträge, kein
  `verbund_suchen`. `logik.wg_schluessel` = `PebsWeitergeben.schluessel` der Karte (Quelle `VERBUND_QUELLE` =
  `HERKUNFT`), `logik.verbund_meldung`: id wie in „Weitergeben“ unter „Vor dem Update prüfen“
  (`pruefen:<Entität des Updates>:<neue Version>` – ändert sich die id in der Karte, hier mitziehen).
  `update.AppUpdate._handle_coordinator_update` merkt die Version, auf die das Update wartet (`_vb_wartet`); ist genau
  sie installiert (`logik.installiert_jetzt`), ruft es `kern.verbund_melden` → `pebs_assistent.verbund_status` (Stand
  erledigt): Die Zentrale hakt Aufgaben in peBs Familienaufgaben ab und legt Claude-Fragen ab. Nach einem Neustart
  zählt erst die nächste wartende Version. Erklärung in der Hilfe zum Update-Ablauf. Test:
  `test_verbund_meldet_installierte_version`.

## Startzeit und Uhr beim Update (ab 1.17.0)

- Wunsch des Nutzers (25.12.2026): oben sehen, seit wann ein Update läuft und ob es über das 15-Minuten-Limit kommt.
- Das Limit gilt nur für den Schritt „warten“ (Warten, bis alles läuft), nicht ab dem Start des Updates: 15 Minuten,
  Portainer selbst 10 (`start_zeit_s`). `_frist_setzen` schreibt `lauf["frist"]` = `{seit, bis, minuten}`, sonst ist es
  `None`. Vor `_setzen("warten", "laeuft")` aufrufen, damit die Karte die Frist gleich mitbekommt. Abgebrochen wird nach
  der Uhr (`bis`), nicht nach der Zahl der Versuche.
- Karte: Element `portainer-updates-laufzeit` (`PortainerUpdatesLaufzeit`) zählt selbst jede Sekunde, solange
  `lauf.ende` fehlt. Kurz als Abzeichen in der Überschrift der App (nur während eines Updates), ausführlich mit Attribut
  `lang-form` über dem Balken; nach dem Ende dort Startzeit und Dauer. Restzeit aus `lauf.frist`, bei einer Rückfrage
  aus `lauf.frage.bis`; ab 3 Minuten orange, abgelaufen rot.
- Erklärung in `_hilfeUpdate`. Test: `test_frist_beim_warten_gilt_nach_der_uhr`.

## Läuft alles? – prüfen und starten (ab 1.11.0)

- Wunsch des Nutzers (12.12.2026): prüfen, ob Portainer und alle Stacks/Container laufen; ein Start-Knopf; selbst
  starten nach 10–15 Minuten Ausfall; oben im Tab der Erfolg und die Zahl der nicht gestarteten. Anlass: Nach einem
  Neustart der NAS blieben Container mit der Neustart-Regel `on-failure` aus (siehe „Neustart-Regel umstellen“).
- Eigener Coordinator `ZustandKern` (Takt `ZUSTAND_TAKT_S` = 60 s, getrennt vom Versions-Abgleich): `/api/endpoints`
  mit `excludeSnapshots=true` (leicht), `/api/stacks`, Container je Umgebung. Einheiten wie die Apps aus `apps_bilden`
  (`logik.einheiten_bilden`), dazu in Portainer gestoppte Stacks (Status 2). `einheit_bewerten`: `laeuft`, `beendet`,
  `teilweise`, `gestoppt`, `startet_neu`; sauber beendete einmalige Aufgaben (nicht Haupt-Container, nicht Datenbank
  oder Helfer, die App läuft) zählen nicht; Hilfs-Container (`HILFS_LABELS`) nie.
- Starten (`async_starten`, Dienst `starten`, Knopf „Gestoppte starten“): Datenbank, Redis & Co. zuerst, die App
  zuletzt; gestoppte Stacks über `/api/stacks/{id}/start`; danach bis `START_PRUEFEN_S` (90 s) prüfen, frühestens nach
  `START_MINDESTENS_S` (15 s) gilt es als gelaufen. Ergebnis `letzter_start` im Store (`portainer_updates.zustand`),
  `START_ANZEIGEN_H` (24 h) oben in der Karte, mit ✕ wegzuklicken; Ereignis `EREIGNIS_GESTARTET`.
- Selbst starten (`_selbst_starten`): nach `selbst_starten_minuten` (Standard 15, 0 = nie), höchstens
  `SELBST_STARTEN_VERSUCHE` (3) je Ausfall; vorbei ist ein Ausfall erst, wenn die App max(10, Minuten) lief. Nicht bei
  in Portainer gestoppten Stacks, nicht während eines Updates oder Starts, nicht mit Schalter „Automatisch starten“ aus
  (Store) und nicht bei „Darf gestoppt sein“ (`APP_GESTOPPT_OK`, Optionen je App).
- Portainer antwortet nicht: erst nach `WEG_NACH_FEHLSCHLAEGEN` (2) Fehlschlägen in Folge. Mit DSM-Zugang startet
  `_portainer_starten` den Portainer-Container über den Container Manager (`DsmApi.docker_starten`). Lehnt die DSM die
  Anmeldung ab, `_dsm_gesperrt` – kein neuer Versuch von selbst (die DSM sperrt nach 5 Fehlversuchen aus), erst nach
  neuer Anmeldung in den Optionen oder per Knopf.
- Last klein halten: Neustart-Regel je Container-ID nur einmal per inspect (höchstens `NEUSTART_REGEL_JE_ABFRAGE` = 20 je
  Prüfung); Listen-Attribute des Sensors stehen in `_unrecorded_attributes` (kein Recorder-Rauschen im Minutentakt).
- Gerät „peBs Portainer-Updates“ (`identifiers` `(DOMAIN, "zustand")`, bleibt beim Aufräumen): Portainer erreichbar,
  Nicht gestartet (Zahl, Attribute für die Karte), Gestoppte starten, Automatisch starten. Karte: Block oben
  (`_laeuftSetzen`), rote Zahl im Tab-Titel (`nichtGestartet`, ausschaltbar mit `gestoppte_im_tab: false`).
- Tests: `tests/test_zustand.py`.

## Neustart-Regel umstellen (ab 1.13.0)

- Warnung oben, wenn ein Container weder `always` noch `unless-stopped` hat (`logik.ohne_neustart`; einmalige Aufgaben
  ausgenommen). „Umstellen“ je App bzw. „Alle umstellen“ mit Rückfrage (`_regelKnopf`, `_regelRueckfrage`), Dienst
  `neustart_regel` (entity_id/app_id/warten). Beim Nutzer am 12.12.2026 für drei Stacks gemacht.
- Stacks (`_regel_stack`): `logik.neustart_regel_setzen` ändert die Stack-Datei Zeile für Zeile (Kommentare,
  Reihenfolge und Zeilenenden bleiben): vorhandenes `restart:` ersetzen, fehlendes direkt unter dem Dienstnamen
  ergänzen, `always`/`unless-stopped` lassen. Gegenprüfung mit PyYAML: außer `restart` darf sich nichts ändern. Bricht
  ab (Datei bleibt unverändert) bei Tabs, Kurzschreibweise, Anker am Dienst, Wert in der nächsten Zeile und bei
  `deploy: restart_policy` – das geht in Docker Compose vor (`condition: any` = `always` passt). Git-Stacks und Stacks,
  die Portainer nicht verwaltet (`regel_umstellbar`), nicht.
- Bereitstellen wie „Update the stack“: dieselbe `Env`, `pullImage: false`, `prune: false`. Portainer 2.45 legt die
  Container im Hintergrund neu an → `_warten_auf_neu` wartet bis `REGEL_NEU_ANLEGEN_S` (8 Minuten), bis die Container mit
  der alten Regel ersetzt sind, dann `_regel_pruefen` (bis 90 s). Meldet Docker noch die alte Regel (Compose hat den
  Container behalten, oder die Datei legt es woanders fest), `_regel_direkt` = `docker update` am Container
  (`PortainerApi.container_regel_setzen`; 404 = gerade ersetzt, kein Fehler). Je App `bericht` (`logik.regel_bericht`:
  geänderte Dienste, neu angelegte Container), Ergebnis oben wie beim Starten (`aktion: "regel"`, `logik.regel_meldung`),
  kein Ereignis.
- Einzelne Container (keine Stacks): gleich `docker update`, sie laufen weiter.
- Nicht gleichzeitig: während eines Starts oder Umstellens kein Update und umgekehrt (`beschaeftigt`).
- Tests: `tests/test_neustart_regel.py`.

## Während eines Updates nicht mitzählen (ab 1.19.0)

- Wunsch des Nutzers (27.12.2026): Während eines Updates ist die App absichtlich gestoppt – keine rote Zahl dafür.
- `ZustandKern._im_update()` = `kern._laufende_apps()` (Status „laeuft“ oder „wartet“ – auch während einer offenen
  Rückfrage). Solche Apps bekommen `update_laeuft: True`, zählen nicht in `nicht_gestartet` und stehen im Sensor unter
  `im_update` statt `nicht_laufend`. `_ausfaelle_nachfuehren` löscht ihren Ausfall – endet das Update und die App läuft
  nicht, beginnt die Ausfallzeit (15 Minuten) erst dann. Selbst starten ruht während jedes Updates ohnehin
  (`installation_laeuft`).
- Gleich neu zählen: `kern_geaendert` hängt als Listener am `PortainerUpdatesKern` (in `__init__.py`) und
  veröffentlicht, sobald sich die Menge der Apps im Update ändert (`_update_stand`, gesetzt in `_daten`).
- Portainer selbst (`kern._portainer_aktualisiert_sich`): „antwortet nicht“ gilt nicht als Ausfall (`_portainer_weg`
  bleibt leer, auch `_erster_fehlschlag`), Datenfeld bzw. Attribut `portainer_update`; die Karte zeigt „Portainer wird
  aktualisiert“, kein „!“ im Tab-Titel (`nichtGestartet`), kein Knopf „Portainer starten“.
- Hilfe: Punkt „Während eines Updates (neu in 1.19)“ in `_hilfeLaeuft`. Tests: `test_app_im_update_zaehlt_nicht`,
  `test_update_beginnt_gleich_neu_gezaehlt`, `test_portainer_update_ist_kein_ausfall`.

## Dubletten (Regel für alle peBs-Integrationen, festgelegt am 27.12.2026)

- Wunsch des Nutzers: Vor jedem automatischen Anlegen oder Übernehmen prüfen, ob es das schon gibt.
  - Sicher doppelt: das neue Exemplar von selbst weg, das ältere bleibt mit allem, was daran hängt. Nur eine Meldung
    „… war eine Dublette“ – keine Aufgabe, zählt nirgends mit –, mit „Zurückholen“, wo es geht.
  - Unsicher: eine Frage „Ist das doppelt?“ mit Ja und Nein und beiden Dokumenten bzw. Einträgen direkt darunter
    (nebeneinander, am Handy untereinander). Nur dann eine Aufgabe.
  - Anderes Datum, anderer Betrag, andere Nummer oder eine andere Person im Haushalt: kein Doppel, keine Frage.
- Dokumente (Paperless, Synology Drive) prüft und löscht nur peBs Assistent; hier geht es um die eigenen Einträge.
  Vorbild: Repo peBs-ha-assistent, `dubletten_logik.py`, `dubletten.py`, in der Karte `_dublettenHtml` und
  `_dubletteFrageHtml` (dort in der CLAUDE.md: „Dubletten ab“).
- Diese Regel ist hier nur festgehalten. Was es in dieser Integration schon gegen Doppeltes gibt, steht oben; bei der
  nächsten passenden Änderung angleichen. Verlangt eine Regel oben ausdrücklich ein OK vor dem Löschen, vorher fragen.

## Home-Assistant-Schnittstellen

- **Geräte entfernen:** `registry.async_remove_device(id)`; `remove_config_entry_id` entfällt mit Home Assistant 2027.8.

## „Antworten“ im Baustein „Weitergeben“ (gemeinsamer Baustein, ab 1.15.0)

- Wunsch des Nutzers (20.12.2026): direkt unter Claudes Antwort antworten können, ohne woandershin zu springen.
- Unter der letzten beantworteten Rückfrage aus „Claude fragen“ steht „Antworten“ – das Feld öffnet sich genau dort
  (`fragenFormular(karte, k, auf)`), gesendet über `pebs_assistent.frage` mit `antwort_auf`; Claude sieht dabei Frage
  und Antwort davor. Erklärung zugeklappt in der Hilfe („Claude antworten (neu in 1.15)“). Abhaken durch Claude
  (`erledigen` → `<domain>.eintrag_erledigt`, peBs Assistent ab 1.68.0) gibt diese Karte nicht mit – ohne ändert sich
  nichts. Den Baustein in allen peBs-Karten gleich halten (Vorlage: eine aktuelle Karte, z. B. peBs Kontoauszüge).

## Fragen an Claude als orange Zahl (ab 1.18.0, Regel für alle peBs-Karten mit „Claude fragen“)

- Wunsch des Nutzers (27.12.2026): Alles, was er in Home Assistant in ein Claude-Feld eingibt, bekommt eine orange Zahl
  und zählt in jedem Bereich mit, wo das geht – vom Absenden, bis die Antwort gesehen ist.
- Der Baustein „Weitergeben“ (gleich in allen peBs-Karten, Stand peBs Assistent 1.97.0) schickt beim Fragen den Reiter
  mit (`pebsReiter()` der Karte) und hat die Helfer `claudeAnzahl` (je Eintrag, Schlüssel wie bei
  `PebsWeitergeben.knoepfe`), `claudeJeReiter` (Fragen ohne oder mit unbekanntem Reiter zählen beim angegebenen Reiter,
  so ergeben die Reiter zusammen alle Fragen der Karte), `claudeZahl` (orange mit Sprechblase, `.pebs-claude-zahl`) und
  `claudeNeu` (in `set hass`: neu zeichnen, wenn sich die Zahlen ändern). Daten: `sensor.pebs_assistent_in_arbeit`,
  Attribute `claude_schluessel` und `claude_reiter`. peBs Menü-Zahlen färbt die Zahl grau, wenn „Fragen an Claude“ der
  Karte nicht mitzählt.
- Hier: keine Reiter – Zahl an der Überschrift „Vor dem Update prüfen“ einer App (`pruefen:<entity_id>:<latest_version>`, in `_inhalt`; die Anzahl steht in der Signatur des Inhalts, damit er neu gezeichnet wird, wenn sie sich ändert) und am Knopf „Claude fragen“ (peBs Menü-Zahlen). Hilfe: Punkt in „Wichtig zu wissen“.
- Neue Einträge mit „Claude fragen“ bekommen die Zahl ebenso, neue Bereiche die Summe ihrer Einträge.

## Befund: Immich-Datenbank auf Postgres 19 (von Hand, 27.12.2026)

- Anlass: Immich v4 empfiehlt Postgres 19 (noch keine Pflicht; ab Immich v5 gelten Versionen unter 18 als veraltet).
  Die Integration zeigte beim Begleiter `immich_postgres` `hauptversion: 14`, `neue_hauptversion: null` – diesen Umzug
  erkennt sie nicht. Wichtig für den geplanten Datenbank-Umzug als eigenen Schritt (Wunsch des Nutzers: erst sperren).
- Ablauf im Stack „immich“ (id 44): Image vorab gezogen, Server und Datenbank gestoppt, Kopie des gestoppten
  Datenbank-Ordners per Hilfscontainer (`cp -a`, `docker/immich-app/postgres-vor-pg19-2026-12-27`), dann nur die
  Image-Zeile auf `ghcr.io/immich-app/postgres:19-vectorchord1.5.0-upgrade` geändert – Mount `/var/lib/postgresql/data`
  bleibt, kein `user:`. Das `-upgrade`-Image macht beim Start `pg_upgrade` nach `$PGDATA/19` und legt den alten Cluster
  nach `$PGDATA/14.bak`; vchord und pgvecto.rs löscht es vorher, Immich baut `clip_index`/`face_index` beim Start neu.
  Danach empfiehlt das Image im Log dasselbe Tag ohne `-upgrade` – gleich danach umgestellt (Image vorab gezogen, nur
  die Image-Zeile geändert): Neu angelegt wurde nur der Datenbank-Container, der Server lief durch, kein Fehler.
- Abgeschlossen am 28.12.2026: erst die nächtliche Immich-Sicherung (01:30) geprüft, dann `14.bak`, die Kopie und die
  beiden alten Images gelöscht (gut 2 GB). Die Sicherungen liegen in `/data/backups` des Servers (NAS:
  `immich/backups`); der Name nennt die Postgres-Version (`immich-db-backup-<Zeit>-v4.0.1-pg19.0.sql.gz`). Geprüft mit
  `gzip -t` und „Dumped from database version …“ in der Datei – so auch vor einem künftigen automatischen Umzug.
- DS220+: `copy_file_range` geht nicht („not supported on this host/filesystem“); das Image (Build vom 18.12.2026)
  wechselt von selbst auf `--copy`. Ältere Builds brachen auf Synology-Geräten ab (Immich-Issue 34227).
- Vorher prüfen, ob in einer Datenbank noch die Erweiterung `vectors` (pgvecto.rs) installiert ist – dann bricht
  `pg_upgrade` ab (Immich-Issue 34216). `vectors.so` in `shared_preload_libraries` allein stört nicht; das kommt aus
  `/etc/postgresql/postgresql.conf` des alten Images.
- Healthcheck des Postgres-Images: Intervall und Startzeit je 300 s – „starting“ ist die ersten 5 Minuten normal.

## Portainer 2.45 und Synology: Stolpersteine beim Stack-Update (27.12.2026)

- `PUT /api/stacks/{id}?endpointId=…` antwortet sofort mit 200, das Deploy läuft im Hintergrund. Das Ergebnis steht in
  `DeploymentStatus` des Stacks (beobachtet: 3 = läuft, 4 = fehlgeschlagen mit `Message`, danach `Status` 1 = aktiv).
  Schlägt es fehl, behält Portainer die alte Stack-Datei – Container können trotzdem schon neu angelegt sein („created“).
  `installation.py` wertet `DeploymentStatus` bisher nicht aus; bei der nächsten Änderung am Update-Ablauf prüfen, ob ein
  fehlgeschlagenes Deploy sofort erkannt wird.
- Docker auf der Synology legt fehlende Bind-Mount-Ordner nicht selbst an („Bind mount failed: '…' does not exist“).
  Neue Ordner vorher anlegen, z. B. mit einem kurzen Hilfscontainer (`mkdir -p`) auf den Elternordner.
- Docker-`exec` mit Ausgabe hing über den Portainer-Proxy; ging: `exec` mit `Detach: true`, Ausgabe in eine Datei, dann
  über `GET …/containers/{id}/archive?path=…` als tar lesen. Container-Logs ohne TTY haben je Block 8 Byte Kopf.

## Veröffentlichung: Lizenz, Haftungsausschluss, keine echten Daten

Das Repo ist öffentlich. Seit 6.12.2026 gilt (so für alle peBs-Repos festgelegt):

- Lizenz MIT (Datei `LICENSE`). Die README endet mit dem Abschnitt „Haftungsausschluss“ (privates Hobbyprojekt,
  kostenlos und ohne Gewähr, Nutzung auf eigene Gefahr, darunter eine englische Zeile) – beim Überarbeiten der
  README stehen lassen.
- Tests, Beispiele und Kommentare nur mit erfundenen Namen und Orten (z. B. „Musterstadt“): keine echten Namen,
  Adressen, Koordinaten, Kennzeichen, Vertrags- oder Versichertennummern, Zugangsdaten oder Messwerte.

## Fragezeichen und Zahnrad (ab 1.21.0, gemeinsamer Baustein `PebsLeiste`)

- Regel des Nutzers für alle peBs-Karten (30.12.2026, Muster: peBs FRITZ!Box-Infos 1.14.0): Erklärungen stehen nur hinter
  einem Fragezeichen, Einstellungen nur hinter einem Zahnrad – beide rechts außen in einer schmalen Zeile über der Karte.
  Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten). Der Bereich geht direkt darunter auf: Erklärungen grün
  umrandet, Einstellungen blau (`#1976d2`), Kopf- und Fußzeile in der Rahmenfarbe mit Pfeil nach oben, beide schließen auf
  ganzer Breite. Abschnitte der Erklärungen als kräftige Balken: „Zu den Einstellungen“ (nur solange sie offen sind),
  „Zum Reiter …“ (nur der gerade offene Reiter – nicht überall dieselbe Hilfe), „Allgemein“.
- Baustein `PebsLeiste` (Block „Fragezeichen und Zahnrad (gleich in allen peBs-Karten)“, Vorlage: peBs-ha-update-ueberwachung (ab 1.3.0)) –
  unverändert übernehmen. Er hält Zeile und Bereiche in einem eigenen Knoten (`#pl`) und setzt ihn nach jedem Zeichnen an
  den Anfang des Schattenbaums: `PebsLeiste.zeichnen(this, { hilfe, einst, einstHilfe, geaendert, neu })` direkt nach
  dem Zeichnen, vor dem Anbinden der Klicks. Offen/zu: `PebsLeiste.offen(karte, name)`, `PebsLeiste.oeffnen(…)`.
- peBs Menü-Zahlen (ab 2.14.0): `pebsEinstellungenPlatz()` gibt `PebsLeiste.platz(this)` zurück – bei offenen
  Einstellungen `#pl-mz`, sonst `null`. Dort stehen die Schalter „Im Menü mitzählen“; Menü-Zahlen zeigt für die Karte kein
  eigenes Zahnrad mehr. Hat die Karte keine eigenen Einstellungen, zeigt sie das Zahnrad nur, wenn Menü-Zahlen nachfragt.
- In dieser Karte:
  - Keine eigenen Einstellungen in der Karte (die stehen im Karten-Editor): nur das Fragezeichen.
  - `_aufbauen` ruft `PebsLeiste.zeichnen` ohne `neu` auf; Abschnitte: „Zu dieser Karte“ (`_hilfeLaeuft`, `_hilfeUpdate`) und „Allgemein“. Den Block `.hilfen` über der Liste gibt es nicht mehr.
- Auf- und Zuklappen: gemeinsamer Baustein `PebsKlappen` (unverändert aus peBs News 1.10.0), eingebunden mit
  `PebsKlappen.anbinden(shadowRoot)` – Doppelpfeil rechts an jeder aufklappbaren Zeile, ganze Zeile antippbar, Zeile
  „Zuklappen“ am Ende; ausnehmen mit `data-pebs-klapp="aus"`. Keine eigene `summary::after`-Gestaltung in der Karte.
- Neue Erklärungen weiter mit `_hilfe(…)` im betroffenen Reiter schreiben – sie landen von selbst hinter dem Fragezeichen.
  Nicht wieder unten in den Reiter oder als eigenen Reiter „Hilfe“/„Einstellungen“ bauen.
- Geprüft am 30.12.2026 im Test-Browser (echtes Chrome mit nachgebautem Home Assistant: Fragezeichen, Reiterwechsel,
  Zuklappen, Platz für Menü-Zahlen übersteht das Neuzeichnen); im echten Home Assistant vom Nutzer noch nicht angesehen.

### Zeilenfarben, Version in der Kopfzeile (ab 1.21.1, Baustein `PebsLeiste` wie in peBs-ha-youtube 1.26.5)

- Aufklappbare Zeilen im grünen und blauen Bereich hinterlegt (`--pl-zeile` grau, `--pl-zeile-offen` hellgrün/hellblau, oben und „Zuklappen“ unten) und schmaler.
- Im blauen Bereich keine Trennlinien (`section`, `hr`) und kein Leerraum vor den Überschriften-Balken.
- Versionsnummer rechts in der Kopfzeile: Getter `pebsVersion` der Karte (oder `version` an `PebsLeiste.zeichnen`); eigene Versionszeilen in Erklärungen/Einstellungen entfernt.

## Volle Breite

Regel des Nutzers (30.12.2026) für alle peBs-Karten: Die Karte nutzt immer die ganze Breite, passend zum Gerät. Keine feste
Höchstbreite (`max-width` in Pixeln) und kein `margin: 0 auto` am äußeren Rahmen (`:host`, `ha-card`, äußerster Behälter); begrenzt
werden dürfen nur Teile im Inneren. Steht eine Karte allein auf einer Ansicht, gehört sie in eine Ansicht vom Typ `panel`.

## App-Überschrift auf ganzer Breite (ab 1.22.0)

- Regel des Nutzers für alle peBs-Karten. Die Überschrift ist die eingebaute Überschriften-Karte von Home Assistant; ein eigener
  Klick-Hörer an `b.kopf` ruft `_umschalten(id)`, außer der Tipp traf ein Abzeichen (`hui-heading-badge`, `.badges`) – der Doppelpfeil
  dort behält seine eigene Aktion, sonst klappte es doppelt. Kein `tap_action` an der Überschrift: Home Assistant zeichnet dann
  einen zusätzlichen Pfeil.
- `b.fuss` = Zeile „Zuklappen“ (Stil `.pebs-klapp-fuss` aus `PebsKlappen`). Sie fehlt, solange ein Update läuft oder eine Rückfrage
  offen ist, weil der Bereich dann offen bleibt (`_istOffen`). Eigene Pfeile links an `details.notizen` und `neustart-warum` sind weg.
