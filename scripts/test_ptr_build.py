#!/usr/bin/env python3
"""The test realm's build (scripts/build_ptr.py), run for real in a temporary copy of the tree.

The copy holds scripts/, the committed name caches, a switch of its own, and LIVE files with known bytes wherever
the live side keeps one: an export, journals, a fetch-health file with the sweep's facts, a pruner state, a
Raider.IO journal that rates a test-realm character, a tuning pass, an outage, a whole published site with its
health file, and an icon store. The test realm's root under it is made by scripts/ptr_fixture.py (140 keys over 13
days, so every row is inside the three kept resets on any weekday), with an image in its own icon store for every
icon its reports name but the few this test takes out. Then build_ptr.py is run, a process of its own each time.

NOTHING HERE REACHES THE NETWORK. The script's one request (build_ptr.fetch_icon) is replaced by a stand-in that
answers from a plan and writes down every name it is asked for, and any connection the process opens all the same
is written down and refused; where the script is run as it is, it is told not to ask, or left to find every proxy
variable pointing at a closed local port. fetch_icon itself is run once with the library under it replaced.

  1    the first hour. Not one file outside data/processed/ptr is written, changed or removed. The site directory
       holds the payload, three sidecars, the health file, meta.json and icons/, and no talents document. The
       payload is the test realm's and nothing of live is in it; the names are live's where live has one and the
       report's own where it has none. NO ITEM LEVEL is in any file, although the export and the journal hold
       them. The images the reports name and nobody holds are asked for before the names are settled, those the
       built files name first: what comes is in THIS build. An icon is named only where its image exists; the
       test realm's own are in icons/ and in own_icons; a name live's store holds is neither asked for nor copied.
  2-3  the next hour: nothing is asked (what came is held, what failed waits a day), the same files. And once
       more, unchanged: the same site, nothing left behind.
  4    a path in the builder that build_ptr.py has not been told about: moved, and said aloud. And the builder
       printing an error annotation: passed on as a warning that says whose it is.
  5    icons, a day later: a name that failed is passed over until a day has gone, then asked again, and the
       image that then comes is in that run's files.
  6    icons, the limits: with nothing asked and an empty store no file names an image nobody has; so many
       requests a run and no more, the rest in a later run; a request that hangs holds the run up for the
       seconds it is given and no longer, and the next run asks that name after every other one; left again, it
       waits a day. Without a word for wowhead's test environment in the switch, the files say "".
  7    icons, the hourly run: run as it is, the script asks only there, and a network that is down is a
       failure it remembers, not a fault. A fault in the asking itself, of any kind, is one warning, and the build
       is whole.
  8    talents: with a trait geometry under the root the talents document is built, its spell icons are held
       to the same rule (the trait reader's own images are published, a name without one and a name that is no
       name are taken out, and neither is asked for: the trait reader fetches those), and the trait reader's
       health lines ride in the health file. Where ptr_source names the state file and that health file, its names
       are used.
  9    item levels, the control: with the withholding off the same search finds a level in five places. And
       with one of the two changes undone behind its back, the build is refused.
  10-13 a build that cannot be made (the builder raising half way, ending the process, or writing a sidecar for
       another row count; a link under the root, or the root a link; an export without a column; a torn export; a
       swap that a killed run left half done): exit status 0, a warning, and the previous site byte for byte.
  14   an export with a blank key level, deaths, DPS, fight id and report code: those five rows are left out and
       counted, the rest is built.
  15-16 an export without a row, and no export: meta.json says rows 0, and no payload is left to be read.
  17   live without its rune table: the test realm has none either and no Folio sidecar, and the builder's own
       warning is passed on as the test realm's.
  18   the switch off: the site directory is gone, and still nothing outside the root has moved.

Needs pandas and numpy, as the builder does; about a minute. Without them it exits with status 3 (SKIP), never 0.
"""
import collections
import datetime
import gzip
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import numpy  # noqa: F401
    import pandas as pd
except ImportError as e:
    print(f"SKIP: {e}; the builder was NOT run")
    sys.exit(3)
import ptr_fixture  # noqa: E402
import ptr_source  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


LABEL = "A Season Of The Switch (PTR)"
SWITCH = {"enabled": True, "label": LABEL, "zones": [64], "region": "PTR", "minutes": 8, "reserve": 5500,
          "folio": True, "product": "wowxptr", "wowhead": "ptr-2",
          "encounters": {"161195": "Iron Docks", "162811": "Magisters' Terrace", "162874": "Maisara Caverns",
                         "112284": "Sanguine Depths", "60725": "The Stonecore", "161841": "The Underrot",
                         "63062": "Thraegar's Stand", "162451": "Uldaman: Legacy of Tyr"}}
LIVE_DATA = ("names_items.json", "names_enchants.json", "names_icons.json", "crafted_ids.json", "emb_markers.json",
             "emb_identity.json", "emb_items.json", "emb_overrides.json", "folio_runes.json",
             "trait_geometry.json", "names_spells.json")
# What a case does to the builder or the script before the build, as the driver runs it (B the builder, W the
# script).
RAISE = "def boom(*a, **k):\n    raise ValueError('a corrupt record')\nB.stats_sidecar = boom\n"
WRONG_N = "B.stats_sidecar = lambda *a, **k: '{\"n\": 1}'\n"
NEW_PATH = ("B.SOMETHING_NEW = B.ROOT / 'data' / 'something_new.json'\n"
            "real = B.folio_sidecar\n"
            "def loud(*a, **k):\n    print('::error::something the builder says of the site', flush=True)\n"
            "    return real(*a, **k)\n"
            "B.folio_sidecar = loud\n")
LEVELS_ON = "W.WITHHOLD_LEVELS = False\n"
BROKEN = "def boom(*a, **k):\n    raise OSError('the disk is full')\nW.download_icons = boom\n"
BROKEN_OTHER = "def boom(*a, **k):\n    raise RuntimeError('a fault of its own')\nW.download_icons = boom\n"
EXITS = "def bye(*a, **k):\n    raise SystemExit(2)\nB.stats_sidecar = bye\n"
UNDONE = "W.without_level = lambda item, tally: item\n"
# ptr_source naming the two files build_ptr.py otherwise places itself, at places of this test's own choosing
NAMED = ("import ptr_source as S\n"
         "S.ICONS_STATE = S.P / 'state' / 'icons_named_here.json'\n"
         "S.TRAITS_HEALTH = S.P / 'state' / 'traits_named_here.txt'\n")
# The driver: the script with a stand-in for its one request. The plan is a file outside the tree. Any connection
# the process opens is written down and refused: the stand-in opens none, so one written down is a request the
# script sent by some other way than fetch_icon.
DRIVER = r'''
import json, os, pathlib, socket, sys, time
TX = pathlib.Path(os.environ["PTR_TEST_DIR"])


def no_network(self, address, *a, **k):
    with open(TX / "connects.log", "a") as fh:
        fh.write(repr(address) + "\n")
    raise OSError("this test sends no request")


socket.socket.connect = socket.socket.connect_ex = no_network
sys.path.insert(0, "scripts")
import build_site_data as B, build_ptr as W
import ptr_fixture
plan = json.loads((TX / "plan.json").read_text())
for k, v in (plan.get("set") or {}).items():
    setattr(W, k, v)
exec(plan.get("pre") or "", {"B": B, "W": W})


def stand_in(name, timeout):
    with open(TX / "asked.log", "a") as fh:
        fh.write(name + "\n")
    how = (plan.get("names") or {}).get(name, plan.get("default", "ok"))
    if how == "ok":
        return ptr_fixture.icon_jpeg(name)
    if how == "html":
        return b"<html><head><title>404 Not Found</title></head></html>"
    if how == "big":
        return ptr_fixture.icon_jpeg(name, size=25_000)
    if how == "hang":
        time.sleep(90)
        return b""
    raise W.IconFault("HTTP 404")


W.fetch_icon = stand_in
sys.exit(W.main())
'''
UNIT = r'''
import ast, io, json, pathlib, socket, sys, tempfile, time, types
connects = []


def no_network(self, address, *a, **k):         # nothing here may open a connection: one is written down
    connects.append(repr(address))
    raise OSError("this test sends no request")


socket.socket.connect = socket.socket.connect_ex = no_network
sys.path.insert(0, "scripts")
import build_ptr as W
import fetch_names
import ptr_fixture
import requests
# the bounds of the asking, as the hourly run has them (the cases below set their own)
limits = {k: getattr(W, k) for k in ("ICON_MAX_ASKED", "ICON_BUDGET_S", "ICON_GAP_S", "ICON_MAX_BYTES",
                                     "ICON_RETRY_S", "ICON_TIMEOUT_S", "ICON_LATE_MAX")}
# where the script can reach the network: every call it makes by a name that sends a request, and the function
# each sits in
src = pathlib.Path("scripts/build_ptr.py").read_text()
tree_ = ast.parse(src)
net = []
for fn in ast.walk(tree_):
    if isinstance(fn, ast.FunctionDef):
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                f = node.func
                name = (f.value.id + "." + f.attr) if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else ""
                if name.split(".")[0] in ("requests", "urllib", "http", "socket", "httpx", "urllib3"):
                    net.append([fn.name, name])
imports = sorted({a.name.split(".")[0] for n in ast.walk(tree_) if isinstance(n, ast.Import) for a in n.names}
                 | {(n.module or "").split(".")[0] for n in ast.walk(tree_) if isinstance(n, ast.ImportFrom)})
# ...and every import of a library that can send one, by whatever name it is given, with the function it sits in
# (the innermost; "" at the top of the module)
NET = ("requests", "urllib", "urllib3", "http", "socket", "httpx", "aiohttp", "ssl")
owner = {}
for fn in ast.walk(tree_):                      # outer functions come first, so an inner one's name stands
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for node in ast.walk(fn):
            owner[node] = fn.name
net_imports = sorted({(owner.get(n, ""), m.split(".")[0], a.asname or "")
                      for n in ast.walk(tree_) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names
                      for m in [a.name if isinstance(n, ast.Import) else (n.module or "")]
                      if m.split(".")[0] in NET})
real, new = pathlib.Path("/r/repo"), pathlib.Path("/r/repo/data/processed/ptr")
m = types.ModuleType("fake")
m.ROOT, m.A, m.DIRS = real, real / "data" / "x.json", [real / "site", real / "docs"]
m.PAIR, m.MAP = (real / "a", pathlib.Path("/elsewhere/b")), {"k": real / "data" / "y.json", "n": 3}
m.INSIDE, m.OUTSIDE, m.TEXT, m.WORD = new / "data" / "z.json", pathlib.Path("/usr/share"), "/r/repo/data/t.txt", "/r/repository"
moved = W.rebase([m], real, new)
out = io.StringIO()
t = W.Tagged(out)
t.write("::error::x\npla"); t.write("in\n::warning::y\nrest"); t.close()
img = ptr_fixture.icon_jpeg
res = {"moved": sorted(moved), "ROOT": str(m.ROOT), "A": str(m.A), "DIRS": [str(p) for p in m.DIRS],
       "PAIR": [str(p) for p in m.PAIR], "MAP": {k: str(v) for k, v in m.MAP.items()},
       "INSIDE": str(m.INSIDE), "OUTSIDE": str(m.OUTSIDE), "TEXT": m.TEXT, "WORD": m.WORD,
       "tagged": out.getvalue(),
       "icons": [W.icon_name(x) for x in ("8030563.jpg", "INV_Helm_Plate_D_01.JPG", "../x.jpg", None, "a b",
                                          "ability_druid_mangle.tga.jpg", "/etc/passwd", "a/b.jpg", "",
                                          "%2e%2e%2fx.jpg", "x" * 121 + ".jpg", "\u0438\u043a\u043e\u043d\u0430.jpg",
                                          ".hidden.jpg", "-rf.jpg", "..jpg", "x" * 120 + ".jpg")],
       # the alphabet of a name: [a-z0-9_.-], a letter or a digit first, 120 at most
       "names": [W.is_icon_name(x) for x in ("a.b", "a..b", "8030563", "inv_a-b_01", "..", ".", "-x", "_x", "A",
                                             "a/b", "a\\b", "", 7, None, "a" * 120, "a" * 121, "a b", "a\x00")],
       "limits": limits, "net": net, "imports": imports, "net_imports": [list(x) for x in net_imports],
       "modules": W.local_modules("build_site_data"),
       # what is kept as an image: a whole JPEG under 20 KB and nothing else
       "faults": [W.icon_fault(x) for x in (img("a"), img("a")[:-2], b"<html></html>", b"", None,
                                            img("a", size=19_999), img("a", size=20_000), b"\xff\xd8\xff")]}
# the one request as it is sent: the library is replaced, not the function, so fetch_icon itself runs
calls = []


class Answer:
    def __init__(self, status, chunks):
        self.status_code, self.chunks, self.pulled, self.closed = status, chunks, 0, False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True
        return False

    def iter_content(self, size):
        for c in self.chunks:
            self.pulled += 1
            yield c


answers = [Answer(200, [b"\xff" * 9000] * 100), Answer(302, []), Answer(200, [b"ab", b"cd"])]


def fake_get(url, **kw):
    calls.append([url, kw])
    return answers[len(calls) - 1]


real_get, requests.get = requests.get, fake_get
try:
    body = W.fetch_icon("abc", 3.0)
    try:
        W.fetch_icon("abc", 3.0)
        redirect = "no fault"
    except W.IconFault as e:
        redirect = str(e)
    small = W.fetch_icon("x_y", 2.5)
finally:
    requests.get = real_get
kw = calls[0][1]
res["fetch"] = {"urls": [c[0] for c in calls], "keys": sorted(kw), "redirects": kw.get("allow_redirects"),
                "stream": kw.get("stream"), "timeouts": [c[1].get("timeout") for c in calls],
                "headers": all(c[1].get("headers") == fetch_names.HEADERS for c in calls),
                "read": [len(body), answers[0].pulled, answers[0].closed], "redirect": redirect,
                "small": small.decode()}
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    store, state, away = d / "store", d / "state.json", d / "away.jpg"
    try:
        W.icon_path(store, "../away")
        res["path_refused"] = False
    except ValueError:
        res["path_refused"] = True
    asked = []

    def stand_in(name, timeout):
        asked.append((name, time.monotonic(), timeout))
        if name == "gone":
            raise W.IconFault("HTTP 404")
        if name == "boom":
            raise OSError("no route to host")
        return img(name)
    W.fetch_icon = stand_in
    W.ICON_GAP_S = 0.2
    # names that are no names are never asked for and never a file; the rest one at a time, a gap apart
    f1 = W.download_icons(["../away", "one", "..", "a/b", "gone", "one", "two", 7, "boom"], store, state, now=1000.0)
    res["first"] = {k: f1[k] for k in ("asked", "kept", "failed", "refused", "waiting", "left", "late", "why")}
    res["asked"] = [a[0] for a in asked]
    res["gaps_ok"] = all(b[1] - a[1] >= 0.19 for a, b in zip(asked, asked[1:]))
    res["timeouts_ok"] = all(0 < a[2] <= W.ICON_TIMEOUT_S for a in asked)
    res["store"] = sorted(p.name for p in store.iterdir())
    res["bytes_ok"] = (store / "one.jpg").read_bytes() == img("one")
    res["state"] = json.loads(state.read_text())["failed"]
    res["outside"] = sorted(p.name for p in d.iterdir())
    n = len(asked)
    # a failure is passed over for a day, to the second, and what the store holds is the caller's to leave out
    f2 = W.download_icons(["gone", "boom"], store, state, now=1000.0 + W.ICON_RETRY_S - 1)
    res["within_a_day"] = [f2["asked"], f2["waiting"], len(asked) - n]
    f3 = W.download_icons(["gone", "boom"], store, state, now=1000.0 + W.ICON_RETRY_S)
    res["after_a_day"] = [f3["asked"], f3["waiting"], [a[0] for a in asked[n:]],
                          json.loads(state.read_text())["failed"]["gone"]["n"]]
    # a failure nobody has asked about for a month leaves the file, and so does a late name; one with a name that is
    # none never loads
    state.write_text(json.dumps({"v": 1, "failed": {"gone": {"at": 0, "n": 9, "why": "HTTP 404"},
                                                    "../away": {"at": 5e9, "n": 1, "why": "x"}},
                                 "late": {"old_late": {"at": 0, "n": 1}}}))
    W.download_icons([], store, state, now=1000.0 + W.ICON_FORGET_S)
    res["forgotten"] = json.loads(state.read_text())["failed"]
    res["forgotten_late"] = json.loads(state.read_text()).get("late")
    # the caps: so many requests a run
    W.ICON_MAX_ASKED, W.ICON_GAP_S = 3, 0.0
    n = len(asked)
    f4 = W.download_icons([f"n{i}" for i in range(8)], store, state, now=2000.0)
    res["cap"] = [f4["asked"], f4["left"], [a[0] for a in asked[n:]]]
    # the time box: when it ends between two requests the run ends there and nothing hung; a request that is still
    # out when it ends is said, by its name, and is not counted as failed
    W.ICON_MAX_ASKED, W.ICON_GAP_S, W.ICON_BUDGET_S = 150, 1.0, 1.5
    t = time.monotonic()
    f6 = W.download_icons([f"g{i}" for i in range(5)], store, state, now=3000.0)
    res["box_in_a_gap"] = [f6["asked"] + f6["left"], f6["asked"] >= 1, f6["late"], f6["late_name"],
                           time.monotonic() - t < 2.0]
    # ...also when the worker is slow to wake from the gap, as on a loaded machine
    real_event = W.threading.Event

    class SlowToWake(real_event):
        def wait(self, timeout=None):
            woke = super().wait(timeout)
            if woke:
                time.sleep(0.4)
            return woke
    W.threading.Event = SlowToWake
    f6b = W.download_icons([f"w{i}" for i in range(5)], store, state, now=3000.0)
    W.threading.Event = real_event
    res["box_waking_late"] = [f6b["asked"] + f6b["left"], f6b["late"], f6b["late_name"]]

    def hangs(name, timeout):
        asked.append((name, time.monotonic(), timeout))
        if name == "h1":
            time.sleep(3)
        return img(name)
    W.fetch_icon = hangs
    W.ICON_GAP_S, W.ICON_BUDGET_S = 0.0, 1.0
    t = time.monotonic()
    f7 = W.download_icons(["h0", "h1", "h2"], store, state, now=3000.0)
    res["box_in_a_request"] = [f7["asked"], f7["kept"], f7["left"], f7["late"], f7["late_name"],
                               time.monotonic() - t < 2.0, "h1" in json.loads(state.read_text())["failed"]]
    W.fetch_icon = stand_in
    # the documents: a name stays only with an image, live's store first
    live = d / "live"
    live.mkdir()
    (live / "in_live.jpg").write_bytes(b"live's own bytes, whatever they are")
    (live / "in_both.jpg").write_bytes(img("x"))
    (store / "in_both.jpg").write_bytes(img("in_both"))
    (store / "in_store.jpg").write_bytes(img("in_store"))
    (store / "torn.jpg").write_bytes(img("torn")[:40])
    (store / "huge.jpg").write_bytes(img("huge", size=30_000))
    docs = {"a.json.gz": {"x": [{"id": 1, "ic": "in_live"}, {"id": 2, "ic": "in_store"}, {"id": 3, "ic": "nowhere"},
                               {"id": 4, "ic": "../live/in_live"}, {"id": 5, "ic": 8030563}, {"id": 6, "ic": "torn"},
                               {"id": 7, "ic": "huge"}, {"id": 8, "ic": None}, {"id": 9, "ic": "in_both"}],
                         "deep": {"er": [[{"ic": "in_store", "es": [{"ic": "nowhere"}, {"ic": "in_live"}]}]]}},
            "b.json.gz": {"rows": [1, 2, 3], "n": {"ic": "in_live"}}}
    site = d / "site"
    site.mkdir()
    f5 = W.settle_icons(site, docs, live, store)
    res["settled"] = {"docs": docs, "own": f5["own"], "lacking": sorted(f5["lacking"]), "changed": f5["changed"],
                      "counts": [f5["named"], f5["live"], f5["entries"], f5["entries_out"], f5["refused"]],
                      "site": sorted(str(p.relative_to(site)) for p in site.rglob("*")),
                      "copied_ok": (site / "icons" / "in_store.jpg").read_bytes() == img("in_store")}
    # the late names: one still out when the time runs out is asked after every other name next run; out again,
    # it is a failure and waits a day
    order = []

    def slow_first(name, timeout):
        order.append(name)
        if name == "slow":
            time.sleep(3)
        return img(name)
    W.fetch_icon = slow_first
    W.ICON_MAX_ASKED, W.ICON_GAP_S, W.ICON_BUDGET_S, W.ICON_TIMEOUT_S = 150, 0.0, 1.0, 10.0
    store2, st2 = d / "store2", d / "state2.json"
    l1 = W.download_icons(["slow", "a1", "b1"], store2, st2, now=5000.0)
    s1 = json.loads(st2.read_text())
    l2 = W.download_icons(["slow", "a1", "b1"], store2, st2, now=5000.0 + 3600)
    s2 = json.loads(st2.read_text())
    l3 = W.download_icons(["slow"], store2, st2, now=5000.0 + 7200)
    res["late"] = {"order": list(order),
                   "first": [l1["asked"], l1["left"], l1["late"], l1["late_name"],
                             0 < l1["late_s"] < W.ICON_TIMEOUT_S],
                   "state1": s1.get("late"),
                   "second": [l2["asked"], l2["kept"], l2["failed"], l2["left"], l2["late"], l2["why"]],
                   "state2": [s2["failed"].get("slow", {}).get("why"), s2.get("late")],
                   "third": [l3["asked"], l3["waiting"]]}
    # ...and an answer of any kind ends the count: a name late once, then answered, is late no more
    st3 = d / "state3.json"
    st3.write_text(json.dumps({"v": 1, "failed": {}, "late": {"quick": {"at": 4000.0, "n": 1}}}))
    n = len(order)
    W.download_icons(["quick", "zz"], store2, st3, now=6000.0)
    res["late_answered"] = [order[n:], json.loads(st3.read_text()).get("late")]
    # late_s, on which the warning rests, is how long the late request itself had been out, not the run
    begun = {}

    def second_late(name, timeout):
        order.append(name)
        begun[name] = time.monotonic()
        time.sleep(1.0 if name == "early" else 6)
        return img(name)
    W.fetch_icon = second_late
    W.ICON_BUDGET_S = 3.0
    l4 = W.download_icons(["early", "later"], store2, d / "state8.json", now=6500.0)
    out_for = time.monotonic() - begun.get("later", 0.0)
    W.ICON_BUDGET_S = 1.0
    W.fetch_icon = slow_first
    res["late_s"] = [l4["late_name"], l4["kept"], -0.3 <= out_for - l4["late_s"] <= 0.3]
    # the places this script writes are under the root by name as well: a state file named elsewhere is refused
    fr = d / "fake_repo"
    fp = fr / "data" / "processed" / "ptr"
    (fp / "icons").mkdir(parents=True)
    fake = types.SimpleNamespace(ROOT=fr, P=fp, SITE_DIR=fp / "site", ICONS_DIR=fp / "icons",
                                 PARS_FILE=fp / "data" / "ptr_pars.json")
    clean = W.tree_faults(fake)
    fake.ICONS_STATE = fr / "data" / "icons_state.json"
    res["tree_faults"] = [clean, W.tree_faults(fake)]
    # the time box is the box: what the asking waits for its requests adds up to ICON_BUDGET_S and no more
    joins = []
    real_thread = W.threading.Thread

    class Recorded(real_thread):
        def join(self, timeout=None):
            joins.append(timeout)
            return super().join(timeout)
    W.threading.Thread = Recorded
    t = time.monotonic()
    W.download_icons(["slow"], store2, d / "state4.json", now=7000.0)
    took = time.monotonic() - t
    W.threading.Thread = real_thread
    res["box_waits"] = [len(joins), None not in joins and sum(joins) <= W.ICON_BUDGET_S + 1e-9,
                        took < W.ICON_BUDGET_S + 1.0]
    # a failure dated in the future (a clock that was wrong once) does not keep a name from being asked
    st5 = d / "state5.json"
    st5.write_text(json.dumps({"v": 1, "failed": {"future": {"at": 8000.0 + 10 * 86_400, "n": 1, "why": "x"}}}))
    n = len(order)
    f8 = W.download_icons(["future"], store2, st5, now=8000.0)
    res["future"] = [order[n:], f8["waiting"]]
    # what a stopped run left half written in the store goes, whatever name it bears
    (store2 / "stale.jpg.tmp").write_bytes(b"half an image of a stopped run")
    W.download_icons(["fresh"], store2, d / "state6.json", now=9000.0)
    res["stale_tmp"] = sorted(p.name for p in store2.glob("*.tmp"))
    # a temporary name that is a link (here made while the request was out) is replaced, never written through:
    # the store's, a name cache's and a copied file's
    outside = d / "outside.bin"
    outside.write_bytes(b"a file outside the store")

    def plants(name, timeout):
        order.append(name)
        (store2 / f"{name}.jpg.tmp").symlink_to(outside)
        return img(name)
    W.fetch_icon = plants
    W.download_icons(["racy"], store2, d / "state7.json", now=9100.0)
    (d / "j.json.tmp").symlink_to(outside)
    W.write_json(d / "j.json", {"a": 1})
    caches_live, caches = d / "caches_live", d / "caches"
    caches_live.mkdir()
    caches.mkdir()
    live_paths = {k: caches_live / f"{k.lower()}.json" for k in W.MERGED + W.COPIED}
    dest_paths = {k: caches / f"{k.lower()}.json" for k in W.MERGED + W.COPIED}
    for p in live_paths.values():
        p.write_text("{}")
    (caches / "crafted_ids.json.tmp").symlink_to(outside)
    (caches / "names_items.json.tmp").symlink_to(outside)
    W.write_name_caches(live_paths, dest_paths, d / "no_report_names.json")
    res["links"] = [outside.read_bytes() == b"a file outside the store",
                    (store2 / "racy.jpg").read_bytes() == img("racy") and not (store2 / "racy.jpg").is_symlink(),
                    json.loads((d / "j.json").read_text()) == {"a": 1} and not (d / "j.json").is_symlink(),
                    (caches / "crafted_ids.json").read_text() == "{}"
                    and not (caches / "crafted_ids.json").is_symlink(),
                    not (caches / "names_items.json").is_symlink(),
                    sorted(p.name for p in [*store2.glob("*.tmp"), *caches.glob("*.tmp"), *d.glob("*.tmp")])]
# what a gear record's item is without its level
tally = W.new_tally()
res["item"] = [W.without_level(x, tally) for x in (
    {"id": 5, "ilvl": 324, "set": 9, "gems": [{"id": 77, "itemLevel": 295, "icon": "Gem One.JPG"}, 78, None],
     "bonus": [1, 2]},
    {"id": 6, "ilvl": 1}, {"id": 7, "gems": [{"itemLevel": 295}]}, None)]
res["tally"] = [tally["items"], sorted(tally["values"]), tally["gems"], sorted(tally["gem_icons"])]
res["left"] = [W.levels_left(x) for x in (
    {"rows": {"ilvl": [0, 0]}, "specs": {"a": {"items": [[{"id": 1, "ilvl": None}]]}}},
    {"rows": {"ilvl": [0, 380]}}, {"lv": [324]}, {"specs": {"a": {"items": [[{"id": 1, "iup": 0}]]}}},
    {"cols": {"il": ["AAA="]}}, {"s": {"ibase": [None, 324]}}, {"vals": ["1", "{'id': 2, 'itemLevel': 295}"]},
    {"g": "{'itemLevel': 1}"})]
res["connects"] = connects
print(json.dumps(res))
'''


def iso(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))


def tree(base: pathlib.Path, skip: pathlib.Path | None = None) -> dict:
    """Every file under `base` -> the sha1 of its bytes, but for what is under `skip` and Python's own caches."""
    out = {}
    for p in sorted(base.rglob("*")):
        if "__pycache__" in p.parts or (skip is not None and (p == skip or skip in p.parents)):
            continue
        if p.is_file():
            out[str(p.relative_to(base))] = hashlib.sha1(p.read_bytes()).hexdigest()
        elif p.is_dir() and not any(p.iterdir()):
            out[str(p.relative_to(base)) + "/"] = "empty directory"
    return out


def gz_json(path: pathlib.Path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def gz_text(path: pathlib.Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return fh.read()


def tuesday_15(anchor_ms: float) -> float:
    """The newest Tuesday 15:00 UTC at or before the instant: the test realm's one reset, written out again
    here from the calendar and not from the builder's function."""
    t = datetime.datetime.fromtimestamp(anchor_ms / 1000, datetime.timezone.utc)
    b = t.replace(hour=15, minute=0, second=0, microsecond=0)
    while b.weekday() != 1 or b > t:
        b -= datetime.timedelta(days=1)
    return b.timestamp() * 1000


# ---- the search for an item level, written here and not taken from the script ------------------------------------
LEVEL_KEYS = ("ilvl", "il", "lv", "ibase", "iup")


def walk(doc, at=""):
    """(where, key, value) of every key of a document."""
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield at, k, v
            yield from walk(v, f"{at}.{k}")
    elif isinstance(doc, list):
        for v in doc:
            if isinstance(v, (dict, list)):
                yield from walk(v, at + "[]")


def says(v) -> bool:
    """A value that says something: not null, not zero, not empty, nor a list or an object of only those."""
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, (list, tuple)):
        return any(says(x) for x in v)
    if isinstance(v, dict):
        return any(says(x) for x in v.values())
    return bool(v)


def levels_in(doc) -> list:
    """The keys an item level is filed under that hold something, as the last name of where they are."""
    return sorted({k for _at, k, v in walk(doc) if k in LEVEL_KEYS and says(v)})


def icons_in(doc) -> list:
    """Every value under the key "ic" that is not null."""
    return [v for _at, k, v in walk(doc) if k == "ic" and v is not None]


with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
    tp = pathlib.Path(tmp).resolve()
    tx = pathlib.Path(tmp2).resolve()       # the driver, its plan and what it was asked: outside the tree
    shutil.copytree(ROOT / "scripts", tp / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (tp / "data" / "processed" / "icons").mkdir(parents=True)
    for d in ("site/icons", "docs"):
        (tp / d).mkdir(parents=True)
    for f in LIVE_DATA:
        shutil.copyfile(ROOT / "data" / f, tp / "data" / f)
    (tp / "data" / "ptr.json").write_text(json.dumps(SWITCH, indent=1))
    (tx / "drive.py").write_text(DRIVER)
    # where LIVE's journals begin, set in the copy to three days ago: an edge inside the window, which the
    # builder publishes as retention.held_from. It is not the test realm's edge
    rp = tp / "scripts" / "retention.py"
    held = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3 * 86400))
    planted_held = "\nHELD_FROM = None\n" in rp.read_text()
    rp.write_text(rp.read_text().replace("\nHELD_FROM = None\n", f'\nHELD_FROM = "{held}"\n'))
    P = tp / ptr_source.P.relative_to(ptr_source.ROOT)
    STORE = tp / ptr_source.ICONS_DIR.relative_to(ptr_source.ROOT)
    STATE = STORE.with_name(STORE.name + "_state.json")
    sw = ptr_source.read_switch(tp / "data" / "ptr.json")
    now_ms = time.time() * 1000
    facts = ptr_fixture.make_root(P, runs=140, days=13, seed=7, now_ms=now_ms, switch=sw, icons=True)
    csv_path = P / "data" / "mythic_runs.csv.gz"
    csv_bytes = csv_path.read_bytes()
    df = pd.read_csv(csv_path)
    one = df.iloc[0]
    img = ptr_fixture.icon_jpeg

    # ---- the report's own names: one item live knows is given another name, to see whose name is printed ----
    live_items = json.loads((tp / "data" / "names_items.json").read_text())
    live_icons = json.loads((tp / "data" / "names_icons.json").read_text())
    live_enchs = json.loads((tp / "data" / "names_enchants.json").read_text())
    names_path = P / "data" / "ptr_names.json"
    seen = json.loads(names_path.read_text())
    shared = sorted(k for k in seen["items"] if (live_items.get(k) or {}).get("n"))
    renamed = shared[0] if shared else None
    if renamed:
        seen["items"][renamed] = {"n": "A Name Only The Report Gives", "q": 4, "ic": "only_the_report.jpg"}
    # ...and an item the reports name and nobody wears: no built file names its icon, the reports do. Its name
    # sorts before every other, so being asked for LAST is the order of the rule and not of the alphabet.
    UNWORN = "0_unworn_icon"
    seen["items"]["999001"] = {"n": "An Item Nobody Wears", "q": 4, "ic": UNWORN + ".jpg"}
    names_path.write_text(json.dumps(seen, ensure_ascii=False))
    pars_file = json.loads((P / "data" / "ptr_pars.json").read_text())["pars"]

    # ---- the icons. Seven of the most worn items that only the test realm has, each with an icon of its own:
    #   n_ok    no image anywhere: asked for by the first build, comes, and is in that build's files
    #   n_404, n_html, n_big   no image anywhere, and none comes: not there, not an image, too big
    #   n_torn  the store holds half a file under its name: no image either, until a whole one comes
    #   n_live  live's store holds its image, the test realm's does not
    #   n_both  both do
    #   and an eighth whose icon, as its report gives it, is a path out of the folder
    # and of the two gems' icons, which no built file names, one is missing from the store.
    wearers = collections.Counter()
    journal_levels = collections.Counter()
    with (P / "data" / "processed" / "gear.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            for it in json.loads(line).get("gear") or []:
                if isinstance(it, dict) and it.get("id"):
                    wearers[str(it["id"])] += 1
                    journal_levels[it.get("ilvl")] += 1
    made_up = {str(i) for i in facts["items_made_up"]}
    icon_of = {k: v[2] for k, v in facts["items"].items()}
    cast_ids = [k for k, _n in wearers.most_common() if k in made_up and k != "281838"][:8]
    hostile_id = cast_ids.pop()             # ...and one whose report gives it an icon that is no name at all
    n_ok, n_404, n_html, n_big, n_torn, n_live, n_both = (icon_of[k] for k in cast_ids)
    seen["items"][hostile_id]["ic"] = "../../../../site/icons/evil.jpg"
    names_path.write_text(json.dumps(seen, ensure_ascii=False))
    lacking1 = sorted([n_ok, n_404, n_html, n_big, n_torn])
    never = {n_404: "HTTP 404", n_html: "not a JPEG image", n_big: "20 KB or more"}
    g_held, g_miss = facts["gem_icons"]
    for name in (n_ok, n_404, n_html, n_big, n_live, g_miss):
        (STORE / f"{name}.jpg").unlink()
    (STORE / f"{n_torn}.jpg").write_bytes(img(n_torn)[:60])
    store0 = tree(STORE)
    # live's store: the image of every icon live's own caches give an item of the fixture and a rune of the
    # Folio, of the two above, and one more
    live_named = sorted({live_icons[k] for k in facts["items"] if live_icons.get(k)}
                        | {r["icon"] for nd in json.loads((tp / "data" / "folio_runes.json").read_text())["nodes"]
                           for r in nd["runes"]})
    PLAN = {"default": "ok", "set": {"ICON_GAP_S": 0.0}, "names": {n_404: "404", n_html: "html", n_big: "big"}}

    # ---- the live side: a file with known bytes wherever it keeps one -----------------------------------------
    live = {
        "data/mythic_runs.csv.gz": gzip.compress(b"character,server\nlive,export\n"),
        # a rating for a test-realm character under the test realm's own region: joined by name, it would show
        "data/rio_scores.csv.gz": gzip.compress(
            f"{one['character']},{one['server']},PTR,3000.0,2026-12-20\n".encode("utf-8")),
        "data/processed/rio_scores.csv.gz": gzip.compress(
            f"{one['character']},{one['server']},PTR,3100.0,2026-12-20\n".encode("utf-8")),
        "data/tuning_patches.json": json.dumps({"patches": [{
            "label": "a live tuning pass", "date": iso(now_ms - 5 * 86_400_000)[:10],
            "regions": {"default": iso(now_ms - 5 * 86_400_000)}}]}).encode(),
        "data/collection_gaps.json": json.dumps([{"from": iso(now_ms - 2 * 86_400_000),
                                                  "to": iso(now_ms - 86_400_000), "note": "a live outage"}]).encode(),
        "data/processed/prune_state.json": json.dumps({"days": 24, "mode": "applied", "at": iso(now_ms),
                                                       "cut": iso(now_ms - 24 * 86_400_000), "counts": {}}).encode(),
        "data/processed/fetch_health.txt": b"fetched_at=2026-12-21T06:00:00Z\nsweep.public_runs=52930\n"
                                           b"export.rows=189809\n",
        # the live journal answers for the same player with an item nobody on the test realm wears
        "data/processed/gear.jsonl": (json.dumps({
            "report_code": one["report_code"], "fight_id": int(one["fight_id"]), "character": one["character"],
            "server": one["server"], "class": one["class"], "spec": one["spec"], "actor": 1,
            "gear": [{"id": 999999, "ilvl": 700}] * 18, "talents": None, "flask": None}) + "\n").encode("utf-8"),
        "data/processed/players.jsonl": b'{"live": "journal"}\n',
        "data/processed/trait_union.json.gz": gzip.compress(b'{"v": 1, "live": true}'),
        "data/processed/icons/inv_live_icon.jpg": b"\xff\xd8 a live icon",
        "site/index.html": (ROOT / "site" / "index.html").read_bytes(),
        "site/data.json.gz": gzip.compress(b'{"live": "payload"}'),
        "site/stats.json.gz": gzip.compress(b'{"live": "stats"}'),
        "site/builds.json.gz": gzip.compress(b'{"live": "builds"}'),
        "site/folio.json.gz": gzip.compress(b'{"live": "folio"}'),
        "site/talents.json.gz": gzip.compress(b'{"live": "talents"}'),
        "site/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=189809\nnewest_row=2026-12-21T05:40:00Z\n"
                                 b"retention.resets=3\nretention.stale=0\n[season] [emb] verdict: ok\n",
        "site/icons/inv_live_icon.jpg": b"\xff\xd8 a live icon",
        "docs/data.json.gz": gzip.compress(b'{"live": "payload"}'),
        "docs/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=189809\n",
        # the one icon of the talents case that live holds (case 8)
        "site/icons/spell_in_live.jpg": b"live's image of a spell, whatever its bytes",
    }
    for name in live_named + [n_live, n_both]:
        live[f"site/icons/{name}.jpg"] = b"live's image of " + name.encode()
    for rel, body in live.items():
        (tp / rel).parent.mkdir(parents=True, exist_ok=True)
        (tp / rel).write_bytes(body)
    # ...and under the test realm's root, at the three places the moved builder would look for a rating journal,
    # a tuning pass and an icon store. Nothing writes them today; the test realm has none of the three whatever
    # is there.
    (P / "data" / "rio_scores.csv.gz").write_bytes(live["data/rio_scores.csv.gz"])
    (P / "data" / "tuning_patches.json").write_bytes(live["data/tuning_patches.json"])
    (P / "data" / "processed" / "icons").mkdir()
    (P / "data" / "processed" / "icons" / "inv_only_here.jpg").write_bytes(b"\xff\xd8 an icon")
    # no request leaves this test: a proxy that is a closed local port, for every child
    env = {k: v for k, v in os.environ.items() if k not in ("PTR_ICONS", "GITHUB_ACTIONS")}
    env.update({"PYTHONDONTWRITEBYTECODE": "1", "PTR_TEST_DIR": str(tx), "NO_PROXY": "", "no_proxy": ""},
               **{k: "http://127.0.0.1:9" for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
                                                    "ALL_PROXY", "all_proxy")})
    site = P / "site"
    asked_log = tx / "asked.log"
    asked_log.write_text("")
    taken = [0]

    def build(pre=None, plan=None, direct=None):
        """One run of the script. As a rule through the driver, with the stand-in and the leave to ask;
        direct: the script itself, with these variables and nothing standing in."""
        if direct is not None:
            cmd, e = [sys.executable, "-B", "-u", str(tp / "scripts" / "build_ptr.py")], {**env, **direct}
        else:
            (tx / "plan.json").write_text(json.dumps({**PLAN, **(plan or {}), "pre": pre or ""}))
            cmd, e = [sys.executable, "-B", "-u", str(tx / "drive.py")], {**env, "PTR_ICONS": "1"}
        return subprocess.run(cmd, cwd=tp, capture_output=True, text=True, timeout=900, env=e)

    def asked() -> list:
        """The names the stand-in was asked for since the last look."""
        names = asked_log.read_text().split()
        new, taken[0] = names[taken[0]:], len(names)
        return new

    def leftovers():
        return sorted(p.name for p in P.iterdir() if p.name.startswith("site") and p.name != "site")

    def health_of(d):
        return dict(ln.split("=", 1) for ln in (d / "build_health.txt").read_text().splitlines()
                    if "=" in ln and not ln.startswith("["))

    def failed_names() -> dict:
        return json.loads(STATE.read_text())["failed"] if STATE.is_file() else {}

    def vocabulary(doc) -> dict:
        return {str(e["id"]): e for sp in doc["specs"].values() for col in sp["items"] for e in col}

    def icons_hold(d) -> tuple:
        """(every icon a built file names has an image where the page will ask for it, the names without one)"""
        own = set(json.loads((d / "meta.json").read_text())["own_icons"])
        named = {v for f in d.glob("*.json.gz") for v in icons_in(gz_json(f))}
        bad = sorted(str(v) for v in named
                     if not isinstance(v, str)
                     or not ((d / "icons" / f"{v}.jpg").is_file() if v in own else (tp / "site" / "icons" / f"{v}.jpg").is_file()))
        return not bad, bad

    before = tree(tp, skip=P)

    # ---- 1: the first hour -----------------------------------------------------------------------------------
    r1 = build()
    after1 = tree(tp, skip=P)
    asked1 = asked()
    clean1 = r1.returncode == 0 and "::warning::" not in r1.stdout
    check(clean1, f"run 1: build_ptr.py exits 0 without a warning (exit {r1.returncode})"
          + ("" if clean1 else "\n" + (r1.stdout + r1.stderr)[-3000:]))
    moved = {k for k in set(before) | set(after1) if before.get(k) != after1.get(k)}
    check(not moved and len(before) > 150 and all((tp / rel).read_bytes() == body for rel, body in live.items()),
          f"run 1: NOT ONE of the {len(before)} files outside data/processed/ptr was written, changed or removed, "
          f"the {len(live)} live files with known bytes among them, live's icon store included "
          f"({sorted(moved)[:6]})")
    names = sorted(p.name for p in site.iterdir()) if site.is_dir() else []
    payload_name = "data.json.gz"
    check(names == sorted(["build_health.txt", "builds.json.gz", payload_name, "folio.json.gz", "icons", "meta.json",
                           "stats.json.gz"]) and not leftovers(),
          f"run 1: the site directory holds the payload (gzipped, the form the page asks for first), three sidecars, "
          f"the health file, meta.json and its own icons/, no talents document, and nothing is left beside it "
          f"({names}, {leftovers()})")
    if not names or r1.returncode != 0:
        print((r1.stdout + r1.stderr)[-4000:])
        print(f"\nFAILED ({fails} failures): nothing more can be checked")
        sys.exit(1)
    payload = gz_json(site / payload_name)
    health = (site / "build_health.txt").read_text()
    hl = health_of(site)
    meta = json.loads((site / "meta.json").read_text())
    builds, stats, folio = (gz_json(site / f) for f in ("builds.json.gz", "stats.json.gz", "folio.json.gz"))
    R, ret = payload["rows"], payload["retention"]
    N = len(R["dps"])

    # the test realm's own facts
    check(payload["season"] == LABEL == meta["label"], f"run 1: the payload's season is the switch's label ({payload['season']!r})")
    anchor = float(df["started_at"].max())
    cut = tuesday_15(anchor) - 14 * 86_400_000
    check(ret["resets"] == 3 and ret["reset_rules"] == {"*": [1, 15]} and ret["cut"].get("PTR") == iso(cut)
          and len(set(ret["cut"].values())) == 1,
          f"run 1: three resets kept, ONE reset rule for every row, Tuesday 15:00 UTC, and the window is cut on it "
          f"(reset_rules {ret['reset_rules']}, cut {ret['cut']}, expected {iso(cut)})")
    check(N == len(df) == facts["rows"] and ret["dropped"] == 0 and float(df["started_at"].min()) >= cut,
          f"run 1: every one of the {len(df):,} exported rows is published ({N:,}; {ret['dropped']} set aside)")
    check(payload["regions"] == [SWITCH["region"]], f"run 1: one region, the switch's ({payload['regions']})")
    check(len(payload["charscore"]) == max(R["char"]) + 1 > 100 and set(payload["charscore"]) == {-1},
          f"run 1: no character is rated, although live's Raider.IO journals rate {one['character']} "
          f"({len(payload['charscore'])} characters, scores {sorted(set(payload['charscore']))[:4]})")
    want_pars = [int(pars_file.get(d, {}).get("s", 0)) for d in payload["dungeons"]]
    check(payload["pars"] == want_pars and payload["dungeons"] == sorted(SWITCH["encounters"].values())
          and want_pars[payload["dungeons"].index("Iron Docks")] == 0 and sum(1 for s in want_pars if s) == 7,
          f"run 1: the timers are the file's, in the dungeons' order, 0 for the dungeon it names none for "
          f"({dict(zip(payload['dungeons'], payload['pars']))})")
    want_timed = [{"timed": 1, "none": 0}.get(m, -1) for m in df["medal"].astype(object).where(df["medal"].notna(), None)]
    c_timed = collections.Counter(R["timed"])
    check(R["timed"] == want_timed and min(c_timed[1], c_timed[0], c_timed[-1]) >= 5,
          f"run 1: timed is 1 / 0 / -1 for the medal timed / none / blank, row for row ({dict(c_timed)})")
    # (this check held the row's item level against the export's until 2026-12-21: the level is withheld now)
    check(R["key"] == df["key_level"].tolist() and R["kdur"] == df["keystone_s"].round(0).astype(int).tolist(),
          "run 1: key level and the keystone clock are the export's, row for row")

    # no item level
    texts = {f.name: gz_text(f) for f in sorted(site.glob("*.json.gz"))}
    docs1 = {name: json.loads(t) for name, t in texts.items()}
    found = {name: levels_in(d) for name, d in docs1.items() if levels_in(d)}
    keys = {k for d in docs1.values() for _at, k, _v in walk(d)}
    check(set(df["item_level"]) == {367, 380} and journal_levels.get(324, 0) > 5000 and not found
          and "ilvl" in keys and not ({"il", "lv", "ibase", "iup"} & keys) and set(R["ilvl"]) == {0}
          and len(R["ilvl"]) == N and len(docs1) == 4 and not levels_in(meta),
          f"run 1: NO ITEM LEVEL in the payload, a sidecar or meta.json: no key named ilvl, il, lv, ibase or iup "
          f"holds anything (ilvl is a column of zeros and null on an entry; the four others are not there at all), "
          f"although the export gives every row 367 or 380 and the journal {journal_levels.get(324, 0):,} items "
          f"324 (found {found}; keys {sorted(set(LEVEL_KEYS) & keys)})")
    gems = sorted({v for sp in payload["specmeta"]["specs"].values() for dim in [sp["dims"].get("gems") or {}]
                   for band in dim.values() for e in band["e"] for v in [sp["vals"][e["v"]]]})
    check(not any("itemLevel" in t for t in texts.values()) and gems == ["240890", "240983"]
          and "itemLevel" not in health,
          f"run 1: nor a gem's: a gem is in the files as its id and nothing else, although the journal gives each "
          f"a level and an icon ({gems})")
    n_items = sum(journal_levels.values())
    check(hl.get("ptr.item_levels") == "withheld" and hl.get("ptr.item_levels.rows") == str(len(df))
          and hl.get("ptr.item_levels.row_values") == "2" and hl.get("ptr.item_levels.items") == str(n_items)
          and hl.get("ptr.item_levels.item_values") == str(len(journal_levels))
          and int(hl.get("ptr.item_levels.gems", 0)) > 1000 and hl.get("builds.item_levels") == "0"
          and hl.get("ilvl.unknown_rows") == "all (no item_level column)",
          f"run 1: and the health file says so plainly, with the counts: withheld, from {hl.get('ptr.item_levels.rows')} "
          f"rows and {hl.get('ptr.item_levels.items')} items ({n_items:,} in the journal) and "
          f"{hl.get('ptr.item_levels.gems')} gems; the builder's own lines read builds.item_levels=0 and no "
          f"item_level column")

    # nothing of live
    check(payload["tuning"] is None and set(R["post"]) == {-1} and payload["gaps"] == [] and payload["coverage"] == {}
          and ret["disk"] is None and ret["held_from"] is None,
          f"run 1: no tuning pass, no outage, no sweep facts, no pruner state, no edge of live's journals: live has "
          f"all five (tuning {payload['tuning']}, gaps {payload['gaps']}, coverage {payload['coverage']}, "
          f"disk {ret['disk']}, held_from {ret['held_from']}"
          + ("" if planted_held else "; retention.py no longer reads HELD_FROM = None, so no edge was planted") + ")")
    text = json.dumps(payload) + health
    said = [w for w in ("Raider.IO", "8 dungeons", "Midnight Season 2", "sweep.") if w in text]
    check(not said and ret["exceptions"] == [],
          f"run 1: neither the payload nor the health file names Raider.IO, eight dungeons, the live season or the "
          f"leaderboard sweep ({said}, exceptions {ret['exceptions']})")

    # the health file
    check(health.startswith("built=") and hl.get("rows") == str(N) and hl.get("retention.resets") == "3"
          and hl.get("fetch.runs.distinct") == str(facts["runs"]) and "fetch.sweep.public_runs" not in hl
          and hl.get("ptr.csv.rows") == str(len(df)) and hl.get("ptr.csv.rows_dropped") == "0"
          and hl.get("ptr.paths_unknown") == "none" and hl.get("ptr.pars.none") == "Iron Docks"
          and not any(k.startswith("ptr.traits") for k in hl),
          f"run 1: the health file is the test realm's own: its build, its collector's lines, the export's check, "
          f"and no line of a trait reader that left none (rows {hl.get('rows')}, fetch.runs.distinct "
          f"{hl.get('fetch.runs.distinct')}, ptr.csv.rows_dropped {hl.get('ptr.csv.rows_dropped')}, "
          f"ptr.paths_unknown {hl.get('ptr.paths_unknown')})")
    check((tp / "site" / "build_health.txt").read_bytes() == live["site/build_health.txt"]
          and not (tp / "site" / "ptr").exists(),
          "run 1: site/build_health.txt, the file the watchdog and the timer read, is byte for byte live's")

    # meta.json
    newest = iso(float(df["started_at"].max()))
    runs = df.groupby(["report_code", "fight_id"]).ngroups
    own1 = sorted(p.stem for p in (site / "icons").iterdir())
    check(meta == {"v": 1, "source": "ptr", "label": LABEL, "built": payload["built"], "rows": N, "runs": runs,
                   "newest_row": newest, "resets": 3, "wowhead_env": "ptr-2", "own_icons": own1},
          f"run 1: meta.json holds the label, the payload's build stamp, rows, runs, the newest row, the resets, "
          f"the word for wowhead's test environment and the names of its own icons "
          f"({ {k: v for k, v in meta.items() if k != 'own_icons'} }, {len(meta.get('own_icons') or [])} icons)")
    check(payload.get("wowhead_env") == "ptr-2" == meta.get("wowhead_env") and hl.get("ptr.wowhead_env") == "ptr-2"
          and list(payload)[-2:] == ["wowhead_env", "own_icons"],
          f"run 1: the payload carries the switch's word for wowhead's test environment at its top level, and so "
          f"does meta.json ({payload.get('wowhead_env')!r})")
    mt = {p.name: p.stat().st_mtime_ns for p in site.iterdir() if p.is_file()}
    check(all(mt["meta.json"] >= v for v in mt.values())
          and all(mt["meta.json"] >= p.stat().st_mtime_ns for p in (site / "icons").iterdir()),
          f"run 1: meta.json is the last file written ({sorted(mt, key=mt.get)})")

    # the sidecars
    check(builds["n"] == stats["n"] == folio["n"] == N and folio.get("built") == payload["built"],
          f"run 1: every sidecar is for the payload's {N:,} rows, the Folio for its build stamp as well")
    vocab = vocabulary(builds)
    from_live = {k: e for k, e in vocab.items() if (live_items.get(k) or {}).get("n")}
    from_report = {k: e for k, e in vocab.items() if k not in from_live}
    check(len(from_live) >= 8 and all(e["n"] == live_items[k]["n"] and e.get("ic") == live_icons.get(k)
                                      for k, e in from_live.items()),
          f"run 1: an item the live cache names keeps live's name and icon ({len(from_live)} such items)")
    check(renamed in from_live and from_live[renamed]["n"] != "A Name Only The Report Gives",
          f"run 1: also where the report calls it something else ({renamed}: {from_live.get(renamed, {}).get('n')!r})")
    # (this check asked for the report's icon on EVERY such item until 2026-12-21: now only where an image is)
    check(len(from_report) >= 40
          and all(e["n"] == facts["items"][k][0]
                  and e.get("ic") == (None if facts["items"][k][2] in never or k == hostile_id
                                      else facts["items"][k][2])
                  for k, e in from_report.items())
          and "281838" in from_report and from_report["281838"]["n"] == "Shivarra's Unerring Vision"
          and from_report["281838"]["ic"] == "8030563" and set(cast_ids + [hostile_id]) <= set(from_report),
          f"run 1: an item the live cache does not hold gets the report's own name, and the report's icon where "
          f"an image of it exists ({len(from_report)} such items, "
          f"{sum(1 for e in from_report.values() if 'ic' not in e)} of them without one: three whose image nobody "
          f"holds and one whose icon, as its report gives it, is a path out of the folder)")
    check("999999" not in vocab, "run 1: the gear is the test realm's journal's: live's record of the same player is not read")
    ench = {str(e["id"]): e["n"] for sp in builds["specs"].values() for col in sp.get("ench") or [] for e in col}
    new_e = str(facts["new_enchant"])
    check(ench.get(new_e) == "Titan's Resonance" and new_e not in live_enchs
          and all(n == live_enchs[k] for k, n in ench.items() if k in live_enchs) and len(ench) >= 10,
          f"run 1: an enchant live names keeps live's name, one it does not gets the report's, cleaned as live's "
          f"are ({new_e}: {ench.get(new_e)!r}; {len(ench)} enchants)")
    check(not any("sel" in b or "imp" in b for sp in builds["specs"].values() for b in sp["builds"])
          and not any("game" in sp for sp in builds["specs"].values())
          and hl.get("builds.import_strings") == "0" and (tp / "data" / "trait_geometry.json").is_file(),
          "run 1: no build carries a tree or an import string, although live's trait geometry is in the tree")
    for f, shape in (("names_items.json", dict), ("names_enchants.json", str), ("names_icons.json", str)):
        mine, theirs = json.loads((P / "data" / f).read_text()), json.loads((tp / "data" / f).read_text())
        check(all(mine.get(k) == v for k, v in theirs.items()) and len(mine) > len(theirs)
              and all(isinstance(v, shape) for v in mine.values()),
              f"run 1: data/processed/ptr/data/{f} is live's file, entry for entry, and {len(mine) - len(theirs)} more "
              f"in the same shape")
    check(all((P / "data" / f).read_bytes() == (tp / "data" / f).read_bytes()
              for f in LIVE_DATA[3:9]) and not (P / "data" / "trait_geometry.json").exists(),
          "run 1: the crafted list, the embellishment files and the rune table are copies of live's; the geometry is not copied")

    # the icons of the first hour
    ok_icons, bad_icons = icons_hold(site)
    named1 = {v for d in docs1.values() for v in icons_in(d)}
    check(ok_icons and len(named1) > 60 and payload.get("own_icons") == own1 and len(own1) > 40,
          f"run 1: an icon is named in a built file ONLY where its image exists: in live's store, or in the site's "
          f"own icons/ and then in own_icons, at the top of the payload as in meta.json ({len(named1)} names, "
          f"{len(own1)} of them the test realm's own; without an image: {bad_icons[:5]})")
    v1 = vocabulary(builds)
    check({n_ok, n_torn} <= named1 and {n_ok, n_torn} <= set(own1) and not (set(never) & named1)
          and not (set(never) & set(own1)) and not (set(own1) - named1)
          and all("ic" not in v1[k] for k in cast_ids[1:4]) and all(v1[k].get("n") for k in cast_ids)
          and all((site / "icons" / f"{n}.jpg").read_bytes() == img(n) for n in own1)
          and not (site / "icons" / f"{UNWORN}.jpg").exists() and not (site / "icons" / f"{g_miss}.jpg").exists()
          and hl.get("ptr.icons.left_out") == "3" and hl.get("ptr.icons.own") == str(len(own1))
          and hl.get("ptr.icons.named") == str(len(named1) + 3),
          f"run 1: of the five icons nobody held an image of, the two whose image came (one the store had none "
          f"of, one it had half a file of) are in this build's files and in icons/; the three whose image did not "
          f"come are in no file, their items still named; icons/ holds exactly the images the files name, as the "
          f"store has them, and not the images no file names (left out {hl.get('ptr.icons.left_out')}, own "
          f"{hl.get('ptr.icons.own')})")
    check(n_live in named1 and n_both in named1 and not ({n_live, n_both} & set(own1))
          and not (set(own1) & {p.stem for p in (tp / "site" / "icons").iterdir()})
          and hl.get("ptr.icons.live") == str(len(named1) - len(own1)),
          f"run 1: an icon live's store holds is named and NOT copied, whether the test realm's store has it too "
          f"or not ({hl.get('ptr.icons.live')} names are live's)")
    so = r1.stdout
    check(asked1 == lacking1 + [UNWORN, g_miss] and not (set(asked1) & set(live_named + [n_live, n_both, g_held]))
          and "only_the_report" not in asked1 and not list(tp.rglob("*evil*"))
          and not any("evil" in t for t in texts.values())
          and "icons: 7 the reports name without an image; asked 7, kept 4, failed 3" in so
          and so.index("icons: 7 the reports name") < so.index("more in data/processed/ptr/site/"),
          f"run 1: before the names are settled, and before the site is put in place, the images the reports name "
          f"and nobody holds are asked for, once each: first the five the built files name, then the icon of an "
          f"item nobody wears, then a gem's; none that live's store or the test realm's holds, not the report's "
          f"own icon of an item live has one for, and never a name that is a path ({len(asked1)} asked: {asked1})")
    st1 = tree(STORE)
    check({k: v["why"] for k, v in failed_names().items()} == never
          and all((STORE / f"{n}.jpg").read_bytes() == img(n) for n in (n_ok, n_torn, UNWORN, g_miss))
          and not any((STORE / f"{n}.jpg").exists() for n in never) and not list(STORE.glob("*.tmp"))
          and {k: v for k, v in st1.items() if k in store0 and k != f"{n_torn}.jpg"}
          == {k: v for k, v in store0.items() if k != f"{n_torn}.jpg"},
          f"run 1: what came whole is in the store (the half file replaced), what did not is not: an answer that "
          f"is no image and one of 25 KB are refused like a 404, each remembered with its reason "
          f"({ {k[:12]: v['why'] for k, v in failed_names().items()} })")
    check(hl.get("ptr.icons.asking") == "on (PTR_ICONS)" and hl.get("ptr.icons.wanted") == "7"
          and hl.get("ptr.icons.asked") == "7" and hl.get("ptr.icons.kept") == "4"
          and hl.get("ptr.icons.failed") == "3 (20 KB or more:1|HTTP 404:1|not a JPEG image:1)"
          and hl.get("ptr.icons.waiting") == "0" and hl.get("ptr.icons.left") == "0" and hl.get("ptr.icons.late") == "0"
          and hl.get("ptr.icons.fault") == "none" and hl.get("ptr.icons.failed_names") == "3"
          and hl.get("ptr.icons.store") == str(len(list(STORE.glob("*.jpg")))),
          f"run 1: the health file says what was asked and what came ("
          + ", ".join(f"{k[10:]} {v}" for k, v in hl.items() if k.startswith("ptr.icons.")) + ")")
    site1 = tree(site)

    # ---- 2 and 3: the next hour, and again -------------------------------------------------------------------
    r2 = build()
    asked2 = asked()
    builds2 = gz_json(site / "builds.json.gz")
    meta2 = json.loads((site / "meta.json").read_text())
    h2 = health_of(site)
    named2 = set(icons_in(builds2))
    check(r2.returncode == 0 and "::warning::" not in r2.stdout and asked2 == []
          and meta2["own_icons"] == own1 and named2 == set(icons_in(builds)) and icons_hold(site)[0]
          and h2.get("ptr.icons.left_out") == "3" and h2.get("ptr.icons.failed_names") == "3"
          and h2.get("ptr.icons.wanted") == "3" and h2.get("ptr.icons.waiting") == "3"
          and h2.get("ptr.icons.asked") == "0",
          f"run 2: the next hour downloads NOTHING: what came is held, and the three that failed wait a day; the "
          f"files name the same icons ({asked2}; wanted {h2.get('ptr.icons.wanted')}, waiting "
          f"{h2.get('ptr.icons.waiting')})")
    payload2 = gz_json(site / payload_name)
    stats2, folio2 = gz_json(site / "stats.json.gz"), gz_json(site / "folio.json.gz")
    caches2 = tree(P / "data", skip=P / "data" / "processed")
    store2, state2 = tree(STORE), STATE.read_bytes()
    r3 = build()
    payload3 = gz_json(site / payload_name)
    for doc in (payload2, payload3):
        doc["built"] = doc["retention"]["now"] = doc["retention"]["lag_h"] = None
    folio3 = gz_json(site / "folio.json.gz")
    folio2["built"] = folio3["built"] = None
    check(r3.returncode == 0 and tree(tp, skip=P) == before and sorted(p.name for p in site.iterdir()) == names
          and not leftovers() and payload3 == payload2 and gz_json(site / "builds.json.gz") == builds2
          and gz_json(site / "stats.json.gz") == stats2 and folio3 == folio2
          and tree(P / "data", skip=P / "data" / "processed") == caches2
          and tree(site / "icons") == {k[len("icons/"):]: v for k, v in tree(site).items() if k.startswith("icons/")}
          and tree(STORE) == store2 and STATE.read_bytes() == state2 and asked() == [],
          "run 3: a run more gives the same site (but for the build stamps), the same name caches, the same icon "
          "store and state, asks for nothing, leaves nothing beside them and moves nothing outside the root")

    # ---- 4: a path the wrapper has not been told about ----------------------------------------------------
    r4 = build(NEW_PATH)
    h4 = (site / "build_health.txt").read_text()
    check(r4.returncode == 0 and "::warning::test realm: the builder has paths build_ptr.py does not know "
          "(build_site_data.SOMETHING_NEW)" in r4.stdout and "ptr.paths_unknown=build_site_data.SOMETHING_NEW\n" in h4
          and tree(tp, skip=P) == before,
          "run 4: a path added to the builder is moved under the root with the rest and named in a warning and in "
          "the health file")
    check("\n::warning::test realm: something the builder says of the site\n" in r4.stdout
          and not any(ln.startswith("::error::") for ln in r4.stdout.splitlines()) and (site / "folio.json.gz").is_file(),
          "run 4: an error annotation the builder prints reaches the log as a warning that says test realm")
    u = subprocess.run([sys.executable, "-B", "-c", UNIT], cwd=tp, capture_output=True, text=True, timeout=120, env=env)
    got = json.loads(u.stdout) if u.returncode == 0 else {"crash": u.stderr[-1500:]}
    new = "/r/repo/data/processed/ptr"
    check(got.get("moved") == ["fake.A", "fake.DIRS", "fake.MAP", "fake.PAIR", "fake.ROOT", "fake.TEXT"]
          and got["ROOT"] == new and got["A"] == new + "/data/x.json" and got["DIRS"] == [new + "/site", new + "/docs"]
          and got["PAIR"] == [new + "/a", "/elsewhere/b"] and got["MAP"] == {"k": new + "/data/y.json", "n": "3"}
          and got["INSIDE"] == new + "/data/z.json" and got["OUTSIDE"] == "/usr/share"
          and got["TEXT"] == new + "/data/t.txt" and got["WORD"] == "/r/repository",
          f"the move: a path, a list, a tuple, a dict and a text path under the repository go under the root; one "
          f"already there, one elsewhere and a word that only begins like the root stay ({got if 'crash' in got else 'as expected'})")
    # ("a b" was no name until 2026-12-21; a space or a dot inside a report's icon is a hyphen now, as the image
    # host spells such names)
    check(got.get("tagged") == "::warning::test realm: x\nplain\n::warning::test realm: y\nrest"
          and got.get("icons") == ["8030563", "inv_helm_plate_d_01", None, None, "a-b", "ability_druid_mangle-tga",
                                   None, None, None, None, None, None, None, None, None, "x" * 120]
          and got.get("modules", [])[:1] == ["build_site_data"] and "project_tuning" in got.get("modules", [])
          and "ptr_source" not in got.get("modules", []),
          f"an annotation of the builder is passed on as a warning that says test realm; a report's icon is taken "
          f"without its .jpg, a number as it is, and only in the alphabet of a file name: never one with a slash, "
          f"a percent sign, other letters, a dot or a hyphen first, or 121 letters; the modules moved are the "
          f"builder and what it imports ({got.get('icons')})")
    check(got.get("names") == [True, True, True, True, False, False, False, False, False, False, False, False, False,
                               False, True, False, False, False],
          f"a hostile name is refused: a name is [a-z0-9_.-] with a letter or a digit first and 120 at most, so "
          f"'..', '.', '-x', 'a/b', 'a\\\\b', capitals, a space, a NUL, a number and nothing are none "
          f"({got.get('names')})")
    lim = got.get("limits") or {}
    check(lim.get("ICON_MAX_ASKED") == 150 and lim.get("ICON_BUDGET_S") == 60 and lim.get("ICON_GAP_S", 0) >= 0.35
          and lim.get("ICON_MAX_BYTES") == 20_000 and lim.get("ICON_RETRY_S") == 86_400
          and 0 < lim.get("ICON_TIMEOUT_S", 0) <= 60 and lim.get("ICON_LATE_MAX") == 2
          and got.get("net") == [["fetch_icon", "requests.get"]]
          and not ({"urllib", "http", "socket", "httpx", "urllib3", "aiohttp"} & set(got.get("imports") or []))
          and got.get("net_imports") == [["fetch_icon", "requests", ""]],
          f"the bounds of the hourly run: at most 150 images and 60 seconds a run, 0.35 s between two requests, an "
          f"image under 20 KB, a failed name asked again after a day, a name left at the end of the time twice in a "
          f"row a failure; and the script's ONE request is fetch_icon's (the function the tests replace), by no "
          f"other library, and the library that sends it is imported nowhere else, under no other name ({lim}; "
          f"requests sent from {got.get('net')}; imported in {got.get('net_imports')})")
    fe = got.get("fetch") or {}
    zam = "https://wow.zamimg.com/images/wow/icons/medium/"
    check(fe.get("urls") == [zam + "abc.jpg", zam + "abc.jpg", zam + "x_y.jpg"]
          and fe.get("keys") == ["allow_redirects", "headers", "stream", "timeout"] and fe.get("redirects") is False
          and fe.get("stream") is True and fe.get("timeouts") == [3.0, 3.0, 2.5] and fe.get("headers") is True
          and fe.get("read") == [20_000, 3, True] and fe.get("redirect") == "HTTP 302" and fe.get("small") == "abcd",
          f"the one request itself, run with the library replaced: the image host's address over https, live's own "
          f"header and nothing more, the time it is given, no redirect followed (a 302 is a failure), the answer "
          f"read as a stream and no more of it than 20 KB, and closed ({fe})")
    check(got.get("connects") == [],
          f"and nothing in this unit opened a connection ({got.get('connects')})")
    check(got.get("faults") == [None, "not a JPEG image", "not a JPEG image", "nothing came", "nothing came", None,
                                "20 KB or more", "not a JPEG image"],
          f"an image is kept only when it is a whole JPEG under 20 KB: one cut short, a page of text, nothing at "
          f"all and one of 20,000 bytes are not ({got.get('faults')})")
    first = got.get("first") or {}
    check(got.get("path_refused") is True and got.get("asked") == ["one", "gone", "two", "boom"]
          and first == {"asked": 4, "kept": 2, "failed": 2, "refused": 4, "waiting": 0, "left": 0, "late": False,
                        "why": {"HTTP 404": 1, "OSError": 1}}
          and got.get("store") == ["one.jpg", "two.jpg"] and got.get("bytes_ok") is True
          and sorted(got.get("state") or {}) == ["boom", "gone"]
          and got.get("outside") == ["state.json", "store"] and got.get("gaps_ok") is True
          and got.get("timeouts_ok") is True,
          f"a hostile name is refused: '../away', '..', 'a/b' and a number are never asked for and never a file; "
          f"the others are asked once each, one at a time and a gap apart, and only what came is in the store "
          f"({got.get('asked')}, {first}, {got.get('store')})")
    check(got.get("within_a_day") == [0, 2, 0] and (got.get("after_a_day") or [None])[:3] == [2, 0, ["gone", "boom"]]
          and (got.get("after_a_day") or [0, 0, 0, 0])[3] == 2 and got.get("forgotten") == {}
          and got.get("cap") == [3, 5, ["n0", "n1", "n2"]],
          f"a name that failed is passed over until a day has gone, to the second, then asked again and counted; "
          f"a failure a month old leaves the state file; and a run asks for no more names than its cap "
          f"(within a day {got.get('within_a_day')}, after {got.get('after_a_day')}, cap {got.get('cap')})")
    check(got.get("box_in_a_gap") == [5, True, False, None, True] and got.get("box_waking_late") == [5, False, None]
          and got.get("box_in_a_request") == [1, 1, 2, True, "h1", True, False],
          f"the time box: when it falls between two requests the asking ends there, inside the box, and says no "
          f"request hung, also when the worker is slow to wake; a request still out when it ends holds the run no "
          f"longer, is said by its name, and is not counted as failed (between {got.get('box_in_a_gap')}, waking "
          f"late {got.get('box_waking_late')}, inside {got.get('box_in_a_request')})")
    check(got.get("box_waits") == [2, True, True],
          f"the time box is the box: what the asking waits for its requests adds up to ICON_BUDGET_S and not a "
          f"moment more ({got.get('box_waits')})")
    lt = got.get("late") or {}
    check(lt.get("order") == ["slow", "a1", "b1", "slow"] and lt.get("first") == [0, 3, True, "slow", True]
          and lt.get("state1") == {"slow": {"at": 5000.0, "n": 1}}
          and lt.get("second") == [3, 2, 1, 0, True, {"no answer within the time box": 1}]
          and lt.get("state2") == ["no answer within the time box", {}] and lt.get("third") == [0, 1]
          and got.get("late_answered") == [["zz", "quick"], {}] and got.get("forgotten_late") == {}
          and got.get("late_s") == ["later", 1, True],
          f"one host answering one name slowly starves nobody: the name whose request was still out when the time "
          f"ran out is remembered, the next run asks it after every other name, and out again it is a failure that "
          f"waits a day; an answer ends the count, a month forgets it, and how long it was out is its own request's "
          f"time, not the run's ({lt}, answered {got.get('late_answered')}, late_s {got.get('late_s')})")
    check(got.get("tree_faults") == [[], ["data/icons_state.json is not inside data/processed/ptr on the disk"]],
          f"a place this script writes that is named outside the root is refused as a link is "
          f"({got.get('tree_faults')})")
    check(got.get("future") == [["future"], 0] and got.get("stale_tmp") == []
          and got.get("links") == [True, True, True, True, True, []],
          f"a failure dated in the future does not keep a name from being asked; what a stopped run left half "
          f"written in the store goes; a temporary name that is a link (the store's, a name cache's, a copied "
          f"file's) is replaced and never written through ({got.get('future')}, {got.get('stale_tmp')}, "
          f"{got.get('links')})")
    sd = got.get("settled") or {}
    check(sd.get("docs") == {
              "a.json.gz": {"x": [{"id": 1, "ic": "in_live"}, {"id": 2, "ic": "in_store"}, {"id": 3}, {"id": 4},
                                  {"id": 5}, {"id": 6}, {"id": 7}, {"id": 8, "ic": None}, {"id": 9, "ic": "in_both"}],
                            "deep": {"er": [[{"ic": "in_store", "es": [{}, {"ic": "in_live"}]}]]}},
              "b.json.gz": {"rows": [1, 2, 3], "n": {"ic": "in_live"}}}
          and sd.get("own") == ["in_store"] and sd.get("lacking") == ["huge", "nowhere", "torn"]
          and sd.get("changed") == ["a.json.gz"] and sd.get("counts") == [6, 2, 12, 4, 2]
          and sd.get("site") == ["icons", "icons/in_store.jpg"] and sd.get("copied_ok") is True,
          f"the documents: a name stays with an image in live's store (never copied, never opened) or in the test "
          f"realm's (copied); a name without one, half a file, a file of 30 KB, a name that would leave the "
          f"folder and a number are taken out wherever they are, and only a document that lost one is written "
          f"again ({sd.get('own')}, {sd.get('lacking')}, {sd.get('counts')})")
    check(got.get("item") == [{"id": 5, "set": 9, "gems": [77, 78], "bonus": [1, 2]}, {"id": 6}, {"id": 7}, None]
          and got.get("tally") == [2, [1, 324], 2, ["gem-one"]]
          and got.get("left") == [[], [".rows.ilvl"], [".lv"], [".specs.a.items[][].iup"], [".cols.il"],
                                  [".s.ibase"], [".vals[] (a record as text)"], [".g (a record as text)"]],
          f"an item of a gear record loses its level and its gems become ids; the script's own search passes a "
          f"column of zeros and a null, and finds a level, a lean of 0, a level column, a baseline and a gem "
          f"printed as text, in a list or under a key ({got.get('left')})")

    # ---- 5: icons, a day later -------------------------------------------------------------------------------
    def age_failures(seconds):
        st = json.loads(STATE.read_text())
        for v in st["failed"].values():
            v["at"] = time.time() - seconds
        STATE.write_text(json.dumps(st))

    age_failures(86_400 - 900)
    r5a = build()
    asked5a = asked()
    age_failures(86_400 + 900)
    r5b = build(plan={"names": {n_html: "html", n_big: "big"}})      # the one that was not there has come to be
    asked5b = asked()
    f5 = failed_names()
    own5 = json.loads((site / "meta.json").read_text())["own_icons"]
    voc5 = vocabulary(gz_json(site / "builds.json.gz"))
    r5c = build()
    asked5c = asked()
    check(r5a.returncode == r5b.returncode == r5c.returncode == 0 and asked5a == [] and asked5b == sorted(never)
          and sorted(f5) == sorted([n_html, n_big]) and all(v["n"] == 2 for v in f5.values())
          and asked5c == [] and n_404 in own5 and n_html not in own5 and n_big not in own5
          and voc5[cast_ids[1]].get("ic") == n_404 and "ic" not in voc5[cast_ids[2]] and icons_hold(site)[0],
          f"run 5: a name that failed is not asked for again a quarter of an hour short of a day ({asked5a}), and "
          f"is a quarter of an hour past it ({len(asked5b)} asked); the one that then comes is in that build's "
          f"files, the two others are counted a second time and wait another day ({asked5c})")

    # ---- 6: icons, the limits; and a switch without a word for wowhead ------------------------------------
    shutil.rmtree(STORE)
    STATE.unlink()
    (tp / "data" / "ptr.json").write_text(json.dumps({k: v for k, v in SWITCH.items() if k != "wowhead"}, indent=1))
    wanted6 = sorted(named2 | set(never))       # every icon the files would name
    lack6 = sorted(n for n in wanted6 if not (tp / "site" / "icons" / f"{n}.jpg").is_file())
    r6a = build(direct={})                      # outside the hourly run: nothing is asked
    m6, p6, h6 = json.loads((site / "meta.json").read_text()), gz_json(site / payload_name), health_of(site)
    b6 = gz_json(site / "builds.json.gz")
    check(r6a.returncode == 0 and "::warning::" not in r6a.stdout and not (site / "icons").exists()
          and m6["own_icons"] == [] == p6["own_icons"] and icons_hold(site)[0]
          and set(icons_in(b6)) == set(wanted6) - set(lack6) and len(lack6) > 40
          and h6.get("ptr.icons.left_out") == str(len(lack6)) and not STORE.exists() and not STATE.exists(),
          f"run 6: with an empty store and nothing asked for, no file names an icon of the test realm's own and the "
          f"site has no icons/ folder: nothing the page could ask for in vain ({len(lack6)} names left out)")
    check(m6.get("wowhead_env") == "" == p6.get("wowhead_env") and h6.get("ptr.wowhead_env") == "none",
          f"run 6: without a word for wowhead's test environment in the switch, meta.json and the payload say '' "
          f"({m6.get('wowhead_env')!r})")
    (tp / "data" / "ptr.json").write_text(json.dumps(SWITCH, indent=1))
    r6b = build(plan={"set": {"ICON_GAP_S": 0.0, "ICON_MAX_ASKED": 4}, "names": {}})
    asked6b = asked()
    m6b, h6b = json.loads((site / "meta.json").read_text()), health_of(site)
    check(r6b.returncode == 0 and "::warning::" not in r6b.stdout and asked6b == lack6[:4]
          and m6b["own_icons"] == lack6[:4] and sorted(p.stem for p in (site / "icons").iterdir()) == lack6[:4]
          and sorted(p.stem for p in STORE.iterdir()) == lack6[:4] and h6b.get("ptr.icons.asked") == "4"
          and h6b.get("ptr.icons.left") == str(len(lack6) - 4 + 3) and m6b["wowhead_env"] == "ptr-2",
          f"run 6: of the {len(lack6) + 3} images then wanted a run asks for four and no more (its cap, 150 in the "
          f"hourly run), the first four the files name, and has those four in its files; the rest is counted as "
          f"left ({asked6b}; left {h6b.get('ptr.icons.left')})")
    r6c = build(plan={"set": {"ICON_GAP_S": 0.0, "ICON_MAX_ASKED": 4}, "names": {}})
    asked6c = asked()
    m6c = json.loads((site / "meta.json").read_text())
    check(r6c.returncode == 0 and asked6c == lack6[4:8] and m6c["own_icons"] == lack6[:8]
          and sorted(p.stem for p in (site / "icons").iterdir()) == lack6[:8],
          f"run 6: the next run asks for the next four, none twice, and has all eight in its files ({asked6c})")
    # (until 2026-12-21 the hung request below was asked FIRST by the next run, and a request still out when the
    # time ran out was always a warning: a host that never answers one name then held up every name after it,
    # hour after hour, and a healthy run whose time ran out inside a request warned)
    t0 = time.monotonic()
    r6d = build(plan={"set": {"ICON_GAP_S": 0.0, "ICON_BUDGET_S": 2.0, "ICON_TIMEOUT_S": 1.0}, "default": "hang",
                      "names": {}})
    wall6d = time.monotonic() - t0
    asked6d = asked()
    so = r6d.stdout
    late6d = json.loads(STATE.read_text()).get("late") or {}
    check(r6d.returncode == 0 and wall6d < 60 and asked6d == lack6[8:9] and not failed_names()
          and list(late6d) == [lack6[8]] and late6d[lack6[8]]["n"] == 1
          and so.count("::warning::") == 1
          and f"::warning::test realm: a request for an icon did not end in the 2 s a run gives them all and was "
              f"left ({lack6[8]}); this build goes on without that image" in so
          and so.index("::warning::test realm: a request") < so.index("more in data/processed/ptr/site/")
          and json.loads((site / "meta.json").read_text())["own_icons"] == lack6[:8] and not leftovers()
          and icons_hold(site)[0] and health_of(site).get("ptr.icons.late") == "1",
          f"run 6: a request held open for 90 s holds the build up for the 2 s it was given and no longer "
          f"({wall6d:.1f} s for the whole run): exit 0, one warning that names it, and the build goes on and is "
          f"put in place without that image; the name is not counted as failed, it is remembered as late "
          f"({asked6d}, late {late6d})")
    r6e = build(plan={"set": {"ICON_GAP_S": 0.0, "ICON_BUDGET_S": 4.0}, "names": {lack6[8]: "hang"}})
    asked6e = asked()
    f6e, h6e = failed_names(), health_of(site)
    check(r6e.returncode == 0 and "::warning::" not in r6e.stdout
          and asked6e == lack6[9:] + [UNWORN, g_held, g_miss, lack6[8]]
          and list(f6e) == [lack6[8]] and f6e[lack6[8]]["why"] == "no answer within the time box"
          and not json.loads(STATE.read_text()).get("late")
          and f"[ptr-build] icons: the time ran out while {lack6[8]} was asked for (" in r6e.stdout
          and "; it was left the run before as well and waits a day\n" in r6e.stdout
          and json.loads((site / "meta.json").read_text())["own_icons"] == [n for n in lack6 if n != lack6[8]]
          and h6e.get("ptr.icons.late") == "1" and h6e.get("ptr.icons.failed") == "1 (no answer within the time box:1)"
          and icons_hold(site)[0],
          f"run 6: the next run asks the name that was left AFTER every other name, so the rest comes; left again, "
          f"it is a failure that waits a day; and the time running out inside a request that had not been out for "
          f"longer than one request is given is a line of the log, not a warning ({len(asked6e)} asked, the last "
          f"{asked6e[-1:]}; failed {f6e})")
    age_failures(86_400 + 900)
    r6f = build(plan={"names": {}})             # a day later it is asked again, and comes
    asked6f = asked()
    r6g = build(plan={"names": {}})
    check(r6f.returncode == r6g.returncode == 0 and asked6f == [lack6[8]]
          and asked() == [] and json.loads((site / "meta.json").read_text())["own_icons"] == lack6
          and icons_hold(site)[0] and health_of(site).get("ptr.icons.left_out") == "0",
          f"run 6: a day later the name is asked again, comes, and every image is in the files; the run after that "
          f"asks for nothing ({asked6f}, {len(lack6)} own)")

    # ---- 7: the hourly run, and a network that is down ------------------------------------------------------
    gone = [lack6[0], lack6[1]]
    for name in gone:
        (STORE / f"{name}.jpg").unlink()
    state7 = STATE.read_bytes()
    r7a = build(direct={})
    h7a = health_of(site)
    check(r7a.returncode == 0 and STATE.read_bytes() == state7 and "::warning::" not in r7a.stdout
          and h7a.get("ptr.icons.asking") == "off (not the hourly run)" and h7a.get("ptr.icons.left_out") == "2"
          and "icons: 2 the reports name without an image, none asked for (not the hourly run)" in r7a.stdout
          and json.loads((site / "meta.json").read_text())["own_icons"] == lack6[2:],
          f"run 7: the script run as it is, outside the hourly run: it builds, leaves out the two icons whose "
          f"images are gone, and asks NOBODY for them ({h7a.get('ptr.icons.asking')})")
    r7b = build(direct={"GITHUB_ACTIONS": "true", "PTR_ICONS": "0"})
    check(r7b.returncode == 0 and STATE.read_bytes() == state7
          and health_of(site).get("ptr.icons.asking") == "off (PTR_ICONS)",
          "run 7: nor in the hourly run when PTR_ICONS=0 says not to")
    r7c = build(direct={"GITHUB_ACTIONS": "true"})
    f7 = failed_names()
    check(r7c.returncode == 0 and "::warning::" not in r7c.stdout and sorted(f7) == sorted(gone)
          and all(v["why"] and v["n"] == 1 for v in f7.values()) and not any((STORE / f"{n}.jpg").exists() for n in gone)
          and health_of(site).get("ptr.icons.asking") == "on (the hourly run)" and not leftovers()
          and "asked 2, kept 0, failed 2" in r7c.stdout and tree(tp, skip=P) == before,
          f"run 7: in the hourly run it asks, by its own request; with the network down (every proxy a closed "
          f"port here) both names are failures it remembers, the build is whole, exit 0, no warning "
          f"({ {k[:10]: v['why'] for k, v in f7.items()} })")
    STATE.unlink()
    stamp7 = (site / "meta.json").stat().st_mtime_ns
    r7d = build(BROKEN)
    h7d = health_of(site)
    check(r7d.returncode == 0 and (site / "meta.json").stat().st_mtime_ns > stamp7 and not leftovers()
          and "::warning::test realm: icons could not be asked for (OSError: the disk is full); this build goes "
              "on with the images already held" in r7d.stdout and "were not rebuilt" not in r7d.stdout
          and r7d.stdout.count("::warning::") == 1 and not STATE.exists() and h7d.get("ptr.icons.fault") == "OSError"
          and h7d.get("ptr.icons.left_out") == "2" and icons_hold(site)[0] and h7d.get("rows") == str(N),
          "run 7: a fault in the asking itself is one warning that says so; the build goes on, is whole and in "
          "place, names no icon without an image, and exits 0")
    r7e = build(BROKEN_OTHER)
    h7e = health_of(site)
    check(r7e.returncode == 0 and r7e.stdout.count("::warning::") == 1
          and "::warning::test realm: icons could not be asked for (RuntimeError: a fault of its own); this build "
              "goes on with the images already held" in r7e.stdout and "were not rebuilt" not in r7e.stdout
          and h7e.get("ptr.icons.fault") == "RuntimeError" and h7e.get("rows") == str(N) and icons_hold(site)[0],
          "run 7: so is a fault of any other kind than the system's")
    for name in gone:
        (STORE / f"{name}.jpg").write_bytes(img(name))

    # ---- 8: talents, the trait reader's icons and its health lines -----------------------------------------
    spells = json.loads((tp / "data" / "names_spells.json").read_text())
    SPELL_ICONS = ("spell_in_live", "spell_in_store", "spell_nowhere", "../../../site/icons/spell_hostile")
    for k, v in spells.items():
        if isinstance(v, dict) and str(k).isdigit():
            v["ic"] = SPELL_ICONS[int(k) % 4]
    (P / "data" / "names_spells.json").write_text(json.dumps(spells))
    shutil.copyfile(tp / "data" / "trait_geometry.json", P / "data" / "trait_geometry.json")
    (STORE / "spell_in_store.jpg").write_bytes(img("spell_in_store"))        # as the trait reader leaves one
    (P / "data" / "ptr_traits_health.txt").write_text(
        "ptr.traits.build=12.2.0.71569\nptr.traits.spells_named=21 of 21\n\nrows=1\n", encoding="utf-8")
    r8 = build(plan={"names": {"spell_nowhere": "404"}})
    asked8 = asked()
    h8 = health_of(site)
    tal = gz_json(site / "talents.json.gz") if (site / "talents.json.gz").is_file() else {}
    nodes = [(o.get("s"), o.get("ic")) for _at, k, v in walk(tal) if k in ("nodes", "es") and isinstance(v, list)
             for o in v if isinstance(o, dict) and o.get("s") is not None]
    want_ic = {0: "spell_in_live", 1: "spell_in_store", 2: None, 3: None}
    seen_ic = collections.Counter(ic for _s, ic in nodes)
    m8 = json.loads((site / "meta.json").read_text())
    check(r8.returncode == 0 and "::warning::" not in r8.stdout and len(nodes) > 500
          and all(ic == (want_ic[s % 4] if str(s) in spells else None) for s, ic in nodes)
          and min(seen_ic["spell_in_live"], seen_ic["spell_in_store"], seen_ic[None]) > 50
          and not any(levels_in(gz_json(f)) for f in site.glob("*.json.gz"))
          and "spell_in_store" in m8["own_icons"] and (site / "icons" / "spell_in_store.jpg").read_bytes() == img("spell_in_store")
          and "spell_in_live" not in m8["own_icons"] and icons_hold(site)[0]
          and asked8 == [] and h8.get("ptr.icons.wanted") == "0" and h8.get("ptr.icons.not_a_name", "0") != "0"
          and not list(tp.rglob("*spell_hostile*")) and tree(tp, skip=P) == before
          and gz_json(site / payload_name)["retention"]["exceptions"] != [],
          f"run 8: with a trait geometry under the root the talents document is built and its icons are held to "
          f"the same rule: the image the trait reader left in the store is published and listed, live's is "
          f"named and not copied, a name without an image and a name that would leave the folder are taken "
          f"out; neither is asked for here, the trait reader fetches a spell's icon ({len(nodes)} talents: "
          f"{dict(seen_ic)}; asked {asked8})")
    lines8 = [ln for ln in (site / "build_health.txt").read_text().splitlines() if ln.startswith("ptr.traits.")]
    check(lines8 == ["ptr.traits.build=12.2.0.71569", "ptr.traits.spells_named=21 of 21", "ptr.traits.rows=1"]
          and h8.get("rows") == str(N),
          f"run 8: the trait reader's health lines ride in the health file as they are; a line of its file that "
          f"does not begin ptr.traits. is given that beginning and cannot pass for the build's ({lines8})")
    for f in ("names_spells.json", "trait_geometry.json", "ptr_traits_health.txt"):
        (P / "data" / f).unlink()
    (STORE / "spell_in_store.jpg").unlink()
    STATE.unlink(missing_ok=True)
    # where ptr_source names the two files this script otherwise places itself (the state of its downloads beside
    # the store, the trait reader's health file beside the timers), ptr_source's names are the ones used
    named_state, named_traits = P / "state" / "icons_named_here.json", P / "state" / "traits_named_here.txt"
    named_traits.parent.mkdir(parents=True, exist_ok=True)
    named_traits.write_text("ptr.traits.where=named\n", encoding="utf-8")
    (P / "data" / "ptr_traits_health.txt").write_text("ptr.traits.where=derived\n", encoding="utf-8")
    victim = lack6[0]
    (STORE / f"{victim}.jpg").unlink()
    r8b = build(NAMED, plan={"names": {victim: "404"}})
    lines8b = [ln for ln in (site / "build_health.txt").read_text().splitlines() if ln.startswith("ptr.traits.")]
    check(r8b.returncode == 0 and asked() == [victim] and not STATE.exists() and named_state.is_file()
          and list(json.loads(named_state.read_text())["failed"]) == [victim] and lines8b == ["ptr.traits.where=named"],
          f"run 8: where ptr_source names the state of the downloads and the trait reader's health file, those are "
          f"the files used, and neither place is made up here ({lines8b}; state at "
          f"{[str(p.relative_to(P)) for p in (named_state, STATE) if p.exists()]})")
    for p in (named_state, named_traits, P / "data" / "ptr_traits_health.txt"):
        p.unlink()
    (STORE / f"{victim}.jpg").write_bytes(img(victim))

    # ---- 9: item levels, the control and the guard --------------------------------------------------------
    r9 = build(LEVELS_ON)
    asked()
    docs9 = {f.name: gz_json(f) for f in sorted(site.glob("*.json.gz"))}
    found9 = {name: levels_in(d) for name, d in docs9.items() if levels_in(d)}
    keys9 = {k for d in docs9.values() for _at, k, _v in walk(d)}
    check(r9.returncode == 0 and found9 == {"builds.json.gz": ["ibase", "il", "ilvl", "lv"], payload_name: ["ilvl"]}
          and "iup" in keys9 and set(docs9[payload_name]["rows"]["ilvl"]) == {367, 380}
          and docs9["builds.json.gz"]["lv"] == [324] and "itemLevel" in gz_text(site / payload_name)
          and health_of(site).get("ptr.item_levels") == "published",
          f"run 9, the control: with the withholding off the same search finds the levels: the row's 367 and 380, "
          f"and 324 as a column, a list, a baseline and on every entry, with a lean beside it, and a gem's level "
          f"printed in the payload ({found9})")
    r9b = build()
    site_ok = tree(site)
    r9c = build(UNDONE)
    check(r9b.returncode == 0 and r9c.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "::warning::test realm: its site files were not rebuilt (RuntimeError: an item level is in what was "
              "built, and the test realm publishes none: builds.json.gz in " in r9c.stdout
          and "; data.json.gz in " in r9c.stdout
          and not any(levels_in(gz_json(f)) for f in site.glob("*.json.gz")),
          "run 9, the guard: with the change that takes the levels off the gear undone behind the script's back, "
          "what was built is searched, the level is found and the build is refused: exit 0, one warning, the "
          "previous site byte for byte")

    # ---- 10 to 13: builds that cannot be made ---------------------------------------------------------------
    r10 = build(RAISE)
    check(r10.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "::warning::test realm: its site files were not rebuilt (ValueError: a corrupt record)" in r10.stdout
          and tree(tp, skip=P) == before and asked() == [],
          f"run 10: the builder raising half way: exit 0, one warning with the reason, the previous site byte for "
          f"byte, no half-built directory, nothing asked for (exit {r10.returncode}, left {leftovers()})")
    r10b = build(WRONG_N)
    check(r10b.returncode == 0 and tree(site) == site_ok and not leftovers()
          and f"its site files were not rebuilt (RuntimeError: stats.json.gz is for 1 rows, the payload has {N})"
          in r10b.stdout,
          f"run 10: a sidecar written for another row count than the payload's is not published: exit 0, the reason, "
          f"the previous site (exit {r10b.returncode})")
    r10c = build(EXITS)
    check(r10c.returncode == 0 and tree(site) == site_ok and not leftovers() and r10c.stdout.count("::warning::") == 1
          and "::warning::test realm: its site files were not rebuilt (SystemExit: 2); the previous ones stay"
          in r10c.stdout,
          f"run 10: the builder ending the process half way (SystemExit 2) is held the same: exit 0, one warning, the "
          f"previous site (exit {r10c.returncode})")

    # ---- 10, links: a name under the root that leads out of it ---------------------------------------------------
    def refused(r, what):
        return (r.returncode == 0 and r.stdout.count("::warning::") == 1 and what in r.stdout
                and "::warning::test realm: its site files were not rebuilt (RuntimeError: nothing was written: "
                in r.stdout)

    os.replace(STORE, P / "icons.real")     # the icon store a link to live's
    STORE.symlink_to(tp / "site" / "icons")
    pre = tree(tp, skip=P)
    rl1 = build()
    check(refused(rl1, "(icons is a link)") and asked() == [] and tree(tp, skip=P) == pre and tree(site) == site_ok
          and not leftovers(),
          f"run 10: the icon store a link to live's: nothing is asked for and nothing written, live's store least of "
          f"all; one warning names the link; the previous site stays (exit {rl1.returncode})")
    STORE.unlink()
    os.replace(P / "icons.real", STORE)
    away = tp / "data" / "ptr_data_elsewhere"   # the root's data folder a link to a folder outside the root
    os.replace(P / "data", away)
    (P / "data").symlink_to(away)
    pre = tree(tp, skip=P)
    rl2 = build()
    check(refused(rl2, "(data is a link)") and asked() == [] and tree(tp, skip=P) == pre and tree(site) == site_ok,
          f"run 10: the root's data folder a link to a folder outside the root: no name cache, copy or trait union "
          f"is written there (exit {rl2.returncode})")
    (P / "data").unlink()
    os.replace(away, P / "data")
    tmp_link = P / "data" / "names_items.json.tmp"     # a temporary name of this script's a link to live's cache
    tmp_link.symlink_to(tp / "data" / "names_items.json")
    pre = tree(tp, skip=P)
    rl3 = build()
    check(refused(rl3, "(data/names_items.json.tmp is a link)") and tree(tp, skip=P) == pre
          and tree(site) == site_ok,
          f"run 10: a temporary name of the script's a link to live's name cache: live's cache is not written "
          f"through it (exit {rl3.returncode})")
    tmp_link.unlink(missing_ok=True)
    union_tmp = P / "data" / "processed" / "trait_union.json.gz.tmp"    # ...and one of the builder's, a hard link
    os.link(tp / "data" / "processed" / "trait_union.json.gz", union_tmp)
    pre = tree(tp, skip=P)
    rl4 = build()
    check(refused(rl4, "(data/processed/trait_union.json.gz.tmp is a link)") and tree(tp, skip=P) == pre
          and tree(site) == site_ok,
          f"run 10: a temporary name of the builder's that is a second name of live's trait union: the builder never "
          f"runs, so live's union is not written through it (exit {rl4.returncode})")
    union_tmp.unlink(missing_ok=True)
    real_root = P.with_name("ptr_real")     # the root itself a link
    os.replace(P, real_root)
    P.symlink_to(real_root)
    (real_root / "site.tmp").mkdir()
    (real_root / "site.tmp" / "half.json").write_text("{half a site of a run that died")
    pre = tree(tp, skip=P)
    rl5 = build()
    check(refused(rl5, "is not inside data/processed/ptr on the disk") and tree(tp, skip=P) == pre
          and (real_root / "site.tmp" / "half.json").is_file(),
          f"run 10: the root itself a link: nothing is written or removed through it, not even the half-built site "
          f"a run that died left (exit {rl5.returncode})")
    shutil.rmtree(real_root / "site.tmp", ignore_errors=True)
    P.unlink()
    os.replace(real_root, P)
    bad = df.drop(columns=["medal"])
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        bad.to_csv(fh, index=False)
    r11 = build()
    check(r11.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "its site files were not rebuilt (RuntimeError: the export lacks the column medal)" in r11.stdout,
          f"run 11: an export without the medal column is refused by name: exit 0, the previous site stays (exit {r11.returncode})")
    csv_path.write_bytes(csv_bytes[: len(csv_bytes) // 2])
    r12 = build()
    check(r12.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "::warning::test realm: its site files were not rebuilt (" in r12.stdout,
          f"run 12: a torn export: exit 0, a warning, the previous site stays (exit {r12.returncode})")
    os.replace(site, P / "site.old")        # a run killed between the two renames of its swap
    (P / "site.tmp").mkdir()
    (P / "site.tmp" / "data.json").write_text("{half a payload")
    r13 = build()                           # the export is still torn: nothing can be built
    check(r13.returncode == 0 and tree(site) == site_ok and not leftovers(),
          f"run 13: a swap left half done is undone before anything else: the last whole site is back (left {leftovers()})")

    # ---- 14: blank cells -----------------------------------------------------------------------------------
    holes = df.copy()
    order = holes.groupby(["report_code", "fight_id"], sort=False).ngroup()
    first = [int(holes.index[order == g][0]) for g in range(5)]              # one row in each of five runs
    for i, col in zip(first, ("key_level", "deaths", "dps", "fight_id", "report_code")):
        holes[col] = holes[col].astype(object)
        holes.loc[i, col] = None
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        holes.to_csv(fh, index=False)
    r14 = build()
    p14 = gz_json(site / payload_name)
    h14 = health_of(site)
    keep = [i for i in range(len(df)) if i not in first]
    check(r14.returncode == 0 and len(p14["rows"]["dps"]) == len(df) - 5
          and p14["rows"]["key"] == df["key_level"].iloc[keep].tolist()
          and p14["rows"]["dps"] == df["dps"].iloc[keep].round(0).astype(int).tolist() and min(p14["rows"]["run"]) == 0,
          f"run 14: five rows with a blank key level, deaths, DPS, fight id or report code are left out and the other "
          f"{len(df) - 5:,} are published as they are (exit {r14.returncode}, {len(p14['rows']['dps']):,} rows)")
    check(h14.get("ptr.csv.rows_dropped") == "5" and h14.get("ptr.csv.rows") == str(len(df))
          and h14.get("ptr.csv.rows_dropped_by") == "key_level:1|deaths:1|dps:1|fight_id:1|report_code:1"
          and h14.get("ptr.csv.runs_short") == "3" and "::warning::test realm: 5 of " in r14.stdout
          and json.loads((site / "meta.json").read_text())["rows"] == len(df) - 5,
          f"run 14: and counted: in the health file by column, in a warning, and in meta.json "
          f"({h14.get('ptr.csv.rows_dropped')} dropped: {h14.get('ptr.csv.rows_dropped_by')}; "
          f"{h14.get('ptr.csv.runs_short')} runs known to be left short: a row without a fight id or a report "
          f"code names no run)")

    # ---- 15 and 16: nothing to build ---------------------------------------------------------------------------
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        df.iloc[0:0].to_csv(fh, index=False)
    (P / "data" / "ptr_traits_health.txt").write_text("ptr.traits.build=12.2.0.71569\n", encoding="utf-8")
    r15 = build()
    m15 = json.loads((site / "meta.json").read_text()) if (site / "meta.json").is_file() else {}
    check(r15.returncode == 0 and sorted(p.name for p in site.iterdir()) == ["build_health.txt", "meta.json"]
          and m15.get("rows") == 0 and m15.get("source") == "ptr" and m15.get("label") == LABEL and not leftovers()
          and m15.get("own_icons") == [] and m15.get("wowhead_env") == "ptr-2"
          and "rows=0\n" in (site / "build_health.txt").read_text()
          and "fetch.runs.distinct=" in (site / "build_health.txt").read_text()
          and "\nptr.traits.build=12.2.0.71569\n" in (site / "build_health.txt").read_text() and asked() == [],
          f"run 15: an export without a row: meta.json says rows 0 (and names no icon), the health file says why "
          f"and carries the collector's and the trait reader's lines, and no payload or icon is left to be read "
          f"({sorted(p.name for p in site.iterdir())}, {m15})")
    (P / "data" / "ptr_traits_health.txt").unlink()
    csv_path.unlink()
    shutil.rmtree(site)
    r16 = build()
    m16 = json.loads((site / "meta.json").read_text()) if (site / "meta.json").is_file() else {}
    check(r16.returncode == 0 and m16.get("rows") == 0 and "ptr.empty=no export yet" in (site / "build_health.txt").read_text(),
          f"run 16: no export yet: meta.json with rows 0 ({m16})")

    # ---- 17: live without its rune table ------------------------------------------------------------------
    csv_path.write_bytes(csv_bytes)
    runes = (tp / "data" / "folio_runes.json").read_bytes()
    (tp / "data" / "folio_runes.json").unlink()
    r17 = build()
    check(r17.returncode == 0 and not (site / "folio.json.gz").exists() and (site / "builds.json.gz").is_file()
          and not (P / "data" / "folio_runes.json").exists()
          and "\n::warning::test realm: data/folio_runes.json is missing or malformed; the site is published "
              "without the Omnium Folio\n" in r17.stdout,
          f"run 17: live without its rune table: the copy under the root goes too, the site is built without the "
          f"Folio, and the builder's own warning says whose site it is (exit {r17.returncode})")
    (tp / "data" / "folio_runes.json").write_bytes(runes)

    # ---- 18: the switch off -------------------------------------------------------------------------------
    had = (site / "meta.json").is_file() and json.loads((site / "meta.json").read_text())["rows"] == N
    (tp / "data" / "ptr.json").write_text(json.dumps({**SWITCH, "enabled": False}, indent=1))
    off_before = tree(tp, skip=site)
    r18 = build(direct={"GITHUB_ACTIONS": "true"})
    check(had and r18.returncode == 0 and not site.exists() and not leftovers() and tree(tp, skip=site) == off_before
          and "::warning::" not in r18.stdout and STORE.is_dir(),
          f"run 18: with the switch off the site directory is removed and nothing else is touched, in the root or "
          f"outside it; the images already fetched stay for the day it is on again (exit {r18.returncode}, site "
          f"there: {site.exists()})")
    tried = [ln for ln in ((tx / "connects.log").read_text().splitlines() if (tx / "connects.log").exists() else [])
             if ln.strip()]
    check(not tried, f"no run through the driver opened a connection to anywhere: the script's one request is the "
                     f"one the stand-in takes the place of ({len(tried)} tried: {tried[:3]})")
    final = tree(tp, skip=P)
    final.pop("data/ptr.json", None)
    start = dict(before)
    start.pop("data/ptr.json", None)
    check(final == start, "after all eighteen cases every file outside data/processed/ptr is what it was")

# ---- the runs played on the players' own gear, and the build list's cap (the coordinator's, 2026-12-21) --------
try:
    import inspect
    import pandas as pd
    import build_ptr as WR
    rows = []
    def run_rows(code, levels):
        return [{"report_code": code, "fight_id": 1, "item_level": lv} for lv in levels]
    rows += run_rows("ALLOWN", [260, 271.5, 288, 240, 255])          # a group on its own gear
    rows += run_rows("ONEOWN", [260, 367, 367, 367, 367])            # one player on their own gear
    rows += run_rows("TEMPLT", [380, 380, 380, 380, 384])            # the template, one a little above it
    rows += run_rows("NOTKNOWN", [0, 0, 0, 0, 0])                    # no level known
    rows += run_rows("EDGE", [300, 300, 300, 300, 300])              # at the line: not under it
    frame = pd.DataFrame(rows)
    kept, og = WR.drop_own_gear(frame)
    left = sorted(set(kept["report_code"]))
    check(og == {"runs": 2, "rows": 10} and left == ["EDGE", "NOTKNOWN", "TEMPLT"],
          f"own gear: a run with any player above 0 and under {WR.OWN_GEAR_BELOW:g} leaves whole and is counted; the "
          f"template, an unknown level and a level at the line stay ({og}, kept {left})")
    same, og0 = WR.drop_own_gear(frame[frame["report_code"] == "TEMPLT"])
    check(og0 == {"runs": 0, "rows": 0} and len(same) == 5, "own gear: a frame with none comes back as it was")
    nocol, og1 = WR.drop_own_gear(frame.drop(columns=["item_level"]))
    check(og1 == {"runs": 0, "rows": 0} and len(nocol) == len(frame), "own gear: no item_level column, nothing leaves")
    check(WR.own_gear_lines(og) == [f"ptr.own_gear.below={WR.OWN_GEAR_BELOW:g}", "ptr.own_gear.runs=2",
                                    "ptr.own_gear.rows=10"] and WR.own_gear_lines(None)[1] == "ptr.own_gear.runs=0",
          "own gear: its health lines")
    src_pb = inspect.getsource(WR.prepare_builder)
    i_own, i_drop = src_pb.find("drop_own_gear(df)"), src_pb.find('df.drop(columns=["item_level"])')
    check(0 <= i_own < i_drop, "own gear: the runs leave in the builder's first consumer of the frame, BEFORE the item "
                               "level column is withheld (after it nothing could tell them apart)")
    check("b.BUILDS_BUILD_CAP = BUILD_LIST_CAP" in src_pb and 144 < WR.BUILD_LIST_CAP <= 255,
          f"the test realm lists up to {WR.BUILD_LIST_CAP} builds a spec: over the first read's 144, inside one byte")
    check("own_gear_lines(seen.get(\"own_gear\"))" in inspect.getsource(WR.run),
          "own gear: the count reaches the health file")
except ImportError as e:
    print(f"SKIP the own-gear checks: {e}")

print("\nPASS" if not fails else f"\nFAILED ({fails} failures)")
sys.exit(1 if fails else 0)
