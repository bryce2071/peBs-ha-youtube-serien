/* peBs YouTube-Serien – Karte
 * Wird von der Integration ausgeliefert und auf allen Dashboards geladen: type: custom:pebs-youtube-serien-karte
 * Einstieg ist die Übersicht aller Abos (Suche, Sortierung, Buchstaben-Gruppen). Ein Abo zeigt oben die nächste Folge mit
 * „Weiterschauen“ am Fernseher, darunter alle Folgen; dazu Einstellungen (Schlüssel, neue Abos, Fernseher).
 * Daten über die Websocket-Befehle pebs_youtube_serien/daten (Übersicht ohne Folgen) und …/serie (ein Abo mit Folgen),
 * Änderungen über …/abonnieren, Aktionen über die Dienste.
 * Optionen: serie (Name oder Kennung, zeigt nur diese), titel.
 */
const VERSION = "1.13.1";
const DOMAIN = "pebs_youtube_serien";
const HERKUNFT = "peBs YouTube-Serien";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const norm = (s) => String(s ?? "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
const zeit = (sek) => {
  const s = Math.max(0, Math.floor(Number(sek) || 0)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
};
const spanne = (sek) => {
  const m = Math.round((Number(sek) || 0) / 60), h = Math.floor(m / 60);
  return m < 1 ? "unter 1 Min." : h >= 10 ? `${zahl(Math.round(m / 60))} Std.` : h ? `${h} Std.${m % 60 ? ` ${m % 60} Min.` : ""}` : `${m} Min.`;
};
// Gesamtdauer und, wenn schon angefangen, was noch übrig ist
const dauerText = (f) => `Dauer ${zeit(f.dauer)}${f.stelle > 0 && !f.gesehen ? ` · <b class="rest">noch ${f.geschaetzt ? "ca. " : ""}${zeit(f.dauer - f.stelle)}</b>` : ""}`;
const zeitpunkt = (iso) => {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return "noch nie";
  const t = vorTagen(iso), uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  return `${t === 0 ? "heute" : t === 1 ? "gestern" : datum(iso)}, ${uhr} Uhr`;
};
const datum = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }); };
const bild = (id) => `https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg`;
const ytLink = (f, vonVorn) => `https://www.youtube.com/watch?v=${encodeURIComponent(f.id)}${f.stelle && !vonVorn ? `&t=${f.stelle}s` : ""}`;
const GERAET_HOECHSTENS = 50; // mehr Videos nimmt YouTube in einem Link nicht an
/* Mehrere Folgen nacheinander in der YouTube-App; eine einzelne geht an ihrer Stelle weiter */
const ytReihe = (folgen) => (folgen.length === 1 ? ytLink(folgen[0]) : `https://www.youtube.com/watch_videos?video_ids=${folgen.slice(0, GERAET_HOECHSTENS).map((f) => encodeURIComponent(f.id)).join(",")}`);
const zahl = (n) => (Number(n) || 0).toLocaleString("de-DE");
const ABO_SORTIERUNG = { name: "A–Z", video: "Neuestes Video", neu: "Hinzugefügt" };
const FILTER = { offen: "Offen", alle: "Alle", gesehen: "Gesehen" };
const LISTEN_SORTIERUNG = { dazu: "Zuletzt hinzugefügt", neu: "Neueste", alt: "Älteste" };
const PL_SORTIERUNG = { name: "A–Z", anzahl: "Meiste Videos", neu: "Zuletzt angelegt" };
const PL_GRUND = { name: "gleicher Name", aehnlich: "ähnlicher Name", inhalt: "großteils dieselben Videos" };
const PL_SICHT = { private: "privat", unlisted: "nicht gelistet", public: "öffentlich" };
// Wohin „Alle Abos“ in der Liste zurückführt
const RUECKSPRUNG = { herkunft: "Wo ich die Liste verlassen habe", zuletzt: "Zum zuletzt angesehenen Abo" };
// Sonderzeichen am Anfang zählen beim Sortieren nicht: „{ungeskriptet}“ steht unter U
const sortierName = (s) => norm(s.name || s.link).replace(/^[^\p{L}\p{N}]+/u, "");
const buchstabe = (s) => { const z = sortierName(s)[0] || "#"; return /\p{L}/u.test(z) ? z.toUpperCase() : "0–9"; };
const vorTagen = (iso) => { const d = new Date(iso); return isNaN(d) ? Infinity : Math.round((new Date().setHours(0, 0, 0, 0) - d.setHours(0, 0, 0, 0)) / 86400000); };
const zeitraum = (iso) => { const t = vorTagen(iso); return t <= 0 ? "Heute" : t === 1 ? "Gestern" : t < 7 ? "Letzte 7 Tage" : t < 30 ? "Letzte 30 Tage" : t === Infinity ? "Ohne Video" : "Älter"; };
// Jedes Wort muss vorkommen, die Reihenfolge ist egal
const enthaelt = (text, worte) => { const t = norm(text); return worte.every((w) => t.includes(w)); };
const REIHENFOLGE = { datum: "Älteste zuerst", datum_neu: "Neueste zuerst", playlist: "Wie in der Playlist", playlist_rueckwaerts: "Playlist rückwärts" };
// Kanäle haben nur die Reihenfolge nach Datum, Playlists auch ihre eigene
const reihenfolgen = (s) => Object.entries(REIHENFOLGE).filter(([id]) => s.art !== "kanal" || id.startsWith("datum"));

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
    this.beob = new MutationObserver(() => this.neu());
    this.beob.observe(wurzel, { childList: true, subtree: true });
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
    const oben = this.obenFinden();
    if (oben) kette.push(oben); // zur Not: was oben im Bild ist
    if (!kette.length) return;
    PebsPosition.alle.add(this);
    this.anschliessen();
    this.mindestEnde();
    this.halt = { kette, seit: jetzt, ende: jetzt + PebsPosition.FENSTER, max: jetzt + PebsPosition.MAX,
      hoehe: host.getBoundingClientRect().height || 0 };
    this.wecker();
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
  neu() {
    const jetzt = Date.now();
    if (this.halt && jetzt > this.halt.ende) this.loslassen();
    const host = this.wurzel.host;
    if (!host?.isConnected) return;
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

  loslassen() {
    this.halt = null;
    clearTimeout(this.uhr);
    this.mindestEnde();
  }
}
PebsPosition.gebunden = new WeakMap();
PebsPosition.alle = new Set();
PebsPosition.angemeldet = false;
PebsPosition.FENSTER = 2500; // so lange nach dem Tippen hält der Baustein fest …
PebsPosition.NACHLAUF = 1500; // … und nach jedem Neuzeichnen noch so lange (die Antwort des Diensts kommt später) …
PebsPosition.MAX = 10000; // … höchstens aber so lange

// ------------------------------------------------------------------ Rückmeldung beim Speichern (gleich in allen peBs-Karten)
// Der gedrückte Knopf blinkt „Wird gespeichert …“, danach steht dort „✓ Gespeichert“ oder „✗ Nicht gespeichert“ mit dem
// Grund darunter. Der Zustand hängt am Merkmal des Knopfs (Aktion, Formular, Kennung, Beschriftung) und übersteht so
// das Neuzeichnen der Karte. arbeit() meldet: false = nicht gespeichert, Text = nicht gespeichert mit Grund,
// Fehler werfen = nicht gespeichert mit Fehlertext, null = abgebrochen bzw. Rückfrage (keine Anzeige),
// alles andere = gespeichert.
class PebsSpeichern {
  constructor(wurzel) {
    this.wurzel = wurzel;
    this.stand = null;
    this.geaendert = new Set();
    try {
      const blatt = new CSSStyleSheet();
      blatt.replaceSync(PebsSpeichern.STIL);
      wurzel.adoptedStyleSheets = [...wurzel.adoptedStyleSheets, blatt];
    } catch (e) {
      /* ohne eigenen Stil: nur der Text am Knopf wechselt */
    }
    this.beobachter = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => this.anwenden());
  }

  static merkmal(knopf) {
    const attr = (el) => [...el.attributes]
      .filter((a) => /^(data-|id$|name$|value$|type$)/.test(a.name))
      .map((a) => `${a.name}=${a.value}`).join(",");
    const teile = [`${knopf.tagName}[${attr(knopf)}]`];
    const form = knopf.closest("form");
    if (form) {
      teile.push(`form[${attr(form)}]`);
      form.querySelectorAll('input[type="hidden"]').forEach((i) => teile.push(`${i.name}=${i.value}`));
    }
    for (let el = knopf.parentElement; el; el = el.parentElement) {
      const d = el.dataset || {};
      if (el !== form && (d.id || d.key || d.uid)) {
        teile.push(`${el.tagName}[${d.id || ""},${d.key || ""},${d.uid || ""}]`);
        break;
      }
    }
    teile.push(knopf._pebsSp ? knopf._pebsSp.text : (knopf.textContent || "").trim());
    return teile.join("|");
  }

  // arbeit ausführen und den Stand am Knopf zeigen; texte: {laeuft, ok, fehler} ersetzt die Standardtexte
  async speichern(knopf, arbeit, texte = {}) {
    if (!knopf || !knopf.isConnected) return arbeit();
    const merkmal = PebsSpeichern.merkmal(knopf);
    if (this.stand && this.stand.merkmal === merkmal && this.stand.phase === "laeuft") return undefined; // läuft schon
    this.beenden();
    const s = {
      merkmal, phase: "laeuft", grund: "",
      texte: { laeuft: "Wird gespeichert …", ok: "✓ Gespeichert", fehler: "✗ Nicht gespeichert", ...texte },
    };
    this.stand = s;
    this.anwenden();
    const beginn = Date.now();
    let ergebnis;
    let grund = "";
    try {
      ergebnis = await arbeit();
    } catch (e) {
      ergebnis = false;
      grund = String(e?.message || e || "");
    }
    if (ergebnis === null && !grund) {
      if (this.stand === s) this.beenden();
      return null;
    }
    if (typeof ergebnis === "string") grund = ergebnis;
    const ok = ergebnis !== false && typeof ergebnis !== "string" && !grund;
    const rest = 450 - (Date.now() - beginn); // „Wird gespeichert …“ kurz sichtbar lassen
    if (rest > 0) await new Promise((fertig) => setTimeout(fertig, rest));
    if (this.stand !== s) return ergebnis;
    s.phase = ok ? "ok" : "fehler";
    s.grund = ok ? "" : grund;
    this.anwenden();
    clearTimeout(this.uhr);
    this.uhr = setTimeout(() => {
      if (this.stand === s) this.beenden();
    }, ok ? 2500 : 6000);
    return ergebnis;
  }

  anwenden() {
    const s = this.stand;
    if (!s || !this.wurzel) return;
    this.beobachter?.disconnect();
    try {
      for (const k of this.wurzel.querySelectorAll("button")) {
        const merk = k._pebsSp ? k._pebsSp.merkmal : PebsSpeichern.merkmal(k);
        if (merk === s.merkmal) this.zeigen(k, s);
      }
    } finally {
      this.beobachter?.observe(this.wurzel, { childList: true, subtree: true });
    }
  }

  zeigen(k, s) {
    if (!k._pebsSp) {
      k._pebsSp = { merkmal: s.merkmal, html: k.innerHTML, text: (k.textContent || "").trim(), phase: "" };
      this.geaendert.add(k);
    }
    if (k._pebsSp.phase === s.phase) return;
    k._pebsSp.phase = s.phase;
    k.classList.remove("pebs-sp-laeuft", "pebs-sp-ok", "pebs-sp-fehler");
    k.classList.add(`pebs-sp-${s.phase}`);
    k.textContent = s.texte[s.phase];
    if (s.phase === "laeuft") k.setAttribute("aria-busy", "true");
    else k.removeAttribute("aria-busy");
    // Liegt der Knopf nach dem Neuzeichnen in einem zugeklappten Bereich, steht der Stand an dessen Überschrift
    let zu = null;
    for (let el = k.parentElement; el && el !== this.wurzel; el = el.parentElement) {
      if (el.tagName === "DETAILS" && !el.open) zu = el;
    }
    const ueberschrift = zu && zu.querySelector(":scope > summary");
    k._pebsSpMarke?.remove();
    k._pebsSpMarke = null;
    if (ueberschrift) {
      const m = document.createElement("span");
      m.className = `pebs-sp-marke pebs-sp-${s.phase}`;
      m.textContent = s.texte[s.phase];
      ueberschrift.appendChild(m);
      k._pebsSpMarke = m;
    }
    k._pebsSpGrund?.remove();
    if (s.phase === "fehler" && s.grund) {
      const g = document.createElement("span");
      g.className = "pebs-sp-grund";
      g.setAttribute("role", "alert");
      g.textContent = s.grund;
      if (k.parentElement) k.parentElement.appendChild(g); // unter die Knopfreihe, nicht zwischen die Knöpfe
      else k.insertAdjacentElement("afterend", g);
      k._pebsSpGrund = g;
    }
  }

  beenden() {
    clearTimeout(this.uhr);
    this.stand = null;
    this.beobachter?.disconnect();
    for (const k of this.geaendert) {
      k._pebsSpGrund?.remove();
      k._pebsSpMarke?.remove();
      if (k.isConnected && k._pebsSp) {
        k.innerHTML = k._pebsSp.html;
        k.classList.remove("pebs-sp-laeuft", "pebs-sp-ok", "pebs-sp-fehler");
        k.removeAttribute("aria-busy");
      }
      delete k._pebsSp;
      delete k._pebsSpGrund;
      delete k._pebsSpMarke;
    }
    this.geaendert.clear();
  }
}
PebsSpeichern.STIL = `
  .pebs-sp-laeuft { pointer-events:none; cursor:progress; animation:pebs-sp-blinken .9s ease-in-out infinite; }
  .pebs-sp-ok { background:var(--success-color, #43a047) !important; border-color:var(--success-color, #43a047) !important; color:#fff !important; }
  .pebs-sp-fehler { background:var(--error-color, #db4437) !important; border-color:var(--error-color, #db4437) !important; color:#fff !important; }
  .pebs-sp-marke { display:inline-block; margin-left:8px; padding:1px 8px; border-radius:10px; font-size:.78rem; font-weight:600; vertical-align:middle; }
  .pebs-sp-grund { display:block; flex-basis:100%; margin-top:4px; color:var(--error-color, #db4437); font-size:.8rem; line-height:1.3; }
  @keyframes pebs-sp-blinken { 50% { opacity:.35; } }
  @media (prefers-reduced-motion: reduce) { .pebs-sp-laeuft { animation:none; opacity:.6; } }
`;

// ------------------------------------------------------------------ Animierter Aktualisieren-Knopf (gleich in allen peBs-Karten)
// Knöpfe, die Daten neu holen, tragen data-pebs-ak. Gedrückt dreht sich das ⟳, ein Lichtstreifen läuft über den Knopf und
// dort steht „Wird aktualisiert …“; danach steht kurz „Aktualisiert“ mit ✓ (grün) oder „Nicht aktualisiert“ (rot, Grund
// darunter). Läuft eine Aktualisierung im Hintergrund (Zeitplan, anderes Gerät), setzt die Karte data-pebs-ak="laeuft" –
// dann dreht sich der Knopf ebenso (ohne ✓ am Ende). Der Zustand hängt am Merkmal des Knopfs (Aktion,
// Kennung, Beschriftung) und übersteht das Neuzeichnen der Karte; die Drehung läuft dabei ohne Sprung weiter. Eigene
// Texte: data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" am Knopf oder optionen beim Drücken.
// Einbinden: PebsAktualisieren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
// Drücken: PebsAktualisieren.anbinden(wurzel).aktualisieren(knopf, arbeit, optionen). arbeit() meldet: false = nicht
// aktualisiert, Text = nicht aktualisiert mit Grund, Fehler werfen = nicht aktualisiert mit Fehlertext, null = abgebrochen
// (keine Anzeige), alles andere = aktualisiert. optionen: { laeuft, ok, fehler } ersetzt die Texte; warten (ms, Standard
// 15 s): so lange weiterdrehen, wie die Karte den Knopf danach noch als laufend zeigt.
class PebsAktualisieren {
  static anbinden(wurzel) {
    if (!wurzel) return null;
    let a = PebsAktualisieren.gebunden.get(wurzel);
    if (!a) {
      a = new PebsAktualisieren(wurzel);
      PebsAktualisieren.gebunden.set(wurzel, a);
    }
    return a;
  }

  constructor(wurzel) {
    this.wurzel = wurzel;
    this.staende = new Map(); // Merkmal → { phase, beginn, texte, grund }
    this.extern = new Map(); // Merkmal → Beginn einer Aktualisierung, die die Karte als laufend zeigt
    this.geaendert = new Set();
    try {
      const blatt = new CSSStyleSheet();
      blatt.replaceSync(PebsAktualisieren.STIL);
      wurzel.adoptedStyleSheets = [...wurzel.adoptedStyleSheets, blatt];
    } catch (e) {
      /* ohne eigenen Stil: nur Symbol und Text wechseln */
    }
    this.beobachter = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => this.anwenden());
    this.anwenden();
  }

  static merkmal(knopf) {
    if (knopf._pebsAk) return knopf._pebsAk.merkmal;
    const attr = (el) => [...el.attributes]
      .filter((a) => /^(data-|id$|name$|value$|type$)/.test(a.name) && !a.name.startsWith("data-pebs-"))
      .map((a) => `${a.name}=${a.value}`).join(",");
    const teile = [`${knopf.tagName}[${attr(knopf)}]`];
    for (let el = knopf.parentElement; el; el = el.parentElement) {
      const d = el.dataset || {};
      if (d.id || d.key || d.uid) {
        teile.push(`${el.tagName}[${d.id || ""},${d.key || ""},${d.uid || ""}]`);
        break;
      }
    }
    teile.push((knopf.textContent || "").trim());
    return teile.join("|");
  }

  static texte(knopf, s) {
    const [laeuft, ok, fehler] = String(knopf.getAttribute("data-pebs-ak-text") || "").split("|");
    const eigen = Object.fromEntries(Object.entries({ laeuft, ok, fehler }).filter(([, t]) => t));
    return { ...PebsAktualisieren.TEXTE, ...eigen, ...(s ? s.texte : {}) };
  }

  // Zeigt die Karte den Knopf (nach dem Neuzeichnen) als laufend?
  laeuftExtern(merkmal) {
    if (typeof this.wurzel.querySelectorAll !== "function") return false;
    return [...this.wurzel.querySelectorAll('[data-pebs-ak="laeuft"]')].some((k) => PebsAktualisieren.merkmal(k) === merkmal);
  }

  // arbeit ausführen und den Stand am Knopf zeigen
  async aktualisieren(knopf, arbeit, optionen = {}) {
    if (!knopf || !knopf.isConnected) return arbeit();
    if (!knopf.hasAttribute("data-pebs-ak")) knopf.setAttribute("data-pebs-ak", "");
    const merkmal = PebsAktualisieren.merkmal(knopf);
    const alt = this.staende.get(merkmal);
    if (alt && alt.phase === "laeuft") return undefined; // läuft schon
    clearTimeout(alt?.uhr);
    const { warten = 15000, ...texte } = optionen || {};
    const s = { merkmal, phase: "laeuft", beginn: this.extern.get(merkmal) ?? Date.now(), grund: "", texte };
    this.staende.set(merkmal, s);
    this.anwenden();
    const start = Date.now();
    let ergebnis;
    let grund = "";
    try {
      ergebnis = await arbeit();
    } catch (e) {
      ergebnis = false;
      grund = String(e?.message || e || "");
    }
    if (ergebnis === null && !grund) {
      if (this.staende.get(merkmal) === s) this.loesen(merkmal);
      return null;
    }
    if (typeof ergebnis === "string") grund = ergebnis;
    const ok = ergebnis !== false && typeof ergebnis !== "string" && !grund;
    const rest = 1000 - (Date.now() - start); // mindestens eine Umdrehung – man sieht, dass der Druck ankam
    if (rest > 0) await new Promise((fertig) => setTimeout(fertig, rest));
    // Zeigt die Karte noch „läuft“ (Arbeit im Hintergrund), weiterdrehen, bis sie fertig meldet
    const bis = Date.now() + warten;
    while (ok && this.staende.get(merkmal) === s && Date.now() < bis && this.laeuftExtern(merkmal)) {
      await new Promise((fertig) => setTimeout(fertig, 250));
    }
    if (this.staende.get(merkmal) !== s) return ergebnis;
    this.extern.delete(merkmal); // das ✓ kommt von hier, nicht noch einmal vom Ende im Hintergrund
    s.phase = ok ? "ok" : "fehler";
    s.grund = ok ? "" : grund;
    this.anwenden();
    s.uhr = setTimeout(() => {
      if (this.staende.get(merkmal) === s) this.loesen(merkmal);
    }, ok ? 2200 : 6000);
    return ergebnis;
  }

  loesen(merkmal) {
    clearTimeout(this.staende.get(merkmal)?.uhr);
    this.staende.delete(merkmal);
    this.anwenden();
  }

  anwenden() {
    if (!this.wurzel || typeof this.wurzel.querySelectorAll !== "function") return;
    this.beobachter?.disconnect();
    try {
      const jetzt = Date.now();
      const knoepfe = [...this.wurzel.querySelectorAll("[data-pebs-ak]")];
      const gesehen = new Map(); // Merkmal → läuft laut Karte
      for (const k of knoepfe) {
        const m = PebsAktualisieren.merkmal(k);
        gesehen.set(m, gesehen.get(m) || k.getAttribute("data-pebs-ak") === "laeuft");
      }
      // Lauf im Hintergrund zu Ende (oder Knopf nicht mehr zu sehen): einfach wieder normal – das ✓ gibt es nur nach dem Drücken
      for (const m of this.extern.keys()) {
        if (!gesehen.get(m)) this.extern.delete(m);
      }
      for (const [m, laeuft] of gesehen) {
        if (laeuft && !this.extern.has(m)) this.extern.set(m, this.staende.get(m)?.beginn ?? jetzt);
      }
      for (const k of this.geaendert) {
        if (!k.isConnected) {
          k._pebsAkGrund?.remove();
          this.geaendert.delete(k);
        }
      }
      for (const k of knoepfe) {
        const m = PebsAktualisieren.merkmal(k);
        const s = this.staende.get(m);
        const phase = s ? s.phase : this.extern.has(m) ? "laeuft" : "";
        this.zeigen(k, phase, s, s?.beginn ?? this.extern.get(m) ?? jetzt);
      }
    } finally {
      this.beobachter?.observe(this.wurzel, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-pebs-ak"] });
    }
  }

  zeigen(k, phase, s, beginn) {
    if (!phase) {
      if (k._pebsAk) this.zuruecksetzen(k);
      return;
    }
    const grund = phase === "fehler" && s ? s.grund : "";
    if (!k._pebsAk) {
      k._pebsAk = {
        merkmal: PebsAktualisieren.merkmal(k), html: k.innerHTML, phase: "", grund: "",
        titel: k.getAttribute("title"), aria: k.getAttribute("aria-label"),
      };
      this.geaendert.add(k);
    }
    if (k._pebsAk.phase === phase && k._pebsAk.grund === grund) return;
    if (phase === "laeuft" && k._pebsAk.phase !== "laeuft") {
      k.style.setProperty("--pebs-ak-phase", `-${(Date.now() - beginn) % 1000}ms`); // Drehung ohne Sprung fortsetzen
    }
    k._pebsAk.phase = phase;
    k._pebsAk.grund = grund;
    const texte = PebsAktualisieren.texte(k, s);
    const vorlage = document.createElement("template");
    vorlage.innerHTML = k._pebsAk.html;
    const inhalt = vorlage.content;
    const symbol = { laeuft: "mdi:refresh", ok: "mdi:check", fehler: "mdi:alert-circle-outline" }[phase];
    let ikon = inhalt.querySelector("ha-icon");
    if (!ikon) {
      ikon = document.createElement("ha-icon");
      const anderes = inhalt.querySelector("ha-svg-icon, svg");
      if (anderes) anderes.replaceWith(ikon);
      else inhalt.prepend(ikon);
    }
    ikon.setAttribute("icon", symbol);
    ikon.classList.add("pebs-ak-ikon");
    // Beschriftung: der erste Text außerhalb des Symbols bekommt den neuen Text (Leerzeichen davor und danach bleiben),
    // weitere Texte werden leer
    let beschriftet = false;
    const gang = document.createTreeWalker(inhalt, NodeFilter.SHOW_TEXT);
    for (let t = gang.nextNode(); t; t = gang.nextNode()) {
      if (ikon.contains(t) || !t.nodeValue.trim()) continue;
      const [, vor, , nach] = t.nodeValue.match(/^(\s*)([\s\S]*?)(\s*)$/);
      t.nodeValue = beschriftet ? "" : vor + texte[phase] + nach;
      beschriftet = true;
    }
    k.replaceChildren(inhalt);
    k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler");
    k.classList.add(`pebs-ak-${phase}`);
    k.classList.toggle("pebs-ak-rund", !beschriftet);
    if (phase === "laeuft") k.setAttribute("aria-busy", "true");
    else k.removeAttribute("aria-busy");
    const titel = grund ? `${texte[phase]}: ${grund}` : texte[phase];
    k.setAttribute("title", titel);
    if (!beschriftet) k.setAttribute("aria-label", titel);
    k._pebsAkGrund?.remove();
    k._pebsAkGrund = null;
    if (grund && beschriftet) {
      const g = document.createElement("span");
      g.className = "pebs-ak-grund";
      g.setAttribute("role", "alert");
      g.textContent = grund;
      if (k.parentElement) k.parentElement.appendChild(g); // unter die Knopfreihe, nicht zwischen die Knöpfe
      else k.insertAdjacentElement("afterend", g);
      k._pebsAkGrund = g;
    }
  }

  zuruecksetzen(k) {
    const a = k._pebsAk;
    k._pebsAkGrund?.remove();
    k.innerHTML = a.html;
    k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler", "pebs-ak-rund");
    k.removeAttribute("aria-busy");
    k.style.removeProperty("--pebs-ak-phase");
    if (a.titel === null) k.removeAttribute("title");
    else k.setAttribute("title", a.titel);
    if (a.aria === null) k.removeAttribute("aria-label");
    else k.setAttribute("aria-label", a.aria);
    delete k._pebsAk;
    delete k._pebsAkGrund;
    this.geaendert.delete(k);
  }
}
PebsAktualisieren.gebunden = new WeakMap();
PebsAktualisieren.TEXTE = { laeuft: "Wird aktualisiert …", ok: "Aktualisiert", fehler: "Nicht aktualisiert" };
PebsAktualisieren.STIL = `
  [data-pebs-ak] { transition:transform .12s ease, background-color .25s ease, border-color .25s ease, color .25s ease; }
  [data-pebs-ak]:active { transform:scale(.94); }
  [data-pebs-ak] ha-icon { display:inline-flex; transition:transform .45s ease; }
  @media (hover: hover) {
    [data-pebs-ak]:not(.pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler, :disabled):hover ha-icon { transform:rotate(180deg); }
  }
  .pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler { position:relative; overflow:hidden; opacity:1 !important; }
  .pebs-ak-laeuft { pointer-events:none; cursor:progress; }
  .pebs-ak-laeuft .pebs-ak-ikon { animation:pebs-ak-drehen 1s linear infinite; animation-delay:var(--pebs-ak-phase, 0ms); }
  .pebs-ak-laeuft:not(.pebs-ak-rund)::after {
    content:""; position:absolute; inset:0; border-radius:inherit; pointer-events:none;
    background:linear-gradient(105deg, transparent 30%, rgba(255,255,255,.5) 50%, transparent 70%) no-repeat;
    background:linear-gradient(105deg, transparent 30%, color-mix(in srgb, currentColor 40%, transparent) 50%, transparent 70%) no-repeat;
    background-size:250% 100%; animation:pebs-ak-streifen 1.4s ease-in-out infinite;
  }
  .pebs-ak-laeuft.pebs-ak-rund { color:var(--primary-color, #03a9f4) !important; animation:pebs-ak-puls 1.2s ease-out infinite; }
  .pebs-ak-ok { background:var(--success-color, #43a047) !important; border-color:var(--success-color, #43a047) !important; color:#fff !important; }
  .pebs-ak-fehler { background:var(--error-color, #db4437) !important; border-color:var(--error-color, #db4437) !important; color:#fff !important;
    animation:pebs-ak-wackeln .45s ease-in-out; }
  .pebs-ak-ok .pebs-ak-ikon { animation:pebs-ak-hupf .5s cubic-bezier(.3, 1.6, .5, 1) both; }
  .pebs-ak-grund { display:block; flex-basis:100%; margin-top:4px; color:var(--error-color, #db4437); font-size:.8rem; line-height:1.3; }
  @keyframes pebs-ak-drehen { to { transform:rotate(360deg); } }
  @keyframes pebs-ak-streifen { from { background-position:130% 0; } to { background-position:-30% 0; } }
  @keyframes pebs-ak-puls {
    from { box-shadow:0 0 0 0 rgba(3, 169, 244, .45); box-shadow:0 0 0 0 color-mix(in srgb, var(--primary-color, #03a9f4) 45%, transparent); }
    to { box-shadow:0 0 0 10px rgba(3, 169, 244, 0); box-shadow:0 0 0 10px color-mix(in srgb, var(--primary-color, #03a9f4) 0%, transparent); }
  }
  @keyframes pebs-ak-hupf { from { transform:scale(.2) rotate(-120deg); opacity:0; } to { transform:none; opacity:1; } }
  @keyframes pebs-ak-wackeln { 20%, 60% { transform:translateX(-3px); } 40%, 80% { transform:translateX(3px); } }
  @media (prefers-reduced-motion: reduce) {
    .pebs-ak-laeuft .pebs-ak-ikon { animation-duration:2.5s; }
    .pebs-ak-laeuft::after, .pebs-ak-laeuft.pebs-ak-rund, .pebs-ak-ok .pebs-ak-ikon, .pebs-ak-fehler { animation:none; }
  }
`;
// ------------------------------------------------------------------ Ende „Animierter Aktualisieren-Knopf“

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

class PebsYoutubeSerienKarte extends HTMLElement {
  // Rückmeldung beim Speichern (Knopf blinkt, dann ✓ oder ✗)
  get _sp() {
    if (!this.__sp) this.__sp = new PebsSpeichern(this.shadowRoot);
    return this.__sp;
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    PebsPosition.anbinden(this.shadowRoot);
    this._mk = new PebsMarkieren(this.shadowRoot);
    PebsLeeren.anbinden(this.shadowRoot);
    PebsAktualisieren.anbinden(this.shadowRoot);
    this._d = null;
    this._fehler = "";
    this._tab = "abos"; // abos oder listen (Übersicht, mit _wahl ein Abo bzw. eine Liste), schlange, playlists (eigene bei YouTube) oder einstellungen
    this._wahl = ""; // Kennung des geöffneten Abos oder der Liste, leer: Übersicht
    this._voll = null; // geöffnetes Abo mit allen Folgen
    this._texte = null; // Treffer in den Beschreibungen: { suche, serie, treffer, fehlen }
    this._listenVoll = null; // geöffnete Liste mit ihren Videos
    this._listenSort = "dazu";
    this._auswahl = null; // Mehrfachauswahl: Set mit Video-Kennungen, null: aus
    this._fenster = null; // Fenster „Hinzufügen“: { serie, ids, geaendert, suche }
    this._pl = null; // eigene YouTube-Playlists und Stand des Google-Kontos, erst geladen, wenn der Bereich offen ist
    this._plVoll = null; // geöffnete Playlist mit ihren Videos
    this._plSuche = "";
    this._plSort = "name";
    this._plDoppelt = false;
    this._zieht = false; // in der Warteschlange wird gerade eine Zeile gezogen: so lange nichts neu zeichnen
    this._zug = null; // Rückmeldung nach dem Ziehen: { id, text, art }
    this._aboSuche = "";
    this._aboSort = "name";
    try { const g = localStorage.getItem(`${DOMAIN}_sortierung`); if (g in ABO_SORTIERUNG) this._aboSort = g; } catch (_e) { /* ohne Speicher: A–Z */ }
    this._ruecksprung = "herkunft";
    try { const g = localStorage.getItem(`${DOMAIN}_ruecksprung`); if (g in RUECKSPRUNG) this._ruecksprung = g; } catch (_e) { /* ohne Speicher: Herkunft */ }
    this._herkunft = null; // { id, top }: angetippte Zeile der Übersicht und ihre Höhe auf dem Bildschirm
    this._aboOpt = false; // Einstellungen des geöffneten Abos
    this._frage = ""; // Rückfrage vor „Alle als gesehen“
    this._filter = "offen";
    this._filterFrei = true; // noch nichts angetippt: Es gilt die eingestellte Standardansicht
    this._suche = "";
    this._anzahl = 25;
    this._auf = "";
    this._offen = new Set(); // aufgeklappte Bereiche bleiben beim Neuzeichnen offen
    this._teile = {};
    this._gebaut = false;
    this.shadowRoot.addEventListener("toggle", (e) => {
      const n = e.target?.dataset?.offen;
      if (n) { if (e.target.open) this._offen.add(n); else this._offen.delete(n); }
    }, true);
    this.shadowRoot.addEventListener("click", (e) => { if (e.target?.id === "fenster") this._fensterZu(); else this._klick(e); });
    this.shadowRoot.addEventListener("close", (e) => { if (e.target?.id === "fenster" && this._fenster) this._fensterZu(); }, true); // Zurück-Taste, Esc
    this.shadowRoot.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target?.localName === "input") e.target.closest(".reihe")?.querySelector("button")?.click();
    });
    this.shadowRoot.addEventListener("pointerdown", (e) => this._ziehen(e));
    this.shadowRoot.addEventListener("input", (e) => {
      if (e.target?.id === "listensuche" && this._fenster) { this._fenster.suche = e.target.value; this._listenFiltern(); }
      if (e.target?.id === "suche") { this._suche = e.target.value; this._anzahl = 25; this._textSuche(); this._render(); }
      if (e.target?.id === "plsuche") { this._plSuche = e.target.value; this._anzahl = 25; this._render(); }
      if (e.target?.id === "abosuche") { this._aboSuche = e.target.value; this._render(); }
    });
  }

  static getStubConfig() { return {}; }

  setConfig(config) { this._config = config || {}; }

  getCardSize() { return 12; }

  getGridOptions() { return { columns: "full", min_columns: 6 }; }

  set hass(hass) {
    const erst = !this._hass;
    this._hass = hass;
    if (erst) { this._laden(); this._abonnieren(); return; }
    // Fernseher an oder aus, Lautstärke: steht nicht in den eigenen Daten
    const tv = this._d?.tv, z = tv && [hass.states?.[tv.start], hass.states?.[tv.ton]];
    if (z && (z[0] !== this._tvStand?.[0] || z[1] !== this._tvStand?.[1])) { this._tvStand = z; this._setzen("laeuft", this._laeuft()); }
  }

  connectedCallback() { if (this._hass && !this._abo) { this._laden(); this._abonnieren(); } }

  disconnectedCallback() {
    if (this._abo) { Promise.resolve(this._abo).then((ab) => ab && ab()).catch(() => {}); this._abo = null; }
  }

  async _laden() {
    try {
      this._d = await this._hass.callWS({ type: `${DOMAIN}/daten` });
      this._fehler = "";
    } catch (e) {
      this._fehler = e?.message || String(e);
    }
    this._standardansicht();
    await this._folgenLaden();
    this._render();
  }

  _standardansicht() { if (this._filterFrei && ["abos", "einstellungen"].includes(this._tab) && this._d?.filter in FILTER) this._filter = this._d.filter; }

  /* Folgen des geöffneten Abos nur holen, wenn sich dort etwas geändert hat (Listen können sehr lang sein) */
  async _folgenLaden() {
    if (this._tab === "listen") {
      if (!this._listeOffen()) return;
      try {
        const liste = await this._hass.callWS({ type: `${DOMAIN}/liste`, liste: this._wahl });
        if (this._wahl === liste.id) this._listenVoll = liste;
        this._folgenFehler = "";
      } catch (e) {
        this._folgenFehler = e?.message || String(e);
      }
      return;
    }
    if (this._tab === "playlists") {
      try {
        this._pl = await this._hass.callWS({ type: `${DOMAIN}/playlists` });
        if (this._wahl && this._plOffen()) { const p = await this._hass.callWS({ type: `${DOMAIN}/playlist`, playlist: this._wahl }); if (p.id === this._wahl) this._plVoll = p; }
        this._folgenFehler = "";
      } catch (e) {
        this._folgenFehler = e?.message || String(e);
      }
      return;
    }
    const s = this._serie();
    if (!s || (this._voll?.id === s.id && this._voll.nr === s.nr)) return;
    try {
      const voll = await this._hass.callWS({ type: `${DOMAIN}/serie`, serie: s.id });
      if (this._serie()?.id === voll.id) this._voll = voll;
      this._folgenFehler = "";
    } catch (e) {
      this._folgenFehler = e?.message || String(e);
    }
  }

  _abonnieren() {
    if (!this._hass?.connection || this._abo) return;
    this._abo = this._hass.connection.subscribeMessage((e) => {
      if (e && "laeuft" in e) { this._stelle(e.laeuft); return; }
      clearTimeout(this._neuUhr);
      this._neuUhr = setTimeout(() => this._laden(), 300);
    }, { type: `${DOMAIN}/abonnieren` }).catch(() => { this._abo = null; });
  }

  /* Nur die laufende Stelle hat sich geändert – ohne die ganze Folgenliste neu zu holen */
  _stelle(l) {
    if (!this._d) return;
    const alt = this._d.laeuft;
    this._d.laeuft = l && alt?.folge === l.folge ? { ...l, nachbarn: alt.nachbarn } : l;
    for (const f of l ? [...(this._voll?.id === l.serie ? this._voll.folgen : []), ...(this._listenVoll?.videos || []), ...(this._d.schlange?.videos || [])] : []) {
      if (f.id === l.folge && !f.gesehen && l.stelle >= f.stelle) { f.stelle = l.stelle; f.geschaetzt = l.geschaetzt; }
    }
    this._render();
  }

  async _dienst(name, daten = {}) {
    const r = await this._hass.callWS({ type: "call_service", domain: DOMAIN, service: name, service_data: daten, return_response: true });
    await this._laden();
    return r?.response || {};
  }

  /* „Alle als gesehen“ und zurück: Knopf und Folgen verschwinden dabei – nicht an ihnen festhalten, sondern dort bleiben,
     wo danach „Rückgängig“ bzw. wieder die Leiste steht */
  async _abhaken(daten) {
    const bleiben = () => PebsPosition.zeigen(this.shadowRoot.getElementById("leiste"), { glatt: false });
    const r = await this._hass.callWS({ type: "call_service", domain: DOMAIN, service: "alle_gesehen", service_data: daten, return_response: true });
    bleiben();
    await this._laden();
    bleiben();
    return r?.response || {};
  }

  // ------------------------------------------------------------ Zeichnen

  _serien() {
    const alle = this._d?.serien || [];
    const nur = this._config?.serie;
    return nur ? alle.filter((s) => s.id === nur || s.name === nur) : alle;
  }

  /* Das geöffnete Abo (Kopfdaten). Zeigt die Karte laut Einstellung nur ein Abo, ist es immer offen. */
  _serie() {
    const alle = this._serien();
    if (this._config?.serie) return alle[0] || null;
    return alle.find((s) => s.id === this._wahl) || null;
  }

  /* Beschreibungen durchsucht Home Assistant, kurz nachdem man aufgehört hat zu tippen */
  _textSuche() {
    clearTimeout(this._suchUhr);
    const s = this._serie(), suche = this._suche.trim();
    if (!s || suche.length < 3) { this._texte = null; return; }
    this._suchUhr = setTimeout(async () => {
      let antwort;
      try {
        antwort = await this._hass.callWS({ type: `${DOMAIN}/suche`, serie: s.id, text: suche });
      } catch (e) {
        antwort = { treffer: {}, fehlen: 0, fehler: e?.message || String(e) };
      }
      if (this._suche.trim() !== suche || this._serie()?.id !== s.id) return; // inzwischen anderes gesucht
      this._texte = { suche, serie: s.id, ...antwort };
      this._render();
    }, 400);
  }

  _listen() { return [...(this._d?.listen || [])].sort((a, b) => a.name.localeCompare(b.name, "de", { numeric: true })); }

  _listeOffen() { return (this._tab === "listen" && this._d?.listen?.find((l) => l.id === this._wahl)) || null; }

  _plOffen() { return (this._tab === "playlists" && this._pl?.liste.find((p) => p.id === this._wahl)) || null; }

  _folgen(s) { return s && this._voll?.id === s.id ? this._voll.folgen : null; }

  _render() {
    if (!this._hass || this._zieht) return;
    if (this._mk.halten(() => this._render())) return;
    const w = this.shadowRoot;
    if (!this._gebaut) {
      w.innerHTML = `<style>${this._css()}</style><ha-card><div id="kopf"></div><div id="auto"></div><div id="laeuft"></div><div id="reihe"></div><div id="opt"></div><div id="weiter"></div><div id="leiste"></div><div id="zurueck"></div><div id="inhalt"></div><div id="auswahl"></div><div id="erkl"></div></ha-card><dialog id="fenster" aria-label="Hinzufügen"></dialog>`;
      this._gebaut = true;
      this._teile = {};
    }
    const listen = this._tab === "listen", l = this._listeOffen(), schlange = this._tab === "schlange", playlists = this._tab === "playlists", p = this._plOffen();
    const da = !!this._d, abos = this._tab === "abos", s = abos ? this._serie() : null, folgen = this._folgen(s);
    const uebersicht = da && abos && !s && this._serien().length > 0;
    this._setzen("kopf", this._kopf(s, l, p));
    this._setzen("auto", da && (s || uebersicht) ? this._auto(s) : "");
    this._setzen("laeuft", da ? this._laeuft() : "");
    this._setzen("reihe", da ? this._reihe(s, uebersicht) : "");
    this._setzen("opt", s && this._aboOpt ? this._aboEinstellungen(s) : l && this._aboOpt ? this._listenEinstellungen(l) : "");
    this._setzen("weiter", s && folgen ? this._weiter(s, folgen) : da && schlange ? this._schlangeStart() : "");
    this._setzen("leiste", s ? (folgen?.length ? this._leiste(s, folgen) : "") : uebersicht ? this._aboLeiste() : l ? this._listenLeiste(l) : da && schlange ? this._schlangeLink() : playlists ? (p ? this._plLeisteEine(p) : this._plLeiste()) : "");
    this._setzen("zurueck", da && abos ? this._zurueck(s) : "");
    this._setzen("inhalt", this._fehler && !da ? this._hinweis("fehler", "mdi:alert-circle-outline", `<b>${HERKUNFT} antwortet nicht.</b><br>${esc(this._fehler)}`)
      : !da ? `<p class="leise">Wird geladen …</p>` : listen ? (l ? this._listenVideos(l) : this._listenUebersicht()) : schlange ? this._schlange() : playlists ? (p ? this._plVideos(p) : this._playlists()) : !abos ? this._einstellungen() : s ? this._liste(s, folgen) : this._abos());
    this._setzen("auswahl", s && this._auswahl ? this._auswahlLeiste() : "");
    this._setzen("erkl", da ? this._erklaerungen() : "");
    const fenster = w.getElementById("fenster");
    this._setzen("fenster", this._fenster ? this._fensterInhalt() : "");
    if (this._fenster && !fenster.open) fenster.showModal();
    else if (!this._fenster && fenster.open) fenster.close();
  }

  /* Ansicht wechseln: Abo öffnen (id), Übersicht (""), Einstellungen */
  async _gehe(tab, id = "") {
    const vorher = this._wahl;
    this.shadowRoot.activeElement?.blur?.(); // sonst bliebe das Suchfeld der alten Ansicht stehen
    if (id !== this._wahl) Object.assign(this, { _wahl: id, _anzahl: 25, _auf: "", _suche: "", _filter: tab === "listen" ? "alle" : this._d?.filter || "offen", _filterFrei: true, _aboOpt: false, _auswahl: null });
    this._tab = tab;
    this._standardansicht();
    this._frage = "";
    this._render();
    if (!(tab !== "einstellungen" && !id && vorher && this._zurueckZurZeile(vorher))) PebsPosition.zeigen(this.shadowRoot.getElementById("kopf"), { ganz: true, glatt: false });
    if (id || tab === "playlists") { await this._folgenLaden(); this._render(); }
  }

  /* Bereich nur neu setzen, wenn sich sein HTML geändert hat und niemand gerade darin tippt */
  _setzen(id, html) {
    const el = this.shadowRoot.getElementById(id);
    if (this._zieht || !el || this._teile[id] === html) return;
    const aktiv = this.shadowRoot.activeElement;
    if (aktiv && el.contains(aktiv) && /^(INPUT|TEXTAREA|SELECT)$/.test(aktiv.tagName)) return;
    // Angefangene Eingaben überstehen das Neuzeichnen
    const alt = new Map([...el.querySelectorAll("input, select")].filter((f) => f.dataset.start !== undefined).map((f) => [f.dataset.feld, f]));
    el.innerHTML = html;
    for (const f of el.querySelectorAll("[data-start]")) {
      const v = alt.get(f.dataset.feld);
      if (!v) continue;
      if (f.type === "checkbox") { if (String(v.checked) !== v.dataset.start) f.checked = v.checked; }
      else if (v.value !== v.dataset.start) f.value = v.value;
    }
    this._teile[id] = html;
  }

  _hinweis(art, icon, html) { return `<div class="hinweis ${art}"><ha-icon icon="${icon}"></ha-icon><div>${html}</div></div>`; }

  _kopf(s, l, p) {
    const d = this._d, abos = this._tab !== "einstellungen", nurEins = !!this._config?.serie;
    const akt = (mehr, holt, titel) => `<button type="button" class="knopf flach klein" data-pebs-ak${holt ? `="laeuft"` : ""} data-aktion="aktualisieren" ${mehr} title="${titel}"><ha-icon icon="mdi:refresh"></ha-icon><span>Aktualisieren</span></button>`;
    const zahnrad = (aktion, text, an) => `<button type="button" class="knopf flach klein${an ? " an" : ""}" data-aktion="${aktion}" aria-label="${text}" title="${text}"><ha-icon icon="mdi:cog-outline"></ha-icon></button>`;
    if (l) {
      return `<button type="button" class="knopf flach klein zurueck" data-aktion="uebersicht"><ha-icon icon="mdi:arrow-left"></ha-icon><span>Alle Listen</span></button>
        <div class="kopf"><div class="titel"><ha-icon icon="mdi:playlist-play"></ha-icon><span>${esc(l.name)}</span></div><div class="knoepfe">${zahnrad("abo-opt", "Liste umbenennen oder löschen", this._aboOpt)}</div></div>`;
    }
    if (p) {
      return `<button type="button" class="knopf flach klein zurueck" data-aktion="uebersicht"><ha-icon icon="mdi:arrow-left"></ha-icon><span>Alle Playlists</span></button>
        <div class="kopf"><div class="titel"><ha-icon icon="mdi:youtube"></ha-icon><span>${esc(p.name)}</span></div></div>`;
    }
    if (abos && s) {
      return `${nurEins ? "" : this._blaettern(s)}
        <div class="kopf"><div class="titel">${s.bild ? `<img class="kanal" src="${esc(s.bild)}" alt="" referrerpolicy="no-referrer">` : `<ha-icon icon="mdi:television-play"></ha-icon>`}<span>${esc(s.name || s.link)}</span></div>
        <div class="knoepfe">${d.schluessel ? akt(`data-serie="${esc(s.id)}"`, s.holt, "Nur dieses Abo aktualisieren") : ""}${zahnrad("abo-opt", "Einstellungen für dieses Abo", this._aboOpt)}${nurEins ? `<button type="button" class="knopf flach klein" data-aktion="tab" aria-label="Schlüssel und Fernseher" title="Schlüssel und Fernseher"><ha-icon icon="mdi:television"></ha-icon></button>` : ""}</div></div>`;
    }
    return `<div class="kopf"><div class="titel"><ha-icon icon="mdi:television-play"></ha-icon><span>${esc(this._config?.titel || HERKUNFT)}</span></div>
      <div class="knoepfe">${abos ? `${d?.schluessel && this._serien().length && this._tab !== "playlists" ? akt("", d.holt, "Alle Abos aktualisieren") : ""}${zahnrad("tab", "Einstellungen")}`
        : `<button type="button" class="knopf flach klein" data-aktion="tab"><ha-icon icon="mdi:arrow-left"></ha-icon><span>${nurEins ? "Folgen" : "Zurück"}</span></button>`}</div></div>${abos && d ? `<div class="bereiche${this._hass.user?.is_admin ? " vier" : ""}" role="tablist">${[["abos", "mdi:youtube-subscription", "Abos", d.serien.length], ["schlange", "mdi:playlist-play", "Warteschlange", d.schlange?.videos.length || 0], ["listen", "mdi:playlist-star", "Meine Listen", d.listen.length], ...(this._hass.user?.is_admin ? [["playlists", "mdi:youtube", "Playlists", this._pl?.liste.length]] : [])].map(([id, icon, text, n]) => `<button type="button" role="tab" class="${this._tab === id ? "an" : ""}" aria-selected="${this._tab === id}" data-aktion="bereich" data-wert="${id}"><ha-icon icon="${icon}"></ha-icon><span>${text}${n === undefined ? "" : ` (${zahl(n)})`}</span></button>`).join("")}</div>` : ""}`;
  }

  // ------------------------------------------------------------ Aktualisieren, nacheinander abspielen

  /* Wann zuletzt aktualisiert wurde; in der Übersicht dazu die Zahl nicht gesehener Videos und der Abstand in Minuten */
  _auto(s) {
    const a = this._d.auto;
    if (s) return s.aktualisiert ? `<p class="leise auto">Zuletzt aktualisiert: ${zeitpunkt(s.aktualisiert)}</p>` : "";
    const wirksam = a.minuten && Math.max(a.minuten, a.mindestens);
    const feld = this._hass.user?.is_admin
      ? `<label>Automatisch alle <input type="number" inputmode="numeric" min="0" max="10080" step="1" data-feld="minuten" data-start="${a.minuten}" value="${a.minuten}" aria-label="Aktualisieren alle … Minuten"> Minuten</label><button type="button" class="knopf flach klein" data-aktion="minuten">Speichern</button>`
      : `<span>${a.minuten ? `Automatisch alle ${zahl(wirksam)} Minuten` : "Nicht automatisch"}</span>`;
    const hinweis = !a.minuten ? "Aktualisiert wird nur mit dem Knopf." : wirksam > a.minuten ? `Bei deinen Abos reicht das Tageskontingent von YouTube nur für alle ${zahl(wirksam)} Minuten.` : "";
    const alle = this._serien().filter((x) => x.in_allen), ohne = this._serien().length - alle.length; // ohne Haken „Mitspielen“ zählt ein Abo hier nicht
    const neu = alle.reduce((n, x) => n + x.anzahl - x.gesehen, 0), wo = alle.filter((x) => x.anzahl > x.gesehen).length;
    const anzahl = `<div class="anzahl${neu ? "" : " null"}"><b>${zahl(neu)}</b><div><span>${neu === 1 ? "neues Video" : "neue Videos"} noch nicht gesehen</span>${neu ? `<small>in ${zahl(wo)} von ${zahl(alle.length)} Abos · zusammen ${spanne(alle.reduce((n, x) => n + x.rest_sekunden, 0))}</small>` : ""}${ohne ? `<small>${zahl(ohne)} ${ohne === 1 ? "Abo zählt" : "Abos zählen"} nicht mit</small>` : ""}</div></div>`;
    return `${anzahl}<div class="auto"><span>Zuletzt aktualisiert: <b>${zeitpunkt(a.am)}</b></span><div class="auto-feld">${feld}</div>${hinweis ? `<small>${hinweis}</small>` : ""}</div>`;
  }

  /* Läuft gerade etwas nacheinander: was danach kommt. Sonst der Knopf zum Starten – im Abo für dieses, in der Übersicht für alle */
  _reihe(s, alle) {
    const r = this._d.reihe;
    if (r) {
      const n = r.naechste;
      return `<div class="laeuft"><ha-icon icon="mdi:playlist-play"></ha-icon><div><small>${r.serie === "schlange" ? "Warteschlange läuft" : `Nacheinander: ${r.serie ? esc(r.name) : "alle Abos"}`}</small><b>${r.startet ? "Nächste Folge startet …" : n ? `Danach: ${esc(n.titel)}` : r.serie === "schlange" ? "Das ist das letzte Video" : "Das ist die letzte Folge"}</b>${n ? `<small>${r.serie && r.serie !== "schlange" ? "" : `${esc(n.abo)} · `}noch ${zahl(r.offen)} ${r.serie === "schlange" ? (r.offen === 1 ? "Video" : "Videos") : r.offen === 1 ? "Folge" : "Folgen"}, ${spanne(r.rest)}</small>` : ""}</div>
        <div class="knoepfe">${n && !this._d.laeuft ? `<button type="button" class="knopf flach klein" data-aktion="reihe" data-wert="weiter"><ha-icon icon="mdi:skip-next"></ha-icon><span>Nächste</span></button>` : ""}<button type="button" class="knopf flach klein" data-aktion="reihe" data-wert="stopp"><ha-icon icon="mdi:stop"></ha-icon><span>Beenden</span></button></div></div>`;
    }
    const wer = s ? [s] : alle ? this._d.serien.filter((x) => x.in_allen) : [];
    const n = wer.reduce((x, y) => x + y.anzahl - y.gesehen, 0);
    if (!n) return "";
    const ohne = s ? 0 : this._d.serien.filter((x) => !x.in_allen && x.anzahl > x.gesehen).length;
    // Auf diesem Gerät: ein Link, aus dem YouTube selbst eine Wiedergabeliste macht
    const offen = s ? (this._folgen(s) || []).filter((f) => !f.weg && !f.gesehen).sort((x, y) => (x.datum < y.datum ? -1 : x.datum > y.datum ? 1 : x.id < y.id ? -1 : 1)) : this._d.offen_alle || [];
    const geraet = offen.length ? `<a class="knopf flach" href="${esc(ytReihe(offen))}" target="_blank" rel="noopener"><ha-icon icon="mdi:cellphone-play"></ha-icon><span>Auf diesem Gerät</span></a>` : "";
    return `<div class="reihe-start"><b>${n === 1 ? "Offene Folge" : `Alle ${zahl(n)} offenen nacheinander`} abspielen</b><small>Älteste zuerst · ${spanne(wer.reduce((x, y) => x + y.rest_sekunden, 0))}${ohne ? ` · ohne ${zahl(ohne)} ${ohne === 1 ? "Abo" : "Abos"}` : ""}${n > GERAET_HOECHSTENS ? ` · auf diesem Gerät die ersten ${GERAET_HOECHSTENS}` : ""}</small>
      <div class="knoepfe"><button type="button" class="knopf" data-aktion="reihe" data-wert="start" data-serie="${esc(s?.id || "")}"><ha-icon icon="mdi:television-play"></ha-icon><span>Am Fernseher</span></button>${geraet}</div></div>`;
  }

  /* Zurück in der Übersicht: die Zeile wieder genau dorthin rücken, wo die angetippte auf dem Bildschirm stand */
  _zurueckZurZeile(zuletzt) {
    const h = this._herkunft;
    const finden = (id) => [...this.shadowRoot.querySelectorAll(".abo")].find((x) => x.dataset.serie === id);
    const ziel = (this._ruecksprung === "zuletzt" ? finden(zuletzt) : h && finden(h.id)) || finden(zuletzt);
    if (!ziel) return false;
    PebsPosition.zeigen(ziel, { ganz: true, glatt: false });
    if (!h) return true;
    const id = ziel.dataset.serie;
    const ruecken = () => {
      const z = !this._wahl && finden(id);
      const dy = z ? z.getBoundingClientRect().top - h.top : 0;
      if (Math.abs(dy) >= 1) PebsPosition.rollen(z, dy, false);
    };
    ruecken();
    requestAnimationFrame(ruecken); // die Seite kennt ihre neue Höhe manchmal erst im nächsten Bild
    return true;
  }

  /* Vorheriges und nächstes Abo in der Reihenfolge der Liste (Sortierung und Suche wie eingestellt) */
  _nachbarn(s) {
    let liste = this._aboListe();
    if (!liste.some((x) => x.id === s.id)) liste = this._aboListe("");
    const i = liste.findIndex((x) => x.id === s.id);
    return [liste[i - 1], liste[i + 1]];
  }

  _blaettern(s) {
    const [vor, nach] = this._nachbarn(s);
    const knopf = (x, wohin, icon, text) => `<button type="button" class="knopf flach klein blatt ${wohin}" data-aktion="blaettern" data-wohin="${wohin}"${x ? ` data-serie="${esc(x.id)}" title="${text}: ${esc(x.name || x.link)}" aria-label="${text}: ${esc(x.name || x.link)}"` : ` disabled aria-label="${text}: keins"`}><ha-icon icon="${icon}"></ha-icon><span>${x ? esc(x.name || x.link) : wohin === "vor" ? "Anfang" : "Ende"}</span></button>`;
    return `<div class="blaettern">${knopf(vor, "vor", "mdi:chevron-left", "Vorheriges Abo")}<button type="button" class="knopf flach klein" data-aktion="uebersicht"><ha-icon icon="mdi:format-list-bulleted"></ha-icon><span>Alle Abos</span></button>${knopf(nach, "nach", "mdi:chevron-right", "Nächstes Abo")}</div>`;
  }

  // ------------------------------------------------------------ Übersicht aller Abos

  _aboLeiste() {
    const alle = this._serien(), offen = alle.filter((s) => s.in_allen).reduce((n, s) => n + s.anzahl - s.gesehen, 0);
    return `<input id="abosuche" class="suchfeld" type="search" placeholder="Abo suchen" aria-label="Abo suchen" value="${esc(this._aboSuche)}">
      <div class="chips sortieren"><span><ha-icon icon="mdi:sort"></ha-icon>Sortieren</span>${Object.entries(ABO_SORTIERUNG).map(([id, text]) => `<button type="button" class="chip${this._aboSort === id ? " an" : ""}" data-aktion="abo-sortieren" data-wert="${id}" aria-pressed="${this._aboSort === id}">${text}</button>`).join("")}</div>
      <div class="summe"><span>${zahl(alle.length)} ${alle.length === 1 ? "Abo" : "Abos"}</span>${offen ? this._alleKnopf("", offen) : ""}</div>`;
  }

  _alleWo() { const n = this._serien().filter((s) => s.in_allen && s.anzahl > s.gesehen).length; return ` in ${zahl(n)} ${n === 1 ? "Abo" : "Abos"}`; }

  /* Knopf „Alle als gesehen“ mit Rückfrage; id leer: alle Abos mit Haken „Mitspielen“ */
  _alleKnopf(id, offen, un = false) {
    const frage = this._frage === (id || "alle") + (un ? "-un" : "");
    return `<button type="button" class="knopf flach klein${frage ? " warnung" : ""}" data-aktion="alle-gesehen" data-serie="${esc(id)}"${un ? ` data-un="1"` : ""}><ha-icon icon="${un ? "mdi:eye-off-outline" : "mdi:check-all"}"></ha-icon><span>${frage ? `Wirklich ${zahl(offen)} ${offen === 1 ? "Folge" : "Folgen"}${id ? "" : this._alleWo()} ${un ? "wieder öffnen" : "abhaken"}?` : `Alle als ${un ? "ungesehen" : "gesehen"} markieren`}</span></button>`;
  }

  _zurueck(s) {
    const r = this._d.rueckgaengig;
    if (!r || new Date(r.bis) < Date.now() || r.serie !== (s?.id || "")) return "";
    return `<div class="laeuft"><ha-icon icon="${r.gesehen ? "mdi:check-all" : "mdi:eye-off-outline"}"></ha-icon><div><b>${zahl(r.anzahl)} ${r.anzahl === 1 ? "Folge" : "Folgen"} ${r.gesehen ? "abgehakt" : "wieder ungesehen"}</b><small>Lässt sich 10 Minuten lang zurücknehmen</small></div><button type="button" class="knopf flach klein" data-aktion="rueckgaengig"><ha-icon icon="mdi:undo"></ha-icon><span>Rückgängig</span></button></div>`;
  }

  _aboListe(suche = this._aboSuche) {
    const alle = this._serien(), such = norm(suche.trim());
    const nachName = (a, b) => sortierName(a).localeCompare(sortierName(b), "de", { numeric: true });
    let liste = alle.filter((s) => !such || norm(s.name || s.link).includes(such));
    if (this._aboSort === "neu") liste.reverse(); // gespeichert sind sie in der Reihenfolge des Hinzufügens
    else liste = liste.sort(this._aboSort === "video" ? (a, b) => (b.neueste?.datum || "").localeCompare(a.neueste?.datum || "") || nachName(a, b)
      : (a, b) => (buchstabe(a) === "0–9" ? 1 : 0) - (buchstabe(b) === "0–9" ? 1 : 0) || nachName(a, b));
    return liste;
  }

  _abos() {
    if (!this._serien().length) return this._liste(null);
    const liste = this._aboListe();
    if (!liste.length) return `<p class="leise">Kein passendes Abo.</p>`;
    const gruppe = { name: buchstabe, video: (s) => zeitraum(s.neueste?.datum || ""), neu: () => "" }[this._aboSort];
    let letzte = "";
    return `<div class="abos">${liste.map((s) => { const g = gruppe(s), kopf = g !== letzte ? `<h3 class="gruppe">${esc(g)}</h3>` : ""; letzte = g; return kopf + this._aboZeile(s); }).join("")}</div>`;
  }

  _aboZeile(s) {
    const offen = s.anzahl - s.gesehen, n = s.neueste;
    const unten = s.fehler ? `<small class="rot">${esc(s.fehler)}</small>`
      : n ? `<small class="eine">${esc(n.titel)}</small><small>${datum(n.datum)}${offen ? ` · noch ${spanne(s.rest_sekunden)}` : ""}${this._aboSort === "neu" && s.hinzugefuegt ? ` · hinzugefügt ${datum(s.hinzugefuegt)}` : ""}</small>`
        : `<small>${s.holt || s.wartet ? (this._d.schluessel ? "Folgen werden geladen …" : "wartet auf den Schlüssel") : "Keine Folgen gefunden"}</small>`;
    return `<button type="button" class="zeile abo${offen ? " hat-neue" : ""}" data-aktion="serie" data-serie="${esc(s.id)}">
      <span class="klein-bild">${n ? `<img src="${bild(n.id)}" alt="" loading="lazy">` : ""}</span>
      <span class="z-text"><b>${esc(s.name || s.link)} <span class="offen${offen ? "" : " null"}" title="${zahl(offen)} nicht gesehen">${zahl(offen)}</span></b>${unten}</span>
      <ha-icon icon="${s.holt ? "mdi:refresh" : "mdi:chevron-right"}"${s.holt ? ` class="dreht"` : ""}></ha-icon></button>`;
  }

  // ------------------------------------------------------------ Warteschlange

  _schlangeStart() {
    const alle = this._d.schlange?.videos || [], am = alle.filter((f) => f.da), r = this._d.reihe;
    if (!alle.length || r?.serie === "schlange") return "";
    const rest = alle.reduce((n, f) => n + Math.max(0, f.dauer - (f.gesehen ? 0 : f.stelle)), 0);
    return `<div class="reihe-start"><b>${alle.length === 1 ? "1 Video" : `${zahl(alle.length)} Videos`} in der Warteschlange</b><small>Zusammen ${spanne(rest)}${alle.length > GERAET_HOECHSTENS ? ` · auf diesem Gerät die ersten ${GERAET_HOECHSTENS}` : ""}</small>
      <div class="knoepfe">${am.length ? `<button type="button" class="knopf" data-pebs-ak data-aktion="s-start"><ha-icon icon="mdi:television-play"></ha-icon><span>Am Fernseher</span></button>` : ""}<a class="knopf flach" href="${esc(ytReihe(alle))}" target="_blank" rel="noopener"><ha-icon icon="mdi:cellphone-play"></ha-icon><span>Auf diesem Gerät</span></a></div></div>`;
  }

  _schlangeLink() {
    return `<div class="reihe"><input type="text" inputmode="url" data-feld="s-link" data-start="" placeholder="YouTube-Link einfügen" aria-label="YouTube-Link"><button type="button" class="knopf klein" data-aktion="s-link" data-wert="ende">Ans Ende</button><button type="button" class="knopf flach klein" data-aktion="s-link" data-wert="naechste">Als Nächstes</button></div>`;
  }

  _schlange() {
    const { videos = [], weg = [] } = this._d.schlange || {};
    const zeilen = videos.map((f, i) => this._schlangeZeile(f, i, videos.length)).join("");
    return `${zeilen ? `<div class="folgen">${zeilen}</div><div class="knoepfe mitte"><button type="button" class="knopf flach klein" data-aktion="s-leeren"><ha-icon icon="mdi:playlist-remove"></ha-icon><span>Warteschlange leeren</span></button></div>`
      : `<p class="leise">Noch leer. Tippe in einem Abo auf das + neben einem Video oder füge oben einen Link ein.</p>`}${this._schlangeWeg(weg)}`;
  }

  _schlangeZeile(f, i, anzahl) {
    const auf = this._auf === f.id, dran = this._d.laeuft?.folge === f.id || (this._d.reihe?.serie === "schlange" && this._d.reihe.aktuell === f.id);
    const zug = this._zug?.id === f.id ? `<small class="${this._zug.art === "laeuft" ? "pebs-sp-laeuft" : this._zug.art === "fehler" ? "rot" : "gut-text"}">${esc(this._zug.text)}</small>` : "";
    return `<div class="folge sreihe${dran ? " neu" : ""}${auf ? " auf" : ""}"><div class="z-reihe"><button type="button" class="griff" data-griff="${esc(f.id)}" aria-label="Ziehen zum Verschieben" title="Ziehen zum Verschieben"><ha-icon icon="mdi:drag-horizontal-variant"></ha-icon></button><button type="button" class="zeile" data-aktion="auf" data-folge="${esc(f.id)}" aria-expanded="${auf}">
      <span class="klein-bild"><img src="${bild(f.id)}" alt="" loading="lazy" draggable="false"><i>${zeit(f.dauer)}</i>${this._balken(f)}</span>
      <span class="z-text"><b>${dran ? `<span class="marke">Läuft</span>` : ""}${esc(f.titel)}</b><small>${esc(f.abo)} · ${dauerText(f)}</small>${zug}</span></button>
      <button type="button" class="plus" data-aktion="s-weg" data-folge="${esc(f.id)}" aria-label="Herausnehmen" title="Herausnehmen"><ha-icon icon="mdi:close"></ha-icon></button></div>${auf ? this._schlangeDetails(f, i, anzahl) : ""}</div>`;
  }

  _schlangeDetails(f, i, anzahl) {
    const zu = `data-serie="${esc(f.serie)}" data-folge="${esc(f.id)}"`, weiter = f.stelle > 0 && !f.gesehen;
    const knopf = (aktion, mehr, icon, text, aus) => `<button type="button" class="knopf flach klein" data-aktion="${aktion}" ${zu} ${mehr}${aus ? " disabled" : ""}><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
    return `<div class="details">${f.da ? "" : `<p class="leise">Das Video ist bei YouTube oder im Abo nicht mehr da. Am Fernseher wird es übersprungen.</p>`}<div class="knoepfe">${f.da ? `<button type="button" class="knopf" data-pebs-ak data-aktion="s-start" ${zu}><ha-icon icon="mdi:television-play"></ha-icon><span>${weiter ? `Weiter ab ${f.geschaetzt ? "ca. " : ""}${zeit(f.stelle)}` : "Jetzt am Fernseher"}</span></button>${weiter ? `<button type="button" class="knopf flach" data-pebs-ak data-aktion="s-start" data-vorn="1" ${zu}><ha-icon icon="mdi:skip-backward"></ha-icon><span>Von vorn</span></button>` : ""}` : ""}
      <a class="knopf flach" href="${esc(ytLink(f, f.gesehen))}" target="_blank" rel="noopener"><ha-icon icon="mdi:cellphone-play"></ha-icon><span>Auf diesem Gerät</span></a></div>
      <div class="knoepfe">${knopf("s-platz", `data-platz="1" data-wert="oben"`, "mdi:arrow-collapse-up", "Ganz nach oben", !i)}${knopf("s-platz", `data-platz="${i}" data-wert="hoch"`, "mdi:arrow-up", "Nach oben", !i)}${knopf("s-platz", `data-platz="${i + 2}" data-wert="runter"`, "mdi:arrow-down", "Nach unten", i === anzahl - 1)}${knopf("s-platz", `data-platz="${anzahl}" data-wert="ende"`, "mdi:arrow-collapse-down", "Ans Ende", i === anzahl - 1)}</div>
      <div class="knoepfe">${f.da && !f.gesehen ? knopf("folge", `data-feld-name="gesehen" data-wert="1"`, "mdi:check", "Gesehen") : ""}${this._d.serien.some((s) => s.id === f.serie) ? knopf("serie", "", "mdi:youtube-subscription", "Zum Abo") : ""}</div></div>`;
  }

  /* Papierkorb: Gesehenes und Herausgenommenes, das Neueste oben */
  _schlangeWeg(weg) {
    if (!weg.length) return "";
    const schub = weg.filter((f) => f.weg_am === weg[0].weg_am);
    const wann = (iso) => new Date(iso).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    return `<details class="erkl" data-offen="s-weg"${this._offen.has("s-weg") ? " open" : ""}><summary><ha-icon icon="mdi:history"></ha-icon><span>Zuletzt gesehen und entfernt (${zahl(weg.length)})</span></summary><div>
      ${schub.length > 1 ? `<div class="knoepfe"><button type="button" class="knopf flach klein" data-aktion="s-zurueck" data-alle="1"><ha-icon icon="mdi:undo"></ha-icon><span>Die letzten ${zahl(schub.length)} zurückholen</span></button></div>` : ""}
      ${weg.map((f) => `<div class="folge weg-zeile"><span class="klein-bild"><img src="${bild(f.id)}" alt="" loading="lazy"></span><span class="z-text"><b>${esc(f.titel)}</b><small>${esc(f.abo)} · ${f.grund === "gesehen" ? "gesehen" : "entfernt"} ${wann(f.weg_am)}</small></span><button type="button" class="knopf flach klein" data-aktion="s-zurueck" data-folge="${esc(f.id)}">Zurückholen</button></div>`).join("")}</div></details>`;
  }

  /* Zeile am Griff verschieben. Gespeichert wird erst beim Loslassen. */
  _ziehen(e) {
    const griff = e.composedPath().find((x) => x instanceof HTMLElement && x.classList.contains("griff"));
    if (!griff || e.button || this._zieht) return;
    const zeile = griff.closest(".sreihe"), alle = [...this.shadowRoot.querySelectorAll(".sreihe")], von = alle.indexOf(zeile);
    const box = PebsPosition.rollbar(this), roll = box.scrollTop, kopf = PebsPosition.kopf(this), start = e.clientY;
    const masse = alle.map((z) => { const r = z.getBoundingClientRect(); return { mitte: r.top + r.height / 2, hoehe: r.height }; });
    let y = start, nach = von, bildNr = 0;
    this._zieht = true;
    zeile.classList.add("zieht");
    try { griff.setPointerCapture(e.pointerId); } catch (_e) { /* ohne: Ereignisse kommen trotzdem, solange der Finger auf dem Griff ist */ }
    const legen = () => {
      const dy = y - start + box.scrollTop - roll, mitte = masse[von].mitte + dy, halb = masse[von].hoehe / 2;
      // Vorbei ist eine Zeile, sobald die gezogene ihre Mitte überdeckt
      nach = masse.filter((m, i) => i !== von && m.mitte < mitte + (i > von ? halb : -halb)).length;
      alle.forEach((z, i) => { z.style.transform = i === von ? `translateY(${dy}px)` : i > von && i <= nach ? `translateY(${-masse[von].hoehe}px)` : i < von && i >= nach ? `translateY(${masse[von].hoehe}px)` : ""; });
    };
    const rollen = () => { // am Rand des Bildschirms weiterrollen
      const unten = window.innerHeight - 70, oben = kopf + 50;
      const weit = y > unten ? Math.min(14, (y - unten) / 4) : y < oben ? -Math.min(14, (oben - y) / 4) : 0;
      if (weit && Math.abs(y - start) > 8) { box.scrollTop += weit; legen(); }
      bildNr = requestAnimationFrame(rollen);
    };
    bildNr = requestAnimationFrame(rollen);
    const bewegt = (ev) => { if (ev.pointerId === e.pointerId) { y = ev.clientY; legen(); } };
    const ende = (ev) => {
      if (ev.pointerId !== e.pointerId) return;
      cancelAnimationFrame(bildNr);
      griff.removeEventListener("pointermove", bewegt);
      for (const art of ["pointerup", "pointercancel", "lostpointercapture"]) griff.removeEventListener(art, ende);
      for (const z of alle) z.style.transform = "";
      zeile.classList.remove("zieht");
      this._zieht = false;
      const halt = PebsPosition.gebunden.get(this.shadowRoot);
      if (halt) { halt.loslassen(); halt.frei = Date.now() + 1500; } // die Zeile bleibt dort, wo man sie abgelegt hat
      if (ev.type === "pointerup" && nach !== von) this._ablegen(griff.dataset.griff, nach);
      else this._render();
    };
    griff.addEventListener("pointermove", bewegt);
    for (const art of ["pointerup", "pointercancel", "lostpointercapture"]) griff.addEventListener(art, ende);
  }

  async _ablegen(id, nach) {
    const videos = this._d.schlange.videos, i = videos.findIndex((f) => f.id === id);
    if (i >= 0) videos.splice(nach, 0, ...videos.splice(i, 1)); // sofort zeigen, dann speichern
    const zug = (this._zug = { id, text: "Wird gespeichert …", art: "laeuft" });
    this._render();
    try {
      await this._dienst("warteschlange", { aktion: "verschieben", folgen: [id], platz: nach + 1 });
      Object.assign(zug, { text: "✓ Gespeichert", art: "ok" });
    } catch (e) {
      Object.assign(zug, { text: `✗ Nicht gespeichert: ${e?.message || e}`, art: "fehler" });
      await this._laden();
    }
    this._render();
    setTimeout(() => { if (this._zug === zug) { this._zug = null; this._render(); } }, zug.art === "ok" ? 2500 : 6000);
  }

  // ------------------------------------------------------------ Eigene Playlists bei YouTube

  _plLeiste() {
    const d = this._pl;
    if (!d?.liste.length) return "";
    const chip = (aktion, id, text, an) => `<button type="button" class="chip${an ? " an" : ""}" data-aktion="${aktion}" data-wert="${id}" aria-pressed="${an}">${text}</button>`;
    const n = d.doppelt.length;
    return `<input id="plsuche" class="suchfeld" type="search" placeholder="Playlist suchen" aria-label="Playlist suchen" value="${esc(this._plSuche)}">
      <div class="chips sortieren"><span><ha-icon icon="mdi:sort"></ha-icon>Sortieren</span>${Object.entries(PL_SORTIERUNG).map(([id, text]) => chip("pl-sortieren", id, text, !this._plDoppelt && this._plSort === id)).join("")}${n ? chip("pl-doppelt", "1", `Vermutlich doppelt (${zahl(n)})`, this._plDoppelt) : ""}</div>
      <div class="auto"><span>Zuletzt geholt: <b>${d.am ? zeitpunkt(d.am) : "–"}</b></span>${d.konto.verbunden ? `<button type="button" class="knopf flach klein" data-pebs-ak${d.holt ? `="laeuft"` : ""} data-aktion="pl-holen"><ha-icon icon="mdi:refresh"></ha-icon><span>Aktualisieren</span></button>` : ""}</div>`;
  }

  _playlists() {
    const d = this._pl;
    if (!d) return this._folgenFehler ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(this._folgenFehler)) : `<p class="leise">Playlists werden geladen …</p>`;
    const oben = `${d.fehler && d.konto.verbunden ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(d.fehler)) : ""}${d.konto.verbunden ? "" : this._plVerbinden(d.konto)}`;
    const unten = d.konto.verbunden ? `<div class="knoepfe mitte"><button type="button" class="knopf flach klein${this._wegFrage === "konto" ? " warnung" : ""}" data-aktion="konto-trennen"><ha-icon icon="mdi:link-off"></ha-icon><span>${this._wegFrage === "konto" ? "Wirklich trennen?" : "Google-Konto trennen"}</span></button></div>` : "";
    if (!d.liste.length) return `${oben}${d.konto.verbunden ? `<p class="leise">${d.holt ? "Playlists werden bei YouTube geholt …" : "Keine eigenen Playlists gefunden."}</p>` : ""}${unten}`;
    const worte = norm(this._plSuche.trim()).split(/\s+/).filter(Boolean), passt = (p) => enthaelt(p.name, worte);
    if (this._plDoppelt) {
      const je = new Map(d.liste.map((p) => [p.id, p]));
      const gruppen = d.doppelt.map((g) => ({ ...g, alle: g.ids.map((i) => je.get(i)).filter(Boolean) })).filter((g) => g.alle.some(passt));
      return `${oben}${gruppen.length ? gruppen.map((g) => `<h3 class="gruppe">${g.gruende.map((x) => PL_GRUND[x]).join(", ").replace(/^./, (z) => z.toUpperCase())}</h3><div class="abos">${g.alle.map((p) => this._plZeile(p)).join("")}</div>`).join("") : `<p class="leise">Keine passende Playlist.</p>`}${unten}`;
    }
    const nachName = (a, b) => (buchstabe(a) === "0–9" ? 1 : 0) - (buchstabe(b) === "0–9" ? 1 : 0) || sortierName(a).localeCompare(sortierName(b), "de", { numeric: true });
    const liste = d.liste.filter(passt).sort({ name: nachName, anzahl: (a, b) => b.anzahl - a.anzahl || nachName(a, b), neu: (a, b) => b.angelegt.localeCompare(a.angelegt) }[this._plSort]);
    let letzte = "";
    const zeilen = liste.map((p) => { const g = this._plSort === "name" ? buchstabe(p) : "", kopf = g !== letzte ? `<h3 class="gruppe">${esc(g)}</h3>` : ""; letzte = g; return kopf + this._plZeile(p); }).join("");
    return `${oben}${zeilen ? `<div class="abos">${zeilen}</div>` : `<p class="leise">Keine passende Playlist.</p>`}${unten}`;
  }

  _plZeile(p) {
    return `<button type="button" class="zeile abo" data-aktion="playlist" data-serie="${esc(p.id)}"><span class="klein-bild">${p.bild && p.anzahl ? `<img src="${esc(p.bild)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</span>
      <span class="z-text"><b>${esc(p.name)}</b><small>${zahl(p.anzahl)} ${p.anzahl === 1 ? "Video" : "Videos"} · ${PL_SICHT[p.sicht] || "privat"} · angelegt ${datum(p.angelegt)}</small></span><ha-icon icon="mdi:chevron-right"></ha-icon></button>`;
  }

  _plLeisteEine(p) {
    return `<div class="auto"><span>${zahl(p.anzahl)} ${p.anzahl === 1 ? "Video" : "Videos"} · ${PL_SICHT[p.sicht] || "privat"} · angelegt ${datum(p.angelegt)}</span><a class="knopf flach klein" href="https://www.youtube.com/playlist?list=${encodeURIComponent(p.id)}" target="_blank" rel="noopener"><ha-icon icon="mdi:open-in-new"></ha-icon><span>Bei YouTube öffnen</span></a></div>
      <input id="suche" class="suchfeld" type="search" placeholder="Video suchen" aria-label="Video suchen" value="${esc(this._suche)}">`;
  }

  _plVideos(p) {
    if (this._plVoll?.id !== p.id) return this._folgenFehler ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(this._folgenFehler)) : `<p class="leise">Videos werden geladen …</p>`;
    const worte = norm(this._suche.trim()).split(/\s+/).filter(Boolean);
    const alle = this._plVoll.videos.filter((v) => enthaelt(`${v.titel} ${v.kanal}`, worte)), schlange = new Set((this._d.schlange?.videos || []).map((v) => v.id));
    if (!alle.length) return `<p class="leise">${worte.length ? "Kein passendes Video." : "Diese Playlist ist leer."}</p>`;
    return `<div class="folgen">${alle.slice(0, this._anzahl).map((v) => `<div class="folge weg-zeile"><span class="klein-bild">${v.da ? `<img src="${bild(v.id)}" alt="" loading="lazy">` : ""}</span><span class="z-text"><b>${v.da ? esc(v.titel) : "Nicht mehr verfügbares Video"}</b><small>${esc(v.kanal)}</small></span>${v.da ? `<button type="button" class="plus${schlange.has(v.id) ? " drin" : ""}" data-aktion="pl-schlange" data-folge="${esc(v.id)}" aria-label="Ans Ende der Warteschlange" title="Ans Ende der Warteschlange"><ha-icon icon="${schlange.has(v.id) ? "mdi:playlist-check" : "mdi:playlist-plus"}"></ha-icon></button>` : ""}</div>`).join("")}</div>${this._mehr(alle.length)}`;
  }

  /* Anmeldung bei Google in einem eigenen Tab – die Karte sieht nie ein Passwort */
  _plVerbinden(k) {
    if (k.anmelden) {
      return `<section><h3>Bei Google bestätigen</h3><ol><li><a href="${esc(k.anmelden)}" target="_blank" rel="noopener"><b>Anmeldung bei Google öffnen</b></a>, das Konto wählen und den Lesezugriff auf YouTube erlauben.</li>
        <li>Danach kommt eine Seite wie <b>„Website nicht erreichbar“</b>. Das ist richtig so.</li><li>Oben in die Adresszeile tippen, die <b>ganze Adresse kopieren</b> (sie beginnt mit 127.0.0.1) und hier einfügen:</li></ol>
        <div class="reihe"><input type="text" inputmode="url" autocomplete="off" data-feld="konto-adresse" data-start="" placeholder="http://127.0.0.1:43110/?…" aria-label="Kopierte Adresse"><button type="button" class="knopf klein" data-aktion="konto-fertig">Fertig</button></div>
        <div class="knoepfe"><button type="button" class="knopf flach klein" data-aktion="konto-abbrechen">Abbrechen</button></div></section>`;
    }
    const offen = this._offen.has("konto-anleitung") || !k.eingetragen;
    return `<section><h3>Google-Konto verbinden</h3>${k.fehler ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(k.fehler)) : ""}
      <p>Damit Home Assistant deine YouTube-Playlists lesen kann. Ändern oder löschen kann es damit nichts.</p>
      ${k.eingetragen ? `<div class="knoepfe"><button type="button" class="knopf" data-aktion="konto-verbinden" data-wert="alt"><ha-icon icon="mdi:link"></ha-icon><span>Neu verbinden</span></button></div>` : ""}
      <details data-offen="konto-anleitung"${offen ? " open" : ""}><summary>${k.eingetragen ? "Anderen Zugang eintragen" : "So legst du den Zugang an (etwa 5 Minuten, einmalig)"}</summary><ol>
      <li><a href="https://console.cloud.google.com/auth/overview/personal" target="_blank" rel="noopener">„Persönlicher Modus“ bei Google öffnen</a>, mit dem Google-Konto deiner Playlists. „Neues Projekt erstellen“ stehen lassen.</li>
      <li>Als Anwendungstyp <b>„Desktopanwendung“</b> wählen und erstellen.</li>
      <li><a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank" rel="noopener">YouTube Data API v3</a> öffnen, oben das neue Projekt „personal-mode-app“ auswählen und <b>Aktivieren</b> drücken.</li>
      <li>Client-ID und Clientschlüssel hier einfügen. Google zeigt den Schlüssel nur einmal.</li></ol>
      <label>Client-ID <input type="text" autocomplete="off" data-feld="client_id" data-start="" placeholder="….apps.googleusercontent.com"></label>
      <label>Clientschlüssel <input type="password" autocomplete="off" data-feld="client_secret" data-start=""></label>
      <div class="knoepfe"><button type="button" class="knopf" data-aktion="konto-verbinden"><ha-icon icon="mdi:link"></ha-icon><span>Verbinden</span></button></div></details></section>`;
  }

  async _konto(aktion, mehr = {}) {
    this._pl = await this._hass.callWS({ type: `${DOMAIN}/konto`, aktion, ...mehr });
    this._render();
    return true;
  }

  // ------------------------------------------------------------ Eigene Listen

  _neueListe(feld, text) {
    return `<div class="reihe"><input type="text" maxlength="60" data-feld="${feld}" data-start="" placeholder="Neue Liste, z. B. Später ansehen" aria-label="Name der neuen Liste"><button type="button" class="knopf klein" data-aktion="liste-neu" data-von="${feld}">${text}</button></div>`;
  }

  _listenUebersicht() {
    const zeilen = this._listen().map((l) => `<button type="button" class="zeile abo" data-aktion="liste" data-serie="${esc(l.id)}">
      <span class="klein-bild">${l.neueste ? `<img src="${bild(l.neueste.id)}" alt="" loading="lazy">` : ""}</span>
      <span class="z-text"><b>${esc(l.name)}</b><small>${l.anzahl ? `${zahl(l.anzahl)} ${l.anzahl === 1 ? "Video" : "Videos"} · ${zahl(l.offen)} nicht gesehen` : "Noch leer"}</small>${l.neueste ? `<small class="eine">Zuletzt: ${esc(l.neueste.titel)}</small>` : ""}</span>
      <ha-icon icon="mdi:chevron-right"></ha-icon></button>`).join("");
    return `${zeilen ? `<div class="abos">${zeilen}</div>` : `<p class="leise">Noch keine Liste. Lege hier eine an oder tippe in einem Abo auf das + neben einem Video.</p>`}${this._neueListe("liste-neu", "Anlegen")}`;
  }

  _listenEinstellungen(l) {
    return `<section class="abo-opt"><h3>Diese Liste</h3><label>Name <input type="text" maxlength="60" data-feld="listenname-${esc(l.id)}" data-start="${esc(l.name)}" value="${esc(l.name)}"></label>
      <div class="knoepfe"><button type="button" class="knopf klein" data-aktion="liste-name" data-liste="${esc(l.id)}">Speichern</button><button type="button" class="knopf flach klein${this._wegFrage === l.id ? " warnung" : ""}" data-aktion="liste-weg" data-liste="${esc(l.id)}">${this._wegFrage === l.id ? "Wirklich löschen?" : "Liste löschen"}</button></div><p class="leise">Beim Löschen bleiben die Videos in ihren Abos.</p></section>`;
  }

  _listenLeiste(l) {
    if (!l.anzahl) return "";
    const chip = (aktion, id, text, an) => `<button type="button" class="chip${an ? " an" : ""}" data-aktion="${aktion}" data-wert="${id}" aria-pressed="${an}">${text}</button>`;
    return `<div class="leiste"><div class="chips">${[["alle", `Alle ${zahl(l.anzahl)}`], ["offen", `Offen ${zahl(l.offen)}`], ["gesehen", `Gesehen ${zahl(l.anzahl - l.offen)}`]].map(([id, text]) => chip("filter", id, text, this._filter === id)).join("")}</div>
      <input id="suche" class="suchfeld" type="search" placeholder="Video suchen" aria-label="Video suchen" value="${esc(this._suche)}"></div>
      <div class="chips sortieren"><span><ha-icon icon="mdi:sort"></ha-icon>Sortieren</span>${Object.entries(LISTEN_SORTIERUNG).map(([id, text]) => chip("listen-sortieren", id, text, this._listenSort === id)).join("")}</div>`;
  }

  _listenVideos(l) {
    if (!l.anzahl) return `<p class="leise">Noch leer. Tippe in einem Abo auf das + neben einem Video.</p>`;
    if (this._listenVoll?.id !== l.id) return this._folgenFehler ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(this._folgenFehler)) : `<p class="leise">Videos werden geladen …</p>`;
    const such = norm(this._suche.trim()), worte = such.split(/\s+/).filter(Boolean);
    const alle = this._listenVoll.videos.filter((f) => (this._filter === "alle" || f.gesehen === (this._filter === "gesehen")) && (!such || enthaelt(`${f.titel} ${f.abo}`, worte)));
    if (this._listenSort === "dazu") alle.reverse(); // gespeichert in der Reihenfolge des Hinzufügens
    else alle.sort((a, b) => a.datum.localeCompare(b.datum) * (this._listenSort === "neu" ? -1 : 1));
    if (!alle.length) return `<p class="leise">${such ? "Kein passendes Video." : "Hier ist nichts."}</p>`;
    return `<div class="folgen">${this._zeilen(alle, (f, gemerkt) => this._zeile({ id: f.serie }, f, gemerkt, l))}</div>${this._mehr(alle.length)}`;
  }

  _listenDetails(l, s, f) {
    const zu = `data-serie="${esc(s.id)}" data-folge="${esc(f.id)}"`;
    const knopf = (aktion, mehr, icon, text) => `<button type="button" class="knopf flach klein" data-aktion="${aktion}" ${zu} ${mehr}><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
    return `<div class="details">${f.da ? this._startKnoepfe(s, f) : `<p class="leise">Das Video ist in keinem deiner Abos mehr. Am Fernseher lässt es sich deshalb nicht starten.</p><div class="knoepfe"><a class="knopf flach" href="${esc(ytLink(f))}" target="_blank" rel="noopener"><ha-icon icon="mdi:cellphone-play"></ha-icon><span>Auf diesem Gerät</span></a></div>`}
      <div class="knoepfe">${f.da ? knopf("folge", `data-feld-name="gesehen" data-wert="${f.gesehen ? 0 : 1}"`, f.gesehen ? "mdi:eye-off-outline" : "mdi:check", f.gesehen ? "Wieder offen" : "Gesehen") : ""}
      ${f.da ? knopf("s-dazu", `data-wert="naechste"`, "mdi:playlist-play", "Als Nächstes") : ""}
      ${knopf("aus-liste", `data-liste="${esc(l.id)}"`, "mdi:playlist-remove", "Aus der Liste nehmen")}${f.da ? knopf("serie", "", "mdi:youtube-subscription", "Zum Abo") : ""}</div></div>`;
  }

  _auswahlLeiste() {
    const n = this._auswahl.size;
    return `<div class="auswahl"><b>${zahl(n)} ausgewählt</b><div class="knoepfe"><button type="button" class="knopf klein" data-aktion="auswahl-merken"${n ? "" : " disabled"}><ha-icon icon="mdi:playlist-plus"></ha-icon><span>Hinzufügen</span></button><button type="button" class="knopf flach klein" data-aktion="auswahl">Beenden</button></div></div>`;
  }

  _fensterInhalt() {
    const { ids } = this._fenster, listen = this._listen();
    const drin = ids.every((i) => this._d.schlange?.videos.some((v) => v.id === i));
    const s = (wert, icon, text) => `<button type="button" class="knopf${wert === "naechste" ? "" : " flach"}" data-aktion="s-dazu" data-wert="${wert}"><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
    return `<div class="f-kopf"><b>${ids.length === 1 ? "Video" : `${zahl(ids.length)} Videos`} hinzufügen</b><button type="button" class="knopf flach klein" data-aktion="fenster-zu">Fertig</button></div>
      <h3>Warteschlange</h3>${drin ? `<p class="leise">${ids.length === 1 ? "Steht" : "Stehen"} schon in der Warteschlange.</p>` : ""}<div class="knoepfe">${s("naechste", "mdi:playlist-play", "Als Nächstes")}${s("ende", "mdi:playlist-plus", "Ans Ende")}</div>
      <h3>Meine Listen</h3>${listen.length ? `<input id="listensuche" class="suchfeld" type="search" placeholder="Liste suchen" aria-label="Liste suchen" value="${esc(this._fenster.suche || "")}"><p class="leise">Antippen fügt hinzu, noch einmal antippen nimmt wieder heraus.</p><div class="f-listen">${listen.map((l) => {
        const drin = ids.filter((i) => l.ids.includes(i)).length;
        return `<button type="button" class="f-liste" data-aktion="in-liste" data-liste="${esc(l.id)}"${this._listePasst(l.name) ? "" : " hidden"} aria-pressed="${drin === ids.length}"><ha-icon icon="${drin === ids.length ? "mdi:checkbox-marked" : drin ? "mdi:minus-box-outline" : "mdi:checkbox-blank-outline"}"></ha-icon><span>${esc(l.name)}</span></button>`;
      }).join("")}</div><p class="leise keine"${listen.some((l) => this._listePasst(l.name)) ? " hidden" : ""}>Keine Liste mit diesem Namen.</p>` : ""}${this._neueListe("liste-neu-fenster", "Anlegen und hinzufügen")}`;
  }

  _listePasst(name) { return enthaelt(name, norm(this._fenster?.suche || "").split(/\s+/).filter(Boolean)); }

  /* Beim Tippen nur ein- und ausblenden – neu gezeichnet würde das Suchfeld den Cursor verlieren */
  _listenFiltern() {
    let da = false;
    for (const l of this.shadowRoot.querySelectorAll("#fenster .f-liste")) { l.hidden = !this._listePasst(l.textContent); da ||= !l.hidden; }
    const keine = this.shadowRoot.querySelector("#fenster .keine");
    if (keine) keine.hidden = da;
  }

  _fensterZu() {
    const fertig = this._fenster?.geaendert;
    this._fenster = null;
    this.shadowRoot.activeElement?.blur?.();
    if (fertig) this._auswahl = null; // erledigt – Auswahl aufheben
    this._render();
  }

  // ------------------------------------------------------------ Ein Abo

  _aboEinstellungen(s) {
    const admin = !!this._hass.user?.is_admin, start = s.start_ab && this._folgen(s)?.find((f) => f.id === s.start_ab);
    const feld = (name, wert, mehr = "") => `<input type="text" data-feld="${name}-${esc(s.id)}" data-start="${esc(wert)}" value="${esc(wert)}" ${mehr}>`;
    return `<section class="abo-opt"><h3>Einstellungen für dieses Abo</h3><label>Name ${feld("name", s.name)}</label>
      <label>Auslassen, wenn im Titel steht ${feld("ohne_worte", s.ohne_worte.join(", "), `placeholder="z. B. Trailer, Umbau"`)}</label>
      <label class="haken"><input type="checkbox" data-feld="shorts-${esc(s.id)}" data-start="${s.shorts}"${s.shorts ? " checked" : ""}> Shorts mitzählen</label>
      <label class="haken"><input type="checkbox" data-feld="in_allen-${esc(s.id)}" data-start="${s.in_allen}"${s.in_allen ? " checked" : ""}> Mitspielen, wenn alle Abos nacheinander laufen, oben in der Übersicht mitzählen und dort bei „Alle als gesehen markieren“ dabei sein</label>
      <p>${s.start_ab ? `Serie beginnt mit <b>${esc(start ? start.titel : "gewählter Folge")}</b>.` : "Die Serie beginnt mit der ersten Folge. Eine andere wählst du bei der Folge mit „Serie beginnt hier“."}</p>
      <div class="knoepfe"><button type="button" class="knopf klein" data-aktion="serie-speichern" data-serie="${esc(s.id)}">Speichern</button>
      ${s.start_ab ? `<button type="button" class="knopf flach klein" data-aktion="serienstart" data-serie="${esc(s.id)}" data-folge="">Mit der ersten Folge beginnen</button>` : ""}
      ${admin ? `<button type="button" class="knopf flach klein" data-aktion="serie-weg" data-serie="${esc(s.id)}">${this._wegFrage === s.id ? "Wirklich entfernen?" : "Abo entfernen"}</button>` : ""}</div></section>`;
  }

  _tvAn() { const z = this._hass?.states?.[this._d?.tv?.start]?.state; return !!z && !["off", "standby", "unavailable", "unknown"].includes(z); }

  /* Was gerade läuft, dazu die Fernbedienung – die gibt es, solange der Fernseher an ist */
  _laeuft() {
    const l = this._d.laeuft, r = this._d.reihe, an = this._tvAn();
    if (!l && !an) return "";
    const knopf = (daten, icon, text, mehr = "") => `<button type="button" class="knopf flach klein" ${daten} title="${text}"${mehr}><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
    const kopf = l ? `<ha-icon icon="${l.spielt ? "mdi:play-circle" : "mdi:pause-circle"}"></ha-icon><div><small>${l.spielt ? "Läuft gerade am Fernseher" : "Angehalten am Fernseher"}</small><b>${esc(l.titel)}</b><small>${l.geschaetzt ? "ca. " : ""}${zeit(l.stelle)} von ${zeit(l.dauer)} · noch ${zeit(l.dauer - l.stelle)}</small></div>`
      : `<ha-icon icon="mdi:television"></ha-icon><div><b>Fernseher ist an</b></div>`;
    // Ohne Nachbarn (kommen erst mit der nächsten ganzen Ansicht) bleiben die Knöpfe benutzbar
    const vor = r ? r.vorherige : l?.nachbarn?.vorherige !== "", nach = r ? !!r.naechste : l?.nachbarn?.naechste !== "";
    const wechsel = (richtung, icon, text, geht) => knopf(`data-pebs-ak data-aktion="wechseln" data-wert="${richtung}"`, icon, text, geht ? "" : " disabled");
    const folgen = l ? `<div class="fb">${wechsel("vorherige", "mdi:skip-previous", "Vorherige", vor)}${knopf(`data-aktion="pause"`, l.spielt ? "mdi:pause" : "mdi:play", l.spielt ? "Pause" : "Weiter")}${wechsel("naechste", "mdi:skip-next", "Nächste", nach)}</div>` : "";
    return `<div class="laeuft fern">${kopf}${folgen}${an ? `<div class="fb">${this._ton()}${knopf(`data-aktion="tv-aus"`, "mdi:power", "TV aus")}</div>` : ""}</div>`;
  }

  /* Lautstärke: Prozent nur, wenn das Gerät sie auch meldet und annimmt (nur Tasten: kein echter Wert) */
  _ton() {
    const z = this._hass.states?.[this._d.tv.ton], a = z?.attributes || {}, kann = (n) => !!((a.supported_features || 0) & n);
    if (!z || z.state === "unavailable" || !(kann(4) || kann(1024))) return "";
    const rund = (wert, icon, text, an) => `<button type="button" class="knopf flach klein rund${an ? " an" : ""}" data-aktion="ton" data-wert="${wert}" title="${text}" aria-label="${text}"><ha-icon icon="${icon}"></ha-icon></button>`;
    const wert = a.is_volume_muted ? "Stumm" : kann(4) && typeof a.volume_level === "number" ? `${Math.round(a.volume_level * 100)} %` : "Ton";
    return `<span class="ton">${kann(8) ? rund("stumm", a.is_volume_muted ? "mdi:volume-off" : "mdi:volume-high", a.is_volume_muted ? "Ton wieder an" : "Stumm", a.is_volume_muted) : ""}${rund("leiser", "mdi:minus", "Leiser")}<b>${wert}</b>${rund("lauter", "mdi:plus", "Lauter")}</span>`;
  }

  _balken(f) { return f.stelle > 0 && !f.gesehen ? `<span class="balken"><span style="width:${Math.min(100, (f.stelle / f.dauer) * 100).toFixed(1)}%"></span></span>` : ""; }

  _weiter(s, folgen) {
    if (s.fehler) return this._hinweis("fehler", "mdi:alert-circle-outline", `<b>${esc(s.name || s.link)}:</b> ${esc(s.fehler)}`);
    const f = folgen.find((x) => x.id === s.naechste);
    const stand = s.anzahl ? `<p class="leise">${zahl(s.gesehen)} von ${zahl(s.anzahl)} Folgen gesehen · noch ${spanne(s.rest_sekunden)}</p>` : "";
    if (!f) return s.anzahl ? stand + this._hinweis("gut", "mdi:check-circle", "<b>Alles gesehen.</b> Neue Folgen erscheinen hier von selbst.") : "";
    const l = this._d.laeuft;
    if (l && l.folge === f.id) return stand;
    return `${stand}<div class="weiter"><div class="gross"><img src="${bild(f.id)}" alt="" loading="lazy">${this._balken(f)}</div><div class="w-text"><small>${f.stelle ? "Weiterschauen" : "Nächste Folge"} · Folge ${f.nr}</small><b>${esc(f.titel)}</b><small>${datum(f.datum)} · ${dauerText(f)}</small>${this._startKnoepfe(s, f)}</div></div>`;
  }

  _startKnoepfe(s, f) {
    const zu = `data-serie="${esc(s.id)}" data-folge="${esc(f.id)}"`;
    const weiter = f.stelle > 0 && !f.gesehen;
    return `<div class="knoepfe"><button type="button" class="knopf" data-aktion="start" ${zu}><ha-icon icon="mdi:television-play"></ha-icon><span>${weiter ? `Weiter ab ${f.geschaetzt ? "ca. " : ""}${zeit(f.stelle)}` : "Am Fernseher starten"}</span></button>
      ${weiter ? `<button type="button" class="knopf flach" data-aktion="start" data-vorn="1" ${zu}><ha-icon icon="mdi:skip-backward"></ha-icon><span>Von vorn</span></button>` : ""}
      <a class="knopf flach" href="${esc(ytLink(f, f.gesehen))}" target="_blank" rel="noopener"><ha-icon icon="mdi:cellphone-play"></ha-icon><span>Auf diesem Gerät</span></a></div>`;
  }

  _leiste(s, folgen) {
    const offen = s.anzahl - s.gesehen, weg = folgen.filter((f) => f.weg).length;
    const knopf = (id, text) => `<button type="button" class="chip${this._filter === id ? " an" : ""}" data-aktion="filter" data-wert="${id}">${text}</button>`;
    return `<div class="leiste"><div class="chips">${knopf("alle", `Alle ${zahl(s.anzahl)}`)}${knopf("offen", `Offen ${zahl(offen)}`)}${knopf("gesehen", `Gesehen ${zahl(s.gesehen)}`)}${weg ? knopf("weg", `Ausgelassen ${zahl(weg)}`) : ""}</div>
      <input id="suche" class="suchfeld" type="search" placeholder="Folge suchen" aria-label="Folge suchen" value="${esc(this._suche)}"></div>
      <div class="chips sortieren"><span><ha-icon icon="mdi:sort"></ha-icon>Sortieren</span>${reihenfolgen(s).map(([id, text]) => `<button type="button" class="chip${s.reihenfolge === id ? " an" : ""}" data-aktion="sortieren" data-serie="${esc(s.id)}" data-wert="${id}" aria-pressed="${s.reihenfolge === id}">${text}</button>`).join("")}</div><div class="knoepfe">${offen ? this._alleKnopf(s.id, offen) : ""}${s.gesehen ? this._alleKnopf(s.id, s.gesehen, true) : ""}<button type="button" class="knopf flach klein${this._auswahl ? " an" : ""}" data-aktion="auswahl" aria-pressed="${!!this._auswahl}"><ha-icon icon="mdi:checkbox-multiple-marked-outline"></ha-icon><span>${this._auswahl ? "Auswahl beenden" : "Mehrere auswählen"}</span></button></div>`;
  }

  _liste(s, folgen) {
    if (!s) {
      return this._hinweis("", "mdi:youtube", `<b>Noch kein Abo.</b><br>Füge in den Einstellungen den Link zu einem YouTube-Kanal, einer Playlist oder einem Video ein.<div class="knoepfe"><button type="button" class="knopf klein" data-aktion="tab">Einstellungen öffnen</button></div>`);
    }
    if (!folgen) return this._folgenFehler ? this._hinweis("fehler", "mdi:alert-circle-outline", esc(this._folgenFehler)) : `<p class="leise">Folgen werden geladen …</p>`;
    if (!folgen.length) {
      if (!this._d.schluessel) return this._hinweis("", "mdi:key-outline", `<b>„${esc(s.name || s.link)}“ ist vorgemerkt.</b><br>Es fehlt noch der kostenlose YouTube-Schlüssel, dann wird die Folgenliste geladen.<div class="knoepfe"><button type="button" class="knopf klein" data-aktion="tab">Schlüssel eintragen</button></div>`);
      return s.fehler ? "" : `<p class="leise">${s.holt || s.wartet ? "Folgen werden geladen …" : "Keine Folgen gefunden."}</p>`;
    }
    const such = norm(this._suche.trim()), worte = such.split(/\s+/).filter(Boolean);
    const texte = this._texte?.serie === s.id && this._texte.suche === this._suche.trim() ? this._texte : null;
    const wo = (f) => f.weg ? "weg" : f.gesehen ? "gesehen" : "offen";
    const treffer = such ? folgen.filter((f) => enthaelt(f.titel, worte) || (texte && f.id in texte.treffer)) : folgen;
    // „Alle“: Offenes und Gesehenes gemeinsam in der eingestellten Reihenfolge, Ausgelassenes bleibt für sich
    const alle = treffer.filter((f) => this._filter === "alle" ? !f.weg : wo(f) === this._filter);
    if (this._filter === "gesehen" && s.reihenfolge !== "datum_neu") alle.reverse(); // zuletzt Gesehenes nach oben
    const kopf = such ? this._suchKopf(s, treffer, alle.length, texte, wo) : "";
    if (!alle.length) return kopf || `<p class="leise">Hier ist nichts.</p>`;
    return `${kopf}<div class="folgen">${this._zeilen(alle, (f, gemerkt) => this._zeile(s, f, gemerkt, null, such && !enthaelt(f.titel, worte) ? texte?.treffer[f.id] : ""))}</div>${this._mehr(alle.length)}`;
  }

  /* Über den Treffern: Anzahl, Treffer unter den anderen Filtern, Stand der Beschreibungen, Suche bei YouTube */
  _suchKopf(s, treffer, hier, texte, wo) {
    const namen = { alle: "Alle", offen: "Offen", gesehen: "Gesehen", weg: "Ausgelassen" };
    const mehr = (this._filter === "alle" ? ["weg"] : ["offen", "gesehen", "weg"].filter((id) => id !== this._filter)).map((id) => [id, treffer.filter((f) => wo(f) === id).length]).filter(([, n]) => n);
    const lang = this._suche.trim().length >= 3;
    const stand = !lang ? "Ab 3 Zeichen werden auch die Beschreibungen durchsucht."
      : !texte ? "Beschreibungen werden durchsucht …"
        : texte.fehler ? `Beschreibungen nicht durchsucht: ${esc(texte.fehler)}`
          : `Gesucht in Titeln und Beschreibungen.${texte.fehlen ? ` ${zahl(texte.fehlen)} Beschreibungen werden noch geladen.` : ""}`;
    return `<div class="suchkopf"><p><b>${hier ? `${zahl(hier)} Treffer` : "Kein Treffer"} unter „${namen[this._filter]}“</b> <small>${stand}</small></p><div class="chips">${mehr.map(([id, n]) => `<button type="button" class="chip" data-aktion="filter" data-wert="${id}">${zahl(n)} unter „${namen[id]}“</button>`).join("")}${s.art === "kanal" && s.kanal_id ? `<a class="chip" href="https://www.youtube.com/channel/${encodeURIComponent(s.kanal_id)}/search?query=${encodeURIComponent(this._suche.trim())}" target="_blank" rel="noopener">Im Kanal bei YouTube suchen</a>` : ""}</div></div>`;
  }

  _zeilen(alle, zeile) {
    const gemerkt = new Set([...(this._d.listen || []).flatMap((l) => l.ids), ...(this._d.schlange?.videos || []).map((v) => v.id)]);
    return alle.slice(0, this._anzahl).map((f) => zeile(f, gemerkt)).join("");
  }

  _mehr(anzahl) {
    const mehr = anzahl - this._anzahl;
    return `${mehr > 0 ? `<div class="knoepfe mitte"><button type="button" class="knopf flach klein" data-aktion="mehr">${Math.min(mehr, 50)} weitere zeigen (noch ${zahl(mehr)})</button></div>` : ""}`;
  }

  /* Eine Folge; liste: Zeile in einer eigenen Liste */
  _zeile(s, f, gemerkt, liste, fund = "") {
    const wahl = !liste && this._auswahl, an = !!wahl && wahl.has(f.id), auf = !wahl && this._auf === f.id;
    const icon = wahl ? (an ? "mdi:checkbox-marked" : "mdi:checkbox-blank-outline") : f.gesehen ? "mdi:check-circle" : auf ? "mdi:chevron-up" : "mdi:chevron-down";
    const neu = this._filter === "alle" && !f.gesehen; // nur dort stehen Offenes und Gesehenes gemischt
    return `<div class="folge${neu ? " neu" : ""}${auf ? " auf" : ""}${an ? " gewaehlt" : ""}${f.gesehen ? " fertig" : ""}"><div class="z-reihe"><button type="button" class="zeile" data-aktion="${wahl ? "waehlen" : "auf"}" data-folge="${esc(f.id)}" ${wahl ? `aria-pressed="${an}"` : `aria-expanded="${auf}"`}>
      <span class="klein-bild"><img src="${bild(f.id)}" alt="" loading="lazy"><i>${zeit(f.dauer)}</i>${this._balken(f)}</span>
      <span class="z-text"><b>${neu ? `<span class="marke">${f.stelle ? "Angefangen" : "Neu"}</span>` : ""}${f.nr && !liste ? `${f.nr}. ` : ""}${esc(f.titel)}</b><small>${liste ? `${esc(f.abo)} · ` : ""}${datum(f.datum)} · ${dauerText(f)}${f.weg && !liste ? ` · ausgelassen: ${esc(f.weg)}` : ""}</small>${fund ? `<small class="fund">Beschreibung: ${esc(fund)}</small>` : ""}</span>
      <ha-icon icon="${icon}"></ha-icon></button>${wahl ? "" : `<button type="button" class="plus${gemerkt.has(f.id) ? " drin" : ""}" data-aktion="merken" data-serie="${esc(s.id)}" data-folge="${esc(f.id)}" aria-label="Zu Warteschlange oder Listen hinzufügen" title="Zu Warteschlange oder Listen hinzufügen"><ha-icon icon="${gemerkt.has(f.id) ? "mdi:playlist-check" : "mdi:plus"}"></ha-icon></button>`}</div>${auf ? (liste ? this._listenDetails(liste, s, f) : this._details(s, f)) : ""}</div>`;
  }

  _details(s, f) {
    const knopf = (daten, icon, text) => `<button type="button" class="knopf flach klein" data-aktion="folge" data-serie="${esc(s.id)}" data-folge="${esc(f.id)}" ${daten}><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
    return `<div class="details">${this._startKnoepfe(s, f)}<div class="knoepfe">
      <button type="button" class="knopf flach klein" data-aktion="s-dazu" data-wert="naechste" data-serie="${esc(s.id)}" data-folge="${esc(f.id)}"><ha-icon icon="mdi:playlist-play"></ha-icon><span>Als Nächstes</span></button>
      ${f.weg ? knopf(`data-feld-name="uebersprungen" data-wert="0"`, "mdi:playlist-plus", "In die Serie aufnehmen") : `${knopf(`data-feld-name="gesehen" data-wert="${f.gesehen ? 0 : 1}"`, f.gesehen ? "mdi:eye-off-outline" : "mdi:check", f.gesehen ? "Wieder offen" : "Gesehen")}
      ${f.gesehen ? "" : knopf(`data-feld-name="bis_hier_gesehen" data-wert="1"`, "mdi:check-all", s.reihenfolge === "datum_neu" ? "Diese und ältere gesehen" : "Bis hier alles gesehen")}
      ${knopf(`data-feld-name="uebersprungen" data-wert="1"`, "mdi:playlist-remove", "Auslassen")}`}
      ${s.start_ab === f.id ? "" : `<button type="button" class="knopf flach klein" data-aktion="serienstart" data-serie="${esc(s.id)}" data-folge="${esc(f.id)}"><ha-icon icon="mdi:flag-outline"></ha-icon><span>Serie beginnt hier</span></button>`}</div>
      <div class="stelle"><label>Aufgehört bei <input type="text" inputmode="text" size="7" data-feld="stelle-${esc(f.id)}" data-start="${f.stelle ? zeit(f.stelle) : ""}" value="${f.stelle ? zeit(f.stelle) : ""}" placeholder="12:34"></label>
      <button type="button" class="knopf flach klein" data-aktion="stelle" data-serie="${esc(s.id)}" data-folge="${esc(f.id)}">Speichern</button></div></div>`;
  }

  // ------------------------------------------------------------ Einstellungen

  _einstellungen() {
    const d = this._d, admin = !!this._hass.user?.is_admin;
    const wahl = (name, wert, liste, leer) => `<select data-feld="${name}" data-start="${esc(wert)}">${leer ? `<option value="">${leer}</option>` : ""}${liste.map(([id, t]) => `<option value="${esc(id)}"${id === wert ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
    const offen = (n) => `data-offen="${n}"${this._offen.has(n) ? " open" : ""}`;
    const schluessel = `<section><h3>YouTube-Schlüssel</h3>${d.schluessel ? `<p class="gut-text"><ha-icon icon="mdi:check-circle"></ha-icon> Eingetragen</p>` : `<p>Mit dem kostenlosen Schlüssel holt Home Assistant die Folgenlisten bei YouTube.</p>`}
      ${admin ? `<div class="reihe"><input type="password" autocomplete="off" data-feld="schluessel" data-start="" placeholder="${d.schluessel ? "Neuen Schlüssel eintragen" : "Schlüssel einfügen"}" aria-label="YouTube-Schlüssel"><button type="button" class="knopf klein" data-aktion="schluessel">Speichern</button></div>` : "<p>Eintragen kann ihn nur ein Administrator.</p>"}
      <details ${offen("anleitung")}><summary>So bekommst du den Schlüssel (etwa 5 Minuten)</summary><ol>
      <li><a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noopener">Google Cloud öffnen</a>, mit deinem Google-Konto anmelden und ein Projekt anlegen, z. B. „Home Assistant YouTube“.</li>
      <li><a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank" rel="noopener">YouTube Data API v3</a> öffnen, oben das Projekt prüfen und <b>Aktivieren</b> drücken.</li>
      <li><a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noopener">Anmeldedaten</a> öffnen → <b>Anmeldedaten erstellen</b> → <b>API-Schlüssel</b>. Bei „API-Einschränkungen“ nur „YouTube Data API v3“ auswählen.</li>
      <li>Den Schlüssel kopieren, oben einfügen und speichern.</li></ol></details></section>`;
    const tv = d.tv, tvListe = (l) => l.map((x) => [x.id, `${x.name} (${x.id})`]);
    return `${schluessel}<section><h3>Neues Abo</h3>
      <div class="reihe"><input type="text" inputmode="url" data-feld="link" data-start="" placeholder="Link zu Kanal, Playlist oder Video" aria-label="YouTube-Link"><button type="button" class="knopf klein" data-aktion="hinzu">Hinzufügen</button></div>
      <p class="leise">Name, Filter und Entfernen findest du in jedem Abo oben rechts über das Zahnrad.</p></section>
      <section><h3>Fernseher</h3><label>Starten über (Android TV Remote) ${wahl("tv_start", tv.start, tvListe(tv.auswahl_start), "bitte wählen")}</label>
      <label>Stelle lesen über (Google Cast) ${wahl("tv_status", tv.status, tvListe(tv.auswahl_status), "bitte wählen")}</label>
      <label>Lautstärke regeln über ${wahl("tv_ton", tv.ton === tv.start ? "" : tv.ton, tvListe(tv.auswahl_ton.filter((x) => x.id !== tv.start)), "Fernseher selbst")}</label>
      ${admin ? `<div class="knoepfe"><button type="button" class="knopf klein" data-aktion="tv">Speichern</button></div>` : ""}</section>
      <section><h3>Standardansicht</h3><p>Beim Öffnen zeigt ein Abo diese Folgen:</p><div class="chips">${Object.entries(FILTER).map(([id, text]) => `<button type="button" class="chip${d.filter === id ? " an" : ""}" data-aktion="standard" data-wert="${id}" aria-pressed="${d.filter === id}"${admin ? "" : " disabled"}>${text}</button>`).join("")}</div><p class="leise">Gilt für alle Abos und auf allen Geräten.${admin ? "" : " Ändern kann das nur ein Administrator."}</p></section>
      ${this._config?.serie ? "" : `<section><h3>Zurück zur Übersicht</h3><p>„Alle Abos“ führt in der Liste zurück an diese Stelle:</p><div class="chips">${Object.entries(RUECKSPRUNG).map(([id, text]) => `<button type="button" class="chip${this._ruecksprung === id ? " an" : ""}" data-aktion="ruecksprung" data-wert="${id}" aria-pressed="${this._ruecksprung === id}">${text}</button>`).join("")}</div><p class="leise">Gilt sofort und nur für dieses Gerät.</p></section>`}`;
  }

  _erklaerungen() {
    const e = (id, titel, html) => `<details class="erkl" data-offen="e-${id}"${this._offen.has(`e-${id}`) ? " open" : ""}><summary><ha-icon icon="mdi:information-outline"></ha-icon><span>${titel}</span></summary><div>${html}</div></details>`;
    return e("abos", "Übersicht der Abos", `<ul>
      <li>Jede Zeile ist ein Abo mit dem Bild seines neuesten Videos. Antippen öffnet das Abo.</li>
      <li><b>Blättern (neu in 1.3):</b> Im Abo stehen oben links das vorherige und oben rechts das nächste Abo – in der eingestellten Sortierung. Ist eine Abo-Suche eingetragen, blätterst du nur durch deren Treffer.</li>
      <li><b>Zurück (neu in 1.3):</b> „Alle Abos“ führt genau an die Stelle der Liste, an der du sie verlassen hast. Unter Zahnrad → „Zurück zur Übersicht“ kannst du stattdessen das zuletzt angesehene Abo wählen.</li>
      <li><b>Große Zahl oben (neu in 1.6):</b> so viele Videos hast du in allen Abos zusammen noch nicht gesehen, dazu ihre gesamte Dauer. <b>Neu in 1.7:</b> Abos, bei denen im Zahnrad „Mitspielen …“ ausgeschaltet ist, zählen hier nicht mit. Darunter steht, wie viele das sind; ihre eigene Zahl neben dem Namen bleibt.</li>
      <li><b>Zahl neben dem Namen:</b> so viele Folgen hast du noch nicht gesehen. <b>Neu in 1.8:</b> groß auf farbigem Feld, die ganze Zeile ist farbig hinterlegt. Eine 0 bleibt klein und grau. Ausgelassenes, z. B. Shorts, zählt nicht mit.</li>
      <li><b>Sortieren:</b> „A–Z“ mit Buchstaben als Zwischenüberschrift (Sonderzeichen am Anfang zählen nicht), „Neuestes Video“ oder „Hinzugefügt“ (zuletzt hinzugefügte oben). Die Auswahl merkt sich dieses Gerät.</li>
      <li><b>Alle als gesehen markieren:</b> in der Übersicht für alle Abos, im Abo nur für dieses. <b>Neu in 1.10:</b> Abos, bei denen im Zahnrad „Mitspielen …“ ausgeschaltet ist, bleiben in der Übersicht unberührt. Danach zählt die Zahl neben dem Namen nur noch neue Videos. „Alle als ungesehen markieren“ (neu in 1.4) macht im Abo das Gegenteil. 10 Minuten lang lässt sich beides zurücknehmen, solange Home Assistant nicht neu startet.</li></ul>`)
      + e("schlange", "Warteschlange (neu in 1.12)", `<ul>
      <li>Ersetzt „Als Nächstes abspielen“ der YouTube-App. Sie liegt in Home Assistant und ist deshalb auf Handy und Tablet dieselbe. Tippst du aus Versehen ein anderes Video an, bleibt sie, wie sie ist.</li>
      <li><b>Einreihen:</b> auf das <b>+</b> neben einem Video tippen, dann „Als Nächstes“ oder „Ans Ende“. Videos ohne Abo: in YouTube auf „Teilen“ → „Link kopieren“ und den Link oben in der Warteschlange einfügen.</li>
      <li><b>Reihenfolge:</b> am Griff links ziehen oder das Video antippen und die Pfeile benutzen. Abgespielt wird immer genau in dieser Reihenfolge.</li>
      <li><b>Am Fernseher</b> laufen die Videos nacheinander. Startest du hier zwischendurch ein anderes Video, geht es danach mit der Warteschlange weiter. Wählst du es am Fernseher selbst mit der Fernbedienung, tippst du danach hier wieder auf „Am Fernseher“.</li>
      <li><b>„Nächste“</b> überspringt nur: Das Video bleibt in der Warteschlange und kommt beim nächsten Start wieder dran.</li>
      <li><b>Auf diesem Gerät</b> öffnet die ersten ${GERAET_HOECHSTENS} als Wiedergabeliste bei YouTube. Was du dort schaust, erfährt Home Assistant nicht: Tippe danach das Video an und auf „Gesehen“.</li>
      <li><b>Zurückholen:</b> Gesehenes und mit ✕ Entferntes steht unten unter „Zuletzt gesehen und entfernt“ und kommt von dort an seinen alten Platz zurück.</li></ul>`)
      + (this._hass.user?.is_admin ? e("playlists", "Playlists von YouTube (neu in 1.13)", `<ul>
      <li>Zeigt alle eigenen Playlists deines Google-Kontos, auch private, von A–Z, nach Zahl der Videos oder nach Anlegedatum. Das Suchfeld findet jeden Teil des Namens.</li>
      <li><b>Vermutlich doppelt:</b> Playlists mit gleichem oder ähnlichem Namen und solche, die großteils dieselben Videos enthalten. „Teil 1“ und „Teil 2“ zählen dabei nicht als ähnlich.</li>
      <li>Playlist antippen zeigt ihre Videos. Das Symbol daneben legt ein Video ans Ende der Warteschlange.</li>
      <li>Home Assistant darf hier <b>nur lesen</b>, es ändert und löscht bei YouTube nichts. „Später ansehen“ gibt YouTube nicht heraus.</li>
      <li>Geholt wird einmal am Tag und mit „Aktualisieren“. Den Bereich sehen nur Administratoren.</li>
      <li><b>Google-Konto trennen</b> widerruft den Zugriff bei Google und löscht die Kopie in Home Assistant.</li></ul>`) : "")
      + e("reihe", "Nacheinander abspielen (neu in 1.6)", `<ul>
      <li>Unter <b>„Alle … offenen nacheinander abspielen“</b> wählst du, wo es läuft. <b>„Am Fernseher“</b> schaltet ihn bei Bedarf ein und startet die älteste nicht gesehene Folge. Ist sie zu Ende, startet von selbst die nächste – immer nach Datum, auch wenn die Liste „Neueste zuerst“ zeigt.</li>
      <li><b>„Auf diesem Gerät“ (neu in 1.11)</b> öffnet die offenen Folgen als Wiedergabeliste bei YouTube, der Fernseher bleibt aus. YouTube nimmt höchstens ${GERAET_HOECHSTENS} auf einmal und beginnt die erste Folge immer von vorn. Was du dort schaust, erfährt Home Assistant nicht: Hake es danach selbst ab, z. B. mit „Alle als gesehen markieren“.</li>
      <li>Im Abo läuft nur dieses, in der Übersicht laufen <b>alle Abos</b> gemischt. Angefangene Folgen gehen an der gespeicherten Stelle weiter.</li>
      <li>Soll ein Abo bei „alle Abos“ nicht dabei sein, z. B. eine lange Serie: im Abo über das Zahnrad „Mitspielen …“ ausschalten. Dann zählt es auch bei der großen Zahl in der Übersicht nicht mit (neu in 1.7).</li>
      <li>Am Fernseher: <b>„Nächste“</b> überspringt die laufende Folge, sie bleibt offen. <b>„Beenden“</b> lässt sie zu Ende laufen, danach kommt nichts mehr.</li>
      <li>Am Fernseher endet es auch, wenn du den Fernseher ausschaltest, dort länger etwas anderes schaust, selbst eine Folge startest oder Home Assistant neu startet.</li></ul>`)
      + e("fernbedienung", "Fernbedienung (neu in 1.9)", `<ul>
      <li>Sie erscheint oben, solange der Fernseher an ist. <b>„TV aus“</b> schaltet ihn aus, die Stelle der Folge bleibt gespeichert.</li>
      <li><b>− und +</b> ändern die Lautstärke, das Lautsprecher-Symbol schaltet stumm. Kommt der Ton aus einem anderen Gerät, z. B. einer Soundbar: Zahnrad in der Übersicht → Fernseher → „Lautstärke regeln über“.</li>
      <li><b>„Vorherige“ und „Nächste“</b> starten die Folge darüber oder darunter in der Liste des Abos, so wie sie dort sortiert ist, auch schon gesehene. Läuft „Nacheinander abspielen“, geht es in dessen Reihenfolge vor und zurück.</li></ul>`)
      + e("listen", "Eigene Listen (neu in 1.4)", `<ul>
      <li><b>+</b> neben einem Video öffnet deine Listen: antippen fügt hinzu, noch einmal antippen nimmt wieder heraus. Dort lässt sich auch gleich eine neue Liste anlegen. Ein Listen-Symbol statt + heißt: Das Video steht schon in einer Liste oder in der Warteschlange.</li>
      <li><b>Liste suchen (neu in 1.12):</b> Im selben Fenster stehen die Listen von A–Z, das Suchfeld darüber zeigt nur passende. So legst du keine doppelt an.</li>
      <li><b>Mehrere auswählen:</b> im Abo über der Folgenliste einschalten, Videos antippen und unten auf „Hinzufügen“.</li>
      <li><b>Meine Listen</b> findest du oben in der Übersicht. Umbenennen und Löschen geht in der Liste über das Zahnrad.</li>
      <li>Die Listen gibt es nur in Home Assistant, nicht bei YouTube. „Gesehen“ und die Stelle gelten gemeinsam mit dem Abo.</li>
      <li>Entfernst du ein Abo, bleiben seine Videos in den Listen, starten dann aber nur noch auf diesem Gerät.</li></ul>`)
      + e("alle", "Alle Folgen auf einmal (neu in 1.5)", `<ul>
      <li><b>„Alle“</b> über der Folgenliste zeigt Offenes und Gesehenes zusammen, in der Reihenfolge, die unter „Sortieren“ eingestellt ist.</li>
      <li>Was du noch nicht gesehen hast, ist farbig hinterlegt und trägt <b>„Neu“</b>, oder <b>„Angefangen“</b>, wenn eine Stelle gespeichert ist. Gesehenes hat einen grünen Haken.</li>
      <li><b>Standardansicht (neu in 1.6):</b> Unter Zahnrad in der Übersicht legst du fest, ob ein Abo mit „Offen“, „Alle“ oder „Gesehen“ aufgeht.</li>
      <li>Ausgelassenes, z. B. Shorts, steht weiterhin nur unter „Ausgelassen“.</li>
      <li>In deinen eigenen Listen ist Nichtgesehenes unter „Alle“ genauso markiert.</li></ul>`)
      + e("suche", "Video in einem Abo suchen (neu in 1.4)", `<ul>
      <li>„Folge suchen“ über der Folgenliste durchsucht Titel und ab 3 Zeichen auch die <b>Beschreibungen</b>. Bei mehreren Wörtern müssen alle vorkommen, die Reihenfolge ist egal.</li>
      <li>Steht ein Wort nur in der Beschreibung, zeigt die Zeile die Fundstelle.</li>
      <li>Treffer unter „Offen“, „Gesehen“ und „Ausgelassen“ stehen getrennt; die Knöpfe darüber wechseln dorthin. „Alle“ durchsucht Offenes und Gesehenes zusammen.</li>
      <li><b>Gesprochener Text</b> lässt sich nicht durchsuchen: YouTube gibt Untertitel über seine offizielle Schnittstelle nur an den Besitzer des Videos heraus. „Im Kanal bei YouTube suchen“ öffnet stattdessen die Suche von YouTube.</li></ul>`)
      + e("aktualisieren", "Was macht „Aktualisieren“?", `<ul>
      <li>In der Übersicht fragt der Knopf bei YouTube für <b>alle</b> Abos nach neuen Videos, im Abo nur für <b>dieses</b>.</li>
      <li><b>Von selbst (neu in 1.6):</b> Unter dem Knopf trägst du ein, alle wie viele Minuten das passiert; 0 schaltet es aus. Daneben steht, wann zuletzt alle Abos aktualisiert wurden, im Abo der Zeitpunkt für dieses.</li>
      <li>YouTube erlaubt je Schlüssel 10.000 Abrufe am Tag. Der kürzeste mögliche Abstand hängt deshalb von der Zahl deiner Abos ab, gerade sind es ${zahl(this._d.auto.mindestens)} Minuten.</li>
      <li><b>Neu in 1.2:</b> Bei Kanälen werden nur noch die neuen Videos geholt, mehrere Abos gleichzeitig. Die ganze Liste kommt etwa alle 1 bis 2 Wochen dran, dann verschwinden auch gelöschte Videos. Playlists werden immer ganz geholt.</li></ul>`)
      + e("tv", "Wie funktioniert das Weiterschauen?", `<ul>
      <li><b>Am Fernseher starten</b> schaltet den Fernseher bei Bedarf ein und öffnet die Folge in seiner YouTube-App – mit dem Konto, das dort angemeldet ist.</li>
      <li>Während der Wiedergabe merkt sich Home Assistant alle 15 Sekunden die Stelle. Wer mittendrin ausschaltet, macht mit „Weiter ab …“ dort weiter.</li>
      <li>Sind höchstens die letzten 5 % übrig (höchstens 90 Sekunden), gilt die Folge als gesehen und die nächste rückt nach.</li>
      <li>Auch Folgen, die du mit der Fernbedienung startest, werden an Titel und Länge erkannt.</li>
      <li>„ca.“ heißt: Der Fernseher hat die Stelle nicht gemeldet, sie ist aus der Laufzeit geschätzt.</li></ul>`)
      + e("liste", "Reihenfolge, Serienstart und Auslassen", `<ul>
      <li><b>Sortieren:</b> Über der Folgenliste stellst du für jedes Abo „Älteste zuerst“ oder „Neueste zuerst“ ein, bei Playlists auch deren eigene Reihenfolge. Die Auswahl bleibt gespeichert.</li>
      <li>Die nächste Folge richtet sich danach: bei „Älteste zuerst“ die Folge nach der zuletzt gesehenen, bei „Neueste zuerst“ immer die neueste offene. Die Folgennummern zählen in beiden Fällen ab der ältesten.</li>
      <li>Folge antippen: starten, abhaken, „Bis hier alles gesehen“, auslassen, Stelle von Hand setzen oder „Serie beginnt hier“ – alles davor wird dann ausgelassen.</li>
      <li>Ausgelassenes steht unter „Ausgelassen“ und lässt sich dort wieder aufnehmen. Neue Folgen kommen mit jeder Aktualisierung dazu.</li></ul>`)
      + e("geraet", "Auf dem Handy oder im Auto", `<p>„Auf diesem Gerät“ öffnet die Folge an der gespeicherten Stelle in der YouTube-App. Mit YouTube Premium läuft der Ton auch bei ausgeschaltetem Bildschirm weiter, im Auto über Bluetooth.</p><p>Die Stelle vom Handy kommt noch nicht von selbst zurück. Trage sie bei der Folge unter „Aufgehört bei“ ein.</p>`)
      + e("auto", "Für Kacheln, Sprache und Automationen", `<p>Der Knopf <code>button.${DOMAIN}_weiterschauen</code> startet die nächste Folge der zuletzt geschauten Serie, <code>sensor.${DOMAIN}_naechste_folge</code> zeigt ihren Titel. Die Aktion <code>${DOMAIN}.abspielen</code> startet eine bestimmte Serie oder Folge, <code>${DOMAIN}.nacheinander</code> alle offenen Folgen.</p>`)
      + `<p class="version">Version ${VERSION}</p>`;
  }

  // ------------------------------------------------------------ Bedienung

  _wert(feld) {
    const f = [...this.shadowRoot.querySelectorAll("[data-feld]")].find((x) => x.dataset.feld === feld);
    return f ? (f.type === "checkbox" ? f.checked : f.value.trim()) : undefined;
  }

  _leeren(...felder) {
    for (const f of this.shadowRoot.querySelectorAll("[data-feld]")) if (felder.includes(f.dataset.feld)) f.value = "";
  }

  _klick(e) {
    const el = e.composedPath().find((x) => x instanceof HTMLElement && x.dataset?.aktion);
    if (!el || !this.shadowRoot.contains(el)) return;
    const { aktion: a, serie, folge } = el.dataset;
    const ak = PebsAktualisieren.anbinden(this.shadowRoot);
    if (a === "tab") {
      if (this._tab === "einstellungen") this._gehe(this._vorTab || "abos", this._wahl);
      else { this._vorTab = this._tab; this._gehe("einstellungen", this._wahl); }
    } else if (a === "bereich") { if (this._tab !== el.dataset.wert) { this._herkunft = null; this._gehe(el.dataset.wert); } }
    else if (a === "liste") { this._herkunft = { id: serie, top: el.getBoundingClientRect().top }; this._gehe("listen", serie); }
    else if (a === "playlist") { this._herkunft = { id: serie, top: el.getBoundingClientRect().top }; this._gehe("playlists", serie); }
    else if (a === "pl-sortieren") { this._plSort = el.dataset.wert; this._plDoppelt = false; this._render(); }
    else if (a === "pl-doppelt") { this._plDoppelt = !this._plDoppelt; this._render(); }
    else if (a === "pl-holen") ak.aktualisieren(el, () => this._konto("holen"));
    else if (a === "pl-schlange") this._sp.speichern(el, () => this._dienst("warteschlange", { aktion: "ende", link: `https://youtu.be/${folge}` }), { laeuft: "…", ok: "✓", fehler: "✗" });
    else if (a === "konto-verbinden") {
      this._sp.speichern(el, async () => {
        const neu = el.dataset.wert !== "alt", client_id = neu ? this._wert("client_id") : "", client_secret = neu ? this._wert("client_secret") : "";
        if (neu && !(client_id && client_secret)) return "Bitte Client-ID und Clientschlüssel eintragen.";
        this.shadowRoot.activeElement?.blur?.();
        return this._konto("verbinden", { client_id, client_secret });
      }, { laeuft: "Wird verbunden …", ok: "✓ Weiter bei Google", fehler: "✗ Nicht verbunden" });
    } else if (a === "konto-fertig") {
      this._sp.speichern(el, async () => {
        const adresse = this._wert("konto-adresse");
        if (!adresse) return "Bitte die kopierte Adresse einfügen.";
        this.shadowRoot.activeElement?.blur?.();
        return this._konto("abschliessen", { adresse });
      }, { laeuft: "Wird verbunden …", ok: "✓ Verbunden", fehler: "✗ Nicht verbunden" });
    } else if (a === "konto-abbrechen") this._sp.speichern(el, () => this._konto("abbrechen"), { laeuft: "Wird abgebrochen …", ok: "✓ Abgebrochen", fehler: "✗ Nicht abgebrochen" });
    else if (a === "konto-trennen") {
      if (this._wegFrage !== "konto") {
        this._wegFrage = "konto";
        this._render();
        setTimeout(() => { if (this._wegFrage === "konto") { this._wegFrage = ""; this._render(); } }, 6000);
        return;
      }
      this._wegFrage = "";
      this._sp.speichern(el, () => this._konto("trennen"), { laeuft: "Wird getrennt …", ok: "✓ Getrennt", fehler: "✗ Nicht getrennt" });
    }
    else if (a === "listen-sortieren") { this._listenSort = el.dataset.wert; this._render(); }
    else if (a === "auswahl") { this._auswahl = this._auswahl ? null : new Set(); this._auf = ""; this._render(); }
    else if (a === "waehlen") { if (!this._auswahl.delete(folge)) this._auswahl.add(folge); this._render(); }
    else if (a === "merken" || a === "auswahl-merken") {
      this.shadowRoot.activeElement?.blur?.();
      const ids = a === "merken" ? [folge] : [...this._auswahl];
      // In einer Liste kann das Abo schon weg sein – dort sucht die Integration das Video selbst
      this._fenster = { serie: this._tab === "listen" ? "" : this._serie().id, ids, geaendert: false, suche: "" };
      this._render();
    } else if (a === "fenster-zu") this._fensterZu();
    else if (a === "s-dazu") {
      const w = folge ? null : this._fenster, ids = folge ? [folge] : w?.ids, wert = el.dataset.wert;
      if (!ids) return;
      const von = folge ? (this._tab === "listen" ? "" : serie) : w.serie;
      this._sp.speichern(el, async () => {
        await this._dienst("warteschlange", { aktion: wert, folgen: ids, ...(von ? { serie: von } : {}) });
        if (w) w.geaendert = true;
        return true;
      }, { laeuft: "Wird eingereiht …", ok: wert === "naechste" ? "✓ Kommt als Nächstes" : "✓ Steht am Ende", fehler: "✗ Nicht eingereiht" });
    } else if (a === "s-link") {
      this._sp.speichern(el, async () => {
        const link = this._wert("s-link");
        if (!link) return "Bitte einen Link einfügen.";
        this.shadowRoot.activeElement?.blur?.();
        await this._dienst("warteschlange", { aktion: el.dataset.wert, link });
        this._leeren("s-link");
        return true;
      }, { laeuft: "Wird eingereiht …", ok: "✓ Eingereiht", fehler: "✗ Nicht eingereiht" });
    } else if (a === "s-start") ak.aktualisieren(el, () => this._dienst("nacheinander", { schlange: true, ...(folge ? { folge } : {}), von_vorn: !!el.dataset.vorn }), { laeuft: "Fernseher startet …", ok: "Gestartet", fehler: "Nicht gestartet" });
    else if (a === "s-platz") this._sp.speichern(el, () => this._dienst("warteschlange", { aktion: "verschieben", folgen: [folge], platz: Number(el.dataset.platz) }));
    else if (a === "s-weg") this._sp.speichern(el, () => this._dienst("warteschlange", { aktion: "entfernen", folgen: [folge] }), { laeuft: "…", ok: "✓", fehler: "✗" });
    else if (a === "s-leeren") this._sp.speichern(el, () => this._dienst("warteschlange", { aktion: "leeren" }), { laeuft: "Wird geleert …", ok: "✓ Geleert", fehler: "✗ Nicht geleert" });
    else if (a === "s-zurueck") {
      const weg = this._d.schlange.weg, folgen = el.dataset.alle ? weg.filter((f) => f.weg_am === weg[0].weg_am).map((f) => f.id) : [folge];
      this._sp.speichern(el, () => this._dienst("warteschlange", { aktion: "zurueck", folgen }), { laeuft: "Wird zurückgeholt …", ok: "✓ Zurück", fehler: "✗ Nicht möglich" });
    }
    else if (a === "in-liste") {
      const l = this._d.listen.find((x) => x.id === el.dataset.liste), w = this._fenster;
      if (!l || !w) return;
      const entfernen = w.ids.every((i) => l.ids.includes(i));
      this._sp.speichern(el, async () => {
        const antwort = await this._dienst("liste_videos", { liste: l.id, folgen: w.ids, entfernen, ...(w.serie && !entfernen ? { serie: w.serie } : {}) });
        w.geaendert = true;
        return antwort;
      }, { ok: `✓ ${entfernen ? "Aus" : "In"} „${l.name}“`, fehler: "✗ Nicht geändert" });
    } else if (a === "liste-neu") {
      const w = this._fenster, feld = el.dataset.von;
      this._sp.speichern(el, async () => {
        const name = this._wert(feld);
        if (!name) return "Bitte einen Namen eingeben.";
        this.shadowRoot.activeElement?.blur?.();
        await this._dienst("liste_anlegen", { name, ...(w ? { folgen: w.ids, ...(w.serie ? { serie: w.serie } : {}) } : {}) });
        this._leeren(feld);
        if (w) w.geaendert = true;
        return true;
      }, { ok: "✓ Angelegt", fehler: "✗ Nicht angelegt" });
    } else if (a === "liste-name") this._sp.speichern(el, () => this._dienst("liste_aendern", { liste: el.dataset.liste, name: this._wert(`listenname-${el.dataset.liste}`) }));
    else if (a === "aus-liste") this._sp.speichern(el, () => this._dienst("liste_videos", { liste: el.dataset.liste, folgen: [folge], entfernen: true }), { laeuft: "Wird entfernt …", ok: "✓ Entfernt", fehler: "✗ Nicht entfernt" });
    else if (a === "liste-weg") {
      const id = el.dataset.liste;
      if (this._wegFrage !== id) {
        this._wegFrage = id;
        this._render();
        setTimeout(() => { if (this._wegFrage === id) { this._wegFrage = ""; this._render(); } }, 6000);
        return;
      }
      this._sp.speichern(el, () => this._dienst("liste_entfernen", { liste: id }), { laeuft: "Wird gelöscht …", ok: "✓ Gelöscht", fehler: "✗ Nicht gelöscht" })
        .then(() => { this._wegFrage = ""; if (this._wahl === id && !this._listeOffen()) this._gehe("listen"); });
    }
    else if (a === "serie") { this._herkunft = this._tab !== "abos" ? null : { id: serie, top: el.getBoundingClientRect().top }; this._gehe("abos", serie); }
    else if (a === "blaettern") { if (serie) this._gehe("abos", serie); }
    else if (a === "ruecksprung") {
      this._ruecksprung = el.dataset.wert;
      try { localStorage.setItem(`${DOMAIN}_ruecksprung`, this._ruecksprung); } catch (_e) { /* gilt dann nur bis zum Neuladen */ }
      this._render();
    }
    else if (a === "uebersicht") this._gehe(["listen", "playlists"].includes(this._tab) ? this._tab : "abos");
    else if (a === "abo-opt") { this._aboOpt = !this._aboOpt; this._render(); }
    else if (a === "abo-sortieren") {
      this._aboSort = el.dataset.wert;
      try { localStorage.setItem(`${DOMAIN}_sortierung`, this._aboSort); } catch (_e) { /* gilt dann nur bis zum Neuladen */ }
      this._render();
    } else if (a === "alle-gesehen") {
      const un = !!el.dataset.un, wer = (serie || "alle") + (un ? "-un" : "");
      clearTimeout(this._frageUhr);
      if (this._frage !== wer) {
        this._frage = wer;
        this._render();
        this._frageUhr = setTimeout(() => { this._frage = ""; this._render(); }, 6000);
        return;
      }
      this._sp.speichern(el, () => this._abhaken(serie ? { serie, ungesehen: un } : { alle: true }), { laeuft: un ? "Wird geöffnet …" : "Wird abgehakt …", ok: un ? "✓ Wieder offen" : "✓ Abgehakt", fehler: "✗ Nicht geändert" })
        .finally(() => { if (this._frage === wer) { this._frage = ""; this._render(); } });
    } else if (a === "rueckgaengig") this._sp.speichern(el, () => this._abhaken({ rueckgaengig: true }), { laeuft: "Wird zurückgenommen …", ok: "✓ Zurückgenommen", fehler: "✗ Nicht möglich" });
    else if (a === "filter") { this._filter = el.dataset.wert; this._filterFrei = false; this._anzahl = 25; this._render(); }
    else if (a === "sortieren") {
      if (this._serie()?.reihenfolge === el.dataset.wert) return;
      this._anzahl = 25;
      this._sp.speichern(el, () => this._dienst("serie_aendern", { serie, reihenfolge: el.dataset.wert }), { laeuft: "Wird sortiert …", ok: "✓ Sortiert", fehler: "✗ Nicht sortiert" });
    } else if (a === "mehr") { this._anzahl += 50; this._render(); }
    else if (a === "auf") { this._auf = this._auf === folge ? "" : folge; this._render(); }
    else if (a === "aktualisieren") ak.aktualisieren(el, async () => { const r = await this._dienst("aktualisieren", serie ? { serie } : {}); return r.fehler?.length ? r.fehler.join("; ") : true; });
    else if (a === "start") ak.aktualisieren(el, () => this._dienst("abspielen", { serie, folge, von_vorn: !!el.dataset.vorn }), { laeuft: "Fernseher startet …", ok: "Gestartet", fehler: "Nicht gestartet" });
    else if (a === "reihe") {
      const aktion = el.dataset.wert;
      if (aktion === "stopp") this._sp.speichern(el, () => this._dienst("nacheinander", { aktion }), { laeuft: "Wird beendet …", ok: "✓ Beendet", fehler: "✗ Nicht beendet" });
      else ak.aktualisieren(el, () => this._dienst("nacheinander", { aktion, ...(serie ? { serie } : {}) }), { laeuft: "Fernseher startet …", ok: "Gestartet", fehler: "Nicht gestartet" });
    }
    else if (a === "minuten") {
      this._sp.speichern(el, async () => {
        const minuten = this._wert("minuten");
        if (!minuten) return "Bitte die Minuten eintragen, 0 schaltet es aus.";
        this.shadowRoot.activeElement?.blur?.();
        return this._dienst("einstellungen", { minuten });
      });
    } else if (a === "standard") {
      if (this._d.filter === el.dataset.wert) return;
      this._filterFrei = true;
      this._sp.speichern(el, () => this._dienst("einstellungen", { filter: el.dataset.wert }));
    } else if (a === "pause") this._hass.callService("media_player", "media_play_pause", { entity_id: this._d.tv.status }).catch(() => {});
    else if (a === "wechseln") ak.aktualisieren(el, () => this._dienst("wechseln", { richtung: el.dataset.wert }), { laeuft: "Startet …", ok: "Gestartet", fehler: "Nicht gestartet" });
    else if (a === "tv-aus") this._sp.speichern(el, async () => { await this._hass.callService("media_player", "turn_off", { entity_id: this._d.tv.start }); return true; }, { laeuft: "Wird ausgeschaltet …", ok: "✓ Aus", fehler: "✗ Nicht ausgeschaltet" });
    else if (a === "ton") {
      const ton = this._d.tv.ton, w = el.dataset.wert;
      this._hass.callService("media_player", w === "stumm" ? "volume_mute" : w === "lauter" ? "volume_up" : "volume_down",
        { entity_id: ton, ...(w === "stumm" ? { is_volume_muted: !this._hass.states[ton]?.attributes?.is_volume_muted } : {}) }).catch(() => {}); // Fehler meldet Home Assistant selbst
    }
    else if (a === "folge") this._sp.speichern(el, () => this._dienst("folge_aendern", { serie, folge, [el.dataset.feldName]: el.dataset.wert === "1" }));
    else if (a === "stelle") {
      this._sp.speichern(el, async () => {
        const stelle = this._wert(`stelle-${folge}`);
        if (!stelle) return "Bitte die Stelle eintragen, z. B. 12:34.";
        return this._dienst("folge_aendern", { serie, folge, stelle });
      });
    } else if (a === "serienstart") this._sp.speichern(el, () => this._dienst("serie_aendern", { serie, start_ab: folge }));
    else if (a === "schluessel") {
      this._sp.speichern(el, async () => {
        const schluessel = this._wert("schluessel");
        if (!schluessel) return "Bitte den Schlüssel einfügen.";
        await this._hass.callWS({ type: `${DOMAIN}/schluessel`, schluessel });
        this._leeren("schluessel");
        await this._laden();
        return true;
      });
    } else if (a === "hinzu") {
      this._sp.speichern(el, async () => {
        const link = this._wert("link");
        if (!link) return "Bitte einen Link einfügen.";
        const r = await this._dienst("serie_hinzufuegen", { link });
        this._leeren("link");
        return r.fehler?.length ? r.fehler.join("; ") : true;
      });
    } else if (a === "serie-speichern") {
      this._sp.speichern(el, () => this._dienst("serie_aendern", { serie, ...Object.fromEntries(["name", "ohne_worte", "shorts", "in_allen"].map((f) => [f, this._wert(`${f}-${serie}`)])) }));
    } else if (a === "serie-weg") {
      if (this._wegFrage !== serie) {
        this._wegFrage = serie;
        this._render();
        setTimeout(() => { if (this._wegFrage === serie) { this._wegFrage = ""; this._render(); } }, 6000);
        return;
      }
      this._wegFrage = "";
      this._sp.speichern(el, () => this._dienst("serie_entfernen", { serie }), { laeuft: "Wird entfernt …", ok: "✓ Entfernt", fehler: "✗ Nicht entfernt" }).then(() => { if (!this._serie()) this._gehe("abos"); });
    } else if (a === "tv") this._sp.speichern(el, () => this._dienst("einstellungen", { tv_start: this._wert("tv_start"), tv_status: this._wert("tv_status"), tv_ton: this._wert("tv_ton") }));
  }

  _css() {
    return `
      :host { display: block; --ink: var(--primary-text-color, #191919); --ink2: var(--secondary-text-color, #666); --rand: var(--divider-color, rgba(128,128,128,.3)); --akzent: var(--primary-color, #257de0); --wash: color-mix(in srgb, var(--ink) 5%, transparent); --gut: var(--success-color, #2e7d32); --rot: var(--error-color, #c62828); }
      ha-card { padding: 12px 16px; color: var(--ink); max-width: 900px; margin: 0 auto; box-sizing: border-box; font-size: 14px; line-height: 1.4; }
      .kopf { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; } .kopf .titel { flex: 1 1 200px; }
      .titel { font-size: 20px; font-weight: 600; display: flex; align-items: center; gap: 8px; min-width: 0; } .titel ha-icon { color: var(--akzent); }
      .knoepfe { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin: 8px 0; } .kopf .knoepfe { flex-wrap: nowrap; margin: 0; } .mitte { justify-content: center; }
      .knopf { display: inline-flex; align-items: center; gap: 5px; border: 1px solid var(--akzent); background: var(--akzent); color: var(--text-primary-color, #fff); border-radius: 20px; padding: 8px 14px; font: inherit; cursor: pointer; text-decoration: none; }
      .knopf.flach { background: transparent; color: var(--akzent); border-color: var(--rand); } .knopf.klein { font-size: 13px; padding: 6px 11px; } .knopf ha-icon { --mdc-icon-size: 18px; }
      .leise { color: var(--ink2); font-size: 13px; margin: 8px 0; } small { color: var(--ink2); font-size: 12px; } a { color: var(--akzent); }
      .chips { display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0; } .chip { font: inherit; font-size: 13px; color: var(--ink); background: transparent; border: 1px solid var(--rand); border-radius: 16px; padding: 5px 11px; cursor: pointer; } .chip.an { background: var(--akzent); border-color: var(--akzent); color: var(--text-primary-color, #fff); }
      .hinweis { display: flex; gap: 10px; border: 1px solid var(--rand); border-radius: 12px; padding: 12px; margin: 10px 0; } .hinweis ha-icon { flex: none; color: var(--akzent); } .hinweis.fehler ha-icon { color: var(--rot); } .hinweis.gut ha-icon { color: var(--gut); }
      .laeuft { display: flex; align-items: center; gap: 10px; background: var(--wash); border-radius: 12px; padding: 10px 12px; margin: 10px 0; } .laeuft > div { flex: 1; min-width: 0; display: flex; flex-direction: column; } .laeuft > ha-icon { color: var(--akzent); flex: none; }
      .weiter { display: flex; gap: 14px; border: 1px solid var(--rand); border-radius: 14px; padding: 12px; margin: 8px 0 12px; } .gross { position: relative; flex: 0 0 40%; aspect-ratio: 16/9; border-radius: 10px; overflow: hidden; background: #000; align-self: flex-start; } .gross img, .klein-bild img { width: 100%; height: 100%; object-fit: cover; display: block; }
      .w-text { display: flex; flex-direction: column; gap: 3px; min-width: 0; } .w-text b { font-size: 16px; font-weight: 600; overflow-wrap: anywhere; } .w-text .knoepfe { margin-bottom: 0; }
      .balken { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: rgba(255,255,255,.45); } .balken span { display: block; height: 100%; background: var(--akzent); }
      .leiste { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
      input:not([type=checkbox]), select { font: inherit; color: var(--ink); background: var(--card-background-color, transparent); border: 1px solid var(--rand); border-radius: 8px; padding: 8px 9px; min-width: 0; box-sizing: border-box; }
      .sortieren { align-items: center; } .sortieren > span { display: inline-flex; align-items: center; gap: 4px; font-size: 13px; color: var(--ink2); } .sortieren ha-icon { --mdc-icon-size: 17px; }
      #suche { flex: 1 1 160px; max-width: 280px; } #abosuche { width: 100%; margin-top: 10px; }
      .knopf.zurueck { margin-bottom: 10px; } .knopf:disabled { opacity: .45; cursor: default; }
      .bereiche { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px; background: var(--wash); border-radius: 12px; padding: 4px; margin-top: 10px; } .bereiche button { display: flex; align-items: center; justify-content: center; gap: 6px; font: inherit; color: var(--ink2); background: none; border: 0; border-radius: 9px; padding: 9px 6px; cursor: pointer; } .bereiche button.an { background: var(--card-background-color, #fff); color: var(--akzent); font-weight: 600; box-shadow: 0 1px 3px rgba(0,0,0,.18); } .bereiche ha-icon { --mdc-icon-size: 19px; }
      .z-reihe { display: flex; align-items: center; } .z-reihe .zeile { flex: 1; min-width: 0; } .plus { flex: none; width: 44px; height: 44px; display: grid; place-items: center; border: 1px solid var(--rand); border-radius: 50%; background: none; color: var(--akzent); cursor: pointer; margin: 0 2px 0 6px; } .plus.drin { background: var(--wash); border-color: var(--akzent); }
      .bereiche.vier { grid-template-columns: repeat(4, minmax(0, 1fr)); } #plsuche { width: 100%; margin-top: 10px; }
      .griff { flex: none; width: 36px; align-self: stretch; min-height: 48px; display: grid; place-items: center; border: 0; background: none; color: var(--ink2); padding: 0; cursor: grab; touch-action: none; } .sreihe { background: var(--card-background-color, #fff); } .sreihe:not(.zieht) { transition: transform .15s; } .sreihe.zieht { position: relative; z-index: 3; box-shadow: 0 4px 16px rgba(0,0,0,.35); cursor: grabbing; } .weg-zeile { display: flex; align-items: center; gap: 10px; padding: 6px 0; } .weg-zeile .klein-bild { flex-basis: 80px; } .weg-zeile .knopf { flex: none; } [hidden] { display: none !important; } #listensuche { width: 100%; }
      .gewaehlt { background: color-mix(in srgb, var(--akzent) 12%, transparent); border-radius: 10px; } .gewaehlt .zeile > ha-icon { color: var(--akzent); }
      .auswahl { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; background: var(--card-background-color, #fff); border: 1px solid var(--akzent); border-radius: 14px; padding: 6px 12px; box-shadow: 0 2px 10px rgba(0,0,0,.25); } .auswahl .knoepfe { margin: 0; } #auswahl { position: sticky; bottom: calc(10px + env(safe-area-inset-bottom, 0px)); z-index: 2; margin-top: 8px; }
      dialog { border: 0; border-radius: 16px; padding: 14px 16px; width: min(440px, calc(100vw - 32px)); max-height: 80vh; box-sizing: border-box; overflow: auto; color: var(--ink); background: var(--card-background-color, #fff); font-size: 14px; line-height: 1.4; box-shadow: 0 6px 30px rgba(0,0,0,.35); } dialog::backdrop { background: rgba(0,0,0,.45); }
      .f-kopf { display: flex; justify-content: space-between; align-items: center; gap: 8px; } .f-kopf b { font-size: 16px; } .f-liste { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 46px; font: inherit; font-size: 15px; text-align: left; color: var(--ink); background: none; border: 0; border-bottom: 1px solid var(--rand); padding: 8px 4px; cursor: pointer; } .f-liste ha-icon { color: var(--akzent); flex: none; } .f-liste span { overflow-wrap: anywhere; }
      .suchkopf p { margin: 6px 0; } .suchkopf .chips { margin: 6px 0; } a.chip { text-decoration: none; color: var(--akzent); } .fund { overflow-wrap: anywhere; font-style: italic; }
      .blaettern { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 6px; margin-bottom: 10px; } .blaettern .knopf { min-width: 0; min-height: 38px; } .blatt span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .blatt ha-icon { flex: none; } .blatt.vor { justify-self: start; max-width: 100%; } .blatt.nach { justify-self: end; max-width: 100%; flex-direction: row-reverse; } .blatt:disabled { opacity: .45; cursor: default; } .knopf.an { background: var(--wash); border-color: var(--akzent); } .knopf.warnung { color: var(--rot); border-color: var(--rot); } .kanal { width: 34px; height: 34px; border-radius: 50%; object-fit: cover; flex: none; } .titel span { overflow-wrap: anywhere; }
      .anzahl { display: flex; align-items: center; gap: 12px; background: color-mix(in srgb, var(--akzent) 14%, transparent); border-radius: 12px; padding: 8px 14px; margin: 10px 0; } .anzahl > b { font-size: 32px; line-height: 1.1; color: var(--akzent); } .anzahl > div { display: flex; flex-direction: column; } .anzahl span { font-size: 15px; font-weight: 600; } .anzahl.null { background: var(--wash); } .anzahl.null > b { color: var(--ink2); }
      .auto { display: flex; align-items: center; justify-content: space-between; gap: 4px 12px; flex-wrap: wrap; font-size: 13px; color: var(--ink2); margin: 8px 0; } .auto b { color: var(--ink); font-weight: 500; } .auto-feld { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; } .auto-feld input { width: 84px; margin: 0 2px; } .auto > small { flex-basis: 100%; }
      .reihe-start { display: flex; flex-direction: column; gap: 2px; margin: 10px 0; } .reihe-start .knoepfe { margin: 6px 0 0; } #reihe .laeuft { flex-wrap: wrap; } #reihe .laeuft > div:first-of-type { flex: 1 1 200px; } #reihe .laeuft .knoepfe { flex: none; flex-direction: row; margin: 0; } .rest { color: var(--akzent); font-weight: 600; }
      .fern { flex-wrap: wrap; } .fern > div:first-of-type { flex: 1 1 220px; } .laeuft > .fb { display: flex; flex-direction: row; flex: 0 0 auto; flex-wrap: wrap; align-items: center; gap: 6px 10px; } .fb .knopf:disabled { opacity: .45; cursor: default; } .ton { display: inline-flex; align-items: center; gap: 4px; } .ton b { min-width: 48px; text-align: center; } .knopf.rund { min-width: 42px; min-height: 42px; padding: 0; justify-content: center; border-radius: 50%; }
      .summe { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; color: var(--ink2); font-size: 13px; margin: 8px 0; }
      .gruppe { margin: 14px 0 2px; padding: 0 4px 4px; font-size: 15px; color: var(--akzent); border-bottom: 1px solid var(--rand); } .zeile.abo { border-bottom: 1px solid var(--rand); } .abo .offen { display: inline-block; min-width: 14px; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: var(--akzent); color: var(--text-primary-color, #fff); font-size: 15px; line-height: 1.25; font-weight: 700; text-align: center; vertical-align: middle; } .abo .offen.null { min-width: 0; padding: 0 7px; background: var(--wash); color: var(--ink2); font-size: 13px; font-weight: 400; } .zeile.abo.hat-neue { background: color-mix(in srgb, var(--akzent) 12%, transparent); box-shadow: inset 4px 0 0 var(--akzent); padding-left: 12px; } .abo .z-text b { font-size: 15px; }
      .eine { display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; } .rot { color: var(--rot); } .dreht { animation: dreht 1.1s linear infinite; } @keyframes dreht { to { transform: rotate(360deg); } } @media (prefers-reduced-motion: reduce) { .dreht { animation: none; } }
      .folge.neu { background: color-mix(in srgb, var(--akzent) 14%, transparent); box-shadow: inset 4px 0 0 var(--akzent); } .neu .zeile { padding-left: 12px; } .neu .z-text b { font-weight: 700; } .marke { display: inline-block; background: var(--akzent); color: var(--text-primary-color, #fff); border-radius: 9px; padding: 1px 8px; margin-right: 6px; font-size: 11px; font-weight: 700; }
      .folge { border-bottom: 1px solid var(--rand); } .folge.auf { border-radius: 10px; } .folge.auf:not(.neu) { background: var(--wash); }
      .zeile { display: flex; align-items: center; gap: 10px; width: 100%; border: 0; background: none; color: inherit; font: inherit; text-align: left; padding: 8px 4px; cursor: pointer; } .zeile > ha-icon { flex: none; color: var(--ink2); } .fertig .zeile > ha-icon { color: var(--gut); }
      .klein-bild { position: relative; flex: 0 0 112px; aspect-ratio: 16/9; border-radius: 8px; overflow: hidden; background: #000; } .klein-bild i { position: absolute; right: 4px; bottom: 6px; font-style: normal; font-size: 11px; color: #fff; background: rgba(0,0,0,.75); border-radius: 4px; padding: 0 4px; }
      .z-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; } .z-text b { font-weight: 500; overflow-wrap: anywhere; }
      .details { padding: 0 8px 10px; } .stelle { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
      section { border-top: 1px solid var(--rand); padding: 6px 0 12px; margin-top: 10px; } h3 { font-size: 16px; margin: 8px 0; } section p { margin: 6px 0; }
      section label { display: flex; flex-direction: column; gap: 4px; margin: 10px 0; font-size: 13px; } section label.haken { flex-direction: row; align-items: center; } section select { width: 100%; }
      .reihe { display: flex; gap: 8px; margin: 8px 0; flex-wrap: wrap; } .reihe input { flex: 1 1 200px; } .gut-text { color: var(--gut); display: flex; align-items: center; gap: 5px; }
      summary { cursor: pointer; padding: 4px 0; } section ol { padding-left: 20px; } section li { margin: 6px 0; }
      .erkl { border-top: 1px solid var(--rand); font-size: 13px; } .erkl summary { display: flex; align-items: center; gap: 6px; color: var(--ink2); padding: 8px 0; list-style: none; } .erkl summary::-webkit-details-marker { display: none; } .erkl ha-icon { --mdc-icon-size: 17px; } .erkl ul { padding-left: 18px; margin: 4px 0 10px; } .erkl li { margin: 4px 0; } .erkl code { overflow-wrap: anywhere; } #erkl { margin-top: 14px; } .version { font-size: 11px; color: var(--ink2); }
      @media (max-width: 560px) { .weiter { flex-direction: column; } .gross { flex: none; width: 100%; } #suche { max-width: none; } .klein-bild { flex-basis: 96px; } .bereiche button { flex-direction: column; gap: 2px; font-size: 12px; padding: 7px 2px; } .bereiche.vier { grid-template-columns: 1fr 1fr; } .bereiche.vier button { flex-direction: row; gap: 6px; font-size: 13px; } }
    `;
  }
}

if (!customElements.get("pebs-youtube-serien-karte")) {
  customElements.define("pebs-youtube-serien-karte", PebsYoutubeSerienKarte);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "pebs-youtube-serien-karte", name: "peBs YouTube-Serien", description: "YouTube-Kanäle der Reihe nach als Serie am Fernseher schauen, mit Weiterschauen" });
}
