#!/usr/bin/env python3
"""The Omnium Folio for runs that were journaled before the collector asked for it.

Owner, 2026-12-06, asked whether the Folio had been backfilled and told it had not, because that means asking
Warcraft Logs for a run a second time: "do the backfill." This is that exception to "no run is pulled twice",
and it is bounded so that it stays one: a run is asked ONCE more, for this reset only, and never a third time.

WHAT IT DOES. After the hourly summary stage, while data/folio_backfill.json is in force, it takes the runs of
the current reset that are journaled OK and whose gear records carry no Folio, asks each again for its Summary
table with the Folio's two sub-queries (scripts/folio.py; no execution bundle), reads the answer through the
summary stage's own parse_node, and appends the run's gear records, now carrying "folio", to the gear journal.
Nothing else is written: not the players journal (a plain re-fetch must not replace rows that carry the
execution bundle), not runs.jsonl, not summaries_done. Every reader of the gear journal already resolves a
second copy of a record: the last copy wins for gear and talents (the same data, fetched again), and the Folio
is the last copy's that has one (folio.py). It is the path scripts/backfill.py took for the bundle in September.

THE SWITCH (data/folio_backfill.json, committed so the workflow sees it; FOLIO_BACKFILL=off overrides):
  since     {"US": iso, "EU": iso, "*": iso}  a run is in scope when it started at or after its region's instant
                                              (the weekly reset the backfill was ordered in; fixed, so the scope
                                              does not move when the next reset comes). Nine in ten listed runs
                                              carry no region, so a run's region is read from the export beside
                                              the journals (data/mythic_runs.csv.gz, the modal region of its
                                              rows, as the builder does); a run whose region is still unknown is
                                              held to the LATEST instant, so no run of an earlier reset is asked
  until     iso                               the switch is off after this instant
  minutes   wall clock the stage may take in one hourly run (default 5): the fresh runs wait that long to be built
  max_runs  the most runs one hourly run sends (default: no cap)
  reserve   points kept clear of the hour's ceiling (default 1500)

WHAT KEEPS IT BEHIND THE HOURLY RUNS.
  * It runs after the summary stage, so the hour's new runs are fetched first, and inside its own minutes.
  * It never reaches the ceiling: a batch is sent only while spent + in flight + its own reservation + the
    reserve stays under it. The client therefore never sleeps for a reset here and never raises QuotaDeadline.
  * It does not start when the Folio is paused, or when the summary stage stopped asking for it this hour.
  * The first batch goes out alone and must bring the Folio's events; two batches in a row that bring none
    (lost, or answered without them) end the stage for this hour.
  * A run is marked in data/processed/folio_backfill_done.txt: OK once its Folio is journaled, FAILED when its
    report is gone, TRY each time it came back without its Folio. A run with OK, FAILED or three TRYs is never
    selected again. A parse error marks nothing: it is this code's fault, and twenty in a row stop the stage.
  * A re-fetched record that has neither gear nor talents is not appended over a journaled one that has them.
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
RESERVE = 1500.0            # points kept clear of the hour's ceiling when the switch names none
TRIES = 3                   # a run that came back without its Folio this many times is given up
LOST_STOP = 2               # batches in a row without any of the Folio's events end the stage for the hour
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

    def num(key, default, lo, hi):
        v = doc.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not (lo <= v <= hi):
            return default
        return float(v)
    max_runs = doc.get("max_runs")
    if isinstance(max_runs, bool) or not isinstance(max_runs, int) or max_runs < 1:
        max_runs = None
    return {"since": since, "until": doc.get("until"), "minutes": num("minutes", MINUTES, 0.1, MINUTES_MAX),
            "max_runs": max_runs, "reserve": num("reserve", RESERVE, folio.RESERVE, 1e9), "note": doc.get("note")}


def in_scope(f: dict, since: dict, region: str | None = None) -> bool:
    """The run started at or after its region's instant. A run with no start time is never in scope; a run
    whose region is not known is held to the latest instant of all."""
    st = f.get("start_time")
    if isinstance(st, bool) or not isinstance(st, (int, float)) or st != st or st <= 0:
        return False
    reg = region or f.get("region") or ""
    cut = since.get(reg, since.get("*")) if reg else max(since.values())
    return cut is not None and st >= cut


def run_regions(csv_path: pathlib.Path, keys: set[str]) -> dict[str, str]:
    """key -> the modal region of the run's rows in the export, for the runs in `keys`. {} when the export
    cannot be read: every run is then judged by the region its listing carries, or as unknown."""
    if not keys:
        return {}
    try:
        import pandas as pd
        df = pd.read_csv(csv_path, usecols=["report_code", "fight_id", "region"], dtype={"report_code": str, "region": str})
    except Exception:                                # noqa: BLE001 -- the export is a help, not a need
        return {}
    df = df.dropna(subset=["region", "report_code", "fight_id"])
    try:
        k = df["report_code"] + ":" + df["fight_id"].astype("int64").astype(str)
    except (TypeError, ValueError):
        return {}
    df = df.assign(_k=k)
    df = df[df["_k"].isin(keys)]
    out: dict[str, str] = {}
    for key, g in df.groupby("_k", sort=False):
        vc = g["region"].value_counts()
        if len(vc):
            out[key] = sorted(vc[vc == vc.iloc[0]].index)[0]     # the modal region; a tie goes to the first by name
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


def load_markers(path: pathlib.Path) -> set[str]:
    """Run keys never to be selected again: OK, FAILED because the report is gone, or TRIES times TRY."""
    out: set[str] = set()
    tries: Counter = Counter()
    if path.exists():
        with path.open() as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 2 or ":" not in parts[0]:
                    continue
                if parts[1] == "OK":
                    out.add(parts[0])
                elif parts[1] == "FAILED" and len(parts) >= 3 and PERMANENT_REPORT.search(parts[2] or ""):
                    out.add(parts[0])
                elif parts[1] == "TRY":
                    tries[parts[0]] += 1
    return out | {k for k, n in tries.items() if n >= TRIES}


def scan_gear(path: pathlib.Path, keys: set[str]) -> tuple[set[str], set[tuple]]:
    """One pass over the gear journal for the runs in `keys`: (runs that already have a Folio on any record,
    the (code, fight, character, server) identities whose journaled record has gear or talents)."""
    have: set[str] = set()
    geared: set[tuple] = set()
    if not path.exists() or not keys:
        return have, geared
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = HEAD.match(line)
            rec = None
            if m:
                key = f"{m.group(1)}:{m.group(2)}"
            else:                                   # a line some other writer shaped: read it the slow way
                try:
                    rec = json.loads(line)
                    key = f"{rec.get('report_code')}:{rec.get('fight_id')}"
                except (ValueError, AttributeError):
                    continue
            if key not in keys:
                continue
            if rec is None:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("folio"), dict):
                have.add(key)
            if rec.get("gear") is not None or rec.get("talents") is not None:
                geared.add((rec.get("report_code"), rec.get("fight_id"), rec.get("character"), rec.get("server")))
    return have, geared


def select(fights: dict, ok_done: set[str], markers: set[str], since: dict, regions: dict | None = None) -> list[dict]:
    """The runs in scope that are journaled and not marked, highest key first, newest first within a level:
    the page opens on the high keys of this reset. Copies, so the summary stage's own dicts are not marked."""
    out = []
    regions = regions or {}
    for k, f in fights.items():
        if k in ok_done and k not in markers and in_scope(f, since, regions.get(k)):
            g = dict(f)
            g["_bundle"], g["_lean"], g["_folio"] = False, False, True
            out.append(g)
    out.sort(key=lambda f: (-(f.get("key_level") or 0), -(f.get("start_time") or 0), f"{f['code']}:{f['fid']}"))
    return out


def run(fights: dict | None = None, now_s: float | None = None, switch: dict | None = None, log=print) -> dict:
    """One hourly run's share of the backfill. Returns the facts it also hands to write_outputs."""
    t0 = time.time()
    stats: Counter = Counter()
    spent0 = QUOTA.spent

    def finish(stop: str, candidates: int = 0, selected: int = 0) -> dict:
        if switch is None:
            return {"folio_backfill.stop": stop}       # off: no line anywhere, the hourly run is as it always was
        left = max(0, candidates - stats["runs"] - stats["failed"])
        rec = {"folio_backfill.on": int(switch is not None), "folio_backfill.candidates": candidates,
               "folio_backfill.selected": selected, "folio_backfill.sent": int(stats["sent"]),
               "folio_backfill.runs": int(stats["runs"]), "folio_backfill.players": int(stats["players"]),
               "folio_backfill.tries": int(stats["tries"]), "folio_backfill.failed": int(stats["failed"]),
               "folio_backfill.transient": int(stats["transient"]), "folio_backfill.lost_batches": int(stats["lost"]),
               "folio_backfill.kept_gear": int(stats["kept_gear"]), "folio_backfill.left": left,
               "folio_backfill.stop": stop, "folio_backfill.points": f"{max(0.0, QUOTA.spent - spent0):.0f}",
               "folio_backfill.wall_s": f"{time.time() - t0:.1f}"}
        fd.write_outputs(**rec)
        log(f"[folio backfill] {stop}: {stats['runs']:,} runs got their Folio ({stats['players']:,} player records) "
            f"of {stats['sent']:,} sent, {candidates:,} waiting at the start; {stats['tries']:,} came back without it, "
            f"{stats['failed']:,} reports gone, {stats['lost']:,} batches lost; {left:,} left; "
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

    def affordable(batch) -> bool:
        return bool(QUOTA.observed) and QUOTA.spent + QUOTA.inflight + fd.batch_est_cost(batch) + reserve < QUOTA.ceiling

    markers_path = fd.PROCESSED / MARKERS_NAME
    ok_done, marked, since = load_ok_done(fd.SUMMARIES_DONE), load_markers(markers_path), switch["since"]
    first = min(since.values())
    early = {k for k, f in fights.items() if k in ok_done and k not in marked
             and isinstance(f.get("start_time"), (int, float)) and f["start_time"] >= first}
    cands = select({k: fights[k] for k in early}, ok_done, marked, since, run_regions(fd.CSV_FILE, early))
    have, geared = scan_gear(fd.GEAR_FILE, {f"{f['code']}:{f['fid']}" for f in cands})
    cands = [f for f in cands if f"{f['code']}:{f['fid']}" not in have]
    todo = cands[:switch["max_runs"]] if switch["max_runs"] else cands
    log(f"[folio backfill] {len(cands):,} journaled runs of the reset have no Folio yet ({len(have):,} in scope already "
        f"have it); this run may send {len(todo):,} in {switch['minutes']:g} min, keeping {reserve:,.0f} points clear of "
        f"the ceiling ({QUOTA.spent:,.0f} of {QUOTA.ceiling:,.0f} spent); selection in {time.time() - t0:.1f}s", flush=True)
    if not todo:
        return finish("done", len(cands), 0)
    batches = [todo[i:i + fd.SUMMARY_BATCH] for i in range(0, len(todo), fd.SUMMARY_BATCH)]
    if not affordable(batches[0]):
        return finish("budget", len(cands), len(todo))
    if time.time() >= wall:
        return finish("wall", len(cands), len(todo))

    fd.PROCESSED.mkdir(parents=True, exist_ok=True)
    for pth in (fd.GEAR_FILE, markers_path):
        fd._repair_tail(pth)
    hero = getattr(fd.fetch_summaries, "hero", None) or fd.HeroResolver()
    # parse_node and _fetch_batch keep the summary stage's Folio tallies; this stage's requests are not that
    # stage's, and its report has been written: put the tallies back as they were when this stage is over
    tally0, run0 = Counter(fd.FOLIO_TALLY), dict(fd.FOLIO_RUN)
    fd.FOLIO_RUN["hot"] = 0
    it = iter(batches)
    stop = "done"
    proved = False
    lost_row = parse_streak = n_back = 0
    gear_fh = fd.GEAR_FILE.open("a")
    mark_fh = markers_path.open("a")
    try:
        with ThreadPoolExecutor(max_workers=fd.SUMMARY_WORKERS) as pool:
            futures: set = set()
            sent_as: dict = {}                     # future -> its batch, so one that never started can be taken back

            def fill() -> str | None:
                """Submit while there is room; the reason nothing more is submitted, or None."""
                while len(futures) < (fd.SUMMARY_WORKERS * 2 if proved else 1):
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
                    fut = pool.submit(fd._fetch_batch, b)
                    sent_as[fut] = b
                    futures.add(fut)
                return None

            why = fill()
            try:
                while futures:
                    fut = next(as_completed(futures))
                    futures.remove(fut)
                    batch, rep, errmap, _spent = fut.result()
                    n_back += 1
                    brought = 0                    # runs of this batch whose answer carried the Folio's events
                    judged = 0                     # runs of this batch whose answer can say anything about the Folio
                    stripped = not any(f.get("_folio") for f in batch)   # a worker took the marks off: the Folio is failing
                    if rep is None or stripped:
                        stats["transient"] += len(batch)
                    else:
                        msgs = {errmap.get(f"a{i}", "") for i in range(len(batch))}
                        uniform = len(batch) > 1 and len(msgs) == 1 and next(iter(msgs))   # the request's fault, not the reports'
                        if uniform and stats["logged"] < LOG_LINES:
                            stats["logged"] += 1
                            log(f"[folio backfill] whole batch errored: {str(uniform)[:160]}", flush=True)
                        for i, f in enumerate(batch):
                            key = f"{f['code']}:{f['fid']}"
                            node = rep.get(f"a{i}")
                            if not node or not node.get("table"):
                                msg = errmap.get(f"a{i}", "")
                                on_report = f"a{i}" in getattr(errmap, "top", ())
                                # gone only when the error sits on the report itself AND names it as gone; a whole
                                # batch of such reports is still eight reports that are gone
                                if msg and on_report and PERMANENT_REPORT.search(msg):
                                    mark_fh.write(f"{key}\tFAILED\t{msg[:100]}\n")
                                    stats["failed"] += 1       # the report is gone: that says nothing about the Folio
                                else:
                                    stats["transient"] += 1
                                    judged += 1
                                continue
                            judged += 1
                            try:
                                _rows, gear_rows = fd.parse_node(f, node, hero, {})
                            except (ValueError, KeyError, TypeError, AttributeError) as e:
                                stats["parse_failed"] += 1
                                stats["transient"] += 1
                                parse_streak += 1
                                if stats["logged"] < LOG_LINES:
                                    stats["logged"] += 1
                                    log(f"[folio backfill] parse failed {key}: {type(e).__name__}: {str(e)[:120]}", flush=True)
                                if parse_streak >= PARSE_STREAK_ABORT:
                                    raise ParseStreak(f"{parse_streak} parse failures in a row ({type(e).__name__}: {str(e)[:80]})")
                                continue
                            parse_streak = 0
                            with_folio = [g for g in gear_rows if isinstance(g.get("folio"), dict)]
                            if not with_folio:
                                mark_fh.write(f"{key}\tTRY\n")      # asked, and the Folio did not come: three of these and it is given up
                                stats["tries"] += 1
                                continue
                            wrote = 0
                            for g in with_folio:
                                ident = (g.get("report_code"), g.get("fight_id"), g.get("character"), g.get("server"))
                                if g.get("gear") is None and g.get("talents") is None and ident in geared:
                                    stats["kept_gear"] += 1        # the journaled record has gear and this copy has none: it stays
                                    continue
                                gear_fh.write(json.dumps(g, ensure_ascii=False) + "\n")
                                wrote += 1
                            mark_fh.write(f"{key}\tOK\n")
                            stats["runs"] += 1
                            stats["players"] += wrote
                            brought += int(any(isinstance(g["folio"].get("a"), dict) for g in with_folio))
                        gear_fh.flush()
                        mark_fh.flush()
                    # What this batch says about the request. It is proved by a run whose events came back. A lost
                    # batch, or one answered with none of them, counts towards the stop. A batch of nothing but
                    # reports that are gone says nothing either way.
                    if brought:
                        proved, lost_row = True, 0
                    elif rep is None or stripped or judged:
                        lost_row += 1
                        stats["lost"] += 1
                        if not proved or lost_row >= LOST_STOP or stripped:
                            why = "probe" if not proved else "lost"
                            for o in list(futures):          # what no worker has started is taken back, not sent
                                if o.cancel():
                                    futures.discard(o)
                                    stats["sent"] -= len(sent_as.get(o, ()))
                    if why is None:
                        why = fill()
                    if n_back % 25 == 0:
                        log(f"[folio backfill] {stats['runs']:,} runs done | {stats['runs'] / max(time.time() - t0, 1):.1f} runs/s | "
                            f"{QUOTA.spent:,.0f} of {QUOTA.ceiling:,.0f} points", flush=True)
            except QuotaDeadline as e:                       # the reserve should make this unreachable
                why = "budget"
                log(f"[folio backfill] budget: {e}", flush=True)
                pool.shutdown(wait=False, cancel_futures=True)
            except ParseStreak as e:
                why = "parse"
                log(f"[folio backfill] ABORT: {e}; nothing is marked, the next run tries again", flush=True)
                pool.shutdown(wait=False, cancel_futures=True)
            if why:
                stop = why
    finally:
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
