#!/usr/bin/env node
// The figures the page PRINTS, checked against the payload: step 1 of 2 (the browser side).
//
//   node scripts/check_dn_oracle.js <site URL> <dump.json>
//   python3 scripts/check_dn_oracle.py <data.json.gz | data.json> <dump.json>
//
// Loads the published page, walks 27 views (lens, key range, hero split, nine time compares, gear / skill
// compare, two to seven dungeons, all roles, tanks, the Archon replica) and writes down, for every spec in each
// view, what the page computed: adjusted and logged average and percentiles, deaths, average key, dungeon mix,
// the flag, the there / elsewhere split, key floor and kept share; and, outside the replica, the Pulse board:
// the rows of its two windows and each entry's figures, thin mark, ranks and word. It also holds what is DRAWN
// against those objects (the Pulse board's change cells and their titles; under Compare: Time the Data Table's B
// column), and counts a difference as a page error. check_dn_oracle.py recomputes all of it
// from the payload and the rules in the README and compares. test_dn_math.py and test_kmix_math.py cover the
// factor and the key-mix maths without a browser; this pair covers what reads them (aggregate, aggregateElite,
// dnFields, kmixStd, renderPulse) and needs one.
//
// <site URL>: any place that serves the page with its data, e.g. https://st331.github.io/wowlogs or a local
// `python3 -m http.server` over a folder holding index.html and the published data files (the payload is data.json.gz, or plain
// data.json while it is under 8 MB).
// PAGE=<file>: serve this local index.html in place of the site's, to check a page before it is deployed.
// CHECK_SRC=<source>: open the page on that source (?src=<source>; "ptr" is the public test realm) in place of
// live. The payload for step 2 is then that source's own: <site>/<source>/data.json(.gz). The views below were
// written for live, and on another source a view that needs what that source does not hold is SKIPPED, counted and
// printed here and in step 2 (it is written into the dump), never walked to check nothing:
//   * every time compare, on a payload with fewer than two resets of data;
//   * "time compare, one region, deaths tab, 5 characters", on a one-region payload (it reads the second region);
//   * "time compare, one key level" (+22), on a payload with no parse at +22 in this reset or the last;
//   * "gear compare", on a payload without item levels (the test realm's builder withholds them);
//   * the four Archon replica views, on a source that does not offer the replica (archon.gg has no test realm).
// And on another source the views of one to seven dungeons take the first dungeons of the payload that hold a timed
// parse: a dungeon whose every run lacks a timer verdict (no timer known to its builder) holds nothing under Timed
// only, and taken first it left "one dungeon" empty and "two dungeons" one. The dungeons passed over are printed. The
// one-dungeon time compare there reads the first of those dungeons where it has something to re-read (a spec in both
// resets at two key mixes; it is printed): the test realm's first held one spec on each side at one key level each,
// so the view checked nothing of the rule. With no such dungeon the view is SKIPPED, and step 2 fails a time compare
// that re-reads nothing on every source. The page counts as loaded there once it shows its count of groups: a small
// payload opens on fewer than six, or none.
// Unset, every view is walked as it always was and the output is what it was.
// Needs Playwright with Chromium (PLAYWRIGHT=<module path> if it is not resolvable as "playwright").
const fs = require('fs');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const [url, out] = process.argv.slice(2);
if (!url || !out) { console.error('usage: node scripts/check_dn_oracle.js <site URL> <dump.json>'); process.exit(2); }
const VIEWS = [
  ['default', ''],
  ['p85, keys 12-24, all runs, every reset', 'state.pctl=85;state.klo=12;state.khi=24;state.timedOnly=false;state.weeksA=new Set(availWeeks);'],
  ['hero talents split', 'state.merge=false;state.weeksA=new Set(availWeeks);'],
  ['time compare', 'state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.compare=true;'],
  ['time compare, p85, keys 10-24, all runs', 'state.pctl=85;state.klo=10;state.khi=24;state.timedOnly=false;state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['time compare, hero talents split', 'state.merge=false;state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['time compare, last reset as A', 'state.weeksA=new Set([1]);state.weeksB=new Set([0]);state.bPicked=true;state.compare=true;'],
  ['time compare, everything kept as A', 'state.weeksA=new Set(availWeeks);state.weeksB=new Set([availWeeks[availWeeks.length-1]]);state.bPicked=true;state.compare=true;'],
  ['time compare, all roles, keys 2-24', 'state.role=new Set();state.klo=2;state.khi=24;state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['time compare, one key level', 'state.klo=22;state.khi=22;state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['time compare, one dungeon', 'state.dun=DU(1);state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['time compare, one region, deaths tab, 5 characters', 'state.reg=new Set([D.regions[1]]);state.tab="deaths";state.minchars=5;state.weeksA=new Set([0]);state.weeksB=new Set([1]);state.bPicked=true;state.compare=true;'],
  ['gear compare', 'GEAR'],
  ['skill compare', 'state.skill=true;state.pctlB=85;state.weeksA=new Set(availWeeks);'],
  ...[2, 3, 4, 5, 6, 7].map(k => [k + ' dungeons', 'state.dun=DU(' + k + ');state.weeksA=new Set(availWeeks);']),
  ['all roles, keys 2-24', 'state.role=new Set();state.klo=2;state.khi=24;state.timedOnly=false;state.weeksA=new Set(availWeeks);'],
  ['tanks, keys 13-19', 'state.role=new Set(["Tank"]);state.klo=13;state.khi=19;state.weeksA=new Set(availWeeks);'],
  ['p10 lens', 'state.pctl=10;state.weeksA=new Set(availWeeks);'],
  ['Archon replica', 'ARCHON'],
  ['Archon replica, 2 dungeons', 'ARCHON;state.dun=DU(2);'],
  ['Archon replica, 4 dungeons', 'ARCHON;state.dun=DU(4);'],
  ['Archon replica, one region', 'ARCHON;state.reg=new Set([D.regions[0]]);'],
];
(async () => {
  const browser = await chromium.launch({ args: (process.env.CHROMIUM_ARGS || '--no-proxy-server --no-sandbox').split(' ') });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errs = [];
  page.on('pageerror', e => { if (!String(e.stack || e).includes('zamimg')) errs.push(String(e.message || e)); });
  await page.route(/zamimg|googleapis|gstatic/, r => r.abort());
  if (process.env.PAGE) {
    const body = fs.readFileSync(process.env.PAGE);
    await page.route(u => /\/(index\.html)?(\?.*)?$/.test(u.pathname + u.search), r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body }));
  }
  const src = process.env.CHECK_SRC || '';
  await page.goto(url.replace(/\/?$/, '/') + 'index.html' + (src ? '?src=' + encodeURIComponent(src) : ''), { waitUntil: 'domcontentloaded' });
  // loaded: the Data Table drawn; on another source, whose opening view may list fewer than six groups (or none), the
  // app shown with its count of groups
  await page.waitForFunction(src => src ? document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent
    : document.querySelectorAll('#tbl tbody tr').length > 5, src, { timeout: 120000 });
  // DU(k): the first k dungeons of the payload; on another source, of those that hold a timed parse, and DU(1), which
  // only the one-dungeon time compare reads, the one picked for it below
  let pick = null;
  const run = js => page.evaluate(([js, src, pick]) => {
    const has = src ? D.dungeons.map((_, d) => { for (let i = 0; i < N; i++) if (R.dun[i] === d && R.timed[i] === 1) return true; return false; }) : null;
    new Function('DU', js)(k => new Set(src && pick && k === 1 ? [pick] : (has ? D.dungeons.filter((_, d) => has[d]) : D.dungeons).slice(0, k))); }, [js, src, pick]);
  const reset = () => page.evaluate(() => { if (state.gear) setGear(false); if (state.skill) setSkill(false); if (state.compare) setCompare(false);
      Object.assign(state, { dnorm: true, pctl: 50, klo: DEF.klo, khi: DEF.khi, timedOnly: DEF.timedOnly, minchars: 1, dun: new Set(), reg: new Set(),
        role: new Set(['DPS']), weeksA: new Set(SCOPE_DEF.weeksA), weeksB: new Set([1]), bPicked: false, compare: false, skill: false, merge: true, tab: 'med' }); render(); });
  const dump = await page.evaluate(() => ({ built: D.built, n: N, outw: [...Array(N).keys()].filter(i => R.rbucket[i] === OUTW),
    elite: { days: ELITE_DAYS, keep: ELITE_KEEP, pctl: ELITE_PCTL, min: ELITE_MIN }, pulseThin: PULSE_THIN, views: [] }));
  let drawn = 0;
  // on another source than live: what each view needs that a one-region, small or level-less payload may not hold
  const skipped = [];
  const lacks = src ? await page.evaluate(() => {
    const at22 = [...Array(N).keys()].some(i => R.key[i] === 22 && (R.rbucket[i] === 0 || R.rbucket[i] === 1));
    const untimed = D.dungeons.filter((_, d) => { for (let i = 0; i < N; i++) if (R.dun[i] === d && R.timed[i] === 1) return false; return true; });
    return { resets: availWeeks.length, regions: D.regions.length, at22, levels: ILVL.has, archon: !!SRC.archon, untimed };
  }) : null;
  if (lacks && lacks.untimed.length) console.log('dungeons passed over by the views of one to seven dungeons on ' + src + ', no timed parse there: ' + lacks.untimed.join(', '));
  // the one-dungeon time compare on another source: the first dungeon holding a timed parse where the view, set as it is
  // walked below, re-reads a period B spec at period A's key mix (the page's own kmixW says whether the two mixes differ;
  // step 2 recomputes every figure of the view without it)
  if (lacks && lacks.resets >= 2) {
    for (const name of await page.evaluate(() => D.dungeons)) {
      if (lacks.untimed.includes(name)) continue;
      await reset();
      const ok = await page.evaluate(name => {
        Object.assign(state, { dun: new Set([name]), weeksA: new Set([0]), weeksB: new Set([1]), bPicked: true, compare: true }); setCompare(true);
        const r = [...FRAME_B.groups].some(([k, b]) => { const a = FRAME_A.groups.get(k); return !!(a && a.ix && b.ix && kmixW(kmixHist(a.ix), kmixHist(b.ix))); });
        setCompare(false); return r; }, name);
      if (ok) { pick = name; break; }
    }
    console.log('time compare, one dungeon, on ' + src + ': ' + (pick ? pick + ', the first dungeon with a period B spec to re-read at period A\'s key mix' : 'no dungeon has a period B spec to re-read'));
  }
  const why = name => !lacks ? null
    : (/^time compare/.test(name) && lacks.resets < 2) ? 'needs two resets of data; this payload holds ' + lacks.resets
    : (/one region/.test(name) && /^time compare/.test(name) && lacks.regions < 2) ? 'reads a second region; this payload holds ' + lacks.regions
    : (name === 'time compare, one key level' && !lacks.at22) ? 'reads key +22; this payload holds no parse there in this reset or the last'
    : (name === 'time compare, one dungeon' && !pick) ? 'no dungeon holds a spec in both resets at two key mixes: nothing to re-read'
    : (name === 'gear compare' && !lacks.levels) ? 'needs item levels; this payload carries none'
    : (/^Archon replica/.test(name) && !lacks.archon) ? 'the replica is not offered on this source'
    : null;
  for (const [name, js] of VIEWS) {
    const w = why(name);
    if (w) { skipped.push({ name, why: w }); console.log(name + ': SKIPPED on ' + src + ' (' + w + ')'); continue; }
    if (await page.evaluate(() => state.elite)) { await page.evaluate(() => document.getElementById('archon').click()); await page.waitForTimeout(300); }
    await reset();
    if (js.startsWith('ARCHON')) { await page.evaluate(() => document.getElementById('archon').click()); await page.waitForTimeout(300); await run(js.slice(7) + ';render();'); }
    else if (js === 'GEAR') await page.evaluate(() => { state.weeksA = new Set(availWeeks); render(); setGear(true); });
    else await run(js + ';if(state.compare) setCompare(true); else if(state.skill) setSkill(true); else render();');
    await page.waitForTimeout(300);
    const d = await page.evaluate(name => {
      const o = { name, kmix: !!state.compare, elite: state.elite, pctl: state.elite ? Math.round(ELITE_PCTL * 100) : state.pctl, pctlB: state.pctlB, merge: state.merge, dnOn: dnOn(),
        dungeons: dnView(), roles: [...state.role], regs: [...state.reg], sides: {} };
      // the rows in view are the page's own selection: this check is about the statistics over them
      const side = (agg, weeks, il) => {
        const s = { rows: [], groups: [] };
        if (!state.elite) { const m = baseMasks(il), cut = periodCut(weeks); for (let i = 0; i < N; i++) if (rowPass(i, m) && periodPass(i, weeks, cut) && !projSkip(i)) s.rows.push(i); }
        for (const [k, g] of agg.groups) s.groups.push({ k, cls: g.cls, spec: g.spec, hero: g.hero, n: g.n, avg: g.avg, med: g.med, qb: g.qb, q30: g.q30, q85: g.q85,
          lavg: g.lavg, lmed: g.lmed, adeaths: g.adeaths, deathless: g.deathless, adj: g.adj, akey: g.akey, dtop: g.dtop, dshare: g.dshare, din: g.din, dout: g.dout, nin: g.nin, nout: g.nout, hot: dmixHot(g),
          floorK: g.floorK, kshare: g.kshare, kpool: g.kpool });
        return s;
      };
      o.sides.A = side(FRAME_A, state.weeksA);
      // Pulse: its own two windows (this reset, the reset before it), whatever the period selection says
      if (!state.elite) { const m = baseMasks(), nowB = weekCounts.has(0) ? 0 : (availWeeks[0] ?? 0), prevB = availWeeks.find(w => w > nowB);
        const P = { now: [], prev: [], entries: [] };
        for (let i = 0; i < N; i++) { if (!rowPass(i, m) || projSkip(i)) continue; const w = R.rbucket[i]; if (w === nowB) P.now.push(i); else if (w === prevB) P.prev.push(i); }
        for (const e of __pulse.values()) P.entries.push({ k: e.key, cls: e.cls, spec: e.spec, hero: e.hero, dps: e.dps, prevMed: e.prevMed, delta: e.delta, nNow: e.nNow, nPrev: e.nPrev, nEff: e.nEff, rn: e.rn, rp: e.rp ?? null, thin: e.thin, verdict: e.verdict.split(' · ')[0] });
        o.pulse = P; }
      if (FRAME_B) o.sides.B = side(FRAME_B, state.compare ? state.weeksB : state.weeksA, gearOn() ? { lo: state.ilob, hi: state.ihib } : undefined);
      // what is DRAWN, held against what is held: the oracle recomputes FRAME_B and __pulse, so a table or a board
      // that printed another figure than those would pass it
      o.drawn = []; o.drawnN = 0;
      if (!state.elite) for (const tr of document.querySelectorAll('#pulse tbody tr')) {
        const e = __pulse.get(+tr.dataset.k), td = tr.querySelectorAll('td')[3], cell = td.textContent.trim(), sp = td.querySelector('span');
        const want = e.delta == null ? 'no baseline yet' : (e.delta >= 0 ? '+' : '') + e.delta.toFixed(1) + '%';
        if (cell !== want) o.drawn.push('Pulse ' + e.cls + ' ' + e.spec + ': the board prints ' + cell + ', the entry holds ' + want);
        const title = (sp && sp.getAttribute('title')) || '', n = Math.floor(e.nEff + 1e-6), at = ' at this reset\u2019s key levels';
        // written out again here, not taken from the page: 25 parses or more are thin by what they count as; fewer print what they count as when that is fewer
        const wantT = !(e.delta != null && e.thin) ? '' : e.nPrev >= PULSE_THIN ? 'thin baseline: ' + fmtInt(e.nPrev) + ' parses last reset count as ' + fmtInt(n) + at
          : 'thin baseline: only ' + fmtInt(e.nPrev) + (e.nPrev === 1 ? ' parse' : ' parses') + ' last reset' + (n < e.nPrev ? ', counting as ' + fmtInt(n) + at : '');
        if (e.thin && n >= PULSE_THIN) o.drawn.push('Pulse ' + e.cls + ' ' + e.spec + ': marked thin while its parses count as ' + n);
        if (title !== wantT) o.drawn.push('Pulse ' + e.cls + ' ' + e.spec + ': the change is titled "' + title + '", the entry gives "' + wantT + '"');
        o.drawnN += 2;
      }
      if (state.compare && state.tab === 'med') {
        const cB = [...document.querySelectorAll('#tbl thead th')].findIndex(th => / B$/.test(th.textContent.trim()) && !/^Parses/.test(th.textContent.trim()));
        for (const tr of document.querySelectorAll('#tbl tbody tr')) { const g = FRAME_B.groups.get(+tr.dataset.k); if (!g || cB < 0) continue;
          const cell = tr.querySelectorAll('td')[cB].textContent.trim();
          if (cell !== fmtInt(g.med)) o.drawn.push('Data Table ' + g.cls + ' ' + g.spec + ': column B prints ' + cell + ', period B holds ' + fmtInt(g.med));
          o.drawnN++; }
        if (cB < 0) o.drawn.push('Data Table: no B column found under Compare: Time');
      }
      return o;
    }, name);
    for (const x of d.drawn) errs.push('[' + name + '] ' + x);
    drawn += d.drawnN;
    console.log(name + ': ' + Object.entries(d.sides).map(([s, v]) => s + ' ' + v.groups.length + ' specs' + (d.elite ? '' : ', ' + v.rows.length + ' rows')).join(' | '));
    dump.views.push(d);
  }
  // the views not walked on another source go into the dump, so step 2 says them too (on live there is no such key)
  if (src) dump.skipped = skipped;
  // a NaN must not pass for "no figure": JSON would write both as null
  fs.writeFileSync(out, JSON.stringify(dump, (k, x) => typeof x === 'number' && Number.isNaN(x) ? 'NaN' : x));
  console.log(drawn + ' drawn cells (Pulse changes and their titles, the Data Table\'s B column) equal what the page holds');
  if (src) console.log(skipped.length + ' of ' + VIEWS.length + ' views skipped on ' + src + (skipped.length ? ': ' + skipped.map(s => s.name).join('; ') : '') + '; ' + (VIEWS.length - skipped.length) + ' walked');
  console.log('page errors: ' + JSON.stringify(errs) + ' | payload built ' + dump.built + ', ' + dump.n + ' rows -> ' + out);
  await browser.close();
  process.exit(errs.length ? 1 : 0);
})().catch(e => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
