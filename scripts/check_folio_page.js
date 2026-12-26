// check_folio_page.js: the Folio tab of the published page, spec by spec, in a real browser.
//
//   node scripts/check_folio_page.js <site URL>
//   node scripts/check_folio_page.js https://st331.github.io/wowlogs
//
// Owner, 2026-12-05: "please get the folio information and display it where appropriate".
//
// It reads folio.json.gz from the same site ITSELF and decodes it here, so what the page prints is held against
// the file and not against the page's own decoder. Only the lens window (which parses are in view) is taken
// from the page. For every spec on the ladder under each role, at 1920x1080, on the Character screen's Folio tab:
//   * the tab's count and the section's scope line: Folio-known of in-window, and the median of the Folio's
//     share of the players' own damage over the known rows with its n when smaller (no damage clause for a healer);
//     a window with nothing known prints "n=0 Folio known of N in window" and no table;
//   * every row and every alternative: the rune is one the file names, its share and its n are the file's counts
//     over the known rows of the window, a node's rows add up to the known count, no rune is listed twice;
//   * a node's row is never headed by a named rune at n=0, and the residual heads it only when no named rune
//     was seen or the file marks the node's residual as a choice of its own and it leads;
//   * a row with nothing behind it cannot be opened; a click opens the others directly under their row and a
//     second click closes them;
//   * the wowhead link is on the icon alone and goes to the rune's own spell; no id is printed; icons load;
//   * a click on Share, Rune or Node orders the rows by that column, the alternatives staying under their row.
// and, once: the file's row count and build stamp are the payload's; the page raised no error or warning.
// Needs Playwright with Chromium; not part of the test loop. Exit status 0 = every check passed, 3 = the site
// has no folio.json.gz (the page must then show no Folio tab, and that is checked). CHROMIUM_ARGS replaces the
// browser's launch arguments (behind an outbound proxy: CHROMIUM_ARGS="--proxy-server=$HTTPS_PROXY --no-sandbox").
// CHECK_SRC=<source> opens the page on that source (?src=<source>; "ptr" is the public test realm) and reads that
// source's own folio.json.gz, <site URL>/<source>/folio.json.gz; unset, the page and the file are live's. The rune's
// link is held against the payload's own wowhead environment (wowhead_env, a path segment such as "ptr-2"; none on
// live). On another source than live one view does not apply and is SKIPPED, counted and printed: a spec on the
// ladder whose lens window holds no parse at all (on a payload of a few hundred runs a spec of two or four parses has
// none within ten points of the lens), for which the Character screen draws its band and no tab.
const { chromium } = require('playwright');
const zlib = require('zlib');

const SITE = (process.argv[2] || '').replace(/\/+$/, '');
if (!SITE) { console.error('usage: node scripts/check_folio_page.js <site URL>'); process.exit(2); }
const SRC = process.env.CHECK_SRC || '', SRC_QS = SRC ? 'src=' + encodeURIComponent(SRC) + '&' : '', SRC_DIR = SRC ? SRC + '/' : '';
const fmt = n => n.toLocaleString('en-US');
let failures = 0;
const fail = (where, what) => { failures++; console.log('FAIL ' + where + ': ' + what); };

async function getGz(page, name) {
  // fetched by the browser, so the same origin, proxy and cache rules as the page's own request
  const b64 = await page.evaluate(async (u) => {
    const r = await fetch(u, { cache: 'no-store' });
    if (!r.ok) return null;
    const a = new Uint8Array(await r.arrayBuffer());
    let s = ''; for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768));
    return btoa(s);
  }, SITE + '/' + name + '?cb=' + Date.now());
  return b64 == null ? null : Buffer.from(b64, 'base64');
}

// what the pane shows, read from the DOM
const readPane = () => {
  const strip = td => { const c = td.cloneNode(true); c.querySelectorAll('.gico').forEach(e => e.remove()); return c.textContent.trim(); };
  const rows = [...document.querySelectorAll('.cs-folio tbody tr')].map(tr => ({
    cls: tr.className || '', fn: tr.dataset.fn || null, cells: [...tr.children].map(strip),
    href: (tr.querySelector('a.whico') || {}).href || null,
    linkText: tr.querySelector('a.whico') ? (() => { const c = tr.querySelector('a.whico').cloneNode(true); c.querySelectorAll('.gph').forEach(e => e.remove()); return c.textContent.trim(); })() : '',
    img: tr.querySelector('img') ? tr.querySelector('img').naturalWidth : null }));
  const d = screenData(frameCtx());
  const tab = [...document.querySelectorAll('#cs-tabs button')].find(b => b.dataset.t === 'folio');
  return { rows, win: d.win, role: D.roles[R.role[d.win[0]]], spec: D.classes[R.cls[d.win[0]]] + ' ' + D.specs[R.spec[d.win[0]]],
    head: ((document.querySelector('#charscreen .sec') || {}).textContent || '').replace(/\s+/g, ' ').trim(),
    thin: ((document.querySelector('#charscreen .cs-thin') || {}).textContent || '').trim(),
    tab: tab ? tab.textContent.replace(/\s+/g, ' ').trim() : null, lit: tab ? tab.classList.contains('on') : false,
    // the page's width against the edge its content has, the root's own box, which ends where the scrollbar's room
    // begins in every engine (clientWidth counts a room kept with no scrollbar in it, 15 px the content does not have)
    table: !!document.querySelector('.cs-folio'), scrollW: document.documentElement.scrollWidth, clientW: Math.ceil(document.documentElement.getBoundingClientRect().width) };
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
  const meta = await page.evaluate(() => ({ N, built: D.built }));
  // the wowhead environment the payload names for its ids, under the page's own rule (a plain segment or none)
  const whEnv = await page.evaluate(() => { const e = D.wowhead_env; return (typeof e === 'string' && /^[a-z0-9-]{1,16}$/.test(e)) ? e : ''; });
  const spellURL = s => 'https://www.wowhead.com/' + (whEnv ? whEnv + '/' : '') + 'spell=' + s;

  const enter = async role => {
    await page.evaluate(r => { if (state.screen) exitScreen(); state.role = new Set([r]); render(); }, role);
    await page.waitForTimeout(700);
    if (!(await page.locator('#chart .brow').count())) return false;
    await page.locator('#chart .brow').first().click();
    await page.waitForSelector('#frame-char', { timeout: 20000 });
    await page.locator('#frame-char').click();
    // another source: the first spec's window may hold no parse, and its screen then has a band and no tab
    await page.waitForSelector(SRC ? '#cs-band' : '#cs-tabs', { timeout: 60000 });
    await page.waitForFunction(() => (typeof FOLIOC !== 'undefined' && FOLIOC) || folioGone, null, { timeout: 45000 });
    if (SRC && !(await page.locator('#cs-tabs').count())) {
      // go to the first spec of the ladder that has tabs, so the Folio tab can be lit for the role
      const n = await page.locator('#cs-ladder .cschip').count();
      for (let c = 0; c < n && !(await page.locator('#cs-tabs').count()); c++) { await page.locator('#cs-ladder .cschip').nth(c).click(); await page.waitForTimeout(200); }
    }
    return true;
  };
  let noWindow = 0; const noWindowSpecs = [];

  const buf = await getGz(page, SRC_DIR + 'folio.json.gz');
  if (!buf) {
    await enter('DPS');
    const tabs = await page.evaluate(() => [...document.querySelectorAll('#cs-tabs button')].map(b => b.dataset.t));
    if (tabs.includes('folio')) fail('no sidecar', 'the site has no folio.json.gz and the page shows a Folio tab');
    console.log('the site has no folio.json.gz; the page shows ' + (tabs.includes('folio') ? 'a' : 'no') + ' Folio tab (tabs: ' + tabs.join(', ') + ')');
    await browser.close();
    process.exit(failures ? 1 : 3);
  }
  const F = JSON.parse(zlib.gunzipSync(buf).toString('utf8'));
  const fl = Buffer.from(F.cols.fl, 'base64'), bpb = Buffer.from(F.cols.bp, 'base64');
  const bp = i => bpb[2 * i] | (bpb[2 * i + 1] << 8);
  const nodes = F.nodes.map(nd => ({ k: nd.k, lab: nd.n, rest: nd.rest, rl: !!nd.rl, r: nd.r, col: Buffer.from(F.cols[nd.k], 'base64') }));
  if (F.n !== meta.N) fail('file', 'folio.json.gz has n=' + F.n + ', the payload ' + meta.N + ' rows');
  if (F.built !== meta.built) fail('file', 'folio.json.gz was built ' + F.built + ', the payload ' + meta.built);
  let knownAll = 0; for (let i = 0; i < meta.N; i++) knownAll += fl[i] & 1;
  console.log('payload built ' + meta.built + ', ' + fmt(meta.N) + ' rows; folio.json.gz: ' + fmt(knownAll) + ' rows Folio-known, nodes ' + nodes.map(n => n.k).join(' '));

  let specs = 0, withKnown = 0, empty = 0, rowsChecked = 0; const samples = [];
  for (const role of ['DPS', 'Healer', 'Tank']) {
    if (!(await enter(role))) { console.log(role + ': no spec on the ladder'); continue; }
    if (!(await page.locator('#cs-tabs button[data-t="folio"]').count())) { fail(role, 'the sidecar is on the site and the page shows no Folio tab'); continue; }
    await page.locator('#cs-tabs button[data-t="folio"]').click(); await page.waitForTimeout(250);
    const nchips = await page.locator('#cs-ladder .cschip').count();
    for (let c = 0; c < nchips; c++) {
      await page.locator('#cs-ladder .cschip').nth(c).click(); await page.waitForTimeout(250);
      if (SRC && !(await page.locator('#cs-tabs').count()) && !(await page.evaluate(() => screenData(frameCtx()).win.length))) {
        // the lens window holds no parse: no tab is drawn, there is no Folio pane to read
        noWindow++; noWindowSpecs.push(await page.evaluate(() => ((document.querySelector('.csname') || {}).textContent || '?').trim()) + ' (' + role + ')');
        continue;
      }
      const closed = await page.evaluate(readPane);
      const where = closed.spec + ' (' + role + ')';
      specs++;
      // ---- recomputed here, from the file
      const known = closed.win.filter(i => fl[i] & 1);
      const exp = nodes.map(nd => { const cnt = new Array(nd.r.length + 1).fill(0); for (const i of known) { const v = nd.col[i]; cnt[v <= nd.r.length ? v : 0]++; } return { nd, cnt, names: [nd.rest, ...nd.r.map(r => r.n)] }; });
      const bps = known.filter(i => (fl[i] & 2) && bp(i) !== 65535).map(bp).sort((a, b) => a - b);
      const med = bps.length ? (bps.length % 2 ? bps[(bps.length - 1) / 2] : (bps[bps.length / 2 - 1] + bps[bps.length / 2]) / 2) : null;
      if (!closed.lit) fail(where, 'the Folio tab is not the lit one');
      if (closed.tab == null || !closed.tab.includes('· ' + fmt(known.length) + ' known')) fail(where, 'tab reads "' + closed.tab + '", the file gives ' + known.length + ' known');
      if (closed.scrollW > closed.clientW) fail(where, 'the page scrolls sideways (' + closed.scrollW + ' > ' + closed.clientW + ')');
      if (!known.length) {
        empty++;
        if (closed.table || !closed.thin.includes('n=0 Folio known of ' + fmt(closed.win.length) + ' in window')) fail(where, 'nothing known in the window, the pane reads "' + closed.thin + '"' + (closed.table ? ' and draws a table' : ''));
        continue;
      }
      withKnown++;
      if (!closed.head.includes('n=' + fmt(known.length) + ' Folio-known of ' + fmt(closed.win.length) + ' in window')) fail(where, 'scope line "' + closed.head + '"');
      const wantDmg = closed.role !== 'Healer' && med != null;
      if (wantDmg !== closed.head.includes('% of damage, median')) fail(where, 'damage clause for a ' + closed.role + ': "' + closed.head + '"');
      if (wantDmg && !closed.head.endsWith('Folio ' + (med / 100).toFixed(2) + '% of damage, median' + (bps.length !== known.length ? ' (n=' + fmt(bps.length) + ')' : ''))) fail(where, 'median ' + (med / 100).toFixed(2) + '% over n=' + bps.length + ', the page: "' + closed.head + '"');
      if (closed.rows.length !== nodes.length || closed.rows.some(r => r.cls.includes('ealt'))) fail(where, closed.rows.length + ' rows at rest for ' + nodes.length + ' nodes');
      // ---- open every row that can be opened; a row with nothing behind it must not be one
      for (const r of closed.rows) {
        const e = exp.find(x => x.nd.lab === r.cells[0]);
        if (!e) { fail(where, 'unknown node "' + r.cells[0] + '"'); continue; }
        const lead = e.names.indexOf(r.cells[1]);
        const others = e.cnt.filter((n, v) => v !== lead && (v > 0 || n > 0)).length;
        if ((others > 0) !== (r.cls.includes('erow') && !!r.fn)) fail(where, e.nd.lab + ': ' + others + ' behind the row, class "' + r.cls + '"');
        if ((others > 0) !== (r.cells[4] === '+')) fail(where, e.nd.lab + ': expander cell "' + r.cells[4] + '" with ' + others + ' behind the row');
      }
      for (const r of closed.rows) if (r.fn) { await page.locator('.cs-folio tr.erow[data-fn="' + r.fn + '"]').click(); await page.waitForTimeout(50); }
      await page.evaluate(() => document.querySelectorAll('.cs-folio img').forEach(i => { i.loading = 'eager'; }));
      await page.waitForTimeout(150);
      const open = await page.evaluate(readPane);
      let cur = null; const seen = new Map();
      for (const r of open.rows) {
        rowsChecked++;
        const main = !r.cls.includes('ealt');
        if (main) { cur = exp.find(x => x.nd.lab === r.cells[0]); if (cur) seen.set(cur, []); }
        else if (r.cells[0] !== '') fail(where, 'an alternative carries a node label');
        if (!cur) continue;
        const v = cur.names.indexOf(r.cells[1]);
        if (v < 0) { fail(where, cur.nd.lab + ': "' + r.cells[1] + '" is not a rune of the file'); continue; }
        seen.get(cur).push(v);
        const n = cur.cnt[v];
        if (r.cells[2] !== (100 * n / known.length).toFixed(1) + '%' || r.cells[3] !== 'n=' + fmt(n)) fail(where, cur.nd.lab + ' / ' + r.cells[1] + ': page ' + r.cells[2] + ' ' + r.cells[3] + ', the file ' + (100 * n / known.length).toFixed(1) + '% n=' + n);
        if (/\d{5,}/.test(r.cells.join(' ').replace(/n=[\d,]+/g, ''))) fail(where, 'a number that looks like an id is printed: ' + r.cells.join(' | '));
        if (v > 0) {
          const rune = cur.nd.r[v - 1];
          if (rune.s && r.href !== spellURL(rune.s)) fail(where, r.cells[1] + ': link ' + r.href + ', the file says spell ' + rune.s + (whEnv ? ' in wowhead\'s environment ' + whEnv : ''));
          if (r.linkText !== '') fail(where, r.cells[1] + ': the link holds text ("' + r.linkText + '"), it belongs on the icon alone');
          if (rune.ic && !(r.img > 0)) fail(where, r.cells[1] + ': its icon did not load');
        } else if (r.href) fail(where, 'the residual carries a link');
      }
      for (const e of exp) {
        const s = seen.get(e) || [];
        if (new Set(s).size !== s.length) fail(where, e.nd.lab + ' lists a rune twice');
        if (s.reduce((a, v) => a + e.cnt[v], 0) !== known.length) fail(where, e.nd.lab + ': its rows add to ' + s.reduce((a, v) => a + e.cnt[v], 0) + ' of ' + known.length);
        const lead = s[0], best = Math.max(...e.cnt.slice(1));
        if (lead > 0 && e.cnt[lead] === 0) fail(where, e.nd.lab + ' is headed by a rune nobody in the window runs');
        if (lead > 0 && e.cnt[lead] !== best) fail(where, e.nd.lab + ' is not headed by its most-run rune');
        if (lead === 0 && !(best === 0 || (e.nd.rl && e.cnt[0] > best))) fail(where, e.nd.lab + ' is headed by its residual with a named rune at n=' + best);
        if (lead > 0 && e.nd.rl && e.cnt[0] > e.cnt[lead]) fail(where, e.nd.lab + ': its residual leads and does not head the row');
        for (let j = 2; j < s.length; j++) if (s[j] > 0 && s[j - 1] > 0 && e.cnt[s[j]] > e.cnt[s[j - 1]]) fail(where, e.nd.lab + ': the others are not in order of n');
        if (s.indexOf(0) > 0 && s.indexOf(0) !== s.length - 1) fail(where, e.nd.lab + ': the residual is not listed last');
      }
      if (samples.length < 3) samples.push(where + ' | ' + open.head + ' | ' + open.rows.map(r => r.cells.slice(0, 4).filter(Boolean).join(' ')).join('; '));
      // ---- once per role: the columns sort, and a second click closes a row
      if (c === 0) {
        const mainRows = async () => (await page.evaluate(readPane)).rows;
        for (const [label, key] of [['Share', r => parseFloat(r.cells[2])], ['Rune', r => r.cells[1]], ['Node', r => nodes.findIndex(n => n.lab === r.cells[0])]]) {
          const orders = [];
          for (let k = 0; k < 2; k++) {
            await page.locator('.cs-folio th', { hasText: label }).click(); await page.waitForTimeout(150);
            const rs = await mainRows();
            const mains = rs.filter(r => !r.cls.includes('ealt')).map(key);
            const cmp = (a, b) => typeof a === 'string' ? a.localeCompare(b) : a - b;
            const up = mains.every((x, i) => i === 0 || cmp(mains[i - 1], x) <= 0), down = mains.every((x, i) => i === 0 || cmp(mains[i - 1], x) >= 0);
            orders.push(up && down ? 'flat' : up ? 'up' : down ? 'down' : 'none');
            // every alternative still sits under a row
            if (rs.length && rs[0].cls.includes('ealt')) fail(where, 'sorted by ' + label + ': an alternative leads the table');
          }
          if (orders.includes('none') || (orders[0] !== 'flat' && orders[1] !== 'flat' && orders[0] === orders[1])) fail(where, 'two clicks on ' + label + ' gave the orders ' + orders.join(', '));
        }
        const first = open.rows.find(r => r.fn);
        if (first) {
          const before = (await mainRows()).length;
          await page.locator('.cs-folio tr.erow[data-fn="' + first.fn + '"]').click(); await page.waitForTimeout(100);
          const after = (await mainRows()).length;
          if (!(after < before)) fail(where, 'a second click on an open row did not close it (' + before + ' rows, then ' + after + ')');
        }
      }
    }
    console.log(role + ': ' + nchips + ' specs on the ladder');
  }
  for (const s of samples) console.log('  ' + s.slice(0, 700));
  for (const e of errs) fail('page', e);
  console.log(specs + ' specs, ' + withKnown + ' with Folio-known parses in the window, ' + empty + ' with none; ' + fmt(rowsChecked) + ' rows read against the file');
  if (SRC) console.log(noWindow + ' specs SKIPPED on ' + SRC + ': no parse in the lens window, so no tab to read' + (noWindow ? ' (' + noWindowSpecs.join(', ') + ')' : '')
    + '; links held against wowhead ' + (whEnv ? 'environment ' + whEnv : 'live'));
  if (SRC && !specs) fail('coverage', 'no spec with a Folio tab was read on ' + SRC);
  console.log(failures ? failures + ' FAILED' : 'every check passed');
  await browser.close();
  process.exit(failures ? 1 : 0);
})().catch(e => { console.error('check_folio_page.js failed to run: ' + (e && e.stack || e)); process.exit(1); });
