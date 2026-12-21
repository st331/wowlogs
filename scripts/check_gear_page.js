// check_gear_page.js: the Gear tab's split by item level, spec by spec, in a real browser.
//
//   node scripts/check_gear_page.js <site URL>
//   node scripts/check_gear_page.js https://st331.github.io/wowlogs
//
// Owner, 2026-12-06: "for the items like weapons, break out 334 vs 341 vs 344 versions into separate
// weapons/trinkets/armor etc. cluster 344s with other 344s, 341s with 341s, etc."
//
// It reads builds.json.gz from the same site ITSELF and decodes it here (items, levels, vocabulary), so what the
// page prints is held against the file and not against the page's own decoder. Only the lens window (which
// gear-known parses are in view) is taken from the page. For every spec on the ladder under each role, at
// 1920x1080, on the Character screen's Gear tab in Share mode:
//   * every slot tile: the item, its level, its count and its share are the slot's most-worn (item, level)
//     among the items the slot's fold-out lists (the count, then the higher level, then the lower vocabulary
//     value);
//   * the two pooled trinket tiles and the two pooled ring tiles: the most-worn variant over both sockets
//     among the items the pooled fold-out lists (the same piece in both sockets once), then the most-worn
//     variant of ANOTHER item (another item id: never the first tile's item at another level or under another
//     embellishment); "with #1" is the rows wearing both, each at the level its tile shows; with one listed
//     item the second tile names none; and, read off the two icons, the two tiles are never one item;
//   * the fold-outs of the main hand, the chest, the trinkets and the rings, as they open (sorted on Level):
//     one head row per level worn in the slot, the higher level first, carrying the rows that wear any piece
//     at that level; under it exactly the variants of the ten most-worn items at that level, the most worn
//     first, each with its level, count and share; "more listed" and "other / none" as the item counts give
//     them, set off from the last cluster;
//   * the sort: a click on Share gives one list with no head row, in the order of the share; a click on Level
//     brings the clusters back, a second one turns them round;
//   * the lean reading (owner, 2026-12-13: asked "Should Upgrade lean also split by level?", "yes"), which every
//     spec with a doll has when the file ships levels and a baseline for one of its slots: the tiles are Share's
//     tiles (the item, its level, its count, its share, "with #1"; name, meta line and icon at the same place
//     in the tile, to a hundredth of a pixel) with a tint; every row of the ranking is the
//     players of the window wearing a piece above the slot's baseline (the file's ibase; for the rings and for
//     the trinkets one line, the higher of the two sockets', and a player counted once) of those wearing a piece
//     of known level there, the share, the baseline in the hover, the top piece the tile's; a tile's tint is its
//     row's share over the largest; the same four fold-outs are Share's tables by level, row for row, with every
//     level above the baseline marked and the baseline marked, on the head rows, and on every row once the table
//     is sorted into one list (a wash on a level above, a dot before the baseline, never a rule); five cells a
//     row, so no per-item lean column; a row without a baseline prints a dash and its wearers alone, last;
//   * on a file without levels the lean reading (where the spec has it) is the item reading: no level printed, a
//     tile's count the item's, the four fold-outs the item table with its two fixed columns;
//   * the By-pair reading of the trinkets and of the rings counts items: each pair is listed once, with the
//     players wearing exactly those two; on a file with levels and on one without;
//   * the layout: no figure on a tile's meta line is cut to an ellipsis; an open fold-out's column heads are
//     on the screen below the top bar, and a sort click does not move the page.
// All of it twice: at the lens the page opens with, and with everything kept, every key level and all completed
// runs, where slots have more than ten listed items and the cap and the "more listed" row are really met.
// And, once: the page raised no error or warning. Needs Playwright with Chromium; not part of the test loop.
// Exit status 0 = every check passed, 3 = every check passed on a site whose builds.json.gz carries no item
// levels: the page must then print none and draw the item tables, and tiles and fold-outs are held against the
// item counts. The pooled sockets are named HERE (rings 10 and 11, trinkets 12 and 13), not taken from the page.
// A spec with ten gear-known parses or more must have its doll. CHROMIUM_ARGS replaces the browser's launch
// arguments. CHECK_SRC=<source> opens the page on that source (?src=<source>; "ptr" is the public test realm) and
// reads that source's own builds.json.gz, <site URL>/<source>/builds.json.gz; unset, the page and the file are live's.
// The Character screen's two floors are the source's, written here as the page's table of sources has them (FLOORS:
// 10 gear-known parses for a doll and 3 wearers for a listed item on live, 1 and 1 on the test realm), and the page is
// held to them. On another source than live what does not apply is SKIPPED, counted and printed, never silent: a
// spec whose lens window holds no parse (the screen draws its band and no tab), and, on a file with levels, the
// ten-item cap when no slot of the source's windows lists more than ten items (a payload of a few hundred runs).
const { chromium } = require('playwright');
const zlib = require('zlib');

const SITE = (process.argv[2] || '').replace(/\/+$/, '');
if (!SITE) { console.error('usage: node scripts/check_gear_page.js <site URL>'); process.exit(2); }
const SRC = process.env.CHECK_SRC || '', SRC_QS = SRC ? 'src=' + encodeURIComponent(SRC) + '&' : '', SRC_DIR = SRC ? SRC + '/' : '';
const fmt = n => n.toLocaleString('en-US');
let failures = 0;
const fail = (where, what) => { failures++; if (failures <= 40) console.log('FAIL ' + where + ': ' + what); };
const FLOORS = { '': { thin: 10, entry: 3 }, ptr: { thin: 1, entry: 1 } };
const { thin: THIN, entry: ENTRY_MIN } = FLOORS[SRC] || FLOORS[''];
// where a share prints its n beside it (the test realm, at its floors of 1: #27); live prints the n it always printed
const SHARE_N = { '': false, ptr: true }[SRC] || false;
const POOLS = { ring: [10, 11], trk: [12, 13] };        // the game's slots; the page's own table is held against this

async function getGz(page, name) {
  const b64 = await page.evaluate(async (u) => {
    const r = await fetch(u, { cache: 'no-store' });
    if (!r.ok) return null;
    const a = new Uint8Array(await r.arrayBuffer());
    let s = ''; for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768));
    return btoa(s);
  }, SITE + '/' + name + '?cb=' + Date.now());
  return b64 == null ? null : Buffer.from(b64, 'base64');
}

const readTiles = () => [...document.querySelectorAll('#cs-doll .gtile')].map(t => ({
  cut: [...t.querySelectorAll('.gmeta > *')].filter(x => x.scrollWidth > x.clientWidth + 1 || x.getBoundingClientRect().right > t.getBoundingClientRect().right + 1 || x.getBoundingClientRect().left < t.getBoundingClientRect().left - 1).map(x => x.textContent),
  fold: t.dataset.fold, id: (((t.querySelector('a.whico') || { getAttribute: () => '' }).getAttribute('href') || '').match(/item=(\d+)/) || [])[1] || null,
  lean: t.classList.contains('lean'), leanx: t.classList.contains('leanx'), tint: t.style.getPropertyValue('--t'),
  name: (t.querySelector('.gn') || {}).textContent || '', lv: (t.querySelector('.glv') || {}).textContent || null,
  share: ((t.querySelector('.gmeta b') || {}).textContent || '').trim(),
  n: (((t.querySelector('.gmeta i') || {}).textContent || '').match(/n=([\d,]+)/) || [])[1] || null,
  with1: ((t.textContent.match(/with #1 (\d+)%/) || [])[1]) || null, slab: (t.querySelector('.gslab') || {}).textContent || '',
  // the n beside "with #1" and beside a slot tile's "other" share, where one is printed
  with1n: ((t.textContent.match(/with #1 \d+%(?: n=([\d,]+))?/) || [])[1]) || null,
  other: (t.textContent.match(/other (\d+%)(?: n=([\d,]+))?/) || []).slice(1, 3).map(x => x || null),
  pos: ['.gn', '.gmeta', 'a.whico'].map(s => { const e = t.querySelector(s); if (!e) return '-'; const a = e.getBoundingClientRect(), b = t.getBoundingClientRect();
    return [a.left - b.left, a.top - b.top, a.width].map(x => x.toFixed(2)).join(','); }).join(' | ') }));
// a fold-out row by level: icon | item | level | share | n
const readFold = () => {
  const t = document.querySelector('#cs-fold table.cs-fold');
  const th = t ? [...t.querySelectorAll('thead th')].map(h => ({ c: h.dataset.c || null, sorted: h.classList.contains('sorted'), desc: h.classList.contains('desc') })) : [];
  const rows = t ? [...t.querySelectorAll('tbody tr')].map(tr => ({
    head: tr.classList.contains('flv'), res: tr.classList.contains('fres'), lv: tr.classList.contains('flv') ? tr.dataset.lv : null,
    name: ((tr.querySelector('.fnm') || {}).textContent || '').trim(), cells: tr.children.length,
    level: ((tr.children[2] || {}).textContent || '').trim(), share: ((tr.children[3] || {}).textContent || '').trim(), n: ((tr.children[4] || {}).textContent || '').trim() })) : [];
  const hr = t ? t.querySelector('thead tr').getBoundingClientRect() : null, bar = document.querySelector('#lensbar');
  return { th, rows, sid: t ? t.dataset.sid : null, headTop: hr ? hr.top : null, headBottom: hr ? hr.bottom : null,
    barBottom: bar ? bar.getBoundingClientRect().bottom : 0, vh: innerHeight, scrollY: window.scrollY };
};

const readRanking = () => { const t = document.querySelector('table.cs-lean'); if (!t) return null;
  return { th: [...t.querySelectorAll('thead th')].map(h => h.dataset.c || null),
    rows: [...t.querySelectorAll('tbody tr')].map(tr => ({ slot: tr.children[0].textContent.trim(), title: tr.children[0].title || '', top: ((tr.querySelector('.lnm') || {}).textContent || '').trim(),
      lean: tr.children[2].textContent.trim(), n: tr.children[3].textContent.trim() })),
    head: (document.querySelector('.sec[data-cssec="geargrid"] .s') || {}).textContent || '' }; };
const readMarks = () => [...document.querySelectorAll('#cs-fold table.cs-fold tbody tr')].map(tr => { const c = tr.querySelector('td.flvl');
  return { head: tr.classList.contains('flv'), res: /more listed|other \/ none/.test(tr.textContent), lv: c ? c.textContent.trim() : null,
    mark: !c ? '' : (c.classList.contains('up') ? 'up' : '') + (c.classList.contains('base') ? 'base' : ''), title: c ? c.title : '',
    paint: !!c && getComputedStyle(c).backgroundImage !== 'none',
    rule: !!c && (getComputedStyle(c).boxShadow !== 'none' || getComputedStyle(c).borderBottomWidth !== '0px' || getComputedStyle(c).textDecorationLine !== 'none'),
    dot: !!c && (b => b.content !== 'none' && b.backgroundColor !== 'rgba(0, 0, 0, 0)' && b.display !== 'none' && b.visibility === 'visible' && b.opacity !== '0'
      && parseFloat(b.width) > 0 && parseFloat(b.height) > 0)(getComputedStyle(c, '::before')) }; });
const SLOT_LABEL = { 0: 'Head', 1: 'Neck', 2: 'Shoulder', 4: 'Chest', 5: 'Waist', 6: 'Legs', 7: 'Feet', 8: 'Wrist', 9: 'Hands', 14: 'Back', 15: 'Main hand', 16: 'Off hand' };
const POOL_LABEL = { ring: 'Rings', trk: 'Trinkets' };
const readFoldAny = () => {
  const t = document.querySelector('#cs-fold table.cs-fold');
  if (!t) return null;
  return { sid: t.dataset.sid, pair: t.classList.contains('pair'), th: [...t.querySelectorAll('thead th')].map(h => h.dataset.c || null),
    heads: t.querySelectorAll('tbody tr.flv').length,
    rows: [...t.querySelectorAll('tbody tr')].map(tr => ({ name: ((tr.querySelector('.fnm') || {}).textContent || '').trim(),
      names: [...tr.querySelectorAll('.fnm')].map(x => x.textContent.trim()), sub: ((tr.querySelector('.fsub') || {}).textContent || '').trim(),
      ids: [...tr.querySelectorAll('a.whico')].map(a => (a.getAttribute('href').match(/item=(\d+)/) || [])[1] || null),
      n: [...tr.children].map(td => td.textContent.trim()).find(x => /^n=/.test(x)) || '' })) };
};

(async () => {
  const args = process.env.CHROMIUM_ARGS ? process.env.CHROMIUM_ARGS.split(' ') : ['--no-sandbox'];
  const browser = await chromium.launch({ args });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errs = [];
  page.on('pageerror', e => errs.push('page error: ' + String(e.message || e).slice(0, 200)));
  page.on('console', m => { if (m.type() === 'warning') errs.push('console warning: ' + m.text().slice(0, 200)); });
  await page.goto(SITE + '/index.html?' + SRC_QS + 'cb=' + Date.now(), { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelectorAll('#tbl tbody tr').length > 0, null, { timeout: 180000 });

  const buf = await getGz(page, SRC_DIR + 'builds.json.gz');
  if (!buf) { console.log('the site has no builds.json.gz'); await browser.close(); process.exit(1); }
  const F = JSON.parse(zlib.gunzipSync(buf).toString('utf8'));
  const N = F.n, dec = b => Buffer.from(b, 'base64');
  const map = new Int32Array(N).fill(-1);
  if (F.enc === 'sparse') { const ib = dec(F.idx); for (let k = 0; k * 4 < ib.length; k++) map[ib.readUInt32LE(k * 4)] = k; } else for (let k = 0; k < N; k++) map[k] = k;
  const it = F.cols.it.map(dec), il = F.cols.il ? F.cols.il.map(dec) : null, lv = F.lv || null;
  const itV = (si, i) => map[i] < 0 ? 0 : it[si][map[i]], ilV = (si, i) => (map[i] < 0 || !il) ? 0 : il[si][map[i]];
  const lvOf = l => (l > 0 && lv && lv[l - 1]) || null;
  console.log('builds.json.gz: ' + fmt(N) + ' rows, ' + F.slots.length + ' slots, ' + (il ? lv.length + ' item levels (' + lv[0] + ' to ' + lv[lv.length - 1] + ')' : 'NO item levels'));

  const enter = async role => {
    await page.evaluate(r => { if (state.screen) exitScreen(); state.role = new Set([r]); render(); }, role);
    await page.waitForTimeout(700);
    if (!(await page.locator('#chart .brow').count())) return false;
    await page.locator('#chart .brow').first().click();
    await page.waitForSelector('#frame-char', { timeout: 20000 });
    await page.locator('#frame-char').click();
    // another source: the first spec's window may hold no parse, and its screen then has a band and no tab
    await page.waitForSelector(SRC ? '#cs-band' : '#cs-tabs', { timeout: 60000 });
    await page.waitForFunction(() => BUILDSC || buildsDead, null, { timeout: 60000 });
    if (SRC && !(await page.locator('#cs-tabs').count())) {
      const n = await page.locator('#cs-ladder .cschip').count();
      for (let c = 0; c < n && !(await page.locator('#cs-tabs').count()); c++) { await page.locator('#cs-ladder .cschip').nth(c).click(); await page.waitForTimeout(200); }
      if (!(await page.locator('#cs-tabs').count())) return true;      // no spec of the role has a window: each is counted below
    }
    await page.locator('#cs-tabs button[data-t="gear"]').click();
    await page.waitForTimeout(300);
    return true;
  };
  // the page's floors are the source's (FLOORS above)
  const floors = await page.evaluate(() => [CS_THIN, CS_ENTRY_MIN]);
  if (floors[0] !== THIN || floors[1] !== ENTRY_MIN) fail('floors', 'the page draws a doll from ' + floors[0] + ' gear-known parses and lists an item from ' + floors[1] + ' wearers; the source\'s are ' + THIN + ' and ' + ENTRY_MIN);
  let noWindow = 0; const noWindowSpecs = [];
  const nameOf = e => (e && e.n != null) ? e.n : 'unnamed item';
  const pct0 = (n, t) => (100 * n / t).toFixed(0) + '%', pct1 = (n, t) => (100 * n / t).toFixed(1) + '%';
  const lvKey = x => x == null ? null : x;
  let leanSorts = 0, leanRows = 0, leanMarks = 0, leanFolds = 0, leanFlat = 0, noBase = 0, twoBase = 0, tilePos = 0; let with1Checked = 0, otherChecked = 0, unlisted = 0; let specs = 0, tilesChecked = 0, foldRows = 0, leanSeen = 0, capTies = 0, sortsChecked = 0, emptyHeads = 0, skipped = 0, noSecond = 0, moreRows = 0, itemRows = 0, pairRows = 0; const samples = [];
  const LENSES = [['the lens the page opens with', null], ['everything kept, every key level, all completed', async () => {
    await page.evaluate(() => { if (state.screen) exitScreen(); });
    await page.locator('#presetA .chip', { hasText: 'Everything kept' }).first().click();
    await page.locator('button[data-t="0"]').first().click();
    await page.evaluate(() => { for (const [id, edge] of [['klo', 'min'], ['khi', 'max']]) { const e = document.getElementById(id); e.value = e[edge]; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); } });
    await page.waitForTimeout(600);
  }]];
  for (const [lensName, widen] of LENSES) {
  if (widen) await widen();
  const at0 = { specs, tilesChecked, foldRows, moreRows };
  for (const role of ['DPS', 'Healer', 'Tank']) {
    if (!(await enter(role))) { console.log(role + ': no spec on the ladder'); continue; }
    const nchips = await page.locator('#cs-ladder .cschip').count();
    for (let c = 0; c < nchips; c++) {
      await page.locator('#cs-ladder .cschip').nth(c).click(); await page.waitForTimeout(300);
      if (await page.locator('#cs-gearmode button[data-gm="share"]').count()) { await page.locator('#cs-gearmode button[data-gm="share"]').click(); await page.waitForTimeout(150); }
      const st = await page.evaluate(() => { const ctx = frameCtx(), d = screenData(ctx); return { idx: d.gearIdx, sk: ctx.cls + '|' + ctx.spec, pool: CS_POOL_SLOTS, levels: !!(BUILDSC && BUILDSC.il) }; });
      const where = st.sk + ' (' + role + (widen ? ', wide lens' : '') + ')';
      const V = (F.specs[st.sk] || {}).items || [];
      const total = st.idx.length || 1;
      if (SRC && !(await page.locator('#cs-tabs').count()) && !(await page.evaluate(() => screenData(frameCtx()).win.length))) {
        noWindow++; noWindowSpecs.push(where); continue;                   // no parse in the lens window: no tab, no doll to read
      }
      if (!(await page.locator('#cs-doll').count())) {                    // a spec too thin for the doll: under the floor of gear-known parses
        if (st.idx.length >= THIN && V.length) fail(where, st.idx.length + ' gear-known parses and no doll');
        continue;
      }
      if (JSON.stringify(st.pool) !== JSON.stringify(POOLS)) fail(where, 'the page pools the sockets ' + JSON.stringify(st.pool) + ', the game\'s are ' + JSON.stringify(POOLS));
      st.pool = POOLS;
      specs++;
      if (st.levels !== !!il) fail(where, 'the file ' + (il ? 'ships' : 'does not ship') + ' item levels and the page ' + (st.levels ? 'reads' : 'does not read') + ' them');
      const tiles = await page.evaluate(readTiles);
      // ---- recomputed here, from the file
      const slotModel = si => {
        const Vs = V[si] || [], cnt = new Map(), icnt = new Map(), lvT = new Map();
        for (const i of st.idx) {
          const v = itV(si, i), l = ilV(si, i);
          if (v > 0) { const k = v * 256 + l; cnt.set(k, (cnt.get(k) || 0) + 1); icnt.set(v, (icnt.get(v) || 0) + 1); }
          if (l > 0 || v > 0) { const x = lvKey(lvOf(l)); lvT.set(x, (lvT.get(x) || 0) + 1); }
        }
        const items = [...icnt.entries()].filter(([v, n]) => n >= ENTRY_MIN && Vs[v - 1]).sort((a, b) => b[1] - a[1]);
        const tie = items.length > 10 && items[10][1] === items[9][1];      // a tie at the cap: which ten are listed is the page's own order
        const top = new Set(items.slice(0, 10).map(x => x[0]));
        let listedN = 0; for (const [, n] of items) listedN += n;
        return { Vs, cnt, icnt, lvT, items, top, tie, more: Math.max(0, items.length - 10), moreN: items.slice(10).reduce((a, x) => a + x[1], 0), other: st.idx.length - listedN };
      };
      const winner = (cnt, Vs, only) => { let b = null; for (const [k, n] of cnt) { if (!Vs[(k >> 8) - 1] || (only && !only.has(k >> 8))) continue; const l = lvOf(k & 255) || 0; if (!b || n > b.n || (n === b.n && (l > b.l || (l === b.l && k < b.k)))) b = { k, n, l }; } return b; };
      const poolModel = (ida, idb) => {
        const sa = F.slots.indexOf(ida), sb = F.slots.indexOf(idb), Va = V[sa] || [], Vb = V[sb] || [];
        const ik = e => (e && e.id != null) ? e.id + '|' + (e.emb == null ? '' : e.emb) : null;
        const cnt = new Map(), icnt = new Map(), rep = new Map(), irep = new Map(), meta = new Map(), lvT = new Map(), rows = [];
        const slot = (m, k) => m.get(k) || (m.set(k, { eA: null, eB: null, cA: 0, cB: 0 }), m.get(k));
        for (const i of st.idx) {
          const va = itV(sa, i), vb = itV(sb, i), la = ilV(sa, i), lb = ilV(sb, i);
          const ea = va > 0 ? (Va[va - 1] || null) : null, eb = vb > 0 ? (Vb[vb - 1] || null) : null;
          const ia = ik(ea), ib = ik(eb), ka = ia === null ? null : ia + '|' + la, kb = ib === null ? null : ib + '|' + lb;
          const ks = [...new Set([ka, kb].filter(x => x !== null))], is = [...new Set([ia, ib].filter(x => x !== null))];
          for (const k of ks) cnt.set(k, (cnt.get(k) || 0) + 1);
          for (const k of is) icnt.set(k, (icnt.get(k) || 0) + 1);
          if (ka) { const o = slot(rep, ka); if (!o.eA) o.eA = ea; o.cA++; meta.set(ka, { lv: lvOf(la), ik: ia }); const q = slot(irep, ia); if (!q.eA) q.eA = ea; q.cA++; }
          if (kb) { const o = slot(rep, kb); if (!o.eB) o.eB = eb; o.cB++; meta.set(kb, { lv: lvOf(lb), ik: ib }); const q = slot(irep, ib); if (!q.eB) q.eB = eb; q.cB++; }
          const xs = new Set(); if (va > 0 || la > 0) xs.add(lvKey(lvOf(la))); if (vb > 0 || lb > 0) xs.add(lvKey(lvOf(lb)));
          for (const x of xs) lvT.set(x, (lvT.get(x) || 0) + 1);
          rows.push({ ks, is, raw: ka === null || kb === null });
        }
        const entOf = (m, k) => { const o = m.get(k); return (o.cB > o.cA && o.eB) ? o.eB : (o.eA || o.eB); };
        const by = (a, b) => b.n - a.n || ((b.lv || 0) - (a.lv || 0)) || (((b.e && b.e.ilvl) || 0) - ((a.e && a.e.ilvl) || 0)) || (a.k < b.k ? -1 : a.k > b.k ? 1 : 0);
        const items = [...icnt.entries()].filter(([, n]) => n >= ENTRY_MIN).map(([k, n]) => ({ k, n, e: entOf(irep, k) })).sort(by);
        const top = new Set(items.slice(0, 10).map(x => x.k));
        const vars = [...cnt.entries()].map(([k, n]) => ({ k, n, e: entOf(rep, k), ...meta.get(k) })).sort(by);
        const listed = vars.filter(x => top.has(x.ik));
        const ranked = listed.length ? listed : vars.filter(x => (icnt.get(x.ik) || 0) >= ENTRY_MIN);
        // the residual rows, as the item model has them: a row with an unlisted or empty socket, else one with an item past the ten
        const above = new Set(items.map(x => x.k)); let other = 0, tailRows = 0; const tailSeen = new Set();
        for (const r of rows) { if (r.raw) { other++; continue; } let un = false, tl = false; for (const k of r.is) { if (top.has(k)) continue; if (above.has(k)) { tl = true; tailSeen.add(k); } else un = true; } if (un) other++; else if (tl) tailRows++; }
        // exactly this pair of items in the two sockets, by item id (an embellished and a plain copy are one id)
        const pairs = new Map();
        for (const i of st.idx) { const va = itV(sa, i), vb = itV(sb, i), ea = va > 0 ? Va[va - 1] : null, eb = vb > 0 ? Vb[vb - 1] : null;
          if (ea && eb && ea.id != null && eb.id != null) { const k = [String(ea.id), String(eb.id)].sort().join('+'); pairs.set(k, (pairs.get(k) || 0) + 1); } }
        // the two tiles: the first entry, then the first after it that is another item id
        const idOf = x => (x && x.e && x.e.id != null) ? String(x.e.id) : null;
        const two = l => { const a = l[0] || null; return [a, a ? (l.find(y => y !== a && idOf(y) !== idOf(a)) || null) : null]; };
        return { cnt, icnt, lvT, rows, items, top, listed, ranked, tiles: two(ranked), itemTiles: two(items), other, tailRows, tailItems: tailSeen.size, pairs };
      };
      // ---- By pair counts items: each pair once, with the players wearing exactly those two. Read on a pooled fold-out
      // open on its By-item reading, by level and in the item table alike: a file without levels has only the item table
      const pairFold = async (fid, kind) => {
        if (!(kind === 'pool' && await page.locator('#cs-poolview button[data-pv="pair"]').count())) return;
        await page.locator('#cs-poolview button[data-pv="pair"]').click(); await page.waitForTimeout(150);
        const pf = await page.evaluate(readFoldAny), pm = poolModel(st.pool[fid][0], st.pool[fid][1]);
        if (!pf || !pf.pair || pf.sid !== 'cs:pair' || pf.th.includes('level') || pf.heads) fail(where, fid + ', By pair: not the pair table, or a level in it');
        else {
          const seenPair = new Set(), sum = new Map();
          for (const r of pf.rows) {
            if (r.ids.length !== 2 || r.ids.some(x => !x)) continue;
            pairRows++;
            const k = r.ids.slice().sort().join('+'), full = k + '|' + r.names.join('+') + '|' + r.sub;
            if (seenPair.has(full)) fail(where, fid + ', By pair: ' + r.names.join(' + ') + ' is listed twice');
            seenPair.add(full); sum.set(k, (sum.get(k) || 0) + +r.n.replace(/[^\d]/g, ''));
          }
          for (const [k, n] of sum) if (n > (pm.pairs.get(k) || 0)) fail(where, fid + ', By pair: the pair ' + k + ' reads n=' + n + ', the file has ' + (pm.pairs.get(k) || 0) + ' wearing exactly those two');
          const one = pf.rows.find(r => r.ids.length === 2 && !r.sub && [...sum.keys()].filter(k => k === r.ids.slice().sort().join('+')).length === 1 && pf.rows.filter(q => q.ids.slice().sort().join('+') === r.ids.slice().sort().join('+')).length === 1);
          if (one && +one.n.replace(/[^\d]/g, '') !== (pm.pairs.get(one.ids.slice().sort().join('+')) || 0)) fail(where, fid + ', By pair: ' + one.names.join(' + ') + ' reads ' + one.n + ', the file has ' + (pm.pairs.get(one.ids.slice().sort().join('+')) || 0));
        }
        await page.locator('#cs-poolview button[data-pv="each"]').click(); await page.waitForTimeout(120);
      };
      // ---- the item table: what a fold-out reads when nothing is split by level (the lean reading; a file without levels)
      const itemFold = async (fid, kind, mode) => {
        const tl = page.locator('#cs-doll .gtile[data-fold="' + fid + '"]').first();
        if (!(await tl.count())) return;
        await tl.click(); await page.waitForTimeout(200);
        if (!(await page.locator('#cs-fold').count())) { await tl.click(); await page.waitForTimeout(200); }
        if (kind === 'pool' && await page.locator('#cs-poolview button[data-pv="each"]').count()) { await page.locator('#cs-poolview button[data-pv="each"]').click(); await page.waitForTimeout(150); }
        const fo = await page.evaluate(readFoldAny);
        if (!fo) { fail(where, mode + ', ' + fid + ': no fold-out'); return; }
        if (fo.th.includes('level') || fo.heads || fo.sid !== 'cs:fold') fail(where, mode + ', ' + fid + ': the item table has a Level column, a level head or the other table\'s sort (' + fo.sid + ')');
        if ((mode === 'lean reading') !== (fo.th.includes('lean') && fo.th.includes('field'))) fail(where, mode + ', ' + fid + ': the item table\'s two fixed lean columns are ' + (mode === 'lean reading' ? 'missing' : 'printed outside the lean reading') + ' (' + JSON.stringify(fo.th) + ')');
        let want, tie;
        if (kind === 'slot') { const m = slotModel(+fid.slice(1)); tie = m.tie; want = m.items.slice(0, 10).map(([v, n]) => nameOf(m.Vs[v - 1]) + '|n=' + fmt(n)); }
        else { const m = poolModel(st.pool[fid][0], st.pool[fid][1]); tie = m.items.length > 10 && m.items[10].n === m.items[9].n; want = m.items.slice(0, 10).map(x => nameOf(x.e) + '|n=' + fmt(x.n)); }
        const got = fo.rows.filter(r => !/more listed|other \/ none/.test(r.name)).map(r => r.name + '|' + r.n);
        itemRows += got.length;
        if (!tie && JSON.stringify(got.slice().sort()) !== JSON.stringify(want.slice().sort())) fail(where, mode + ', ' + fid + ': page ' + JSON.stringify(got).slice(0, 240) + ', the item counts ' + JSON.stringify(want).slice(0, 240));
        if (mode === 'no levels') await pairFold(fid, kind);
        await tl.click(); await page.waitForTimeout(120);
      };
      if (!il) {
        // a file without levels: no level anywhere, the tiles and the fold-outs read items
        if (tiles.some(t => t.lv)) fail(where, 'a level is printed and the file ships none');
        for (const t of tiles) {
          tilesChecked++;
          // a tile with no listed item names a floor only where there is one (live's 3 wearers; the test realm's is 1)
          if (ENTRY_MIN <= 1 && /floor/.test(t.name)) fail(where, 'tile ' + t.slab + ': "' + t.name + '" names a floor at a floor of ' + ENTRY_MIN);
          if (/^no /.test(t.name)) unlisted++;
          if (t.fold[0] === 's') {
            const m = slotModel(+t.fold.slice(1)), all = [...m.icnt.entries()].filter(([v]) => m.Vs[v - 1]).sort((a, b) => b[1] - a[1]);
            if (!all.length || (all[1] && all[1][1] === all[0][1])) continue;      // none listed, or a tie the page breaks its own way
            if (t.name !== nameOf(m.Vs[all[0][0] - 1]) || t.n !== fmt(all[0][1]) || t.share !== pct0(all[0][1], total)) fail(where, 'no levels, slot ' + F.slots[+t.fold.slice(1)] + ': tile ' + JSON.stringify([t.name, t.share, t.n]) + ', the item counts ' + JSON.stringify([nameOf(m.Vs[all[0][0] - 1]), all[0][1]]));
            // the wearers with no listed item in the slot: the tile's "other" share, with its n where shares carry one
            const oz = st.idx.filter(i => itV(+t.fold.slice(1), i) === 0).length, wantO = oz ? [pct0(oz, total), SHARE_N ? fmt(oz) : null] : [];
            otherChecked += oz ? 1 : 0;
            if (JSON.stringify(t.other) !== JSON.stringify(wantO)) fail(where, 'no levels, slot ' + F.slots[+t.fold.slice(1)] + ': other ' + JSON.stringify(t.other) + ', the file ' + JSON.stringify(wantO));
          } else if (st.pool[t.fold]) {
            const m = poolModel(st.pool[t.fold][0], st.pool[t.fold][1]), x = m.itemTiles[/2nd/.test(t.slab) ? 1 : 0];
            if (x && (t.name !== nameOf(x.e) || t.n !== fmt(x.n) || t.share !== pct0(x.n, total))) fail(where, 'no levels, ' + t.slab + ': tile ' + JSON.stringify([t.name, t.share, t.n]) + ', the item counts ' + JSON.stringify([nameOf(x.e), x.n]));
            if (x && /2nd/.test(t.slab) && m.itemTiles[0]) { const both = m.rows.filter(r => r.is.includes(m.itemTiles[0].k) && r.is.includes(x.k)).length;
              if (t.with1 !== (100 * both / total).toFixed(0)) fail(where, 'no levels, ' + t.slab + ': with #1 ' + t.with1 + '%, the item counts ' + (100 * both / total).toFixed(0) + '% (n=' + both + ')');
              with1Checked++;
              if (t.with1n !== (SHARE_N ? fmt(both) : null)) fail(where, 'no levels, ' + t.slab + ': with #1 carries n=' + t.with1n + ', the item counts ' + both + ' wearing both'); }
          }
        }
        for (const [fid, kind] of [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']]) await itemFold(fid, kind, 'no levels');
        // ---- without levels the lean reading keeps to items
        if (await page.locator('#cs-gearmode button[data-gm="lean"]').count()) {
          await page.locator('#cs-gearmode button[data-gm="lean"]').click(); await page.waitForTimeout(250);
          const lt = await page.evaluate(readTiles), rk = await page.evaluate(readRanking); leanSeen++;
          if (lt.some(t => t.lv)) fail(where, 'no levels: the lean reading prints a level on a tile');
          if (!rk || JSON.stringify(rk.th) !== JSON.stringify(['slot', 'item', 'lean', 'n', 'cov'])) fail(where, 'no levels: the lean ranking is not the item reading\'s (' + JSON.stringify(rk && rk.th) + ')');
          for (const t of lt.filter(t => t.fold[0] === 's')) { const si = +t.fold.slice(1), m = slotModel(si); const best = Math.max(0, ...[...m.icnt.entries()].filter(([v]) => m.Vs[v - 1]).map(x => x[1]));
            if (t.n !== fmt(best)) fail(where, 'no levels, lean reading, slot ' + F.slots[si] + ': tile n=' + t.n + ', the item count is ' + best); }
          for (const [fid, kind] of [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']]) await itemFold(fid, kind, 'lean reading');
          await page.locator('#cs-gearmode button[data-gm="share"]').click(); await page.waitForTimeout(150);
        }
        continue;
      }
      // ---- tiles
      for (const t of tiles) {
        tilesChecked++;
        if (ENTRY_MIN <= 1 && /floor/.test(t.name)) fail(where, 'tile ' + t.slab + ': "' + t.name + '" names a floor at a floor of ' + ENTRY_MIN);
        if (/^no /.test(t.name)) unlisted++;
        if (t.cut.length) fail(where, 'tile ' + t.fold + ' ' + t.name + ': cut on its meta line: ' + JSON.stringify(t.cut));
        if (t.fold[0] === 's') {
          const si = +t.fold.slice(1), m = slotModel(si);
          if (m.tie) { capTies++; continue; }
          const w = winner(m.cnt, m.Vs, m.top.size ? m.top : null);
          if (!w) { if (t.lv || t.n !== '0') fail(where, 'slot ' + F.slots[si] + ': no listed item, the tile reads ' + JSON.stringify(t)); continue; }
          const e = m.Vs[(w.k >> 8) - 1], wl = lvOf(w.k & 255);
          if (t.name !== nameOf(e) || t.n !== fmt(w.n) || (t.lv || null) !== (wl == null ? null : String(wl)) || t.share !== pct0(w.n, total))
            fail(where, 'slot ' + F.slots[si] + ': tile ' + JSON.stringify([t.name, t.lv, t.share, t.n]) + ', the file ' + JSON.stringify([nameOf(e), wl, pct0(w.n, total), w.n]));
        } else {
          const pr = st.pool[t.fold]; if (!pr) continue;
          const m = poolModel(pr[0], pr[1]);
          const rank = /2nd/.test(t.slab) ? 2 : 1, x = m.tiles[rank - 1];
          if (!x) { if (rank === 2 && m.tiles[0]) noSecond++;
            if (t.lv || t.n !== null || t.id) fail(where, t.slab + ': no ' + (rank === 2 ? 'other ' : '') + 'item is ranked and the tile reads ' + JSON.stringify([t.name, t.lv, t.n])); continue; }
          if (t.name !== nameOf(x.e) || t.n !== fmt(x.n) || (t.lv || null) !== (x.lv == null ? null : String(x.lv)) || t.share !== pct0(x.n, total))
            fail(where, t.slab + ': tile ' + JSON.stringify([t.name, t.lv, t.share, t.n]) + ', the file ' + JSON.stringify([nameOf(x.e), x.lv, pct0(x.n, total), x.n]));
          if (rank === 2) {
            if (m.ranked[1] !== x) skipped++;                 // the runner-up was the first tile's item again
            const first = tiles.find(q => q.fold === t.fold && !/2nd/.test(q.slab));
            if (!t.id || !first || first.id === t.id) fail(where, t.slab + ': the two tiles are one item (' + t.name + ', item ' + t.id + ')');
            const both = m.rows.filter(r => r.ks.includes(m.tiles[0].k) && r.ks.includes(x.k)).length;
            if (t.with1 !== (100 * both / total).toFixed(0)) fail(where, t.slab + ': with #1 ' + t.with1 + '%, the file ' + (100 * both / total).toFixed(0) + '% (n=' + both + ')');
            with1Checked++;
            if (t.with1n !== (SHARE_N ? fmt(both) : null)) fail(where, t.slab + ': with #1 carries n=' + t.with1n + ', the file has ' + both + ' wearing both');
          }
        }
      }
      // ---- fold-outs: main hand, chest, and the two pools
      const folds = [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']];
      const shareFold = {};
      for (const [fid, kind] of folds) {
        const tl = page.locator('#cs-doll .gtile[data-fold="' + fid + '"]').first();
        if (!(await tl.count())) continue;
        await tl.click(); await page.waitForTimeout(200);
        if (!(await page.locator('#cs-fold').count())) { await tl.click(); await page.waitForTimeout(200); }
        if (kind === 'pool' && await page.locator('#cs-poolview button[data-pv="each"]').count()) { await page.locator('#cs-poolview button[data-pv="each"]').click(); await page.waitForTimeout(150); }
        let fo = await page.evaluate(readFold);
        const lvTh = fo.th.find(h => h.c === 'level');
        if (!lvTh) { fail(where, fid + ': the fold-out has no Level column'); await tl.click(); await page.waitForTimeout(120); continue; }
        if (!(lvTh.sorted && lvTh.desc)) fail(where, fid + ': the fold-out does not open sorted on Level, descending');
        if (fo.sid !== 'cs:foldlv') fail(where, fid + ': the table by level registers its sort as ' + fo.sid);
        if (fo.headTop < fo.barBottom - 1 || fo.headBottom > fo.vh) fail(where, fid + ': the open fold-out\'s column heads are not on the screen below the top bar (top ' + Math.round(fo.headTop) + ', bar ' + Math.round(fo.barBottom) + ', screen ' + fo.vh + ')');
        // expected, from the file
        let exp, lvT, more = 0, moreN = 0, other = 0, tie = false;
        if (kind === 'slot') {
          const si = +fid.slice(1), m = slotModel(si); exp = [];
          for (const [k, n] of m.cnt) if (m.top.has(k >> 8)) exp.push({ name: nameOf(m.Vs[(k >> 8) - 1]), lv: lvOf(k & 255), n });
          lvT = m.lvT; more = m.more; moreN = m.moreN; other = m.other; tie = m.tie;
        } else {
          const pr = st.pool[fid], m = poolModel(pr[0], pr[1]);
          exp = m.listed.map(x => ({ name: nameOf(x.e), lv: x.lv, n: x.n }));
          lvT = m.lvT; more = m.tailItems; moreN = m.tailRows; other = m.other;
        }
        if (tie) { capTies++; await tl.click(); await page.waitForTimeout(120); continue; }
        const rows = fo.rows;
        shareFold[fid] = rows.map(r => [r.head, r.res, r.lv, r.name, r.level, r.share, r.n]);
        const heads = rows.filter(r => r.head).map(r => r.lv === '' ? null : +r.lv);
        const wantHeads = [...lvT.keys()].sort((a, b) => ((a == null) - (b == null)) || (b - a));
        if (JSON.stringify(heads) !== JSON.stringify(wantHeads)) fail(where, fid + ': the level heads are ' + JSON.stringify(heads) + ', the levels worn are ' + JSON.stringify(wantHeads));
        let cur; const seen = new Map(); let resSeen = 0, prevN = Infinity;
        for (const r of rows) {
          foldRows++;
          if (r.cells !== 5) fail(where, fid + ': a row of ' + r.cells + ' cells under five columns: ' + r.name);
          if (r.head) { cur = r.lv === '' ? null : +r.lv; seen.set(cur, []); prevN = Infinity;
            const t = lvT.get(cur) || 0;
            if (r.share !== pct1(t, total) || r.n !== 'n=' + fmt(t) || r.level !== (cur == null ? '–' : String(cur)) || r.name !== '') fail(where, fid + ' level ' + cur + ': head ' + JSON.stringify([r.name, r.level, r.share, r.n]) + ', the file ' + pct1(t, total) + ' n=' + t);
            continue; }
          if (/more listed|other \/ none/.test(r.name)) {
            if (!resSeen && !r.res) fail(where, fid + ': the first residual row is not set off from the last cluster');
            resSeen++; cur = undefined; if (/more listed/.test(r.name)) moreRows++;
            const isMore = /more listed/.test(r.name), wn = isMore ? moreN : other;
            if (r.share !== pct1(wn, total) || r.n !== 'n=' + fmt(wn) || (isMore && !r.name.startsWith(fmt(more) + ' more listed'))) fail(where, fid + ': residual ' + JSON.stringify([r.name, r.share, r.n]) + ', the file ' + (isMore ? more + ' more, ' : '') + pct1(wn, total) + ' n=' + wn);
            continue; }
          if (cur === undefined) { fail(where, fid + ': a row outside every level cluster: ' + r.name); continue; }
          if (r.level !== (cur == null ? '–' : String(cur))) fail(where, fid + ': ' + r.name + ' reads level ' + r.level + ' under the head of ' + cur);
          const n = +r.n.replace(/[^\d]/g, ''); if (n > prevN) fail(where, fid + ' level ' + cur + ': rows not in the order of their count'); prevN = n;
          seen.get(cur).push(r.name + '|' + r.n + '|' + r.share);
        }
        const want = new Map(); for (const l of wantHeads) want.set(l, []);
        for (const x of exp) { const l = lvKey(x.lv); if (!want.has(l)) want.set(l, []); want.get(l).push(x.name + '|n=' + fmt(x.n) + '|' + pct1(x.n, total)); }
        for (const l of new Set([...want.keys(), ...seen.keys()])) {
          const a = (seen.get(l) || []).slice().sort(), b = (want.get(l) || []).slice().sort();
          if (!b.length) emptyHeads++;
          if (JSON.stringify(a) !== JSON.stringify(b)) fail(where, fid + ' level ' + l + ': page ' + JSON.stringify(a).slice(0, 260) + ', the file ' + JSON.stringify(b).slice(0, 260));
        }
        if (resSeen !== (more > 0 ? 1 : 0) + (other > 0 ? 1 : 0)) fail(where, fid + ': ' + resSeen + ' residual rows, the file gives ' + (more > 0 ? 'more listed ' : '') + (other > 0 ? 'other / none' : ''));
        if (samples.length < 3 && fid[0] === 's' && rows.length > 3) samples.push(where + ' ' + fid + ': ' + rows.map(r => r.head ? '[' + (r.lv || '–') + ' ' + r.share + ' ' + r.n + ']' : r.name + ' ' + r.share).join('; ').slice(0, 520));
        // ---- the sort: Share gives one list, Level the clusters again, a second click turns them round
        if (fo.th.slice(1).some(h => !h.c)) fail(where, fid + ': a column of the table by level has no sort (' + JSON.stringify(fo.th.map(h => h.c)) + ')');
        if (exp.length > 1) {
          sortsChecked++;
          for (const col of ['item', 'n']) {
            if (!fo.th.some(h => h.c === col)) continue;                    // reported above as a column without a sort
            await page.locator('#cs-fold table.cs-fold th[data-c="' + col + '"]').click(); await page.waitForTimeout(150);
            const f2 = await page.evaluate(readFold), flat2 = f2.rows.filter(r => !/more listed|other \/ none/.test(r.name));
            const keys = col === 'n' ? flat2.map(r => +r.n.replace(/[^\d]/g, '')) : flat2.map(r => r.name);
            const cmp = (a, b) => col === 'n' ? a - b : String(a).localeCompare(String(b));
            const down = keys.every((k, q) => !q || cmp(keys[q - 1], k) >= 0), up = keys.every((k, q) => !q || cmp(keys[q - 1], k) <= 0);
            if (f2.rows.some(r => r.head) || flat2.length !== exp.length || !(down || up) || !(f2.th.find(h => h.c === col) || {}).sorted)
              fail(where, fid + ': sorted on ' + col + ' the table is not one list in that order');
          }
          const y0 = fo.scrollY;
          if (!fo.th.some(h => h.c === 'share')) { await tl.click(); await page.waitForTimeout(120); continue; }
          await page.locator('#cs-fold table.cs-fold th[data-c="share"]').click(); await page.waitForTimeout(150);
          fo = await page.evaluate(readFold);
          if (fo.scrollY !== y0 || fo.headTop < fo.barBottom - 1 || fo.headBottom > fo.vh) fail(where, fid + ': a sort click moved the page or left the column heads off the screen (scroll ' + y0 + ' to ' + fo.scrollY + ', heads at ' + Math.round(fo.headTop) + ')');
          const flat = fo.rows.filter(r => !/more listed|other \/ none/.test(r.name));
          const ns = flat.map(r => +r.n.replace(/[^\d]/g, ''));
          if (fo.rows.some(r => r.head) || flat.length !== exp.length || ns.some((n, q) => q && n > ns[q - 1]) || !(fo.th.find(h => h.c === 'share') || {}).sorted)
            fail(where, fid + ': sorted on Share the table is not one list in the order of the share (' + flat.length + ' rows, ' + fo.rows.filter(r => r.head).length + ' heads)');
          const own = new Set(exp.map(x => x.name + '|n=' + fmt(x.n) + '|' + (x.lv == null ? '–' : x.lv)));
          if (flat.some(r => !own.has(r.name + '|' + r.n + '|' + r.level))) fail(where, fid + ': sorted on Share a row does not carry its own level');
          await page.locator('#cs-fold table.cs-fold th[data-c="level"]').click(); await page.waitForTimeout(150);
          fo = await page.evaluate(readFold);
          if (JSON.stringify(fo.rows.filter(r => r.head).map(r => r.lv === '' ? null : +r.lv)) !== JSON.stringify(wantHeads)) fail(where, fid + ': a click on Level does not bring the clusters back, the higher level first');
          await page.locator('#cs-fold table.cs-fold th[data-c="level"]').click(); await page.waitForTimeout(150);
          fo = await page.evaluate(readFold);
          const up = [...lvT.keys()].sort((a, b) => ((a == null) - (b == null)) || (a - b));
          if (JSON.stringify(fo.rows.filter(r => r.head).map(r => r.lv === '' ? null : +r.lv)) !== JSON.stringify(up)) fail(where, fid + ': a second click on Level does not turn the clusters round');
          await page.locator('#cs-fold table.cs-fold th[data-c="level"]').click(); await page.waitForTimeout(150);   // back to how it opens
        }
        await pairFold(fid, kind);
        await tl.click(); await page.waitForTimeout(120);                  // close it again
      }
      // ---- the lean reading: Share's tiles with a tint, the ranking counted from the levels, the fold-outs by level with their marks
      const ib = (F.specs[st.sk] || {}).ibase || null;
      const baseOf = sis => { let b = null; if (Array.isArray(ib)) for (const si of sis) { const x = si >= 0 ? ib[si] : null; if (typeof x === 'number' && isFinite(x) && (b === null || x > b)) b = x; } return b; };
      const hasLean = await page.locator('#cs-gearmode button[data-gm="lean"]').count();
      if (!!hasLean !== (baseOf(F.slots.map((_, si) => si)) != null)) fail(where, 'the file ' + (hasLean ? 'has no baseline for this spec and the page offers' : 'has levels and a baseline for this spec and the page does not offer') + ' the lean reading');
      if (hasLean) {
        await page.locator('#cs-gearmode button[data-gm="lean"]').click(); await page.waitForTimeout(250);
        const lt = await page.evaluate(readTiles), rk = await page.evaluate(readRanking); leanSeen++;
        // the tiles are Share's
        if (lt.length !== tiles.length) fail(where, 'lean reading: ' + lt.length + ' tiles, Share has ' + tiles.length);
        else lt.forEach((t, q) => { const s = tiles[q]; if (t.cut.length) fail(where, 'lean reading, tile ' + t.fold + ': cut on its meta line: ' + JSON.stringify(t.cut));
          if (JSON.stringify([t.fold, t.name, t.lv, t.share, t.n, t.with1, t.slab]) !== JSON.stringify([s.fold, s.name, s.lv, s.share, s.n, s.with1, s.slab])) fail(where, 'lean reading, tile ' + t.fold + ': ' + JSON.stringify([t.name, t.lv, t.share, t.n, t.with1]) + ', Share shows ' + JSON.stringify([s.name, s.lv, s.share, s.n, s.with1]));
          if (t.pos !== s.pos) fail(where, 'lean reading, tile ' + t.fold + ': its name, meta line and icon sit at ' + t.pos + ' in the tile, in Share at ' + s.pos + ' (nothing in a tile moves between the two readings)'); tilePos++; });
        // the ranking, recounted from the file: one row per cell
        if (!rk || JSON.stringify(rk.th) !== JSON.stringify(['slot', 'item', 'lean', 'n'])) fail(where, 'lean reading: the ranking\'s columns are ' + JSON.stringify(rk && rk.th));
        if (rk && /lean covers/.test(rk.head)) fail(where, 'lean reading by level: the head states a coverage (' + rk.head + ')');
        const cells = new Map(); for (const t of lt) if (!cells.has(t.fold)) cells.set(t.fold, t);
        const want = new Map();
        const sisOf = fid => fid[0] === 's' ? [+fid.slice(1)] : st.pool[fid].map(x => F.slots.indexOf(x));
        for (const fid of cells.keys()) { const sis = sisOf(fid), base = baseOf(sis); let W = 0, A = 0;
          for (const i of st.idx) { let known = false, up = false; for (const si of sis) { const x = si < 0 ? null : lvOf(ilV(si, i)); if (x == null) continue; known = true; if (base != null && x > base) up = true; } if (known) { W++; if (up) A++; } }
          want.set(fid, { base, W, A, lean: (base != null && W > 0) ? 100 * A / W : null, lab: fid[0] === 's' ? SLOT_LABEL[F.slots[+fid.slice(1)]] : POOL_LABEL[fid] }); }
        const mx = Math.max(0, ...[...want.values()].map(w => w.lean == null ? 0 : w.lean));
        if (rk && rk.rows.length !== want.size) fail(where, 'lean reading: ' + rk.rows.length + ' ranking rows for ' + want.size + ' cells');
        for (const [fid, w] of want) { leanRows++;
          const r = rk && rk.rows.find(x => x.slot === w.lab); if (!r) { fail(where, 'lean reading: no ranking row for ' + w.lab); continue; }
          const wl = w.lean == null ? '–' : w.lean.toFixed(0) + '%', wn = w.base == null ? 'n=' + fmt(w.W) : 'n=' + fmt(w.A) + ' of ' + fmt(w.W);
          if (w.base == null) noBase++; if (sisOf(fid).length === 2 && ib && ib[sisOf(fid)[0]] != null && ib[sisOf(fid)[1]] != null && ib[sisOf(fid)[0]] !== ib[sisOf(fid)[1]]) twoBase++;
          if (r.lean !== wl || r.n !== wn) fail(where, 'lean reading, ' + w.lab + ': the page ' + r.lean + ' ' + r.n + ', the file ' + wl + ' ' + wn + ' above ' + w.base);
          if (r.title !== (w.base == null ? '' : 'measured against item level ' + w.base)) fail(where, 'lean reading, ' + w.lab + ': the hover names ' + JSON.stringify(r.title) + ', the baseline is ' + w.base);
          if (r.top !== cells.get(fid).name) fail(where, 'lean reading, ' + w.lab + ': top piece ' + r.top + ', its tile shows ' + cells.get(fid).name);
          const wt = w.lean == null ? '' : (mx > 0 ? w.lean / mx : 0).toFixed(3);
          for (const t of lt.filter(t => t.fold === fid)) if (t.tint !== wt || t.lean !== (w.lean != null) || t.leanx !== (w.lean == null)) fail(where, 'lean reading, ' + w.lab + ': the tile\'s tint is ' + JSON.stringify([t.tint, t.lean, t.leanx]) + ', its row gives ' + wt); }
        // the ranking sorts on every column: Slot, n (the players above; a row without a baseline last), Top piece (by name, either way), then
        // Lean % again, which is how it opens
        if (rk && rk.rows.length > 2) { leanSorts++;
          const A = r => / of /.test(r.n) ? +r.n.match(/^n=([\d,]+) of/)[1].replace(/,/g, '') : -1, Lp = r => r.lean === '–' ? -1 : +r.lean.replace('%', '');
          for (const [col, ok] of [['slot', rs => rs.every((r, q) => !q || rs[q - 1].slot.localeCompare(r.slot) >= 0)], ['n', rs => rs.every((r, q) => !q || A(rs[q - 1]) >= A(r))], ['item', rs => { const t = rs.map(r => r.top).filter(x => x !== 'other / none' && x !== 'unnamed item'); return t.every((x, q) => !q || t[q - 1].localeCompare(x) >= 0) || t.every((x, q) => !q || t[q - 1].localeCompare(x) <= 0); }], ['lean', rs => rs.every((r, q) => !q || Lp(rs[q - 1]) >= Lp(r))]]) {
            await page.locator('table.cs-lean th[data-c="' + col + '"]').click(); await page.waitForTimeout(120);
            const r2 = await page.evaluate(readRanking);
            if (!r2 || r2.rows.length !== rk.rows.length || !ok(r2.rows)) fail(where, 'lean reading: sorted on ' + col + ' the ranking is not in that order (' + (r2 ? r2.rows.map(r => r.slot + ' ' + r.lean + ' ' + r.n).join('; ').slice(0, 200) : 'no table') + ')');
            if (col === 'n') { await page.locator('table.cs-lean th[data-c="n"]').click(); await page.waitForTimeout(120);
              const r3 = await page.evaluate(readRanking), k = r3 ? r3.rows.filter(r => A(r) >= 0).length : 0;
              if (!r3 || !r3.rows.every((r, q) => q < k ? (A(r) >= 0 && (!q || A(r3.rows[q - 1]) <= A(r))) : A(r) < 0)) fail(where, 'lean reading: sorted on n a second time the ranking is not ascending with the rows without a baseline last (' + (r3 ? r3.rows.map(r => r.slot + ' ' + r.n).join('; ').slice(0, 200) : 'no table') + ')'); } } }
        // the fold-outs: Share's table by level, row for row, and the marks
        for (const [fid] of folds) {
          const tl = page.locator('#cs-doll .gtile[data-fold="' + fid + '"]').first(), w = want.get(fid);
          if (!(await tl.count()) || !w || !shareFold[fid]) continue;
          await tl.click(); await page.waitForTimeout(200);
          if (!(await page.locator('#cs-fold').count())) { await tl.click(); await page.waitForTimeout(200); }
          if (fid[0] !== 's' && await page.locator('#cs-poolview button[data-pv="each"]').count()) { await page.locator('#cs-poolview button[data-pv="each"]').click(); await page.waitForTimeout(150); }
          const fo = await page.evaluate(readFold); leanFolds++;
          if (fo.sid !== 'cs:foldlv' || JSON.stringify(fo.th.map(h => h.c)) !== JSON.stringify([null, 'item', 'level', 'share', 'n'])) fail(where, 'lean reading, ' + fid + ': not the table by level (' + fo.sid + ', ' + JSON.stringify(fo.th.map(h => h.c)) + ')');
          if (JSON.stringify(fo.rows.map(r => [r.head, r.res, r.lv, r.name, r.level, r.share, r.n])) !== JSON.stringify(shareFold[fid])) fail(where, 'lean reading, ' + fid + ': the rows are not Share\'s rows');
          if (fo.rows.some(r => r.cells !== 5)) fail(where, 'lean reading, ' + fid + ': a row of ' + fo.rows.find(r => r.cells !== 5).cells + ' cells under five columns');
          const wantMark = x => (x == null || w.base == null) ? '' : (x > w.base ? 'up' : x === w.base ? 'base' : '');
          const hold = (ms, flat) => { for (const m of ms) { leanMarks++; const x = (m.lv == null || m.lv === '–') ? null : +m.lv, wm = (flat ? !m.res : m.head) ? wantMark(x) : '';
            if (m.mark !== wm) fail(where, 'lean reading, ' + fid + (flat ? ', one list' : '') + ': level ' + m.lv + (m.head ? ' (head)' : '') + ' is marked "' + m.mark + '", against the baseline ' + w.base + ' it is "' + wm + '"');
            if (m.title !== (wm === 'base' ? 'measured against item level ' + w.base : '')) fail(where, 'lean reading, ' + fid + ': the hover on level ' + m.lv + ' is ' + JSON.stringify(m.title));
            if (m.paint !== (wm === 'up') || m.dot !== (wm === 'base') || m.rule) fail(where, 'lean reading, ' + fid + ': level ' + m.lv + ' marked "' + wm + '" is drawn with ' + JSON.stringify([m.paint, m.dot, m.rule]) + ' (wash, dot, rule)'); } };
          const ms = await page.evaluate(readMarks); hold(ms, false);
          if (ms.filter(m => !m.head && !m.res).length > 1) { leanFlat++;
            await page.locator('#cs-fold table.cs-fold th[data-c="share"]').click(); await page.waitForTimeout(150);
            const m2 = await page.evaluate(readMarks); if (m2.some(m => m.head)) fail(where, 'lean reading, ' + fid + ': sorted on Share the table still has head rows'); hold(m2, true);
            await page.locator('#cs-fold table.cs-fold th[data-c="level"]').click(); await page.waitForTimeout(150); }
          await tl.click(); await page.waitForTimeout(120);
        }
        await page.locator('#cs-gearmode button[data-gm="share"]').click(); await page.waitForTimeout(150);
        // and Share prints no mark
        const tl0 = page.locator('#cs-doll .gtile[data-fold="' + folds[0][0] + '"]').first();
        if (await tl0.count()) { await tl0.click(); await page.waitForTimeout(150); const m0 = await page.evaluate(readMarks); if (m0.some(m => m.mark || m.title)) fail(where, 'Share: a level of the fold-out carries the lean reading\'s mark'); await tl0.click(); await page.waitForTimeout(100); }
      }
    }
    console.log(role + ': ' + nchips + ' specs on the ladder');
  }
  console.log(lensName + ': ' + (specs - at0.specs) + ' specs, ' + fmt(tilesChecked - at0.tilesChecked) + ' tiles, ' + fmt(foldRows - at0.foldRows) + ' fold-out rows, ' + (moreRows - at0.moreRows) + ' fold-outs with a "more listed" row');
  }
  for (const s of samples) console.log('  ' + s);
  for (const e of errs) fail('page', e);
  console.log(specs + ' specs, ' + fmt(tilesChecked) + ' tiles and ' + fmt(foldRows) + ' fold-out rows read against the file; the sort checked on ' + sortsChecked + ' fold-outs, the lean reading on ' + leanSeen + ' specs (' + fmt(leanRows) + ' ranking rows, the ranking sorted on ' + leanSorts + ', ' + leanFolds + ' fold-outs, ' + fmt(leanMarks) + ' level cells, ' + leanFlat + ' also as one list, ' + fmt(tilePos) + ' tiles measured against Share\'s); ' + fmt(itemRows) + ' rows of item tables and ' + fmt(pairRows) + ' By-pair rows held against the item counts');
  // on another source, the n beside each "with #1" and each slot's "other" share (live's output is the line above alone)
  if (SRC) console.log('the n beside a share: "with #1" on ' + with1Checked + ' second tiles and "other" on ' + otherChecked + ' slot tiles, read against the file; ' + unlisted + ' tiles with no listed item, none naming a floor');
  if (!specs || !tilesChecked) fail('coverage', 'no spec and no tile was read: nothing was checked');
  if (!il && !itemRows) fail('coverage', 'the file ships no levels and no item table was read');
  if (il && (!leanSeen || !leanRows || !leanMarks || !leanFlat)) fail('coverage', 'the file ships levels and the lean reading was not read (' + leanSeen + ' specs, ' + leanRows + ' rows, ' + leanMarks + ' level cells, ' + leanFlat + ' flat lists)');
  console.log('seen on the way: ' + emptyHeads + ' levels with a head and no listed row, ' + skipped + ' second pooled tiles that passed over the first tile\'s item, ' + noSecond + ' with no other item to name, ' + moreRows + ' fold-outs past the ten-item cap, ' + capTies + ' checks left out for a tie at the cap; in the lean reading ' + noBase + ' rows without a baseline and ' + twoBase + ' pooled rows with two different baselines');
  if (SRC) console.log(noWindow + ' specs SKIPPED on ' + SRC + ': no parse in the lens window, so no tab to read' + (noWindow ? ' (' + noWindowSpecs.join(', ') + ')' : '') + '; floors ' + THIN + ' gear-known for a doll, ' + ENTRY_MIN + ' wearers for a listed item');
  if (il && !moreRows && SRC) console.log('the ten-item cap SKIPPED on ' + SRC + ': no fold-out of its windows lists more than ten items, so the cap and the "more listed" row were not held against the file');
  else if (il && !moreRows) fail('coverage', 'no fold-out with more than ten listed items was met at either lens: the cap and the "more listed" row were not held against the file');
  console.log(failures ? failures + ' FAILED' : 'every check passed');
  await browser.close();
  process.exit(failures ? 1 : (il ? 0 : 3));
})().catch(e => { console.error('check_gear_page.js failed to run: ' + (e && e.stack || e)); process.exit(1); });
