#!/usr/bin/env python3
"""The test realm's collector (scripts/fetch_ptr.py), run for real against a fake Warcraft Logs.

The collector, the real client (scripts/wcl_client.py) and the live collector's own request and parser run as
they do in the workflow; only the network is replaced (scripts/ptr_fake_wcl.py puts a fake in the place of the
client's HTTP session and keeps every request it saw). Every case works in a temporary tree: the paths of
scripts/ptr_source.py are pointed at it, the way scripts/build_ptr.py points the builder's.

What is held:
  the sweep     the listing walk (pages across requests, the time bounds in the request, a null page is an
                error for the zone and never the end of the list); a report that has grown is read again
                exactly once and an unchanged one never; what a completed key is; other encounters counted and
                not kept; newest first; a report that is gone
  the fetch     duplicate uploads collapsed BEFORE a point is spent (a clock to the millisecond chains uploads
                15 minutes apart: the first read's four real pairs), over every run on the list so the
                window's edge cannot split a run, and which copy stands (one whose answer came and did not
                parse stands: the first read's Iron Docks pair); a key whose fight list shows no fight is
                marked without a request; newest first; the record handed to the live collector's request;
                every answer of a request in the raw journal before one is parsed, and a run's rows on disk
                before its marker; the FAILED rules, whatever the parser raises; a fault in the parser marks
                its runs and costs no second request, in that hour, after it is mended, or after a lost cache;
                a kill between the answer and the marker; a name UTF-8 cannot hold stops no write
  a request     the runs of a request that failed whole are asked alone at once, with the Folio and then
  that fails    without; a run that fails every way is asked last from the next hour on, alone, and no longer
  whole         holds the others, and once a day after six tries, as is one answered without its table; a
                run that answers only without the Folio is journaled without it; an outage ends the hour after
                two runs and gives no run a try; a burst of 5xx a few seconds long is waited out; a request
                too heavy as a whole halves the batch; the number of requests in each case
  the hour      the reserve (never at spent + reservation + reserve, never blind; the switch's own figure down
                to nothing, 5,500 when it names none), the clock and the period it follows (the governor's
                deadline is the hour's), a late start, a client that stops instead of waiting, a stop signal
                (nothing is sent after it, not even a failed request's second try), the switch turned off,
                exit status 0 whatever is raised
  the export    the timer from the ratings and every verdict rule; the CSV's columns against the committed live
                CSV; the collapse of duplicate uploads; the region; the health keys; the names
  retention     rows leave 24 days before the newest run found while runs and reports stay 60 and a marker
                never leaves (the markers file is only ever appended to); a run outside the window is never
                asked
  the seed      six files written every run, identical bytes for identical content, rewritten only when
                content changed; cut between any two of its files it holds no marker without its rows and no
                report read without its runs; restored only when the state is absent and never over a file
                that exists; the restored names are what the next export starts from; a state older than the
                seed takes the seed's markers it lacks; the first read's raw journal is restored, never written
  ISOLATION     the collector run as a process in a copy of the tree that holds the live journals: no file
                outside data/processed/ptr and data/ptr changes or appears; and this test changes no byte of
                the tree it runs from
"""
import contextlib
import gzip
import hashlib
import io
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ["WCL_TOKEN"] = "fake"
for _k in ("GITHUB_OUTPUT", "JOB_START", "PERIOD_MIN", "FOLIO", "WCL_MAX_SLEEP_S", "WCL_QUOTA_FRACTION",
           "WCL_BUDGET_MARGIN"):
    os.environ.pop(_k, None)

import wcl_client as W          # noqa: E402
import ptr_source as src        # noqa: E402
import retention                # noqa: E402
import fetch_data as fd         # noqa: E402
import fetch_ptr as P           # noqa: E402
import ptr_fake_wcl as F        # noqa: E402

_real_sleep = time.sleep
W.time.sleep = lambda s: None           # the client's back-offs: not waited for
REAL_NOW = P.now
DAY = 86_400_000
NOW = int(time.time() * 1000)
CEILING = 18000.0 * W.quota_fraction()
T_START = time.time()

fails = 0


def check(cond, msg):
    global fails
    if not cond:
        fails += 1
        print(f"FAIL: {msg}")
    return bool(cond)


# ---------------------------------------------------------------------------------------------------------
# the harness
# ---------------------------------------------------------------------------------------------------------

REAL_PATHS = {n: getattr(src, n) for n in dir(src) if isinstance(getattr(src, n), pathlib.Path)}
REAL_SEED = src.SEED_FILES


def tree_state() -> dict:
    """{path: sha256} of every file of the test realm in the tree this test runs from: the committed seed
    (data/ptr), the cache's root (data/processed/ptr) and the switch. The test must leave every byte as it was:
    a seed it wrote into would be committed with the next push, and restored after a lost cache."""
    out = {}
    for base in (REAL_PATHS["SEED_DIR"], REAL_PATHS["P"], REAL_PATHS["SWITCH_FILE"]):
        for p in ([base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []):
            if p.is_file():
                out[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


PTR_BEFORE = tree_state()


def point_at(root: pathlib.Path) -> None:
    """Every path of ptr_source under another root."""
    for name, path in REAL_PATHS.items():
        setattr(src, name, root / path.relative_to(REAL_PATHS["ROOT"]))
    src.SEED_FILES = tuple((n, root / p.relative_to(REAL_PATHS["ROOT"])) for n, p in REAL_SEED)


def switch(**over) -> dict:
    doc = {"enabled": True, "label": "Test Season (PTR)", "zones": [64, 66],
           "encounters": {str(k): v for k, v in F.ENCOUNTERS.items()}, "minutes": 8, "reserve": 5500,
           "folio": True, "region": "PTR"}
    doc.update(over)
    return doc


class Tree:
    """A temporary root with the switch in it."""

    def __init__(self, sw=None):
        self._dir = tempfile.TemporaryDirectory(prefix="ptr_test_")
        self.root = pathlib.Path(self._dir.name)
        point_at(self.root)
        self.set_switch(switch() if sw is None else sw)

    def set_switch(self, doc) -> None:
        point_at(self.root)
        src.SWITCH_FILE.parent.mkdir(parents=True, exist_ok=True)
        if doc is None:
            src.SWITCH_FILE.unlink(missing_ok=True)
        else:
            src.SWITCH_FILE.write_text(json.dumps(doc), encoding="utf-8")

    def health(self) -> dict:
        point_at(self.root)
        out = {}
        for line in src.FETCH_HEALTH.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            out[k] = v
        return out

    def done(self) -> dict:
        point_at(self.root)
        return P.load_done()

    def runs(self) -> dict:
        point_at(self.root)
        return P.load_runs()

    def reports(self) -> dict:
        point_at(self.root)
        return P.load_reports()

    def rows(self, path=None) -> list:
        point_at(self.root)
        return list(P.read_jsonl(src.PLAYERS_FILE if path is None else path))

    def tries(self):
        """state/tries.json as it is on disk; None when the file is not there."""
        point_at(self.root)
        path = src.STATE_DIR / "tries.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def csv(self):
        import pandas as pd
        point_at(self.root)
        return pd.read_csv(src.CSV_FILE, keep_default_na=False)

    def close(self) -> None:
        self._dir.cleanup()


class Clock:
    """A clock a test moves. It only ever runs ahead of the real one."""

    def __init__(self):
        self.t = time.time()

    def now(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def hour(tree: Tree, fake, argv=(), clock=None, env=None):
    """One run of the collector in the tree, against the fake. (exit status, everything it printed)."""
    point_at(tree.root)
    W.QUOTA = W._Quota()
    undo = F.install(fake)
    env = env or {}
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    P.now = clock.now if clock else REAL_NOW
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = P.main(list(argv))
    finally:
        undo()
        P.now = REAL_NOW
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return rc, buf.getvalue()


def a_run(seed, enc=63062, level=15, under=0.1, **kw) -> dict:
    """A completed key `under` of its timer under it (negative: over), rated as the game rates it."""
    return F.make_run(seed, enc, level, int(F.PARS[enc] * (1.0 - under) * 1000) + seed % 7, **kw)


def rep(code, zone=64, age_d=1.0, runs=(), region="US", extra=(), now_ms=None, start_ms=None) -> dict:
    """A report that started age_d days ago: one completed key per run, one after the other, then `extra`
    (functions (fight id, relative start) -> fight)."""
    start = start_ms if start_ms is not None else (NOW if now_ms is None else now_ms) - int(age_d * DAY)
    fights, t = [], 60_000
    for r in runs:
        fights.append(F.key_fight(len(fights) + 1, r, t))
        t += r["fight_ms"] + 300_000
    for make in extra:
        f = make(len(fights) + 1, t)
        fights.append(f)
        t = f["endTime"] + 300_000
    return F.report(code, zone, start, fights, region)


def world(*reports) -> dict:
    return {r["code"]: r for r in reports}


def kinds(fake) -> dict:
    out = {}
    for r in fake.requests:
        out[r["kind"]] = out.get(r["kind"], 0) + 1
    return out


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quiet(fn, *a, **k):
    """A function of the collector called directly, its log lines kept off this test's output."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


# ---------------------------------------------------------------------------------------------------------
# 1. the listing walk
# ---------------------------------------------------------------------------------------------------------

t = Tree()
many = [rep(F.code_of(i, 1), 64, 0.05 + (i * 37 % 520) * 0.038, extra=[lambda fid, rel: F.wipe(fid, 63062, 15, rel, 200_000)])
        for i in range(520)]
too_old = rep("TooOld0000000001", 64, 25.0, runs=[a_run(1)])
chamber = [rep(F.code_of(i, 2), 66, 1.0 + i, extra=[lambda fid, rel: F.plain_fight(fid, 53728, rel, 90_000)])
           for i in range(3)]
fake = F.FakeWCL(world(*many, too_old, *chamber))
rc, out = hour(t, fake)
lists64 = [r for r in fake.of("list") if r["aliases"][0][0] == 64]
check(rc == 0, "listing: exit status 0")
check([[a[1] for a in r["aliases"]] for r in lists64] == [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]],
      f"listing: 520 reports are pages 1..5 then 6..10, five to a request: {[[a[1] for a in r['aliases']] for r in lists64]}")
bounds = {(a[2], a[3]) for r in fake.of("list") for a in r["aliases"]}
check(all(hi - lo == 24 * DAY and abs(hi - NOW) < 120_000 for lo, hi in bounds),
      f"listing: every page is asked with startTime = endTime - 24 days and endTime = now: {sorted(bounds)[:2]}")
check(all(a[4] == 100 for r in fake.of("list") for a in r["aliases"]), "listing: 100 reports a page")
reps = t.reports()
check(len(reps) == 523 and "TooOld0000000001" not in reps,
      f"listing: the 520 + 3 reports inside the bounds are kept, the one that started 25 days ago is not: {len(reps)}")
read_codes = fake.asked("fights")
check(len(read_codes) == 523 == len(set(read_codes)), f"listing: every listed report's fight list is read once: {len(read_codes)}")
check(all(len(r["aliases"]) <= 15 for r in fake.of("fights")) and len(fake.of("fights")[0]["aliases"]) == 15,
      "listing: fifteen fight lists to a request")
z64 = [c for c in read_codes if reps[c]["zone"] == 64]
check(z64 == sorted(z64, key=lambda c: (-reps[c]["start"], c)), "sweep: fight lists are read newest report first")
check(read_codes.index(z64[-1]) < read_codes.index(next(c for c in read_codes if reps[c]["zone"] == 66)),
      "sweep: the first zone of the switch is swept before the second")
h = t.health()
check(h["reports.listed"] == "523" and h["reports.read"] == "523" and h["stopped"] == "done" and "listing.incomplete" not in h,
      f"listing: health says 523 listed, 523 read, done: {h}")
print(f"listing   : 520 reports of a zone in {len(lists64)} requests of five pages, bounded to 24 days; "
      f"{len(fake.of('fights'))} fight-list requests of fifteen, newest first")
t.close()

# a null page is an error for that zone this hour, never the end of the list
t = Tree()
z64 = [rep(F.code_of(i, 3), 64, 0.1 + i * 0.07, extra=[lambda fid, rel: F.wipe(fid, 63062, 15, rel, 200_000)])
       for i in range(230)]
w = world(*z64, *chamber)
fake = F.FakeWCL(w)
fake.null_pages = {(64, 2)}
rc, out = hour(t, fake)
h = t.health()
page1 = {r["code"] for r in fake.listing(64, 0, NOW + DAY)[:100]}
got = {c for c, r in t.reports().items() if r["zone"] == 64}
check(got == page1, f"null page: what came before it is kept, nothing after it is invented: {len(got)} of 100")
check(h.get("listing.incomplete") == "64", f"null page: the zone's list is reported incomplete: {h.get('listing.incomplete')}")
check(len([r for r in fake.of("list") if r["aliases"][0][0] == 64]) == 1 and
      len([r for r in fake.of("list") if r["aliases"][0][0] == 66]) == 1,
      "null page: the walk of that zone stops there; the other zone is still listed")
check(set(fake.asked("fights")) == page1 | {r["code"] for r in chamber}, "null page: the reports that did come are read")
check("incomplete" in out, "null page: the log says the list is incomplete")
fake2 = F.FakeWCL(w)
rc, out = hour(t, fake2)
h = t.health()
check(len({c for c, r in t.reports().items() if r["zone"] == 64}) == 230 and "listing.incomplete" not in h,
      "null page: the next hour lists the whole zone")
check(set(fake2.asked("fights")) == {r["code"] for r in z64} - page1 and len(fake2.asked("fights")) == 130,
      f"null page: the next hour reads the 130 reports it had not, and not the 100 again: {len(fake2.asked('fights'))}")
print("null page : an error for that zone this hour (100 of 230 kept and read, reported incomplete); the rest the next hour")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 2. a report that has grown is read again exactly once; an unchanged one never
# ---------------------------------------------------------------------------------------------------------

t = Tree()
ra, rb = rep("GrowA00000000001", 64, 0.5, runs=[a_run(11)]), rep("SameB00000000001", 64, 0.6, runs=[a_run(12)])
w = world(ra, rb)
f1 = F.FakeWCL(w)
hour(t, f1)
check(sorted(f1.asked("fights")) == ["GrowA00000000001", "SameB00000000001"], "grown: the first hour reads both reports")
f2 = F.FakeWCL(w)
hour(t, f2)
check(f2.asked("fights") == [] and f2.asked("summary") == [], f"grown: an unchanged report is not read again: {kinds(f2)}")
extra_run = a_run(13, enc=162811)
ra["fights"].append(F.key_fight(2, extra_run, ra["fights"][-1]["endTime"] + 400_000))
listed_end = ra["endTime"] = ra["startTime"] + ra["fights"][-1]["endTime"] + 30_000
f3 = F.FakeWCL(w)
rc, out = hour(t, f3)
check(f3.asked("fights") == ["GrowA00000000001"], f"grown: a report whose listing shows a later end is read again, alone: {f3.asked('fights')}")
check(f3.asked("summary") == [("GrowA00000000001", 2)], f"grown: only its new key is asked for: {f3.asked('summary')}")
check(t.health()["reports.grown"] == "1" and t.reports()["GrowA00000000001"]["read_end"] == listed_end,
      "grown: counted, and read_end is the end the LISTING gave")
f4 = F.FakeWCL(w)
hour(t, f4)
check(f4.asked("fights") == [] and f4.asked("summary") == [], "grown: read again exactly once")
check(len(t.runs()) == 3 and len(t.rows()) == 15, f"grown: three runs, fifteen rows: {len(t.runs())}, {len(t.rows())}")
print("grown     : read again once when its listed end moved (1 fight list, 1 new run); never while it did not")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 3. what a completed key is; other encounters; the run record
# ---------------------------------------------------------------------------------------------------------

t = Tree()
good = a_run(21, enc=162811, level=16, under=0.2)
no_clock = F.key_fight(0, a_run(22), 0)
r3 = rep("Rule000000000001", 64, 2.0, runs=[good], region="eu", extra=[
    lambda fid, rel: F.wipe(fid, 63062, 17, rel, 500_000),                                   # no kill
    lambda fid, rel: dict(F.key_fight(fid, a_run(26), rel), kill=False),                      # a clock, no kill
    lambda fid, rel: dict(no_clock, id=fid, startTime=rel, endTime=rel + 900_000, keystoneTime=None),  # no clock
    lambda fid, rel: F.plain_fight(fid, 53728, rel, 90_000),                                 # not a keystone
    lambda fid, rel: dict(F.key_fight(fid, a_run(23), rel), encounterID=12923),               # another encounter
    lambda fid, rel: dict(F.key_fight(fid, a_run(24), rel), encounterID=12923),
    lambda fid, rel: dict(F.key_fight(fid, a_run(25), rel), encounterID=61877)])
r3["region"] = "eu"
fake = F.FakeWCL(world(r3))
rc, out = hour(t, fake)
runs = t.runs()
check(list(runs) == ["Rule000000000001:1"], f"completed key: a key level, kill and a keystone time, on an encounter of the switch: {list(runs)}")
rec = runs["Rule000000000001:1"]
want = {"code": "Rule000000000001", "fid": 1, "enc": 162811, "dungeon": "Magisters' Terrace", "key_level": 16,
        "keystone_ms": good["keystone_ms"], "rating": good["rating"], "bonus": 0, "affixes": [10, 9, 147],
        "start_time": r3["startTime"] + 60_000, "end_time": r3["startTime"] + 60_000 + good["fight_ms"],
        "region": "EU", "zone": 64}
check(rec == want and list(rec) == list(want), f"run record: its keys, their order and their values: {rec}")
h = t.health()
check(h["other_encounters"] == "12923:2|61877:1", f"other encounters: counted per id in the health lines: {h['other_encounters']}")
check(fake.asked("summary") == [("Rule000000000001", 1)], "other encounters: never asked for a Summary")
check(t.reports()["Rule000000000001"].get("other") == {"12923": 2, "61877": 1} and t.reports()["Rule000000000001"]["keys"] == 1,
      "other encounters: kept on the report, with its count of completed keys")
# the switch comes to name that encounter: the report is read again, its keys kept
t.set_switch(switch(encounters={**{str(k): v for k, v in F.ENCOUNTERS.items()}, "12923": "Voidscar Arena"}))
fake2 = F.FakeWCL(world(r3))
hour(t, fake2)
check(fake2.asked("fights") == ["Rule000000000001"] and sorted(fake2.asked("summary")) == [("Rule000000000001", 6), ("Rule000000000001", 7)],
      f"switch gains an encounter: the report that held it is read again and its keys fetched: {fake2.asked('fights')} {fake2.asked('summary')}")
check(t.health()["other_encounters"] == "61877:1", "switch gains an encounter: only the other one is still counted")
print("keys      : 1 of 8 fights is a completed key of the season; 3 on other encounters counted per id, not kept; "
      "read again once the switch names one")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 4. duplicate uploads: collapsed before a point is spent, and which copy stands
# ---------------------------------------------------------------------------------------------------------

t = Tree()
x = a_run(31)
st = NOW - 2 * DAY
w = world(rep("DupA000000000001", 64, start_ms=st, runs=[x], region="US"),
          rep("DupB000000000001", 64, start_ms=st + 2_000, runs=[x], region="EU"),          # 2 s apart
          rep("DupC000000000001", 64, start_ms=st + 200_000, runs=[x], region="CN"),        # 200 s apart: two log clocks
          rep("DupD000000000001", 64, start_ms=st + 1_200_000, runs=[x], region="TW"))      # 1,000 s after the last
fake = F.FakeWCL(w)
rc, out = hour(t, fake)
h = t.health()
check(x["keystone_ms"] % 1000 and sorted(fake.asked("summary")) == [("DupA000000000001", 1), ("DupD000000000001", 1)],
      f"duplicates: with a clock to the millisecond the uploads 2 s and 200 s later are never asked for (the uploaders' log clocks "
      f"differ by up to 302 s for one run); one 1,000 s after the last of them, past 15 minutes, is another run until the roster "
      f"is seen: {fake.asked('summary')}")
check((h["runs.found"], h["runs.distinct"], h["runs.fetched"]) == ("4", "2", "2"), f"duplicates: 4 found, 2 distinct, 2 fetched: {h}")
df = t.csv()
check(len(df) == 5 and set(df["report_code"]) == {"DupA000000000001"} and h["runs.collapsed_at_export"] == "1" and h["runs.exported"] == "1",
      f"duplicates: the export collapses the far copy by dungeon / level / clock / roster and keeps the lowest code: {len(df)} rows")
check(len(t.rows()) == 10, "duplicates: both fetched copies stay in the journal; the export counts the run once")
t.close()

# a clock in whole seconds is no run's identity (two runs can share one): the live collector's rule, 120 s
t = Tree()
xs = F.make_run(32, 63062, 15, 1_800_000)
fake = F.FakeWCL(world(rep("SecA000000000001", 64, start_ms=st, runs=[xs]), rep("SecB000000000001", 64, start_ms=st + 2_000, runs=[xs]),
                       rep("SecC000000000001", 64, start_ms=st + 200_000, runs=[xs])))
hour(t, fake)
check(sorted(fake.asked("summary")) == [("SecA000000000001", 1), ("SecC000000000001", 1)],
      f"duplicates: a clock in whole seconds keeps the live rule: 2 s apart collapsed, 200 s apart two runs: {fake.asked('summary')}")
t.close()

# THE FIRST READ'S OWN CASES (scripts/fixtures/ptr_fights.json, first_read: the run list and markers of 2026-12-21)
fxr = json.loads((ROOT / "scripts" / "fixtures" / "ptr_fights.json").read_text(encoding="utf-8"))["first_read"]


def key_of(r) -> str:
    return f"{r['code']}:{r['fid']}"


# four runs that read fetched twice, their uploads 132 to 302 s apart: with the first upload journaled, no other is a run
alone_ok, spread = [], []
for c in fxr["far_pairs"]:
    runs_c = {key_of(r): r for r in c["runs"]}
    first = min(runs_c, key=lambda k: (runs_c[k]["start_time"], k))
    spread.append((max(r["start_time"] for r in c["runs"]) - runs_c[first]["start_time"]) / 1000)
    alone_ok.append(P.distinct(runs_c, {first: ("OK", "")}, set())[0] == [first])
check(alone_ok == [True] * 4 and 132 <= min(spread) and max(spread) < 302.5,
      f"the first read's four runs uploaded {min(spread):.0f} to {max(spread):.0f} s apart (the same clock to the millisecond, the same "
      f"players): with one upload journaled, no other upload of them is a run of its own: {alone_ok}")
# the Iron Docks +16 uploaded twice: the first asked and FAILED (its answer came, empty), the second never asked
fp = fxr["failed_pair"]
runs_f = {key_of(r): r for r in fp["runs"]}
done_f = {k: (v[0], v[1] if len(v) > 1 else "") for k, v in fp["markers"].items()}
gone_f = {k: ("FAILED", F.GONE) for k in done_f}
check(done_f == {"gz27qGKfcCXWwPML:4": ("FAILED", "ValueError: no damage data")}
      and P.distinct(runs_f, done_f, set(done_f))[0] == P.distinct(runs_f, done_f, set())[0] == ["gz27qGKfcCXWwPML:4"],
      f"the first read's Iron Docks pair: the copy whose answer came and did not parse stands for its run, its answer held or "
      f"not (after a lost cache): the other upload, the same log, is never asked: {P.distinct(runs_f, done_f, set())[0]}")
check(P.distinct(runs_f, gone_f, set())[0] == ["jWarfXdvpPxg8cKk:4"],
      "the same pair with the first copy's report gone: that copy pulled nothing and gives way to the other upload")

# a copy whose answer came and did not parse stands for its run: a second upload listed an hour later is not asked,
# neither while the answer is held nor after a lost cache
t = Tree()
bad_dup = a_run(33)
bad_dup["table"] = {"data": {k: v for k, v in F.make_table(bad_dup)["data"].items() if k != "damageDone"}}
w = world(rep("BadA000000000001", 64, start_ms=st, runs=[bad_dup]))
hour(t, F.FakeWCL(w))
w["BadB000000000001"] = rep("BadB000000000001", 64, start_ms=st + 1_000, runs=[bad_dup])
fake2 = F.FakeWCL(w)
hour(t, fake2)
t2 = Tree()
shutil.copytree(t.root / "data" / "ptr", t2.root / "data" / "ptr")         # the cache lost: the seed has the marker, not the answer
fake3 = F.FakeWCL(w)
hour(t2, fake3)
check(t.done().get("BadA000000000001:1") == ("FAILED", "ValueError: no damage data") and fake2.asked("fights") == ["BadB000000000001"]
      and fake2.asked("summary") == [] and fake3.asked("summary") == [] and t2.health()["runs.left"] == "0",
      f"duplicates: an upload whose answer did not parse stands for its run; the second upload is never asked, nor after a lost "
      f"cache: {fake2.asked('summary')} {fake3.asked('summary')}")
t.close()
t2.close()

# THE WINDOW'S EDGE between two uploads of one run: the older journaled, the younger 100 s later. A run 24 days on puts the cut
# 50 s after the older: the younger is still that run, and is not asked
t = Tree()
ck = Clock()
a_start = int(ck.t * 1000) - 2 * DAY + 60_000
xe = a_run(34)
we = world(rep("EdgA000000000001", 64, start_ms=a_start - 60_000, runs=[xe]), rep("EdgB000000000001", 64, start_ms=a_start + 40_000, runs=[xe]))
f1 = F.FakeWCL(we)
hour(t, f1, clock=ck)
ck.t = (a_start + 24 * DAY + 50_000) / 1000 + 3600
we["EdgC000000000001"] = rep("EdgC000000000001", 64, start_ms=a_start + 24 * DAY + 50_000 - 60_000, runs=[a_run(35)])
f2 = F.FakeWCL(we)
hour(t, f2, clock=ck)
h = t.health()
check(f1.asked("summary") == [("EdgA000000000001", 1)] and f2.asked("summary") == [("EdgC000000000001", 1)]
      and h["window.cut"] == retention.iso(a_start + 50_000) and (h["runs.found"], h["runs.distinct"], h["runs.left"]) == ("2", "1", "0"),
      f"duplicates: the cut 50 s after the journaled upload and 50 s before the other: the other is that run all the same and is "
      f"never asked: {f2.asked('summary')} {h.get('window.cut')} {h.get('runs.distinct')}")
t.close()

# A KEY WHOSE FIGHT LIST SHOWS NO FIGHT (the first read's four Iron Docks uploads, 3 to 9 ms against keystone clocks of half an
# hour): its table is empty, so it is marked FAILED without a request; a second upload of a run with a whole fight is the one asked
t = Tree()
shift_s = NOW - 6 * 3_600_000 - max(r["start_time"] for r in fxr["short"])
empty_table = {"data": {"totalTime": 3, "itemLevel": 0, "composition": [], "damageDone": [], "healingDone": [], "damageTaken": [],
                        "deathEvents": [], "playerDetails": {"tanks": [], "healers": [], "dps": []}}}
ws_short = {}
for r in fxr["short"]:
    run = F.make_run(36 + len(ws_short), r["enc"], r["key_level"], r["keystone_ms"], rating=r["rating"], fight_ms=r["end_time"] - r["start_time"])
    run["table"] = empty_table
    ws_short[r["code"]] = F.report(r["code"], r["zone"], r["start_time"] + shift_s - 60_000, [F.key_fight(r["fid"], run, 60_000)], r["region"])
fake = F.FakeWCL(ws_short)
hour(t, fake)
d1 = t.done()
fake2 = F.FakeWCL(ws_short)
hour(t, fake2)
d2 = t.done()
spans = sorted(r["end_time"] - r["start_time"] for r in fxr["short"])
check(spans == [3, 3, 6, 9] and fake.asked("summary") == fake2.asked("summary") == [] and len(d1) == 3 and len(d2) == 4
      and all(v[0] == "FAILED" and v[1].startswith("the fight list spans ") for v in d2.values()) and t.health()["runs.left"] == "0",
      f"short: the first read's four uploads whose fight spans {spans} ms are marked FAILED without a request (the two uploads of one "
      f"of them in two hours): {sorted(d2.items())[:2]}")
t.close()
t = Tree()
xw = a_run(37)
xw_short = dict(xw, fight_ms=5)
fake = F.FakeWCL(world(F.report("ShoA000000000001", 64, st, [F.key_fight(1, xw_short, 60_000)]),
                       F.report("WhoB000000000001", 64, st + 30_000, [F.key_fight(1, xw, 30_000)])))
hour(t, fake)
check(fake.asked("summary") == [("WhoB000000000001", 1)] and list(t.done()) == ["WhoB000000000001:1"],
      f"short: of two uploads of one run, the one whose fight list shows the whole fight is asked, and only it: {fake.asked('summary')}")
t.close()

t = Tree()
w = world(rep("DupZ000000000002", 64, start_ms=st, runs=[x]))
hour(t, F.FakeWCL(w))
w["DupA000000000002"] = rep("DupA000000000002", 64, start_ms=st + 1_000, runs=[x])
fake = F.FakeWCL(w)
hour(t, fake)
check(fake.asked("fights") == ["DupA000000000002"] and fake.asked("summary") == [],
      f"duplicates: a copy already journaled stands for the run, whatever its code: {fake.asked('summary')}")
t.close()

t = Tree()
w = world(rep("DupA000000000003", 64, start_ms=st, runs=[x]), rep("DupB000000000003", 64, start_ms=st + 1_000, runs=[x]))
fake = F.FakeWCL(w)
fake.on_answer = lambda req: fake.gone.update({"DupA000000000003": F.GONE}) if req["kind"] == "fights" else None
hour(t, fake)
check(fake.asked("summary") == [("DupA000000000003", 1)] and t.done().get("DupA000000000003:1", ("",))[0] == "FAILED",
      "duplicates: the first upload is asked and its report is gone: FAILED")
fake2 = F.FakeWCL(w)
fake2.gone = {"DupA000000000003": F.GONE}
hour(t, fake2)
check(fake2.asked("summary") == [("DupB000000000003", 1)] and t.done()["DupB000000000003:1"][0] == "OK" and t.health()["rows"] == "5",
      f"duplicates: a run whose first upload is gone is read from its second: {fake2.asked('summary')}")
print("duplicates: 4 uploads of one run cost 2 requests' aliases, then 1 run at the export; a journaled copy stands, and one "
      "whose answer did not parse; a gone copy gives way to the next; the window's edge splits no run; a key with no fight is "
      "not asked")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 5. newest first; the record handed to the live collector's request; the Folio's switch
# ---------------------------------------------------------------------------------------------------------

t = Tree()
twenty = [rep(F.code_of(i, 5), 64, 0.3 + (i * 7 % 20) * 0.9, runs=[a_run(40 + i)]) for i in range(20)]
fake = F.FakeWCL(world(*twenty))
seen_batches, seen_cost = [], []
real_bq, real_query = fd.batch_query, W.WCLClient.query


def spy_bq(batch, lists=None):
    seen_batches.append(([dict(f) for f in batch], lists))
    return real_bq(batch, lists=lists)


def spy_query(self, gql, variables=None, est_cost=15.0, fail_after=None):
    seen_cost.append((gql, est_cost, fail_after, W.QUOTA.spent, W.QUOTA.observed))
    return real_query(self, gql, variables=variables, est_cost=est_cost, fail_after=fail_after)


fd.batch_query, W.WCLClient.query = spy_bq, spy_query
try:
    rc, out = hour(t, fake)
finally:
    fd.batch_query, W.WCLClient.query = real_bq, real_query
runs = t.runs()
order = fake.asked("summary")
check(order == sorted(order, key=lambda cf: (-runs[f"{cf[0]}:{cf[1]}"]["start_time"], f"{cf[0]}:{cf[1]}")) and len(order) == 20,
      "newest first: the runs are asked for in the order of their start, newest first")
check([len(r["aliases"]) for r in fake.of("summary")] == [8, 8, 4], "eight runs to a request")
f0, lists0 = seen_batches[0][0][0], seen_batches[0][1]
r0 = runs[f"{f0['code']}:{f0['fid']}"]
KEYS = ["code", "fid", "enc", "dungeon", "key_level", "rank_duration_ms", "score", "medal", "affixes", "region",
        "start_time", "specs", "_bundle", "_folio"]
check(all(list(f) == KEYS for b, _l in seen_batches for f in b), f"fight record: its fourteen keys: {list(f0)}")
check(f0["rank_duration_ms"] == r0["keystone_ms"] and f0["score"] == r0["rating"] and f0["medal"] is None
      and f0["specs"] == [] and f0["_bundle"] is False and f0["_folio"] is True and f0["region"] == "US"
      and f0["start_time"] == r0["start_time"] and f0["dungeon"] == "Thraegar's Stand" and f0["enc"] == 63062,
      f"fight record: clock, rating, no medal, no roster, no bundle, the Folio, the report's region: {f0}")
check(lists0 == {} and fd.LISTS is None, "fight record: the curated lists are not loaded for a run without the bundle")
summ = [c for c in seen_cost if "dataType: Summary" in c[0]]
check([round(c[1], 1) for c in summ] == [48.8, 48.8, 24.4] and all(c[2] == 2 for c in seen_cost),
      f"request: reserved at fetch_data.batch_est_cost (48.8 for eight with the Folio), two tries: {[c[1] for c in summ]}")
check([c[1] for c in seen_cost if "reports(zoneID" in c[0]] == [5.0, 5.0] and
      [c[1] for c in seen_cost if "fights(killType" in c[0]] == [15.0, 5.0],
      "request: a page of the list and a fight list are reserved at one point each")
check(all("folio: events(" in r["query"] for r in fake.of("summary")), "the Folio rides in the request")
h = t.health()
check(h["folio.asked"] == "20" and h["folio.answered"] == "20", f"the Folio: asked of 20 runs, came back for 20: {h['folio.asked']}/{h['folio.answered']}")
gear = t.rows(src.GEAR_FILE)
check(len(gear) == 100 and all("folio" in g and g["folio"]["v"] == 1 for g in gear), "the Folio: on every gear record")
check(all(g["talents"]["tree"] and g["gear"] and len(g["gear"]) == 18 for g in gear), "gear records: eighteen slots and the talent tree")
heroes = {r["hero_talent"] for r in t.rows()}
check("Unknown" not in heroes and len(heroes) > 3, f"hero talents resolve through the committed map: {sorted(heroes)[:4]}")
t.close()

# paused: data/folio.paused or FOLIO=off pauses the test realm's Folio too; so does the switch
for label, sw_doc, env in (("FOLIO=off", switch(), {"FOLIO": "off"}), ("the switch", switch(folio=False), {})):
    t = Tree(sw_doc)
    fake = F.FakeWCL(world(*twenty[:8]))
    seen_cost.clear()
    W.WCLClient.query = spy_query
    try:
        hour(t, fake, env=env)
    finally:
        W.WCLClient.query = real_query
    check(all("folio" not in r["query"] for r in fake.of("summary")) and t.health()["folio.asked"] == "0",
          f"the Folio is not asked when {label} says so")
    check([round(c[1], 1) for c in seen_cost if "dataType: Summary" in c[0]] == [20.8], f"{label}: eight runs are reserved at 20.8")
    check(all("folio" not in g for g in t.rows(src.GEAR_FILE)), f"{label}: no gear record carries a Folio")
    t.close()
print("fetch     : newest first, eight to a request, the fourteen keys of the live collector's fight record; "
      "48.8 points reserved for eight with the Folio, 20.8 without")

# ---------------------------------------------------------------------------------------------------------
# 6. the answer in the raw journal before the parse; a run's rows on disk before its marker
# ---------------------------------------------------------------------------------------------------------

t = Tree()
ten = [rep(F.code_of(i, 6), 64, 0.5 + i * 0.3, runs=[a_run(70 + i)]) for i in range(10)]
fake = F.FakeWCL(world(*ten))
real_parse, real_mark = fd.parse_node, P.mark
order_ok = {"raw": [], "rows": []}


def spy_parse(fight, node, hero, *a, **k):
    batch = next(r["aliases"] for r in fake.of("summary") if (fight["code"], fight["fid"]) in r["aliases"])
    whole = P.load_raw({f"{c}:{f}" for c, f in batch})      # read back from disk: only whole lines are in it
    order_ok["raw"].append(len(whole) == len(batch))
    return real_parse(fight, node, hero, *a, **k)


def spy_mark(fh, key, status, why=""):
    if status == "OK":
        code, fid = key.split(":")
        n_rows = sum(1 for r in P.read_jsonl(src.PLAYERS_FILE) if r["report_code"] == code and r["fight_id"] == int(fid))
        n_gear = sum(1 for r in P.read_jsonl(src.GEAR_FILE) if r["report_code"] == code and r["fight_id"] == int(fid))
        order_ok["rows"].append(n_rows == 5 and n_gear == 5 and key not in P.load_done())
    return real_mark(fh, key, status, why)


fd.parse_node, P.mark = spy_parse, spy_mark
try:
    hour(t, fake)
    big = dict(order_ok)
    # and a small answer (players whose report gave no gear): one that fits in a write buffer with room to spare
    order_ok = {"raw": [], "rows": []}
    r = a_run(90)
    small = F.make_run(90, 63062, 15, r["keystone_ms"], bare=[c["seed"] for c in r["roster"]])
    ts = Tree(switch(folio=False))
    fake = F.FakeWCL(world(rep(F.code_of(0, 7), 64, 1.0, runs=[small])))
    hour(ts, fake)
    raw_size = src.RAW_FILE.stat().st_size
    ts.close()
finally:
    fd.parse_node, P.mark = real_parse, real_mark
check(len(big["raw"]) == 10 and all(big["raw"]) and order_ok["raw"] == [True] and raw_size < 6000,
      f"raw first: when a run is parsed, the answer of every run of its request is already WHOLE in the raw journal: {order_ok['raw']}, {raw_size} bytes")
check(len(big["rows"]) == 10 and all(big["rows"]),
      "rows first: when a run's OK marker is written, its five rows and five gear records are already on disk")
point_at(t.root)
raw = list(P.read_jsonl(src.RAW_FILE))
r0 = raw[0]
run0 = next(f["_run"] for r in ten for f in r["fights"] if r["code"] == r0["code"])
check(list(r0) == ["code", "fid", "at", "table", "folio"] and r0["table"] == F.make_table(run0) and abs(r0["at"] - time.time()) < 600,
      f"raw line: code, fid, at, the Summary table as it came, and the Folio's records: {list(r0)}")
check(sorted(r0["folio"]) == sorted(str(p["id"]) for role in ("tanks", "healers", "dps") for p in r0["table"]["data"]["playerDetails"][role]),
      "raw line: the Folio's records by the report's actor ids")
print("order     : every answer of a request is in the raw journal before one is parsed; rows and gear before the marker")

# a kill between the answers and their markers: the next hour journals all of them from the raw journal
t2 = Tree()
fake = F.FakeWCL(world(*ten[:8]))


def dying_mark(fh, key, status, why=""):
    raise RuntimeError("killed here")


P.mark = dying_mark
try:
    rc, out = hour(t2, fake)
finally:
    P.mark = real_mark
check(rc == 0 and "::warning::" in out and t2.health()["stopped"] == "errors", "kill: an exception in the fetch is a warning and exit status 0")
check(len(t2.done()) == 0 and len(P.raw_keys()) == 8, "kill: eight answers held, no marker")
fake2 = F.FakeWCL(world(*ten[:8]))
rc, out = hour(t2, fake2)
h = t2.health()
check(fake2.asked("summary") == [] and h["runs.replayed"] == "8" and h["runs.left"] == "0" and h["rows"] == "40",
      f"kill: the next hour journals the eight from the raw journal without a request: {kinds(fake2)} {h['runs.replayed']}")
# what the raw journal gives is what the request gave: rows and gear, the Folio on them
point_at(t.root)
direct_rows = sorted((json.dumps(r, sort_keys=True) for r in t.rows() if r["report_code"] in {x["code"] for x in ten[:8]}))
direct_gear = sorted((json.dumps(r, sort_keys=True) for r in t.rows(src.GEAR_FILE) if r["report_code"] in {x["code"] for x in ten[:8]}))
point_at(t2.root)
last = {}
for r in t2.rows():
    last[(r["report_code"], r["fight_id"], r["character"])] = r
check(sorted(json.dumps(r, sort_keys=True) for r in last.values()) == direct_rows, "replay: the rows are the rows the request gave")
lastg = {}
for r in t2.rows(src.GEAR_FILE):
    lastg[(r["report_code"], r["fight_id"], r["character"])] = r
check(sorted(json.dumps(r, sort_keys=True) for r in lastg.values()) == direct_gear, "replay: the gear records too, with the Folio")
print("kill      : 8 answers held without a marker are journaled the next hour from the raw journal: 0 requests, the same rows")
t.close()
t2.close()

# a held answer without a marker that does not parse when it is replayed is marked FAILED there, as an answer that came that
# hour would be: the seed then knows it, and a lost cache does not buy it a second time
t = Tree()
P.mark = dying_mark
try:
    hour(t, F.FakeWCL(world(*ten[:1])))
finally:
    P.mark = real_mark
held_before = P.raw_keys()
fd.parse_node = lambda *a, **k: (_ for _ in ()).throw(ValueError("a fault in the code"))
try:
    fake2 = F.FakeWCL(world(*ten[:1]))
    hour(t, fake2)
finally:
    fd.parse_node = real_parse
key_r = f"{ten[0]['code']}:1"
t2 = Tree()
shutil.copytree(t.root / "data" / "ptr", t2.root / "data" / "ptr")
fake3 = F.FakeWCL(world(*ten[:1]))
hour(t2, fake3)
check(held_before == {key_r} and t.done().get(key_r) == ("FAILED", "ValueError: a fault in the code") and fake2.asked("summary") == []
      and fake3.asked("summary") == [],
      f"replay: a held answer that does not parse is marked FAILED with the class; it is not asked again, nor after a lost cache: "
      f"{t.done().get(key_r)} {fake3.asked('summary')}")
t.close()
t2.close()
# the same with an answer whose table is not a JSON object: its whole line is held, so it is the parser's to refuse, not a torn
# line to buy again
t = Tree()
txt_run = a_run(79)
txt_run["table"] = "the table, as text"
w_txt = world(rep(F.code_of(0, 17), 64, 0.5, runs=[txt_run]))
P.mark = dying_mark
try:
    hour(t, F.FakeWCL(w_txt))
finally:
    P.mark = real_mark
fake2 = F.FakeWCL(w_txt)
hour(t, fake2)
check(len(P.raw_keys()) == 1 and fake2.asked("summary") == [] and t.done().get(f"{F.code_of(0, 17)}:1", ("",))[0] == "FAILED",
      f"replay: a held answer whose table is text is marked FAILED, never bought again: {fake2.asked('summary')} {t.done()}")
t.close()

# parse_held against parse_node, one run with a player whose report gave no gear and no talents
hero = fd.HeroResolver()
run_b = a_run(99, bare=())
run_b = F.make_run(99, 63062, 15, run_b["keystone_ms"], bare=(run_b["roster"][2]["seed"],))
fight = P.fight_of({"code": "Bare000000000001", "fid": 4, "enc": 63062, "dungeon": "Thraegar's Stand", "key_level": 15,
                    "keystone_ms": run_b["keystone_ms"], "rating": run_b["rating"], "affixes": [10, 9, 147],
                    "start_time": NOW - DAY, "region": "TW"}, True)
ev, en = F.make_folio(run_b, 4)
node = {"table": F.make_table(run_b), "folio": {"data": ev, "nextPageTimestamp": None}, "folioDmg": {"data": {"entries": en}}}
rows_a, gear_a = fd.parse_node(fight, node, hero)
line = json.loads(json.dumps({"code": fight["code"], "fid": 4, "at": 1, "table": node["table"], "folio": P.folio_records(node)}))
rows_b, gear_b = P.parse_held(fight, line, hero)
check(len(gear_a) == 5 and sum(1 for g in gear_a if g["gear"] is None and g["talents"] is None and "folio" in g) == 1,
      "bare player: the request path writes a gear record that carries only the Folio")
check(json.dumps(rows_a) == json.dumps(rows_b) and json.dumps(gear_a) == json.dumps(gear_b),
      "replay: parse_held gives byte for byte what parse_node gave, the bare player's record included")
check(P.folio_records({"table": node["table"]}) is None, "raw line: no Folio key for a run that was not asked for it")

# ---------------------------------------------------------------------------------------------------------
# 7. the FAILED rules
# ---------------------------------------------------------------------------------------------------------

t = Tree()
bad_run = a_run(85)
bad_run["table"] = {"data": {k: v for k, v in F.make_table(bad_run)["data"].items() if k != "damageDone"}}
five = {"Gone000000000001": a_run(81), "Flak000000000001": a_run(82), "NoTb000000000001": a_run(83),
        "Good000000000001": a_run(84), "BadT000000000001": bad_run}
w = world(*[rep(c, 64, 1.0 + i * 0.1, runs=[r]) for i, (c, r) in enumerate(five.items())])
fake = F.FakeWCL(w)
fake.no_table = {("NoTb000000000001", 1): "The fight does not exist."}     # an error on the TABLE, in final words
fake.on_answer = lambda req: (fake.gone.update({"Gone000000000001": F.GONE}), fake.flaky.add("Flak000000000001")) if req["kind"] == "fights" else None
rc, out = hour(t, fake)
d = t.done()
check(d.get("Gone000000000001:1") == ("FAILED", F.GONE), f"FAILED: an error on the report itself that says it is gone or private: {d.get('Gone000000000001:1')}")
check(d.get("BadT000000000001:1") == ("FAILED", "ValueError: no damage data"), f"FAILED: an answer that does not parse, with the exception's class: {d.get('BadT000000000001:1')}")
check(d.get("Good000000000001:1") == ("OK", ""), "OK: the run that parsed")
check("Flak000000000001:1" not in d, "no marker: a null alias whose error is not final")
check("NoTb000000000001:1" not in d, "no marker: an answer without its table, even when the table's error reads final: only an error on the report itself is")
h = t.health()
check((h["runs.failed"], h["runs.fetched"], h["runs.left"], h["runs.unanswered"]) == ("2", "1", "2", "2"), f"FAILED: health counts 2 failed, 1 fetched, 2 left: {h}")
check(P.raw_keys() == {"Good000000000001:1", "BadT000000000001:1"}, "raw: the answer that did not parse is kept too")
check((h["runs.distinct"], h["runs.journaled"], h["runs.marked_failed"], h["runs.left"], h["runs.rowless"]) == ("5", "1", "2", "2", "0"),
      f"the window's account: 5 runs = 1 journaled + 2 marked FAILED + 2 left: {h}")
fake2 = F.FakeWCL(w)
fake2.gone = {"Gone000000000001": F.GONE}
hour(t, fake2)
check(sorted(fake2.asked("summary")) == [("Flak000000000001", 1), ("NoTb000000000001", 1)],
      f"FAILED is final, no marker is not: the next hour asks the two that were left and no other: {fake2.asked('summary')}")
check(fake2.asked("fights") == [], "a report that was read is not read again because its run failed")
lines = src.DONE_FILE.read_text().splitlines()
check(len(lines) == 5 and sum(1 for ln in lines if ln.startswith("BadT")) == 1, f"markers: one line a run, no FAILED line repeated: {len(lines)}")
check(t.health()["runs.left"] == "0" and t.health()["rows"] == "15", "FAILED: nothing left, 15 rows of the 3 runs that parsed")
h = t.health()
check((h["runs.failed"], h["runs.marked_failed"], h["runs.journaled"], h["runs.distinct"]) == ("0", "2", "3", "5"),
      f"the window's account an hour later: the two FAILED runs are still counted, though the hour marked none: {h}")
# a run that carries an OK marker and has no row (its rows lost with a seed file) is counted, and not asked again
kept = [ln for ln in src.PLAYERS_FILE.read_text(encoding="utf-8").splitlines() if '"Good000000000001"' not in ln]
src.PLAYERS_FILE.write_text("\n".join(kept) + "\n", encoding="utf-8")
fake3 = F.FakeWCL(w)
fake3.gone = {"Gone000000000001": F.GONE}
rc, out = hour(t, fake3)
h = t.health()
check(len(kept) == 10 and (h["runs.rowless"], h["rows"], h["runs.exported"], h["runs.journaled"]) == ("1", "10", "2", "3")
      and fake3.asked("summary") == [] and "no player row" in out,
      f"rowless: a run with an OK marker and no row is counted and said, and is not asked again: {h}")
print("FAILED    : report gone -> FAILED; no parse -> FAILED with the class; null alias or no table -> asked again next hour")
t.close()

# a report that is gone when its fight list is asked; one that does not answer
t = Tree()
w = world(rep("GoneR00000000001", 64, 1.0, runs=[a_run(86)]), rep("FlakR00000000001", 64, 1.1, runs=[a_run(87)]),
          rep("FineR00000000001", 64, 1.2, runs=[a_run(88)]))
fake = F.FakeWCL(w)
fake.gone, fake.flaky = {"GoneR00000000001": "This report does not exist."}, {"FlakR00000000001"}
hour(t, fake)
reps = t.reports()
check(reps["GoneR00000000001"].get("gone") == 1 and reps["GoneR00000000001"]["read_end"] is not None, "gone report: marked read, gone")
check(reps["FlakR00000000001"]["read_end"] is None and t.health()["reports.unread"] == "1", "unanswered report: left unread, counted")
fake2 = F.FakeWCL(w)
fake2.gone = {"GoneR00000000001": "This report does not exist."}
hour(t, fake2)
check(fake2.asked("fights") == ["FlakR00000000001"], f"gone report: never asked again; the unanswered one is: {fake2.asked('fights')}")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 7b. a request that fails whole does not hold the stage
# ---------------------------------------------------------------------------------------------------------


def sizes(posts) -> list:
    return [len(r["aliases"]) for r in posts]


def faults(posts) -> list:
    return [r["fault"] for r in posts]


w24 = world(*[rep(F.code_of(i, 8), 64, 0.5 + i * 0.5, runs=[a_run(100 + i)]) for i in range(24)])
by_age = sorted(w24.values(), key=lambda r: -r["startTime"])           # newest first: the order they are asked in
newest = by_age[0]["code"]


def poisoned(*codes):
    """A rule of the fake: every request that names one of these reports fails whole, however it is asked."""
    return lambda req: 500 if req["kind"] == "summary" and any(c in codes for c, _f in req["aliases"]) else None


# ONE POISONOUS RUN IN THE NEWEST BATCH: the other seven are journaled this hour, each by a request of its own
t = Tree()
fake = F.FakeWCL(w24)
fake.rule = poisoned(newest)
seen_cost.clear()
replaced, real_os_replace = [], os.replace


def spy_replace(a, b):
    # what was moved into place, and how many Summary requests had been sent by then
    replaced.append((pathlib.Path(a).name, pathlib.Path(b).name, len(fake.of("summary"))))
    return real_os_replace(a, b)


W.WCLClient.query, P.os.replace = spy_query, spy_replace
try:
    rc, out = hour(t, fake)
finally:
    W.WCLClient.query, P.os.replace = real_query, real_os_replace
h = t.health()
posts = fake.of("summary")
check([r for r in replaced if r[1] == "tries.json"] == [("tries.json.tmp", "tries.json", 4)],
      f"poison: the try is written once, through a temp file and a replace, as soon as the run has failed both ways "
      f"(four requests in) and before the next run is asked: {[r for r in replaced if r[1] == 'tries.json']}")
check(sizes(posts) == [8, 8, 1, 1] + [1] * 7 + [8, 8] and faults(posts) == [500] * 4 + [None] * 9,
      f"poison: the request of eight is sent twice, its runs are asked alone, the two requests behind it go on: {sizes(posts)} {faults(posts)}")
check(posts[2]["aliases"] == posts[3]["aliases"] == [(newest, 1)] and posts[2]["folio"] == [True] and posts[3]["folio"] == [False],
      f"poison: the run that fails alone with the Folio is asked once more without it: {posts[2]['folio']} {posts[3]['folio']}")
check([r["aliases"][0] for r in posts[4:11]] == posts[0]["aliases"][1:] and all(r["folio"] == [True] for r in posts[4:11]),
      "poison: the other seven are asked alone in their order, each with the Folio, by seven requests")
summ = [(round(c[1], 1), c[2]) for c in seen_cost if "dataType: Summary" in c[0]]
check(summ == [(48.8, 2), (6.1, 1), (2.6, 1)] + [(6.1, 1)] * 7 + [(48.8, 2), (48.8, 2)],
      f"poison: a run alone is sent once (fail_after=1) and reserved at its own cost, 6.1 with the Folio and 2.6 without: {summ}")
check((h["stopped"], h["requests"], h["requests.failed"], h["runs.fetched"], h["runs.left"], h["runs.unanswered"], h["runs.tried"])
      == ("done", "13", "3", "23", "1", "1", "1") and rc == 0 and "::warning::" not in out,
      f"poison: 23 of 24 runs are journaled this hour, one is left and counted, the hour is not in error: {h}")
check((h["batch"], h["folio.dropped"], h["folio.asked"], h["folio.answered"]) == ("8", "0", "23", "23"),
      f"poison: the batch stays eight (a run did not answer alone), no Folio is lost: {h['batch']} {h['folio.dropped']}")
d = t.done()
check(len(d) == 23 and all(v[0] == "OK" for v in d.values()) and f"{newest}:1" not in d, "poison: no marker for the run that was not answered")
check(t.tries() == {f"{newest}:1": 1} and not (src.STATE_DIR / "tries.json.tmp").exists(),
      f"poison: its try is recorded in state/tries.json, {{key: count}}, and no temp file is left: {t.tries()}")
# THE NEXT HOUR: three new runs; the poisonous one is asked LAST, alone, once each way
three = [rep(F.code_of(i, 81), 64, 0.1 + i * 0.1, runs=[a_run(130 + i)]) for i in range(3)]
w27 = {**w24, **world(*three)}
fake2 = F.FakeWCL(w27)
fake2.rule = poisoned(newest)
rc, out = hour(t, fake2)
h = t.health()
posts = fake2.of("summary")
check(sizes(posts) == [3, 1, 1] and faults(posts) == [None, 500, 500] and {c for c, _f in posts[0]["aliases"]} == {r["code"] for r in three},
      f"next hour: the three new runs share a request the poisonous run is not in: {sizes(posts)} {faults(posts)}")
check([r["n"] for r in posts[1:]] == [len(fake2.requests) - 1, len(fake2.requests)] and posts[1]["aliases"] == posts[2]["aliases"] == [(newest, 1)]
      and [r["folio"] for r in posts[1:]] == [[True], [False]],
      "next hour: the run that holds a try is asked LAST, alone, once with the Folio and once without")
check((h["stopped"], h["requests.failed"], h["runs.fetched"], h["runs.left"], h["runs.unanswered"], h["runs.tried"]) == ("done", "2", "3", "1", "1", "1")
      and t.tries() == {f"{newest}:1": 2} and "::warning::" not in out,
      f"next hour: its second try is recorded and the hour ends done, without a warning: {t.tries()} {h['stopped']}")
# AND ONCE IT ANSWERS: one request, alone, with the Folio; its try is gone with its marker
fake3 = F.FakeWCL(w27)
rc, out = hour(t, fake3)
h = t.health()
posts = fake3.of("summary")
check(sizes(posts) == [1] and posts[0]["aliases"] == [(newest, 1)] and posts[0]["folio"] == [True] and t.done().get(f"{newest}:1") == ("OK", ""),
      f"healed: the run is asked alone with the Folio and journaled: {sizes(posts)}")
check(t.tries() == {} and (h["runs.tried"], h["runs.left"], h["runs.fetched"], h["folio.answered"]) == ("0", "0", "1", "1"),
      f"healed: a run that got its marker leaves state/tries.json: {t.tries()} {h['runs.tried']}")
print("poison    : one run that always breaks its request: 13 requests journal the other 23 that hour (2 + 2 + 7 + 2); "
      "from the next hour it is asked last, alone, 2 requests; 1 once it answers")
t.close()

# the order of the queue: never failed first (newest first), then by tries (fewest first), then newest
win = {k: {"start_time": st} for k, st in (("a:1", 5), ("b:1", 9), ("c:1", 7), ("d:1", 1), ("e:1", 3), ("f:1", 9))}
check(P.ask_order(list(win), win, {"c:1": 2, "d:1": 1, "e:1": 1, "gone:1": 4}) == (["b:1", "f:1", "a:1"], ["e:1", "d:1", "c:1"]),
      f"order: runs that never failed newest first; then those with tries, fewest tries first, then newest: {P.ask_order(list(win), win, {'c:1': 2, 'd:1': 1, 'e:1': 1})}")
check(P.ask_order(list(win), win, {}) == (["b:1", "f:1", "c:1", "a:1", "e:1", "d:1"], []), "order: with no try on record it is newest first, as before")
# six tries: a run that holds six is asked once a day, in the day's first UTC hour, not every hour of the 24 days it stays in
# the window; one that holds fewer is asked every hour
try:
    got = (P.ask_order(list(win), win, {"c:1": 6, "d:1": 5}, first_hour=False), P.ask_order(list(win), win, {"c:1": 6, "d:1": 5}, first_hour=True))
except TypeError as e:
    got = repr(e)
check(got == ((["b:1", "f:1", "a:1", "e:1"], ["d:1"]), (["b:1", "f:1", "a:1", "e:1"], ["d:1", "c:1"])),
      f"order: a run that holds six tries is left out of every hour but the day's first UTC hour: {got}")

# A RUN ANSWERED WITHOUT ITS TABLE gets a try, as one whose request failed whole does: from the next hour it is asked last, alone;
# at six tries, once a day. (Without a try it shared a request of eight every hour for the 24 days it stays in the window.)
t = Tree()
ck = Clock()
day0 = (int(ck.t // 86400) + 1) * 86400
ck.t = day0 + 13.5 * 3600                   # 13:30 UTC (the Clock only runs ahead of the real one)
w3 = world(*by_age[:3])
nt_code = by_age[0]["code"]
seen_nt = []
for when in (0, 3600, "six", 3600, "next day"):
    if when == "six":
        (src.STATE_DIR / "tries.json").write_text(json.dumps({f"{nt_code}:1": 6}))
        continue
    if when == "next day":
        ck.t = day0 + 86400 + 1800          # 00:30 UTC: the day's first hour
    else:
        ck.advance(when)
    fake = F.FakeWCL(w3)
    fake.no_table = {(nt_code, 1)}
    hour(t, fake, clock=ck)
    seen_nt.append(([len(r["aliases"]) for r in fake.of("summary")], t.tries()))
check(seen_nt == [([3], {f"{nt_code}:1": 1}), ([1], {f"{nt_code}:1": 2}), ([], {f"{nt_code}:1": 6}), ([1], {f"{nt_code}:1": 7})],
      f"no table: a try each hour it is answered without one; asked last and alone the next hour; at six tries left out at 15:30 "
      f"UTC and asked at 00:30: {seen_nt}")
t.close()

# the Folio is not asked: a run alone has one way, and is asked once
t = Tree(switch(folio=False))
w8 = world(*by_age[:8])
fake = F.FakeWCL(w8)
fake.rule = poisoned(newest)
rc, out = hour(t, fake)
posts = fake.of("summary")
check(sizes(posts) == [8, 8] + [1] * 8 and faults(posts) == [500] * 3 + [None] * 7 and not any(any(r["folio"]) for r in posts),
      f"poison, no Folio: the run that fails alone is not sent a second time in the same words: {sizes(posts)} {faults(posts)}")
check(t.tries() == {f"{newest}:1": 1} and t.health()["runs.fetched"] == "7" and t.health()["stopped"] == "done", "poison, no Folio: its try is recorded, the seven are journaled")
t.close()

# one new run that fails alone both ways: a try, one failure (not two in a row), the hour ends done
t = Tree()
fake = F.FakeWCL(world(by_age[0]))
fake.rule = poisoned(newest)
rc, out = hour(t, fake)
h = t.health()
check(sizes(fake.of("summary")) == [1, 1] and [r["folio"] for r in fake.of("summary")] == [[True], [False]] and t.tries() == {f"{newest}:1": 1}
      and (h["stopped"], h["runs.unanswered"], h["runs.left"], h["requests.failed"]) == ("done", "1", "1", "2") and "::warning::" not in out,
      f"a single run that fails with the Folio and without: two requests, a try, one failure of the hour and not two: {h['stopped']} {t.tries()}")
t.close()

# A RUN THAT ANSWERS ONLY WITHOUT THE FOLIO is journaled without it, and counted
t = Tree()
third = by_age[2]["code"]
fake = F.FakeWCL(w8)
fake.rule = lambda req: 500 if req["kind"] == "summary" and any(a == (third, 1) and fo for a, fo in zip(req["aliases"], req["folio"])) else None
rc, out = hour(t, fake)
h = t.health()
posts = fake.of("summary")
check(sizes(posts) == [8, 8] + [1] * 9 and faults(posts) == [500, 500, None, None, 500] + [None] * 6,
      f"Folio breaks one run: 2 + 9 requests, the run's own two among them: {sizes(posts)} {faults(posts)}")
check(posts[4]["aliases"] == posts[5]["aliases"] == [(third, 1)] and (posts[4]["folio"], posts[5]["folio"]) == ([True], [False])
      and sum(1 for r in posts if r["fault"] is None and (third, 1) in r["aliases"]) == 1,
      "Folio breaks one run: asked alone with it, then without; it is answered once, so nothing is pulled twice")
check((h["folio.dropped"], h["folio.asked"], h["folio.answered"], h["runs.fetched"], h["runs.left"], h.get("runs.unanswered", "0"), h["runs.tried"], h["batch"], h["stopped"])
      == ("1", "7", "7", "8", "0", "0", "0", "8", "done") and t.tries() is None,
      f"Folio breaks one run: journaled without it and counted (folio.dropped=1); no try, the batch stays eight: {h}")
gear = t.rows(src.GEAR_FILE)
check(len(gear) == 40 and [("folio" in g) for g in gear if g["report_code"] == third] == [False] * 5
      and all("folio" in g for g in gear if g["report_code"] != third),
      "Folio breaks one run: its five gear records carry no Folio, the other thirty-five do")
check(["folio" in r for r in P.read_jsonl(src.RAW_FILE) if r["code"] == third] == [False] and len(t.rows()) == 40,
      "Folio breaks one run: its raw line holds no Folio either, so a replay gives the same")
fake2 = F.FakeWCL(w8)
hour(t, fake2)
check(fake2.asked("summary") == [], "Folio breaks one run: it has its marker and is never asked again for the Folio it lost")
print("no Folio  : a run that answers only without the Folio costs 2 requests, is journaled without it and counted; never asked again")
t.close()

# A WHOLE OUTAGE: the request, then its first two runs alone both ways; nothing answered: the hour ends
t = Tree()
fake = F.FakeWCL(w24)
fake.rule = lambda req: 502 if req["kind"] == "summary" else None
rc, out = hour(t, fake)
h = t.health()
posts = fake.of("summary")
check(sizes(posts) == [8, 8, 1, 1, 1, 1] and faults(posts) == [502] * 6,
      f"outage: the request twice, then its first two runs alone with and without the Folio, and no more: {sizes(posts)}")
check([r["aliases"][0] for r in posts[2:]] == [posts[0]["aliases"][0]] * 2 + [posts[0]["aliases"][1]] * 2
      and [r["folio"] for r in posts[2:]] == [[True], [False], [True], [False]], "outage: those are the two newest runs of the request, each both ways")
check(rc == 0 and (h["stopped"], h["runs.left"], h["runs.fetched"], h["requests.failed"], h["runs.unanswered"], h["runs.tried"]) == ("errors", "24", "0", "5", "2", "0")
      and "::warning::" in out and "the service, not a run" in out,
      f"outage: stopped=errors, a warning, exit 0, nothing journaled: {h['stopped']} {h['requests.failed']}")
check(t.tries() == {}, f"outage: the two runs that failed alone get no try: nothing of the request answered, so it says nothing of them: {t.tries()}")
fake2 = F.FakeWCL(w24)                  # the service is back
rc, out = hour(t, fake2)
h = t.health()
posts = fake2.of("summary")
check(sizes(posts) == [8, 8, 8] and faults(posts) == [None] * 3 and posts[0]["aliases"][:2] == [(by_age[0]["code"], 1), (by_age[1]["code"], 1)]
      and (h["runs.left"], h["runs.fetched"], h["runs.tried"], h["stopped"]) == ("0", "24", "0", "done") and t.tries() == {},
      f"after the outage: every run is asked as if nothing had happened, newest first, eight to a request: {sizes(posts)}")
t.close()
# a hung service under the hour's clock (every Summary request hangs its whole 120 s, then the connection fails): the first run
# of the split fails both ways, the clock ends the hour at the second; nothing answered, so the first run gets no try
t = Tree()
ck = Clock()
fake = F.FakeWCL(w24)
fake.rule = lambda req: (ck.advance(120), "net")[1] if req["kind"] == "summary" else None
rc, out = hour(t, fake, clock=ck)
h = t.health()
check(sizes(fake.of("summary")) == [8, 8, 1, 1] and h["stopped"] == "deadline" and t.tries() == {} and h["runs.tried"] == "0",
      f"hung service: the request twice and the first run both ways, then the clock; no run gets a try: {sizes(fake.of('summary'))} {t.tries()}")
t.close()

# A BURST OF 5xx A FEW SECONDS LONG is waited out: after a request that failed whole and does not end the hour the collection waits
# 15 s (here the waits move the hour's clock) before it sends the next. 5 s from the second Summary request: one request fails,
# and every run is journaled; 8 s from the first listing: that zone's list is incomplete this hour, the hour goes on
burst_seen = []
for where, secs in (("summary", 5.0), ("list", 8.0)):
    t = Tree()
    ck = Clock()
    fake = F.FakeWCL(w24)
    burst = {}

    def burst_rule(req, where=where, secs=secs, burst=burst, fake=fake, ck=ck):
        if req["kind"] == where and "from" not in burst and len(fake.of(where)) == (2 if where == "summary" else 1):
            burst["from"] = ck.t
        return 502 if "from" in burst and ck.t - burst["from"] < secs else None
    fake.rule = burst_rule
    W.time.sleep = ck.advance
    try:
        rc, out = hour(t, fake, clock=ck)
    finally:
        W.time.sleep = lambda s: None
    h = t.health()
    burst_seen.append((where, h["stopped"], h["runs.fetched"], h["requests.failed"], h.get("runs.tried"), h.get("listing.incomplete")))
    t.close()
check(burst_seen == [("summary", "done", "24", "1", "0", None), ("list", "done", "0", "1", "0", "64")],
      f"burst: a few seconds of 5xx end no hour and give no run a try: {burst_seen}")
# the wait is the hour's clock's at most, and ends at a stop signal
waits = []
W.time.sleep = waits.append
try:
    hq = P.Hour({"reserve": 0.0}, None, time.time() + 3.5)
    getattr(P, "pause", lambda *a: waits.append("no pause"))(hq, 15.0)
    short_wait = list(waits)
    waits.clear()
    P.STOP = True
    getattr(P, "pause", lambda *a: waits.append("no pause"))(P.Hour({"reserve": 0.0}, None, time.time() + 600), 15.0)
    stop_wait = list(waits)
finally:
    P.STOP = False
    W.time.sleep = lambda s: None
check(len(short_wait) == 4 and short_wait[:3] == [1.0, 1.0, 1.0] and 0.4 < short_wait[3] <= 0.5 and stop_wait == [],
      f"the wait: never past the hour's clock (3.5 s left: {short_wait}), none after a stop signal ({stop_wait})")

# A FIGHT LIST THAT FAILED JUST BEFORE does not make the first failed Summary request the second of two in a row:
# the request of several runs is split all the same. (Otherwise a report and a run that each break their request
# would end every hour on that request, and the run would never get the try that sends it to the back.)
t = Tree()
broken_list = rep(F.code_of(0, 83), 66, 0.2, extra=[lambda fid, rel: F.plain_fight(fid, 53728, rel, 90_000)])
fake = F.FakeWCL({**w24, **world(broken_list)})
fake.rule = lambda req: 500 if ((req["kind"] == "fights" and broken_list["code"] in req["aliases"])
                                or (req["kind"] == "summary" and any(c == newest for c, _f in req["aliases"]))) else None
rc, out = hour(t, fake)
h = t.health()
seq = [(r["kind"], r["fault"]) for r in fake.requests]
posts = fake.of("summary")
check(seq[:7] == [("list", None), ("fights", None), ("fights", None), ("list", None), ("fights", 500), ("fights", 500), ("summary", 500)],
      f"after a failed fight list: the sweep's last request failed whole just before the first Summary request: {seq[:7]}")
check(sizes(posts) == [8, 8, 1, 1] + [1] * 7 + [8, 8] and faults(posts) == [500] * 4 + [None] * 9,
      f"after a failed fight list: the request of eight that fails whole is still split, and the hour goes on: {sizes(posts)} {faults(posts)}")
check((h["stopped"], h["runs.fetched"], h["runs.left"], h["runs.tried"], h["requests.failed"], h["reports.unread"]) == ("done", "23", "1", "1", "4", "1")
      and t.tries() == {f"{newest}:1": 1} and rc == 0 and "::warning::" not in out,
      f"after a failed fight list: 23 runs journaled, the poisonous one has its try, the unread report waits: {h}")
t.close()

# a tries file that holds something other than counts holds none of them; the counts it does hold stand
t = Tree()
src.STATE_DIR.mkdir(parents=True, exist_ok=True)
(src.STATE_DIR / "tries.json").write_text('{"a:1": Infinity, "b:1": 2, "c:1": "3", "d:1": 0, "e:1": NaN, "f:1": true, "g:1": 1.0}')
check(P.load_tries() == {"b:1": 2, "g:1": 1}, f"tries: only whole counts of one or more are read: {P.load_tries()}")
(src.STATE_DIR / "tries.json").write_text('[1, 2]')
check(P.load_tries() == {}, "tries: a file that is not an object holds none")
(src.STATE_DIR / "tries.json").write_text('{"a:1": 2')
check(P.load_tries() == {}, "tries: a torn file holds none")
t.close()

# A REQUEST TOO HEAVY AS A WHOLE: every run of it answers alone, so the rest of the hour asks half as many
t = Tree()
fake = F.FakeWCL(w24)
fake.rule = lambda req: 500 if req["kind"] == "summary" and len(req["aliases"]) > 4 else None
rc, out = hour(t, fake)
h = t.health()
posts = fake.of("summary")
check(sizes(posts) == [8, 8] + [1] * 8 + [4, 4, 4, 4] and faults(posts) == [500, 500] + [None] * 12,
      f"too heavy: eight fail as one and answer alone; the sixteen behind them go four to a request: {sizes(posts)}")
check((h["batch"], h["runs.fetched"], h["runs.left"], h["requests.failed"], h["stopped"], h["folio.dropped"], h["runs.tried"]) == ("4", "24", "0", "1", "done", "0", "0")
      and t.tries() is None, f"too heavy: batch=4 in the health lines, every run journaled with its Folio, no try: {h['batch']}")
t.close()
t = Tree()
w16 = world(*by_age[:16])
fake = F.FakeWCL(w16)
fake.rule = lambda req: 500 if req["kind"] == "summary" and len(req["aliases"]) > 1 else None
rc, out = hour(t, fake)
h = t.health()
posts = fake.of("summary")
check(sizes(posts) == [8, 8] + [1] * 8 + [4, 4] + [1] * 4 + [2, 2] + [1] * 2 + [1, 1]
      and faults(posts) == [500, 500] + [None] * 8 + [500, 500] + [None] * 4 + [500, 500] + [None] * 4,
      f"too heavy at every size: eight, four, two, then one run to a request: {sizes(posts)}")
check((h["batch"], h["runs.fetched"], h["runs.left"], h["requests.failed"], h["stopped"]) == ("1", "16", "0", "3", "done") and "::warning::" not in out,
      f"too heavy at every size: batch=1, all sixteen journaled, the hour ends done: {h['batch']} {h['runs.fetched']}")
t.close()
# with one run to a request, two runs in a row that fail every way are the service: the hour ends; their tries are kept
t = Tree()
olds = [r["code"] for r in by_age[14:16]]
fake = F.FakeWCL(w16)
fake.rule = lambda req: 500 if req["kind"] == "summary" and (len(req["aliases"]) > 1 or req["aliases"][0][0] in olds) else None
rc, out = hour(t, fake)
h = t.health()
posts = fake.of("summary")
check(sizes(posts) == [8, 8] + [1] * 8 + [4, 4] + [1] * 4 + [2, 2] + [1] * 2 + [1] * 4 and faults(posts)[-4:] == [500] * 4
      and [r["folio"] for r in posts[-4:]] == [[True], [False], [True], [False]],
      f"alone and failing: the last two runs are each asked both ways: {sizes(posts)}")
check((h["stopped"], h["runs.fetched"], h["runs.left"], h["runs.unanswered"]) == ("errors", "14", "2", "2") and "::warning::" in out
      and t.tries() == {f"{olds[0]}:1": 1, f"{olds[1]}:1": 1},
      f"alone and failing: two runs in a row that fail every way end the hour (stopped=errors), both tries on disk: {h['stopped']} {t.tries()}")
fake2 = F.FakeWCL(w16)
fake2.rule = poisoned(*olds)
rc, out = hour(t, fake2)
h = t.health()
check(sizes(fake2.of("summary")) == [1] * 4 and faults(fake2.of("summary")) == [500] * 4 and (h["stopped"], h["runs.tried"], h["batch"]) == ("done", "2", "8")
      and t.tries() == {f"{olds[0]}:1": 2, f"{olds[1]}:1": 2} and "::warning::" not in out,
      f"alone and failing, next hour: the runs that hold a try are asked last and their failures do not end the hour: {h['stopped']} {t.tries()}")
print("requests  : an outage ends the hour after 6 requests (2 + 2 x 2); a request too heavy as a whole halves the batch "
      "(8, 4, 2, 1: 14 requests for 24 runs at four, 22 for 16 down to one)")
t.close()

# every request of a split still passes the clock and the reserve
t = Tree()
ck = Clock()
fake = F.FakeWCL(w24)
fake.rule = lambda req: (ck.advance(20), 500)[1] if req["kind"] == "summary" else None
rc, out = hour(t, fake, argv=["--minutes", "1"], clock=ck)
h = t.health()
check(sizes(fake.of("summary")) == [8, 8, 1] and h["stopped"] == "deadline" and t.tries() is None and h["runs.left"] == "24",
      f"split and clock: with a minute and 20 s a failure, the run's second way is never sent, and it has no try: {sizes(fake.of('summary'))} {h['stopped']}")
t.close()
# The reserve inside a split. The account's reading lags a request behind (as on Warcraft Logs), and another
# 30 points are spent on the account beside every run that is answered. After the sweep the reading stands
# 80 - 16.9 under ceiling - reserve: the request of eight (48.8) passes and fails; its runs alone are reserved
# at 6.1 against readings that rise 16.9, 25.9, 61.7, 97.5: the fourth is refused.
t = Tree()
last = by_age[7]["code"]                # the poisonous run is the last of the eight, so the others go first
fake = F.FakeWCL(w24, spent=CEILING - 5500 - 80)
fake.rule = poisoned(last)
fake.on_answer = lambda req: setattr(fake, "spent", fake.spent + 30) if req["kind"] == "summary" else None
seen_cost.clear()
W.WCLClient.query = spy_query
try:
    rc, out = hour(t, fake)
finally:
    W.WCLClient.query = real_query
h = t.health()
check(sizes(fake.of("summary")) == [8, 8, 1, 1, 1] and (h["stopped"], h["runs.fetched"], h["runs.left"]) == ("reserve", "3", "21")
      and all(obs and sp + est + 5500 < CEILING for _q, est, _fa, sp, obs in seen_cost),
      f"split and reserve: a run alone is not asked once spent + its reservation + the reserve reach the ceiling: {sizes(fake.of('summary'))} {h['stopped']}")
t.close()

fake3 = F.FakeWCL(w24)
fake3.script = ["net", "net"]          # the first request of the hour: the list of the first zone
t3 = Tree()
rc, out = hour(t3, fake3)
check(rc == 0 and t3.health().get("listing.incomplete") == "64" and t3.health()["stopped"] == "done"
      and t3.health()["reports.listed"] == "0",
      f"a list request that fails whole: that zone is incomplete this hour, the hour goes on: {t3.health()}")
t3.close()

# ---------------------------------------------------------------------------------------------------------
# 8. a fault in the parser: the stage stops, its runs are marked, no second request, in that hour, after it is mended, or
#    after a lost cache
# ---------------------------------------------------------------------------------------------------------

t = Tree()
w40 = world(*[rep(F.code_of(i, 9), 64, 0.5 + i * 0.5, runs=[a_run(200 + i)]) for i in range(40)])


def broken_parse(fight, node, hero, *a, **k):
    raise TypeError("parse_summary() takes 3 positional arguments but 4 were given")


t_lost = Tree()
fd.parse_node = broken_parse
try:
    f1 = F.FakeWCL(w40)
    rc, out = hour(t, f1)
    h1 = t.health()
    d1 = t.done()
    held1 = P.raw_keys()
    shutil.copytree(t.root / "data" / "ptr", t_lost.root / "data" / "ptr")     # the seed as that hour left it
    f2 = F.FakeWCL(w40)
    rc2, out2 = hour(t, f2)
    h2 = t.health()
    d2 = t.done()
finally:
    fd.parse_node = real_parse
check(rc == 0 and len(f1.of("summary")) == 3 and h1["stopped"] == "errors" and h1["runs.parse_fault"] == "24",
      f"systemic: the stage stops once 20 or more fetched runs are parsed and half fail (24 of 24): {len(f1.of('summary'))} requests, {h1['stopped']}")
check(len(d1) == 24 and all(v[0] == "FAILED" and v[1].startswith("TypeError: ") for v in d1.values()) and len(held1) == 24
      and (h1["runs.left"], h1["runs.failed"], h1["runs.marked_failed"]) == ("16", "24", "24"),
      f"systemic: the 24 runs whose answers came are marked FAILED with the class all the same (the seed must know them); their "
      f"answers are in the raw journal: {len(d1)} markers")
check("::warning::" in out and "did not parse" in out, "systemic: a workflow warning says so")
asked2 = set(f2.asked("summary"))
check(len(f2.of("summary")) == 2 and not ({(k.split(":")[0], 1) for k in held1} & asked2),
      f"systemic, next hour, fault still there: the 24 held runs are NOT asked again; the 16 others are: {len(asked2)}")
check(len(d2) == 40 and all(v[0] == "FAILED" and v[1].startswith("TypeError") for v in d2.values()) and h2["runs.unparsed"] == "0"
      and h2["runs.marked_failed"] == "40" and src.DONE_FILE.read_text().count("\tFAILED\t") == 40,
      "under twenty in an hour the failures are marked FAILED (the live rule); the 24 held are parsed again, still fail, and are "
      "not marked a second time")
fl = F.FakeWCL(w40)
rc_l, out_l = hour(t_lost, fl)
check(set(fl.asked("summary")) == {(c, 1) for c in w40} - {(k.split(":")[0], 1) for k in held1} and len(fl.asked("summary")) == 16,
      f"systemic, then the cache lost: the seed's FAILED markers keep the 24 whose answers came from being asked a second time; "
      f"the 16 never asked are: {len(fl.asked('summary'))}")
t_lost.close()
f3 = F.FakeWCL(w40)
rc, out = hour(t, f3)
h3 = t.health()
d3 = t.done()
check(f3.asked("summary") == [] and f3.asked("fights") == [], f"mended: not one request for a run: {kinds(f3)}")
check(len(d3) == 40 and all(v[0] == "OK" for v in d3.values()) and h3["runs.replayed"] == "40" and h3["rows"] == "200" and h3["runs.left"] == "0",
      f"mended: all 40 runs are journaled from the raw journal, the FAILED ones too: {h3['runs.replayed']} replayed, {h3['rows']} rows")
check(all("folio" in g for g in t.rows(src.GEAR_FILE)), "mended: the runs parsed from the raw journal keep their Folio")
print(f"parse fault: 24 of 24 fail -> stopped after 3 requests, 24 FAILED markers; next hour 0 of the 24 asked again, nor "
      f"after a lost cache; mended -> 40 runs journaled with 0 requests")
t.close()

# under the threshold the failures are marked
t = Tree()
eight = {F.code_of(i, 10): a_run(300 + i) for i in range(8)}
for c in list(eight)[:2]:
    eight[c]["table"] = {"data": {"totalTime": 1, "playerDetails": None}}
hour(t, F.FakeWCL(world(*[rep(c, 64, 1.0 + i * 0.1, runs=[r]) for i, (c, r) in enumerate(eight.items())])))
d = t.done()
check(sum(1 for v in d.values() if v[0] == "FAILED") == 2 and sum(1 for v in d.values() if v[0] == "OK") == 6
      and all(v[1] == "ValueError: no playerDetails" for v in d.values() if v[0] == "FAILED"),
      f"bad reports: 2 of 8 do not parse: 2 FAILED markers, 6 OK: {sorted(v for v in d.values())[:2]}")
t.close()

# whatever the parser raises on one answer is that answer's: a number written 1e400 is infinity, and int() of it an OverflowError,
# none of the four classes the live stage catches. The run is marked FAILED with the class and the hour goes on
t = Tree()
ov = [a_run(1200 + i) for i in range(12)]
tov = F.make_table(ov[5])
tov["data"]["playerDetails"]["dps"][0]["potionUse"] = float("inf")
ov[5]["table"] = tov
wov = world(*[rep(F.code_of(i, 14), 64, 0.5 + i * 0.1, runs=[r]) for i, r in enumerate(ov)])
f1 = F.FakeWCL(wov)
rc, out = hour(t, f1)
h = t.health()
f2 = F.FakeWCL(wov)
hour(t, f2)
check((h["stopped"], h["runs.fetched"], h["runs.failed"], h["runs.left"]) == ("done", "11", "1", "0") and "::warning::" not in out
      and t.done().get(f"{F.code_of(5, 14)}:1") == ("FAILED", "OverflowError: cannot convert float infinity to integer")
      and f2.asked("summary") == [] and t.health()["stopped"] == "done",
      f"any exception: one answer whose number is infinity is FAILED with its class; the other 11 are journaled and the next hour "
      f"asks nothing: {h['stopped']} {t.done().get(F.code_of(5, 14) + ':1')}")
t.close()

# answers whose table is not a JSON object (24: a fault in the shape, the systemic rule stops the hour): marked, held, and not
# bought again the next hour
t = Tree()
txt = [a_run(960 + i) for i in range(24)]
for r in txt:
    r["table"] = "the table, as text"
wtxt = world(*[rep(F.code_of(i, 15), 64, 0.5 + i * 0.05, runs=[r]) for i, r in enumerate(txt)])
f1 = F.FakeWCL(wtxt)
rc, out = hour(t, f1)
h1 = t.health()
f2 = F.FakeWCL(wtxt)
hour(t, f2)
check(h1["stopped"] == "errors" and len(f1.asked("summary")) == 24 and f2.asked("summary") == [] and len(P.raw_keys()) == 24
      and len(t.done()) == 24 and all(v[0] == "FAILED" for v in t.done().values()),
      f"a table as text: 24 answers held and marked FAILED; the next hour asks none of them: {len(f2.asked('summary'))}")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 8b. a name UTF-8 cannot hold. JSON allows a lone surrogate (\ud800 escaped, its pair missing); a name holding one stops no
#     write: the raw journal keeps it as its escape, every other file writes "?"
# ---------------------------------------------------------------------------------------------------------

t = Tree()
sur = [a_run(700 + i) for i in range(10)]
tsur = F.make_table(sur[7])
p0 = tsur["data"]["playerDetails"]["dps"][0]
p0["name"] = "Zu\ud800ka"
item0 = next(g for g in p0["combatantInfo"]["gear"] if g.get("id") and g["slot"] == 0)
item0["id"], item0["name"] = 299_999, "Blade of \udfff"
for ent in tsur["data"]["damageDone"] + tsur["data"]["healingDone"] + tsur["data"]["composition"]:
    if ent["id"] == p0["id"]:
        ent["name"] = p0["name"]
sur[7]["table"] = tsur
wsur = world(*[rep(F.code_of(i, 16), 64, 0.5 + i * 0.1, runs=[r]) for i, r in enumerate(sur)])
f1 = F.FakeWCL(wsur)
rc, out = hour(t, f1)
h = t.health()
f2 = F.FakeWCL(wsur)
hour(t, f2)
code7 = F.code_of(7, 16)
back = [r for r in P.read_jsonl(src.RAW_FILE) if r.get("code") == code7]
names_sur = json.loads(src.NAMES_FILE.read_text(encoding="utf-8")) if src.NAMES_FILE.exists() else {"items": {}}
check(rc == 0 and (h["stopped"], h["runs.fetched"], h["runs.left"]) == ("done", "10", "0") and "::warning::" not in out
      and f2.asked("summary") == [] and len(t.csv()) == 50,
      f"surrogate: all ten runs journaled once, the hour done, the CSV written; the next hour asks nothing: {h['stopped']} {h['runs.fetched']}")
check(len(back) == 1 and back[0]["table"] == tsur, "surrogate: the raw journal holds the answer as it came: read back, it is that table")
check([r["character"] for r in t.rows() if r["report_code"] == code7 and r["character"].startswith("Zu")] == ["Zu?ka"]
      and names_sur["items"].get("299999", {}).get("n") == "Blade of ?" and "Zu?ka" in set(t.csv()["character"]),
      f"surrogate: the rows, the CSV and the names write '?' for it: {names_sur['items'].get('299999')}")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 9. the reserve
# ---------------------------------------------------------------------------------------------------------


class StubClient:
    def __init__(self, raises=None):
        self.calls, self.raises = [], list(raises or [])

    def query(self, gql, est_cost=0.0, fail_after=None):
        self.calls.append((gql, est_cost, fail_after))
        if self.raises:
            e = self.raises.pop(0)
            if e is not None:
                raise e
        return {"reportData": {}}


def stub_hour(spent, observed=True, raises=None, minutes=10, reserve=5500.0):
    W.QUOTA = W._Quota()
    W.QUOTA.limit, W.QUOTA.spent, W.QUOTA.observed = 18000.0, spent, observed
    return P.Hour({"reserve": reserve}, StubClient(raises), time.time() + minutes * 60)


def stopped_by(h, est=10.0, **kw):
    try:
        quiet(P.ask, h, "{ q }", est, **kw)
    except P.Stop as s:
        return s.why
    return None


hq = stub_hour(CEILING - 5500 - 10)
check(stopped_by(hq) == "reserve" and hq.client.calls == [], "reserve: at spent + reservation + reserve = ceiling nothing is sent")
hq = stub_hour(CEILING - 5500 - 10 - 0.5)
check(stopped_by(hq) is None and hq.client.calls == [("{ q }", 10.0, 2)], "reserve: one half point under it the request goes, with two tries")
hq = stub_hour(0.0, observed=False)
check(stopped_by(hq) == "reserve" and hq.client.calls == [], "reserve: with no reading of the account's points nothing is sent, however empty the hour")
hq = stub_hour(0.0, minutes=-1)
check(stopped_by(hq) == "deadline" and hq.client.calls == [], "clock: past its minutes nothing is sent")
hq = stub_hour(0.0, raises=[RuntimeError("boom"), None, RuntimeError("a"), RuntimeError("b")])
got = [quiet(P.ask, hq, "{ q }", 1.0) is None, quiet(P.ask, hq, "{ q }", 1.0) is not None, quiet(P.ask, hq, "{ q }", 1.0) is None,
       stopped_by(hq, 1.0)]
check(got == [True, True, True, "errors"], f"failed requests: one is survived, an answer resets the count, two in a row stop: {got}")
hq = stub_hour(0.0, raises=[W.QuotaDeadline("quota reset 1820s away, cap 20s")])
check(stopped_by(hq) == "reserve", "a client that stops instead of waiting for the window ends the collection")
# a failure that is not counted (a run asked alone after its shared request failed) is not one of the two in a row
hq = stub_hour(0.0, raises=[RuntimeError("a"), RuntimeError("b"), RuntimeError("c"), RuntimeError("d")])
got = [stopped_by(hq, 1.0, sends=1, counted=False), stopped_by(hq, 1.0, sends=1, counted=False), hq.fails_row, hq.n["requests.failed"],
       stopped_by(hq, 1.0), stopped_by(hq, 1.0)]
check(got == [None, None, 0, 2, None, "errors"] and [c[2] for c in hq.client.calls] == [1, 1, 2, 2],
      f"failed requests: one sent once and not counted never ends the hour; it is still counted as failed: {got}")
# the switch's own reserve: 100 is 100, nothing is nothing, and the ceiling itself is never reached
hq = stub_hour(CEILING - 100 - 10, reserve=100.0)
check(stopped_by(hq) == "reserve" and hq.client.calls == [], "reserve of 100: at spent + reservation + 100 = ceiling nothing is sent")
hq = stub_hour(CEILING - 100 - 10 - 0.5, reserve=100.0)
check(stopped_by(hq) is None and len(hq.client.calls) == 1, "reserve of 100: one half point under it the request goes")
hq = stub_hour(CEILING - 10, reserve=0.0)
check(stopped_by(hq) == "reserve" and hq.client.calls == [], "reserve of 0: a request whose reservation would reach the ceiling is not sent")
hq = stub_hour(CEILING - 10 - 0.5, reserve=0.0)
check(stopped_by(hq) is None and len(hq.client.calls) == 1, "reserve of 0: one half point under the ceiling it goes")

t = Tree()
kept = {}
for label, doc in (("100", switch(reserve=100)), ("0", switch(reserve=0)), ("-5", switch(reserve=-5)), ("7000.5", switch(reserve=7000.5)),
                   ("absent", {k: v for k, v in switch().items() if k != "reserve"}), ("text", switch(reserve="lots")),
                   ("null", switch(reserve=None)), ("a flag", switch(reserve=True)), ("a list", switch(reserve=[100]))):
    t.set_switch(doc)
    kept[label] = P.Hour(src.read_switch(log=lambda *_: None), None, 0.0).reserve
check(kept == {"100": 100.0, "0": 0.0, "-5": 0.0, "7000.5": 7000.5, "absent": 5500.0, "text": 5500.0, "null": 5500.0, "a flag": 5500.0, "a list": 5500.0},
      f"reserve: the hour keeps what the switch names (100 is 100, nothing is nothing); a switch naming none, or no number, keeps 5,500: {kept}")
t.close()

for label, doc in (("names none", {k: v for k, v in switch().items() if k != "reserve"}), ("names text", switch(reserve="lots"))):
    t = Tree(doc)
    fake = F.FakeWCL(world(*twenty), spent=CEILING - 5500 - 4)
    rc, out = hour(t, fake)
    h = t.health()
    check(rc == 0 and fake.requests == [] and fake.probes == 1 and h["stopped"] == "reserve",
          f"reserve, a switch that {label}: an hour the live run left at ceiling - 5,504 gets no request (a list page is reserved at 5): {kinds(fake)} {h['stopped']}")
    check(h["points.start"] == f"{CEILING - 5504:.0f}" and h["points.spent"] == "0", f"reserve, a switch that {label}: the reading is reported, nothing spent")
    t.close()

t = Tree(switch(reserve=100))           # the same hour under a switch that names 100: it is collected
fake = F.FakeWCL(world(*twenty), spent=CEILING - 5500 - 4)
seen_cost.clear()
W.WCLClient.query = spy_query
try:
    rc, out = hour(t, fake)
finally:
    W.WCLClient.query = real_query
h = t.health()
check(h["stopped"] == "done" and h["runs.fetched"] == "20" and kinds(fake) == {"list": 2, "fights": 2, "summary": 3}
      and all(obs and sp + est + 100 < CEILING for _q, est, _fa, sp, obs in seen_cost),
      f"reserve of 100: the hour the standing reserve would refuse is collected whole: {kinds(fake)} {h['stopped']}")
t.close()

t = Tree(switch(reserve=100))           # and it stops at its own line: 100 under the ceiling
fake = F.FakeWCL(world(*twenty), spent=CEILING - 100 - 4)
rc, out = hour(t, fake)
check(fake.requests == [] and t.health()["stopped"] == "reserve" and "100 kept under the ceiling" in out,
      f"reserve of 100: at ceiling - 104 nothing is sent, by the collector's own reserve: {kinds(fake)}")
t.close()

# A reserve of nothing: the stage may spend up to the hour's ceiling, and a request is still never sent when
# spent + its reservation would reach it. (The client keeps its own 400 points under the ceiling besides, as it
# does for every collector: that is what ends this hour.)
t = Tree(switch(reserve=0))
fake = F.FakeWCL(world(*twenty), spent=CEILING - 460)
seen_cost.clear()
W.WCLClient.query = spy_query
try:
    rc, out = hour(t, fake)
finally:
    W.WCLClient.query = real_query
h = t.health()
sent = [(est, sp) for q, est, _fa, sp, obs in seen_cost]
check(kinds(fake) == {"list": 2, "fights": 2} and h["stopped"] == "reserve" and fake.spent < CEILING and rc == 0,
      f"reserve of 0: requests go while the account stands 460 under the ceiling, far inside the standing reserve: {kinds(fake)} {h['stopped']}")
check(len(sent) == 5 and all(sp + est < CEILING for est, sp in sent[:4]) and int(h["runs.left"]) == 20 and W.QUOTA.spent + 48.8 < CEILING,
      f"reserve of 0: no request was sent whose reservation would have reached the ceiling; the request of eight is refused by the client's margin: {sent}")
t.close()

t = Tree()
fake = F.FakeWCL(world(*twenty), spent=CEILING - 5500 - 60)
seen_cost.clear()
W.WCLClient.query = spy_query
try:
    rc, out = hour(t, fake)
finally:
    W.WCLClient.query = real_query
h = t.health()
check(seen_cost and all(obs and sp + est + 5500 < CEILING for _q, est, _fa, sp, obs in seen_cost),
      "reserve: every request that was sent had spent + its reservation + 5,500 under the ceiling, on a reading")
check(h["stopped"] == "reserve" and int(h["runs.left"]) > 0 and fake.spent < CEILING - 5500 + 49,
      f"reserve: the collection stops with runs left and the account under ceiling - reserve (+ one request's lag): {fake.spent:.0f}")
t.close()

t = Tree()
fake = F.FakeWCL(world(*twenty), spent=0.0)
fake.probe_fails = True
rc, out = hour(t, fake)
h = t.health()
check(rc == 0 and fake.requests == [] and fake.probes == W.PROBE_ATTEMPTS and h["stopped"] == "reserve" and h["points.start"] == "unknown",
      f"blind: the probe fails, the governor has no reading, not one request is sent: {kinds(fake)} {h['stopped']}")
print(f"reserve   : nothing at spent + reservation + reserve = {CEILING:,.0f}; nothing blind; a switch that names 100 keeps 100, "
      f"one that names 0 keeps nothing, one that names none keeps 5,500")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 10. the clock: its minutes, the period it follows (52 and 42 minutes of an hourly job), a late start, a client
#     that stops instead of waiting
# ---------------------------------------------------------------------------------------------------------

s0 = 1_000_000.0
check(P.clock(s0, 8, {}) == (s0 + 480, False), "clock: the switch's minutes when no job start is given")
check(P.clock(s0, 12, {"JOB_START": str(s0 - 41 * 60)}) == (s0 + 11 * 60, False), "clock: never past 52 minutes into the job")
check(P.clock(s0, 8, {"JOB_START": str(s0 - 30 * 60)}) == (s0 + 480, False), "clock: its own minutes when the job leaves room")
check(P.clock(s0, 8, {"JOB_START": str(s0 - 42 * 60 - 1)})[1] is True and P.clock(s0, 8, {"JOB_START": str(s0 - 42 * 60)})[1] is False,
      "clock: late when started more than 42 minutes into the job")
check(P.clock(s0, 8, {"JOB_START": "soon"}) == (s0 + 480, False) and P.clock(s0, 8, {"JOB_START": "0"}) == (s0 + 480, False),
      "clock: a job start that is not a time is not used")
check(P.clock(s0, 45, {"JOB_START": str(s0 - 5 * 60)}) == (s0 + 45 * 60, False) and P.clock(s0, 45, {"JOB_START": str(s0 - 10 * 60)}) == (s0 + 42 * 60, False),
      "clock: forty-five minutes fit an hourly job that is five minutes old; in one ten minutes old they end at minute 52")


def at(period, into_job_s, minutes=8):
    """(seconds from now to the last request, late) for a collection started this far into a job of this period."""
    end, late = P.clock(s0, minutes, {"JOB_START": str(s0 - into_job_s), "PERIOD_MIN": str(period)})
    return end - s0, late


# THE CLOCK FOLLOWS THE PERIOD: no request later than PERIOD_MIN - 8 minutes into the job, nothing collected when
# started later than PERIOD_MIN - 18
check(P.job_bounds({"PERIOD_MIN": "60"}) == (52 * 60, 42 * 60) and P.job_bounds({}) == (52 * 60, 42 * 60),
      f"period 60, and no period named: minutes 52 and 42, as before: {P.job_bounds({'PERIOD_MIN': '60'})}")
check(at(60, 41 * 60, 45) == (11 * 60, False) and at(60, 42 * 60) == (480, False) and at(60, 42 * 60 + 1) == (480, True)
      and at(60, 50 * 60) == (120, True), "period 60: the last request at minute 52, late after minute 42")
check(P.job_bounds({"PERIOD_MIN": "30"}) == (22 * 60, 12 * 60), f"period 30: minutes 22 and 12: {P.job_bounds({'PERIOD_MIN': '30'})}")
check(at(30, 5 * 60) == (480, False) and at(30, 5 * 60, 45) == (17 * 60, False) and at(30, 12 * 60) == (480, False)
      and at(30, 12 * 60 + 1) == (480, True) and at(30, 20 * 60) == (120, True),
      "period 30: the last request at minute 22 whatever the switch's minutes, late after minute 12")
check(P.job_bounds({"PERIOD_MIN": "15"}) == (7 * 60, -3 * 60), f"period 15: minute 7, and no minute to start in: {P.job_bounds({'PERIOD_MIN': '15'})}")
check(at(15, 0) == (7 * 60, True) and at(15, 60) == (6 * 60, True) and at(15, 0, 45) == (7 * 60, True),
      "period 15: a collection is late from the job's first second, so nothing is collected under such a burst")
check(all(P.job_bounds({"PERIOD_MIN": v}) == (52 * 60, 42 * 60) for v in ("", "soon", "0", "-30", "nan", "inf", "1e999", "6 0"))
      and P.job_bounds({"PERIOD_MIN": " 30 "}) == (22 * 60, 12 * 60) and P.job_bounds({"PERIOD_MIN": "22.5"}) == (14.5 * 60, 4.5 * 60),
      "period: one that is absent, not a number or not above zero is the hourly period")

t = Tree()
ck = Clock()
fake = F.FakeWCL(world(*twenty))
fake.on_answer = lambda req: ck.advance(25)
rc, out = hour(t, fake, argv=["--minutes", "1"], clock=ck)
h = t.health()
check(rc == 0 and len(fake.requests) == 3 and h["stopped"] == "deadline" and int(h["runs.left"]) > 0,
      f"deadline: with one minute and 25 s a request, the fourth request is not sent: {len(fake.requests)} {h['stopped']}")
check(src.PARS_FILE.exists() and h["rows"] == "0" and "wall_s" in h, "deadline: the export still runs")
t.close()

for minutes, want in ((99, 45), (45, 45), (12.5, 12.5), (0.01, 1), (5, 5)):
    t = Tree()
    ck = Clock()
    hour(t, F.FakeWCL({}), argv=["--minutes", str(minutes)], clock=ck)
    check(t.health()["deadline"] == retention.iso((ck.t + want * 60) * 1000), f"--minutes {minutes} is clamped to {want}")
    t.close()
for minutes, want in ((99, 45), (45, 45), (0, 1), ("eight", 8), (None, 8)):        # and so are the switch's own
    t = Tree(switch(minutes=minutes))
    ck = Clock()
    hour(t, F.FakeWCL({}), clock=ck)
    check(t.health()["deadline"] == retention.iso((ck.t + want * 60) * 1000), f"the switch's minutes {minutes!r} are {want}")
    t.close()
# the hour itself under a burst: its deadline is the period's, and past the period's late line nothing is asked
t = Tree(switch(minutes=45))
ck = Clock()
fake = F.FakeWCL(world(*twenty[:3]))
rc, out = hour(t, fake, clock=ck, env={"JOB_START": str(ck.t - 5 * 60), "PERIOD_MIN": "30"})
h = t.health()
check(h["deadline"] == retention.iso((ck.t + 17 * 60) * 1000) and h["stopped"] == "done" and h["runs.fetched"] == "3",
      f"period 30: a collection started at minute 5 with 45 minutes asked for may send its last request at minute 22: {h['deadline']}")
for period, into, late in ((30, 13, True), (30, 11, False), (15, 0, True), (60, 13, False), ("", 43, True), ("", 41, False)):
    t2 = Tree()
    fake = F.FakeWCL(world(*twenty[:3]))
    rc, out = hour(t2, fake, env={"JOB_START": str(time.time() - into * 60), "PERIOD_MIN": str(period)})
    h = t2.health()
    check(rc == 0 and (h["stopped"] == "late") == late and (fake.requests == [] and fake.probes == 0) == late,
          f"period {period or 'not named'}, started {into} minutes into the job: {'nothing is asked' if late else 'collected'}: {h['stopped']} {kinds(fake)}")
    t2.close()
t.close()

t = Tree()
first = F.FakeWCL(world(*twenty[:6]))
first.no_table = {(twenty[4]["code"], 1), (twenty[5]["code"], 1)}       # two runs are left waiting
hour(t, first)
before_rows = t.health()["rows"]
src.CSV_FILE.unlink()
fake = F.FakeWCL(world(*twenty))
rc, out = hour(t, fake, env={"JOB_START": str(time.time() - 43 * 60)})
h = t.health()
check(rc == 0 and fake.requests == [] and fake.probes == 0 and h["stopped"] == "late" and "::warning::" not in out,
      f"late: started 43 minutes into the job, nothing is asked, not even the probe: {kinds(fake)} {h['stopped']}")
check(src.CSV_FILE.exists() and h["rows"] == before_rows == "20" and h["runs.left"] == "2" and h["points.start"] == "unknown",
      f"late: the export still runs from what is held; the two runs that wait go on waiting: {h['rows']}, {h['runs.left']}")
check({k: h.get(k) for k in ("batch", "runs.tried", "folio.dropped")} == {"batch": "8", "runs.tried": "2", "folio.dropped": "0"},
      f"late: the batch, the runs holding a try (the two answered without a table, a try each) and the lost Folios are written all "
      f"the same: {[h.get(k) for k in ('batch', 'runs.tried', 'folio.dropped')]}")
t.close()

t = Tree()
fake = F.FakeWCL(world(*twenty))
# 429 (Retry-After an hour) three times, then 500: a client that does not stop at the first 429 but polls it (its sleeps are
# not waited for here) fails this case in seconds with more requests, instead of hanging the suite on a tight loop
fake.rule = lambda req: (429 if len(fake.of("summary")) <= 3 else 500) if req["kind"] == "summary" else None
deadlines = []


def spy_deadline(self, gql, variables=None, est_cost=15.0, fail_after=None):
    deadlines.append(W.QUOTA.deadline)
    return real_query(self, gql, variables=variables, est_cost=est_cost, fail_after=fail_after)


os.environ["WCL_MAX_SLEEP_S"] = "480"       # the live Fetch step's value: the collector caps it at 20 for itself
W.WCLClient.query = spy_deadline
try:
    rc, out = hour(t, fake)
    kept_env = os.environ.get("WCL_MAX_SLEEP_S")
finally:
    os.environ.pop("WCL_MAX_SLEEP_S", None)
    W.WCLClient.query = real_query
h = t.health()
check(rc == 0 and len(fake.of("summary")) == 1 and h["stopped"] == "reserve",
      f"HTTP 429: the client stops instead of sleeping for the window, the collection ends: {len(fake.of('summary'))} {h['stopped']}")
check(src.PARS_FILE.exists() and src.FETCH_HEALTH.exists() and (src.SEED_DIR / "reports.json.gz").exists(), "HTTP 429: the export and the seed still run")
check(len(deadlines) == 5 and all(d is not None and retention.iso(d * 1000) == h["deadline"] for d in deadlines),
      f"the governor's deadline is the hour's own clock on every request, so a 429 with a short Retry-After is never polled past "
      f"it: {[None if d is None else retention.iso(d * 1000) for d in deadlines][:2]} against {h['deadline']}")
check(W.QUOTA.deadline is None and W.QUOTA.honour_env_sleep_cap is False and kept_env == "480",
      "the governor's deadline, its sleep rule and WCL_MAX_SLEEP_S are put back when the collection is over")
t.close()

# A STOP SIGNAL (the step's timeout, a cancel), raised here by the test itself when the first Summary request has been answered:
# that answer is journaled, nothing more is sent, and the prune, the export, the seed and the health lines still come
t = Tree()
fake = F.FakeWCL(world(*twenty))
sig = {}


def signal_now(where):
    """SIGTERM to this process, when the collector's own handler is the one installed (the default would end the test)."""
    sig["at"] = len(fake.requests)
    if callable(signal.getsignal(signal.SIGTERM)):
        os.kill(os.getpid(), signal.SIGTERM)
    else:
        sig["no handler"] = where


fake.on_answer = lambda req: signal_now("on answer") if req["kind"] == "summary" and "at" not in sig else None
rc, out = hour(t, fake)
h = t.health()
check(rc == 0 and "no handler" not in sig and sig.get("at") == len(fake.requests) == 5 and h["stopped"] == "deadline"
      and h["runs.fetched"] == "8" and src.CSV_FILE.exists() and len(t.csv()) == 40 and "signal 15 received" in out
      and all((src.SEED_DIR / n).exists() for n, _d in src.SEED_FILES) and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL,
      f"stop signal: the collector's handler is installed while it runs; the answer in hand is journaled and nothing more is sent; "
      f"stopped=deadline, the CSV, the seed and the health lines written; the handler put back after: {sig} {kinds(fake)} {h.get('stopped')}")
t.close()
# the same signal while the client waits to send again a request that has just failed: the second send is not made (the kill that
# follows a signal by ten seconds would take its paid answer with it)
t = Tree()
fake = F.FakeWCL(world(*twenty))
fake.rule = lambda req: 502 if req["kind"] == "summary" and len(fake.of("summary")) == 2 else None
sig = {}
W.time.sleep = lambda s: signal_now("back-off") if any(r["fault"] for r in fake.of("summary")) and "at" not in sig else None
try:
    rc, out = hour(t, fake)
finally:
    W.time.sleep = lambda s: None
h = t.health()
check(rc == 0 and "no handler" not in sig and sig.get("at") == len(fake.requests) == 6 and faults(fake.of("summary")) == [None, 502]
      and h["stopped"] == "deadline" and h["runs.fetched"] == "8" and src.CSV_FILE.exists(),
      f"stop signal in the client's back-off after a 502: the request is not sent a second time, the hour ends there: "
      f"{sig} {faults(fake.of('summary'))} {h.get('stopped')}")
print("clock     : its minutes (clamped 1..45); the last request 8 minutes before the next slot and nothing started 18 "
      "before it (52 and 42 of 60, 22 and 12 of 30, nothing of 15); an HTTP 429 ends it; a stop signal ends it after the "
      "request in hand, and stops a second send")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 11. the switch turned off; exit status 0 whatever is raised
# ---------------------------------------------------------------------------------------------------------

for label, doc in (("enabled false", switch(enabled=False)), ("no file", None), ("not JSON", "{")):
    t = Tree(switch())
    if doc == "{":
        src.SWITCH_FILE.write_text("{")
    else:
        t.set_switch(doc)
    fake = F.FakeWCL(world(*twenty))
    rc, out = hour(t, fake)
    h = t.health()
    files = sorted(str(p.relative_to(t.root)) for p in t.root.rglob("*") if p.is_file() and p != src.SWITCH_FILE)
    check(rc == 0 and fake.requests == [] and fake.probes == 0, f"switch off ({label}): no request, not even the probe")
    check(h.get("enabled") == "0" and h.get("stopped") == "disabled" and files == ["data/processed/ptr/data/processed/fetch_health.txt"],
          f"switch off ({label}): health says disabled and nothing else is written: {files}")
    t.close()

for label, name in (("the sweep", "sweep"), ("the prune", "prune"), ("the export", "export"), ("the seed", "write_seed")):
    t = Tree()
    real = getattr(P, name)

    def boom(*a, **k):
        raise KeyError(f"injected in {label}")

    setattr(P, name, boom)
    try:
        rc, out = hour(t, F.FakeWCL(world(*twenty[:3])))
    finally:
        setattr(P, name, real)
    h = t.health()
    check(rc == 0 and "::warning::" in out and "injected" in out, f"exception in {label}: a warning and exit status 0")
    if name == "sweep":
        check(h["stopped"] == "errors" and src.PARS_FILE.exists(), "exception in the sweep: stopped=errors, the export still runs")
    if name == "prune":
        check(h["stopped"] == "done" and h["rows"] == "15", "exception in the prune: the export still runs")
    if name == "export":
        check(h["stopped"] == "done" and h["runs.fetched"] == "3", "exception in the export: the health file is still written")
    t.close()

t = Tree()
real_token = W.get_token


def no_token(session):
    sys.exit("no WCL credentials: set WCL_TOKEN or WCL_CLIENT_ID/WCL_CLIENT_SECRET")


point_at(t.root)
W.QUOTA = W._Quota()
W.get_token = no_token
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        rc = P.main([])
finally:
    W.get_token = real_token
check(rc == 0 and "::warning::" in buf.getvalue() and t.health()["stopped"] == "errors",
      "the client's exit on missing credentials is caught: a warning, stopped=errors, exit status 0")
print("faults    : switch off -> disabled, 0 requests; an exception in any stage, the client's own exit -> warning, exit 0")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 12. the timer from the ratings, and every verdict rule
# ---------------------------------------------------------------------------------------------------------


def rated(dungeon, level, under, par, **kw):
    ms = int(round(par * (1.0 - under) * 1000))
    return {"dungeon": dungeon, "key_level": level, "keystone_ms": ms, "rating": F.rating_for(level, ms, par), **kw}


A = [rated("A", lv, u, 1920) for lv, u in ((15, -0.05), (12, -0.2), (17, -0.39), (10, 0.03), (11, 0.1), (12, 0.25), (15, 0.39), (19, 0.17))]
pars, disagree = quiet(P.find_pars, A)
check(pars == {"A": {"s": 1920, "n_over": 3, "n_in": 5, "lo": pars["A"]["lo"], "hi": pars["A"]["hi"], "off": 0}} and disagree == []
      and 1919.4 <= pars["A"]["lo"] <= pars["A"]["hi"] <= 1920.6,
      f"timer: found exactly from three over-time and five in-time runs of +10 to +19: {pars}")
silent = [rated("B", 15, 0.45, 1980), rated("B", 12, -0.5, 1980), rated("B", 9, 0.1, 1980), dict(rated("B", 15, 0.1, 1980), rating=None),
          {"dungeon": "B", "key_level": 9, "keystone_ms": 1_700_000, "rating": 312.5}]
check(quiet(P.find_pars, silent) == ({}, []), "timer: a rating at its cap or its floor, a key under +10 and an unrated key name no timer")
check(P.par_candidate(9, 1_700_000, 312.5) is None and P.par_candidate(10, 1_700_000, 312.5)[0] == "over",
      "timer: a +9 rated 312.5 is a timed +9, not an over-time key: it names nothing")
check(P.par_candidate(15, 1_800_000, 430.37) is None and P.par_candidate(15, 1_800_000, 400.37) is None
      and P.par_candidate(15, 1_800_000, 304.37) is None and P.par_candidate(15, 1_800_000, 412.37)[0] == "in",
      "timer: a rating that is neither in the over-time band nor within fifteen points above its level's base names nothing")
camps = [rated("C", 15, u, 1920) for u in (0.1, 0.2, -0.1)] + [rated("C", 15, u, 1980) for u in (0.1, 0.2, -0.1)]
pars, disagree = quiet(P.find_pars, camps + A)
check(disagree == ["C"] and "C" not in pars and pars["A"]["s"] == 1920, f"timer: a dungeon whose runs name two timers has none: {disagree}")
nine = [rated("D", 15, u, 2040) for u in (0.02, 0.05, 0.1, 0.15, 0.2, -0.05, -0.1, -0.2, -0.3)]
whole_log = {"dungeon": "D", "key_level": 17, "keystone_ms": 1_954_000, "rating": 442.0}       # the log of 2026-12-20
check(P.par_candidate(17, 1_954_000, 442.0) is None and P.par_candidate(17, 1_954_000, 441.97) is not None
      and quiet(P.find_pars, [whole_log]) == ({}, []),
      "timer: a rating in whole points names no timer (taken at its word it would say 34:24 for a dungeon of 34:00)")
pars, disagree = quiet(P.find_pars, nine + [whole_log, {"dungeon": "D", "key_level": 15, "keystone_ms": 1_810_000, "rating": 412.37}])
check(pars["D"]["s"] == 2040 and pars["D"]["off"] == 1 and pars["D"]["n_in"] == 6 and pars["D"]["n_over"] == 4 and disagree == []
      and 2039.4 <= pars["D"]["lo"] <= pars["D"]["hi"] <= 2040.6,
      f"timer: one run in ten that names another timer does not take the timer away; it is counted, lo and hi are the others': {pars['D']}")
check(quiet(P.find_pars, [rated("E", 15, 0.1, 1920), rated("E", 15, 0.1, 1980)]) == ({}, ["E"]), "timer: two runs that disagree give none")

V = P.verdict
PAR = 1920
check(V(15, 1_900_000, 412.0, PAR) == "timed" and V(15, 1_930_000, 319.0, PAR) == "none", "verdict: with a timer the clock decides")
check(V(15, 1_900_000, None, PAR) == "timed" and V(7, 1_930_000, None, PAR) == "none" and V(9, 1_900_000, 250.0, PAR) == "timed",
      "verdict: with a timer an unrated key and a key under +10 have a verdict too")
check(V(15, 1_920_400, 410.01, PAR) == "timed" and V(15, 1_919_600, 319.99, PAR) == "none",
      "verdict: within a second of the timer the rating decides")
check(V(15, 1_921_001, 410.01, PAR) == "none" and V(15, 1_918_999, 319.99, PAR) == "timed",
      "verdict: one millisecond outside that second the clock decides")
check(V(15, 1_920_400, None, PAR) == "none" and V(9, 1_920_400, 300.0, PAR) == "none", "verdict: within the second, no usable rating: the clock")
check(V(10, 1_920_300, 320.0, PAR) == "timed" and V(10, 1_919_900, 319.99, PAR) == "none", "verdict: at +10 a rating of 320 is in time, 319.99 is not")
check(V(11, 1_920_300, 327.51, PAR) == "timed" and V(11, 1_919_900, 327.5, PAR) == "none", "verdict: from +11 the line is 327.5")
check(V(11, 2_500_000, 341.0, None) == "timed" and V(17, 1_000_000, 310.0, None) == "none", "verdict: no timer, rated +11 or above: the rating")
check(V(10, 2_500_000, 320.0, None) == "timed" and V(10, 1_000_000, 319.99, None) == "none", "verdict: no timer, rated +10: 320 and above is in time")
check(V(9, 1_000_000, 300.0, None) == "" and V(15, 1_000_000, None, None) == "" and V(15, 1_000_000, 0, None) == "",
      "verdict: no timer and a key under +10 or without a rating: not known")
D = P.clock_and_rating_disagree
check(D(15, 1_800_000, 310.0, PAR) and D(15, 2_000_000, 412.0, PAR) and not D(15, 1_800_000, 412.0, PAR)
      and not D(15, 1_920_400, 412.0, PAR) and not D(9, 1_800_000, 250.0, PAR) and not D(15, 1_800_000, None, PAR) and not D(15, 1_800_000, 310.0, None),
      "disagreement: a rated +10 or above more than a second from the timer whose rating says the opposite")

t = Tree()
mix = [a_run(400 + i, enc=e, level=lv, under=u) for i, (e, lv, u) in enumerate(
    [(63062, 15, 0.1), (63062, 12, -0.1), (63062, 10, 0.2), (162811, 16, 0.05), (162811, 11, -0.3), (112284, 15, -0.2),
     (112284, 9, 0.1), (60725, 15, 0.45), (161841, 15, 0.1), (161841, 15, -0.1)])]
mix[8]["rating"] = None                                    # The Underrot: one unrated, one rated run
odd = a_run(420, enc=162451, level=15, under=0.1)
odd2 = F.make_run(421, 162451, 15, odd["keystone_ms"] + 60_000, rating=odd["rating"])     # the same rating, a minute slower
wm = world(*[rep(F.code_of(i, 12), 64, 1.0 + i * 0.2, runs=[r]) for i, r in enumerate(mix + [odd, odd2])])
rc, out = hour(t, F.FakeWCL(wm))
h = t.health()
pars = json.loads(src.PARS_FILE.read_text())
check(pars["v"] == 1 and {d: p["s"] for d, p in pars["pars"].items()} == {"Thraegar's Stand": 1920, "Magisters' Terrace": 2040, "Sanguine Depths": 1980, "The Underrot": 1860},
      f"ptr_pars.json: the timers of the dungeons whose rated runs agree: {pars}")
check(all(list(p) == sorted(["s", "n_over", "n_in", "lo", "hi", "off"]) for p in pars["pars"].values()), "ptr_pars.json: s, n_over, n_in, lo, hi, off")
check(h.get("pars.disagree") == "Uldaman: Legacy of Tyr" and h["pars.found"] == "4" and "do not agree" in out,
      f"a dungeon whose runs disagree: no timer, a health line, a line in the log: {h.get('pars.disagree')}")
df = t.csv()
medal = {(r["dungeon"], r["key_level"]): r["medal"] for _, r in df.iterrows()}
check(medal[("Thraegar's Stand", 15)] == "timed" and medal[("Thraegar's Stand", 12)] == "none" and medal[("Thraegar's Stand", 10)] == "timed"
      and medal[("Magisters' Terrace", 16)] == "timed" and medal[("Magisters' Terrace", 11)] == "none",
      f"medal: timed / none from the clock against the found timer: {medal}")
check(medal[("Sanguine Depths", 9)] == "timed", "medal: a key under +10 gets its verdict from the clock where its dungeon has a timer")
check(medal[("The Stonecore", 15)] == "timed", "medal: no timer (its one run sits on the cap), rated +15: the rating")
check(set(df[df["dungeon"] == "The Underrot"]["medal"]) == {"timed", "none"} and set(df[df["dungeon"] == "Uldaman: Legacy of Tyr"]["medal"]) == {"timed"},
      "medal: an unrated run with a timer has a verdict; a dungeon without one falls back to the rating")
check(h["verdict.disagree"] == "0" and (h["runs.timed"], h["runs.over"], h["runs.no_verdict"]) == ("8", "4", "0"), f"verdicts counted: {h['runs.timed']}/{h['runs.over']}/{h['runs.no_verdict']}")
print("timers    : found exactly from ratings of both kinds; caps, floors, whole-point ratings and keys under +10 name "
      "none; two camps -> no timer; 1 stray in 10 is counted, not obeyed")
t.close()

# the real thing: the fight lists Warcraft Logs returned on 2026-12-21 (scripts/fixtures/ptr_fights.json)
fx = json.loads((ROOT / "scripts" / "fixtures" / "ptr_fights.json").read_text(encoding="utf-8"))
shift = NOW - 6 * 3_600_000 - max(r["startTime"] for r in fx["reports"])
real_world, first_copy = {}, {}
for n, r in enumerate(fx["reports"]):
    fights, at = [], 60_000
    for f in r["fights"]:
        ent = {k: f[k] for k in ("id", "encounterID", "keystoneLevel", "keystoneAffixes", "keystoneTime", "keystoneBonus", "kill", "rating")}
        start = at
        if f["kill"] and f["keystoneTime"]:
            sig = (f["encounterID"], f["keystoneLevel"], f["keystoneTime"])
            if sig in first_copy:           # the second upload of a run: the same players, its start a second and a half later
                run, abs_start = first_copy[sig]
                start = abs_start + 1_500 - (r["startTime"] + shift)
            else:
                run = F.make_run(900 + len(first_copy), f["encounterID"], f["keystoneLevel"], f["keystoneTime"], rating=f["rating"], fight_ms=f["fightLength"])
                first_copy[sig] = (run, r["startTime"] + shift + start)
            ent["_run"] = run
        ent["startTime"], ent["endTime"] = start, start + f["fightLength"]
        fights.append(ent)
        at = ent["endTime"] + 120_000
    for enc, count in (r.get("other_fights") or {}).items():
        for _ in range(count):
            fights.append(F.plain_fight(1000 + len(fights), int(enc), at, 150_000))
            at += 270_000
    real_world[r["code"]] = F.report(r["code"], r["zone"], r["startTime"] + shift, fights, r["region"])
t = Tree()
fake = F.FakeWCL(real_world)
rc, out = hour(t, fake)
h = t.health()
n_done = sum(1 for r in fx["reports"] for f in r["fights"] if f["kill"] and f["keystoneTime"])
check(len(fx["reports"]) == 24 and n_done == 15 and (h["reports.listed"], h["reports.read"], h["runs.found"], h["runs.distinct"], h["runs.fetched"]) == ("24", "24", "15", "13", "13"),
      f"real fight lists: 24 reports, 15 completed keys among 42 keystone fights, 13 runs after the two real duplicate pairs: {h['runs.found']}/{h['runs.distinct']}")
asked = set(fake.asked("summary"))
check({("CBWRfxX4PqaTKFA8", 1), ("aXwTPc3gzmNyV6AQ", 1)} <= asked and not ({("FKYxQk8r2vgPbCHy", 1), ("dMLrVNP42ptjq8Ax", 2)} & asked) and len(asked) == 13,
      f"real fight lists: of each pair of uploads one is asked for (the lowest key) and the other never: {sorted(asked)[:3]}")
check(h["other_encounters"] == "none", "real fight lists: the Calibration Chamber's own fights are not keystones and are not counted")
pars = json.loads(src.PARS_FILE.read_text())["pars"]
check(list(pars) == ["Thraegar's Stand"] and (pars["Thraegar's Stand"]["s"], pars["Thraegar's Stand"]["n_over"], pars["Thraegar's Stand"]["n_in"], pars["Thraegar's Stand"]["off"]) == (1920, 7, 5, 0)
      and 1919.7 <= pars["Thraegar's Stand"]["lo"] and pars["Thraegar's Stand"]["hi"] <= 1920.4,
      f"real ratings: seven over-time and five in-time runs of Thraegar's Stand name 32:00 within a third of a second: {pars}")
check((h["runs.timed"], h["runs.over"], h["runs.no_verdict"], h["verdict.disagree"], h["rows"]) == ("6", "7", "0", "0", "65"),
      f"real ratings: 6 in time, 7 over, no clock against its rating: {h['runs.timed']}/{h['runs.over']}/{h['verdict.disagree']}")
df = t.csv()
check(set(df[df["dungeon"] == "Magisters' Terrace"]["medal"]) == {"timed"} and set(df[df["report_code"] == "CBWRfxX4PqaTKFA8"]["medal"]) == {"timed"}
      and set(df[df["report_code"] == "WD9gQfBrwd16m2TA"]["medal"]) == {"none"},
      "real ratings: the whole-number log has no timer and is in time by its rating; 319.47 at 32:27 is over")
ts_par = pars["Thraegar's Stand"]       # named first: a backslash inside an f-string's braces is 3.12 syntax
print(f"real lists: 24 reports of 2026-12-21: 15 completed keys of 42 keystone fights, 13 runs; Thraegar's Stand 32:00 from "
      f"{ts_par['n_over']} over-time and {ts_par['n_in']} in-time ratings ({ts_par['lo']} .. {ts_par['hi']} s)")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 13. the export: columns, region, score, names, health keys; --stage export
# ---------------------------------------------------------------------------------------------------------

t = Tree(switch(region="PTR"))
wr = world(rep("RegA000000000001", 64, 1.0, runs=[a_run(501)], region="EU"), rep("RegB000000000001", 64, 2.0, runs=[a_run(502, level=9)], region="tw"),
           rep("RegC000000000001", 66, 3.0, runs=[a_run(503)], region=""))
rc, out = hour(t, F.FakeWCL(wr))
with gzip.open(src.CSV_FILE, "rt", encoding="utf-8") as fh:
    header = fh.readline().rstrip("\n").split(",")
live_csv = ROOT / "data" / "mythic_runs.csv.gz"
row_keys = list(rows_a[0])
if live_csv.exists():
    with gzip.open(live_csv, "rt", encoding="utf-8") as fh:
        live_header = fh.readline().rstrip("\n").split(",")
    check(header == live_header, f"CSV: its columns and their order are the committed live CSV's ({len(live_header)}): {header}")
    check(row_keys == live_header, "CSV: and those are the keys of a parse_summary row")
else:
    print("note      : data/mythic_runs.csv.gz is not in this tree; the columns are held against a parse_summary row only")
check(header == row_keys and len(header) == 35 and "report_region" not in header, f"CSV: the 35 keys of a parse_summary row, no report_region: {len(header)}")
df = t.csv()
check(set(df["region"]) == {"PTR"}, f"CSV: every row carries the switch's region: {set(df['region'])}")
jr = t.rows()
check({(r["report_code"], r["report_region"], r["region"]) for r in jr} ==
      {("RegA000000000001", "EU", "EU"), ("RegB000000000001", "TW", "TW"), ("RegC000000000001", "", "")},
      "journal row: report_region is the report's region (its uploader's), upper case, empty when the report has none")
check(list(jr[0])[:35] == row_keys and list(jr[0])[35:] == ["report_region"], "journal row: a parse_summary row and report_region after it")
by_code = {r["report_code"]: r for _, r in df.iterrows()}
check(float(by_code["RegA000000000001"]["score"]) == wr["RegA000000000001"]["fights"][0]["rating"] and by_code["RegB000000000001"]["score"] == "",
      "CSV: score is the in-game rating, empty for a run that has none")
check(by_code["RegB000000000001"]["medal"] in ("", "timed") and set(df["medal"]) <= {"timed", "none", ""}, "CSV: medal is timed, none or empty")
check(all(by_code[c]["exec"] == 0 and by_code[c]["kicks"] == "" for c in by_code), "CSV: no execution bundle on a test-realm row")
h = t.health()
REQUIRED = ["enabled", "reports.listed", "reports.read", "reports.unread", "reports.grown", "runs.found", "runs.distinct", "runs.pending",
            "runs.fetched", "runs.failed", "runs.left", "rows", "points.start", "points.end", "points.spent", "stopped", "wall_s",
            "restored_from_seed", "folio.asked", "folio.answered", "other_encounters"]
text = src.FETCH_HEALTH.read_text()
check(text.startswith("fetched_at=20") and all(text.count(f"\n{k}=") == 1 for k in REQUIRED), f"health: fetched_at first, then every required key once: {[k for k in REQUIRED if text.count(chr(10) + k + '=') != 1]}")
check(not any(k.startswith("sweep.") or k == "export.rows" for k in h), "health: no key begins with sweep. and none is export.rows")
check(h["stopped"] in ("done", "reserve", "deadline", "late", "errors", "disabled") and h["enabled"] == "1" and h["rows"] == "15"
      and h["runs.pending"] == "3" and h["runs.fetched"] == "3" and h["runs.left"] == "0", f"health: the values of an ordinary hour: {h}")
names = json.loads(src.NAMES_FILE.read_text())
worn = {}
for line in P.read_jsonl(src.RAW_FILE):
    for role in ("tanks", "healers", "dps"):
        for pl in line["table"]["data"]["playerDetails"][role]:
            for g in pl["combatantInfo"]["gear"]:
                if g["id"]:
                    worn[str(g["id"])] = {"n": g["name"], "q": g["quality"], "ic": g["icon"]}
check(sorted(names) == ["enchants", "items"] and names["items"] == worn and len(worn) > 20,
      f"ptr_names.json: every gear entry of the raw answers, id -> {{n, q, ic}} as the log gives them: {len(names['items'])} items")
check(all(isinstance(v, str) and v.startswith("Enchant ") for v in names["enchants"].values()) and "8801" in names["enchants"]
      and "0" not in names["items"], f"ptr_names.json: enchants id -> name, a test-realm enchant among them: {len(names['enchants'])}")
# the export's own rules: the last copy of a (report, fight, character, server) stands; a row dated before the window
# is left out even when the prune has not run
point_at(t.root)
first = jr[0]
with src.PLAYERS_FILE.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({**first, "dps": 1.5, "deaths": 42}, ensure_ascii=False) + "\n")
    fh.write(json.dumps({**first, "character": "Longgone", "report_code": "Gone000000000099", "started_at": NOW - 40 * DAY}, ensure_ascii=False) + "\n")
facts = quiet(P.export, switch())
df2 = t.csv()
mine = df2[(df2["report_code"] == first["report_code"]) & (df2["character"] == first["character"])]
check(len(df2) == 15 and len(mine) == 1 and float(mine.iloc[0]["dps"]) == 1.5 and int(mine.iloc[0]["deaths"]) == 42,
      f"export: the last copy of a player's row of a run stands: {len(df2)} rows, dps {mine.iloc[0]['dps'] if len(mine) else '?'}")
check("Longgone" not in set(df2["character"]) and facts["rows"] == 15, "export: a row dated before the window is not exported, pruned or not")
src.PLAYERS_FILE.write_bytes(b"")
kept = src.CSV_FILE.read_bytes()
facts = quiet(P.export, switch())
check(facts["rows"] == 0 and not src.CSV_FILE.exists(), "export: with no row held, a CSV left from before is removed, not left to be built")
src.CSV_FILE.write_bytes(kept)
src.PLAYERS_FILE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in jr), encoding="utf-8")
# --stage export: no request, the health lines of the last collection untouched
health_before, csv_before = src.FETCH_HEALTH.read_bytes(), sha(src.CSV_FILE)
src.CSV_FILE.unlink()
src.NAMES_FILE.write_text(json.dumps({"items": {"1": {"n": "Kept From Before"}}, "enchants": {}}))
fake = F.FakeWCL(wr)
rc, out = hour(t, fake, argv=["--stage", "export"])
check(rc == 0 and fake.requests == [] and fake.probes == 0, "--stage export: no request, not even the probe")
check(src.CSV_FILE.exists() and len(t.csv()) == 15 and src.FETCH_HEALTH.read_bytes() == health_before, "--stage export: the CSV is written again; the health lines are left as they were")
check(json.loads(src.NAMES_FILE.read_text())["items"].get("1") == {"n": "Kept From Before"} and len(json.loads(src.NAMES_FILE.read_text())["items"]) == len(names["items"]) + 1,
      "ptr_names.json: what it held stays; the logs' names are added")
print(f"export    : {len(header)} columns in the live CSV's order; region from the switch, report_region on the journal row only; "
      f"{len(REQUIRED)} required health keys")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 14. retention: rows 24 days from the newest run found; runs and reports 60; a marker never leaves
# ---------------------------------------------------------------------------------------------------------

t = Tree()
ck = Clock()
T0 = int(ck.t * 1000)
old1, old2, mid = a_run(601), a_run(602), a_run(603)
wp = world(rep("Old0000000000001", 64, runs=[old1, old2], start_ms=T0 - int(23.5 * DAY)), rep("New1000000000001", 64, runs=[mid], start_ms=T0 - DAY))
f1 = F.FakeWCL(wp)
f1.no_table = {("Old0000000000001", 2)}                 # found, and not answered before it leaves the window
hour(t, f1, clock=ck)
check(t.health()["rows"] == "10" and t.health()["runs.left"] == "1", "prune: before, two runs are held and one is still to fetch")
point_at(t.root)
done_ino, done_day0 = src.DONE_FILE.stat().st_ino, src.DONE_FILE.read_bytes()
# tries on record for a run that is about to leave the window, for one that has its marker, and for one unknown
(src.STATE_DIR / "tries.json").write_text(json.dumps({"Old0000000000001:2": 3, "New1000000000001:1": 1, "Nope000000000001:1": 2}))
check(quiet(P.export, switch())["runs.tried"] == 1, "tries: only a run of the window without a marker counts as holding a try")
ck.advance(2 * 86400)
wp["New2000000000001"] = rep("New2000000000001", 64, runs=[a_run(604)], start_ms=int(ck.t * 1000) - DAY // 10)
wp["Unrd000000000001"] = rep("Unrd000000000001", 64, runs=[a_run(606)], start_ms=int(ck.t * 1000) - DAY // 5)
f2 = F.FakeWCL(wp)
f2.flaky = {"Unrd000000000001"}                         # listed, and its fight list never answered
rc, out = hour(t, f2, clock=ck)
h = t.health()
check(f2.asked("summary") == [("New2000000000001", 1)],
      f"window: a run that started before the window is never asked, fetched before or not: {f2.asked('summary')}")
codes = lambda path: {r.get("report_code", r.get("code")) for r in P.read_jsonl(path)}      # noqa: E731
check("Old0000000000001" not in codes(src.PLAYERS_FILE) and "Old0000000000001" not in codes(src.GEAR_FILE)
      and "Old0000000000001:1" not in P.raw_keys() and codes(src.PLAYERS_FILE) == {"New1000000000001", "New2000000000001"},
      "prune: rows, gear records and the raw answer of a run 24 days before the newest run found have left")
check(t.done().get("Old0000000000001:1") == ("OK", "") and {"Old0000000000001:1", "Old0000000000001:2"} <= set(t.runs()) and "Old0000000000001" in t.reports(),
      "prune: its marker, its run line and its report stay")
check(h["rows"] == "10" and h["runs.found"] == "2" and h["runs.left"] == "0" and h["window.cut"] == retention.iso(wp["New2000000000001"]["startTime"] + 60_000 - 24 * DAY),
      f"prune: the window is 24 days back from the newest run found: {h['window.cut']}")
check(t.tries() == {} and h["runs.tried"] == "0",
      f"tries: a run that left the window, one that has its marker and one nobody knows are pruned from state/tries.json: {t.tries()}")
f3 = F.FakeWCL(wp)
f3.flaky = {"Unrd000000000001"}
hour(t, f3, clock=ck)
check(f3.asked("summary") == [] and f3.asked("fights") == ["Unrd000000000001"] and t.health()["reports.unread"] == "1",
      "prune: a pruned run is never fetched again, and its report never read again; the unanswered report is asked again")
ck.advance(38 * 86400)                                  # 40 days after the start
wp["Mid0000000000001"] = rep("Mid0000000000001", 64, runs=[a_run(605)], start_ms=int(ck.t * 1000) - DAY // 10)
f4 = F.FakeWCL(wp)
hour(t, f4, clock=ck)
check(codes(src.PLAYERS_FILE) == {"Mid0000000000001"} and {"New1000000000001:1", "New2000000000001:1"} <= set(t.runs()) and {"New1000000000001:1", "New2000000000001:1"} <= set(t.done()),
      "prune: 40 days on, the rows of the runs of day 0 and day 2 are gone and their markers and run lines are kept")
check("Old0000000000001:1" not in t.runs() and "Old0000000000001" not in t.reports() and "New1000000000001" in t.reports(),
      "prune: a run more than 60 days before the newest run leaves the run list, and its report the report list")
check(t.done().get("Old0000000000001:1") == ("OK", "") and src.DONE_FILE.stat().st_ino == done_ino and src.DONE_FILE.read_bytes().startswith(done_day0)
      and len(t.done()) == 4,
      f"prune: ITS MARKER STAYS. The markers file is never rewritten: the same file, its first bytes those of day 0, only appended to: {sorted(t.done())}")
check(f4.asked("summary") == [("Mid0000000000001", 1)] and f4.asked("fights") == ["Mid0000000000001"] and t.health()["reports.unread"] == "0",
      f"sweep: a report never answered is not asked for once it started before the listing's bounds: {f4.asked('fights')}")
ck.advance(30 * 86400)                                  # a quiet realm: thirty days with no new run
f5 = F.FakeWCL(wp)
hour(t, f5, clock=ck)
check(src.DONE_FILE.stat().st_ino == done_ino and len(t.done()) == 4 and "Old0000000000001:1" in t.done(),
      "prune: seventy days on, every marker ever written is still there, in the same file")
check(f5.asked("fights") == [] and codes(src.PLAYERS_FILE) == {"Mid0000000000001"} and t.health()["rows"] == "5"
      and t.health()["window.anchor"] == retention.iso(wp["Mid0000000000001"]["startTime"] + 60_000),
      "window: a quiet realm freezes the window (it is measured from the newest run found, not from the clock); the rows stay")
# the prune by itself, on a state whose every run is far older than both cuts: the markers file is not touched
before = (src.DONE_FILE.stat().st_ino, src.DONE_FILE.stat().st_mtime_ns, src.DONE_FILE.read_bytes())
P.now = lambda: ck.t + 200 * 86400
with src.RUNS_FILE.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({"code": "Late000000000001", "fid": 1, "start_time": int((ck.t + 199 * 86400) * 1000)}) + "\n")
try:
    quiet(P.prune)
finally:
    P.now = REAL_NOW
check(list(t.runs()) == ["Late000000000001:1"] and not t.rows()
      and (src.DONE_FILE.stat().st_ino, src.DONE_FILE.stat().st_mtime_ns, src.DONE_FILE.read_bytes()) == before,
      f"prune: with every run past both cuts the run list and the rows are emptied and the markers file is not written to: {list(t.runs())}")
print("retention : rows, gear and raw answers leave 24 days before the newest run found; runs and reports at 60; a marker "
      "never leaves; a run outside the window is never asked")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 15. the seed: six files, identical bytes for identical content, written only on change; the restore
# ---------------------------------------------------------------------------------------------------------

t = Tree()
ws = world(*twenty[:6])
hour(t, F.FakeWCL(ws))
seed_files = {name: src.SEED_DIR / name for name, _ in src.SEED_FILES}
check(sorted(seed_files) == ["done.txt.gz", "gear.jsonl.gz", "names.json.gz", "players.jsonl.gz", "reports.json.gz", "runs.jsonl.gz"]
      and all(p.exists() for p in seed_files.values()), f"seed: the six files are written by an ordinary hour: {sorted(seed_files)}")
check([name for name, _dst in P.seed_order()] == ["runs.jsonl.gz", "players.jsonl.gz", "gear.jsonl.gz", "names.json.gz", "reports.json.gz", "done.txt.gz"],
      f"seed: its order is the run list, the rows, the gear, the names, then the report list, and the markers last: {[n for n, _d in P.seed_order()]}")
seed_names = json.loads(gzip.decompress(seed_files["names.json.gz"].read_bytes()))
check(seed_names == json.loads(src.NAMES_FILE.read_text()) and len(seed_names["items"]) > 20 and seed_names["enchants"],
      f"seed: the names file is in it, as the export wrote it: {len(seed_names['items'])} items")
check(all(gzip.decompress((src.SEED_DIR / name).read_bytes()) == dst.read_bytes() for name, dst in src.SEED_FILES), "seed: each is its state file, gzipped")
check(all(p.read_bytes()[4:8] == b"\x00\x00\x00\x00" and p.read_bytes()[3] == 0 for p in seed_files.values()), "seed: no time and no name in the gzip header")
before = {n: (sha(p), p.stat().st_mtime_ns) for n, p in seed_files.items()}
_real_sleep(0.02)
check(P.write_seed() == 0 and {n: (sha(p), p.stat().st_mtime_ns) for n, p in seed_files.items()} == before,
      "seed: written again with nothing changed, not one file is touched")
rc, out = hour(t, F.FakeWCL(ws))
check({n: (sha(p), p.stat().st_mtime_ns) for n, p in seed_files.items()} == before, "seed: an hour that changed nothing rewrites no seed file")
for p in seed_files.values():
    p.unlink()
check(P.write_seed() == 6 and {n: sha(p) for n, p in seed_files.items()} == {n: v[0] for n, v in before.items()},
      "seed: rebuilt from the same content it is byte for byte the same")
with src.DONE_FILE.open("a") as fh:
    fh.write("Extra00000000001:9\tFAILED\tgone\n")
check(P.write_seed() == 1 and sha(seed_files["done.txt.gz"]) != before["done.txt.gz"][0] and sha(seed_files["gear.jsonl.gz"]) == before["gear.jsonl.gz"][0],
      "seed: only the file whose content changed is rewritten")
leftovers = [p.name for p in src.SEED_DIR.iterdir() if p.name not in seed_files]
check(leftovers == [], f"seed: no temp file is left beside it: {leftovers}")
# a run killed between the temp file and the replace leaves data/ptr/ clean (the daily commit adds the whole folder)
with src.DONE_FILE.open("a") as fh:
    fh.write("Extra00000000002:9\tFAILED\tgone\n")
real_replace = os.replace


def dying_replace(a, b):
    if pathlib.Path(b).parent == src.SEED_DIR:
        raise OSError("killed between the write and the replace")
    return real_replace(a, b)


P.os.replace = dying_replace
try:
    died = False
    try:
        P.write_seed()
    except OSError:
        died = True
finally:
    P.os.replace = real_replace
leftovers = [p.name for p in src.SEED_DIR.iterdir() if p.name not in seed_files]
check(died and leftovers == [], f"seed: a kill between the write and the replace leaves no file in data/ptr/ for the daily commit: {leftovers}")
check(P.write_seed() == 1, "seed: and the next run writes the file that was due")


# A seed caught half written (a run killed between two of its six files, the cache lost after it) never says
# more than it holds: restored, it has no marker without its rows and no report marked read without its runs.
def seed_cut_at(k):
    """os.replace that dies at the k-th file of the seed."""
    n = [0]

    def replace(a, b):
        if pathlib.Path(b).parent == src.SEED_DIR:
            n[0] += 1
            if n[0] >= k:
                raise OSError("killed between two files of the seed")
        return real_replace(a, b)
    return replace


t5 = Tree()
hour(t5, F.FakeWCL(world(*twenty[:3])))
w5 = world(*twenty[:5])                  # the next hour: two more reports, a run in each
half, bare, short, mended = [], [], [], []
point_at(t5.root)
names_before = src.NAMES_FILE.read_bytes()
for k in range(1, 8):                    # the kill before the first file .. after the sixth (no kill at all)
    tk = Tree()
    shutil.copytree(t5.root / "data", tk.root / "data", dirs_exist_ok=True)
    P.os.replace = seed_cut_at(k)
    try:
        rc, out = hour(tk, F.FakeWCL(w5))
    finally:
        P.os.replace = real_replace
    names_after = src.NAMES_FILE.read_bytes()       # the names as that hour's export left them
    tr = Tree()                          # the cache is lost: the seed is all there is
    shutil.copytree(tk.root / "data" / "ptr", tr.root / "data" / "ptr")
    quiet(P.restore)
    ok = {key for key, (status, _why) in P.load_done().items() if status == "OK"}
    rowed = {f"{r['report_code']}:{r['fight_id']}" for r in P.read_jsonl(src.PLAYERS_FILE)}
    geared = {f"{r['report_code']}:{r['fight_id']}" for r in P.read_jsonl(src.GEAR_FILE)}
    held = [key.split(":")[0] for key in P.load_runs()]
    read = {c: r for c, r in P.load_reports().items() if r.get("read_end") is not None}
    names_restored = src.NAMES_FILE.read_bytes() if src.NAMES_FILE.exists() else b"(not restored)"
    half.append((len(held), len(rowed), len(geared), {names_before: "old", names_after: "new"}.get(names_restored, "?"), len(read), len(ok)))
    bare += sorted((ok - rowed) | (ok - geared))
    short += [c for c, r in read.items() if (r.get("keys") or 0) > held.count(c)]
    fake = F.FakeWCL(w5)
    rc, out = hour(tr, fake)
    h = tr.health()
    mended.append((rc, h["rows"], h["runs.left"], len(fake.asked("summary")), len(fake.asked("fights"))))
    tk.close()
    tr.close()
t5.close()
check(bare == [] and short == [],
      f"seed: cut between any two of its files it holds no marker without its rows ({bare}) and no report read without its runs ({short})")
check(names_before != names_after, "seed: (the second hour of this case brings names the first did not have)")
check(half == [(3, 3, 3, "old", 3, 3), (5, 3, 3, "old", 3, 3), (5, 5, 3, "old", 3, 3), (5, 5, 5, "old", 3, 3), (5, 5, 5, "new", 3, 3),
               (5, 5, 5, "new", 5, 3), (5, 5, 5, "new", 5, 5)],
      f"seed: its files are written runs, rows, gear, names, the report list, then the markers: {half}")
check(mended == [(0, "25", "0", 2, 2)] * 5 + [(0, "25", "0", 2, 0), (0, "25", "0", 0, 0)],
      f"seed: restored from any such half, the next hour asks the two runs it holds no marker for, reads the two fight lists "
      f"it has no record of reading, and nothing else: {mended}")

# restore: a lost cache
t2 = Tree()
shutil.copytree(t.root / "data" / "ptr", t2.root / "data" / "ptr")
fake = F.FakeWCL(ws)
rc, out = hour(t2, fake)
h = t2.health()
check(h["restored_from_seed"] == "1" and "restored" in out, "restore: the state is absent and a seed is there: it is unpacked, and said")
check(fake.asked("summary") == [] and fake.asked("fights") == [] and h["rows"] == "30" and h["runs.left"] == "0",
      f"restore: after a lost cache no run is pulled again and no fight list read again: {kinds(fake)}, {h['rows']} rows")
check("Extra00000000001:9" in t2.done(), "restore: the FAILED markers come back too")
check(not src.RAW_FILE.exists() and json.loads(src.NAMES_FILE.read_text()) == seed_names and (h["names.items"], h["names.enchants"]) == (str(len(seed_names["items"])), str(len(seed_names["enchants"]))),
      f"restore: the names come back with the seed, and with no raw answer left they are what the export starts from and keeps: {h['names.items']} items")
rc, out = hour(t2, F.FakeWCL(ws))
check(t2.health()["restored_from_seed"] == "0", "restore: only when the state is absent")
# never over a file that exists
t3 = Tree()
shutil.copytree(t.root / "data" / "ptr", t3.root / "data" / "ptr")
src.PLAYERS_FILE.parent.mkdir(parents=True)
src.PLAYERS_FILE.write_bytes(b"")
point_at(t3.root)
check(quiet(P.restore) is True and src.PLAYERS_FILE.read_bytes() == b"" and src.DONE_FILE.exists() and src.GEAR_FILE.exists(),
      "restore: a file that exists is never written over; the others are unpacked")
check(quiet(P.restore) is False, "restore: a second call finds the state and does nothing")
t4 = Tree()
shutil.copytree(t.root / "data" / "ptr", t4.root / "data" / "ptr")
src.DONE_FILE.parent.mkdir(parents=True)
src.DONE_FILE.write_text("Mine000000000001:1\tOK\n")
fake = F.FakeWCL({})
hour(t4, fake)
h4 = t4.health()
check(h4["restored_from_seed"] == "0" and list(t4.done())[0] == "Mine000000000001:1" and len(t4.done()) == 9
      and src.DONE_FILE.read_text().startswith("Mine000000000001:1\tOK\n") and h4.get("restored.markers") == "8" and h4["rows"] == "30"
      and fake.asked("summary") == [],
      f"restore: with markers in place the seed is not unpacked over the state: the state's own marker stands first, and the 8 "
      f"markers it lacks come in after their rows: {h4.get('restored.markers')} {h4['rows']}")
# A STATE OLDER THAN THE SEED: hour 1's cache restored beside the seed hour 2 committed (hour 2's cache save failed, its daily commit
# went through). The seed's markers the state lacks come in with their runs, rows and gear; none of those runs is asked again
t6 = Tree()
hour(t6, F.FakeWCL(world(*twenty[:4])))
cache1 = Tree()
shutil.copytree(t6.root / "data" / "processed", cache1.root / "data" / "processed")
hour(t6, F.FakeWCL(world(*twenty[:8])))                     # hour 2: four more runs
shutil.copytree(t6.root / "data" / "ptr", cache1.root / "data" / "ptr")
fake = F.FakeWCL(world(*twenty[:8]))
rc, out = hour(cache1, fake)
h6 = cache1.health()
check(fake.asked("summary") == [] and (h6["restored_from_seed"], h6.get("restored.markers"), h6["rows"], h6["runs.left"]) == ("0", "4", "40", "0")
      and len(cache1.done()) == 8 and len(cache1.runs()) == 8 and "older than the committed seed" in out,
      f"older state: the 4 markers hour 2's seed holds and hour 1's cache does not are taken in with their runs and rows; no run "
      f"is asked a second time: {fake.asked('summary')} {h6.get('restored.markers')} {h6['rows']}")
rc, out = hour(cache1, F.FakeWCL(world(*twenty[:8])))
check("restored.markers" not in cache1.health() and len(cache1.done()) == 8, "older state: the next hour finds nothing to take in")
cache1.close()
t6.close()
# THE FIRST READ'S RAW ANSWERS (data/ptr/raw.jsonl.gz, committed once): restored with the seed, before the markers, never written
t7 = Tree()
shutil.copytree(t.root / "data" / "ptr", t7.root / "data" / "ptr")
raw_held = (t.root / src.RAW_FILE.relative_to(t7.root)).read_bytes()
(t7.root / "data" / "ptr" / "raw.jsonl.gz").write_bytes(gzip.compress(raw_held, mtime=0))
raw_seed_sha = sha(t7.root / "data" / "ptr" / "raw.jsonl.gz")
try:
    order7 = [name for name, _dst in P.restore_order()]
except AttributeError as e:
    order7 = repr(e)
at7 = {n: i for i, n in enumerate(order7)} if isinstance(order7, list) else {}
fake = F.FakeWCL(ws)
rc, out = hour(t7, fake)
check(at7.get("raw.jsonl.gz", 99) < at7.get("reports.json.gz", -1) < at7.get("done.txt.gz", -2)
      and src.RAW_FILE.exists() and src.RAW_FILE.read_bytes() == raw_held and len(P.raw_keys()) == 6 and fake.asked("summary") == []
      and "raw answers of the first read" in out,
      f"raw seed: unpacked into the raw journal with the seed's files, before the report list and the markers: {order7}")
check(sha(t7.root / "data" / "ptr" / "raw.jsonl.gz") == raw_seed_sha and P.write_seed() == 0
      and sorted(p.name for p in src.SEED_DIR.iterdir()) == sorted([n for n, _d in src.SEED_FILES] + ["raw.jsonl.gz"]),
      "raw seed: never written: an hour and a seed later it has the bytes it had, beside the six")
t7.close()
# a restore killed half way is taken up by the next run: the markers are its witness, and they are unpacked last
taken_up = []
for k in range(1, 7):
    tk = Tree()
    shutil.copytree(t.root / "data" / "ptr", tk.root / "data" / "ptr")
    n_replaced = [0]

    def dying_restore(a, b, n=n_replaced, k=k):
        n[0] += 1
        if n[0] >= k:
            raise OSError("killed half way through the restore")
        return real_replace(a, b)

    P.os.replace = dying_restore
    try:
        try:
            quiet(P.restore)
        except OSError:
            pass
    finally:
        P.os.replace = real_replace
    there = sum(1 for _name, dst in src.SEED_FILES if dst.exists())
    again = quiet(P.restore)
    whole = all(dst.exists() and dst.read_bytes() == gzip.decompress((src.SEED_DIR / name).read_bytes()) for name, dst in src.SEED_FILES)
    taken_up.append((there, again, whole))
    tk.close()
check(taken_up == [(k - 1, True, True) for k in range(1, 7)],
      f"restore: killed after any of its files, the next run unpacks the rest (files there after the kill, restored again, whole): {taken_up}")
print("seed      : six files every hour (the names among them), byte-identical for identical content, untouched when "
      "nothing changed, the markers written last; restored only into an absent state, never over a file")
for x in (t, t2, t3, t4):
    x.close()

# a torn last line is repaired before anything is appended
t = Tree()
hour(t, F.FakeWCL(world(*twenty[:2])))
for p in (src.RUNS_FILE, src.DONE_FILE, src.PLAYERS_FILE, src.GEAR_FILE, src.RAW_FILE):
    with p.open("ab") as fh:
        fh.write(b'{"torn": "li')
wt = world(*twenty[:4])
rc, out = hour(t, F.FakeWCL(wt))
check(rc == 0 and out.count("was cut off") == 5 and "unreadable" not in out, f"torn tail: cut off in each of the five append-only files before anything is appended: {out.count('was cut off')}")
check(len(t.done()) == 4 and t.health()["rows"] == "20" and len(t.runs()) == 4 and len(P.raw_keys()) == 4
      and all(p.read_bytes().endswith(b"\n") and b"torn" not in p.read_bytes() for p in (src.RUNS_FILE, src.DONE_FILE, src.PLAYERS_FILE, src.GEAR_FILE, src.RAW_FILE)),
      "torn tail: no half record is left in a journal, and the hour's own lines follow whole")
src.DONE_FILE.write_bytes(src.DONE_FILE.read_bytes()[:-1])      # a whole marker that lost only its newline
rc, out = hour(t, F.FakeWCL(world(*twenty[:5])))
check(len(t.done()) == 5 and "given one" in out, "torn tail: a whole last record that lacks its newline is kept")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 16. a small realm end to end: the first hour and a steady hour
# ---------------------------------------------------------------------------------------------------------

t = Tree()
realm = F.realm(NOW)
uploads = sum(1 for r in realm.values() for f in r["fights"] if "_run" in f)
f1 = F.FakeWCL(realm)
real_save, runs_first, saved_at = P.save_reports, [], []


def spy_save(reports):
    on_disk = P.load_runs()
    runs_first.extend(sum(1 for k in on_disk if k.startswith(code + ":")) == r["keys"]
                      for code, r in reports.items() if r.get("read_end") is not None and r.get("keys"))
    saved_at.append(len(f1.of("fights")))        # how many fight-list requests had been sent at this save
    return real_save(reports)


P.save_reports = spy_save
try:
    rc, out = hour(t, f1)
finally:
    P.save_reports = real_save
check(len(runs_first) > 50 and all(runs_first), "sweep: a report's runs are on disk in the run list before the report is marked read")
check(len(f1.of("fights")) >= 3 and set(range(1, len(f1.of("fights")) + 1)) <= set(saved_at),
      f"sweep: the report list is saved after every fight-list request, so a kill mid-sweep costs at most the request in hand "
      f"and not the fight lists already paid for: saved after {sorted(set(saved_at))} of {len(f1.of('fights'))} requests")
h1 = t.health()
f2 = F.FakeWCL(realm)
rc2, out2 = hour(t, f2)
h2 = t.health()
check(rc == 0 and h1["stopped"] == "done" and h1["runs.found"] == str(uploads) and h1["runs.left"] == "0", f"realm: the first hour reaches everything: {h1['stopped']}, {h1['runs.found']} uploads")
check(int(h1["runs.distinct"]) == 120 and h1["runs.exported"] == "120" and h1["rows"] == "600" and h1["runs.collapsed_at_export"] == "0",
      f"realm: 132 uploads are 120 runs before the fetch (the pair 190 s apart among them) and 120 at the export: "
      f"{h1['runs.distinct']}, {h1['runs.exported']}, {h1['runs.collapsed_at_export']} collapsed at the export")
check({k: h2.get(k) for k in ("batch", "runs.tried", "folio.dropped")} == {"batch": "8", "runs.tried": "0", "folio.dropped": "0"},
      f"realm: a steady hour, which asks for no run, still writes the batch, the runs holding a try and the lost Folios: {h2}")
check(kinds(f2) == {"list": 2} and f2.probes == 1 and h2["runs.fetched"] == "0" and h2["rows"] == "600",
      f"realm: a steady hour is the two listings and nothing else: {kinds(f2)}")
pars = json.loads(src.PARS_FILE.read_text())["pars"]
check({d: p["s"] for d, p in pars.items()} == {F.ENCOUNTERS[e]: s for e, s in F.PARS.items() if e != 161195} and h1["verdict.disagree"] == "0" and "pars.disagree" not in h1,
      f"realm: every dungeon's timer is found exactly, and no clock disagrees with its rating: {sorted(p['s'] for p in pars.values())}")
check(h1["pars.off"] == "0", "realm: the one log in whole numbers names no timer; no run names another")
check(all(int(h["runs.distinct"]) == int(h["runs.journaled"]) + int(h["runs.marked_failed"]) + int(h["runs.left"])
          and int(h["runs.exported"]) == int(h["runs.journaled"]) - int(h["runs.collapsed_at_export"]) - int(h["runs.rowless"])
          for h in (h1, h2)) and h1["runs.journaled"] == "120" and h1["runs.rowless"] == "0",
      f"realm: the account of the window closes: distinct = journaled + marked FAILED + left, exported = journaled - collapsed - rowless: {h1}")
print(f"realm     : {len(realm)} reports, {uploads} uploads of 120 runs. First hour: {len(f1.requests)} requests {kinds(f1)}, "
      f"{h1['points.spent']} points, {h1['runs.fetched']} runs fetched. Steady hour: {len(f2.requests)} requests {kinds(f2)}, {h2['points.spent']} points")
t.close()

# ---------------------------------------------------------------------------------------------------------
# 17. ISOLATION: the collector as a process, in a copy of the tree that holds the live journals
# ---------------------------------------------------------------------------------------------------------

LIVE = {
    "data/processed/players.jsonl": b'{"character": "Live", "report_code": "LIVE", "fight_id": 1, "started_at": 1797000000000}\n',
    "data/processed/gear.jsonl": b'{"report_code": "LIVE", "fight_id": 1, "character": "Live", "gear": []}\n',
    "data/processed/summaries_done.txt": b"LIVE:1\tOK\n",
    "data/processed/fetch_health.txt": b"fetched_at=2026-12-21T06:00:00Z\nsweep.public_runs=52930\nexport.rows=267744\nsummaries.left=0\n",
    "data/processed/discovered.jsonl": b'{"code": "LIVE", "fid": 1, "first_seen": 1797000000}\n',
    "data/processed/runs.jsonl": b'{"report_code": "LIVE", "fight_id": 1, "exec": true}\n',
    "data/processed/keystone_times.json": b'{"LIVE:1": 1700.0}',
    "data/processed/prune_state.json": b'{"mode": "apply"}',
    "data/raw/rankings.jsonl": b'{"enc": 12993, "bracket": 9, "page": 1, "more": false, "rankings": []}\n',
    "data/keystone_times.json": b'{"LIVE:1": 1700.0}',
    "data/mythic_runs.csv.gz": gzip.compress(b"character,server\nLive,Realm\n", mtime=0),
    "site/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=267744\nnewest_row=2026-12-21T05:58:00Z\nretention.resets=3\nretention.stale=0\n",
    "site/index.html": b"<html>the page</html>",
}
DRIVER = r'''
import os, sys, time
sys.path.insert(0, "scripts")
os.environ["WCL_TOKEN"] = "fake"
import wcl_client as W
W.time.sleep = lambda s: None
import ptr_fake_wcl as F
fake = F.FakeWCL(F.realm(int(time.time() * 1000), n_keys=30, n64=12, n66=4, n_dup=4))
F.install(fake)
import fetch_ptr
rc = fetch_ptr.main(sys.argv[1:])
print("REQUESTS", len(fake.requests))
sys.exit(rc)
'''


def snapshot(root: pathlib.Path) -> dict:
    return {str(p.relative_to(root)): sha(p) for p in sorted(root.rglob("*")) if p.is_file()}


with tempfile.TemporaryDirectory(prefix="ptr_iso_") as tmp:
    tmp = pathlib.Path(tmp)
    (tmp / "scripts").mkdir()
    for p in (ROOT / "scripts").glob("*.py"):
        shutil.copy2(p, tmp / "scripts" / p.name)
    (tmp / "data").mkdir()
    for name in ("cadence.json", "hero_talent_map.json", "names_icons.json", "lists.json", "ptr.json"):
        if (ROOT / "data" / name).exists():
            shutil.copy2(ROOT / "data" / name, tmp / "data" / name)
    (tmp / "data" / "ptr.json").write_text(json.dumps(switch()), encoding="utf-8")
    for rel, data in LIVE.items():
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp / rel).write_bytes(data)
    before = snapshot(tmp)
    env = {k: v for k, v in os.environ.items() if k not in ("JOB_START", "GITHUB_OUTPUT", "FOLIO", "WCL_CLIENT_ID", "WCL_CLIENT_SECRET")}
    r = subprocess.run([sys.executable, "-B", "-c", DRIVER], cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
    after = snapshot(tmp)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    outside = [k for k in changed if not (k.startswith("data/processed/ptr/") or k.startswith("data/ptr/"))]
    check(r.returncode == 0 and "REQUESTS" in r.stdout, f"isolation: the collector ran to its end as a process: rc {r.returncode} {r.stderr[-400:]}")
    check(outside == [], f"isolation: no file outside data/processed/ptr and data/ptr changed or appeared: {outside}")
    check(all(after.get(rel) == hashlib.sha256(data).hexdigest() for rel, data in LIVE.items()), "isolation: every live file has the bytes it had")
    wrote = [k for k in changed if k.startswith("data/processed/ptr/")], [k for k in changed if k.startswith("data/ptr/")]
    check(len(wrote[0]) >= 9 and len(wrote[1]) == 6, f"isolation: and the collector did write: {len(wrote[0])} files under data/processed/ptr, {len(wrote[1])} under data/ptr")
    check("data/processed/ptr/data/mythic_runs.csv.gz" in changed and "data/processed/ptr/data/processed/fetch_health.txt" in changed
          and "data/processed/ptr/raw/summaries.jsonl" in changed and "data/processed/ptr/state/done.txt" in changed,
          "isolation: the CSV, the health lines, the raw journal and the markers are where the layout puts them")
    n_iso = len(changed)
    # the same tree, the export alone: still nothing outside
    r = subprocess.run([sys.executable, "-B", "-c", DRIVER, "--stage", "export"], cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
    after2 = snapshot(tmp)
    outside2 = [k for k in set(after) | set(after2) if after.get(k) != after2.get(k) and not (k.startswith("data/processed/ptr/") or k.startswith("data/ptr/"))]
    check(r.returncode == 0 and "REQUESTS 0" in r.stdout and outside2 == [], f"isolation: --stage export sends nothing and writes nothing outside: {outside2}")
    # the script itself, as the workflow runs it, with no credentials at all: a warning, exit status 0, no file outside
    env2 = {k: v for k, v in env.items() if k != "WCL_TOKEN"}
    r = subprocess.run([sys.executable, "-B", "scripts/fetch_ptr.py"], cwd=tmp, env=env2, capture_output=True, text=True, timeout=300)
    after3 = snapshot(tmp)
    outside3 = [k for k in set(after2) | set(after3) if after2.get(k) != after3.get(k) and not (k.startswith("data/processed/ptr/") or k.startswith("data/ptr/"))]
    check(r.returncode == 0 and "::warning::" in r.stdout and "no WCL credentials" in r.stdout and outside3 == [],
          f"the script with no credentials: a workflow warning, exit status 0, nothing outside: rc {r.returncode} {outside3}")
    health = (tmp / "data/processed/ptr/data/processed/fetch_health.txt").read_text()
    check("stopped=errors" in health and "rows=150" in health, "the script with no credentials: stopped=errors, and the export of what is held still ran")
    print(f"isolation : a process in a copy of the tree with {len(LIVE)} live files of known bytes: {n_iso} files written, "
          f"all under data/processed/ptr or data/ptr; the script without credentials exits 0")

# ---------------------------------------------------------------------------------------------------------

W.time.sleep = _real_sleep
point_at(REAL_PATHS["ROOT"])

# THE COMMITTED SWITCH IS AT ITS STANDING VALUES. The reader accepts up to 45 minutes and a reserve down to 0, because
# the first read of 2026-12-21 needed them (owner: "It is fine to completely block live runs to get this feature out
# sooner."). That read is done; what the hourly run reads from the committed file must leave the next live run its
# share again: at most 12 minutes, at least 5,500 points under the ceiling. Raising it again is a deliberate edit of
# this check, with the owner's word, never a typo in data/ptr.json.
_sw = src.read_switch(REAL_PATHS["SWITCH_FILE"], log=lambda *_: None)
check(_sw["enabled"] and _sw["minutes"] <= 12 and _sw["reserve"] >= 5500,
      f"the committed switch is at its standing values (minutes at most 12, a reserve of at least 5,500): "
      f"enabled {_sw['enabled']}, minutes {_sw['minutes']:g}, reserve {_sw['reserve']:g}")
after_tree = tree_state()
check(after_tree == PTR_BEFORE,
      f"this test wrote nothing into the tree it ran from: every file under data/ptr and data/processed/ptr, and "
      f"data/ptr.json, has the bytes it had ({len(PTR_BEFORE)} files; changed or new: "
      f"{sorted(k for k in set(PTR_BEFORE) | set(after_tree) if PTR_BEFORE.get(k) != after_tree.get(k))[:6]})")
print(f"{'PASS' if not fails else 'FAIL'} ({fails} failures) in {time.time() - T_START:.1f} s")
sys.exit(1 if fails else 0)
