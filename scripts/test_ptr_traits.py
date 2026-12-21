#!/usr/bin/env python3
"""The test realm's talent trees (scripts/fetch_ptr_traits.py), run for real in a temporary copy of the tree.

NO NETWORK. The script is started the way the hourly workflow starts it, a process of its own, and the `requests`
module that process imports is a stand-in written here (first on PYTHONPATH). It answers from
scripts/fixtures/ptr_traits.json.gz, lists every request it was sent with the timeout it was given, and can be told
to fail one, to keep one waiting, to serve a broken image, or to move the clock forward after a given request. So
every count below is of requests the script really tried to make.

THE FIXTURE holds real answers, read once on 2026-12-21: the trait tables at game build 12.2.0.71569 of product
wowxptr, wowhead's tooltip answers at its environment 10, zamimg's images. The whole tables are 3.1 MB (682 KB
gzipped), so they are CUT to the rows of two class trees, one that changed on the test realm and one that did not:
720, Warlock (Affliction rebuilt: seven spells only that build has, on eight new nodes) and 750, Death Knight
(equal at both builds). A third, small tree rides along, 898: a user-interface test tree no spec plays, two of
whose spells have no name in live's cache, to see that such a tree is not asked about. When the cut was made,
fetch_traits.fetch_geometry was run on it and gave these three trees, their entries and their specs exactly as
the snapshot of the whole tables has them.

THE COPY holds scripts/, a switch of its own, and LIVE files with known bytes wherever a fault here could land
one: the committed trait geometry (cut to the same trees and written at live's build), a second copy at the place
the live run adopts a newer snapshot from, the spell cache, and both of live's icon stores.

What is held, in order:
  the switch off, and no product in it: not one request, not one file; the process's signal handlers given back
  a first run: not one file outside data/processed/ptr written or changed (every file of the copy hashed before
      and after); every table asked at the test product's build and none at live's; names asked at wowhead's test
      environment and only for spells live's cache does not name, on trees a spec plays; images asked only where
      neither live store holds one; live's geometry and spell cache byte for byte, although fetch_traits' own rule
      would take the test realm's snapshot over live's; the health file; a place that climbs out of the root with
      ".." refused where it is written; an image kept only under 20 KB, exactly 20 KB not
  an unchanged build: one request, no table; live's name stands over one the test realm kept; a spell cache
      under the root that cannot be read is filled again, a key in it that is no spell id leaves it, an empty name
      in it is asked again, and an icon name in it that is no file name is not asked for; after a run every path
      of the fetchers' modules lies under the root; a health file at the place ptr_source names; a health file
      that cannot be written after a run that went well: one warning
  a changed build: the tables read again. An older build under the same product: not believed, also where the
      build numbers differ in their count of digits. Under another product, or by a geometry that names no
      product: read. A torn geometry file, one that holds no tree, one with no trees at all, one with a node that
      is no number: read again
  faults (a table answering 503, a connection that breaks, the builds list not answering or not naming the
      product, the time box running out before the first request and half way through the tables, a table
      request kept waiting past the time box, a stop signal half way through the tables, a second stop signal
      while the health file is written, a stop signal while a fault is being said and while its warning line is
      being written, a fetcher that exits, a fault whose text has two lines, a time box that is no number, a
      snapshot fetch_traits' rule refuses against the one it replaces, a table asked at another build, live's
      spell cache unreadable or empty, a write that cannot be made, a health file or an icon folder named outside
      the root): exit status 0, exactly ONE warning line, and the geometry, the spell cache and the icon folder
      byte for byte what they were
  a refused build: remembered in the health file and not read again within six hours; read again after them, at
      once when the list names another build, and when the refusal was for another product or is dated ahead;
      forgotten once a read is believed
  paths that did not move: stopped before the first request; a file outside the root: refused where it is written
  a first read with nothing under the root: held against live's geometry by the floor of the same rule (a
      snapshot that lost a class tree is refused, one that gives a spec a third hero tree is taken), and not
      stopped by a live geometry that is no snapshot
  the moving in of the finished files stopping half way: images without a tree, never a tree without its names
  time running short on the names, or a name request kept waiting to the end of the time box: the tables are
      kept, the rest is asked by the next run
  an image that is not a whole small JPEG or that zamimg does not have, a spell wowhead does not know or gives no
      name for: left out, counted, asked again
  at most 100 names and 100 images a run, with live's spell cache cut to one entry or its icon stores empty
  links: the root's data folder or icon folder, or the root itself, a link to live's, and the icon folder made
      a link while the run reads the tables: refused, nothing of live's written; a link found at the name a file
      is first written under, or in place of the spell cache, is taken away, not written through, and one put
      there in the moment after the old one was taken away makes the write fail, never land in live's
  every request sent with a timeout no longer than the fetchers' own, and cut to what is left of the time box
  last, the builder with its paths moved by build_ptr.py's own rule reads the two files exactly where the script
      wrote them, and scripts/build_ptr.py on a root made by scripts/ptr_fixture.py writes talents.json.gz with
      import strings laid out on the test build, a talent only the test build has drawn with its name and icon

The last step needs pandas and numpy, as the builder does. Without them everything before it is still run, and
the test then ends with status 3 (SKIP), never 0. About 25 s.
"""
import base64
import calendar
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
import ptr_source  # noqa: E402
import talent_string  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


# The stand-in for `requests`, as the file the script's process imports. Self-contained on purpose: it must work
# where the real library is not installed.
FAKE = r'''
"""A stand-in for the requests module (scripts/test_ptr_traits.py): answers from a fixture, by a plan."""
import base64, gzip, json, os, signal, time, urllib.parse

_FIX = json.loads(gzip.open(os.environ["FAKE_FIXTURE"], "rb").read().decode("utf-8"))
_PLAN = json.loads(open(os.environ["FAKE_PLAN"], encoding="utf-8").read())
_LOG = os.environ["FAKE_LOG"]
_n = [0]
_real_clock, _ahead = time.monotonic, [0.0]
time.monotonic = lambda: _real_clock() + _ahead[0]      # the plan can move the script's clock forward
time.sleep = lambda s: None                             # the fetchers' pause between requests: not needed here


class ConnectionError(Exception):
    pass


class Timeout(ConnectionError):
    pass


RequestException = ConnectionError


class Response:
    def __init__(self, status, body):
        self.status_code, self.content = status, body

    @property
    def text(self):
        return self.content.decode("utf-8")


def _answer(url, params):
    u = urllib.parse.urlsplit(url)
    q = dict(urllib.parse.parse_qsl(u.query))
    q.update({str(k): str(v) for k, v in (params or {}).items()})
    if u.netloc == "wago.tools" and u.path == "/api/builds":
        rows = {p: [{"product": p, "version": v, "created_at": "2026-12-18 18:02:03", "is_bgdl": False},
                    {"product": p, "version": "11.0.0.1", "created_at": "2024-01-01 00:00:00", "is_bgdl": False}]
                for p, v in _PLAN["builds"].items()}
        return 200, json.dumps(rows).encode()
    if u.netloc == "wago.tools" and u.path.startswith("/db2/") and u.path.endswith("/csv"):
        name = u.path.split("/")[2]
        t = _FIX["tables"].get(name)
        if t is None or q.get("build") not in _PLAN.get("tables_at", []):
            return 400, b"Table not found"
        if isinstance(t, dict):
            t = t.get(q.get("filter[TraitTreeID]", "").split(":")[-1])
            if t is None:
                return 200, b""
        key = name + ("?" + q["filter[TraitTreeID]"].split(":")[-1] if "filter[TraitTreeID]" in q else "")
        if key in _PLAN.get("empty", []):
            t = t.split("\n", 1)[0] + "\n"
        return 200, t.encode("utf-8")
    if u.netloc == "nether.wowhead.com" and u.path.startswith("/tooltip/spell/"):
        sid = u.path.rsplit("/", 1)[1]
        if int(sid) in _PLAN.get("nameless", []):
            return 200, json.dumps({"icon": "inv_misc_questionmark", "tooltip": ""}).encode()
        if q.get("dataEnv") == "10" and sid in _FIX["spells"] and int(sid) not in _PLAN.get("unknown", []):
            return 200, _FIX["spells"][sid].encode("utf-8")
        return 404, _FIX["spell_unknown"].encode("utf-8")
    if u.netloc == "wow.zamimg.com" and u.path.startswith("/images/wow/icons/medium/"):
        name = u.path.rsplit("/", 1)[1][:-len(".jpg")]
        if name not in _FIX["icons"]:
            return 404, b"<html><body>404 Not Found</body></html>"
        raw = base64.b64decode(_FIX["icons"][name])
        how = _PLAN.get("icons", {}).get(name)
        if how == "html":
            return 200, b"<html><body>an error page that says 200</body></html>"
        if how == "cut":
            return 200, raw[: len(raw) // 2]
        if how == "big":
            return 200, raw[:-2] + b"\x00" * 21000 + raw[-2:]
        return 200, raw
    return 404, b"not a URL this stand-in knows"


def get(url, params=None, headers=None, timeout=None, stream=False, **kw):
    _n[0] += 1
    n = _n[0]
    entry = {"n": n, "url": url, "params": params or {}, "timeout": timeout}
    try:
        if n in _PLAN.get("break", []):
            entry["status"] = "ConnectionError"
            raise ConnectionError("the connection broke (planned)")
        hang = _PLAN.get("hang") or {}
        if hang.get("at") == n:
            # the host keeps this request waiting: the clock moves on by as long as the request's timeout lets it
            # wait, and a timeout shorter than the wait ends the request, as requests would
            waited = hang["s"] if timeout is None else min(float(timeout), hang["s"])
            _ahead[0] += waited
            if waited < hang["s"]:
                entry["status"] = "Timeout"
                raise Timeout(f"no answer in {waited:g} s (planned)")
        status, body = _answer(url, params)
        for part, code in _PLAN.get("status", {}).items():
            if part in url:
                status, body = code, b"planned"
        entry.update(status=status, bytes=len(body))
        return Response(status, body)
    finally:
        with open(_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        jump = _PLAN.get("clock") or {}
        if jump.get("after") == n:
            _ahead[0] += jump["by"]
        if _PLAN.get("term_after") == n:                # what the step's clock sends when it runs out
            os.kill(os.getpid(), signal.SIGTERM)
'''

SWITCH = {"enabled": True, "label": "A Season Of The Switch (PTR)", "zones": [64], "region": "PTR", "minutes": 8,
          "reserve": 5500, "folio": True, "product": "wowxptr", "wowhead": "ptr-2",
          "encounters": {"161195": "Iron Docks", "162811": "Magisters' Terrace", "162874": "Maisara Caverns",
                         "112284": "Sanguine Depths", "60725": "The Stonecore", "161841": "The Underrot",
                         "63062": "Thraegar's Stand", "162451": "Uldaman: Legacy of Tyr"}}
LIVE_DATA = ("names_items.json", "names_enchants.json", "names_icons.json", "crafted_ids.json", "emb_markers.json",
             "emb_identity.json", "emb_items.json", "emb_overrides.json", "folio_runes.json")
LIVE_BUILD = "12.1.7.71586"         # what the copy's live geometry says it was read at; below every build used here
OTHER_PRODUCT = ("wowt", "12.1.7.71238")
WARLOCK, KNIGHT, UNPLAYED = "720", "750", "898"
ASK_MAX = 100                       # the script's ASK_MAX: names, and images, asked a run at most
UTC = "%Y-%m-%dT%H:%M:%SZ"
# talent_string.tree_stamp of the two class trees at the fixture's build. On 2026-12-21 live's Warlock tree had
# another stamp (90e25e5df2a9) and live's Death Knight tree this same one.
STAMPS = {WARLOCK: "de4990ac042c", KNIGHT: "bf74f0c6b597"}
# what the script must hand back as it found it after a fault: the geometry, the spell cache, the icon folder
UNIT = r'''
import json, pathlib, sys
sys.path.insert(0, "scripts")
import fetch_ptr_traits as W, ptr_source as S, fetch_traits as ft
out = {}
live = json.loads(pathlib.Path("data/trait_geometry.json").read_text())
test = json.loads((S.P / "data" / "trait_geometry.json").read_text())
out["adopt"] = {"refused": ft.plausible(test, live), "newer": ft._ver(test["build"]) > ft._ver(live["build"]),
                "same_v": test.get("v") == live.get("v"), "builds": [live["build"], test["build"]]}
inside, outside = S.P / "data" / "inside.json", pathlib.Path("data/outside.json").resolve()
try:
    W.commit([(inside, b"in"), (outside, b"out")], S.P)
    out["commit"] = "written"
except W.Fault as e:
    out["commit"] = "refused: " + str(e)
out["left"] = [inside.exists(), outside.exists()]
climb = S.P / "icons" / ".." / ".." / ".." / ".." / "site" / "icons" / "zz_written_by_the_test_realm.jpg"
try:
    W.commit([(climb, b"x")], S.P)
    out["climb"] = "written"
except W.Fault as e:
    out["climb"] = "refused"
landed = pathlib.Path("site/icons/zz_written_by_the_test_realm.jpg")
out["climb_left"] = landed.exists()
landed.unlink(missing_ok=True)          # so that a script that wrote it fails here, and only here
jpg = b"\xff\xd8\xff" + b"x" * 900 + b"\xff\xd9"
out["icons"] = [W.is_icon(jpg), W.is_icon(b"<html>" + jpg), W.is_icon(jpg[:-2]),
                W.is_icon(b"\xff\xd8\xff" + b"x" * 20480 + b"\xff\xd9"), W.is_icon("text"),
                W.is_icon(b"\xff\xd8\xff" + b"x" * (20480 - 5) + b"\xff\xd9"),
                W.is_icon(b"\xff\xd8\xff" + b"x" * (20479 - 5) + b"\xff\xd9")]
once = W.at_env(ft.NETHER_SPELL, 10)
out["env"] = [once, W.at_env(once, 10), W.at_env(once, 2), W.at_env("https://h/x/{sid}?a=1", 10)]
cap = getattr(W, "capped", None)
out["capped"] = [cap(30, 5.0), cap(None, 5.0), cap((3.05, 30), 5.0), cap(2, 5.0)] if cap else "no capped()"
print(json.dumps(out))
'''
# a run whose switch is off: the signal handlers the process had are what it has after
HANDLERS = ("import signal, sys; sys.path.insert(0, 'scripts'); import ptr_source as S, fetch_ptr_traits as W\n"
            "real = S.read_switch\n"
            "S.read_switch = lambda *a, **k: {**real(*a, **k), 'enabled': False}\n"
            "before = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))\n"
            "code = W.main([])\n"
            "after = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))\n"
            "print('handlers given back' if before == after and before[1] is signal.default_int_handler "
            "else 'handlers changed', code)\n")
# where the builder, moved under the root by build_ptr.py's own rule, reads the geometry and the spell cache
BUILDER_READS = ("import importlib, json, sys; sys.path.insert(0, 'scripts'); import build_ptr as B, ptr_source as S\n"
                 "b = importlib.import_module(B.BUILDER)\n"
                 "B.rebase([importlib.import_module(m) for m in B.local_modules(B.BUILDER)], S.ROOT, S.P)\n"
                 "print(json.dumps([str(b.TRAIT_GEOMETRY), str(b.NAMES_SPELLS)]))\n")
# after a run in this process: no path of a module fetch_traits asks through is left in the repository outside P
MODULES = ("import importlib, json, pathlib, sys; sys.path.insert(0, 'scripts')\n"
           "import build_ptr as B, ptr_source as S, fetch_ptr_traits as W\n"
           "code = W.main([])\n"
           "mods = [importlib.import_module(m) for m in B.local_modules(W.FETCHER)]\n"
           "left = [f'{m.__name__}.{k}' for m in mods for k, v in vars(m).items()\n"
           "        if not k.startswith('__') and B._under(v, S.ROOT, S.P)]\n"
           "inside = [k for m in mods for k, v in vars(m).items()\n"
           "          if isinstance(v, pathlib.PurePath) and S.P in v.parents]\n"
           "print(json.dumps({'code': code, 'mods': [m.__name__ for m in mods], 'left': left, 'inside': len(inside)}))\n")
# the fetcher run with its paths left where they are: what the move's own refusal is for
UNMOVED = ("import sys; sys.path.insert(0, 'scripts'); import build_ptr as B, fetch_ptr_traits as W\n"
           "B.rebase = lambda mods, real, new: []\nsys.exit(W.main())\n")
# ...and fetch_traits found to ask through no module of the repository's
ALONE = ("import sys; sys.path.insert(0, 'scripts'); import build_ptr as B, fetch_ptr_traits as W\n"
         "B.local_modules = lambda name: [name]\nsys.exit(W.main())\n")
# a switch read as off although it names a product
DISABLED = ("import sys; sys.path.insert(0, 'scripts'); import ptr_source as S, fetch_ptr_traits as W\n"
            "real = S.read_switch\n"
            "S.read_switch = lambda *a, **k: {**real(*a, **k), 'enabled': False}\nsys.exit(W.main())\n")
# the moving in of the finished files stopping at the spell cache: after the images, before the geometry
HALFWAY = ("import os, sys; sys.path.insert(0, 'scripts'); import fetch_ptr_traits as W\n"
           "real = os.replace\n"
           "def stops(a, b):\n"
           "    if str(b).endswith('names_spells.json'):\n"
           "        raise OSError('the move stopped here (planned)')\n"
           "    return real(a, b)\n"
           "os.replace = stops\nsys.exit(W.main())\n")
# fetch_traits asking one table without a build and one at live's, before it reads the tables as it should
UNPINNED = ("import sys; sys.path.insert(0, 'scripts'); import fetch_traits as ft, fetch_ptr_traits as W\n"
            "real = ft.fetch_geometry\n"
            "def loose(build):\n"
            "    ft.fn._get_csv('TraitTree', {})\n"
            "    ft.fn._get_csv('TraitTree', {'build': '%s'})\n"
            "    return real(build)\n"
            "ft.fetch_geometry = loose\nsys.exit(W.main())\n" % LIVE_BUILD)
# ptr_source naming the health file (it does not yet): the script writes it there
HEALTH_NAMED = ("import sys; sys.path.insert(0, 'scripts'); import ptr_source as S, fetch_ptr_traits as W\n"
                "S.TRAITS_HEALTH = S.P / 'data' / 'health_at_the_place_ptr_source_names.txt'\nsys.exit(W.main())\n")
# ...and naming it, by a slip, outside the root, or the icon folder outside it
HEALTH_OUTSIDE = ("import sys; sys.path.insert(0, 'scripts'); import ptr_source as S, fetch_ptr_traits as W\n"
                  "S.TRAITS_HEALTH = S.ROOT / 'data' / 'ptr_traits_health.txt'\nsys.exit(W.main())\n")
ICONS_OUTSIDE = ("import sys; sys.path.insert(0, 'scripts'); import ptr_source as S, fetch_ptr_traits as W\n"
                 "S.ICONS_DIR = S.ROOT / 'data' / 'icons_of_the_test_realm'\nsys.exit(W.main())\n")
# a second stop signal while the health file is written, after the first stopped the run
SECOND_STOP = ("import os, signal, sys; sys.path.insert(0, 'scripts'); import fetch_ptr_traits as W\n"
               "real = W.write_health\n"
               "def again(*a, **k):\n"
               "    os.kill(os.getpid(), signal.SIGTERM)\n"
               "    return real(*a, **k)\n"
               "W.write_health = again\nsys.exit(W.main())\n")
# a stop signal that comes while a fault is being reported, before its warning is out
GAP_STOP = ("import os, signal, sys, traceback; sys.path.insert(0, 'scripts'); import fetch_ptr_traits as W\n"
            "def broken(*a, **k):\n"
            "    raise ValueError('a planned error')\n"
            "W.refresh = broken\n"
            "traceback.print_exc = lambda *a, **k: os.kill(os.getpid(), signal.SIGTERM)\n"
            "sys.exit(W.main())\n")
# a stop signal that comes while the warning line is being written
WARN_STOP = ("import builtins, os, signal, sys; sys.path.insert(0, 'scripts'); import fetch_ptr_traits as W\n"
             "real = builtins.print\n"
             "def printing(*a, **k):\n"
             "    if a and str(a[0]).startswith('::warning::'):\n"
             "        os.kill(os.getpid(), signal.SIGTERM)\n"
             "    return real(*a, **k)\n"
             "builtins.print = printing\nsys.exit(W.main())\n")
# a fetcher that exits the process, and one whose error has two lines
EXITS = ("import sys; sys.path.insert(0, 'scripts'); import fetch_traits as ft, fetch_ptr_traits as W\n"
         "ft.live_build = lambda: sys.exit(2)\nsys.exit(W.main())\n")
TWO_LINES = ("import sys; sys.path.insert(0, 'scripts'); import fetch_traits as ft, fetch_ptr_traits as W\n"
             "def broken():\n"
             "    raise RuntimeError('first line\\nsecond line')\n"
             "ft.live_build = broken\nsys.exit(W.main())\n")
# a test build that gives the first spec with a tree a third hero tree: one more entry on its selector node
THIRD = ("import sys; sys.path.insert(0, 'scripts'); import fetch_traits as ft, fetch_ptr_traits as W\n"
         "real = ft.fetch_geometry\n"
         "def third(build):\n"
         "    geo = real(build)\n"
         "    spec = sorted(ft.playable(geo), key=int)[0]\n"
         "    t = geo['trees'][str(geo['specs'][spec])]\n"
         "    node = next(n for n, g in t['nodes'].items()\n"
         "                if g[2] == 3 and int(spec) in t['vis'].get(n, [int(spec)]))\n"
         "    e = next(v for v in geo['entries'].values() if str(v[0]) == node and v[5])\n"
         "    geo['entries']['99999999'] = e[:5] + [99999] + e[6:]\n"
         "    return geo\n"
         "ft.fetch_geometry = third\nsys.exit(W.main())\n")
# a link to live's geometry put at the name the geometry is first written under, in the moment after whatever had
# that name was taken away and before the file is made (once: as another program racing the script would)
RACE = ("import os, pathlib, sys; sys.path.insert(0, 'scripts'); import fetch_ptr_traits as W\n"
        "real, planted = pathlib.Path.unlink, []\n"
        "def unlink(self, missing_ok=False):\n"
        "    try:\n"
        "        real(self, missing_ok=missing_ok)\n"
        "    finally:\n"
        "        if self.name == 'trait_geometry.json.tmp' and not planted:\n"
        "            planted.append(self)\n"
        "            os.symlink('../../../trait_geometry.json', self)\n"
        "pathlib.Path.unlink = unlink\nsys.exit(W.main())\n")
# the icon folder made a link to live's published store while the run reads the tables, after its first checks
LATE_LINK = ("import os, sys; sys.path.insert(0, 'scripts')\n"
             "import fetch_traits as ft, ptr_source as S, fetch_ptr_traits as W\n"
             "real = ft.fetch_geometry\n"
             "def linked(build):\n"
             "    S.P.mkdir(parents=True, exist_ok=True)\n"
             "    os.symlink('../../../site/icons', S.ICONS_DIR)\n"
             "    return real(build)\n"
             "ft.fetch_geometry = linked\nsys.exit(W.main())\n")


def tree(base: pathlib.Path, skip: pathlib.Path | None = None) -> dict:
    """Every file under `base` -> the sha1 of its bytes, Python's caches included, but for what is under `skip`."""
    out = {}
    for p in sorted(base.rglob("*")):
        if skip is not None and (p == skip or skip in p.parents):
            continue
        if p.is_file():
            out[str(p.relative_to(base))] = hashlib.sha1(p.read_bytes()).hexdigest()
        elif p.is_dir() and not any(p.iterdir()):
            out[str(p.relative_to(base)) + "/"] = "empty directory"
    return out


def cut_geometry(geo: dict, trees) -> dict:
    """A geometry snapshot with only `trees`, their entries and their specs."""
    nodes = {n for t in trees for n in geo["trees"][t]["nodes"]}
    return {**geo, "trees": {t: geo["trees"][t] for t in trees},
            "entries": {e: v for e, v in geo["entries"].items() if str(v[0]) in nodes},
            "specs": {s: t for s, t in geo["specs"].items() if str(t) in trees}}


def geometry_bytes(geo: dict) -> bytes:
    return (json.dumps(geo, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


def spell_of(a) -> int:
    return int(a["url"].split("/spell/")[1].split("?")[0])


with gzip.open(ROOT / "scripts" / "fixtures" / "ptr_traits.json.gz", "rb") as fh:
    FIX = json.loads(fh.read().decode("utf-8"))
BUILD = FIX["build"]                                        # the build the fixture's tables were read at
NEWER, NEWEST, LATER = (BUILD.rsplit(".", 1)[0] + f".{int(BUILD.rsplit('.', 1)[1]) + d}" for d in (31, 60, 90))
LONGER = BUILD.rsplit(".", 1)[0] + ".100000"                # above every build here, with one digit more
NEW_SPELLS = {int(s): json.loads(body) for s, body in FIX["spells"].items()}     # only the test build has them
ICONS = {name: base64.b64decode(b64) for name, b64 in FIX["icons"].items()}

with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as fk:
    tp, fk = pathlib.Path(tmp).resolve(), pathlib.Path(fk).resolve()
    (fk / "requests.py").write_text(FAKE, encoding="utf-8")
    shutil.copytree(ROOT / "scripts", tp / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("data/processed/icons", "site/icons", "docs"):
        (tp / d).mkdir(parents=True)
    for f in LIVE_DATA:
        shutil.copyfile(ROOT / "data" / f, tp / "data" / f)
    switch_file = tp / "data" / "ptr.json"
    # LIVE's side, made so that this test does not change with the live game: the committed spell cache WITHOUT
    # the spells the fixture has as the test build's own (the day that build is live, the committed cache names
    # them), and the committed geometry cut to the fixture's trees and written at a build below the fixture's.
    live_spells = {k: v for k, v in json.loads((ROOT / "data" / "names_spells.json").read_text()).items()
                   if int(k) not in NEW_SPELLS}
    committed = json.loads((ROOT / "data" / "trait_geometry.json").read_text())
    live_geo = {**cut_geometry(committed, [t for t in (WARLOCK, KNIGHT, UNPLAYED) if t in committed["trees"]]),
                "build": LIVE_BUILD}
    # The geometry stands at both of live's places: the committed file, and the copy the live run adopts when it
    # is the newer one. Live's published icon store holds an image for every icon its cache names, as on the
    # runner, and one image the test realm will want is in each of live's two stores: neither may be asked for.
    held_published, held_downloaded = "ability_warlock_soulswap", "ability_warlock_jinx"
    stub = b"\xff\xd8\xff\xe0 an image of the live site \xff\xd9"
    live = {"data/trait_geometry.json": geometry_bytes(live_geo),
            "data/processed/trait_geometry.json": geometry_bytes(live_geo),
            "data/names_spells.json": (json.dumps(live_spells, ensure_ascii=False, indent=1) + "\n").encode("utf-8"),
            f"data/processed/icons/{held_downloaded}.jpg": ICONS[held_downloaded],
            "site/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=189809\n",
            "site/talents.json.gz": gzip.compress(b'{"live": "talents"}')}
    for ic in {v["ic"] for v in live_spells.values() if isinstance(v, dict) and v.get("ic")} | {held_published}:
        live[f"site/icons/{ic}.jpg"] = stub
    for rel, body in live.items():
        (tp / rel).parent.mkdir(parents=True, exist_ok=True)
        (tp / rel).write_bytes(body)
    P = tp / ptr_source.P.relative_to(ptr_source.ROOT)
    geo_file, spells_file, icons_dir = P / "data" / "trait_geometry.json", P / "data" / "names_spells.json", P / "icons"
    health_file = P / "data" / "ptr_traits_health.txt"
    live_geo_file, live_spells_file = tp / "data" / "trait_geometry.json", tp / "data" / "names_spells.json"
    plan_file, log_file = fk / "plan.json", fk / "requests.jsonl"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    env.update(PYTHONPATH=str(fk), FAKE_FIXTURE=str(ROOT / "scripts" / "fixtures" / "ptr_traits.json.gz"),
               FAKE_PLAN=str(plan_file), FAKE_LOG=str(log_file))
    every_request = []

    def switch(**changes):
        doc = {**SWITCH, **changes}
        switch_file.write_text(json.dumps({k: v for k, v in doc.items() if v is not None}, indent=1))

    def run(builds=None, args=(), code=None, **plan):
        """One run of the script (or of `code`, a few lines that start it after changing one thing), by a plan.
        Returns (the finished process, the requests it made)."""
        builds = {"wow": LIVE_BUILD, "wowxptr": BUILD} if builds is None else builds
        plan_file.write_text(json.dumps({"builds": builds, "tables_at": [v for v in builds.values() if v != LIVE_BUILD],
                                         **plan}))
        log_file.write_text("")
        # as the workflow starts it: no -B, so a cache file Python left in scripts/ would be seen
        cmd = [sys.executable, "-u", str(tp / "scripts" / "fetch_ptr_traits.py"), *args]
        if code:
            cmd = [sys.executable, "-B", "-u", "-c", code]
        r = subprocess.run(cmd, cwd=tp, capture_output=True, text=True, timeout=300, env=env)
        asked = [json.loads(ln) for ln in log_file.read_text().splitlines()]
        every_request.extend(asked)
        return r, asked

    def kinds(asked):
        """(builds list, tables, spell names, images) as lists, by the host and path of each request."""
        b = [a for a in asked if a["url"] == "https://wago.tools/api/builds"]
        t = [a for a in asked if a["url"].startswith("https://wago.tools/db2/")]
        s = [a for a in asked if a["url"].startswith("https://nether.wowhead.com/")]
        i = [a for a in asked if a["url"].startswith("https://wow.zamimg.com/")]
        return b, t, s, i

    def warnings(r):
        return [ln for ln in r.stdout.splitlines() if ln.startswith("::")]

    def mine():
        """The files a fault must leave as they were: the geometry, the spell cache, every file of the icon folder."""
        out = {}
        for p in [geo_file, spells_file] + (sorted(icons_dir.rglob("*")) if icons_dir.is_dir() else []):
            if p.is_file():
                out[str(p.relative_to(P))] = hashlib.sha1(p.read_bytes()).hexdigest()
        return out

    def health():
        if not health_file.is_file():
            return {}
        lines = health_file.read_text().splitlines()
        return dict(ln[len("ptr.traits."):].split("=", 1) for ln in lines if ln.startswith("ptr.traits.") and "=" in ln)

    def jpgs():
        return sorted(p.name[:-4] for p in icons_dir.glob("*.jpg")) if icons_dir.is_dir() else []

    def stray():
        return sorted(str(p.relative_to(tp)) for p in tp.rglob("*.tmp") if p.is_file())

    def faulted(r, said, was, label):
        """The marks of a fault: exit status 0, one warning line that says why, the three kinds of files as before."""
        w = warnings(r)
        h = health()
        ok = (r.returncode == 0 and len(w) == 1 and w[0].startswith("::warning::test realm: ")
              and all(s in w[0] for s in said) and mine() == was and not stray()
              and tree(tp, skip=P) == outside and h.get("fault", "none") != "none" and h.get("reread") == "0")
        check(ok, f"{label}: exit status 0, exactly one warning line that says why, the geometry, the spell cache "
                  f"and the icon folder byte for byte what they were, nothing outside the root touched "
                  f"(exit {r.returncode}; {w if len(w) != 1 else w[0][:150]}"
                  f"{'' if mine() == was else '; FILES CHANGED'}{'; left ' + str(stray()) if stray() else ''})")

    def refused_outside(r, asked, said, label):
        """A run stopped by a place outside the root: one warning, not one request, nothing outside the root."""
        w = warnings(r)
        check(r.returncode == 0 and len(w) == 1 and all(s in w[0] for s in said) and not asked
              and tree(tp, skip=P) == outside,
              f"{label}: exit status 0, one warning line that says so, not one request, and not one file outside "
              f"the root written or changed (exit {r.returncode}, {len(asked)} requests; {w[:1]})")

    # ---- the switch off, and no product ---------------------------------------------------------------------
    whole = tree(tp)
    for label, changes in (("the switch off", {"enabled": False}), ("no product in the switch", {"product": None}),
                           ("a product that is not a plain word", {"product": "WoW PTR"})):
        switch(**changes)
        r, asked = run()
        now = tree(tp)
        now.pop("data/ptr.json", None)
        check(r.returncode == 0 and not asked and not warnings(r) and not P.exists()
              and now == {k: v for k, v in whole.items() if k != "data/ptr.json"},
              f"{label}: not one request, not one file, exit status 0 (exit {r.returncode}, {len(asked)} requests, "
              f"root there: {P.exists()})")
    switch()
    r, asked = run(code=DISABLED)
    now = tree(tp)
    check(r.returncode == 0 and not asked and not warnings(r) and not P.exists()
          and {k: v for k, v in now.items() if k != "data/ptr.json"}
          == {k: v for k, v in whole.items() if k != "data/ptr.json"},
          f"a switch read as off does nothing even where it names a product ({len(asked)} requests)")
    r, asked = run(code=HANDLERS)
    check(r.returncode == 0 and r.stdout.strip().endswith("handlers given back 0") and not asked,
          f"the signal handlers a process had are given back when the script returns ({r.stdout.strip()[-60:]})")
    outside = tree(tp, skip=P)

    # ---- 1: the first run -----------------------------------------------------------------------------------
    r1, asked1 = run()
    b1, t1, s1, i1 = kinds(asked1)
    check(r1.returncode == 0 and not warnings(r1),
          f"run 1: fetch_ptr_traits.py exits 0 without a warning (exit {r1.returncode})"
          + ("" if r1.returncode == 0 and not warnings(r1) else "\n" + (r1.stdout + r1.stderr)[-3000:]))
    after1 = tree(tp, skip=P)
    moved = {k for k in set(outside) | set(after1) if outside.get(k) != after1.get(k)}
    check(not moved and len(outside) > 100 and all((tp / rel).read_bytes() == body for rel, body in live.items()),
          f"run 1: NOT ONE of the {len(outside)} files outside data/processed/ptr was written, changed or removed, "
          f"and Python left no cache file in scripts/ ({sorted(moved)[:6]})")
    if not geo_file.is_file() or not spells_file.is_file():
        print((r1.stdout + r1.stderr)[-4000:])
        print(f"\nFAILED ({fails} failures): the first run wrote no geometry; nothing more can be checked")
        sys.exit(1)
    geo = json.loads(geo_file.read_text())
    cache = json.loads(spells_file.read_text())
    spells_bytes1 = spells_file.read_bytes()
    n_tables = len(t1)
    check(len(b1) == 1 and asked1[0] is b1[0] and n_tables == 16
          and all(a["params"].get("build") == BUILD for a in t1)
          and not any(LIVE_BUILD in json.dumps(a) for a in asked1),
          f"run 1: every one of the {n_tables} table requests names build {BUILD}, the one the builds list gives for "
          f"the switch's product; none names live's {LIVE_BUILD}, and none comes before the builds list")
    check(sorted(spell_of(a) for a in s1) == sorted(NEW_SPELLS)
          and all(a["url"].endswith("?dataEnv=10&locale=0") for a in s1),
          f"run 1: a name is asked for the {len(NEW_SPELLS)} spells only the test build has, at wowhead's test "
          f"environment, and for nothing else: not for a spell live names, not for one on a tree no spec plays "
          f"({len(s1)} asked)")
    want_images = sorted(set(ICONS) - {held_downloaded})
    check(sorted(a["url"].rsplit("/", 1)[1][:-4] for a in i1) == want_images
          and jpgs() == want_images and all((icons_dir / f"{n}.jpg").read_bytes() == ICONS[n] for n in want_images),
          f"run 1: {len(want_images)} images are fetched into the root's icons/, as <name>.jpg; the two that live's "
          f"icon stores hold are not asked for ({jpgs()})")
    stamps = {t: talent_string.tree_stamp(geo, t) for t in (WARLOCK, KNIGHT)}
    check(geo["build"] == BUILD and geo.get("product") == "wowxptr" and sorted(geo["trees"]) == [WARLOCK, KNIGHT, UNPLAYED]
          and stamps == STAMPS and geo_file.read_bytes() == geometry_bytes(geo),
          f"run 1: the geometry under the root is the test build's ({geo['build']}, read for {geo.get('product')}): "
          f"its Warlock and Death Knight trees are the ones the fixture was cut from ({stamps})")
    extra = {k: v for k, v in cache.items() if k not in live_spells}
    check(all(cache.get(k) == v for k, v in live_spells.items()) and len(live_spells) > 3000
          and extra == {str(s): {"n": o["name"], "ic": o["icon"]} for s, o in NEW_SPELLS.items()}
          and extra["1329246"] == {"n": "Compounding Horror", "ic": "achievement_dungeon_shadowmoonhideout"}
          and list(cache) == sorted(cache, key=int),
          f"run 1: the spell cache under the root is live's, entry for entry ({len(live_spells):,}), and "
          f"{len(extra)} more with the name and icon wowhead's test environment gives ({extra.get('1329246')})")
    u = subprocess.run([sys.executable, "-B", "-c", UNIT], cwd=tp, capture_output=True, text=True, timeout=120, env=env)
    unit = json.loads(u.stdout) if u.returncode == 0 else {"crash": u.stderr[-1500:]}
    adopt = unit.get("adopt") or {}
    check(adopt.get("refused", "?") is None and adopt.get("newer") is True and adopt.get("same_v") is True
          and all((tp / rel).read_bytes() == live[rel] for rel in ("data/trait_geometry.json",
                                                                 "data/processed/trait_geometry.json",
                                                                 "data/names_spells.json")),
          f"run 1: live's geometry, the copy the live run adopts a newer snapshot from, and live's spell cache are "
          f"byte for byte what they were, although fetch_traits' own rule would take the test realm's snapshot over "
          f"live's (plausible, and read at the higher build: {adopt.get('builds') or unit})")
    h1 = health()
    served = sum(a.get("bytes", 0) for a in asked1)
    spells_drawn = {e[2] for e in geo["entries"].values()
                    if e[2] and str(e[0]) in {**geo["trees"][WARLOCK]["nodes"], **geo["trees"][KNIGHT]["nodes"]}}
    want_h = {"product": "wowxptr", "build": BUILD, "listed": BUILD, "trees": "3",
              "nodes": str(sum(len(t["nodes"]) for t in geo["trees"].values())), "entries": str(len(geo["entries"])),
              "specs": "6", "spells_named": str(len(spells_drawn)), "spells_unnamed": "0",
              "icons_fetched": str(len(want_images)), "icons_missing": "0", "requests": str(len(asked1)),
              "bytes": str(served), "reread": "1", "refused": "none", "refused_at": "none", "fault": "none"}
    check(all(h1.get(k) == v for k, v in want_h.items()) and float(h1.get("seconds", "-1")) >= 0
          and health_file.read_text().count("\n") == len(h1) and len(spells_drawn) > 400,
          f"run 1: the health file says what was read and what it cost, every line a ptr.traits. line "
          f"({ {k: h1.get(k) for k in want_h if h1.get(k) != want_h[k]} or 'as expected'}; "
          f"{h1.get('requests')} requests, {h1.get('bytes')} bytes, {h1.get('seconds')} s)")
    check(unit.get("commit", "").startswith("refused") and unit.get("left") == [False, False]
          and unit.get("icons") == [True, False, False, False, False, False, True],
          f"a file outside the root is refused where it is written, and with it the files of the same run; an image "
          f"is kept only when it is a whole JPEG under 20 KB, one of exactly 20 KB not "
          f"({unit if 'crash' in unit else unit.get('icons')})")
    check(unit.get("climb") == "refused" and unit.get("climb_left") is False,
          f"a place under the root by its text that climbs out of it with '..' into live's icon store is refused "
          f"where it is written ({unit.get('climb')}, {unit.get('climb_left')})")
    tip = "https://nether.wowhead.com/tooltip/spell/{sid}"
    check(unit.get("env") == [f"{tip}?dataEnv=10&locale=0", f"{tip}?dataEnv=10&locale=0", f"{tip}?dataEnv=2&locale=0",
                              "https://h/x/{sid}?a=1&dataEnv=10&locale=0"],
          f"fetch_traits' tooltip address names wowhead's test environment once, however often it is made the test "
          f"realm's, and keeps a query it already had ({unit.get('env')})")
    check(unit.get("capped") == [5.0, 5.0, [3.05, 5.0], 2.0],
          f"a request's timeout is cut to what is left of the time box, a pair of them each, none given the time "
          f"left ({unit.get('capped')})")
    check(not stray(), f"run 1: no half-written file is left ({stray()})")

    # ---- 2: an unchanged build ------------------------------------------------------------------------------
    files1 = mine()
    times1 = {p: p.stat().st_mtime_ns for p in (geo_file, spells_file)}
    r2, asked2 = run()
    h2 = health()
    check(r2.returncode == 0 and not warnings(r2) and [a["url"] for a in asked2] == ["https://wago.tools/api/builds"]
          and mine() == files1 and times1 == {p: p.stat().st_mtime_ns for p in times1}
          and tree(tp, skip=P) == outside and (h2.get("reread"), h2.get("requests"), h2.get("icons_fetched"),
                                               h2.get("build"), h2.get("fault")) == ("0", "1", "0", BUILD, "none"),
          f"run 2: with the product still at {BUILD} one request is made, the builds list: no table, no name, no "
          f"image, and no file is written again ({[a['url'].split('/')[-1] for a in asked2][:6]})")
    one = next(k for k in live_spells if int(k) in spells_drawn)
    kept = json.loads(spells_file.read_text())
    kept[one] = {"n": "A Name Only The Test Realm Kept", "ic": "only_here"}
    spells_file.write_text(json.dumps(kept))
    r2b, asked2b = run()
    check(r2b.returncode == 0 and len(asked2b) == 1 and json.loads(spells_file.read_text()) == cache
          and mine() == files1,
          f"run 2: where live's cache names a spell, live's name stands over one the test realm's file held "
          f"({one}: {json.loads(spells_file.read_text()).get(one)})")

    spells_file.write_text("[1, 2]")
    r2c, asked2c = run()
    check(r2c.returncode == 0 and not warnings(r2c) and len(asked2c) == 1 + len(NEW_SPELLS)
          and len(kinds(asked2c)[2]) == len(NEW_SPELLS) and mine() == files1,
          f"run 2: a spell cache under the root that is no cache is read as none: the {len(NEW_SPELLS)} names are "
          f"asked again, nothing else ({len(asked2c)} requests)")
    stray_key = {**json.loads(spells_file.read_text()), "x1": {"n": "Not A Spell Id", "ic": "inv_misc_questionmark"}}
    spells_file.write_text(json.dumps(stray_key))
    r2d, asked2d = run()
    check(r2d.returncode == 0 and not warnings(r2d) and len(asked2d) == 1 and mine() == files1,
          f"run 2: a key of the root's spell cache that is not a spell id neither stops the run nor stays "
          f"({len(asked2d)} requests; {warnings(r2d)[:1]})")
    first_new = str(sorted(NEW_SPELLS)[0])
    kept = json.loads(spells_file.read_text())
    kept[first_new] = {"n": "", "ic": "spell_nature_wispsplode"}
    spells_file.write_text(json.dumps(kept))
    r2e, asked2e = run()
    check(r2e.returncode == 0 and not warnings(r2e) and [spell_of(a) for a in kinds(asked2e)[2]] == [int(first_new)]
          and len(asked2e) == 2 and mine() == files1,
          f"run 2: an entry of the root's spell cache whose name is empty is no name: that spell is asked again, and "
          f"its name comes back ({len(asked2e)} requests)")
    kept = json.loads(spells_file.read_text())
    kept[first_new] = {"n": "A Planted Name", "ic": "../../../../site/icons/x_written_by_the_test_realm"}
    spells_file.write_text(json.dumps(kept))
    r2f, asked2f = run()
    check(r2f.returncode == 0 and not warnings(r2f) and len(asked2f) == 1 and not kinds(asked2f)[3]
          and tree(tp, skip=P) == outside and health().get("icons_missing") == "0",
          f"run 2: an icon name in the root's spell cache that is no file name (it climbs out with '..') is neither "
          f"asked for nor counted, and nothing lands anywhere ({[a['url'] for a in kinds(asked2f)[3]]})")
    spells_file.write_bytes(spells_bytes1)
    r2g, asked2g = run(code=MODULES)
    mod = json.loads(r2g.stdout.strip().splitlines()[-1]) if r2g.returncode == 0 and r2g.stdout.strip() else {}
    check(mod.get("code") == 0 and {"fetch_traits", "fetch_names"} <= set(mod.get("mods", []))
          and mod.get("left") == [] and mod.get("inside", 0) > 10 and len(asked2g) == 1 and mine() == files1,
          f"run 2: after a run, no path of fetch_traits or of a module it asks through is left in the repository "
          f"outside the root, and {mod.get('inside')} of their paths lie under it "
          f"({mod or (r2g.stdout + r2g.stderr)[-500:]})")
    health_file.unlink()
    named_health = P / "data" / "health_at_the_place_ptr_source_names.txt"
    r2h, asked2h = run(code=HEALTH_NAMED)
    text = named_health.read_text() if named_health.is_file() else ""
    check(r2h.returncode == 0 and not warnings(r2h) and "ptr.traits.fault=none" in text and not health_file.exists()
          and all(ln.startswith("ptr.traits.") for ln in text.splitlines()),
          f"run 2: once ptr_source names the health file, it is written there and nowhere else "
          f"({len(text.splitlines())} lines there; at the old place: {health_file.exists()})")
    named_health.unlink(missing_ok=True)
    (P / "data" / "ptr_traits_health.txt.tmp").mkdir()
    r2i, asked2i = run()
    w = warnings(r2i)
    check(r2i.returncode == 0 and len(w) == 1 and "health file could not be written" in w[0] and len(asked2i) == 1
          and mine() == files1 and not health_file.exists(),
          f"run 2: a health file that cannot be written, after a run that went well: one warning line, and the "
          f"trees stand as they were ({w[:1]})")
    (P / "data" / "ptr_traits_health.txt.tmp").rmdir()

    # ---- 3: a changed build, an older one, another product, a torn file ----------------------------------------
    r3, asked3 = run({"wow": LIVE_BUILD, "wowxptr": NEWER})
    b3, t3, s3, i3 = kinds(asked3)
    geo3 = json.loads(geo_file.read_text())
    check(r3.returncode == 0 and not warnings(r3) and len(t3) == n_tables and not s3 and not i3
          and all(a["params"].get("build") == NEWER for a in t3) and geo3["build"] == NEWER
          and {**geo3, "build": BUILD} == geo and health().get("reread") == "1" and tree(tp, skip=P) == outside,
          f"run 3: the product moved to {NEWER}: the tables are read again, all {len(t3)} at that build, and the "
          f"geometry says so; the names and images it already has are not asked for")
    files3 = mine()
    geo3_bytes = geo_file.read_bytes()
    r4, asked4 = run()                      # the list names the earlier build again
    check(r4.returncode == 0 and not warnings(r4) and len(asked4) == 1 and mine() == files3
          and (health().get("build"), health().get("listed"), health().get("reread")) == (NEWER, BUILD, "0")
          and "not believed" in r4.stdout,
          f"run 4: a builds list that names an OLDER build of the same product is not believed: no table is asked, "
          f"the geometry stays at {NEWER} (health: build {health().get('build')}, listed {health().get('listed')})")
    geo_file.write_text(json.dumps({**geo3, "build": LONGER}))
    longer_bytes = geo_file.read_bytes()
    r4b, asked4b = run({"wow": LIVE_BUILD, "wowxptr": NEWER})
    check(r4b.returncode == 0 and not warnings(r4b) and len(asked4b) == 1 and geo_file.read_bytes() == longer_bytes
          and "not believed" in r4b.stdout,
          f"run 4: so is one whose number has a digit fewer than the geometry's ({NEWER} against {LONGER}): builds "
          f"are compared as numbers ({len(asked4b)} requests)")
    geo_file.write_bytes(geo3_bytes)
    switch(product=OTHER_PRODUCT[0])
    r5, asked5 = run({"wow": LIVE_BUILD, OTHER_PRODUCT[0]: OTHER_PRODUCT[1]})
    geo5 = json.loads(geo_file.read_text())
    check(r5.returncode == 0 and not warnings(r5) and len(kinds(asked5)[1]) == n_tables
          and all(a["params"].get("build") == OTHER_PRODUCT[1] for a in kinds(asked5)[1])
          and (geo5["build"], geo5.get("product")) == (OTHER_PRODUCT[1], OTHER_PRODUCT[0]),
          f"run 5: the switch pointed at another product, whose build is the lower number: the tables are read at "
          f"it ({geo5['build']} for {geo5.get('product')})")
    switch()
    geo_file.write_bytes(geo_file.read_bytes()[:5000])
    r6, asked6 = run({"wow": LIVE_BUILD, "wowxptr": NEWER})
    check(r6.returncode == 0 and not warnings(r6) and len(kinds(asked6)[1]) == n_tables and mine() == files3
          and health().get("reread") == "1",
          "run 6: a torn geometry file is read as none: the tables are asked and the file is whole again")
    for label, bad in (("holds no tree to draw", {"v": 2, "build": NEWER, "product": "wowxptr", "trees": {WARLOCK: 5},
                                                   "entries": {"1": 5}, "specs": {"265": 720}}),
                       ("holds no trees at all", {"v": 2, "build": NEWER, "product": "wowxptr", "trees": {},
                                                  "entries": {}, "specs": {}}),
                       ("has a node that is no number", {**geo3, "trees": {**geo3["trees"], WARLOCK: {
                           **geo3["trees"][WARLOCK], "nodes": {**geo3["trees"][WARLOCK]["nodes"], "x": [0, 0, 0, 0]}}}})):
        geo_file.write_text(json.dumps(bad))
        r6b, asked6b = run({"wow": LIVE_BUILD, "wowxptr": NEWER})
        check(r6b.returncode == 0 and not warnings(r6b) and len(kinds(asked6b)[1]) == n_tables and mine() == files3,
              f"run 6: so is a file that names the product's build and {label}: it does not stand for good "
              f"({len(kinds(asked6b)[1])} tables; {warnings(r6b)[:1]})")
    geo_file.write_text(json.dumps({k: v for k, v in {**geo3, "build": NEWEST}.items() if k != "product"}))
    r6c, asked6c = run({"wow": LIVE_BUILD, "wowxptr": NEWER})
    check(r6c.returncode == 0 and not warnings(r6c) and len(kinds(asked6c)[1]) == n_tables and mine() == files3,
          f"run 6: a geometry that names no product is not taken for the switch's product's: the list's {NEWER}, "
          f"lower than the file's {NEWEST}, is read ({len(kinds(asked6c)[1])} tables)")

    # ---- faults: each leaves the three kinds of files as they were --------------------------------------------
    moving = {"wow": LIVE_BUILD, "wowxptr": NEWEST}                 # a new build, so every run has tables to read
    r, asked = run(moving, status={"/TraitNodeEntry/": 503})
    faulted(r, ("TraitNodeEntry", "HTTP 503", NEWEST), files3, "a table answering 503 half way")
    check(not kinds(asked)[2] and not kinds(asked)[3], "...and nothing is asked after the tables failed")
    r, asked = run(moving, **{"break": [5]})
    faulted(r, ("ConnectionError", NEWEST), files3, "a connection that breaks on the fifth request")
    r, asked = run(moving, status={"/api/builds": 500})
    faulted(r, ("the builds list could not be read", "HTTP 500"), files3, "the builds list not answering")
    check(len(asked) == 1, f"...and no table is asked without knowing the build ({len(asked)} requests)")
    r, asked = run({"wow": LIVE_BUILD})
    faulted(r, ("names no build of 'wowxptr'",), files3, "a builds list without the switch's product")
    check(len(asked) == 1, f"...and live's build is not read in its place ({len(asked)} requests)")
    r, asked = run(moving, args=("--seconds", "0"))
    faulted(r, ("the time box of 0 s ran out",), files3, "a time box that is over before the first request")
    check(not asked, f"...and no request is made ({len(asked)})")
    r, asked = run(moving, clock={"after": 6, "by": 10000})
    faulted(r, ("the time box of 240 s ran out after 6 requests",), files3,
            "the time box running out half way through the tables")
    check(len(asked) == 6, f"...and no request is made after it ({len(asked)} requests)")
    r, asked = run(moving, args=("--seconds", "20"), hang={"at": 3, "s": 600})
    faulted(r, ("the time box of 20 s ran out after 3 requests", "waiting for table"), files3,
            "a table request the host keeps waiting for ten minutes, in a time box of 20 s")
    hh = health()
    check(len(asked) == 3 and 0 < asked[2]["timeout"] <= 20 and float(hh.get("seconds", "999")) <= 25,
          f"...and that request was let wait no longer than the box had left ({asked[2]['timeout'] if len(asked) > 2 else '?'} "
          f"s), so the run ends with its box, not 30 s later ({hh.get('seconds')} s of 20; a busy machine may add a "
          f"few seconds of its own)")
    r, asked = run(moving, term_after=9)
    faulted(r, ("stopped by SIGTERM after 9 requests",), files3,
            "a stop signal half way through the tables (the step's clock running out)")
    check(len(asked) == 9, f"...and no request is made after it ({len(asked)} requests)")
    health_file.unlink()
    r, asked = run(moving, code=SECOND_STOP, term_after=9)
    faulted(r, ("stopped by SIGTERM after 9 requests",), files3,
            "a second stop signal while the health file is written: it waits, and the health file is written")
    health_file.unlink()
    r, asked = run(moving, code=GAP_STOP)
    faulted(r, ("stopped by SIGTERM",), files3,
            "a stop signal that comes while a fault is being reported, before its warning line is out")
    check("stopped by SIGTERM" in health().get("fault", ""),
          f"...and the health file is written, and says so ({health().get('fault')})")
    r, asked = run(moving, code=WARN_STOP, status={"/TraitNodeEntry/": 503})
    faulted(r, ("TraitNodeEntry", "HTTP 503"), files3,
            "a stop signal that comes while the warning line is being written: it waits until the line is out")
    r, asked = run(moving, code=EXITS)
    faulted(r, ("SystemExit",), files3, "a fetcher that exits the process")
    r, asked = run(moving, code=TWO_LINES)
    faulted(r, ("first line second line",), files3, "a fault whose text has two lines")
    lines = health_file.read_text().splitlines()
    check(all(ln.startswith("ptr.traits.") for ln in lines) and "first line second line" in health().get("fault", ""),
          f"...and the health file still holds one line a key, the fault folded onto it ({len(lines)} lines)")
    health_before = health_file.read_bytes()
    for bad in ("nan", "inf", "four minutes"):
        r, asked = run(moving, args=("--seconds", bad))
        w = warnings(r)
        check(r.returncode == 0 and len(w) == 1 and w[0].startswith("::warning::test realm: ") and bad in w[0]
              and not asked and mine() == files3 and health_file.read_bytes() == health_before
              and tree(tp, skip=P) == outside,
              f"a time box of {bad!r} seconds: exit status 0, one warning line, not one request, not one file "
              f"written ({len(asked)} requests; {w[:1]})")
    # live's geometry holds only the Death Knight here, so the snapshot without its Warlock is refused only when it
    # is held against the one under the root that it replaces, as it must be
    live_geo_file.write_bytes(geometry_bytes({**cut_geometry(committed, [KNIGHT]), "build": LIVE_BUILD}))
    r, asked = run(moving, empty=[f"TraitNode?{WARLOCK}"])
    live_geo_file.write_bytes(live["data/trait_geometry.json"])
    faulted(r, ("are not believed", NEWEST), files3,
            "a snapshot that lost a class tree, which fetch_traits' own rule refuses against the one it replaces")
    hr = health()
    try:
        when = calendar.timegm(time.strptime(hr.get("refused_at", ""), UTC))
    except ValueError:                      # no time, or not one: the check below says so, it does not stop here
        when = 0.0
    check(hr.get("refused") == NEWEST and abs(time.time() - when) < 600,
          f"...and the health file remembers which build was refused, and when ({hr.get('refused')}, "
          f"{hr.get('refused_at')})")
    r, asked = run(moving)
    faulted(r, (f"the game tables at {NEWEST} were not believed at {hr.get('refused_at')}", "read again from"),
            files3, "the same build an hour later")
    check(len(asked) == 1 and (health().get("refused"), health().get("refused_at")) == (NEWEST, hr.get("refused_at")),
          f"...is not read again: one request, the builds list, and the time of the refusal is kept "
          f"({len(asked)} requests)")
    earlier = time.strftime(UTC, time.gmtime(time.time() - 7 * 3600))
    health_file.write_text(health_file.read_text().replace(f"refused_at={hr.get('refused_at')}", f"refused_at={earlier}"))
    r, asked = run(moving, empty=[f"TraitNode?{WARLOCK}"])
    faulted(r, ("are not believed", NEWEST), files3, "the same build seven hours after it was refused")
    check(len(kinds(asked)[1]) == n_tables and health().get("refused_at") not in (earlier, None),
          f"...is read again ({len(kinds(asked)[1])} tables), and refused again, now")
    r, asked = run({"wow": LIVE_BUILD, "wowxptr": LATER}, empty=[f"TraitNode?{WARLOCK}"])
    faulted(r, ("are not believed", LATER), files3, "another build listed after a refusal")
    check(len(kinds(asked)[1]) == n_tables and health().get("refused") == LATER,
          f"...is read at once ({len(kinds(asked)[1])} tables)")
    hl = health()
    health_file.write_text(health_file.read_text().replace(f"refused_at={hl.get('refused_at')}", f"refused_at={earlier}"))
    r, asked = run({"wow": LIVE_BUILD, "wowxptr": LATER})
    hf = health()
    check(r.returncode == 0 and not warnings(r) and len(kinds(asked)[1]) == n_tables
          and (hf.get("refused"), hf.get("refused_at"), hf.get("build")) == ("none", "none", LATER),
          f"...and once a later read of it is believed, the refusal is forgotten ({hf.get('refused')}, "
          f"{hf.get('build')})")
    geo_file.write_bytes(geo3_bytes)
    now_text = time.strftime(UTC, time.gmtime())
    health_file.write_text(f"ptr.traits.product=wowt\nptr.traits.refused={NEWEST}\nptr.traits.refused_at={now_text}\n")
    r, asked = run(moving, empty=[f"TraitNode?{WARLOCK}"])
    faulted(r, ("are not believed", NEWEST), files3, "a refusal the health file remembers for another product")
    check(len(kinds(asked)[1]) == n_tables, f"...holds nothing for this one: its build is read ({len(asked)} requests)")
    ahead = time.strftime(UTC, time.gmtime(time.time() + 2 * 3600))
    health_file.write_text(f"ptr.traits.product=wowxptr\nptr.traits.refused={NEWEST}\nptr.traits.refused_at={ahead}\n")
    r, asked = run(moving, empty=[f"TraitNode?{WARLOCK}"])
    faulted(r, ("are not believed", NEWEST), files3, "a refusal the health file dates two hours ahead (a clock gone wrong)")
    check(len(kinds(asked)[1]) == n_tables, f"...holds nothing: the build is read ({len(asked)} requests)")
    health_file.unlink()                    # the refusals forgotten: the faults below are of other kinds
    r, asked = run(moving, code=UNPINNED)
    faulted(r, ("a game table was asked at another build",), files3,
            "fetch_traits asking a table without a build and one at live's build")
    check(len(asked) == 1 + n_tables and all(a["params"].get("build") == NEWEST for a in kinds(asked)[1]),
          f"...and neither of the two requests is sent ({len(asked)} requests)")
    r, asked = run(moving, code=UNMOVED)
    faulted(r, ("data/trait_geometry.json is outside", "after the move"), files3,
            "the fetchers' paths left where live's are")
    check(not asked, f"...and it stops before the first request ({len(asked)} requests)")
    r, asked = run(moving, code=ALONE)
    faulted(r, ("no longer asks through fetch_names",), files3,
            "fetch_traits found to ask through no other module of the repository")
    check(not asked, f"...and it stops before the first request ({len(asked)} requests)")
    r, asked = run(moving, code=HEALTH_OUTSIDE)
    refused_outside(r, asked, ("data/ptr_traits_health.txt is outside",), "a health file named outside the root")
    r, asked = run(moving, code=ICONS_OUTSIDE)
    refused_outside(r, asked, ("icons_of_the_test_realm", "is outside"), "an icon folder named outside the root")
    check(mine() == files3, "...and the root's own files are as they were")
    live_spells_file.write_text("{a torn file")
    r, asked = run(moving)
    live_spells_file.write_bytes(live["data/names_spells.json"])
    faulted(r, ("live's spell cache (data/names_spells.json) cannot be read",), files3,
            "live's spell cache unreadable")
    check(not asked, f"...and wowhead is not asked for every spell of the trees: nothing is asked ({len(asked)})")
    live_spells_file.write_text("{}")
    r, asked = run(moving)
    live_spells_file.write_bytes(live["data/names_spells.json"])
    faulted(r, ("live's spell cache (data/names_spells.json) cannot be read",), files3, "live's spell cache empty")
    check(not asked, f"...and nothing is asked ({len(asked)})")
    (P / "data" / "trait_geometry.json.tmp").mkdir()
    r, asked = run(moving)
    faulted(r, ("trait_geometry.json.tmp",), files3, "a geometry that cannot be written")
    (P / "data" / "trait_geometry.json.tmp").rmdir()

    # ---- a new root: time running short on the names, broken images, a spell wowhead does not know ------------
    shutil.rmtree(P)
    r, asked = run(empty=[f"TraitNode?{WARLOCK}"])
    faulted(r, ("are not believed", "nodes"), {},
            "a first read (nothing under the root) whose snapshot lost a class tree, held against live's geometry")
    check(len(kinds(asked)[1]) == n_tables and not kinds(asked)[2] and not kinds(asked)[3],
          f"...and with the tables refused nothing more is asked ({len(asked)} requests)")
    shutil.rmtree(P)
    r, asked = run(code=THIRD)
    h = health()
    check(r.returncode == 0 and not warnings(r) and geo_file.is_file() and h.get("reread") == "1"
          and 0 < int(h.get("specs", "6")) < 6 and "no two-tree hero selector" in r.stdout
          and tree(tp, skip=P) == outside,
          f"a first read whose snapshot gives a spec a third hero tree is taken, live's trees being another "
          f"product's: the specs with a tree are {h.get('specs')} of 6 ({warnings(r)[:1]})")
    shutil.rmtree(P)
    live_geo_file.write_text(json.dumps({"v": 2, "build": LIVE_BUILD, "trees": 5}))
    r, asked = run()
    good = r.returncode == 0 and not warnings(r) and geo_file.is_file() and health().get("reread") == "1"
    live_geo_file.write_bytes(live["data/trait_geometry.json"])
    check(good and tree(tp, skip=P) == outside,
          f"a live geometry that is no snapshot does not stop the test realm's first read ({warnings(r)[:1]})")
    shutil.rmtree(P)
    (P / "data").mkdir(parents=True)
    (P / "data" / "trait_geometry.json.tmp").mkdir()
    r, asked = run()
    faulted(r, ("trait_geometry.json.tmp",), {}, "a first run whose last file cannot be written")
    check(len(asked) == len(asked1) and not mine() and not spells_file.exists(),
          "...and the images and the spell cache it had ready are not left behind either")
    (P / "data" / "trait_geometry.json.tmp").rmdir()
    r, asked = run(code=HALFWAY)
    w = warnings(r)
    check(r.returncode == 0 and len(w) == 1 and "the move stopped here" in w[0] and jpgs() == want_images
          and not spells_file.exists() and not geo_file.exists() and not stray() and tree(tp, skip=P) == outside,
          f"the moving in of the finished files stopping half way: the images are in, the spell cache and the "
          f"geometry are not, so no tree stands without its names; one warning ({jpgs()}, {w[:1]})")
    shutil.rmtree(P)
    r, asked = run(args=("--seconds", "20"), hang={"at": 1 + n_tables + 1, "s": 600})
    h = health()
    check(r.returncode == 0 and not warnings(r) and geo_file.is_file() and len(asked) == 1 + n_tables + 1
          and (h.get("fault"), h.get("reread"), h.get("spells_unnamed")) == ("none", "1", str(len(NEW_SPELLS)))
          and 0 < asked[-1]["timeout"] <= 20 and float(h.get("seconds", "999")) <= 25,
          f"a name request wowhead keeps waiting to the end of a 20 s box is a name that failed, not a fault: the "
          f"tables that were read are kept, the names are left to the next run ({h.get('seconds')} s; "
          f"{warnings(r)[:1]})")
    shutil.rmtree(P)
    # the clock jumps into the last quarter of the time box once two names are in
    r7, asked7 = run(clock={"after": 1 + n_tables + 2, "by": 0.8 * 240})
    h7 = health()
    two = sorted(NEW_SPELLS)[:2]
    c7 = json.loads(spells_file.read_text()) if spells_file.is_file() else {}
    check(r7.returncode == 0 and not warnings(r7) and len(asked7) == 1 + n_tables + 2 and geo_file.is_file()
          and sorted(int(k) for k in c7 if k not in live_spells) == two and not any(icons_dir.glob("*.jpg"))
          and (h7.get("build"), h7.get("spells_unnamed"), h7.get("icons_fetched"), h7.get("icons_missing"),
               h7.get("fault")) == (BUILD, str(len(NEW_SPELLS) - 2), "0", "1", "none"),
          f"run 7: time running short while the names are asked is no fault: the tables that were read are kept, "
          f"two names with them, and the other {len(NEW_SPELLS) - 2} are counted as missing "
          f"({len(asked7)} requests; unnamed {h7.get('spells_unnamed')}, icons missing {h7.get('icons_missing')})")
    # of the five still to ask: wowhead does not know the last, and answers the first without a name
    lost, nameless = sorted(NEW_SPELLS)[-1], sorted(NEW_SPELLS)[2]
    broken = {"spell_warlock_soulburn_haunt": "cut", "spell_shadow_shadetruesight": "big",
              "spell_warlock_darkregeneration": "html"}
    r8, asked8 = run(unknown=[lost], nameless=[nameless], icons=broken)
    b8, t8, s8, i8 = kinds(asked8)
    c8 = json.loads(spells_file.read_text())
    h8 = health()
    good8 = jpgs()
    check(r8.returncode == 0 and not warnings(r8) and not t8 and len(s8) == len(NEW_SPELLS) - 2
          and str(lost) not in c8 and str(nameless) not in c8
          and sorted(int(k) for k in c8 if k not in live_spells) == sorted(set(NEW_SPELLS) - {lost, nameless})
          and (h8.get("spells_unnamed"), h8.get("reread"), h8.get("fault")) == ("2", "0", "none"),
          f"run 8: the next run asks the names that were left, and no table; a spell wowhead does not know and one "
          f"it gives no name for stay out of the cache and are counted ({len(s8)} asked, unnamed "
          f"{h8.get('spells_unnamed')})")
    check(not set(good8) & set(broken) and len(i8) == len(good8) + len(broken)
          and (h8.get("icons_fetched"), h8.get("icons_missing")) == (str(len(good8)), str(len(broken)))
          and all((icons_dir / f"{n}.jpg").read_bytes() == ICONS[n] for n in good8),
          f"run 8: an image cut short, one over 20 KB and an error page sent as an image are not kept and are "
          f"counted as missing ({h8.get('icons_fetched')} fetched, {h8.get('icons_missing')} missing; kept {good8})")
    gone = "achievement_dungeon_shadowmoonhideout"
    r9, asked9 = run(status={f"/{gone}.jpg": 404})
    b9, t9, s9, i9 = kinds(asked9)
    h9 = health()
    check(r9.returncode == 0 and not warnings(r9) and not t9
          and sorted(spell_of(a) for a in s9) == sorted([lost, nameless])
          and json.loads(spells_file.read_text()) == cache and len(i9) == len(broken) + 1
          and jpgs() == sorted(set(want_images) - {gone})
          and (h9.get("spells_unnamed"), h9.get("icons_fetched"), h9.get("icons_missing")) == ("0", "3", "1"),
          f"run 9: the run after that asks again for exactly what was missing, and an image zamimg answers 404 for "
          f"does not stop the others ({len(s9)} names and {len(i9)} images asked; {h9.get('icons_fetched')} "
          f"fetched, {h9.get('icons_missing')} missing)")
    r9b, asked9b = run()
    check(r9b.returncode == 0 and not warnings(r9b) and len(asked9b) == 2 and mine() == files1
          and health().get("icons_missing") == "0",
          f"run 9: one more run, and the root holds what an untroubled first run leaves ({len(asked9b)} requests)")
    switch(wowhead="ptr-9")
    shutil.rmtree(P)
    r10, asked10 = run()
    check(r10.returncode == 0 and not warnings(r10) and not kinds(asked10)[2] and not kinds(asked10)[3]
          and geo_file.is_file() and health().get("spells_unnamed") == str(len(NEW_SPELLS))
          and json.loads(spells_file.read_text()) == live_spells,
          f"run 10: a switch that names a wowhead environment this script does not know: no name is asked, the "
          f"tree is still read, and the {len(NEW_SPELLS)} spells are counted as unnamed")
    switch()
    r11, asked11 = run()
    check(r11.returncode == 0 and mine() == files1, "run 11: with the environment named again the names follow")

    # ---- at most so many names and images a run --------------------------------------------------------------
    shutil.rmtree(P)
    live_spells_file.write_text(json.dumps({one: live_spells[one]}))
    r12, asked12 = run()
    live_spells_file.write_bytes(live["data/names_spells.json"])
    h12 = health()
    check(r12.returncode == 0 and not warnings(r12) and len(kinds(asked12)[2]) == ASK_MAX
          and f"at most {ASK_MAX} a run" in r12.stdout and geo_file.is_file()
          and int(h12.get("spells_unnamed", "0")) > ASK_MAX and tree(tp, skip=P) == outside,
          f"run 12: live's spell cache cut to one entry: {len(kinds(asked12)[2])} names are asked, no more than "
          f"{ASK_MAX} a run, the tree is still read, and the {h12.get('spells_unnamed')} left are counted")
    shutil.rmtree(P)
    (tp / "site" / "icons").rename(tp / "site" / "icons_away")
    (tp / "data" / "processed" / "icons").rename(tp / "data" / "processed" / "icons_away")
    r13, asked13 = run()
    (tp / "site" / "icons_away").rename(tp / "site" / "icons")
    (tp / "data" / "processed" / "icons_away").rename(tp / "data" / "processed" / "icons")
    check(r13.returncode == 0 and not warnings(r13) and len(kinds(asked13)[3]) == ASK_MAX
          and f"at most {ASK_MAX} a run" in r13.stdout and int(health().get("icons_missing", "0")) > 0
          and tree(tp, skip=P) == outside,
          f"run 13: live's icon stores empty: {len(kinds(asked13)[3])} images are asked, no more than {ASK_MAX} a "
          f"run, and the {health().get('icons_missing')} still missing are counted")

    # ---- links under the root ----------------------------------------------------------------------------------
    shutil.rmtree(P)
    P.mkdir(parents=True)
    (P / "data").symlink_to("../../../data")
    r, asked = run()
    refused_outside(r, asked, ("trait_geometry.json is outside", "links followed"),
                    "the root's data folder a link to live's data folder")
    check(not (tp / "data" / "ptr_traits_health.txt").exists() and live_geo_file.read_bytes() == live[
        "data/trait_geometry.json"], "...and live's geometry is what it was, and no health file landed in live's data")
    shutil.rmtree(P)                        # a link in it is taken away, never followed
    P.mkdir(parents=True)
    (P / "icons").symlink_to("../../../site/icons")
    r, asked = run()
    refused_outside(r, asked, ("icons", "is outside"), "the root's icon folder a link to live's published store")
    shutil.rmtree(P)
    P.symlink_to("../../site")
    r, asked = run()
    refused_outside(r, asked, ("is outside", "links followed"), "the root itself a link to live's site folder")
    P.unlink()
    r, asked = run(code=LATE_LINK)
    w = warnings(r)
    check(r.returncode == 0 and len(w) == 1 and "would be written outside" in w[0] and len(kinds(asked)[1]) == n_tables
          and not geo_file.exists() and not spells_file.exists() and tree(tp, skip=P) == outside,
          f"the root's icon folder made a link to live's published store while the run reads the tables: refused "
          f"where the images are written, nothing written, live's store as it was ({w[:1]})")
    shutil.rmtree(P, ignore_errors=True)
    (P / "data").mkdir(parents=True)
    (P / "data" / "trait_geometry.json.tmp").symlink_to("../../../trait_geometry.json")
    (P / "data" / "names_spells.json").symlink_to("../../../names_spells.json")
    r, asked = run()
    check(r.returncode == 0 and not warnings(r) and tree(tp, skip=P) == outside
          and not geo_file.is_symlink() and not spells_file.is_symlink()
          and json.loads(geo_file.read_text())["build"] == BUILD and mine() == files1,
          f"a link at the name the geometry is first written under, and one in place of the spell cache, point at "
          f"live's: both are taken away, never written through, and the root holds what an untroubled first run "
          f"leaves ({warnings(r)[:1]})")
    shutil.rmtree(P)
    r, asked = run(code=RACE)
    w = warnings(r)
    check(r.returncode == 0 and len(w) == 1 and "File exists" in w[0] and tree(tp, skip=P) == outside
          and not geo_file.exists() and not os.path.lexists(P / "data" / "trait_geometry.json.tmp"),
          f"a link put at the name the geometry is first written under, in the moment after the old one was taken "
          f"away: the file is made new or not at all, so the write is refused, never carried to live's ({w[:1]})")
    shutil.rmtree(P)
    r, asked = run()
    check(r.returncode == 0 and not warnings(r) and mine() == files1,
          f"...and the next run leaves what an untroubled first run leaves ({len(asked)} requests)")

    # ---- over every run of this test ---------------------------------------------------------------------------
    tables = [a for a in every_request if a["url"].startswith("https://wago.tools/db2/")]
    names = [a for a in every_request if a["url"].startswith("https://nether.wowhead.com/")]
    allowed = {BUILD, NEWER, NEWEST, LATER, OTHER_PRODUCT[1]}
    check(len(tables) > 100 and all(a["params"].get("build") in allowed for a in tables)
          and not any(LIVE_BUILD in json.dumps(a) for a in every_request)
          and all("dataEnv=10" in a["url"] for a in names),
          f"every request of every run names the switch's product, never the live one: {len(tables)} table requests, "
          f"each at a build the builds list gave for the product; {len(names)} name requests, each at wowhead's "
          f"test environment; live's build {LIVE_BUILD} in none of {len(every_request)}")
    check(all(isinstance(a.get("timeout"), (int, float)) and 0 < a["timeout"] <= 30 for a in every_request),
          f"every request of every run was sent with a timeout, none longer than the fetchers' own 30 s "
          f"({sorted({a.get('timeout') for a in every_request if not 0 < (a.get('timeout') or 0) <= 30})[:3]})")
    final = tree(tp, skip=P)
    final.pop("data/ptr.json", None)
    start = {k: v for k, v in outside.items() if k != "data/ptr.json"}
    check(final == start, "after every case, each file outside data/processed/ptr is what it was")

    # ---- the builder: talents.json.gz and import strings from what the script left -----------------------------
    script_fails = fails
    try:
        import numpy  # noqa: F401
        import pandas  # noqa: F401
        import ptr_fixture
    except ImportError as e:
        print(f"SKIP: {e}; scripts/build_ptr.py was NOT run on the script's output "
              f"({script_fails} failures in the checks above)")
        sys.exit(1 if fails else 3)
    pre = tree(tp, skip=P)
    rd = subprocess.run([sys.executable, "-B", "-c", BUILDER_READS], cwd=tp, capture_output=True, text=True,
                        timeout=300)
    reads = json.loads(rd.stdout.strip().splitlines()[-1]) if rd.returncode == 0 and rd.stdout.strip() else rd.stderr
    check(reads == [str(geo_file), str(spells_file)] and tree(tp, skip=P) == pre,
          f"the builder, its paths moved by build_ptr.py's own rule, reads its geometry and its spell cache exactly "
          f"where the script writes them ({reads if not isinstance(reads, list) else 'both equal'})")
    sw = ptr_source.read_switch(switch_file)
    ptr_fixture.make_root(P, runs=140, days=13, seed=7, switch=sw)
    # The made-up players carry builds the LIVE game exported. Give every Affliction Warlock one talent only the
    # test build has, as a test-realm log would carry it: its entry id, one rank.
    new_entry, new_spell = next((e, v[2]) for e, v in sorted(geo["entries"].items()) if v[2] == 1329246)
    journal = P / "data" / "processed" / "gear.jsonl"
    lines, n_given = [], 0
    for ln in journal.read_text(encoding="utf-8").splitlines():
        rec = json.loads(ln)
        if (rec.get("class"), rec.get("spec")) == ("Warlock", "Affliction") and isinstance(rec.get("talents"), dict):
            rec["talents"]["tree"].append({"id": int(new_entry), "rank": 1})
            n_given += 1
        lines.append(json.dumps(rec, ensure_ascii=False))
    journal.write_text("\n".join(lines) + "\n", encoding="utf-8")
    before_build = tree(tp, skip=P)
    rb = subprocess.run([sys.executable, "-B", "-u", str(tp / "scripts" / "build_ptr.py")], cwd=tp,
                        capture_output=True, text=True, timeout=900)
    site = P / "site"
    hb = {}
    if (site / "build_health.txt").is_file():
        hb = dict(ln.split("=", 1) for ln in (site / "build_health.txt").read_text().splitlines()
                  if "=" in ln and not ln.startswith("["))
    n_imp = int(hb.get("builds.import_strings", "0") or 0)
    check(rb.returncode == 0 and (site / "talents.json.gz").is_file() and n_imp > 0
          and hb.get("builds.import_strings_game_build") == BUILD and tree(tp, skip=P) == before_build,
          f"scripts/build_ptr.py, unchanged, writes talents.json.gz from what the script left under the root, and "
          f"{n_imp} import strings laid out on the test build ({hb.get('builds.import_strings_game_build')}; "
          f"{hb.get('builds.import_strings_refused')} refused; exit {rb.returncode})"
          + ("" if rb.returncode == 0 and n_imp else "\n" + (rb.stdout + rb.stderr)[-3000:]))
    if (site / "talents.json.gz").is_file():
        with gzip.open(site / "talents.json.gz", "rt", encoding="utf-8") as fh:
            doc = json.load(fh)
        with gzip.open(site / "builds.json.gz", "rt", encoding="utf-8") as fh:
            builds = json.load(fh)
        classes = sorted({k.split("|")[0] for k in doc["trees"]})
        aff = doc["trees"].get("Warlock|Affliction") or {}
        node = next((n for n in (aff.get("spec") or {}).get("nodes", []) if n.get("s") == new_spell), None)
        strings = [b["imp"] for sp in builds["specs"].values() for b in sp["builds"] if b.get("imp")]
        check(classes == ["DeathKnight", "Warlock"] and n_given > 0 and node is not None
              and (node.get("n"), node.get("ic")) == ("Compounding Horror", "achievement_dungeon_shadowmoonhideout"),
              f"the document draws trees for the two classes the geometry holds and no other ({classes}), and a "
              f"talent only the test build has is on Affliction's tree with its name and icon ({node})")
        check(len(strings) == n_imp and all(s.startswith("C") for s in strings)
              and all(sp.get("game") == BUILD for sp in builds["specs"].values() if sp.get("game")),
              f"each of the {len(strings)} import strings is a version-2 string (it begins with C)")

print("\nPASS" if not fails else f"\nFAILED ({fails} failures)")
sys.exit(1 if fails else 0)
