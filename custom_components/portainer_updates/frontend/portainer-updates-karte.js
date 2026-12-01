/*
 * peBs Portainer-Updates – Karte für den Tab „App-Updates“.
 *
 * Findet alle Update-Entitäten der Integration von selbst (neue Stacks erscheinen ohne Änderung am Dashboard) und zeigt
 * je App einen Aufklapp-Bereich untereinander – wie der peBs Aufklapp-Bereich: Überschrift mit Doppelpfeil rechts.
 * Aufgeklappt nur, wenn eine neuere Version da ist als die installierte; die Update-Hinweise stehen immer drin.
 * Wer einen Bereich von Hand auf- oder zuklappt, behält das auf diesem Gerät – bis die nächste Version erscheint.
 *
 * type: custom:portainer-updates-karte
 * titel: App-Updates            # optional
 * icon: mdi:package-up          # optional
 * stil: title                   # optional, title (groß) oder subtitle (klein) für die App-Überschriften
 * sortierung: updates_zuerst    # optional, updates_zuerst oder name
 * nur_updates: false            # optional, true = nur Apps mit neuer Version zeigen
 */
(() => {
  const TAG = "portainer-updates-karte";
  const EDITOR_TAG = "portainer-updates-karte-editor";
  const VERSION = "1.0.0";
  if (customElements.get(TAG)) return;

  const MARKER = "portainer_updates";
  const DIENST = ["portainer_updates", "pruefen"];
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

  const STYLE = `
    :host { display: block; }
    [hidden] { display: none !important; }
    .liste, .bereich { display: flex; flex-direction: column; gap: var(--row-gap, 8px); }
    .liste { margin-top: var(--row-gap, 8px); }
    .zusammenfassung { color: var(--secondary-text-color); padding: 0 4px; }
    .leer { color: var(--secondary-text-color); padding: 8px 4px; }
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
    .notizen-inhalt pre { white-space: pre-wrap; font: inherit; margin: 0; }
    .knoepfe { display: flex; flex-wrap: wrap; gap: 8px; }
    .knopf { font: inherit; color: var(--primary-color); background: none; border: 1px solid var(--divider-color);
      border-radius: 18px; padding: 6px 14px; cursor: pointer; text-decoration: none; display: inline-flex; gap: 6px;
      align-items: center; }
    .knopf:hover { background: var(--secondary-background-color); }
    .knopf ha-icon { --mdc-icon-size: 18px; }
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

  // ---------- Karte ----------

  class PortainerUpdatesKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._id = `pu-${Math.random().toString(36).slice(2, 10)}`;
      this._bereiche = new Map(); // entity_id → {wurzel, kopf, inhalt, kopfSig, inhaltSig}
      this._notizen = new Map(); // entity_id@version → Promise<string|null>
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
      this._liste = el("div", { class: "liste" });
      root.append(this._kopf, this._zusammenfassung, this._liste);
      this._bereiche.clear();
      this._kopfSig = null;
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
    }

    // Entitäten der Integration: über die Plattform im Entitäten-Register (auch wenn gerade nicht verfügbar),
    // sonst am Kennzeichen-Attribut. Neu gesucht wird nur, wenn sich das Register ändert.
    _ids() {
      const register = this._hass.entities;
      if (register && register === this._registerStand && this._idsStand) return this._idsStand;
      let ids = register
        ? Object.keys(register).filter((id) => id.startsWith("update.") && register[id].platform === MARKER)
        : [];
      if (!ids.length) {
        ids = Object.keys(this._hass.states).filter((id) => {
          const st = this._hass.states[id];
          return id.startsWith("update.") && st.attributes && st.attributes[MARKER] === true;
        });
      }
      this._registerStand = register;
      this._idsStand = ids;
      return ids;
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
      let text;
      if (!alle.length) text = "";
      else if (alle.every((st) => st.state === "unavailable"))
        text = "Portainer ist gerade nicht erreichbar – angezeigt wird der letzte Stand.";
      else {
        const anzahl = mitUpdate.length;
        const teil = anzahl === 0 ? "Alles aktuell" : anzahl === 1 ? "1 Update verfügbar" : `${anzahl} Updates verfügbar`;
        const geprueft = alle.map((st) => st.attributes.geprueft).find(Boolean);
        text = `${teil} · ${alle.length} ${alle.length === 1 ? "App" : "Apps"}`;
        if (geprueft) text += ` · zuletzt geprüft ${zeitpunkt(geprueft)}`;
      }
      if (this._zusammenfassung.textContent !== text) this._zusammenfassung.textContent = text;
      this._zusammenfassung.hidden = !text;
    }

    // ---------- ein Bereich je App ----------

    _schluessel(st) {
      return `${TAG}:${st.entity_id}:${st.attributes.latest_version || ""}`;
    }

    _istOffen(st) {
      const gemerkt = lesen(this._schluessel(st));
      if (gemerkt !== null) return gemerkt;
      return st.state === "on";
    }

    _titel(st) {
      const a = st.attributes;
      const name = a.title || a.friendly_name || st.entity_id;
      if (st.state === "unavailable") return `${name} · nicht erreichbar`;
      const inst = a.installed_version;
      const neu = a.latest_version;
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
          { type: "entity", entity: st.entity_id, show_state: true, show_icon: true, color: "state" },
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
      const inhaltSig = JSON.stringify([st.state, st.attributes]);
      if (!b.inhalt || inhaltSig !== b.inhaltSig) {
        const neu = this._inhalt(st);
        if (b.inhalt) b.inhalt.replaceWith(neu);
        else b.wurzel.append(neu);
        b.inhalt = neu;
        b.inhaltSig = inhaltSig;
      }
      b.inhalt.hidden = false;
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

      // Release-Notes
      if (neuer) {
        const ziel = el("div", { class: "notizen-inhalt", text: "Release-Notes werden geladen …" });
        const details = el(
          "details",
          { class: "notizen", open: update && !uebersprungen },
          el("summary", {}, el("ha-icon", { icon: "mdi:chevron-right" }), `Was ist neu in ${a.latest_version}`),
          ziel
        );
        karte.append(details);
        this._notizenEinsetzen(st, ziel);
      }

      // Anleitung
      if ((a.anleitung || []).length) {
        const liste = el("ol");
        for (const schritt of a.anleitung) liste.append(el("li", {}, mitCode(schritt, [a.neues_image, a.image])));
        karte.append(
          el(
            "div",
            { class: "block" },
            el("div", { class: "titel", text: "So aktualisierst du" }),
            liste,
            a.tipp ? el("div", { class: "tipp", text: a.tipp }) : ""
          )
        );
      }

      // Begleiter im Stack
      if ((a.weitere || []).length) {
        const liste = el("ul");
        for (const c of a.weitere) {
          liste.append(
            el("li", {}, `${c.name}: `, el("code", { text: c.image }), c.zustand && c.zustand !== "running" ? ` (${c.zustand})` : "")
          );
        }
        karte.append(el("div", { class: "block" }, el("div", { class: "titel", text: "Weitere Container im Stack" }), liste));
      }

      // Knöpfe
      const knoepfe = el("div", { class: "knoepfe" });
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

    async _notizenEinsetzen(st, ziel) {
      const schluessel = `${st.entity_id}@${st.attributes.latest_version}`;
      if (!this._notizen.has(schluessel)) {
        this._notizen.set(
          schluessel,
          this._hass.callWS({ type: "update/release_notes", entity_id: st.entity_id }).catch(() => null)
        );
      }
      const [text, markdown] = await Promise.all([this._notizen.get(schluessel), markdownBereit()]);
      ziel.textContent = "";
      if (!text) {
        ziel.append(el("span", { class: "neben", text: "Keine Release-Notes – der Link „auf GitHub“ führt zur Seite der Version." }));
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
  ];
  const BESCHRIFTUNG = {
    titel: "Überschrift",
    icon: "Symbol",
    stil: "Größe der App-Überschriften",
    sortierung: "Reihenfolge",
    nur_updates: "Nur Apps mit neuer Version zeigen",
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
      this._form.data = { sortierung: "updates_zuerst", stil: "title", ...this._config };
    }
  }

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
