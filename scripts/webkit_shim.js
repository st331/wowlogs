// The browser checks in WebKit, Safari's engine, which the owner reads the page in (2026-12-26: "I use Safari"):
// the part of Playwright's API those checks use, driving WebKitGTK through scripts/webkit_driver.py, one process a page.
//
//   PLAYWRIGHT=$PWD/scripts/webkit_shim.js node scripts/check_text_overlap.js <site URL>
//   PLAYWRIGHT=$PWD/scripts/webkit_shim.js node scripts/check_bar_page.js <site URL>
//   PLAYWRIGHT=$PWD/scripts/webkit_shim.js node scripts/check_dn_oracle.js <site URL> <dump.json>
//
// Those three read PLAYWRIGHT; the Talents, Folio and Gear checks ask for more of the API than is here. Clicks,
// hovers and key presses are the X server's own events (xdotool), so the page gets what a reader's hand gives.
// The system's scrollbars are always shown where a check asks for drawn scrollbars (ignoreDefaultArgs
// --hide-scrollbars) and lie over the page where it does not. WK_OFF=CSSScrollbarColor switches that engine
// feature off: Safari before 26.2, which draws the page's own scrollbar.
// What it cannot do: route() fulfils nothing, so PAGE=<file> and FONTS=<dir> are not served (give a URL that serves
// the page wanted; requests reach the site's own host only, by the driver); one scale only (deviceScaleFactor 1);
// and WebKit does not swap a running page's scrollbar for the page's own, so the bar check's two stand-in loads
// fail here by their own premise (WK_OFF is that engine), as its two walks without a scrollbar do under WK_OFF (the
// page's own scrollbar never lies over the page). WebKitGTK is WebKit with GTK's scrollbars and fonts drawn by
// FreeType: not Safari on a Mac.
// Needs xvfb-run, xdotool and a python with gi, GTK 3 and WebKit2 4.1 (apt: xvfb xdotool gir1.2-gtk-3.0
// gir1.2-webkit2-4.1); WEBKIT_PYTHON=<path> names the python if it is not /usr/bin/python3.12.
'use strict';
const { spawn } = require('child_process'); const http = require('http'); const path = require('path');
const PY = process.env.WEBKIT_PYTHON || '/usr/bin/python3.12';
const OFF = (process.env.WK_OFF || '').split(',').filter(Boolean);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const src = f => typeof f === 'function' ? f.toString() : '() => (' + f + ')';
class Page {
  constructor(ctx, o) { this._ctx = ctx; this._o = o; this._on = {}; this._q = new Map(); this._id = 0; this._buf = ''; this._closed = false;
    const self = this;
    this.mouse = { move: (x, y) => self._call('move', { x, y }), click: (x, y) => self._call('click', { x, y }) };
    this.keyboard = { press: key => self._call('key', { key }) };
    this.request = { get: url => new Promise((res, rej) => http.get(url, r => { let b = ''; r.on('data', d => b += d); r.on('end', () => res({ ok: () => r.statusCode >= 200 && r.statusCode < 300, status: () => r.statusCode, json: async () => JSON.parse(b), text: async () => b })); }).on('error', rej)) }; }
  async _start(host) {
    const cfg = JSON.stringify({ W: this._o.width, H: this._o.height, overlay: !this._o.drawn, off: OFF, host });
    this._p = spawn('xvfb-run', ['-a', '-s', '-screen 0 4000x6200x24', PY, path.join(__dirname, 'webkit_driver.py'), cfg], { stdio: ['pipe', 'pipe', 'ignore'] });
    this._ready = new Promise((res, rej) => { this._readyRes = res; this._p.on('exit', c => { this._closed = true; rej(new Error('the WebKit driver ended (' + c + ')')); for (const [, w] of this._q) w.rej(new Error('the WebKit driver ended (' + c + ')')); this._q.clear(); }); });
    this._ready.catch(() => {});
    this._p.stdout.on('data', d => { this._buf += d; let i; while ((i = this._buf.indexOf('\n')) >= 0) { const line = this._buf.slice(0, i); this._buf = this._buf.slice(i + 1); if (!line.trim()) continue; let m; try { m = JSON.parse(line); } catch (e) { continue; }
      if (m.ready) { this._readyRes(); continue; }
      for (const e of m.errs || []) for (const cb of this._on.pageerror || []) cb(new Error(e));
      const w = this._q.get(m.id); if (!w) continue; this._q.delete(m.id); m.ok ? w.res(m.value) : w.rej(new Error(m.error)); } });
    await this._ready; this._started = true;
    for (const s of this._ctx._inits) await this._call('init', { src: s });
  }
  async _call(cmd, params) {
    if (!this._started) await this._start(this._host || '127.0.0.1');
    if (this._closed) throw new Error('the page is closed');
    const id = ++this._id; const p = new Promise((res, rej) => this._q.set(id, { res, rej }));
    this._p.stdin.write(JSON.stringify(Object.assign({ id, cmd }, params || {})) + '\n'); return p;
  }
  on(ev, cb) { (this._on[ev] = this._on[ev] || []).push(cb); return this; }
  async route() {}
  context() { return this._ctx; }
  async goto(url) { this._host = new URL(url).hostname; await this._call('goto', { url }); }
  async evaluate(fn, arg) { const r = await this._call('eval', { src: src(fn), arg: arg === undefined ? null : JSON.stringify(arg) }); return r && 'v' in r ? r.v : undefined; }
  async waitForTimeout(ms) { await sleep(ms); }
  async waitForFunction(fn, arg, opts) { const t = (opts && opts.timeout) || 30000, t0 = Date.now();
    for (;;) { const v = await this.evaluate(fn, arg); if (v) return v; if (Date.now() - t0 > t) throw new Error('Timeout ' + t + 'ms exceeded waiting for function'); await sleep(100); } }
  async waitForSelector(sel, opts) { const st = (opts && opts.state) || 'visible';
    return this.waitForFunction(([s, st]) => { const e = document.querySelector(s); const vis = !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden'; return st === 'attached' ? !!e : st === 'hidden' ? !vis : st === 'detached' ? !e : vis; }, [sel, st], opts); }
  async setViewportSize(v) { this._o.width = v.width; this._o.height = v.height; await this._call('resize', { w: v.width, h: v.height }); }
  async addStyleTag(o) { await this.evaluate(c => { const s = document.createElement('style'); s.textContent = c; document.head.appendChild(s); return 1; }, o.content); }
  async addInitScript(fn, arg) { const s = '(' + src(fn) + ')(' + (arg === undefined ? '' : JSON.stringify(arg)) + ');'; if (this._started) await this._call('init', { src: s }); else this._ctx._inits.push(s); }
  // where an element is, scrolled into view if it is not wholly in the window (as Playwright does before it acts)
  async _spot(sel, nth) { const t0 = Date.now();
    for (;;) { const r = await this.evaluate(([s, n]) => { const all = [...document.querySelectorAll(s)]; const e = all[n < 0 ? all.length + n : n]; if (!e || !e.getClientRects().length) return null;
        let b = e.getBoundingClientRect(); if (b.top < 0 || b.left < 0 || b.bottom > innerHeight || b.right > innerWidth) { e.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' }); b = e.getBoundingClientRect(); }
        return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; }, [sel, nth || 0]);
      if (r) return r; if (Date.now() - t0 > 30000) throw new Error('Timeout 30000ms exceeded waiting for ' + sel); await sleep(100); } }
  async click(sel) { const p = await this._spot(sel, 0); await this._call('click', p); }
  async hover(sel) { const p = await this._spot(sel, 0); await this._call('move', p); }
  locator(sel) { const page = this; const mk = n => ({ first: () => mk(0), last: () => mk(-1), nth: i => mk(i),
      count: () => page.evaluate(s => document.querySelectorAll(s).length, sel),
      click: async () => page._call('click', await page._spot(sel, n)), hover: async () => page._call('move', await page._spot(sel, n)),
      scrollIntoViewIfNeeded: async () => { await page._spot(sel, n); },
      evaluate: (fn, arg) => page.evaluate('(([s, n, a]) => { const all = [...document.querySelectorAll(s)]; return (' + src(fn) + ')(all[n < 0 ? all.length + n : n], a); })(' + JSON.stringify([sel, n, arg === undefined ? null : arg]) + ')') });
    return mk(0); }
  async screenshot(o) { await this._call('shot', { path: o.path }); }
  // the driver ends its window on 'close' and xvfb-run then takes its display down: wait for that (killed at once,
  // xvfb-run left its Xvfb behind, one a page)
  async close() { if (this._started && !this._closed) { const gone = new Promise(r => this._p.once('exit', r));
    try { await this._call('close'); } catch (e) {} this._closed = true; try { this._p.stdin.end(); } catch (e) {}
    if (await Promise.race([gone.then(() => false), sleep(5000).then(() => true)])) { try { this._p.kill(); } catch (e) {} } } }
}
class Context {
  constructor(b, o) { this._b = b; this._o = o || {}; this._pages = []; this._inits = []; }
  async newPage() { const v = this._o.viewport || { width: 1280, height: 720 }; if ((this._o.deviceScaleFactor || 1) !== 1) throw new Error('this WebKit window has one scale only: deviceScaleFactor ' + this._o.deviceScaleFactor + ' is not offered');
    const p = new Page(this, { width: v.width, height: v.height, drawn: this._b._drawn }); this._pages.push(p); return p; }
  async addInitScript(fn, arg) { this._inits.push('(' + src(fn) + ')(' + (arg === undefined ? '' : JSON.stringify(arg)) + ');'); }
  async grantPermissions() {}
  async close() { for (const p of this._pages) await p.close(); }
}
exports.chromium = exports.webkit = { launch: async o => { const b = { _drawn: ((o && o.ignoreDefaultArgs) || []).includes('--hide-scrollbars'), _ctxs: [],
  newContext: async c => { const x = new Context(b, c); b._ctxs.push(x); return x; }, newPage: async () => (await b.newContext({})).newPage(), close: async () => { for (const x of b._ctxs) await x.close(); } }; return b; } };
