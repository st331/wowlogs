#!/usr/bin/env python3
"""The test realm (PTR): its hourly collection from Warcraft Logs.

Owner, 2026-12-21: "add back in a PTR toggle and start reading reports from PTR. keep the data window for PTR to
be one reset, however, keep data for the same period as you keep for live. read as many reports as available
already to populate the PTR toggle."

A test zone has no leaderboard (Warcraft Logs answers "Invalid raid zone specified."), so its runs are found by
listing the zone's reports and reading each report's fight list. Each completed key is then asked for its
Summary table ONCE, with the live collector's own request and parser (fetch_data.batch_query, batch_est_cost,
parse_node, HeroResolver, alias_error_map, PERMANENT_ERROR), so a test-realm row has the shape of a live one.
Nothing else of fetch_data is used: none of its stages, none of its files. Every path this module WRITES comes
from scripts/ptr_source.py, and all of them are under data/processed/ptr or data/ptr. What it reads besides its
own files: the switch (data/ptr.json) and, through the live modules, the hero talent map, the cadence file and
the Folio's pause switch (data/folio.paused or FOLIO=off pauses the test realm's Folio as well).

It is one process, run once an hour by its own workflow step after the live site is published, and it runs five
stages in this order:

  restore  when the state is absent (a lost cache) and the committed seed in data/ptr/ is there, the five seed
           files are unpacked into their places. Never over a file that exists.
  sweep    per zone of the switch: the zone's reports that started in the last 24 days are listed (five pages
           to a request, walked until has_more_pages is false; a page that comes back null is an error for
           that zone this hour, never the end of the list). A report's fight list is read when it was never
           read, or when its listing shows an end later than the one it was read at: it has grown. Newest
           first, fifteen reports to a request. A completed key (a keystone level, kill, a keystone time) on
           one of the switch's encounters becomes one line of state/runs.jsonl; one on any other encounter is
           counted and not kept. A report already read whose listing has not grown is never asked again.
  fetch    the runs that started inside the window (24 days back from the newest run found), duplicate uploads
           of one run collapsed BEFORE a point is spent on them, newest first, eight to a request. The answer
           is written to raw/summaries.jsonl first, then parsed; the player rows and gear records reach disk
           before the run's OK marker.
  prune    rows, gear records and raw answers of runs that started before the window leave; the markers, the
           run list and the report list are kept 60 days, so that a run whose rows have left is not found a
           second time.
  export   the CSV the builder reads (the columns of the live CSV, in its order), the timers found from the
           in-game ratings, the names the logs themselves give, the health lines, and the committed seed.

WHAT KEEPS IT BEHIND THE LIVE RUN.
  * One request at a time, each sent only while the governor HAS a reading of the account's points and
    spent + this request's reservation + the switch's reserve stays under the hour's ceiling (the reserve is
    never under 5,500: what an hourly live run needs of the window). Nothing is sent blind.
  * Its own clock: the switch's minutes, and never past 52 minutes into the job (JOB_START). Started more
    than 42 minutes into the job it collects nothing. While it runs, that clock is the governor's deadline and
    the client may not sleep longer than 20 seconds, so a refused admission or an HTTP 429 ends the collection
    instead of waiting for a window.
  * Two failed requests in a row end the collection for the hour.
  * It never exits non-zero for what the data or the network did. An exception is printed as a workflow
    warning, the journals are closed and the export is still tried.

NO RUN IS PULLED TWICE.
  * state/done.txt holds a marker for every run that was answered: OK, or FAILED with why. A FAILED marker is
    written when the report itself is gone or private (the error sits on the report), or when the answer does
    not parse. Anything else leaves the run for the next hour.
  * The answer is kept as it came (raw/summaries.jsonl) BEFORE it is parsed. At the start of every fetch stage
    a run that has no OK marker and whose answer is held is parsed again from the raw journal, without a
    request: after a process killed between the answer and its marker, and after a parser fault is mended.
  * When at least half of twenty or more runs fetched in one hour fail to parse, that is a fault in the code
    and not in the reports: the stage stops, a workflow warning is printed and NO FAILED marker of that hour is
    written. The answers are in the raw journal and are parsed from there once the fault is mended.
  * The seed in data/ptr/ (the report list, the run list, the markers, the rows, the gear) is written every
    run and committed with the daily export. After a lost cache it is what is restored.

Command line: no argument runs the hour's collection. --stage export does the restore, the prune and the
export alone and sends no request (it leaves the health lines of the last collection as they are).
--minutes N replaces the switch's minutes (clamped to the same 1..12).
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import pathlib
import re
import shutil
import signal
import statistics
import sys
import threading
import time
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ptr_source as src            # noqa: E402  every path of the test realm, and its switch
import retention                    # noqa: E402
import folio                        # noqa: E402
import wcl_client as wcl            # noqa: E402
import fetch_data as fd             # noqa: E402  its request, its parser, its error rules; never its files

DAY_MS = retention.DAY_MS
KEEP_DAYS = retention.RETENTION_DISK_DAYS   # 24: rows, gear and raw answers, the period live keeps
SMALL_KEEP_DAYS = 60                # the markers, the run list and the report list: tiny, and a marker that
                                    # left with its rows would let the run be pulled again
LIST_PAGES = 5                      # pages of a zone's report list in one request
LIST_LIMIT = 100                    # reports a page
LIST_PAGES_MAX = 400                # a list still going after this many pages is taken as incomplete
FIGHTS_BATCH = 15                   # reports whose fight list is read in one request
SUMMARY_BATCH = 8                   # runs in one request, as the live stage sends them
FAILS_STOP = 2                      # failed requests in a row that end the hour's collection
LATE_START_S = 42 * 60              # started later than this into the job: nothing is collected
JOB_END_S = 52 * 60                 # no request later than this into the job
SLEEP_CAP_S = 20.0                  # the longest the client may sleep; a wait for the window is always longer
SYSTEMIC_MIN, SYSTEMIC_SHARE = 20, 0.5
DEDUPE_GAP_MS = fd.DEDUPE_START_GAP_MS      # two uploads of one run start within this of each other (120 s)
PARSE_ERRORS = (ValueError, KeyError, TypeError, AttributeError)    # what the live stage records as FAILED

# THE TIMER, FROM THE IN-GAME RATING. Warcraft Logs has no par time for a test zone (keystoneBonus is 0 on
# every key), but the rating the game gives a key of +10 or above is a function of the clock and the timer
# (measured 2026-12-21 on 163 rated keys, scripts/diag_ptr_census.py):
#   over the timer   rating = 320 - 15 x over / 0.4, down to 305 at 40 % over, whatever the level
#   in time          rating = base + 15 x under / 0.4, up to base + 15 at 40 % under; base 320 at +10,
#                    335 at +11, 365 at +12 and 15 a level from there
# so each such run NAMES the timer. A rating is given to a hundredth, which is a third of a second of timer.
# Three kinds of run name nothing: one at a cap or a floor (it only bounds the timer); a key under +10 (the
# ratings of a timed +9 fall in the band an over-time +10 uses); and one whose rating is a whole number. Some
# logs carry the clock in whole seconds and the rating in whole points (seen 2026-12-21 in report
# Nr6Y9x4GgRAb7Fha, fight 1: +17, 1,954,000 ms, rating 442), and half a point of rating is half a minute of
# timer. A cap, a floor and a base are whole numbers too, so that one rule covers them.
RATING_OVER_TOP, RATING_OVER_FLOOR, RATING_STEP, RATING_SPAN = 320.0, 305.0, 15.0, 0.4
RATING_EPS = 0.005                  # a rating this close to a whole number is one (it is held in a 32-bit float)
PAR_NEAR_S = 1.5                    # a candidate within this of the median agrees with it: a spread of 3 s
# A dungeon has a timer when at least four in five of its candidates agree. NOT "every candidate" (2026-12-21):
# the census of that day printed 23 in-time candidates for Magisters' Terrace, 22 of them within a third of a
# second of 34:00 and one at 33:31. Whatever makes a stray (that one was probably a run on its cap, which names
# nothing here), one in a dungeon's thirty must not take the dungeon's timer away for the 24 days it stays in
# the window. A timer that was changed on the realm (two camps of runs) still does. The candidates that do not
# agree are counted (off), never dropped in silence.
PAR_AGREE = 0.8
VERDICT_BAND_MS = 1000.0            # this close to the timer the rating decides, where there is one

LIST_FIELDS = "{ has_more_pages current_page data { code startTime endTime region { compactName } } }"
FIGHT_FIELDS = ("fights(killType: All) { id encounterID keystoneLevel keystoneAffixes keystoneTime "
                "keystoneBonus kill rating startTime endTime }")
CODE_OK = re.compile(r"[A-Za-z0-9]{1,40}")
# a raw journal line as this module writes it: the run's identity is at its head
RAW_HEAD = re.compile(rb'\{"code":"([^"\\]+)","fid":(\d+),')

STOP = False        # a stop signal arrived: the request in hand is the last


def now() -> float:
    """The clock, in one place."""
    return time.time()


def say(msg: str) -> None:
    print(f"[ptr] {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"::warning::[ptr] {msg}", flush=True)


def _handle_stop(signum, frame) -> None:
    global STOP
    STOP = True
    say(f"signal {signum} received: the request in hand is the last, then the export")


class Stop(Exception):
    """The hour's collection ends here: the reserve, the clock, or failed requests. Not a failure of the run:
    what was not reached waits for the next hour, and the export follows."""

    def __init__(self, why: str, text: str):
        super().__init__(text)
        self.why = why


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _one_line(s, n: int = 160) -> str:
    return " ".join(str(s).split())[:n]


def _iso(ms) -> str:
    return retention.iso(ms)


def _mmss(seconds: float) -> str:
    t = round(seconds, 1)       # rounded first: 1919.97 is 32:00.0, not 31:60.0
    return f"{int(t // 60)}:{t % 60:04.1f}"


# ---------------------------------------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------------------------------------

def _whole_record(tail: bytes, marker: bool) -> bool:
    """A last line that lacks only its newline: a whole marker (key, tab, OK or FAILED), or a whole JSON object."""
    if marker:
        parts = tail.split(b"\t")
        return len(parts) >= 2 and b":" in parts[0] and parts[1] in (b"OK", b"FAILED")
    try:
        return isinstance(json.loads(tail), dict)
    except ValueError:
        return False


def repair_tail(path: pathlib.Path) -> None:
    """An append-only file must end with a newline before anything is appended to it.

    A last line without one was torn by a kill. Half a record is cut off: it says nothing, it would join the
    next record, and every later reader would trip over it for as long as the file lives. A last line that is
    a whole record and lacks only its newline is given it."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return
    if size == 0:
        return
    with path.open("rb+") as fh:
        fh.seek(-1, os.SEEK_END)
        if fh.read(1) == b"\n":
            return
        start, tail = size, b""
        while start > 0:                    # walk back to the newline before the torn line
            step = min(65536, start)
            fh.seek(start - step)
            chunk = fh.read(step)
            cut = chunk.rfind(b"\n")
            if cut >= 0:
                tail = chunk[cut + 1:] + tail
                start = start - step + cut + 1
                break
            tail = chunk + tail
            start -= step
        if _whole_record(tail, marker=path.name.endswith(".txt")):
            fh.seek(0, os.SEEK_END)
            fh.write(b"\n")
            say(f"{path.name}: its last line lacked a newline; given one")
        else:
            fh.truncate(start)
            say(f"{path.name}: a torn last line ({len(tail):,} bytes of half a record) was cut off")


def repair_journals() -> None:
    """Every append-only file of the test realm, before anything reads it or appends to it."""
    for path in (src.RUNS_FILE, src.DONE_FILE, src.PLAYERS_FILE, src.GEAR_FILE, src.RAW_FILE):
        repair_tail(path)


def read_jsonl(path: pathlib.Path):
    """The parsed lines of a journal. A line that does not parse (a torn one) is skipped and counted."""
    bad = 0
    try:
        with path.open("rb") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if isinstance(rec, dict):
                    yield rec
                else:
                    bad += 1
    except FileNotFoundError:
        return
    if bad:
        say(f"skipped {bad} unreadable line(s) in {path.name}")


def write_atomic(path: pathlib.Path, data, tmp_dir: pathlib.Path | None = None) -> None:
    """A temp file, then a replace: a reader never sees half a file. The temp file sits beside the target, or
    in tmp_dir when the target's folder is one a kill must leave clean."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    if tmp_dir is not None:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / (path.name + ".tmp")
    if isinstance(data, str):
        tmp.write_text(data, encoding="utf-8")
    else:
        tmp.write_bytes(data)
    os.replace(tmp, path)


def rewrite_without(path: pathlib.Path, leaves) -> tuple[int, int]:
    """(lines kept, lines that left): the file again without the lines `leaves(line as bytes)` is true for.
    Through a temp file; the file is not touched when no line leaves."""
    if not path.exists():
        return 0, 0
    tmp = path.with_name(path.name + ".tmp")
    kept = gone = 0
    with path.open("rb") as fh, tmp.open("wb") as out:
        for line in fh:
            if leaves(line):
                gone += 1
                continue
            out.write(line if line.endswith(b"\n") else line + b"\n")
            kept += 1
    if gone:
        os.replace(tmp, path)
    else:
        tmp.unlink()
    return kept, gone


def load_reports() -> dict:
    """{code: {zone, start, end, region, read_end, keys, gone?, other?}}: every listed report. `end` is its end
    as last listed; `read_end` the listed end its fight list was read at (None: never read); `other` its
    completed keys on encounters the switch does not name, per encounter id."""
    try:
        doc = json.loads(src.REPORTS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        warn(f"{src.REPORTS_FILE.name} is unreadable ({type(e).__name__}): every listed report reads as never "
             f"read and its fight list is asked again; no run is asked again for that")
        return {}
    reps = doc.get("reports") if isinstance(doc, dict) else None
    return {c: r for c, r in reps.items() if isinstance(r, dict)} if isinstance(reps, dict) else {}


def save_reports(reports: dict) -> None:
    write_atomic(src.REPORTS_FILE, json.dumps({"v": 1, "reports": reports}, sort_keys=True,
                                              separators=(",", ":"), ensure_ascii=False))


def load_runs() -> dict:
    """{code:fid -> run}: every completed key found in a fight list. The first line of a key stands."""
    out: dict = {}
    for rec in read_jsonl(src.RUNS_FILE):
        if rec.get("code") is None or rec.get("fid") is None:
            continue
        out.setdefault(f"{rec['code']}:{rec['fid']}", rec)
    return out


def load_done() -> dict:
    """{code:fid -> (OK | FAILED, why)}: the last marker of a run stands. A torn line has no status."""
    out: dict = {}
    try:
        with src.DONE_FILE.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and ":" in parts[0] and parts[1] in ("OK", "FAILED"):
                    out[parts[0]] = (parts[1], parts[2] if len(parts) > 2 else "")
    except FileNotFoundError:
        pass
    return out


def mark(fh, key: str, status: str, why: str = "") -> None:
    """One marker, on disk when this returns."""
    fh.write(f"{key}\t{status}" + (f"\t{_one_line(why, 200)}" if why else "") + "\n")
    fh.flush()


def raw_keys() -> set:
    """The runs whose answer the raw journal holds, read off the head of each line."""
    out: set = set()
    try:
        with src.RAW_FILE.open("rb") as fh:
            for line in fh:
                m = RAW_HEAD.match(line)
                if m:
                    out.add(f"{m.group(1).decode('utf-8', 'replace')}:{int(m.group(2))}")
    except FileNotFoundError:
        pass
    return out


def load_raw(keys: set) -> dict:
    """{code:fid -> the raw line} for the runs asked for. Only their lines are parsed; a torn one is not there."""
    out: dict = {}
    if not keys:
        return out
    try:
        with src.RAW_FILE.open("rb") as fh:
            for line in fh:
                m = RAW_HEAD.match(line)
                if not m:
                    continue
                key = f"{m.group(1).decode('utf-8', 'replace')}:{int(m.group(2))}"
                if key not in keys:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get("table"), dict):
                    out[key] = rec
    except FileNotFoundError:
        pass
    return out


# ---------------------------------------------------------------------------------------------------------
# the clock and the request
# ---------------------------------------------------------------------------------------------------------

def clock(start_s: float, minutes: float, env=None) -> tuple[float, bool]:
    """(the instant after which no request is sent, started too late).

    The switch's minutes from now, and never past 52 minutes into the job: the live run's own steps (the cache
    save, the daily commit, arming the next hour) follow this one. Started more than 42 minutes into the job,
    the hour is the live run's and nothing is collected."""
    env = os.environ if env is None else env
    t_end = start_s + minutes * 60.0
    try:
        job = float(env.get("JOB_START") or 0)
    except (TypeError, ValueError):
        job = 0.0
    if not job > 0 or job != job or job == float("inf"):
        return t_end, False
    return min(t_end, job + JOB_END_S), (start_s - job) > LATE_START_S


class Hour:
    """One hour's collection: the client, its clock, its reserve, and what it counted."""

    def __init__(self, sw: dict, client, t_end: float):
        self.sw, self.client, self.t_end = sw, client, t_end
        self.reserve = float(sw["reserve"])
        self.fails_row = 0          # failed requests in a row
        self.n: Counter = Counter()
        self.points = 0.0           # what the account's spend rose by across this module's requests
        self.listed: set = set()    # report codes listed this hour
        self.incomplete: list = []  # zones whose list did not come whole this hour


def ask(hour: Hour, query: str, est: float):
    """One request to Warcraft Logs. The answer's data; None when the request failed whole (its work stays
    for the next hour); Stop when the hour's collection ends here.

    THE RESERVE: the request is sent only while the governor has a reading of the account's points and
    spent + this request's reservation + the reserve is under the ceiling. The points are the ACCOUNT's, so
    what the live run spent this hour, and the owner's own lookups, are in the reading."""
    if STOP:
        raise Stop("deadline", "a stop signal")
    if now() >= hour.t_end:
        raise Stop("deadline", "its minutes are over")
    q = wcl.QUOTA
    if not q.observed:
        raise Stop("reserve", "the governor has no reading of the account's points: nothing is sent blind")
    if q.spent + est + hour.reserve >= q.ceiling:
        raise Stop("reserve", f"the reserve is reached: {q.spent:,.0f} points spent by the account, {est:.0f} "
                              f"for the next request, {hour.reserve:,.0f} kept under the ceiling of {q.ceiling:,.0f}")
    before = q.spent
    try:
        data = hour.client.query(query, est_cost=est, fail_after=2)
    except wcl.QuotaDeadline as e:
        raise Stop("deadline" if now() >= hour.t_end else "reserve",
                   f"the client stopped instead of waiting ({_one_line(e)})") from None
    except RuntimeError as e:
        hour.n["requests.failed"] += 1
        hour.fails_row += 1
        say(f"a request failed whole ({_one_line(e)}); what it asked for waits for the next hour")
        if hour.fails_row >= FAILS_STOP:
            raise Stop("errors", f"{hour.fails_row} requests in a row failed") from None
        return None
    hour.fails_row = 0
    hour.n["requests"] += 1
    after = wcl.QUOTA.spent
    hour.points += (after - before) if after >= before else after      # a smaller reading: the window rolled
    return data


# ---------------------------------------------------------------------------------------------------------
# restore
# ---------------------------------------------------------------------------------------------------------

def seed_order() -> list:
    """The seed's files in the order they are written, and unpacked: the report list (it says which fight
    lists were read) after the run list those runs are in, and the markers last, after the rows they stand
    for. A seed caught half written, or a restore killed half way, then never says more than it holds: a
    marker without its rows would keep a run off the page for good, and it would never be asked again."""
    last = (src.REPORTS_FILE, src.DONE_FILE)
    return sorted(src.SEED_FILES, key=lambda nd: last.index(nd[1]) + 1 if nd[1] in last else 0)


def restore() -> bool:
    """Unpack the committed seed when the state is absent (the cache was lost). True when it did.

    The markers are the witness: no state/done.txt and a seed of it. A file that exists is never written
    over, and the markers are unpacked LAST, so a restore that is killed half way is taken up again."""
    seed_done = next(src.SEED_DIR / name for name, dst in src.SEED_FILES if dst == src.DONE_FILE)
    if src.DONE_FILE.exists() or not seed_done.exists():
        return False
    n = 0
    for name, dst in seed_order():
        gz = src.SEED_DIR / name
        if not gz.exists() or dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp")
        try:
            with gzip.open(gz, "rb") as fin, tmp.open("wb") as out:
                shutil.copyfileobj(fin, out)
        except (OSError, EOFError, ValueError) as e:
            warn(f"the seed file {name} could not be unpacked ({type(e).__name__}: {_one_line(e)}); "
                 f"{dst.name} starts empty")
            tmp.unlink(missing_ok=True)
            continue
        os.replace(tmp, dst)
        n += 1
    say(f"the state was absent (a lost cache): {n} of {len(src.SEED_FILES)} files restored from the committed "
        f"seed in {src.SEED_DIR.name}/")
    return True


# ---------------------------------------------------------------------------------------------------------
# sweep
# ---------------------------------------------------------------------------------------------------------

def list_query(zone: int, lo_ms: int, hi_ms: int, page: int) -> str:
    parts = [f"a{i}: reports(zoneID: {int(zone)}, startTime: {int(lo_ms)}, endTime: {int(hi_ms)}, "
             f"limit: {LIST_LIMIT}, page: {page + i}) {LIST_FIELDS}" for i in range(LIST_PAGES)]
    return "{ reportData { " + " ".join(parts) + " } }"


def fights_query(codes: list) -> str:
    parts = [f'a{i}: report(code: "{c}") {{ code startTime endTime region {{ compactName }} {FIGHT_FIELDS} }}'
             for i, c in enumerate(codes)]
    return "{ reportData { " + " ".join(parts) + " } }"


def _region(node) -> str:
    reg = node.get("region") if isinstance(node, dict) else None
    name = reg.get("compactName") if isinstance(reg, dict) else None
    return name.upper() if isinstance(name, str) else ""


def list_zone(hour: Hour, zone: int, lo_ms: int, hi_ms: int) -> tuple[list, bool]:
    """([{code, start, end, region}], whether the list came whole): the zone's reports that started inside
    the bounds. The bounds are in the request (Warcraft Logs bounds the list by a report's START).

    The list gives no total and is not in start order, so it is walked until has_more_pages is false. A page
    that comes back null is an ERROR: the list is incomplete this hour, never ended. (The sweep of July 2026
    took a null page for the end of the list and lost the rest of it without a line in the log.)"""
    out, page = [], 1
    while page <= LIST_PAGES_MAX:
        data = ask(hour, list_query(zone, lo_ms, hi_ms, page), float(LIST_PAGES))
        if data is None:
            return out, False
        rd = data.get("reportData") if isinstance(data.get("reportData"), dict) else {}
        for i in range(LIST_PAGES):
            node = rd.get(f"a{i}")
            rows = node.get("data") if isinstance(node, dict) else None
            if not isinstance(rows, list):
                say(f"zone {zone}: page {page + i} of the report list came back empty-handed: the list is "
                    f"incomplete this hour")
                return out, False
            for r in rows:
                code = r.get("code") if isinstance(r, dict) else None
                if not isinstance(code, str) or not CODE_OK.fullmatch(code):
                    hour.n["reports.unreadable"] += 1
                    continue
                st, en = r.get("startTime"), r.get("endTime")
                out.append({"code": code, "start": int(st) if _num(st) else 0, "end": int(en) if _num(en) else 0,
                            "region": _region(r)})
            if not node.get("has_more_pages"):
                return out, True
        page += LIST_PAGES
    say(f"zone {zone}: the report list had not ended after {LIST_PAGES_MAX} pages: taken as incomplete")
    return out, False


def needs_read(rep: dict, lo_ms: float) -> bool:
    """Never read, or its listing shows an end later than the end it was read at: the report has grown.
    Only a report that started inside the listing's bounds: an older one holds no run of the window."""
    if (rep.get("start") or 0) < lo_ms:
        return False
    read_end = rep.get("read_end")
    return read_end is None or (rep.get("end") or 0) > read_end


def completed_keys(code: str, rep: dict, node: dict, encounters: dict, zone: int) -> tuple[list, dict]:
    """(run records, {other encounter id: completed keys}) from one report's fight list.

    A completed key is a fight with a keystone level, kill true and a keystone time. A fight's times are
    relative to its report, so its start is the report's start plus its own. The region is the REPORT's (its
    uploader's): a test-realm player carries none."""
    base = node.get("startTime") if _num(node.get("startTime")) else (rep.get("start") or 0)
    region = _region(node) or rep.get("region") or ""
    found, other = [], Counter()
    for f in node.get("fights") or []:
        if not isinstance(f, dict):
            continue
        level, ks, fid = f.get("keystoneLevel"), f.get("keystoneTime"), f.get("id")
        if not _num(level) or level <= 0 or not f.get("kill") or not _num(ks) or ks <= 0 or not _num(fid):
            continue
        enc = f.get("encounterID")
        if enc not in encounters:
            other[str(enc)] += 1
            continue
        rating = f.get("rating")
        found.append({
            "code": code, "fid": int(fid), "enc": enc, "dungeon": encounters[enc], "key_level": int(level),
            "keystone_ms": ks, "rating": rating if _num(rating) and rating > 0 else None,
            "bonus": f.get("keystoneBonus"),
            "affixes": f.get("keystoneAffixes") if isinstance(f.get("keystoneAffixes"), list) else [],
            "start_time": base + (f.get("startTime") if _num(f.get("startTime")) else 0),
            "end_time": base + (f.get("endTime") if _num(f.get("endTime")) else 0),
            "region": region, "zone": zone})
    return found, dict(other)


def sweep(hour: Hour, reports: dict, runs: dict) -> None:
    """List each zone's reports, read the fight lists that are new or have grown, journal the completed keys.

    The order on disk: a report's runs reach state/runs.jsonl before the report is marked read, so a kill
    between the two costs one more read of that fight list and never a run."""
    sw = hour.sw
    enc = sw["encounters"]
    now_ms = int(now() * 1000)
    lo_ms = now_ms - KEEP_DAYS * DAY_MS
    # A report read while the switch did not name one of its dungeons is read again once the switch does:
    # its keys on that encounter were counted then, and not kept.
    reopened = 0
    for rep in reports.values():
        if rep.get("read_end") is not None and any(str(e) in (rep.get("other") or {}) for e in enc):
            rep["read_end"] = None
            reopened += 1
    if reopened:
        say(f"{reopened} report(s) hold keys on an encounter the switch now names: read again")
    src.RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)
    repair_tail(src.RUNS_FILE)
    runs_fh = src.RUNS_FILE.open("a", encoding="utf-8")
    try:
        for zone in sw["zones"]:
            listed, whole = list_zone(hour, zone, lo_ms, now_ms)
            for r in listed:
                rep = reports.setdefault(r["code"], {"read_end": None})
                rep["zone"], rep["start"] = zone, r["start"]
                rep["end"] = max(r["end"], rep.get("end") or 0)
                rep["region"] = r["region"] or rep.get("region") or ""
            hour.listed.update(r["code"] for r in listed)
            if not whole:
                hour.incomplete.append(zone)
            save_reports(reports)
            need = sorted((c for c, rep in reports.items() if rep.get("zone") == zone and needs_read(rep, lo_ms)),
                          key=lambda c: (-(reports[c].get("start") or 0), c))
            grown = sum(1 for c in need if reports[c].get("read_end") is not None)
            say(f"zone {zone}: {len(listed):,} reports listed that started since {_iso(lo_ms)}"
                + ("" if whole else " (the list is INCOMPLETE this hour)")
                + f"; {len(need):,} fight lists to read ({grown:,} of reports that have grown)")
            for i in range(0, len(need), FIGHTS_BATCH):
                batch = need[i:i + FIGHTS_BATCH]
                data = ask(hour, fights_query(batch), float(len(batch)))
                if data is None:
                    continue
                rd = data.get("reportData") if isinstance(data.get("reportData"), dict) else {}
                errs = fd.alias_error_map(data.get("_errors"))
                lines, read = [], []
                for j, code in enumerate(batch):
                    rep, node = reports[code], rd.get(f"a{j}")
                    if not isinstance(node, dict) or not isinstance(node.get("fights"), list):
                        msg = errs.get(f"a{j}", "")
                        if (not isinstance(node, dict) and f"a{j}" in errs.top and msg
                                and fd.PERMANENT_ERROR.search(msg)):
                            read.append((code, None, None))     # the report is gone or private
                        else:
                            hour.n["reports.unanswered"] += 1   # asked again next hour
                        continue
                    found, other = completed_keys(code, rep, node, enc, zone)
                    for rec in found:
                        key = f"{rec['code']}:{rec['fid']}"
                        if key not in runs:
                            runs[key] = rec
                            lines.append(rec)
                    read.append((code, len(found), other))
                for rec in lines:
                    runs_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                runs_fh.flush()
                hour.n["runs.new"] += len(lines)
                for code, n_keys, other in read:
                    rep = reports[code]
                    hour.n["reports.read"] += 1
                    hour.n["reports.grown"] += int(rep.get("read_end") is not None)
                    # the end the LISTING gave, not the fight list's: what the next listing is compared with
                    rep["read_end"] = rep.get("end") or 0
                    if n_keys is None:
                        rep["gone"] = 1
                        hour.n["reports.gone"] += 1
                        continue
                    rep.pop("gone", None)
                    rep["keys"] = n_keys
                    if other:
                        rep["other"] = other
                    else:
                        rep.pop("other", None)
                save_reports(reports)
    finally:
        runs_fh.close()
        save_reports(reports)


# ---------------------------------------------------------------------------------------------------------
# fetch
# ---------------------------------------------------------------------------------------------------------

def window_of(runs: dict, now_ms: float) -> tuple[float, float, dict]:
    """(cut, anchor, {key: run} inside the window): 24 days back from the newest plausible start among the
    runs found, the rule live keeps to (retention.py). A quiet realm freezes the window; it does not slide
    past the runs the page still shows. Only a run DATED before the cut is outside."""
    cut_ms, anchor_ms = retention.disk_cut_ms((r.get("start_time") for r in runs.values()), now_ms)
    return cut_ms, anchor_ms, {k: r for k, r in runs.items()
                               if retention.in_window(r.get("start_time"), cut_ms, now_ms)}


def rank_of(key: str, done: dict, held: set) -> int:
    """Where a copy of a run stands: 0 journaled OK; 1 answered, the answer held in the raw journal, no marker;
    2 not asked yet; 3 FAILED with its answer held (it did not parse); 4 FAILED, its report gone."""
    status = done.get(key, ("", ""))[0]
    if status == "OK":
        return 0
    if not status:
        return 1 if key in held else 2
    return 3 if key in held else 4


def distinct(window: dict, done: dict, held: set) -> tuple[list, int]:
    """([one key per run], uploads collapsed into another): re-uploads of one run are collapsed BEFORE a point
    is spent on them.

    Every member of a group can upload the same key, each as a report of its own. The rule is the live
    collector's (fetch_data.dedupe_fights): same encounter, same key level, the same keystone clock to a tenth
    of a second, and starts within 120 s of each other, chained. A run with no clock is never merged.
    Which copy stands for the run: one already journaled; else one whose answer is held; else one not asked
    yet, so that a run whose first upload is private is read from its second; a FAILED copy last. Ties go to
    the lowest key, so the choice is the same every hour."""
    groups: dict = {}
    for k, r in window.items():
        ks = r.get("keystone_ms") or 0
        if not ks:
            groups[("solo", k)] = [k]
            continue
        groups.setdefault((r.get("enc"), r.get("key_level"), round(ks / 100)), []).append(k)

    def pick(cluster: list) -> str:
        return min(cluster, key=lambda k: (rank_of(k, done, held), k))

    keep, dropped = [], 0
    for members in groups.values():
        members.sort(key=lambda k: (window[k].get("start_time") or 0, k))
        cluster = [members[0]]
        for k in members[1:]:
            if (window[k].get("start_time") or 0) - (window[cluster[-1]].get("start_time") or 0) <= DEDUPE_GAP_MS:
                cluster.append(k)
            else:
                dropped += len(cluster) - 1
                keep.append(pick(cluster))
                cluster = [k]
        dropped += len(cluster) - 1
        keep.append(pick(cluster))
    return keep, dropped


def newest_first(keys, window: dict) -> list:
    """Newest start first, ties on the key: the owner's standing order for anything fetched."""
    return sorted(keys, key=lambda k: (-(window[k].get("start_time") or 0), k))


def fight_of(run: dict, with_folio: bool) -> dict:
    """The record the live collector's request and parser take for one run (fetch_data.load_fights' shape).

    score is the in-game rating; medal is None, the verdict is found at export; region is the report's;
    specs is empty (a fight list carries no roster), so the run is asked without the execution bundle."""
    return {"code": run["code"], "fid": run["fid"], "enc": run.get("enc"), "dungeon": run.get("dungeon"),
            "key_level": run.get("key_level"), "rank_duration_ms": run.get("keystone_ms"),
            "score": run.get("rating"), "medal": None, "affixes": run.get("affixes") or [],
            "region": run.get("region") or "", "start_time": run.get("start_time"), "specs": [],
            "_bundle": False, "_folio": bool(with_folio)}


def folio_records(node: dict):
    """{actor id: record}: what the answer shows of each player's Omnium Folio, in the form the gear journal
    stores it (scripts/folio.py). None when the run was not asked for it, or it brought neither sub-query,
    or it cannot be read. Kept on the raw line, so a run parsed again from the raw journal keeps its Folio."""
    if not folio.asked(node):
        return None
    try:
        det = node["table"]["data"]["playerDetails"]
        ids = [p.get("id") for role in ("tanks", "healers", "dps") for p in det.get(role) or []
               if isinstance(p, dict)]
        recs, _facts = folio.parse(node, ids)
        return {str(k): v for k, v in recs.items()} or None
    except Exception:       # noqa: BLE001 -- an extra: whatever is wrong with it, the run is journaled without
        return None


def parse_held(fight: dict, rec: dict, hero) -> tuple[list, list]:
    """(player rows, gear records) of a run whose answer is in the raw journal: what fetch_data.parse_node
    gave, or would have given, for the answer as it came.

    The table goes through the collector's own parser. The Folio's records were kept beside it as the parser
    made them, and are put back on each player's gear record by the report's actor id; a player whose report
    gave neither gear nor talents gets the bare record parse_summary writes for a player with a Folio."""
    table = rec["table"]
    rows, gear = fd.parse_node(fight, {"table": table}, hero)
    recs = rec.get("folio")
    if not isinstance(recs, dict) or not recs:
        return rows, gear
    by_actor = {str(g.get("actor")): g for g in gear}
    out = []
    det = table["data"]["playerDetails"]
    for role in ("tanks", "healers", "dps"):
        for p in det.get(role) or []:
            actor = str(p.get("id"))
            g, frec = by_actor.get(actor), recs.get(actor)
            if g is None and frec is not None:
                specs, icon = p.get("specs") or [], p.get("icon") or ""
                g = {"report_code": fight["code"], "fight_id": fight["fid"], "character": p.get("name"),
                     "server": p.get("server"), "class": p.get("type"),
                     "spec": specs[0] if specs else (icon.split("-", 1)[1] if "-" in icon else ""),
                     "actor": p.get("id"), "gear": None, "talents": None, "flask": None}
            if g is None:
                continue
            if frec is not None:
                g["folio"] = frec
            out.append(g)
    return rows, out


class Journals:
    """The four append-only files of the fetch stage, their torn tails repaired before they are opened."""

    def __init__(self):
        for p in (src.RAW_FILE, src.PLAYERS_FILE, src.GEAR_FILE, src.DONE_FILE):
            p.parent.mkdir(parents=True, exist_ok=True)
            repair_tail(p)
        self.raw = src.RAW_FILE.open("a", encoding="utf-8")
        self.players = src.PLAYERS_FILE.open("a", encoding="utf-8")
        self.gear = src.GEAR_FILE.open("a", encoding="utf-8")
        self.done = src.DONE_FILE.open("a", encoding="utf-8")

    def close(self) -> None:
        for fh in (self.raw, self.players, self.gear, self.done):
            try:
                fh.close()
            except OSError:
                pass


def journal(out: Journals, fight: dict, rows: list, gear: list) -> None:
    """A run's player rows and gear records, on disk when this returns. Its marker is written after: a kill
    between the two costs a parse from the raw journal, never a row. Each row also carries the region of the
    report it came from (its uploader's) as report_region; the export gives every row the switch's region."""
    for row in rows:
        row["report_region"] = fight["region"]
        out.players.write(json.dumps(row, ensure_ascii=False) + "\n")
    for g in gear:
        out.gear.write(json.dumps(g, ensure_ascii=False) + "\n")
    out.players.flush()
    out.gear.flush()


def systemic(n_ok: int, n_bad: int) -> bool:
    parsed = n_ok + n_bad
    return parsed >= SYSTEMIC_MIN and n_bad / parsed >= SYSTEMIC_SHARE


def fetch(hour: Hour, runs: dict, done: dict, may_ask: bool) -> None:
    """Journal the runs of the window that have no OK marker: from the raw journal where their answer is
    held, else, newest first and while the hour allows, from Warcraft Logs."""
    now_ms = now() * 1000
    _cut, _anchor, window = window_of(runs, now_ms)
    held = raw_keys()
    reps, _dropped = distinct(window, done, held)
    ranks = {k: rank_of(k, done, held) for k in reps}
    from_raw = newest_first((k for k in reps if ranks[k] in (1, 3)), window)
    pending = newest_first((k for k in reps if ranks[k] == 2), window)
    hour.n["runs.pending"] = len(pending) + sum(1 for k in from_raw if ranks[k] == 1)
    if not from_raw and not (pending and may_ask):
        return
    hero = fd.HeroResolver()
    want_folio = bool(hour.sw["folio"]) and not folio.paused()
    out = Journals()
    n_ok, bad = 0, []       # of the runs FETCHED this hour: parsed, and failed to parse with why
    try:
        if from_raw:
            lines = load_raw(set(from_raw))
            for key in from_raw:
                rec = lines.get(key)
                if rec is None:
                    if ranks[key] == 1:         # the held line is torn: the answer was not kept after all
                        pending.append(key)
                    continue
                f = fight_of(window[key], False)
                try:
                    rows, gear = parse_held(f, rec, hero)
                except PARSE_ERRORS:
                    continue                    # it stays as it is: held, and not asked again
                journal(out, f, rows, gear)
                mark(out.done, key, "OK")
                done[key] = ("OK", "")
                hour.n["runs.replayed"] += 1
            pending = newest_first(pending, window)
            if hour.n["runs.replayed"]:
                say(f"{hour.n['runs.replayed']:,} run(s) journaled from the raw journal, without a request")
        if not may_ask:
            return
        for i in range(0, len(pending), SUMMARY_BATCH):
            batch = [fight_of(window[k], want_folio) for k in pending[i:i + SUMMARY_BATCH]]
            # lists={}: no run here carries the execution bundle, so the curated lists are not loaded
            data = ask(hour, fd.batch_query(batch, lists={}), fd.batch_est_cost(batch))
            if data is None:
                continue
            hour.n["folio.asked"] += sum(1 for f in batch if f["_folio"])
            rd = data.get("reportData") if isinstance(data.get("reportData"), dict) else {}
            errs = fd.alias_error_map(data.get("_errors"))
            answered = []
            for j, f in enumerate(batch):
                key = f"{f['code']}:{f['fid']}"
                node = rd.get(f"a{j}")
                if not isinstance(node, dict) or not node.get("table"):
                    msg = errs.get(f"a{j}", "")
                    # only an error on the report ITSELF (deleted, private) is final; a missing table, a
                    # null alias without such an error, anything unclear: the run waits for the next hour
                    if f"a{j}" in errs.top and msg and fd.PERMANENT_ERROR.search(msg):
                        mark(out.done, key, "FAILED", msg)
                        done[key] = ("FAILED", msg)
                        hour.n["runs.failed"] += 1
                    else:
                        hour.n["runs.unanswered"] += 1
                    continue
                # the answer as it came, BEFORE anything is parsed: whatever the parser makes of it, and
                # whatever happens to this process, it is kept. Every answer of the request first, so a
                # kill while the first is parsed does not lose the seven behind it.
                line = {"code": f["code"], "fid": f["fid"], "at": int(now()), "table": node["table"]}
                frecs = folio_records(node)
                if frecs:
                    line["folio"] = frecs
                out.raw.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
                answered.append((key, f, node))
            out.raw.flush()
            for key, f, node in answered:
                try:
                    rows, gear = fd.parse_node(f, node, hero)
                except PARSE_ERRORS as e:
                    bad.append((key, f"{type(e).__name__}: {_one_line(e)}"))
                    continue
                journal(out, f, rows, gear)
                mark(out.done, key, "OK")
                done[key] = ("OK", "")
                n_ok += 1
                hour.n["runs.fetched"] += 1
                hour.n["folio.answered"] += int(any("folio" in g for g in gear))
            if systemic(n_ok, len(bad)):
                raise Stop("errors", f"{len(bad)} of {n_ok + len(bad)} runs fetched this hour did not parse")
    finally:
        try:
            if bad and systemic(n_ok, len(bad)):
                warn(f"{len(bad):,} of {n_ok + len(bad):,} runs fetched this hour did not parse: a fault in the "
                     f"code or in the answers' shape, not in the reports. No FAILED marker is written for them; "
                     f"their answers are in the raw journal and are parsed from there once it is mended. "
                     f"First: {bad[0][0]} {bad[0][1]}")
                hour.n["runs.parse_fault"] = len(bad)
            else:
                for key, why in bad:
                    mark(out.done, key, "FAILED", why)
                    done[key] = ("FAILED", why)
                    hour.n["runs.failed"] += 1
        finally:
            out.close()


# ---------------------------------------------------------------------------------------------------------
# prune
# ---------------------------------------------------------------------------------------------------------

def prune() -> None:
    """Rows, gear records and raw answers of runs that started before the window leave; the markers, the run
    list and the report list are kept 60 days.

    A marker outlives its rows on purpose: the fetch stage refuses a run before the window, and the marker is
    the second lock on it. Only a run DATED before a cut leaves anything; a line whose run has no known start
    stays. A run's start is the run list's; for a run the list does not hold (a state put together from an old
    seed) it is its own player rows'."""
    runs, now_ms = load_runs(), now() * 1000
    start = {k: r.get("start_time") for k, r in runs.items()}
    for rec in read_jsonl(src.PLAYERS_FILE):
        start.setdefault(f"{rec.get('report_code')}:{rec.get('fight_id')}", rec.get("started_at"))
    if not start:
        return
    cut_ms, anchor_ms = retention.disk_cut_ms(start.values(), now_ms)

    def before(key: str, cut: float) -> bool:
        st = start.get(key)
        return retention.date_class(st, now_ms) == retention.DATED and st < cut

    old = {k for k in start if before(k, cut_ms)}
    if not old:
        return

    def row_leaves(line: bytes) -> bool:
        try:
            rec = json.loads(line)
            return f"{rec.get('report_code')}:{rec.get('fight_id')}" in old
        except (ValueError, AttributeError):
            return False

    def raw_leaves(line: bytes) -> bool:
        m = RAW_HEAD.match(line)
        return bool(m) and f"{m.group(1).decode('utf-8', 'replace')}:{int(m.group(2))}" in old

    left = {}
    for path, leaves in ((src.PLAYERS_FILE, row_leaves), (src.GEAR_FILE, row_leaves), (src.RAW_FILE, raw_leaves)):
        left[path.name] = rewrite_without(path, leaves)[1]
    if any(left.values()):
        say(f"prune: runs that started before {_iso(cut_ms)} ({KEEP_DAYS} days before the newest run found, "
            f"{_iso(anchor_ms)}) left: " + ", ".join(f"{n:,} lines of {name}" for name, n in left.items()))
    cut_small = anchor_ms - SMALL_KEEP_DAYS * DAY_MS
    oldest = {k for k in old if before(k, cut_small)}
    if oldest:
        def run_leaves(line: bytes) -> bool:
            try:
                rec = json.loads(line)
                return f"{rec.get('code')}:{rec.get('fid')}" in oldest
            except (ValueError, AttributeError):
                return False

        def marker_leaves(line: bytes) -> bool:
            return line.split(b"\t", 1)[0].decode("utf-8", "replace") in oldest

        n_runs = rewrite_without(src.RUNS_FILE, run_leaves)[1]
        n_done = rewrite_without(src.DONE_FILE, marker_leaves)[1]
        if n_runs or n_done:
            say(f"prune: {n_runs:,} runs and {n_done:,} markers older than {SMALL_KEEP_DAYS} days left the state")
    reports = load_reports()
    stale = [c for c, rep in reports.items() if 0 < (rep.get("start") or 0) < cut_small]
    if stale:
        for c in stale:
            del reports[c]
        save_reports(reports)
        say(f"prune: {len(stale):,} reports that started more than {SMALL_KEEP_DAYS} days before the newest run "
            f"left the report list")


# ---------------------------------------------------------------------------------------------------------
# the timer and the verdict
# ---------------------------------------------------------------------------------------------------------

def rating_base(level) -> float | None:
    """The rating of a key of this level finished exactly on the timer; None under +10 (not measured)."""
    if not _num(level) or level < 10:
        return None
    if level == 10:
        return 320.0
    if level == 11:
        return 335.0
    return 365.0 + RATING_STEP * (level - 12)


def par_candidate(level, keystone_ms, rating):
    """("over" | "in", the timer in seconds this rated run names), or None when it names none: no rating, a
    key under +10, a rating at a cap or a floor, a rating in whole points, or one that fits neither form."""
    base = rating_base(level)
    if base is None or not _num(rating) or not _num(keystone_ms) or keystone_ms <= 0:
        return None
    if abs(rating - round(rating)) < RATING_EPS:
        return None             # whole points: a coarse log, or a rating on its cap, its floor or its base
    t = keystone_ms / 1000.0
    if RATING_OVER_FLOOR < rating < RATING_OVER_TOP:
        return "over", t / (1.0 + (RATING_OVER_TOP - rating) / RATING_STEP * RATING_SPAN)
    if 0.0 < rating - base < RATING_STEP:
        return "in", t / (1.0 - (rating - base) / RATING_STEP * RATING_SPAN)
    return None


def find_pars(runs) -> tuple[dict, list]:
    """({dungeon: {s, n_over, n_in, lo, hi, off}}, [dungeons whose candidates disagree]).

    A dungeon's timer is the median of the timers its rated runs name, to the whole second (the game's timers
    are whole seconds). It stands when at least PAR_AGREE of the candidates lie within PAR_NEAR_S of that
    median; lo and hi are the ends of those, off counts the rest. A dungeon whose candidates disagree has NO
    timer, and says so in the health lines."""
    cands: dict = {}
    for r in runs:
        c = par_candidate(r.get("key_level"), r.get("keystone_ms"), r.get("rating"))
        if c and r.get("dungeon"):
            cands.setdefault(r["dungeon"], []).append(c)
    pars, disagree = {}, []
    for dungeon in sorted(cands):
        vals = sorted(v for _kind, v in cands[dungeon])
        med = statistics.median(vals)
        near = [v for v in vals if abs(v - med) <= PAR_NEAR_S]
        n_over = sum(1 for kind, _v in cands[dungeon] if kind == "over")
        if len(near) < PAR_AGREE * len(vals):
            disagree.append(dungeon)
            say(f"timer of {dungeon}: its {len(vals)} rated runs do not agree ({_mmss(vals[0])} .. "
                f"{_mmss(vals[-1])}, {len(near)} within {PAR_NEAR_S:g} s of the median {_mmss(med)}): no timer")
            continue
        pars[dungeon] = {"s": int(round(med)), "n_over": n_over, "n_in": len(vals) - n_over,
                         "lo": round(near[0], 1), "hi": round(near[-1], 1), "off": len(vals) - len(near)}
    return pars, disagree


def _rating_says(level, rating):
    """True (in time) / False (over) for a rated key of +10 or above, else None. An over-time key never rates
    above 320 and a timed +11 never under 335, so any line between the two does for +11 and up; at +10 a key
    exactly on the timer rates exactly 320."""
    if not _num(rating) or rating <= 0 or not _num(level) or level < 10:
        return None
    return rating >= 320.0 if level == 10 else rating > 327.5


def verdict(level, keystone_ms, rating, par_s) -> str:
    """"timed", "none" (over the timer) or "" (not known): the CSV's medal column, as the builder reads it.

    With a timer the clock decides. Within a second of the timer the rating decides where there is one: the
    timer is known to the whole second and the rating knows on which side the run fell. Without a timer only
    a rated key of +10 or above has a verdict."""
    by_rating = _rating_says(level, rating)
    if par_s and _num(keystone_ms) and keystone_ms > 0:
        if by_rating is not None and abs(keystone_ms - par_s * 1000.0) <= VERDICT_BAND_MS:
            return "timed" if by_rating else "none"
        return "timed" if keystone_ms <= par_s * 1000.0 else "none"
    if by_rating is not None:
        return "timed" if by_rating else "none"
    return ""


def clock_and_rating_disagree(level, keystone_ms, rating, par_s) -> bool:
    """A rated key of +10 or above whose clock is more than a second from its dungeon's timer and says the
    opposite of its rating. Expected: none. One is a wrong timer, a wrong formula, or a log to look at."""
    by_rating = _rating_says(level, rating)
    if by_rating is None or not par_s or not _num(keystone_ms) or keystone_ms <= 0:
        return False
    if abs(keystone_ms - par_s * 1000.0) <= VERDICT_BAND_MS:
        return False
    return (keystone_ms <= par_s * 1000.0) != by_rating


# ---------------------------------------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------------------------------------

def export_csv(sw: dict, runs: dict, cut_ms: float, now_ms: float, pars: dict, journaled: set) -> dict:
    """data/mythic_runs.csv.gz under the test realm's root: one row per player per run, the columns of the
    live CSV in its order (the keys of a fetch_data.parse_summary row).

    As the live export: the last copy of a (report, fight, character, server) stands; rows dated before the
    window leave; duplicate uploads of one run are collapsed by dungeon / key level / keystone clock / sorted
    roster, the copy with the most rows kept. Then what the test realm adds: medal is the verdict, score the
    in-game rating, region the switch's (report_region stays on the journal row and is not a column).

    `journaled` is the runs of the window that carry an OK marker. One of them without a single row (its
    answer named no player, or its rows were lost with a seed file) is not on the page and is never asked
    again, so it is counted: runs.rowless."""
    def none_held(why: str, rowless: int) -> dict:
        # the journals are the truth: a CSV left from before would be built into a page of rows nobody holds
        had = src.CSV_FILE.exists()
        src.CSV_FILE.unlink(missing_ok=True)
        say(f"export: {why}; no CSV is written" + (" and the one left from before is removed" if had else ""))
        return {"rows": 0, "runs.exported": 0, "runs.rowless": rowless}

    recs = list(read_jsonl(src.PLAYERS_FILE))
    if not recs:
        return none_held("no player row is held", len(journaled))
    import pandas as pd
    df = pd.DataFrame(recs)
    del recs
    for col in ("started_at", "dungeon", "key_level", "keystone_s", "score", "medal", "region"):
        if col not in df.columns:
            df[col] = None
    before = len(df)
    df = df.drop_duplicates(subset=["report_code", "fight_id", "character", "server"], keep="last")
    rowless = len(journaled - {f"{c}:{int(f)}" for c, f in zip(df["report_code"], df["fight_id"])})
    if rowless:
        say(f"export: {rowless:,} run(s) of the window carry an OK marker and have no player row: not on the page, "
            f"and not asked again")
    st = pd.to_numeric(df["started_at"], errors="coerce")
    dated = st.notna() & (st > 0) & (st <= now_ms + retention.SKEW_MS)
    df = df[((~dated) | (st >= cut_ms)).to_numpy()]
    if not len(df):
        return none_held("every player row held is older than the window", rowless)
    per_run = df.groupby(["report_code", "fight_id"]).agg(
        _dun=("dungeon", "first"), _key=("key_level", "first"), _ks=("keystone_s", "first"),
        _roster=("character", lambda s: "|".join(sorted(map(str, s)))),
        _n=("character", "size")).reset_index()
    per_run["_sig"] = (per_run["_dun"].astype(str) + "/" + per_run["_key"].astype(str) + "/"
                       + per_run["_ks"].astype(str) + "/" + per_run["_roster"])
    weak = per_run["_ks"].astype(str).isin(["", "nan", "None"])     # no clock: never merged
    canon = pd.concat([per_run[weak],
                       per_run[~weak].sort_values(["_sig", "_n", "report_code"], ascending=[True, False, True])
                       .drop_duplicates("_sig")])
    collapsed = len(per_run) - len(canon)
    if collapsed:
        keep = set(zip(canon["report_code"], canon["fight_id"]))
        df = df[[(c, f) in keep for c, f in zip(df["report_code"], df["fight_id"])]]
    medal, score = [], []
    memo: dict = {}
    for c, f, d, lv, ks, sc in zip(df["report_code"], df["fight_id"], df["dungeon"], df["key_level"],
                                   df["keystone_s"], df["score"]):
        key = f"{c}:{int(f)}"
        if key not in memo:
            run = runs.get(key) or {}
            # the run list is the newer witness of a rating; the row's own values stand in when it has none
            rating = run.get("rating") if _num(run.get("rating")) else (float(sc) if _num(sc) else None)
            ks_ms = run.get("keystone_ms") if _num(run.get("keystone_ms")) else (float(ks) * 1000.0 if _num(ks) else None)
            level = run.get("key_level") if _num(run.get("key_level")) else (int(lv) if _num(lv) else None)
            memo[key] = (verdict(level, ks_ms, rating, (pars.get(d) or {}).get("s")), rating)
        medal.append(memo[key][0])
        score.append(memo[key][1])
    df = df.assign(medal=medal, score=score, region=sw["region"])
    df = df.drop(columns=["report_region"], errors="ignore")
    src.CSV_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = src.CSV_FILE.with_name(src.CSV_FILE.name + ".tmp")
    df.to_csv(tmp, index=False, compression="gzip")
    os.replace(tmp, src.CSV_FILE)
    n_rows, n_runs = len(df), len(memo)
    say(f"export: {n_rows:,} player rows of {n_runs:,} runs ({before - n_rows:,} rows of repeated or collapsed "
        f"copies left out, {collapsed:,} duplicate uploads collapsed) -> {src.CSV_FILE.name}")
    return {"rows": n_rows, "runs.exported": n_runs, "runs.collapsed_at_export": collapsed, "runs.rowless": rowless,
            "runs.timed": sum(1 for v in memo.values() if v[0] == "timed"),
            "runs.over": sum(1 for v in memo.values() if v[0] == "none"),
            "runs.no_verdict": sum(1 for v in memo.values() if v[0] == "")}


def collect_names() -> tuple[int, int]:
    """data/ptr_names.json: the names the logs themselves give. Every gear entry of a raw answer carries its
    item's name, quality and icon, and its enchant's name; the live collector's compacting drops them, and the
    game tables the live names come from are read at the LIVE build, which does not know a test-realm item.
    The file's earlier content stays (a name is not lost when its run leaves the window); later lines win."""
    items, enchants = {}, {}
    try:
        doc = json.loads(src.NAMES_FILE.read_text(encoding="utf-8"))
        if isinstance(doc.get("items"), dict):
            items.update({k: v for k, v in doc["items"].items() if isinstance(v, dict)})
        if isinstance(doc.get("enchants"), dict):
            enchants.update({k: v for k, v in doc["enchants"].items() if isinstance(v, str)})
    except (OSError, ValueError, AttributeError):
        pass
    for rec in read_jsonl(src.RAW_FILE):
        table = rec.get("table")
        data = table.get("data") if isinstance(table, dict) else None
        det = data.get("playerDetails") if isinstance(data, dict) else None
        if not isinstance(det, dict):
            continue
        for role in ("tanks", "healers", "dps"):
            for p in det.get(role) or []:
                ci = p.get("combatantInfo") if isinstance(p, dict) else None
                for g in (ci.get("gear") if isinstance(ci, dict) else None) or []:
                    if not isinstance(g, dict):
                        continue
                    if _num(g.get("id")) and g["id"] > 0 and isinstance(g.get("name"), str) and g["name"]:
                        ent = {"n": g["name"]}
                        if _num(g.get("quality")):
                            ent["q"] = int(g["quality"])
                        if isinstance(g.get("icon"), str) and g["icon"]:
                            ent["ic"] = g["icon"]
                        items[str(int(g["id"]))] = ent
                    en, name = g.get("permanentEnchant"), g.get("permanentEnchantName")
                    if _num(en) and en > 0 and isinstance(name, str) and name:
                        enchants[str(int(en))] = name
    write_atomic(src.NAMES_FILE, json.dumps({"items": items, "enchants": enchants}, sort_keys=True,
                                            ensure_ascii=False, separators=(",", ":")))
    return len(items), len(enchants)


def export(sw: dict) -> dict:
    """Everything the builder reads, from the state as it stands. No request. Returns the facts for the
    health lines."""
    runs, done, reports = load_runs(), load_done(), load_reports()
    now_ms = now() * 1000
    cut_ms, anchor_ms, window = window_of(runs, now_ms)
    held = raw_keys()
    reps, dropped = distinct(window, done, held)
    ranks = Counter(rank_of(k, done, held) for k in reps)
    pars, disagree = find_pars(window[k] for k in reps)
    write_atomic(src.PARS_FILE, json.dumps({"v": 1, "pars": pars}, sort_keys=True, ensure_ascii=False,
                                           separators=(",", ":")))
    for d, p in pars.items():
        say(f"timer of {d}: {_mmss(p['s'])} ({p['n_over']} over-time and {p['n_in']} in-time runs name it, "
            f"{_mmss(p['lo'])} .. {_mmss(p['hi'])}" + (f"; {p['off']} name another" if p["off"] else "") + ")")
    # the account of the window: found (uploads) -> distinct (runs) = journaled + marked FAILED + left
    facts = {"runs.found": len(window), "runs.distinct": len(reps),
             "runs.journaled": ranks[0], "runs.marked_failed": ranks[3] + ranks[4],
             "runs.left": ranks[1] + ranks[2], "runs.unparsed": ranks[1],
             "window.anchor": _iso(anchor_ms) if runs else "none", "window.cut": _iso(cut_ms) if runs else "none",
             "pars.found": len(pars), "pars.off": sum(p["off"] for p in pars.values()),
             "verdict.disagree": sum(1 for k in reps if clock_and_rating_disagree(
                 window[k].get("key_level"), window[k].get("keystone_ms"), window[k].get("rating"),
                 (pars.get(window[k].get("dungeon")) or {}).get("s")))}
    if disagree:
        facts["pars.disagree"] = "|".join(disagree)
    facts.update(export_csv(sw, runs, cut_ms, now_ms, pars, {k for k in reps if rank_of(k, done, held) == 0}))
    n_items, n_ench = collect_names()
    facts["names.items"], facts["names.enchants"] = n_items, n_ench
    lo_ms = now_ms - KEEP_DAYS * DAY_MS
    facts["reports.unread"] = sum(1 for rep in reports.values() if needs_read(rep, lo_ms))
    other: Counter = Counter()
    for rep in reports.values():
        if (rep.get("start") or 0) >= lo_ms:
            other.update({str(k): v for k, v in (rep.get("other") or {}).items() if _num(v)})
    facts["other_encounters"] = "|".join(f"{k}:{v}" for k, v in sorted(other.items())) or "none"
    return facts


def write_seed() -> int:
    """The committed recovery seed: the five state files, gzipped into data/ptr/. Returns how many changed.

    A fixed gzip header (no time, no name), so identical content is identical bytes; and a seed file is only
    written when the CONTENT differs from what it holds, so an hour that changed nothing touches nothing and
    the daily commit carries a file only when it has something new. The temp file of each is written in the
    state folder, not in data/ptr/: the daily commit adds that whole folder, and a run killed between the
    write and the replace must not leave it a file to commit. The files are written in seed_order(): a run
    killed between two of them leaves a seed whose markers and report list are the older ones."""
    changed = 0
    for name, path in seed_order():
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            continue
        dst = src.SEED_DIR / name
        try:
            if gzip.decompress(dst.read_bytes()) == data:
                continue
        except (OSError, EOFError, ValueError):
            pass
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=6, mtime=0) as gz:
            gz.write(data)
        write_atomic(dst, buf.getvalue(), tmp_dir=src.STATE_DIR)
        changed += 1
    return changed


HEALTH_ORDER = (
    "enabled", "stopped", "wall_s", "deadline", "restored_from_seed",
    "reports.listed", "reports.read", "reports.grown", "reports.gone", "reports.unanswered", "reports.unread",
    "listing.incomplete", "requests", "requests.failed",
    "runs.new", "runs.found", "runs.distinct", "runs.journaled", "runs.marked_failed", "runs.left", "runs.unparsed",
    "runs.pending", "runs.fetched", "runs.replayed", "runs.failed", "runs.unanswered", "runs.parse_fault",
    "rows", "runs.exported", "runs.collapsed_at_export", "runs.rowless", "runs.timed", "runs.over", "runs.no_verdict",
    "points.start", "points.end", "points.spent", "folio.asked", "folio.answered", "other_encounters",
    "pars.found", "pars.off", "pars.disagree", "verdict.disagree", "names.items", "names.enchants",
    "window.anchor", "window.cut")
# always written, whatever the hour did: the builder folds this file into its own health file as fetch.*
HEALTH_ALWAYS = (
    "enabled", "stopped", "wall_s", "restored_from_seed", "reports.listed", "reports.read", "reports.grown",
    "reports.unread", "runs.found", "runs.distinct", "runs.pending", "runs.fetched", "runs.failed", "runs.left",
    "rows", "points.start", "points.end", "points.spent", "folio.asked", "folio.answered", "other_encounters")


def write_health(facts: dict) -> None:
    """The collector's health lines: fetched_at, then one key=value a line.

    No key begins with "sweep." (the builder turns such lines into the leaderboard coverage the page prints,
    and the test realm has no leaderboard) and none is "export.rows" (the daily commit reads that key of the
    LIVE collector's file to judge the live seed)."""
    lines = [f"fetched_at={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now()))}"]
    keys = [k for k in HEALTH_ORDER if k in facts or k in HEALTH_ALWAYS]
    keys += sorted(k for k in facts if k not in HEALTH_ORDER)
    for k in keys:
        if k.startswith("sweep.") or k == "export.rows":
            continue
        lines.append(f"{k}={_one_line(facts.get(k, 0), 400)}")
    write_atomic(src.FETCH_HEALTH, "\n".join(lines) + "\n")


# ---------------------------------------------------------------------------------------------------------
# the hour
# ---------------------------------------------------------------------------------------------------------

def collect(sw: dict, minutes: float, facts: dict) -> str:
    """The sweep and the fetch of one hour. Returns why it stopped: done | reserve | deadline | late | errors."""
    start = now()
    t_end, late = clock(start, minutes)
    facts["deadline"] = _iso(t_end * 1000)
    runs, done, reports = load_runs(), load_done(), load_reports()
    if late:
        say(f"started more than {LATE_START_S // 60} minutes into the job: nothing is collected this hour")
        hour = Hour(sw, None, t_end)
        try:
            fetch(hour, runs, done, may_ask=False)
        finally:
            facts.update(hour.n)
        return "late"
    q_before = (wcl.QUOTA.deadline, wcl.QUOTA.honour_env_sleep_cap, os.environ.get("WCL_MAX_SLEEP_S"))
    stopped = "done"
    hour = Hour(sw, None, t_end)
    try:
        # While this runs its own clock is the governor's deadline, and the client may not sleep for a window:
        # a wait for the reset is never under 50 s, so a cap of 20 s turns every one into a clean stop.
        wcl.QUOTA.deadline = t_end
        wcl.QUOTA.honour_env_sleep_cap = True
        try:
            cap = min(float(q_before[2] or SLEEP_CAP_S), SLEEP_CAP_S)
        except ValueError:
            cap = SLEEP_CAP_S
        os.environ["WCL_MAX_SLEEP_S"] = f"{cap if cap > 0 else SLEEP_CAP_S:g}"
        hour.client = wcl.WCLClient()
        facts["points.start"] = f"{wcl.QUOTA.spent:.0f}" if wcl.QUOTA.observed else "unknown"
        say(f"{sw['label']}: zones {', '.join(str(z) for z in sw['zones'])}; {len(sw['encounters'])} dungeons; "
            f"up to {(t_end - start) / 60:.1f} minutes; {hour.reserve:,.0f} points kept under the ceiling of "
            f"{wcl.QUOTA.ceiling:,.0f}; the Omnium Folio "
            + ("asked" if sw["folio"] and not folio.paused() else "not asked"))
        swept = False
        try:
            sweep(hour, reports, runs)
            swept = True
            fetch(hour, runs, done, may_ask=True)
        except Stop as s:
            stopped = s.why
            say(f"the collection ends here for this hour: {s}")
            if s.why == "errors":
                warn(f"the test realm's collection stopped on errors this hour ({s}); the live site is not "
                     f"affected, and what was not reached waits for the next hour")
            if not swept:
                fetch(hour, runs, done, may_ask=False)      # what the raw journal holds needs no request
    finally:
        wcl.QUOTA.deadline, wcl.QUOTA.honour_env_sleep_cap = q_before[0], q_before[1]
        if q_before[2] is None:
            os.environ.pop("WCL_MAX_SLEEP_S", None)
        else:
            os.environ["WCL_MAX_SLEEP_S"] = q_before[2]
        facts.update(hour.n)
        facts["reports.listed"] = len(hour.listed)
        if hour.incomplete:
            facts["listing.incomplete"] = "|".join(str(z) for z in hour.incomplete)
        facts["points.end"] = f"{wcl.QUOTA.spent:.0f}" if wcl.QUOTA.observed else "unknown"
        facts["points.spent"] = f"{hour.points:.0f}"
    return stopped


def _safely(what: str, fn, *args):
    """Run one stage; whatever it raises is a workflow warning and the next stage still runs."""
    try:
        return fn(*args)
    except Exception as e:      # noqa: BLE001 -- a test-realm fault is a warning, never a red run
        warn(f"{what} failed ({type(e).__name__}: {_one_line(e, 300)})")
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The test realm's hourly collection from Warcraft Logs.")
    ap.add_argument("--stage", choices=["all", "export"], default="all",
                    help="export: the restore, the prune and the export alone; no request is sent")
    ap.add_argument("--minutes", type=float, default=None,
                    help=f"wall clock of the collection, in place of the switch's (clamped to "
                         f"{src.MINUTES_MIN:g}..{src.MINUTES_MAX:g})")
    args = ap.parse_args(argv)
    global STOP
    STOP = False
    t0 = now()
    sw = src.read_switch(log=say)
    if not sw["enabled"]:
        say("the switch (data/ptr.json) is off or absent: nothing is read from Warcraft Logs, nothing is built")
        _safely("the health file", write_health, {"enabled": 0, "stopped": "disabled", "wall_s": "0.0"})
        return 0
    minutes = sw["minutes"]
    if args.minutes is not None and args.minutes == args.minutes:
        minutes = min(max(args.minutes, src.MINUTES_MIN), src.MINUTES_MAX)
    facts: dict = {"enabled": 1, "restored_from_seed": 0, "points.start": "unknown", "points.end": "unknown",
                   "points.spent": "0"}
    handlers = {}
    if args.stage == "all" and threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                handlers[sig] = signal.signal(sig, _handle_stop)
            except (OSError, ValueError):
                pass
    try:
        facts["restored_from_seed"] = int(bool(_safely("the restore from the seed", restore)))
        _safely("the repair of a torn journal", repair_journals)
        if args.stage == "all":
            try:
                facts["stopped"] = collect(sw, minutes, facts)
            except (Exception, SystemExit) as e:    # noqa: BLE001 -- the client's exit on a refused token too
                facts["stopped"] = "errors"
                warn(f"the test realm's collection failed this hour ({type(e).__name__}: {_one_line(e, 300)}); "
                     f"the live site is not affected. The export still runs")
        _safely("the prune", prune)
        got = _safely("the export", export, sw)
        if got:
            for k, v in got.items():
                facts[k] = v
            if "runs.pending" not in facts:
                facts["runs.pending"] = got.get("runs.left", 0)
        n_seed = _safely("the seed", write_seed)
        facts["wall_s"] = f"{now() - t0:.1f}"
        if args.stage == "all":
            _safely("the health file", write_health, facts)
            say(f"stopped: {facts.get('stopped')}; {facts.get('requests', 0)} requests answered, "
                f"{facts.get('requests.failed', 0)} failed; {facts.get('points.spent', '0')} points; "
                f"{facts.get('runs.fetched', 0)} runs fetched, {facts.get('runs.left', '?')} left; "
                f"{facts.get('rows', 0)} rows exported; {n_seed or 0} seed file(s) changed; {facts['wall_s']} s")
        else:
            say(f"export alone: {facts.get('rows', 0)} rows of {facts.get('runs.exported', 0)} runs; "
                f"{n_seed or 0} seed file(s) changed; the health lines of the last collection are left as they are")
    finally:
        for sig, h in handlers.items():
            try:
                signal.signal(sig, h)
            except (OSError, ValueError):
                pass
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:    # noqa: BLE001 -- nothing the data or the network did may fail the step
        warn(f"the test realm's collector ended on {type(exc).__name__}: {_one_line(exc, 300)}")
    sys.exit(0)
