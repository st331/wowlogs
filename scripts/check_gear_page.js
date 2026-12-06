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
//   * the two pooled trinket tiles and the two pooled ring tiles: the two most-worn variants over both sockets
//     among the items the pooled fold-out lists (the same piece in both sockets once); "with #1" is the rows
//     wearing both, and is not printed when the two tiles are one item at two levels;
//   * the fold-outs of the main hand, the chest, the trinkets and the rings, as they open (sorted on Level):
//     one head row per level worn in the slot, the higher level first, carrying the rows that wear any piece
//     at that level; under it exactly the variants of the ten most-worn items at that level, the most worn
//     first, each with its level, count and share; "more listed" and "other / none" as the item counts give
//     them, set off from the last cluster;
//   * the sort: a click on Share gives one list with no head row, in the order of the share; a click on Level
//     brings the clusters back, a second one turns them round;
//   * in the lean reading (where the spec has it) no level is printed, a tile's count is the item's, and the
//     fold-outs of the main hand, the chest, the trinkets and the rings are the item table: no Level column, no
//     level head, the ten most-worn items with their counts;
//   * the By-pair reading of the trinkets and of the rings counts items: each pair is listed once, with the
//     players wearing exactly those two;
//   * the layout: no figure on a tile's meta line is cut to an ellipsis; an open fold-out's column heads are
//     on the screen below the top bar, and a sort click does not move the page.
// All of it twice: at the lens the page opens with, and with everything kept, every key level and all completed
// runs, where slots have more than ten listed items and the cap and the "more listed" row are really met.
// And, once: the page raised no error or warning. Needs Playwright with Chromium; not part of the test loop.
// Exit status 0 = every check passed, 3 = every check passed on a site whose builds.json.gz carries no item
// levels: the page must then print none and draw the item tables, and tiles and fold-outs are held against the
// item counts. The pooled sockets are named HERE (rings 10 and 11, trinkets 12 and 13), not taken from the page.
// A spec with ten gear-known parses or more must have its doll. CHROMIUM_ARGS replaces the browser's launch
// arguments.
const { chromium } = require('playwright');
const zlib = require('zlib');

const SITE = (process.argv[2] || '').replace(/\/+$/, '');
if (!SITE) { console.error('usage: node scripts/check_gear_page.js <site URL>'); process.exit(2); }
const fmt = n => n.toLocaleString('en-US');
let failures = 0;
const fail = (where, what) => { failures++; if (failures <= 40) console.log('FAIL ' + where + ': ' + what); };
const ENTRY_MIN = 3, THIN = 10;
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
  fold: t.dataset.fold, name: (t.querySelector('.gn') || {}).textContent || '', lv: (t.querySelector('.glv') || {}).textContent || null,
  share: ((t.querySelector('.gmeta b') || {}).textContent || '').trim(),
  n: (((t.querySelector('.gmeta i') || {}).textContent || '').match(/n=([\d,]+)/) || [])[1] || null,
  with1: ((t.textContent.match(/with #1 (\d+)%/) || [])[1]) || null, slab: (t.querySelector('.gslab') || {}).textContent || '' }));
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
  await page.goto(SITE + '/index.html?cb=' + Date.now(), { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelectorAll('#tbl tbody tr').length > 0, null, { timeout: 180000 });

  const buf = await getGz(page, 'builds.json.gz');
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
    await page.waitForSelector('#cs-tabs', { timeout: 60000 });
    await page.waitForFunction(() => BUILDSC || buildsDead, null, { timeout: 60000 });
    await page.locator('#cs-tabs button[data-t="gear"]').click();
    await page.waitForTimeout(300);
    return true;
  };
  const nameOf = e => (e && e.n != null) ? e.n : 'unnamed item';
  const pct0 = (n, t) => (100 * n / t).toFixed(0) + '%', pct1 = (n, t) => (100 * n / t).toFixed(1) + '%';
  const lvKey = x => x == null ? null : x;
  let specs = 0, tilesChecked = 0, foldRows = 0, leanSeen = 0, capTies = 0, sortsChecked = 0, emptyHeads = 0, sameItem = 0, moreRows = 0, itemRows = 0, pairRows = 0; const samples = [];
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
      if (!(await page.locator('#cs-doll').count())) {                    // a spec too thin for the doll: under ten gear-known parses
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
        return { cnt, icnt, lvT, rows, items, top, listed, ranked, other, tailRows, tailItems: tailSeen.size, pairs };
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
        let want, tie;
        if (kind === 'slot') { const m = slotModel(+fid.slice(1)); tie = m.tie; want = m.items.slice(0, 10).map(([v, n]) => nameOf(m.Vs[v - 1]) + '|n=' + fmt(n)); }
        else { const m = poolModel(st.pool[fid][0], st.pool[fid][1]); tie = m.items.length > 10 && m.items[10].n === m.items[9].n; want = m.items.slice(0, 10).map(x => nameOf(x.e) + '|n=' + fmt(x.n)); }
        const got = fo.rows.filter(r => !/more listed|other \/ none/.test(r.name)).map(r => r.name + '|' + r.n);
        itemRows += got.length;
        if (!tie && JSON.stringify(got.slice().sort()) !== JSON.stringify(want.slice().sort())) fail(where, mode + ', ' + fid + ': page ' + JSON.stringify(got).slice(0, 240) + ', the item counts ' + JSON.stringify(want).slice(0, 240));
        await tl.click(); await page.waitForTimeout(120);
      };
      if (!il) {
        // a file without levels: no level anywhere, the tiles and the fold-outs read items
        if (tiles.some(t => t.lv)) fail(where, 'a level is printed and the file ships none');
        for (const t of tiles) {
          tilesChecked++;
          if (t.fold[0] === 's') {
            const m = slotModel(+t.fold.slice(1)), all = [...m.icnt.entries()].filter(([v]) => m.Vs[v - 1]).sort((a, b) => b[1] - a[1]);
            if (!all.length || (all[1] && all[1][1] === all[0][1])) continue;      // none listed, or a tie the page breaks its own way
            if (t.name !== nameOf(m.Vs[all[0][0] - 1]) || t.n !== fmt(all[0][1]) || t.share !== pct0(all[0][1], total)) fail(where, 'no levels, slot ' + F.slots[+t.fold.slice(1)] + ': tile ' + JSON.stringify([t.name, t.share, t.n]) + ', the item counts ' + JSON.stringify([nameOf(m.Vs[all[0][0] - 1]), all[0][1]]));
          } else if (st.pool[t.fold]) {
            const m = poolModel(st.pool[t.fold][0], st.pool[t.fold][1]), x = m.items[/2nd/.test(t.slab) ? 1 : 0];
            if (x && (t.name !== nameOf(x.e) || t.n !== fmt(x.n) || t.share !== pct0(x.n, total))) fail(where, 'no levels, ' + t.slab + ': tile ' + JSON.stringify([t.name, t.share, t.n]) + ', the item counts ' + JSON.stringify([nameOf(x.e), x.n]));
          }
        }
        for (const [fid, kind] of [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']]) await itemFold(fid, kind, 'no levels');
        continue;
      }
      // ---- tiles
      for (const t of tiles) {
        tilesChecked++;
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
          const rank = /2nd/.test(t.slab) ? 2 : 1, x = m.ranked[rank - 1];
          if (!x) { if (t.lv) fail(where, t.slab + ': nothing ranked and the tile prints a level'); continue; }
          if (t.name !== nameOf(x.e) || t.n !== fmt(x.n) || (t.lv || null) !== (x.lv == null ? null : String(x.lv)) || t.share !== pct0(x.n, total))
            fail(where, t.slab + ': tile ' + JSON.stringify([t.name, t.lv, t.share, t.n]) + ', the file ' + JSON.stringify([nameOf(x.e), x.lv, pct0(x.n, total), x.n]));
          if (rank === 2) {
            if (m.ranked[0].ik === x.ik) { sameItem++; if (t.with1 !== null) fail(where, t.slab + ': one item at two levels on the two tiles, and "with #1 ' + t.with1 + '%" is printed'); }
            else { const both = m.rows.filter(r => r.ks.includes(m.ranked[0].k) && r.ks.includes(x.k)).length;
              if (t.with1 !== (100 * both / total).toFixed(0)) fail(where, t.slab + ': with #1 ' + t.with1 + '%, the file ' + (100 * both / total).toFixed(0) + '% (n=' + both + ')'); }
          }
        }
      }
      // ---- fold-outs: main hand, chest, and the two pools
      const folds = [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']];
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
        // ---- By pair counts items: each pair once, with the players wearing exactly those two
        if (kind === 'pool' && await page.locator('#cs-poolview button[data-pv="pair"]').count()) {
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
        }
        await tl.click(); await page.waitForTimeout(120);                  // close it again
      }
      // ---- the lean reading keeps to items
      if (await page.locator('#cs-gearmode button[data-gm="lean"]').count()) {
        await page.locator('#cs-gearmode button[data-gm="lean"]').click(); await page.waitForTimeout(250);
        const lt = await page.evaluate(readTiles); leanSeen++;
        if (lt.some(t => t.lv)) fail(where, 'the lean reading prints a level on a tile');
        for (const t of lt.filter(t => t.fold[0] === 's')) { const si = +t.fold.slice(1), m = slotModel(si); const best = Math.max(0, ...[...m.icnt.entries()].filter(([v]) => m.Vs[v - 1]).map(x => x[1]));
          if (t.n !== fmt(best)) fail(where, 'lean reading, slot ' + F.slots[si] + ': tile n=' + t.n + ', the item count is ' + best); }
        for (const [fid, kind] of [['s' + F.slots.indexOf(15), 'slot'], ['s' + F.slots.indexOf(4), 'slot'], ['trk', 'pool'], ['ring', 'pool']]) await itemFold(fid, kind, 'lean reading');
        await page.locator('#cs-gearmode button[data-gm="share"]').click(); await page.waitForTimeout(150);
      }
    }
    console.log(role + ': ' + nchips + ' specs on the ladder');
  }
  console.log(lensName + ': ' + (specs - at0.specs) + ' specs, ' + fmt(tilesChecked - at0.tilesChecked) + ' tiles, ' + fmt(foldRows - at0.foldRows) + ' fold-out rows, ' + (moreRows - at0.moreRows) + ' fold-outs with a "more listed" row');
  }
  for (const s of samples) console.log('  ' + s);
  for (const e of errs) fail('page', e);
  console.log(specs + ' specs, ' + fmt(tilesChecked) + ' tiles and ' + fmt(foldRows) + ' fold-out rows read against the file; the sort checked on ' + sortsChecked + ' fold-outs, the lean reading on ' + leanSeen + ' specs; ' + fmt(itemRows) + ' rows of item tables and ' + fmt(pairRows) + ' By-pair rows held against the item counts');
  if (!specs || !tilesChecked) fail('coverage', 'no spec and no tile was read: nothing was checked');
  if (!il && !itemRows) fail('coverage', 'the file ships no levels and no item table was read');
  console.log('seen on the way: ' + emptyHeads + ' levels with a head and no listed row, ' + sameItem + ' pooled pairs of one item at two levels, ' + moreRows + ' fold-outs past the ten-item cap, ' + capTies + ' checks left out for a tie at the cap');
  if (il && !moreRows) fail('coverage', 'no fold-out with more than ten listed items was met at either lens: the cap and the "more listed" row were not held against the file');
  console.log(failures ? failures + ' FAILED' : 'every check passed');
  await browser.close();
  process.exit(failures ? 1 : (il ? 0 : 3));
})().catch(e => { console.error('check_gear_page.js failed to run: ' + (e && e.stack || e)); process.exit(1); });
