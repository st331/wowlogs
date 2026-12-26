#!/usr/bin/env python3
# One WebKit window (WebKitGTK) driven over stdin and stdout for scripts/webkit_shim.js: a JSON object a line,
# {id, cmd, ...} in and {id, ok, value | error, errs} out, errs being what the page raised since the last answer.
# argv[1]: {"W", "H", "overlay": the system's scrollbars lie over the page, "off": [engine feature switches taken
# off], "host": the one host requests may reach}. Every other host goes to a proxy address nothing listens on.
# Run under xvfb-run by the shim; pointer and key events are the X server's own (xdotool).
import gi, json, sys, os
gi.require_version('Gtk', '3.0'); gi.require_version('Gdk', '3.0'); gi.require_version('WebKit2', '4.1')
from gi.repository import Gtk, Gdk, GLib, WebKit2

cfg = json.loads(sys.argv[1]); size = [cfg['W'], cfg['H']]
out = os.fdopen(os.dup(1), 'w', buffering=1); os.dup2(2, 1)   # the protocol's own channel; any other print goes to stderr
Gtk.Settings.get_default().set_property('gtk-overlay-scrolling', bool(cfg.get('overlay', False)))
ctx = WebKit2.WebContext.new_ephemeral()
ctx.get_website_data_manager().set_network_proxy_settings(WebKit2.NetworkProxyMode.CUSTOM, WebKit2.NetworkProxySettings.new('http://127.0.0.1:9', [cfg.get('host') or '127.0.0.1']))
st = WebKit2.Settings(); st.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
feats = WebKit2.Settings.get_all_features()
for i in range(feats.get_length()):
    f = feats.get(i)
    if f.get_identifier() in cfg.get('off', []): st.set_feature_enabled(f, False)
errs = []
ucm = WebKit2.UserContentManager(); ucm.register_script_message_handler('err')
def on_err(u, res):
    try: errs.append(res.get_js_value().to_string()[:300])
    except Exception as e: errs.append('unreadable page error: ' + str(e)[:100])
ucm.connect('script-message-received::err', on_err)
ucm.add_script(WebKit2.UserScript.new("addEventListener('error', e => webkit.messageHandlers.err.postMessage(String(e.message)));",
    WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
view = WebKit2.WebView(web_context=ctx, settings=st, user_content_manager=ucm)
win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL); win.set_decorated(False); win.set_default_size(*size); win.add(view)
view.connect('web-process-terminated', lambda v, why: errs.append('the web process ended'))

def wait(ms):
    loop = GLib.MainLoop(); GLib.timeout_add(ms, lambda: (loop.quit(), False)[1]); loop.run()

def js(src, timeout=600):
    o = {}; loop = GLib.MainLoop(); fired = []
    def done(v, r, _):
        try: o['v'] = v.call_async_javascript_function_finish(r).to_string()
        except Exception as e: o['e'] = str(e)[:3000]
        loop.quit()
    view.call_async_javascript_function(src, -1, None, None, None, None, done, None)
    tid = GLib.timeout_add_seconds(int(timeout), lambda: (fired.append(1), o.setdefault('e', 'no answer from the page in %d s' % timeout), loop.quit(), False)[3])
    loop.run()
    if not fired: GLib.source_remove(tid)
    if 'e' in o: raise RuntimeError(o['e'])
    return o['v']

def c_eval(m):
    return json.loads(js('const __f = (' + m['src'] + '); const __r = await __f(' + (m.get('arg') if m.get('arg') is not None else 'undefined') + '); return JSON.stringify(__r === undefined ? {u: 1} : {v: __r});', m.get('timeout', 600)))

def c_goto(m):
    s = {}; loop = GLib.MainLoop()
    h1 = view.connect('load-changed', lambda v, ev: loop.quit() if ev == WebKit2.LoadEvent.FINISHED else None)
    h2 = view.connect('load-failed', lambda v, ev, uri, err: (s.__setitem__('err', err.message), False)[1])
    view.load_uri(m['url']); loop.run(); view.disconnect(h1); view.disconnect(h2)
    if 'err' in s: raise RuntimeError('the page did not load: ' + s['err'])

def c_resize(m):
    size[0], size[1] = m['w'], m['h']; win.resize(*size)
    for _ in range(200):
        wait(25)
        if json.loads(js('return JSON.stringify([innerWidth, innerHeight]);')) == size: return
    raise RuntimeError('the window did not take %dx%d' % tuple(size))

# real pointer and key events: xdotool asks the X server for them (XTEST), so the page gets what a reader's hand gives
import subprocess
def xdo(*a):
    r = subprocess.run(['xdotool'] + [str(x) for x in a], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('xdotool ' + ' '.join(map(str, a)) + ': ' + r.stderr.strip()[:200])
def c_move(m):
    xdo('mousemove', int(round(m['x'])), int(round(m['y']))); wait(60)
def c_click(m):
    xdo('mousemove', int(round(m['x'])), int(round(m['y']))); wait(40); xdo('mousedown', 1); wait(30); xdo('mouseup', 1); wait(80)
def c_key(m):
    xdo('key', m['key']); wait(60)
def c_init(m):
    ucm.add_script(WebKit2.UserScript.new(m['src'], WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
def c_shot(m):
    wait(200); pb = Gdk.pixbuf_get_from_window(win.get_window(), 0, 0, size[0], size[1]); pb.savev(m['path'], 'png', [], [])
def c_info(m):
    return {'webkit': '%d.%d.%d' % (WebKit2.get_major_version(), WebKit2.get_minor_version(), WebKit2.get_micro_version())}
CMDS = {'eval': c_eval, 'goto': c_goto, 'resize': c_resize, 'move': c_move, 'click': c_click, 'key': c_key, 'init': c_init, 'shot': c_shot, 'info': c_info}

buf = [b'']
def handle(m):
    if m['cmd'] == 'close': out.write(json.dumps({'id': m['id'], 'ok': True}) + '\n'); Gtk.main_quit(); return
    try: r = {'id': m['id'], 'ok': True, 'value': CMDS[m['cmd']](m)}
    except Exception as e: r = {'id': m['id'], 'ok': False, 'error': str(e)[:3000]}
    r['errs'] = errs[:]; del errs[:]
    out.write(json.dumps(r) + '\n')
def on_in(fd, cond):
    data = os.read(0, 1 << 20) if cond & GLib.IO_IN else b''
    if not data: Gtk.main_quit(); return False
    buf[0] += data
    while b'\n' in buf[0]:
        line, buf[0] = buf[0].split(b'\n', 1)
        if line.strip(): handle(json.loads(line))
    return True
win.show_all(); win.move(0, 0); win.resize(*size)
GLib.timeout_add(250, lambda: (GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, on_in), out.write(json.dumps({'ready': True}) + '\n'), False)[2])
Gtk.main()
