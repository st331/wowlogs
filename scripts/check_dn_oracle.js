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
  await page.goto(url.replace(/\/?$/, '/') + 'index.html', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.querySelectorAll('#tbl tbody tr').length > 5, null, { timeout: 120000 });
  const run = js => page.evaluate(js => { new Function('DU', js)(k => new Set(D.dungeons.slice(0, k))); }, js);
  const dump = await page.evaluate(() => ({ built: D.built, n: N, outw: [...Array(N).keys()].filter(i => R.rbucket[i] === OUTW),
    elite: { days: ELITE_DAYS, keep: ELITE_KEEP, pctl: ELITE_PCTL, min: ELITE_MIN }, pulseThin: PULSE_THIN, views: [] }));
  let drawn = 0;
  for (const [name, js] of VIEWS) {
    if (await page.evaluate(() => state.elite)) { await page.evaluate(() => document.getElementById('archon').click()); await page.waitForTimeout(300); }
    await page.evaluate(() => { if (state.gear) setGear(false); if (state.skill) setSkill(false); if (state.compare) setCompare(false);
      Object.assign(state, { dnorm: true, pctl: 50, klo: DEF.klo, khi: DEF.khi, timedOnly: DEF.timedOnly, minchars: 1, dun: new Set(), reg: new Set(),
        role: new Set(['DPS']), weeksA: new Set(SCOPE_DEF.weeksA), weeksB: new Set([1]), bPicked: false, compare: false, skill: false, merge: true, tab: 'med' }); render(); });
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
  // a NaN must not pass for "no figure": JSON would write both as null
  fs.writeFileSync(out, JSON.stringify(dump, (k, x) => typeof x === 'number' && Number.isNaN(x) ? 'NaN' : x));
  console.log(drawn + ' drawn cells (Pulse changes and their titles, the Data Table\'s B column) equal what the page holds');
  console.log('page errors: ' + JSON.stringify(errs) + ' | payload built ' + dump.built + ', ' + dump.n + ' rows -> ' + out);
  await browser.close();
  process.exit(errs.length ? 1 : 0);
})().catch(e => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
