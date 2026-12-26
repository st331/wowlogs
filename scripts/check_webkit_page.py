#!/usr/bin/env python3
"""The page in WebKit, Safari's engine: the top bar stands still and the scrollbar's room is drawn in the page's colours.

    python3 scripts/check_webkit_page.py <site URL>

The owner reads the page in Safari (2026-12-26: "I use Safari"), and the other browser checks drive Chromium, which
cannot show what WebKit draws. WebKit is drawn here in two ways: WITHOUT its compositor (hardware acceleration
off), where what the engine leaves unpainted shows the same way every time, and WITH it, as Safari always draws
(the first pictures of the day were all taken without it, and two of the three things they showed are not what
Safari shows). Two things showed without it on the day the scrollbar's room was first kept:
  - with scrollbar-gutter:stable, WebKit kept the room and did not paint it (its bug 282941): black from top to
    bottom beside the bar on every screen too short to scroll, where the system's scrollbars are always shown.
    With its compositor, as Safari draws, the same room went on showing the scrollbar of the screen before, thumb
    and all: a picture nobody redraws, in the page's own colours, which no rule about colours can tell from a
    scrollbar. The black is that fault where it can be seen;
  - a WebKit that does not know scrollbar-color (Safari before 26.2) draws the page's own 10 px scrollbar, and
    without its compositor paints its window's white under it: white through the clear track on every long page.
    With its compositor the page's ground shows there, so this one is no fault in Safari; it is held all the same.
The page's scrollbar is always there now (html{overflow-y:scroll}) and the page's own one has a track of the page's
colour (body::-webkit-scrollbar-track). This check loads the page in WebKitGTK, one process a load, as two engines
(one that knows scrollbar-color, one with that property switched off), with the system's scrollbars always shown and
lying over the page, in four windows (1440x900, where a rule for small windows would show, among them), and on the
test realm where the site publishes it: 18 loads without the compositor, and 8 more with it (both engines, the four
windows, scrollbars always shown). Each load takes the top bar check's walk and more: the page as it opens, the
Data Table opened and folded, a Spec Frame opened and closed, the lens popover opened and closed, the Character
screen, each of its tabs, and back; then Compare: Time switched on, the Character screen under it, and off again.
At every step it holds:
  - the lens group, the lens readout, the Archon chip, the dungeon chip, the Live | PTR switch, the Compare group,
    the Compare segment and the bar's right edge stand within 0.5 px of where they stood as the page opened;
  - the scrollbar's room (the window's width less the root's box) is the same number of px;
  - every pixel of that room, read off the screen, is of the page's scrollbar colours: no darker than the page's
    ground (--bg0) and no more than 60 above it a channel (the thumb is 34 above it, and the hairline GTK's own
    scrollbar draws down its edge 38; the white stood 231 above it, the black 24 below, and the grey of GTK's window,
    which shows with the compositor in a kept room never painted, 222 above). The pointer is kept off the scrollbar:
    under it the page's own thumb is 46 above the ground and GTK's 118, and GTK's is black while pressed;
  - without the compositor, on a step too short to scroll, the room is the page's ground itself (within 3 a
    channel; the first column, GTK's hairline, aside), and on a step that scrolls a thumb is drawn in it. With the
    compositor GTK draws a thumb the whole length of a page too short to scroll, and a picture off the screen may
    lag a step, so there the colours alone are held;
  - the page does not scroll sideways, and raised no error.
And over a load: where the system's scrollbars are always shown a room is taken, and where the engine draws the
page's own scrollbar it is that scrollbar's 10 px; and on the long page of the Data Table, scrolled 400 px, the top
bar stays at the window's top and the strip under it stays under it (with the root's overflow set, any overflow
on body would make body their scroller and they would scroll away).
A load in which the page neither begins nor ceases to scroll judges nothing of the bar; one at least must.

WebKitGTK is WebKit's engine with GTK's scrollbars, not Safari on a Mac: what the Mac's own scrollbar looks like is
not seen here (with its compositor GTK's draws a thumb the whole length of a page too short to scroll; without it,
the track alone). PAGE=<file> loads that index.html in place of the site's. JOBS=<n> loads at a time (4).
Needs xvfb-run and a python with gi, GTK 3 and WebKit2 4.1 (apt: xvfb gir1.2-gtk-3.0 gir1.2-webkit2-4.1);
WEBKIT_PYTHON=<path> names it if it is not this one, python3.12 or python3. Requests leave for the site's own host
only. Exit 0 when every load holds, 1 when one does not or the check could not run, 2 on a bad call.
"""
import json, os, subprocess, sys, tempfile, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

ENGINES = (("knows scrollbar-color", []), ("does not know scrollbar-color", ["CSSScrollbarColor"]))
WINDOWS = ((1920, 1080), (1920, 1400), (2560, 1440), (1440, 900))
NAMES = ("the lens group", "the lens readout", "the Archon chip", "the ⚖ chip", "the switch", "the Compare group", "the Compare segment", "the bar's right edge")
ABOVE = 60   # a channel above the page's ground: the thumb is 34, the edge of GTK's own scrollbar 38; white is 231, GTK's window 222
LIT = 20     # a channel above the ground from which a pixel counts as a thumb's

POS = r"""
const de = document.documentElement;
const x = q => { const e = document.querySelector(q); return e && e.getClientRects().length ? +e.getBoundingClientRect().left.toFixed(2) : null; };
const sx0 = scrollX, sy0 = scrollY; scrollTo({ left: 1e6, top: sy0, behavior: 'instant' }); const over = Math.round(scrollX); scrollTo({ left: sx0, top: sy0, behavior: 'instant' });
return { scrolls: de.scrollHeight > innerHeight, iw: innerWidth, ih: innerHeight, room: innerWidth - Math.round(de.getBoundingClientRect().width), over,
  at: ['#lens-grp', '#lens-read', '#archon-chip', '#dnorm-chip', '#srcseg', '#cmp-grp', '#cmpseg'].map(x).concat(+document.getElementById('lensbar').getBoundingClientRect().right.toFixed(2)),
  errs: (window.__errs || []).slice(0, 5) };
"""


def one(cfg):
    """One load in one WebKit process: the walk, the facts of each step and the pixels of the scrollbar's room."""
    import gi
    gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0"); gi.require_version("WebKit2", "4.1")
    from gi.repository import Gtk, Gdk, GLib, WebKit2
    W, H = cfg["W"], cfg["H"]
    res = {"webkit": "%d.%d.%d" % (WebKit2.get_major_version(), WebKit2.get_minor_version(), WebKit2.get_micro_version()), "steps": [], "faults": [], "outside": []}
    Policy = WebKit2.HardwareAccelerationPolicy
    Gtk.Settings.get_default().set_property("gtk-overlay-scrolling", bool(cfg["overlay"]))
    host = urllib.parse.urlsplit(cfg["url"]).hostname
    ctx = WebKit2.WebContext.new_ephemeral()
    # every host but the site's goes to an address nothing listens on
    ctx.get_website_data_manager().set_network_proxy_settings(WebKit2.NetworkProxyMode.CUSTOM, WebKit2.NetworkProxySettings.new("http://127.0.0.1:9", [host]))
    st = WebKit2.Settings()
    st.set_hardware_acceleration_policy(Policy.ALWAYS if cfg["compositor"] else Policy.NEVER)
    feats = WebKit2.Settings.get_all_features(); found = set()
    for i in range(feats.get_length()):
        f = feats.get(i)
        if f.get_identifier() in cfg["off"]: st.set_feature_enabled(f, False); found.add(f.get_identifier())
    if found != set(cfg["off"]): res["faults"].append("this WebKit has no switch " + ", ".join(sorted(set(cfg["off"]) - found)))
    ucm = WebKit2.UserContentManager()
    ucm.add_script(WebKit2.UserScript.new("window.__errs=[]; addEventListener('error', e => __errs.push(String(e.message).slice(0,160)));",
                                          WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
    view = WebKit2.WebView(web_context=ctx, settings=st, user_content_manager=ucm)
    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL); win.set_decorated(False); win.set_default_size(W, H); win.add(view)

    def finish():
        with open(cfg["out"], "w") as f: json.dump(res, f)
        Gtk.main_quit(); return False

    def on_res(v, resource, request):
        u = request.get_uri()
        if urllib.parse.urlsplit(u).hostname == host or u.startswith(("data:", "blob:", "about:")): return
        ent = {"host": urllib.parse.urlsplit(u).hostname, "answered": None}; res["outside"].append(ent)
        resource.connect("failed", lambda r, e: ent.__setitem__("answered", False))
        resource.connect("finished", lambda r: ent.__setitem__("answered", ent["answered"] is None))
    view.connect("resource-load-started", on_res)
    view.connect("web-process-terminated", lambda v, why: (res["faults"].append("the web process ended"), finish()))

    def wait(ms):
        loop = GLib.MainLoop(); GLib.timeout_add(ms, lambda: (loop.quit(), False)[1]); loop.run()

    def js(body, timeout=180):
        out = {}; loop = GLib.MainLoop(); fired = []
        def done(v, r, _):
            try: out["v"] = json.loads(v.call_async_javascript_function_finish(r).to_string())
            except Exception as e: out["e"] = str(e)[:300]
            loop.quit()
        view.call_async_javascript_function("return JSON.stringify(await (async () => {" + body + "})());", -1, None, None, None, None, done, None)
        tid = GLib.timeout_add_seconds(timeout, lambda: (fired.append(1), out.setdefault("e", "no answer in %d s" % timeout), loop.quit(), False)[3])
        loop.run()
        if not fired: GLib.source_remove(tid)
        if "e" in out: raise RuntimeError(out["e"])
        return out["v"]

    def step(name, ground):
        wait(700); p = js(POS)
        if p["room"] > 0:   # the room's pixels as the screen holds them
            pb = Gdk.pixbuf_get_from_window(win.get_window(), W - p["room"], 0, p["room"], H)
            px, rs, nc = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
            hi = [g + ABOVE for g in ground]; off = 0; eg = None; lit = 0
            idle = not cfg["compositor"] and not p["scrolls"]   # there the room is the ground itself, GTK's hairline aside
            for y in range(H):
                for xx in range(p["room"]):
                    o = y * rs + xx * nc; c = (px[o], px[o + 1], px[o + 2])
                    if (any(abs(c[k] - ground[k]) > 3 for k in range(3)) if idle and xx else any(c[k] < ground[k] - 3 or c[k] > hi[k] for k in range(3))):
                        off += 1
                        if eg is None: eg = "rgb(%d,%d,%d) at %d,%d" % (c + (W - p["room"] + xx, y))
                    if xx and c[0] >= ground[0] + LIT: lit += 1
            p["px"] = p["room"] * H; p["off"] = off; p["eg"] = eg; p["idle"] = idle; p["lit"] = lit
        res["steps"].append([name, p])

    def main():
        try:
            done = GLib.MainLoop(); state = {}
            def lc(v, ev):
                if ev == WebKit2.LoadEvent.FINISHED: done.quit()
            def lf(v, ev, uri, err): state["err"] = err.message; done.quit(); return False
            view.connect("load-changed", lc); view.connect("load-failed", lf)
            if cfg.get("page"): view.load_html(open(cfg["page"], encoding="utf-8").read(), cfg["url"])
            else: view.load_uri(cfg["url"])
            done.run()
            if "err" in state: raise RuntimeError("the page did not load: " + state["err"])
            if not js("const t0 = Date.now(); while (Date.now() - t0 < 150000) { const a = document.getElementById('app'), s = document.getElementById('showncount'); if (a && a.style.display !== 'none' && s && s.textContent) return true; await new Promise(r => setTimeout(r, 150)); } return false;"):
                raise RuntimeError("the page did not come up in 150 s")
            wait(1800)
            f = js("""const c = document.createElement('i'); c.style.color = 'var(--bg0)'; document.body.appendChild(c); const g = getComputedStyle(c).color; c.remove();
              return { ground: g.match(/\\d+/g).slice(0, 3).map(Number), color: CSS.supports('scrollbar-color', 'auto'), oy: getComputedStyle(document.documentElement).overflowY,
                composited: matchMedia('(-webkit-transform-3d)').matches, switch: !document.getElementById('srcseg').hidden };""")
            res["facts"] = f; g = f["ground"]
            step("as it opens", g)
            js("document.querySelector('.sec[data-sec=\"breakdown\"]').click(); return 1;"); step("the Data Table opened", g)
            # the long page scrolled: the sticky bars stay with the window
            res["sticky"] = js("""scrollTo({ top: 400, left: 0, behavior: 'instant' }); await new Promise(r => setTimeout(r, 250));
              const b = document.getElementById('lensbar').getBoundingClientRect(), s = document.getElementById('strip').getBoundingClientRect();
              const o = { y: Math.round(scrollY), bar: +b.top.toFixed(2), strip: +(s.top - b.bottom).toFixed(2), shown: s.height > 0 };
              scrollTo({ top: 0, left: 0, behavior: 'instant' }); await new Promise(r => setTimeout(r, 150)); return o;""")
            js("document.querySelector('.sec[data-sec=\"breakdown\"]').click(); return 1;"); step("folded again", g)
            js("openFrame(CHART_KEYS[1]); return 1;"); step("a Spec Frame opened", g)
            js("closeFrame(); return 1;"); step("closed", g)
            for name in ("the lens popover opened", "the lens popover closed"):
                js("document.getElementById('lens-read').click(); return 1;"); step(name, g)
            # the owner's own case is the rankings to the Character screen: a load that does not reach it has not looked
            if not js("state.frameKey = CHART_KEYS[0]; enterScreen(); return !!state.screen;"): res["faults"].append("the Character screen was not entered")
            else:
                if not js("const t0 = Date.now(); while (Date.now() - t0 < 30000) { if (typeof BUILDSC !== 'undefined' && !!BUILDSC) return true; await new Promise(r => setTimeout(r, 100)); } return false;"):
                    res["faults"].append("the Character screen's builds did not arrive in 30 s")
                step("the Character screen", g)
                for t in js("return [...document.querySelectorAll('#cs-tabs button')].filter(b => b.getClientRects().length && !b.classList.contains('on')).map(b => b.dataset.t);"):
                    js("const b = [...document.querySelectorAll('#cs-tabs button')].find(b => b.dataset.t === %s); if (b) b.click(); return 1;" % json.dumps(t)); step("its tab " + t, g)
                js("exitScreen(); return 1;"); step("back on the rankings", g)
                # Compare: Time, where the source holds two resets to compare (the button is drawn and can be pressed)
                press = "const b = document.querySelector('#cmpseg button[data-a=\"%s\"]'); if (!b || !b.getClientRects().length || b.disabled) return false; b.click(); return true;"
                if js(press % "time"):
                    step("Compare: Time on", g)
                    js("state.frameKey = CHART_KEYS[0]; enterScreen(); return 1;"); wait(600); step("the Character screen under it", g)
                    js("exitScreen(); return 1;"); js(press % "off"); step("back, Compare off", g)
        except Exception as e:
            res["faults"].append("the load did not finish: " + str(e)[:300])
        return finish()

    win.show_all(); win.move(0, 0); win.resize(W, H)
    Gdk.Display.get_default().get_default_seat().get_pointer().warp(win.get_screen(), 5, H - 5)   # off the scrollbar, on nothing that answers a pointer
    GLib.timeout_add(300, main)
    GLib.timeout_add_seconds(420, lambda: (res["faults"].append("the load did not finish in 420 s"), finish())[1])
    Gtk.main()


def judge(r, model_off, compositor, overlay):
    """The faults of one load and whether it judged the bar (the page began or ceased to scroll in it)."""
    faults = list(r["faults"]); st = r["steps"]
    if not st: return faults or ["nothing was measured"], 0, None
    f = r.get("facts") or {}
    if f.get("color") is not (not model_off): faults.append("this engine " + ("knows" if f.get("color") else "does not know") + " scrollbar-color: not the engine the load was to be")
    if f.get("composited") is not compositor: faults.append("this load drew " + ("with" if f.get("composited") else "without") + " the compositor: not the way it was to draw")
    first = st[0][1]
    for name, p in st[1:]:
        for i, v in enumerate(p["at"]):
            if v is not None and first["at"][i] is not None and abs(v - first["at"][i]) > 0.5: faults.append("%s: %s at %s, was at %s" % (name, NAMES[i], v, first["at"][i]))
    rooms = sorted(set(p["room"] for _, p in st))
    if len(rooms) > 1: faults.append("the scrollbar's room is " + " and ".join(map(str, rooms)) + " px in turn")
    elif model_off and rooms != [10]: faults.append("the page's own scrollbar takes %d px, not its 10" % rooms[0])
    elif not overlay and rooms == [0]: faults.append("no room is taken for a scrollbar though the system's are always shown: none is drawn")
    for name, p in st:
        if p["over"] > 0: faults.append("%s: the page scrolls %d px sideways" % (name, p["over"]))
        if p.get("off"): faults.append("%s: %d of %d px of the scrollbar's room are not %s, the first %s" % (name, p["off"], p["px"], "the page's ground, on a screen too short to scroll" if p.get("idle") else "of the page's scrollbar colours", p["eg"]))
        if p["room"] and p["scrolls"] and not compositor and not p.get("lit"): faults.append(name + ": the page scrolls and no thumb is drawn in the scrollbar's room")
        for e in p["errs"]: faults.append(name + ": the page raised " + e)
    k = r.get("sticky")
    if not k: faults.append("the sticky bars were not looked at")
    elif k["y"] > 0 and (abs(k["bar"]) > 0.5 or (k["shown"] and abs(k["strip"]) > 0.5)): faults.append("on the long page scrolled %d px the top bar stands at %s px and the strip %s px under it: they do not stay with the window" % (k["y"], k["bar"], k["strip"]))
    answered = sorted(set(o["host"] for o in r["outside"] if o["answered"]))
    if answered: faults.append("a host other than the site's answered: " + ", ".join(answered))
    flips = sum(1 for i in range(1, len(st)) if st[i][1]["scrolls"] != st[i - 1][1]["scrolls"])
    return faults, flips, rooms


def main():
    if "--one" in sys.argv:
        return one(json.loads(sys.argv[sys.argv.index("--one") + 1]))
    if len(sys.argv) != 2: print("usage: python3 scripts/check_webkit_page.py <site URL>", file=sys.stderr); return 2
    base = sys.argv[1].rstrip("/") + "/"
    probe = "import gi; gi.require_version('Gtk', '3.0'); gi.require_version('WebKit2', '4.1'); from gi.repository import WebKit2"
    py = next((p for p in ([os.environ["WEBKIT_PYTHON"]] if os.environ.get("WEBKIT_PYTHON") else [sys.executable, "python3.12", "python3"])
               if subprocess.run([p, "-c", probe], capture_output=True).returncode == 0), None)
    if not py: print("CHECK FAILED TO RUN: no python here has gi with GTK 3 and WebKit2 4.1 (apt: gir1.2-gtk-3.0 gir1.2-webkit2-4.1)"); return 1
    if subprocess.run(["sh", "-c", "command -v xvfb-run"], capture_output=True).returncode: print("CHECK FAILED TO RUN: xvfb-run is not installed (apt: xvfb)"); return 1
    try:
        with urllib.request.urlopen(base + "ptr/meta.json", timeout=20) as r: m = json.load(r)
        offered = isinstance(m, dict) and isinstance(m.get("rows"), (int, float)) and m["rows"] > 0
    except Exception:
        offered = False
    print("the site " + ("publishes" if offered else "does not publish") + " the test realm (ptr/meta.json)")
    loads = []
    for ei, (ename, off) in enumerate(ENGINES):
        for overlay in (False, True):
            for W, H in WINDOWS:
                loads.append((ei, overlay, W, H, "", False))
        if offered: loads.append((ei, False, 1920, 1080, "ptr", False))
    for ei, (ename, off) in enumerate(ENGINES):   # and as Safari draws: with the compositor, where a room is to be kept
        for W, H in WINDOWS:
            loads.append((ei, False, W, H, "", True))
    tmp = tempfile.mkdtemp(prefix="webkit_check_")

    def run(i):
        ei, overlay, W, H, src, comp = loads[i]
        out = os.path.join(tmp, "%d.json" % i)
        cfg = {"url": base + "index.html" + ("?src=" + src if src else ""), "W": W, "H": H, "overlay": overlay, "off": ENGINES[ei][1], "compositor": comp, "out": out, "page": os.environ.get("PAGE") or None}
        try:   # the compositor draws by software here: no graphics card is asked for
            subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 2600x1500x24 +extension GLX", py, os.path.abspath(__file__), "--one", json.dumps(cfg)],
                           capture_output=True, timeout=600, env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"))
            with open(out) as f: return json.load(f)
        except Exception as e:
            return {"faults": ["the load did not run: " + str(e)[:200]], "steps": [], "outside": [], "webkit": "?"}

    with ThreadPoolExecutor(max_workers=int(os.environ.get("JOBS") or 4)) as ex: results = list(ex.map(run, range(len(loads))))
    fails = judged = 0
    for (ei, overlay, W, H, src, comp), r in zip(loads, results):
        faults, flips, rooms = judge(r, ENGINES[ei][1], comp, overlay)
        what = "%s, a WebKit that %s, drawn %s its compositor, the system's scrollbars %s, %dx%d" % (src or "live", ENGINES[ei][0], "with" if comp else "without", "lying over the page" if overlay else "always shown", W, H)
        if faults: fails += 1
        elif flips: judged += 1
        tale = ", ".join(name + (" (scrolls)" if p["scrolls"] else " (does not scroll)") for name, p in r["steps"])
        print(("FAIL " if faults else "ok   " if flips else "not judged  ") + what + ": "
              + (str(len(faults)) + " faults: " + " | ".join(faults[:4]) if faults
                 else ("the bar stands still through %d changes, " % flips if flips else "the page neither began nor ceased to scroll, ")
                 + ("the scrollbar's room %d px throughout and of the page's colours at every step" % rooms[0] if rooms[0] else "no room taken for the scrollbar"))
              + " — " + tale)
    if not judged and not fails: fails += 1; print("FAIL in no load did the page begin or cease to scroll, so nothing was judged of the bar")
    versions = sorted(set(r["webkit"] for r in results))
    print(("FAIL " if fails else "PASS ") + "%d loads in WebKitGTK %s; %d with a fault" % (len(loads), ", ".join(versions), fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
