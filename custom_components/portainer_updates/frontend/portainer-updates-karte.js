/*
 * peBs Portainer-Updates – Karte für den Tab „App-Updates“.
 *
 * Findet alle Update-Entitäten der Integration von selbst (neue Stacks erscheinen ohne Änderung am Dashboard) und zeigt
 * je App einen Aufklapp-Bereich untereinander – wie der peBs Aufklapp-Bereich: Überschrift mit Doppelpfeil rechts.
 * Aufgeklappt nur, wenn eine neuere Version da ist als die installierte; die Update-Hinweise stehen immer drin.
 * Release-Notes: die der installierten Version immer, die der neuen nur, solange sie nicht installiert ist – jeweils
 * in einem Kasten mit dünnem Rahmen und eigenem Scrollbalken rechts.
 * Wer einen Bereich von Hand auf- oder zuklappt, behält das auf diesem Gerät – bis die nächste Version erscheint.
 * Der Status steht als Farbfläche da – an jeder App und vorne in der Zeile oben: grün = aktuell,
 * blau = Update verfügbar, magenta = neue Hauptversion (z. B. 3.x → 4.0).
 *
 * Installieren: Knopf „Update starten“ (bzw. „Feste Version eintragen“) mit Rückfrage direkt im Bereich – Snapshot ja/nein,
 * bei neuer Hauptversion oder unklaren Anforderungen an Datenbank & Co. ein Haken zum Bestätigen. Während des Updates
 * zeigt der Bereich einen Fortschrittsbalken und die Schritte; der laufende Schritt blinkt, bis er erledigt ist.
 * Begleiter: klare Aussage, ob Datenbank, Redis & Co. für die neue Version aktualisiert werden müssen – Redis & Co.
 * stellt das Update mit um, eine Datenbank sperrt es („Datenbank zuerst“, bewusst übergehen möglich).
 * Geht der Snapshot nicht, hält das Update an: Grund, „Update abbrechen“ oder „Ohne Snapshot fortsetzen“.
 * Updates starten nur hier: Im Update-Dialog von Home Assistant gibt es kein „Installieren“, dafür oben einen Link
 * hierher – die Karte meldet dafür einmal je Aufruf, auf welcher Seite sie steht.
 * Anzahl im Tab-Titel: Gibt es neue Versionen, steht ihre Zahl als Farbfläche hinter dem Titel des Tabs, auf dem die
 * Karte liegt (blau, magenta mit neuer Hauptversion) – auch, solange ein anderer Tab offen ist.
 * Läuft alles? (oben): Antwortet Portainer, laufen alle Stacks und Container? „Alles läuft“ (grün) oder wie viele
 * nicht gestartet sind (rot, mit Grund, „Starten“ je App und „Alle starten“) – die Zahl steht rot auch im Tab-Titel
 * („!“, wenn Portainer nicht antwortet). Darüber, ob das letzte Starten geklappt hat (von Hand oder selbst, 24 Stunden,
 * wegklickbar), und der Schalter „Automatisch starten“. In den App-Bereichen steht der aktuelle Stand samt „Starten“.
 * Neustart-Regel: Apps, deren Container Docker nach einem Neustart der NAS nicht von selbst startet (Regel nicht
 * „always“/„unless-stopped“), stehen oben als Warnung (aufklappbar, mit Abhilfe) und im App-Bereich.
 *
 * type: custom:portainer-updates-karte
 * titel: App-Updates            # optional
 * icon: mdi:package-up          # optional
 * stil: title                   # optional, title (groß) oder subtitle (klein) für die App-Überschriften
 * sortierung: updates_zuerst    # optional, updates_zuerst oder name
 * nur_updates: false            # optional, true = nur Apps mit neuer Version zeigen
 * anzahl_im_tab: true           # optional, false = keine Zahl der Updates im Tab-Titel
 * gestoppte_im_tab: true        # optional, false = keine Zahl nicht gestarteter Stacks/Container im Tab-Titel
 */
(() => {
  const TAG = "portainer-updates-karte";
  const EDITOR_TAG = "portainer-updates-karte-editor";
  const STATUS_TAG = "portainer-updates-status"; // Abzeichen in den App-Überschriften
  const LAUFZEIT_TAG = "portainer-updates-laufzeit"; // Startzeit und mitlaufende Uhr eines Updates
  const EINGEBAUTES_ABZEICHEN = "hui-entity-heading-badge"; // kommt mit der Überschriften-Karte von Home Assistant
  const VERSION = "1.22.0";
  const HERKUNFT = "peBs Portainer-Updates";
  if (customElements.get(TAG)) return;

  const MARKER = "portainer_updates";
  const ZUSTAND_MARKER = "portainer_updates_zustand"; // am Sensor „Nicht gestartet“ (Läuft alles?)
  const DIENST = ["portainer_updates", "pruefen"];
  const DIENST_INSTALLIEREN = ["portainer_updates", "installieren"];
  const DIENST_ANTWORTEN = ["portainer_updates", "antworten"];
  const DIENST_STARTEN = ["portainer_updates", "starten"];
  const DIENST_NEUSTART_REGEL = ["portainer_updates", "neustart_regel"];
  const SCHRITT_ICONS = {
    offen: "mdi:circle-outline",
    laeuft: "mdi:loading",
    fertig: "mdi:check-circle",
    uebersprungen: "mdi:minus-circle-outline",
    fehler: "mdi:close-circle",
  };
  const ICON_ZU = "mdi:chevron-double-down";
  const ICON_AUF = "mdi:chevron-double-up";
  const ICONS = {
    "paperless-ngx/paperless-ngx": "mdi:file-document-multiple-outline",
    "mealie-recipes/mealie": "mdi:silverware-fork-knife",
    "freika/dawarich": "mdi:map-marker-path",
    "freshrss/freshrss": "mdi:rss",
    "portainer/portainer": "mdi:docker",
    "immich-app/immich": "mdi:image-multiple-outline",
    "jellyfin/jellyfin": "mdi:filmstrip-box-multiple",
    "home-assistant/core": "mdi:home-assistant",
  };

  // Farbflächen für den Status (Abzeichen an jeder App, vorne in der Zeile oben und die Zahl im Tab-Titel)
  const FARBEN = {
    aktuell: "var(--success-color, #4caf50)",
    update: "var(--blue-color, #2196f3)",
    hauptversion: "#c026d3",
    gestoppt: "var(--error-color, #db4437)", // Läuft alles?: nicht gestartet bzw. Portainer antwortet nicht
  };
  const FLAECHEN = `
    .flaeche.aktuell { background: ${FARBEN.aktuell}; }
    .flaeche.update { background: ${FARBEN.update}; }
    .flaeche.hauptversion { background: ${FARBEN.hauptversion}; }
    .flaeche.gestoppt { background: ${FARBEN.gestoppt}; }
  `;

  // aktuell (grün), update (blau), hauptversion (magenta) – oder "" ohne Fläche (nicht erreichbar, unbekannt)
  function statusArt(st) {
    if (!st) return "";
    if (st.state === "off") return "aktuell";
    if (st.state === "on") return st.attributes.hauptversionssprung ? "hauptversion" : "update";
    return "";
  }

  // Update-Entitäten der Integration: über die Plattform im Entitäten-Register (auch wenn gerade nicht verfügbar),
  // sonst am Kennzeichen-Attribut. Neu gesucht wird nur, wenn sich das Register ändert.
  const _idsJeRegister = new WeakMap();
  function updateIds(hass) {
    const register = hass.entities;
    if (register && _idsJeRegister.has(register)) return _idsJeRegister.get(register);
    let ids = register
      ? Object.keys(register).filter((id) => id.startsWith("update.") && register[id].platform === MARKER)
      : [];
    if (!ids.length) {
      ids = Object.keys(hass.states || {}).filter((id) => {
        const st = hass.states[id];
        return id.startsWith("update.") && st.attributes && st.attributes[MARKER] === true;
      });
    }
    if (register) _idsJeRegister.set(register, ids);
    return ids;
  }

  // Läuft alles?: Sensor „Nicht gestartet“ (Zahl, Liste und Ergebnis des letzten Starts in den Attributen) – über das
  // Entitäten-Register, sonst am Kennzeichen-Attribut. Schalter „Automatisch starten“ entsprechend.
  const _zustandJeRegister = new WeakMap();
  function zustandIds(hass) {
    const register = hass.entities;
    if (register && _zustandJeRegister.has(register)) return _zustandJeRegister.get(register);
    const suchen = (domain, schluessel) =>
      register
        ? Object.keys(register).find(
            (id) => id.startsWith(`${domain}.`) && register[id].platform === MARKER && register[id].translation_key === schluessel
          ) || null
        : null;
    let sensor = suchen("sensor", "nicht_gestartet");
    if (!sensor) {
      sensor =
        Object.keys(hass.states || {}).find((id) => {
          const st = hass.states[id];
          return id.startsWith("sensor.") && st.attributes && st.attributes[ZUSTAND_MARKER] === true;
        }) || null;
    }
    const ids = { sensor, schalter: suchen("switch", "selbst_starten") };
    if (register) _zustandJeRegister.set(register, ids);
    return ids;
  }

  // Für den Tab-Titel: wie viele Apps laufen nicht – „!“, wenn Portainer nicht antwortet (nicht während seines
  // eigenen Updates); Apps mit laufendem Update zählt die Integration schon nicht mit
  function nichtGestartet(hass) {
    const { sensor } = zustandIds(hass);
    const st = sensor && hass.states[sensor];
    if (!st || !st.attributes || st.state === "unavailable") return { anzahl: 0, weg: false };
    if (st.attributes.portainer_erreichbar === false) {
      return st.attributes.portainer_update ? { anzahl: 0, weg: false } : { anzahl: 1, weg: true };
    }
    const n = Number(st.state);
    return { anzahl: Number.isFinite(n) && n > 0 ? n : 0, weg: false };
  }

  // Neustart-Regel lesbar: no → „keine“
  function regelText(regel) {
    return !regel || regel === "no" ? "keine Neustart-Regel" : regel;
  }

  // ["A"] → "A", ["A", "B"] → "A und B", ["A", "B", "C"] → "A, B und C"
  function namenListe(namen) {
    const liste = (namen || []).filter(Boolean).map(String);
    if (liste.length <= 1) return liste[0] || "";
    return `${liste.slice(0, -1).join(", ")} und ${liste[liste.length - 1]}`;
  }

  // „00:41 Uhr“ (heute) bzw. „11.12. 23:10 Uhr“
  function wann(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return `${uhr} Uhr`;
    return `${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${uhr} Uhr`;
  }

  const STYLE = `
    :host { display: block; }
    [hidden] { display: none !important; }
    .liste, .bereich { display: flex; flex-direction: column; gap: var(--row-gap, 8px); }
    .klapp-kopf { cursor: pointer; }
    .bereich > .pebs-klapp-fuss { margin: 0; }
    .liste { margin-top: var(--row-gap, 8px); }
    .zusammenfassung { color: var(--secondary-text-color); padding: 0 4px; }
    .zusammenfassung .flaeche { display: inline-block; white-space: nowrap; line-height: 20px; padding: 1px 8px;
      border-radius: 9999px; color: #fff; font-weight: 500; }
    ${FLAECHEN}
    .leer { color: var(--secondary-text-color); padding: 8px 4px; }
    .hilfen { margin-top: var(--row-gap, 8px); display: flex; flex-direction: column; gap: 6px; }
    details.pebs-hilfe { border: 1px dashed var(--divider-color); border-radius: 10px; padding: 6px 10px; }
    details.pebs-hilfe > summary { cursor: pointer; list-style: none; display: flex; gap: 6px; align-items: center; color: var(--primary-color); font-size: 0.92em; font-weight: 500; }
    details.pebs-hilfe > summary::-webkit-details-marker { display: none; }
    details.pebs-hilfe > summary ha-icon { --mdc-icon-size: 18px; flex: none; }
    details.pebs-hilfe .pebs-hilfe-pfeil { margin-left: auto; transition: transform .2s; }
    details.pebs-hilfe[open] .pebs-hilfe-pfeil { transform: rotate(180deg); }
    .pebs-hilfe-text { font-size: 0.9em; line-height: 1.45; padding-top: 6px; color: var(--primary-text-color); }
    .pebs-hilfe-text ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
    .pebs-hilfe-text li { margin: 0; }
    .pebs-hilfe-text p { margin: 6px 0 0; }
    .pebs-hilfe-text b { font-weight: 600; }
    ha-card.inhalt { padding: 12px 16px; display: flex; flex-direction: column; gap: 14px; }
    .versionen { display: grid; grid-template-columns: max-content max-content minmax(0, 1fr); gap: 4px 12px;
      align-items: baseline; }
    .label { color: var(--secondary-text-color); }
    .wert { font-weight: 500; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .wert.neu { color: var(--warning-color, #ff9800); }
    .neben { color: var(--secondary-text-color); overflow-wrap: anywhere; }
    a { color: var(--primary-color); }
    code { font-family: var(--ha-font-family-code, var(--code-font-family, monospace)); font-size: 0.92em;
      background: var(--secondary-background-color); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }
    .hinweis { display: flex; gap: 8px; align-items: flex-start; }
    .hinweis ha-icon { --mdc-icon-size: 20px; color: var(--warning-color, #ff9800); flex: none; }
    .hinweis.eigen ha-icon { color: var(--primary-color); }
    .hinweis.info ha-icon { color: var(--secondary-text-color); }
    .titel { font-weight: 500; margin-bottom: 4px; }
    ol, ul { margin: 0; padding-left: 22px; }
    li { margin: 3px 0; }
    .tipp { color: var(--secondary-text-color); margin-top: 6px; }
    details.notizen > summary { cursor: pointer; font-weight: 500; list-style: none; display: flex; gap: 6px;
      align-items: center; }
    details.notizen > summary::-webkit-details-marker { display: none; }
    .notizen-inhalt { max-height: 420px; overflow: auto; margin-top: 6px; padding-right: 4px; }
    .kasten { position: relative; margin-top: 6px; border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
      border-radius: 8px; }
    .kasten-scroll { max-height: min(420px, 60vh); overflow-y: auto; padding: 8px 22px 8px 12px; scrollbar-width: none; }
    .kasten-scroll::-webkit-scrollbar { display: none; }
    .kasten-text pre { white-space: pre-wrap; font: inherit; margin: 0; }
    .kasten-text ha-markdown { display: block; }
    .leiste { position: absolute; top: 6px; bottom: 6px; right: 6px; width: 6px; border-radius: 3px;
      background: var(--divider-color, rgba(0, 0, 0, 0.12)); touch-action: none; cursor: pointer; }
    .griff { position: absolute; top: 0; left: 0; right: 0; border-radius: 3px; background: var(--secondary-text-color);
      opacity: 0.75; touch-action: none; cursor: grab; }
    .griff::before { content: ""; position: absolute; inset: -4px -10px; }
    .griff.zieht { opacity: 1; cursor: grabbing; }
    .knoepfe { display: flex; flex-wrap: wrap; gap: 8px; }
    .knopf { font: inherit; color: var(--primary-color); background: none; border: 1px solid var(--divider-color);
      border-radius: 18px; padding: 6px 14px; cursor: pointer; text-decoration: none; display: inline-flex; gap: 6px;
      align-items: center; }
    .knopf:hover { background: var(--secondary-background-color); }
    .knopf ha-icon { --mdc-icon-size: 18px; }
    .knopf.haupt { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
    .knopf.haupt:hover { filter: brightness(1.08); background: var(--primary-color); }
    .knopf:disabled { opacity: 0.45; cursor: default; filter: none; }
    .klein { font-size: 0.9em; }
    .fehlertext { color: var(--error-color, #db4437); }
    .gut { color: var(--success-color, #4caf50); }
    .warnung { color: var(--warning-color, #ff9800); }

    /* Läuft alles? */
    .laeuft-block { display: flex; flex-direction: column; gap: 8px; padding: 0 4px; margin-bottom: 6px; }
    .laeuft-zeile { color: var(--secondary-text-color); line-height: 26px; }
    .laeuft-zeile .knopf.mini { vertical-align: middle; line-height: 20px; }
    .laeuft-zeile .flaeche { display: inline-block; white-space: nowrap; line-height: 20px; padding: 1px 8px;
      border-radius: 9999px; color: #fff; font-weight: 500; }
    .start-ergebnis { display: flex; gap: 8px; align-items: flex-start; border: 1px solid var(--divider-color);
      border-radius: 10px; padding: 8px 10px; }
    .start-ergebnis > ha-icon { --mdc-icon-size: 20px; flex: none; margin-top: 1px; }
    .start-ergebnis.gut { border-color: var(--success-color, #4caf50); }
    .start-ergebnis.gut > ha-icon { color: var(--success-color, #4caf50); }
    .start-ergebnis.teil { border-color: var(--warning-color, #ff9800); }
    .start-ergebnis.teil > ha-icon { color: var(--warning-color, #ff9800); }
    .start-ergebnis.schlecht { border-color: var(--error-color, #db4437); }
    .start-ergebnis.schlecht > ha-icon { color: var(--error-color, #db4437); }
    .start-ergebnis.laeuft { border-color: var(--primary-color); }
    .start-ergebnis.laeuft > ha-icon { color: var(--primary-color); animation: drehen 1s linear infinite; }
    .start-ergebnis .text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .start-ergebnis .apps { margin: 4px 0 0; padding-left: 18px; color: var(--secondary-text-color); }
    .start-ergebnis .weg { background: none; border: none; padding: 2px; cursor: pointer; flex: none;
      color: var(--secondary-text-color); display: inline-flex; border-radius: 50%; }
    .start-ergebnis .weg:hover { background: var(--secondary-background-color); }
    .start-ergebnis .weg ha-icon { --mdc-icon-size: 18px; }
    .nicht-laufend { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
    .nicht-laufend > li { margin: 0; border: 1px solid var(--divider-color); border-left: 4px solid ${FARBEN.gestoppt};
      border-radius: 10px; padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; }
    .nicht-laufend .app-kopf { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: baseline; }
    .nicht-laufend .app-name { font-weight: 600; }
    .nicht-laufend .app-grund { color: ${FARBEN.gestoppt}; overflow-wrap: anywhere; }
    .nicht-laufend .neben { font-size: 0.9em; }
    .ausgenommen { color: var(--secondary-text-color); font-size: 0.9em; }
    .knopf.klein { padding: 4px 11px; font-size: 0.9em; }
    .knopf.mini { padding: 1px 9px; font-size: 0.85em; gap: 4px; }
    .knopf.mini ha-icon { --mdc-icon-size: 16px; }
    .knopf.dreht ha-icon { animation: drehen 1s linear infinite; }
    .knopf.schalter.an ha-icon { color: var(--success-color, #4caf50); }
    .knopf.schalter.aus { color: var(--secondary-text-color); }
    .speichert { color: var(--primary-color); animation: blinken 1.2s ease-in-out infinite; }
    .hinweis.aus ha-icon { color: ${FARBEN.gestoppt}; }
    .aus-block { display: flex; flex-direction: column; gap: 6px; }
    .neustart { border: 1px solid var(--warning-color, #ff9800); border-radius: 10px; padding: 8px 10px; display: flex;
      flex-direction: column; gap: 8px; }
    .neustart-kopf { display: flex; gap: 8px; align-items: flex-start; }
    .neustart-kopf > ha-icon { --mdc-icon-size: 20px; color: var(--warning-color, #ff9800); flex: none; }
    .neustart-liste { margin: 0; padding: 0 0 0 28px; list-style: none; display: flex; flex-direction: column; gap: 6px;
      font-size: 0.92em; }
    .neustart-app { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: center; justify-content: space-between; }
    .neustart-app > span { overflow-wrap: anywhere; }
    .neustart-liste .neben { color: var(--secondary-text-color); font-size: 0.95em; }
    .neustart > .knoepfe, .neustart > .bestaetigen, .neustart > .fehlertext { margin-left: 28px; }
    details.neustart-warum > summary { cursor: pointer; list-style: none; display: flex; gap: 8px; align-items: center;
      color: var(--secondary-text-color); font-size: 0.92em; }
    details.neustart-warum > summary::-webkit-details-marker { display: none; }
    details.neustart-warum > summary > ha-icon { --mdc-icon-size: 18px; flex: none; }
    details.neustart-warum .neustart-text { padding: 6px 0 2px 26px; font-size: 0.92em; line-height: 1.5; }
    .hinweis.neustart-hinweis ha-icon { color: var(--warning-color, #ff9800); }
    @media (prefers-reduced-motion: reduce) {
      .start-ergebnis.laeuft > ha-icon, .knopf.dreht ha-icon { animation: none; }
      .speichert { animation-duration: 2s; }
    }

    /* Rückfrage vor dem Update */
    .bestaetigen { border: 1px solid var(--primary-color); border-radius: 12px; padding: 12px 14px; display: flex;
      flex-direction: column; gap: 10px; }
    .haken { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
    .haken input { width: 18px; height: 18px; margin: 1px 0 0; accent-color: var(--primary-color); flex: none; }
    .haken.gesperrt { color: var(--secondary-text-color); cursor: default; }

    /* Fortschritt */
    .lauf { display: flex; flex-direction: column; gap: 10px; padding-bottom: 12px;
      border-bottom: 1px solid var(--divider-color); }
    .lauf-kopf { display: flex; align-items: center; gap: 8px; font-weight: 500; }
    .lauf-kopf > ha-icon { --mdc-icon-size: 22px; color: var(--primary-color); }
    .lauf.fertig .lauf-kopf > ha-icon { color: var(--success-color, #4caf50); }
    .lauf.fehler .lauf-kopf > ha-icon { color: var(--error-color, #db4437); }
    .lauf-kopf .rechts { margin-left: auto; color: var(--secondary-text-color); font-weight: 400;
      font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 4px; }
    .lauf-kopf .weg { background: none; border: none; padding: 2px; cursor: pointer; color: var(--secondary-text-color);
      display: inline-flex; border-radius: 50%; }
    .lauf-kopf .weg:hover { background: var(--secondary-background-color); }
    .lauf-kopf .weg ha-icon { --mdc-icon-size: 18px; }
    .balken { height: 10px; border-radius: 5px; background: var(--secondary-background-color); overflow: hidden; }
    .balken > div { height: 100%; width: 0; border-radius: 5px; background-color: var(--primary-color);
      transition: width 0.8s ease; }
    .lauf.laeuft .balken > div { background-image: linear-gradient(90deg, transparent 0%,
      rgba(255, 255, 255, 0.35) 50%, transparent 100%); background-size: 200% 100%;
      animation: schimmern 1.8s linear infinite; }
    .lauf.fertig .balken > div { background-color: var(--success-color, #4caf50); }
    .lauf.fehler .balken > div { background-color: var(--error-color, #db4437); }
    .lauf-kopf .rechts { white-space: nowrap; }
    .lauf.wartet .lauf-kopf > ha-icon { color: var(--error-color, #db4437); }
    .lauf.wartet .balken > div { background-color: var(--warning-color, #ff9800); }
    .frage { border: 1px solid var(--error-color, #db4437); border-radius: 10px; padding: 10px 12px; display: flex;
      flex-direction: column; gap: 8px; }
    .frage > .titel { color: var(--error-color, #db4437); margin: 0; }
    .begleiter-liste { margin: 4px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
    .begleiter-liste li { display: flex; gap: 8px; align-items: flex-start; margin: 0; }
    .begleiter-liste li > ha-icon { --mdc-icon-size: 20px; flex: none; color: var(--secondary-text-color); }
    .begleiter-liste li.muss > ha-icon, .kopfzeile.muss { color: var(--error-color, #db4437); }
    .begleiter-liste li.mit > ha-icon, .kopfzeile.mit { color: var(--blue-color, #2196f3); }
    .begleiter-liste li.ok > ha-icon, .kopfzeile.ok { color: var(--success-color, #4caf50); }
    .begleiter-liste li.unklar > ha-icon, .kopfzeile.unklar { color: var(--warning-color, #ff9800); }
    .kopfzeile { font-weight: 500; display: flex; gap: 8px; align-items: center; }
    .kopfzeile ha-icon { --mdc-icon-size: 20px; }
    .quelle { display: block; color: var(--secondary-text-color); font-size: 0.92em; margin-top: 2px; }
    .sperre { border: 1px solid var(--error-color, #db4437); border-radius: 8px; padding: 8px 10px; }
    .schritte { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; }
    .schritt { display: flex; gap: 10px; align-items: flex-start; margin: 0; }
    .schritt ha-icon { --mdc-icon-size: 20px; flex: none; color: var(--secondary-text-color); }
    .schritt.offen, .schritt.uebersprungen { color: var(--secondary-text-color); }
    .schritt.fertig ha-icon { color: var(--success-color, #4caf50); }
    .schritt.fehler, .schritt.fehler ha-icon { color: var(--error-color, #db4437); }
    .schritt.laeuft { font-weight: 500; color: var(--primary-color); }
    .schritt.laeuft ha-icon { color: var(--primary-color); animation: drehen 1s linear infinite; }
    .schritt.laeuft .text { animation: blinken 1.2s ease-in-out infinite; }
    @keyframes blinken { 0%, 100% { opacity: 1; } 50% { opacity: 0.2; } }
    @keyframes drehen { to { transform: rotate(360deg); } }
    @keyframes schimmern { from { background-position: 200% 0; } to { background-position: -200% 0; } }
    @media (prefers-reduced-motion: reduce) {
      .schritt.laeuft ha-icon, .lauf.laeuft .balken > div { animation: none; }
      .schritt.laeuft .text { animation-duration: 2s; }
    }
  `;

  // ---------- Hilfen ----------

  function el(tag, eigenschaften, ...kinder) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(eigenschaften || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kind of kinder.flat()) {
      if (kind === undefined || kind === null || kind === false) continue;
      e.append(kind instanceof Node ? kind : document.createTextNode(String(kind)));
    }
    return e;
  }

  // Text mit hervorgehobenen Images (<code>), alles andere als reiner Text
  function mitCode(text, begriffe) {
    const teile = [String(text || "")];
    for (const begriff of begriffe.filter(Boolean)) {
      for (let i = 0; i < teile.length; i++) {
        if (typeof teile[i] !== "string" || !teile[i].includes(begriff)) continue;
        const stuecke = teile[i].split(begriff);
        const neu = [];
        stuecke.forEach((s, j) => {
          if (j > 0) neu.push(el("code", { text: begriff }));
          if (s) neu.push(s);
        });
        teile.splice(i, 1, ...neu);
        i += neu.length - 1;
      }
    }
    return teile;
  }

  function lesen(schluessel) {
    try {
      const v = window.localStorage.getItem(schluessel);
      return v === null ? null : v === "1";
    } catch (e) {
      return null;
    }
  }

  function schreiben(schluessel, offen) {
    try {
      window.localStorage.setItem(schluessel, offen ? "1" : "0");
    } catch (e) {
      /* z. B. privater Modus – dann eben nicht merken */
    }
  }

  function haken(text, an, aendern, gesperrt) {
    const feld = el("input", { type: "checkbox" });
    feld.checked = !!an;
    feld.disabled = !!gesperrt;
    feld.addEventListener("change", () => aendern(feld.checked));
    return el("label", { class: gesperrt ? "haken gesperrt" : "haken" }, feld, el("span", {}, text));
  }

  function datum(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
  }

  function zeitpunkt(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === new Date().toDateString() ? `heute ${uhr} Uhr` : `${datum(iso)} ${uhr} Uhr`;
  }

  // Kasten mit dünnem Rahmen und eigenem Scrollbalken rechts. Die Scrollbalken des Systems blendet das Handy aus –
  // dieser bleibt stehen, zeigt Länge und Stelle des Texts und lässt sich ziehen. Passt alles hinein, fehlt er.
  function scrollKasten() {
    const text = el("div", { class: "kasten-text" });
    const scroller = el("div", { class: "kasten-scroll" }, text);
    const griff = el("div", { class: "griff" });
    const leiste = el("div", { class: "leiste", hidden: true }, griff);
    const kasten = el("div", { class: "kasten" }, scroller, leiste);

    const zuViel = () => scroller.scrollHeight - scroller.clientHeight;
    const messen = () => {
      const rest = zuViel();
      leiste.hidden = rest <= 1;
      if (leiste.hidden) return;
      const bahn = leiste.clientHeight;
      const hoehe = Math.min(bahn, Math.max(28, Math.round((bahn * scroller.clientHeight) / scroller.scrollHeight)));
      griff.style.height = `${hoehe}px`;
      griff.style.transform = `translateY(${Math.round(((bahn - hoehe) * scroller.scrollTop) / rest)}px)`;
    };
    scroller.addEventListener("scroll", messen, { passive: true });
    if (typeof ResizeObserver === "function") {
      const beobachter = new ResizeObserver(messen);
      beobachter.observe(scroller);
      beobachter.observe(text);
    }

    // Griff ziehen (Finger oder Maus)
    let ziehen = null;
    griff.addEventListener("pointerdown", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      griff.setPointerCapture(ev.pointerId);
      ziehen = { y: ev.clientY, oben: scroller.scrollTop };
      griff.classList.add("zieht");
    });
    griff.addEventListener("pointermove", (ev) => {
      if (!ziehen) return;
      const weg = leiste.clientHeight - griff.offsetHeight;
      if (weg > 0) scroller.scrollTop = ziehen.oben + ((ev.clientY - ziehen.y) * zuViel()) / weg;
    });
    const loslassen = () => {
      ziehen = null;
      griff.classList.remove("zieht");
    };
    griff.addEventListener("pointerup", loslassen);
    griff.addEventListener("pointercancel", loslassen);
    // in die Leiste tippen: dorthin springen (Griff mittig an die Stelle)
    leiste.addEventListener("pointerdown", (ev) => {
      if (ev.target !== leiste) return;
      const r = leiste.getBoundingClientRect();
      const weg = r.height - griff.offsetHeight;
      if (weg > 0) scroller.scrollTop = ((ev.clientY - r.top - griff.offsetHeight / 2) * zuViel()) / weg;
    });
    return { kasten, text };
  }

  let markdownLaden = null;
  function markdownBereit() {
    if (customElements.get("ha-markdown")) return Promise.resolve(true);
    if (!markdownLaden) {
      markdownLaden = (async () => {
        try {
          if (window.loadCardHelpers) {
            const helpers = await window.loadCardHelpers();
            helpers.createCardElement({ type: "markdown", content: " " });
          }
          await Promise.race([
            customElements.whenDefined("ha-markdown"),
            new Promise((r) => setTimeout(r, 4000)),
          ]);
        } catch (e) {
          /* dann eben als Text */
        }
        return !!customElements.get("ha-markdown");
      })();
    }
    return markdownLaden;
  }

  // ---------- Status in der App-Überschrift ----------

  // Das eingebaute Entitäts-Abzeichen der Überschriften-Karte (Symbol + „Aktuell“ / „Update verfügbar“ …),
  // auf einer Farbfläche: grün = aktuell, blau = Update, magenta = neue Hauptversion. Schrift und Symbol sind
  // dann weiß; ohne Fläche (nicht erreichbar, unbekannt) sieht es aus wie das eingebaute Abzeichen.
  const STATUS_STYLE = `
    :host { display: block; }
    .flaeche { display: flex; align-items: center; box-sizing: border-box; }
    .flaeche.aktuell, .flaeche.update, .flaeche.hauptversion {
      height: var(--ha-heading-badge-size, 26px); padding: 0 var(--ha-space-2, 8px);
      border-radius: var(--ha-heading-badge-border-radius, var(--ha-border-radius-pill, 9999px));
      --ha-heading-badge-text-color: #fff; --ha-heading-badge-font-weight: 500; --icon-color: #fff; }
    ${FLAECHEN}
  `;

  class PortainerUpdatesStatus extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      PebsPosition.anbinden(this.shadowRoot);
      this._flaeche = el("div", { class: "flaeche" });
      this._art = "";
      this.shadowRoot.append(el("style", { text: STATUS_STYLE }), this._flaeche);
    }

    setConfig(config) {
      if (!config || !config.entity) throw new Error("Entität fehlt.");
      if (this._abzeichen && (!this._config || this._config.entity !== config.entity)) {
        this._abzeichen.remove();
        this._abzeichen = null;
      }
      this._config = config;
      this._zeichnen();
    }

    set hass(hass) {
      this._hass = hass;
      this._zeichnen();
    }

    get hass() {
      return this._hass;
    }

    _zeichnen() {
      if (!this._config || !this._hass) return;
      const art = statusArt(this._hass.states[this._config.entity]);
      if (art !== this._art) {
        if (this._art) this._flaeche.classList.remove(this._art);
        if (art) this._flaeche.classList.add(art);
        this._art = art;
      }
      if (!this._abzeichen) {
        if (!customElements.get(EINGEBAUTES_ABZEICHEN)) {
          if (!this._warten) {
            this._warten = customElements.whenDefined(EINGEBAUTES_ABZEICHEN).then(() => {
              this._warten = null;
              this._zeichnen();
            });
          }
          return;
        }
        this._abzeichen = document.createElement(EINGEBAUTES_ABZEICHEN);
        this._farbe = null;
        this._flaeche.append(this._abzeichen);
      }
      // auf der Farbfläche ohne eigene Symbolfarbe, damit das Symbol weiß wird wie die Schrift
      const farbe = art ? "none" : "state";
      if (this._farbe !== farbe) {
        this._farbe = farbe;
        this._abzeichen.setConfig({
          type: "entity",
          entity: this._config.entity,
          show_state: true,
          show_icon: true,
          color: farbe,
        });
      }
      this._abzeichen.hass = this._hass;
    }
  }

  // ---------- Startzeit und mitlaufende Uhr eines Updates ----------

  // 192 s → „3:12“, 3725 s → „1:02:05“
  function dauerText(sekunden) {
    const s = Math.max(0, Math.floor(sekunden));
    const zwei = (n) => String(n).padStart(2, "0");
    const std = Math.floor(s / 3600);
    const min = Math.floor(s / 60) % 60;
    return std ? `${std}:${zwei(min)}:${zwei(s % 60)}` : `${min}:${zwei(s % 60)}`;
  }

  const LAUFZEIT_STYLE = `
    :host { display: block; min-width: 0; font-size: var(--ha-font-size-m, 14px); line-height: 20px;
      color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
    :host([hidden]) { display: none; }
    .zeile { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 10px; }
    .zeile > span { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
    [hidden] { display: none !important; }
    ha-icon { --mdc-icon-size: 16px; width: 16px; height: 16px; display: inline-flex; flex: none; }
    b { font-weight: 500; color: var(--primary-text-color); }
    .knapp, .knapp b { color: var(--warning-color, #ff9800); }
    .um, .um b { color: var(--error-color, #db4437); }
  `;

  // Zählt selbst jede Sekunde weiter (Home Assistant meldet nur neue Schritte). Als Abzeichen in der Überschrift kurz,
  // im Bereich mit `lang` ausführlich. Restzeit: Limit beim Warten auf den Start bzw. Frist der Rückfrage.
  class PortainerUpdatesLaufzeit extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._seit = el("span");
      this._rest = el("span", { hidden: true });
      this.shadowRoot.append(
        el("style", { text: LAUFZEIT_STYLE }),
        el("div", { class: "zeile" }, this._seit, this._rest)
      );
    }

    setConfig(config) {
      if (!config || !config.entity) throw new Error("Entität fehlt.");
      this._config = config;
      this._uebernehmen();
    }

    set hass(hass) {
      this._hass = hass;
      this._uebernehmen();
    }

    get hass() {
      return this._hass;
    }

    _uebernehmen() {
      if (!this._config || !this._hass) return;
      const st = this._hass.states[this._config.entity];
      this.lauf = (st && st.attributes.lauf) || null;
    }

    set lauf(lauf) {
      this._lauf = lauf;
      this._takten();
    }

    connectedCallback() {
      this._takten();
    }

    disconnectedCallback() {
      clearInterval(this._takt);
      this._takt = null;
    }

    _takten() {
      const laeuft = !!this._lauf && !this._lauf.ende && this.isConnected;
      if (laeuft && !this._takt) this._takt = setInterval(() => this._zeichnen(), 1000);
      if (!laeuft && this._takt) {
        clearInterval(this._takt);
        this._takt = null;
      }
      this._zeichnen();
    }

    _setzen(feld, icon, teile) {
      // nur bei neuem Text anfassen; „*…“ = hervorgehoben
      const sig = teile.join("|");
      if (feld._sig === sig) return;
      feld._sig = sig;
      if (!feld._text) {
        feld._text = el("span");
        feld.append(el("ha-icon", { icon }), feld._text);
      }
      feld._text.replaceChildren(...teile.map((t) => (t[0] === "*" ? el("b", { text: t.slice(1) }) : t)));
    }

    _zeichnen() {
      const lauf = this._lauf;
      const start = lauf ? Date.parse(lauf.start) : NaN;
      this.hidden = isNaN(start);
      if (this.hidden) return;
      const lang = this.hasAttribute("lang-form");
      const ende = lauf.ende ? Date.parse(lauf.ende) : NaN;
      const jetzt = Date.now();
      const dauer = dauerText(((isNaN(ende) ? jetzt : ende) - start) / 1000);
      if (!isNaN(ende)) this._setzen(this._seit, "mdi:timer-outline", [`Gestartet ${wann(lauf.start)} · Dauer `, `*${dauer}`]);
      else this._setzen(this._seit, "mdi:timer-outline", [`${lang ? "Gestartet" : "Läuft seit"} ${wann(lauf.start)} · ${lang ? "läuft seit " : ""}`, `*${dauer}`]);

      const frage = lauf.status === "wartet" ? lauf.frage : null;
      const frist = !isNaN(ende) ? null : frage || lauf.frist;
      const bis = frist ? Date.parse(frist.bis) : NaN;
      this._rest.hidden = isNaN(bis);
      if (this._rest.hidden) return;
      const rest = Math.ceil((bis - jetzt) / 1000);
      this._rest.className = rest <= 0 ? "um" : rest <= 180 ? "knapp" : "";
      const was = frage ? "Antwort" : `${frist.minuten}-Min.-Limit`;
      if (rest <= 0) this._setzen(this._rest, "mdi:timer-sand", [`${was}: `, "*abgelaufen"]);
      else if (lang) this._setzen(this._rest, "mdi:timer-sand", [`${was}: noch `, `*${dauerText(rest)}`, ` – Abbruch um ${wann(frist.bis)}`]);
      else this._setzen(this._rest, "mdi:timer-sand", ["noch ", `*${dauerText(rest)}`]);
    }
  }

  // ---------- Karte ----------

  // ------------------------------------------------------------------ Position halten (gleich in allen peBs-Karten)
  // Was man antippt, bleibt beim Neuzeichnen der Karte genau an seiner Stelle auf dem Bildschirm – auch wenn sie kurz
  // nachlädt (solange hält die Karte ihre Höhe). Verschwindet es (z. B. ein erledigter Eintrag), rückt das Nächste an
  // seine Stelle. Zeichnet die Karte ohne Tippen neu (neue Daten), bleibt stehen, was oben im Bild ist. Rollt man selbst
  // (Wischen, Mausrad, Tasten), tippt man außerhalb der Karte oder ändert sich die Größe des Bildes (Tastatur auf dem
  // Handy), hält der Baustein nichts mehr fest; Elemente in einem Fenster über der Seite hält er nie. Von selbst rollt
  // eine Karte nie mehr ganz nach oben: PebsPosition.zeigen(el) bringt Aufgeklapptes nur so weit ins Bild, dass sein
  // Anfang zu sehen ist ({ ganz: true }: das ganze Element, wenn es passt); nur Sprünge aus einer anderen Karte dürfen
  // mit { oben: true } an den oberen Rand. Erkannt werden Elemente am Merkmal (data-…, id, name, for, href; sonst Tag und
  // Klassen) und ihrer Nummer darunter – so übersteht der Halt das Neuzeichnen (innerHTML).
  // „Weitere zeigen“ (Attribut data-pebs-weiter am Knopf, bei Umschaltern nur im zugeklappten Zustand): gehalten wird,
  // was über dem Knopf steht, nicht der Knopf oder das Nächste – neue Zeilen wachsen nach unten, die Ansicht bleibt stehen.
  // Einbinden: PebsPosition.anbinden(this.shadowRoot) direkt nach attachShadow; mehrfaches Anbinden schadet nicht.
  class PebsPosition {
    static anbinden(wurzel) {
      if (!wurzel || typeof MutationObserver === "undefined" || typeof wurzel.addEventListener !== "function") return null;
      let p = PebsPosition.gebunden.get(wurzel);
      if (!p) {
        try {
          p = new PebsPosition(wurzel);
        } catch (_e) {
          return null; // Tests ohne echtes DOM: ohne Halt
        }
        PebsPosition.gebunden.set(wurzel, p);
      }
      return p;
    }

    // Element ins Bild bringen, ohne zu springen: nur wenn sein Anfang nicht zu sehen ist, und nur so weit wie nötig.
    static zeigen(el, { oben = false, ganz = false, glatt = true } = {}) {
      if (!el?.isConnected || typeof el.getBoundingClientRect !== "function") return;
      for (const w of [el.shadowRoot, el.getRootNode?.()]) {
        const p = w && PebsPosition.gebunden.get(w);
        if (!p) continue;
        p.loslassen(); // die Karte will selbst dorthin – nichts mehr festhalten …
        p.frei = Date.now() + 1200; // … auch nicht beim gleich folgenden Neuzeichnen
      }
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return;
      const kopf = PebsPosition.kopf(el);
      const hoehe = window.innerHeight || document.documentElement.clientHeight || 0;
      let dy = 0;
      if (oben || r.top < kopf) dy = r.top - kopf - 8;
      else {
        // so viel vom Anfang soll zu sehen sein: ein Drittel des Bildes – mit ganz das ganze Element, wenn es passt
        const passt = ganz && r.height <= hoehe - kopf - 16;
        const anfang = passt ? r.height : Math.min(r.height, Math.max(80, (hoehe - kopf) * 0.33));
        if (r.top + anfang > hoehe) dy = Math.min(r.top + anfang - hoehe + 8, r.top - kopf - 8);
      }
      if (Math.abs(dy) >= 1) PebsPosition.rollen(el, dy, glatt);
    }

    // Unterkante der Kopfleiste von Home Assistant (Titel und Tabs) – darunter beginnt das Sichtbare
    static kopf(start) {
      let n = start;
      for (let i = 0; i < 40 && n; i += 1) {
        const host = n.getRootNode?.()?.host;
        if (!host) break;
        if (host.localName === "hui-root") {
          const r = host.shadowRoot?.querySelector(".header")?.getBoundingClientRect();
          if (r) return r.height > 0 ? Math.max(0, r.bottom) : 0;
          break;
        }
        n = host;
      }
      try {
        const h = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-height"));
        return Number.isFinite(h) && h > 0 ? h : 56;
      } catch (_e) {
        return 56;
      }
    }

    // Der Bereich, in dem die Karte rollt (in Home Assistant meist die ganze Seite)
    static rollbar(start) {
      for (let n = start; n;) {
        n = n.assignedSlot || n.parentElement || n.parentNode?.host || null;
        if (!n || n === document.body || n === document.documentElement) break;
        let oy = "";
        try {
          oy = getComputedStyle(n).overflowY;
        } catch (_e) {
          oy = "";
        }
        if (["auto", "scroll", "overlay"].includes(oy) && n.scrollHeight > n.clientHeight + 1) return n;
      }
      return document.scrollingElement || document.documentElement;
    }

    // Rollen; gibt den Bereich zurück und wie weit er sich (sofort) bewegt hat
    static rollen(start, dy, glatt = false) {
      const s = PebsPosition.rollbar(start);
      const vorher = s.scrollTop;
      let ruhig = false;
      try {
        ruhig = matchMedia("(prefers-reduced-motion: reduce)").matches;
      } catch (_e) {
        ruhig = false;
      }
      try {
        s.scrollBy({ top: dy, behavior: glatt && !ruhig ? "smooth" : "instant" });
      } catch (_e) {
        s.scrollTop += dy;
      }
      return { s, bewegt: s.scrollTop - vorher };
    }

    // Merkmal eines Elements, das das Neuzeichnen übersteht (leer: keins)
    static merkmal(el) {
      if (!el || el.nodeType !== 1 || !el.attributes) return "";
      const teile = [];
      for (const a of el.attributes) {
        const stark = (a.name.startsWith("data-") && !a.name.startsWith("data-pebs")) ||
          ["id", "name", "for", "href"].includes(a.name);
        if (stark && a.value.length <= 300) teile.push(`[${a.name}="${window.CSS.escape(a.value)}"]`);
      }
      if (teile.length) return el.localName + teile.join("");
      const klassen = [...(el.classList || [])].filter((k) => !/^(auf|zu|offen|aktiv|an|aus|busy|laeuft|neu|gewaehlt|markiert)$/.test(k));
      return klassen.length ? el.localName + klassen.map((k) => `.${window.CSS.escape(k)}`).join("") : "";
    }

    static global() {
      if (PebsPosition.angemeldet) return;
      PebsPosition.angemeldet = true;
      const nutzer = () => {
        const t = Date.now();
        for (const p of PebsPosition.alle) {
          if (!p.wurzel.host?.isConnected) PebsPosition.alle.delete(p); // kommt beim nächsten Tippen wieder dazu
          p.bewegt = t;
          p.loslassen();
        }
      };
      let startY = null;
      window.addEventListener("wheel", nutzer, { passive: true, capture: true });
      window.addEventListener("touchstart", (ev) => { startY = ev.touches?.[0]?.clientY ?? null; }, { passive: true, capture: true });
      window.addEventListener("touchmove", (ev) => {
        const y = ev.touches?.[0]?.clientY;
        if (startY === null || y === undefined || Math.abs(y - startY) > 10) nutzer(); // kleines Zittern beim Tippen zählt nicht
      }, { passive: true, capture: true });
      window.addEventListener("keydown", (ev) => {
        const t = ev.composedPath?.()[0];
        if (t && (t.isContentEditable || ["input", "textarea", "select"].includes(t.localName))) return;
        if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", "Home", "End", " "].includes(ev.key)) nutzer();
      }, true);
      // Ein Tipp außerhalb einer Karte (auch auf die Bildlaufleiste) beendet ihren Halt
      window.addEventListener("pointerdown", (ev) => {
        const pfad = ev.composedPath?.() || [];
        for (const p of PebsPosition.alle) if (!pfad.includes(p.wurzel)) p.loslassen();
      }, { passive: true, capture: true });
      // Tastatur auf dem Handy, Drehen, anderes Fenster: das Bild ändert sich – der Browser rollt dann selbst
      window.addEventListener("resize", nutzer, { passive: true });
      window.visualViewport?.addEventListener("resize", nutzer, { passive: true });
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.halt = null; // nach dem Tippen: { kette, seit, ende, max, hoehe }
      this.oben = null; // ohne Tippen: was oben im Bild ist
      this.bewegt = 0;
      this.gerollt = 0;
      this.min = null;
      this.box = null;
      this.uhr = null;
      this.bild = 0;
      this.frei = 0; // bis dahin hält der Baustein nichts fest (die Karte rollt selbst, zeigen)
      const merken = (ev) => this.tippen(ev);
      wurzel.addEventListener("pointerdown", merken, true);
      wurzel.addEventListener("click", merken, true);
      wurzel.addEventListener("change", merken, true);
      wurzel.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") merken(ev); }, true);
      PebsPosition.global();
      this.zeichnenAbfangen();
      this.beob = new MutationObserver(() => this.neu());
      this.beob.observe(wurzel, { childList: true, subtree: true });
    }

    // Zeichnet die Karte alles neu (wurzel.innerHTML = …), ist die neue ha-card einen Moment lang leer. Der Browser
    // rollte dann ganz nach oben. Deshalb vorher die Höhe festhalten; neu() gibt sie wieder frei.
    zeichnenAbfangen() {
      const art = typeof ShadowRoot === "undefined" ? null : Object.getOwnPropertyDescriptor(ShadowRoot.prototype, "innerHTML")
        || Object.getOwnPropertyDescriptor(window.Element?.prototype || {}, "innerHTML");
      if (!art?.set || !(this.wurzel instanceof ShadowRoot)) return;
      const p = this;
      Object.defineProperty(this.wurzel, "innerHTML", {
        configurable: true,
        get() { return art.get.call(this); },
        set(html) {
          const host = this.host;
          if (!p.min && host?.isConnected && host.style) {
            const h = host.getBoundingClientRect().height;
            if (h && PebsPosition.rollbar(host).scrollTop >= 1) {
              p.min = { alt: host.style.minHeight };
              host.style.minHeight = `${Math.round(h)}px`;
            }
          }
          art.set.call(this, html);
        },
      });
    }

    // Die neue ha-card, solange sie ihren Inhalt noch nicht zeigt (Lit zeichnet erst im nächsten Schritt)
    unfertig() {
      const k = this.wurzel.querySelector("ha-card");
      return k?.shadowRoot && !k.shadowRoot.querySelector("slot") ? k : null;
    }

    tippen(ev) {
      const jetzt = Date.now();
      if (ev.type !== "pointerdown" && this.halt && jetzt - this.halt.seit < 800) return; // schon gemerkt
      const host = this.wurzel.host;
      if (!host?.isConnected) return;
      const pfad = ev.composedPath?.() || [];
      const ziel = pfad.find((n) => n?.nodeType === 1 && n.getRootNode?.() === this.wurzel);
      const kette = [];
      for (let el = ziel; el && kette.length < 8; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) kette.push(k);
      }
      // Eindeutige Merkmale (data-…, id) zuerst: Klassen allein treffen nach dem Aufklappen leicht die nächste Zeile
      kette.sort((a, b) => b.sel.includes("[") - a.sel.includes("["));
      const oben = this.obenFinden();
      if (oben) kette.push(oben); // zur Not: was oben im Bild ist
      const weiter = pfad.find((n) => n?.nodeType === 1 && n.hasAttribute?.("data-pebs-weiter"));
      const fest = weiter ? this.darueber(weiter) : null;
      if (fest) kette.splice(0, kette.length, fest);
      if (!kette.length) return;
      PebsPosition.alle.add(this);
      this.anschliessen();
      this.mindestEnde();
      this.halt = { kette, seit: jetzt, ende: jetzt + PebsPosition.FENSTER, max: jetzt + PebsPosition.MAX,
        hoehe: host.getBoundingClientRect().height || 0 };
      this.wecker();
    }

    // Was über einem Knopf „Weitere zeigen“ steht (am Knopf hochsteigen, bis davor etwas mit Merkmal kommt)
    darueber(knopf) {
      for (let n = knopf; n && n.getRootNode?.() === this.wurzel; n = n.parentElement) {
        const oben = n.getBoundingClientRect().top;
        for (let v = n.previousElementSibling; v; v = v.previousElementSibling) {
          const k = v.getBoundingClientRect().bottom <= oben + 1 ? this.eintrag(v) : null;
          if (k) return { ...k, danach: null, davor: null };
        }
      }
      return null;
    }

    eintrag(el) {
      const sel = PebsPosition.merkmal(el);
      if (!sel) return null;
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return null;
      return { sel, nr: this.nummer(el, sel), top: r.top, danach: this.nachbar(el, "nextElementSibling"),
        davor: this.nachbar(el, "previousElementSibling") };
    }

    nachbar(el, richtung) {
      let n = el[richtung];
      for (let i = 0; n && i < 6; i += 1, n = n[richtung]) {
        const sel = PebsPosition.merkmal(n);
        const r = n.getBoundingClientRect();
        if (sel && (r.height || r.width)) return { sel, nr: this.nummer(n, sel), top: r.top };
      }
      return null;
    }

    nummer(el, sel) {
      try {
        return Math.max(0, [...this.wurzel.querySelectorAll(sel)].indexOf(el));
      } catch (_e) {
        return 0;
      }
    }

    finden(sel, nr) {
      try {
        return this.wurzel.querySelectorAll(sel)[nr] || null;
      } catch (_e) {
        return null;
      }
    }

    // Nach dem Neuzeichnen (MutationObserver – noch vor dem nächsten Bild)
    neu(versuch = 0) {
      const jetzt = Date.now();
      if (this.halt && jetzt > this.halt.ende) this.loslassen(false);
      const host = this.wurzel.host;
      if (!host?.isConnected) {
        this.mindestEnde();
        return;
      }
      const karte = versuch < 5 ? this.unfertig() : null;
      if (karte) { // erst messen, wenn die ha-card fertig ist – noch vor dem nächsten Bild, notfalls im nächsten
        const weiter = () => this.neu(versuch + 1);
        if (versuch < 4) Promise.resolve(karte.updateComplete).then(weiter, weiter);
        else requestAnimationFrame(weiter);
        return;
      }
      PebsPosition.alle.add(this);
      this.anschliessen(); // ab jetzt merkt sich der Baustein beim Rollen, was oben im Bild ist
      if (jetzt < this.frei) {
        // die Karte rollt gerade selbst (zeigen) – nichts festhalten
      } else if (this.halt) {
        this.halt.ende = Math.min(this.halt.max, Math.max(this.halt.ende, jetzt + PebsPosition.NACHLAUF));
        this.mindestHalten(); // erst die Höhe halten, dann messen – sonst rollt der Browser schon nach oben
        if (this.halten(this.halt.kette, true)) this.mindestEnde();
        this.wecker();
      } else if (this.oben && jetzt - this.bewegt > 400 && jetzt - this.gerollt > 200) {
        this.halten([this.oben], false); // nicht, während die Seite noch rollt (Schwung nach dem Wischen)
      }
      if (!this.halt) this.mindestEnde();
      this.oben = this.obenFinden();
    }

    halten(kette, tipp) {
      for (const k of kette) {
        let el = this.finden(k.sel, k.nr);
        let soll = k.top;
        if (!el && k.danach) el = this.finden(k.danach.sel, k.danach.nr); // das Nächste rückt an die Stelle
        if (!el && k.davor) {
          el = this.finden(k.davor.sel, k.davor.nr);
          soll = k.davor.top;
        }
        if (!el) continue;
        const r = el.getBoundingClientRect();
        if (!r.height && !r.width) continue;
        const dy = r.top - soll;
        if (Math.abs(dy) < 1) return true;
        const { s, bewegt } = PebsPosition.rollen(this.wurzel.host, dy, false);
        if (Math.abs(bewegt) >= 1 && Math.abs(el.getBoundingClientRect().top - r.top) < 0.5) {
          // bleibt beim Rollen stehen (z. B. in einem Fenster über der Seite): zurück, das Nächste versuchen
          try {
            s.scrollBy({ top: -bewegt, behavior: "instant" });
          } catch (_e) {
            s.scrollTop -= bewegt;
          }
          continue;
        }
        return true;
      }
      return !tipp;
    }

    // Was oben im Bild ist (nur wenn die Karte oben aus dem Bild ragt)
    obenFinden() {
      const host = this.wurzel.host;
      if (!host?.isConnected || typeof this.wurzel.elementFromPoint !== "function") return null;
      const kopf = PebsPosition.kopf(host);
      const h = host.getBoundingClientRect();
      if (h.top >= kopf || h.bottom <= kopf + 20) return null;
      const x = Math.min(Math.max(h.left + h.width / 2, 1), (window.innerWidth || 1) - 1);
      let el = this.wurzel.elementFromPoint(x, kopf + 12);
      for (; el && el.getRootNode?.() === this.wurzel; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) return k;
      }
      return null;
    }

    anschliessen() {
      const s = PebsPosition.rollbar(this.wurzel.host);
      if (s === this.box) return;
      const auf = s === document.scrollingElement || s === document.documentElement ? window : s;
      if (this.box) (this.box === document.scrollingElement || this.box === document.documentElement ? window : this.box)
        .removeEventListener("scroll", this.beimRollen);
      this.beimRollen = this.beimRollen || (() => {
        this.gerollt = Date.now();
        if (this.bild) return;
        this.bild = requestAnimationFrame(() => {
          this.bild = 0;
          if (!this.halt) this.oben = this.obenFinden();
        });
      });
      auf.addEventListener("scroll", this.beimRollen, { passive: true });
      this.box = s;
    }

    mindestHalten() {
      const host = this.wurzel.host;
      if (this.min || !host?.style || !this.halt?.hoehe) return;
      this.min = { alt: host.style.minHeight };
      host.style.minHeight = `${Math.round(this.halt.hoehe)}px`;
    }

    mindestEnde() {
      const host = this.wurzel.host;
      if (!this.min) return;
      if (host?.style) host.style.minHeight = this.min.alt;
      this.min = null;
    }

    wecker() {
      clearTimeout(this.uhr);
      const h = this.halt;
      if (!h) return;
      this.uhr = setTimeout(() => {
        if (this.halt === h && Date.now() >= h.ende) this.loslassen();
        else if (this.halt === h) this.wecker();
      }, Math.max(50, h.ende - Date.now() + 20));
    }

    loslassen(freigeben = true) {
      this.halt = null;
      clearTimeout(this.uhr);
      if (freigeben) this.mindestEnde();
    }
  }
  PebsPosition.gebunden = new WeakMap();
  PebsPosition.alle = new Set();
  PebsPosition.angemeldet = false;
  PebsPosition.FENSTER = 2500; // so lange nach dem Tippen hält der Baustein fest …
  PebsPosition.NACHLAUF = 1500; // … und nach jedem Neuzeichnen noch so lange (die Antwort des Diensts kommt später) …
  PebsPosition.MAX = 10000; // … höchstens aber so lange

  // ------------------------------------------------------------------ ✕ zum Leeren (gleich in allen peBs-Karten)
  // Jedes Eingabe- und Suchfeld (Text, Zahl, Suche, E-Mail, Telefon, Passwort, mehrzeilig) zeigt rechts ein ✕, sobald etwas
  // drinsteht: in Suchfeldern immer, in den anderen Feldern, solange man darin schreibt (am Rechner auch beim Darüberfahren).
  // Ein Tipp aufs ✕ leert das Feld und meldet das der Karte wie getippt: „input“ sofort, „change“ beim Verlassen des Felds –
  // oder sofort, wenn das Feld nicht ausgewählt war. Ein Suchfeld, das nicht ausgewählt war, wird dabei nicht ausgewählt
  // (am Handy geht keine Tastatur auf). Strg+Z direkt danach holt den Text zurück. Am Aufbau der Karte ändert sich nichts:
  // Das ✕ ist ein Hintergrundbild im Feld, ein Tipp in seinen Bereich wird abgefangen. Ohne ✕ bleiben Datum und Uhrzeit,
  // schreibgeschützte Felder und Felder mit data-pebs-x="aus" (z. B. mit eigenem Knopf zum Leeren).
  // Einbinden: PebsLeeren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsLeeren {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let l = PebsLeeren.gebunden.get(wurzel);
      if (!l) {
        l = new PebsLeeren(wurzel);
        PebsLeeren.gebunden.set(wurzel, l);
      }
      return l;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.treffer = null;
      this.ueber = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsLeeren.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne ✕
      }
      if (typeof wurzel.addEventListener !== "function") return;
      this.markieren(wurzel);
      if (typeof MutationObserver !== "undefined") {
        new MutationObserver((liste) => {
          for (const m of liste) for (const n of m.addedNodes) if (n.nodeType === 1) this.markieren(n);
        }).observe(wurzel, { childList: true, subtree: true });
      }
      const an = (art, f) => wurzel.addEventListener(art, f, true);
      an("pointerdown", (e) => this.runter(e));
      an("mousedown", (e) => {
        // Ohne frisches pointerdown hier prüfen: Am Handy schluckt der Griff zum Vergrößern niedriger Textfelder (unten rechts,
        // für Finger größer) die Berührung, nur mousedown und click kommen an (seit 28.12.2026).
        const t = this.treffer;
        if (!t || t.el !== e.target || Date.now() - t.zeit > 2500) this.runter(e);
        if (this.treffer && this.treffer.el === e.target) e.preventDefault(); // Fokus und Einfügemarke bleiben, wo sie sind
      });
      an("click", (e) => this.klick(e));
      an("pointerover", (e) => {
        if (e.pointerType === "mouse") this.breite(e.target);
      });
      an("pointermove", (e) => this.zeiger(e));
      an("pointerout", (e) => {
        if (e.target === this.ueber) this.zeiger(null);
      });
      an("focusin", (e) => this.breite(e.target));
      an("focusout", (e) => this.verlassen(e.target));
      an("input", (e) => {
        if (e.isTrusted && e.target) delete e.target._pebsLeerAlt; // danach selbst getippt: Strg+Z wie gewohnt
        if (e.target && e.target.localName === "textarea") this.breite(e.target); // Rollbalken kann dazukommen
      });
      an("change", (e) => {
        if (e.target) delete e.target._pebsLeerOffen;
      });
      an("keydown", (e) => this.taste(e));
    }

    static feld(el) {
      if (!el || el.nodeType !== 1) return false;
      if (el.localName === "textarea") return true;
      return el.localName === "input" && PebsLeeren.TYPEN.includes(el.type);
    }

    static suche(el) {
      if (el.type === "search" || el.getAttribute("role") === "searchbox") return true;
      const d = el.dataset ? Object.values(el.dataset) : [];
      const text = [el.name, el.getAttribute("class"), el.getAttribute("aria-label"), el.getAttribute("placeholder"), ...d].join(" ");
      return /such|search|filter/i.test(text);
    }

    // Felder kennzeichnen; ohne Platzhalter bekommen sie einen leeren, damit :placeholder-shown „leer“ anzeigt
    markieren(knoten) {
      const liste = PebsLeeren.feld(knoten) ? [knoten] : knoten.querySelectorAll ? knoten.querySelectorAll("input, textarea") : [];
      for (const el of liste) {
        if (!PebsLeeren.feld(el) || el.hasAttribute("data-pebs-x")) continue;
        const suche = PebsLeeren.suche(el);
        el.setAttribute("data-pebs-x", suche ? "suche" : "");
        if (!(el.getAttribute("placeholder") || "").trim()) el.setAttribute("placeholder", " ");
        if (suche && el.isConnected) this.breite(el);
      }
    }

    aktiv(el) {
      const a = el && el.getAttribute("data-pebs-x");
      return a !== null && a !== undefined && a !== "aus";
    }

    // Schmale Felder bekommen ein kleineres ✕; in mehrzeiligen Feldern rückt es links neben den Rollbalken
    breite(el) {
      if (!PebsLeeren.feld(el) || !this.aktiv(el)) return;
      if (el.localName === "textarea") {
        const st = getComputedStyle(el);
        const rb = el.offsetWidth - el.clientWidth - (parseFloat(st.borderLeftWidth) || 0) - (parseFloat(st.borderRightWidth) || 0);
        const neu = rb > 0 ? `${rb}px` : "";
        if (el.style.getPropertyValue("--pebs-x-rb") !== neu) {
          if (neu) el.style.setProperty("--pebs-x-rb", neu);
          else el.style.removeProperty("--pebs-x-rb");
        }
        return;
      }
      const w = el.offsetWidth;
      if (w) el.toggleAttribute("data-pebs-x-eng", w < 110);
    }

    leer(el) {
      try {
        return el.matches(":placeholder-shown");
      } catch (e) {
        return !el.value;
      }
    }

    // Ist das ✕ gerade zu sehen?
    sichtbar(el, e) {
      if (!this.aktiv(el) || el.readOnly || el.disabled || this.leer(el)) return false;
      if (el.getAttribute("data-pebs-x") === "suche" || this.wurzel.activeElement === el) return true;
      if (!e || e.pointerType !== "mouse") return false;
      try {
        return matchMedia("(any-hover: hover)").matches;
      } catch (x) {
        return true;
      }
    }

    // Liegt der Zeiger auf dem ✕? Rechts im Feld, bei mehrzeiligen Feldern oben rechts
    imX(el, e) {
      const r = el.getBoundingClientRect();
      if (!r.width) return false;
      const st = getComputedStyle(el);
      const rechts = el.localName === "textarea" // mehrzeilig: links vom Rollbalken
        ? r.left + (parseFloat(st.borderLeftWidth) || 0) + el.clientWidth
        : r.right - (parseFloat(st.borderRightWidth) || 0);
      const breite = el.hasAttribute("data-pebs-x-eng") ? 26 : 34;
      if (e.clientX < rechts - breite || e.clientX > rechts + 1) return false;
      if (el.localName === "textarea") return e.clientY <= r.top + (parseFloat(st.borderTopWidth) || 0) + 34;
      return true;
    }

    runter(e) {
      this.treffer = null;
      const el = e.target;
      if (e.button || !PebsLeeren.feld(el) || !this.sichtbar(el, e) || !this.imX(el, e)) return;
      this.treffer = { el, fokus: this.wurzel.activeElement === el, zeit: Date.now() };
    }

    klick(e) {
      const t = this.treffer;
      this.treffer = null;
      if (!t || t.el !== e.target || e.button || Date.now() - t.zeit > 2500 || !this.imX(t.el, e)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      this.leeren(t.el, t.fokus);
    }

    leeren(el, fokus) {
      el._pebsLeerAlt = el.value;
      el.value = "";
      this.melden(el, fokus);
      if (fokus && !el.isConnected) this.wiederfinden(el); // die Karte hat das Feld neu gezeichnet: dort weiterschreiben
    }

    // input sofort; change beim Verlassen des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt ist
    melden(el, fokus) {
      let ereignis;
      try {
        ereignis = new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContentBackward" });
      } catch (x) {
        ereignis = new Event("input", { bubbles: true, composed: true });
      }
      el.dispatchEvent(ereignis);
      if (fokus && el.isConnected && this.wurzel.activeElement === el) el._pebsLeerOffen = true;
      else el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    verlassen(el) {
      if (!el || !el._pebsLeerOffen) return;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    wiederfinden(alt) {
      const merkmal = (el) => [el.localName, el.type, el.name, el.getAttribute("class"),
        ...[...el.attributes].filter((a) => a.name.startsWith("data-") && !a.name.startsWith("data-pebs-x")).map((a) => `${a.name}=${a.value}`)].join("|");
      const m = merkmal(alt);
      const gleich = [...this.wurzel.querySelectorAll("input, textarea")].filter((el) => merkmal(el) === m);
      if (gleich.length === 1) {
        try {
          gleich[0].focus({ preventScroll: true });
        } catch (x) {
          /* nichts */
        }
      }
    }

    // Strg+Z gleich nach dem Leeren holt den Text zurück
    taste(e) {
      const el = e.target;
      if (!el || el._pebsLeerAlt === undefined || el.value !== "") return;
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || String(e.key).toLowerCase() !== "z") return;
      e.preventDefault();
      const alt = el._pebsLeerAlt;
      delete el._pebsLeerAlt;
      el.value = alt;
      const offen = el._pebsLeerOffen;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
      if (!offen) el.dispatchEvent(new Event("change", { bubbles: true })); // war das Leeren schon gemeldet, auch das Zurückholen
    }

    // Maus über dem ✕: Hand als Zeiger, ✕ dunkler
    zeiger(e) {
      const el = e && e.pointerType === "mouse" && PebsLeeren.feld(e.target) && this.sichtbar(e.target, e) && this.imX(e.target, e)
        ? e.target : null;
      if (el === this.ueber) return;
      if (this.ueber) this.ueber.removeAttribute("data-pebs-x-ueber");
      this.ueber = el;
      if (el) el.setAttribute("data-pebs-x-ueber", "");
    }

    static stil() {
      const bild = (deckung) => `url("data:image/svg+xml,${encodeURIComponent(
        `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><circle cx='12' cy='12' r='10' fill='#7a7a7a' fill-opacity='${deckung}'/>`
        + "<path d='M8.2 8.2l7.6 7.6M15.8 8.2l-7.6 7.6' stroke='#fff' stroke-width='2.2' stroke-linecap='round'/></svg>")}")`;
      const v = '[data-pebs-x]:not([data-pebs-x="aus"]):not(:placeholder-shown):read-write';
      const zu = (z) => [`${v}:is(:focus, [data-pebs-x="suche"])${z}`];
      const ueber = (z) => [`${v}:hover${z}`];
      const regel = (sel, inhalt) => `${sel.join(", ")} { ${inhalt} }`;
      const an = `padding-right:30px !important; background-image:${bild(0.6)} !important; background-repeat:no-repeat !important;
        background-size:18px 18px !important; background-position:right 7px center !important; background-origin:padding-box !important;`;
      const eng = "padding-right:24px !important; background-size:15px 15px !important; background-position:right 5px center !important;";
      const oben = "background-position:right calc(7px + var(--pebs-x-rb, 0px)) top 7px !important;";
      const ohneDreher = "-webkit-appearance:none; appearance:none; margin:0;";
      return `
        ${regel(zu(""), an)}
        ${regel(zu("[data-pebs-x-eng]"), eng)}
        ${regel(zu("").map((s) => `textarea${s}`), oben)}
        ${regel(zu("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
        @media (any-hover: hover) {
          ${regel(ueber(""), an)}
          ${regel(ueber("[data-pebs-x-eng]"), eng)}
          ${regel(ueber("").map((s) => `textarea${s}`), oben)}
          ${regel(ueber("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
          ${v}[data-pebs-x-ueber] { cursor:pointer !important; background-image:${bild(0.9)} !important; }
        }
        textarea[data-pebs-x]:not([data-pebs-x="aus"]):read-write { padding-right:30px !important; }
        input[type="search"][data-pebs-x]:not([data-pebs-x="aus"])::-webkit-search-cancel-button { -webkit-appearance:none; appearance:none; display:none; }
      `;
    }
  }
  PebsLeeren.TYPEN = ["text", "search", "number", "email", "url", "tel", "password"];
  PebsLeeren.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „✕ zum Leeren“

  // ------------------------------------------------------------------ Markieren und kopieren (gleich in allen peBs-Karten)
  // Home Assistant sperrt im Dashboard das Markieren (hui-root: user-select:none). Der Baustein macht Texte und Zahlen der
  // Karte wieder markierbar (am Handy lange drücken, am Rechner ziehen oder doppelklicken); Knöpfe, Reiter und Schalter
  // bleiben ausgenommen. Solange etwas markiert oder ein Zettel offen ist, hält halten() das Neuzeichnen an und holt es
  // danach nach. Der Klick am Ende einer Markierung löst nichts aus. In Diagrammen öffnet ein Tipp auf einen Teil mit
  // data-tip (HTML) oder SVG-<title> einen Zettel mit den Werten: Er bleibt stehen, bis woanders getippt wird, lässt sich
  // markieren und kopiert mit „Kopieren“ alles. zeigen(html|{text}, ereignis, element[, behaelter]) öffnet ihn auch für eigene Tooltips.
  // Optionen: nurIn = nur diese Teile markierbar, tips = eigene Tooltips der Karte (bei offenem Zettel ausgeblendet),
  // aktionen = weitere Teile, die selbst etwas tun (dort kein Zettel), titel = auch der Hinweistext (title) von HTML-Teilen.
  class PebsMarkieren {
    constructor(wurzel, optionen = {}) {
      this.wurzel = wurzel;
      this.opt = optionen;
      this.wartet = new Map(); // aufgeschobenes Neuzeichnen, je Aufruf nur das letzte
      this.zettelEl = null;
      this.tippsBlatt = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsMarkieren.stil(optionen));
        const neu = [blatt];
        if (optionen.tips) {
          this.tippsBlatt = new CSSStyleSheet();
          this.tippsBlatt.replaceSync(`${optionen.tips} { visibility:hidden !important; }`);
          this.tippsBlatt.disabled = true;
          neu.push(this.tippsBlatt);
        }
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), ...neu];
      } catch (e) {
        /* ältere Browser: ohne eigenen Stil */
      }
      if (!wurzel || typeof wurzel.addEventListener !== "function") return; // ohne echtes DOM (Tests)
      wurzel.addEventListener("pointerdown", (e) => this._runter(e), true);
      wurzel.addEventListener("click", (e) => this._klickVorher(e), true);
      wurzel.addEventListener("click", (e) => this._klickNachher(e));
      PebsMarkieren.global();
    }

    static stil(o) {
      return `${o.nurIn || ":host"} { -webkit-user-select:text; user-select:text; -webkit-touch-callout:default; }
      ${PebsMarkieren.NICHT_MARKIERBAR} { -webkit-user-select:none; user-select:none; }
      input, textarea, [contenteditable]:not([contenteditable="false"]) { -webkit-user-select:text; user-select:text; }
      .pebs-mk-zettel { position:absolute; z-index:30; box-sizing:border-box; min-width:130px; max-width:min(300px, calc(100% - 8px));
        padding:8px 10px 6px; border-radius:10px; border:1px solid var(--divider-color, #ddd); text-align:left; white-space:normal;
        background:var(--card-background-color, var(--ha-card-background, #fff)); color:var(--primary-text-color, #212121);
        box-shadow:0 4px 14px rgba(0,0,0,.22); font-size:.82rem; line-height:1.4; font-weight:normal; letter-spacing:normal;
        -webkit-user-select:text; user-select:text; pointer-events:auto; cursor:auto; }
      .pebs-mk-inhalt { overflow-wrap:anywhere; }
      .pebs-mk-inhalt.pebs-mk-text { white-space:pre-line; }
      .pebs-mk-leiste { display:flex; justify-content:flex-end; gap:6px; margin-top:6px; }
      .pebs-mk-zettel button { all:unset; display:inline-flex; align-items:center; box-sizing:border-box; padding:3px 10px; min-height:26px;
        border-radius:13px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.78rem; line-height:1.2;
        color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
      .pebs-mk-zettel button:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
      .pebs-mk-zettel button.pebs-mk-zu { color:var(--secondary-text-color, #727272); }`;
    }

    // Markierter Text in dieser Karte?
    markiert() {
      let s = null;
      try {
        s = this.wurzel.getSelection ? this.wurzel.getSelection() : document.getSelection();
      } catch (e) {
        s = null;
      }
      if (!s || s.isCollapsed || !s.rangeCount || !String(s).trim()) return false;
      const drin = (n) => !!n && (n === this.wurzel.host || this.wurzel.contains(n));
      if (drin(s.anchorNode) || drin(s.focusNode)) return true;
      try {
        const r = s.getComposedRanges ? s.getComposedRanges({ shadowRoots: [this.wurzel] })[0] : null;
        return !!r && (drin(r.startContainer) || drin(r.endContainer));
      } catch (e) {
        return false;
      }
    }

    belegt() {
      if (this.zettelEl && !this.zettelEl.isConnected) this.zettelZu(false);
      return !!this.zettelEl || this.markiert();
    }

    // Am Anfang des Neuzeichnens: if (this._mk.halten(() => this._render())) return; – später kommt jeder Aufruf einmal dran
    halten(weiter) {
      if (!this.belegt()) return false;
      const k = String(weiter);
      this.wartet.delete(k);
      this.wartet.set(k, weiter);
      PebsMarkieren.wartende.add(this);
      return true;
    }

    nachholen() {
      if (PebsMarkieren.unten || this.belegt()) return;
      PebsMarkieren.wartende.delete(this);
      const alle = [...this.wartet.values()];
      this.wartet.clear();
      alle.forEach((f) => {
        try {
          f();
        } catch (e) {
          console.error(e);
        }
      });
    }

    // Knopf antippen beendet die Markierung, damit er wirkt; in Text tippen erledigt der Browser selbst
    _runter(e) {
      if (e.button || !this.markiert()) return;
      let weg = !!this.opt.nurIn;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) {
          weg = true;
          break;
        }
        const st = getComputedStyle(el);
        const us = st.userSelect || st.webkitUserSelect;
        if (us && us !== "auto") {
          weg = us === "none";
          break;
        }
      }
      if (weg) {
        try {
          document.getSelection().removeAllRanges();
        } catch (e2) {
          /* nichts */
        }
      }
    }

    // Ende einer Markierung (ziehen, doppelt oder dreifach klicken): nicht auf- und zuklappen oder auswählen
    _klickVorher(e) {
      if (e.button || !this.markiert()) return;
      let zusammenfassung = false;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) return;
        if (el.localName === "summary") zusammenfassung = true;
      }
      e.stopImmediatePropagation();
      e.stopPropagation();
      if (zusammenfassung) e.preventDefault();
    }

    _klickNachher(e) {
      if (e.button || this.markiert()) return;
      let quelle = null;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.classList.contains("pebs-mk-zettel") || el.matches(PebsMarkieren.AKTION)) return;
        if (this.opt.aktionen && el.matches(this.opt.aktionen)) return;
        if (!quelle) quelle = PebsMarkieren.quelle(el, this.opt.titel);
      }
      if (!quelle) return;
      // erst nach den Klick-Handlern der Karte: zeichnet sie dabei neu, war es eine Aktion – dann kein Zettel
      const pfad = e.composedPath();
      const ort = { clientX: e.clientX, clientY: e.clientY, composedPath: () => pfad };
      setTimeout(() => {
        if (quelle.el.isConnected && !this.markiert()) {
          this.zeigen(quelle.html != null ? quelle.html : { text: quelle.text }, ort, quelle.el);
        }
      }, 0);
    }

    static quelle(el, mitTitel) {
      const tip = el.getAttribute("data-tip");
      if (tip && tip.trim()) return { el, html: tip };
      if (typeof SVGElement !== "undefined" && el instanceof SVGElement) {
        const t = [...el.children].find((k) => k.localName === "title");
        const text = t ? t.textContent.trim() : "";
        if (text) return { el, text };
      }
      const titel = mitTitel ? (el.getAttribute("title") || "").trim() : "";
      return titel ? { el, text: titel } : null;
    }

    // Zettel mit den Werten (html: Text mit HTML der Karte, sonst { text }); behaelter: wohin (auch die Wurzel selbst)
    zeigen(inhaltWert, ereignis, el, behaelter) {
      this.zettelZu(false);
      const pfad = ereignis && ereignis.composedPath ? ereignis.composedPath() : [];
      // Kind ohne eigenes Schatten-DOM (dort würde der Zettel nicht gezeigt), sonst die Wurzel selbst
      const ohne = (x) => x && x.nodeType === 1 && !x.shadowRoot && !/^(style|link|script|template)$/.test(x.localName);
      behaelter = behaelter
        || pfad.find((x) => x && x.localName === "ha-card" && this.wurzel.contains(x))
        || (el && el.closest && el.closest("ha-card"))
        || this.wurzel.querySelector("ha-card")
        || [...this.wurzel.children].find(ohne)
        || this.wurzel;
      const mass = behaelter.host || behaelter; // an der Wurzel selbst: an der Karte messen
      const z = document.createElement("div");
      z.className = "pebs-mk-zettel";
      z.setAttribute("role", "dialog");
      z.setAttribute("aria-label", "Werte");
      z.innerHTML = '<div class="pebs-mk-inhalt"></div><div class="pebs-mk-leiste">'
        + '<button type="button" class="pebs-mk-kopieren">Kopieren</button>'
        + '<button type="button" class="pebs-mk-zu" title="Schließen" aria-label="Schließen">✕</button></div>';
      const inhalt = z.firstElementChild;
      if (typeof inhaltWert === "string") inhalt.innerHTML = inhaltWert;
      else {
        inhalt.textContent = (inhaltWert && inhaltWert.text) || "";
        inhalt.classList.add("pebs-mk-text");
      }
      z.querySelector(".pebs-mk-kopieren").addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const k = ev.currentTarget;
        const ok = await PebsMarkieren.kopieren(inhalt.innerText.trim());
        k.textContent = ok ? "✓ Kopiert" : "✗ Nicht kopiert";
        clearTimeout(k._uhr);
        k._uhr = setTimeout(() => { k.textContent = "Kopieren"; }, 1800);
      });
      z.querySelector(".pebs-mk-zu").addEventListener("click", (ev) => {
        ev.stopPropagation();
        this.zettelZu();
      });
      if (getComputedStyle(mass).position === "static") mass.style.position = "relative";
      behaelter.appendChild(z);
      this.zettelEl = z;
      PebsMarkieren.offen.add(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = false;
      this._legen(z, mass, ereignis, el);
    }

    _legen(z, b, e, el) {
      const er = el && el.getBoundingClientRect ? el.getBoundingClientRect() : b.getBoundingClientRect();
      const x = e && e.clientX ? e.clientX : er.left + er.width / 2;
      const y = e && e.clientY ? e.clientY : er.top + er.height / 2;
      const br = b.getBoundingClientRect();
      const ox = br.left + b.clientLeft;
      const oy = br.top + b.clientTop;
      const zb = z.offsetWidth;
      const zh = z.offsetHeight;
      const bb = b.clientWidth;
      const bh = b.clientHeight;
      const links = Math.max(4, Math.min(x - ox - zb / 2, bb - zb - 4));
      let oben = y - oy + 16;
      if (oben + zh > bh - 4 && y - oy - zh - 16 >= 4) oben = y - oy - zh - 16;
      const st = getComputedStyle(b);
      const schneidet = st.overflowX !== "visible" || st.overflowY !== "visible";
      if (schneidet && (oben + zh > bh - 2 || oben < 2 || zb > bb - 8)) {
        // Karte zu klein und schneidet ab: über allem am Bildschirm festmachen
        z.style.position = "fixed";
        const fl = Math.max(4, Math.min(x - zb / 2, window.innerWidth - zb - 4));
        const fo = y + 16 + zh > window.innerHeight - 4 ? Math.max(4, y - zh - 16) : y + 16;
        z.style.left = `${fl}px`;
        z.style.top = `${fo}px`;
        const ist = z.getBoundingClientRect(); // ein Vorfahr mit transform verschiebt „fixed“ – ausgleichen
        z.style.left = `${2 * fl - ist.left}px`;
        z.style.top = `${2 * fo - ist.top}px`;
        return;
      }
      z.style.left = `${links}px`;
      z.style.top = `${oben}px`;
    }

    zettelZu(nachholen = true) {
      if (this.zettelEl) this.zettelEl.remove();
      this.zettelEl = null;
      PebsMarkieren.offen.delete(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = true;
      if (nachholen) PebsMarkieren.spaeter();
    }

    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (e) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (e) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    static spaeter(ms = 150) {
      clearTimeout(PebsMarkieren.uhr);
      PebsMarkieren.uhr = setTimeout(() => [...PebsMarkieren.wartende].forEach((m) => m.nachholen()), ms);
    }

    static global() {
      if (PebsMarkieren.bereit || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
      PebsMarkieren.bereit = true;
      document.addEventListener("selectionchange", () => PebsMarkieren.spaeter());
      window.addEventListener("pointerdown", (e) => {
        PebsMarkieren.unten = true;
        const pfad = e.composedPath();
        [...PebsMarkieren.offen].forEach((m) => {
          if (!pfad.includes(m.zettelEl)) m.zettelZu();
        });
        // Tipp außerhalb einer wartenden Karte beendet deren Markierung – wo nichts markierbar ist, hebt der Browser
        // sie sonst nicht auf und die Karte bliebe angehalten
        if (!e.button) {
          [...PebsMarkieren.wartende].forEach((m) => {
            if (!pfad.includes(m.wurzel.host) && m.markiert()) {
              try {
                document.getSelection().removeAllRanges();
              } catch (e2) {
                /* nichts */
              }
            }
          });
        }
      }, true);
      const hoch = () => {
        PebsMarkieren.unten = false;
        PebsMarkieren.spaeter(300);
      };
      window.addEventListener("pointerup", hoch, true);
      window.addEventListener("pointercancel", hoch, true);
      window.addEventListener("keydown", (e) => {
        if (e.key === "Escape") [...PebsMarkieren.offen].forEach((m) => m.zettelZu());
      }, true);
    }
  }
  PebsMarkieren.wartende = new Set();
  PebsMarkieren.offen = new Set();
  PebsMarkieren.unten = false;
  PebsMarkieren.LEER = { halten: () => false, zeigen() {}, zettelZu() {}, markiert: () => false };
  PebsMarkieren.STEUERUNG = "button, a[href], input, select, textarea, label, option, [role=tab], [role=link], [role=menuitem], "
    + "[role=option], [role=checkbox], [role=switch], [role=slider], [contenteditable]:not([contenteditable=false]), ha-icon-button, "
    + "ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-select, ha-textfield, ha-slider, ha-formfield";
  PebsMarkieren.AKTION = `${PebsMarkieren.STEUERUNG}, summary, [role=button], [data-aktion], [data-action], [data-a], [data-tab], [data-pick], [onclick]`;
  PebsMarkieren.NICHT_MARKIERBAR = "button, label, select, option, [role=tab], [role=switch], [role=checkbox], [draggable=true], "
    + "ha-icon, ha-svg-icon, ha-state-icon, ha-icon-button, ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-slider, ha-select";
  // ------------------------------------------------------------------ Ende „Markieren und kopieren“

  // ------------------------------------------------------------------ Weitergeben (gleich in allen peBs-Karten)
  // Unter jeder Einschätzung und jedem Eintrag – Befunden, Hinweisen, Empfehlungen, Fristen, Buchungen, Antworten von
  // Claude … – stehen vier Knöpfe: „Kopieren“ legt Titel und Text in die Zwischenablage (auch ohne HTTPS). „Teilen“ schickt
  // sie an eine App: in der Android-App von Home Assistant über die Android-Auswahl „Teilen mit …“ (ein intent:-Link, den
  // die App an Android weiterreicht), im Browser mit HTTPS über die Teilen-Funktion des Systems, sonst wird kopiert.
  // „Als Aufgabe“ öffnet das Formular „Neue Aufgabe“ von peBs Familienaufgaben vorausgefüllt über der Seite (ohne
  // Familienaufgaben fehlt der Knopf). „Claude fragen“ schickt eine Frage samt Text des Eintrags an den peBs Assistenten
  // (Dienst frage); dieselbe Claude-Aufgabe, die dort die Dokumente auswertet, beantwortet sie. Frage, Stand und Antwort
  // stehen danach unter dem Eintrag (Websocket pebs_assistent/fragen) – die Antwort wieder mit Kopieren, Teilen, Als
  // Aufgabe. Unter der letzten Antwort steht „Antworten“: Das Feld öffnet sich genau dort, die Antwort geht mit
  // antwort_auf als weitere Frage zum selben Eintrag (Assistent ab 1.68.0). Mit erledigen = { domain, ziel, was } – nur
  // bei Einträgen, die sich abhaken lassen, z. B. offenen Hinweisen – darf Claude den Eintrag abhaken, wenn die Frage
  // sagt, dass er erledigt ist: Der Assistent ruft dann <domain>.eintrag_erledigt auf (ziel, auftrag, grund, antwort →
  // ok, text, ziele); das Ergebnis steht unter der Antwort, mit „Rückgängig“ (Dienst auftrag, aktion erledigt_zurueck).
  // Angelegte Aufgaben merkt sich peBs Familienaufgaben (ab 1.13.0, Feld „verweis“ = Schlüssel des Eintrags,
  // Dienst verweise): Unter dem Eintrag steht dann auf jedem Gerät „Als Aufgabe angelegt: …“ mit Link, erledigte mit
  // „erledigt“, gelöschte nicht mehr (bei älteren Fassungen nur auf dem Gerät, das sie angelegt hat).
  // Karte: PebsWeitergeben.knoepfe(this, { id, titel, text, quelle, tags, aufgabe, notiz, kopieren, betreff, frist,
  // geplant, fragen, dom }[, { klasse, kompakt }]) gibt die Leiste als HTML zurück – id = fester Schlüssel des Eintrags
  // (sonst der Titel), quelle = Name der Integration, aufgabe = Titel der Aufgabe (sonst titel), notiz = Notiz der Aufgabe
  // (sonst Titel, Text und Herkunft), kopieren = nur dieser Text beim Kopieren, frist bzw. geplant = Frist bzw. Termin der
  // Aufgabe (JJJJ-MM-TT; vergangene Daten bleiben leer), fragen: false = ohne „Claude fragen“ (z. B. wo die Karte eigene
  // Rückfragen hat), dom: true bzw. ein CSS-Selektor = den Text erst beim Tippen aus dem umgebenden Bereich lesen (was
  // dort zu sehen ist, ohne Knöpfe und Eingabefelder) – für Abschnitte, deren Text sich schwer zusammensetzen lässt.
  // Klicks und Eingaben fängt der Baustein selbst an this.shadowRoot ab, in der Erfassungsphase – so klappt ein
  // umgebender Klick-Bereich nichts auf oder zu. PebsWeitergeben.text(...teile) setzt Zeilen ohne leere Teile zusammen.
  class PebsWeitergeben {
    static knoepfe(karte, e, opt = {}) {
      if (!karte || !e || !(e.titel || e.text)) return "";
      const k = PebsWeitergeben.schluessel(e);
      PebsWeitergeben.ablegen(karte, k, e);
      PebsWeitergeben.binden(karte);
      if (!PebsWeitergeben.karten) PebsWeitergeben.karten = new Set();
      PebsWeitergeben.karten.add(karte);
      PebsWeitergeben.verweiseLaden(karte);
      const esc = PebsWeitergeben.esc;
      const knopf = (art, icon, text, hinweis) => `<button type="button" class="pebs-wg-knopf" data-pebs-wg="${art}" data-pebs-wg-k="${k}" title="${esc(hinweis)}"><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
      const fragen = PebsWeitergeben.fragenDa(karte, e);
      if (fragen) PebsWeitergeben.fragenLaden(karte, e.quelle);
      const klassen = ["pebs-wg", opt.klasse || "", opt.kompakt ? "pebs-wg-kompakt" : ""].filter(Boolean).join(" ");
      return `<div class="${esc(klassen)}" data-pebs-wg-leiste="${k}">`
        + knopf("kopieren", "mdi:content-copy", "Kopieren", "Text in die Zwischenablage kopieren")
        + knopf("teilen", "mdi:share-variant", "Teilen", "An eine App senden, z. B. WhatsApp oder E-Mail")
        + (PebsWeitergeben.aufgabenDa(karte) ? knopf("aufgabe", "mdi:clipboard-plus-outline", "Als Aufgabe", "Als Aufgabe in peBs Familienaufgaben anlegen – das Formular öffnet sich vorausgefüllt") : "")
        + (fragen ? knopf("fragen", "mdi:chat-question-outline", "Claude fragen", "Frage zu diesem Eintrag an Claude – die Antwort erscheint hier") : "")
        + `<div class="pebs-wg-unten" data-pebs-wg-unten="${k}">${PebsWeitergeben.untenHtml(karte, k, e)}</div></div>`;
    }

    // Zeilen zusammensetzen: leere Teile fallen weg, Listen werden aufgelöst
    static text(...teile) {
      return teile.flat(3).map((t) => (t === null || t === undefined || t === false ? "" : String(t).trim())).filter(Boolean).join("\n");
    }

    static schluessel(e) {
      const s = `${e.quelle || ""}|${e.id || e.titel || e.text || ""}`;
      let h = 0x811c9dc5;
      for (let i = 0; i < s.length; i += 1) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 0x01000193) >>> 0;
      }
      return `w${h.toString(36)}`;
    }

    static ablegen(karte, k, e) {
      if (!karte.__pebsWg) karte.__pebsWg = new Map();
      const m = karte.__pebsWg;
      m.delete(k);
      m.set(k, e);
      if (m.size > 800) [...m.keys()].slice(0, 400).forEach((alt) => m.delete(alt));
    }

    static binden(karte) {
      const w = karte.shadowRoot;
      if (!w || typeof w.addEventListener !== "function") return;
      if (!w.__pebsWgBlatt) {
        try {
          w.__pebsWgBlatt = new CSSStyleSheet();
          w.__pebsWgBlatt.replaceSync(PebsWeitergeben.STIL);
        } catch (x) {
          w.__pebsWgBlatt = "ohne"; // ältere Browser: ohne eigenen Stil
        }
      }
      // Setzt eine Karte ihre Stile später neu, den eigenen wieder dazunehmen
      if (w.__pebsWgBlatt !== "ohne" && Array.isArray(w.adoptedStyleSheets) && !w.adoptedStyleSheets.includes(w.__pebsWgBlatt)) {
        try {
          w.adoptedStyleSheets = [...w.adoptedStyleSheets, w.__pebsWgBlatt];
        } catch (x) {
          /* ohne eigenen Stil */
        }
      }
      if (w.__pebsWgAn) return;
      w.__pebsWgAn = true;
      w.addEventListener("click", (ev) => {
        const el = ev.target && ev.target.closest ? ev.target.closest("[data-pebs-wg]") : null;
        if (el) {
          ev.preventDefault();
          ev.stopPropagation();
          PebsWeitergeben.klick(karte, el);
        } else if (ev.target && ev.target.closest && ev.target.closest(".pebs-wg-form")) {
          ev.stopPropagation(); // Tipp ins Frage-Feld: nichts auf- oder zuklappen
        }
      }, true);
      // Eingaben im Frage-Feld merken (übersteht das Neuzeichnen der Karte) und nicht an die Karte weitergeben
      const eingabe = (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || !el.dataset.pebsWgFeld) return;
        ev.stopPropagation();
        const f = karte.__pebsWgFrage;
        if (f) f[el.dataset.pebsWgFeld] = el.value;
        PebsWeitergeben.schreibmarke(karte, el);
      };
      w.addEventListener("input", eingabe, true);
      w.addEventListener("change", eingabe, true);
      w.addEventListener("keydown", (ev) => {
        if (ev.target && ev.target.dataset && ev.target.dataset.pebsWgFeld) ev.stopPropagation();
      }, true);
      ["focusin", "keyup", "pointerup"].forEach((art) => w.addEventListener(art, (ev) => PebsWeitergeben.schreibmarke(karte, ev.target), true));
      // Verlässt man das Frage-Feld selbst (es ist danach noch da), bleibt es beim Neuzeichnen unausgewählt
      w.addEventListener("focusout", (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
        setTimeout(() => {
          const f = karte.__pebsWgFrage;
          if (f && el.isConnected && w.activeElement !== el) f.tippt = 0;
        }, 0);
      }, true);
      // Zeichnet die Karte neu, während im Frage-Feld getippt wird: Feld wieder auswählen, Schreibmarke an dieselbe Stelle
      if (!w.__pebsWgBeobachter && typeof MutationObserver === "function") {
        w.__pebsWgBeobachter = new MutationObserver(() => {
          const f = karte.__pebsWgFrage;
          if (!f || !f.tippt || Date.now() - f.tippt > 300000) return;
          const feld = w.querySelector(`[data-pebs-wg-unten="${f.k}"] textarea`);
          if (!feld || w.activeElement === feld || (w.activeElement && w.activeElement !== feld)) return;
          const pos = Math.min(typeof f.pos === "number" ? f.pos : feld.value.length, feld.value.length);
          try {
            feld.focus({ preventScroll: true }); // löst „focusin“ aus und würde die Stelle überschreiben – daher vorher gemerkt
            feld.setSelectionRange(pos, pos);
            f.pos = pos;
          } catch (x) {
            /* Feld nicht auswählbar */
          }
        });
        w.__pebsWgBeobachter.observe(w, { childList: true, subtree: true });
      }
    }

    // Merkt, dass im Frage-Feld getippt wird, und wo die Schreibmarke steht
    static schreibmarke(karte, el) {
      if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
      const f = karte.__pebsWgFrage;
      if (!f) return;
      f.tippt = Date.now();
      if (typeof el.selectionStart === "number") f.pos = el.selectionStart;
    }

    static async klick(karte, el) {
      const art = el.dataset.pebsWg;
      if (art === "oeffnen") {
        PebsWeitergeben.navigieren(el.getAttribute("href"));
        return;
      }
      if (el.disabled) return;
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      if (art === "frage-weg") {
        await PebsWeitergeben.frageWeg(karte, el);
        return;
      }
      if (art === "erledigt-zurueck") {
        await PebsWeitergeben.erledigtZurueck(karte, el);
        return;
      }
      if (!e) return;
      if (e.dom) {
        e.text = PebsWeitergeben.bereichText(el, e);
        if (e.text.startsWith(`${e.titel}\n`)) e.text = e.text.slice(e.titel.length + 1);
      }
      if (art === "kopieren") {
        const ok = await PebsWeitergeben.kopieren(PebsWeitergeben.kopierText(e));
        PebsWeitergeben.meldung(karte, el, ok ? "Kopiert" : "Kopieren ging nicht", ok);
      } else if (art === "teilen") {
        await PebsWeitergeben.teilen(karte, el, e);
      } else if (art === "aufgabe") {
        await PebsWeitergeben.alsAufgabe(karte, el, e, k);
      } else if (art === "fragen") {
        PebsWeitergeben.fragenFormular(karte, k);
      } else if (art === "antworten") {
        PebsWeitergeben.fragenFormular(karte, k, el.dataset.pebsWgQ || "");
      } else if (art === "fragen-zu") {
        karte.__pebsWgFrage = null;
        PebsWeitergeben.aktualisieren(karte, k);
      } else if (art === "senden") {
        await PebsWeitergeben.fragenSenden(karte, el, e, k);
      }
    }

    // Sichtbarer Text des Bereichs um die Leiste (ohne Knöpfe, Felder, Symbole und Erklärungen)
    static bereichText(el, e) {
      const leiste = el && el.closest ? el.closest("[data-pebs-wg-leiste]") : null;
      if (!leiste) return e.text || "";
      const wurzel = (typeof e.dom === "string" && leiste.closest(e.dom)) || leiste.parentElement;
      return PebsWeitergeben.domText(wurzel);
    }

    static domText(wurzel) {
      if (!wurzel) return "";
      const BLOCK = /^(DIV|P|LI|TR|H[1-6]|SECTION|TABLE|THEAD|TBODY|UL|OL|DL|DT|DD|DETAILS|SUMMARY|FIGURE|ARTICLE|HEADER|FOOTER|BLOCKQUOTE|PRE|HA-CARD)$/;
      const WEG = /^(BUTTON|SELECT|OPTION|INPUT|TEXTAREA|SCRIPT|STYLE|SVG|HA-ICON|DATALIST|TEMPLATE|CANVAS|IMG)$/;
      // Anzeigeart laut Stil: Ausgeblendetes fällt weg; Kästchen in der Zeile (Chips, Marken) bekommen Abstand
      const anzeige = (n) => {
        try {
          return typeof getComputedStyle === "function" && n.isConnected ? getComputedStyle(n).display || "" : "";
        } catch (_) {
          return "";
        }
      };
      let aus = "";
      const gehe = (n) => {
        if (n.nodeType === 3) {
          aus += n.nodeValue.replace(/\s+/g, " ");
          return;
        }
        if (n.nodeType !== 1) return;
        const t = String(n.tagName).toUpperCase();
        const kl = n.classList;
        if (WEG.test(t) || (kl && (kl.contains("pebs-wg") || kl.contains("pebs-hilfe") || kl.contains("pebs-mk-zettel")))) return;
        if (t === "BR") {
          aus += "\n";
          return;
        }
        const d = n === wurzel ? "" : anzeige(n);
        if (d === "none") return;
        const block = BLOCK.test(t);
        const kaestchen = !block && d !== "" && d !== "inline" && d !== "contents" && !/^table-/.test(d);
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
        if (t === "DETAILS" && !n.open) {
          const kopf = [...n.children].find((c) => String(c.tagName).toUpperCase() === "SUMMARY");
          if (kopf) gehe(kopf);
          aus += "\n";
          return;
        }
        n.childNodes.forEach(gehe);
        if (t === "TH") aus += ": ";
        else if (t === "TD") aus += "  ";
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
      };
      gehe(wurzel);
      return aus.split("\n").map((z) => z.replace(/[ \t]+/g, " ").trim()).filter(Boolean).join("\n");
    }

    static kopierText(e) {
      if (e.kopieren !== undefined && e.kopieren !== null) return String(e.kopieren);
      return [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean).join("\n\n");
    }

    static teilText(e) {
      const teile = [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean);
      if (e.quelle) teile.push(`– aus ${e.quelle} (Home Assistant)`);
      return teile.join("\n\n");
    }

    static kuerzen(t, n) {
      const x = String(t || "").trim();
      return x.length <= n ? x : `${x.slice(0, n - 1).trimEnd()}…`;
    }

    // Zwischenablage – ohne HTTPS (lokale Adresse, VPN) gibt es navigator.clipboard nicht, dann über ein Textfeld
    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (x) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      try {
        feld.setSelectionRange(0, text.length);
      } catch (x) {
        /* nicht überall nötig */
      }
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (x) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    // Android-App von Home Assistant (WebView mit der Schnittstelle „externalApp“)
    static androidApp() {
      const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
      return !!window.externalApp || (/Android/i.test(ua) && /Home ?Assistant\//i.test(ua));
    }

    // Die WebView der Android-App kennt navigator.share nicht – dort öffnet ein intent:-Link die Auswahl „Teilen mit …“
    static async teilen(karte, el, e) {
      const titel = e.betreff || e.titel || "";
      const text = PebsWeitergeben.teilText(e);
      if (PebsWeitergeben.androidApp()) {
        const k = encodeURIComponent;
        window.location.href = `intent:#Intent;action=android.intent.action.SEND;type=text/plain;S.android.intent.extra.SUBJECT=${k(titel)};S.android.intent.extra.TEXT=${k(text)};end`;
        return;
      }
      if (navigator.share) {
        try {
          await navigator.share({ title: titel, text });
          return;
        } catch (err) {
          if (err && err.name === "AbortError") return; // Auswahl geschlossen
        }
      }
      const ok = await PebsWeitergeben.kopieren(text);
      PebsWeitergeben.meldung(karte, el, ok ? "Kopiert – in der App einfügen" : "Teilen geht hier nicht", ok);
    }

    static aufgabenDa(karte) {
      const h = karte && karte._hass;
      return !!((h && h.services && h.services.familienaufgaben)
        || (typeof customElements !== "undefined" && customElements.get(PebsWeitergeben.FA_KARTE)));
    }

    // Sprunglink zur Aufgabe auf der Seite mit der Karte von peBs Familienaufgaben (Option „Link“ der Integration)
    static faLink(hass, id) {
      const st = (hass && hass.states) || {};
      let s = st["sensor.familienaufgaben"];
      if (!s) {
        const n = Object.keys(st).find((x) => x.startsWith("sensor.familienaufgaben") && "in_planung" in ((st[x] && st[x].attributes) || {}));
        s = n ? st[n] : null;
      }
      const basis = (s && s.attributes && s.attributes.link) || "/familienaufgaben";
      return `${basis}${basis.includes("?") ? "&" : "?"}aufgabe=${encodeURIComponent(id)}`;
    }

    // Formular von peBs Familienaufgaben vorausgefüllt über dieser Seite (ab Familienaufgaben 1.10.0); ältere Fassungen
    // legen nach Rückfrage direkt an. Abbrechen, Schließen oder die Zurück-Taste legen nichts an.
    static async alsAufgabe(karte, el, e, k) {
      const hass = karte._hass;
      const vorlage = {
        titel: PebsWeitergeben.kuerzen(String(e.aufgabe || e.titel || e.text || "").replace(/\s+/g, " "), 120),
        notiz: PebsWeitergeben.kuerzen(e.notiz || PebsWeitergeben.teilText(e), 5000),
        tags: Array.isArray(e.tags) ? e.tags : e.tags ? [e.tags] : [],
        quelle: e.quelle || "",
        verweis: k,
      };
      const tag = (x) => (/^\d{4}-\d{2}-\d{2}$/.test(String(x || "")) ? String(x) : "");
      if (tag(e.frist)) vorlage.frist = tag(e.frist);
      if (tag(e.geplant)) vorlage.geplant = tag(e.geplant);
      const K = typeof customElements !== "undefined" ? customElements.get(PebsWeitergeben.FA_KARTE) : null;
      let r = null;
      el.disabled = true;
      try {
        if (K && typeof K.neueAufgabe === "function") {
          r = await K.neueAufgabe(hass, vorlage); // null = abgebrochen
        } else if (hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.speichern) {
          // eslint-disable-next-line no-alert
          if (!confirm(`Aufgabe „${vorlage.titel}“ in peBs Familienaufgaben anlegen?`)) return;
          const aufgabe = { titel: vorlage.titel, notiz: vorlage.notiz, tags: vorlage.tags, verweis: k };
          if (vorlage.frist && vorlage.frist >= PebsWeitergeben.heute()) aufgabe.frist = vorlage.frist;
          if (vorlage.geplant && vorlage.geplant >= PebsWeitergeben.heute()) aufgabe.geplant = vorlage.geplant;
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "speichern", service_data: { aufgabe }, return_response: true });
          const a = (w && w.response) || {};
          if (!a.ok || !a.aufgabe) throw new Error(a.fehler || "Speichern ging nicht.");
          r = { id: a.aufgabe.id, titel: a.aufgabe.titel };
          PebsWeitergeben.meldung(karte, el, "Aufgabe angelegt", true);
        } else {
          PebsWeitergeben.meldung(karte, el, "peBs Familienaufgaben fehlt", false);
        }
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (r && r.id) {
        const mitVerweis = !!(hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.verweise);
        PebsWeitergeben.merken(k, { id: r.id, titel: r.titel || vorlage.titel, link: r.link || PebsWeitergeben.faLink(hass, r.id), verweis: mitVerweis });
        PebsWeitergeben.aktualisieren(karte, k);
        PebsWeitergeben.verweiseLaden(karte, true);
      }
    }

    static heute() {
      const d = new Date();
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    // Angelegte Aufgaben aus peBs Familienaufgaben (ab 1.13.0): Verweis → { id, titel, status, link } – für alle Karten
    // der Seite zusammen, höchstens einmal je Minute (sofort = nach dem Anlegen); ohne den Dienst bleibt es beim Gerät
    static async verweiseLaden(karte, sofort = false) {
      const hass = karte && karte._hass;
      if (!hass || !hass.services || !hass.services.familienaufgaben || !hass.services.familienaufgaben.verweise) return;
      if (typeof hass.callWS !== "function") return;
      const s = PebsWeitergeben.server || (PebsWeitergeben.server = { zeit: 0, laeuft: null, liste: null });
      if (s.laeuft) {
        if (!sofort) return;
        await s.laeuft;
      }
      if (!sofort && Date.now() - s.zeit < 60000) return;
      const start = Date.now();
      s.zeit = start;
      s.laeuft = (async () => {
        try {
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "verweise", service_data: {}, return_response: true });
          const v = w && w.response && w.response.verweise;
          if (v && typeof v === "object") {
            s.liste = v;
            s.stand = start;
          }
        } catch (x) {
          /* ohne Liste: nur, was dieses Gerät sich gemerkt hat */
        }
      })();
      await s.laeuft;
      s.laeuft = null;
      for (const kk of [...(PebsWeitergeben.karten || [])]) {
        if (!kk.isConnected) PebsWeitergeben.karten.delete(kk);
        else if (kk.shadowRoot && typeof kk.shadowRoot.querySelectorAll === "function") {
          kk.shadowRoot.querySelectorAll("[data-pebs-wg-unten]").forEach((u) => PebsWeitergeben.angelegtZeigen(kk, u.dataset.pebsWgUnten));
        }
      }
    }

    // Aufgabe zu einem Eintrag: aus peBs Familienaufgaben (jedes Gerät), sonst was sich dieses Gerät gemerkt hat
    static angelegt(k) {
      const liste = PebsWeitergeben.server && PebsWeitergeben.server.liste;
      const a = liste && liste[k];
      if (a && a.id) return { id: a.id, titel: a.titel, link: a.link, erledigt: a.status === "erledigt" };
      const g = PebsWeitergeben.gemerkt()[k] || null;
      // mit Verweis angelegt, laut der Liste (geholt nach dem Anlegen) aber nicht mehr da: inzwischen gelöscht
      if (g && (g.verweis || g.server) && liste && (PebsWeitergeben.server.stand || 0) > (g.zeit || 0)) return null;
      return g;
    }

    static angelegtHtml(k) {
      const a = PebsWeitergeben.angelegt(k);
      if (!a || !a.link) return "";
      const esc = PebsWeitergeben.esc;
      return `<span class="pebs-wg-angelegt"><ha-icon icon="mdi:clipboard-check-outline"></ha-icon><span>Als Aufgabe angelegt: <a href="${esc(a.link)}" data-pebs-wg="oeffnen" title="In peBs Familienaufgaben öffnen">${esc(a.titel || "öffnen")}</a>${a.erledigt ? " · erledigt" : ""}</span></span>`;
    }

    // Nur den Hinweis „Als Aufgabe angelegt“ unter einer Leiste erneuern (das Frage-Feld bleibt, wie es ist)
    static angelegtZeigen(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const neu = PebsWeitergeben.angelegtHtml(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        const alt = u.querySelector(".pebs-wg-angelegt");
        if ((alt ? alt.outerHTML : "") === neu) return;
        if (alt) alt.remove();
        if (neu) u.insertAdjacentHTML("afterbegin", neu);
      });
    }

    // Angelegte Aufgaben je Eintrag auf diesem Gerät (Browser bzw. App) – peBs Familienaufgaben gleicht den Speicher ab,
    // daher nach 20 Sekunden neu lesen
    static gemerkt() {
      if (!PebsWeitergeben.liste || Date.now() - (PebsWeitergeben.listeZeit || 0) > 20000) {
        PebsWeitergeben.listeZeit = Date.now();
        let d = {};
        try {
          d = JSON.parse(window.localStorage.getItem(PebsWeitergeben.SPEICHER) || "{}") || {};
        } catch (x) {
          d = {};
        }
        PebsWeitergeben.liste = d && typeof d === "object" ? d : {};
      }
      return PebsWeitergeben.liste;
    }

    static merken(k, a) {
      PebsWeitergeben.liste = null; // andere Karten haben vielleicht inzwischen etwas gemerkt
      const d = PebsWeitergeben.gemerkt();
      d[k] = { ...a, zeit: Date.now() };
      const alle = Object.entries(d);
      if (alle.length > 300) alle.sort((x, y) => (x[1].zeit || 0) - (y[1].zeit || 0)).slice(0, alle.length - 300).forEach(([n]) => delete d[n]);
      try {
        window.localStorage.setItem(PebsWeitergeben.SPEICHER, JSON.stringify(d));
      } catch (x) {
        /* ohne Speicher nur bis zum Neuladen */
      }
    }

    // Unter den Knöpfen: angelegte Aufgabe, Hinweis nach dem Senden, Frage-Feld, Fragen mit Antworten
    static untenHtml(karte, k, e) {
      const esc = PebsWeitergeben.esc;
      let html = PebsWeitergeben.angelegtHtml(k);
      if (!e || e.fragen === false) return html;
      const h = PebsWeitergeben.hinweise.get(k);
      if (h && Date.now() - h.zeit < 120000) html += `<div class="pebs-wg-klein">${esc(h.text)}</div>`;
      const f = karte.__pebsWgFrage;
      if (f && f.k === k && !f.auf) html += PebsWeitergeben.formularHtml(f, k, e); // „Antworten“: unter der Antwort
      return html + PebsWeitergeben.fragenHtml(karte, k, e);
    }

    // Nach einer Änderung nur die Teile unter den Knöpfen neu zeichnen (die Karte selbst bleibt, wie sie ist)
    static aktualisieren(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        u.innerHTML = PebsWeitergeben.untenHtml(karte, k, e);
      });
    }

    // ---- Claude fragen (über den peBs Assistenten)

    static fragenDa(karte, e) {
      if (!e || e.fragen === false || !e.quelle) return false;
      const h = karte && karte._hass;
      if (!(h && h.services && h.services.pebs_assistent && h.services.pebs_assistent.frage)) return false;
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      return !(c && c.darf === false);
    }

    static fragenLaden(karte, herkunft, jetzt = false) {
      const hass = karte && karte._hass;
      if (!hass || typeof hass.callWS !== "function") return Promise.resolve();
      let c = PebsWeitergeben.fragenCache.get(herkunft);
      if (!c) {
        c = { zeit: 0, liste: [], darf: true, laedt: null, karten: new Set() };
        PebsWeitergeben.fragenCache.set(herkunft, c);
      }
      c.karten.add(karte);
      if (c.laedt) return c.laedt;
      if (!jetzt && Date.now() - c.zeit < 120000) return Promise.resolve();
      c.laedt = hass.callWS({ type: "pebs_assistent/fragen", herkunft }).then((r) => {
        c.liste = (r && r.fragen) || [];
        c.sofort = !!(r && r.sofort);
        c.naechster = (r && r.naechster_lauf) || "";
        c.darf = true;
      }).catch((err) => {
        if (err && (err.code === "unauthorized" || /unauthori/i.test(String(err.message || err.code || "")))) c.darf = false;
      }).finally(() => {
        c.zeit = Date.now();
        c.laedt = null;
        [...c.karten].forEach((kt) => {
          if (kt.isConnected === false) {
            c.karten.delete(kt);
            return;
          }
          (kt.__pebsWg ? [...kt.__pebsWg.entries()] : []).forEach(([k, e]) => {
            if (e.quelle === herkunft) PebsWeitergeben.aktualisieren(kt, k);
          });
        });
        // Offene Fragen: in einer Minute wieder nachsehen
        clearTimeout(c.uhr);
        if (c.karten.size && c.liste.some((f) => (f.auftraege || []).some((x) => PebsWeitergeben.OFFEN.includes(x.status)))) {
          c.uhr = setTimeout(() => {
            const kt = [...c.karten].find((x) => x.isConnected !== false);
            if (kt) PebsWeitergeben.fragenLaden(kt, herkunft, true);
          }, 60000);
        }
      });
      return c.laedt;
    }

    // auf = Kennung der Antwort von Claude, auf die man antwortet („Antworten“) – das Feld steht dann unter ihr
    static fragenFormular(karte, k, auf = "") {
      const alt = karte.__pebsWgFrage;
      karte.__pebsWgFrage = alt && alt.k === k && (alt.auf || "") === auf ? null : { k, text: "", wann: "sofort", auf };
      if (alt && alt.k !== k) PebsWeitergeben.aktualisieren(karte, alt.k);
      PebsWeitergeben.aktualisieren(karte, k);
      if (karte.__pebsWgFrage) {
        const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
        if (feld) feld.focus();
      }
    }

    static formularHtml(f, k, e) {
      const esc = PebsWeitergeben.esc;
      const c = PebsWeitergeben.fragenCache.get(e.quelle) || {};
      const optionen = [["sofort", c.sofort === false ? "Sofort (ohne Token: beim nächsten Lauf)" : "Sofort"], ["stunden:1", "In 1 Stunde"],
        ["stunden:3", "In 3 Stunden"], ["morgen", "Morgen früh"], ["lauf", "Mit dem nächsten Lauf"]];
      const platz = f.auf ? "Deine Antwort – z. B. „Passt so, ist für mich in Ordnung“"
        : "Frage an Claude zu diesem Eintrag – z. B. „Was ist das?“ oder „Was soll ich tun?“";
      const abhaken = e.erledigen ? " Schreibst du, dass die Sache für dich erledigt oder in Ordnung ist, hakt Claude den Eintrag selbst ab – mit „Rückgängig“ darunter." : "";
      return `<div class="pebs-wg-form${f.auf ? " pebs-wg-antwort" : ""}"><textarea data-pebs-wg-feld="text" rows="2" placeholder="${esc(platz)}">${esc(f.text || "")}</textarea>`
        + `<div class="pebs-wg-zeile"><select data-pebs-wg-feld="wann">${optionen.map(([w, t]) => `<option value="${w}"${w === f.wann ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`
        + `<button type="button" class="pebs-wg-knopf" data-pebs-wg="senden" data-pebs-wg-k="${k}"><ha-icon icon="mdi:send"></ha-icon><span>Senden</span></button>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="fragen-zu" data-pebs-wg-k="${k}"><span>Abbrechen</span></button></div>`
        + `<div class="pebs-wg-klein">${f.auf ? "Claude sieht dazu seine Antwort darüber und den Text dieses Eintrags." : "Claude bekommt dazu den Text dieses Eintrags (wie bei „Kopieren“) und kann in peBs Kontoauszüge und Paperless nachsehen – nur lesend."}${abhaken} Beantwortet wird über die Claude-Aufgabe des peBs Assistenten.</div></div>`;
    }

    static async fragenSenden(karte, el, e, k) {
      const f = karte.__pebsWgFrage || {};
      const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
      const text = String((feld && feld.value) || f.text || "").trim();
      if (!text) {
        PebsWeitergeben.meldung(karte, el, "Bitte eine Frage eingeben", false);
        return;
      }
      const [wann, stunden] = String(f.wann || "sofort").split(":");
      if (e.dom) e.text = PebsWeitergeben.bereichText(el, e);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({
          type: "call_service", domain: "pebs_assistent", service: "frage", return_response: true,
          service_data: {
            herkunft: e.quelle, schluessel: k, titel: PebsWeitergeben.kuerzen(e.titel || "", 160),
            kontext: PebsWeitergeben.kuerzen([e.titel, e.text].filter(Boolean).join("\n\n"), 4000), text, wann,
            ...(stunden ? { stunden: Number(stunden) } : {}), pfad: `${window.location.pathname}${window.location.search}`.slice(0, 300),
            ...(f.auf ? { antwort_auf: f.auf } : {}), ...(e.erledigen ? { erledigen: e.erledigen } : {}),
            ...(PebsWeitergeben.reiterVon(karte) ? { reiter: PebsWeitergeben.reiterVon(karte) } : {}),
          },
        });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Senden ging nicht.");
        karte.__pebsWgFrage = null;
        PebsWeitergeben.hinweise.set(k, { text: a.hinweis || "Gesendet.", zeit: Date.now() });
        PebsWeitergeben.aktualisieren(karte, k);
        await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
    }

    // ---- Fragen an Claude zählen (orange Zahl am Eintrag, am Bereich und am Reiter)

    static reiterVon(karte) {
      try {
        const r = karte && typeof karte.pebsReiter === "function" ? karte.pebsReiter() : "";
        const t = String(r || "").trim();
        return /^[^\s<>"'`\\/?#&]{1,40}$/.test(t) ? t : "";
      } catch (x) {
        return "";
      }
    }

    static claudeWerte(karte) {
      const h = karte && karte._hass;
      const st = h && h.states && h.states[PebsWeitergeben.CLAUDE_SENSOR];
      return (st && st.attributes) || {};
    }

    static claudeOffen(karte, ...eintraege) {
      const s = PebsWeitergeben.claudeWerte(karte).claude_schluessel;
      if (!s || typeof s !== "object") return 0;
      return eintraege.flat(4).filter(Boolean).reduce((n, e) => {
        const k = typeof e === "string" ? e : PebsWeitergeben.schluessel(e);
        return n + (Number(s[k]) || 0);
      }, 0);
    }

    static claudeAnzahl(karte, quelle, ...ids) {
      return PebsWeitergeben.claudeOffen(karte, ids.flat(4).filter((id) => id !== undefined && id !== null && id !== "").map((id) => ({ id: String(id), quelle })));
    }

    static claudeJeReiter(karte, quelle, reiter = [], rest = reiter[0]) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" && r[quelle] && typeof r[quelle] === "object" ? r[quelle] : {};
      const aus = {};
      reiter.forEach((x) => { aus[x] = 0; });
      Object.entries(q).forEach(([x, n]) => {
        const ziel = Object.prototype.hasOwnProperty.call(aus, x) ? x : rest;
        if (ziel !== undefined) aus[ziel] = (aus[ziel] || 0) + (Number(n) || 0);
      });
      return aus;
    }

    static claudeReiter(karte, quelle, reiter) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" ? r[quelle] : null;
      if (!q || typeof q !== "object") return 0;
      if (reiter === undefined || reiter === null) return Object.values(q).reduce((n, x) => n + (Number(x) || 0), 0);
      return Number(q[String(reiter)]) || 0;
    }

    static claudeZahl(karte, n, opt = {}) {
      const z = Number(n) || 0;
      if (z <= 0) return "";
      if (karte) PebsWeitergeben.binden(karte);
      const titel = opt.titel || `${z === 1 ? "1 Frage" : `${z} Fragen`} an Claude – offen oder die Antwort noch nicht gesehen`;
      return `<span class="pebs-claude-zahl" title="${PebsWeitergeben.esc(titel)}"><ha-icon icon="mdi:chat-question-outline"></ha-icon>${z > 99 ? "99+" : z}</span>`;
    }

    static claudeNeu(karte, hass) {
      const st = hass && hass.states && hass.states[PebsWeitergeben.CLAUDE_SENSOR];
      if (!karte || karte.__pebsClaudeObj === st) return false;
      karte.__pebsClaudeObj = st;
      const a = (st && st.attributes) || {};
      const stand = JSON.stringify([a.claude_schluessel || null, a.claude_reiter || null]);
      const erst = karte.__pebsClaudeStand === undefined;
      if (karte.__pebsClaudeStand === stand) return false;
      karte.__pebsClaudeStand = stand;
      return !erst;
    }

    static zeitText(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      const heute = new Date();
      const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
      if (d.toDateString() === heute.toDateString()) return `heute ${uhr}`;
      const morgen = new Date(heute.getTime() + 86400000);
      if (d.toDateString() === morgen.toDateString()) return `morgen ${uhr}`;
      return `${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${uhr}`;
    }

    static fragenHtml(karte, k, e) {
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      const f = c && (c.liste || []).find((x) => x.schluessel === k);
      if (!f || !(f.auftraege || []).length) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      const lauf = `beim nächsten Lauf${c.naechster ? ` (${zt(c.naechster)})` : ""}`;
      const liste = f.auftraege.slice(-5);
      const offenesFeld = karte.__pebsWgFrage && karte.__pebsWgFrage.k === k ? karte.__pebsWgFrage : null;
      return liste.map((x, i) => {
        const stand = {
          geplant: `geplant für ${zt(x.faellig)}`,
          faellig: x.wann === "lauf" || !c.sofort ? `kommt ${lauf} dran` : "Claude wird gestartet …",
          laeuft: `Claude arbeitet daran${x.gestartet ? ` (seit ${zt(x.gestartet)})` : ""}`,
          beantwortet: `beantwortet ${zt(x.beantwortet)}`,
          abgebrochen: "abgebrochen",
          fehler: x.fehler || "nicht beantwortet",
        }[x.status] || x.status;
        const neu = x.status === "beantwortet" && (!x.gelesen || PebsWeitergeben.neuGezeigt.has(x.id));
        if (x.status === "beantwortet" && !x.gelesen && !PebsWeitergeben.neuGezeigt.has(x.id)) {
          PebsWeitergeben.neuGezeigt.add(x.id);
          karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", service_data: { aktion: "gelesen", auftrag: x.id } }).catch(() => {});
        }
        const offen = PebsWeitergeben.OFFEN.includes(x.status);
        let html = `<div class="pebs-wg-auftrag${neu ? " pebs-wg-neu" : ""}"><div class="pebs-wg-q"><ha-icon icon="mdi:account-question-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.text)}</div><div class="pebs-wg-klein">${esc(stand)}${neu ? " · <b>neu</b>" : ""}</div></div></div>`;
        if (x.antwort) {
          const quellen = (x.quellen || []).map((q) => q.titel || (q.paperless_id ? `Paperless #${q.paperless_id}` : "")).filter(Boolean);
          const wg = PebsWeitergeben.knoepfe(karte, {
            id: `antwort:${x.id}`, titel: `Antwort von Claude: ${e.titel || ""}`, fragen: false, quelle: e.quelle, tags: e.tags,
            aufgabe: `${e.titel || ""}: ${String(x.text || "").split("\n")[0]}`, kopieren: x.antwort,
            text: [`Frage (${zt(x.erstellt)}):\n${x.text}`, `Antwort von Claude (${zt(x.beantwortet)}):\n${x.antwort}`, x.erledigt && x.erledigt.ok && !x.erledigt.zurueck ? `Von Claude abgehakt: ${x.erledigt.text}` : "", quellen.length ? `Quellen:\n${quellen.map((q) => `• ${q}`).join("\n")}` : "", `Zum Eintrag:\n${e.text || ""}`].filter(Boolean).join("\n\n"),
          }, { kompakt: true });
          html += `<div class="pebs-wg-a"><ha-icon icon="mdi:robot-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.antwort)}</div>${quellen.length ? `<div class="pebs-wg-klein">Quellen: ${esc(quellen.join(" · "))}</div>` : ""}${PebsWeitergeben.erledigtHtml(k, x)}${wg}</div></div>`;
        }
        // „Antworten“ nur unter der letzten Antwort – das Feld öffnet sich direkt darunter
        const antworten = i === liste.length - 1 && x.status === "beantwortet" ? `<button type="button" class="pebs-wg-knopf" data-pebs-wg="antworten" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Claude auf diese Antwort antworten – direkt hier"><ha-icon icon="mdi:reply-outline"></ha-icon><span>Antworten</span></button>` : "";
        html += `<div class="pebs-wg-zeile">${antworten}<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="frage-weg" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" data-pebs-wg-aktion="${offen ? "abbrechen" : "entfernen"}"><span>${offen ? "Abbrechen" : "Entfernen"}</span></button></div>`;
        if (offenesFeld && offenesFeld.auf === x.id) html += PebsWeitergeben.formularHtml(offenesFeld, k, e);
        return `${html}</div>`;
      }).join("");
    }

    static async frageWeg(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: el.dataset.pebsWgAktion, auftrag: el.dataset.pebsWgQ } });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Ab Assistent 1.68.0: Claude hat den Eintrag abgehakt (bzw. es ging nicht, bzw. es ist zurückgenommen)
    static erledigtHtml(k, x) {
      const r = x && x.erledigt;
      if (!r || !r.text) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      if (r.zurueck) return `<div class="pebs-wg-erl pebs-wg-erl-zurueck"><ha-icon icon="mdi:undo-variant"></ha-icon><span>${esc(r.zurueck_text || "Abhaken zurückgenommen")} · ${esc(zt(r.zurueck))}</span></div>`;
      if (!r.ok) return `<div class="pebs-wg-erl pebs-wg-erl-fehler"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>Nicht abgehakt: ${esc(r.text)}</span></div>`;
      return `<div class="pebs-wg-erl"><ha-icon icon="mdi:check-circle-outline"></ha-icon><span>${esc(String(r.text).replace(/\.\s*$/, ""))} – von Claude${r.zeit ? `, ${esc(zt(r.zeit))}` : ""}</span>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="erledigt-zurueck" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Den Eintrag wieder öffnen"><ha-icon icon="mdi:undo-variant"></ha-icon><span>Rückgängig</span></button></div>`;
    }

    static async erledigtZurueck(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: "erledigt_zurueck", auftrag: el.dataset.pebsWgQ } });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Zurücknehmen ging nicht.");
        PebsWeitergeben.hinweise.set(k, { text: a.text || "Zurückgenommen.", zeit: Date.now() });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Kurze Rückmeldung am Knopf (ist er inzwischen neu gezeichnet, am neuen)
    static meldung(karte, el, text, ok = true) {
      const w = karte.shadowRoot;
      if (el && !el.isConnected && w && typeof w.querySelector === "function") {
        el = w.querySelector(`[data-pebs-wg="${el.dataset.pebsWg}"][data-pebs-wg-k="${el.dataset.pebsWgK}"]`) || el;
      }
      if (!el || !el.isConnected) return;
      if (el.__pebsWgVorher === undefined) el.__pebsWgVorher = el.innerHTML;
      el.innerHTML = `<ha-icon icon="${ok ? "mdi:check" : "mdi:alert-circle-outline"}"></ha-icon><span>${PebsWeitergeben.esc(text)}</span>`;
      el.classList.toggle("pebs-wg-ok", !!ok);
      el.classList.toggle("pebs-wg-fehler", !ok);
      clearTimeout(el.__pebsWgUhr);
      el.__pebsWgUhr = setTimeout(() => {
        el.innerHTML = el.__pebsWgVorher;
        el.__pebsWgVorher = undefined;
        el.classList.remove("pebs-wg-ok", "pebs-wg-fehler");
      }, 2500);
    }

    static navigieren(pfad) {
      if (!pfad) return;
      if (/^https?:/i.test(pfad)) {
        window.open(pfad, "_blank", "noopener");
        return;
      }
      window.history.pushState(null, "", pfad);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }

    static esc(s) {
      return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }
  }
  PebsWeitergeben.FA_KARTE = "familienaufgaben-karte";
  PebsWeitergeben.SPEICHER = "pebs-weitergeben-aufgaben";
  PebsWeitergeben.OFFEN = ["geplant", "faellig", "laeuft"];
  PebsWeitergeben.liste = null;
  PebsWeitergeben.fragenCache = new Map(); // Herkunft → { zeit, liste, darf, sofort, naechster, laedt, karten, uhr }
  PebsWeitergeben.hinweise = new Map(); // Schlüssel → Hinweis nach dem Senden
  PebsWeitergeben.neuGezeigt = new Set(); // Antworten, die beim Zeigen neu waren (bleiben bis zum Neuladen markiert)
  PebsWeitergeben.CLAUDE_SENSOR = "sensor.pebs_assistent_in_arbeit"; // Zahlen der Fragen an Claude (Assistent ab 1.97.0)
  PebsWeitergeben.STIL = `.pebs-claude-zahl { display:inline-flex; align-items:center; justify-content:center; gap:2px; box-sizing:border-box;
      min-width:20px; height:20px; padding:0 6px 0 4px; margin-inline-start:6px; border-radius:10px; font-size:12px; font-weight:600; line-height:1;
      letter-spacing:0; vertical-align:middle; flex:none; white-space:nowrap; background:var(--accent-color, #ff9800); color:var(--text-accent-color, #fff); }
    .pebs-claude-zahl ha-icon { --mdc-icon-size:13px; width:13px; height:13px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:8px 0 2px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf { all:unset; box-sizing:border-box; display:inline-flex; align-items:center; gap:5px; min-height:30px;
      padding:4px 12px; margin:0; border-radius:16px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.85rem; line-height:1.2;
      white-space:nowrap; color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:hover { background:rgba(var(--rgb-primary-color, 3, 169, 244), .08); }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf[disabled] { opacity:.55; cursor:progress; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-ok { color:var(--success-color, #43a047); border-color:currentColor; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-fehler { color:var(--error-color, #db4437); border-color:currentColor; white-space:normal; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-leise { color:var(--secondary-text-color, #727272); }
    .pebs-wg.pebs-wg-kompakt { margin:6px 0 0; gap:4px; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf { min-height:26px; padding:2px 9px; font-size:.78rem; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:16px; width:16px; height:16px; }
    .pebs-wg .pebs-wg-unten { flex-basis:100%; min-width:0; display:flex; flex-direction:column; gap:6px; }
    .pebs-wg .pebs-wg-unten:empty { display:none; }
    .pebs-wg .pebs-wg-angelegt { display:flex; align-items:center; gap:6px; font-size:.82rem; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-angelegt ha-icon { --mdc-icon-size:16px; width:16px; height:16px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-angelegt a { color:var(--primary-color, #03a9f4); cursor:pointer; text-decoration:none; }
    .pebs-wg .pebs-wg-klein { font-size:.78rem; line-height:1.35; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-form { display:flex; flex-direction:column; gap:6px; padding:8px; border:1px solid var(--divider-color, #ddd); border-radius:10px; }
    .pebs-wg .pebs-wg-form textarea { box-sizing:border-box; width:100%; min-height:54px; resize:vertical; margin:0; font:inherit; font-size:.9rem;
      padding:6px 8px; border-radius:8px; border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-form select { box-sizing:border-box; max-width:100%; margin:0; font:inherit; font-size:.85rem; padding:4px 6px; border-radius:8px;
      border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-zeile { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
    .pebs-wg .pebs-wg-auftrag { border:1px solid var(--divider-color, #ddd); border-radius:10px; padding:6px 10px; font-size:.88rem; line-height:1.4; }
    .pebs-wg .pebs-wg-auftrag.pebs-wg-neu { border-color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-q, .pebs-wg .pebs-wg-a { display:flex; align-items:flex-start; gap:8px; }
    .pebs-wg .pebs-wg-q > div, .pebs-wg .pebs-wg-a > div { min-width:0; flex:1; }
    .pebs-wg .pebs-wg-a { margin-top:6px; padding-top:6px; border-top:1px dashed var(--divider-color, #ddd); }
    .pebs-wg .pebs-wg-q > ha-icon, .pebs-wg .pebs-wg-a > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:1px 0 0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-a > ha-icon { color:var(--primary-color, #03a9f4); }
    .pebs-wg .pebs-wg-text { white-space:pre-line; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-zeile { margin-top:4px; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-form.pebs-wg-antwort { margin-top:6px; }
    .pebs-wg .pebs-wg-erl { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin-top:6px; padding:4px 8px; border-radius:8px;
      font-size:.85rem; line-height:1.35; background:rgba(67, 160, 71, .1); }
    .pebs-wg .pebs-wg-erl > span { flex:1; min-width:160px; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-erl > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler { background:rgba(219, 68, 55, .08); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler > ha-icon { color:var(--error-color, #db4437); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck { background:transparent; padding-left:0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck > ha-icon { color:inherit; }
    @media print { .pebs-wg { display:none !important; } }`;
  // ------------------------------------------------------------------ Ende „Weitergeben“

  // ------------------------------------------------------------------ Auf- und Zuklappen (gleich in allen peBs-Karten)
  // Jeder aufklappbare Bereich (<details>) zeigt rechts in seiner Überschrift einen Doppelpfeil als Markierung: nach unten =
  // lässt sich aufklappen, nach oben = ist offen. Die ganze Zeile der Überschrift reagiert auf Tipp und Klick, ein Tipp auf
  // eine offene Überschrift klappt den Bereich wieder zu. Ist ein Bereich offen, steht an seinem Ende die Zeile „Zuklappen“
  // mit Doppelpfeil nach oben – auch sie reagiert auf ganzer Breite. Danach rollt die Überschrift wieder ins Bild, falls sie
  // nach oben hinausgeschoben war. Am Aufbau der Karte ändert sich nichts: Pfeil und Zeile unten sind reine Gestaltung
  // (::after), der Tipp auf die Zeile unten wird an der Wurzel abgefangen; die Karte erfährt das Zuklappen wie gewohnt über
  // „toggle“. Ausnehmen: <details data-pebs-klapp="aus"> (z. B. Menüs, die nur wie ein Aufklapp-Bereich gebaut sind).
  // Bereiche mit eigenem Verfahren (die Karte merkt sich selbst, was offen ist, und zeichnet neu; ab 02.01.2027): In die Zeile
  // oben kommt ${PebsKlappen.kopf(offen)} – Doppelpfeil rechts, mit kopf(offen, true) steht davor „aufklappen“ bzw.
  // „zuklappen“, mit kopf(offen, false, true) sitzt der Pfeil oben (der aufgeklappte Inhalt steckt in derselben Zeile). Ans
  // Ende des offenen Bereichs kommt ${PebsKlappen.fuss(`data-aktion="…"`)} mit genau den data-Angaben der Zeile oben: eine
  // Zeile über die ganze Breite, die dasselbe auslöst; danach rollt die Zeile oben wieder ins Bild. Ein kleiner Knopf oder Link,
  // der darunter etwas aufklappt, bekommt ${PebsKlappen.kopfKlein(offen)}: kleiner Doppelpfeil hinter dem Text.
  // Einbinden: PebsKlappen.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsKlappen {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let k = PebsKlappen.gebunden.get(wurzel);
      if (!k) {
        k = new PebsKlappen(wurzel);
        PebsKlappen.gebunden.set(wurzel, k);
      }
      return k;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsKlappen.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne Pfeil und ohne Zeile unten
      }
      if (typeof wurzel.addEventListener !== "function") return;
      wurzel.addEventListener("click", (e) => this.klick(e));
      wurzel.addEventListener("click", (e) => this.fussKlick(e), true);
      wurzel.addEventListener("keydown", (e) => {
        if (e.defaultPrevented || (e.key !== "Enter" && e.key !== " ") || !e.target?.classList?.contains("pebs-klapp-fuss")) return;
        e.preventDefault();
        e.target.click();
      });
    }

    // Angaben für die Zeile oben eines Bereichs mit eigenem Verfahren
    static kopf(auf, wort = false, innen = false) {
      return ` data-pebs-kopf="${auf ? "auf" : "zu"}"${wort ? " data-pebs-wort" : ""}${innen ? " data-pebs-innen" : ""}`;
    }

    // kleiner Doppelpfeil hinter einem Knopf oder Link, der darunter etwas aufklappt
    static kopfKlein(auf) {
      return ` data-pebs-auf="${auf ? "auf" : "zu"}"`;
    }

    // Zeile „Zuklappen“ unten; angaben = dieselben data-Angaben wie in der Zeile oben
    static fuss(angaben, text = "Zuklappen") {
      return `<div class="pebs-klapp-fuss" role="button" tabindex="0" ${angaben}>${text}</div>`;
    }

    // Tipp auf „Zuklappen“ unten: Die Karte klappt selbst zu (gleiche data-Angaben) – hier rollt nur die Zeile oben ins Bild
    fussKlick(e) {
      const f = e.target?.closest?.(".pebs-klapp-fuss");
      if (!f || typeof requestAnimationFrame !== "function") return;
      const daten = [...f.attributes].filter((a) => a.name.startsWith("data-") && !/^data-pebs-(kopf|auf|wort|innen|weiter)$/.test(a.name));
      if (!daten.length) return;
      const passt = (el) => daten.every((a) => el.getAttribute(a.name) === a.value);
      const wahl = daten.map((a) => `[${a.name}]`).join("");
      const zeigen = (rest) => {
        const kopf = [...this.wurzel.querySelectorAll(`[data-pebs-kopf]${wahl}, [data-pebs-auf]${wahl}`)].find(passt);
        if (kopf && (kopf.getAttribute("data-pebs-kopf") || kopf.getAttribute("data-pebs-auf")) === "zu") {
          if (typeof PebsPosition !== "undefined" && PebsPosition.zeigen) return PebsPosition.zeigen(kopf);
          const r = kopf.getBoundingClientRect();
          const hoehe = window.innerHeight || document.documentElement.clientHeight;
          if (r.top < 64 || r.top > hoehe - 40) kopf.scrollIntoView({ block: "center", behavior: "auto" });
        } else if (rest) setTimeout(() => zeigen(rest - 1), 120);
      };
      requestAnimationFrame(() => requestAnimationFrame(() => zeigen(5)));
    }

    // Ein Klick, der den Bereich selbst trifft (nicht seinen Inhalt), und zwar in der Zeile ganz unten
    klick(e) {
      const d = e.target;
      if (!d || d.localName !== "details" || !d.open || d.getAttribute("data-pebs-klapp") === "aus") return;
      if (!PebsKlappen.inZeileUnten(d, e.clientY)) return;
      e.preventDefault();
      d.open = false;
      const kopf = d.querySelector(":scope > summary") || d;
      const zeigen = () => {
        const r = kopf.getBoundingClientRect();
        const hoehe = window.innerHeight || document.documentElement.clientHeight;
        if (r.top < 64 || r.bottom > hoehe) kopf.scrollIntoView({ block: "center", behavior: "auto" });
      };
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(zeigen);
      else zeigen();
    }

    static inZeileUnten(d, y) {
      const r = d.getBoundingClientRect();
      let hoehe = 40, rand = 0;
      try {
        const zeile = getComputedStyle(d, "::after"), eigen = getComputedStyle(d);
        const px = (v) => parseFloat(v) || 0;
        hoehe = (px(zeile.height) || 20) + px(zeile.paddingTop) + px(zeile.paddingBottom) + px(zeile.borderTopWidth);
        rand = px(eigen.paddingBottom) + px(eigen.borderBottomWidth);
      } catch (e) {
        /* dann mit den üblichen Maßen */
      }
      return y >= r.bottom - rand - hoehe - 1 && y <= r.bottom;
    }

    static pfeil(pfad) {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#8a8a8a" d="${pfad}"/></svg>`;
      return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
    }

    static stil() {
      const K = `details:not([data-pebs-klapp="aus"])`;
      const runter = PebsKlappen.pfeil("M16.59,5.59L18,7L12,13L6,7L7.41,5.59L12,10.17L16.59,5.59M16.59,11.59L18,13L12,19L6,13L7.41,11.59L12,16.17L16.59,11.59Z");
      const hoch = PebsKlappen.pfeil("M7.41,18.41L6,17L12,11L18,17L16.59,18.41L12,13.83L7.41,18.41M7.41,12.41L6,11L12,5L18,11L16.59,12.41L12,7.83L7.41,12.41Z");
      return `
        ${K} > summary { cursor: pointer; list-style: none; position: relative; box-sizing: border-box; padding-right: 30px;
          min-height: 28px; -webkit-tap-highlight-color: transparent; }
        ${K} > summary::-webkit-details-marker { display: none; }
        ${K} > summary::marker { content: ""; }
        ${K} > summary::after { content: ""; position: absolute; right: 4px; top: 50%; width: 22px; height: 22px;
          margin: -11px 0 0; padding: 0; border: 0; transform: none; background: ${runter} center / 22px 22px no-repeat; }
        ${K}[open] > summary::after { background-image: ${hoch}; }
        ${K}[open]::after { content: "Zuklappen"; display: block; box-sizing: content-box; height: 20px; line-height: 20px;
          margin: 8px 0 0; padding: 10px 30px 10px 4px; border-top: 1px solid var(--divider-color, rgba(127, 127, 127, 0.3));
          color: var(--secondary-text-color, #727272); font-size: 13px; font-weight: 400; text-align: left; cursor: pointer;
          background: ${hoch} right 4px center / 22px 22px no-repeat; -webkit-tap-highlight-color: transparent; }
        [data-pebs-kopf] { position: relative; box-sizing: border-box; cursor: pointer; padding-right: 34px !important;
          -webkit-tap-highlight-color: transparent; }
        [data-pebs-kopf][data-pebs-innen] { padding-right: 0 !important; }
        [data-pebs-kopf]::after { content: ""; position: absolute; right: 6px; top: 50%; width: 22px; height: 22px; margin: -11px 0 0;
          padding: 0; border: 0; transform: none; background: #8a8a8a; pointer-events: none;
          -webkit-mask: ${runter} center / 22px 22px no-repeat; mask: ${runter} center / 22px 22px no-repeat; }
        [data-pebs-kopf="auf"]::after { -webkit-mask-image: ${hoch}; mask-image: ${hoch}; }
        [data-pebs-kopf][data-pebs-innen]::after { top: 10px; margin: 0; }
        [data-pebs-kopf][data-pebs-wort] { padding-right: 112px !important; }
        [data-pebs-kopf][data-pebs-wort]::before { content: "aufklappen"; position: absolute; right: 31px; top: 50%; height: 20px;
          margin: -10px 0 0; line-height: 20px; font-size: 12px; font-weight: 600; color: var(--primary-color, #03a9f4);
          white-space: nowrap; pointer-events: none; }
        [data-pebs-kopf="auf"][data-pebs-wort]::before { content: "zuklappen"; }
        [data-pebs-kopf][data-pebs-wort]::after { background: var(--primary-color, #03a9f4); }
        [data-pebs-auf]::after { content: ""; display: inline-block; flex: none; width: 16px; height: 16px; margin: 0 -2px 0 4px; padding: 0;
          border: 0; vertical-align: -3px; background: currentColor; -webkit-mask: ${runter} center / 16px 16px no-repeat;
          mask: ${runter} center / 16px 16px no-repeat; }
        [data-pebs-auf="auf"]::after { -webkit-mask-image: ${hoch}; mask-image: ${hoch}; }
        :is(.kpi, .kachel)[data-pebs-auf] { position: relative; }
        :is(.kpi, .kachel)[data-pebs-auf]::after { position: absolute; top: 7px; right: 8px; margin: 0; background: #8a8a8a; }
        .pebs-klapp-fuss { display: block; box-sizing: border-box; width: 100%; margin: 8px 0 2px; padding: 8px 34px 8px 10px;
          min-height: 36px; line-height: 20px; border: 0; border-radius: 8px; font-size: 13px; font-weight: 600; text-align: left;
          color: var(--secondary-text-color, #727272); cursor: pointer; user-select: none; -webkit-user-select: none;
          background: ${hoch} right 6px center / 22px 22px no-repeat rgba(127, 127, 127, 0.14);
          -webkit-tap-highlight-color: transparent; }
        @media (max-width: 480px) {
          [data-pebs-kopf][data-pebs-wort] { padding-right: 34px !important; }
          [data-pebs-kopf][data-pebs-wort]::before { display: none; }
        }
      `;
    }
  }
  PebsKlappen.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „Auf- und Zuklappen“

  // ------------------------------------------------------------------ Fragezeichen und Zahnrad (gleich in allen peBs-Karten)
  // Über der Karte steht rechts außen eine schmale Zeile mit zwei Zeichen: Fragezeichen = Erklärungen (grün umrandet),
  // Zahnrad = Einstellungen (blau umrandet). Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten); der Bereich
  // geht direkt darunter auf und schiebt die Karte nach unten. Oben und unten hat er je eine Zeile in der Rahmenfarbe mit
  // Pfeil nach oben, die auf ganzer Breite schließt. Die Erklärungen sind nach Abschnitten gegliedert (Balken über die
  // ganze Breite): „Zu den Einstellungen“ (nur solange sie offen sind), „Zum Reiter …“ (nur der gerade offene), „Allgemein“.
  // Muster: peBs FRITZ!Box-Infos 1.14.0 (Wünsche des Nutzers vom 30.12.2026); Stand des Bausteins: 30.12.2026.
  //
  // Einbinden (Karten, die alles neu zeichnen – shadowRoot.innerHTML = …):
  //   direkt nach dem Zeichnen, vor dem Anbinden der Klicks:
  //     PebsLeiste.zeichnen(this, { hilfe: () => [[titel, html], …], einst: () => html, geaendert: bool, neu: () => this._render() });
  //   hilfe  – Abschnitte der Erklärungen; leere fallen weg. Fehlt hilfe, gibt es kein Fragezeichen.
  //   einst  – eigene Einstellungen der Karte als HTML (wird in den blauen Bereich gesetzt). Fehlt einst, zeigt die Karte
  //            das Zahnrad nur, wenn „peBs Menü-Zahlen“ Schalter für sie hat (es fragt dann pebsEinstellungenPlatz() ab).
  //   einstHilfe – Erklärung zu den Einstellungen (HTML), steht bei offenen Einstellungen als erster Abschnitt.
  //   geaendert – oranger Punkt am Zahnrad (nicht gespeicherte Änderungen).
  //   schonen – true: Erklärungen und Einstellungen nur bei Änderung neu setzen, die Einstellungen nie, während darin
  //            getippt wird (für Karten, die nur Teile neu zeichnen und ihre Klicks an der Wurzel abfangen).
  //   neu    – zeichnet die Karte neu, wenn ein Bereich auf- oder zugeht. Fehlt neu (Karten, die ihr Gerüst nur einmal bauen),
  //            zeichnet nur der Baustein seine Zeile und Bereiche neu.
  //   In der Karte außerdem: pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
  // Der Baustein hält seine Zeile und die beiden Bereiche in einem eigenen Knoten und setzt ihn nach jedem Zeichnen wieder
  // an den Anfang – so überleben die Schalter von „peBs Menü-Zahlen“ das Neuzeichnen. Offen/zu merkt er sich selbst:
  // PebsLeiste.offen(karte, "einst" | "hilfe") und PebsLeiste.oeffnen(karte, name, auf = true, zeichnen = true).
  class PebsLeiste {
    static stand(karte) {
      return (karte._pl ||= { hilfe: false, einst: false, mz: 0, knoten: null, opt: {}, gebunden: false });
    }

    static offen(karte, name) { return !!PebsLeiste.stand(karte)[name === "hilfe" ? "hilfe" : "einst"]; }

    static oeffnen(karte, name, auf = true, zeichnen = true) {
      const p = PebsLeiste.stand(karte), n = name === "hilfe" ? "hilfe" : "einst";
      if (p[n] === !!auf) return;
      p[n] = !!auf;
      if (!zeichnen) return;
      if (typeof p.opt.neu === "function") p.opt.neu(); else PebsLeiste.zeichnen(karte, p.opt); // ohne „neu“ zeichnet nur der Baustein neu
    }

    // Für „peBs Menü-Zahlen“ (ab 2.14.0): Platz für seine Schalter, solange die Einstellungen offen sind
    static platz(karte) {
      const p = PebsLeiste.stand(karte), neu = !PebsLeiste.mzDa(p);
      p.mz = Date.now();
      if (neu && p.knoten) PebsLeiste.leiste(karte); // jetzt ist bekannt, dass es Schalter gibt: Zahnrad zeigen
      return p.einst && p.knoten ? p.knoten.querySelector("#pl-mz") : null;
    }

    static mzDa(p) { return Date.now() - p.mz < 20000; }

    static esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

    static bauen(karte) {
      const p = PebsLeiste.stand(karte);
      if (p.knoten) return p.knoten;
      const k = p.knoten = document.createElement("div");
      k.id = "pl";
      const zu = (name, icon, text) => `<div id="pl-${name}" class="pl pl-${name}" hidden><button type="button" class="pl-zu" data-pl="${name}-zu" title="${text} schließen"><ha-icon icon="${icon}"></ha-icon><span>${text}</span><i class="pl-version"></i><b>▴</b></button><div id="pl-${name}-inhalt" class="pl-inhalt"></div>${name === "einst" ? `<div id="pl-mz" class="pl-inhalt pl-mz"></div>` : ""}<button type="button" class="pl-zu unten" data-pl="${name}-zu" data-unten="1" title="${text} schließen"><b>▴</b>${text} schließen</button></div>`;
      k.innerHTML = `<style>${PebsLeiste.stil()}</style><div id="pl-leiste"></div>${zu("hilfe", "mdi:help-circle-outline", "Erklärungen")}${zu("einst", "mdi:cog-outline", "Einstellungen")}`;
      return k;
    }

    static binden(karte) {
      const p = PebsLeiste.stand(karte), w = karte.shadowRoot;
      if (p.gebunden || !w || typeof w.addEventListener !== "function") return;
      p.gebunden = true;
      w.addEventListener("click", (ev) => {
        const el = (ev.composedPath?.() || []).find((x) => x?.dataset?.pl);
        if (!el || !p.knoten?.contains(el)) return;
        ev.stopPropagation();
        const a = el.dataset.pl;
        if (a === "hilfe") PebsLeiste.oeffnen(karte, "hilfe", !p.hilfe);
        else if (a === "einst") PebsLeiste.oeffnen(karte, "einst", !p.einst);
        else if (a === "hilfe-zu" || a === "einst-zu") {
          PebsLeiste.oeffnen(karte, a.startsWith("hilfe") ? "hilfe" : "einst", false);
          // unten geschlossen: die Zeile mit den Zeichen wieder ins Bild holen (nur so weit wie nötig)
          if (el.dataset.unten) {
            const z = p.knoten.querySelector("#pl-leiste");
            if (typeof PebsPosition !== "undefined" && PebsPosition.zeigen) PebsPosition.zeigen(z);
          }
        }
      }, true);
    }

    static leiste(karte) {
      const p = PebsLeiste.stand(karte), o = p.opt, ziel = p.knoten.querySelector("#pl-leiste");
      const mitHilfe = typeof o.hilfe === "function", mitEinst = typeof o.einst === "function" || PebsLeiste.mzDa(p);
      if (!mitEinst && p.einst) p.einst = false;
      const html = !mitHilfe && !mitEinst ? "" : `<div class="pl-leiste">${mitHilfe ? `<button type="button" class="pl-knopf pl-k-hilfe${p.hilfe ? " an" : ""}" data-pl="hilfe" aria-expanded="${p.hilfe}" aria-label="Erklärungen" title="Erklärungen zu dem, was gerade offen ist"><ha-icon icon="mdi:help-circle-outline"></ha-icon></button>` : ""}${mitEinst ? `<button type="button" class="pl-knopf pl-k-einst${p.einst ? " an" : ""}" data-pl="einst" aria-expanded="${p.einst}" aria-label="Einstellungen" title="Einstellungen${o.geaendert ? " – nicht gespeicherte Änderungen" : ""}"><ha-icon icon="mdi:cog-outline"></ha-icon>${o.geaendert ? `<span class="pl-punkt">•</span>` : ""}</button>` : ""}</div>`;
      if (p.leisteHtml !== html) { ziel.innerHTML = html; p.leisteHtml = html; }
    }

    static zeichnen(karte, opt = {}) {
      const w = karte.shadowRoot;
      if (!w || typeof document === "undefined" || typeof w.insertBefore !== "function") return; // Tests ohne echtes DOM: ohne Zeile
      const p = PebsLeiste.stand(karte);
      p.opt = opt;
      const k = PebsLeiste.bauen(karte);
      PebsLeiste.binden(karte);
      if (w.firstChild !== k) w.insertBefore(k, w.firstChild);
      // Versionsnummer der Karte rechts in der Kopfzeile beider Bereiche (opt.version), statt unten in den Erklärungen
      k.querySelectorAll(".pl-version").forEach((v) => { const nr = opt.version || karte.pebsVersion; const s = nr ? `Version ${nr}` : ""; if (v.textContent !== s) v.textContent = s; });
      PebsLeiste.leiste(karte);
      const teil = (titel, html) => (html ? `<div class="pl-teil"><div class="pl-titel">${titel}</div>${html}</div>` : "");
      const hilfe = k.querySelector("#pl-hilfe"), einst = k.querySelector("#pl-einst");
      // zuerst die Einstellungen: Ihre Erklärung („Zu den Einstellungen“) kann dabei erst entstehen
      einst.hidden = !p.einst;
      const eigen = p.einst && typeof opt.einst === "function" ? opt.einst() || "" : "";
      const ziel = k.querySelector("#pl-einst-inhalt");
      // schonen: Bereich nur bei Änderung neu setzen und nie, während darin getippt wird (Karten, die nur Teile neu zeichnen)
      const aktiv = w.activeElement, tippt = opt.schonen && aktiv && ziel.contains(aktiv) && /^(INPUT|TEXTAREA|SELECT)$/.test(aktiv.tagName);
      if (!(opt.schonen && (tippt || p.einstHtml === eigen))) { ziel.innerHTML = eigen; p.einstHtml = eigen; }
      ziel.hidden = !eigen;
      const hilfeAuf = p.hilfe && typeof opt.hilfe === "function";
      hilfe.hidden = !hilfeAuf;
      const hilfeHtml = hilfeAuf
        ? (p.einst && opt.einstHilfe ? teil("Zu den Einstellungen", typeof opt.einstHilfe === "function" ? opt.einstHilfe() : opt.einstHilfe) : "")
          + (opt.hilfe() || []).filter(Boolean).map(([t, h]) => teil(t, h)).join("")
        : "";
      // schonen: Aufgeklapptes bleibt offen, solange sich der Text nicht ändert
      if (!(opt.schonen && p.hilfeHtml === hilfeHtml)) { k.querySelector("#pl-hilfe-inhalt").innerHTML = hilfeHtml; p.hilfeHtml = hilfeHtml; }
    }

    static stil() {
      const grund = "var(--card-background-color, var(--ha-card-background, #fff))";
      return `
        #pl { display: block; color: var(--primary-text-color); font-size: 14px; }
        .pl-leiste { display: flex; justify-content: flex-end; align-items: center; gap: 2px; min-height: 32px; padding: 0 8px; }
        .pl-knopf { position: relative; flex: none; display: flex; align-items: center; justify-content: center; width: 40px; height: 32px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--secondary-text-color); cursor: pointer; --mdc-icon-size: 20px; }
        .pl-knopf:hover, .pl-knopf:focus-visible { color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 10%, transparent); outline: none; }
        .pl-knopf.pl-k-einst.an { color: #1976d2; } .pl-knopf.pl-k-hilfe.an { color: var(--success-color, #43a047); }
        .pl-punkt { position: absolute; top: -2px; right: 4px; font-size: 20px; line-height: 1; color: var(--accent-color, #ff9800); }
        .pl { --pl-farbe: #1976d2; --pl-grund: color-mix(in srgb, var(--primary-text-color) 7%, ${grund}); --pl-kopf: color-mix(in srgb, var(--primary-text-color) 28%, ${grund});
          margin: 0 8px 8px; border: 2px solid var(--pl-farbe); border-radius: 12px; overflow: hidden; background: var(--pl-grund); color: var(--primary-text-color); }
        .pl[hidden], .pl-inhalt[hidden] { display: none; }
        .pl-hilfe { --pl-farbe: var(--success-color, #43a047); --pl-grund: color-mix(in srgb, var(--success-color, #43a047) 9%, ${grund}); --pl-kopf: color-mix(in srgb, var(--success-color, #43a047) 46%, ${grund}); }
        .pl-zu { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 26px; margin: 0; padding: 2px 12px; border: 0; border-radius: 0; background: var(--pl-farbe); font: inherit; font-size: 13px; font-weight: 600; color: #fff; cursor: pointer; text-align: left; --mdc-icon-size: 16px; }
        .pl-zu span { flex: 1; min-width: 0; } .pl-zu .pl-version { flex: none; font-style: normal; font-weight: 400; font-size: 12px; opacity: .9; } .pl-zu b { flex: none; font-size: 13px; padding: 0 6px; }
        .pl-zu.unten { justify-content: center; font-weight: 500; } .pl-zu.unten b { padding: 0 6px 0 0; }
        .pl-inhalt { padding: 6px 12px 8px; } .pl-mz:empty { display: none; } .pl-inhalt:not([hidden]) + .pl-mz { border-top: 1px solid var(--divider-color); }
        .pl-titel { margin: 10px -12px 4px; padding: 6px 12px; background: var(--pl-kopf); font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: var(--primary-text-color); }
        .pl-hilfe .pl-inhalt { padding-top: 0; } .pl-hilfe .pl-teil:first-child > .pl-titel { margin-top: 0; }
        .pl-einst #pl-einst-inhalt h3, .pl-einst #pl-einst-inhalt h4 { margin: 14px -12px 8px; padding: 6px 12px; background: var(--pl-kopf); font-size: 13.5px; font-weight: 700; display: flex; align-items: center; gap: 6px; }
        .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: -6px; }
        /* Einstellungen, die die Karte bisher als eigenen Kasten (.einst) in sich zeigte: ohne dessen Rahmen */
        #pl .pl-einst .einst { border: 0; border-radius: 0; padding: 0; margin: 0; background: none; }
        /* Einstellungen, die die Karte bisher als Fenster (.dialog) zeigte: hier ohne Kasten, Schatten und feste Breite */
        #pl .pl-einst .dialog { position: static; width: auto; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; overflow: visible; transform: none; animation: none; }
        /* … oder als Kasten in der Kopfzeile (.panel.settings mit eigener Überschrift .p-title) */
        #pl .pl-einst .panel { max-width: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; }
        #pl .pl-einst .panel > .p-title:first-child { display: none; }
        /* Erklärungen als Zeilen – gleich, wie die Karte ihre zugeklappten Erklärungen baut (details.pebs-hilfe, .hilfe, .erkl …) */
        #pl .pl-hilfe details { margin: 0; padding: 0; border: 0; border-radius: 0; background: none; box-shadow: none; }
        #pl .pl-hilfe details + details { border-top: 1px solid color-mix(in srgb, var(--pl-farbe) 18%, transparent); }
        #pl .pl-hilfe details > summary { display: flex; align-items: center; gap: 6px; margin: 0; padding: 8px 0; font-size: 14px; font-weight: 400; color: var(--primary-text-color); cursor: pointer; list-style: none; }
        #pl .pl-hilfe details > summary::-webkit-details-marker { display: none; }
        #pl .pl-hilfe details > summary ha-icon { --mdc-icon-size: 18px; flex: none; color: var(--secondary-text-color); transform: none; }
        #pl .pl-hilfe details > summary .pebs-hilfe-pfeil, #pl .pl-hilfe details > summary .pfeil, #pl .pl-hilfe details > summary ha-icon[icon^="mdi:chevron"] { display: none; }
        #pl .pl-hilfe details > :not(summary) { font-size: 13.5px; line-height: 1.45; color: var(--primary-text-color); }
        #pl .pl-hilfe details ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
        #pl .pl-hilfe details p { margin: 6px 0 0; }
        /* Aufklappbare Zeilen hinterlegt: zugeklappt grau, aufgeklappt oben und unten in der Farbe des Bereichs (hellgrün bzw. hellblau) */
        .pl { --pl-zeile: color-mix(in srgb, var(--primary-text-color) 9%, var(--pl-grund)); --pl-zeile-offen: color-mix(in srgb, var(--pl-farbe) 26%, var(--pl-grund)); }
        #pl .pl details > summary { background-color: var(--pl-zeile); }
        #pl .pl details[open] > summary, #pl .pl details[open]::after { background-color: var(--pl-zeile-offen); }
        #pl .pl details[open]::after { border-top: 0; color: var(--primary-text-color); }
        #pl .pl-hilfe details > summary { margin: 0 -12px; padding: 4px 42px 4px 12px; min-height: 0; }
        #pl .pl-hilfe details > summary::after { right: 12px; }
        #pl .pl-hilfe details[open]::after { margin: 10px -12px 0; padding: 2px 42px 2px 12px; background-position: right 12px center; }
        #pl .pl-einst details[open]::after { padding-top: 2px; padding-bottom: 2px; }
        /* Keine feinen Trennlinien zwischen den Abschnitten der Einstellungen: Die Überschriften-Balken trennen schon */
        #pl .pl-einst #pl-einst-inhalt section { border-top: 0; border-bottom: 0; margin: 0; padding: 0; }
        /* Kein Leerraum vor den Überschriften-Balken: oben direkt unter der Kopfzeile, dazwischen nur 6 px Luft zum Inhalt davor */
        #pl .pl-einst .pl-inhalt { padding-top: 0; }
        #pl .pl-einst #pl-einst-inhalt h3, #pl .pl-einst #pl-einst-inhalt h4 { margin-top: 6px; }
        #pl .pl-einst #pl-einst-inhalt > :first-child > h3:first-child, #pl .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, #pl .pl-einst #pl-einst-inhalt > h3:first-child, #pl .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: 0; }
        #pl .pl-einst #pl-einst-inhalt section > :last-child { margin-bottom: 0; }
        #pl .pl-einst #pl-einst-inhalt hr { display: none; }
        #pl .pl-hilfe details > :not(summary) { margin-top: 8px; }
        @media print { #pl { display: none; } }
      `;
    }
  }
  // ------------------------------------------------------------------ Ende „Fragezeichen und Zahnrad“

  class PortainerUpdatesKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      PebsPosition.anbinden(this.shadowRoot);
      this._mk = new PebsMarkieren(this.shadowRoot);
      PebsLeeren.anbinden(this.shadowRoot); // ✕ zum Leeren in allen Eingabe- und Suchfeldern
      PebsKlappen.anbinden(this.shadowRoot); // Doppelpfeil und „Zuklappen“ an jeder aufklappbaren Zeile
      this._id = `pu-${Math.random().toString(36).slice(2, 10)}`;
      this._bereiche = new Map(); // entity_id → {wurzel, kopf, inhalt, kopfSig, inhaltSig}
      this._notizen = new Map(); // entity_id@version → Promise<string|null>
      this._bestaetigen = new Map(); // entity_id → Zustand der Rückfrage vor dem Update
      this._preview = false;
      this.shadowRoot.addEventListener("ll-custom", (ev) => this._llCustom(ev));
    }

    static getConfigElement() {
      return document.createElement(EDITOR_TAG);
    }

    static getStubConfig() {
      return { titel: "App-Updates" };
    }

    setConfig(config) {
      if (!config || typeof config !== "object") throw new Error("Ungültige Konfiguration.");
      this._config = { ...config };
      this._aufbauen();
      if (this._hass) this._aktualisieren();
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._config) return;
      this._aktualisieren();
      this._ortMelden();
    }

    // Einmal je Seitenaufruf melden, wo die Karte steht – Ziel des Links im Update-Dialog von Home Assistant
    // (dort lässt sich nicht installieren). Nicht aus der Vorschau im Dashboard-Editor.
    _ortMelden() {
      if (this._ortGemeldet || this._preview || !this.isConnected) return;
      const pfad = window.location.pathname;
      if (!pfad || !pfad.startsWith("/") || pfad.startsWith("/config")) return;
      this._ortGemeldet = true;
      this._hass.callWS({ type: "portainer_updates/karte_ort", pfad }).catch(() => {});
    }

    get hass() {
      return this._hass;
    }

    set preview(v) {
      this._preview = !!v;
    }

    get preview() {
      return this._preview;
    }

    getCardSize() {
      return 1 + this._bereiche.size;
    }

    getGridOptions() {
      return { columns: "full", rows: "auto", min_columns: 6 };
    }

    // ab 1.21.0: Platz für die Schalter von „peBs Menü-Zahlen“ im Einstellungsbereich hinter dem Zahnrad
    pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
    get pebsVersion() { return VERSION; } // steht rechts in der Kopfzeile des grünen und des blauen Bereichs

    // ---------- Aufbau ----------

    _aufbauen() {
      const root = this.shadowRoot;
      root.innerHTML = "";
      root.append(el("style", { text: STYLE }));
      this._kopf = this._neueUeberschrift();
      this._laeuftBlock = el("div", { class: "laeuft-block", hidden: true });
      this._zusammenfassung = el("div", { class: "zusammenfassung" });
      this._liste = el("div", { class: "liste" });
      root.append(this._kopf, this._laeuftBlock, this._zusammenfassung, this._liste);
      // ab 1.21.0: Erklärungen stehen hinter dem Fragezeichen über der Karte, nicht mehr über der Liste
      PebsLeiste.zeichnen(this, { hilfe: () => [["Zu dieser Karte", this._hilfeLaeuft() + this._hilfeUpdate()], ["Allgemein", this._hilfeAllgemein()]] });
      this._bereiche.clear();
      this._kopfSig = null;
    }

    // ---------- Erklärungen ----------

    /* Zugeklappte Erklärung; ob offen oder zu, bleibt beim Neuaufbau erhalten. Leere Punkte (false, "") fallen weg. */
    _hilfe(key, titel, punkte, nachsatz = "") {
      if (!this._hilfeOffen) {
        this._hilfeOffen = new Set();
        const wurzel = this.shadowRoot || this;
        // Der Klick merkt den neuen Zustand sofort (falls gleich neu aufgebaut wird), „toggle“ gleicht danach ab.
        wurzel.addEventListener("click", (ev) => {
          const d = ev.target.closest ? ev.target.closest("summary")?.parentElement : null;
          if (d?.dataset?.hilfe) { if (d.open) this._hilfeOffen.delete(d.dataset.hilfe); else this._hilfeOffen.add(d.dataset.hilfe); }
        }, true);
        wurzel.addEventListener("toggle", (ev) => {
          const d = ev.target;
          if (d?.dataset?.hilfe) { if (d.open) this._hilfeOffen.add(d.dataset.hilfe); else this._hilfeOffen.delete(d.dataset.hilfe); }
        }, true);
      }
      return `<details class="pebs-hilfe" data-hilfe="${key}"${this._hilfeOffen.has(key) ? " open" : ""}><summary><ha-icon icon="mdi:help-circle-outline"></ha-icon><span>${titel}</span><ha-icon class="pebs-hilfe-pfeil" icon="mdi:chevron-down"></ha-icon></summary><div class="pebs-hilfe-text"><ul>${punkte.filter(Boolean).map((p) => `<li>${p}</li>`).join("")}</ul>${nachsatz ? `<p>${nachsatz}</p>` : ""}</div></details>`;
    }

    _hilfeAllgemein() {
      return this._hilfe("allgemein", "Wichtig zu wissen", [
        "<b>Fragezeichen und Zahnrad (neu in 1.21):</b> Alle Erklärungen stehen jetzt hinter dem <b>Fragezeichen</b> rechts über der Karte – immer nur die zu dem, was gerade offen ist, und darunter „Allgemein“. Das <b>Zahnrad</b> daneben öffnet die Einstellungen; bei dieser Karte sind das die Schalter „Im Menü mitzählen“. Nur die beiden Zeichen öffnen. Der Bereich geht direkt darunter auf (Erklärungen grün, Einstellungen blau umrandet) und lässt sich oben und unten über die Zeile mit dem Pfeil schließen.",
        "<b>Auf- und Zuklappen (neu in 1.21):</b> Jede aufklappbare Zeile zeigt rechts einen Doppelpfeil und reagiert auf ganzer Breite. Ist sie offen, steht an ihrem Ende die Zeile „Zuklappen“; ein Tipp auf die offene Überschrift schließt sie ebenfalls. Neu in 1.21.1: Aufklappbare Zeilen sind hinterlegt (zugeklappt grau, offen hellgrün bzw. in den Einstellungen hellblau) und schmaler, in den Einstellungen gibt es keine Trennlinien und Leerräume mehr vor den Überschriften, und die Versionsnummer steht rechts in der Kopfzeile neben dem Pfeil.",
        "<b>Apps auf ganzer Breite (neu in 1.22):</b> Die Überschrift jeder App klappt jetzt auf ihrer ganzen Breite auf und zu, nicht nur am Doppelpfeil; unter dem Inhalt schließt die Zeile „Zuklappen“ sie. Solange ein Update läuft oder eine Rückfrage offen ist, bleibt die App offen. Die kleinen Pfeile links vor „Release-Notes“ und „Von Hand aktualisieren“ sind weg – der Doppelpfeil steht rechts.",
        "<b>Fragen an Claude als orange Zahl (neu in 1.18):</b> Fragst du Claude unter „Vor dem Update prüfen“, steht eine orange Zahl mit Sprechblase an dieser Überschrift und am Knopf „Claude fragen“ – vom Absenden, bis du die Antwort gesehen hast. Links im Menü zählt sie unter „Fragen an Claude“ (peBs Menü-Zahlen, ausgeschaltet grau).",
        "Regelmäßig (Optionen der Integration, Standard alle 15 Minuten) fragt die Integration Portainer nach allen Containern; je Compose-Stack entsteht eine App. Neue Stacks erscheinen von selbst, ⟳ oben prüft sofort – auch, ob alles läuft.",
        "Die neueste stabile Version holt sie je App alle 6 Stunden von GitHub – ohne Vorabversionen. Am besten läuft jede App mit fester Versionsnummer im Image (z. B. <code>:3.5.1</code>); bei <code>:latest</code> trägt „Feste Version eintragen“ die laufende Version fest ein.",
        "Updates startest du <b>nur hier in der Karte</b>. Unter Einstellungen → Updates stehen Release-Notes und „Überspringen“, dazu ein Link hierher.",
        "Vorher liest die Integration die Release-Notes aller Zwischenversionen auf Anforderungen an Datenbank, Redis &amp; Co.: „muss vorher aktualisiert werden“, „wird mit aktualisiert“, „passt“ oder „bitte prüfen“. Muss eine Datenbank neuer sein, ist das Update gesperrt – die Daten müssten umziehen.",
        "<b>Markieren und kopieren:</b> Texte und Zahlen lange antippen (Handy, Tablet) oder mit der Maus ziehen bzw. doppelt klicken – dann wie gewohnt kopieren. Solange etwas markiert ist, aktualisiert sich die Karte nicht, damit die Markierung bleibt; danach holt sie es nach.",
        "<b>✕ zum Leeren:</b> Im Textfeld von „Claude fragen“ bzw. „Antworten“ steht oben rechts ein ✕, sobald etwas drinsteht und du darin schreibst (am Rechner auch beim Darüberfahren). Ein Tipp darauf leert das Feld, Strg+Z holt den Text gleich danach zurück.",
        "<b>⟳ oben:</b> Drückst du darauf, steht daneben „Prüft …“ und das ⟳ dreht sich, solange Portainer und GitHub abgefragt werden. Danach steht dort kurz „Geprüft“ mit ✓ (grün) – klappt es nicht, „Nicht geprüft“ (rot).",
        "<b>Weitergeben und fragen:</b> Unter „Vor dem Update prüfen“ jeder App stehen <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b>. Teilen schickt den Text an eine App (in der Android-App von Home Assistant „Teilen mit …“, dort „Nur einmal“ wählen), Als Aufgabe öffnet das Formular von peBs Familienaufgaben vorausgefüllt (Tag #NAS), Claude fragen schickt die Frage samt Text an den peBs Assistenten – die Antwort steht darunter. Unter der letzten Antwort von Claude steht <b>Antworten</b> (neu in 1.15): Das Feld öffnet sich genau dort, und Claude sieht beim Antworten seine Antwort davor.",
        this._config && this._config.anzahl_im_tab === false ? "" : "Gibt es neue Versionen, steht ihre Zahl im Tab-Titel dieses Dashboards – blau, magenta, sobald eine neue Hauptversion dabei ist.",
        "<b>Ansicht bleibt stehen (neu in 1.14):</b> Was du antippst, bleibt an seiner Stelle auf dem Bildschirm – auch wenn die Karte neu zeichnet oder kurz lädt. Verschwindet es (etwa weil es erledigt ist), rückt das Nächste an seinen Platz. Aufgeklapptes rollt nur so weit ins Bild, dass sein Anfang zu sehen ist – nie mehr von selbst ganz nach oben. Sobald du selbst rollst, hält die Karte nichts mehr fest.",
        "<b>Volle Breite:</b> Die Karte nutzt immer die ganze Breite des Fensters – am Handy, am Tablet und am Rechner.",
      ]);
    }

    _hilfeLaeuft() {
      return this._hilfe("laeuft", "Läuft alles? – prüfen und starten", [
        "Jede Minute fragt die Integration Portainer, ob er antwortet und ob alle Stacks und Container laufen. Ganz oben steht dann <b>„Alles läuft“</b> (grün) oder wie viele Apps <b>nicht gestartet</b> sind (rot) – mit Grund, z. B. „Mealie und Mealie-DB beendet“, und seit wann.",
        this._config && this._config.gestoppte_im_tab === false ? "" : "Die Zahl der nicht gestarteten Apps steht rot auch im <b>Tab-Titel</b> dieses Dashboards, „!“ heißt: Portainer selbst antwortet nicht.",
        "<b>Starten</b> (je App) bzw. <b>Alle starten</b>: startet beendete Container – Datenbank, Redis &amp; Co. zuerst, die App zuletzt – und in Portainer gestoppte Stacks. Während des Startens dreht sich das Symbol; danach prüft die Integration bis zu 90 Sekunden, ob alles läuft.",
        "<b>Selbst starten:</b> Läuft eine App eine Weile nicht (Standard 15 Minuten, einstellbar: Optionen der Integration → „Wie oft nachsehen und selbst starten“, 0 = nie), startet die Integration sie selbst – höchstens 3-mal je Ausfall, danach wartet sie auf dich. Nicht während eines Updates und nicht bei Stacks, die in Portainer gestoppt wurden – die hat jemand bewusst angehalten.",
        "<b>Ergebnis:</b> Über allem steht, ob das letzte Starten geklappt hat – grün mit ✓ oder rot mit dem Grund, dazu ob es von Hand oder selbst war. Der Hinweis bleibt 24 Stunden oder bis du ihn mit ✕ wegklickst.",
        "<b>Portainer antwortet nicht:</b> Mit dem Zugang zur DSM (Optionen → „Snapshot vor Updates“) startet die Integration den Portainer-Container über den Container Manager – selbst nach der Ausfallzeit oder mit dem Knopf. Lehnt die DSM die Anmeldung ab, versucht sie es nicht selbst wieder (sonst sperrt die DSM Home Assistant aus).",
        "<b>Neustart-Regel:</b> Je Container liest die Integration einmal nach, ob Docker ihn nach einem Neustart der NAS (auch nach einem Stromausfall) von selbst startet. Das tut Docker nur bei <code>always</code> oder <code>unless-stopped</code> – nicht bei <code>on-failure</code> (greift nur nach einem Absturz) und nicht ohne Regel. Solche Apps stehen oben als Warnung – mit den betroffenen Containern.",
        "<b>Umstellen</b> (je App) bzw. <b>Alle umstellen</b> in dieser Warnung oder im Bereich der App: Nach einer Rückfrage trägt die Integration bei Stacks in der Stack-Datei bei jedem Dienst <code>restart: unless-stopped</code> ein und stellt den Stack neu bereit wie „Update the stack“ (ohne Images neu zu laden) – die App startet dabei einmal kurz neu, mehrere Apps nacheinander. Portainer erledigt das Neu-Anlegen teils erst im Hintergrund – die Integration wartet bis zu 8 Minuten, bis die Container ersetzt sind („… von … Containern ersetzt“). Einzelne Container stellt sie direkt um, die laufen weiter. Danach prüft sie, ob alles läuft und Docker die neue Regel meldet – meldet Docker noch die alte (z. B. weil Docker Compose einen Container behalten hat), stellt sie die Regel direkt am Container um. Das Ergebnis steht oben wie beim Starten. Nicht während eines Updates. Stacks aus einem Git-Repository, mit <code>deploy: restart_policy</code> oder mit unklarem Aufbau stellt sie nicht um – dann steht dort, warum (die Datei bleibt dann unverändert).",
        "<b>Kurze Aussetzer:</b> Antwortet Portainer einmal nicht (die NAS ist manchmal stark ausgelastet), meldet die Karte das erst, wenn es auch bei der nächsten Prüfung so ist.",
        "<b>Während eines Updates (neu in 1.19):</b> Für ein Update ist die App absichtlich gestoppt – sie zählt dann nicht als „nicht gestartet“, im Tab-Titel erscheint keine rote Zahl. Oben steht stattdessen „Update läuft · … wird gerade aktualisiert“. Selbst starten wartet, bis das Update vorbei ist; läuft die App danach nicht, beginnen die 15 Minuten erst dann. Ebenso bei Portainer selbst: Während seines Updates heißt es „Portainer wird aktualisiert“ statt „Portainer antwortet nicht“, ohne „!“ im Tab-Titel und ohne Start über die DSM.",
        "<b>Bewusst gestoppt lassen:</b> Optionen der Integration → „App anpassen“ → „Darf gestoppt sein“ – die App zählt dann nicht mit und wird nicht gestartet. Ganz abschalten lässt sich das selbst Starten mit <b>Automatisch starten</b> hier oben.",
        "Für eigene Automationen: am Gerät „peBs Portainer-Updates“ gibt es <b>Portainer erreichbar</b>, <b>Nicht gestartet</b> (Zahl), den Knopf <b>Gestoppte starten</b> und den Schalter <b>Automatisch starten</b>; nach jedem Start kommt das Ereignis <code>portainer_updates_gestartet</code>. Die Dienste heißen <code>portainer_updates.starten</code> und <code>portainer_updates.neustart_regel</code>.",
      ]);
    }

    _hilfeUpdate() {
      return this._hilfe("update", "So funktioniert's", [
        "Je App ein Bereich – aufgeklappt nur, wenn es eine neuere Version gibt: installierte und neue Version, Release-Notes aller Zwischenversionen, Hinweise wie „Breaking changes“ oder eine neue Hauptversion (muss bestätigt werden), die Prüfung der Begleiter und die Anleitung mit der neuen Image-Zeile.",
        "Ein Update läuft so: vorab prüfen → neues Image laden (die App läuft noch) → Stack stoppen → Snapshot des Datenordners (wahlweise) → neue Version eintragen und starten → warten, bis alles läuft. Der laufende Schritt blinkt.",
        "<b>Startzeit und Uhr (neu in 1.17):</b> Während eines Updates steht in der Überschrift der App, seit wann es läuft und wie lange schon („Läuft seit 13:28 Uhr · 3:12“). Beim letzten Schritt „Warten, bis alles läuft“ zählt daneben die Restzeit herunter: Dafür hat die App 15 Minuten (Portainer selbst 10), <b>gerechnet ab diesem Schritt</b>, nicht ab dem Start des Updates – Laden und Snapshot zählen nicht mit. In den letzten 3 Minuten wird die Restzeit orange, danach meldet die Karte das Update als abgebrochen. Hält das Update mit einer Rückfrage an, zählt dort die Zeit für deine Antwort. Nach dem Ende stehen Startzeit und Dauer im Ergebnis.",
        "Klappt der Snapshot nicht, hält das Update an und fragt: abbrechen oder ohne Snapshot fortsetzen. Ohne Antwort wird nach 15 Minuten abgebrochen; die App läuft solange mit der alten Version.",
        "Geht vor dem Start der neuen Version etwas schief, startet die App wieder mit der alten. Danach steht in der Karte der Rückweg (alte Image-Zeile, Name des Snapshots). Es läuft immer nur ein Update gleichzeitig.",
        "Portainer selbst aktualisiert Portainers offizieller Updater als kurzlebiger Hilfs-Container – auch mit Snapshot und Rückfall auf die alte Version.",
        "Unter „Vor dem Update prüfen“: <b>Kopieren</b>, <b>Teilen</b>, <b>Als Aufgabe</b> und <b>Claude fragen</b> – z. B. „Muss ich vorher etwas sichern?“ an Claude oder als Aufgabe „Update am Wochenende“. Claude antwortet nur; das Update startest du weiter selbst.",
        "<b>Aufgaben und Fragen schließen sich mit (peBs-Verbund, neu in 1.16):</b> Ist genau die Version installiert, zu der du unter „Vor dem Update prüfen“ eine Aufgabe angelegt oder Claude gefragt hast, hakt peBs Familienaufgaben die Aufgabe ab und die Claude-Frage wird abgelegt – über die Zentrale im peBs Assistenten, egal ob das Update hier, in Portainer oder anders eingespielt wurde.",
      ]);
    }

    // Leiste „Weitergeben“ als Element (Kopieren, Teilen, Als Aufgabe, Claude fragen) – Text aus dem umgebenden Bereich
    _wg(id, titel, bereich, kompakt = false) {
      const t = document.createElement("template");
      t.innerHTML = PebsWeitergeben.knoepfe(this, { id, titel, dom: bereich, quelle: HERKUNFT, tags: ["NAS"] }, { kompakt });
      return t.content.firstElementChild || "";
    }

    _neueUeberschrift() {
      const e = document.createElement("hui-card");
      e.preview = this._preview;
      return e;
    }

    // Überschriften sind die eingebaute Überschriften-Karte (wie beim peBs Aufklapp-Bereich)
    _setzeKarte(e, cfg) {
      if (!e._puGeladen) {
        e._puGeladen = true;
        e.config = cfg;
        if (this._hass) e.hass = this._hass;
        if (typeof e.load === "function") e.load();
      } else if ("config" in e) {
        e.config = cfg;
      } else if (typeof e.setConfig === "function") {
        e.setConfig(cfg);
      }
      // auch beim Umbau den neuesten Stand mitgeben – sonst zeigt das Abzeichen bis zur nächsten Änderung
      // irgendwo im Haus noch den alten Zustand (z. B. „Aktuell“, obwohl gerade eine neue Version gefunden wurde)
      if (this._hass && e.hass !== this._hass) e.hass = this._hass;
    }

    _ids() {
      return updateIds(this._hass);
    }

    _apps() {
      const states = this._hass.states || {};
      const apps = this._ids()
        .map((id) => states[id])
        .filter(Boolean);
      const rang = (st) => (st.state === "on" ? 0 : st.state === "off" ? 2 : 1);
      const name = (st) => String(st.attributes.title || st.attributes.friendly_name || st.entity_id).toLowerCase();
      apps.sort((a, b) =>
        this._config.sortierung === "name"
          ? name(a).localeCompare(name(b))
          : rang(a) - rang(b) || name(a).localeCompare(name(b))
      );
      return apps;
    }

    _aktualisieren() {
      if (!this._hass || !this._config) return;
      if (this._mk.halten(() => this._aktualisieren())) return;
      const alle = this._apps();
      const mitUpdate = alle.filter((st) => st.state === "on");
      const sichtbar = this._config.nur_updates ? mitUpdate : alle;

      // Kopf
      const kopfCfg = {
        type: "heading",
        heading: this._config.titel || "App-Updates",
        heading_style: "title",
        icon: this._config.icon || "mdi:package-up",
        badges: [
          {
            type: "button",
            ...this._pruefAbzeichen(),
            tap_action: { action: "fire-dom-event", portainer_updates_karte: { id: this._id, aktion: "pruefen" } },
          },
        ],
      };
      const kopfSig = JSON.stringify(kopfCfg);
      if (kopfSig !== this._kopfSig) {
        this._kopfSig = kopfSig;
        this._setzeKarte(this._kopf, kopfCfg);
      } else {
        this._kopf.hass = this._hass;
      }
      this._pruefDrehen();
      this._laeuftSetzen();
      this._zusammenfassungSetzen(alle, mitUpdate);

      // Bereiche
      const ids = sichtbar.map((st) => st.entity_id);
      for (const [id, b] of this._bereiche) {
        if (!ids.includes(id)) {
          b.wurzel.remove();
          this._bereiche.delete(id);
        }
      }
      sichtbar.forEach((st, i) => {
        let b = this._bereiche.get(st.entity_id);
        if (!b) {
          b = { wurzel: el("div", { class: "bereich" }), kopf: this._neueUeberschrift(), inhalt: null };
          // ab 1.22.0: Die ganze Überschrift klappt auf und zu, unten steht „Zuklappen“ (Knöpfe rechts behalten ihre eigene Wirkung)
          const id = st.entity_id;
          b.kopf.classList.add("klapp-kopf");
          b.kopf.addEventListener("click", (ev) => {
            const imKnopf = ev.composedPath().some((x) => x && x.localName && (/heading-badge/.test(x.localName) || x.classList?.contains("badges")));
            if (!imKnopf && !String(document.getSelection?.() || "").trim()) this._umschalten(id);
          });
          b.fuss = el("div", { class: "pebs-klapp-fuss", role: "button", tabindex: "0", text: "Zuklappen", onclick: () => {
            this._umschalten(id);
            PebsPosition.zeigen(b.kopf);
          } });
          b.wurzel.append(b.kopf);
          this._bereiche.set(st.entity_id, b);
        }
        if (this._liste.children[i] !== b.wurzel) this._liste.insertBefore(b.wurzel, this._liste.children[i] || null);
        this._bereichAktualisieren(st, b);
      });
      if (!sichtbar.length) {
        if (!this._leer) this._leer = el("div", { class: "leer" });
        this._leer.textContent = alle.length
          ? "Alle Apps sind aktuell."
          : "Noch keine Apps – ist peBs Portainer-Updates eingerichtet und Portainer erreichbar?";
        if (!this._leer.isConnected) this._liste.append(this._leer);
      } else if (this._leer && this._leer.isConnected) {
        this._leer.remove();
      }
    }

    _zusammenfassungSetzen(alle, mitUpdate) {
      let teil = ""; // vorne als Farbfläche: „Alles aktuell“ (grün) oder die Zahl der Updates (blau/magenta)
      let rest = "";
      if (alle.length && alle.every((st) => st.state === "unavailable"))
        rest = "Portainer ist gerade nicht erreichbar – angezeigt wird der letzte Stand.";
      else if (alle.length) {
        const anzahl = mitUpdate.length;
        teil = anzahl === 0 ? "Alles aktuell" : anzahl === 1 ? "1 Update verfügbar" : `${anzahl} Updates verfügbar`;
        const geprueft = alle.map((st) => st.attributes.geprueft).find(Boolean);
        const laeuft = alle.find((st) => this._laeuft(st));
        rest = ` · ${alle.length} ${alle.length === 1 ? "App" : "Apps"}`;
        if (laeuft && this._wartet(laeuft))
          rest += ` · Update von ${laeuft.attributes.title || laeuft.entity_id} wartet auf deine Entscheidung`;
        else if (laeuft) rest += ` · Update läuft: ${laeuft.attributes.title || laeuft.entity_id} (${laeuft.attributes.lauf.prozent} %)`;
        else if (geprueft) rest += ` · zuletzt geprüft ${zeitpunkt(geprueft)}`;
      }
      // magenta, sobald unter den Updates eine neue Hauptversion ist
      const art = !mitUpdate.length
        ? "aktuell"
        : mitUpdate.some((st) => statusArt(st) === "hauptversion")
          ? "hauptversion"
          : "update";
      const z = this._zusammenfassung;
      const sig = JSON.stringify([teil, rest, art]);
      if (z._sig !== sig) {
        z._sig = sig;
        z.replaceChildren(...(teil ? [el("span", { class: `flaeche ${art}`, text: teil })] : []), rest);
      }
      z.hidden = !(teil || rest);
    }

    // ---------- Läuft alles? ----------

    // Sensor „Nicht gestartet“ samt Attributen – null, wenn es ihn nicht gibt (z. B. deaktiviert)
    _zustand() {
      if (!this._hass) return null;
      const { sensor, schalter } = zustandIds(this._hass);
      const st = sensor ? this._hass.states[sensor] : null;
      if (!st || !st.attributes || st.state === "unavailable") return null;
      return { st, a: st.attributes, schalter: st.attributes.schalter || schalter };
    }

    // Aktueller Stand einer App, die nicht läuft (null = läuft oder unbekannt, weil Portainer nicht antwortet)
    _einheit(appId) {
      const z = this._zustand();
      if (!z || !appId || z.a.portainer_erreichbar === false) return null;
      return (z.a.nicht_laufend || []).find((e) => e.id === appId) || null;
    }

    // Startet Docker diese App nach einem Neustart der NAS nicht von selbst? (Eintrag aus ohne_neustart oder null)
    _ohneNeustart(appId) {
      const z = this._zustand();
      if (!z || !appId) return null;
      return (z.a.ohne_neustart || []).find((e) => e.id === appId) || null;
    }

    // Weiß „Läuft alles?“ gerade Bescheid? Dann ersetzt es den Hinweis „läuft gerade nicht“ aus dem letzten Abgleich.
    _zustandAktuell() {
      const z = this._zustand();
      return !!(z && z.a.portainer_erreichbar !== false && z.a.portainer_status === "ok");
    }

    _wegSchluessel(lauf) {
      return `${TAG}:start:${lauf.start}`;
    }

    _weggeklickt(lauf) {
      return !!(lauf && lesen(this._wegSchluessel(lauf)) === true);
    }

    // „um 00:41 Uhr“ – oder „gleich“, wenn der Zeitpunkt schon da ist (z. B. weil gerade ein Update läuft)
    _um(iso) {
      const d = new Date(iso);
      return isNaN(d) || d.getTime() <= Date.now() ? "gleich" : `um ${wann(iso)}`;
    }

    _laeuftSetzen() {
      const b = this._laeuftBlock;
      const z = this._zustand();
      if (!z) {
        b.hidden = true;
        if (b._sig !== null) b.replaceChildren();
        b._sig = null;
        return;
      }
      const a = z.a;
      const schalterSt = z.schalter ? this._hass.states[z.schalter] : null;
      const automatik = schalterSt ? schalterSt.state === "on" : !!a.selbst_starten;
      // „wird gespeichert …“ endet, sobald der Schalter umgesprungen ist (oder nach 8 Sekunden mit Fehler)
      if (this._speichert && (automatik === this._speichert.ziel || Date.now() - this._speichert.beginn > 8000)) {
        if (automatik !== this._speichert.ziel) this._melden("Automatisch starten: Speichern hat nicht geklappt.");
        this._speichert = null;
      }
      // Klick auf „Starten“: dreht, bis der Start in Home Assistant läuft – und solange er läuft
      if (this._startKlick) {
        if (a.start_laeuft) this._startKlick.gesehen = true;
        else if (this._startKlick.gesehen || Date.now() - this._startKlick.beginn > 15000) this._startKlick = null;
      }
      // dasselbe für „Umstellen“ (Neustart-Regel)
      if (this._regelKlick) {
        if (a.start_laeuft && a.start_laeuft.aktion === "regel") this._regelKlick.gesehen = true;
        else if (this._regelKlick.gesehen || Date.now() - this._regelKlick.beginn > 15000) this._regelKlick = null;
      }
      const sig = JSON.stringify([
        a.portainer_erreichbar,
        a.portainer_status,
        a.portainer,
        a.nicht_laufend,
        a.im_update,
        a.portainer_update,
        a.ausgenommen,
        a.ohne_neustart,
        a.anzahl_apps,
        a.start_laeuft,
        a.letzter_start,
        this._weggeklickt(a.letzter_start),
        automatik,
        !!z.schalter,
        a.selbst_starten_minuten,
        this._startKlick && this._startKlick.ziel,
        this._startFehler || "",
        !!this._speichert,
        this._regelKlick && this._regelKlick.ziel,
        this._regelFrage,
        this._regelFehler || "",
      ]);
      b.hidden = false;
      if (b._sig === sig) return;
      b._sig = sig;

      const teile = [];
      if (a.start_laeuft) teile.push(this._startBanner(a.start_laeuft, true));
      else if (a.letzter_start && !this._weggeklickt(a.letzter_start)) teile.push(this._startBanner(a.letzter_start, false));
      teile.push(this._laeuftZeile(a, automatik, z.schalter));
      const weg = a.portainer_erreichbar === false;
      const nicht = weg ? [] : a.nicht_laufend || [];
      if (nicht.length) {
        const liste = el("ul", { class: "nicht-laufend" });
        for (const e of nicht) liste.append(this._nichtLaufendEintrag(e, a, automatik));
        teile.push(liste);
      }
      const knoepfe = el("div", { class: "knoepfe" });
      if (weg && !a.portainer_update && (a.portainer || {}).dsm_bereit) knoepfe.append(this._startKnopf("portainer", "Portainer starten"));
      if (nicht.filter((e) => e.startbar).length > 1) knoepfe.append(this._startKnopf("alle", "Alle starten"));
      if (knoepfe.children.length) teile.push(knoepfe);
      if (this._startFehler) teile.push(el("div", { class: "fehlertext", text: this._startFehler }));
      if (!weg && (a.ausgenommen || []).length) {
        const namen = a.ausgenommen.map((e) => `${e.name} (${e.grund || "läuft nicht"})`).join(", ");
        teile.push(el("div", { class: "ausgenommen", text: `Darf gestoppt sein, zählt nicht mit: ${namen}` }));
      }
      if (!weg && (a.ohne_neustart || []).length) teile.push(this._neustartWarnung(a.ohne_neustart));
      b.replaceChildren(...teile);
    }

    // Warnung: diese Apps startet Docker nach einem Neustart der NAS nicht von selbst – je App „Umstellen“ (mit
    // Rückfrage), darunter eingeklappt: warum, und was beim Umstellen passiert
    _neustartWarnung(liste) {
      const box = el(
        "div",
        { class: "neustart" },
        el(
          "div",
          { class: "neustart-kopf" },
          el("ha-icon", { icon: "mdi:restart-alert" }),
          el("span", { text: `Nach einem Neustart der NAS starten nicht von selbst: ${namenListe(liste.map((e) => e.name))}` })
        )
      );
      const ul = el("ul", { class: "neustart-liste" });
      for (const e of liste) {
        const container = (e.container || []).map((c) => `${c.name} (${regelText(c.regel)})`).join(", ");
        const zeile = el("div", { class: "neustart-app" }, el("span", {}, el("b", { text: e.name }), e.stack ? ` – Stack ${e.stack}: ` : ": ", container));
        const li = el("li", {}, zeile);
        if (e.nicht_umstellbar) li.append(el("div", { class: "neben", text: `Von hier nicht umstellbar: ${e.nicht_umstellbar}.` }));
        else zeile.append(this._regelKnopf(e.id, "Umstellen", "mini", "oben"));
        ul.append(li);
      }
      box.append(ul);
      if (liste.filter((e) => !e.nicht_umstellbar).length > 1) {
        box.append(el("div", { class: "knoepfe" }, this._regelKnopf("alle", "Alle umstellen", "klein", "oben")));
      }
      if (this._regelFrage && this._regelFrage.ort === "oben") box.append(this._regelRueckfrage(liste));
      if (this._regelFehler) box.append(el("div", { class: "fehlertext", text: this._regelFehler }));
      const warum = el(
        "details",
        { class: "neustart-warum", open: this._neustartOffen ? true : null },
        el("summary", {}, el("ha-icon", { icon: "mdi:help-circle-outline" }), el("span", { text: "Warum, und was passiert beim Umstellen?" }))
      );
      warum.addEventListener("toggle", () => {
        this._neustartOffen = warum.open;
      });
      const stacks = liste.map((e) => e.stack).filter(Boolean);
      warum.append(
        el(
          "div",
          { class: "neustart-text" },
          "Ihre Neustart-Regel ist nicht „always“ oder „unless-stopped“. Beim Herunterfahren beenden sich die Container sauber – „on-failure“ greift aber nur nach einem Absturz, also bleiben sie danach aus (z. B. nach einem Stromausfall). Bis das behoben ist, startet „Automatisch starten“ sie nach der Ausfallzeit selbst.",
          el("br"),
          el("b", { text: "Umstellen: " }),
          "Bei Stacks trägt die Integration in der Stack-Datei bei jedem Dienst ",
          el("code", { text: "restart: unless-stopped" }),
          " ein (statt „on-failure“ bzw. zusätzlich, wo nichts steht – sonst ändert sie nichts) und stellt den Stack neu bereit wie „Update the stack“, ohne Images neu zu laden. Die App startet dabei einmal kurz neu; bei mehreren Apps eine nach der anderen. Einzelne Container stellt sie direkt um – die laufen einfach weiter. Danach prüft sie, ob alles läuft und Docker die neue Regel meldet – sonst stellt sie die Regel direkt am Container um. Das Ergebnis steht oben. Stacks aus einem Git-Repository oder mit „deploy: restart_policy“ stellt sie nicht um.",
          el("br"),
          el("b", { text: "Von Hand: " }),
          `In Portainer → Stacks → ${stacks.length ? namenListe(stacks) : "der Stack"} → Editor bei jedem Dienst `,
          el("code", { text: "restart: unless-stopped" }),
          " eintragen und „Update the stack“ drücken."
        )
      );
      box.append(warum);
      return box;
    }

    // „Umstellen“-Knopf (Neustart-Regel): erst Rückfrage, dann Dienst – dreht, solange umgestellt wird
    _regelKnopf(ziel, text, groesse = "", ort = "oben") {
      const z = this._zustand();
      const lauf = z && z.a.start_laeuft;
      const regelLauf = !!(lauf && lauf.aktion === "regel");
      const klick = this._regelKlick;
      const dreht = regelLauf
        ? ziel === "alle" || (lauf.apps || []).some((x) => x.id === ziel && x.ok === null)
        : !!(klick && klick.ziel === ziel);
      const klasse = ["knopf", groesse, dreht ? "dreht" : ""].filter(Boolean).join(" ");
      return el(
        "button",
        {
          class: klasse,
          disabled: !!(lauf || klick),
          title: lauf && !regelLauf ? "Gerade wird gestartet – danach" : null,
          onclick: () => {
            this._regelFrage = { ziel, ort };
            this._regelFehler = "";
            this._aktualisieren();
          },
        },
        el("ha-icon", { icon: dreht ? "mdi:loading" : "mdi:restart" }),
        dreht ? "Wird umgestellt …" : text
      );
    }

    // Rückfrage vor dem Umstellen: was passiert, wer startet kurz neu
    _regelRueckfrage(liste) {
      const ziel = this._regelFrage.ziel;
      const betroffen = liste.filter((e) => !e.nicht_umstellbar && (ziel === "alle" || e.id === ziel));
      if (!betroffen.length) return "";
      const stacks = betroffen.filter((e) => e.art === "stack");
      const einzeln = betroffen.filter((e) => e.art !== "stack");
      const saetze = [];
      if (stacks.length) {
        saetze.push(
          `${namenListe(stacks.map((e) => e.name))}: in der Stack-Datei bei jedem Dienst „restart: unless-stopped“ eintragen und neu bereitstellen – ${stacks.length === 1 ? "die App startet" : "jede App startet"} dabei einmal kurz neu${stacks.length > 1 ? " (eine nach der anderen)" : ""}.`
        );
      }
      if (einzeln.length) saetze.push(`${namenListe(einzeln.map((e) => e.name))}: Regel direkt am Container ändern – läuft einfach weiter.`);
      return el(
        "div",
        { class: "bestaetigen" },
        el("div", { text: `${saetze.join(" ")} Jetzt umstellen?` }),
        el(
          "div",
          { class: "knoepfe" },
          el("button", { class: "knopf haupt klein", onclick: () => this._regelUmstellen(ziel) }, el("ha-icon", { icon: "mdi:restart" }), "Ja, umstellen"),
          el(
            "button",
            {
              class: "knopf klein",
              onclick: () => {
                this._regelFrage = null;
                this._aktualisieren();
              },
            },
            "Abbrechen"
          )
        )
      );
    }

    async _regelUmstellen(ziel) {
      if (this._regelKlick || !this._hass) return;
      this._regelFrage = null;
      this._regelKlick = { ziel, beginn: Date.now(), gesehen: false };
      this._regelFehler = "";
      this._aktualisieren();
      try {
        await this._hass.callService(DIENST_NEUSTART_REGEL[0], DIENST_NEUSTART_REGEL[1], ziel === "alle" ? {} : { app_id: ziel });
      } catch (err) {
        this._regelKlick = null;
        this._regelFehler = String((err && err.message) || err);
        this._melden(`Neustart-Regel: ${this._regelFehler}`);
      }
      setTimeout(() => {
        if (this._regelKlick && !this._regelKlick.gesehen) this._regelKlick = null;
        this._aktualisieren();
      }, 2500);
      this._aktualisieren();
    }

    // Laufender Start (dreht) bzw. Ergebnis des letzten: grün ✓, orange teilweise, rot mit Grund – wegklickbar
    _startBanner(lauf, laeuft) {
      const art = laeuft
        ? "laeuft"
        : lauf.status === "erfolgreich"
          ? "gut"
          : lauf.status === "teilweise"
            ? "teil"
            : "schlecht";
      const icon = { laeuft: "mdi:loading", gut: "mdi:check-circle", teil: "mdi:alert-circle", schlecht: "mdi:close-circle" }[art];
      const apps = lauf.apps || [];
      const regel = lauf.aktion === "regel";
      const kopf = laeuft
        ? regel
          ? `Stelle die Neustart-Regel um: ${namenListe(apps.map((x) => x.name))} …`
          : `Starte ${namenListe(apps.map((x) => x.name))} …`
        : regel
          ? { gut: "Neustart-Regel umgestellt", teil: "Teilweise umgestellt", schlecht: "Umstellen hat nicht geklappt" }[art]
          : { gut: "Gestartet", teil: "Teilweise gestartet", schlecht: "Starten hat nicht geklappt" }[art];
      const wer = lauf.ausloeser === "selbst" ? "selbst" : "von Hand";
      const wie = laeuft ? `${wer}, seit ${wann(lauf.start)}` : `${wer} um ${wann(lauf.ende || lauf.start)}`;
      const text = el("div", { class: "text" }, el("b", { text: kopf }), laeuft ? "" : ` – ${lauf.meldung || ""}`, el("span", { class: "neben", text: ` · ${wie}` }));
      if (laeuft && apps.length) {
        const liste = el("ul", { class: "apps" });
        for (const x of apps) liste.append(el("li", { text: `${x.name}: ${x.text || "…"}` }));
        text.append(liste);
      }
      const box = el("div", { class: `start-ergebnis ${art}` }, el("ha-icon", { icon }), text);
      if (!laeuft) {
        box.append(
          el(
            "button",
            {
              class: "weg",
              title: "Ausblenden",
              onclick: () => {
                schreiben(this._wegSchluessel(lauf), true);
                this._aktualisieren();
              },
            },
            el("ha-icon", { icon: "mdi:close" })
          )
        );
      }
      return box;
    }

    _laeuftZeile(a, automatik, schalterId) {
      const zeile = el("div", { class: "laeuft-zeile" });
      const p = a.portainer || {};
      const max = a.versuche_hoechstens || 3;
      if (a.portainer_erreichbar === false && a.portainer_update) {
        // eigenes Update: Portainer startet dafür neu – kein Ausfall, nichts zu tun
        zeile.append(el("span", { class: "flaeche update", text: "Portainer wird aktualisiert" }), " · solange antwortet er nicht – danach geht es hier von selbst weiter");
        return zeile;
      }
      if (a.portainer_erreichbar === false) {
        const rest = [];
        if (p.seit) rest.push(`seit ${wann(p.seit)}`);
        if (p.dsm_gesperrt) rest.push(`die DSM lehnt die Anmeldung ab (${p.dsm_gesperrt}) – bitte in den Optionen der Integration neu anmelden`);
        else if (!p.dsm_bereit) rest.push("starten lässt er sich von hier nur mit dem Zugang zur DSM (Optionen → Snapshot vor Updates)");
        else if (p.naechster_versuch) rest.push(`startet selbst über die DSM ${this._um(p.naechster_versuch)}`);
        else if (p.aufgegeben) rest.push(`${max}-mal selbst versucht – bitte in der DSM im Container Manager nachsehen`);
        zeile.append(el("span", { class: "flaeche gestoppt", text: "Portainer antwortet nicht" }), rest.length ? ` · ${rest.join(" · ")}` : "");
        return zeile;
      }
      if (a.portainer_status === "anmeldung") {
        zeile.append(el("span", { class: "flaeche gestoppt", text: "Zugriffsschlüssel abgelehnt" }), " · Portainer antwortet, verrät aber nichts – bitte die Integration neu anmelden");
        return zeile;
      }
      const nicht = (a.nicht_laufend || []).length;
      const imUpdate = a.im_update || [];
      const alle = a.anzahl_apps || 0;
      const laufen = Number.isFinite(a.laufen) ? a.laufen : alle - nicht - imUpdate.length;
      // für ein Update gestoppt: zählt nicht als „nicht gestartet“, steht nur zur Info dabei
      const update = imUpdate.length
        ? `${namenListe(imUpdate.map((e) => e.name))} ${imUpdate.length === 1 ? "wird" : "werden"} gerade aktualisiert · `
        : "";
      let flaeche;
      if (nicht) flaeche = el("span", { class: "flaeche gestoppt", text: `${nicht} nicht gestartet` });
      else if (imUpdate.length) flaeche = el("span", { class: "flaeche update", text: "Update läuft" });
      else flaeche = el("span", { class: "flaeche aktuell", text: "Alles läuft" });
      zeile.append(
        flaeche,
        nicht || imUpdate.length
          ? ` · ${update}${laufen} von ${alle} ${alle === 1 ? "App läuft" : "Apps laufen"} · `
          : ` · ${alle} ${alle === 1 ? "App" : "Apps"} · `,
        this._schalterKnopf(automatik, a.selbst_starten_minuten, schalterId)
      );
      return zeile;
    }

    _nichtLaufendEintrag(e, a, automatik) {
      const max = a.versuche_hoechstens || 3;
      const li = el(
        "li",
        {},
        el(
          "div",
          { class: "app-kopf" },
          el("span", { class: "app-name", text: e.name }),
          el("span", { class: "app-grund", text: e.grund || "läuft nicht" })
        )
      );
      const neben = [];
      if (e.seit) neben.push(`seit ${wann(e.seit)}`);
      if (e.zustand === "gestoppt") neben.push("startet nicht von selbst (bewusst angehalten?)");
      else if (e.zustand === "startet_neu") neben.push("Docker startet ihn ständig neu – Starten hilft da nicht, bitte das Protokoll in Portainer ansehen");
      else if (e.aufgegeben) neben.push(`${max}-mal selbst versucht – jetzt bist du dran`);
      else if (e.naechster_versuch) neben.push(`startet selbst ${this._um(e.naechster_versuch)}${e.versuche ? ` (Versuch ${e.versuche + 1} von ${max})` : ""}`);
      else if (e.selbst && !automatik) neben.push("Automatisch starten ist aus");
      if (neben.length) li.append(el("div", { class: "neben", text: neben.join(" · ") }));
      const knoepfe = el("div", { class: "knoepfe" });
      if (e.startbar) knoepfe.append(this._startKnopf(e.id, "Starten", "klein"));
      if (e.portainer_url) {
        knoepfe.append(
          el("a", { class: "knopf klein", href: e.portainer_url, target: "_blank", rel: "noreferrer" }, el("ha-icon", { icon: "mdi:docker" }), "In Portainer")
        );
      }
      if (knoepfe.children.length) li.append(knoepfe);
      return li;
    }

    // Starten-Knopf: dreht, solange gestartet wird (dann sind alle Starten-Knöpfe gesperrt)
    _startKnopf(ziel, text, groesse = "") {
      const z = this._zustand();
      const lauf = z && z.a.start_laeuft;
      const klick = this._startKlick;
      const alles = ziel === "alle" || ziel === "portainer";
      const dreht = lauf
        ? lauf.aktion !== "regel" && (alles || (lauf.apps || []).some((x) => x.id === ziel))
        : !!(klick && klick.ziel === ziel);
      const klasse = ["knopf", groesse, alles ? "haupt" : "", dreht ? "dreht" : ""].filter(Boolean).join(" ");
      return el(
        "button",
        { class: klasse, disabled: !!(lauf || klick), onclick: () => this._starten(ziel) },
        el("ha-icon", { icon: dreht ? "mdi:loading" : "mdi:play" }),
        dreht ? "Startet …" : text
      );
    }

    async _starten(ziel) {
      if (this._startKlick || !this._hass) return;
      this._startKlick = { ziel, beginn: Date.now(), gesehen: false };
      this._startFehler = "";
      this._aktualisieren();
      const daten = ziel === "alle" || ziel === "portainer" ? {} : { app_id: ziel };
      try {
        await this._hass.callService(DIENST_STARTEN[0], DIENST_STARTEN[1], daten);
      } catch (err) {
        this._startKlick = null;
        this._startFehler = String((err && err.message) || err);
        this._melden(`Starten: ${this._startFehler}`);
      }
      // Kam kein Start zustande (es lief schon alles), dreht der Knopf nicht weiter
      setTimeout(() => {
        if (this._startKlick && !this._startKlick.gesehen) this._startKlick = null;
        this._aktualisieren();
      }, 2500);
      this._aktualisieren();
    }

    // Schalter „Automatisch starten“ in der Zeile oben – mit blinkendem „wird gespeichert …“
    _schalterKnopf(an, minuten, schalterId) {
      const speichert = !!this._speichert;
      const text = speichert
        ? "wird gespeichert …"
        : !an
          ? "Automatisch starten: aus"
          : minuten > 0
            ? `Automatisch starten nach ${minuten} Min.`
            : "Automatisch starten: nie (0 Min. in den Optionen)";
      return el(
        "button",
        {
          class: `knopf mini schalter ${an ? "an" : "aus"}`,
          disabled: !schalterId || speichert,
          title: schalterId ? (an ? "Ausschalten: dann startet die Integration nichts mehr von selbst" : "Einschalten") : "Schalter nicht gefunden",
          onclick: () => this._selbstUmschalten(schalterId, !an),
        },
        el("ha-icon", { icon: an ? "mdi:restart" : "mdi:restart-off" }),
        el("span", { class: speichert ? "speichert" : null, text })
      );
    }

    async _selbstUmschalten(id, ziel) {
      if (!id || this._speichert || !this._hass) return;
      this._speichert = { ziel, beginn: Date.now() };
      this._aktualisieren();
      try {
        await this._hass.callService("switch", ziel ? "turn_on" : "turn_off", { entity_id: id });
      } catch (err) {
        this._speichert = null;
        this._melden(`Automatisch starten: ${(err && err.message) || err}`);
      }
      setTimeout(() => this._aktualisieren(), 8500);
      this._aktualisieren();
    }

    // Im App-Bereich: aktueller Stand aus „Läuft alles?“ samt „Starten“
    _ausBlock(e) {
      const z = this._zustand();
      const max = (z && z.a.versuche_hoechstens) || 3;
      const teile = [`Läuft nicht: ${e.grund || "–"}`];
      if (e.seit) teile.push(`seit ${wann(e.seit)}`);
      if (e.zustand === "gestoppt") teile.push("startet nicht von selbst");
      else if (e.aufgegeben) teile.push(`${max}-mal selbst versucht`);
      else if (e.naechster_versuch) teile.push(`startet selbst ${this._um(e.naechster_versuch)}`);
      const block = el(
        "div",
        { class: "aus-block" },
        el("div", { class: "hinweis aus" }, el("ha-icon", { icon: "mdi:stop-circle-outline" }), el("span", { text: teile.join(" · ") }))
      );
      if (e.startbar) block.append(el("div", { class: "knoepfe" }, this._startKnopf(e.id, "Starten")));
      return block;
    }

    // ---------- ein Bereich je App ----------

    _schluessel(st) {
      return `${TAG}:${st.entity_id}:${st.attributes.latest_version || ""}`;
    }

    _laeuft(st) {
      const lauf = st.attributes.lauf;
      return !!(lauf && (lauf.status === "laeuft" || lauf.status === "wartet"));
    }

    _wartet(st) {
      const lauf = st.attributes.lauf;
      return !!(lauf && lauf.status === "wartet");
    }

    // Ergebnis eines Updates bleibt sichtbar, bis man es wegklickt (oder 12 Stunden vergangen sind)
    _laufSichtbar(st) {
      const lauf = st.attributes.lauf;
      if (!lauf) return false;
      return this._laeuft(st) || lesen(`${TAG}:${st.entity_id}:lauf:${lauf.start}`) !== true;
    }

    _istOffen(st) {
      if (this._laeuft(st) || this._bestaetigen.has(st.entity_id)) return true;
      const gemerkt = lesen(this._schluessel(st));
      if (gemerkt !== null) return gemerkt;
      if (this._laufSichtbar(st)) return true;
      return st.state === "on";
    }

    _titel(st) {
      const a = st.attributes;
      const name = a.title || a.friendly_name || st.entity_id;
      if (st.state === "unavailable") return `${name} · nicht erreichbar`;
      const inst = a.installed_version;
      const neu = a.latest_version;
      if (this._wartet(st)) return `${name} · Update wartet auf dich`;
      if (this._laeuft(st)) return `${name} · wird aktualisiert (${a.lauf.prozent} %)`;
      const aus = this._einheit(a.app_id) ? " · läuft nicht" : "";
      if (st.state === "on") return `${name} · ${inst} → ${neu}${aus}`;
      if (inst) return `${name} · ${inst}${aus}`;
      return `${name} · Version unbekannt${aus}`;
    }

    _icon(st) {
      return ICONS[String(st.attributes.repo || "").toLowerCase()] || "mdi:package-variant-closed";
    }

    _bereichAktualisieren(st, b) {
      const offen = this._istOffen(st);
      const kopfCfg = {
        type: "heading",
        heading: this._titel(st),
        heading_style: this._config.stil === "subtitle" ? "subtitle" : "title",
        icon: this._icon(st),
        badges: [
          ...(this._laeuft(st) ? [{ type: `custom:${LAUFZEIT_TAG}`, entity: st.entity_id }] : []),
          { type: `custom:${STATUS_TAG}`, entity: st.entity_id },
          {
            type: "button",
            icon: offen ? ICON_AUF : ICON_ZU,
            tap_action: {
              action: "fire-dom-event",
              portainer_updates_karte: { id: this._id, aktion: "umschalten", entity: st.entity_id },
            },
          },
        ],
      };
      const kopfSig = JSON.stringify(kopfCfg);
      if (kopfSig !== b.kopfSig) {
        b.kopfSig = kopfSig;
        this._setzeKarte(b.kopf, kopfCfg);
      } else {
        b.kopf.hass = this._hass;
      }

      if (!offen) {
        if (b.inhalt) b.inhalt.hidden = true;
        b.fuss.remove();
        return;
      }
      // ohne Fortschritt und Prüfzeit vergleichen – sonst würde der ganze Bereich bei jedem Schritt neu gezeichnet
      const { lauf, in_progress, update_percentage, geprueft, ...rest } = st.attributes;
      const laufZeigen = this._laufSichtbar(st);
      const rueckfrage = this._bestaetigen.get(st.entity_id);
      // dazu der aktuelle Stand aus „Läuft alles?“ (läuft nicht, Starten-Knopf)
      const z = this._zustand();
      const zustandSig = [
        this._zustandAktuell(),
        this._einheit(rest.app_id),
        this._ohneNeustart(rest.app_id),
        z && z.a.start_laeuft ? [z.a.start_laeuft.aktion, (z.a.start_laeuft.apps || []).map((x) => [x.id, x.ok])] : null,
        this._startKlick ? this._startKlick.ziel : null,
        this._regelKlick ? this._regelKlick.ziel : null,
        this._regelFrage && this._regelFrage.ziel === rest.app_id ? this._regelFrage.ort : null,
        PebsWeitergeben.claudeAnzahl(this, HERKUNFT, `pruefen:${st.entity_id}:${rest.latest_version}`),
      ];
      const inhaltSig = JSON.stringify([st.state, rest, laufZeigen && lauf.status, rueckfrage ? rueckfrage.stand : 0, zustandSig]);
      if (!b.inhalt || inhaltSig !== b.inhaltSig) {
        const neu = this._inhalt(st);
        if (b.inhalt) b.inhalt.replaceWith(neu);
        else b.wurzel.append(neu);
        b.inhalt = neu;
        b.inhaltSig = inhaltSig;
      }
      if (laufZeigen) {
        if (!b.lauf || b.lauf._start !== lauf.start) b.lauf = this._laufAufbau(st);
        this._laufAktualisieren(b.lauf, lauf);
        if (b.inhalt.firstChild !== b.lauf) b.inhalt.prepend(b.lauf);
      } else if (b.lauf) {
        b.lauf.remove();
        b.lauf = null;
      }
      b.inhalt.hidden = false;
      // während eines Updates und bei offener Rückfrage bleibt der Bereich offen – dann auch keine Zeile zum Zuklappen
      if (this._laeuft(st) || this._bestaetigen.has(st.entity_id)) b.fuss.remove();
      else if (b.wurzel.lastChild !== b.fuss) b.wurzel.append(b.fuss);
    }

    // ---------- Fortschritt eines Updates ----------

    _laufAufbau(st) {
      const lauf = st.attributes.lauf;
      const box = el("div", { class: "lauf" });
      box._start = lauf.start;
      box._icon = el("ha-icon", { icon: "mdi:progress-upload" });
      box._titel = el("span");
      box._rechts = el("span", { class: "rechts" });
      box._weg = el(
        "button",
        {
          class: "weg",
          title: "Ausblenden",
          onclick: () => {
            schreiben(`${TAG}:${st.entity_id}:lauf:${lauf.start}`, true);
            this._aktualisieren();
          },
        },
        el("ha-icon", { icon: "mdi:close" })
      );
      box._prozent = el("span");
      box._rechts.append(box._prozent, box._weg);
      box._zeit = el(LAUFZEIT_TAG, { "lang-form": "" });
      box._balken = el("div");
      box._liste = el("ul", { class: "schritte" });
      box._zeilen = new Map();
      for (const s of lauf.schritte || []) {
        const icon = el("ha-icon");
        const text = el("span", { class: "text" });
        const zeile = el("li", { class: "schritt" }, icon, text);
        box._zeilen.set(s.id, { zeile, icon, text });
        box._liste.append(zeile);
      }
      box._meldung = el("div");
      box._rueckweg = el("div", { class: "hinweis" }, el("ha-icon", { icon: "mdi:backup-restore" }), el("span"));
      box._frage = this._frageAufbau(st);
      box.append(
        el("div", { class: "lauf-kopf" }, box._icon, box._titel, box._rechts),
        box._zeit,
        el("div", { class: "balken" }, box._balken),
        box._frage,
        box._liste,
        box._meldung,
        box._rueckweg
      );
      return box;
    }

    // Snapshot ging nicht: das Update hält an – abbrechen (Standard) oder ohne Snapshot fortsetzen
    _frageAufbau(st) {
      const box = el("div", { class: "frage", hidden: true });
      box._grund = el("div");
      box._frist = el("div", { class: "tipp" });
      box._fehler = el("div", { class: "fehlertext", hidden: true });
      const senden = async (fortsetzen) => {
        box._ab.disabled = box._weiter.disabled = true;
        box._fehler.hidden = true;
        try {
          await this._hass.callService(DIENST_ANTWORTEN[0], DIENST_ANTWORTEN[1], { entity_id: st.entity_id, fortsetzen });
        } catch (err) {
          box._fehler.textContent = (err && err.message) || String(err);
          box._fehler.hidden = false;
          box._ab.disabled = box._weiter.disabled = false;
        }
      };
      box._ab = el("button", { class: "knopf haupt", onclick: () => senden(false) }, el("ha-icon", { icon: "mdi:stop" }), "Update abbrechen");
      box._weiter = el(
        "button",
        { class: "knopf", onclick: () => senden(true) },
        el("ha-icon", { icon: "mdi:play" }),
        "Ohne Snapshot fortsetzen"
      );
      box.append(
        el("div", { class: "titel", text: "Snapshot fehlgeschlagen – das Update ist angehalten" }),
        box._grund,
        el("div", { text: "Soll es ohne Snapshot weiterlaufen? Dann gibt es für die Daten keinen Rückweg über einen Snapshot." }),
        box._frist,
        el("div", { class: "knoepfe" }, box._ab, box._weiter),
        box._fehler
      );
      return box;
    }

    _laufAktualisieren(box, lauf) {
      const fest = lauf.aktion === "festschreiben";
      const selbst = lauf.aktion === "portainer";
      const status = lauf.status || "laeuft";
      box.className = `lauf ${status}`;
      let titel;
      if (status === "wartet") titel = `Update auf ${lauf.ziel} angehalten – wartet auf deine Entscheidung`;
      else if (status === "laeuft")
        titel = fest
          ? `Feste Version ${lauf.ziel} wird eingetragen …`
          : selbst
            ? `Portainer-Update auf ${lauf.ziel} läuft …`
            : `Update auf ${lauf.ziel} läuft …`;
      else if (status === "fertig")
        titel = fest
          ? `Feste Version ${lauf.ziel} eingetragen`
          : selbst
            ? `Portainer läuft mit ${lauf.ziel}`
            : `Update auf ${lauf.ziel} fertig`;
      else titel = fest ? "Feste Version eintragen abgebrochen" : `Update auf ${lauf.ziel} abgebrochen`;
      box._titel.textContent = titel;
      box._icon.setAttribute(
        "icon",
        status === "laeuft"
          ? "mdi:progress-upload"
          : status === "wartet"
            ? "mdi:pause-circle"
            : status === "fertig"
              ? "mdi:check-circle"
              : "mdi:alert-circle"
      );
      const aktiv = status === "laeuft" || status === "wartet";
      box._prozent.textContent = aktiv ? `${lauf.prozent || 0} %` : zeitpunkt(lauf.ende);
      box._weg.hidden = aktiv;
      box._zeit.lauf = lauf;
      const frage = status === "wartet" ? lauf.frage : null;
      box._frage.hidden = !frage;
      if (frage && box._frage._sig !== `${frage.grund}|${frage.bis}`) {
        box._frage._sig = `${frage.grund}|${frage.bis}`;
        box._frage._grund.replaceChildren(el("b", { text: "Grund: " }), frage.grund);
        const uhr = new Date(frage.bis).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
        box._frage._frist.textContent = `${
          lauf.aktion === "portainer" ? "Portainer" : "Die App"
        } läuft so lange mit der alten Version weiter. Ohne Antwort wird das Update um ${uhr} Uhr abgebrochen.`;
        box._frage._ab.disabled = box._frage._weiter.disabled = false;
        box._frage._fehler.hidden = true;
      }
      box._balken.style.width = `${status === "fertig" ? 100 : Math.max(3, lauf.prozent || 0)}%`;
      for (const s of lauf.schritte || []) {
        const z = box._zeilen.get(s.id);
        if (!z) continue;
        const klasse = `schritt ${s.status}`;
        if (z.zeile.className !== klasse) z.zeile.className = klasse; // neuer Zustand → das Blinken springt weiter
        const icon = SCHRITT_ICONS[s.status] || SCHRITT_ICONS.offen;
        if (z.icon.getAttribute("icon") !== icon) z.icon.setAttribute("icon", icon);
        if (z.text.textContent !== s.text) z.text.textContent = s.text;
      }
      const teile = [];
      if (status !== "laeuft" && lauf.meldung) teile.push(lauf.meldung);
      if (status === "fertig" && (lauf.snapshots || []).length) teile.push(`Snapshot: ${lauf.snapshots.join(", ")}.`);
      if (status === "fertig" && lauf.ohne_snapshot) teile.push(`Ohne Snapshot (${lauf.ohne_snapshot}).`);
      if (status === "fertig" && (lauf.begleiter || []).length)
        teile.push(`Mit umgestellt: ${lauf.begleiter.map((b) => `${b.alt} → ${b.neu}`).join(", ")}.`);
      box._meldung.className = status === "fehler" ? "fehlertext" : status === "fertig" ? "gut" : "";
      box._meldung.textContent = teile.join(" ");
      box._meldung.hidden = !teile.length;
      box._rueckweg.lastChild.textContent = lauf.rueckweg || "";
      box._rueckweg.hidden = !lauf.rueckweg;
    }

    _inhalt(st) {
      const a = st.attributes;
      const karte = el("ha-card", { class: "inhalt" });
      if (st.state === "unavailable") {
        karte.append(el("div", { class: "leer", text: "Portainer ist gerade nicht erreichbar oder die App ist ausgeblendet." }));
        return karte;
      }
      const update = st.state === "on";
      const neuer = a.latest_version && a.latest_version !== a.installed_version;
      const uebersprungen = a.skipped_version && a.skipped_version === a.latest_version;

      // Versionen
      const versionen = el("div", { class: "versionen" });
      versionen.append(
        el("span", { class: "label", text: "Läuft" }),
        el("span", { class: "wert", text: a.installed_version || "unbekannt" }),
        el("span", { class: "neben" }, a.image ? el("code", { text: a.image }) : "")
      );
      const releaseLink = a.release_url || (a.repo ? `https://github.com/${a.repo}/releases` : null);
      versionen.append(
        el("span", { class: "label", text: "Neueste" }),
        el("span", { class: update ? "wert neu" : "wert", text: a.latest_version || "unbekannt" }),
        el(
          "span",
          { class: "neben" },
          a.veroeffentlicht ? `veröffentlicht am ${datum(a.veroeffentlicht)}` : "",
          a.veroeffentlicht && releaseLink ? " · " : "",
          releaseLink ? el("a", { href: releaseLink, target: "_blank", rel: "noreferrer", text: "auf GitHub" }) : ""
        )
      );
      karte.append(versionen);

      // Hinweise – „läuft gerade nicht“ aus dem letzten Abgleich nur, solange „Läuft alles?“ nichts Neueres weiß
      const aktuell = this._zustandAktuell();
      for (const h of a.hinweise || []) {
        if (aktuell && a.zustand_hinweis && h === a.zustand_hinweis) continue;
        karte.append(el("div", { class: "hinweis" }, el("ha-icon", { icon: "mdi:alert-outline" }), el("span", { text: h })));
      }
      const einheit = this._einheit(a.app_id);
      if (einheit) karte.append(this._ausBlock(einheit));
      const neustart = this._ohneNeustart(a.app_id);
      if (neustart) {
        const container = (neustart.container || []).map((c) => `${c.name} (${regelText(c.regel)})`).join(", ");
        const text = el("span", {}, `Startet nach einem Neustart der NAS nicht von selbst – Neustart-Regel: ${container}. `);
        if (neustart.nicht_umstellbar) {
          text.append(`Von hier nicht umstellbar: ${neustart.nicht_umstellbar}. Abhilfe: bei jedem Dienst `, el("code", { text: "restart: unless-stopped" }), " eintragen.");
        } else {
          text.append("„Umstellen“ trägt bei jedem Dienst ", el("code", { text: "restart: unless-stopped" }), " ein (mit Rückfrage).");
        }
        const hinweis = el("div", { class: "hinweis neustart-hinweis" }, el("ha-icon", { icon: "mdi:restart-alert" }), text);
        karte.append(hinweis);
        if (!neustart.nicht_umstellbar) {
          karte.append(el("div", { class: "knoepfe" }, this._regelKnopf(a.app_id, "Umstellen", "klein", "app")));
          if (this._regelFrage && this._regelFrage.ort === "app" && this._regelFrage.ziel === a.app_id) karte.append(this._regelRueckfrage([neustart]));
        }
      }
      if (uebersprungen) {
        karte.append(
          el(
            "div",
            { class: "hinweis info" },
            el("ha-icon", { icon: "mdi:debug-step-over" }),
            el("span", { text: `Version ${a.latest_version} hast du übersprungen.` })
          )
        );
      }
      if (a.eigener_hinweis) {
        karte.append(
          el("div", { class: "hinweis eigen" }, el("ha-icon", { icon: "mdi:note-text-outline" }), el("span", { text: a.eigener_hinweis }))
        );
      }

      // Release-Notes: die der neuen Version nur, solange sie nicht installiert ist – die der installierten immer
      if (neuer) {
        const anzahl = (a.zwischenversionen || []).length;
        const ueberschrift =
          update && anzahl > 1
            ? `Was ist neu seit ${a.installed_version} (${anzahl} Versionen)`
            : `Was ist neu in ${a.latest_version}`;
        karte.append(
          this._notizenBlock(ueberschrift, update && !uebersprungen && !this._laeuft(st), (ziel) =>
            this._notizenEinsetzen(st, ziel)
          )
        );
      }
      if (a.installed_version && a.repo) {
        karte.append(
          this._notizenBlock(`Release-Notes der installierten Version ${a.installed_version}`, !neuer, (ziel) =>
            this._installiertEinsetzen(st, ziel)
          )
        );
      }

      // Vor dem Update prüfen: neue Hauptversion, Begleiter (was die Release-Notes verlangen), Breaking Changes
      const funde = a.abhaengigkeiten || [];
      if (update) {
        const block = el("div", { class: "block" }, el("div", { class: "titel", text: "Vor dem Update prüfen" }));
        // Fragen an Claude zu dieser Version als orange Zahl (ab 1.18.0; zeichnet über inhaltSig neu, wenn sie sich ändert)
        const czT = PebsWeitergeben.claudeZahl(this, PebsWeitergeben.claudeAnzahl(this, HERKUNFT, `pruefen:${st.entity_id}:${a.latest_version}`));
        if (czT) block.firstElementChild.insertAdjacentHTML("beforeend", czT);
        if (a.hauptversionssprung) {
          block.append(
            el(
              "div",
              { class: "hinweis" },
              el("ha-icon", { icon: "mdi:numeric-1-box-multiple-outline" }),
              el("span", {
                text: `Neue Hauptversion (${a.installed_version} → ${a.latest_version}) – oft mit Breaking Changes. Bitte die Release-Notes lesen.`,
              })
            )
          );
        }
        block.append(this._begleiterBlock(st));
        if (funde.length) {
          const liste = el("ul");
          for (const f of funde) liste.append(el("li", {}, "Breaking: ", el("b", { text: f.version || "" }), ` – ${f.text}`));
          block.append(liste);
        }
        if (a.zwischen_unvollstaendig) {
          block.append(
            el("div", {
              class: "tipp",
              text: "Die installierte Version ist älter als die letzten 50 Releases – nicht alle Zwischenversionen ließen sich prüfen.",
            })
          );
        }
        block.append(this._wg(`pruefen:${st.entity_id}:${a.latest_version}`, `${this._titel(st)}: vor dem Update prüfen`, ".block"));
        karte.append(block);
      }

      // Begleiter im Stack
      if ((a.weitere || []).length) {
        const liste = el("ul");
        for (const c of a.weitere) {
          let zusatz = "";
          if (c.gleiches_image) zusatz = " – gleiches Image wie die App, wird mit aktualisiert";
          else if (c.neue_hauptversion)
            zusatz = el("span", {
              class: "warnung",
              text: ` – Hauptversion ${c.neue_hauptversion} verfügbar (läuft: ${c.hauptversion})${
                c.datenbank ? ", Wechsel nur mit Datenbank-Migration nach Anleitung der App" : ""
              }`,
            });
          liste.append(
            el(
              "li",
              {},
              `${c.name}: `,
              el("code", { text: c.image }),
              c.zustand && c.zustand !== "running" ? ` (${c.zustand})` : "",
              zusatz
            )
          );
        }
        karte.append(el("div", { class: "block" }, el("div", { class: "titel", text: "Weitere Container im Stack" }), liste));
      }

      // Anleitung (von Hand)
      if ((a.anleitung || []).length) {
        const liste = el("ol");
        for (const schritt of a.anleitung) liste.append(el("li", {}, mitCode(schritt, [a.neues_image, a.image])));
        const vonHand = el(
          "div",
          { class: "block" },
          el("div", { class: "titel", text: a.installierbar ? "Von Hand aktualisieren" : "So aktualisierst du" }),
          liste,
          a.tipp ? el("div", { class: "tipp", text: a.tipp }) : ""
        );
        if (a.installierbar && !update) {
          // ohne Update nur zum Nachlesen – zugeklappt
          karte.append(
            el(
              "details",
              { class: "notizen" },
              el("summary", {}, "Von Hand aktualisieren"),
              el("div", { class: "notizen-inhalt" }, liste, a.tipp ? el("div", { class: "tipp", text: a.tipp }) : "")
            )
          );
        } else {
          karte.append(vonHand);
        }
      }

      // Installieren: Rückfrage oder Grund, warum es nicht geht
      const rueckfrage = this._bestaetigen.get(st.entity_id);
      if (rueckfrage && a.installierbar && !this._laeuft(st)) {
        karte.append(this._rueckfrage(st, rueckfrage));
      } else if (!a.installierbar && a.install_grund) {
        karte.append(
          el("div", { class: "hinweis info" }, el("ha-icon", { icon: "mdi:information-outline" }), el("span", { text: a.install_grund }))
        );
      }

      // Knöpfe
      const knoepfe = el("div", { class: "knoepfe" });
      if (a.installierbar && !rueckfrage && !this._laeuft(st)) {
        const fest = a.install_aktion === "festschreiben";
        const anderes = !!a.installation_laeuft;
        knoepfe.append(
          el(
            "button",
            {
              class: fest ? "knopf" : "knopf haupt",
              disabled: anderes,
              title: anderes ? "Es läuft gerade ein anderes Update." : null,
              onclick: () => {
                this._bestaetigen.set(st.entity_id, {
                  stand: Date.now(),
                  snapshot: !fest && !!a.snapshot_bereit,
                  gelesen: false,
                  begleiter: false,
                  uebergehen: false,
                  fehler: "",
                });
                this._aktualisieren();
              },
            },
            el("ha-icon", { icon: fest ? "mdi:pin-outline" : "mdi:package-up" }),
            fest ? `Feste Version ${a.install_ziel} eintragen` : `Update auf ${a.install_ziel} starten`
          )
        );
      }
      if (update) {
        knoepfe.append(
          el(
            "button",
            { class: "knopf", onclick: () => this._dienst("update", "skip", st.entity_id) },
            el("ha-icon", { icon: "mdi:debug-step-over" }),
            "Version überspringen"
          )
        );
      }
      if (uebersprungen) {
        knoepfe.append(
          el(
            "button",
            { class: "knopf", onclick: () => this._dienst("update", "clear_skipped", st.entity_id) },
            el("ha-icon", { icon: "mdi:undo" }),
            "Überspringen zurücknehmen"
          )
        );
      }
      if (a.portainer_url) {
        knoepfe.append(
          el(
            "a",
            { class: "knopf", href: a.portainer_url, target: "_blank", rel: "noreferrer" },
            el("ha-icon", { icon: "mdi:docker" }),
            "In Portainer öffnen"
          )
        );
      }
      if (knoepfe.children.length) karte.append(knoepfe);
      return karte;
    }

    // ---------- Rückfrage vor dem Update ----------

    // Klare Aussage: muss ein Begleiter (Datenbank, Redis …) für die neue Version aktualisiert werden?
    _begleiterBlock(st) {
      const a = st.attributes;
      const pruefung = a.begleiter_pruefung || [];
      const box = el("div", {});
      const zuerst = pruefung.filter((b) => b.ergebnis === "muss" && b.aktion === "datenbank_zuerst");
      const mit = pruefung.filter((b) => b.ergebnis === "muss" && b.aktion === "mitziehen");
      const unklar = pruefung.filter((b) => b.ergebnis === "unklar");
      const namen = (liste) => [...new Set(liste.map((b) => b.name))].join(", ");
      let kopf;
      if (zuerst.length || (mit.length && a.install_sperre))
        kopf = ["muss", "mdi:database-alert", `Muss vorher aktualisiert werden: ${namen(zuerst.length ? zuerst : mit)}`];
      else if (mit.length) kopf = ["mit", "mdi:sync", `Wird mit aktualisiert: ${namen(mit)}`];
      else if (unklar.length) kopf = ["unklar", "mdi:help-circle", `Bitte prüfen: ${namen(unklar)}`];
      else kopf = ["ok", "mdi:check-circle", "Kein Begleiter (Datenbank, Redis …) muss aktualisiert werden"];
      box.append(el("div", { class: `kopfzeile ${kopf[0]}` }, el("ha-icon", { icon: kopf[1] }), kopf[2]));

      if (!pruefung.length) {
        box.append(
          el("div", {
            class: "tipp",
            text: "Die Release-Notes verlangen nichts von Datenbank, Redis & Co.",
          })
        );
        return box;
      }
      const liste = el("ul", { class: "begleiter-liste" });
      for (const b of pruefung) {
        const wo = b.container ? ` (${b.container})` : "";
        let klasse, icon, text;
        if (b.ergebnis === "muss" && b.aktion === "datenbank_zuerst") {
          [klasse, icon] = ["muss", "mdi:database-alert"];
          text = `${b.name}${wo} läuft mit ${b.laeuft}, nötig ist ${b.noetig} oder neuer. Erst die Datenbank aktualisieren – dafür müssen die Daten umziehen. Bis dahin ist das Update gesperrt.`;
        } else if (b.ergebnis === "muss" && b.neues_image) {
          [klasse, icon] = ["mit", "mdi:sync"];
          text = [`${b.name}${wo} läuft mit ${b.laeuft}, nötig ist ${b.noetig} oder neuer – wird mit umgestellt: `, el("code", { text: b.image }), " → ", el("code", { text: b.neues_image })];
        } else if (b.ergebnis === "muss") {
          [klasse, icon] = ["muss", "mdi:alert-circle"];
          text = `${b.name}${wo} läuft mit ${b.laeuft}, nötig ist ${b.noetig} oder neuer – auf Docker Hub ist kein passendes Image zu finden, bitte von Hand umstellen.`;
        } else if (b.ergebnis === "erfuellt") {
          [klasse, icon] = ["ok", "mdi:check-circle"];
          text = `${b.name}${wo}: nötig ist ${b.noetig} oder neuer, läuft mit ${b.laeuft} – passt.`;
        } else if (b.ergebnis === "unklar") {
          [klasse, icon] = ["unklar", "mdi:help-circle"];
          text = b.noetig
            ? `${b.name}${wo}: nötig ist ${b.noetig} oder neuer, die laufende Version (${b.laeuft || "unbekannt"}) ist nicht lesbar – bitte prüfen.`
            : `${b.name}${wo}: die Release-Notes nennen eine Anforderung ohne Versionsnummer – bitte prüfen.`;
        } else if (b.ergebnis === "nicht_genutzt") {
          [klasse, icon] = ["", "mdi:minus-circle-outline"];
          text = `${b.name}: ${b.noetig ? `${b.noetig} oder neuer verlangt, ` : ""}aber kein ${b.name} im Stack – betrifft dich nicht.`;
        } else {
          [klasse, icon] = ["", "mdi:information-outline"];
          text = `${b.name}${wo}: nur ein Hinweis, noch kein Muss.`;
        }
        const quelle = b.quelle
          ? el("span", { class: "quelle", text: `„${b.quelle.text}“${b.quelle.version ? ` (${b.quelle.version})` : ""}` })
          : "";
        liste.append(el("li", { class: klasse }, el("ha-icon", { icon }), el("span", {}, text, quelle)));
      }
      box.append(liste);
      return box;
    }

    _rueckfrage(st, z) {
      const a = st.attributes;
      const fest = a.install_aktion === "festschreiben";
      const mit = a.install_begleiter || [];
      const unklar = (a.begleiter_pruefung || []).some((b) => b.ergebnis === "unklar");
      const box = el("div", { class: "bestaetigen" });
      if (fest) {
        box.append(
          el("div", { class: "titel", text: `Feste Version ${a.install_ziel} eintragen?` }),
          el(
            "div",
            {},
            mitCode(
              `Im Stack wird ${a.image} durch ${a.install_image} ersetzt und die App neu gestartet. Die Version bleibt gleich – deshalb ohne Stoppen und Snapshot. Dauert meist unter einer Minute.`,
              [a.install_image, a.image]
            )
          )
        );
      } else if (a.install_aktion === "portainer") {
        box.append(
          el("div", { class: "titel", text: `Portainer auf ${a.install_ziel} aktualisieren?` }),
          el(
            "div",
            {},
            mitCode(
              `Ablauf: das neue Image und Portainers offiziellen Updater laden → Snapshot → der Updater baut den Portainer-Container mit denselben Einstellungen neu auf (bei einem Fehler startet er wieder die alte Version) → warten, bis Portainer mit der neuen Version antwortet. Portainer ist dabei etwa eine Minute nicht erreichbar, deine Apps laufen weiter. Danach läuft Portainer fest mit ${a.install_image}.`,
              [a.install_image]
            )
          )
        );
      } else {
        box.append(
          el("div", { class: "titel", text: `Update auf ${a.install_ziel} starten?` }),
          el(
            "div",
            {},
            mitCode(
              `Ablauf: neue Images laden (die App läuft noch) → Stack stoppen → Snapshot → im Stack ${a.image} durch ${a.install_image} ersetzen${mit
                .map((b) => ` und ${b.alt} durch ${b.neu}`)
                .join("")} und starten → warten, bis alles läuft. Die App ist dabei ein paar Minuten nicht erreichbar. Geht der Snapshot nicht, hält das Update an und fragt dich.`,
              [a.install_image, a.image, ...mit.map((b) => b.alt), ...mit.map((b) => b.neu)]
            )
          )
        );
      }
      const pflicht = [];
      if (!fest) {
        box.append(
          haken(
            a.snapshot_bereit
              ? "Vorher Snapshot vom docker-Ordner (empfohlen)"
              : "Snapshot – dafür in den Optionen der Integration den Zugang zur DSM einrichten",
            z.snapshot,
            (an) => {
              z.snapshot = an;
              pruefen();
            },
            !a.snapshot_bereit
          )
        );
        if (a.hauptversionssprung) {
          pflicht.push("gelesen");
          box.append(
            haken("Neue Hauptversion – ich habe die Breaking Changes gelesen.", z.gelesen, (an) => {
              z.gelesen = an;
              pruefen();
            })
          );
        }
        if (unklar) {
          pflicht.push("begleiter");
          box.append(
            haken("Anforderungen an Datenbank & Co. (oben, „bitte prüfen“) geprüft – die Begleiter passen.", z.begleiter, (an) => {
              z.begleiter = an;
              pruefen();
            })
          );
        }
        if (a.install_sperre) {
          pflicht.push("uebergehen");
          box.append(
            el("div", { class: "sperre fehlertext", text: `Gesperrt: ${a.install_sperre}` }),
            haken(
              "Ich habe es geprüft: Für dieses Update muss die Datenbank nicht aktualisiert werden – Sperre übergehen.",
              z.uebergehen,
              (an) => {
                z.uebergehen = an;
                pruefen();
              }
            )
          );
        }
      }
      const fehler = el("div", { class: "fehlertext", text: z.fehler || "" });
      fehler.hidden = !z.fehler;
      const starten = el(
        "button",
        { class: "knopf haupt", onclick: () => this._installieren(st, z, starten, fehler) },
        el("ha-icon", { icon: fest ? "mdi:pin-outline" : "mdi:play" }),
        fest ? "Eintragen" : "Update starten"
      );
      const abbrechen = el(
        "button",
        {
          class: "knopf",
          onclick: () => {
            this._bestaetigen.delete(st.entity_id);
            this._aktualisieren();
          },
        },
        "Abbrechen"
      );
      const pruefen = () => {
        starten.disabled = !!z.sendet || !!a.installation_laeuft || pflicht.some((k) => !z[k]);
      };
      pruefen();
      box.append(fehler, el("div", { class: "knoepfe" }, starten, abbrechen));
      if (a.installation_laeuft) {
        box.append(el("div", { class: "tipp", text: "Es läuft gerade ein anderes Update – bitte warten, bis es fertig ist." }));
      }
      return box;
    }

    async _installieren(st, z, knopf, fehlerFeld) {
      const a = st.attributes;
      z.sendet = true;
      knopf.disabled = true;
      fehlerFeld.hidden = true;
      try {
        await this._hass.callService(DIENST_INSTALLIEREN[0], DIENST_INSTALLIEREN[1], {
          entity_id: st.entity_id,
          version: a.install_ziel,
          snapshot: a.install_aktion !== "festschreiben" && !!z.snapshot && !!a.snapshot_bereit,
          bestaetigt: true,
          begleiter_uebergehen: !!a.install_sperre && !!z.uebergehen,
        });
        this._bestaetigen.delete(st.entity_id);
        this._aktualisieren();
      } catch (err) {
        z.sendet = false;
        z.fehler = (err && err.message) || String(err);
        fehlerFeld.textContent = z.fehler;
        fehlerFeld.hidden = false;
        knopf.disabled = false;
      }
    }

    // Aufklappbarer Bereich mit Kasten; geladen wird erst, wenn er offen ist
    _notizenBlock(titel, offen, laden) {
      const { kasten, text } = scrollKasten();
      text.append(el("span", { class: "neben", text: "Release-Notes werden geladen …" }));
      const details = el(
        "details",
        { class: "notizen", open: offen },
        el("summary", {}, titel),
        kasten
      );
      let geladen = false;
      const pruefen = () => {
        if (details.open && !geladen) {
          geladen = true;
          laden(text);
        }
      };
      details.addEventListener("toggle", pruefen);
      pruefen();
      return details;
    }

    // Notizen der neuen Version (bzw. aller Versionen seit der installierten) – von der Integration, ohne den
    // Hinweis „Updates startest du in der Karte“, der im Update-Dialog von Home Assistant oben steht
    async _notizenEinsetzen(st, ziel) {
      const a = st.attributes;
      const schluessel = `${st.entity_id}@${a.latest_version}`;
      if (!this._notizen.has(schluessel)) {
        this._notizen.set(
          schluessel,
          this._hass
            .callWS({ type: "portainer_updates/notizen_neu", entity_id: st.entity_id })
            .then((antwort) => (antwort && antwort.notizen) || null)
            .catch(() => null)
        );
      }
      const [text, markdown] = await Promise.all([this._notizen.get(schluessel), markdownBereit()]);
      if (!text) this._notizen.delete(schluessel); // beim nächsten Öffnen erneut versuchen
      this._notizenZeigen(ziel, text, markdown, a.release_url);
    }

    // Notizen der installierten Version – liefert die Integration (portainer_updates/notizen_installiert)
    async _installiertEinsetzen(st, ziel) {
      const a = st.attributes;
      const schluessel = `${st.entity_id}@installiert@${a.installed_version}`;
      if (!this._notizen.has(schluessel)) {
        this._notizen.set(
          schluessel,
          this._hass.callWS({ type: "portainer_updates/notizen_installiert", entity_id: st.entity_id }).catch(() => null)
        );
      }
      const [release, markdown] = await Promise.all([this._notizen.get(schluessel), markdownBereit()]);
      if (!release) this._notizen.delete(schluessel);
      const link = (release && release.url) || (a.repo ? `https://github.com/${a.repo}/releases` : null);
      this._notizenZeigen(ziel, release && release.notizen, markdown, link);
    }

    _notizenZeigen(ziel, text, markdown, link) {
      ziel.textContent = "";
      if (!text) {
        ziel.append(
          el(
            "span",
            { class: "neben" },
            "Keine Release-Notes.",
            link ? [" ", el("a", { href: link, target: "_blank", rel: "noreferrer", text: "Zur Version auf GitHub" })] : ""
          )
        );
      } else if (markdown) {
        const md = document.createElement("ha-markdown");
        md.breaks = true;
        md.content = text;
        ziel.append(md);
      } else {
        ziel.append(el("pre", { text }));
      }
    }

    // ---------- Bedienung ----------

    _llCustom(ev) {
      const d = ev.detail && ev.detail.portainer_updates_karte;
      if (!d || d.id !== this._id) return; // fremde Ereignisse weiterreichen
      ev.stopPropagation();
      if (d.aktion === "pruefen") {
        this._pruefen();
        return;
      }
      if (d.aktion === "umschalten") this._umschalten(d.entity);
    }

    _umschalten(id) {
      const st = this._hass && this._hass.states[id];
      if (!st) return;
      schreiben(this._schluessel(st), !this._istOffen(st));
      this._aktualisieren();
    }

    // ⟳ oben (Abzeichen der eingebauten Überschrift) als animierter Knopf: dreht sich, solange Portainer und GitHub
    // abgefragt werden („Prüft …“), danach kurz „Geprüft“ mit ✓ (grün) bzw. „Nicht geprüft“ (rot)
    async _pruefen() {
      if (this._pruef && this._pruef.phase === "laeuft") return;
      clearTimeout(this._pruefUhr);
      const lauf = { phase: "laeuft", beginn: Date.now() };
      this._pruef = lauf;
      this._melden("Portainer und GitHub werden abgefragt …");
      this._aktualisieren();
      let fehler = "";
      try {
        await this._hass.callService(DIENST[0], DIENST[1], {});
      } catch (err) {
        fehler = String((err && err.message) || err);
        this._melden(`Prüfen fehlgeschlagen: ${fehler}`);
      }
      const rest = 1000 - (Date.now() - lauf.beginn); // mindestens eine Umdrehung
      if (rest > 0) await new Promise((r) => setTimeout(r, rest));
      if (this._pruef !== lauf) return;
      lauf.phase = fehler ? "fehler" : "ok";
      this._aktualisieren();
      this._pruefUhr = setTimeout(() => {
        if (this._pruef !== lauf) return;
        this._pruef = null;
        this._aktualisieren();
      }, fehler ? 6000 : 2200);
    }

    _pruefAbzeichen() {
      const p = this._pruef && this._pruef.phase;
      if (p === "laeuft") return { icon: "mdi:refresh", color: "primary", text: "Prüft …" };
      if (p === "ok") return { icon: "mdi:check", color: "green", text: "Geprüft" };
      if (p === "fehler") return { icon: "mdi:alert-circle-outline", color: "red", text: "Nicht geprüft" };
      return { icon: "mdi:refresh" };
    }

    // Drehung bzw. Hüpfer am Symbol des Abzeichens – es sitzt in der eingebauten Überschrift und ist erst nach deren
    // Zeichnen da; die Überschrift behält das Symbol beim Umstellen, die Drehung läuft also ohne Sprung weiter
    _pruefDrehen(versuch = 0) {
      const p = this._pruef;
      const phase = p ? p.phase : "";
      const karte = this._kopf && this._kopf.querySelector && this._kopf.querySelector("hui-heading-card");
      let ikon = null;
      for (const b of karte && karte.shadowRoot ? karte.shadowRoot.querySelectorAll("hui-button-heading-badge") : []) {
        ikon = (b.shadowRoot && b.shadowRoot.querySelector("ha-icon")) || ikon;
      }
      const alt = this._pruefAnim;
      if (alt && (alt.ikon !== ikon || alt.phase !== phase)) {
        alt.anim.cancel();
        this._pruefAnim = null;
      }
      if (!phase || this._pruefAnim) return;
      if (!ikon || typeof ikon.animate !== "function") {
        if (versuch < 20) setTimeout(() => this._pruefDrehen(versuch + 1), 50);
        return;
      }
      let anim;
      if (phase === "laeuft") {
        anim = ikon.animate([{ transform: "rotate(0deg)" }, { transform: "rotate(360deg)" }], { duration: 1000, iterations: Infinity });
        anim.currentTime = (Date.now() - p.beginn) % 1000;
      } else if (phase === "ok") {
        anim = ikon.animate([{ transform: "scale(.2) rotate(-120deg)", opacity: 0 }, { transform: "none", opacity: 1 }],
          { duration: 500, easing: "cubic-bezier(.3, 1.6, .5, 1)" });
      } else {
        anim = ikon.animate([{ transform: "none" }, { transform: "translateX(-3px)" }, { transform: "translateX(3px)" },
          { transform: "translateX(-3px)" }, { transform: "none" }], { duration: 450 });
      }
      this._pruefAnim = { ikon, phase, anim };
    }

    _dienst(domain, dienst, entity) {
      this._hass.callService(domain, dienst, { entity_id: entity }).catch((err) => this._melden(`Fehler: ${err.message || err}`));
    }

    _melden(text) {
      this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message: text }, bubbles: true, composed: true }));
    }
  }

  // ---------- Editor ----------

  const SCHEMA = [
    { name: "titel", selector: { text: {} } },
    { name: "icon", selector: { icon: {} } },
    {
      name: "stil",
      selector: {
        select: {
          mode: "dropdown",
          options: [
            { value: "title", label: "Groß" },
            { value: "subtitle", label: "Klein" },
          ],
        },
      },
    },
    {
      name: "sortierung",
      selector: {
        select: {
          mode: "dropdown",
          options: [
            { value: "updates_zuerst", label: "Apps mit Update zuerst" },
            { value: "name", label: "Nach Namen" },
          ],
        },
      },
    },
    { name: "nur_updates", selector: { boolean: {} } },
    { name: "anzahl_im_tab", selector: { boolean: {} } },
    { name: "gestoppte_im_tab", selector: { boolean: {} } },
  ];
  const BESCHRIFTUNG = {
    titel: "Überschrift",
    icon: "Symbol",
    stil: "Größe der App-Überschriften",
    sortierung: "Reihenfolge",
    nur_updates: "Nur Apps mit neuer Version zeigen",
    anzahl_im_tab: "Anzahl der Updates im Tab-Titel zeigen",
    gestoppte_im_tab: "Anzahl nicht gestarteter Stacks/Container im Tab-Titel zeigen (rot)",
  };

  class PortainerUpdatesKarteEditor extends HTMLElement {
    setConfig(config) {
      this._config = { ...config };
      this._zeichnen();
    }

    set hass(hass) {
      this._hass = hass;
      if (this._form) this._form.hass = hass;
    }

    _zeichnen() {
      if (!this._form) {
        this._form = document.createElement("ha-form");
        this._form.computeLabel = (s) => BESCHRIFTUNG[s.name] || s.name;
        this._form.addEventListener("value-changed", (ev) => {
          ev.stopPropagation();
          const config = { ...this._config, ...ev.detail.value };
          for (const k of Object.keys(config)) if (config[k] === "" || config[k] === undefined) delete config[k];
          this._config = config;
          this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
        });
        this.append(this._form);
      }
      this._form.hass = this._hass;
      this._form.schema = SCHEMA;
      this._form.data = { sortierung: "updates_zuerst", stil: "title", anzahl_im_tab: true, gestoppte_im_tab: true, ...this._config };
    }
  }

  // ---------- Anzahl im Tab-Titel ----------
  //
  // Gibt es neue Versionen, steht ihre Zahl als kleine Farbfläche hinter dem Titel des Tabs, auf dem die Karte liegt:
  // blau, magenta, sobald eine neue Hauptversion dabei ist – wie in der Karte. Ohne Updates ist sie weg.
  // Davor rot die Zahl der Apps, die nicht laufen (Läuft alles?) – „!“, wenn Portainer selbst nicht antwortet.
  // Die Karte selbst entsteht erst, wenn ihr Tab offen ist. Deshalb hängt sich das Skript (es wird auf allen Seiten
  // geladen) an die Kopfzeile der Dashboards (hui-root): Nach jeder Aktualisierung dort – also auch bei jeder neuen
  // oder installierten Version – sucht es die Tabs, auf denen die Karte liegt, und setzt die Zahl. Im
  // Bearbeiten-Modus bleibt die Kopfzeile, wie sie ist. Abschalten an der Karte: anzahl_im_tab: false bzw.
  // gestoppte_im_tab: false.

  const DASHBOARD_TAG = "hui-root";
  const TAB_ELEMENT = "ha-tab-group-tab";
  const ZAHL_KLASSE = "portainer-updates-anzahl";
  const ZAHL_AUS_KLASSE = "portainer-updates-gestoppt";
  const EINGEHAENGT = Symbol.for("portainer_updates.anzahl_im_tab"); // an der Klasse: schon eingehängt
  const ZAHL_GESETZT = Symbol("zahl_gesetzt"); // an einer Kopfzeile: steht irgendwo eine Zahl?
  const _tabsJeKonfig = new WeakMap(); // Dashboard-Konfiguration → je Schalter die Nummern der Tabs mit Zahl
  let _fehlerGemeldet = false;

  // Alle Karten dieser Art in einem Teil der Dashboard-Konfiguration – auch in Stapeln, Aufklapp-Bereichen & Co.
  function kartenIn(wert, gefunden = [], tiefe = 0) {
    if (!wert || typeof wert !== "object" || tiefe > 40) return gefunden;
    if (Array.isArray(wert)) {
      for (const teil of wert) kartenIn(teil, gefunden, tiefe + 1);
    } else if (wert.type === `custom:${TAG}`) {
      gefunden.push(wert);
    } else {
      for (const teil of Object.values(wert)) kartenIn(teil, gefunden, tiefe + 1);
    }
    return gefunden;
  }

  // Nummern der Tabs mit der Karte – außer, die Zahl ist dort abgeschaltet (schluessel: anzahl_im_tab bzw.
  // gestoppte_im_tab). Neu gesucht nur bei neuer Konfiguration.
  function tabsMitZahl(konfig, schluessel = "anzahl_im_tab") {
    let je = _tabsJeKonfig.get(konfig);
    if (!je) {
      je = {};
      _tabsJeKonfig.set(konfig, je);
    }
    if (!je[schluessel]) {
      const tabs = [];
      (konfig.views || []).forEach((view, i) => {
        if (kartenIn(view).some((k) => k[schluessel] !== false)) tabs.push(i);
      });
      je[schluessel] = tabs;
    }
    return je[schluessel];
  }

  // Apps mit neuer Version und die Farbe dafür – magenta, sobald eine neue Hauptversion dabei ist
  function neueVersionen(hass) {
    let anzahl = 0;
    let art = "update";
    for (const id of updateIds(hass)) {
      const a = statusArt(hass.states[id]);
      if (a !== "update" && a !== "hauptversion") continue;
      anzahl += 1;
      if (a === "hauptversion") art = "hauptversion";
    }
    return { anzahl, art };
  }

  // Nummer des Views zu einem Tab: Attribut panel, sonst data-path (= Pfad des Views)
  function tabNummer(tab, views) {
    const panel = tab.getAttribute("panel");
    if (panel !== null && /^\d+$/.test(panel)) return Number(panel);
    const pfad = tab.getAttribute("data-path");
    return pfad === null ? -1 : views.findIndex((v, i) => String(v.path || i) === pfad);
  }

  function neueZahl(klasse = ZAHL_KLASSE) {
    const zahl = document.createElement("span");
    zahl.className = klasse;
    Object.assign(zahl.style, {
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
      boxSizing: "border-box",
      minWidth: "20px",
      height: "20px",
      padding: "0 6px",
      marginInlineStart: "8px",
      borderRadius: "10px",
      color: "#fff",
      fontSize: "12px",
      fontWeight: "600",
      lineHeight: "1",
      fontVariantNumeric: "tabular-nums",
      verticalAlign: "middle",
    });
    return zahl;
  }

  // Nur ändern, was sich geändert hat – jede Änderung im Tab lässt die Tab-Leiste nachrechnen
  function zahlFuellen(zahl, anzahl, art) {
    const text = String(anzahl);
    if (zahl.textContent !== text) {
      zahl.textContent = text;
      zahl.title = anzahl === 1 ? "1 Update verfügbar" : `${anzahl} Updates verfügbar`;
    }
    if (zahl.dataset.art !== art) {
      zahl.dataset.art = art;
      zahl.style.background = FARBEN[art];
    }
  }

  // Rot: Zahl der Apps, die nicht laufen – „!“, wenn Portainer nicht antwortet
  function rotFuellen(zahl, aus) {
    const text = aus.weg ? "!" : String(aus.anzahl);
    if (zahl.textContent !== text) {
      zahl.textContent = text;
      zahl.title = aus.weg ? "Portainer antwortet nicht" : aus.anzahl === 1 ? "1 App läuft nicht" : `${aus.anzahl} Apps laufen nicht`;
    }
    if (zahl.dataset.art !== "gestoppt") {
      zahl.dataset.art = "gestoppt";
      zahl.style.background = FARBEN.gestoppt;
    }
  }

  function anzahlImTabSetzen(kopfzeile) {
    const lovelace = kopfzeile.lovelace;
    const hass = kopfzeile.hass;
    const schatten = kopfzeile.shadowRoot;
    if (!lovelace || !lovelace.config || !hass || !schatten) return;
    const tabs = tabsMitZahl(lovelace.config, "anzahl_im_tab");
    const tabsAus = tabsMitZahl(lovelace.config, "gestoppte_im_tab");
    if (!tabs.length && !tabsAus.length && !kopfzeile[ZAHL_GESETZT]) return; // keine Karte, keine Zahl von vorher
    const bearbeiten = lovelace.editMode;
    const { anzahl, art } = bearbeiten ? { anzahl: 0, art: "update" } : neueVersionen(hass);
    const aus = bearbeiten ? { anzahl: 0, weg: false } : nichtGestartet(hass);
    const views = lovelace.config.views || [];
    let gesetzt = false;
    for (const tab of schatten.querySelectorAll(TAB_ELEMENT)) {
      const nummer = tabNummer(tab, views);
      let zahl = tab.querySelector(`:scope > .${ZAHL_KLASSE}`);
      let rot = tab.querySelector(`:scope > .${ZAHL_AUS_KLASSE}`);
      if (aus.anzahl > 0 && tabsAus.includes(nummer)) {
        if (!rot) tab.insertBefore((rot = neueZahl(ZAHL_AUS_KLASSE)), zahl); // rot vor der blauen Zahl
        rotFuellen(rot, aus);
        gesetzt = true;
      } else if (rot) {
        rot.remove();
        rot = null;
      }
      if (anzahl > 0 && tabs.includes(nummer)) {
        if (!zahl) tab.append((zahl = neueZahl()));
        zahlFuellen(zahl, anzahl, art);
        const abstand = rot ? "4px" : "8px";
        if (zahl.style.marginInlineStart !== abstand) zahl.style.marginInlineStart = abstand;
        gesetzt = true;
      } else if (zahl) {
        zahl.remove();
      }
    }
    kopfzeile[ZAHL_GESETZT] = gesetzt;
  }

  // Einmal je Seite einhängen, sobald es die Kopfzeile gibt – auch wenn das Skript doppelt geladen wird
  function anzahlImTabEinhaengen() {
    customElements.whenDefined(DASHBOARD_TAG).then(() => {
      const klasse = customElements.get(DASHBOARD_TAG);
      const proto = klasse && klasse.prototype;
      if (!proto || proto[EINGEHAENGT]) return;
      proto[EINGEHAENGT] = true;
      const vorher = proto.updated;
      proto.updated = function (geaendert) {
        if (typeof vorher === "function") vorher.call(this, geaendert);
        try {
          anzahlImTabSetzen(this);
        } catch (err) {
          // Die Kopfzeile darf nie an der Zahl scheitern – Fehler nur einmal melden
          if (!_fehlerGemeldet) {
            _fehlerGemeldet = true;
            console.warn("peBs Portainer-Updates: Anzahl im Tab-Titel nicht möglich", err);
          }
        }
      };
    });
  }

  anzahlImTabEinhaengen();
  if (!customElements.get(STATUS_TAG)) customElements.define(STATUS_TAG, PortainerUpdatesStatus);
  if (!customElements.get(LAUFZEIT_TAG)) customElements.define(LAUFZEIT_TAG, PortainerUpdatesLaufzeit);
  customElements.define(TAG, PortainerUpdatesKarte);
  if (!customElements.get(EDITOR_TAG)) customElements.define(EDITOR_TAG, PortainerUpdatesKarteEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: TAG,
    name: "peBs Portainer-Updates",
    description:
      "Läuft alles? oben (Portainer, Stacks, Container – mit Starten) und je App aus Portainer ein Aufklapp-Bereich: installierte und neueste Version, Release-Notes und Update-Anleitung. Aufgeklappt nur bei neuer Version.",
    preview: false,
  });
  console.info(`%c PORTAINER-UPDATES-KARTE %c ${VERSION} `, "color:#fff;background:#13bef9;font-weight:600", "color:#13bef9");
})();
