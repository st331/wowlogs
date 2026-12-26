// check_talent_page.js: the Talents tab of the published page, spec by spec, in a real browser.
//
//   node scripts/check_talent_page.js <site URL> [Class|Spec,Class|Spec,...]
//   node scripts/check_talent_page.js https://st331.github.io/wowlogs
//
// Owner, 2026-11-21: "the talent build for devourer ... seems wider than other specs like rogue.
// fix this. also add a button to export talents for a selected talent build."
//
// For every spec on the page (or the ones named) at 1920x1080 it opens the Character screen's
// Talents tab and checks
//   * the three panes FIT: no horizontal scroll inside the trees, none on the page;
//   * the spec has at most two hero trees, and its class and spec panes hold no node the
//     talents document lists as hidden from it ("cx");
//   * the lit build's chip carries one export button, a click puts on the clipboard exactly the
//     string builds.json.gz holds for THAT build ("imp"), the button says so and takes its label
//     back; lighting another build moves the button and copies that build's string; the button's
//     title names the game build the string stands on, and no footnote explains the feature;
//   * the button works from the keyboard (Tab to it, Enter);
//   * with the clipboard refused, the string is shown selected under a line naming the build, the
//     button does not say copied, and no chip moves.
// It reads talents.json.gz and builds.json.gz from the same site itself, so what the page shows is
// held against the files and not against the page's own memory. Needs Playwright with Chromium;
// not part of the test loop. Exit status 0 = every check passed. CHROMIUM_ARGS replaces the browser's
// launch arguments (behind an outbound proxy: CHROMIUM_ARGS="--proxy-server=$HTTPS_PROXY --no-sandbox").
// CHECK_SRC=<source> opens the page on that source (?src=<source>; "ptr" is the public test realm) and reads that
// source's own talents.json.gz and builds.json.gz, under <site URL>/<source>/; unset, the page and the files are live's.
// There a spec is read as soon as the lazy talents document has come in: a window the trees cannot be drawn for is
// known then, not after a minute's wait (on live every spec's trees are drawn, and each still has up to a minute).
// On another source than live what does not apply is SKIPPED, counted and printed:
//   * every view, when the source serves no talents.json.gz (the test realm's builder writes none until it holds a
//     trait geometry of its own game build) or no listed build of its builds.json.gz carries node selections
//     ("sel", what the trees are lit from): no trees, no hide list, no import string to hold. The page must then
//     draw no tree on any spec and never ask for the document; exit status 3, as the Folio check's on a site
//     without its sidecar;
//   * a spec whose lens window holds no parse, holds fewer known builds than the source's floor, or holds no listed
//     build carrying node selections: the screen draws no tree for it;
//   * the in-depth export view and the clipboard-refused view, when no spec has four listed builds with a string.
// There the page counts as loaded once it shows its count of groups: a small payload opens on fewer than six, or none.
const { chromium } = require('playwright');
const zlib = require('zlib');

const SITE = (process.argv[2] || '').replace(/\/+$/, '');
if (!SITE) { console.error('usage: node scripts/check_talent_page.js <site URL> [Class|Spec,...]'); process.exit(2); }
const SRC = process.env.CHECK_SRC || '', SRC_QS = SRC ? '?src=' + encodeURIComponent(SRC) : '', SRC_DIR = SRC ? SRC + '/' : '';
const ONLY = process.argv[3] ? process.argv[3].split(',') : null;

async function getJsonGz(page, name) {
  // fetched by the browser, so the same origin, proxy and cache rules as the page's own request
  const b64 = await page.evaluate(async (u) => {
    const r = await fetch(u, { cache: 'no-store' });
    if (!r.ok) return null;
    const a = new Uint8Array(await r.arrayBuffer());
    let s = ''; for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768));
    return btoa(s);
  }, SITE + '/' + name);
  if (b64 == null) return null;
  const raw = Buffer.from(b64, 'base64');
  const txt = (raw[0] === 0x1f && raw[1] === 0x8b) ? zlib.gunzipSync(raw).toString('utf8') : raw.toString('utf8');
  return JSON.parse(txt);
}

(async () => {
  const browser = await chromium.launch({ args: (process.env.CHROMIUM_ARGS || '--no-proxy-server --no-sandbox').split(' ') });
  let bad = 0, n = 0;
  const fail = (m) => { console.log('FAIL ' + m); bad++; };
  const open = async (grant) => {
    const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    if (grant) await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new URL(SITE).origin });
    const page = await ctx.newPage();
    const errs = []; page.on('pageerror', (e) => errs.push(String(e.message || e)));
    await page.goto(SITE + '/index.html' + SRC_QS, { waitUntil: 'domcontentloaded' });
    // loaded: the Data Table drawn; on another source, whose opening view may list fewer than six groups (or none),
    // the app shown with its count of groups
    await page.waitForFunction(src => src ? document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent
      : document.querySelectorAll('#tbl tbody tr').length > 5, SRC, { timeout: 120000 });
    return { ctx, page, errs };
  };
  const enter = async (page, cls, spec) => {
    await page.evaluate(() => { if (state.screen) exitScreen(); state.minchars = 1; state.role = new Set(); state.klo = 2; state.khi = 30; state.weeksA = new Set(availWeeks); render(); });
    await page.waitForTimeout(250);
    const key = await page.evaluate(([c, s]) => { for (const [k, g] of FRAME_A.groups) if (g.cls === c && g.spec === s) return k; return null; }, [cls, spec]);
    if (key == null) return false;
    await page.evaluate((k) => { openFrame(k); }, key); await page.waitForTimeout(250);
    await page.evaluate(() => { enterScreen(); screenTab = 'tal'; renderScreen(); });
    // the document is asked for lazily, by the first spec whose window holds a build with node selections. On another
    // source, once it is in (or was never asked for) the trees are drawn or will not be, so no spec waits out a minute
    // there; on live a spec whose trees are slow to come has the minute it always had
    if (SRC) await page.evaluate(async () => { if (taldocCP) await taldocCP; });
    try { await page.waitForFunction(() => !!document.querySelector('#cs-trees .ttpane'), null, { timeout: SRC ? 5000 : 60000 }); }
    catch (e) {
      if (!SRC) return false;
      return page.evaluate(() => !document.querySelector('#cs-tabs') ? 'no parse in the lens window'
        : document.querySelector('#charscreen .cs-thin') ? 'fewer known builds in the lens window than the source\'s floor'
        : 'no listed build with node selections in the lens window');
    }
    await page.waitForTimeout(500);
    return true;
  };
  const skips = new Map(); const skip = (why, sk) => { if (!skips.has(why)) skips.set(why, []); skips.get(why).push(sk); };
  const lit = (page) => page.evaluate(() => {
    const on = document.querySelector('#cs-bldchips .bldchip.on');
    return { s: (typeof screenBuild === 'number' && screenBuild >= 0) ? __csBldS[screenBuild] : null,
      btns: [...document.querySelectorAll('#cs-bldchips [data-copy]')].map((b) => b.closest('.bldchip') === on),
      label: on && on.querySelector('[data-copy]') ? on.querySelector('[data-copy]').textContent : null };
  });

  const { ctx, page, errs } = await open(true);
  const talents = await getJsonGz(page, SRC_DIR + 'talents.json.gz');
  const builds = await getJsonGz(page, SRC_DIR + 'builds.json.gz');
  // the trees are lit from a listed build's node selections: a source whose builds carry none can draw no tree, whatever
  // document it serves
  const nSel = builds ? Object.values(builds.specs || {}).reduce((a, s) => a + (s.builds || []).filter((b) => b && Array.isArray(b.sel) && b.sel.length).length, 0) : 0;
  if (SRC && builds && (!talents || !nSel)) {
    // nothing of this check applies: the page must draw no tree on any spec, draws its table of builds instead, and
    // never asks for the document (a request for it would answer 404 where none is served)
    const why = !talents ? 'no talents.json.gz' : 'no listed build in builds.json.gz carries node selections';
    const specsOn = await page.evaluate(() => [...FRAME_A.groups.values()].length);
    let drawn = 0, tables = 0, thin = 0, none = 0;
    for (const sk of Object.keys(builds.specs).sort()) {
      const [cls, spec] = sk.split('|');
      await page.evaluate(() => { if (state.screen) exitScreen(); state.minchars = 1; state.role = new Set(); state.klo = 2; state.khi = 30; state.weeksA = new Set(availWeeks); render(); });
      const key = await page.evaluate(([c, s]) => { for (const [k, g] of FRAME_A.groups) if (g.cls === c && g.spec === s) return k; return null; }, [cls, spec]);
      if (key == null) continue;
      // the builds sidecar is asked for with the first screen: the tab is read once it has landed (read before, the first
      // spec counted as "no tab" for want of a file still on its way)
      await page.evaluate(async (k) => { openFrame(k); enterScreen();
        const w0 = Date.now(); while (!(BUILDSC || buildsDead) && Date.now() - w0 < 60000) await new Promise((r) => setTimeout(r, 50));
        screenTab = 'tal'; renderScreen(); }, key);
      await page.evaluate(async () => { if (taldocCP) await taldocCP; });
      const st = await page.evaluate(() => ({ trees: !!document.querySelector('#cs-trees .ttpane'), table: !!document.querySelector('.cs-tal'), thin: !!document.querySelector('#charscreen .cs-thin'), tabs: !!document.querySelector('#cs-tabs') }));
      if (st.trees) { drawn++; fail(sk + ': a tree is drawn and ' + (talents ? 'no listed build carries node selections' : 'the source serves no talents document')); }
      else if (st.table) tables++; else if (st.thin) thin++; else none++;
    }
    if (await page.evaluate(() => !!taldocCP)) fail('the page asked for the talents document: ' + why);
    if (errs.length) fail('page errors: ' + JSON.stringify(errs.slice(0, 3)));
    console.log('site ' + SITE + ', source ' + SRC + ': ' + why + '. SKIPPED, all of this check\'s views do not apply there: the trees fit, '
      + 'the hide list, export per spec, the in-depth export view, the clipboard-refused view (' + Object.keys(builds.specs).length + ' specs in builds.json.gz)');
    console.log('instead: ' + (tables + thin + none + drawn) + ' specs opened on the Talents tab, no tree on ' + (tables + thin + none) + ' (the table of builds on ' + tables + ', a thin sentence on ' + thin + ', no tab on ' + none + ')'
      + (specsOn ? '' : '; no spec in view'));
    console.log(bad ? `FAIL (${bad})` : 'SKIP  the Talents tab\'s trees and export: ' + why + ' on this source');
    await browser.close();
    process.exit(bad ? 1 : 3);
  }
  if (!talents || !builds) { console.log('FAIL the site serves no talents.json.gz or no builds.json.gz'); process.exit(1); }
  const specs = (ONLY || Object.keys(talents.trees).sort());
  const withCx = Object.values(talents.trees).filter((t) => Array.isArray(t.cx) && t.cx.length).length;
  const nImp = Object.values(builds.specs).reduce((a, s) => a + (s.builds || []).filter((b) => b && b.imp).length, 0);
  const nHash = Object.values(builds.specs).reduce((a, s) => a + (s.builds || []).filter((b) => b && String(b.s).startsWith('t:')).length, 0);
  const games = [...new Set(Object.values(builds.specs).map((s) => s.game).filter(Boolean))];
  console.log(`site ${SITE}: ${Object.keys(talents.trees).length} specs in the talents document, ${withCx} with a hide list; `
    + `${nImp} of ${nHash} listed builds carry an import string, written for game build ${games.join(', ') || 'unknown'}`);

  let exported = 0, wide = [], heroMax = 0;
  for (const sk of specs) {
    const [cls, spec] = sk.split('|');
    const t = talents.trees[sk];
    if (!t) { fail(`${sk}: not in the talents document`); continue; }
    const entered = await enter(page, cls, spec);
    if (entered !== true) {
      if (!SRC) { console.log(`skip ${sk}: not on the page in this view`); continue; }
      const why = entered === false ? 'not on the page in this view' : entered;
      console.log(`skip ${sk}: ${why}`); skip(why, sk); continue;
    }
    n++;
    const heroes = Object.keys(t.hero || {});
    heroMax = Math.max(heroMax, heroes.length);
    if (heroes.length > 2) fail(`${sk}: ${heroes.length} hero trees in the document (${heroes.join(', ')})`);
    const m = await page.evaluate(() => {
      const el = document.getElementById('cs-trees'), host = document.getElementById('charscreen');
      return { cls: el.className, scrollW: el.scrollWidth, clientW: el.clientWidth, hostW: host.clientWidth,
        // the page against the edge its content has (the root's own box), not the window: the page's scrollbar is
        // always there (html{overflow-y:scroll}), so a page up to 15 px too wide would still be narrower than the window
        docW: document.documentElement.scrollWidth, winW: Math.ceil(document.documentElement.getBoundingClientRect().width),
        ids: [...el.querySelectorAll('.ttn[data-nd]')].map((x) => +x.dataset.nd),
        panes: [...el.querySelectorAll('.ttpane')].map((p) => Math.round(p.getBoundingClientRect().width)) };
    });
    const fits = m.scrollW <= m.clientW + 1 && m.docW <= m.winW + 1 && !/\bovf\b/.test(m.cls);
    if (!fits) { wide.push(sk); fail(`${sk}: the trees do not fit (scroll ${m.scrollW} in ${m.clientW}, page ${m.docW} in ${m.winW}, class "${m.cls}")`); }
    const hidden = new Set((t.cx || []).map(Number));
    const shown = m.ids.filter((id) => hidden.has(id));
    if (shown.length) fail(`${sk}: ${shown.length} nodes the document hides from this spec are on screen (${shown.slice(0, 5)})`);
    // the export button
    const vocab = builds.specs[sk];
    const st = await lit(page);
    const vb = vocab && st.s ? (vocab.builds || []).find((b) => b && b.s === st.s) : null;
    if (vb && vb.imp) {
      if (st.btns.length !== 1 || st.btns[0] !== true) { fail(`${sk}: ${st.btns.length} export buttons, on the lit chip: ${JSON.stringify(st.btns)}`); continue; }
      await page.click('#cs-bldchips .bldchip.on [data-copy]'); await page.waitForTimeout(250);
      const clip = await page.evaluate(() => navigator.clipboard.readText());
      const said = await page.evaluate(() => document.querySelector('#cs-bldchips .bldchip.on [data-copy]').textContent);
      if (clip !== vb.imp) fail(`${sk}: the clipboard holds ${clip.slice(0, 30)}… and the file says ${vb.imp.slice(0, 30)}…`);
      else if (said !== 'copied') fail(`${sk}: the string was copied and the button says "${said}"`);
      else exported++;
    } else if (st.btns.length) fail(`${sk}: an export button on a build the file holds no string for`);
  }
  // one spec in depth: the label comes back, another build moves the button, the button's title names the game build
  const deep = specs.find((sk) => builds.specs[sk] && (builds.specs[sk].builds || []).filter((b) => b && b.imp).length > 3);
  if (deep) {
    const badBefore = bad;   // the closing line is printed only when none of the checks in this block failed
    const [cls, spec] = deep.split('|');
    await enter(page, cls, spec);
    await page.click('#cs-bldchips .bldchip.on [data-copy]'); await page.waitForTimeout(1700);
    const back = await page.evaluate(() => document.querySelector('#cs-bldchips .bldchip.on [data-copy]').textContent);
    if (back !== 'export') fail(`${deep}: the label did not come back ("${back}")`);
    const first = await page.evaluate(() => navigator.clipboard.readText());
    await page.click('#cs-bldchips .bldchip[data-bld="2"]'); await page.waitForTimeout(500);
    const st = await lit(page);
    const vb = (builds.specs[deep].builds || []).find((b) => b && b.s === st.s);
    await page.click('#cs-bldchips .bldchip.on [data-copy]'); await page.waitForTimeout(250);
    const second = await page.evaluate(() => navigator.clipboard.readText());
    if (!(st.btns.length === 1 && st.btns[0] && vb && second === vb.imp && second !== first)) fail(`${deep}: lighting Build 3 did not move the export to that build`);
    // from the keyboard: focus on the button, Enter. The chip around it must not take the key.
    await page.waitForTimeout(1700);
    await page.evaluate(() => navigator.clipboard.writeText('not the string'));
    await page.focus('#cs-bldchips .bldchip.on [data-copy]');
    await page.keyboard.press('Enter'); await page.waitForTimeout(300);
    const keyed = await page.evaluate(() => navigator.clipboard.readText());
    const keyedLab = await page.evaluate(() => { const b = document.querySelector('#cs-bldchips .bldchip.on [data-copy]'); return b ? b.textContent : null; });
    if (!(vb && keyed === vb.imp && keyedLab === 'copied')) fail(`${deep}: Enter on the export button did not copy the lit build's string (clipboard "${keyed.slice(0, 24)}", label "${keyedLab}")`);
    // the page explains nothing under the trees any more (owner, 2026-11-26); the game build the string stands on
    // is on the button's own title
    const title = await page.evaluate(() => document.querySelector('#cs-bldchips .bldchip.on [data-copy]').title);
    const prose = await page.evaluate(() => [...document.querySelectorAll('#charscreen .cs-foot')].map((f) => f.textContent.trim()).filter((x) => /import strings|logged talents|picked talents/.test(x)));
    if (builds.specs[deep].game && !title.endsWith(' · game build ' + builds.specs[deep].game)) fail(`${deep}: the export button's title does not name game build ${builds.specs[deep].game}: "${title.slice(-60)}"`);
    if (prose.length) fail(`${deep}: an explanatory footnote is back under the trees: "${prose[0].slice(0, 80)}"`);
    if (bad === badBefore) console.log(`in depth (${deep}): the label returns, Build 3 exports its own string, Enter on the button copies it, the button's title names game build ${builds.specs[deep].game || 'unknown'}`);
  }
  if (errs.length) fail('page errors: ' + JSON.stringify(errs.slice(0, 3)));
  await ctx.close();

  if (deep) {   // the clipboard refused
    const r = await open(false);
    const [cls, spec] = deep.split('|');
    await enter(r.page, cls, spec);
    await r.page.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('denied')); });
    const where = () => r.page.evaluate(() => [...document.querySelectorAll('#cs-bldchips .bldchip')].map((c) => { const q = c.getBoundingClientRect(); return [Math.round(q.left), Math.round(q.top), Math.round(q.width)]; }));
    const before = await where();
    await r.page.click('#cs-bldchips .bldchip.on [data-copy]'); await r.page.waitForTimeout(300);
    const during = await where();
    const fb = await r.page.evaluate(() => { const b = document.querySelector('#cs-impbox'), l = document.querySelector('#cs-implab');
      return b ? { val: b.value, sel: b.selectionEnd - b.selectionStart, focus: document.activeElement === b, cap: l ? l.textContent : '',
        inRow: !!b.closest('tr'), n: screenBuild + 1,
        lab: document.querySelector('#cs-bldchips .bldchip.on [data-copy]').textContent, s: __csBldS[screenBuild] } : null; });
    const vb = fb && (builds.specs[deep].builds || []).find((b) => b && b.s === fb.s);
    if (!(fb && vb && fb.val === vb.imp && fb.sel === fb.val.length && fb.focus && fb.lab === 'below' && !fb.inRow)) fail(`${deep}: with the clipboard refused the string is not handed over selected: ${JSON.stringify(fb && { len: fb.val.length, sel: fb.sel, lab: fb.lab })}`);
    else if (fb.cap.indexOf('Import string of Build ' + fb.n) !== 0) fail(`${deep}: the line over the string does not name the build: "${fb.cap.slice(0, 60)}"`);
    else if (JSON.stringify(before) !== JSON.stringify(during)) fail(`${deep}: the chips moved when the copy was refused`);
    else console.log(`clipboard refused (${deep}): the string is shown selected under "Import string of Build ${fb.n} …", the button says "below", no chip moved`);
    if (r.errs.length) fail('page errors: ' + JSON.stringify(r.errs.slice(0, 3)));
    await r.ctx.close();
  }

  console.log(`${n} specs opened at 1920x1080: ${n - wide.length} fit their panes, at most ${heroMax} hero trees each; `
    + `export copied the file's own string for ${exported} lit builds`);
  if (SRC) {
    const k = [...skips.values()].reduce((a, l) => a + l.length, 0);
    console.log(`${k} specs SKIPPED on ${SRC}` + (k ? ': ' + [...skips].map(([why, l]) => l.length + ' with ' + why).join('; ') : '')
      + (deep ? '' : '; the in-depth export view and the clipboard-refused view SKIPPED: no spec has four listed builds that carry an import string'));
    if (!n) fail('no spec drew its trees on ' + SRC + ': nothing of the trees was held');
  }
  console.log(bad ? `FAIL (${bad})` : 'PASS  the Talents tab: every spec fits, and export hands over the build\'s own import string');
  await browser.close();
  process.exit(bad ? 1 : 0);
})().catch((e) => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
