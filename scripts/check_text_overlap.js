#!/usr/bin/env node
// Text drawn over text, or cut where it cannot be read: the page's views walked in a reader's browser and measured.
//
//   node scripts/check_text_overlap.js <site URL> [probe ...]
//
// The owner, 2026-12-25, with a screenshot of the Overview chart's Average Deaths tab: "on certain situations, the
// text on the bars seems to overlap and write over each other ... find ways to repro this, then find all the places
// it is happening then fix it, wherever it may be happening." A bar shorter than the small text inside it let that
// text run out of the bar and over the value printed after it: on the day's files 187 of 357 chart views, on every
// tab. The sweep of the whole page that followed found more places of the same kind, each fixed that day and each
// held here by a probe that fails on the page as it was:
//
//   chart    the Overview chart: no text over text, no inside text wider than its bar, crossed by a tick mark where
//            it had another place to stand, left undrawn where its bar or the bare track before its tick holds
//            it, or printed by a row with no bar; a text on the bare track clear of its bar and its tick, and
//            there only where it had no other place; none unreadable on the page's ground, and no row that
//            widens the page (a row's value, badge and dungeon tag ended past a 1440 px window once a scrollbar
//            was drawn). Every tab of five views, each class alone, a low lens, each region on the rating tabs,
//            Compare on, and four narrower windows.
//   overlay  Trajectory's overlay: no text over text (a series name over the axis's last tick, "Arms Warrior" on
//            "Dec 25"; the last two ticks into each other, "335336"; the word of a tuning mark on the newest day
//            across a name), and every series name inside the drawing, lit or not (cut at its right edge with
//            hero talents split; pushed out of its foot where lines bunch); and the overlay drawn again on the
//            way back when fonts arrived while the Character screen was open (it kept the fallback's margin).
//   grid     Trajectory's grid: a card's figure never cut ("3. Demonology Warlock — Diabolist · 45…").
//   pulse    Pulse: the table inside its wrap, so the Verdict column is not cut ("… in 1 of 5 com").
//   tip      the tooltip above an open Spec Frame (it was drawn under it: only its first rows could be read).
//   frame    the Spec Frame: its mini comps table inside its block ("STRENG"), and its name, hero talent and button on
//            one line each whatever the scope line holds.
//   jump     an "in K of Q" link lands Top Comps under the sticky bars, not behind them.
//   talents  Talents with a base pinned: a rank-down's pip clear of its node's − chip ("2→1" read "→1"), the change
//            strip's cards inside their rail, the base chip's "base" and its "unpin" under the pointer readable.
//   lean     Gear, Upgrade lean: a row with no top piece draws its tile as a tile, clear of the name beside it.
//
// The top bar's one row is scripts/check_bar_page.js. Each probe walks live and, where the site publishes it, the test
// realm; one that meets nothing to judge in the day's files says so and counts as not judged, never as passed.
// The browser draws its scrollbars: Playwright hides them unless told otherwise, and a page laid out 15 px wider than
// a reader's is how the rows that leave the window, and the bar's second row, went unseen.
// PAGE=<file>: serve this local index.html in place of the site's, to check a page before it is deployed.
// FONTS=<dir>: serve the page's two web fonts from a local copy (fonts.css and the files it names, "/" as "_").
// A stage that does not answer for 10 minutes (STALL_MIN) ends the check with "CHECK FAILED TO RUN" and status 1: a
// stalled browser, not a finding.
// Exit 0 when every probe holds, 1 when one does not, 2 on a bad call. Needs Playwright with Chromium (PLAYWRIGHT=<module
// path> if it is not resolvable as "playwright"). Requests leave for the site's own host only.
const fs = require('fs');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const [url, ...only] = process.argv.slice(2);
const PROBES = ['chart', 'overlay', 'grid', 'pulse', 'tip', 'frame', 'jump', 'talents', 'lean'];
if (!url || only.some(p => !PROBES.includes(p))) { console.error('usage: node scripts/check_text_overlap.js <site URL> [' + PROBES.join('|') + ' ...]'); process.exit(2); }
const base = url.replace(/\/?$/, '/');
const want = p => !only.length || only.includes(p);

/* ---- in the page: text boxes, and which of them are painted over each other ----------------------------------
   A text box is one line of one text node (Range.getClientRects), cut to what its clipping ancestors let through,
   of an element that is drawn; an SVG text counts by its bounding box. Two boxes of different text nodes overlap
   when they share 2 px of width and 40% of the lower one's height, and both are painted at the shared spot: nothing
   opaque lies between them in the paint order there (document.elementsFromPoint, pointer-events forced on; glass,
   a see-through fill over a blur, hides what is under it as an opaque fill does). A box is faint when its ink is
   under 1.35:1 against the first opaque fill under it, and spills when that fill is not the same at its left,
   middle and right and its ink is under 2:1 against one of them (a text that leaves the box it was inked for; a
   text that crosses a tick mark it still reads on is none). Only boxes inside the window are judged: the caller
   scrolls. */
function detect(opts) {
  const root = document.querySelector(opts.root); if (!root) return { error: 'no ' + opts.root };
  const VW = innerWidth, VH = innerHeight, csC = new Map(), clipC = new Map(), fillC = new Map();
  const gs = el => { let s = csC.get(el); if (!s) { s = getComputedStyle(el); csC.set(el, s); } return s; };
  const vis = el => el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  const INF = { l: -1e9, t: -1e9, r: 1e9, b: 1e9 };
  const inter = (a, b) => ({ l: Math.max(a.l, b.l), t: Math.max(a.t, b.t), r: Math.min(a.r, b.r), b: Math.min(a.b, b.b) });
  function clipOf(el) { const s = gs(el); if (s.position === 'fixed') return INF; let p = el.parentElement;
    if (s.position === 'absolute') while (p && gs(p).position === 'static' && gs(p).transform === 'none') p = p.parentElement;
    return p ? clipIn(p) : INF; }
  function clipIn(el) { let c = clipC.get(el); if (c) return c; c = clipOf(el); const s = gs(el);
    if (el !== document.documentElement && el !== document.body && s.display !== 'inline' && (s.overflowX !== 'visible' || s.overflowY !== 'visible')) {
      const r = el.getBoundingClientRect(), L = r.left + el.clientLeft, T = r.top + el.clientTop, R = L + el.clientWidth, B = T + el.clientHeight;
      c = inter(c, { l: s.overflowX !== 'visible' ? L : -1e9, r: s.overflowX !== 'visible' ? R : 1e9, t: s.overflowY !== 'visible' ? T : -1e9, b: s.overflowY !== 'visible' ? B : 1e9 }); }
    clipC.set(el, c); return c; }
  const boxes = [];
  const push = (n, el, r, clip, text) => { const b = inter({ l: r.left, t: r.top, r: r.right, b: r.bottom }, clip);
    if (b.r - b.l < 1 || b.b - b.t < 1 || b.r <= 0 || b.b <= 0 || b.l >= VW || b.t >= VH) return;
    boxes.push({ n, el, l: b.l, t: b.t, r: b.r, b: b.b, text }); };
  const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), range = document.createRange();
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    const raw = n.nodeValue, el = n.parentElement; if (!raw || !raw.trim() || !el || /^(SCRIPT|STYLE|OPTION|TITLE)$/.test(el.tagName)) continue;
    if (el.namespaceURI === 'http://www.w3.org/2000/svg' || !vis(el)) continue;
    range.selectNodeContents(n); const clip = clipIn(el), text = raw.trim().replace(/\s+/g, ' ');
    for (const r of range.getClientRects()) push(n, el, r, clip, text); }
  for (const t of root.querySelectorAll('svg text')) { const text = (t.textContent || '').trim(); if (!text || !vis(t)) continue;
    const host = t.ownerSVGElement && t.ownerSVGElement.parentElement; push(t, t, t.getBoundingClientRect(), host ? clipIn(host) : INF, text); }
  const st = document.createElement('style'); st.textContent = '*{pointer-events:auto !important}'; document.head.appendChild(st);
  const rgba = c => { const m = /rgba?\(([^)]+)\)/.exec(c || ''); if (!m) return null; const p = m[1].split(/[,\s/]+/).filter(Boolean).map(parseFloat); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  function fill(e) { if (fillC.has(e)) return fillC.get(e); let out = null; const s = gs(e);
    if (/^(IMG|CANVAS|VIDEO)$/.test(e.tagName)) out = { r: 128, g: 128, b: 128, img: true };
    else { const c = rgba(s.backgroundColor), glass = /blur\(/.test((s.backdropFilter || '') + (s.webkitBackdropFilter || ''));
      if (c && (c.a >= 0.85 || (glass && c.a >= 0.5))) out = c;
      else if (s.backgroundImage && s.backgroundImage !== 'none' && /^(auto|cover|contain|100% 100%|auto auto)$/.test(s.backgroundSize)) {
        const cols = [...s.backgroundImage.matchAll(/rgba?\([^)]+\)/g)].map(m => rgba(m[0])).filter(Boolean); if (cols.length && cols.every(x => x.a >= 0.85)) out = cols[0]; } }
    fillC.set(e, out); return out; }
  const stack = (x, y) => (x >= 0 && y >= 0 && x < VW && y < VH) ? document.elementsFromPoint(x, y) : [];
  const both = (A, B, x, y) => { const s = stack(x, y), ia = s.indexOf(A.el), ib = s.indexOf(B.el); if (ia < 0 || ib < 0) return null;
    for (let k = 0; k < Math.max(ia, ib); k++) if (fill(s[k])) return false; return true; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const contrast = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  const page = (rgba(gs(document.body).backgroundColor) || { a: 0 }).a > 0.5 ? rgba(gs(document.body).backgroundColor) : (rgba(gs(document.documentElement).backgroundColor) || { r: 0, g: 0, b: 0, a: 1 });
  const under = (B, x, y) => { const s = stack(x, y), i = s.indexOf(B.el); if (i < 0) return null; for (let k = i; k < s.length; k++) { const f = fill(s[k]); if (f) return { el: s[k], f }; } return { el: document.documentElement, f: page }; };
  boxes.sort((a, b) => a.t - b.t);
  const overlaps = [], seen = new Set(), ids = new Map(); const id = n => { if (!ids.has(n)) ids.set(n, ids.size); return ids.get(n); };
  for (let i = 0; i < boxes.length; i++) { const A = boxes[i];
    for (let j = i + 1; j < boxes.length && boxes[j].t < A.b; j++) { const B = boxes[j]; if (A.n === B.n) continue;
      const l = Math.max(A.l, B.l), r = Math.min(A.r, B.r), t = Math.max(A.t, B.t), b = Math.min(A.b, B.b), iw = r - l, ih = b - t;
      if (iw < 2 || ih <= 0 || ih < 0.4 * Math.min(A.b - A.t, B.b - B.t)) continue;
      const key = id(A.n) + ':' + id(B.n); if (seen.has(key)) continue;
      let painted = null; for (const x of [(l + r) / 2, l + Math.min(1.5, iw / 2), r - Math.min(1.5, iw / 2)]) { const p = both(A, B, x, (t + b) / 2); if (p === true) { painted = true; break; } if (p === false) painted = false; }
      if (painted !== true) continue;
      seen.add(key); overlaps.push('"' + A.text.slice(0, 40) + '" over "' + B.text.slice(0, 40) + '" (' + iw.toFixed(1) + ' x ' + ih.toFixed(1) + ' px)'); } }
  const faint = [], spills = [];
  for (const B of boxes) { const y = (B.t + B.b) / 2; if (B.r - B.l < 6) continue;
    const pts = [B.l + 1.5, (B.l + B.r) / 2, B.r - 1.5].map(x => under(B, x, y)); if (pts.some(p => !p)) continue;
    const col = rgba(gs(B.el).color) || rgba(gs(B.el).fill); if (!col) continue; const cr = pts.map(p => contrast(col, p.f));
    if (pts[0].el !== pts[1].el || pts[1].el !== pts[2].el) { if (Math.min(...cr) < 2) spills.push('"' + B.text.slice(0, 40) + '" crosses a fill\'s edge (contrast ' + cr.map(c => c.toFixed(1)).join(' / ') + ')'); }
    else if (cr[1] < 1.35 && !pts[1].f.img) faint.push('"' + B.text.slice(0, 40) + '" at ' + cr[1].toFixed(2) + ':1'); }
  st.remove();
  return { boxes: boxes.length, overlaps, faint, spills };
}

/* ---- in the page: the views, by the page's own state and functions ------------------------------------------- */
function toolkit(detectSrc) {
  const det = eval('(' + detectSrc + ')');
  const $$ = (q, r) => [...(r || document).querySelectorAll(q)];
  const T = window.T = {
    wait: ms => new Promise(r => setTimeout(r, ms)),
    frame: () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))),
    foot() { let h = 0; for (const id of ['lensbar', 'strip']) { const e = document.getElementById(id); if (e && getComputedStyle(e).position === 'sticky') h += e.offsetHeight; } return h; },
    // a view: the filters as the page opens them, then one named change
    cfg(name) {
      if (state.screen) exitScreen();
      if (state.frameKey != null && typeof closeFrame === 'function') closeFrame();
      if (state.elite) document.getElementById('archon').click();
      if (state.gear) setGear(false); if (state.skill) setSkill(false); if (state.compare) setCompare(false);
      const ks = [...new Set(R.key)], lo = Math.min(...ks), hi = Math.max(...ks);
      Object.assign(state, { klo: DEF.klo, khi: DEF.khi, timedOnly: DEF.timedOnly, dun: new Set(), reg: new Set(), cls: new Set(), spec: new Set(), hero: new Set(),
        merge: true, sort: 'desc', role: new Set(['DPS']), minchars: SRC.minchars, pctl: 50 });
      state.weeksA = new Set(SCOPE_DEF.weeksA);
      if (name === 'gate 1') state.minchars = 1;
      if (name === 'every role') state.role = new Set();
      if (/^everything/.test(name)) { state.role = new Set(); state.minchars = 1; state.timedOnly = false; state.klo = lo; state.khi = hi; state.weeksA = new Set(); }
      if (/hero talents split/.test(name)) state.merge = false;
      if (name === 'the four lowest keys') { state.role = new Set(); state.minchars = 1; state.timedOnly = false; state.klo = lo; state.khi = lo + 3; }
      document.getElementById('merge').checked = state.merge; buildControls(); if (typeof refreshPeriodUIs === 'function') refreshPeriodUIs(); render();
    },
    tab(t) { const b = document.querySelector('#tabs button[data-tid="' + t + '"]'); if (!b || b.style.display === 'none') return false; b.click(); return true; },
    tabs: () => $$('#tabs button').filter(b => b.style.display !== 'none').map(b => b.dataset.tid),
    spec(k) { const pk = state.merge ? k : Math.floor(k / 200); return D.classes[Math.floor(pk / 100)] + ' ' + D.specs[pk % 100]; },
    // the detector over a root, the root scrolled through the window under the sticky bars
    async judge(sel) {
      const e = document.querySelector(sel); if (!e) return { error: 'no ' + sel };
      const out = { boxes: 0, overlaps: new Set(), faint: new Set(), spills: new Set() }, foot = T.foot(), keep = scrollY;
      const top = e.getBoundingClientRect().top + scrollY, bottom = e.getBoundingClientRect().bottom + scrollY, step = Math.max(200, innerHeight - foot - 60);
      for (let y = Math.max(0, top - foot - 8); ; y += step) {
        scrollTo(0, y); await T.frame();
        const r = det({ root: sel }); if (r.error) return r;
        out.boxes += r.boxes; for (const k of ['overlaps', 'faint', 'spills']) for (const x of r[k]) out[k].add(x);
        if (scrollY + innerHeight >= bottom || scrollY + innerHeight >= document.documentElement.scrollHeight - 1) break;
      }
      scrollTo(0, keep);
      return { boxes: out.boxes, overlaps: [...out.overlaps], faint: [...out.faint], spills: [...out.spills] };
    },
    // the row facts alone, without the detector: how far the page scrolls sideways (asked of the page itself), the
    // page's edge (the root's own box), where the longest row ends, whether the tags are drawn
    fit() {
      const de = document.documentElement, lay = de.getBoundingClientRect().right, r = {};
      { const x0 = scrollX, y0 = scrollY; scrollTo({ left: 1e6, top: y0, behavior: 'instant' }); r.over = Math.round(scrollX); scrollTo({ left: x0, top: y0, behavior: 'instant' }); }
      r.win = +lay.toFixed(1); r.scrolls = de.scrollHeight > innerHeight;
      let end = 0, who = ''; for (const v of $$('#chart .bval')) { const x = v.getBoundingClientRect().right; if (x > end) { end = x; who = v.textContent.trim(); } }
      r.end = +end.toFixed(1); r.who = who.slice(0, 60);
      r.tags = $$('#chart .dmxtag').length ? (document.getElementById('chart').classList.contains('notags') ? 'none drawn' : 'drawn') : 'no tag';
      return r;
    },
    // the chart as it stands: the detector, and the three measures the detector cannot take
    async chart() {
      const r = await T.judge('#chart'); if (r.error) return r;
      // the page's right edge is the root's own box: the page keeps the scrollbar's room (html{scrollbar-gutter}),
      // and where no scrollbar is drawn Chromium's clientWidth counts that room, 15 px the content does not have
      const de = document.documentElement; const lay = de.getBoundingClientRect().right; r.rows = $$('#chart .brow').length; r.wide = [];
      for (const i of $$('#chart .bbar > .binlay:not(.off):not(.mid)')) { const b = i.parentNode.getBoundingClientRect().width, w = i.getBoundingClientRect().width; if (w + 16 > b + 0.5) r.wide.push('"' + i.textContent + '" (' + w.toFixed(0) + ' px) in a bar of ' + b.toFixed(0) + ' px'); }
      // a tick mark through a text in its bar: a fault wherever the text had another place to stand (a run of the bar
      // clear of the tick, or the room after the value); where it had none the page keeps it in the bar, the lesser fault
      r.ticks = []; r.lost = []; r.nofig = []; r.mids = [];
      const lim = Math.min(document.getElementById('chart').parentNode.getBoundingClientRect().right, lay - (typeof VIEW_PAD === 'number' ? VIEW_PAD : 0));
      for (const i of $$('#chart .bbar > .binlay:not(.off):not(.mid)')) { const row = i.closest('.brow'), tk = row.querySelector('.btick'); if (!tk) continue;
        const a = i.getBoundingClientRect(), t = tk.getBoundingClientRect(), b = i.parentNode.getBoundingClientRect(); if (!(t.left < a.right - 0.5 && t.right > a.left + 0.5)) continue;
        const run = typeof inlaySpot === 'function' ? inlaySpot(b.width, a.width, [t.left - b.left, t.right - b.left]) >= 0 : true;
        const room = row.querySelector('.bval').getBoundingClientRect().right + 10 + a.width <= lim;
        if (run || room) r.ticks.push('"' + i.textContent.trim() + '" of ' + row.querySelector('.blbl').textContent + ' has a tick mark ' + (t.left - a.left).toFixed(0) + ' px into it, with ' + (run ? 'a run of the bar' : 'the room after the value') + ' free'); }
      for (const i of $$('#chart .binlay.off')) { const row = i.closest('.brow'), bb = i.parentNode.getBoundingClientRect(), b = bb.width, w = i.getBoundingClientRect().width, tk = row.querySelector('.btick');
        if (w + 16 <= b + 0.5) r.lost.push('"' + i.textContent.trim() + '" of ' + row.querySelector('.blbl').textContent + ' is not drawn though its bar of ' + b.toFixed(0) + ' px holds it');
        else if (tk && b + 20 + w <= tk.getBoundingClientRect().left - bb.left + 0.5) r.lost.push('"' + i.textContent.trim() + '" of ' + row.querySelector('.blbl').textContent + ' is not drawn though the track is bare for ' + (tk.getBoundingClientRect().left - bb.right).toFixed(0) + ' px from its bar to its tick'); }
      // a text on the bare track: clear of its bar and of its tick by a gap, short of the value, in the page's ink, and only where it had no other place
      const pr = document.createElement('span'); pr.style.color = 'var(--ink3)'; document.getElementById('chart').appendChild(pr); const ink3 = getComputedStyle(pr).color; pr.remove();
      for (const i of $$('#chart .binlay.mid')) { const row = i.closest('.brow'), tk = row.querySelector('.btick'), who = '"' + i.textContent.trim() + '" of ' + row.querySelector('.blbl').textContent;
        if (!tk || i.parentNode !== row.querySelector('.bbar')) { r.mids.push(who + ' is on the track with no tick, or out of its bar'); continue; }
        const a = i.getBoundingClientRect(), t = tk.getBoundingClientRect(), b = i.parentNode.getBoundingClientRect(), v = row.querySelector('.bval').getBoundingClientRect();
        if (a.left < b.right + 9.5 || a.right > t.left - 9.5 || a.right > v.left) r.mids.push(who + ' stands at ' + a.left.toFixed(1) + '..' + a.right.toFixed(1) + ', its bar ends at ' + b.right.toFixed(1) + ', its tick stands at ' + t.left.toFixed(1) + ', its value at ' + v.left.toFixed(1));
        const run = typeof inlaySpot === 'function' ? inlaySpot(b.width, a.width, [t.left - b.left, t.right - b.left]) >= 0 : false;
        const room = v.right + 10 + a.width <= lim;
        if (run || room) r.mids.push(who + ' is on the track with ' + (run ? 'a run of the bar' : 'the room after the value') + ' free');
        if (getComputedStyle(i).color !== ink3) r.mids.push(who + ' is on the track in ' + getComputedStyle(i).color + ', not the page\'s ink for a text beside a value (' + ink3 + ')'); }
      for (const row of $$('#chart .brow')) { const bar = row.querySelector('.bbar'), i = row.querySelector('.binlay'); if (!bar || !i || getComputedStyle(bar).display !== 'none') continue;
        if (i.checkVisibility({ checkVisibilityCSS: true })) r.nofig.push(row.querySelector('.blbl').textContent + ' has no bar and prints "' + i.textContent.trim() + '"'); }
      // wider than the window: by how far the page can be scrolled sideways, asked of the page itself
      { const x0 = scrollX, y0 = scrollY; scrollTo({ left: 1e6, top: y0, behavior: 'instant' }); r.over = Math.round(scrollX); scrollTo({ left: x0, top: y0, behavior: 'instant' }); }
      r.win = +lay.toFixed(1); r.scrolls = de.scrollHeight > innerHeight;
      let end = 0, who = ''; for (const v of $$('#chart .bval')) { const x = v.getBoundingClientRect().right; if (x > end) { end = x; who = v.textContent.trim(); } }
      r.end = +end.toFixed(1); r.who = who.slice(0, 60);
      r.places = { in: $$('#chart .bbar > .binlay:not(.off):not(.mid)').length, out: $$('#chart .bval > .binlay').length, mid: $$('#chart .binlay.mid').length, off: $$('#chart .binlay.off').length };
      r.tags = $$('#chart .dmxtag').length ? (document.getElementById('chart').classList.contains('notags') ? 'none drawn' : 'drawn') : 'no tag';
      return r;
    },
    lum(c) { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); },
    rgb(s) { const m = /rgba?\(([^)]+)\)/.exec(s || ''); return m ? m[1].split(/[,\s/]+/).filter(Boolean).map(parseFloat) : null; },
    contrast(a, b) { const la = T.lum(a), lb = T.lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); },
    // the least contrast of an element's ink against the fills of a ground element (its colour, or each stop of its gradient)
    ink(el, ground) { const c = T.rgb(getComputedStyle(el).color), g = getComputedStyle(ground);
      const fills = [...(g.backgroundImage || '').matchAll(/rgba?\([^)]+\)/g)].map(m => T.rgb(m[0])); const bc = T.rgb(g.backgroundColor); if (bc && (bc.length < 4 || bc[3] > 0.5)) fills.push(bc);
      return fills.length ? Math.min(...fills.map(f => T.contrast(c, f))) : null; },
  };
}

(async () => {
  const host = new URL(base).hostname;
  const browser = await chromium.launch({ args: (process.env.CHROMIUM_ARGS || '--no-proxy-server --no-sandbox').split(' '), ignoreDefaultArgs: ['--hide-scrollbars'] });
  const body = process.env.PAGE ? fs.readFileSync(process.env.PAGE) : null;
  let offered = false;
  { const ctx = await browser.newContext(); const p = await ctx.newPage();
    const r = await p.request.get(base + 'ptr/meta.json').catch(() => null);
    try { const m = r && r.ok() ? await r.json() : null; offered = !!m && typeof m === 'object' && typeof m.rows === 'number' && m.rows > 0; } catch (e) { offered = false; }
    await ctx.close(); }
  console.log('the site ' + (offered ? 'publishes' : 'does not publish') + ' the test realm (ptr/meta.json)');
  const SRCS = offered ? ['', 'ptr'] : [''];
  let fails = 0, held = 0, unjudged = 0; const errs = [];
  // A browser that stalls is not a finding and must not look like a check still at work (seen once, 2026-12-26, with
  // three browser jobs on four cores: the page stopped answering inside the chart probe and the check sat silent for
  // 17 minutes). Every stage names itself, and the check gives up when one has not answered for STALL_MIN minutes.
  const STALL = +(process.env.STALL_MIN || 10) * 60000; let stage = 'the start', beatAt = Date.now();
  const beat = what => { stage = what; beatAt = Date.now(); };
  setInterval(() => { if (Date.now() - beatAt > STALL) { console.error('CHECK FAILED TO RUN: the page has not answered for ' + Math.round(STALL / 60000) + ' minutes at "' + stage + '": a stalled browser, not a finding; run the check again'); process.exit(1); } }, 5000).unref();
  const say = (ok, msg) => { beat('after "' + msg.slice(0, 70) + '"'); if (ok === null) { unjudged++; console.log('not judged  ' + msg); } else if (ok) { held++; console.log('ok    ' + msg); } else { fails++; console.log('FAIL  ' + msg); } };
  const open = async (src, width = 1920, height = 1080, hash = '') => {
    beat((src || 'live') + ', a page being loaded at ' + width + 'x' + height);
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
    const page = await ctx.newPage(); const tag = (src || 'live');
    page.on('pageerror', e => errs.push(tag + ': ' + String(e).slice(0, 200)));
    await page.route('**/*', r => { let h = ''; try { h = new URL(r.request().url()).hostname; } catch (e) {} return h === host ? r.continue() : r.abort(); });
    if (body) await page.route(u => u.hostname === host && /\/(index\.html)?$/.test(u.pathname), r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body }));
    if (process.env.FONTS) { const d = process.env.FONTS;
      await page.route(/^https:\/\/fonts\.googleapis\.com\/css2/, r => r.fulfill({ status: 200, contentType: 'text/css; charset=utf-8', body: fs.readFileSync(d + '/fonts.css') }));
      await page.route(/^https:\/\/fonts\.gstatic\.com\//, r => { const f = d + '/' + new URL(r.request().url()).pathname.slice(1).replace(/\//g, '_'); return fs.existsSync(f) ? r.fulfill({ status: 200, contentType: 'font/woff2', headers: { 'access-control-allow-origin': '*' }, body: fs.readFileSync(f) }) : r.abort(); }); }
    await page.goto(base + 'index.html' + (src ? '?src=' + src : '') + hash, { waitUntil: 'load' });
    await page.waitForFunction(() => document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent, null, { timeout: 120000 });
    await page.evaluate(() => document.fonts && document.fonts.ready); await page.waitForTimeout(400);
    await page.evaluate(`(${toolkit.toString()})(${JSON.stringify(detect.toString())})`);
    const bar = await page.evaluate(() => innerWidth - document.documentElement.clientWidth);
    if (bar < 1) say(false, tag + ': this browser drew no scrollbar, so the page is wider than a reader\'s');
    return page;
  };
  const few = (a, n = 3) => a.slice(0, n).join(' | ') + (a.length > n ? ' | and ' + (a.length - n) + ' more' : '');

  for (const src of SRCS) {
    const tag = src || 'live';
    /* ------------------------------------------------------------ chart */
    if (want('chart')) {
      const page = await open(src);
      beat(tag + ' chart, the walk at 1920 px');
      const views = await page.evaluate(async () => {
        const out = [];
        for (const cfg of ['as it opens', 'gate 1', 'every role', 'everything', 'everything, hero talents split']) {
          T.cfg(cfg);
          for (const t of T.tabs()) { T.tab(t); await T.frame(); out.push(Object.assign({ view: cfg + ' / ' + t }, await T.chart())); }
        }
        // one class at a time, hero talents split: the small groups, where a tick mark can stand far inside its bar
        for (const c of D.classes.filter(c => c !== 'Unknown')) {
          T.cfg('everything, hero talents split'); state.cls = new Set([c]); buildControls(); render();
          for (const t of ['avg', 'med']) { if (!T.tab(t)) continue; await T.frame(); out.push(Object.assign({ view: 'everything, hero talents split, ' + c + ' / ' + t }, await T.chart())); }
        }
        // a low lens: the percentile's tick stands near the start of every bar of Average DPS
        for (const cfg of ['as it opens', 'everything']) for (const pc of [0, 3, 10]) {
          T.cfg(cfg); setPctl(pc);
          for (const t of ['avg', 'med']) { if (!T.tab(t)) continue; await T.frame(); out.push(Object.assign({ view: cfg + ' / lens p' + pc + ' / ' + t }, await T.chart())); }
        }
        setPctl(50);
        // one region at a time on the rating tabs: the groups with no rated character, which have no figure there
        for (const reg of (D.regions || [])) {
          T.cfg('everything'); state.reg = new Set([reg]); buildControls(); render();
          for (const t of ['arating', 'mrating']) { if (!T.tab(t)) continue; await T.frame(); out.push(Object.assign({ view: 'everything, region ' + reg + ' / ' + t }, await T.chart())); }
        }
        for (const cfg of ['as it opens', 'everything, hero talents split']) for (const ax of ['time', 'skill', 'gear']) {
          T.cfg(cfg);
          if (ax === 'time') { document.getElementById('cmp').checked = true; setCompare(true); } else if (ax === 'skill') setSkill(true); else if (ILVL.has) setGear(true); else continue;
          for (const t of ['med', 'adeaths', 'deathless', 'chars']) { if (!T.tab(t)) continue; await T.frame(); out.push(Object.assign({ view: cfg + ' / Compare ' + ax + ' / ' + t }, await T.chart())); }
        }
        return out;
      });
      const narrow = [];
      for (const w of [1680, 1536, 1440, 1380]) {
        beat(tag + ' chart at ' + w + ' px'); await page.setViewportSize({ width: w, height: 1080 }); await page.waitForTimeout(150);
        narrow.push(...await page.evaluate(async w => {
          const out = [];
          for (const cfg of ['as it opens', 'everything, hero talents split']) for (const cmp of [false, true]) {
            T.cfg(cfg); if (cmp) { document.getElementById('cmp').checked = true; setCompare(true); }
            for (const t of T.tabs()) { T.tab(t); await T.frame(); out.push(Object.assign({ view: w + ' px / ' + cfg + (cmp ? ' / Compare time' : '') + ' / ' + t }, await T.chart())); }
          }
          for (const cfg of ['as it opens', 'everything']) { T.cfg(cfg); setPctl(0); for (const t of ['avg', 'med']) if (T.tab(t)) { await T.frame(); out.push(Object.assign({ view: w + ' px / ' + cfg + ' / lens p0 / ' + t }, await T.chart())); } }
          setPctl(50);
          return out;
        }, w));
      }
      // a window too tall for the page to scroll: the scrollbar's room is kept all the same, so the rows must be fitted
      // to the edge they have in a window that scrolls (fitted to clientWidth they ran 15 px on, into that room)
      const tall = [];
      for (const w of [1440, 1400]) {
        beat(tag + ' chart in a window ' + w + ' px wide and too tall to scroll'); await page.setViewportSize({ width: w, height: 6000 }); await page.waitForTimeout(150);
        tall.push(...await page.evaluate(async w => {
          const out = [];
          for (const cmp of [false, true]) {
            T.cfg('as it opens'); if (cmp) { document.getElementById('cmp').checked = true; setCompare(true); }
            for (const t of T.tabs()) { T.tab(t); await T.frame(); out.push(Object.assign({ view: w + 'x6000 px / as it opens' + (cmp ? ' / Compare time' : '') + ' / ' + t }, await T.chart())); }
          }
          T.cfg('as it opens');
          return out;
        }, w));
      }
      // and every second width from 1380 to 1460 px in such a window, the row facts alone. A page that fits its rows
      // to clientWidth shows it in bands 8 to 10 px wide, one band per view and per day's figures: the two widths
      // above met one band by 2 px of a row's length on the day they were chosen (found by review)
      const sweep = [];
      for (let w = 1380; w <= 1460; w += 2) {
        beat(tag + ' chart, the rows\' facts in a tall window ' + w + ' px wide'); await page.setViewportSize({ width: w, height: 6000 }); await page.waitForTimeout(60);
        sweep.push(...await page.evaluate(async w => {
          const out = [];
          for (const cmp of [false, true]) {
            T.cfg('as it opens'); if (cmp) { document.getElementById('cmp').checked = true; setCompare(true); }
            for (const t of T.tabs()) { T.tab(t); await T.frame(); out.push(Object.assign({ view: w + 'x6000 px / as it opens' + (cmp ? ' / Compare time' : '') + ' / ' + t }, T.fit())); }
          }
          T.cfg('as it opens');
          return out;
        }, w));
      }
      const all = views.concat(narrow, tall), bad = k => all.filter(v => v[k] && v[k].length).map(v => v.view + ': ' + few(v[k], 2));
      const err = all.filter(v => v.error).map(v => v.view + ': ' + v.error), boxes = all.reduce((a, v) => a + (v.boxes || 0), 0);
      const pl = all.reduce((a, v) => { if (v.places) for (const k in a) a[k] += v.places[k]; return a; }, { in: 0, out: 0, mid: 0, off: 0 });
      say(!err.length && all.length > 30 && boxes > 1000, tag + ' chart: ' + all.length + ' views judged, ' + boxes + ' text boxes; inside texts ' + pl.in + ' in their bar, ' + pl.out + ' after the value, ' + pl.mid + ' on the bare track, ' + pl.off + ' not drawn' + (err.length ? ': ' + few(err) : ''));
      const ov = bad('overlaps'); say(!ov.length, tag + ' chart: no text over text' + (ov.length ? ' — ' + ov.length + ' views: ' + few(ov) : ''));
      const fa = bad('faint').concat(bad('spills')); say(!fa.length, tag + ' chart: no text unreadable on its ground or across a fill\'s edge' + (fa.length ? ' — ' + fa.length + ' views: ' + few(fa) : ''));
      const wd = bad('wide'); say(!wd.length, tag + ' chart: no inside text wider than its bar' + (wd.length ? ' — ' + wd.length + ' views: ' + few(wd) : ''));
      const tk = bad('ticks'); say(!tk.length, tag + ' chart: no tick mark drawn through a text that had another place to stand' + (tk.length ? ' — ' + tk.length + ' views: ' + few(tk) : ''));
      const lo = bad('lost'); say(!lo.length, tag + ' chart: no text left undrawn where its bar, or the bare track before its tick, holds it' + (lo.length ? ' — ' + lo.length + ' views: ' + few(lo) : ''));
      const mi = bad('mids'); say(!mi.length, tag + ' chart: a text on the bare track stands clear of its bar and its tick, and only where it had no other place' + (mi.length ? ' — ' + mi.length + ' views: ' + few(mi) : ''));
      const nf = bad('nofig'); say(!nf.length, tag + ' chart: no row without a bar prints an inside text' + (nf.length ? ' — ' + nf.length + ' views: ' + few(nf) : ''));
      // a row past the page's edge widens the page; where the root is told to cut what leaves it (overflow-x), the page does not scroll and the row is cut: both count
      const sw = all.concat(sweep).filter(v => v.over > 0 || v.end > v.win + 0.5).map(v => v.view + ': the page is ' + v.over + ' px wider than the window ("' + v.who + '" ends at ' + v.end + ' of ' + v.win + ')');
      say(!sw.length, tag + ' chart: no row widens the page or ends past its edge, at 1920, 1680, 1536, 1440 and 1380 px with the scrollbar drawn and from 1380 to 1460 px in a window too tall to scroll' + (sw.length ? ' — ' + sw.length + ' views: ' + few(sw) : ''));
      const tg = all.concat(sweep).filter(v => v.tags === 'drawn' && v.end > v.win).map(v => v.view + ' ("' + v.who + '" ends at ' + v.end + ' of ' + v.win + ')');
      say(!tg.length, tag + ' chart: where a dungeon tag is drawn no row ends past the window' + (tg.length ? ' — ' + few(tg) : ''));
      const tl = tall.concat(sweep).filter(v => !v.error && !v.scrolls), tb = tl.filter(v => v.over > 0 || (v.tags === 'drawn' && v.end > v.win)).map(v => v.view + ' ("' + v.who + '" ends at ' + v.end + ' of ' + v.win + ', the page ' + v.over + ' px wider than the window)');
      say(tl.length ? !tb.length : null, tag + ' chart: ' + (tl.length ? tl.length + ' views in a window too tall to scroll, every second width from 1380 to 1460 px: the rows are fitted to the page\'s edge there too, the scrollbar\'s room kept' : 'no window tried was too tall to scroll') + (tb.length ? ' — ' + tb.length + ' views: ' + few(tb) : ''));
      await page.context().close();
    }
    /* ------------------------------------------------------------ Trajectory: overlay and grid */
    if (want('overlay') || want('grid')) for (const w of [1920, 1380]) {
      const page = await open(src, w);
      const r = await page.evaluate(async () => {
        const o = { overlays: 0, grids: 0, empty: 0, names: 0, overlaps: [], cut: [], lit: [], figs: [], cards: 0, marks: 0, markOver: [] };
        openSection('trajectory');
        const metrics = [...document.querySelectorAll('#trendseg button')].map(b => b.dataset.tid), axes = [...document.querySelectorAll('#trendaxis button')].filter(b => b.style.display !== 'none' && !b.hidden).map(b => b.dataset.x);
        const norms = [...document.querySelectorAll('#trendnorm button')].map(b => b.dataset.n);
        for (const cfg of ['as it opens', 'gate 1', 'everything', 'everything, hero talents split']) {
          T.cfg(cfg);
          for (const m of metrics) for (const ax of axes) for (const nm of norms) for (const srt of ['metric', 'slope']) {
            Object.assign(state, { trendMetric: m, trendAxis: ax, trendNorm: nm, trajSort: srt });
            const at = cfg + ' / ' + m + ' / ' + ax + ' / ' + nm + ' / ' + srt;
            state.trendView = 'lines'; renderTrend();
            const svg = document.querySelector('#trendbox svg');
            if (!svg) o.empty++; else {
              o.overlays++; document.getElementById('trendbox').scrollIntoView({ block: 'center' }); await T.frame();
              const d = await T.judge('#trendbox'); for (const x of d.overlaps || []) o.overlaps.push(at + ': ' + x);
              const sr = svg.getBoundingClientRect(), names = [...svg.querySelectorAll('text[data-si]')]; o.names += names.length;
              for (const t of names) { const b = t.getBoundingClientRect(); if (b.right > sr.right + 0.5 || b.bottom > sr.bottom + 0.5) o.cut.push(at + ': "' + t.textContent + '" ends ' + Math.max(b.right - sr.right, b.bottom - sr.bottom).toFixed(1) + ' px outside the drawing'); }
              for (const t of names) { t.dispatchEvent(new MouseEvent('mouseenter')); const b = t.getBoundingClientRect(); if (b.right > sr.right + 0.5) o.lit.push(at + ': "' + t.textContent + '" lit ends ' + (b.right - sr.right).toFixed(1) + ' px outside'); t.dispatchEvent(new MouseEvent('mouseleave')); }
            }
            if (srt === 'metric') { state.trendView = 'grid'; renderTrend();
              const cards = [...document.querySelectorAll('#trendbox .tcard')]; if (cards.length) o.grids++; o.cards += cards.length;
              for (const c of cards) { const v = c.querySelector('.tval'), n = c.querySelector('.tname'); if (!v) { o.figs.push(at + ': a card with no figure'); continue; }
                const rg = document.createRange(); rg.selectNodeContents(v); const tr = rg.getBoundingClientRect(), vr = v.getBoundingClientRect(), nr = n.getBoundingClientRect();
                if (tr.width > vr.width + 0.5 || tr.right > nr.right + 0.5 || v.scrollWidth > v.clientWidth) o.figs.push(at + ': "' + v.textContent + '" cut (' + tr.width.toFixed(0) + ' px in ' + Math.min(vr.width, nr.right - tr.left).toFixed(0) + ')'); }
            }
          }
        }
        // a tuning pass dated on the axis's newest day, set by hand (the day's files may hold none): its word stood
        // right of its hairline, across the series names
        { const keep = [D.tuning, hasTune, state.postTune]; let last = -1; for (let i = 0; i < N; i++) if (R.day[i] > last) last = R.day[i];
          T.cfg('every role');
          D.tuning = { date: new Date(Date.parse(D.epoch + 'T00:00:00Z') + last * 864e5).toISOString().slice(0, 10), label: 'tuning pass', runs: 0 }; hasTune = true; state.postTune = false;
          buildControls(); render(); state.postTune = false;
          for (const m of metrics) for (const nm of norms) { Object.assign(state, { trendMetric: m, trendAxis: 'time', trendNorm: nm, trajSort: 'metric', trendView: 'lines' }); renderTrend();
            const word = [...document.querySelectorAll('#trendbox svg text')].find(t => t.textContent === 'tuning'); if (!word) continue; o.marks++;
            document.getElementById('trendbox').scrollIntoView({ block: 'center' }); await T.frame();
            const d = await T.judge('#trendbox'); for (const x of d.overlaps || []) o.markOver.push(m + ' / ' + nm + ': ' + x); }
          D.tuning = keep[0]; hasTune = keep[1]; state.postTune = keep[2]; T.cfg('as it opens'); }
        // fonts that arrive while the Character screen is open: nothing of the rankings can be measured behind it, and
        // the overlay kept the margin of the fallback's glyphs afterwards. Counted: how often the overlay is drawn
        { Object.assign(state, { trendView: 'lines' }); renderTrend();
          let n = 0; const orig = renderTrend; renderTrend = function () { n++; return orig.apply(this, arguments); };
          try { state.frameKey = CHART_KEYS[0]; enterScreen(); await T.frame(); const entered = !!state.screen;
            const a = n; document.fonts.dispatchEvent(new Event('loadingdone')); await T.frame(); const during = n - a;
            exitScreen(); await new Promise(r => setTimeout(r, 300)); o.late = { entered, during, after: n - a - during };
          } finally { renderTrend = orig; } }
        return o;
      });
      if (want('overlay')) {
        say(r.overlays > 100 && r.names > 500, tag + ' overlay, ' + w + ' px: ' + r.overlays + ' overlays drawn with ' + r.names + ' series names (' + r.empty + ' views drew a sentence instead)');
        say(!r.overlaps.length, tag + ' overlay, ' + w + ' px: no text over text' + (r.overlaps.length ? ' — ' + r.overlaps.length + ': ' + few(r.overlaps) : ''));
        say(!r.cut.length, tag + ' overlay, ' + w + ' px: every series name inside the drawing' + (r.cut.length ? ' — ' + r.cut.length + ': ' + few(r.cut) : ''));
        say(!r.lit.length, tag + ' overlay, ' + w + ' px: and still inside it when lit' + (r.lit.length ? ' — ' + r.lit.length + ': ' + few(r.lit) : ''));
        say(r.marks ? !r.markOver.length : null, tag + ' overlay, ' + w + ' px: ' + (r.marks ? 'a tuning pass set on the newest day: its word meets no other text in ' + r.marks + ' overlays' : 'the tuning mark could not be drawn') + (r.markOver.length ? ' — ' + r.markOver.length + ': ' + few(r.markOver) : ''));
        say(r.late && r.late.entered ? r.late.during === 0 && r.late.after >= 1 : null, tag + ' overlay, ' + w + ' px: ' + (r.late && r.late.entered ? 'fonts that arrive while the Character screen is open: the overlay is drawn again on the way back (drawn ' + r.late.during + ' times behind the screen, ' + r.late.after + ' after it)' : 'the Character screen could not be entered'));
      }
      if (want('grid')) say(r.cards > 500 && !r.figs.length, tag + ' grid, ' + w + ' px: ' + r.cards + ' cards in ' + r.grids + ' grids, no figure cut' + (r.figs.length ? ' — ' + r.figs.length + ': ' + few(r.figs) : ''));
      await page.context().close();
    }
    /* ------------------------------------------------------------ Pulse */
    if (want('pulse')) {
      const page = await open(src);
      const r = await page.evaluate(async () => {
        const out = []; openSection('pulse');
        for (const cfg of ['as it opens', 'gate 1', 'every role', 'everything', 'everything, hero talents split']) for (const split of [false, true]) {
          T.cfg(cfg); if (split && state.merge) { state.merge = false; document.getElementById('merge').checked = false; buildControls(); render(); } else if (split) continue;
          await T.frame(); const t = document.getElementById('pulse'), wrap = t && t.parentElement, rows = t ? t.querySelectorAll('tbody tr').length : 0;
          if (!rows) continue;
          out.push({ view: cfg + (split ? ', hero talents split' : ''), rows, over: wrap.scrollWidth - wrap.clientWidth, lines: Math.max(...[...t.querySelectorAll('td.verd')].map(v => { const rg = document.createRange(); rg.selectNodeContents(v); return new Set([...rg.getClientRects()].map(x => Math.round(x.top))).size; })) });
        }
        return out;
      });
      const bad = r.filter(v => v.over > 0).map(v => v.view + ': the table is ' + v.over + ' px wider than its wrap');
      say(r.length ? !bad.length : null, tag + ' pulse: ' + (r.length ? r.length + ' boards, the table inside its wrap in each (a verdict on up to ' + Math.max(...r.map(v => v.lines)) + ' lines)' : 'no board with a row in the day\'s files') + (bad.length ? ' — ' + few(bad) : ''));
      await page.context().close();
    }
    /* ------------------------------------------------------------ tooltip over the Spec Frame; the frame itself */
    if (want('tip') || want('frame')) {
      const page = await open(src);
      if (want('tip')) {
        const r = await page.evaluate(async () => {
          T.cfg('as it opens'); openFrame(CHART_KEYS[0]); await T.wait(400);
          const fr = document.getElementById('frame').getBoundingClientRect(), rows = [...document.querySelectorAll('#chart .brow')];
          // the row nearest above the frame: its tooltip is clamped to the window's foot, where the frame is docked
          let row = null; for (const x of rows) { const b = x.getBoundingClientRect(); if (b.bottom < fr.top - 4 && b.top > T.foot()) row = x; }
          if (!row) return { none: 'no chart row stands clear above the frame' };
          const bar = row.querySelector('.bbar'), b = bar.getBoundingClientRect();
          bar.onmouseenter({ clientX: b.left + Math.min(40, b.width / 2), clientY: (b.top + b.bottom) / 2 }); await T.wait(TIP_DELAY + 150);
          const tip = document.getElementById('tip'), tr = tip.getBoundingClientRect();
          if (getComputedStyle(tip).display === 'none') return { none: 'the tooltip was not shown' };
          const l = Math.max(tr.left, fr.left), r = Math.min(tr.right, fr.right), t = Math.max(tr.top, fr.top), bt = Math.min(tr.bottom, fr.bottom);
          if (r - l < 4 || bt - t < 4) return { none: 'the tooltip (' + Math.round(tr.top) + ' to ' + Math.round(tr.bottom) + ') did not reach the frame (from ' + Math.round(fr.top) + ')' };
          const st = document.createElement('style'); st.textContent = '*{pointer-events:auto !important}'; document.head.appendChild(st);
          const s = document.elementsFromPoint((l + r) / 2, (t + bt) / 2); st.remove();
          const it = s.findIndex(e => e === tip || tip.contains(e)), ifr = s.findIndex(e => e.id === 'frame' || (e.closest && e.closest('#frame')));
          hideTip(); closeFrame();
          return { tipFirst: it >= 0 && (ifr < 0 || it < ifr), under: Math.round(bt - t), of: Math.round(tr.height), z: [getComputedStyle(tip).zIndex, getComputedStyle(document.getElementById('frame-pos')).zIndex] };
        });
        say(r.none ? null : r.tipFirst, tag + ' tip: ' + (r.none || ('the tooltip is drawn above the open Spec Frame where they share ' + r.under + ' of its ' + r.of + ' px (z-index ' + r.z[0] + ' over ' + r.z[1] + ')')));
      }
      if (want('frame')) {
        const r = await page.evaluate(async () => {
          const out = { frames: 0, comps: [], head: [], maxNeed: 0 };
          for (const cfg of ['as it opens', 'everything', 'everything, hero talents split', 'low minimum']) {
            T.cfg(cfg === 'low minimum' ? 'everything' : cfg);
            const cm = document.getElementById('compmin'), keep = cm.value;
            if (cfg === 'low minimum') { cm.value = cm.min || 1; cm.oninput({ target: cm }); }
            if (/hero/.test(cfg)) { state.weeksA = new Set([0, 1, 2]); buildControls(); if (typeof refreshPeriodUIs === 'function') refreshPeriodUIs(); render(); if (ILVL.has) setGear(true); }
            for (const k of CHART_KEYS.slice(0, 40)) {
              openFrame(k); await T.frame(); if (document.getElementById('frame').hidden) continue; out.frames++;
              const at = cfg + ' / ' + document.getElementById('frame-name').textContent + ' ' + document.getElementById('frame-hero').textContent;
              const w = document.querySelector('#frame-blocks .fblock[data-block="comps"] div[style*="overflow"], #frame-blocks .fblock[data-block="comps"] .fwrap');
              if (w) { out.maxNeed = Math.max(out.maxNeed, w.scrollWidth - w.clientWidth); if (w.scrollWidth > w.clientWidth) out.comps.push(at + ': the mini comps table needs ' + w.scrollWidth + ' px in ' + w.clientWidth); }
              for (const id of ['frame-name', 'frame-hero', 'frame-char']) { const e = document.getElementById(id); if (!e || e.hidden || !e.textContent.trim()) continue;
                const rg = document.createRange(); rg.selectNodeContents(e); const lines = new Set([...rg.getClientRects()].filter(x => x.width > 0.5).map(x => Math.round(x.top))).size;
                if (lines > 1) out.head.push(at + ': #' + id + ' "' + e.textContent.trim() + '" on ' + lines + ' lines'); }
            }
            closeFrame(); if (state.gear) setGear(false);
            if (cfg === 'low minimum') { cm.value = keep; cm.oninput({ target: cm }); }
          }
          return out;
        });
        say(r.frames > 20 && !r.comps.length, tag + ' frame: ' + r.frames + ' frames opened, the mini comps table inside its block in each' + (r.comps.length ? ' — ' + r.comps.length + ': ' + few(r.comps) : ''));
        say(r.frames > 20 && !r.head.length, tag + ' frame: the name, the hero talent and the button on one line each' + (r.head.length ? ' — ' + r.head.length + ': ' + few(r.head) : ''));
      }
      await page.context().close();
    }
    /* ------------------------------------------------------------ "in K of Q" */
    if (want('jump')) for (const [w, h] of [[1920, 1080], [1380, 800]]) {
      const page = await open(src, w, h);
      const r = await page.evaluate(async () => {
        T.cfg('as it opens'); for (const id of ['comps', 'breakdown', 'pulse', 'trajectory']) openSection(id); await T.frame();
        const link = document.querySelector('#tbl .complink'); if (!link) return { none: 'no "in K of Q" link in the Data Table' };
        link.click();
        let last = -1, still = 0; for (let i = 0; i < 80 && still < 6; i++) { await T.wait(60); if (Math.abs(scrollY - last) < 0.5) still++; else still = 0; last = scrollY; }
        const sec = document.querySelector('.sec[data-sec="comps"]').getBoundingClientRect(), strip = document.getElementById('strip').getBoundingClientRect();
        return { top: +sec.top.toFixed(1), foot: +strip.bottom.toFixed(1), y: Math.round(scrollY) };
      });
      say(r.none ? null : r.top >= r.foot - 0.5 && r.top <= r.foot + 40, tag + ' jump, ' + w + 'x' + h + ': ' + (r.none || ('after the click Top Comps\' title stands at ' + r.top + ' px, the sticky bars end at ' + r.foot)));
      await page.context().close();
    }
    /* ------------------------------------------------------------ Character screen: Talents and the lean ranking */
    if (want('talents')) {
      const page = await open(src);
      const r = await page.evaluate(async () => {
        const o = { specs: 0, pairs: 0, downs: 0, covered: [], rails: 0, twoDigit: 0, overrun: [], base: null, none: null };
        T.cfg('everything');
        for (const k of CHART_KEYS) {
          if (!state.screen) { state.frameKey = k; enterScreen(); } else setScreenSpec(k);
          for (let i = 0; i < 300 && !(BUILDSC || buildsDead); i++) await T.wait(100);
          if (buildsDead) { o.none = 'the builds file is missing'; break; }
          screenTab = 'tal'; renderScreen();
          for (let i = 0; i < 100 && !TALDOC; i++) await T.wait(100);
          if (!document.querySelector('#cs-trees') || typeof __csBldS === 'undefined' || !__csBldS || __csBldS.length < 2) continue;
          o.specs++; const n = Math.min(__csBldS.length, 8);
          for (let lit = 1; lit < n; lit++) {
            screenBaseS = __csBldS[0]; screenBuild = lit; renderScreen(); await T.frame(); o.pairs++;
            const at = T.spec(k);
            for (const nd of document.querySelectorAll('#cs-trees .ttn.dd.drk')) { const p = nd.querySelector('.ttr'), c = nd.querySelector('.ttb'); if (!p || !c) continue; o.downs++;
              const rg = document.createRange(); rg.selectNodeContents(p); const tr = rg.getBoundingClientRect(), cr = c.getBoundingClientRect();
              const iw = Math.min(tr.right, cr.right) - Math.max(tr.left, cr.left), ih = Math.min(tr.bottom, cr.bottom) - Math.max(tr.top, cr.top);
              if (iw > 0.3 && ih > 0.3) o.covered.push(at + ', Build 1 against Build ' + (lit + 1) + ': "' + p.textContent + '" has ' + iw.toFixed(1) + ' px under its node\'s chip'); }
            const rl = document.querySelector('#cs-changes .crail'), more = document.querySelector('#cs-changes .cmore');
            if (rl) { o.rails++; if (more && !more.hidden && /^\+\d\d/.test(more.textContent)) o.twoDigit++;
              if (rl.scrollWidth > rl.clientWidth) o.overrun.push(at + ', Build 1 against Build ' + (lit + 1) + ': the cards need ' + rl.scrollWidth + ' px of a rail of ' + rl.clientWidth + ' beside "' + (more ? more.textContent : '') + '"'); }
            if (!o.base) { const chip = document.querySelector('#cs-bldchips .bldchip.base'), word = chip && chip.querySelector('.dcnt.dsame'), btn = chip && chip.querySelector('.pbtn');
              if (chip && btn) o.base = { word: word ? +T.ink(word, chip).toFixed(2) : null, rest: +T.ink(btn, chip).toFixed(2) }; }
          }
          if (o.downs >= 12 && o.twoDigit >= 3 && o.specs >= 6) break;
        }
        return o;
      });
      if (r.none || !r.pairs) say(null, tag + ' talents: ' + (r.none || 'no spec lists two builds with a tree'));
      else {
        say(r.downs ? !r.covered.length : null, tag + ' talents: ' + r.pairs + ' build pairs of ' + r.specs + ' specs, ' + r.downs + ' rank-down pips' + (r.downs ? ', none under its node\'s chip' : ': none met in the day\'s files') + (r.covered.length ? ' — ' + r.covered.length + ': ' + few(r.covered) : ''));
        say(!r.overrun.length, tag + ' talents: ' + r.rails + ' change strips (' + r.twoDigit + ' with a count of two digits), the cards inside the rail in each' + (r.overrun.length ? ' — ' + r.overrun.length + ': ' + few(r.overrun) : ''));
        // the pointer on "unpin": the real mouse, then the button's ink against what is painted under it
        const btn = page.locator('#cs-bldchips .bldchip.base .pbtn').first();
        if (r.base && await btn.count()) {
          await btn.scrollIntoViewIfNeeded(); await btn.hover(); await page.waitForTimeout(300);
          const hov = await page.evaluate(() => { const b = document.querySelector('#cs-bldchips .bldchip.base .pbtn'), chip = b.closest('.bldchip'), own = T.rgb(getComputedStyle(b).backgroundColor);
            return +((own && (own.length < 4 || own[3] > 0.5)) ? T.contrast(T.rgb(getComputedStyle(b).color), own) : T.ink(b, chip)).toFixed(2); });
          await page.mouse.move(5, 400);
          say(r.base.word >= 3 && r.base.rest >= 3 && hov >= 3, tag + ' talents: the base chip reads "base" at ' + r.base.word + ':1 and "unpin" at ' + r.base.rest + ':1, ' + hov + ':1 under the pointer (3:1 or more each)');
        } else say(null, tag + ' talents: no base chip was drawn');
      }
      await page.context().close();
    }
    if (want('lean')) {
      const page = await open(src);
      const r = await page.evaluate(async () => {
        const o = { rankings: 0, bare: 0, bad: [], none: null };
        T.cfg('the four lowest keys');
        for (const k of CHART_KEYS) {
          if (!state.screen) { state.frameKey = k; enterScreen(); } else setScreenSpec(k);
          for (let i = 0; i < 300 && !(BUILDSC || buildsDead); i++) await T.wait(100);
          if (buildsDead) { o.none = 'the builds file is missing'; break; }
          for (const P of [0, 15, 30, 50, 70, 85, 99]) {
            state.pctl = P; screenTab = 'gear'; screenFold = null; gearMode = 'lean'; renderScreen();
            if (gearMode !== 'lean' || !document.querySelector('table.cs-lean')) continue;
            o.rankings++;
            for (const g of document.querySelectorAll('table.cs-lean td.lit > span.gico')) { o.bare++;
              const td = g.parentElement, nm = td.querySelector('.lnm'), ph = g.querySelector('.gph'), gr = g.getBoundingClientRect();
              const r1 = document.createRange(); r1.selectNodeContents(ph); const pr = r1.getBoundingClientRect(), r2 = document.createRange(); r2.selectNodeContents(nm); const nr = r2.getBoundingClientRect();
              const over = Math.min(pr.right, nr.right) - Math.max(pr.left, nr.left);
              if (gr.width < 18 || over > 0.3) o.bad.push(T.spec(k) + ' at p' + P + ', ' + td.parentElement.children[0].textContent + ': a tile ' + gr.width.toFixed(0) + ' px wide, its dash ' + over.toFixed(1) + ' px into "' + nm.textContent + '"'); }
          }
          if (o.bare >= 6) break;
        }
        setPctl(50);
        return o;
      });
      say(r.none || !r.rankings || !r.bare ? null : !r.bad.length, tag + ' lean: ' + (r.none || (!r.rankings ? 'this source draws no Upgrade lean ranking' : !r.bare ? r.rankings + ' rankings drawn under the four lowest keys, none with a row that has no top piece' : r.rankings + ' rankings, ' + r.bare + ' rows with no top piece, each tile a tile and clear of its name'))
        + (r.bad.length ? ' — ' + r.bad.length + ': ' + few(r.bad) : ''));
      await page.context().close();
    }
  }
  if (errs.length) { fails++; console.log('FAIL  page errors: ' + JSON.stringify(errs.slice(0, 6))); }
  console.log((fails ? 'FAIL ' : 'PASS ') + held + ' held, ' + fails + ' failed, ' + unjudged + ' not judged (nothing to judge in the day\'s files)');
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
