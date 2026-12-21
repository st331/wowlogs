#!/usr/bin/env python3
"""The test realm's talent trees: the game's tables at ITS build, kept under its own root.

WHY. The Talents tab draws trees and offers import strings from two files: a trait geometry, which
scripts/fetch_traits.py reads off wago.tools at the LIVE game's build, and a cache of spell names and icons. The
test realm runs another build. Measured on 2026-12-21 (12.2.0 against live's 12.1.7): 7 of 13 class trees differ,
and laid out on live's tables such a tree shows talents that are gone, lacks the new ones, and gives an import
string the test realm's game reads as other talents. scripts/build_ptr.py runs the unchanged builder with every
path moved under P = data/processed/ptr (scripts/ptr_source.py). This script puts a geometry and a spell cache of
the test realm's own build where that moved builder looks for them; the builder then writes the test realm's
talents.json.gz and import strings by itself. Without the two files it writes neither and the page keeps its text
table.

HOW. fetch_traits.py's own code: imported, not copied, not edited. In this process only, its product is the
switch's (data/ptr.json, "product": the name wago.tools lists the test realm's builds under) and every
module-level path of fetch_traits.py and fetch_names.py that lies in the repository is moved under P, by the rule
build_ptr.py moves the builder's paths with (its rebase()). So the geometry and the spell cache are written at
fetch_traits' own two paths, moved, which are the builder's own two paths, moved. fetch_traits.main() is not run:
it asks wowhead's LIVE pages for every spell and fetches every icon of the cache. Its functions are: live_build()
for the build the product is at, fetch_geometry() for the tables, plausible() to hold a new snapshot against the
one it replaces, fetch_spell() for a name and an icon.

NOTHING IS WRITTEN OUTSIDE P. The live run adopts a geometry it finds at data/processed/trait_geometry.json when
that one was read at a higher build than the committed file, and the test realm's build is the higher one: a
test-realm snapshot left there would put next patch's trees on the live page. Where a file lands is judged by the
folder the system really writes into, links and ".." followed: P, or a folder in it, made a link to another
place is outside P. A path left in the repository outside P after the move, or one that would land outside P,
stops the run before its first request; each file is held to P a second time where it is written, and is written
as a NEW file (a link found at the name it is first written under is taken away, never written through). Live's
spell cache and icon stores are read, never written.

WHAT IT WRITES
  P/data/trait_geometry.json     the snapshot as fetch_geometry() returns it, and the product it was read for
  P/data/names_spells.json       live's spell cache as this run finds it, entry for entry, and the spells of the
                                 test realm's trees that live's cache has no name for
  P/icons/<name>.jpg             the image of a spell icon that neither of live's icon stores holds; build_ptr.py
                                 publishes that folder beside the test realm's site files
  P/data/ptr_traits_health.txt   "ptr.traits.<key>=<value>" lines, for build_ptr.py to fold into its health file
                                 (ptr_source.TRAITS_HEALTH, once ptr_source names it)

WHAT IT ASKS
  every run      which build the product is at: fetch_traits.live_build(), ONE request, the list of every
                 product's builds (567 KB of JSON on 2026-12-21; the live steps of the same run ask it twice).
                 fetch_traits has no smaller request for it.
  a new build    the trait tables at that build: fetch_geometry(), 28 requests, 3.1 MB. Only when the list names
                 another build than the geometry file records, or there is no readable file. A build OLDER than
                 the file's, under the same product, is not believed (a list that lost its newest row), as in
                 fetch_traits.main(). Six test builds in eighteen days held one and the same set of trees. The new
                 snapshot is held against the one it replaces by fetch_traits.plausible(). With none under the
                 root, it is held against live's geometry (read only) by that rule's floor alone, no fifth of the
                 nodes or entries gone: that catches tables only half published, while live's trees are another
                 product's, and a spec given a third hero tree, or none, may be the patch itself. A build whose
                 snapshot is refused is not read again for six hours (the health file remembers which and when):
                 the site serves a table per address from its edge cache for hours, and each read costs 3.7 MB.
  a new talent   its name and icon, one request (0.5 to 6 KB): fetch_spell() with wowhead's test environment
                 added to its URL. Only for a spell on a tree the page can draw that live's cache does not name:
                 21 on 2026-12-21; at most 100 a run, the rest by the next runs. A spell wowhead does not know
                 stays without a name, is counted, and is asked again by the next run.
  a new icon     its image from zamimg, one request (about 1 KB); kept only if it is a JPEG under 20 KB. At most
                 100 a run.

WHY WOWHEAD FOR THE NAMES, not the game's own tables. One request gives the name and the icon, the icon in the
spelling zamimg keeps its file under, and fetch_spell() reads the answer as it is. The tables give the name in one
request a spell (Spell.Name_lang) and the icon only through two more (SpellMisc, then the file's name in
ManifestInterfaceData), in the game's spelling, which is wowhead's for 3,260 of 3,295 talent icons and no name at
all for art newer than the manifest. wowhead is asked only for spells live has no name for, and live's entry
always stands: whatever its test environment holds, it cannot change a name the live page shows. That is also
the limit: a spell both builds have keeps live's name. One talent is renamed on the test realm today (456238:
Hypopyrexia there, Hyperpyrexia live); finding such a spell takes the whole Spell table (33 MB) at every build,
and is not done.

ALL OR NOTHING. Everything is asked first and held in memory. Only a run that reached its end writes: each file
beside its place first, and when all of them are on disk they are moved in, the images, then the spell cache, the
geometry last. So after a fault (live's spell cache unreadable, the builds list or a table not answered, a
snapshot fetch_traits' own rule refuses, the time box, a file that cannot be written, an exception) the geometry,
the spell cache and the icon folder are byte for byte what they were. Should the moving in itself stop half way,
what is there is images and names without the tree they are for, never the reverse, and the next run reads the
tables again. A fault is ONE line "::warning::test realm: ..." and exit status 0: nothing here may fail the hourly
run. The health file is the exception to "what they were": it is written after every run and says what went wrong
(fault=).

THE TIME BOX (--seconds, 240) is for the whole run. It is checked before every request, and no wait of a request
is let run past it (requests' timeout is for each wait, the connection and every read, so it is cut to what is
left of the box; a server that trickles its answer is stopped by the step's clock instead, which this script
takes like any stop signal). Names and icons are only asked in its first three quarters: a host that does not
answer holds a run for 30 s a request, and a run that merely ran out of time on them would otherwise throw away
the tables it had read. What is not asked in time is asked by the next run. A stop signal (SIGTERM from the
step's own clock, SIGINT from a cancelled run) is a fault like any other, wherever it comes. An argument that
cannot be read (a time box that is no finite number) is said in the one warning line before anything is read,
asked or written.

THE HEALTH FILE, every value read back from the files as they stand after the run:
  at, product              when this run ended (UTC), and the product it asked for
  build, listed            the build the geometry on disk was read at ("none" without one); the build the list named
  trees, nodes, entries    of the geometry on disk
  specs                    talent specs with a tree (a hero-tree selector offering two trees)
  spells_named, _unnamed   of the spells on those specs' trees: with and without a name in the test realm's cache
  icons_fetched, _missing  images fetched by this run; icons the cache names for those spells that no store holds
  requests, bytes, seconds what this run asked, the bytes of the answers, its wall clock
  reread                   1 when this run read the tables
  refused, refused_at      the build whose snapshot was last refused and when ("none" when none is pending)
  fault                    "none", or why nothing was written

With the switch off, or no product in it, nothing is asked and nothing is written.

    python3 scripts/fetch_ptr_traits.py [--seconds 240]
"""
from __future__ import annotations

import argparse
import calendar
import importlib
import json
import math
import os
import pathlib
import signal
import sys
import time
import traceback
import urllib.parse

sys.dont_write_bytecode = True      # the modules imported from here must leave no file in scripts/ either
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

FETCHER = "fetch_traits"
TAG = "[ptr-traits]"
HEALTH_NAME = "ptr_traits_health.txt"
BOX_S = 240.0
EXTRAS_SHARE = 0.75                 # names and icons are asked in this first share of the time box only
# Spell names, and icon images, asked a run at most. 21 names and 9 images on 2026-12-21. A live spell cache or
# icon store found nearly empty would otherwise make every hourly run ask hundreds, until the time box stops it.
ASK_MAX = 100
REFUSED_WAIT_S = 6 * 3600           # a build whose snapshot was refused is not read again before this
UTC = "%Y-%m-%dT%H:%M:%SZ"
# wowhead names a data environment by a word in its links (https://www.wowhead.com/ptr-2/spell=...) and by a number
# at its tooltip endpoint (?dataEnv=10). The switch holds the word, because the page writes links with it. These
# are the retail game's three test environments in wowhead's own tooltip script (its copy of 2026-12-17).
WOWHEAD_ENV = {"ptr": 2, "beta": 3, "ptr-2": 10}
ICON_MAX_BYTES = 20 * 1024
JPEG_HEAD, JPEG_TAIL = b"\xff\xd8\xff", b"\xff\xd9"


def log(msg: str) -> None:
    print(f"{TAG} {msg}", flush=True)


class Fault(Exception):
    """This run cannot be finished, and why. Nothing has been written."""


class TimeBox(BaseException):
    """The run's time is up. Not an Exception, on purpose: fetch_names turns every Exception inside a request into
    "that request failed" and goes on to the next one, and the time box has to end the run."""


class Stopped(BaseException):
    """A stop signal arrived. Not an Exception, for the reason TimeBox is not."""


STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)


def _stop(signum, _frame):
    for sig in STOP_SIGNALS:                        # one stop is enough: a second one must not cut the health file
        signal.signal(sig, signal.SIG_IGN)
    raise Stopped(signal.Signals(signum).name)


def capped(timeout, left: float):
    """requests' timeout (seconds, a (connect, read) pair, or None for none) with no wait longer than `left`."""
    if isinstance(timeout, (tuple, list)):
        return tuple(capped(t, left) for t in timeout)
    return left if timeout is None else min(float(timeout), left)


class Gate:
    """Stands in fetch_names where it keeps the `requests` module, so every request of the fetchers passes here:
    none is sent after the time box, none waits past it, no game table is asked at another build than the one
    being read (asked without a build, wago.tools answers from its newest build of any product), and each one is
    counted. get() is all there is of it: a fetcher that came to ask in another way would fail here, in the open,
    and not pass uncounted."""

    def __init__(self, real, deadline: float, tables: str):
        self.real, self.deadline, self.tables = real, deadline, tables
        self.build = None               # the one build a table may be asked at; set when the tables are read
        self.lenient = False            # names and icons: one cut short at the deadline is one that failed
        self.requests = self.bytes = 0
        self.failed: list[str] = []     # requests that came back without an answer to use
        self.refused: list[str] = []    # requests that were not let out

    def get(self, url, params=None, **kw):
        table = url.startswith(self.tables)
        what = ("table " + url[len(self.tables):].split("/")[0]) if table else url.split("//")[-1].split("?")[0]
        if time.monotonic() >= self.deadline:
            raise TimeBox(f"before {what}")
        asked_at = (params or {}).get("build")
        if table and (not self.build or asked_at != self.build):
            self.refused.append(f"{what} at {asked_at or 'no build'}")
            raise RuntimeError(f"a game table asked at {asked_at or 'no build'}, not at {self.build}: not sent")
        self.requests += 1
        kw["timeout"] = capped(kw.get("timeout"), max(0.1, self.deadline - time.monotonic()))
        try:
            r = self.real.get(url, params=params, **kw)
        except Exception as e:
            if not self.lenient and time.monotonic() >= self.deadline:
                raise TimeBox(f"waiting for {what}") from e     # the box, not the host, ended it
            self.failed.append(f"{what}: {type(e).__name__}")
            raise
        self.bytes += len(r.content)
        if r.status_code != 200:
            self.failed.append(f"{what}: HTTP {r.status_code}")
        return r


def health_file(S) -> pathlib.Path:
    """ptr_source's name for this script's health file; until it names one, the file beside the collector's
    timers, which is where scripts/build_ptr.py looks for it as well."""
    named = getattr(S, "TRAITS_HEALTH", None)
    return named if named is not None else S.PARS_FILE.with_name(HEALTH_NAME)


def lands_in(path: pathlib.Path, root: pathlib.Path) -> bool:
    """Whether `path`, once written, is a file inside `root` ON THE DISK: judged by the folder the system really
    writes into, links and ".." followed. A root that is itself a link (to data/, say) holds nothing of its own,
    and a folder under it that is a link to another place is outside it."""
    base = os.path.realpath(root)
    if base != os.path.join(os.path.realpath(root.parent), root.name):
        return False
    where = os.path.realpath(path.parent)
    return root in path.parents and (where == base or where.startswith(base + os.sep))


def load_fetchers(S, product: str):
    """fetch_traits and fetch_names, made the test realm's for this process. Returns (fetch_traits, fetch_names,
    where live keeps what is only read here, how many paths moved)."""
    from build_ptr import local_modules, rebase     # the one rule for moving a module's paths under P
    ft = importlib.import_module(FETCHER)
    mods = [importlib.import_module(m) for m in local_modules(FETCHER)]
    fn = importlib.import_module("fetch_names")
    if ft not in mods or fn not in mods:
        raise Fault(f"{FETCHER} no longer asks through fetch_names: this script does not know its paths")
    # live's own files, by the fetchers' names for them BEFORE the move, all only ever read. The second icon store
    # is the folder the page reads at the site's root: the live build copies the first into it, and the checkout
    # carries the rest. The live builder calls it SITE_DIRS[0] / "icons" (build_site_data, which needs pandas and
    # is not imported here); here it is the folder that holds ptr_source's PUBLISHED_DIR (site/ptr). Should the two
    # ever part, this line must follow, or images live holds are fetched again into P/icons (never anywhere else).
    live = {"spells": ft.NAMES_SPELLS, "geometry": ft.TRAIT_GEOMETRY,
            "icons": (fn.ICONS_DIR, S.PUBLISHED_DIR.parent / "icons")}
    moved = rebase(mods, S.ROOT, S.P)               # raises when a path is left in the repository outside P
    # what this script writes, looked at by name as well, and by where it would land on the disk
    for path in (ft.TRAIT_GEOMETRY, ft.NAMES_SPELLS, S.ICONS_DIR / "icon.jpg", health_file(S)):
        if not lands_in(path, S.P):
            shown = path.relative_to(S.ROOT) if S.ROOT in path.parents else path
            raise Fault(f"{shown} is outside {S.P.relative_to(S.ROOT)} after the move, links followed: nothing asked")
    ft.LIVE_PRODUCT = product
    return ft, fn, live, len(moved)


def write_new(path: pathlib.Path, body: bytes) -> None:
    """`body` as a NEW file at `path`: what had that name before (a file a stopped run left there, or a link that
    would carry the write to wherever it points) is taken away first, never written through."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)


def commit(files: list, root: pathlib.Path) -> None:
    """All of `files` [(path, bytes), ...] or none of them: each is written beside its place first, and only when
    every one is on disk are they moved in, in the order given. A place outside `root` on the disk is refused
    before anything is written."""
    for path, _body in files:
        if not lands_in(path, root):
            raise Fault(f"{path} would be written outside {root} (links and '..' followed): nothing written")
    staged = []
    try:
        for path, body in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            staged.append((tmp, path))
            write_new(tmp, body)
        for tmp, path in staged:
            os.replace(tmp, path)
    finally:
        for tmp, _path in staged:                   # after a fault half way: nothing is left beside the files
            if tmp.is_file():
                tmp.unlink()


def named(entry) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("n"), str) and bool(entry["n"])


def drawn(ft, geo: dict) -> tuple[set, int]:
    """(the spells on the trees the page can draw, how many specs have such a tree). A tree is drawn for a talent
    spec: one whose tree holds its hero-tree selector (fetch_traits.playable). The snapshot also holds trees no
    spec plays (on 2026-12-21 an old Warrior tree and a user-interface test tree, with 51 spells live's cache has
    never had a name for): their spells are not asked for."""
    specs = ft.playable(geo)
    trees = {str(geo["specs"][s]) for s in specs}
    nodes = {int(n) for t in trees for n in (geo["trees"].get(t) or {}).get("nodes", {})}
    spells = {int(e[2]) for e in geo["entries"].values()
              if isinstance(e, list) and len(e) > 2 and e[2] and int(e[0]) in nodes}
    return spells, len(specs)


def usable(ft, geo) -> bool:
    """A geometry file that says which build it was read at and that trees can be drawn from. Anything else (no
    file, a torn one, one whose parts are not what a snapshot's are) is read as no geometry, and the tables are
    asked: a file this script could not use would otherwise stand until somebody removed it by hand."""
    try:
        drawn(ft, geo)
        return (isinstance(geo["build"], str) and bool(geo["build"]) and bool(geo["trees"])
                and isinstance(geo["entries"], dict))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False


def icons_wanted(fn, cache: dict, spells: set) -> list[str]:
    """The icon names the cache holds for `spells`, in the alphabet a file in icons/ can have."""
    out = set()
    for s in spells:
        entry = cache.get(str(s))
        ic = entry.get("ic") if isinstance(entry, dict) else None
        if isinstance(ic, str) and fn.ICON_NAME_RE.fullmatch(ic):
            out.add(ic)
    return sorted(out)


def is_icon(raw) -> bool:
    """A whole JPEG of an icon's size: zamimg's are about 1 KB, and an error page or a cut answer is neither."""
    return (isinstance(raw, bytes) and raw.startswith(JPEG_HEAD) and raw.endswith(JPEG_TAIL)
            and len(raw) < ICON_MAX_BYTES)


def cache_bytes(cache: dict) -> bytes:
    """The spell cache in the form fetch_names.save_cache writes one: by spell id, one entry a line. A key that is
    not a number (live's cache has none: save_cache could not sort one) goes last instead of stopping the run."""
    order = sorted(cache, key=lambda k: (0, int(k), "") if str(k).isdigit() else (1, 0, str(k)))
    return (json.dumps({k: cache[k] for k in order}, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def at_env(url: str, env: int) -> str:
    """fetch_traits' tooltip address asking wowhead's data environment `env`, whatever query the address had, so
    that making the module the test realm's twice in one process asks the same address."""
    u = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in ("dataEnv", "locale")]
    return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(q + [("dataEnv", env), ("locale", 0)])))


def utc_seconds(text):
    """The seconds of a time written in the health file's form, or None when it is not one."""
    try:
        return calendar.timegm(time.strptime(str(text), UTC))
    except (ValueError, OverflowError):
        return None


def last_refusal(S, product: str):
    """(build, when) of the refused snapshot the previous run's health file remembers for `product`, or None."""
    try:
        lines = health_file(S).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None
    prev = dict(ln[len("ptr.traits."):].split("=", 1) for ln in lines if ln.startswith("ptr.traits.") and "=" in ln)
    if prev.get("product") != product or prev.get("refused", "none") == "none":
        return None
    return prev["refused"], prev.get("refused_at", "none")


def refresh(S, sw: dict, t0: float, seconds: float, facts: dict) -> None:
    product = sw["product"]
    facts["refused"] = last_refusal(S, product)     # carried as it is unless this run settles it
    ft, fn, live, n_moved = load_fetchers(S, product)
    facts.update(ft=ft, fn=fn, live=live)
    gate = facts["gate"] = fn.requests = Gate(fn.requests, t0 + seconds, fn.WAGO + "/")
    geo_file, spells_file = ft.TRAIT_GEOMETRY, ft.NAMES_SPELLS
    extras_until = t0 + EXTRAS_SHARE * seconds
    # Live's spell cache first, before anything is asked: it names all but a few of the three thousand spells on
    # the trees, and without it every one of them would be asked of wowhead.
    theirs = fn.load_json(live["spells"], None)
    if not isinstance(theirs, dict) or not theirs:
        raise Fault(f"live's spell cache ({live['spells'].relative_to(S.ROOT)}) cannot be read")

    # ---- which build, and whether the tables have to be read ---------------------------------------------------
    old = fn.load_json(geo_file, {})
    if not usable(ft, old):
        old = {}
    listed = ft.live_build()
    if not listed:
        raise Fault(f"the builds list names no build of {product!r}" if not gate.failed
                    else f"the builds list could not be read ({gate.failed[-1]})")
    facts["listed"] = listed
    reread = not old
    if old and old["build"] != listed:
        # The game does not go backwards: a list that names an older build than the one the trees were read at
        # has lost its newest row (fetch_traits.main, 2026-12-05). Only under the SAME product: the owner may
        # point the switch at another product, whose builds are numbered on their own.
        if old.get("product") == product and ft._ver(listed) < ft._ver(old["build"]):
            log(f"the builds list names {listed} for {product!r}, older than {old['build']} which the geometry "
                f"was read at: not believed, the geometry stays")
        else:
            reread = True
    geo = old
    if reread:
        held = facts["refused"]
        since = utc_seconds(held[1]) if held and held[0] == listed else None
        if since is not None and 0 <= time.time() - since < REFUSED_WAIT_S:
            raise Fault(f"the game tables at {listed} were not believed at {held[1]}; they are read again from "
                        f"{time.strftime(UTC, time.gmtime(since + REFUSED_WAIT_S))}")
        log(f"{product!r} is at {listed}; " + (f"the geometry was read at {old['build']}" if old else
                                               f"no readable geometry under {S.P.relative_to(S.ROOT)}")
            + f": reading the tables ({n_moved} paths of the fetchers moved under {S.P.relative_to(S.ROOT)})")
        gate.build = listed
        fresh = ft.fetch_geometry(listed)
        if gate.refused:
            raise Fault(f"a game table was asked at another build than {listed} ({gate.refused[0]})")
        if fresh is None:
            raise Fault(f"the game tables at {listed} could not be read "
                        f"({gate.failed[-1] if gate.failed else 'a table failed'})")
        # fetch_traits' own rule, held against the snapshot this one replaces. With none under the root, live's
        # (read only) is the yardstick, by the rule's floor alone: a build whose tables are only half published must
        # not stand as the test realm's trees until the product's next build, but live's trees are another
        # product's, and a spec the test build gives a third hero tree, or none, may be the patch itself
        ref = old
        if not ref:
            theirs_geo = fn.load_json(live["geometry"], {})
            if usable(ft, theirs_geo):
                ref = {"trees": theirs_geo["trees"], "entries": theirs_geo["entries"]}
                other = sorted(ft.playable(theirs_geo) - ft.playable(fresh), key=int)
                if other:
                    log(f"{len(other)} specs live plays have no two-tree hero selector at {listed} "
                        f"({', '.join(other[:6])}): their trees are taken as the test build has them")
        why = ft.plausible(fresh, ref)
        if why:
            facts["refused"] = (listed, time.strftime(UTC, time.gmtime()))
            raise Fault(f"the game tables at {listed} are not believed: {why}")
        geo = dict(fresh, product=product)
    else:
        log(f"{product!r} is at {listed}; the geometry on disk was read at {geo['build']}: no table is asked")
    gate.lenient = True

    # ---- the spell cache: live's entries, and the test realm's own for what live does not name -----------------
    spells, _n_specs = drawn(ft, geo)
    mine = fn.load_json(spells_file, {})
    cache = dict(theirs)
    for k, v in (mine if isinstance(mine, dict) else {}).items():
        if str(k).isdigit() and named(v) and not named(cache.get(k)):
            cache[k] = v                            # asked by an earlier run; live's entry stands where it has one
    ask = sorted(s for s in spells if not named(cache.get(str(s))))
    env = WOWHEAD_ENV.get(sw["wowhead"])
    asked = 0
    if ask and env is None:
        log(f"{len(ask)} spells of the test realm's trees have no name, and the switch names no wowhead test "
            f"environment this script knows ({sw['wowhead']!r}; known: {', '.join(sorted(WOWHEAD_ENV))}): not asked")
    elif ask:
        ft.NETHER_SPELL = at_env(ft.NETHER_SPELL, env)
        for sid in ask:
            if asked >= ASK_MAX:
                log(f"{len(ask) - asked} spell names are left for the next runs (at most {ASK_MAX} a run)")
                break
            if time.monotonic() >= extras_until:
                log(f"{len(ask) - asked} spell names are left for the next run (the time box)")
                break
            asked += 1
            res = ft.fetch_spell(sid)
            if res is not fn._FAILED and res[0]:
                cache[str(sid)] = {"n": res[0], "ic": res[1]}

    # ---- the images live's icon stores do not hold ------------------------------------------------------------
    stores = (*live["icons"], S.ICONS_DIR)
    images: dict[str, bytes] = {}
    tried = 0
    for ic in icons_wanted(fn, cache, spells):
        if any((d / f"{ic}.jpg").is_file() for d in stores):
            continue
        if tried >= ASK_MAX:
            log(f"icon images are left for the next runs (at most {ASK_MAX} a run)")
            break
        if time.monotonic() >= extras_until:
            log("icon images are left for the next run (the time box)")
            break
        tried += 1
        raw = fn._get_raw(fn.ZAM_ICON.format(icon=ic))
        if raw is fn._FAILED:
            continue
        if not is_icon(raw):
            log(f"icon {ic}: the answer is not a JPEG under {ICON_MAX_BYTES // 1024} KB "
                f"({len(raw)} bytes); not kept")
            continue
        images[ic] = raw

    # ---- write: the icons, the spell cache, and the geometry last ---------------------------------------------
    files = [(S.ICONS_DIR / f"{ic}.jpg", raw) for ic, raw in sorted(images.items())]
    body = cache_bytes(cache)
    if not (spells_file.is_file() and spells_file.read_bytes() == body):
        files.append((spells_file, body))
    if reread:
        files.append((geo_file, (json.dumps(geo, ensure_ascii=False, sort_keys=True, indent=1)
                                 + "\n").encode("utf-8")))
    commit(files, S.P)
    facts.update(reread=int(reread), icons_fetched=len(images), refused=None)
    log(f"geometry at {geo['build']}" + (" (read by this run)" if reread else "") + f"; {asked} spell names asked "
        f"of wowhead's {sw['wowhead'] or 'unnamed'} environment; {len(images)} icon images fetched; "
        f"{len(files)} files written")


def standing(S, facts: dict) -> dict:
    """What the builder will find under P now, read back from the files, whatever this run did."""
    ft, fn, live = facts.get("ft"), facts.get("fn"), facts.get("live")
    out = dict.fromkeys(("build", "trees", "nodes", "entries", "specs", "spells_named", "spells_unnamed",
                         "icons_missing"), "unknown")
    if ft is None or fn is None:        # the fetchers could not be loaded, so their paths are not the moved ones
        return out
    geo = fn.load_json(ft.TRAIT_GEOMETRY, {})
    if not usable(ft, geo):
        return dict.fromkeys(out, 0) | {"build": "none"}
    cache = fn.load_json(ft.NAMES_SPELLS, {})
    cache = cache if isinstance(cache, dict) else {}
    spells, n_specs = drawn(ft, geo)
    n_named = sum(1 for s in spells if named(cache.get(str(s))))
    stores = (*live["icons"], S.ICONS_DIR)
    missing = [ic for ic in icons_wanted(fn, cache, spells) if not any((d / f"{ic}.jpg").is_file() for d in stores)]
    return {"build": geo["build"], "trees": len(geo["trees"]),
            "nodes": sum(len(t.get("nodes", {})) for t in geo["trees"].values()), "entries": len(geo["entries"]),
            "specs": n_specs, "spells_named": n_named, "spells_unnamed": len(spells) - n_named,
            "icons_missing": len(missing)}


def write_health(S, sw: dict, facts: dict, seconds: float) -> None:
    gate, now = facts.get("gate"), standing(S, facts)
    refused = facts.get("refused") or ("none", "none")
    lines = {"at": time.strftime(UTC, time.gmtime()), "product": sw["product"],
             "build": now["build"], "listed": facts.get("listed", "unknown"),
             "trees": now["trees"], "nodes": now["nodes"], "entries": now["entries"], "specs": now["specs"],
             "spells_named": now["spells_named"], "spells_unnamed": now["spells_unnamed"],
             "icons_fetched": facts["icons_fetched"], "icons_missing": now["icons_missing"],
             "requests": gate.requests if gate else 0, "bytes": gate.bytes if gate else 0,
             "seconds": f"{seconds:.1f}", "reread": facts["reread"], "refused": refused[0],
             "refused_at": refused[1], "fault": facts["fault"]}
    body = "".join(f"ptr.traits.{k}={v}\n" for k, v in lines.items()).encode("utf-8")
    commit([(health_file(S), body)], S.P)
    log(" | ".join(f"{k} {lines[k]}" for k in ("build", "trees", "nodes", "specs", "spells_named", "spells_unnamed",
                                               "icons_fetched", "icons_missing", "requests", "bytes", "seconds",
                                               "reread", "fault")))


def time_box(text: str) -> float:
    """--seconds: a number of seconds. Not a number, or an endless one, would leave the run without a time box."""
    v = float(text)
    if not math.isfinite(v):
        raise ValueError(text)
    return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seconds", type=time_box, default=BOX_S,
                    help="the time box of the whole run, checked before every request (default %(default)s)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:                         # argparse has said what is wrong; the run is not failed for it
        if e.code in (0, None):
            return 0                                # --help
        print(f"::warning::test realm: its talent trees were not refreshed (the arguments "
              f"{' '.join(sys.argv[1:] if argv is None else argv)!r} cannot be read); the previous files stay",
              flush=True)
        return 0
    t0 = time.monotonic()
    facts = {"fault": "none", "reread": 0, "icons_fetched": 0}
    run = {"S": None, "sw": None, "said": False, "health": False}
    previous = {}                                   # the handlers the process had, given back at the end

    def warn(text: str) -> None:
        """The run's one warning line. Said once, whatever comes after; a stop signal waits until it is out."""
        if run["said"]:
            return
        mask = getattr(signal, "pthread_sigmask", None)
        held = mask(signal.SIG_BLOCK, STOP_SIGNALS) if mask else None
        try:
            run["said"] = True
            print(f"::warning::test realm: {' '.join(text.split())}", flush=True)
        finally:
            if mask:
                mask(signal.SIG_SETMASK, held)

    def requests_made() -> int:
        gate = facts.get("gate")
        return gate.requests if gate else 0

    def health() -> None:
        """The health file, once, and only for a run that had a product to ask for."""
        S, sw = run["S"], run["sw"]
        if run["health"] or S is None or sw is None or not (sw["enabled"] and sw["product"]):
            return
        run["health"] = True
        try:
            write_health(S, sw, facts, time.monotonic() - t0)
        except (Exception, Stopped) as e:           # noqa: BLE001 -- said in the log, and warned only if nothing was
            why = f"stopped by {e}" if isinstance(e, Stopped) else f"{type(e).__name__}: {e}"
            log(f"the health file could not be written ({why})")
            warn(f"the talent trees' health file could not be written ({why[:200]})")

    try:
        try:
            try:
                try:
                    for sig in STOP_SIGNALS:
                        previous[sig] = signal.signal(sig, _stop)
                except ValueError:                  # not the main thread: the step's clock then kills outright
                    pass
                import ptr_source as S
                run["S"] = S
                sw = run["sw"] = S.read_switch(log=log)
                if not sw["enabled"] or not sw["product"]:
                    log("the test realm is off" if not sw["enabled"] else
                        f"the switch names no game-data product ({S.SWITCH_FILE.name}): nothing asked, nothing "
                        f"written")
                    return 0
                refresh(S, sw, t0, args.seconds, facts)
            except (Exception, SystemExit, TimeBox, Stopped) as e:  # noqa: BLE001 -- the hourly run is never failed
                if isinstance(e, TimeBox):
                    why = f"the time box of {args.seconds:g} s ran out after {requests_made()} requests, {e}"
                elif isinstance(e, Stopped):
                    why = f"stopped by {e} after {requests_made()} requests"
                elif isinstance(e, Fault):
                    why = str(e)
                else:
                    traceback.print_exc()
                    why = f"{type(e).__name__}: {e}"
                facts["fault"] = " ".join(why.split())[:300]
                warn(f"its talent trees were not refreshed ({facts['fault']}); the previous files stay")
            health()
        except Stopped as e:    # the first stop signal, come between the steps above; none can come after it
            if facts["fault"] == "none":
                facts["fault"] = f"stopped by {e} after {requests_made()} requests"
            warn(f"the talent trees' run was stopped by {e} after {requests_made()} requests; the files of its last "
                 f"whole run stand")
            health()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
