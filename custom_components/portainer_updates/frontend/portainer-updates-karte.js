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
 *
 * type: custom:portainer-updates-karte
 * titel: App-Updates            # optional
 * icon: mdi:package-up          # optional
 * stil: title                   # optional, title (groß) oder subtitle (klein) für die App-Überschriften
 * sortierung: updates_zuerst    # optional, updates_zuerst oder name
 * nur_updates: false            # optional, true = nur Apps mit neuer Version zeigen
 * anzahl_im_tab: true           # optional, false = keine Zahl im Tab-Titel
 */
(() => {
  const TAG = "portainer-updates-karte";
  const EDITOR_TAG = "portainer-updates-karte-editor";
  const STATUS_TAG = "portainer-updates-status"; // Abzeichen in den App-Überschriften
  const EINGEBAUTES_ABZEICHEN = "hui-entity-heading-badge"; // kommt mit der Überschriften-Karte von Home Assistant
  const VERSION = "1.8.0";
  if (customElements.get(TAG)) return;

  const MARKER = "portainer_updates";
  const DIENST = ["portainer_updates", "pruefen"];
  const DIENST_INSTALLIEREN = ["portainer_updates", "installieren"];
  const DIENST_ANTWORTEN = ["portainer_updates", "antworten"];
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
  };
  const FLAECHEN = `
    .flaeche.aktuell { background: ${FARBEN.aktuell}; }
    .flaeche.update { background: ${FARBEN.update}; }
    .flaeche.hauptversion { background: ${FARBEN.hauptversion}; }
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

  const STYLE = `
    :host { display: block; }
    [hidden] { display: none !important; }
    .liste, .bereich { display: flex; flex-direction: column; gap: var(--row-gap, 8px); }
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
    details.notizen > summary ha-icon { --mdc-icon-size: 20px; color: var(--secondary-text-color);
      transition: transform 0.2s ease; }
    details.notizen[open] > summary ha-icon { transform: rotate(90deg); }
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

  // ---------- Karte ----------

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

  class PortainerUpdatesKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._mk = new PebsMarkieren(this.shadowRoot);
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

    // ---------- Aufbau ----------

    _aufbauen() {
      const root = this.shadowRoot;
      root.innerHTML = "";
      root.append(el("style", { text: STYLE }));
      this._kopf = this._neueUeberschrift();
      this._zusammenfassung = el("div", { class: "zusammenfassung" });
      this._hilfen = el("div", { class: "hilfen" });
      this._hilfen.innerHTML = this._hilfeAllgemein() + this._hilfeUpdate();
      this._liste = el("div", { class: "liste" });
      root.append(this._kopf, this._zusammenfassung, this._hilfen, this._liste);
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
        "Alle 15 Minuten fragt die Integration Portainer nach allen Containern; je Compose-Stack entsteht eine App. Neue Stacks erscheinen von selbst, ⟳ oben prüft sofort.",
        "Die neueste stabile Version holt sie je App alle 6 Stunden von GitHub – ohne Vorabversionen. Am besten läuft jede App mit fester Versionsnummer im Image (z. B. <code>:3.5.1</code>); bei <code>:latest</code> trägt „Feste Version eintragen“ die laufende Version fest ein.",
        "Updates startest du <b>nur hier in der Karte</b>. Unter Einstellungen → Updates stehen Release-Notes und „Überspringen“, dazu ein Link hierher.",
        "Vorher liest die Integration die Release-Notes aller Zwischenversionen auf Anforderungen an Datenbank, Redis &amp; Co.: „muss vorher aktualisiert werden“, „wird mit aktualisiert“, „passt“ oder „bitte prüfen“. Muss eine Datenbank neuer sein, ist das Update gesperrt – die Daten müssten umziehen.",
        "<b>Markieren und kopieren:</b> Texte und Zahlen lange antippen (Handy, Tablet) oder mit der Maus ziehen bzw. doppelt klicken – dann wie gewohnt kopieren. Solange etwas markiert ist, aktualisiert sich die Karte nicht, damit die Markierung bleibt; danach holt sie es nach.",
        this._config && this._config.anzahl_im_tab === false ? "" : "Gibt es neue Versionen, steht ihre Zahl im Tab-Titel dieses Dashboards – blau, magenta, sobald eine neue Hauptversion dabei ist.",
      ]);
    }

    _hilfeUpdate() {
      return this._hilfe("update", "So funktioniert's", [
        "Je App ein Bereich – aufgeklappt nur, wenn es eine neuere Version gibt: installierte und neue Version, Release-Notes aller Zwischenversionen, Hinweise wie „Breaking changes“ oder eine neue Hauptversion (muss bestätigt werden), die Prüfung der Begleiter und die Anleitung mit der neuen Image-Zeile.",
        "Ein Update läuft so: vorab prüfen → neues Image laden (die App läuft noch) → Stack stoppen → Snapshot des Datenordners (wahlweise) → neue Version eintragen und starten → warten, bis alles läuft. Der laufende Schritt blinkt.",
        "Klappt der Snapshot nicht, hält das Update an und fragt: abbrechen oder ohne Snapshot fortsetzen. Ohne Antwort wird nach 15 Minuten abgebrochen; die App läuft solange mit der alten Version.",
        "Geht vor dem Start der neuen Version etwas schief, startet die App wieder mit der alten. Danach steht in der Karte der Rückweg (alte Image-Zeile, Name des Snapshots). Es läuft immer nur ein Update gleichzeitig.",
        "Portainer selbst aktualisiert Portainers offizieller Updater als kurzlebiger Hilfs-Container – auch mit Snapshot und Rückfall auf die alte Version.",
      ]);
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
            icon: "mdi:refresh",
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
      if (st.state === "on") return `${name} · ${inst} → ${neu}`;
      if (inst) return `${name} · ${inst}`;
      return `${name} · Version unbekannt`;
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
        return;
      }
      // ohne Fortschritt und Prüfzeit vergleichen – sonst würde der ganze Bereich bei jedem Schritt neu gezeichnet
      const { lauf, in_progress, update_percentage, geprueft, ...rest } = st.attributes;
      const laufZeigen = this._laufSichtbar(st);
      const rueckfrage = this._bestaetigen.get(st.entity_id);
      const inhaltSig = JSON.stringify([st.state, rest, laufZeigen && lauf.status, rueckfrage ? rueckfrage.stand : 0]);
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

      // Hinweise
      for (const h of a.hinweise || []) {
        karte.append(el("div", { class: "hinweis" }, el("ha-icon", { icon: "mdi:alert-outline" }), el("span", { text: h })));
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
              el("summary", {}, el("ha-icon", { icon: "mdi:chevron-right" }), "Von Hand aktualisieren"),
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
        el("summary", {}, el("ha-icon", { icon: "mdi:chevron-right" }), titel),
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
        this._melden("Portainer und GitHub werden abgefragt …");
        this._hass.callService(DIENST[0], DIENST[1], {}).catch((err) => this._melden(`Prüfen fehlgeschlagen: ${err.message || err}`));
        return;
      }
      if (d.aktion === "umschalten") {
        const st = this._hass && this._hass.states[d.entity];
        if (!st) return;
        schreiben(this._schluessel(st), !this._istOffen(st));
        this._aktualisieren();
      }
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
  ];
  const BESCHRIFTUNG = {
    titel: "Überschrift",
    icon: "Symbol",
    stil: "Größe der App-Überschriften",
    sortierung: "Reihenfolge",
    nur_updates: "Nur Apps mit neuer Version zeigen",
    anzahl_im_tab: "Anzahl der Updates im Tab-Titel zeigen",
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
      this._form.data = { sortierung: "updates_zuerst", stil: "title", anzahl_im_tab: true, ...this._config };
    }
  }

  // ---------- Anzahl im Tab-Titel ----------
  //
  // Gibt es neue Versionen, steht ihre Zahl als kleine Farbfläche hinter dem Titel des Tabs, auf dem die Karte liegt:
  // blau, magenta, sobald eine neue Hauptversion dabei ist – wie in der Karte. Ohne Updates ist sie weg.
  // Die Karte selbst entsteht erst, wenn ihr Tab offen ist. Deshalb hängt sich das Skript (es wird auf allen Seiten
  // geladen) an die Kopfzeile der Dashboards (hui-root): Nach jeder Aktualisierung dort – also auch bei jeder neuen
  // oder installierten Version – sucht es die Tabs, auf denen die Karte liegt, und setzt die Zahl. Im
  // Bearbeiten-Modus bleibt die Kopfzeile, wie sie ist. Abschalten an der Karte: anzahl_im_tab: false.

  const DASHBOARD_TAG = "hui-root";
  const TAB_ELEMENT = "ha-tab-group-tab";
  const ZAHL_KLASSE = "portainer-updates-anzahl";
  const EINGEHAENGT = Symbol.for("portainer_updates.anzahl_im_tab"); // an der Klasse: schon eingehängt
  const ZAHL_GESETZT = Symbol("zahl_gesetzt"); // an einer Kopfzeile: steht irgendwo eine Zahl?
  const _tabsJeKonfig = new WeakMap(); // Dashboard-Konfiguration → Nummern der Tabs mit Zahl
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

  // Nummern der Tabs mit der Karte – außer, sie ist dort abgeschaltet. Neu gesucht nur bei neuer Konfiguration.
  function tabsMitZahl(konfig) {
    let tabs = _tabsJeKonfig.get(konfig);
    if (!tabs) {
      tabs = [];
      (konfig.views || []).forEach((view, i) => {
        if (kartenIn(view).some((k) => k.anzahl_im_tab !== false)) tabs.push(i);
      });
      _tabsJeKonfig.set(konfig, tabs);
    }
    return tabs;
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

  function neueZahl() {
    const zahl = document.createElement("span");
    zahl.className = ZAHL_KLASSE;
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

  function anzahlImTabSetzen(kopfzeile) {
    const lovelace = kopfzeile.lovelace;
    const hass = kopfzeile.hass;
    const schatten = kopfzeile.shadowRoot;
    if (!lovelace || !lovelace.config || !hass || !schatten) return;
    const tabs = tabsMitZahl(lovelace.config);
    if (!tabs.length && !kopfzeile[ZAHL_GESETZT]) return; // kein Tab mit der Karte, keine Zahl von vorher
    const { anzahl, art } = lovelace.editMode ? { anzahl: 0, art: "update" } : neueVersionen(hass);
    const views = lovelace.config.views || [];
    let gesetzt = false;
    for (const tab of schatten.querySelectorAll(TAB_ELEMENT)) {
      let zahl = tab.querySelector(`:scope > .${ZAHL_KLASSE}`);
      if (anzahl > 0 && tabs.includes(tabNummer(tab, views))) {
        if (!zahl) tab.append((zahl = neueZahl()));
        zahlFuellen(zahl, anzahl, art);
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
  customElements.define(TAG, PortainerUpdatesKarte);
  if (!customElements.get(EDITOR_TAG)) customElements.define(EDITOR_TAG, PortainerUpdatesKarteEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: TAG,
    name: "peBs Portainer-Updates",
    description:
      "Je App aus Portainer ein Aufklapp-Bereich: installierte und neueste Version, Release-Notes und Update-Anleitung. Aufgeklappt nur bei neuer Version.",
    preview: false,
  });
  console.info(`%c PORTAINER-UPDATES-KARTE %c ${VERSION} `, "color:#fff;background:#13bef9;font-weight:600", "color:#13bef9");
})();
