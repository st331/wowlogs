#!/usr/bin/env python3
"""The Omnium Folio for runs that were journaled before the collector asked for it.

Owner, 2026-12-06, asked whether the Folio had been backfilled and told it had not, because that means asking
Warcraft Logs for a run a second time: "do the backfill." This is that exception to "no run is pulled twice",
and it is bounded so that it stays one: a run is asked ONCE more, for this reset only. Every run that is sent
gets a mark whatever comes back, so none is asked hour after hour: a run whose Folio events came back, or whose
report is gone, is never asked again; a run whose request did not work for it (lost, refused, answered without
the events) is asked ONE more time and then given up.

WHAT IT DOES. After the hourly summary stage, while data/folio_backfill.json is in force, it takes the runs of
the current reset that are journaled OK and whose gear records carry no Folio, asks each again for its Summary
table with the Folio's two sub-queries (scripts/folio.py; no execution bundle), reads the answer through the
summary stage's own parse_node, and appends to the gear journal ONE RECORD PER PLAYER THAT CARRIES THE FOLIO
AND NOTHING ELSE: the player's identity, class, spec and actor, "gear" and "talents" null, and "folio". That is
the record the summary stage itself writes for a player whose report gives no gear, so every reader knows it:
  * the builder's journal pass takes the Folio from the last record that has one and takes gear, talents and
    stats only from records that carry them, so the player's journaled gear record stands as it is;
  * the builder's trait union counts records that have talents, so nothing is counted a second time (a full
    copy of the record would be: that is why the re-fetched gear and talents are not written again);
  * the gear export keeps, per player, the last copy that has gear or talents and puts the Folio onto it
    (fetch_data.export_gear).
Nothing else is written: not the players journal (a plain re-fetch must not replace rows that carry the
execution bundle), not runs.jsonl, not summaries_done.

THE SWITCH (data/folio_backfill.json, committed so the workflow sees it; FOLIO_BACKFILL=off overrides):
  since     {"US": iso, "EU": iso, "*": iso}  a run is in scope when it started at or after its region's instant
                                              (the weekly reset the backfill was ordered in; fixed, so the scope
                                              does not move when the next reset comes). Nine in ten listed runs
                                              carry no region, so a run's region is read from the export beside
                                              the journals (data/mythic_runs.csv.gz, the modal region of its
                                              rows, as the builder does: a tie goes to the region whose
                                              instant is the earliest, and a run the export holds with no region
                                              at all is judged by "*"); a run the export does not hold is judged
                                              by its listing's region, else held to the LATEST instant, so no
                                              run of an earlier reset is asked
  before    iso                               REQUIRED. A run is in scope only when it started before this
                                              instant: the moment the collector began asking for the Folio. A
                                              run that started later was fetched later, and is never this
                                              stage's (the journal's own order says the same, see below; this
                                              is the bound that does not depend on the journal)
  until     iso                               the switch is off after this instant
  minutes   wall clock the stage may take in one hourly run (default 5): the fresh runs wait that long to be built
  max_runs  the most runs one hourly run sends (default: no cap)
  reserve   points kept clear of the hour's ceiling (default 1500)

WHAT KEEPS IT BEHIND THE HOURLY RUNS.
  * It runs after the summary stage, so the hour's new runs are fetched first, and inside its own minutes.
    Its requests are its own (ask(), not the summary stage's worker): each is sent ONCE, always with the
    Folio, never again plain and never again without limit. While the stage runs its own clock is the
    governor's deadline (its minutes plus GRACE_S), so a request that meets HTTP 429, a refused admission or a
    sleep for the window ends there and not at the run's 45-minute clock; the deadline is put back after.
    When the minutes, the reserve or a stop signal end the submitting, what no worker has started is taken back.
  * It never reaches the ceiling by itself: a batch is sent only while spent + everything it has out + its own
    reservation + the reserve stays under it. A request the governor refuses all the same never left the
    process: it is taken back and not marked.
  * It does not start when the Folio is paused, or when the summary stage stopped asking for it this hour.
  * The first batch goes out alone and must bring the Folio's events; two batches in a row that bring none
    (lost, or answered without them) end the stage for this hour.
  * EVERY run that is sent is marked in data/processed/folio_backfill_done.txt, whatever comes back: OK once
    the Folio's events came back for it and its records are journaled; FAILED when its report is gone or
    private (the error sits on the report itself); TRY for everything else: the batch was lost, the run's node
    did not come, its answer could not be parsed, its events did not come (a record with the table alone is
    journaled all the same), or its answer was dropped because the stage was stopping. A run with OK, FAILED
    or two TRYs is never selected again (the summary stage's journal is 0.12% private reports, 1,182 of them
    "You do not have permission to view this report."). Runs that carry a TRY go LAST and ONE to a request, so
    the next hour's first batch is not the one that just failed, and a run whose request fails whole takes no
    other run down with it a second time. Twenty parse errors in a row stop the stage for the hour.
  * It does not start when the gear journal holds no line of at least half the runs it would ask: that is a
    journal that was lost (a fresh start), and the marks with it, and asking then would ask runs a third time.
  * ONLY RUNS FETCHED BEFORE THE COLLECTOR ASKED FOR THE FOLIO. A run the summary stage fetched after that and
    that has no Folio (held back for the hour's budget, lost, tripped) is not this stage's: the rule for it
    is the standing one, no run is asked twice. It is told apart in the gear journal itself: such a run has a
    record with gear or talents AFTER the journal's first record that carries a Folio.
  * It leaves the quota window fit for an hourly run: the switch's reserve is what an hourly run needs, because
    a run started by hand, by the watchdog, or a few seconds early is charged to the same window. And when a
    reading shows the window has rolled under it, the stage ends: the new window is the next run's.
  * WORKERS requests are out at once and none waits in the pool; after a batch without the events the stage
    goes one request at a time until a batch brings them again.
  * A request of several runs whose every report reads as gone is the request's fault, not eight reports
    gone at once (private reports are 0.12% of the journal): its runs are marked TRY and it counts as a
    batch without the events. Asked alone the next hour, a report that really is gone is marked FAILED.
  * A request that never left the process (no connection, no name, a refused token) is not a try.
  * WHAT IT CANNOT KNOW: the marks and the gear lines of an hour reach the next run only through the cache
    save at the end of the job. An hour whose save is lost (the job cancelled, the runner lost) is an hour
    whose runs are asked again: one hour's runs at most per lost save.
  * fetch_data.main() calls run() inside try/except: whatever goes wrong here, the hourly run goes on.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import folio                                  # noqa: E402
import fetch_data as _fetch_data_module       # noqa: E402

# The collector runs as `python scripts/fetch_data.py`, so `import fetch_data` from here loads a SECOND copy of
# the module, whose fetch_summaries.hero is None and whose outputs never reach fetch_health.txt (scripts/
# backfill.py, run 4269). Bind to the running module when that is fetch_data.
_main = sys.modules.get("__main__")
fd = (_main if getattr(_main, "fetch_summaries", None) is not None
      and str(getattr(_main, "__file__", "")).endswith("fetch_data.py")
      else _fetch_data_module)
from wcl_client import QuotaDeadline, QUOTA   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SWITCH_FILE = ROOT / "data" / "folio_backfill.json"
MARKERS_NAME = "folio_backfill_done.txt"
MINUTES = 5.0               # wall clock per hourly run when the switch names none
MINUTES_MAX = 20.0
RESERVE = 1500.0            # points kept clear of the hour's ceiling when the switch names none, and the least it may name
GRACE_S = 20.0              # the governor's deadline while the stage runs: its own clock plus this
WORKERS = 6                 # requests out at once: what a server that starts failing can cost in one instant
TRIES = 2                   # a run whose request did not work for it this many times is given up
JOURNAL_SHARE = 0.5         # under this share of the waiting runs in the gear journal, the journal is not theirs
LOST_STOP = 2               # batches in a row without any of the Folio's events end the stage for the hour
LOST_STOP_ALONE = 8         # second tries go one run to a request: that many of them in a row
PARSE_STREAK_ABORT = 20
LOG_LINES = 8
# a per-alias error that means the report is gone (scripts/backfill.py's rule): it must name the report
PERMANENT_REPORT = re.compile(
    r"report.*(do(es)? not exist|not found|private|deleted|invalid)|"
    r"(do(es)? not exist|not found|private|deleted|invalid).*report", re.IGNORECASE)
# a gear journal line as json.dumps writes it: the run's identity is at its head
HEAD = re.compile(r'\{"report_code": "([^"\\]+)", "fight_id": (\d+),')


class ParseStreak(Exception):
    """Too many parse failures in a row: a fault in this code, not in the data."""


def _iso_ms(s) -> float | None:
    try:
        import datetime as _dt
        t = _dt.datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
        return t.timestamp() * 1000.0
    except (TypeError, ValueError):
        return None


def mode(now_s: float | None = None, path=None, env=None) -> dict | None:
    """The switch while it is in force, else None. Never raises: a file that cannot be read, or that does not
    say exactly which runs are in scope, is a switch that is off."""
    env = os.environ if env is None else env
    if str(env.get("FOLIO_BACKFILL", "")).strip().lower() in ("off", "0", "false", "no", "paused"):
        return None
    try:
        doc = json.loads(pathlib.Path(path if path is not None else SWITCH_FILE).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("since"), dict) or not doc["since"]:
        return None
    since = {}
    for reg, iso in doc["since"].items():
        ms = _iso_ms(iso)
        if not isinstance(reg, str) or ms is None:
            return None                           # one unreadable instant: no scope is guessed
        since[reg] = ms
    until_ms = _iso_ms(doc.get("until"))
    now_s = time.time() if now_s is None else float(now_s)
    if until_ms is None or until_ms <= now_s * 1000.0:
        return None
    before_ms = _iso_ms(doc.get("before"))
    if before_ms is None or before_ms <= min(since.values()):
        return None                               # no upper bound, or one that leaves nothing: no scope is guessed

    def num(key, default, lo, hi):
        v = doc.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not (lo <= v <= hi):
            return default
        return float(v)
    max_runs = doc.get("max_runs")
    if isinstance(max_runs, bool) or not isinstance(max_runs, int) or max_runs < 1:
        max_runs = None
    return {"since": since, "before": before_ms, "until": doc.get("until"), "minutes": num("minutes", MINUTES, 0.1, MINUTES_MAX),
            "max_runs": max_runs, "reserve": num("reserve", RESERVE, RESERVE, 1e9), "note": doc.get("note")}


def in_scope(f: dict, since: dict, region: str | None = None, before: float | None = None) -> bool:
    """The run started at or after its region's instant, and before `before` when one is given. A run with no
    start time is never in scope; a run whose region is not known is held to the latest instant of all."""
    st = f.get("start_time")
    if isinstance(st, bool) or not isinstance(st, (int, float)) or st != st or st <= 0:
        return False
    if before is not None and st >= before:
        return False
    reg = region or f.get("region") or ""
    cut = since.get(reg, since.get("*")) if reg else max(since.values())
    return cut is not None and st >= cut


def run_regions(csv_path: pathlib.Path, keys: set[str], since: dict | None = None) -> dict[str, str]:
    """key -> the modal region of the run's rows in the export, for the runs in `keys`. A tie goes to the
    region whose instant in `since` is the earliest (the builder's rule), then to the first by name. A run the
    export holds with no region on any row gets "*": the builder calls it Unknown and cuts it at the instant
    every other region has. {} when the export cannot be read: every run is then judged by the region its
    listing carries, or as unknown."""
    if not keys:
        return {}
    try:
        import pandas as pd
        df = pd.read_csv(csv_path, usecols=["report_code", "fight_id", "region"], dtype={"report_code": str, "region": str})
    except Exception:                                # noqa: BLE001 -- the export is a help, not a need
        return {}
    df = df.dropna(subset=["report_code", "fight_id"])
    try:
        k = df["report_code"] + ":" + df["fight_id"].astype("int64").astype(str)
    except (TypeError, ValueError):
        return {}
    df = df.assign(_k=k)
    df = df[df["_k"].isin(keys)]
    out: dict[str, str] = {k_: "*" for k_ in df["_k"].unique()}          # held by the export; a region below replaces it
    since = since or {}
    cut = lambda r: since.get(r, since.get("*", 0.0))                    # noqa: E731
    for key, g in df.dropna(subset=["region"]).groupby("_k", sort=False):
        vc = g["region"].value_counts()
        if len(vc):
            out[key] = sorted(vc[vc == vc.iloc[0]].index, key=lambda r: (cut(r), r))[0]
    return out


def load_ok_done(path: pathlib.Path) -> set[str]:
    """Run keys whose LAST line in summaries_done says OK."""
    last: dict[str, str] = {}
    if path.exists():
        with path.open() as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and ":" in parts[0]:
                    last[parts[0]] = parts[1]
    return {k for k, v in last.items() if v == "OK"}


def read_markers(path: pathlib.Path) -> tuple[set[str], Counter]:
    """(run keys never to be selected again, TRY marks per run key). Never again: OK, FAILED (only this module
    writes that line, and only for a report that is gone: the status is taken at its word), or TRIES times TRY."""
    out: set[str] = set()
    tries: Counter = Counter()
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 2 or ":" not in parts[0]:
                    continue
                if parts[1] in ("OK", "FAILED"):
                    out.add(parts[0])
                elif parts[1] == "TRY":
                    tries[parts[0]] += 1
    return out | {k for k, n in tries.items() if n >= TRIES}, tries


def load_markers(path: pathlib.Path) -> set[str]:
    """Run keys never to be selected again."""
    return read_markers(path)[0]


def gone(msg: str) -> bool:
    """A per-report error that says the report is gone or private. The summary stage's own rule is part of it:
    the one such message its journal has ever held is "You do not have permission to view this report."."""
    return bool(msg) and bool(PERMANENT_REPORT.search(msg) or fd.PERMANENT_ERROR.search(msg))


def scan_gear(path: pathlib.Path, keys: set[str]) -> tuple[set[str], set[str], set[str]]:
    """One pass over the gear journal: (the runs in `keys` that already have their Folio on a record, the runs
    in `keys` the journal holds any line of, the runs in `keys` fetched AFTER the collector began asking for
    the Folio). A run has its Folio when the EVENTS came back for it: a record with the damage table alone (the
    events were lost) is not one, here or in what the stage marks OK. A run was fetched after the collector
    began asking when one of its records with gear or talents follows the journal's first record that carries
    a Folio (the records this stage appends carry neither, so they never make a run one of those). Only a line
    that names a Folio is parsed, and only when it is a line of a run in `keys`; a line's run is read off its
    head."""
    have: set[str] = set()
    seen: set[str] = set()
    later: set[str] = set()
    if not path.exists() or not keys:
        return have, seen, later
    live = False                                    # a record with a Folio has been passed
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = HEAD.match(line)
            named = '"folio"' in line
            if named and not live and ('"folio": {' in line or '"folio":{' in line):
                live = True
            rec = None
            if m:
                key = f"{m.group(1)}:{m.group(2)}"
            elif not named:
                continue
            else:                                   # a line some other writer shaped: read it the slow way
                try:
                    rec = json.loads(line)
                    key = f"{rec.get('report_code')}:{rec.get('fight_id')}"
                except (ValueError, AttributeError):
                    continue
            if key not in keys:
                continue
            seen.add(key)
            if live and ('"gear": null' not in line or '"talents": null' not in line):
                later.add(key)
            if not named or key in have:
                continue
            if rec is None:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
            if isinstance(rec, dict) and isinstance(rec.get("folio"), dict) and isinstance(rec["folio"].get("a"), dict):
                have.add(key)
    return have, seen, later


def ask(batch: list[dict], not_after: float | None = None):
    """The stage's own worker: ONE request that carries the Folio. The summary stage's worker sends a batch plain
    once the Folio is failing and then re-sends it until it is answered, which is right for a run that has
    never been fetched and wrong here: a plain answer is a second pull that brings nothing, and a request
    re-sent without limit holds the hourly run's export. Returns (batch, reportData or None, alias errors,
    sent). `sent` is False when the request never left the process or was turned away unserved (the governor
    refused it, the stage's clock `not_after` had run out, HTTP 429 to the end): such a batch is taken back,
    not marked."""
    if not_after is not None and time.time() >= not_after:
        return batch, None, {}, False
    client = fd._worker_client()
    try:
        data = client.query(fd.batch_query(batch), est_cost=fd.batch_est_cost(batch), fail_after=folio.TRANSPORT_TRIES)
    except QuotaDeadline:
        return batch, None, {}, False
    except SystemExit as e:                          # the client's exit on a refused token: nothing was served
        return batch, None, {"_unsent": "auth", "_error": f"SystemExit: {str(e)[:120]}"}, False
    except Exception as e:                           # noqa: BLE001 -- the one try failed, or the worker fell over
        if never_left(e):
            return batch, None, {"_unsent": "network", "_error": f"{type(e).__name__}: {str(e)[:120]}"}, False
        return batch, None, {"_error": f"{type(e).__name__}: {str(e)[:120]}"}, True
    return batch, data.get("reportData") or {}, fd.alias_error_map(data.get("_errors")), True


NEVER_LEFT = re.compile(r"NewConnectionError|NameResolutionError|Failed to establish a new connection|Name or service not known|"
                        r"Temporary failure in name resolution|nodename nor servname|Connection refused|ConnectTimeout", re.IGNORECASE)


def never_left(exc: BaseException) -> bool:
    """The request failed before anything was sent: no connection was made (refused, no route, no name, a
    connect timeout). A connection that broke after the request went out is not one of these."""
    seen = 0
    while exc is not None and seen < 6:
        if NEVER_LEFT.search(f"{type(exc).__name__}: {exc}"):
            return True
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return False


def select(fights: dict, ok_done: set[str], markers: set[str], since: dict, regions: dict | None = None,
           tried=None, before: float | None = None) -> list[dict]:
    """The runs in scope that are journaled and not marked, highest key first, newest first within a level:
    the page opens on the high keys of this reset. Runs in `tried` (asked once already, and the request did
    not work for them) come after every run that has not been asked. Copies, so the summary stage's own dicts
    are not marked."""
    out = []
    regions = regions or {}
    tried = tried or ()
    for k, f in fights.items():
        if k in ok_done and k not in markers and in_scope(f, since, regions.get(k), before):
            g = dict(f)
            g["_bundle"], g["_lean"], g["_folio"] = False, False, True
            out.append(g)
    out.sort(key=lambda f: (f"{f['code']}:{f['fid']}" in tried, -(f.get("key_level") or 0), -(f.get("start_time") or 0),
                            f"{f['code']}:{f['fid']}"))
    return out


def run(fights: dict | None = None, now_s: float | None = None, switch: dict | None = None, log=print) -> dict:
    """One hourly run's share of the backfill. Returns the facts it also hands to write_outputs."""
    t0 = time.time()
    stats: Counter = Counter()
    spent0 = QUOTA.spent

    def finish(stop: str, candidates: int = 0, selected: int = 0) -> dict:
        if switch is None:
            return {"folio_backfill.stop": stop}       # off: no line anywhere, the hourly run is as it always was
        left = max(0, candidates - stats["runs"] - stats["failed"] - stats["given_up"])
        rec = {"folio_backfill.on": int(switch is not None), "folio_backfill.candidates": candidates,
               "folio_backfill.selected": selected, "folio_backfill.after_live": int(stats["after_live"]),
               "folio_backfill.sent": int(stats["sent"]),
               "folio_backfill.runs": int(stats["runs"]), "folio_backfill.players": int(stats["players"]),
               "folio_backfill.tries": int(stats["tries"]), "folio_backfill.given_up": int(stats["given_up"]),
               "folio_backfill.failed": int(stats["failed"]), "folio_backfill.lost_batches": int(stats["lost"]),
               "folio_backfill.left": left,
               "folio_backfill.stop": stop, "folio_backfill.points": f"{stats['points']:.0f}",
               "folio_backfill.wall_s": f"{time.time() - t0:.1f}"}
        fd.write_outputs(**rec)
        log(f"[folio backfill] {stop}: {stats['runs']:,} runs got their Folio ({stats['players']:,} player records) "
            f"of {stats['sent']:,} sent, {candidates:,} waiting at the start; for {stats['tries']:,} the request did not work "
            f"({stats['given_up']:,} of them for the second time: given up), {stats['failed']:,} reports gone, "
            f"{stats['lost']:,} batches without the events; {left:,} left; "
            f"{rec['folio_backfill.points']} points, {time.time() - t0:.0f}s", flush=True)
        return rec

    if switch is None:
        switch = mode(now_s)
    if switch is None:
        return finish("off")
    if folio.paused():
        return finish("paused")
    if fd.FOLIO_RUN.get("tripped"):
        return finish("tripped")                 # the summary stage stopped asking this hour: the request is failing
    if fights is None:
        fights = getattr(fd.fetch_summaries, "fights", None)
    if not fights:
        return finish("no_runs")
    wall = t0 + switch["minutes"] * 60.0
    if QUOTA.deadline is not None:
        wall = min(wall, QUOTA.deadline - 120.0)   # never into the run's own wall-clock deadline
    reserve = switch["reserve"]

    out_est: dict = {}                             # future -> what is reserved for it, from the moment it is handed over

    def affordable(batch) -> bool:
        # every batch handed to the pool counts, whether a worker has reserved it with the governor yet or not
        out = max(QUOTA.inflight, sum(out_est.values()))
        return bool(QUOTA.observed) and QUOTA.spent + out + fd.batch_est_cost(batch) + reserve < QUOTA.ceiling

    markers_path = fd.PROCESSED / MARKERS_NAME
    (marked, tries), since = read_markers(markers_path), switch["since"]
    ok_done = load_ok_done(fd.SUMMARIES_DONE)
    first = min(since.values())
    early = {k for k, f in fights.items() if k in ok_done and k not in marked
             and isinstance(f.get("start_time"), (int, float)) and f["start_time"] >= first}
    cands = select({k: fights[k] for k in early}, ok_done, marked, since, run_regions(fd.CSV_FILE, early, since),
                   {k for k, n in tries.items() if n}, switch.get("before"))
    n_scope = len(cands)
    have, seen, later = scan_gear(fd.GEAR_FILE, {f"{f['code']}:{f['fid']}" for f in cands})
    # judged by the runs that would be asked: runs journaled since, which carry their Folio, are in any journal
    n_ask = n_scope - len(have)
    if n_ask and len(seen - have) < JOURNAL_SHARE * n_ask:
        # The runs are journaled OK and the gear journal does not know them: it is not the journal they were
        # written into (a fresh start restores the done-set from the committed checkpoint and nothing else).
        # The marks went with it, so which runs were already asked cannot be known: ask none.
        log(f"::warning::the Omnium Folio backfill did not start: the gear journal holds {len(seen - have):,} of the {n_ask:,} "
            f"runs it would ask, so it is not the journal they were written into and the marks of what was already asked "
            f"are gone with it. Delete data/folio_backfill.json", flush=True)
        return finish("journal", n_scope, 0)
    # a run the summary stage fetched after it began asking, and that has no Folio, is not this stage's
    stats["after_live"] = len(later - have)
    cands = [f for f in cands if f"{f['code']}:{f['fid']}" not in have and f"{f['code']}:{f['fid']}" not in later]
    todo = cands[:switch["max_runs"]] if switch["max_runs"] else cands
    log(f"[folio backfill] {len(cands):,} journaled runs of the reset have no Folio yet ({len(have):,} in scope already "
        f"have it; {stats['after_live']:,} fetched since the collector asks for it are left alone); "
        f"this run may send {len(todo):,} in {switch['minutes']:g} min, keeping {reserve:,.0f} points clear of "
        f"the ceiling ({QUOTA.spent:,.0f} of {QUOTA.ceiling:,.0f} spent); selection in {time.time() - t0:.1f}s", flush=True)
    if not todo:
        return finish("done", len(cands), 0)
    # the runs not asked yet, eight to a request; then the runs asked once already, ONE to a request, so that a
    # run whose request fails whole takes no other run down with it a second time
    fresh = [f for f in todo if not tries.get(f"{f['code']}:{f['fid']}")]
    again = [f for f in todo if tries.get(f"{f['code']}:{f['fid']}")]
    batches = [fresh[i:i + fd.SUMMARY_BATCH] for i in range(0, len(fresh), fd.SUMMARY_BATCH)] + [[f] for f in again]
    if not affordable(batches[0]):
        return finish("budget", len(cands), len(todo))
    if time.time() >= wall:
        return finish("wall", len(cands), len(todo))

    fd.PROCESSED.mkdir(parents=True, exist_ok=True)
    for pth in (fd.GEAR_FILE, markers_path):
        fd._repair_tail(pth)
    hero = getattr(fd.fetch_summaries, "hero", None) or fd.HeroResolver()
    # parse_node keeps the summary stage's Folio tallies; this stage's answers are not that stage's, and its
    # report has been written: put the tallies back as they were when this stage is over
    tally0, run0 = Counter(fd.FOLIO_TALLY), dict(fd.FOLIO_RUN)
    deadline0 = QUOTA.deadline
    it = iter(batches)
    stop = "done"
    proved = False
    lost_row = parse_streak = n_back = 0
    # The quota window is told by the time to its reset, which only falls until it rolls; the spend is not a
    # sign of it (answers are read a little out of order, and a reading a few points under the last is nothing).
    peak, reset_in0 = QUOTA.spent, QUOTA.reset_in
    gear_fh = fd.GEAR_FILE.open("a")
    try:
        mark_fh = markers_path.open("a")
    except OSError:
        gear_fh.close()
        raise
    try:
        # the stage's clock is the governor's while the stage runs (put back in finally, whatever happens)
        QUOTA.deadline = wall + GRACE_S if deadline0 is None else min(deadline0, wall + GRACE_S)
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures: set = set()
            sent_as: dict = {}                     # future -> its batch, so one that never started can be taken back

            def fill() -> str | None:
                """Submit while there is room; the reason nothing more is submitted, or None. No more is handed
                over than the workers can take at once, so nothing waits in the pool: a worker that comes free
                would pick a waiting batch up before the stage could take it back, after a stop too. One at a
                time until a batch has brought the events, and again after one that did not."""
                while len(futures) < (WORKERS if proved and not lost_row else 1):
                    if fd.STOP:
                        return "signal"
                    if time.time() >= wall:
                        return "wall"
                    b = next(it, None)
                    if b is None:
                        return None
                    if not affordable(b):
                        return "budget"
                    stats["sent"] += len(b)
                    fut = pool.submit(ask, b, wall)
                    sent_as[fut] = b
                    out_est[fut] = fd.batch_est_cost(b)
                    futures.add(fut)
                return None

            def take_back() -> None:
                """What no worker has started is not sent."""
                for o in list(futures):
                    if o.cancel():
                        futures.discard(o)
                        out_est.pop(o, None)
                        stats["sent"] -= len(sent_as.get(o, ()))

            unmarked: set = set()                  # the runs of the batch being read that have no mark yet

            def mark(key: str, status: str, msg: str = "") -> None:
                """One line per run per request, whatever came back."""
                unmarked.discard(key)
                if status == "TRY":
                    stats["tries"] += 1
                    tries[key] += 1
                    stats["given_up"] += int(tries[key] >= TRIES)
                elif status == "FAILED":
                    stats["failed"] += 1
                msg = " ".join(str(msg).split())[:100]
                mark_fh.write(f"{key}\t{status}" + (f"\t{msg}" if msg else "") + "\n")

            why = fill()
            if why:
                take_back()
            try:
                while futures:
                    fut = next(as_completed(futures))
                    futures.remove(fut)
                    out_est.pop(fut, None)
                    try:
                        batch, rep, errmap, was_sent = fut.result()
                    except (Exception, SystemExit) as e:   # noqa: BLE001 -- ask() catches all it can; this is the rest
                        batch, rep, errmap, was_sent = sent_as.get(fut, []), None, {"_error": f"{type(e).__name__}: {str(e)[:120]}"}, True
                    if QUOTA.reset_in > reset_in0 + 300.0:
                        # the window rolled: the new one is the next run's, and the count of points starts again
                        if not why:
                            why = "window"
                            log(f"[folio backfill] the quota window rolled under the stage (its reset was "
                                f"{reset_in0:,.0f}s away, now {QUOTA.reset_in:,.0f}s): nothing more is sent", flush=True)
                        peak, reset_in0 = QUOTA.spent, QUOTA.reset_in
                    elif QUOTA.spent > peak:               # the points line: what the readings rose by, counted once
                        stats["points"] += QUOTA.spent - peak
                        peak = QUOTA.spent
                    else:
                        reset_in0 = min(reset_in0, QUOTA.reset_in)
                    if not was_sent:
                        # the governor turned it away before it left: not asked, so not marked; nothing more is
                        # handed over, and what no worker has started is taken back
                        stats["sent"] -= len(batch)
                        if errmap.get("_unsent") and stats["logged"] < LOG_LINES:
                            stats["logged"] += 1
                            log(f"[folio backfill] a request never left ({errmap['_unsent']}): {errmap.get('_error', '')}", flush=True)
                        why = why or errmap.get("_unsent") or ("wall" if time.time() >= wall else "budget")
                        take_back()
                        continue
                    n_back += 1
                    brought = 0                    # runs of this batch whose answer carried the Folio's events
                    judged = 0                     # runs of this batch whose answer can say anything about the Folio
                    retry = bool(batch) and all(tries.get(f"{f['code']}:{f['fid']}") for f in batch)   # read before any mark
                    unmarked.update(f"{f['code']}:{f['fid']}" for f in batch)
                    if rep is None:
                        if errmap.get("_error") and stats["logged"] < LOG_LINES:
                            stats["logged"] += 1
                            log(f"[folio backfill] a request was lost: {errmap['_error']}", flush=True)
                        for f in batch:                # sent, and no answer
                            mark(f"{f['code']}:{f['fid']}", "TRY", "lost")
                    else:
                        msgs = {errmap.get(f"a{i}", "") for i in range(len(batch))}
                        uniform = len(batch) > 1 and len(msgs) == 1 and next(iter(msgs))   # the request's fault, not the reports'
                        if uniform and stats["logged"] < LOG_LINES:
                            stats["logged"] += 1
                            log(f"[folio backfill] whole batch errored: {str(uniform)[:160]}", flush=True)
                        # every report of a request of several reads as gone: that is the request (or the
                        # client's access), not that many reports gone at once. No run is marked FAILED on it.
                        top = getattr(errmap, "top", ())
                        all_gone = len(batch) > 1 and all(f"a{i}" in top and gone(errmap.get(f"a{i}", "")) and not rep.get(f"a{i}")
                                                          for i in range(len(batch)))
                        for i, f in enumerate(batch):
                            key = f"{f['code']}:{f['fid']}"
                            node = rep.get(f"a{i}")
                            if not node or not node.get("table"):
                                msg = errmap.get(f"a{i}", "")
                                on_report = f"a{i}" in getattr(errmap, "top", ())
                                # gone only when the error sits on the report itself AND names it as gone; a whole
                                # batch of such reports is still eight reports that are gone
                                if on_report and gone(msg) and not all_gone:
                                    mark(key, "FAILED", msg)   # the report is gone: that says nothing about the Folio
                                else:
                                    mark(key, "TRY", msg or "no answer for the run")
                                    judged += 1
                                continue
                            judged += 1
                            try:
                                _rows, gear_rows = fd.parse_node(f, node, hero, {})
                                with_folio = [g for g in gear_rows if isinstance(g.get("folio"), dict)]
                                # the Folio and nothing else: the player's journaled gear record stands, and
                                # no reader counts its gear or its talents a second time (see the docstring)
                                lines = [json.dumps({**g, "gear": None, "talents": None, "flask": None}, ensure_ascii=False) + "\n"
                                         for g in with_folio]
                                came = any(isinstance(g["folio"].get("a"), dict) for g in with_folio)
                            except Exception as e:             # noqa: BLE001 -- whatever one answer does to the parser, the run is marked
                                stats["parse_failed"] += 1
                                mark(key, "TRY", f"parse: {type(e).__name__}")
                                parse_streak += 1
                                if stats["logged"] < LOG_LINES:
                                    stats["logged"] += 1
                                    log(f"[folio backfill] parse failed {key}: {type(e).__name__}: {str(e)[:120]}", flush=True)
                                if parse_streak >= PARSE_STREAK_ABORT:
                                    for g in batch[i + 1:]:      # answered and not read: asked all the same
                                        mark(f"{g['code']}:{g['fid']}", "TRY", "not read: the stage was stopping")
                                    raise ParseStreak(f"{parse_streak} parse failures in a row ({type(e).__name__}: {str(e)[:80]})")
                                continue
                            parse_streak = 0
                            for ln in lines:
                                gear_fh.write(ln)
                            if came:
                                mark(key, "OK")                # the events came back: this is the run's Folio, whole or cut
                                stats["runs"] += 1
                                stats["players"] += len(with_folio)
                                brought += 1
                            else:                              # the events did not come (the table alone, or nothing)
                                mark(key, "TRY", errmap.get(f"a{i}", "") or "answered without the Folio's events")
                    gear_fh.flush()
                    mark_fh.flush()
                    # What this batch says about the request. It is proved by a run whose events came back. A lost
                    # batch, or one answered with none of them, counts towards the stop. A batch of nothing but
                    # reports that are gone says nothing either way.
                    if brought:
                        proved, lost_row = True, 0
                    elif rep is None or judged:
                        lost_row += 1
                        stats["lost"] += 1
                        # the first batch of runs not asked yet is the probe: lost, the stage ends. Anything else
                        # (the request has worked this hour, or it is a second try of one run alone) ends it
                        # after LOST_STOP in a row, so one run that cannot be answered does not end the hour's pass
                        if lost_row >= (LOST_STOP_ALONE if retry else LOST_STOP if proved else 1):
                            why = why or ("probe" if not proved else "lost")
                    if why is None:
                        why = fill()
                    if why:
                        take_back()
                    if n_back % 25 == 0:
                        log(f"[folio backfill] {stats['runs']:,} runs done | {stats['runs'] / max(time.time() - t0, 1):.1f} runs/s | "
                            f"{QUOTA.spent:,.0f} of {QUOTA.ceiling:,.0f} points", flush=True)
            except Exception as e:                           # noqa: BLE001 -- ParseStreak, or anything the loop itself raised
                why = "parse" if isinstance(e, ParseStreak) else "error"
                log(f"[folio backfill] ABORT: {type(e).__name__}: {e}", flush=True)
                if why == "error":
                    log(f"::warning::the Omnium Folio backfill stopped on {type(e).__name__}: {str(e)[:160]}; what was out "
                        f"is marked, the hourly run is not affected", flush=True)
                take_back()
                for key in sorted(unmarked):                 # the rest of the batch that was being read
                    mark(key, "TRY", "not read: the stage was stopping")
                for o in list(futures):                      # out already: its answer is waited for and not read
                    try:
                        b_, _rep, _errs, was_sent = o.result()
                    except (Exception, SystemExit):          # noqa: BLE001
                        b_, was_sent = sent_as.get(o, []), True
                    if was_sent:
                        for f in b_:
                            mark(f"{f['code']}:{f['fid']}", "TRY", "not read: the stage was stopping")
                    else:
                        stats["sent"] -= len(b_)
                futures.clear()
                mark_fh.flush()
            if why:
                stop = why
    finally:
        QUOTA.deadline = deadline0
        gear_fh.close()
        mark_fh.close()
        fd.FOLIO_TALLY.clear()
        fd.FOLIO_TALLY.update(tally0)
        fd.FOLIO_RUN.clear()
        fd.FOLIO_RUN.update(run0)
    if stop in ("probe", "lost"):
        log(f"::warning::the Omnium Folio backfill stopped for this hour ({stop}: its requests brought none of the "
            f"Folio's events); the hourly run is not affected. See fetch.folio_backfill.* in build_health.txt", flush=True)
    return finish(stop, len(cands), len(todo))


if __name__ == "__main__":
    print(json.dumps(mode(), indent=1, default=str))
