#!/usr/bin/env python3
"""Midnight Season 2 Mythic+ data collection pipeline.

Stages (all checkpointed; safe to kill and re-run at any point):

  1. sweep      - paginate fightRankings for every dungeon x keystone bracket
                  (keys 10-25+) until the API stops serving pages (20-page cap
                  per bracket).  One rankings entry == one unique dungeon run,
                  so this is 5x cheaper than characterRankings which repeats
                  each run once per player.
  2. summaries  - for every ranked run with a public report, fetch the report
                  Summary table (ONE ~1-point query per run) which contains
                  per-player damage totals, the raw death events and the full
                  combatant talent trees for all 5 players at once. Under the
                  same report alias a run may also carry the execution
                  bundle's tables (scripts/execution.py) and, since
                  2026-12-05, the two sub-queries that show its players'
                  Omnium Folio runes (scripts/folio.py).
  3. export     - flatten everything into data/mythic_runs.csv.gz (one row
                  per player per run), which the site build packs for the
                  static dashboard.

Quota strategy: queries are batched via GraphQL aliases (~12 sub-queries per
HTTP request), the live point spend is tracked on every response, and the
process sleeps until the hourly window resets when the budget is nearly gone.

Anonymous rankings entries (report code hidden by the logger) cannot be
inspected and are skipped.  All regions are collected by default; pass e.g.
--regions US,EU to restrict.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import pathlib
import re
import shutil
import signal
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from wcl_client import WCLClient, QuotaDeadline, QUOTA
from cadence import read_cadence
from retention import (RETENTION_DISK_DAYS, DATED, UNDATED, IMPLAUSIBLE, date_class,
                       disk_cut_ms, in_window, iso as _iso)
import execution as ex
import folio

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
CHECKPOINTS = ROOT / "data" / "checkpoints"
RANKINGS_FILE = RAW / "rankings.jsonl"
# EXEMPT from the retention prune (scripts/prune_journals.py touches journals
# BY NAME and never this one): a marker carries no date, its FAILED half cannot
# be re-derived from the CSV, it is 0.2% of the cache, and it is the only thing
# that stops an all-season leaderboard from re-buying a run the window already
# refused. The fetch-side window below is what keeps old runs out of `pending`;
# the markers are the belt to that brace.
SUMMARIES_DONE = PROCESSED / "summaries_done.txt"
PLAYERS_FILE = PROCESSED / "players.jsonl"
# Full gear and talents live in their own journal rather than inline on the
# player row. They are an order of magnitude bulkier than everything else on a
# parse, and players.jsonl round-trips through the committed CSV that seeds a
# cold start -- keeping the bulk out of that path leaves the seed small and the
# round-trip unchanged. Keyed report:fight:character so the two rejoin.
GEAR_FILE = PROCESSED / "gear.jsonl"
GEAR_CSV = ROOT / "data" / "gear.jsonl.gz"
# stored gzipped: the live CSV crossed GitHub's hard 100 MB blob limit,
# and pandas reads/writes .csv.gz transparently
CSV_FILE = ROOT / "data" / "mythic_runs.csv.gz"
HERO_MAP_FILE = ROOT / "data" / "hero_talent_map.json"
# The execution bundle (scripts/execution.py; keylevel_addon's
# design/baselines-from-wowlogs.md). LISTS is the curated spell-list document,
# loaded once per run by main() -- fetched from the addon's Pages, else the
# last fetched copy, else the vendored data/lists.json. The gate's counter
# lives beside the other checkpoints (data/processed rides the Actions
# cache) and is rebuilt from the players journal at every start anyway.
LISTS: dict | None = None
EXEC_GATE_FILE = PROCESSED / "exec_quota.json"
# BACKFILL MODE (scripts/backfill.py; execution.backfill_mode reads
# data/backfill.json): set by main() for the run. While on, the governor's
# ceiling is the switch's share of the limit, the gate admits every run, and
# after the sweep the run bundles the window's older unbundled runs until
# the wall-clock deadline (JOB_START + BACKFILL_WALL_S, capped at `until`).
BACKFILL: dict | None = None
BACKFILL_WALL_S_DEFAULT = 7200.0
# Run-level journal: one record per fetched run -- the exec flag and the
# run's per-spell Interrupts / Dispels sums, which build_baselines.py sums
# into the population priority and dispellable tables. Cache-only, pruned by
# run key like gear.jsonl; a cold start rebuilds it from nothing (the tables
# refill as runs are fetched), the per-player columns ride the CSV seed.
RUNS_FILE = PROCESSED / "runs.jsonl"

# GraphQL error messages that mean a report can never be fetched (vs. a
# transient server problem, which must NOT poison the checkpoint journal)
PERMANENT_ERROR = re.compile(
    r"do(es)? not exist|not found|permission|private|deleted|invalid report",
    re.IGNORECASE)

# Midnight Mythic+ Season 2 (WCL zone 55). Encounter ids are the live zone's,
# not the beta/PTR zone's - they differ even though the dungeons match.
ZONE_ID = 55
ZONE_LABEL = "Midnight — Mythic+ Season 2"
ENCOUNTERS = {
    12993: "Altar of Fangs",
    12825: "Den of Nalorakk",
    61762: "Kings' Rest",
    12813: "Murder Row",
    112521: "Ruby Life Pools",
    61877: "Temple of Sethraliss",
    12859: "The Blinding Vale",
    12923: "Voidscar Arena",
}
# WCL bracket N == keystone level N+1 (bracket 9 -> +10). Zone 55 advertises
# brackets for keys 2..30, and every one of them is swept: the dashboard opens
# on +10 and up, but the whole range stays selectable.
BRACKETS = list(range(1, 30))     # keys 2 .. 30
MAX_PAGE = 20  # the API 404s past page 20 (hasMorePages stays true)
# Keys below +10 are levelling/gearing content with effectively bottomless
# leaderboards - a full 20-page sweep there would be 5x the whole dataset for
# a range the default view does not even show. They get a shallower slice of
# the same leaderboard instead.
LOW_KEY_MAX_PAGE = 4              # 200 runs per dungeon x key below +10


# Sweep depth (2026-09-09, owner: "minimum time, maximum frequency"). A DEEP
# sweep walks every board to its cap (~2,250 points in October 2026, ~1,900 in September) and is what the page's
# Coverage line describes. A SHALLOW sweep -- the default between deep ones --
# reads only where a NEW run can appear: a board whose whole window sits at the
# bracket's maximum score (+10..+16 since late August) orders it newest-upload
# first, so a new run is on page 1; a board whose score still varies (+17 and
# up) is walked in full because a new run lands anywhere in it; below +10 the
# shallow read is two pages of the four. Runs a shallow sweep misses are picked
# up by the next deep one, and the discovery ledger keeps anything seen once
# pending until fetched. Cost: ~0.8k points against ~1.9k.
SWEEP_DEPTH = (os.environ.get("SWEEP_DEPTH") or "deep").strip().lower()
SHALLOW_SATURATED_PAGES = 5       # +10 .. SHALLOW_FULL_FROM_KEY-1
SHALLOW_LOW_PAGES = 2             # below +10
SHALLOW_FULL_FROM_KEY = 17        # score still varies here: walk the whole board
SWEEP_STATS_FILE = PROCESSED / "sweep_stats.json"     # last DEEP sweep's coverage facts
DEEP_STAMP_FILE = PROCESSED / "last_deep_sweep"       # epoch seconds of the last deep sweep


def deep_page_cap(bracket: int) -> int:
    return MAX_PAGE if bracket_to_key(bracket) >= 10 else LOW_KEY_MAX_PAGE


def page_cap(bracket: int) -> int:
    cap = deep_page_cap(bracket)
    if SWEEP_DEPTH != "shallow":
        return cap
    k = bracket_to_key(bracket)
    if k >= SHALLOW_FULL_FROM_KEY:
        return cap
    return min(cap, SHALLOW_SATURATED_PAGES if k >= 10 else SHALLOW_LOW_PAGES)


def persist_sweep_stats(update: dict | None = None) -> dict:
    """The coverage facts the page prints come from the last DEEP sweep. A
    shallow run re-emits them unchanged; a deep run rewrites them."""
    stats: dict = {}
    if SWEEP_STATS_FILE.exists():
        try:
            stats = json.loads(SWEEP_STATS_FILE.read_text())
        except ValueError:
            stats = {}
    if update:
        stats.update(update)
        PROCESSED.mkdir(parents=True, exist_ok=True)
        tmp = SWEEP_STATS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(stats))
        os.replace(tmp, SWEEP_STATS_FILE)
    return stats

# Two uploads of one run agree on dungeon, key level and keystone clock, and
# their absolute start times land within a couple of seconds of each other
# (measured: median 0.0s, p90 2.1s). Runs that merely share the first three
# are a real 5% of matches, so the start time has to break them apart.
DEDUPE_START_GAP_MS = 120_000

RANK_BATCH = 10       # aliased fightRankings sub-queries per HTTP request
RANK_WORKERS = 8      # concurrent sweep workers, each walking its own cursors
SUMMARY_BATCH = 8     # aliased Summary-table sub-queries per HTTP request
SUMMARY_WORKERS = 14  # concurrent HTTP requests (server latency, not quota,
                      # is the per-request bottleneck: ~2s per table sub-query)
EXPORT_EVERY = 800    # export CSV every N summary batches

STOP = False


def _handle_stop(signum, frame):
    global STOP
    STOP = True
    print(f"\n[fetch] signal {signum} received; finishing current batch then exiting",
          flush=True)


def bracket_to_key(bracket: int) -> int:
    return bracket + 1


def _iter_journal(path: pathlib.Path):
    """Yield parsed JSON lines, tolerating a torn trailing line (kill -9/OOM
    mid-write). Corrupt lines are skipped with a warning, never fatal."""
    if not path.exists():
        return
    bad = 0
    with path.open() as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                bad += 1
    if bad:
        print(f"[journal] skipped {bad} corrupt line(s) in {path.name}", flush=True)


def _repair_tail(path: pathlib.Path) -> None:
    """Ensure an append journal ends with a newline so a torn last line can't
    merge with the next record."""
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("rb") as fh:
        fh.seek(-1, os.SEEK_END)
        if fh.read(1) != b"\n":
            with path.open("ab") as afh:
                afh.write(b"\n")
            print(f"[journal] repaired torn tail in {path.name}", flush=True)


def restore_checkpoints() -> None:
    """Rehydrate journals from committed snapshots (fresh clone / evicted cache).

    Live arms: data/checkpoints/summaries_done.txt.gz (the FULL done-set,
    committed daily since 2026-09-15 -- it survives the retention prune and
    the windowed CSV, so a cold start never re-buys a run it already fetched)
    and seed_from_csv() (player rows from data/mythic_runs.csv.gz, itself
    windowed to RETENTION_DISK_DAYS). The rankings/players checkpoint pairs
    and data/gear.jsonl.gz are aspirational: nothing writes them today (the
    gear export never fit under GitHub's file limit)."""
    pairs = [
        (CHECKPOINTS / "rankings.jsonl.gz", RANKINGS_FILE),
        (CHECKPOINTS / "summaries_done.txt.gz", SUMMARIES_DONE),
        (CHECKPOINTS / "players.jsonl.gz", PLAYERS_FILE),
    ]
    for gz, dst in pairs:
        if gz.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(gz, "rb") as src, dst.open("wb") as out:
                shutil.copyfileobj(src, out)
            print(f"[restore] {dst.name} restored from {gz}", flush=True)
    # The gear journal recovers from its committed export, same shape either
    # side. This is not only about losing history at read time: export_gear()
    # rewrites GEAR_CSV from the journal alone, so a run that started with an
    # empty journal would export only what it fetched that run and CLOBBER the
    # committed file -- the weekly commit would then push the truncated copy.
    if not GEAR_FILE.exists() and GEAR_CSV.exists():
        GEAR_FILE.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(GEAR_CSV, "rb") as src, GEAR_FILE.open("wb") as out:
            shutil.copyfileobj(src, out)
        n = sum(1 for _ in GEAR_FILE.open())
        print(f"[restore] gear journal seeded from {GEAR_CSV.name} "
              f"({n:,} rows)", flush=True)
    seed_from_csv()


def seed_from_csv() -> None:
    """Rebuild the player journal from the committed CSV export.

    data/raw and data/processed are gitignored, so a fresh clone - or an
    hourly CI run whose journal cache was evicted - starts with no memory of
    which summaries were already fetched, and would re-fetch every run in the
    season. The committed CSV is a faithful copy of the journal (identical
    columns, plus the derived keystone clock), so it can seed both the player
    rows and the fetched-set and the next sweep only pays for what is new.
    """
    if PLAYERS_FILE.exists() or not CSV_FILE.exists():
        return
    import pandas as pd
    df = pd.read_csv(CSV_FILE)
    cols = [c for c in df.columns if c != "keystone_s"]
    PLAYERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with PLAYERS_FILE.open("w") as fh:
        for rec in df[cols].to_dict("records"):
            fh.write(json.dumps({k: (None if pd.isna(v) else v)
                                 for k, v in rec.items()},
                                ensure_ascii=False) + "\n")
    if not SUMMARIES_DONE.exists():
        pairs = df[["report_code", "fight_id"]].drop_duplicates()
        with SUMMARIES_DONE.open("w") as fh:
            for c, f in zip(pairs["report_code"], pairs["fight_id"]):
                fh.write(f"{c}:{f}\tOK\n")
        print(f"[restore] {len(pairs)} fetched runs seeded from {CSV_FILE.name} "
              f"(no data/checkpoints/summaries_done.txt.gz was restored; runs "
              f"older than the seed's window are out of scope, not missing -- "
              f"the fetch window refuses them regardless)", flush=True)
    st = pd.to_numeric(df["started_at"], errors="coerce") if "started_at" in df.columns else None
    span = ""
    if st is not None and st.notna().any():
        span = (f"; oldest row {_iso(float(st.min()))}, newest {_iso(float(st.max()))} "
                f"(the seed holds the newest {RETENTION_DISK_DAYS} days of its journal)")
    print(f"[restore] {len(df)} player rows seeded from {CSV_FILE.name}{span}",
          flush=True)


class AliasErrors(dict):
    """alias -> message, plus `top`: the aliases whose error sits on the report node itself (the path ends
    at the alias). Such an error cannot come from a sub-query under the alias."""
    top: set

    def __init__(self):
        super().__init__()
        self.top = set()


def alias_error_map(errors: list) -> AliasErrors:
    """Map alias name ('a3') -> error message from a GraphQL errors array."""
    out = AliasErrors()
    for e in errors or []:
        path = e.get("path") or []
        for n, part in enumerate(path):
            if isinstance(part, str) and re.fullmatch(r"a\d+", part):
                out[part] = e.get("message", "")
                if n == len(path) - 1:
                    out.top.add(part)
                break
    return out


# --------------------------------------------------------------------------
# Stage 1: rankings sweep
# --------------------------------------------------------------------------

def load_sweep_state() -> dict:
    """Rebuild sweep cursors from the raw rankings journal."""
    state = {}  # (enc, bracket) -> {"last_page": int, "more": bool}
    for rec in _iter_journal(RANKINGS_FILE):
        k = (rec["enc"], rec["bracket"])
        cur = state.setdefault(k, {"last_page": 0, "more": True})
        if rec["page"] > cur["last_page"]:
            cur["last_page"] = rec["page"]
            cur["more"] = rec["more"]
    return state


def _sweep_shard(cursors: dict, out, out_lock, label: str) -> None:
    """Worker: run the wave loop over ONE shard of cursors, alias-batching
    within the shard. Journal writes are serialized via out_lock."""
    client = _worker_client()
    alias_fails: dict = {}
    while cursors and not STOP:
        batch = list(cursors.items())[:RANK_BATCH]
        parts = []
        for i, ((enc, br), page) in enumerate(batch):
            parts.append(
                f'a{i}: encounter(id: {enc}) '
                f'{{ fightRankings(metric: score, bracket: {br}, page: {page}, leaderboard: LogsOnly) }}'
            )
        q = "{ worldData { " + " ".join(parts) + " } }"
        data = client.query(q, est_cost=1.5 * len(batch))
        world = (data.get("worldData") or {})
        lines = []
        for i, ((enc, br), page) in enumerate(batch):
            node = world.get(f"a{i}")
            fr = (node or {}).get("fightRankings")
            if not fr or fr.get("rankings") is None:
                alias_fails[(enc, br)] = alias_fails.get((enc, br), 0) + 1
                if alias_fails[(enc, br)] >= 3:
                    del cursors[(enc, br)]
                continue
            alias_fails.pop((enc, br), None)
            more = bool(fr.get("hasMorePages"))
            lines.append(json.dumps({
                "enc": enc, "bracket": br, "page": page, "more": more,
                "rankings": fr["rankings"],
            }))
            if more and page < page_cap(br):
                cursors[(enc, br)] = page + 1
            else:
                del cursors[(enc, br)]
        with out_lock:
            for ln in lines:
                out.write(ln + "\n")
            out.flush()
        print(f"[sweep {label}] {len(cursors)} cursors left | "
              f"{client.spent:.0f} pts this window", flush=True)


def sweep(client: WCLClient, brackets: list[int]) -> None:
    state = load_sweep_state()
    cursors = {}  # (enc, bracket) -> next page to fetch
    for enc in ENCOUNTERS:
        for br in brackets:
            cur = state.get((enc, br))
            if cur is None:
                cursors[(enc, br)] = 1
            elif cur["more"] and cur["last_page"] < page_cap(br):
                cursors[(enc, br)] = cur["last_page"] + 1
    total = len(ENCOUNTERS) * sum(page_cap(b) for b in brackets)
    print(f"[sweep] {len(cursors)} open cursors (max {total} pages total), "
          f"{RANK_WORKERS} parallel shards", flush=True)
    if not cursors:
        return

    RAW.mkdir(parents=True, exist_ok=True)
    _repair_tail(RANKINGS_FILE)
    out = RANKINGS_FILE.open("a")
    out_lock = threading.Lock()
    # interleave cursors across shards so deep brackets spread out
    items = list(cursors.items())
    shards = [dict(items[w::RANK_WORKERS]) for w in range(RANK_WORKERS)]
    shards = [s for s in shards if s]
    with ThreadPoolExecutor(max_workers=len(shards)) as pool:
        futs = [pool.submit(_sweep_shard, s, out, out_lock, f"w{wi}")
                for wi, s in enumerate(shards)]
        for f in futs:
            f.result()
    out.close()


def dedupe_fights(fights: dict) -> dict:
    """Drop re-uploads of the same run BEFORE paying for their summaries.

    Every member of a group can upload the same key, and each upload is a
    separate report the summary stage would fetch in full. Collapsing them
    here rather than at export time is worth ~20% of the entire summary spend.
    """
    groups = {}
    for k, f in fights.items():
        ks = f.get("rank_duration_ms") or 0
        if not ks:                      # no clock -> weak signature, never merge
            groups[("solo", k)] = [(k, f)]
            continue
        groups.setdefault((f["enc"], f["key_level"], round(ks / 100)),
                          []).append((k, f))
    keep = {}
    dropped = 0
    for members in groups.values():
        if len(members) == 1:
            keep[members[0][0]] = members[0][1]
            continue
        # same dungeon/key/clock is not proof on its own; split on start time
        members.sort(key=lambda kv: kv[1].get("start_time") or 0)
        cluster = [members[0]]
        for k, f in members[1:]:
            prev = cluster[-1][1].get("start_time") or 0
            if (f.get("start_time") or 0) - prev <= DEDUPE_START_GAP_MS:
                cluster.append((k, f))
            else:
                dropped += len(cluster) - 1
                keep.update([_pick(cluster)])
                cluster = [(k, f)]
        dropped += len(cluster) - 1
        keep.update([_pick(cluster)])
    dedupe_fights.dropped = dropped
    return keep


def _pick(cluster):
    """One representative per run: prefer a copy already fetched, then the
    lowest code so the choice is stable across runs."""
    done = load_done.cache if hasattr(load_done, "cache") else set()
    return min(cluster, key=lambda kv: (kv[0] not in done, kv[0]))


## --------------------------------------------------------------------------
# Stage 2: report Summary tables
# --------------------------------------------------------------------------


def load_fights(regions: set[str] | None) -> dict:
    """Unique public runs discovered by the sweep, keyed by report:fightID.

    Entries with a *known* region outside `regions` are dropped.  Entries with
    an empty region (very common: ~2/3 of public runs have no server tag on
    the ranking) are KEPT — their true per-player regions are only knowable
    from the report itself and end up in the CSV's `region` column.
    """
    fights = {}
    anon = 0
    for rec in _iter_journal(RANKINGS_FILE):
        for r in rec["rankings"]:
            code = (r.get("report") or {}).get("code") or ""
            fid = (r.get("report") or {}).get("fightID")
            if not code or fid is None:
                anon += 1
                continue
            region = ((r.get("server") or {}).get("region") or "").upper()
            if regions and region and region not in regions:
                continue
            key = f"{code}:{fid}"
            prev = fights.get(key)
            if prev is not None:
                continue                      # first ranking entry wins
            fights[key] = {
                "code": code, "fid": fid, "enc": rec["enc"],
                "dungeon": ENCOUNTERS.get(rec["enc"], str(rec["enc"])),
                "key_level": r.get("bracketData", bracket_to_key(rec["bracket"])),
                "rank_duration_ms": r.get("duration"),
                "score": r.get("score"), "medal": r.get("medal"),
                "affixes": r.get("affixes") or [],
                "region": region or (prev or {}).get("region", ""),
                # the raw value, not `or`-coerced: a literal 0 must read as
                # IMPLAUSIBLE (kept, counted apart), never as "undated"
                "start_time": (r.get("startTime") if r.get("startTime") is not None
                               else (prev or {}).get("start_time")),
                # the roster's specs ("Class-Spec", class alone when the
                # entry carries no spec): what the execution bundle's quota
                # gate and its casts filter are decided from BEFORE the
                # report is fetched. Ledger rows written before this existed
                # lack it and are fetched Summary-only.
                "specs": ex.roster_specs(r.get("team")),
            }
    load_fights.anon_skipped = anon
    if regions:
        fights = {k: f for k, f in fights.items()
                  if not f["region"] or f["region"] in regions}
    # RETENTION (owner, 2026-09-14): the leaderboards are all-season and
    # score-sorted, so the top boards will list runs far older than the
    # window forever. Refuse them HERE, where runs enter the collector, so
    # nothing downstream (the ledger, pending, backlog_size, regear, released
    # markers) can re-buy them. Flat RETENTION_DISK_DAYS back from the newest
    # plausible listed start -- the data anchor, like the builder -- so a
    # stalled collector refuses nothing it would still display. UNDATED and
    # IMPLAUSIBLE entries are KEPT and counted apart: a missing startTime is a
    # WCL schema fact, not proof of age.
    now_ms = time.time() * 1000
    cut_ms, anchor_ms = disk_cut_ms((f.get("start_time") for f in fights.values()), now_ms)
    kept, old, undated, implaus = {}, 0, 0, 0
    for k, f in fights.items():
        cls = date_class(f.get("start_time"), now_ms)
        if cls == DATED and f["start_time"] < cut_ms:
            old += 1
            continue
        if cls == UNDATED:
            undated += 1
        elif cls == IMPLAUSIBLE:
            implaus += 1
        kept[k] = f
    load_fights.cut_ms, load_fights.anchor_ms = cut_ms, anchor_ms
    load_fights.out_of_window, load_fights.undated, load_fights.implausible = old, undated, implaus
    return kept


load_fights.anon_skipped = 0
load_fights.cut_ms = None
load_fights.anchor_ms = None
load_fights.out_of_window = load_fights.undated = load_fights.implausible = 0


LEDGER_FILE = PROCESSED / "discovered.jsonl"


def merge_ledger(fights: dict, regions: set[str] | None = None) -> dict:
    """Union of the append-only discovery ledger and the current snapshot.

    2026-09-08 (fleet finding F2): the sweep's pending set was 'current
    snapshot minus done', and --resweep (every run) rebuilds the snapshot from
    scratch. A run listed while collection was paused or broken, and scrolled
    off its 20-page window by the time collection resumed, was gone for good
    -- two outages lost ~22-25k runs that way. Every newly listed run is now
    appended here once (with first_seen) and stays pending until it is
    fetched or permanently failed, whatever the boards list today. The
    snapshot's copy wins on shared keys (fresher score/medal/region).
    """
    known: dict = {}
    for rec in _iter_journal(LEDGER_FILE):
        k = f"{rec.get('code')}:{rec.get('fid')}"
        known[k] = rec
    # `known` is the append-dedupe set over EVERY key ever listed and must
    # never be date-filtered: filter it and every out-of-window run the
    # boards still list reads as "new" and is re-appended, with a fresh
    # first_seen, every ten minutes. The window applies to the WORK set below.
    now_ms = time.time() * 1000
    cut_ms = load_fights.cut_ms
    if cut_ms is None:                       # a caller with a hand-built snapshot
        cut_ms, _ = disk_cut_ms((f.get("start_time") for f in fights.values()), now_ms)
    cut_s = cut_ms / 1000
    new = [f for k, f in fights.items()
           if k not in known and in_window(f.get("start_time"), cut_ms, now_ms)]
    if new:
        LEDGER_FILE.parent.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time())
        with LEDGER_FILE.open("a") as out:
            for f in new:
                out.write(json.dumps({**f, "first_seen": stamp}) + "\n")
    out: dict = {}
    dropped_old = undated_kept = 0
    for k, rec in known.items():
        if regions and rec.get("region") and rec["region"] not in regions:
            continue
        if k not in fights:
            # a ledger-only row: dated and older than the window -> not work.
            # UNDATED rows are kept, but bounded by first_seen (epoch SECONDS,
            # not ms): a run cannot have been played after it was first
            # listed, so an old first_seen PROVES age where a missing start
            # time cannot.
            st = rec.get("start_time")
            cls = date_class(st, now_ms)
            fs = rec.get("first_seen")
            if cls == DATED and st < cut_ms:
                dropped_old += 1
                continue
            if cls != DATED and isinstance(fs, (int, float)) and 0 < fs < cut_s:
                dropped_old += 1
                continue
            if cls != DATED:
                undated_kept += 1
        out[k] = {kk: v for kk, v in rec.items() if kk != "first_seen"}
    out.update(fights)
    merge_ledger.added = len(new)
    merge_ledger.dropped_old = dropped_old
    merge_ledger.undated_kept = undated_kept
    # listed by the ledger only (no board lists them this sweep), fetched or
    # not -- NOT a backlog count; fetch_summaries reports the unfetched share
    # as sweep.ledger_pending once the done set is loaded
    merge_ledger.only_keys = {k for k in out if k not in fights}
    merge_ledger.ledger_only = len(merge_ledger.only_keys)
    return out


def load_done() -> set[str]:
    done = set()
    if SUMMARIES_DONE.exists():
        with SUMMARIES_DONE.open() as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                # a torn line has no status column: treat as not-done
                if len(parts) >= 2 and ":" in parts[0]:
                    done.add(parts[0])
    return done


class HeroResolver:
    def __init__(self):
        m = json.loads(HERO_MAP_FILE.read_text())
        self.names = {int(k): v for k, v in m["subtree_names"].items()}
        self.node_to_subtree = {int(k): v for k, v in m["node_to_subtree"].items()}
        self.entry_to_subtree = {int(k): v for k, v in m["entry_to_subtree"].items()}

    def resolve(self, talent_tree) -> str:
        if not isinstance(talent_tree, list) or not talent_tree:
            return "Unknown"
        votes = Counter()
        for t in talent_tree:
            sub = self.node_to_subtree.get(t.get("nodeID")) \
                or self.entry_to_subtree.get(t.get("id"))
            if sub:
                votes[sub] += 1
        if not votes:
            return "Unknown"
        return self.names[votes.most_common(1)[0][0]]


def compact_gear(ci: dict | None) -> list[dict] | None:
    """Equipped items, trimmed to the fields worth keeping.

    Warcraft Logs returns a gear entry per slot with a lot of presentation
    noise (icon, name, quality). Kept here: the item id, its level, the set it
    belongs to, its permanent enchant, its gems and its bonus ids -- enough to
    answer "which trinket", "which enchant", "who is wearing what" later
    without going back to the API, which would cost the whole season again.

    Slot is the array position, which is how Warcraft Logs conveys it; entries
    are kept positionally (empty slots become None) so the index stays
    meaningful.
    """
    if not isinstance(ci, dict):
        return None
    gear = ci.get("gear")
    if not isinstance(gear, list) or not gear:
        return None
    out: list[dict | None] = []
    for item in gear:
        if not isinstance(item, dict) or not item.get("id"):
            out.append(None)
            continue
        rec = {"id": item.get("id")}
        for src, dst in (("itemLevel", "ilvl"), ("setID", "set"),
                         ("permanentEnchant", "ench")):
            v = item.get(src)
            if v not in (None, 0, "", "0"):
                rec[dst] = v
        for src, dst in (("gems", "gems"), ("bonusIDs", "bonus")):
            v = item.get(src)
            if isinstance(v, list) and v:
                rec[dst] = v
        out.append(rec)
    return out


def compact_talents(ci: dict | None) -> dict | None:
    """Talent selections and the loadout code, when the report carries them."""
    if not isinstance(ci, dict):
        return None
    out: dict = {}
    tree = ci.get("talentTree")
    if isinstance(tree, list) and tree:
        # each node is {id, name, icon, guid?, ...}; id + rank is the selection
        out["tree"] = [{"id": n.get("id"), "rank": n.get("rank")}
                       for n in tree if isinstance(n, dict) and n.get("id")]
    for key in ("talentImportString", "specID", "heroTalentTreeID"):
        v = ci.get(key)
        if v not in (None, "", 0):
            out[key] = v
    stats = ci.get("stats")
    if isinstance(stats, dict) and stats:
        # secondary stats as rated at the pull: crit/haste/mastery/vers
        out["stats"] = {k: (v.get("min") if isinstance(v, dict) else v)
                        for k, v in stats.items()}
    return out or None


# A flask shows up in combatantInfo as one of the auras active at the pull.
# Matched by name rather than a hard-coded spell-id table, which would need
# editing every patch; WCL translates ability names to English by default.
FLASK_AURA = re.compile(r"^(Flask|Phial) of ")


def compact_flask(ci: dict | None) -> dict | None:
    """The flask active at the pull, read off a combatant's aura list.

    Three-way result, same contract as gear_sets(): None when the input
    shows no aura list at all (unknown); {} when auras are visible and none
    of them is a flask (a real "no flask"); else {"id": spell id, "name":
    aura name} for the first flask aura found -- flasks are mutually
    exclusive in game, so there is at most one.

    The flask FEATURE was removed (fleet/feature_specframe.md): production
    proved the Summary table's combatantInfo carries no auras, and the
    owner then dropped the paid CombatantInfo-events fetch that filled the
    gap. This parser and the journal's "flask" field stay -- reading the
    summary yields None everywhere at zero cost, nothing downstream consumes
    the field, and re-enabling collection later is one events sub-query in
    batch_query (see git history at 82fb19e) plus a regear backfill.
    """
    if not isinstance(ci, dict):
        return None
    auras = ci.get("auras")
    if not isinstance(auras, list) or not auras:
        return None
    for a in auras:
        if not isinstance(a, dict):
            continue
        name = a.get("name")
        if isinstance(name, str) and FLASK_AURA.match(name):
            return {"id": a.get("ability"), "name": name}
    return {}


def gear_sets(ci: dict | None) -> dict[str, int] | None:
    """Pieces equipped from every item set, as {set id: count}.

    Deliberately does not care which slots tier pieces occupy. Slot indices in
    combatantInfo.gear vary by game version and getting them wrong fails
    silently, whereas set membership is carried on the item itself: the only
    equipped items with a setID are set items.

    Every set is counted, not just the largest. Keeping only the dominant one
    hid a real case: a player wearing last season's four-piece and this
    season's two-piece reported as last season's set, and their current
    two-piece vanished into the no-set bucket.

    Returns None when the report carries no gear at all -- Warcraft Logs omits
    combatantInfo for some uploads -- which is different from a player who
    simply wears no set pieces, and the two must not be conflated: one is
    unknown, the other is a real zero. That case returns an empty dict.
    """
    if not isinstance(ci, dict):
        return None
    gear = ci.get("gear")
    if not isinstance(gear, list) or not gear:
        return None
    counts: Counter = Counter()
    for item in gear:
        if not isinstance(item, dict):
            continue
        sid = item.get("setID")
        # 0 and None both mean "not part of a set"; ids arrive as int or str
        if sid in (None, 0, "0", ""):
            continue
        counts[str(sid)] += 1
    return dict(counts)


def pack_sets(counts: dict[str, int] | None) -> str | None:
    """{'1729': 4, '1600': 2} -> '1729:4|1600:2'. None stays None.

    Packed into one CSV column so it rides the committed export, which is what
    the site is rebuilt from; the full gear journal is bulkier and cache-only.

    A player with visible gear and NO set items packs to "none", not "" --
    pandas writes an empty string as an empty CSV field and reads it back as
    NaN, identical to the no-gear case, so "" silently turned every real zero
    into "unknown" on any rebuild that lacked the journal. The sentinel is the
    whole fix: it survives the round trip.
    """
    if counts is None:
        return None
    if not counts:
        return "none"
    return "|".join(f"{k}:{v}" for k, v in sorted(counts.items()))


def _bundle_columns(d: dict | None) -> dict:
    """The nine bundle columns for one player row: None across the board
    when the bundle was not fetched, the kicks_by / dispels_by dicts packed
    as strings so the journal row and the CSV carry the same value."""
    if not d:
        return {c: None for c in ex.BUNDLE_COLUMNS}
    out = {c: d.get(c) for c in ex.BUNDLE_COLUMNS}
    out["kicks_by"] = ex.pack_by(d.get("kicks_by"))
    out["dispels_by"] = ex.pack_by(d.get("dispels_by"))
    return out


def _spec_of(p: dict) -> str:
    """A playerDetails entry's spec: specs[0], else the icon's suffix, else ''."""
    specs = p.get("specs") or []
    icon = p.get("icon") or ""
    return specs[0] if specs else (icon.split("-", 1)[1] if "-" in icon else "")


# What the Folio sub-queries brought this run of the collector, for the
# fetch.folio.* health lines. Filled where journal rows are made (one thread).
FOLIO_TALLY: Counter = Counter()
# ...and what the summary stage decided: paused, runs marked for the Folio,
# runs sent without it because the hour could not afford the queue with it,
# marked batches that came back with nothing, and whether the stage stopped
# asking (with why).
FOLIO_RUN = {"paused": None, "asked": 0, "held": 0, "lost": 0, "answered": 0, "unsent": 0, "hot": 0,
             "tripped": 0, "why": ""}
_FOLIO_LOCK = threading.Lock()      # "unsent" and "hot" are the two counts a worker thread writes


def folio_report() -> None:
    """Print and publish the fetch.folio.* lines from the two tallies above.

    Called at the end of the summary stage AND by main() after it, because a
    quota stop (QuotaDeadline out of a worker) leaves fetch_summaries before
    its last lines: the runs under pressure are the ones whose story is
    needed. Writing twice is harmless, write_outputs keeps the last value."""
    t, r = FOLIO_TALLY, dict(FOLIO_RUN)
    if r["paused"] is None:             # the summary stage never ran (a quota stop in the sweep): say what the switch says
        r["paused"] = int(folio.paused())
    r["asked"] -= r["unsent"]           # marked, then sent plain because the stage had stopped asking meanwhile
    print(f"[folio] {r['asked']:,} runs asked for their Omnium Folio "
          f"({r['held']:,} sent without it, the hour could not afford the queue with it; "
          f"{r['lost']:,} marked batches lost"
          + (f"; STOPPED ASKING: {r['why']}" if r["tripped"] else "") + "); "
          f"{t['runs']:,} of {t['runs_parsed']:,} parsed runs brought it "
          f"(events {t['events']:,}, table {t['table']:,}, page cut {t['cut']:,}, unreadable {t['errors']:,}); "
          f"{t['players']:,} player records carry it, {t['players_stat']:,} show a stat rune; "
          f"{t['rows']:,} event rows, {t['stray']:,} from no party member", flush=True)
    write_outputs(**{"folio.paused": int(r["paused"]),
                     "folio.asked": r["asked"],
                     "folio.held": r["held"],
                     "folio.lost_batches": r["lost"],
                     "folio.answered": r["answered"],
                     "folio.unsent": r["unsent"],
                     "folio.tripped": int(r["tripped"]),
                     "folio.runs": t["runs"],
                     "folio.runs_parsed": t["runs_parsed"],
                     "folio.events": t["events"],
                     "folio.table": t["table"],
                     "folio.cut": t["cut"],
                     "folio.errors": t["errors"],
                     "folio.players": t["players"],
                     "folio.players_stat": t["players_stat"],
                     "folio.rows": t["rows"],
                     "folio.stray": t["stray"]})


def parse_summary(fight: dict, table: dict, hero: HeroResolver,
                  bundle: dict | None = None,
                  run_out: dict | None = None,
                  folio_node: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Player rows (+ gear rows) from one run's Summary table.

    `bundle` is the report node when the execution bundle was requested
    (the five extra tables under their aliases, see execution.parse_tables);
    the rows then carry exec = 1 and the nine bundle columns -- `stops`
    counted against the spec's kick in the lists main() loaded (_lists()).
    Every row written since the bundle landed carries the Summary-derived
    pots / hs / deaths_chain regardless. `run_out`, when given, is filled
    with the run-level record for the runs journal (exec flag, per-spell
    sums, each None when its table was not fetched).

    `folio_node` is the report node when the run was asked for its Omnium
    Folio (scripts/folio.py). What came back rides on each player's gear
    record under "folio": raw counts, by the player's actor id. A record
    without the key was not asked, or neither sub-query came back.
    """
    data = table.get("data") if isinstance(table, dict) else None
    if not isinstance(data, dict):
        raise ValueError("no summary data")
    details = data.get("playerDetails")
    if not isinstance(details, dict):
        raise ValueError("no playerDetails")

    total_time_ms = data.get("totalTime") or fight.get("rank_duration_ms") or 0
    if total_time_ms <= 0:
        raise ValueError("no usable duration")
    seconds = total_time_ms / 1000.0

    damage = {d.get("id"): d.get("total", 0)
              for d in data.get("damageDone") or [] if isinstance(d, dict)}
    deaths = Counter(e.get("id")
                     for e in data.get("deathEvents") or [] if isinstance(e, dict))

    if not damage:
        # the dashboard measures damage and nothing else, so a summary table
        # without a damageDone section has nothing we can use
        raise ValueError("no damage data")

    # the execution bundle (scripts/execution.py): party actor ids first,
    # then the per-player tables (None for every player when a table did not
    # come back) and the death chain off the Summary's own deathEvents
    party = [p for rk in ("tanks", "healers", "dps")
             for p in details.get(rk) or [] if isinstance(p, dict)]
    party_ids = [p.get("id") for p in party]
    chain = ex.deaths_chain(data.get("deathEvents"), party_ids)
    per_exec: dict = {}
    int_spells: dict = {}
    dispel_spells: dict = {}
    present: dict = {}
    exec_flag = 0
    if bundle:
        # the player's kick by spec (lists.json), so the Interrupts table's
        # per-ability breakdown splits into kicks and stops
        lists = _lists()
        kicks = {p.get("id"): ex.kick_names(lists, ex.spec_key(p.get("type"), _spec_of(p)))
                 for p in party}
        per_exec, int_spells, dispel_spells, present = ex.parse_tables(
            bundle, party_ids, ex.pet_owners(bundle), kicks=kicks)
        # requested but nothing came back (every alias errored): not fetched
        exec_flag = int(any(present.values()))
    if run_out is not None:
        # a spell table rides only when its table came back: the lean
        # bundle has no Casts/Healing and a table that errored is not {}
        run_out.update({
            "report_code": fight["code"], "fight_id": fight["fid"],
            "started_at": fight.get("start_time"),
            "dungeon": fight["dungeon"], "key_level": fight["key_level"],
            "exec": bool(exec_flag),
            "int_spells": int_spells if exec_flag and present.get("interrupts") else None,
            "dispel_spells": dispel_spells if exec_flag and present.get("dispels") else None,
        })

    fol: dict = {}
    if folio_node is not None:
        FOLIO_TALLY["runs_parsed"] += 1
        try:
            fol, facts = folio.parse(folio_node, party_ids)
            if not isinstance(fol, dict):
                raise TypeError("the Folio parser returned no dict")
        except Exception as e:      # noqa: BLE001 -- on purpose, see below
            # The caller turns an exception out of here into a permanent FAILED
            # marker (the 2026-08-27 outage). The Folio is an extra: whatever is
            # wrong with its answer, the run is journaled without it.
            fol, facts = {}, None
            FOLIO_TALLY["errors"] += 1
            if FOLIO_TALLY["errors"] <= 3:
                print(f"[folio] {fight.get('code')}:{fight.get('fid')}: the Folio answer could not be "
                      f"read ({type(e).__name__}: {e}); the run is journaled without it", flush=True)
        if facts is not None:
            FOLIO_TALLY["runs"] += int(bool(fol))
            for k in ("events", "table", "cut", "rows", "stray"):
                FOLIO_TALLY[k] += facts[k]

    rows: list[dict] = []
    gear_rows: list[dict] = []
    for role_key, role in (("tanks", "Tank"), ("healers", "Healer"), ("dps", "DPS")):
        for p in details.get(role_key) or []:
            ci = p.get("combatantInfo")
            tree = ci.get("talentTree") if isinstance(ci, dict) else None
            set_counts = gear_sets(ci)
            spec = _spec_of(p)
            # after spec is resolved -- the gear record carries it
            gear = compact_gear(ci)
            talents = compact_talents(ci)
            frec = fol.get(p.get("id"))
            # a player whose report carried no combatantInfo (about 3% of rows)
            # has neither gear nor talents and had no record; with a Folio
            # record they get one, so their runes are not dropped in silence
            if gear is not None or talents is not None or frec is not None:
                gear_rows.append({
                    "report_code": fight["code"], "fight_id": fight["fid"],
                    "character": p.get("name"), "server": p.get("server"),
                    "class": p.get("type"), "spec": spec,
                    # the report-local actor id (2026-09-08): any later
                    # per-player query against this fight -- the trinket
                    # proc collector's buff bands and casts -- needs it, and
                    # resolving it afterwards costs a masterData request per
                    # report. Records written before this date lack it.
                    "actor": p.get("id"),
                    "gear": gear, "talents": talents,
                    "flask": compact_flask(ci),
                })
                if frec is not None:
                    # last key of the record, and absent when not asked, so
                    # every record written before 2026-12-05 keeps its shape
                    gear_rows[-1]["folio"] = frec
                    FOLIO_TALLY["players"] += 1
                    FOLIO_TALLY["players_stat"] += int(folio.stat_rune(frec) is not None)
            rows.append({
                "character": p.get("name"),
                "server": p.get("server"),
                "region": p.get("region") or fight["region"],
                "class": p.get("type"),
                "spec": spec,
                "hero_talent": hero.resolve(tree),
                "role": role,
                "dungeon": fight["dungeon"],
                "key_level": fight["key_level"],
                "duration_s": round(seconds, 1),
                "damage_done": damage.get(p.get("id"), 0),
                "dps": round(damage.get(p.get("id"), 0) / seconds, 1),
                "deaths": int(deaths.get(p.get("id"), 0)),
                "item_level": p.get("maxItemLevel"),
                # None when the report carried no gear; "none" when gear was
                # present and no set pieces were worn -- the build keeps those
                # distinct, see gear_sets()
                "set_counts": pack_sets(set_counts),
                "score": fight["score"],
                "medal": fight["medal"],
                "affixes": "|".join(str(a) for a in fight["affixes"]),
                "report_code": fight["code"],
                "fight_id": fight["fid"],
                "started_at": fight["start_time"],
                # the keystone clock as the leaderboard entry carried it, kept
                # on the row itself (2026-09-08, fleet BR-1/F1-export: 21% of
                # fights had lost it because the map was only rebuilt from a
                # journal that --resweep wipes and a file committed once a day)
                "keystone_s": (round(fight["rank_duration_ms"] / 1000, 1)
                               if fight.get("rank_duration_ms") else None),
                # the execution bundle's columns, appended AFTER every column
                # the CSV already had so the export's column order is
                # unchanged (rows written before this lack the keys)
                "exec": exec_flag,
                **ex.summary_player_fields(p),
                "deaths_chain": chain.get(p.get("id")),
                **_bundle_columns(per_exec.get(p.get("id")) if exec_flag else None),
            })
    if not rows:
        raise ValueError("no players parsed")
    return rows, gear_rows


_tls = threading.local()


def parse_node(fight: dict, node: dict, hero: HeroResolver,
               run_out: dict | None = None) -> tuple[list[dict], list[dict]]:
    """The summary stage's ONLY way into parse_summary.

    A node carrying any of the bundle's table aliases is a bundled run: the
    node itself is handed down as the bundle (execution.parse_tables reads
    the aliases it knows and treats a missing one as "not fetched").

    This seam exists because of a five-day outage. The flask removal (8c89701,
    2026-08-27) took the CombatantInfo-events argument off parse_summary but
    left the call inside fetch_summaries passing it, so every summary fetched
    after 07:27 UTC that day raised TypeError -- which the caller catches
    alongside genuine bad-report errors and records as a PERMANENT failure.
    ~57,000 runs were paid for, discarded and marked done; the site froze on
    Aug 27 while every run reported success. The test suite passed throughout
    because it called parse_summary directly, never through the caller. The
    suite now goes through this function with a node of the exact shape the
    batch query returns, so the caller's arity is under test.
    """
    bundle = node if any(k in node for k in ex.BUNDLE_TABLES) else None
    return parse_summary(fight, node["table"], hero, bundle=bundle, run_out=run_out,
                         folio_node=node if folio.asked(node) else None)


# A parse exception that fires on EVERY report is a code bug, not a bad
# report, and marking each one FAILED forever is how a bug becomes silent data
# loss. Above this share of exceptions among parsed reports (once at least
# SYSTEMIC_MIN have been attempted) the run finishes its export, prints a
# workflow error and exits non-zero, so the chain stops and the failure is red
# on the Actions page instead of green for a week.
SYSTEMIC_SHARE = 0.5
SYSTEMIC_MIN = 20
# The bug above wrote this text after every key. release_failed() strips these
# markers on the next start so the runs are fetched again; anything no longer
# on a leaderboard is gone, which is the real cost of the outage.
POISON_RE = re.compile(r"parse_summary\(\) takes \d+ positional arguments?")


def release_failed(path: pathlib.Path, pattern: re.Pattern,
                   started: dict | None = None,
                   cutoff_ms: float | None = None) -> int:
    """Drop FAILED markers whose message matches, so those keys refetch.

    Rewrites the done journal in place. OK markers and non-matching failures
    are untouched, so a genuinely unreadable report stays skipped. Idempotent:
    a second pass finds nothing. Returns the number released; the number HELD
    is on release_failed.held.

    Retention: with `started` ({key: start ms}) and `cutoff_ms`, a matching
    marker is HELD -- kept, not released -- when its run is dated before the
    window or is not in the window's snapshot at all: releasing it could not
    lead to a fetch (the window refuses the key) and dropping it would make
    the key count as backlog forever.
    """
    release_failed.held = 0
    if not path.exists():
        return 0
    kept, released, held = [], 0, 0
    now_ms = time.time() * 1000
    with path.open() as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if (len(parts) >= 3 and parts[1] == "FAILED"
                    and pattern.search(parts[2])):
                if cutoff_ms is not None:
                    st = (started or {}).get(parts[0])
                    if st is None or not in_window(st, cutoff_ms, now_ms):
                        held += 1
                        kept.append(line if line.endswith("\n") else line + "\n")
                        continue
                released += 1
                continue
            kept.append(line if line.endswith("\n") else line + "\n")
    release_failed.held = held
    if released:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w") as out:
            out.writelines(kept)
        tmp.replace(path)
    return released


release_failed.held = 0


def order_pending(pending: list[dict]) -> list[dict]:
    """NEWEST RUN FIRST, and nothing else decides the order.

    The owner's priority, stated plainly: "prioritize getting new runs first."
    A run that ends at the budget ceiling must have spent it on the most
    recent play, because "this reset" is the period the dashboard opens on
    and the one question asked every day is whether the meta is moving now.

    History of this line, so it is not re-litigated: it was a shuffle (a
    partial fetch stayed balanced across dungeons and brackets, fine for a
    half-hour backlog, wrong for a backlog of days), then newest-first but
    with region-tagged entries ahead of untagged ones -- and untagged is ~90%
    of the pool, so a week-old tagged run still beat this morning's untagged
    one. The tag says nothing about the data: the region is learned from the
    report either way. Ties break on the key so the order is deterministic.
    """
    return sorted(pending,
                  key=lambda f: (-(f.get("start_time") or 0),
                                 f"{f.get('code')}:{f.get('fid')}"))


def backlog_size(regions: set[str] | None) -> int:
    """Discovered, deduped runs still waiting for a summary."""
    fights = merge_ledger(load_fights(regions), regions)
    done = load_done()
    load_done.cache = done
    return sum(1 for k in dedupe_fights(fights) if k not in done)


_OUTPUTS: dict = {}          # everything write_outputs() was handed this run


def write_outputs(**kv) -> None:
    """Hand facts to the workflow (GITHUB_OUTPUT), and print them regardless.

    The chain decides from these whether the next run keeps draining at full
    budget or drops back to the standing cadence, and when the quota window
    it should wait for opens.

    Calls ACCUMULATE: export() writes its own clock and memory lines before
    main() writes the backlog, and the health file must carry both, so every
    call rewrites the file with everything handed over so far. A key with a
    dot (export.wall_s) is a health line; it reaches GITHUB_OUTPUT with the
    dot as an underscore, since a step output name cannot carry one.
    """
    for k, v in kv.items():
        print(f"[output] {k}={v}", flush=True)
    _OUTPUTS.update(kv)
    # Also persist them: the build step folds this file into the published
    # site/build_health.txt, which is the only place a completed run's fetch
    # story can be read without the Actions log API (which returns tails).
    try:
        PROCESSED.mkdir(parents=True, exist_ok=True)
        with (PROCESSED / "fetch_health.txt").open("w") as fh:
            fh.write(f"fetched_at={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n")
            for k, v in _OUTPUTS.items():
                fh.write(f"{k}={v}\n")
    except OSError:
        pass
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a") as fh:
        for k, v in kv.items():
            fh.write(f"{k.replace('.', '_')}={v}\n")


def _worker_client() -> WCLClient:
    if not hasattr(_tls, "client"):
        _tls.client = WCLClient(verbose=True)
    return _tls.client


def _lists() -> dict:
    """The lists document main() loaded, or the fallback copy when a caller
    (a test, --stage export) never went through main()."""
    global LISTS
    if LISTS is None:
        LISTS = ex.load_lists(fetch=False)
    return LISTS


def batch_query(batch: list[dict], lists: dict | None = None) -> str:
    """The aliased GraphQL request for one batch of runs.

    Per run: the Summary table alone -- damage, deaths, gear, talents -- or,
    for a run the quota gate admitted (fight["_bundle"], set by the summary
    stage just before the batch is submitted), the six-table execution
    bundle (execution.bundle_subquery): Summary + Interrupts + Dispels +
    DamageTaken filtered to the dungeon's avoidable list + Casts filtered to
    the roster's kit + Healing, all under the same alias; with
    fight["_lean"] (the backfill) the Summary + Interrupts + Dispels alone.
    The Summary keeps its alias `table` either way, so the caller reads one
    node shape.

    The flask feature briefly added a CombatantInfo-events sub-query here (the
    only place aura lists appear, ~1 pt/run more); the owner removed it, so
    re-enabling flask collection means restoring that sub-query -- see git
    history at 82fb19e -- not touching anything else.

    A run the summary stage marked fight["_folio"] carries the Omnium
    Folio's two sub-queries under the same alias, after everything else
    (scripts/folio.py: one events page and one damage table). A run without
    the mark is asked exactly as before.
    """
    lists = lists if lists is not None else _lists()
    parts = []
    for i, f in enumerate(batch):
        extra = folio.subquery(f["fid"]) if f.get("_folio") else ""
        if f.get("_bundle"):
            parts.append(ex.bundle_subquery(
                f"a{i}", f["code"], f["fid"],
                ex.avoidable_ids(lists, f.get("dungeon")),
                ex.kit_ids(lists, f.get("specs") or []),
                lean=bool(f.get("_lean")), extra=extra))
        else:
            parts.append(
                f'a{i}: report(code: "{f["code"]}") '
                f'{{ table(fightIDs: [{f["fid"]}], dataType: Summary)'
                + (f" {extra}" if extra else "") + " }"
            )
    return "{ reportData { " + " ".join(parts) + " } }"


SUMMARY_EST_COST = 2.6      # per Summary-only run (measured 1.47 cold; 1.8x conservative)


def batch_est_cost(batch: list[dict]) -> float:
    """What the governor reserves for one request: the bundle's measured
    cold cost for gated runs, the standing estimate for the rest, and the
    Folio's on top for the runs asked for it."""
    return sum(((ex.EST_COST_BUNDLE_LEAN if f.get("_lean") else ex.EST_COST_BUNDLE)
                if f.get("_bundle") else SUMMARY_EST_COST)
               + (folio.EST_COST if f.get("_folio") else 0.0)
               for f in batch)


def _fetch_batch(batch: list[dict]):
    """Worker: fetch one aliased batch of Summary tables (+ bundles).

    Returns (batch, reportData|None, alias->error map, points).  reportData
    None means the whole request failed after retries -> requeue, don't
    journal anything.
    """
    client = _worker_client()
    # The stage stopped asking for the Folio after this batch was marked and
    # before a worker picked it up: send it plain. (The marks are this
    # batch's own dicts; the stage reads them only once the batch is back.)
    # The workers know before the stage does: "hot" counts marked requests
    # that failed in a row as the workers saw them, so when a whole wave
    # fails together the batches queued behind it are not sent into the same
    # wall while the stage is still reading the first results.
    if (FOLIO_RUN["tripped"] or FOLIO_RUN["hot"] >= folio.LOST_TRIP) and any(f.get("_folio") for f in batch):
        n = 0
        for f in batch:
            n += int(bool(f.get("_folio")))
            f["_folio"] = False
        with _FOLIO_LOCK:
            FOLIO_RUN["unsent"] += n
    # a request that carries the Folio may not be re-sent for ever on a
    # transport failure: it comes back, and the retry round asks it plain
    bounded = folio.TRANSPORT_TRIES if any(f.get("_folio") for f in batch) else None
    try:
        data = client.query(batch_query(batch), est_cost=batch_est_cost(batch),
                            fail_after=bounded)
    except RuntimeError as e:
        print(f"[summaries] batch failed, will requeue: {e}", flush=True)
        if bounded:
            with _FOLIO_LOCK:
                FOLIO_RUN["hot"] += 1
        return batch, None, {}, client.spent
    if bounded:
        FOLIO_RUN["hot"] = 0
    return (batch, data.get("reportData") or {},
            alias_error_map(data.get("_errors")), client.spent)


def regear_candidates(fights: dict, done: set[str], min_key: int,
                      days: float) -> set[str]:
    """Runs already fetched that should be fetched again to pick up gear.

    Gear was not captured before this existed, so every historical parse has
    no set information. Rather than refetch the whole season, this narrows to
    the slice worth the points -- high keys, recent -- and forgets only those
    from the done-set so the normal summary stage refetches them.
    """
    if not fights:
        return set()
    newest = max((f.get("start_time") or 0) for f in fights.values())
    cutoff = newest - days * 86400 * 1000          # start_time is epoch ms
    if load_fights.cut_ms is not None:             # never re-open past the window
        cutoff = max(cutoff, load_fights.cut_ms)
    out = set()
    for k, f in fights.items():
        if k not in done:
            continue                               # not fetched yet anyway
        if (f.get("key_level") or 0) < min_key:
            continue
        if (f.get("start_time") or 0) < cutoff:
            continue
        out.add(k)
    return out


def fetch_summaries(regions: set[str] | None, limit: int | None = None,
                    regear: tuple[int, float] | None = None,
                    release: re.Pattern | None = POISON_RE,
                    fresh_hours: float | None = None) -> None:
    """Fetch summaries for discovered runs not yet journaled, newest first.

    fresh_hours restricts the run to the FRESH slice -- pending runs that
    started within the last N hours -- and leaves everything older for a
    backfill run. This is how a backlog is drained without starving the
    present: the workflow alternates fresh (full budget, small, deploys in
    minutes) with backfill (capped budget, the rest), so the newest play is
    on the site every cycle no matter how deep the backlog is. Owner's
    priority: "minimize the time to seeing fresh runs -- now and over the day."
    """
    fights = merge_ledger(load_fights(regions), regions)
    print(f"[ledger] {merge_ledger.added:,} newly listed runs appended; "
          f"{merge_ledger.ledger_only:,} runs are listed by the ledger only "
          f"(no board lists them now; most are long fetched)", flush=True)
    write_outputs(**{"sweep.ledger_new": merge_ledger.added,
                     "sweep.ledger_only": merge_ledger.ledger_only})
    if release is not None:
        n_rel = release_failed(SUMMARIES_DONE, release,
                               started={k: f.get("start_time") for k, f in fights.items()},
                               cutoff_ms=load_fights.cut_ms)
        if n_rel or release_failed.held:
            print(f"[summaries] released {n_rel:,} FAILED markers matching "
                  f"/{release.pattern}/ -- those runs will be fetched again "
                  f"where a leaderboard still lists them"
                  + (f"; {release_failed.held:,} held: their runs are outside "
                     f"the {RETENTION_DISK_DAYS}-day window and will not be refetched"
                     if release_failed.held else ""), flush=True)
    done = load_done()
    if regear:
        min_key, days = regear
        again = regear_candidates(fights, done, min_key, days)
        done = done - again
        print(f"[regear] {len(again):,} already-fetched runs at +{min_key} or "
              f"higher from the last {days:g} days will be refetched for gear "
              f"(~{len(again) * 1.35:,.0f} points)", flush=True)
    load_done.cache = done          # lets _pick() prefer an already-fetched copy
    raw_n = len(fights)
    fights = dedupe_fights(fights)
    if raw_n != len(fights):
        print(f"[summaries] {raw_n} uploads -> {len(fights)} distinct runs "
              f"({dedupe_fights.dropped} re-uploads skipped before fetching, "
              f"{100 * dedupe_fights.dropped / raw_n:.0f}% of the spend saved)",
              flush=True)
    pending = order_pending([f for k, f in fights.items() if k not in done])
    # every listed run of the window, one per distinct run: what the Folio's
    # backfill selects from once this stage is over (scripts/folio_backfill.py)
    fetch_summaries.fights = fights
    # the backlog as the workflow should see it (2026-09-09: the keystone
    # throttle keyed on ledger_only, which counts fetched runs too and never
    # falls -- 48k that morning against 316 actually pending)
    pending_total = len(pending)
    ledger_pending = sum(1 for k in merge_ledger.only_keys if k not in done)
    print(f"[ledger] {ledger_pending:,} of the ledger-only runs still to fetch",
          flush=True)
    write_outputs(**{"sweep.ledger_pending": ledger_pending,
                     "summaries.pending": pending_total})
    # RETENTION facts for build_health.txt (the build folds fetch_health into
    # it and into the payload's retention.disk; the page printed them until
    # 2026-11-26): what the window refused
    # this run and where it sits. Anchored to the data like the builder.
    print(f"[retention] fetch window: {RETENTION_DISK_DAYS} days back from "
          f"{_iso(load_fights.anchor_ms)} -> cut {_iso(load_fights.cut_ms)}; "
          f"{load_fights.out_of_window:,} listed runs older than that are never "
          f"fetched; {merge_ledger.dropped_old:,} ledger rows left the work set; "
          f"{load_fights.undated + merge_ledger.undated_kept:,} undated kept"
          + (f", {load_fights.implausible:,} implausibly dated kept"
             if load_fights.implausible else ""), flush=True)
    write_outputs(**{"retention.disk_days": RETENTION_DISK_DAYS,
                     "retention.fetch_anchor": _iso(load_fights.anchor_ms),
                     "retention.fetch_cut": _iso(load_fights.cut_ms),
                     "retention.fetch_refused": load_fights.out_of_window,
                     "retention.ledger_refused": merge_ledger.dropped_old,
                     "retention.fetch_undated_kept": load_fights.undated + merge_ledger.undated_kept,
                     "retention.fetch_implausible_kept": load_fights.implausible})
    if fresh_hours is not None:
        cutoff_ms = (time.time() - fresh_hours * 3600) * 1000
        older = sum(1 for f in pending if (f.get("start_time") or 0) < cutoff_ms)
        pending = [f for f in pending if (f.get("start_time") or 0) >= cutoff_ms]
        print(f"[summaries] fresh slice: runs started in the last {fresh_hours:g}h "
              f"only -- {len(pending)} to fetch, {older} older left for a "
              f"backfill run", flush=True)
    known = [f for f in pending if f["region"]]
    unknown = [f for f in pending if not f["region"]]
    if limit:
        pending = pending[:limit]
    print(f"[summaries] {len(fights)} public runs discovered "
          f"({load_fights.anon_skipped} anonymous entries skipped), "
          f"{len(done)} already fetched, {len(pending)} to go "
          f"({len(known)} region-tagged, {len(unknown)} untagged)", flush=True)
    # Coverage facts for the page (2026-09-08, owner: "I don't want data hidden
    # from me"): what the leaderboards listed this sweep and what they could
    # not give us. Anonymous entries carry no report code and can never be
    # fetched; they are a property of WCL's privacy settings, not of this
    # collector, and the reader must be able to see their share.
    if SWEEP_DEPTH != "shallow":
        persist_sweep_stats({"sweep.public_runs": len(fights),
                             "sweep.anonymous_entries": load_fights.anon_skipped})
    write_outputs(**{k: v for k, v in persist_sweep_stats().items()
                     if k in ("sweep.public_runs", "sweep.anonymous_entries")})

    PROCESSED.mkdir(parents=True, exist_ok=True)
    _repair_tail(SUMMARIES_DONE)
    _repair_tail(PLAYERS_FILE)
    _repair_tail(GEAR_FILE)
    _repair_tail(RUNS_FILE)
    done_fh = SUMMARIES_DONE.open("a")
    rows_fh = PLAYERS_FILE.open("a")
    gear_fh = GEAR_FILE.open("a")
    runs_fh = RUNS_FILE.open("a")
    # The execution bundle's quota gate (scripts/execution.py, design doc
    # §4): recounted from the players journal now, consulted per batch AS IT
    # IS SUBMITTED -- so a cell that fills mid-run closes for the batches
    # behind it -- updated as rows are written, saved with the checkpoints.
    # Lists come from main() (fetched, else cached, else vendored).
    t_gate = time.time()
    gate = ex.BundleGate(EXEC_GATE_FILE, admit_all=bool(BACKFILL))
    gate_rows = gate.rebuild(PLAYERS_FILE)
    gate.save()
    print(f"[exec] quota gate: {gate_rows:,} bundled rows in the trailing "
          f"{gate.days} days across {len(gate.cells):,} cells "
          f"({gate.cells_full():,} at the quota of {gate.quota}); "
          f"recounted in {time.time() - t_gate:.1f}s; lists "
          f"{_lists().get('version', '?')} ({_lists().get('_source', '?')})",
          flush=True)
    if gate.paused:
        print("[exec] bundle PAUSED (data/bundle.paused present or EXEC_BUNDLE=off): "
              "no run gets the bundle this run; the sweep goes on without it",
              flush=True)
    elif gate.admit_all:
        print("[exec] BACKFILL MODE: every newly swept run with a roster gets the "
              "bundle; the quota is not consulted", flush=True)
    n_bundle = 0             # runs sent with the bundle this run
    n_exec_rows = 0          # bundled player rows journaled this run
    # The Omnium Folio (scripts/folio.py): two more sub-queries per run,
    # about 3.3 points. What keeps it from costing the sweep anything is
    # listed in that module's docstring; all of it is in this function.
    folio_paused = folio.paused()
    FOLIO_TALLY.clear()
    FOLIO_RUN.update(paused=int(folio_paused), asked=0, held=0, lost=0, answered=0, unsent=0, hot=0, tripped=0, why="")
    # a run fetched again for its gear already has its Folio, or never will: it is not asked twice for it
    regear_keys = again if regear else set()
    if folio_paused:
        print("[folio] PAUSED (data/folio.paused present or FOLIO=off): no run is "
              "asked for its Omnium Folio this run", flush=True)
    answered = 0             # runs of the current round whose batch has come back
    folio_proved = False     # a marked batch has come back with the Folio's events
    folio_wait = False       # a probe is out: nothing more is submitted until it is back
    probe = None             # that batch
    folio_lost_row = 0       # marked batches in a row that brought none of the events

    def folio_trip(why: str) -> None:
        """Stop asking for the rest of the stage, and say so where it is read."""
        if FOLIO_RUN["tripped"]:
            return
        FOLIO_RUN["tripped"], FOLIO_RUN["why"] = 1, why
        print(f"::warning::the Omnium Folio is not being collected this run: {why}. "
              f"Runs go on without it; they are not asked for it again. "
              f"See fetch.folio.* in build_health.txt", flush=True)

    def gated(b: list[dict]) -> list[dict]:
        """Decide the bundle and the Folio per run the moment the batch is submitted."""
        nonlocal n_bundle
        for f in b:
            f["_bundle"] = gate.admits(f.get("specs"), f.get("dungeon"),
                                       f.get("key_level"))
            n_bundle += int(f["_bundle"])
        # First round only: a run that comes back for a retry is asked as it
        # always was, so whatever went wrong, the Folio cannot be why it goes
        # wrong again. And only when the whole queue still fits in the hour
        # with it (folio.affordable), so a backlog hour loses no run to it:
        # every unanswered run is priced as a bundled one while the bundle is
        # on, whatever this batch holds, because the queue behind it may be.
        want = (not folio_paused) and retry_round == 0 and not FOLIO_RUN["tripped"]
        ok = want and folio.affordable(len(pending) - answered,
                                       SUMMARY_EST_COST if gate.paused else ex.EST_COST_BUNDLE,
                                       QUOTA.spent, QUOTA.ceiling, QUOTA.observed)
        for f in b:
            f["_folio"] = ok and f"{f['code']}:{f['fid']}" not in regear_keys
            FOLIO_RUN["asked"] += int(f["_folio"])
        FOLIO_RUN["held"] += len(b) if (want and not ok) else 0
        return b

    n_done, t0 = 0, time.time()
    n_ok = n_perm = n_parse = 0
    retry_round = 0
    while pending and not STOP and retry_round <= 2:
        if retry_round:
            print(f"[summaries] retry round {retry_round}: "
                  f"{len(pending)} transient failures", flush=True)
        batches = [pending[i:i + SUMMARY_BATCH]
                   for i in range(0, len(pending), SUMMARY_BATCH)]
        transient: list[dict] = []
        answered = 0

        # Workers only do HTTP; all journal writes happen on this thread.
        with ThreadPoolExecutor(max_workers=SUMMARY_WORKERS) as pool:
            it = iter(batches)
            futures: set = set()

            def fill() -> None:
                """Keep SUMMARY_WORKERS * 2 batches submitted, as the stage always has.

                THE FOLIO'S PROBE: until a marked batch has come back with
                the Folio's events, a batch marked for it is the last one
                submitted until it is back. If the request is refused, hangs
                or errors, one batch at a time learns it (and is retried
                plain), not twenty-eight; an answer with the events opens the
                rest. Batches already out, and a stage that marks nothing,
                are untouched. The probe is known by what it is, not by its
                marks: a worker may have taken them off (_fetch_batch)."""
                nonlocal folio_wait, probe
                while not STOP and not folio_wait and len(futures) < SUMMARY_WORKERS * 2:
                    nxt = next(it, None)
                    if not nxt:
                        return
                    b = gated(nxt)
                    # read before the batch is handed over: from then on a worker may take the marks off
                    folio_wait = any(f.get("_folio") for f in b) and not folio_proved
                    if folio_wait:
                        probe = b
                    futures.add(pool.submit(_fetch_batch, b))

            folio_wait, probe = False, None
            fill()
            while futures:
                fut = next(as_completed(futures))
                futures.remove(fut)
                batch, rep, errmap, spent = fut.result()
                answered += len(batch)
                marked = sum(1 for f in batch if f.get("_folio"))     # runs of this batch sent with the Folio
                if marked or batch is probe:
                    folio_wait, probe = False, None
                if marked and rep is not None:
                    FOLIO_RUN["answered"] += marked
                events_before = FOLIO_TALLY["events"]
                gone_marked = 0      # marked runs of this batch whose error sits on the report itself
                if rep is None:
                    transient.extend(batch)  # whole request failed
                else:
                    for i, f in enumerate(batch):
                        key = f"{f['code']}:{f['fid']}"
                        node = rep.get(f"a{i}")
                        if not node or not node.get("table"):
                            # only a *permanent* GraphQL error may poison the
                            # journal; anything ambiguous is retried later
                            msg = errmap.get(f"a{i}", "")
                            # a run asked with the Folio is never given up on
                            # in that round: it goes round again without it,
                            # and only that answer may mark it FAILED. Unless
                            # the error sits on the report itself (the path
                            # ends at the alias): no sub-query can cause that.
                            on_report = f"a{i}" in getattr(errmap, "top", ())
                            gone_marked += int(on_report and bool(f.get("_folio")))
                            if msg and PERMANENT_ERROR.search(msg) and (on_report or not f.get("_folio")):
                                done_fh.write(f"{key}\tFAILED\t{msg[:100]}\n")
                                n_perm += 1
                            else:
                                transient.append(f)
                            continue
                        run_rec: dict = {}
                        try:
                            rows, gear_rows = parse_node(
                                f, node, fetch_summaries.hero, run_rec)
                        except (ValueError, KeyError, TypeError,
                                AttributeError) as e:
                            # the exception CLASS is recorded so a systemic
                            # bug is greppable and releasable by pattern
                            done_fh.write(
                                f"{key}\tFAILED\t{type(e).__name__}: {e}\n")
                            n_parse += 1
                            continue
                        for row in rows:
                            rows_fh.write(
                                json.dumps(row, ensure_ascii=False) + "\n")
                        for row in gear_rows:
                            gear_fh.write(
                                json.dumps(row, ensure_ascii=False) + "\n")
                        if run_rec:
                            runs_fh.write(
                                json.dumps(run_rec, ensure_ascii=False) + "\n")
                        n_exec_rows += gate.record_rows(rows)
                        done_fh.write(f"{key}\tOK\n")
                        n_ok += 1
                    # rows must hit disk before their OK markers: a kill
                    # between the flushes then costs a refetch (deduped at
                    # export), never silent row loss. Gear flushes with them
                    # for the same reason -- an OK marker whose gear never
                    # landed would never be refetched.
                    rows_fh.flush()
                    gear_fh.flush()
                    runs_fh.flush()
                    done_fh.flush()
                n_done += 1
                if n_done % 20 == 0:
                    rate = n_done * SUMMARY_BATCH / max(time.time() - t0, 1)
                    left = (len(batches) - n_done) * SUMMARY_BATCH
                    print(f"[summaries] ~{max(left, 0)} left | "
                          f"{rate:.1f} runs/s | "
                          f"{spent:.0f} pts this window", flush=True)
                if n_done % EXPORT_EVERY == 0:
                    export()
                    gate.save()
                # What this marked batch says about the Folio. It is proved
                # only by a run that was journaled with the Folio's events: a
                # lost request, an answer whose nodes are all null, an answer
                # without the events all "brought nothing" and count towards
                # the stop. Until one batch has proved it, marked batches go
                # out one at a time (fill). A run whose error sits on the
                # report itself (deleted, private) says nothing about the
                # Folio either way: it is in neither count, and a batch of
                # nothing but such runs is neither proof nor loss.
                FOLIO_RUN["answered"] -= gone_marked
                if marked - gone_marked > 0:
                    if FOLIO_TALLY["events"] > events_before:
                        folio_proved, folio_lost_row = True, 0
                    else:
                        folio_lost_row += 1
                        FOLIO_RUN["lost"] += 1
                        if folio_lost_row >= folio.LOST_TRIP:
                            folio_trip(f"{folio_lost_row} requests in a row that carried it brought none of its events")
                # The answers are there and the Folio is not in them: stop
                # paying for it. Judged over every marked run that was
                # ANSWERED, so a run that came back without its Summary (and
                # goes round again plain) counts against it as much as one
                # that parsed with the Folio's events missing.
                got, of = FOLIO_TALLY["events"], FOLIO_RUN["answered"]
                if marked and of >= folio.EMPTY_MIN and got < folio.EMPTY_SHARE * of:
                    folio_trip(f"only {got} of {of} runs answered with it carried its events")
                fill()
        pending = transient
        retry_round += 1
    if pending:
        print(f"[summaries] {len(pending)} runs still unfetched "
              f"(transient failures; re-run to retry)", flush=True)
    done_fh.close()
    rows_fh.close()
    gear_fh.close()
    runs_fh.close()
    gate.save()
    # Always printed, even when nothing was attempted, so a healthy run and a
    # silent one can be told apart from the log alone.
    parsed = n_ok + n_parse
    print(f"[summaries] outcome: {n_ok:,} journaled, {n_parse:,} failed to "
          f"parse, {n_perm:,} permanently unavailable", flush=True)
    print(f"[exec] bundle: {n_bundle:,} runs requested with it "
          f"({gate.stats['full']:,} gated out with every cell at quota, "
          f"{gate.stats['no_roster']:,} without a roster), "
          f"{n_exec_rows:,} bundled rows journaled; {gate.cells_full():,} cells "
          f"full, {gate.cells_open():,} filling", flush=True)
    folio_report()
    write_outputs(**{"exec.bundled_runs": n_bundle,
                     "exec.paused": int(gate.paused),
                     "exec.gated_paused": int(gate.stats["paused"]),
                     "exec.gated_full": int(gate.stats["full"]),
                     "exec.gated_no_roster": int(gate.stats["no_roster"]),
                     "exec.rows_journaled": n_exec_rows,
                     "exec.rows_window": gate_rows + n_exec_rows,
                     "exec.cells_full": gate.cells_full(),
                     "exec.cells_open": gate.cells_open(),
                     "exec.quota": gate.quota,
                     "exec.lists_version": _lists().get("version", "?"),
                     "exec.lists_source": _lists().get("_source", "?")})
    # what the next run still has to fetch (parse failures carry a FAILED
    # marker until released, so they leave the pending set too)
    write_outputs(**{"summaries.left":
                     max(0, pending_total - n_ok - n_parse - n_perm)})
    if parsed >= SYSTEMIC_MIN and n_parse / parsed >= SYSTEMIC_SHARE:
        fetch_summaries.systemic = (
            f"{n_parse:,} of {parsed:,} reports failed to parse this run -- "
            f"that is a code or schema fault, not bad reports")
        print(f"::error::{fetch_summaries.systemic}", flush=True)


fetch_summaries.hero = None
fetch_summaries.systemic = None
fetch_summaries.fights = None


# --------------------------------------------------------------------------
# Stage 3: export
# --------------------------------------------------------------------------

def export_gear() -> None:
    """Compress the gear/talent journal for durability outside the cache.

    Written separately from mythic_runs.csv.gz because it is far bulkier and
    grows with every parse; keeping it out of the seed CSV leaves the cold-start
    path small. Deduped on run+character: the last copy that has gear or
    talents wins (the last copy of all when none has), so a refetch supersedes
    what it replaces and a record that carries only the Omnium Folio never
    takes a geared record's place; the Folio rides onto the kept copy.
    """
    if not GEAR_FILE.exists():
        return
    # STREAMED, in two passes, deliberately. This used to read the whole
    # journal into a list of dicts, build a DataFrame from it and then
    # to_dict("records") it back -- three full copies of every gear row, each
    # carrying a nested gear list and a talent blob. At ~340k rows that is
    # several GB of Python objects, and it killed the runner outright: three
    # consecutive runs died with "the runner has received a shutdown signal"
    # immediately after the line printed just before this call, with the
    # collection chain dead behind them because failures do not chain.
    #
    # Pass 1 records, per identity, the index of its LAST line; pass 2 copies
    # those raw lines through. Peak memory is one parsed row plus the index
    # map, and "last copy wins" is preserved exactly, which is what makes
    # --regear-min-key work. Writing the ORIGINAL line is also strictly more
    # faithful than the old path: a field absent from a row stays absent
    # rather than being NaN-filled by the DataFrame and stripped back out.
    def _keyed(path, warn=True):
        """(index, raw line, key) per parsable row; torn lines are skipped."""
        bad = 0
        with path.open() as fh:
            for i, line in enumerate(fh):
                s = line.strip()
                if not s:
                    continue
                try:
                    r = json.loads(s)
                except json.JSONDecodeError:
                    bad += 1
                    continue
                yield (i, line, (r.get("report_code"), r.get("fight_id"),
                                 r.get("character"), r.get("server")), r.get("folio"),
                       r.get("gear") is not None or r.get("talents") is not None)
        if bad and warn:      # pass 1 reports; pass 2 would just repeat it
            print(f"[journal] skipped {bad} corrupt line(s) in {path.name}",
                  flush=True)

    # WHICH COPY OF A RECORD IS KEPT: the last one that has gear or talents,
    # and the last one of all when none has either. Until 2026-12-06 this
    # read "the last copy", which was the same thing while every later copy
    # was a full re-fetch. The Folio's backfill (scripts/folio_backfill.py)
    # appends, after a player's record, one that carries the Folio and
    # nothing else; "the last copy" would have exported that one and dropped
    # the gear.
    # ONE THING RIDES ACROSS COPIES (scripts/folio.py): the Omnium Folio. The
    # Folio of the last copy THAT HAS one is put onto the copy that is kept,
    # whichever side of it that copy lies, because it can never be asked
    # again. And a whole Folio is kept over a later one that is not (a cut
    # page, the table alone): the builder's journal pass has the same rule,
    # so the export and the live journal give the builder the same Folio and
    # the same gear (test_folio.py holds the one against the other).
    # Such records are few beside the journal, so the only lines parsed again
    # in pass 2 are theirs, and the only Folios held in memory are those of a
    # copy that is not the kept one.
    winner: dict = {}                  # key -> index of the line to keep
    bare: set = set()                  # keys whose kept line has neither gear nor talents
    with_folio: dict = {}              # key -> (index of the line whose Folio is kept, that Folio is whole)
    late: dict = {}                    # key -> that Folio, when its line was not the kept one as it was read
    for i, line, key, fo, has in _keyed(GEAR_FILE):
        if has or key not in winner or key in bare:
            winner[key] = i
            (bare.discard if has else bare.add)(key)
        if isinstance(fo, dict):
            w = folio.whole(fo)
            if w or not with_folio.get(key, (0, False))[1]:
                with_folio[key] = (i, w)
                if winner[key] != i:
                    late[key] = fo
                else:
                    late.pop(key, None)
    if not winner:
        return
    keep = set(winner.values())
    held: dict = {}                    # kept line index -> the Folio to put onto it
    carry: dict = {}                   # a source line that precedes its kept line -> that kept line
    for k, (src, _w) in with_folio.items():
        if src == winner[k]:
            continue
        if k in late:
            held[winner[k]] = late[k]
        else:
            carry[src] = winner[k]
    onto = set(carry.values()) | set(held)
    del winner, with_folio, late, bare
    tmp = GEAR_CSV.with_name(GEAR_CSV.name + ".tmp")
    written = carried = 0
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        for i, line, _key, _fo, _has in _keyed(GEAR_FILE, warn=False):
            if i in carry:
                try:
                    held[carry[i]] = json.loads(line).get("folio")
                except ValueError:
                    pass
            if i in keep:
                if i in onto and isinstance(held.get(i), dict):
                    try:
                        rec = json.loads(line)
                        rec["folio"] = held[i]
                        line = json.dumps(rec, ensure_ascii=False)
                        carried += 1
                    except ValueError:
                        pass
                fh.write(line if line.endswith("\n") else line + "\n")
                written += 1
    if carried:
        print(f"[export] the Omnium Folio of another copy was carried onto {carried:,} kept gear rows",
              flush=True)
    os.replace(tmp, GEAR_CSV)
    mb = GEAR_CSV.stat().st_size / 1e6
    print(f"[export] {written:,} gear rows -> {GEAR_CSV.name} ({mb:.1f} MB)",
          flush=True)


# --- streaming players export (partitioned_payload.md §7.4) ------------------
# export() used to materialise list(_iter_journal(PLAYERS_FILE)) -- every
# player row as a dict, ~2 KB each -- and then build the frame from it: about
# 6 GB at season week 6 and 10 GB at week 10 on a 16 GB runner, the same OOM
# path that killed export_gear() on Sep 1. The journal is now read in chunks
# of EXPORT_CHUNK_ROWS rows, each chunk becomes a frame at once and the dicts
# die with the chunk; the dedup and the roster collapse below operate on the
# ONE concatenated frame exactly as before, so "last copy wins" holds across
# chunk boundaries by construction (the frame keeps journal order).
EXPORT_CHUNK_ROWS = 200_000
EXPORT_WALL_TRIPWIRE_S = 300         # §7.4 dual-emit hard-stop clocks
EXPORT_RSS_TRIPWIRE_MB = 6 * 1024


def _rss_mb() -> float:
    """Peak resident set of this process so far, in MB (Linux ru_maxrss is
    KB; macOS reports bytes -- normalised so a local run reads sanely)."""
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, OSError, ValueError):
        return 0.0
    if sys.platform == "darwin":
        peak /= 1024
    return peak / 1024


def _iter_journal_chunks(path: pathlib.Path, size: int):
    """_iter_journal in lists of at most `size` records, journal order."""
    chunk: list = []
    for rec in _iter_journal(path):
        chunk.append(rec)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def load_players_frame(path: pathlib.Path,
                       chunk_rows: int = EXPORT_CHUNK_ROWS):
    """The players journal as ONE DataFrame, built chunk by chunk.

    Equivalent to pd.DataFrame(list(_iter_journal(path))) -- same rows in
    the same order, same columns in first-seen order, same dtypes -- without
    ever holding every row as a dict. Returns None for an empty journal.

    Two things make it exact rather than approximately so:

    * String values are interned per load: the JSON parser makes a fresh str
      for every occurrence, so "Restoration" existed once per row; sharing
      one object per distinct value is what turns ~870 bytes per row of
      Python strings into a few hundred MB of distinct values for the whole
      season. Equal strings are equal; nothing downstream can tell.
    * pandas infers a column's dtype from the whole list in the old path but
      from each chunk here, and the two disagree in exactly one situation: a
      chunk in which a column is entirely null (object dtype holding None)
      while other chunks carry numbers or strings. Whole-list inference
      gives float64 / str with NaN; concat gives object with None -- and a
      float64 column writes "720.0" where object writes "720". So each
      chunk's dtype is recorded, all-null chunks are treated as no evidence
      (the same as a missing key, which concat already fills with NaN), and
      after the concat any column whose informative chunks agree on a
      numeric or string dtype is cast to the dtype whole-list inference
      would have produced. A column that genuinely mixes numbers and
      strings across chunks is left as concat made it and reported: it
      cannot occur from parse_summary/seed_from_csv, and a chunk that saw
      numbers with nulls has already become float64.
    """
    import pandas as pd
    from pandas.api import types as pdt
    frames: list = []
    evidence: dict[str, list] = {}     # column -> dtypes of informative chunks
    pool: dict[str, str] = {}
    for chunk in _iter_journal_chunks(path, chunk_rows):
        for rec in chunk:
            for k, v in rec.items():
                if type(v) is str:
                    rec[k] = pool.setdefault(v, v)
        f = pd.DataFrame(chunk)
        chunk.clear()
        for col in f.columns:
            s = f[col]
            if s.dtype == object and s.isna().all():
                continue                    # all-null: no evidence
            evidence.setdefault(col, []).append(s.dtype)
        frames.append(f)
    del pool
    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True, sort=False) \
        if len(frames) > 1 else frames[0]
    del frames
    mixed = []
    for col in df.columns:
        if df[col].dtype != object:
            continue
        kinds = evidence.get(col, [])
        if not kinds or all(k == object for k in kinds):
            continue         # null everywhere, or plain object strings (pandas 2)
        if all(pdt.is_integer_dtype(k) or pdt.is_float_dtype(k)
               for k in kinds) and not any(pdt.is_bool_dtype(k) for k in kinds):
            df[col] = df[col].astype("float64")   # nulls seen -> float, as before
        elif all(isinstance(k, pd.StringDtype) for k in kinds):
            df[col] = df[col].astype(kinds[0])
        else:
            mixed.append(col)
    if mixed:
        print(f"[export] WARNING: column(s) {', '.join(mixed)} mix numbers "
              f"and strings across chunks; left as read", flush=True)
    return df


def export() -> None:
    if not PLAYERS_FILE.exists():
        print("[export] no player rows yet", flush=True)
        return
    import pandas as pd
    t0 = time.perf_counter()
    df = load_players_frame(PLAYERS_FILE, EXPORT_CHUNK_ROWS)  # torn tail ok
    if df is None:
        print("[export] no player rows yet", flush=True)
        return
    before = len(df)
    # keep="last": the journal is append-only, so when a run has been fetched
    # twice the later copy is the newer one. That is what makes --regear-min-key
    # work at all -- the default (keep="first") would hold on to the original
    # gear-less row and silently discard everything the refetch just paid for.
    df = df.drop_duplicates(subset=["report_code", "fight_id", "character", "server"],
                            keep="last")
    # RETENTION (owner, 2026-09-14): the CSV is the committed cold-start seed
    # and it holds RETENTION_DISK_DAYS back from the newest plausible row --
    # the SAME data anchor the builder and the fetch window use, so a stall
    # freezes this window rather than sliding it past the rows the page still
    # publishes. Numeric-coerced (a chunk can leave the column as read),
    # undated rows KEPT (a missing field must never delete data), counted.
    st_ms = pd.to_numeric(df["started_at"], errors="coerce") if "started_at" in df.columns else None
    ret_dropped = 0
    if st_ms is not None and len(df):
        now_ms = time.time() * 1000
        cut_ms, anchor_ms = disk_cut_ms((float(t) for t in st_ms.dropna()), now_ms)
        dated = st_ms.notna() & (st_ms > 0) & (st_ms <= now_ms + 86_400_000)
        keep = (~dated) | (st_ms >= cut_ms)
        ret_dropped = int((~keep).sum())
        if ret_dropped:
            df = df[keep.to_numpy()]
        kept_dated = st_ms[keep & dated]
        write_outputs(**{"export.retention_cut": _iso(cut_ms),
                         "export.retention_anchor": _iso(anchor_ms),
                         "export.retention_rows_dropped": ret_dropped,
                         "export.retention_undated_kept": int((~dated).sum()),
                         "export.oldest_kept": _iso(float(kept_dated.min())) if len(kept_dated) else "none"})
        if ret_dropped:
            print(f"[export] retention: {ret_dropped:,} rows older than "
                  f"{RETENTION_DISK_DAYS} days before {_iso(anchor_ms)} left the seed",
                  flush=True)
    # score and medal live in the rankings journal, which is re-swept far more
    # cheaply than the summaries. Overlaying here means a run fetched before it
    # carried either value picks them up on the next export, with no refetch
    jmap = {(f["code"], f["fid"]): f for f in load_fights(None).values()}
    # The keystone clock (wall-time against the dungeon timer) differs from the
    # combat duration already stored, and is what "% under timer" needs. WCL's
    # zone report list only goes back so far, so keep a persistent map that
    # accumulates across sweeps instead of losing older runs on every resweep.
    ks_file = ROOT / "data" / "keystone_times.json"          # committed daily
    ks_cache = PROCESSED / "keystone_times.json"              # rides the journal cache every run
    ks = {}
    for src in (ks_file, ks_cache):
        if src.exists():
            try:
                ks.update(json.loads(src.read_text()))
            except ValueError:
                print(f"[export] {src.name} unreadable; ignored", flush=True)
    for (c, f), fight in jmap.items():
        ms = fight.get("rank_duration_ms")
        if ms:
            ks[f"{c}:{f}"] = round(ms / 1000, 1)
    # rows fetched since 2026-09-08 carry the clock themselves (parse_summary)
    if "keystone_s" in df.columns:
        own = pd.to_numeric(df["keystone_s"], errors="coerce")
        for c, f, v in zip(df["report_code"][own.notna()], df["fight_id"][own.notna()], own[own.notna()]):
            ks.setdefault(f"{c}:{f}", round(float(v), 1))
    # RETENTION: this map is an identity cache for the runs the window still
    # holds, not a season archive. Pruned HERE -- after every source has been
    # merged and BEFORE the duplicate-upload collapse below: a collapse loser
    # is dropped from the CSV but is still in the append-only journal, and its
    # clock is exactly what lets it match its winner's signature next run.
    # The keep set is the union of the frame's runs (pre-collapse) and every
    # run the leaderboards still list, so ks stays a SUPERSET of the CSV's run
    # keys (prune it narrower and duplicate uploads silently un-merge).
    # Refused on an implausible overlap: a dtype flip ("code:3.0") would make
    # every key miss and wipe both copies in one run.
    live = {f"{c}:{f}" for c, f in zip(df["report_code"], df["fight_id"])}
    live |= {f"{c}:{f}" for (c, f) in jmap.keys()}
    frame_keys = {f"{c}:{f}" for c, f in zip(df["report_code"], df["fight_id"])}
    hit = len(frame_keys & ks.keys())
    ks_before = len(ks)
    if frame_keys and hit < 0.5 * len(frame_keys):
        print(f"[export] WARNING: keystone key overlap only {hit:,}/{len(frame_keys):,} "
              f"-- key-format mismatch suspected, keystone map NOT pruned", flush=True)
        write_outputs(**{"export.keystone_prune": "refused_low_overlap"})
    else:
        ks = {k: v for k, v in ks.items() if k in live}
        write_outputs(**{"export.keystone_kept": len(ks),
                         "export.keystone_pruned": ks_before - len(ks)})
    for dst in (ks_file, ks_cache):
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(ks, separators=(",", ":")))
        os.replace(tmp, dst)
    df["keystone_s"] = [ks.get(f"{c}:{f}", "")
                        for c, f in zip(df["report_code"], df["fight_id"])]
    no_clock = int(sum(1 for v in df["keystone_s"] if v == ""))
    write_outputs(**{"export.rows_no_clock": no_clock,
                     "export.runs_no_clock": int(df.loc[df["keystone_s"] == "", ["report_code", "fight_id"]].drop_duplicates().shape[0])})

    # Several members of a group often upload the same fight, so one real run
    # appears under multiple report codes and gets counted repeatedly. Identify
    # a run by dungeon + key + keystone clock + its exact roster: the copies
    # agree on all four, while two genuinely different runs that happen to
    # share a clock do not (their rosters differ). Start timestamps are NOT
    # usable here — each uploader's report begins at a different moment, so
    # the same fight can be tens of seconds apart between copies.
    per_run = df.groupby(["report_code", "fight_id"]).agg(
        _dun=("dungeon", "first"), _key=("key_level", "first"),
        _ks=("keystone_s", "first"),
        _roster=("character", lambda s: "|".join(sorted(map(str, s)))),
        _n=("character", "size")).reset_index()
    per_run["_sig"] = (per_run["_dun"].astype(str) + "/"
                       + per_run["_key"].astype(str) + "/"
                       + per_run["_ks"].astype(str) + "/" + per_run["_roster"])
    # a run with no keystone clock has a weak signature, so never merge those
    weak = per_run["_ks"].astype(str).isin(["", "nan", "None"])
    canon = pd.concat([
        per_run[weak],
        (per_run[~weak].sort_values(["_sig", "_n", "report_code"],
                                    ascending=[True, False, True])
         .drop_duplicates("_sig")),
    ])
    if len(canon) < len(per_run):
        keep = set(zip(canon["report_code"], canon["fight_id"]))
        df = df[[(c, f) in keep
                 for c, f in zip(df["report_code"], df["fight_id"])]]
        print(f"[export] collapsed {len(per_run) - len(canon)} duplicate "
              f"uploads of the same fight", flush=True)
    if jmap:
        for col in ("score", "medal"):
            df[col] = [
                (jmap.get((c, f), {}).get(col) if jmap.get((c, f), {}).get(col)
                 is not None else v)
                for c, f, v in zip(df["report_code"], df["fight_id"], df[col])]
    tmp = CSV_FILE.with_name(CSV_FILE.name + ".tmp")
    df.to_csv(tmp, index=False, compression="gzip")
    os.replace(tmp, CSV_FILE)  # atomic: the live dashboard never sees a torn file
    n_rows = len(df)
    n_runs = df[["report_code", "fight_id"]].drop_duplicates().shape[0]
    del df
    # The gear export is a DURABILITY artifact and nothing reads it between
    # runs: the committed copy never existed (it outgrew GitHub's file limit
    # before its first Monday) and the runner's local copy dies with the
    # runner. Two streaming passes over a multi-GB journal cost ~3-4 min on
    # every 20-minute cycle -- the owner's first priority is time to fresh
    # runs, so ordinary CI runs skip it (EXPORT_GEAR=0) and a commit_export
    # or regear dispatch writes it. Release-asset snapshots replace it
    # (partitioned_payload.md section 7).
    if os.environ.get("EXPORT_GEAR", "1") != "0":
        export_gear()
    else:
        print("[export] gear export skipped this run (EXPORT_GEAR=0)", flush=True)
    print(f"[export] {n_rows} player-rows ({before - n_rows} dupes dropped) "
          f"across {n_runs} runs -> {CSV_FILE}", flush=True)
    # The export's own clock and memory, into fetch_health.txt (the build
    # folds it into site/build_health.txt as fetch.export.*). §7.4: dual-emit
    # stops when either trips on two consecutive days -- a measured deadline.
    wall = time.perf_counter() - t0
    rss = _rss_mb()
    health = {"export.wall_s": f"{wall:.1f}", "export.rss_mb": f"{rss:.0f}",
              "export.rows": n_rows}
    if wall > EXPORT_WALL_TRIPWIRE_S:
        health["export.wall_tripped"] = 1
        print(f"::warning::export() took {wall / 60:.1f} min, over the "
              f"{EXPORT_WALL_TRIPWIRE_S // 60}-minute tripwire "
              f"(partitioned_payload.md §7.4)", flush=True)
    if rss > EXPORT_RSS_TRIPWIRE_MB:
        health["export.rss_tripped"] = 1
        print(f"::warning::peak RSS {rss / 1024:.1f} GB after export(), over "
              f"the {EXPORT_RSS_TRIPWIRE_MB // 1024} GB tripwire "
              f"(partitioned_payload.md §7.4)", flush=True)
    write_outputs(**health)


def status(regions: set[str] | None) -> None:
    fights = load_fights(regions)
    done = load_done()
    # _pick() prefers a copy we already fetched, but only if it can see the
    # fetched set. Without this, status picks different representatives than
    # the summary stage does and reports runs as outstanding whose data we
    # already hold -- a phantom backlog that never drains.
    load_done.cache = done
    state = load_sweep_state()
    open_cursors = sum(1 for (_, br), v in state.items()
                       if v["more"] and v["last_page"] < page_cap(br))
    print(f"sweep:     {len(state)} cursors touched, "
          f"{len(ENCOUNTERS) * len(BRACKETS) - len(state)} untouched, "
          f"{open_cursors} open")
    print(f"fights:    {len(fights)} unique public runs "
          f"({getattr(load_fights, 'anon_skipped', '?')} anonymous skipped)")
    ded = dedupe_fights(dict(fights))
    print(f"deduped:   {len(ded)} distinct runs "
          f"({getattr(dedupe_fights, 'dropped', 0)} re-uploads collapsed)")
    # against the DEDUPED set, which is what the summary stage will actually
    # fetch. Counting raw uploads never reaches zero -- the re-uploads are
    # skipped rather than fetched, so they are never marked done -- and any
    # caller watching for "0 remaining" would wait forever.
    print(f"summaries: {len(done)} fetched "
          f"({len(set(ded) - done)} remaining)")
    if PLAYERS_FILE.exists():
        n = sum(1 for _ in PLAYERS_FILE.open())
        print(f"rows:      {n} player rows in {PLAYERS_FILE}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stage", choices=["all", "sweep", "summaries", "export", "status"],
                    default="all")
    ap.add_argument("--regions", default="ALL",
                    help='ALL (default) or a comma-separated allow-list, '
                         'e.g. US,EU')
    ap.add_argument("--brackets", default="1-29",
                    help="bracket range lo-hi (bracket = key level - 1)")
    ap.add_argument("--limit-fights", type=int, default=None,
                    help="stop after N summary fetches (for testing)")
    ap.add_argument("--regear-min-key", type=int, default=None,
                    help="refetch already-fetched runs at this key level or "
                         "higher to capture gear (see --regear-days)")
    ap.add_argument("--regear-days", type=float, default=3.0,
                    help="with --regear-min-key, how far back to refetch "
                         "(default 3 days)")
    ap.add_argument("--resweep", action="store_true",
                    help="discard the rankings journal (and its checkpoint "
                         "snapshot) to re-scan the leaderboards; already-"
                         "fetched summaries are kept and deduped")
    ap.add_argument("--fresh-hours", type=float, default=None,
                    help="fetch only pending runs that started within the last "
                         "N hours (the fresh slice); older ones wait for a "
                         "backfill run. Off by default: fetch everything, "
                         "newest first, until the budget ceiling")
    ap.add_argument("--release-failed", metavar="REGEX", default=None,
                    help="before fetching, drop FAILED markers whose message "
                         "matches REGEX so those runs are fetched again "
                         "(default: the 2026-08-27 parse_summary arity bug; "
                         "pass '' to release nothing)")
    args = ap.parse_args()

    regions = None if args.regions.upper() == "ALL" else \
        {r.strip().upper() for r in args.regions.split(",")}
    lo, hi = (int(x) for x in args.brackets.split("-"))
    brackets = [b for b in BRACKETS if lo <= b <= hi]

    if args.resweep:
        RANKINGS_FILE.unlink(missing_ok=True)
        (CHECKPOINTS / f"{RANKINGS_FILE.name}.gz").unlink(missing_ok=True)
        print("[resweep] rankings journal cleared; leaderboards will be re-scanned",
              flush=True)
    restore_checkpoints()
    if args.stage == "status":
        status(regions)
        return
    if args.stage == "export":
        export()
        return

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)
    fetch_summaries.hero = HeroResolver()
    # The curated spell lists, at the start of every refresh run: the copy
    # the addon publishes, else the last fetched copy, else the vendored
    # one -- never a failed run (execution.load_lists never raises).
    global LISTS
    LISTS = ex.load_lists()
    write_outputs(**{"lists.version": LISTS.get("version", "?"),
                     "lists.source": LISTS.get("_source", "?")})
    # BACKFILL MODE: the switch decides the governor's ceiling and the wall
    # clock for the whole run -- the sweep and the summaries too, so a run
    # whose predecessor spent the window sleeps to the reset and carries on
    # rather than stopping with nothing. The deadline is the job's wall-clock
    # budget (the workflow's JOB_START + BACKFILL_WALL_S) or the switch's
    # `until`, whichever comes first; the job's timeout sits well past it.
    global BACKFILL
    BACKFILL = ex.backfill_mode()
    if BACKFILL:
        job_start = float(os.environ.get("JOB_START") or 0) or time.time()
        try:
            wall_s = float(os.environ.get("BACKFILL_WALL_S") or BACKFILL_WALL_S_DEFAULT)
        except ValueError:
            wall_s = BACKFILL_WALL_S_DEFAULT
        QUOTA.fraction = BACKFILL["share"]
        QUOTA.deadline = min(job_start + wall_s, BACKFILL["until_s"])
        print(f"[backfill] MODE ON until {BACKFILL['until']}: ceiling {BACKFILL['share']:.0%} "
              f"of the hourly limit (the standing 85 % rule is ignored), every run gets "
              f"the bundle, this run's wall-clock deadline is "
              f"{_iso(QUOTA.deadline * 1000)} ({(QUOTA.deadline - time.time()) / 60:.0f} min away)",
              flush=True)
        write_outputs(**{"backfill.on": 1, "backfill.until": BACKFILL["until"],
                         "backfill.share": BACKFILL["share"],
                         "backfill.deadline": _iso(QUOTA.deadline * 1000)})
    else:
        write_outputs(**{"backfill.on": 0})
        # A CADENCE RUN'S WALL CLOCK (refresh.yml FETCH_WALL_S, measured from
        # JOB_START; shortened to the period less five minutes under a burst,
        # PERIOD_MIN). Under a backlog a run reaches the ceiling, sleeps to a
        # near reset and fetches the next window too: #5184 ran 68 min, #5187
        # was killed by the step timeout with nothing published (2026-10-22/23).
        # With a deadline the governor stops cleanly (QuotaDeadline): the run
        # exports, builds, publishes and arms the next slot, which carries on.
        try:
            wall_s = float(os.environ.get("FETCH_WALL_S") or 0)
        except ValueError:
            wall_s = 0.0
        try:
            period_min = float(os.environ.get("PERIOD_MIN") or 0)
        except ValueError:
            period_min = 0.0
        if wall_s > 0 and period_min > 0:
            wall_s = min(wall_s, max(300.0, period_min * 60 - 300))
        if wall_s > 0:
            job_start = float(os.environ.get("JOB_START") or 0) or time.time()
            QUOTA.deadline = job_start + wall_s
            QUOTA.honour_env_sleep_cap = True      # a cadence run never sleeps past WCL_MAX_SLEEP_S
            print(f"[quota] this run's wall-clock deadline is {_iso(QUOTA.deadline * 1000)} "
                  f"({(QUOTA.deadline - time.time()) / 60:.0f} min away: FETCH_WALL_S={wall_s:.0f} from "
                  f"JOB_START; the governor stops cleanly there, budget or not)", flush=True)
            write_outputs(wall_deadline=_iso(QUOTA.deadline * 1000))   # published as fetch.wall_deadline
        if (os.environ.get("BUNDLE_BACKFILL") or "").strip().lower() == "true":
            # A run the backfill chain dispatched after the switch expired
            # (owner, 2026-09-28: "keep the hard stop at 16:10 IST", the full
            # quota is theirs from 17:00 IST). Nothing to do and not one
            # request to make: the site is rebuilt from the journals, the
            # chain step sees backfill.on=0 and dispatches nothing more.
            print("[backfill] the switch has expired and this run exists only for the "
                  "backfill: no request is made; the chain ends here", flush=True)
            return
    client = WCLClient()

    try:
        if args.stage in ("all", "sweep"):
            sweep(client, brackets)
            # Which leaderboards the API's page cap truncated: a board that
            # still had more pages at page_cap() holds runs the sweep can
            # never reach (ranks past the top 1,000 by score, 200 below
            # +10). The page tells the reader those key levels are a
            # top-score slice, not every run played.
            st = load_sweep_state()
            pages_now = sum(c["last_page"] for c in st.values())
            if SWEEP_DEPTH != "shallow":
                capped = sorted((enc, br) for (enc, br), cur in st.items()
                                if cur["more"] and cur["last_page"] >= deep_page_cap(br))
                keys_capped = sorted({bracket_to_key(br) for _, br in capped})
                persist_sweep_stats({"sweep.boards": len(st), "sweep.boards_capped": len(capped),
                                     "sweep.pages": pages_now,
                                     "sweep.keys_capped": "|".join(str(k) for k in keys_capped)})
                DEEP_STAMP_FILE.write_text(str(int(time.time())))
            write_outputs(**persist_sweep_stats(),
                          **{"sweep.depth": SWEEP_DEPTH, "sweep.pages_this_run": pages_now})
        if args.stage in ("all", "summaries") and not STOP:
            regear = ((args.regear_min_key, args.regear_days)
                      if args.regear_min_key is not None else None)
            if args.release_failed is None:
                release = POISON_RE
            elif args.release_failed == "":
                release = None
            else:
                release = re.compile(args.release_failed)
            fetch_summaries(regions, args.limit_fights, regear, release,
                            args.fresh_hours)
            if BACKFILL and not STOP:
                # the window's older unbundled runs, most useful first, until
                # the budget or the wall clock says stop (scripts/backfill.py)
                import backfill
                backfill.run(regions, deadline_s=QUOTA.deadline)
            if not STOP:
                # The Omnium Folio for this reset's runs that were journaled
                # before it was asked for (scripts/folio_backfill.py; owner,
                # 2026-12-06: "do the backfill"). Behind the hour's new runs,
                # inside its own minutes and its own reserve under the
                # ceiling, and off unless data/folio_backfill.json is in
                # force. It is an extra: whatever goes wrong in it -- an
                # exception, a budget stop it did not catch itself, the
                # client's exit on a refused token -- the summary stage is
                # over and reported, and the run goes on to what follows.
                try:
                    # the module is not even imported while the switch file
                    # is absent: the hourly run is then exactly what it was
                    if (ROOT / "data" / "folio_backfill.json").exists():
                        import folio_backfill
                        folio_backfill.run()
                except (Exception, SystemExit) as e:      # noqa: BLE001 -- on purpose, see above
                    print(f"::warning::the Omnium Folio backfill failed and was skipped this "
                          f"run ({type(e).__name__}: {e}); the hourly run is not affected",
                          flush=True)
                    try:                                  # the health file says so too
                        write_outputs(**{"folio_backfill.stop": "error"})
                    except Exception:                     # noqa: BLE001
                        pass
    except QuotaDeadline as e:
        # Not a failure: the budget is spent and waiting would cost more than
        # the next run does. Keep everything fetched so far and exit 0 so the
        # caller's later steps (cache save, build, deploy) still run.
        print(f"[quota] stopping early -- {e}", flush=True)
        if args.stage in ("all", "summaries"):
            folio_report()      # the stage's own last lines were never reached
    export()
    # What is left, and when the account's hourly window opens again. The
    # window instant is the client's last rateLimitData reading projected
    # forward; a successor timed to it starts with the full budget instead of
    # discovering an empty one and stopping five minutes later.
    if args.stage in ("all", "summaries"):
        write_outputs(backlog=backlog_size(regions),
                      quota_reset_at=int(time.time() + client.reset_in))
    # The cadence and the cap this run ran under (data/cadence.json, or the
    # backfill switch's share while it is in force), and the ACCOUNT's spend
    # share of the hourly limit at the end -- the client's last live reading,
    # so the owner's own lookups are in it. quota.share_at_end over
    # cadence.quota_fraction is the number that must never happen.
    cad = read_cadence(log=lambda m: print(m, flush=True))
    write_outputs(**{"cadence.every_hours": cad["every_hours"],
                     "cadence.quota_fraction": cad["quota_fraction"],
                     "quota.fraction": QUOTA.fraction,
                     "quota.limit": int(client.limit),
                     "quota.spent_at_end": int(client.spent),
                     "quota.share_at_end": f"{client.spent / max(client.limit, 1):.3f}"})
    print(f"[done] {client.requests_made} HTTP requests, "
          f"{client.spent:.0f} points spent this window "
          f"({client.spent / max(client.limit, 1):.1%} of the account budget; "
          f"ceiling {client.ceiling:.0f})", flush=True)
    # After the export and the journal are on disk, not before: the cache
    # save step runs regardless, so nothing fetched is lost -- only the chain
    # stops and the run goes red, which is the point.
    if fetch_summaries.systemic:
        sys.exit(f"[summaries] systemic parse failure: {fetch_summaries.systemic}")


if __name__ == "__main__":
    main()
