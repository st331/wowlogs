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

  restore  when the state is absent (a lost cache) and the committed seed in data/ptr/ is there, the six seed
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
  prune    rows, gear records and raw answers of runs that started before the window leave; the run list and
           the report list are kept 60 days. The markers are never pruned.
  export   the CSV the builder reads (the columns of the live CSV, in its order), the timers found from the
           in-game ratings, the names the logs themselves give, the health lines, and the committed seed.

WHAT KEEPS IT BEHIND THE LIVE RUN.
  * One request at a time, each sent only while the governor HAS a reading of the account's points and
    spent + this request's reservation + the switch's reserve stays under the hour's ceiling. Nothing is sent
    blind. The standing reserve is 5,500 points (what an hourly live run needs of the window), and that is
    what a switch naming none, or one that is not a number, gets. The switch may name less, down to nothing
    (owner, 2026-12-21, for the first read of everything the test zones hold: "It is fine to completely block
    live runs to get this feature out sooner."). With a reserve of nothing the hour's ceiling itself is the
    bound: a request is still never sent when spent + its reservation would reach it, and the client keeps
    its own margin under it (400 points, scripts/wcl_client.py) as it does for every collector.
  * Its own clock: the switch's minutes, and never later than eight minutes before the next run's slot
    (JOB_START + PERIOD_MIN; minute 52 of an hourly job). Started less than eighteen minutes before that slot
    (later than minute 42 of an hourly job) it collects nothing. While it runs, that clock is the governor's
    deadline and the client may not sleep longer than 20 seconds, so a refused admission or an HTTP 429 ends
    the collection instead of waiting for a window.
  * Two failed requests in a row end the collection for the hour: a page of a listing, a fight list, a run
    asked alone outside a split (its ways together are one failure). A Summary request of several runs is
    not one of them: it is split, below. After a request that failed whole and does not end the hour, the
    collection waits 15 seconds (never past its clock, never after a stop signal) before it sends the next:
    a burst of 5xx a few seconds long passes, and waiting costs no point.
  * A stop signal (the step's timeout, a cancel) ends it after the request in hand: from the signal on the
    client sends nothing, not even the second try of a request that just failed (a request cut off by the
    kill that follows is paid for and lost), and the prune, the export and the seed still run.
  * It never exits non-zero for what the data or the network did. An exception is printed as a workflow
    warning, the journals are closed and the export is still tried.

A REQUEST THAT FAILS WHOLE DOES NOT HOLD THE STAGE. A request fails whole when the client gives it up (a
network error or a timeout, a 5xx, a refusal of the query itself). Its runs have no answer and no marker, so
the same eight would head the queue again the next hour, and one run whose answer always breaks its request
would stop the whole collection every hour. So:
  * the runs of a request that failed whole are asked again at once, each ALONE and once, with the Omnium
    Folio where the request carried it. Always: whatever failed just before it, the request itself does not
    end the hour as the second of two failures in a row;
  * a run that fails alone with the Folio is asked once more without it, the live collector's standing rule
    for a marked request (scripts/folio.py). If that answers, the run is journaled without a Folio and
    counted (folio.dropped). It is not a second pull: the first request returned nothing;
  * a run that fails every way it was asked stays without a marker, is counted (runs.unanswered) and gets a
    try recorded in state/tries.json. So does a run whose request was answered without its table (or with
    an error under it that is not final). A run that holds a try is asked LAST from then on, alone and once
    each way, after every run that never failed: it never again stands in front of the others or shares a
    request with them. Its failures there do not end the hour. One that holds six tries is asked once a day
    from then on, in the day's first UTC hour;
  * when the first two runs of such a request both fail alone and nothing of it has answered, it is the
    service and not a run: the collection ends for the hour (stopped=errors). A try means "the service
    answered others and not this run": when a split ends the hour (that rule, the clock, the reserve, a
    signal) before any of its runs answered, the tries it recorded are taken back;
  * when every run of such a request answers alone as it was first asked, the request as a whole was too
    much: the rest of the hour asks half as many runs at a time (8, 4, 2, 1).

NO RUN IS PULLED TWICE.
  * state/done.txt holds a marker for every run that was answered: OK, or FAILED with why. A FAILED marker is
    written when the report itself is gone or private (the error sits on the report), when the answer does
    not parse (whatever the parser raised: its class heads the why), and, without a request, when the fight
    list shows the key's fight spanning less than a minute (the Iron Docks logs of 2026-12: their table is
    empty). Anything else leaves the run for the next hour. A marker is never removed: the file is never
    rewritten, only appended to (fleet/checklist.md, item 202); the one thing ever cut from it is a torn
    last line that holds no whole marker (repair_tail), before the next marker is appended.
  * The uploads of one run are collapsed before a point is spent on them (distinct), over every run on the
    list and not the window alone, so a copy that has just left the window still stands for its run. A copy
    whose answer came stands for its run even when the answer did not parse: another upload of that run is
    never asked. A copy that pulled nothing (its report gone or private, its fight too short) gives way.
  * The answer is kept as it came (raw/summaries.jsonl) BEFORE it is parsed. At the start of every fetch stage
    a run that has no OK marker and whose answer is held is parsed again from the raw journal, without a
    request: after a process killed between the answer and its marker, and after a parser fault is mended. A
    held answer that does not parse there is marked FAILED like one that came this hour.
  * When at least half of twenty or more runs fetched in one hour fail to parse, that is a fault in the code
    and not in the reports: the stage stops and a workflow warning is printed. Their FAILED markers are
    written all the same: a FAILED run whose answer is held is parsed again from the raw journal every hour
    and journaled once the fault is mended, and after a lost cache its marker in the seed keeps it from being
    asked a second time.
  * The seed in data/ptr/ (the report list, the run list, the markers, the rows, the gear, the names) is
    written every run and committed with the daily export. After a lost cache it is what is restored. A
    state older than the seed (a cache whose save failed while the daily commit went through) takes the
    seed's markers it lacks, with their run lines, rows and gear. data/ptr/raw.jsonl.gz, when it is there,
    is restored with the rest and never written: the answers of the first read of 2026-12-21.
  * No text can stop a write: the raw journal keeps a character UTF-8 cannot hold (a lone surrogate, which
    JSON allows as an escape) as its escape, and reads back the same; every other file writes "?" for it.

Command line: no argument runs the hour's collection. --stage export does the restore, the prune and the
export alone and sends no request (it leaves the health lines of the last collection as they are).
--minutes N replaces the switch's minutes (clamped as the switch's are, scripts/ptr_source.py: 1..45).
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
SMALL_KEEP_DAYS = 60                # the run list and the report list: tiny, and a run that left its list with
                                    # its rows would be found again as new. The MARKERS are never pruned
LIST_PAGES = 5                      # pages of a zone's report list in one request
LIST_LIMIT = 100                    # reports a page
LIST_PAGES_MAX = 400                # a list still going after this many pages is taken as incomplete
FIGHTS_BATCH = 15                   # reports whose fight list is read in one request
SUMMARY_BATCH = 8                   # runs in one request, as the live stage sends them
SENDS = 2                           # times the client sends a request before it gives it up as failed whole
SENDS_ALONE = 1                     # ... a run asked alone: once, then once more without the Folio
SPLIT_PROOF = 2                     # runs of a failed request that fail alone, nothing answered: the service
FAILS_STOP = 2                      # failed requests in a row that end the hour's collection
FAIL_PAUSE_S = 15.0                 # the wait after a request that failed whole, before the next is sent
TRIES_DAILY = 6                     # a run that holds this many tries is asked once a day, in its first UTC hour
PERIOD_MIN_DEFAULT = 60.0           # minutes between two runs when the environment names no PERIOD_MIN
JOB_END_BEFORE_S = 8 * 60           # no request later than this before the next run's slot (minute 52 of 60)
LATE_BEFORE_S = 18 * 60             # started later than this before the next slot: nothing is collected (42)
SLEEP_CAP_S = 20.0                  # the longest the client may sleep; a wait for the window is always longer
TRIES_NAME = "tries.json"           # in the state folder: {code:fid: times the run failed every way it was asked}
# In the seed folder, restore-only: the raw journal of the first read of 2026-12-21 (run 50777450942), committed
# once. A restore unpacks it with the seed's files; nothing here ever writes it.
RAW_SEED_NAME = "raw.jsonl.gz"
SYSTEMIC_MIN, SYSTEMIC_SHARE = 20, 0.5
# Two uploads of one run: the same encounter, level and keystone clock, and starts within DEDUPE_GAP_MS of each
# other (the live collector's 120 s, fetch_data.dedupe_fights). A start is the uploader's own log clock, and on
# the test realm those differ by up to five minutes for one run (four real pairs, 132 to 302 s, 2026-12-21),
# while the keystone clock, the game's own, is the same to the millisecond in every upload (633 pairs; none
# differs by 1 to 1,000 ms). So when the clock carries milliseconds it is the run's identity, and uploads are
# chained within DEDUPE_GAP_SAME_MS; a clock in whole seconds (28 of 1,316 real keys) keeps the live rule.
DEDUPE_GAP_MS = fd.DEDUPE_START_GAP_MS
DEDUPE_GAP_SAME_MS = 15 * 60_000
SHORT_FIGHT_MS = 60_000             # a completed key whose fight list spans less than this has an empty table
# Whatever the parser raises on one answer is that answer's: a FAILED marker carrying the exception's class.
# (The live stage catches four classes; here a fifth, such as the OverflowError of a number written 1e400,
# would stop every hour on the same held answer.) A fault in the code is the systemic rule's to catch.
PARSE_ERRORS = (Exception,)
# The why of a FAILED marker written for an answer that came and did not parse: "ValueError: no damage data".
# Such a run WAS pulled. A report that is gone or private, or a fight too short to have a table, pulled nothing.
ANSWERED_WHY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*:(\s|$)")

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


def _printable(msg: str) -> str:
    """A line any stdout can take: a character UTF-8 cannot hold (a lone surrogate) as its escape."""
    return msg.encode("utf-8", "backslashreplace").decode("utf-8")


def say(msg: str) -> None:
    print(_printable(f"[ptr] {msg}"), flush=True)


def warn(msg: str) -> None:
    print(_printable(f"::warning::[ptr] {msg}"), flush=True)


def _handle_stop(signum, frame) -> None:
    """The step's timeout or a cancel. ask() sends nothing more; and the governor's deadline, which is the
    hour's own clock while the collection runs (collect() puts it back after), ends now, so the client does
    not send again a request that has just failed: that second send would go out after the signal, and the
    kill that follows the signal by ten seconds would take its paid answer with it."""
    global STOP
    STOP = True
    q, t = wcl.QUOTA, wcl.time.time()
    if q.deadline is not None and q.deadline > t:
        q.deadline = t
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
    in tmp_dir when the target's folder is one a kill must leave clean. Text is written with "?" for a
    character UTF-8 cannot hold, so no name in an answer can stop the write (nor reach a reader of the file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    if tmp_dir is not None:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / (path.name + ".tmp")
    if isinstance(data, str):
        tmp.write_text(data, encoding="utf-8", errors="replace")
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
    """{code:fid -> the raw line} for the runs asked for. Only their lines are parsed; a torn one is not there.
    A whole line is there whatever its table holds: an answer that is not a table is the parser's to refuse
    (a FAILED marker), never a reason to buy it again."""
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
                if isinstance(rec, dict) and "table" in rec:
                    out[key] = rec
    except FileNotFoundError:
        pass
    return out


def tries_file() -> pathlib.Path:
    """state/tries.json, beside the markers. It rides the cache and is not in the seed: after a lost cache a
    run that cannot be answered shares one more request with seven others, and is known again."""
    return src.STATE_DIR / TRIES_NAME


def load_tries() -> dict:
    """{code:fid: n}: the runs that failed every way they were asked, and in how many hours. A file that is
    absent or unreadable holds none, and an entry that is not a count is not one (JSON may say Infinity,
    which int() would raise on): the worst of that is one more shared request for each such run."""
    try:
        doc = json.loads(tries_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    return {k: int(n) for k, n in doc.items() if isinstance(k, str) and _num(n) and 1 <= n < 1e9}


def save_tries(tries: dict) -> None:
    write_atomic(tries_file(), json.dumps(tries, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def tries_kept(tries: dict, window: dict, done: dict) -> dict:
    """The tries that still say something: of a run inside the window that has no marker. A run that got
    its marker was answered after all; one that left the window is never asked again."""
    return {k: n for k, n in tries.items() if k in window and k not in done}


# ---------------------------------------------------------------------------------------------------------
# the clock and the request
# ---------------------------------------------------------------------------------------------------------

def job_bounds(env=None) -> tuple[float, float]:
    """(seconds into the job after which no request is sent, seconds into the job after which a start is
    too late): eight and eighteen minutes before the next run's slot.

    The slot is JOB_START + the period in force, and the period is the workflow's PERIOD_MIN (minutes: 60
    at the standing cadence, 30 or 15 under a burst in data/cadence.json). The live run's own steps follow
    this one (the cache save, the daily commit, arming the next slot) and need those eight minutes; the
    ten between the two bounds are the least a collection is worth starting for. At the hourly period they
    are minutes 52 and 42. A period of 15 leaves 7 and none: nothing is collected under such a burst. A
    PERIOD_MIN that is absent, not a number or not above zero is the hourly period."""
    env = os.environ if env is None else env
    try:
        period = float(env.get("PERIOD_MIN") or 0)
    except (TypeError, ValueError):
        period = 0.0
    if not 0 < period < float("inf"):
        period = PERIOD_MIN_DEFAULT
    return period * 60.0 - JOB_END_BEFORE_S, period * 60.0 - LATE_BEFORE_S


def clock(start_s: float, minutes: float, env=None) -> tuple[float, bool]:
    """(the instant after which no request is sent, started too late).

    The switch's minutes from now, and never past the job's own bound (job_bounds: minute 52 of an hourly
    job). Started later than the second bound (minute 42), the time left is the live run's and nothing is
    collected. Without a JOB_START only the minutes bound it."""
    env = os.environ if env is None else env
    t_end = start_s + minutes * 60.0
    try:
        job = float(env.get("JOB_START") or 0)
    except (TypeError, ValueError):
        job = 0.0
    if not job > 0 or job != job or job == float("inf"):
        return t_end, False
    end_s, late_s = job_bounds(env)
    return min(t_end, job + end_s), (start_s - job) > late_s


class Hour:
    """One hour's collection: the client, its clock, its reserve, and what it counted."""

    def __init__(self, sw: dict, client, t_end: float):
        self.sw, self.client, self.t_end = sw, client, t_end
        self.reserve = float(sw["reserve"])
        self.fails_row = 0          # failed requests in a row
        self.batch = SUMMARY_BATCH  # runs to a request; halved when a request proves too much as a whole
        self.n: Counter = Counter()
        self.points = 0.0           # what the account's spend rose by across this module's requests
        self.listed: set = set()    # report codes listed this hour
        self.incomplete: list = []  # zones whose list did not come whole this hour


def ask(hour: Hour, query: str, est: float, sends: int = SENDS, counted: bool = True):
    """One request to Warcraft Logs. The answer's data; None when the request failed whole (no answer, no
    marker: what it asked for is asked again, see fetch); Stop when the hour's collection ends here.

    THE RESERVE: the request is sent only while the governor has a reading of the account's points and
    spent + this request's reservation + the reserve is under the ceiling. The points are the ACCOUNT's, so
    what the live run spent this hour, and the owner's own lookups, are in the reading. With a reserve of
    nothing that is the ceiling itself: a request whose reservation would reach it is not sent.

    sends is how often the client sends the text before it gives the request up (its fail_after). counted
    says whether a failure is one of the two in a row that end the hour: not for a Summary request of
    several runs (it is split) nor for a run asked alone (it is one failure whichever ways it was asked),
    where the fetch stage has rules of its own. An answer ends a row of failures either way. A failure that
    does not end the hour is followed by a pause (pause()) before anything else is sent."""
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
        data = hour.client.query(query, est_cost=est, fail_after=sends)
    except wcl.QuotaDeadline as e:
        raise Stop("deadline" if STOP or now() >= hour.t_end else "reserve",
                   f"the client stopped instead of waiting ({_one_line(e)})") from None
    except RuntimeError as e:
        hour.n["requests.failed"] += 1
        say(f"a request failed whole ({_one_line(e)})")
        if counted:
            hour.fails_row += 1
            if hour.fails_row >= FAILS_STOP:
                raise Stop("errors", f"{hour.fails_row} requests in a row failed") from None
        pause(hour, FAIL_PAUSE_S)
        return None
    hour.fails_row = 0
    hour.n["requests"] += 1
    after = wcl.QUOTA.spent
    hour.points += (after - before) if after >= before else after      # a smaller reading: the window rolled
    return data


def pause(hour: Hour, seconds: float) -> None:
    """Wait before the next request after one that failed whole: a burst of 5xx a few seconds long (two
    failures in a row within it would end the hour) passes, and waiting costs no point. Never past the
    hour's clock, and a second at most after a stop signal: the wait is cut in one-second sleeps, the
    number of them fixed before the first, so it ends whatever the clock does meanwhile."""
    left = min(float(seconds), max(0.0, hour.t_end - now()))
    while left > 0 and not STOP:
        step = min(1.0, left)
        time.sleep(step)
        left -= step


# ---------------------------------------------------------------------------------------------------------
# restore
# ---------------------------------------------------------------------------------------------------------

def seed_order() -> list:
    """The seed's files in the order they are written, and unpacked: the report list (it says which fight
    lists were read) after the run list those runs are in, and the markers last, after the rows they stand
    for. A seed caught half written, or a restore killed half way, then never says more than it holds: a
    marker without its rows would keep a run off the page for good, and it would never be asked again.

    Every other file of scripts/ptr_source.py's list keeps the place the list gives it, before those two:
    the run list, the rows, the gear, the names. A file added to the list later lands there as well."""
    last = (src.REPORTS_FILE, src.DONE_FILE)
    return sorted(src.SEED_FILES, key=lambda nd: last.index(nd[1]) + 1 if nd[1] in last else 0)


def restore_order() -> list:
    """seed_order(), and the restore-only raw journal (RAW_SEED_NAME) just before the report list and the
    markers: a restore killed after the markers is not taken up again, so everything comes before them."""
    files = seed_order()
    at = next((i for i, (_n, dst) in enumerate(files) if dst in (src.REPORTS_FILE, src.DONE_FILE)), len(files))
    return files[:at] + [(RAW_SEED_NAME, src.RAW_FILE)] + files[at:]


def restore() -> bool:
    """Unpack the committed seed when the state is absent (the cache was lost). True when it did.

    The markers are the witness: no state/done.txt and a seed of it. A file that exists is never written
    over, and the markers are unpacked LAST, so a restore that is killed half way is taken up again. The raw
    journal of the first read (RAW_SEED_NAME) is unpacked with the rest when the seed folder holds it."""
    seed_done = next(src.SEED_DIR / name for name, dst in src.SEED_FILES if dst == src.DONE_FILE)
    if src.DONE_FILE.exists() or not seed_done.exists():
        return False
    n = raw = 0
    for name, dst in restore_order():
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
        if name == RAW_SEED_NAME:
            raw = 1
        else:
            n += 1
    say(f"the state was absent (a lost cache): {n} of {len(src.SEED_FILES)} files restored from the committed "
        f"seed in {src.SEED_DIR.name}/" + (", and the raw answers of the first read" if raw else ""))
    return True


def _append_lines(path: pathlib.Path, lines: list) -> None:
    """Whole lines (bytes) at the end of an append-only file, its torn tail repaired first."""
    if not lines:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    repair_tail(path)
    with path.open("ab") as fh:
        for ln in lines:
            fh.write(ln if ln.endswith(b"\n") else ln + b"\n")


def reconcile() -> int:
    """The seed's markers that the state lacks, taken into it with their runs' lines, rows and gear: how many.

    The state rides the Actions cache and the seed the daily commit. When a run's cache save fails and its
    daily commit goes through (a re-run attempt whose cache key is taken already, a save that failed), the
    next run restores a state OLDER than the seed beside it, and restore() does not unpack a seed over a
    state: every run fetched in between would be asked a second time. So the seed's markers the state lacks
    come in, after their runs' lines and their rows and gear (only for a run the state holds none of), the
    markers last as everywhere. An ordinary hour reads the seed's markers and nothing else: the seed is
    written from the state, so the state already holds every one of them."""
    seed_done = next(src.SEED_DIR / name for name, dst in src.SEED_FILES if dst == src.DONE_FILE)
    if not src.DONE_FILE.exists() or not seed_done.exists():
        return 0

    def seed_lines(dst: pathlib.Path) -> list:
        name = next((n for n, d in src.SEED_FILES if d == dst), None)
        try:
            return gzip.decompress((src.SEED_DIR / name).read_bytes()).splitlines() if name else []
        except (OSError, EOFError, ValueError) as e:
            warn(f"the seed file {name} could not be read ({type(e).__name__}); what it holds is not taken in")
            return []

    have = load_done()
    lack: dict = {}
    for line in seed_lines(src.DONE_FILE):
        parts = line.decode("utf-8", "replace").split("\t")
        if len(parts) >= 2 and ":" in parts[0] and parts[1] in ("OK", "FAILED") and parts[0] not in have:
            lack[parts[0]] = line           # the last marker of a run stands
    if not lack:
        return 0

    def key_of(line: bytes, code: str, fid: str):
        try:
            rec = json.loads(line)
            return f"{rec.get(code)}:{rec.get(fid)}" if isinstance(rec, dict) else None
        except ValueError:
            return None

    runs = load_runs()
    _append_lines(src.RUNS_FILE, [ln for ln in seed_lines(src.RUNS_FILE)
                                  if (k := key_of(ln, "code", "fid")) in lack and k not in runs])
    for dst in (src.PLAYERS_FILE, src.GEAR_FILE):
        held = {f"{r.get('report_code')}:{r.get('fight_id')}" for r in read_jsonl(dst)}
        _append_lines(dst, [ln for ln in seed_lines(dst)
                            if (k := key_of(ln, "report_code", "fight_id")) in lack and k not in held])
    _append_lines(src.DONE_FILE, list(lack.values()))
    say(f"the state is older than the committed seed: {len(lack):,} marker(s) it lacked taken from the seed, "
        f"with their runs' lines, rows and gear; none of those runs is asked again")
    return len(lack)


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
    runs_fh = src.RUNS_FILE.open("a", encoding="utf-8", errors="replace")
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
    2 not asked yet; 3 FAILED with its answer held (it did not parse); 4 FAILED with no answer held (its report
    gone or private, its fight too short to ask for, or an answer that left with a lost cache)."""
    status = done.get(key, ("", ""))[0]
    if status == "OK":
        return 0
    if not status:
        return 1 if key in held else 2
    return 3 if key in held else 4


def too_short(run: dict) -> bool:
    """A completed key whose fight list spans less than a minute: the log holds no fight to speak of (the Iron
    Docks uploads of 2026-12: 3 to 9 ms against keystone clocks of half an hour) and its Summary table comes back
    empty. A fight list that gave no whole span (no end, or none after the start) says nothing."""
    st, en = run.get("start_time"), run.get("end_time")
    return bool(_num(st) and _num(en) and 0 < en - st < SHORT_FIGHT_MS)


def distinct(runs: dict, done: dict, held: set) -> tuple[list, int]:
    """([one key per run], uploads collapsed into another): re-uploads of one run are collapsed BEFORE a point
    is spent on them. Given every run on the list (60 days), not the window alone: fetch() and export() keep the
    copies that stand inside the window, so a copy that has just left it still stands for its run.

    Every member of a group can upload the same key, each as a report of its own. Same encounter, same key
    level, the same keystone clock, and starts chained: to the millisecond and within 15 minutes when the clock
    carries milliseconds; else (a clock in whole seconds) the live collector's rule, fetch_data.dedupe_fights:
    the clock to a tenth of a second and starts within 120 s (DEDUPE_GAP_MS above). A run with no clock is
    never merged.

    Which copy stands for the run: one already journaled; else one whose answer is held; else one whose answer
    came and did not parse (it WAS pulled: no other upload of the run is asked); else one not asked yet, one
    whose fight list shows a whole fight before one that does not, so that a run whose first upload is private
    or broken is read from another; a copy that pulled nothing (its report gone, its fight too short) last.
    Ties go to the lowest key, so the choice is the same every hour."""
    groups: dict = {}
    for k, r in runs.items():
        ks = r.get("keystone_ms") or 0
        if not ks:
            groups[("solo", k)] = [k]
            continue
        same = ("ms", ks) if ks % 1000 else ("100ms", round(ks / 100))
        groups.setdefault((r.get("enc"), r.get("key_level")) + same, []).append(k)

    def stands(k: str) -> tuple:
        rank = rank_of(k, done, held)
        if rank >= 3 and ANSWERED_WHY.match(done[k][1] or ""):
            return 1.5, k
        if rank == 2 and too_short(runs[k]):
            return 2.5, k
        return rank, k

    keep, dropped = [], 0
    for gkey, members in groups.items():
        gap = DEDUPE_GAP_SAME_MS if gkey[-2] == "ms" else DEDUPE_GAP_MS
        members.sort(key=lambda k: (runs[k].get("start_time") or 0, k))
        cluster = [members[0]]
        for k in members[1:]:
            if (runs[k].get("start_time") or 0) - (runs[cluster[-1]].get("start_time") or 0) <= gap:
                cluster.append(k)
            else:
                dropped += len(cluster) - 1
                keep.append(min(cluster, key=stands))
                cluster = [k]
        dropped += len(cluster) - 1
        keep.append(min(cluster, key=stands))
    return keep, dropped


def standing(runs: dict, window: dict, done: dict, held: set) -> list:
    """The copies that stand for their runs (distinct, over every run on the list) and started inside the window."""
    return [k for k in distinct(runs, done, held)[0] if k in window]


def newest_first(keys, window: dict) -> list:
    """Newest start first, ties on the key: the owner's standing order for anything fetched."""
    return sorted(keys, key=lambda k: (-(window[k].get("start_time") or 0), k))


def ask_order(pending, window: dict, tries: dict, first_hour: bool | None = None) -> tuple[list, list]:
    """(the runs that never failed, newest first; the runs that hold a try, fewest tries first, then newest).

    The first are asked eight to a request. The second are asked after all of them, each alone: a run that
    cannot be answered must not stand in front of the others again, nor take seven of them down with it. One
    that holds TRIES_DAILY tries or more is asked only in the day's first UTC hour (first_hour; the clock's
    when not given), not every hour of the 24 days it stays in the window."""
    if first_hour is None:
        first_hour = time.gmtime(now()).tm_hour == 0
    fresh = newest_first((k for k in pending if not tries.get(k)), window)
    tried = sorted((k for k in pending if tries.get(k) and (tries[k] < TRIES_DAILY or first_hour)),
                   key=lambda k: (tries[k], -(window[k].get("start_time") or 0), k))
    return fresh, tried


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
    """The four append-only files of the fetch stage, their torn tails repaired before they are opened.

    No text an answer holds can stop a write. JSON allows a lone surrogate (an escaped \\ud800 without its
    pair), which UTF-8 cannot hold: written strictly, it raised after the answer was paid for, ended the hour
    before its marker, and the same request was bought again every hour (review of 2026-12-21). The raw
    journal keeps such a character as its JSON escape, so the line reads back as the answer came; the rows,
    the gear and the markers write "?" for it, so no reader downstream ever meets one."""

    def __init__(self):
        for p in (src.RAW_FILE, src.PLAYERS_FILE, src.GEAR_FILE, src.DONE_FILE):
            p.parent.mkdir(parents=True, exist_ok=True)
            repair_tail(p)
        self.raw = src.RAW_FILE.open("a", encoding="utf-8", errors="backslashreplace")
        self.players = src.PLAYERS_FILE.open("a", encoding="utf-8", errors="replace")
        self.gear = src.GEAR_FILE.open("a", encoding="utf-8", errors="replace")
        self.done = src.DONE_FILE.open("a", encoding="utf-8", errors="replace")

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
    held, else, while the hour allows, from Warcraft Logs: the runs that never failed newest first and
    hour.batch to a request, then the runs that hold a try, each alone.

    A request that fails whole is not left to head the queue again (the module's note, A REQUEST THAT FAILS
    WHOLE): its runs are asked alone at once, and what cannot be answered alone is asked last from then on."""
    now_ms = now() * 1000
    _cut, _anchor, window = window_of(runs, now_ms)
    held = raw_keys()
    reps = standing(runs, window, done, held)
    ranks = {k: rank_of(k, done, held) for k in reps}
    from_raw = newest_first((k for k in reps if ranks[k] in (1, 3)), window)
    # a key whose fight list shows no fight has an empty table: it is marked, and nothing is asked for it
    short = newest_first((k for k in reps if ranks[k] == 2 and too_short(window[k])), window)
    pending = newest_first((k for k in reps if ranks[k] == 2 and not too_short(window[k])), window)
    hour.n["runs.pending"] = len(pending) + sum(1 for k in from_raw if ranks[k] == 1)
    tries_on_disk = load_tries()
    tries = tries_kept(tries_on_disk, window, done)

    def keep_tries() -> None:
        """The tries as they stand, on disk: without the runs that got a marker or left the window."""
        nonlocal tries_on_disk
        kept = tries_kept(tries, window, done)
        if kept != tries_on_disk:
            save_tries(kept)
            tries_on_disk = dict(kept)

    keep_tries()
    if not from_raw and not short and not (pending and may_ask):
        return
    hero = fd.HeroResolver()
    want_folio = bool(hour.sw["folio"]) and not folio.paused()
    out = Journals()
    n_ok, bad = 0, []       # of the runs FETCHED this hour: parsed, and failed to parse with why

    def take(batch: list, data: dict, folio_lost: bool = False) -> None:
        """What one answered request brought, alias by alias: a marker for a report that is gone, the raw
        line and then the rows of a run that was answered, nothing for one that was not. folio_lost: the
        request is the second for its run, sent without the Folio because the first failed with it."""
        nonlocal n_ok
        hour.n["folio.asked"] += sum(1 for f in batch if f["_folio"])
        rd = data.get("reportData") if isinstance(data.get("reportData"), dict) else {}
        errs = fd.alias_error_map(data.get("_errors"))
        answered, gave_try = [], False
        for j, f in enumerate(batch):
            key = f"{f['code']}:{f['fid']}"
            node = rd.get(f"a{j}")
            if not isinstance(node, dict) or not node.get("table"):
                msg = errs.get(f"a{j}", "")
                # only an error on the report ITSELF (deleted, private) is final; a missing table, a
                # null alias without such an error, anything unclear: the run waits for the next hour,
                # with a try, so that it waits at the back, alone, and in time once a day (ask_order)
                if f"a{j}" in errs.top and msg and fd.PERMANENT_ERROR.search(msg):
                    mark(out.done, key, "FAILED", msg)
                    done[key] = ("FAILED", msg)
                    hour.n["runs.failed"] += 1
                else:
                    hour.n["runs.unanswered"] += 1
                    tries[key] = tries.get(key, 0) + 1
                    gave_try = True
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
            hour.n["folio.dropped"] += int(folio_lost)
        if gave_try:
            keep_tries()
        if systemic(n_ok, len(bad)):
            raise Stop("errors", f"{len(bad)} of {n_ok + len(bad)} runs fetched this hour did not parse")

    def alone(key: str, counted: bool):
        """One run in a request of its own, sent once: with the Folio where the hour asks for it, and when
        that fails whole, once more without. "asked" when its first request was answered, "plain" when only
        the second was, None when neither: then the run keeps its place among the unanswered and a try is
        recorded, so that from the next hour it is asked last.

        counted: whether failing every way is one of the two failures in a row that end the hour. One run
        is one failure, whichever ways it was asked, and its try is on disk before the hour ends on it."""
        f = fight_of(window[key], want_folio)
        way = "asked"
        data = ask(hour, fd.batch_query([f], lists={}), fd.batch_est_cost([f]), sends=SENDS_ALONE, counted=False)
        if data is None and f["_folio"]:
            f = fight_of(window[key], False)
            way = "plain"
            data = ask(hour, fd.batch_query([f], lists={}), fd.batch_est_cost([f]), sends=SENDS_ALONE,
                       counted=False)
        if data is None:
            tries[key] = tries.get(key, 0) + 1
            keep_tries()
            hour.n["runs.unanswered"] += 1
            say(f"{key} failed every way it was asked alone ({tries[key]} hour(s) now): it is asked last "
                f"from the next hour on")
            if counted:
                hour.fails_row += 1
                if hour.fails_row >= FAILS_STOP:
                    raise Stop("errors", f"{hour.fails_row} requests in a row failed, the last for {key} alone")
            return None
        take([f], data, folio_lost=(way == "plain"))
        return way

    def split(keys: list) -> None:
        """A request for these runs failed whole: each is asked alone. Nothing in here counts towards the
        two failures in a row; this rule ends the hour instead: the first runs both fail alone and nothing
        has answered, so it is the service and not a run.

        A try says "the service answered others and not this run". When the hour ends inside the split (this
        rule, its clock, the reserve, a signal) before any of its runs answered, nothing says that, and the
        tries the split recorded are taken back: an outage or a hung service must not send healthy runs to
        the back of the queue."""
        say(f"that request held {len(keys)} runs: each is asked alone, once")
        ways, before, answered_at = [], {}, hour.n["requests"]
        try:
            for key in keys:
                before[key] = tries.get(key)
                ways.append(alone(key, counted=False))
                if len(ways) == SPLIT_PROOF and not any(ways):
                    raise Stop("errors", f"a request for {len(keys)} runs failed whole and so did the first "
                                         f"{SPLIT_PROOF} of them asked alone: the service, not a run")
        except Stop:
            if hour.n["requests"] == answered_at:       # not one request of the split was answered
                for k, n in before.items():
                    if n is None:
                        tries.pop(k, None)
                    else:
                        tries[k] = n
                keep_tries()
                say("nothing of that request answered: the tries its runs were given are taken back")
            raise
        if all(w == "asked" for w in ways) and hour.batch > 1:
            hour.batch = max(1, hour.batch // 2)
            say(f"every run of it answered alone: the request as a whole was too much. {hour.batch} run(s) "
                f"to a request for the rest of the hour")

    try:
        for key in short:
            run = window[key]
            why = (f"the fight list spans {run['end_time'] - run['start_time']:,.0f} ms of a "
                   f"{(run.get('keystone_ms') or 0) / 1000:,.0f} s key: no table, nothing asked")
            mark(out.done, key, "FAILED", why)
            done[key] = ("FAILED", why)
            hour.n["runs.failed"] += 1
            hour.n["runs.short"] += 1
        if short:
            say(f"{len(short):,} completed key(s) whose fight list shows no fight (under "
                f"{SHORT_FIGHT_MS // 1000} s): marked FAILED without a request")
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
                except PARSE_ERRORS as e:
                    # held without a marker (a kill came between the answer and its marker): marked now, as
                    # an answer that came this hour would be, so the seed knows it after a lost cache. A
                    # FAILED one stays as it is. Either way its answer is parsed again here every hour.
                    if ranks[key] == 1:
                        why = f"{type(e).__name__}: {_one_line(e)}"
                        mark(out.done, key, "FAILED", why)
                        done[key] = ("FAILED", why)
                        hour.n["runs.failed"] += 1
                    continue
                journal(out, f, rows, gear)
                mark(out.done, key, "OK")
                done[key] = ("OK", "")
                hour.n["runs.replayed"] += 1
            if hour.n["runs.replayed"]:
                say(f"{hour.n['runs.replayed']:,} run(s) journaled from the raw journal, without a request")
        if not may_ask:
            return
        fresh, tried = ask_order(pending, window, tries)
        i = 0
        while i < len(fresh):
            keys = fresh[i:i + hour.batch]
            i += len(keys)
            if len(keys) == 1:
                alone(keys[0], counted=True)
                continue
            batch = [fight_of(window[k], want_folio) for k in keys]
            # lists={}: no run here carries the execution bundle, so the curated lists are not loaded.
            # counted=False: a request of several runs that fails whole is ALWAYS split, and the split says
            # whether it is the service. Counted, it would end the hour unsplit whenever the request before it
            # failed too (the sweep's last fight list), and a report and a run that each break their request
            # would then stop the collection every hour, the run never getting its try.
            data = ask(hour, fd.batch_query(batch, lists={}), fd.batch_est_cost(batch), counted=False)
            if data is None:
                split(keys)
            else:
                take(batch, data)
        if tried:
            say(f"{len(tried)} run(s) that failed alone in an earlier hour are asked now, each alone")
        for key in tried:
            alone(key, counted=False)
    finally:
        try:
            if bad and systemic(n_ok, len(bad)):
                warn(f"{len(bad):,} of {n_ok + len(bad):,} runs fetched this hour did not parse: a fault in the "
                     f"code or in the answers' shape, not in the reports. Their FAILED markers carry the class; "
                     f"their answers are in the raw journal and are parsed from there every hour, so they are "
                     f"journaled once it is mended. First: {bad[0][0]} {bad[0][1]}")
                hour.n["runs.parse_fault"] = len(bad)
            # the markers are written either way: the answer came, so the run is never asked again, and
            # after a lost cache it is the marker in the seed that says so
            for key, why in bad:
                mark(out.done, key, "FAILED", why)
                done[key] = ("FAILED", why)
                hour.n["runs.failed"] += 1
            keep_tries()
        finally:
            out.close()


# ---------------------------------------------------------------------------------------------------------
# prune
# ---------------------------------------------------------------------------------------------------------

def prune() -> None:
    """Rows, gear records and raw answers of runs that started before the window leave; the run list and the
    report list are kept 60 days.

    THE MARKERS ARE NEVER PRUNED: state/done.txt is not rewritten here or anywhere, it is only appended to
    (fleet/checklist.md, item 202: "Never prune done-markers"; repair_tail cuts only a torn last line that
    holds no whole marker). A marker carries no date of its own, so
    removing one needs a join on the run list, and a marker whose run line is missing (a state put together
    from a seed, a torn file) would then be dropped, which lets the run be pulled again, or kept by a rule
    nobody wrote. It costs nothing to keep: a year of markers is under a megabyte.

    Only a run DATED before a cut leaves anything; a line whose run has no known start stays. A run's start
    is the run list's; for a run the list does not hold (a state put together from an old seed) it is its own
    player rows'."""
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

        n_runs = rewrite_without(src.RUNS_FILE, run_leaves)[1]
        if n_runs:
            say(f"prune: {n_runs:,} runs that started more than {SMALL_KEEP_DAYS} days before the newest run "
                f"left the run list; their markers stay")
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
    reps = standing(runs, window, done, held)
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
    # the runs still unanswered that failed every way they were asked alone: asked last, every hour
    facts["runs.tried"] = len(tries_kept(load_tries(), window, done))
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
    """The committed recovery seed: the six files of scripts/ptr_source.py's list (the run list, the rows,
    the gear, the names, the report list, the markers), gzipped into data/ptr/. Returns how many changed.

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
    "enabled", "stopped", "wall_s", "deadline", "restored_from_seed", "restored.markers",
    "reports.listed", "reports.read", "reports.grown", "reports.gone", "reports.unanswered", "reports.unread",
    "listing.incomplete", "requests", "requests.failed", "batch",
    "runs.new", "runs.found", "runs.distinct", "runs.journaled", "runs.marked_failed", "runs.left", "runs.unparsed",
    "runs.pending", "runs.fetched", "runs.replayed", "runs.failed", "runs.short", "runs.unanswered", "runs.tried",
    "runs.parse_fault",
    "rows", "runs.exported", "runs.collapsed_at_export", "runs.rowless", "runs.timed", "runs.over", "runs.no_verdict",
    "points.start", "points.end", "points.spent", "folio.asked", "folio.answered", "folio.dropped",
    "other_encounters",
    "pars.found", "pars.off", "pars.disagree", "verdict.disagree", "names.items", "names.enchants",
    "window.anchor", "window.cut")
# always written, whatever the hour did: the builder folds this file into its own health file as fetch.*
HEALTH_ALWAYS = (
    "enabled", "stopped", "wall_s", "restored_from_seed", "reports.listed", "reports.read", "reports.grown",
    "reports.unread", "runs.found", "runs.distinct", "runs.pending", "runs.fetched", "runs.failed", "runs.left",
    "runs.tried", "rows", "points.start", "points.end", "points.spent", "folio.asked", "folio.answered",
    "folio.dropped", "other_encounters")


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
        say(f"started more than {job_bounds()[1] / 60:g} minutes into the job, less than {LATE_BEFORE_S // 60} "
            f"before the next run's slot: nothing is collected this hour")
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
        facts["batch"] = hour.batch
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
                   "points.spent": "0", "batch": SUMMARY_BATCH}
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
        n_taken = _safely("the markers of a seed newer than the state", reconcile)
        if n_taken:
            facts["restored.markers"] = n_taken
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
