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
// And the bar stands still when the page begins or ceases to scroll (2026-12-26): at 1920x1080 the rankings scroll and
// the Character screen does not, and in a taller window the page as it opens does not scroll until the Data Table is
// opened; the switch, the Compare group and the bar's right edge stood 15 px further right wherever no scrollbar was
// drawn. The page's scrollbar is always there now (html{overflow-y:scroll}), idle on a page too short to scroll;
// four windows on each source (1440x900 among them, where a rule for small windows would show) are taken through
// those steps, a Spec Frame and the lens popover opened and closed, each tab of the Character screen (its Talents
// tab scrolls at 1920x1080, the others do not) and Compare: Time switched on and off among them; and on the long
// page of the Data Table, scrolled 400 px, the bar stays at the window's top and the strip under it (with the
// root's overflow set, any overflow on body would make body their scroller). A window in which the page
// neither begins nor ceases to scroll judges nothing. Two more loads stand in for a browser that does not know
// scrollbar-color (Safari before 26.2), which draws the page's own 10 px scrollbar: with scrollbar-color taken off
// this browser draws it too, and there its room must be those 10 px throughout and its track and corner the page's
// own colour (WebKit paints its window's white under the page's scrollbar, and reads the parts from body). What
// WebKit itself draws, this browser cannot show: scripts/check_webkit_page.py loads the page in that engine. The
// walk without a scrollbar is this browser as Playwright leaves it, its scrollbars hidden and taking no room.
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
    // a browser whose scrollbars lie over the page keeps no room for them, and this one with its scrollbars hidden
    // keeps none either (it kept 15 px under html{scrollbar-gutter:stable}, which the page no longer uses)
    const st = await page.evaluate(() => ({ me: !document.getElementById('lens-me').hidden, bar: innerWidth - document.documentElement.clientWidth, room: innerWidth - Math.round(document.documentElement.getBoundingClientRect().width) }));
    const bad = []; let widths = 0;
    if (st.me !== !!lens) bad.push('the ★ chip is ' + (st.me ? '' : 'not ') + 'drawn');
    if (bars && st.bar < 1) bad.push('this browser drew no scrollbar: the walk would not be a reader\'s');
    if (!bars && st.room !== 0) bad.push('the page is laid out ' + st.room + ' px short of the window: the walk would not be a browser whose scrollbars lie over the page');
    for (let w = WALK.from; w <= WALK.to; w += WALK.step) {
      await page.setViewportSize({ width: w, height: 1080 }); await page.waitForTimeout(40);
      const m = await page.evaluate(measure); widths++;
      if (m.bad.length) bad.push(w + ' px: ' + m.bad.slice(0, 3).join('; '));
    }
    await ctx.close(); n++; if (bad.length) fails++;
    console.log((bad.length ? 'FAIL ' : 'ok   ') + 'walk, ' + what + ' (scrollbar ' + st.bar + ' px, its room ' + st.room + ' px): ' + widths + ' widths ' + WALK.from + '-' + WALK.to
      + (bad.length ? ': ' + bad.length + ' with a fault: ' + bad.slice(0, 6).join(' | ') : ', one row at each'));
  };
  for (const src of offered ? ['', 'ptr'] : ['']) for (const lens of ['85', null]) await walk(src, lens, true);
  // The page beginning and ceasing to scroll: the bar stands where it stood. At 1920x1080 the rankings scroll and the
  // Character screen does not; in a taller window the page as it opens does not scroll and the Data Table, opened,
  // makes it. The bar's right half stood 15 px further right wherever no scrollbar was drawn (owner, 2026-12-26:
  // "Fix bar shift"); the page's scrollbar is always there now (html{overflow-y:scroll}). One load per source and
  // window; a window in which the page neither begins nor ceases to scroll judges nothing, and one at least must judge.
  let judged = 0, shifted = 0;
  const still = async (src, W, H, standin) => {
    const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
    const page = await ctx.newPage(); const what = (src || 'live') + ', ' + W + 'x' + H + (standin ? ', a browser that does not know scrollbar-color stood in for' : '');
    page.on('pageerror', e => errs.push(what + ': ' + String(e).slice(0, 160)));
    await page.route('**/*', r => { let h = ''; try { h = new URL(r.request().url()).hostname; } catch (e) {} return h === host ? r.continue() : r.abort(); });
    if (body) await page.route(u => u.hostname === host && /\/(index\.html)?$/.test(u.pathname), r => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body }));
    await page.goto(base + 'index.html' + (src ? '?src=' + src : ''), { waitUntil: 'load' });
    await page.waitForFunction(() => document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent, null, { timeout: 120000 });
    if (!src && offered) await page.waitForFunction(() => !document.getElementById('srcseg').hidden, null, { timeout: 15000 }).catch(() => {});
    else await page.waitForTimeout(1500);
    // Such a browser (Safari before 26.2) draws the page's own 10 px scrollbar (::-webkit-scrollbar). With
    // scrollbar-color taken off this browser draws it too: its room must be the page's 10 px, and its track and its
    // corner, read on body as WebKit reads them, the page's own colour (WebKit paints white under them, this browser
    // the page: only the rule can be read here, the paint is scripts/check_webkit_page.py's to see).
    let room = null; const own = [];
    if (standin) {
      await page.addStyleTag({ content: 'html{scrollbar-color:auto}' }); await page.waitForTimeout(150);
      const o = await page.evaluate(() => { const c = document.createElement('i'); c.style.color = 'var(--bg0)'; document.body.appendChild(c); const bg0 = getComputedStyle(c).color; c.remove();
        return { bg0, track: getComputedStyle(document.body, '::-webkit-scrollbar-track').backgroundColor, corner: getComputedStyle(document.body, '::-webkit-scrollbar-corner').backgroundColor, bar: innerWidth - document.documentElement.clientWidth }; });
      if (o.bar !== 10) own.push('the page\'s own scrollbar is not drawn: ' + o.bar + ' px taken, not its 10');
      if (o.track !== o.bg0) own.push('the track of the page\'s own scrollbar is ' + o.track + ', not the page\'s ' + o.bg0);
      if (o.corner !== o.bg0) own.push('the corner of the page\'s own scrollbars is ' + o.corner + ', not the page\'s ' + o.bg0);
    }
    const pos = () => page.evaluate(() => { const de = document.documentElement, x = q => { const e = document.querySelector(q); return e && e.getClientRects().length ? +e.getBoundingClientRect().left.toFixed(2) : null; };
      return { scrolls: de.scrollHeight > de.clientHeight, room: innerWidth - Math.round(de.getBoundingClientRect().width), at: ['#lens-grp', '#lens-read', '#archon-chip', '#dnorm-chip', '#srcseg', '#cmp-grp', '#cmpseg'].map(x).concat(+document.getElementById('lensbar').getBoundingClientRect().right.toFixed(2)) }; });
    const steps = [['as it opens', await pos()]];
    await page.click('.sec[data-sec="breakdown"]'); await page.waitForTimeout(400); steps.push(['the Data Table opened', await pos()]);
    // the long page scrolled: the sticky bars stay with the window (they would not, were body given an overflow of its own)
    const sticky = await page.evaluate(async () => { scrollTo({ top: 400, left: 0, behavior: 'instant' }); await new Promise(r => setTimeout(r, 250));
      const b = document.getElementById('lensbar').getBoundingClientRect(), s = document.getElementById('strip').getBoundingClientRect();
      const o = { y: Math.round(scrollY), bar: +b.top.toFixed(2), strip: +(s.top - b.bottom).toFixed(2), shown: s.height > 0 };
      scrollTo({ top: 0, left: 0, behavior: 'instant' }); await new Promise(r => setTimeout(r, 150)); return o; });
    await page.click('.sec[data-sec="breakdown"]'); await page.waitForTimeout(400); steps.push(['folded again', await pos()]);
    await page.evaluate(() => openFrame(CHART_KEYS[1])); await page.waitForTimeout(400); steps.push(['a Spec Frame opened', await pos()]);
    await page.evaluate(() => closeFrame()); await page.waitForTimeout(300); steps.push(['closed', await pos()]);
    for (const name of ['the lens popover opened', 'the lens popover closed']) { await page.evaluate(() => document.getElementById('lens-read').click()); await page.waitForTimeout(300); steps.push([name, await pos()]); }
    // the owner's own case is the rankings to the Character screen: a load in which the screen is not entered, or its
    // builds never arrive, has not looked at it and is a fault, not a pass (it passed in silence: found by review)
    const inScreen = await page.evaluate(() => { state.frameKey = CHART_KEYS[0]; enterScreen(); return !!state.screen; });
    let notSeen = inScreen ? null : 'the Character screen was not entered';
    if (inScreen) {
      const built = await page.waitForFunction(() => typeof BUILDSC !== 'undefined' && !!BUILDSC, null, { timeout: 30000 }).then(() => true, () => false); await page.waitForTimeout(600);
      if (!built) notSeen = 'the Character screen\'s builds did not arrive in 30 s';
      steps.push(['the Character screen', await pos()]);
      // each of its tabs: at 1920x1080 Talents scrolls and the others do not
      for (const t of await page.evaluate(() => [...document.querySelectorAll('#cs-tabs button')].filter(b => b.getClientRects().length && !b.classList.contains('on')).map(b => b.dataset.t))) {
        await page.evaluate(t => { const b = [...document.querySelectorAll('#cs-tabs button')].find(b => b.dataset.t === t); if (b) b.click(); }, t); await page.waitForTimeout(500); steps.push(['its tab ' + t, await pos()]); }
      await page.evaluate(() => exitScreen()); await page.waitForTimeout(500); steps.push(['back on the rankings', await pos()]);
      // Compare: Time, where the source holds two resets to compare (the button is drawn and can be pressed)
      const press = a => page.evaluate(a => { const b = document.querySelector('#cmpseg button[data-a="' + a + '"]'); if (!b || !b.getClientRects().length || b.disabled) return false; b.click(); return true; }, a);
      if (await press('time')) {
        await page.waitForTimeout(400); steps.push(['Compare: Time on', await pos()]);
        await page.evaluate(() => { state.frameKey = CHART_KEYS[0]; enterScreen(); }); await page.waitForTimeout(900); steps.push(['the Character screen under it', await pos()]);
        await page.evaluate(() => exitScreen()); await press('off'); await page.waitForTimeout(500); steps.push(['back, Compare off', await pos()]);
      }
    }
    await ctx.close(); n++;
    const first = steps[0][1], names = ['the lens group', 'the lens readout', 'the Archon chip', 'the ⚖ chip', 'the switch', 'the Compare group', 'the Compare segment', 'the bar\'s right edge'];
    const moved = own.slice();
    for (const [name, p] of steps.slice(1)) p.at.forEach((v, i) => { if (v != null && first.at[i] != null && Math.abs(v - first.at[i]) > 0.5) moved.push(name + ': ' + names[i] + ' at ' + v + ', was at ' + first.at[i]); });
    const flips = steps.slice(1).filter(([, p], i) => p.scrolls !== steps[i][1].scrolls).length;
    room = [...new Set(steps.map(([, p]) => p.room))];
    if (room.length > 1) moved.push('the scrollbar\'s room is ' + room.join(' and ') + ' px in turn');
    if (notSeen) moved.push(notSeen);
    if (sticky.y > 0 && (Math.abs(sticky.bar) > 0.5 || (sticky.shown && Math.abs(sticky.strip) > 0.5))) moved.push('on the long page scrolled ' + sticky.y + ' px the top bar stands at ' + sticky.bar + ' px and the strip ' + sticky.strip + ' px under it: they do not stay with the window');
    const tale = steps.map(([name, p]) => name + (p.scrolls ? ' (scrolls)' : ' (does not scroll)')).join(', ');
    if (moved.length) { fails++; shifted++; } else if (flips) judged++;
    console.log((moved.length ? 'FAIL ' : flips ? 'ok   ' : 'not judged  ') + 'the page beginning and ceasing to scroll, ' + what + ': '
      + (moved.length ? moved.length + ' faults: ' + moved.slice(0, 4).join(' | ') : flips ? 'the bar stands still through ' + flips + ' such changes, the scrollbar\'s room ' + room[0] + ' px throughout' : 'the page neither began nor ceased to scroll') + ' — ' + tale);
  };
  for (const src of offered ? ['', 'ptr'] : ['']) for (const [W, H] of [[1920, 1080], [1920, 1400], [2560, 1440], [1440, 900]]) await still(src, W, H);
  for (const [W, H] of [[1920, 1080], [2560, 1440]]) await still('', W, H, true);
  if (!judged && !shifted) { fails++; console.log('FAIL the page beginning and ceasing to scroll: in no window tried did it do either, so nothing was judged'); }
  await browser.close();
  browser = await chromium.launch({ args: ARGS });   // Playwright's own default: scrollbars hidden and taking no room, as a browser whose scrollbars lie over the page lays it out
  for (const src of offered ? ['', 'ptr'] : ['']) await walk(src, null, false);
  if (errs.length) { fails++; console.log('page errors: ' + JSON.stringify(errs)); }
  console.log((fails ? 'FAIL ' : 'PASS ') + n + ' loads' + (offered ? ', the switch drawn on each' : ', no switch drawn') + '; ' + fails + ' with a fault in the bar');
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('CHECK FAILED TO RUN', e); process.exit(1); });
