#!/usr/bin/env node
// The top bar keeps one row with the Live | PTR switch drawn, at every width from 1366 to 1920 px, in a reader's
// browser: with its scrollbar drawn, and with a lens saved (the ★ chip) or not.
//
//   node scripts/check_bar_page.js <site URL>
//
// The owner reads the page at 1920x1080 and nothing in the bar may wrap or move. Narrow-width rules leave the switch
// its room: the ⚖ chip shows its mark alone up to 1675 px and the wordmark its mark alone up to 1560 px, a lens saved
// or not (2026-12-25). The rules of 2026-12-21 (1580 and 1470 px) were measured the way
// this check then loaded the page: Playwright hides scrollbars unless told otherwise, and no lens was saved. A
// reader's browser draws a 15 or 17 px scrollbar (the page's html{scrollbar-color} gives it Chrome's standard one),
// and there the lens chips and the Compare segment took a second row, cut by the window's top edge, at 1471-1478 and
// 1581-1590 px, and with a lens saved at 1471-1543 and 1581-1656 px (1536 px is a 1920 screen at 125 %). So the
// scrollbar is drawn here, and after the loads below the bar is walked, on each source, through every second width
// from 1366 to 1700 px with a lens saved, without one, and without one in a browser that draws no scrollbar.
// No test reads a width: this check loads the page at each width below, 1080 high, a fresh load
// each, on live and, where the site publishes the test realm (ptr/meta.json with rows), on ?src=ptr. On live the switch
// is drawn once ptr/meta.json answers with rows; where the site publishes none it must not be drawn at all. At each
// width it holds: every child of the bar inside the bar's box (its height and its right edge), no two overlapping, no
// chip, button or label wrapping its words, nothing clipped (a control narrower than what it holds), the bar's content
// no wider or taller than the bar; the Compare segment's border ending at its last button drawn (the test realm holds
// its Gear button out of the segment: held unseen inside it, it read as an empty fourth cell); and the switch, where
// drawn, on the Compare segment's middle line and one bar gap left of the Compare group, as the spacer alone gives way
// to it, at the same place on live and on the test realm at each width (a click on it reloads the page on the other
// source, and the switch must still be under the pointer), and so are the Compare group's label, segment and the slot
// after it; and no two buttons drawn in one segment over each other (a held button shown over "Off").
// PAGE=<file>: serve this local index.html in place of the site's, to check a page before it is deployed.
// Exit 0 when every width holds, 1 when one does not, 2 on a bad call. Needs Playwright with Chromium (PLAYWRIGHT=<module
// path> if it is not resolvable as "playwright"). Requests leave for the site's own host only.
const fs = require('fs');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const [url] = process.argv.slice(2);
if (!url) { console.error('usage: node scripts/check_bar_page.js <site URL>'); process.exit(2); }
const base = url.replace(/\/?$/, '/');
const WIDTHS = [1366, 1400, 1440, 1478, 1495, 1496, 1500, 1536, 1543, 1560, 1561, 1590, 1600, 1608, 1609, 1656, 1675, 1676, 1680, 1920];
const WALK = { from: 1366, to: 1700, step: 2 };
const ARGS = (process.env.CHROMIUM_ARGS || '--no-proxy-server --no-sandbox').split(' ');
const DRAWN = { args: ARGS, ignoreDefaultArgs: ['--hide-scrollbars'] };   // a reader's browser draws its scrollbars
function measure() {
  const bar = document.getElementById('lensbar'), br = bar.getBoundingClientRect();
  const vis = el => { const s = getComputedStyle(el); return s.display !== 'none' && s.visibility !== 'hidden' && el.getClientRects().length > 0; };
  const name = el => el.id || (typeof el.className === 'string' && el.className) || el.tagName.toLowerCase();
  const kids = [...bar.children].filter(el => vis(el) && el.getBoundingClientRect().width > 0).map(el => ({ el, k: name(el), r: el.getBoundingClientRect() }));
  const bad = [];
  for (const b of kids) if (b.r.top < br.top - 0.5 || b.r.bottom > br.bottom + 0.5 || b.r.right > br.right + 0.5) bad.push(b.k + ' outside the bar');
  const byX = kids.slice().sort((a, b) => a.r.left - b.r.left);
  for (let i = 1; i < byX.length; i++) if (byX[i].r.left < byX[i - 1].r.right - 0.5) bad.push(byX[i - 1].k + ' over ' + byX[i].k);
  for (const e of bar.querySelectorAll('.chip,button,.lgl,.wordmark,label')) {
    if (!vis(e) || e.closest('#lens-pop,#pctlb-pop')) continue;
    if (e.getClientRects().length > 1) bad.push(name(e) + ' "' + e.textContent.trim().slice(0, 20) + '" wraps');
  }
  for (const e of bar.querySelectorAll('.seg,.chips,.lens-group,#archon-chip,#dnorm-chip,.wordmark')) {
    if (!vis(e) || e.closest('#lens-pop,#pctlb-pop')) continue;
    if (e.scrollWidth > e.clientWidth + 1) bad.push(name(e) + ' clipped (' + e.scrollWidth + ' in ' + e.clientWidth + ')');
  }
  if (bar.scrollWidth > bar.clientWidth + 1 || bar.scrollHeight > bar.clientHeight + 1) bad.push('the bar overflows (' + bar.scrollWidth + 'x' + bar.scrollHeight + ' in ' + bar.clientWidth + 'x' + bar.clientHeight + ')');
  const sw = document.getElementById('srcseg'), shown = vis(sw);
  let at = null;
  if (shown) {
    const s = sw.getBoundingClientRect(), c = document.getElementById('cmpseg').getBoundingClientRect(), g = document.getElementById('cmp-grp').getBoundingClientRect();
    const gap = parseFloat(getComputedStyle(bar).columnGap) || 0;
    at = +s.left.toFixed(2);
    if (Math.abs((s.top + s.bottom) / 2 - (c.top + c.bottom) / 2) > 0.5) bad.push('the switch is off the Compare segment\'s middle line by ' + ((s.top + s.bottom) / 2 - (c.top + c.bottom) / 2).toFixed(2) + ' px');
    if (Math.abs(g.left - s.right - gap) > 0.5) bad.push('the switch is ' + (g.left - s.right).toFixed(2) + ' px left of the Compare group, the bar\'s gap is ' + gap + ' px');
  }
  for (const sg of bar.querySelectorAll('.seg')) {
    if (!vis(sg)) continue;
    const bs = [...sg.querySelectorAll('button')].filter(vis).map(b => ({ t: b.textContent.trim(), r: b.getBoundingClientRect() }));
    for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++)
      if (bs[i].r.left < bs[j].r.right - 0.5 && bs[j].r.left < bs[i].r.right - 0.5) bad.push(name(sg) + ': "' + bs[i].t + '" and "' + bs[j].t + '" over each other');
  }
  const grp = ['#cmp-grp > .lgl', '#cmpseg', '#axis-slot'].map(q => { const e = document.querySelector(q); return e ? +e.getBoundingClientRect().left.toFixed(2) : null; });
  const cs = document.getElementById('cmpseg'), cr = cs.getBoundingClientRect();
  const drawn = [...cs.querySelectorAll('button')].filter(vis).map(b => b.getBoundingClientRect().right);
  const end = drawn.length ? Math.max(...drawn) : cr.left, bw = parseFloat(getComputedStyle(cs).borderRightWidth) || 0;
  if (cr.right - bw - end > 0.5) bad.push('the Compare segment runs ' + (cr.right - bw - end).toFixed(2) + ' px past its last button drawn');
  return { bad, h: +br.height.toFixed(2), shown, hiddenAttr: sw.hidden, at, grp, src: typeof SRC !== 'undefined' ? SRC.id : null };
}
(async () => {
  const host = new URL(base).hostname;
  let browser = await chromium.launch(DRAWN);
  const body = process.env.PAGE ? fs.readFileSync(process.env.PAGE) : null;
  // does the site publish the test realm: the one question live's page asks of it, asked here the same way
  let offered = false;
  { const ctx = await browser.newContext(); const p = await ctx.newPage();
    const r = await p.request.get(base + 'ptr/meta.json').catch(() => null);
    try { const m = r && r.ok() ? await r.json() : null; offered = !!m && typeof m === 'object' && typeof m.rows === 'number' && m.rows > 0; } catch (e) { offered = false; }
    await ctx.close(); }
  console.log('the site ' + (offered ? 'publishes' : 'does not publish') + ' the test realm (ptr/meta.json)');
  let fails = 0, n = 0;
  const errs = [], at = { '': {}, ptr: {} }, grp = { '': {}, ptr: {} };
  for (const src of offered ? ['', 'ptr'] : ['']) {
    const line = [];
    for (const w of WIDTHS) {
      const ctx = await browser.newContext({ viewport: { width: w, height: 1080 }, deviceScaleFactor: 1 });
      const page = await ctx.newPage();
      page.on('pageerror', e => errs.push((src || 'live') + ' ' + w + ': ' + String(e).slice(0, 160)));
      await page.route('**/*', r => { let h = ''; try { h = new URL(r.request().url()).hostname; } catch (e) {} return h === host ? r.continue() : r.abort(); });
      if (body) await page.route(u => u.hostname === host && /\/(index\.html)?$/.test(u.pathname), r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body }));
      await page.goto(base + 'index.html' + (src ? '?src=' + src : ''), { waitUntil: 'load' });
      await page.waitForFunction(() => document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent, null, { timeout: 120000 });
      // on live the switch is drawn once ptr/meta.json answers, after the payload; where nothing answers, a moment to be sure
      if (!src && offered) await page.waitForFunction(() => !document.getElementById('srcseg').hidden, null, { timeout: 15000 }).catch(() => {});
      else await page.waitForTimeout(1500);
      await page.waitForTimeout(200);
      const m = await page.evaluate(measure);
      if (m.shown !== (offered || !!src)) m.bad.push(m.shown ? 'the switch is drawn though the site publishes no test realm' : 'the switch is not drawn');
      n++; if (m.bad.length) fails++;
      at[src][w] = m.at; grp[src][w] = m.grp;
      line.push(w + (m.bad.length ? ' FAIL ' + m.bad.join('; ') : ' ok') + (m.at != null ? ' (switch at x ' + m.at + ')' : ''));
      await ctx.close();
    }
    console.log((src || 'live') + ': ' + line.join(' | '));
  }
  if (offered) {
    const moved = WIDTHS.filter(w => at[''][w] == null || at.ptr[w] == null || Math.abs(at[''][w] - at.ptr[w]) > 0.5);
    if (moved.length) { fails++; console.log('FAIL the switch moves between live and the test realm at ' + moved.map(w => w + ' px (' + at[''][w] + ' and ' + at.ptr[w] + ')').join(', ')); }
    else console.log('the switch sits at the same place on live and on the test realm at all ' + WIDTHS.length + ' widths');
    const grpMoved = WIDTHS.filter(w => !grp[''][w] || !grp.ptr[w] || grp[''][w].some((x, i) => x == null || grp.ptr[w][i] == null || Math.abs(x - grp.ptr[w][i]) > 0.5));
    if (grpMoved.length) { fails++; console.log('FAIL the Compare group moves between live and the test realm at ' + grpMoved.map(w => w + ' px (' + JSON.stringify(grp[''][w]) + ' and ' + JSON.stringify(grp.ptr[w]) + ')').join(', ')); }
    else console.log("the Compare group's label, segment and slot sit at the same place on both sources at all " + WIDTHS.length + ' widths');
  }
  // the walks: one load per source and state, the window resized through the widths (the bar's rules are the window's)
  const walk = async (src, lens, bars) => {
    const ctx = await browser.newContext({ viewport: { width: WALK.to, height: 1080 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(v => { try { if (v) localStorage.setItem('wowlogs.lens.me', v); else localStorage.removeItem('wowlogs.lens.me'); } catch (e) {} }, lens);
    const page = await ctx.newPage(); const what = (src || 'live') + (lens ? ', a lens saved' : ', no lens saved') + (bars ? '' : ', no scrollbar drawn');
    page.on('pageerror', e => errs.push(what + ': ' + String(e).slice(0, 160)));
    await page.route('**/*', r => { let h = ''; try { h = new URL(r.request().url()).hostname; } catch (e) {} return h === host ? r.continue() : r.abort(); });
    if (body) await page.route(u => u.hostname === host && /\/(index\.html)?$/.test(u.pathname), r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body }));
    await page.goto(base + 'index.html' + (src ? '?src=' + src : ''), { waitUntil: 'load' });
    await page.waitForFunction(() => document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent, null, { timeout: 120000 });
    if (!src && offered) await page.waitForFunction(() => !document.getElementById('srcseg').hidden, null, { timeout: 15000 }).catch(() => {});
    else await page.waitForTimeout(1500);
    const st = await page.evaluate(() => ({ me: !document.getElementById('lens-me').hidden, bar: innerWidth - document.documentElement.clientWidth }));
    const bad = []; let widths = 0;
    if (st.me !== !!lens) bad.push('the ★ chip is ' + (st.me ? '' : 'not ') + 'drawn');
    if (bars && st.bar < 1) bad.push('this browser drew no scrollbar: the walk would not be a reader\'s');
    for (let w = WALK.from; w <= WALK.to; w += WALK.step) {
      await page.setViewportSize({ width: w, height: 1080 }); await page.waitForTimeout(40);
      const m = await page.evaluate(measure); widths++;
      if (m.bad.length) bad.push(w + ' px: ' + m.bad.slice(0, 3).join('; '));
    }
    await ctx.close(); n++; if (bad.length) fails++;
    console.log((bad.length ? 'FAIL ' : 'ok   ') + 'walk, ' + what + ' (scrollbar ' + st.bar + ' px): ' + widths + ' widths ' + WALK.from + '-' + WALK.to
      + (bad.length ? ': ' + bad.length + ' with a fault: ' + bad.slice(0, 6).join(' | ') : ', one row at each'));
  };
  for (const src of offered ? ['', 'ptr'] : ['']) for (const lens of ['85', null]) await walk(src, lens, true);
  await browser.close();
  browser = await chromium.launch({ args: ARGS });   // Playwright's own default: scrollbars hidden, as a browser with overlay scrollbars lays the page out
  for (const src of offered ? ['', 'ptr'] : ['']) await walk(src, null, false);
  if (errs.length) { fails++; console.log('page errors: ' + JSON.stringify(errs)); }
  console.log((fails ? 'FAIL ' : 'PASS ') + n + ' loads' + (offered ? ', the switch drawn on each' : ', no switch drawn') + '; ' + fails + ' with a fault in the bar');
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
