#!/usr/bin/env python3
"""Pack data/mythic_runs*.csv into compact columnar JSON for the static site.

The static dashboard (site/index.html) filters and aggregates client-side, so
it needs per-parse rows, not pre-aggregates (medians can't be merged). Columns
are dictionary-encoded ints; the whole file compresses to a few MB over the
wire and parses in ~100 ms.

Emits data.json for the current season, self-describing via its "season"
label.
"""
import argparse
import base64
import csv
import gzip
from collections import Counter
import hashlib
import json
import math
import os
import pathlib
import re
import shutil

import sys
import time

import numpy as np
import pandas as pd

try:                               # 2026-09-09: gear_journal_pass parses every
    import orjson                  # record (1.05M, 199 s of a 450 s build);
                                   # orjson halves the parse. json.dumps writes
    def _loads(b):                 # NaN/Infinity literals that orjson refuses,
        try:                       # so those lines fall back to json and the
            return orjson.loads(b)         # result is the same either way
        except ValueError:
            return json.loads(b)
except ImportError:                # pip line without orjson: same results, slower
    _loads = json.loads

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

ROOT = pathlib.Path(__file__).resolve().parent.parent
# site/ is canonical; docs/ mirrors it because GitHub Pages can only serve
# from the repo root or /docs on branch-based deploys
SITE_DIRS = [ROOT / "site", ROOT / "docs"]

# Build-health notes, published as site/build_health.txt. A pipeline finding
# that only exists in a CI log is a finding nobody reads: the Actions log API
# returns just the tail, so the build's own diagnostics were unreachable
# exactly when they mattered (the Enchants pane hunt). These lines ride out
# with the site instead - a few hundred bytes, curl-able, and they say what
# the last build actually decided rather than what it was supposed to.
_HEALTH: list[str] = []


def health(line: str) -> None:
    """Record a build-health line AND print it."""
    _HEALTH.append(line)
    print(line, flush=True)


def write_health() -> None:
    body = "\n".join(_HEALTH) + "\n"
    for d in SITE_DIRS:
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / "build_health.txt").write_text(body, encoding="utf-8")
        except OSError:
            pass      # a health note must never be able to fail a build

SEASON = {"csv": "mythic_runs.csv.gz", "out": "data.json",
          "season": "Midnight Season 2"}

EPOCH = pd.Timestamp("2026-01-01")
# 1 = beat the timer (any chest count), 0 = over timer, anything else unknown.
# Both the site payload and the LLM export read this, so they cannot drift.
MEDAL_TIMED = {"gold": 1, "silver": 1, "bronze": 1, "timed": 1, "none": 0}
TUNING_FILE = ROOT / "data" / "tuning_patches.json"

# --------------------------------------------------------------------------
# RETENTION POLICY (owner, 2026-09-14) -- the constants live up here so every
# window in this file BINDS to them and none can claim a wider span. The
# mechanism is apply_retention(), further down.
# --------------------------------------------------------------------------
# Owner, 2026-11-28: "start keeping 3 weeks of data (+3 days to accomodate
# resets)". Until then, from 2026-09-14: "don't keep data for longer than 2
# weeks ... it is fine to keep a day or two extra of data."
from retention import RETENTION_RESETS, RETENTION_MAX_AGE_DAYS, RETENTION_DISK_DAYS  # noqa: E402
import retention as _retention  # noqa: E402
# HELD_FROM is temporary (retention.py says when it goes). It is read, not imported by name, so that setting it
# to None or removing it there cannot stop the hourly build at this line; test_widening.py runs exactly that.
HELD_FROM = getattr(_retention, "HELD_FROM", None)
import talent_string  # noqa: E402  (the game's loadout import string)
ISO_Z = "%Y-%m-%dT%H:%M:%SZ"


def latest_tuning():
    """The newest class-tuning pass, or None if none is recorded."""
    if not TUNING_FILE.exists():
        return None
    patches = json.loads(TUNING_FILE.read_text()).get("patches") or []
    return patches[0] if patches else None


def post_tuning_flag(started, regions, patch):
    """1 where a run started at/after tuning went live in ITS region, else 0.

    Compared as exact UTC instants (the source timestamps are epoch ms), not
    calendar dates, because the cutoff lands mid-day and differs per region.
    """
    if patch is None:
        return pd.Series(-1, index=started.index, dtype=int)
    cutoffs = patch.get("regions", {})
    default = cutoffs.get("default")
    utc = started.dt.tz_localize("UTC") if started.dt.tz is None else started
    cut = regions.map(lambda r: cutoffs.get(r, default))
    cut = pd.to_datetime(cut, utc=True, errors="coerce")
    flag = (utc >= cut)
    # unknown cutoff (no default) -> -1 rather than a false negative
    return flag.astype(int).where(cut.notna(), -1).astype(int)


def derive_pars(df, dungeons):
    """Each dungeon's keystone timer, inferred from the data.

    WCL exposes no par time, but the timer is exactly the line separating
    timed from depleted runs on the keystone clock. Pick the threshold that
    misclassifies fewest runs and snap it to the nearest 30s, since Blizzard's
    timers are round values — on live this separates every dungeon perfectly.
    """
    if "keystone_s" not in df.columns:
        return [0] * len(dungeons)
    ks = pd.to_numeric(df["keystone_s"], errors="coerce")
    if ks.notna().sum() == 0:
        return [0] * len(dungeons)
    ok = df["medal"].isin(["timed", "gold", "silver", "bronze"])
    runs = pd.DataFrame({"dun": df["dungeon"], "ks": ks, "ok": ok}) \
        .dropna(subset=["ks"]).drop_duplicates()
    out = []
    for d in dungeons:
        g = runs[runs["dun"] == d]
        if len(g) < 20 or g["ok"].nunique() < 2:
            out.append(0)
            continue
        cands = np.arange(g["ks"].min(), g["ks"].max() + 30, 15)
        errs = [int(((g["ks"] <= c) != g["ok"]).sum()) for c in cands]
        out.append(int(round(cands[int(np.argmin(errs))] / 30) * 30))
    return out


_ABIL_CACHE = {}
HERO_FILLED = [0]


def ability_records():
    """The per-ability damage journal, loaded once per process."""
    if "rows" not in _ABIL_CACHE:
        try:
            import project_tuning as pt
        except ImportError:
            _ABIL_CACHE["rows"] = []
            return []
        _ABIL_CACHE["rows"] = ([json.loads(l) for l in pt.ABIL.open()
                                if l.strip()] if pt.ABIL.exists() else [])
    return _ABIL_CACHE["rows"]


def resolve_hero_talents(df):
    """Fill in hero_talent="Unknown" from the abilities the parse actually cast.

    Some logs carry no combatantInfo, so WCL can report no talent tree and the
    parse arrives labelled Unknown. Those rows are not random: they cluster by
    report, and any hero-gated view silently reads them as "not that hero".
    Hero trees grant abilities no sibling tree has, so the tree can be read off
    the damage breakdown instead. Markers are learned from the parses whose
    hero IS known, and ambiguous parses are left Unknown rather than guessed.

    Returns the number of rows filled in. Only parses with a breakdown can be
    recovered, so this covers whatever window fetch_abilities.py has collected.
    """
    rows = ability_records()
    if not rows or "Unknown" not in set(df["hero_talent"]):
        return 0
    from hero_from_abilities import HeroResolver
    abil = {(r["report_code"], r["fight_id"], r["name"]):
            frozenset(a["name"] for a in r["abilities"])
            for r in rows if r["abilities"]}
    spec = df["spec"] + " " + df["class"]
    keys = list(zip(df["report_code"], df["fight_id"], df["character"]))
    hr = HeroResolver.learn(
        (sp, h, abil[k]) for sp, h, k in zip(spec, df["hero_talent"], keys)
        if k in abil)
    filled, out = 0, list(df["hero_talent"])
    for i, (sp, h, k) in enumerate(zip(spec, df["hero_talent"], keys)):
        if h != "Unknown":
            continue
        hero, _ = hr.classify(sp, abil.get(k))
        if hero:
            out[i] = hero
            filled += 1
    df["hero_talent"] = out
    HERO_FILLED[0] = max(HERO_FILLED[0], filled)
    return filled


def tuning_multipliers(df, post):
    """Per-parse projected/current damage ratio for an upcoming tuning pass.

    Each parse's own ability breakdown (data/raw/abilities.jsonl) is
    re-scored line by line against the announced changes, so the number
    shipped here is that specific player's projected damage in that specific
    run — never a spec-level average. The client can therefore apply it row by
    row and any aggregate, under any filter combination, stays exact.

    Returns (per-10k ints, metadata) or (None, None) when the projection
    source is absent — the dashboard simply hides the toggle in that case.
    """
    try:
        import project_tuning as pt
    except ImportError:
        return None, None
    if not pt.ABIL.exists():
        return None, None
    rows = ability_records()
    # A rule that names an ability no parse ever reports is inert. That is not
    # always a bug (Disc's Entropic Rift genuinely has no line here) but it
    # must never be presented as an exact projection, so surface it loudly.
    seen_names = {a["name"] for r in rows for a in r["abilities"]}
    for sname, rule in pt.RULES.items():
        named = set(rule.get("abilities", {}))
        for e in rule.get("set_bonus", []) + rule.get("share_scale", []):
            named |= set(e[1])
        missing = sorted(n for n in named if n not in seen_names)
        if missing:
            print(f"[build] WARNING {sname}: rule names {missing} in "
                  f"no parse - that part of the rule does nothing", flush=True)
    work = df.copy()
    work["specname"] = work["spec"] + " " + work["class"]
    mult = pt.project(work[post == 1], rows, pt.B_CENTRAL)["mult"]
    mult = mult.reindex(df.index)
    # A tuned-spec parse with no ability record cannot be projected: a few WCL
    # reports have been deleted since collection, so the breakdown is gone for
    # good. Mark those 0 rather than 1.0 — claiming "unchanged" would be a
    # fabricated result. The client drops them from BOTH sides of the
    # comparison, keeping the populations identical.
    tuned = work["specname"].isin(pt.RULES) & (post == 1)
    for sname, rule in pt.RULES.items():
        if rule.get("hero_only"):                      # e.g. San'layn only
            tuned &= ~(work["specname"].eq(sname)
                       & work["hero_talent"].ne(rule["hero_only"]))
    unprojectable = tuned & mult.isna()
    mult = mult.fillna(1.0).mask(unprojectable, 0.0)
    covered = int(((mult != 1.0) & (mult != 0.0)).sum())
    if not covered:
        # nothing to project: no rules configured, or no run predates the
        # pending pass. Returning None hides the toggle rather than shipping a
        # column of 1.0s that pretends a projection exists.
        return None, None
    return (mult.mul(10000).round().astype(int).tolist(),
            {"label": pt.PROJECTION_LABEL, "url": pt.PROJECTION_URL,
             "date": pt.PROJECTION_DATE, "parses": covered,
             "unprojectable": int(unprojectable.sum()),
             "hero_recovered": int(HERO_FILLED[0]),
             "specs": sorted(pt.RULES),
             "exact": sorted(s for s, r in pt.RULES.items()
                             if not r.get("set_bonus")
                             and not r.get("share_scale")
                             and not r.get("caveats")),
             "caveats": {s: r["caveats"] for s, r in pt.RULES.items()
                         if r.get("caveats")}})


# The browser gets every parse as a row, so the payload scales with the run
# count (2026-09-08: 1.19M rows raw ~73 MB JSON, ~12 MB gz, inflated in the
# browser). 0 = publish every collected run. Was 150_000 from 2026-08 (a uniform hash
# sample of whole runs, a payload-size cap) until 2026-09-08, when the owner
# found +19/+20 runs missing from the site: "you are missing runs ... I don't
# want data hidden from me". A silent sample is a correctness bug on a site
# whose point is completeness; if a cap is ever needed again it must be raised
# here AND surfaced (payload["sample"], the client's banner), never silent.
MAX_RUNS = 0
# what sample_runs() did on this build, for the payload and build_health.txt
SAMPLE_INFO = {"collected": 0, "published": 0}


_DPS_CLOCK = None


def dps_clock_note(df: pd.DataFrame, name: str) -> None:
    """The page's DPS is the collector's: damage done / the fight clock.

    Until 2026-11-13 the builder recomputed DPS on the keystone clock, on the
    belief that the Summary table's totalTime "drops some of the time between
    pulls". It does not. scripts/diag_rogue_dps.py read 35 runs back from
    Warcraft Logs on 2026-11-13: totalTime equals the fight's own clock
    (endTime - startTime, downtime included) in 35 of 35, and the DPS Warcraft
    Logs RANKS equals damage / totalTime for 175 of 175 players. The keystone
    clock is a different thing: the same span less about 8.4 s of lead-in, PLUS
    15 s FOR EVERY PARTY DEATH (keystoneTime - fight clock - 15 x deaths sat
    between -8.0 and -9.1 s in 33 of the 35 runs; the penalty is 5 s at
    +6..+11 and nothing below). Dividing by it made a player's DPS fall about
    0.9% for each death in the group at +18..+23 (1.35% at +12..+17, where
    runs are shorter) and sit 0.6-1.3% under the ranked figure for a typical
    +18..+23 spec, while a deathless run read 0.5% over it. Deaths have their own columns; DPS is the figure
    Warcraft Logs ranks and archon.gg is built on. `duration_s` stays the
    fight clock and `keystone_s` still carries the keystone clock for the
    timer and Top Comps. This prints how far apart the two clocks are, so the
    choice stays visible on every build.
    """
    global _DPS_CLOCK
    _DPS_CLOCK = None       # never a previous frame's figures
    if "keystone_s" not in df.columns or "duration_s" not in df.columns:
        return      # nothing to compare: an export from before the keystone clock was collected
    ks = pd.to_numeric(df["keystone_s"], errors="coerce")
    dur = pd.to_numeric(df["duration_s"], errors="coerce")
    ok = ks.notna() & (ks > 0) & dur.notna() & (dur > 0)
    if not ok.any():
        return
    ratio = (ks[ok] / dur[ok])
    med, p95 = float(ratio.median()), float(ratio.quantile(0.95))
    _DPS_CLOCK = (med, p95)     # into build_health.txt after the liveness block (whole CSV, before retention)
    print(f"[{name}] DPS is damage / the fight clock, the figure Warcraft Logs "
          f"ranks. The keystone clock (15 s per party death, less the lead-in) "
          f"is {med:.4f}x the fight clock at the median and {p95:.4f}x at p95 "
          f"over {int(ok.sum()):,} of {len(df):,} rows; it is NOT the "
          f"denominator", flush=True)


def sample_runs(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Cap the published payload at MAX_RUNS whole runs.

    Whole runs, not rows, so a sampled run keeps all five of its players and
    the comps table still sees complete rosters. Selection is by a hash of the
    run id rather than a shuffle, which makes it deterministic across rebuilds
    -- the same runs are published every time, so the numbers do not jitter
    when nothing changed. Sampling a population uniformly leaves it unbiased,
    which is the entire reason for collecting it in full: the local dataset
    stays complete for analysis, only the payload is thinned.
    """
    ids = df["report_code"].astype(str) + ":" + df["fight_id"].astype(str)
    total = int(ids.nunique())
    SAMPLE_INFO.update(collected=total, published=total)
    if MAX_RUNS <= 0 or total <= MAX_RUNS:
        print(f"[{name}] {total:,} runs collected, every one published "
              f"({len(df):,} rows)", flush=True)
        return df
    cut = int((MAX_RUNS / total) * (1 << 32))
    keep = ids.map(lambda r: int(hashlib.md5(r.encode()).hexdigest()[:8], 16) < cut)
    out = df[keep]
    SAMPLE_INFO.update(published=int(ids[keep].nunique()))
    # ids[keep], not out.report_code: one report can hold several keys, so
    # counting report codes understates the runs published by about half
    print(f"[{name}] {total:,} runs collected -> {ids[keep].nunique():,} "
          f"published ({len(out):,} of {len(df):,} rows); uniform sample, "
          f"full data kept locally", flush=True)
    return out


# live journal first, committed seed second -- see scripts/fetch_rio.py
RIO_FILE = ROOT / "data" / "processed" / "rio_scores.csv.gz"
RIO_SEED = ROOT / "data" / "rio_scores.csv.gz"


def player_scores() -> dict[str, float]:
    """Raider.IO season score per character, keyed name@server@region.

    This is the player's season total -- the sum of their best run in each of
    the eight dungeons -- and so is roughly eight times the per-run score that
    rides on each parse. The two are separate metrics on the site and must not
    be confused for one another.

    Absent journal, or a character missing from it, simply means no rating; the
    client drops those rather than counting them as zero.
    """
    src = RIO_FILE if RIO_FILE.exists() else RIO_SEED
    if not src.exists():
        print("[build] no Raider.IO journal; player rating omitted")
        return {}
    out: dict[str, float] = {}
    with gzip.open(src, "rt", encoding="utf-8", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) != 5:
                continue
            name, realm, region, score, _day = row
            try:
                v = float(score)
            except ValueError:
                continue
            if v > 0:    # -1 = journalled "no answer"; 0 = profile with no
                         # current-season rating, which cannot be a real
                         # figure for a character we have M+ parses for
                out[f"{name}@{realm}@{region}"] = v
    return out


def _gear_key(code, fid, character, server) -> tuple:
    """Join key for gear rows, identical from either source.

    The journal stores a missing server as JSON null (None); the CSV stores it
    as NaN. None != NaN, and str() of them differ too, so without normalising
    both to "" every such row silently missed the join and fell back to the
    packed column. fight_id goes through int() because the journal carries a
    JSON int while a CSV column can arrive as int64 or float64.
    """
    def norm(v):
        return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)
    return (norm(code), int(fid), norm(character), norm(server))


GEAR_JOURNAL = ROOT / "data" / "processed" / "gear.jsonl"
GEAR_EXPORT = ROOT / "data" / "gear.jsonl.gz"


# --- per-spec character stats for the spec frame ---------------------------
# Cohort knobs. The window is anchored on the newest run in the dataset, not
# the wall clock, so rebuilding stale data cannot silently empty the block.
# +12 is where the gear backfill concentrated, so that is where stats coverage
# is dense enough to quote; timed-only matches the dashboard's default flavor.
# A RAIL, not the window: the frame reaching spec_stats_block has already been
# cut to RETENTION_RESETS resets by apply_retention() inside build(), so inside
# a build this clause excludes nothing. It stays because the block is also
# built on un-retained frames (tests, standalone calls) and an all-stale frame
# must still yield its newest cohort. One day wider than the kept resets can
# ever reach, so it can never trim a retained row.
SPECSTATS_WINDOW_DAYS = 7 * RETENTION_RESETS + 1
SPECSTATS_MIN_KEY = 12
SPECSTATS_MIN_CHARS = 10        # a spec below this is omitted, never guessed
# The four ratings every real combatantInfo carries; a record missing any of
# them is a torn capture and is skipped rather than mixed into the quantiles.
SPECSTATS_CORE = ("Crit", "Haste", "Mastery", "Versatility")
# The rest of the owner-approved list rides along only where the journal
# reliably carries it: the spec's primary attribute plus the tertiaries.
# This list is a CAP — "but that's it" — nothing else ships (no Stamina,
# no armor), whatever else combatantInfo happens to include.
SPECSTATS_EXTRA = ("Intellect", "Agility", "Strength",
                   "Leech", "Speed", "Avoidance")
SPECSTATS_EXTRA_MIN_SHARE = 0.9


def stats_from_gear_journal() -> dict[tuple, dict]:
    """(report, fight, character, server) -> {"stats": {...}}.

    stats: the secondary-stat RATINGS the collector captured off
    combatantInfo (compact_talents in scripts/fetch_data.py), numeric values
    only. Records missing any core secondary are dropped as torn captures --
    quantiles over a mixed population would be quietly wrong. Duplicate keys
    keep the last copy, matching the journal's append-and-supersede contract
    (see export_gear in fetch_data.py). A record's "flask" field, where one
    was ever captured, is deliberately NOT surfaced: the flask feature was
    removed (see fleet/feature_specframe.md) and nothing downstream reads it.
    """
    src = GEAR_JOURNAL if GEAR_JOURNAL.exists() else GEAR_EXPORT
    if not src.exists():
        return {}
    opener = gzip.open if src.suffix == ".gz" else open
    out: dict[tuple, dict] = {}
    with opener(src, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue                       # tolerate a torn trailing line
            tal = rec.get("talents")
            stats = tal.get("stats") if isinstance(tal, dict) else None
            if not isinstance(stats, dict):
                continue                       # gear-only record: no stats
            vals = {k: v for k, v in stats.items()
                    if isinstance(v, (int, float))
                    and not isinstance(v, bool) and not pd.isna(v)}
            if any(s not in vals for s in SPECSTATS_CORE):
                continue                       # torn capture: skip, don't mix
            out[_gear_key(rec.get("report_code"), rec.get("fight_id"),
                          rec.get("character"), rec.get("server"))] = {
                "stats": vals}
    return out


def _stat_quantiles(stat_rows: list[dict], stats) -> dict[str, list[int]]:
    """{stat: [p25, p50, p75]} over the rows carrying that stat, as ints."""
    out = {}
    for s in stats:
        vals = [r[s] for r in stat_rows if s in r]
        if vals:
            out[s] = [int(round(v)) for v in np.percentile(vals, (25, 50, 75))]
    return out


def _specstats_cohort(df, started, timed) -> "pd.Series":
    """The shared journal-block cohort mask: timed runs at the key floor and
    up, inside the newest-anchored window. specstats and specmeta both build
    on this one mask so their cohort statements can never drift apart."""
    key_ok = pd.to_numeric(df["key_level"], errors="coerce") \
        >= SPECSTATS_MIN_KEY
    ok = started.notna() & (timed == 1) & key_ok
    if ok.any():
        # anchored on the newest PLAUSIBLE cohort row (uploader clocks run
        # ahead; one future-dated row must not drag the rail forward)
        now = pd.Timestamp.now("UTC").tz_localize(None)
        plaus = started[ok & (started <= now)]
        newest = plaus.max() if len(plaus) else started[ok].max()
        cutoff = newest - pd.Timedelta(days=SPECSTATS_WINDOW_DAYS)
        ok &= started >= cutoff
    return ok


def spec_stats_block(df, started, timed, name: str, journal=None):
    """Per-spec secondary-stat distributions for the spec frame's stats block.

    Small by construction: per class+spec (hero talents merged, matching the
    dashboard's default grouping -- the journal carries no hero identity
    anyway) the p25/p50/p75 of each secondary-stat rating, over ONE record
    per character: their latest stats-known parse in the cohort, so a
    grinder's fifty parses cannot drag a distribution. The cohort is timed
    +SPECSTATS_MIN_KEY-and-higher keys from the newest SPECSTATS_WINDOW_DAYS
    days of data, stated verbatim in the "cohort" string for the client to
    print. Values ship as RATINGS, never converted to percentages: the
    conversion is level- and stat-dependent and belongs to whoever knows the
    formula, not this file.

    Returns None when the journal carries no usable stats: the payload key is
    then absent and the client feature-detects it exactly like rating.
    """
    if journal is None:
        journal = stats_from_gear_journal()
    if not journal:
        print(f"[{name}] no combatant stats in the gear journal; "
              f"specstats block omitted")
        return None
    ok = _specstats_cohort(df, started, timed)
    n_cohort = int(ok.sum())
    if not n_cohort:
        print(f"[{name}] no parses in the specstats cohort; block omitted")
        return None

    # one record per character: their latest stats-known parse in the cohort
    latest: dict[tuple, tuple] = {}
    n_hit = 0
    for sel, t, cls, spec, ch, sv, rg, code, fid in zip(
            ok, started, df["class"], df["spec"], df["character"],
            df["server"], df["region"], df["report_code"], df["fight_id"]):
        if not sel:
            continue
        rec = journal.get(_gear_key(code, fid, ch, sv))
        if rec is None:
            continue
        n_hit += 1
        ck = (cls, spec, str(ch), str(sv), str(rg))
        prev = latest.get(ck)
        if prev is None or t > prev[0]:
            latest[ck] = (t, rec)
    if not n_hit:
        print(f"[{name}] no stats-known parses in the specstats cohort; "
              f"block omitted")
        return None

    groups: dict[tuple, list[dict]] = {}
    for (cls, spec, *_), (_, rec) in latest.items():
        groups.setdefault((cls, spec), []).append(rec)

    spec_out: dict[str, dict] = {}
    n_chars = 0
    for (cls, spec), recs in sorted(groups.items()):
        n = len(recs)
        n_chars += n
        if n < SPECSTATS_MIN_CHARS:
            continue                           # thin spec: omit, never guess
        stat_rows = [r["stats"] for r in recs]
        stats = list(SPECSTATS_CORE) + [
            s for s in SPECSTATS_EXTRA
            if sum(1 for r in stat_rows if s in r)
            >= SPECSTATS_EXTRA_MIN_SHARE * n]
        spec_out[f"{cls}|{spec}"] = {"n": n,
                                     "q": _stat_quantiles(stat_rows, stats)}
    if not spec_out:
        print(f"[{name}] every spec below {SPECSTATS_MIN_CHARS} stats-known "
              f"characters; specstats block omitted")
        return None

    # printed verbatim by the client -- window, key floor, n and coverage in
    # one line, per the feature contract
    cohort = (f"timed +{SPECSTATS_MIN_KEY}s and higher from the newest "
              f"{RETENTION_RESETS} weekly resets the site keeps; one record per "
              f"character (their latest parse); stats known for {n_hit:,} of "
              f"{n_cohort:,} parses ({n_hit / n_cohort:.0%}); values are "
              f"stat ratings as the character sheet read at the pull — "
              f"active consumables (flask, food) included; not percentages")
    block = {"cohort": cohort, "keyMin": SPECSTATS_MIN_KEY,
             "windowDays": SPECSTATS_WINDOW_DAYS, "specs": spec_out}
    size = len(json.dumps(block, separators=(",", ":")))
    print(f"[{name}] specstats: {len(spec_out)} specs from {n_chars:,} "
          f"characters ({n_hit:,} stats-known parses; "
          f"{size / 1024:.1f} KB)")
    return block


def spec_stats_frame(block: dict) -> "pd.DataFrame":
    """Flatten a specstats block to long-format rows (one per spec x stat x quantile)."""
    rows = []
    for key, e in block["specs"].items():
        cls, spec = key.split("|", 1)
        for stat, (p25, p50, p75) in e["q"].items():
            rows.append({"class": cls, "spec": spec,
                         "characters": e["n"], "stat": stat,
                         "p25": p25, "p50": p50, "p75": p75})
    return pd.DataFrame(rows)


# --- per-parse stats sidecar (site/stats.json.gz) ---------------------------
# The specstats block above is a fixed cohort; the client's filter-responsive
# distributions need the per-parse values themselves. They ship as a SIDECAR
# file rather than inside data.json.gz so the main payload does not grow: a
# packed Uint16 matrix, row-aligned with the payload's rows arrays (same df,
# same order -- emitted from one iteration over that df, which is the
# structural guarantee, and pinned by test).
SIDECAR_STATS = ("Intellect", "Agility", "Strength", "Crit", "Haste",
                 "Mastery", "Versatility", "Leech", "Speed", "Avoidance")
SIDECAR_CORE = 7               # first 7 of SIDECAR_STATS; the tertiaries
                               # (Leech/Speed/Avoidance) are the droppable tail
# 2026-09-06. The 4.0 MB cap was set on 2026-08-27 against a 3.2 MB document
# and never revisited while the payload went 440k -> 752k rows and the gear
# backfill took coverage 55% -> 64%. On 2026-09-02 both rungs of the two-rung
# ladder breached it, stats_sidecar() returned None, the caller unlinked
# site/stats.json.gz, and the client's live branch died: the Spec Frame's
# "Character stats" block silently fell back to the fixed build-time cohort,
# which by construction cannot follow the key/period/dungeon filters. The
# owner reported it as "as i adjust key levels, the stats don't seem to
# change at all" -- four days after it broke, because NONE of this reached
# build_health.txt (see the health() calls below, which is the other half of
# the fix).
#
# 4.0 MB was never a hosting or client limit: the same build happily ships a
# 6.12 MB builds.json.gz. The cap now sits below the builds sidecar's 7.5 and
# the TARGET is finally read rather than merely defined.
# Sized against a measured run of this packer at the live build's scale
# (751,748 rows / 482,935 covered): 10 stats = 7.2 MB, 7 core = 4.9 MB,
# 7 core windowed = 4.4, /8 = 3.5, /16 = 3.0. The target lands on the 7-core
# rung, which is lossless, whole-season and exactly what the block was
# showing before it broke; growth is absorbed by the window rung below it.
# 2026-09-06 21:43 IST: 4.97 MB after the catch-up, 30 KB under the target;
# the next rung is lossless but its DEGRADED line would be noise while the
# 3-reset window still excludes nothing. Room to stay whole-season a while.
# 2026-09-08 (owner: every run published, nothing hidden): with 1.6x rows the
# old 5.5/6.5 MB pair stepped the ladder to '7 stats /16, 3-reset window';
# 10 stats whole season measured 10.91 MB gz that day. The document is lazy
# (first frame open) and a degraded rung is now LABELLED on the page, but the
# labelled default must be the complete one.
SIDECAR_GZ_TARGET = 12_000_000  # step down the ladder above this
SIDECAR_GZ_CAP = 14_000_000    # never ship over this (builds.json.gz is 13.0)
# The coverage window of every rung IS the retention window. Bound to the
# constant, never a literal, so no rung can ever claim a span wider than the
# rows the build holds (2026-09-14: a "3-reset window" label survived one
# build over a 2-reset frame). On the retained frame it excludes nothing by
# construction; it exists so a standalone document still states a true window.
SIDECAR_WINDOW_RESETS = RETENTION_RESETS


def _sidecar_json(names, enc, n, vals, idx=None, scale=1,
                  layout="row", idxdelta=False, extra=None) -> str:
    """The sidecar document, exactly as published.

    data decodes to a little-endian Uint16Array of STORED values; a stored
    value times `scale` is the rating (scale defaults to 1, i.e. exact).
    0 is unknown/absent at every scale. "flaskcol": false says in-band that
    no trailing flask column is present, because an earlier layout carried
    one and the client tolerates both.

    Dense covers every payload row in order and is always row-major. Sparse
    covers only stats-known rows, with `idx` giving their payload row
    indices, and is COLUMN-major ("layout":"col"): all of stat 0 for the
    covered rows, then all of stat 1, and so on. Column-major groups values
    of like magnitude together, which is worth ~8% of the gzipped document;
    delta-coding `idx` ("idxdelta":true -- each entry the gap from the
    previous covered row rather than an absolute index) is worth a further
    ~0.9 MB at current coverage, because the gaps are small integers whose
    high bytes are all zero. Both are lossless. Every field is
    feature-detected by the client, so an older document still decodes.
    """
    obj = {"stats": list(names), "flaskcol": False, "enc": enc, "n": n,
           "layout": layout, "scale": int(scale),
           "data": base64.b64encode(
               np.ascontiguousarray(vals).astype("<u2").tobytes()).decode()}
    if idx is not None:
        out = np.asarray(idx, dtype="<u8")
        if idxdelta:
            out = np.diff(np.concatenate([[0], out]))
            obj["idxdelta"] = True
        obj["idx"] = base64.b64encode(out.astype("<u4").tobytes()).decode()
    if extra:
        obj.update(extra)       # window / stats_all: what the page prints
    return json.dumps(obj, separators=(",", ":"))


# --------------------------------------------------------------------------
# RETENTION — the dashboard holds the newest RETENTION_RESETS weekly resets
# --------------------------------------------------------------------------
# Owner, 2026-11-28: "start keeping 3 weeks of data (+3 days to accomodate
# resets)". (2026-09-14 to 2026-11-28 it was two weeks and a day of grace.)
#
# WHAT THE WINDOW IS. RETENTION_RESETS weekly resets per region, three since
# 2026-11-28: bucket 0 ("this reset"), bucket 1 ("last reset") and bucket 2
# (the one before), the unit the page already buckets by, so the window never
# cuts a reset in half or leaves a ragged extra chip. In wall clock that is
# 14.00 to just under 21.00 days per region, depending where the region sits
# in its own week -- NOT a flat twenty-one days; build_health.txt carries the
# span actually cut on (days_kept).
# RETENTION_MAX_AGE_DAYS is the ceiling on top: the reset cut is anchored to
# the DATA (below), so a long stall would drag it backwards; the floor is the
# policy, the reset alignment only the shape.
#
# THIS IS THE ONE PLACE ROWS LEAVE THE PUBLISHED FRAME, applied straight after
# the CSV is read: the payload, specstats, every sidecar and every health line
# see the same rows, so no two consumers can disagree about what the dashboard
# holds. Disk retention is a second, separate rail (the collector keeps a flat
# window strictly WIDER than anything this function can want, measured from
# the newest row on disk, not the wall clock) -- see scripts/retention.py.
#
# PER RUN, NOT PER ROW. A run is one dungeon instance with one start and one
# reset schedule; region is a property of the group that leaked to the player
# row, and 7 runs in today's seed carry two regions. Cut per row and such a
# roster is split across the boundary (the comps table then reports a 3-of-5
# composition as real). The region is decided once per run (modal known
# region; ties go to the EARLIEST cut, i.e. toward keeping) and the whole run
# passes or fails together. Measured on the seed: 0 split runs, 0 rows
# resurrected, exactly one orphan row leaving with its own roster.
#
# ANCHORED TO THE DATA, not the wall clock, like the sidecar windows: when
# collection stalls -- and it did, for 21 hours on 2026-09-13 -- a now-anchored
# window would slide past every row there is and blank the page instead of
# showing the newest resets it actually has. The anchor and the wall clock
# are BOTH shipped, so the page can bucket on the same instants the build cut
# on and say how far behind the newest run is.
#
# UNDATED rows are KEPT. A row whose started_at will not parse cannot be shown
# to be old, and deleting data on a missing field is how a parser bug turns
# into data loss. Their count is printed and shipped, so the exception can
# never grow unnoticed. (The former _sidecar_window's `.fillna(True)` did NOT
# keep them -- a NaT comparison is already False, not NA -- which is why every
# window in this file now goes through _window_mask below.)


def _retention_defaults() -> dict:
    return {
        "resets": RETENTION_RESETS, "max_age_days": RETENTION_MAX_AGE_DAYS,
        "rows_in": 0, "rows_out": 0, "runs_in": 0, "runs_out": 0,
        "dropped": 0, "runs_dropped": 0, "undated": 0,
        "runs_region_mixed": 0, "rows_region_overridden": 0,
        "cut": None, "days_kept": None, "oldest_kept": None, "oldest_seen": None,
        "anchor": None, "now": None, "lag_h": None,
        "floored": 0, "stale": False, "window_before_data": False, "held_from": None,
        "note": "",
        # measurements on the page that are NOT limited to the window, named
        # for whoever reads the payload (the page printed them with its
        # retention paragraph until 2026-11-26, user_prefs #45)
        "exceptions": [
            {"key": "rating", "what": "Player rating",
             "scope": "a Raider.IO season total (best run in each of the 8 "
                      "dungeons) over the whole season -- the one measurement "
                      "on this page not limited to the retained resets"},
            {"key": "talents", "what": "Talent trees",
             "scope": "the union of every talent allocation in the gear "
                      "records the collector still holds, not the current "
                      "filters"},
        ],
    }


RETENTION_INFO: dict = _retention_defaults()


def _started(df) -> "pd.Series":
    return pd.to_datetime(pd.to_numeric(df["started_at"], errors="coerce"),
                          unit="ms", errors="coerce").dt.tz_localize("UTC")


def _run_ids(df) -> "pd.Series":
    return df["report_code"].astype(str) + ":" + df["fight_id"].astype(str)


def _raw_regions(df) -> "pd.Series":
    """region per row, None where missing/blank. build() cleans NA to
    "Unknown" only AFTER retention, and pandas' StringDtype keeps NA through
    .astype(str) (sorted() then compares NA against str and raises), so the
    window must do its own normalisation and treat a missing region as
    "no vote", never as a region named "Unknown"."""
    reg = df["region"].astype(object).where(df["region"].notna(), None)
    return reg.map(lambda v: (str(v).strip() or None) if v is not None else None)


def _run_regions(df, ids, raw, cuts):
    """ONE region per run -> (runreg, runs_mixed, rows_overridden)."""
    known = pd.DataFrame({"id": ids.to_numpy(), "r": raw.to_numpy()}).dropna(subset=["r"])
    if len(known):
        votes = known.groupby(["id", "r"]).size().rename("n").reset_index()
        votes["cut"] = votes["r"].map(cuts)
        mode = (votes.sort_values(["id", "n", "cut", "r"],
                                  ascending=[True, False, True, True])
                     .drop_duplicates("id").set_index("id")["r"])
        runreg = ids.map(mode)
        mixed = int((known.groupby("id")["r"].nunique() > 1).sum())
    else:
        runreg = pd.Series([None] * len(df), index=df.index, dtype=object)
        mixed = 0
    runreg = runreg.astype(object).where(runreg.notna(), "Unknown")
    overridden = int((raw.notna() & (raw != runreg)).sum())
    return runreg, mixed, overridden


def _window_mask(df, resets: int, max_age_days: int | None = None, now=None):
    """The ONE window rule: (keep ndarray, facts) or (None, None) when off.

    Per region (reset_instants), per RUN (modal region), anchored to the
    newest plausible row, floored at max_age_days from the wall clock,
    undated rows kept. `now` is injectable for tests only.
    """
    if not resets or not len(df):
        return None, None
    st = _started(df)
    now = pd.Timestamp.now("UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
    plaus = st[st <= now]
    anchor = min(plaus.max(), now) if len(plaus) else now
    raw = _raw_regions(df)
    regions = sorted(set(raw.dropna().unique()) | {"Unknown"})
    inst = reset_instants(anchor, regions)
    back = pd.Timedelta(days=7 * (resets - 1))
    raw_cuts = {r: t - back for r, t in inst.items()}
    cuts, floor, stale, floored = dict(raw_cuts), None, False, 0
    if max_age_days:
        floor = now - pd.Timedelta(days=max_age_days)
        # A stall longer than the ceiling would empty the page. "No data
        # inside the policy window" is the honest answer, but blanking a live
        # dashboard on an outage is the owner's call, not the builder's: fall
        # back to the reset cut and SAY SO (stale, on every channel).
        stale = bool(anchor < floor)
        if not stale:
            cuts = {r: max(t, floor) for r, t in raw_cuts.items()}
            floored = sum(1 for r in raw_cuts if cuts[r] > raw_cuts[r])
    ids = _run_ids(df)
    runreg, mixed, overridden = _run_regions(df, ids, raw, cuts)
    cut = runreg.map(cuts)
    keep = ((st >= cut) | st.isna()).to_numpy()
    facts = {"st": st, "now": now, "anchor": anchor, "cuts": cuts,
             "raw_cuts": raw_cuts, "floor": floor, "stale": stale,
             "floored": floored, "ids": ids, "runreg": runreg,
             "mixed": mixed, "overridden": overridden}
    return keep, facts


def _window_cuts(df, resets: int, now=None) -> dict | None:
    """{region: ISO instant} the window starts at, or None when off."""
    _, f = _window_mask(df, resets, RETENTION_MAX_AGE_DAYS, now)
    if f is None:
        return None
    return {r: t.strftime(ISO_Z) for r, t in sorted(f["cuts"].items())}


def _sidecar_window(df, resets: int, now=None):
    """Boolean mask of rows inside the newest `resets` resets (the SAME rule
    as apply_retention: per run, data-anchored, floored, undated kept), or
    None when windowing is off. On the retained frame it is all True."""
    keep, _ = _window_mask(df, resets, RETENTION_MAX_AGE_DAYS, now)
    return keep


# --------------------------------------------------------------------------
# The Omnium Folio sidecar (folio.json.gz)
# --------------------------------------------------------------------------
# The collector stores, per player, raw counts of what a run's log shows of
# the Folio's runes (scripts/folio.py). Which rune a count means is decided
# HERE, from data/folio_runes.json, so a correction needs no run asked again.
# The document is row-aligned with the payload like the stats and builds
# sidecars (`n` is the contract), dense, one byte per node:
#
#   fl     bit0 the events came back whole: the node columns mean something
#          bit1 the damage table came back: bp means something
#          bit2 the events page was cut at its limit (the row is NOT known:
#               a rune missing from a cut page is not a rune not taken)
#   <key>  per node of the rune table, 1-based index into its runes, 0 = none
#          of them seen on a known row
#   bp     the Folio's damage as basis points of the player's damage, u16
#          little-endian, 65535 = unknown
#
# A row whose record shows two runes of one node keeps the one with more
# events and is counted (folio.conflicts). An id on a record that the table
# does not name is counted (folio.unmapped_ids), never guessed at. A node
# none of whose runes any known row of the payload shows is named on the
# health channel (folio.nodes_unseen): every id of the table has been seen in
# a log (scripts/folio.py), so a zero there is a finding, not a doubt, and
# the node ships like the others.
#
# A rune added to the table after collection began carries "since": the
# request version (folio.VERSION) that first asked for its ids. A record made
# by an older form of the request never asked for them, so its row is not
# known: "none seen" on a node may only be said of rows that were asked.
FOLIO_RUNES_FILE = ROOT / "data" / "folio_runes.json"
FOLIO_BP_UNKNOWN = 65535


def load_folio_runes(path=None) -> list[dict]:
    """The rune table's nodes, validated: [] when the file is missing or malformed."""
    try:
        doc = json.loads(pathlib.Path(path or FOLIO_RUNES_FILE).read_text())
        nodes = doc["nodes"]
        for nd in nodes:
            assert isinstance(nd["key"], str) and isinstance(nd["name"], str) and isinstance(nd["rest"], str)
            assert isinstance(nd.get("rest_leads", False), bool)
            assert 1 <= len(nd["runes"]) <= 250
            for r in nd["runes"]:
                assert isinstance(r["spell"], int) and isinstance(r["name"], str) and isinstance(r["icon"], str)
                assert isinstance(r["seen"], dict)
                assert all(k in ("a", "d", "h", "c") and isinstance(v, list) and all(isinstance(i, int) for i in v)
                           for k, v in r["seen"].items())
                assert isinstance(r.get("since", 1), int) and r.get("since", 1) >= 1
        assert len({nd["key"] for nd in nodes}) == len(nodes)
        assert not ({nd["key"] for nd in nodes} & {"fl", "bp"})
        return nodes
    except (OSError, ValueError, KeyError, TypeError, AttributeError, AssertionError):
        return []


def _folio_count(part, sid) -> int:
    """Events of one id in one part of a record: a/c hold counts, d/h hold [events, ...]."""
    v = part.get(str(sid)) if isinstance(part, dict) else None
    if isinstance(v, list):
        v = v[0] if v else 0
    return int(v) if _folio_number(v) and v > 0 else 0


def _folio_number(v) -> bool:
    """A finite int or float, never a bool: one corrupt value must cost one row, not the document."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _folio_whole(rec) -> bool:
    """The events of a record came back whole: the two count dicts are there and the page was not cut."""
    return (isinstance(rec, dict) and isinstance(rec.get("a"), dict) and isinstance(rec.get("d"), dict)
            and not rec.get("x"))


def folio_row(rec: dict, nodes: list[dict]) -> tuple[int, list[int], int | None, int]:
    """(flags, the code per node, the table's damage or None, conflicts) for one journal record."""
    cut = bool(rec.get("x"))
    v = rec.get("v", 1)
    v = v if isinstance(v, int) and not isinstance(v, bool) else 1
    # known: the events whole, and made by a form of the request that asked for every rune of the table
    known = _folio_whole(rec) and all(r.get("since", 1) <= v for nd in nodes for r in nd["runes"])
    t = rec.get("t")
    has_t = _folio_number(t) and t >= 0
    fl = int(known) | (int(has_t) << 1) | (int(cut) << 2)
    codes, conflicts = [], 0
    for nd in nodes:
        best, best_n, hits = 0, 0, 0
        if known:
            for j, r in enumerate(nd["runes"], 1):
                n = sum(_folio_count(rec.get(part), sid) for part, ids in r["seen"].items() for sid in ids)
                if n > 0:
                    hits += 1
                    if n > best_n:
                        best, best_n = j, n
        conflicts += int(hits > 1)
        codes.append(best)
    return fl, codes, (int(t) if has_t else None), conflicts


def folio_sidecar(df, journal: dict, name: str, nodes: list[dict] | None = None,
                  built: str | None = None) -> str | None:
    """The row-aligned Folio document, or None when there is nothing to ship.

    Walks df in payload order and looks each row's record up by the gear key,
    exactly as stats_sidecar does, so position i is row i of the payload.
    None (and a health line) when the rune table is unreadable or no row in
    the payload has a record: the page then has no Folio block at all.

    built: the payload's own "built" stamp. The page fetches this document
    lazily, possibly an hour and a build after it read the payload, and two
    builds can have the same row count; the page refuses a document whose
    stamp is not its payload's.
    """
    nodes = load_folio_runes() if nodes is None else nodes
    n = len(df)
    health(f"folio.rows={n}")
    health(f"folio.records={len(journal)}")
    if not nodes:
        health(f"[{name}] folio sidecar OMITTED: data/folio_runes.json is missing or malformed")
        print("::warning::data/folio_runes.json is missing or malformed; the site is published "
              "without the Omnium Folio", flush=True)
        return None
    named = {str(i) for nd in nodes for r in nd["runes"] for ids in r["seen"].values() for i in ids}
    fl = np.zeros(n, dtype=np.uint8)
    cols = {nd["key"]: np.zeros(n, dtype=np.uint8) for nd in nodes}
    bp = np.full(n, FOLIO_BP_UNKNOWN, dtype="<u2")
    dmg = df["damage_done"].tolist() if "damage_done" in df.columns else [None] * n
    with_rec = known = tabled = cut = conflicts = 0
    unmapped: Counter = Counter()
    for i, (code, fid, ch, sv) in enumerate(zip(
            df["report_code"], df["fight_id"], df["character"], df["server"])):
        rec = journal.get(_gear_key(code, fid, ch, sv))
        if rec is None:
            continue
        with_rec += 1
        f, codes, t, c = folio_row(rec, nodes)
        fl[i] = f
        for nd, v in zip(nodes, codes):
            cols[nd["key"]][i] = v
        known += f & 1
        cut += (f >> 2) & 1
        conflicts += c
        d = dmg[i]
        if t is not None and _folio_number(d) and d > 0:
            bp[i] = min(FOLIO_BP_UNKNOWN - 1, int(round(10000.0 * t / d)))
            tabled += 1
        else:
            fl[i] &= ~np.uint8(2)                  # no usable share: the bit is off
        for part in ("a", "d", "h", "c"):
            for k in (rec.get(part) or {}) if isinstance(rec.get(part), dict) else ():
                if k not in named:
                    unmapped[k] += 1
    health(f"folio.rows_with_record={with_rec}")
    health(f"folio.rows_known={known}")
    health(f"folio.rows_damage_known={tabled}")
    health(f"folio.rows_cut={cut}")
    health(f"folio.conflicts={conflicts}")
    health(f"folio.unmapped_ids={len(unmapped)}"
           + (" (" + ", ".join(f"{k}x{v}" for k, v in unmapped.most_common(8)) + ")" if unmapped else ""))
    if not with_rec:
        health(f"[{name}] folio sidecar OMITTED: no row in the payload has a Folio record")
        return None
    unseen = []
    for nd in nodes:
        col = cols[nd["key"]]
        shares = Counter(col[(fl & 1) == 1].tolist())
        health(f"folio.{nd['key']}=" + " ".join(
            f"{(nd['runes'][j - 1]['name'] if j else nd['rest']).replace(' ', '_')}:{shares.get(j, 0)}"
            for j in [*range(1, len(nd['runes']) + 1), 0]))
        if not any(v for k, v in shares.items() if k):
            unseen.append(nd["key"])
    health("folio.nodes_unseen=" + (",".join(unseen) or "none"))

    def b64(a):
        return base64.b64encode(a.tobytes()).decode()
    obj = {"v": 1, "n": n, **({"built": built} if built else {}),
           "window": _retention_header(df, SIDECAR_WINDOW_RESETS),
           "nodes": [{"k": nd["key"], "n": nd["name"], "rest": nd["rest"],
                      **({"rl": 1} if nd.get("rest_leads") else {}),
                      "r": [{"s": r["spell"], "n": r["name"], "ic": r["icon"]} for r in nd["runes"]]}
                     for nd in nodes],
           "cols": {"fl": b64(fl), **{nd["key"]: b64(cols[nd["key"]]) for nd in nodes}, "bp": b64(bp)}}
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _retention_header(df, resets: int) -> dict | None:
    """The `window` a sidecar header ships: retention's own cuts when a build
    has run (one source of truth for the page's 'covers parses since' line),
    else a freshly computed window for a standalone document (tests)."""
    if RETENTION_INFO.get("cut"):
        return {"resets": RETENTION_INFO["resets"], "cut": RETENTION_INFO["cut"],
                "max_age_days": RETENTION_INFO["max_age_days"]}
    wc = _window_cuts(df, resets)
    return {"resets": resets, "cut": wc, "max_age_days": RETENTION_MAX_AGE_DAYS} if wc else None


def _retention_note() -> str:
    """The sentence payload.retention.note carries (the page printed it until
    2026-11-26, user_prefs #45). Policy FIRST, then this build's
    counts as a trailing clause omitted when zero: once the collector prunes,
    'dropped' is 0 in steady state and a dropped-led sentence would read as
    'nothing was removed' at the exact moment removal became permanent."""
    i = RETENTION_INFO
    note = (f"the newest {i['resets']} weekly resets per region, nothing older "
            f"than {i['max_age_days']} days")
    if i.get("stale"):
        note += (" -- STALE: the newest run held is older than that ceiling, so "
                 f"the newest {i['resets']} resets on file are shown instead")
    if i.get("dropped"):
        note += (f"; this build set aside {i['dropped']:,} older parses "
                 f"({i['runs_dropped']:,} runs)")
    if i.get("undated"):
        note += f"; {i['undated']:,} undated parses kept"
    return note


def apply_retention(df: pd.DataFrame, name: str, now=None) -> pd.DataFrame:
    """Rows inside the newest RETENTION_RESETS resets, per region, per run."""
    RETENTION_INFO.clear()
    RETENTION_INFO.update(_retention_defaults())
    RETENTION_INFO["rows_in"] = int(len(df))
    RETENTION_INFO["runs_in"] = int(_run_ids(df).nunique()) if len(df) else 0
    keep, f = _window_mask(df, RETENTION_RESETS, RETENTION_MAX_AGE_DAYS, now)
    if keep is None:
        RETENTION_INFO.update(rows_out=int(len(df)), runs_out=RETENTION_INFO["runs_in"])
        RETENTION_INFO["note"] = _retention_note()
        return df
    out = df[keep]
    st = f["st"]
    kept_dates = st[keep].dropna()
    seen_dates = st.dropna()
    earliest_cut = min(f["cuts"].values())
    RETENTION_INFO.update(
        rows_out=int(len(out)), dropped=int(len(df) - len(out)),
        runs_out=int(f["ids"][keep].nunique()),
        runs_dropped=int(f["ids"].nunique() - f["ids"][keep].nunique()),
        undated=int(st.isna().sum()),
        runs_region_mixed=int(f["mixed"]), rows_region_overridden=int(f["overridden"]),
        cut={r: t.strftime(ISO_Z) for r, t in sorted(f["cuts"].items())},
        days_kept={r: round((f["anchor"] - t).total_seconds() / 86400, 2)
                   for r, t in sorted(f["cuts"].items())},
        oldest_kept=(kept_dates.min().strftime(ISO_Z) if len(kept_dates) else None),
        oldest_seen=(seen_dates.min().strftime(ISO_Z) if len(seen_dates) else None),
        anchor=f["anchor"].strftime(ISO_Z), now=f["now"].strftime(ISO_Z),
        lag_h=round((f["now"] - f["anchor"]).total_seconds() / 3600, 1),
        floored=int(f["floored"]), stale=bool(f["stale"]),
        # the window reaches back before the oldest row the source holds:
        # a young season, or a pruner that ate rows this build wanted. Only
        # detectable here, before the rows are gone.
        window_before_data=bool(len(seen_dates) and seen_dates.min() > earliest_cut),
        # where the journals begin, while any region's cut is earlier than
        # that (retention.HELD_FROM): the oldest reset is part-filled there.
        # NOT oldest_seen: the collector buys the few never-fetched runs of
        # the pruned days, so the oldest row sits before the data begins.
        held_from=(HELD_FROM if HELD_FROM and pd.Timestamp(HELD_FROM) > earliest_cut else None),
    )
    RETENTION_INFO["note"] = _retention_note()
    span = ", ".join(f"{r} {t[5:10]}" for r, t in RETENTION_INFO["cut"].items())
    days = ", ".join(f"{r} {d:g}d" for r, d in RETENTION_INFO["days_kept"].items())
    print(f"[{name}] retention: newest {RETENTION_RESETS} resets kept "
          f"({days}; ceiling {RETENTION_MAX_AGE_DAYS}d"
          + (f", floored {f['floored']} region(s)" if f["floored"] else "")
          + (", STALE anchor" if f["stale"] else "")
          + f") — {len(out):,} of {len(df):,} rows "
          f"({RETENTION_INFO['dropped']:,} older rows, "
          f"{RETENTION_INFO['runs_dropped']:,} runs set aside); cut at {span}; "
          f"anchor {RETENTION_INFO['anchor']} ({RETENTION_INFO['lag_h']:g} h behind now)"
          + (f"; {RETENTION_INFO['undated']:,} undated rows kept"
             if RETENTION_INFO["undated"] else "")
          + (f"; {f['mixed']:,} runs carried more than one region"
             if f["mixed"] else ""), flush=True)
    return out


def _gaps_in_window(gaps: list) -> tuple[list, int]:
    """Collection-outage annotations (data/collection_gaps.json, a hand-kept
    archive that is never pruned) only mean something while the window still
    holds hours they cover; past that they are a claim about rows the page no
    longer has. Keep a gap whose end is at or after the EARLIEST regional cut
    (so one straddling the boundary stays); a missing or unparseable end is
    KEPT, the same rule undated rows get. FAILS OPEN (publishes everything)
    when no cut is known. Returns (published, suppressed)."""
    cuts = RETENTION_INFO.get("cut") or {}
    if not cuts or not isinstance(gaps, list):
        return (gaps if isinstance(gaps, list) else []), 0
    floor = pd.to_datetime(min(cuts.values()), utc=True)
    keep = []
    for g in gaps:
        if not isinstance(g, dict):
            continue
        end = pd.to_datetime(g.get("to"), utc=True, errors="coerce")
        if pd.isna(end) or end >= floor:
            keep.append(g)
    return keep, len(gaps) - len(keep)


def stats_sidecar(df, journal, name: str, enc: str | None = None,
                  cap: int = SIDECAR_GZ_CAP,
                  target: int = SIDECAR_GZ_TARGET) -> str | None:
    """Per-parse stat ratings, packed for the client's typed arrays.

    Emitted by walking df in row order, so index i in the decoded matrix IS
    row i of the payload's rows arrays -- never a separate join that could
    drift. Both encodings are built at every rung and the one that gzips
    smaller ships (enc forces one, for tests).

    The ladder degrades LOSSLESSLY first -- drop the tertiary stats, then
    shorten the coverage window -- and only then quantises, because a
    quantised rung makes every printed number a multiple of the step and
    that is visible to the reader. Whatever rung ships, it ships: total
    omission blinds the Character stats block completely (it falls back to a
    fixed cohort that ignores every filter), so "nothing" is the last resort
    and it is announced on the published health channel, not to stdout.

    Returns the JSON document as a string (the caller gzips it), or None
    when the journal offers no stats at all, or when even the poorest rung
    breaches the hard cap.
    """
    per_row: list[tuple[int, dict]] = []
    for i, (code, fid, ch, sv) in enumerate(zip(
            df["report_code"], df["fight_id"],
            df["character"], df["server"])):
        rec = journal.get(_gear_key(code, fid, ch, sv))
        if rec is not None:
            per_row.append((i, rec))
    if not per_row:
        health(f"[{name}] stats sidecar: no stats in the gear journal; "
               f"OMITTED -- the Character stats block falls back to the "
               f"fixed build-time cohort and stops following the filters")
        return None
    n = len(df)

    # one walk of the journal, at full precision; every rung below is a cheap
    # transform of this matrix rather than a second walk
    full = np.zeros((len(per_row), len(SIDECAR_STATS)), dtype="<u4")
    all_idx = np.zeros(len(per_row), dtype="<u8")
    for j, (i, rec) in enumerate(per_row):
        st = rec["stats"]
        for k, nm in enumerate(SIDECAR_STATS):
            full[j, k] = min(max(int(round(st.get(nm, 0))), 0), 0xFFFF)
        all_idx[j] = i

    windows: dict[int, np.ndarray] = {}

    def covered(resets: int):
        """(matrix, payload row indices) for a rung's coverage window."""
        if not resets:
            return full, all_idx
        if resets not in windows:
            mask = _sidecar_window(df, resets)
            windows[resets] = (np.ones(n, dtype=bool) if mask is None
                               else np.asarray(mask, dtype=bool))
        keep = windows[resets][all_idx]
        return full[keep], all_idx[keep]

    def make_doc(names, scale, resets) -> str:
        cols = len(names)
        mat, idx = covered(resets)
        vals = mat[:, :cols]
        if scale > 1:
            # round to nearest, but never quantise a KNOWN rating down to 0:
            # 0 is the unknown sentinel and has to stay reserved
            q = (vals + scale // 2) // scale
            vals = np.where((q == 0) & (vals > 0), 1, q)
        vals = vals.astype("<u2")
        hdr = {"stats_all": list(SIDECAR_STATS)}
        win_hdr = _retention_header(df, resets)
        if win_hdr:
            hdr["window"] = win_hdr
        sparse = _sidecar_json(names, "sparse", n, vals.T, idx,
                               scale=scale, layout="col", idxdelta=True, extra=hdr)
        if enc == "sparse":
            return sparse
        dense_m = np.zeros((n, cols), dtype="<u2")
        dense_m[idx] = vals
        dense = _sidecar_json(names, "dense", n, dense_m, scale=scale, extra=hdr)
        if enc == "dense":
            return dense
        gz_d = len(gzip.compress(dense.encode(), 6))
        gz_s = len(gzip.compress(sparse.encode(), 6))
        return dense if gz_d <= gz_s else sparse

    W = SIDECAR_WINDOW_RESETS
    core = SIDECAR_STATS[:SIDECAR_CORE]
    # (stat names, quantisation step, coverage window in resets). Every rung
    # covers the same window -- the retention window -- so the ladder now
    # degrades by stats first and quantisation second, never by shortening
    # the window (that rung could only ever have disagreed with retention).
    ladder = [(SIDECAR_STATS, 1, W), (core, 1, W), (core, 8, W), (core, 16, W)]

    def rung_label(r) -> str:
        names, scale, resets = r
        return (f"{len(names)} stats"
                + ("" if scale == 1 else f" /{scale}")
                + (f" over the newest {resets} resets" if resets else " over every retained row"))

    def gz(d: str) -> int:
        return len(gzip.compress(d.encode(), 9))

    rung = ladder[0]
    doc = make_doc(*rung)
    sizes = [(rung, gz(doc))]
    for nxt in ladder[1:]:
        if sizes[-1][1] <= target:
            break
        health(f"[{name}] stats sidecar {sizes[-1][1] / 1e6:.2f} MB gz is over "
               f"the {target / 1e6:.1f} MB target; stepping down to "
               f"{rung_label(nxt)}")
        rung = nxt
        doc = make_doc(*rung)
        sizes.append((rung, gz(doc)))
    cov = len(covered(rung[2])[1])
    # The whole ladder, on the PUBLISHED channel. The 2026-09-02 outage was
    # invisible for four days because every one of these lines used to be a
    # bare print() into a job log that ages out.
    health(f"[{name}] stats sidecar: {cov:,}/{n:,} rows covered "
           f"({100 * cov / max(1, n):.0f}%), ladder: "
           + " | ".join(f"{rung_label(r)} -> {sz / 1e6:.2f} MB"
                        for r, sz in sizes)
           + f" || SHIPPED {rung_label(rung)} at {sizes[-1][1] / 1e6:.2f} MB "
             f"(target {target / 1e6:.1f}, hard cap {cap / 1e6:.1f})")
    if sizes[-1][1] > cap:
        health(f"[{name}] stats sidecar OMITTED: even {rung_label(rung)} is "
               f"{sizes[-1][1] / 1e6:.2f} MB gz, over the {cap / 1e6:.1f} MB "
               f"hard cap -- the Character stats block loses its live data "
               f"source and falls back to the fixed build-time cohort, which "
               f"does NOT follow the key/period/dungeon filters")
        print(f"::error::stats sidecar NOT shipped ({sizes[-1][1] / 1e6:.2f} MB "
              f"gz over a {cap / 1e6:.1f} MB cap); the Character stats block "
              f"is frozen at the build-time cohort. See build_health.txt",
              flush=True)
        return None
    # A degraded rung is a DEFECT taken deliberately, not a tradeoff quietly
    # banked -- the same discipline the builds sidecar got on 2026-09-03.
    #
    # Measured against the CORE rung, not the fullest one. Leech/Speed/
    # Avoidance are the declared droppable tail (SIDECAR_CORE) and shedding
    # them is routine housekeeping, not damage; warning about it on every
    # build would make the alarm permanent, and a permanent alarm is a broken
    # alarm. What IS damage: a shortened coverage window or quantised
    # ratings, both of which change what the reader sees.
    baseline = (core, 1, 0)
    if rung != ladder[0] and rung != baseline:
        lost = []
        if len(rung[0]) < len(core):
            lost.append("no " + "/".join(core[len(rung[0]):]))
        if rung[2]:
            lost.append(f"coverage cut to the newest {rung[2]} resets")
        if rung[1] > 1:
            lost.append(f"ratings quantised to steps of {rung[1]} -- every "
                        f"printed number is a multiple of {rung[1]}")
        msg = "; ".join(lost)
        health(f"[{name}] stats sidecar DEGRADED: {msg}")
        print(f"::warning::stats sidecar degraded -- {msg} (full document "
              f"{sizes[0][1] / 1e6:.2f} MB gz against a {target / 1e6:.1f} MB "
              f"target; see build_health.txt)", flush=True)
    return doc


# --- per-spec "best players" meta aggregates (builds, trinkets, ...) --------
# One generic engine, per the builds-research vision in the feature contract:
# an aggregate is a DIMENSION -- a name, an extractor turning a journal
# record into the string values a character exhibits, and how many top
# entries to keep. Adding a future aggregate (per-slot items, bonus rolls,
# hero nodes, ...) is one line in SPECMETA_DIMS, not a subsystem. Every
# dimension is split into the same two skill bands automatically and shares
# the specstats cohort discipline (window, key floor, timed, per-character
# dedup) via _specstats_cohort.
SPECMETA_ENTRY_MIN = 3        # characters behind an entry before it ships
# "top" band: characters at/above this quantile of the spec's per-character
# best cohort DPS -- a quantile over CHARACTERS, so the band is a true
# quartile of who is shown (ranking by parse percentile instead lets
# best-of-many-parses push half the characters over the line)
SPECMETA_TOP_QUANTILE = 0.75
# Retail equipment order; 12/13 are the trinket slots. Positions are the one
# thing the journal keeps positionally (see compact_gear), and gear_sets'
# warning about trusting indices stands -- a wrong index here fails soft as
# implausible item shares, which the first real run's output shows at once.
TRINKET_SLOTS = (12, 13)


def _dim_builds(rec):
    b = rec.get("build")
    return [b] if b else None


def _dim_trinkets(rec):
    g = rec.get("gear")
    if not isinstance(g, list):
        return None
    return sorted({str(it["id"]) for i in TRINKET_SLOTS if i < len(g)
                   for it in [g[i]] if isinstance(it, dict) and it.get("id")})


def _dim_enchants(rec):
    g = rec.get("gear")
    if not isinstance(g, list):
        return None
    # slot-qualified ("15:7008"), so the same mechanism serves per-slot
    # research later without re-journaling anything
    return [f"{i}:{it['ench']}" for i, it in enumerate(g)
            if isinstance(it, dict) and it.get("ench")]


def _dim_gems(rec):
    g = rec.get("gear")
    if not isinstance(g, list):
        return None
    return sorted({str(gm) for it in g if isinstance(it, dict)
                   for gm in (it.get("gems") or []) if gm})


SPECMETA_DIMS = (("builds", _dim_builds, 3),
                 ("trinkets", _dim_trinkets, 5),
                 ("enchants", _dim_enchants, 5),
                 ("gems", _dim_gems, 5))


def _tree_blob(tree) -> str | None:
    """The canonical serialization a tree hashes over: nodes with a truthy
    id as "id:rank" (null rank = 0), sorted by id, joined "|". Also the
    canonical selection-set serialization for §1.7 "sel" emission — one
    definition, so identity and selections can never disagree."""
    if not isinstance(tree, list) or not tree:
        return None
    nodes = sorted((int(n["id"]), int(n.get("rank") or 0))
                   for n in tree if isinstance(n, dict) and n.get("id"))
    if not nodes:
        return None
    return "|".join(f"{i}:{r}" for i, r in nodes)


def _tree_build_id(tree) -> str | None:
    """Canonical build identity for a talent tree, as a short visible hash.

    Production journals carry talents.tree only — talentImportString never
    appears in real WCL summaries (430,507/430,507 records checked) — so
    builds are identified by the tree itself: nodes sorted by id, serialized
    "id:rank" (null rank = 0) joined with "|", md5 hex truncated to 12
    chars, prefixed "t:" so the value can never be mistaken for a pasteable
    import string. Node order in the journal is presentation order and must
    not matter; a rank change is a different build.
    """
    blob = _tree_blob(tree)
    if blob is None:
        return None
    return "t:" + hashlib.md5(blob.encode()).hexdigest()[:12]


def _record_build_id(tal) -> str | None:
    """One record's build identity: the verbatim import string when the
    journal carries one, else the tree hash. The single definition the meta
    reader and the trait pass share -- they must never disagree."""
    build = tal.get("talentImportString") if isinstance(tal, dict) else None
    if isinstance(build, str) and build:
        return build
    return _tree_build_id(tal.get("tree") if isinstance(tal, dict) else None)


def meta_from_gear_journal() -> dict[tuple, dict]:
    """(report, fight, character, server) -> {"build": ..., "gear": ...}.

    The raw material for the meta dimensions: the build identity and the
    compact per-slot gear list exactly as journaled (items keep
    id/ilvl/set/ench/gems/bonus, so a future dimension slices this same
    record without a new reader or a re-collection). build is the verbatim
    talentImportString where one exists, else the _tree_build_id hash of
    talents.tree (hashed here at read time — trees are never retained), else
    None. Records carrying neither build nor gear are skipped; duplicate
    keys keep the last copy, matching the journal's append-and-supersede
    contract.
    """
    shapes = {"string": 0, "tree": 0, "neither": 0}
    src = GEAR_JOURNAL if GEAR_JOURNAL.exists() else GEAR_EXPORT
    if not src.exists():
        return {}
    opener = gzip.open if src.suffix == ".gz" else open
    out: dict[tuple, dict] = {}
    with opener(src, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue                       # tolerate a torn trailing line
            build = _record_build_id(rec.get("talents"))
            # ":" is outside the import-string alphabet, so the prefix test
            # can never misclassify a real string as a hash
            shapes["neither" if build is None
                   else "tree" if build.startswith("t:")
                   else "string"] += 1
            gear = rec.get("gear")
            if not isinstance(gear, list):
                gear = None
            if build is None and gear is None:
                continue
            out[_gear_key(rec.get("report_code"), rec.get("fight_id"),
                          rec.get("character"), rec.get("server"))] = {
                "build": build, "gear": gear}
    print(f"[journal] build identities: {shapes['string']:,} import "
          f"strings, {shapes['tree']:,} tree hashes, {shapes['neither']:,} "
          f"without either")
    return out


def spec_meta_block(df, started, timed, name: str, journal=None):
    """Per-spec top builds / trinkets / enchants / gems for the spec frame.

    Same cohort and per-character dedup as specstats. Each dimension is
    reported per skill band -- "all" characters, and "top": the top quartile
    of the spec's characters ranked by their best cohort parse's DPS
    (omitted below SPECSTATS_MIN_CHARS characters, like a thin spec). Per
    band: d = characters the dimension is observable for
    (its share denominator) and e = the top entries, each {v, n, dps}: v
    indexes the spec's "vals" string pool (talent loadout strings, item and
    gem ids, "slot:enchantId"), n = characters exhibiting the value, dps =
    the median DPS of those characters' latest parses. The journal stores no
    item names, so ids ship and the client names them. Entries backed by
    fewer than SPECMETA_ENTRY_MIN characters are dropped, never shown thin.

    Returns None when the journal carries no builds or gear at all -- the
    payload key is then absent, feature-detected like rating.
    """
    if journal is None:
        journal = meta_from_gear_journal()
    if not journal:
        print(f"[{name}] no builds/gear in the gear journal; "
              f"specmeta block omitted")
        return None
    ok = _specstats_cohort(df, started, timed)
    n_cohort = int(ok.sum())
    if not n_cohort:
        print(f"[{name}] no parses in the specmeta cohort; block omitted")
        return None

    dps_col = pd.to_numeric(df["dps"], errors="coerce")
    best: dict[tuple, float] = {}       # a character's best cohort DPS
    latest: dict[tuple, tuple] = {}     # their latest journal-known parse
    n_hit = 0
    for sel, t, dps, cls, spec, ch, sv, rg, code, fid in zip(
            ok, started, dps_col, df["class"], df["spec"], df["character"],
            df["server"], df["region"], df["report_code"], df["fight_id"]):
        if not sel or pd.isna(dps):
            continue
        ck = (cls, spec, str(ch), str(sv), str(rg))
        if float(dps) > best.get(ck, -1.0):
            best[ck] = float(dps)
        rec = journal.get(_gear_key(code, fid, ch, sv))
        if rec is None:
            continue
        n_hit += 1
        prev = latest.get(ck)
        if prev is None or t > prev[0]:
            latest[ck] = (t, rec, float(dps))
    if not latest:
        print(f"[{name}] no journal-known parses in the specmeta cohort; "
              f"block omitted")
        return None

    groups: dict[tuple, list] = {}
    for ck, (t, rec, dps) in latest.items():
        groups.setdefault(ck[:2], []).append((rec, dps, best[ck]))

    spec_out: dict[str, dict] = {}
    for (cls, spec), chars in sorted(groups.items()):
        n = len(chars)
        if n < SPECSTATS_MIN_CHARS:
            continue                           # thin spec: omit, never guess
        cut = float(np.quantile([c[2] for c in chars],
                                SPECMETA_TOP_QUANTILE))
        top = [c for c in chars if c[2] >= cut]
        bands = [("all", chars)]
        if len(top) >= SPECSTATS_MIN_CHARS:
            bands.append(("top", top))
        pool: list[str] = []
        pidx: dict[str, int] = {}

        def vid(v: str) -> int:
            if v not in pidx:
                pidx[v] = len(pool)
                pool.append(v)
            return pidx[v]

        dims_out: dict[str, dict] = {}
        for dname, extract, keep in SPECMETA_DIMS:
            per_band: dict[str, dict] = {}
            for bname, members in bands:
                d = 0
                cnt: dict[str, int] = {}
                dvals: dict[str, list] = {}
                for rec, dps, _ in members:
                    vals = extract(rec)
                    if vals is None:
                        continue               # dimension unobservable here
                    d += 1
                    for v in set(vals):
                        cnt[v] = cnt.get(v, 0) + 1
                        dvals.setdefault(v, []).append(dps)
                ranked = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
                entries = [{"v": vid(v), "n": c,
                            "dps": int(round(float(np.median(dvals[v]))))}
                           for v, c in ranked[:keep]
                           if c >= SPECMETA_ENTRY_MIN]
                if entries:
                    per_band[bname] = {"d": d, "e": entries}
            # a "top" band cannot outlive "all": its counts are a subset
            if per_band.get("all"):
                dims_out[dname] = per_band
        if not dims_out:
            continue
        entry = {"n": n, "ntop": len(top), "vals": pool, "dims": dims_out}
        # what kind of value the builds dim carries: "t:"-prefixed tree
        # hashes cannot be pasted into the game, so the client suppresses
        # copy affordances off this flag (per-value, "t:" itself decides)
        bvals = [pool[e["v"]] for band in dims_out.get("builds", {}).values()
                 for e in band["e"]]
        if bvals:
            entry["bkind"] = ("hash" if all(v.startswith("t:")
                                            for v in bvals) else "string")
        spec_out[f"{cls}|{spec}"] = entry
    if not spec_out:
        print(f"[{name}] every spec below {SPECSTATS_MIN_CHARS} journal-known "
              f"characters; specmeta block omitted")
        return None

    cohort = (f"timed +{SPECSTATS_MIN_KEY}s and higher from the newest "
              f"{RETENTION_RESETS} weekly resets the site keeps; one record per "
              f"character (their latest parse); builds/gear known for "
              f"{n_hit:,} of {n_cohort:,} parses ({n_hit / n_cohort:.0%}); "
              f"the top band is the top quartile of each spec's characters "
              f"by their best parse's DPS within that spec")
    block = {"cohort": cohort, "bands": ["all", "top"],
             "dims": [dn for dn, _, _ in SPECMETA_DIMS], "specs": spec_out}
    size = len(json.dumps(block, separators=(",", ":")))
    print(f"[{name}] specmeta: {len(spec_out)} specs, "
          f"{sum(len(s['vals']) for s in spec_out.values())} pooled values "
          f"({n_hit:,} journal-known parses; {size / 1024:.1f} KB)")
    return block


# --- builds sidecar (site/builds.json.gz) — blueprint §1, pinned ------------
# The Character Screen's data layer: per-row slot items, enchants and talent
# build as tiny per-spec-vocab indices, column-major, plus the vocabularies
# themselves (names resolved from the committed caches scripts/fetch_names.py
# maintains — this file NEVER fetches; missing caches degrade to null names).
# Interface is change-controlled by fleet/blueprints/builds_tab.md §1: emit
# exactly that shape.
BUILDS_SLOTS = (0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)
BUILDS_BIG_SLOTS = frozenset((12, 13, 15, 16))   # trinkets + weapons
BUILDS_ITEM_CAP, BUILDS_ITEM_CAP_BIG = 24, 40
BUILDS_ENCH_CAP, BUILDS_BUILD_CAP = 15, 40       # 15 = nibble-bound
BUILDS_ESLOT_MIN_SHARE = 0.01   # a slot ships an enchant column when >=1%
                                # of gear-known records carry an ench there
# §1.8: an item vocab entry ships "iup" only at this many DISTINCT
# (character, server) wearers. Was 20 while iup measured an entry against ITS
# OWN modal item level, where a dozen people made a percent sign meaningless.
# Since 2026-09-09 the baseline is the SLOT's modal item level (owner:
# "upgrade lean should be slot based, not item based"), so an entry's iup is
# an exact count of its wearers above a line the whole slot shares -- small
# entries are honest contributions, not estimates, and excluding them would
# bias the slot aggregate rather than protect it. The floor is now only about
# the PER-ITEM column in the fold-out, so it matches the client's own display
# floor (CS_ENTRY_MIN = 3): an entry too small to be listed by name needs no
# percentage beside it.
BUILDS_IUP_MIN_WEARERS = 3
# DIAGNOSTICS ONLY (scripts/diag_lean_baseline.py). False restores the
# pre-2026-09-09 rule -- each piece its own baseline -- so a diagnostic can
# print both numbers side by side on the real journal. Production never
# touches it; the slot baseline is the definition the page states.
_SLOT_BASELINE = True
# set by builds_sidecar() when WOWLOGS_DEBUG_TALLIES is in the environment:
# {(spec key, slot index): {(item id, emb): distinct wearers}}, which is the
# weight the client applies to each entry's iup. Off by default so a normal
# build keeps nothing alive after the call.
_DEBUG_TALLIES = None
# Sizing (§1.4). The 3.0 MB target was UNREACHABLE: the lowest non-refusing
# rung measured 3.29 MB gz at level 6, so the ladder bottomed out on every run
# and shipped the most degraded document it can build — halved item caps AND no
# enchants — while still overshooting. Every slot's vocabulary then saturated at
# 12/20 and the truncated remainder (14-31% of wearers, larger than the top
# named item on the diverse slots) became the tile's "winner". Measured against
# the live document, re-serialised byte-exactly and with the whole zero bucket
# spread over the restored tail (an upper bound): full caps 24/40 = 3.90 MB gz
# L6, 18/30 = 3.76 MB, 12/20 = 3.29 MB. 4.3 MB clears full caps with 0.40 MB of
# slack and still leaves 1.10 MB (22%) under the hard cap, so the ladder stays a
# live safety net rather than dead code. The hard cap does NOT move: it is what
# keeps the character screen from vanishing entirely.
# 4.3 MB left the shipped document at 4.27 -- 30 KB of headroom, i.e. the next
# thing that grows the sidecar silently costs the enchant block again (the
# ladder trades it away first). Part 2 of the upgrade surface adds a per-entry
# field, so the headroom is taken BEFORE that lands rather than discovered by
# its absence. 4.7 keeps 300 KB under the 5.0 MB hard cap, which is the rung
# that refuses to ship at all.
# RAISED 2026-09-03 after the ladder bottomed out in production and shipped
# the most degraded document it can build -- no enchants AND 12/20 item caps,
# i.e. the exact "other / none" tiles the owner reported on 2026-08-30, back
# again and silently. What grew is COVERAGE, not the season: the backfill took
# gear coverage 55% -> 64% and the full rung went 4.31 -> 6.07 MB in a day.
# The old 4.7/5.0 pair could not ship a full document at that coverage, so the
# ladder stopped being a safety net and became the normal path.
# These numbers buy days, not weeks (the document grows ~0.6 MB/day at the
# current row rate), which is what BUILDS_WINDOW_RESETS below is for.
# 2026-09-06 21:43 IST: the day's ~30k-run catch-up took the full document
# to 6.51 MB, the ladder dropped the enchant block, and the Enchants pane
# went blank -- the third time. Target raised to sit under the unchanged
# 7.5 cap; BUILDS_WINDOW_RESETS starts excluding rows on 2026-09-08 and is
# the lever that actually bounds this.
# 2026-09-08: at 1.6x rows the full rung (caps 24/40, builds 40, en=y)
# measured 10.26 MB and the LOWEST rung 7.57 MB -- over the old 7.5 MB cap,
# so no builds sidecar shipped at all and the Character screen went dark
# (fleet finding S2). Sized so the full rung ships; the window (3 resets)
# bounds the document, so it grows with weekly volume, not with the season.
BUILDS_GZ_TARGET = 11_500_000
BUILDS_GZ_CAP = 13_000_000
# The sidecar's coverage window IS the retention window, bound to the constant
# so it can never drift above it again (2026-09-14: a "3 resets" header shipped
# over a 2-reset frame and the Character screen claimed coverage the page did
# not have). apply_retention() is the one place rows are dropped; on the
# retained frame this mask is all True and exists so a standalone document
# (tests) still states a true window. Undated rows stay covered.
BUILDS_WINDOW_RESETS = RETENTION_RESETS

NAMES_ITEMS = ROOT / "data" / "names_items.json"
NAMES_ENCHANTS = ROOT / "data" / "names_enchants.json"
CRAFTED_IDS = ROOT / "data" / "crafted_ids.json"
EMB_MARKERS = ROOT / "data" / "emb_markers.json"
EMB_IDENTITY = ROOT / "data" / "emb_identity.json"
EMB_ITEMS = ROOT / "data" / "emb_items.json"
EMB_OVERRIDES = ROOT / "data" / "emb_overrides.json"
NAMES_ICONS = ROOT / "data" / "names_icons.json"
ICONS_SRC = ROOT / "data" / "processed" / "icons"


def _load_json(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _name_caches():
    """The fetch_names.py caches, id-keyed by int. Missing or torn files
    degrade to empty — every name then ships null and the client falls back
    to #id links; the build itself never fetches and never fails on this."""
    items = {int(k): v for k, v in _load_json(NAMES_ITEMS, {}).items()
             if str(k).isdigit() and isinstance(v, dict)}
    enchs = {int(k): v for k, v in _load_json(NAMES_ENCHANTS, {}).items()
             if str(k).isdigit()}
    crafted = {v for v in _load_json(CRAFTED_IDS, []) if isinstance(v, int)}
    markers = {int(v) for v in _load_json(EMB_MARKERS, [])
               if isinstance(v, int) or str(v).isdigit()}
    icons = {int(k): v for k, v in _load_json(NAMES_ICONS, {}).items()
             if str(k).isdigit() and isinstance(v, str) and v}
    return items, enchs, crafted, _emb_cfg(), markers, icons


def _emb_cfg() -> dict:
    """The embellishment identity map (v3): the db2-derived id set, its
    names, the intrinsically-embellished items, and the run diagnostics
    fetch_names recorded -- with data/emb_overrides.json (HUMAN ONLY) at
    top precedence over both ids and names. Every part degrades to empty:
    no identity map simply means every embellished item falls into the one
    generic bucket, which is the previous behaviour, never a wrong name."""
    doc = _load_json(EMB_IDENTITY, {})
    if not isinstance(doc, dict):
        doc = {}
    ov = _load_json(EMB_OVERRIDES, {})
    if not isinstance(ov, dict):
        ov = {}
    names = {int(k): v for k, v in (doc.get("names") or {}).items()
             if str(k).isdigit() and isinstance(v, str) and v}
    ids = {v for v in (doc.get("ids") or []) if isinstance(v, int)}
    for k, v in (ov.get("names") or {}).items():
        if str(k).isdigit() and isinstance(v, str) and v:
            names[int(k)] = v                  # human wins
            ids.add(int(k))
    ids |= {v for v in (ov.get("ids") or []) if isinstance(v, int)}
    intrinsic = {int(k) for k in _load_json(EMB_ITEMS, {})
                 if str(k).isdigit()}
    run = doc.get("run") if isinstance(doc.get("run"), dict) else {}
    return {"ids": ids, "names": names, "intrinsic": intrinsic, "run": run,
            "overrides": len(ov.get("names") or {}) + len(ov.get("ids") or [])}


def sync_icons(name: str) -> None:
    """Publish the collector-downloaded icon images under site/ and docs/.

    Copies only new or changed files and NEVER deletes: the icon set is
    grow-only (like the caches feeding it), and a deletion here would 404
    tiles on pages already open in browsers. Missing source directory means
    icon collection has not run yet -- nothing to do, not an error.
    """
    if not ICONS_SRC.is_dir():
        return
    srcs = sorted(p for p in ICONS_SRC.iterdir() if p.is_file())
    copied = 0
    for d in SITE_DIRS:
        dest_dir = d / "icons"
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src in srcs:
            dest = dest_dir / src.name
            if dest.exists() and dest.stat().st_size == src.stat().st_size:
                continue
            shutil.copyfile(src, dest)
            copied += 1
    if copied:
        print(f"[{name}] icons: {copied} new/changed copies published "
              f"({len(srcs)} in the store)")


# --- talent trees (site/talents.json.gz) — blueprint §1.7 -------------------
TRAIT_GEOMETRY = ROOT / "data" / "trait_geometry.json"
NAMES_SPELLS = ROOT / "data" / "names_spells.json"


def _trait_caches():
    """fetch_traits.py's caches: (geometry, spells). Missing files degrade
    to empty -- no talents doc, no sel annotations, never an error."""
    geo = _load_json(TRAIT_GEOMETRY, {})
    if not isinstance(geo, dict) or not isinstance(geo.get("trees"), dict):
        geo = {}
    spells = {k: v for k, v in _load_json(NAMES_SPELLS, {}).items()
              if isinstance(v, dict)}
    return geo, spells


def _trait_journal_pass(wanted: dict[str, set],
                        traits: dict[str, dict] | None = None
                        ) -> dict[str, dict]:
    """One extra walk over the raw journal for talent-tree material.

    Per "Class|Spec": the modal WCL spec id, the union of TraitNodeENTRY ids
    its players ever allocated (the journal's talents.tree ids are entry
    ids -- verified against hero_talent_map and wago's TraitNodeXTraitNode-
    Entry), and, for the build identities listed in `wanted`, the canonical
    selection blob. For hash-identified builds every record of a hash
    serializes to the same blob by construction (the hash IS the blob's
    md5); a string-identified build could vary, so the modal blob wins and
    any variance is counted and reported by the caller.

    traits: the material gear_journal_pass() retained (per spec key: the
    specid Counter, the entry union and EVERY build's blob Counter); when
    given, the answer is derived from it -- same shape, same values, no
    walk -- with the sel entries restricted to `wanted` exactly as the walk
    restricts them. None walks the journal (the pre-single-pass path, kept
    as the oracle the equivalence test compares against).
    """
    out: dict[str, dict] = {}
    if traits is not None:
        for sk, o in traits.items():
            w = wanted.get(sk)
            out[sk] = {
                "specid": (o["specid"].most_common(1)[0][0]
                           if o["specid"] else None),
                "entries": set(o["entries"]),
                "sel": {b: Counter(c) for b, c in o["sel"].items()
                        if w and b in w},
            }
        return out
    src = GEAR_JOURNAL if GEAR_JOURNAL.exists() else GEAR_EXPORT
    if not src.exists():
        return out
    opener = gzip.open if src.suffix == ".gz" else open
    with opener(src, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue                       # tolerate a torn trailing line
            tal = rec.get("talents")
            if not isinstance(tal, dict):
                continue
            tree = tal.get("tree")
            blob = _tree_blob(tree)
            sk = f"{rec.get('class')}|{rec.get('spec')}"
            o = out.setdefault(sk, {"specid": Counter(), "entries": set(),
                                    "sel": {}})
            spec_id = tal.get("specID")
            if isinstance(spec_id, int) and spec_id:
                o["specid"][spec_id] += 1
            if blob is None:
                continue
            for part in blob.split("|"):
                o["entries"].add(int(part.split(":", 1)[0]))
            if sk in wanted:
                build = _record_build_id(tal)
                if build in wanted[sk]:
                    o["sel"].setdefault(build, Counter())[blob] += 1
    for o in out.values():
        o["specid"] = (o["specid"].most_common(1)[0][0]
                       if o["specid"] else None)
    return out


def _node_entries(entries: dict) -> dict[str, list]:
    """node id -> its entry ids sorted numerically. THE one ordering both
    the talents doc's per-node "es" lists and _sel_pairs' entry indexes are
    defined over -- they must never disagree."""
    out: dict[str, list] = {}
    for eid in sorted(entries, key=int):
        out.setdefault(str(entries[eid][0]), []).append(eid)
    return out


def _tiered_nodes(geo: dict) -> set:
    """Node ids of TraitNode.Type 1: one talent bought in TIERS, each tier an
    entry of its own (in 12.1 the four-rank capstone at the foot of every
    spec tree, tiers of 1, 2 and 1 ranks). A log lists one entry per tier
    reached -- 269,731 of 271,772 logged ones on 2026-11-21 carried all three,
    ranks 1+2+1 -- so the node's rank is the SUM and its options are not a
    choice. Read as a choice node, a full 4/4 capstone drew as "2/2" and two
    builds that differed only in it drew identically."""
    return {int(n) for t in (geo or {}).get("trees", {}).values()
            for n, g in t.get("nodes", {}).items() if g[2] == 1}


def _sel_pairs(blob: str, entries: dict, node_entries: dict,
               tiered: set | None = None) -> list:
    """Canonical selection blob -> [[nodeId, rank], ...] via the geometry
    entry->node mapping. A CHOICE node (>1 entries) carries a third element:
    the picked entry's index within _node_entries order, matching the
    talents doc's "es" list. Unmapped entry ids are dropped (the client dims
    what it cannot light) and duplicate nodes keep the higher rank -- except
    on a TIERED node (see _tiered_nodes), whose rank is the sum of its
    entries' ranks and which carries no option index."""
    tiered = tiered or set()
    nodes: dict[int, tuple] = {}
    for part in blob.split("|"):
        eid, rank = part.split(":", 1)
        ent = entries.get(eid)
        if ent:
            nid = int(ent[0])
            if nid in tiered:
                nodes[nid] = (nodes.get(nid, (0, None))[0] + int(rank), None)
                continue
            eids = node_entries.get(str(nid), [])
            idx = eids.index(eid) if len(eids) > 1 else None
            old = nodes.get(nid)
            if old is None or int(rank) > old[0]:
                nodes[nid] = (int(rank), idx)
    return [[n, r] if i is None else [n, r, i]
            for n, (r, i) in sorted(nodes.items())]


def talents_doc(name: str, usage: dict | None = None,
                traits: dict | None = None,
                variant: str | None = None) -> str | None:
    """The lazy talent-tree document (caller gzips it), or None.

    usage: a _trait_journal_pass result to reuse; traits: the material from
    gear_journal_pass() to derive one from without a walk (build() passes
    it). With neither, the journal is walked here.

    Per spec key: the class pane, the spec pane and the observed hero trees
    of its class tree, each as {"nodes":[{"id","x","y","r","n","ic","t"}],
    "edges":[[a,b],...]} with true db2 grid positions. Node membership is
    the union of nodes the spec's players ever allocated (journal-wide;
    with hundreds of thousands of records the viable tree is covered) --
    hero nodes split off by their TraitSubTreeID, the rest split class-vs-
    spec at the largest PosX gap, which is how the two pages are laid out
    in the data. Names/icons come from the spell cache (icons live in the
    shared self-hosted store); missing names ship null.

    THE UNION IS NOT TRUSTED ON ITS OWN (owner, 2026-11-21: "the talent
    build for devourer ... seems wider than other specs like rogue"). A
    record is labelled with the spec Warcraft Logs gives the player, and a
    few of them carry another spec's talents; one such record is enough to
    put that spec's whole tree into the union. Measured on the live
    document that day: Devourer's spec pane held 95 nodes of which 57 were
    not Devourer's, and five more specs were wrong the same way (Beast
    Mastery 59, Devastation 31, Restoration Shaman 30, Vengeance 28,
    Protection Warrior 28), each also showing a third hero tree it cannot
    take. So a node is drawn for a spec only if the GAME shows it to that
    spec (fetch_traits.py's "vis", from TraitCond), and a hero tree only if
    the spec's own hero-tree selector offers it. The same rule gives every
    spec its OWN class pane: a class tree holds variants only some specs
    see (20 of Monk's and Paladin's 73 class nodes), and the shared pane
    drew them all for everyone. Two finer points, from the review of the
    change: a hero tree two specs can take holds one node per spec at the
    same place, and the other spec's is left out where this spec has its
    own; and every node left out is counted, also one the game gives the
    spec without showing it (a log does not list those for the spec, so
    one that turns up came with a mislabelled record). A v1 geometry cache knows none of
    this and the document is built as before; it is never read as "nothing
    is hidden".

    A "classes" + "classRef" indirection dedupes the class pane when it
    saves real gzipped bytes -- both variants are measured and the smaller
    ships, loudly.
    """
    geo, spells = _trait_caches()
    if not geo:
        print(f"[{name}] no trait geometry cache; talents doc omitted")
        return None
    if usage is None:
        usage = _trait_journal_pass({}, traits)
    if not usage:
        print(f"[{name}] no talent trees in the journal; talents doc omitted")
        return None
    entries = geo.get("entries", {})
    subtrees = geo.get("subtrees", {})
    node_entries = _node_entries(entries)  # node -> its entry ids, stable

    def tree_obj(tid: str, nids: list[int]) -> dict:
        tgeo = geo["trees"][tid]
        nodes_out = []
        for nid in sorted(nids):
            g = tgeo["nodes"][str(nid)]
            eids = node_entries.get(str(nid), [])
            tier = g[2] == 1               # one talent in tiers: ranks add up
            r = (sum(int(entries[e][1]) for e in eids) if tier and eids
                 else max((int(entries[e][1]) for e in eids), default=1))
            n = ic = None
            if eids:
                e0 = entries[eids[0]]
                sp = spells.get(str(e0[2])) or {}
                n = e0[3] or sp.get("n")
                ic = sp.get("ic")
            node = {"id": nid, "x": g[0], "y": g[1], "r": r, "n": n,
                    "ic": ic, "t": g[2]}
            if eids:
                # wowhead /spell= link target; choice nodes list every
                # option in _node_entries order (sel's third element indexes
                # into this list)
                node["s"] = int(e0[2])
                if len(eids) > 1 and not tier:
                    node["es"] = [
                        {"s": int(entries[e][2]),
                         "n": entries[e][3]
                              or (spells.get(str(entries[e][2])) or {})
                              .get("n"),
                         "ic": (spells.get(str(entries[e][2])) or {})
                               .get("ic")}
                        for e in eids]
            nodes_out.append(node)
        keep = set(nids)
        edges = [e for e in tgeo["edges"] if e[0] in keep and e[1] in keep]
        return {"nodes": nodes_out, "edges": edges}

    # Which tree does a spec belong to? The journal's talents payload carries
    # ONLY "tree" in practice -- 430,507/430,507 records have exactly that key,
    # no specID and no import string -- so the WCL spec id the geometry's
    # "specs" map is keyed by is simply never there, and keying off it omitted
    # the whole document. Identify the tree by ENTRY MEMBERSHIP instead: the
    # tree holding the most of the entries this spec's players actually
    # allocated. specID stays a fast path for journals that do carry it.
    node_of = {eid: str(ent[0]) for eid, ent in entries.items()}

    def tree_for(u) -> str | None:
        sid = u.get("specid")
        if sid:
            tid = str(geo.get("specs", {}).get(str(sid), ""))
            if tid in geo["trees"]:
                return tid
        best, best_n = None, 0
        for tid, tg in geo["trees"].items():
            n = sum(1 for e in u["entries"] if node_of.get(str(e)) in tg["nodes"])
            if n > best_n:
                best, best_n = tid, n
        return best

    per_spec: dict[str, dict] = {}
    class_panes: dict[str, tuple] = {}     # cls -> (tid, set of node ids)
    n_by_overlap = 0
    key_sid = {k: int(s) for s, k in (geo.get("spec_keys") or {}).items()
               if str(s).isdigit()}
    foreign: dict[str, int] = {}           # spec key -> nodes left out
    n_blind = 0                            # specs the cache could not judge
    blind: dict[str, str] = {}             # spec key -> why not
    for sk in sorted(usage):
        u = usage[sk]
        tid = tree_for(u)
        if tid and not u.get("specid"):
            n_by_overlap += 1
        tgeo = geo["trees"].get(tid) if tid else None
        if not tgeo or not u["entries"]:
            continue
        used_nodes = {int(entries[str(e)][0]) for e in u["entries"]
                      if str(e) in entries
                      and str(entries[str(e)][0]) in tgeo["nodes"]}
        if not used_nodes:
            continue
        # who the game shows each node to (None = the cache cannot say)
        sid = key_sid.get(sk)
        vis = tgeo.get("vis")
        if vis is None:
            why_blind = "the geometry cache holds no game tables"
        elif sid is None:
            why_blind = "the game tables know no spec by this name"
        elif str(geo.get("specs", {}).get(str(sid))) != str(tid):
            why_blind = "its logged talents sit on another tree than its own"
        else:
            why_blind = None
        if why_blind:
            sid = vis = None
            blind[sk] = why_blind
        # a shared hero tree holds one node per spec at the same place (the
        # Frostfire keystone is one node for Fire and another for Frost): the
        # twin a spec sees stands at (subtree, x, y)
        seen_at: set = set()
        if vis is not None:
            seen_at = {(g[3], g[0], g[1]) for n, g in tgeo["nodes"].items()
                       if g[3] and (n not in vis or sid in vis[n])}
        own_sub: set | None = None
        if vis is not None:
            own_sub = {int(entries[e][5])
                       for n, g in tgeo["nodes"].items()
                       if g[2] == 3 and (n not in vis or sid in vis[n])
                       for e in node_entries.get(n, [])
                       if len(entries[e]) > 5 and entries[e][5]} or None
        hero: dict[int, list] = {}
        rest = []
        n_foreign = 0
        for nid in used_nodes:
            st = tgeo["nodes"][str(nid)][3]
            if st:
                if own_sub is not None and st not in own_sub:
                    n_foreign += 1         # a hero tree this spec cannot take
                    continue
                g = tgeo["nodes"][str(nid)]
                if (vis is not None and str(nid) in vis
                        and sid not in vis[str(nid)]
                        and (g[3], g[0], g[1]) in seen_at):
                    # the other spec's node of a hero tree both can take,
                    # where this spec has its own at the same place. Hero
                    # nodes cannot be judged by "vis" alone: it names no
                    # Augmentation on either of that spec's hero trees.
                    n_foreign += 1
                    continue
                hero.setdefault(st, []).append(nid)
            elif (vis is not None and str(nid) in vis
                  and sid not in vis[str(nid)]):
                # another spec's talent, or a class-tree variant it never
                # sees. This includes a node the game GIVES the spec without
                # showing it (Restoration Druid's 82241) and the other spec's
                # twin above: a combat log does not list either for the spec
                # that does not see it (0 of 40 listed builds, for every such
                # node, 2026-11-21 -- the armory does list them, a log does
                # not), so one that turns up came with a mislabelled record
                # and is counted like the rest.
                n_foreign += 1
                continue
            else:
                rest.append(nid)
        if n_foreign:
            foreign[sk] = n_foreign
        if vis is None:
            n_blind += 1
        # class page left, spec page right, separated by the largest X gap
        xs = sorted({tgeo["nodes"][str(n)][0] for n in rest})
        cut = None
        if len(xs) > 1:
            gaps = [(xs[i + 1] - xs[i], xs[i + 1]) for i in range(len(xs) - 1)]
            g, at = max(gaps)
            cut = at if g >= 900 else None
        cls_nodes = [n for n in rest
                     if cut is None or tgeo["nodes"][str(n)][0] < cut]
        spec_nodes = [n for n in rest if n not in set(cls_nodes)]
        cls = sk.split("|", 1)[0]
        ck = class_panes.setdefault(cls, (tid, set()))
        if ck[0] == tid:
            ck[1].update(cls_nodes)
        per_spec[sk] = {"tid": tid, "cls_nodes": set(cls_nodes),
                        "judged": vis is not None, "sid": sid,
                        "spec": tree_obj(tid, spec_nodes),
                        "hero": {subtrees.get(str(st), f"#{st}"):
                                 tree_obj(tid, nids)
                                 for st, nids in sorted(hero.items())}}
    if not per_spec:
        print(f"[{name}] no spec matched the trait geometry "
              f"({len(usage)} specs in the journal pass, "
              f"{len(geo.get('trees', {}))} trees, "
              f"{len(entries)} entries in the geometry); talents doc omitted")
        return None
    if n_by_overlap:
        print(f"[{name}] talent trees: {n_by_overlap}/{len(per_spec)} specs "
              f"identified by entry overlap (no specID in the journal)")
    if n_blind:
        whys = Counter(blind[sk] for sk in per_spec if sk in blind)
        print(f"[{name}] talent trees: {n_blind}/{len(per_spec)} specs drawn "
              f"from the observed union alone -- "
              + "; ".join(
                  f"{w}: " + (f"all {c}" if c == len(per_spec) else ", ".join(
                      sorted(k for k in per_spec if blind.get(k) == w)[:8]))
                  for w, c in whys.most_common())
              + (" (run fetch_traits.py --refresh)"
                 if "the geometry cache holds no game tables" in whys else ""))
    if foreign:
        print(f"[{name}] talent trees: nodes allocated under a spec's label "
              f"that the game does not show that spec, left out of its "
              f"panes: " + ", ".join(f"{k} {v}" for k, v in sorted(
                  foreign.items(), key=lambda kv: (-kv[1], kv[0]))))
    talents_doc.foreign = dict(foreign)    # for build_health.txt
    talents_doc.blind = n_blind
    # A judged spec's class pane = every node of the class's shared pane that
    # the GAME shows it -- not only the ones its own players took. "Nobody
    # playing this spec took the talent" must not read as "the spec cannot":
    # an unpopular class talent stays on the tree, unlit, as it always was.
    for sk, v in per_spec.items():
        ctid, cn = class_panes[sk.split("|", 1)[0]]
        if v["judged"] and ctid == v["tid"]:
            cvis = geo["trees"][v["tid"]]["vis"]
            v["cls_nodes"] = {n for n in cn if str(n) not in cvis
                              or v["sid"] in cvis[str(n)]}

    # variant A: each spec carries its own class pane
    doc_a = {"v": 1, "trees": {
        sk: {"class": tree_obj(v["tid"], sorted(v["cls_nodes"])),
             "spec": v["spec"], "hero": v["hero"]}
        for sk, v in per_spec.items()}}
    # variant B: one shared class pane per class, referenced by name
    # (the shared pane is the union of what each spec of the class sees; a
    #  spec that does not see all of it lists the rest in "cx" and the page
    #  leaves those out -- absent "cx" = the whole pane, as before)
    def by_ref(sk, v):
        cls = sk.split("|", 1)[0]
        o = {"classRef": cls, "spec": v["spec"], "hero": v["hero"]}
        tid, nids = class_panes[cls]
        if tid == v["tid"]:
            # only where the game's own table was read: without it, "this
            # spec's players never took the node" is not "it cannot"
            cx = sorted(nids - v["cls_nodes"]) if v["judged"] else []
            if cx:
                o["cx"] = cx
        else:                              # a second tree for this class:
            o = {"class": tree_obj(v["tid"], sorted(v["cls_nodes"])),
                 "spec": v["spec"], "hero": v["hero"]}   # its own pane
        return o

    doc_b = {"v": 1, "classes": {
        cls: tree_obj(tid, sorted(nids))
        for cls, (tid, nids) in sorted(class_panes.items())},
        "trees": {sk: by_ref(sk, v) for sk, v in per_spec.items()}}
    ja = json.dumps(doc_a, separators=(",", ":"))
    jb = json.dumps(doc_b, separators=(",", ":"))
    gz_a, gz_b = (len(gzip.compress(ja.encode(), 6)),
                  len(gzip.compress(jb.encode(), 6)))
    print(f"[{name}] talents doc: {len(per_spec)} specs; per-spec class "
          f"panes {gz_a / 1024:.0f} KB gz vs classRef {gz_b / 1024:.0f} KB "
          f"gz -> {'classRef' if gz_b < gz_a else 'per-spec'}")
    if variant in ("per-spec", "classRef"):   # forced, for tests
        return ja if variant == "per-spec" else jb
    return jb if gz_b < gz_a else ja


def builds_sidecar(df, journal, name: str, enc: str | None = None,
                   target: int = BUILDS_GZ_TARGET,
                   cap: int = BUILDS_GZ_CAP,
                   traits: dict | None = None) -> str | None:
    """The Builds sidecar document (caller gzips it), or None when nothing
    is coverable or the ladder refuses to ship.

    traits: gear_journal_pass()'s retained talent material; when given the
    §1.7 selection pass is answered from it instead of a journal walk.

    One walk over df in payload row order — the same alignment discipline as
    stats_sidecar, never a separate join. A covered row is a journal record
    (meta_from_gear_journal) holding a gear list or an import string; its
    fl byte says which (bit0 gear, bit1 build). Row values are 1-based
    indices into the row's OWN spec vocabulary (0 = other/empty), enchants
    nibble-packed over the measured eslots. Vocab entries are split by
    embellishment identity — an item id worn plain and embellished is two
    entries — and annotated cr/emb/ilvl/n from the fetch_names caches.

    Ladder, loud at every rung: ship the smaller of dense/sparse at full
    caps; over the target, drop the enchant columns and vocab (eslots ships
    [] so the client's array check passes and the enchant section simply
    feature-detects off); still over, step the item caps down 24/40 -> 18/30
    -> 12/20; over the hard cap, ship nothing. Enchants go BEFORE the item
    vocabulary because a truncated item vocabulary does not merely hide
    entries — it pools them into an "other / none" bucket that can outrank
    every real item on a slot.
    """
    builds_sidecar.usage = None      # trait-pass result, reused by build()
    if not journal:
        print(f"[{name}] no builds/gear in the gear journal; "
              f"builds sidecar omitted")
        return None
    item_names, ench_names, crafted, embc, emb_markers, icon_names = \
        _name_caches()
    emb_ids, emb_names = embc["ids"], embc["names"]
    emb_intrinsic = embc["intrinsic"]
    EMB: Counter = Counter()
    emb_labels: Counter = Counter()
    emb_cfgs: set[tuple] = set()       # distinct (item id, bonus tuple)

    def emb_of(item: dict):
        """Embellishment identity for a journaled item, or None.

        Embellished iff the bonus list hits a MARKER id (the Embellished
        limit-category bonus, data/emb_markers.json) or the item is one of
        the intrinsically-embellished items. IDENTITY is then set
        membership against the db2-derived identity set -- never a walk,
        never a guess:
          * exactly one identity id, named  -> that bonus id (the vocab
            entry splits per embellishment, which is the point)
          * an identity id present but unnamed, or a marker with no
            identity id -> -1, the one generic bucket ("embellished")
          * TWO identity ids -> -1 and a CONFLICT count. Two is impossible
            under ItemLimitCategory 512 Quantity=2, so it is evidence the
            model broke, not a tie to break; v2 picked sorted()[0] here,
            and a smallest-id pick is a miniature of the v1 bug.
        Non-identity bonus ids (stat missives, sparks, quality and ilvl
        bonuses) can never split identity because they are not in the set.
        """
        bonus = item.get("bonus")
        if not isinstance(bonus, list):
            bonus = []          # an intrinsic item needs no bonus list
        marked = any(b in emb_markers for b in bonus)
        if crafted and item.get("id") in crafted:
            emb_cfgs.add((item["id"], tuple(bonus)))     # AUDIT population
        if not marked and item.get("id") not in emb_intrinsic:
            return None
        hits = [b for b in bonus if b in emb_ids]
        if len(hits) > 1:
            EMB["conflict"] += 1
            EMB["marked"] += 1
            return -1
        EMB["marked"] += 1
        if len(hits) == 1 and emb_names.get(hits[0]):
            EMB["named"] += 1
            emb_labels[emb_names[hits[0]]] += 1
            return hits[0]
        EMB["known_unnamed" if hits else "unidentified"] += 1
        return -1

    # ---- the one df-order walk: parse each covered row once
    n = len(df)
    # (payload i, "Class|Spec", slotkeys, enchs, build, fl, (ch, sv)).
    # The wearer identity rides along for §1.8: iup is a share of DISTINCT
    # wearers, and a 40-key grinder must not vote forty times. Transient
    # only -- two references per covered row, nothing on the wire.
    # ONE window rule for the whole build (see apply_retention): the same
    # per-run, data-anchored, floored, undated-keeping mask, so this sidecar
    # can never cover a row the payload dropped or drop one it kept.
    win_dropped = 0
    win = _sidecar_window(df, BUILDS_WINDOW_RESETS)
    win_hdr = _retention_header(df, BUILDS_WINDOW_RESETS)
    rows_c = []
    gear_known = 0
    ench_hits: Counter = Counter()
    gkey: Counter = Counter()      # gear-item key presence, for the eslots diagnostic
    for i, (code, fid, ch, sv, cls, spec) in enumerate(zip(
            df["report_code"], df["fight_id"], df["character"],
            df["server"], df["class"], df["spec"])):
        if win is not None and not win[i]:
            win_dropped += 1
            continue
        rec = journal.get(_gear_key(code, fid, ch, sv))
        if rec is None:
            continue
        gear = rec.get("gear")
        build = rec.get("build")
        fl = (1 if isinstance(gear, list) else 0) | (2 if build else 0)
        if not fl:
            continue
        slotkeys: list[tuple | None] = [None] * len(BUILDS_SLOTS)
        enchs: dict[int, int] = {}
        if isinstance(gear, list):
            gear_known += 1
            for k, s in enumerate(BUILDS_SLOTS):
                it = gear[s] if s < len(gear) else None
                if isinstance(it, dict) and it.get("id"):
                    slotkeys[k] = (it["id"], emb_of(it), it.get("ilvl"))
            for s, it in enumerate(gear):
                if not isinstance(it, dict):
                    continue
                gkey["items"] += 1
                for _k in ("ilvl", "set", "ench", "gems", "bonus"):
                    if it.get(_k):
                        gkey[_k] += 1
                if it.get("ench"):
                    ench_hits[s] += 1
                    enchs[s] = it["ench"]
        rows_c.append((i, f"{cls}|{spec}", slotkeys, enchs, build, fl,
                       (ch, sv)))
    if not rows_c:
        print(f"[{name}] no journal-covered payload rows; "
              f"builds sidecar omitted")
        return None
    eslots = sorted(s for s, c in ench_hits.items()
                    if c >= BUILDS_ESLOT_MIN_SHARE * max(gear_known, 1))
    # The Enchants pane has been silently empty in production. eslots is
    # MEASURED, so an empty list has two very different causes and the log
    # never said which: the journal carries no enchant at all (the collector's
    # field is absent from WCL's payload -- the same class of finding as the
    # missing talent import strings and specIDs), or it carries some but no
    # slot clears the 1% bar. Say which, with the numbers, whenever the pane
    # would ship empty.
    if not eslots:
        floor = BUILDS_ESLOT_MIN_SHARE * max(gear_known, 1)
        top = ", ".join(f"slot {s}: {c:,}"
                        for s, c in ench_hits.most_common(5)) or "none"
        health(f"[{name}] NO ENCHANT COLUMNS -- the Enchants pane will be empty. "
              f"{gkey['items']:,} gear items over {gear_known:,} gear-known rows; "
              f"per-item key presence ilvl={gkey['ilvl']:,} set={gkey['set']:,} "
              f"ench={gkey['ench']:,} gems={gkey['gems']:,} bonus={gkey['bonus']:,}. "
              f"Slot floor is {BUILDS_ESLOT_MIN_SHARE:.0%} = {floor:,.0f}; "
              f"best slots: {top}")

    # ---- per-spec tallies over ALL journal-known rows of the spec (per the
    # contract: vocab counts are df-wide, not lens- or cohort-sliced)
    tallies: dict[str, dict] = {}
    for _, sk, slotkeys, enchs, build, fl, who in rows_c:
        t = tallies.setdefault(sk, {
            "it": [Counter() for _ in BUILDS_SLOTS],
            "flat": [Counter() for _ in BUILDS_SLOTS],
            # §1.8: ident -> {(character, server): ilvl}, FIRST observation
            # wins. Was a flat list of parses; deduping to wearers is what
            # makes iup a share of players rather than a share of logs, and
            # it makes the existing "ilvl" median per-character (see health).
            "ilvl": [{} for _ in BUILDS_SLOTS],
            "en": {s: Counter() for s in eslots},
            "bld": Counter()})
        for k, key in enumerate(slotkeys):
            if key is None:
                continue
            ident = key[:2]                       # (item id, emb identity)
            t["it"][k][ident] += 1
            # the SAME tally with embellishment identity collapsed back to
            # one generic bucket: the only way to predict, rather than
            # discover, which doll tiles the identity split moves
            t["flat"][k][(key[0], None if key[1] is None else -1)] += 1
            if key[2]:
                t["ilvl"][k].setdefault(ident, {}).setdefault(who, key[2])
        for s in eslots:
            if s in enchs:
                t["en"][s][enchs[s]] += 1
        if build:
            t["bld"][build] += 1

    # ---- §1.8 fail-closed uniqueness gate, decided ONCE over the FULL
    # uncapped tallies so a ladder rung can never flip the verdict.
    #
    # iup is a percentage over ONE piece's wearers. If two vocab entries in
    # the same (spec, slot) are the same item split by something the client
    # cannot see, each percentage is computed over an arbitrary half of that
    # piece's population and is confidently wrong rather than absent. So the
    # emitter refuses to write iup AT ALL -- it does not warn only, and it
    # does not fail the build.
    #
    # 2026-09-09: the SLOT-baseline change makes the split harmless to the
    # AGGREGATE -- a weighted mean of two halves against one common line is
    # the whole -- but the fold-out still prints iup per item, and there a
    # split piece would show two different numbers for what the reader reads
    # as one piece. The gate stays, for that column.
    #
    # The partition key is (item id, EMITTED emb display value), not the raw
    # identity id. Two reasons, both load-bearing:
    #  * (spec, slot, id) alone is NOT the invariant. Embellishment identity
    #    v3 splits one crafted piece into plain / named / generic entries on
    #    purpose -- 392 such groups exist in the live document and every one
    #    is legitimate. A gate on the bare id would suppress iup forever, on
    #    correct data, silently. That is the failure this project keeps
    #    having, so it is spelled out here rather than left to be rediscovered.
    #  * the DISPLAY value is what the client partitions by, and
    #    emb_names.get(emb) or "embellished" can in principle collapse two
    #    distinct identity ids onto one reagent name. That collapse is exactly
    #    the ambiguity worth catching, and only the emitted value catches it.
    iup_ok = True
    iup_bad: list[tuple] = []
    iup_cols = 0
    for sk in sorted(tallies):
        for k, s_ in enumerate(BUILDS_SLOTS):
            iup_cols += 1
            seen: set = set()
            for (iid, emb) in tallies[sk]["it"][k]:
                dk = (iid, None if emb is None
                      else (emb_names.get(emb) or "embellished"))
                if dk in seen:
                    iup_ok = False
                    iup_bad.append((sk, s_, iid, dk[1]))
                seen.add(dk)

    # §1.7: selection sets for the emitted top builds -- one extra journal
    # pass keyed by the full-cap ranking (a superset of every ladder rung);
    # emission needs the geometry's entry->node mapping, so no geometry
    # cache simply means no sel keys (feature-detected client-side)
    geo, _ = _trait_caches()
    wanted = {sk: {s for s, _ in
                   sorted(t["bld"].items(),
                          key=lambda kv: (-kv[1], kv[0]))[:BUILDS_BUILD_CAP]}
              for sk, t in tallies.items() if t["bld"]}
    usage = _trait_journal_pass(wanted, traits) if wanted else {}
    builds_sidecar.usage = usage
    sel_by: dict[tuple, list] = {}
    geo_entries = geo.get("entries", {}) if geo else {}
    # The game's import string for every listed build (owner, 2026-11-21:
    # "add a button to export talents for a selected talent build"). A log
    # carries no string, so it is written here from the logged tree in the
    # game's own format (talent_string.py). Only where the game's tables say
    # the tree IS a loadout of that spec: anything else -- a v1 geometry
    # cache, a tree of another spec, an entry the tables do not know -- gets
    # no string and the page offers no button. Never a guessed one.
    imp_by: dict[tuple, str] = {}
    imp_no: Counter = Counter()
    if geo_entries:
        n_var = 0
        geo_node_entries = _node_entries(geo_entries)
        tiered = _tiered_nodes(geo)
        key_sid = {k: int(s) for s, k in (geo.get("spec_keys") or {}).items()
                   if str(s).isdigit()}
        for sk, o in usage.items():
            stree = (talent_string.SpecTree.of(geo, key_sid[sk])
                     if sk in key_sid else None)
            for build, blobs in o["sel"].items():
                if len(blobs) > 1:
                    n_var += 1
                blob = blobs.most_common(1)[0][0]
                pairs = _sel_pairs(blob, geo_entries, geo_node_entries, tiered)
                if pairs:
                    sel_by[(sk, build)] = pairs
                if not build.startswith("t:"):
                    continue               # the build IS its own string
                if stree is None:
                    imp_no["the geometry cache has no game tables for the spec"] += 1
                    continue
                try:
                    picked, why = talent_string.loadout(
                        stree, [tuple(int(v) for v in part.split(":", 1))
                                for part in blob.split("|")])
                    if picked is None:
                        imp_no[why] += 1
                        continue
                    imp_by[(sk, build)] = talent_string.encode(
                        stree.spec_id, stree.order, picked)
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    # a string is an extra: a tree the encoder cannot take is
                    # counted and named, and never stops the build
                    imp_no[f"the encoder could not take it ({type(e).__name__})"] += 1
        n_hash = sum(1 for o in usage.values() for b in o["sel"]
                     if b.startswith("t:"))
        print(f"[{name}] import strings: {len(imp_by)} of {n_hash} listed "
              f"builds" + ("; none for: " + ", ".join(
                  f"{w} x{c}" for w, c in imp_no.most_common())
                  if imp_no else ""))
        if n_var:
            print(f"[{name}] WARNING: {n_var} build identities carry more "
                  f"than one selection variant (modal set shipped) - "
                  f"expected only for string-identified builds")
    builds_sidecar.imports = (len(imp_by), dict(imp_no))
    builds_sidecar.game = (geo or {}).get("build")

    iup_stats: dict = {}
    if os.environ.get("WOWLOGS_DEBUG_TALLIES"):
        global _DEBUG_TALLIES
        _DEBUG_TALLIES = {(sk, k): dict(tallies[sk]["it"][k])
                          for sk in tallies for k in range(len(BUILDS_SLOTS))}

    # ---- THE ITEM LEVEL OF EVERY EQUIPPED ITEM, ROW BY ROW ("il", "lv").
    # Owner, 2026-12-06: "for the items like weapons, break out 334 vs 341 vs
    # 344 versions into separate weapons/trinkets/armor etc. cluster 344s with
    # other 344s, 341s with 341s". The vocabulary stays keyed by (item id,
    # embellishment): keyed by level as well, a slot would need 500 to 1,000
    # entries to cover 99% of its wearers (scripts/diag_gear_ilvl.py, run
    # 2026-12-06) where a column holds 24 or 40, and everything past the cap
    # falls into "other / none". So the level rides BESIDE the item: one more
    # byte per slot per row, an index into the document's own sorted list of
    # levels ("lv"; 0 = no item, or an item whose level the report did not
    # give), and the page forms (item, level) from the two. Nothing that
    # reads the vocabulary changes; a page that does not know "il" ignores it.
    # The columns do not depend on the caps, so they are built once, here.
    def _lvl(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v <= 0 or v != int(v):
            return None
        return int(v)
    lv_counts: Counter = Counter()
    il_items = 0
    for _i, _sk, _slotkeys, *_rest in rows_c:
        for _key in _slotkeys:
            if _key is not None:
                il_items += 1
                _v = _lvl(_key[2])
                if _v is not None:
                    lv_counts[_v] += 1
    # a byte holds 255 levels; a season has about 75. Past 255 the rarest go
    # unnamed (index 0) and the health line counts what that cost
    il_levels = sorted(v for v, _c in lv_counts.most_common(255))
    il_index = {v: j + 1 for j, v in enumerate(il_levels)}
    il_a = np.zeros((len(BUILDS_SLOTS), len(rows_c)), dtype="u1")
    for _j, (_i, _sk, _slotkeys, *_rest) in enumerate(rows_c):
        for _k, _key in enumerate(_slotkeys):
            if _key is not None:
                il_a[_k, _j] = il_index.get(_lvl(_key[2]), 0)
    il_known = int((il_a > 0).sum())
    health(f"builds.item_levels={len(il_levels)}")
    health(f"builds.item_levels_known={il_known}")
    health(f"builds.item_levels_items={il_items}")
    health(f"builds.item_levels_unnamed={sum(lv_counts.values()) - il_known}")

    def make_doc(item_cap: int, item_cap_big: int, build_cap: int,
                 with_en: bool) -> str:
        """Both encodings at these caps; the smaller gz wins, loudly."""
        # vocabularies + the (id, emb) -> 1-based index lookups
        iup_stats.clear()
        iup_stats.update(emitted=0, entries=0, below=0, vals=[],
                         dedup_parses=0, dedup_wearers=0, dedup_moved=0)
        specs_out: dict[str, dict] = {}
        lookups: dict[str, dict] = {}
        for sk in sorted(tallies):
            t = tallies[sk]
            items_v, it_lk = [], []
            ibase: list = []
            for k, s in enumerate(BUILDS_SLOTS):
                capk = item_cap_big if s in BUILDS_BIG_SLOTS else item_cap
                ranked = sorted(t["it"][k].items(),
                                key=lambda kv: (-kv[1], kv[0][0],
                                                kv[0][1] or 0))[:capk]
                # ---- §1.8 the SLOT's own baseline (2026-09-09) ----
                # Every entry's iup is measured against the modal item level
                # of the WHOLE slot, so the client's existing weighted mean
                #     lean = sum(live wearers_e * iup_e) / sum(live wearers_e)
                # is EXACTLY the share of the filtered wearers of this slot
                # carrying it above that level. With a per-entry baseline that
                # sum answered a different question for every item in the mix,
                # and a slot whose wearers were all high but each at their own
                # piece's mode scored zero.
                #
                # The baseline is taken over the slot's FULL tally, not the
                # capped vocabulary: the size ladder moves capk between builds
                # (24/40 -> 12/20 in one hour on 2026-09-08), and a baseline
                # that moved with it would silently restate every lean. The
                # population is each entry's per-character observations, the
                # same multiset the shares are computed over.
                slot_ilvls: list = []
                for _obs in t["ilvl"][k].values():
                    slot_ilvls.extend(_obs.values())
                slot_ilvls = [v for v in slot_ilvls if v is not None]
                if not _SLOT_BASELINE:
                    slot_ilvls = []          # diagnostics: per-piece baseline
                if slot_ilvls:
                    _c = Counter(slot_ilvls)
                    _top = max(_c.values())
                    # ties to the HIGHER level: the lower of two tied modes
                    # leaves more mass strictly above it and tilts every lean up
                    slot_mode = max(v for v, n in _c.items() if n == _top)
                else:
                    slot_mode = None
                ibase.append(slot_mode)
                it_lk.append({ident: j + 1
                              for j, (ident, _) in enumerate(ranked)})
                col = []
                for (iid, emb), _cnt in ranked:
                    # §1.8: one dict per entry, {(character, server): ilvl}.
                    # The median below is therefore per-CHARACTER now, which
                    # can move it by up to a track step; health() reports how
                    # many moved so a shifted pooled tile is attributable.
                    obs = t["ilvl"][k].get((iid, emb)) or {}
                    ilvls = list(obs.values())
                    e: dict = {"id": iid,
                               "n": (item_names.get(iid) or {}).get("n"),
                               "ilvl": (int(round(float(np.median(ilvls))))
                                        if ilvls else None)}
                    iup_stats["entries"] += 1
                    iup_stats["dedup_parses"] += _cnt
                    iup_stats["dedup_wearers"] += len(ilvls)
                    if _cnt > len(ilvls):
                        iup_stats["dedup_moved"] += 1
                    base = slot_mode
                    if not _SLOT_BASELINE and ilvls:   # diagnostics only
                        _c2 = Counter(ilvls)
                        _t2 = max(_c2.values())
                        base = max(v for v, c in _c2.items() if c == _t2)
                    if len(ilvls) < BUILDS_IUP_MIN_WEARERS or base is None:
                        iup_stats["below"] += 1
                    elif iup_ok:
                        # share of THIS entry's distinct wearers carrying it
                        # above the SLOT's modal item level (slot_mode above)
                        iup = int(round(100.0 * sum(1 for v in ilvls
                                                    if v > base)
                                        / len(ilvls)))
                        e["iup"] = iup
                        iup_stats["emitted"] += 1
                        iup_stats["vals"].append(iup)
                    ic = icon_names.get(iid)
                    if ic:                      # §1.6: optional, self-hosted
                        e["ic"] = ic
                    if iid in crafted:
                        e["cr"] = 1
                    if emb is not None:
                        # get(-1) is None by construction: the generic
                        # bucket. Never a "#<id>" placeholder -- the client
                        # would swallow it and render the section EMPTIER.
                        e["emb"] = emb_names.get(emb) or "embellished"
                    col.append(e)
                items_v.append(col)
            en_v, en_lk = [], []
            for s in eslots:
                ranked = sorted(t["en"][s].items(),
                                key=lambda kv: (-kv[1], kv[0]))
                ranked = ranked[:BUILDS_ENCH_CAP]
                en_lk.append({eid: j + 1 for j, (eid, _) in enumerate(ranked)})
                en_v.append([{"id": eid, "n": ench_names.get(eid)}
                             for eid, _ in ranked])
            b_ranked = sorted(t["bld"].items(),
                              key=lambda kv: (-kv[1], kv[0]))[:build_cap]
            entry = {"items": items_v}
            if with_en:
                entry["ench"] = en_v
            b_out = []
            for s, c in b_ranked:
                b: dict = {"s": s, "n": c}
                sel = sel_by.get((sk, s))
                if sel:                        # §1.7 selection widening
                    b["sel"] = sel
                imp = imp_by.get((sk, s))
                if imp:                        # the game's import string
                    b["imp"] = imp
                b_out.append(b)
            entry["builds"] = b_out
            if geo and geo.get("build") and any("imp" in b for b in b_out):
                # the game build the strings were written for: a string is
                # only as current as the tree it was laid out on, and the
                # page says which one that was
                entry["game"] = str(geo["build"])
            if b_ranked:
                # §1.5 addendum: "t:" values are tree hashes, not pasteable
                # import strings; the block-level flag lets the client
                # suppress copy affordances wholesale (per-value, the "t:"
                # prefix itself is the rule and wins in mixed data)
                entry["bkind"] = ("hash" if all(s.startswith("t:")
                                                for s, _ in b_ranked)
                                  else "string")
            # the level every lean in this spec is measured against, per slot
            # (parallel to BUILDS_SLOTS; null where no item level is known)
            if any(v is not None for v in ibase):
                entry["ibase"] = ibase
            specs_out[sk] = entry
            lookups[sk] = {"it": it_lk, "en": en_lk,
                           "bld": {s: j + 1
                                   for j, (s, _) in enumerate(b_ranked)}}

        # columns over covered rows, scattered to full length for dense
        m = len(rows_c)
        the_eslots = eslots if with_en else []
        n_en = (len(the_eslots) + 1) // 2
        fl_a = np.zeros(m, dtype="u1")
        it_a = np.zeros((len(BUILDS_SLOTS), m), dtype="u1")
        en_a = np.zeros((n_en, m), dtype="u1")
        bld_a = np.zeros(m, dtype="u1")
        idx_a = np.zeros(m, dtype="<u4")
        for j, (i, sk, slotkeys, enchs, build, fl, _who) in \
                enumerate(rows_c):
            lk = lookups[sk]
            idx_a[j] = i
            fl_a[j] = fl
            for k, key in enumerate(slotkeys):
                if key is not None:
                    it_a[k, j] = lk["it"][k].get(key[:2], 0)
            if with_en:
                for jj, s in enumerate(the_eslots):
                    v = lk["en"][jj].get(enchs.get(s), 0) if s in enchs else 0
                    if jj % 2:
                        en_a[jj >> 1, j] |= v << 4
                    else:
                        en_a[jj >> 1, j] |= v
            if build:
                bld_a[j] = lk["bld"].get(build, 0)

        def doc_for(enc: str) -> str:
            if enc == "dense":
                def scat(a):
                    full = np.zeros(n, dtype=a.dtype)
                    full[idx_a] = a
                    return full
                fl_c, bld_c = scat(fl_a), scat(bld_a)
                it_c = [scat(it_a[k]) for k in range(len(BUILDS_SLOTS))]
                il_c = [scat(il_a[k]) for k in range(len(BUILDS_SLOTS))]
                en_c = [scat(en_a[k]) for k in range(n_en)]
            else:
                fl_c, bld_c = fl_a, bld_a
                it_c = [it_a[k] for k in range(len(BUILDS_SLOTS))]
                il_c = [il_a[k] for k in range(len(BUILDS_SLOTS))]
                en_c = [en_a[k] for k in range(n_en)]

            def b64(a):
                return base64.b64encode(a.tobytes()).decode()
            obj: dict = {"v": 1, "n": n, "enc": enc,
                         "slots": list(BUILDS_SLOTS),
                         "eslots": list(the_eslots),
                         # what this rung withheld, for the page to print
                         # (fleet findings S1/S3/S5, 2026-09-08)
                         "caps": {"items": item_cap, "big": item_cap_big,
                                  "builds": build_cap, "en": bool(with_en)},
                         "window": win_hdr}
            if enc == "sparse":
                obj["idx"] = b64(idx_a)
            cols: dict = {"fl": b64(fl_c), "it": [b64(a) for a in it_c]}
            if with_en:
                cols["en"] = [b64(a) for a in en_c]
            cols["bld"] = b64(bld_c)
            if il_levels:
                # parallel to "it": the level of the item in that slot of
                # that row, as a 1-based index into "lv" (0 = none)
                cols["il"] = [b64(a) for a in il_c]
                obj["lv"] = il_levels
            obj["cols"] = cols
            obj["specs"] = specs_out
            return json.dumps(obj, separators=(",", ":"))

        if enc in ("dense", "sparse"):        # forced, for tests
            return doc_for(enc)
        dense, sparse = doc_for("dense"), doc_for("sparse")
        gz_d = len(gzip.compress(dense.encode(), 6))
        gz_s = len(gzip.compress(sparse.encode(), 6))
        print(f"[{name}] builds sidecar (caps {item_cap}/{item_cap_big}/"
              f"{build_cap}, en={'y' if with_en else 'n'}): dense "
              f"{gz_d / 1e6:.2f} MB gz vs sparse {gz_s / 1e6:.2f} MB gz -> "
              f"{'dense' if gz_d <= gz_s else 'sparse'}")
        return dense if gz_d <= gz_s else sparse

    health(f"[{name}] builds sidecar: {len(rows_c):,}/{n:,} rows covered "
          f"({len(rows_c) / n:.0%}), {len(tallies)} specs, "
          f"eslots {eslots}, iup {'on' if iup_ok else 'OFF'}"
          + (f", window {BUILDS_WINDOW_RESETS} resets excluded "
             f"{win_dropped:,} rows" if win_dropped else
             (f", window {BUILDS_WINDOW_RESETS} resets = the retention window "
              f"(excludes nothing by construction)"
              if BUILDS_WINDOW_RESETS else "")))
    if iup_ok:
        health(f"[{name}] [iup] gate: 0 (spec,slot,id,emb) collisions over "
               f"{iup_cols:,} vocab columns -> WRITTEN")
    else:
        _sk, _s, _id, _e = iup_bad[0]
        health(f"[{name}] [iup] gate: {len(iup_bad):,} (spec,slot,id,emb) "
               f"collisions over {iup_cols:,} vocab columns, first {_sk} "
               f"slot {_s} id {_id} emb {_e!r} -> iup SUPPRESSED, no entry "
               f"carries it (the embellishment split is ambiguous, so every "
               f"share would be taken over an arbitrary part of a piece's "
               f"wearers)")
    # Degradation ladder (§1.4), a STAIRCASE rather than a cliff. Two ordering
    # rules, both learned from production:
    #  * the enchant block is traded away BEFORE the item vocabulary degrades.
    #    The item vocabulary is what the gear pane is made of; when it is
    #    truncated, the leftovers collapse into one "other / none" bucket that
    #    can outrank every real item on a slot. The enchant section merely
    #    feature-detects off, losing a section but never lying about one.
    #  * the item rungs step 24 -> 18 -> 12 instead of halving straight to 12,
    #    so a small overshoot costs a little tail rather than all of it.
    ladder = [(BUILDS_ITEM_CAP, BUILDS_ITEM_CAP_BIG, BUILDS_BUILD_CAP, True),
              (BUILDS_ITEM_CAP, BUILDS_ITEM_CAP_BIG, BUILDS_BUILD_CAP, False),
              (18, 30, 32, False),
              (BUILDS_ITEM_CAP // 2, BUILDS_ITEM_CAP_BIG // 2, 24, False)]
    # Measure at the level the file is actually WRITTEN at (9), not 6. The
    # ladder decides which features ship, so it must weigh the bytes that go
    # on the wire; level 6 reads ~1.3% heavy here, which is enough to trade
    # away a whole section on a near-miss.
    def gz(d: str) -> int:
        return len(gzip.compress(d.encode(), 9))

    rung = ladder[0]
    doc = make_doc(*rung)
    sizes = [(rung, gz(doc))]
    for nxt in ladder[1:]:
        if sizes[-1][1] <= target:
            break
        ic, icb, bc, wen = nxt
        health(f"[{name}] builds sidecar {sizes[-1][1] / 1e6:.2f} MB gz is over "
               f"the {target / 1e6:.1f} MB target; stepping down to caps "
               f"{ic}/{icb}, builds {bc}, en={'y' if wen else 'n'}"
               + ("" if wen else " (the enchant block feature-detects off)"))
        rung = nxt
        doc = make_doc(*rung)
        sizes.append((rung, gz(doc)))
    # The whole ladder, on the record: what each rung would have cost and what
    # actually shipped. Without this the only way to learn why a section is
    # missing is to reproduce the build.
    health(f"[{name}] ladder: "
           + " | ".join(f"caps {r[0]}/{r[1]} builds {r[2]} "
                        f"en={'y' if r[3] else 'n'} -> {sz / 1e6:.2f} MB"
                        for r, sz in sizes)
           + f" || SHIPPED caps {rung[0]}/{rung[1]} builds {rung[2]} "
             f"en={'y' if rung[3] else 'n'} at {sizes[-1][1] / 1e6:.2f} MB "
             f"(target {target / 1e6:.1f}, hard cap {cap / 1e6:.1f})")
    # A degraded rung is a DEFECT, not a tradeoff quietly taken. Losing the
    # enchant block empties a pane; a truncated item vocabulary pools the
    # remainder into an "other / none" bucket that can outrank every real item
    # on a slot. Both shipped for a day before anyone noticed, twice. The
    # ladder stays -- shipping something beats shipping nothing -- but it now
    # says so where the watchdog and a human both read it.
    if rung != ladder[0]:
        lost = []
        if not rung[3]:
            lost.append("the Enchants pane is EMPTY")
        if rung[0] < ladder[0][0]:
            lost.append(f"item vocabularies truncated to {rung[0]}/{rung[1]}"
                        f" (tiles can read 'other / none')")
        if rung[2] < ladder[0][2]:
            lost.append(f"talent builds capped at {rung[2]}")
        msg = "; ".join(lost)
        health(f"[{name}] builds sidecar DEGRADED: {msg}")
        print(f"::warning::builds sidecar degraded -- {msg} (full document "
              f"{sizes[0][1] / 1e6:.2f} MB gz against a {target / 1e6:.1f} MB "
              f"target; see build_health.txt)", flush=True)
    _iup_health(name, iup_ok, dict(iup_stats), gz, sizes[-1][1], doc,
                target, cap)
    _emb_health(name, embc, emb_markers, crafted, EMB, emb_labels, emb_cfgs,
                tallies, rung)
    if sizes[-1][1] > cap:
        health(f"[{name}] builds sidecar over the {cap / 1e6:.1f} MB hard "
               f"cap even without enchants; NOT shipped")
        return None
    return doc


def _iup_health(name, ok, st, gz, shipped, doc, target, cap) -> None:
    """§1.8's proof block, published in site/build_health.txt.

    Both of this project's previous pipeline widenings failed SILENTLY:
    talents.json.gz was never emitted for weeks and the embellishment names
    were empty for a day, and in both cases the build said nothing at all.
    So these lines are written to be obviously wrong when the field is
    empty or degenerate rather than merely absent from the log:
      * "emitted on 0/N" or a missing block answers "did it ship" with no
        reading between lines;
      * a distribution whose p10/p50/p90 are all 0, or whose at-0 count is
        the whole population, is a degenerate statistic even though the key
        is present on every entry -- the exact shape a broken mode or a
        broken dedupe produces;
      * the counterfactual size is the only way a future run can prove
        whether iup was what pushed the ladder down a rung and took the
        enchant block with it.
    """
    if not ok:
        health(f"[{name}] [iup] emitted on 0 entries: the uniqueness gate "
               f"refused (see the gate line above). The Upgrade lean toggle "
               f"will not appear; the Gear pane is unchanged.")
        return
    vals = sorted(st.get("vals") or [])
    ent, em = st.get("entries", 0), st.get("emitted", 0)
    if not vals:
        health(f"[{name}] [iup] emitted on 0/{ent:,} shipped vocab entries "
               f"-- NOTHING carries the field. Either every entry is under "
               f"the {BUILDS_IUP_MIN_WEARERS}-wearer floor or no ilvl was "
               f"journaled; the Upgrade lean toggle will not appear.")
        return

    def q(f):
        return vals[min(len(vals) - 1, int(f * len(vals)))]
    parses, wearers = st.get("dedup_parses", 0), st.get("dedup_wearers", 0)
    health(f"[{name}] [iup] emitted on {em:,}/{ent:,} shipped vocab entries "
           f"({em / max(ent, 1):.1%}), baseline = the SLOT's modal item level, "
           f"floor >={BUILDS_IUP_MIN_WEARERS} distinct (character,server) "
           f"wearers | {st.get('below', 0):,} entries below the floor or in a "
           f"slot with no known item level")
    health(f"[{name}] [iup] distribution: p10/p50/p90 = {q(.10)}/{q(.50)}/"
           f"{q(.90)} | at 0: {sum(1 for v in vals if v == 0):,} entries "
           f"| at 100: {sum(1 for v in vals if v == 100):,} "
           f"| mean {sum(vals) / len(vals):.1f} | distinct values "
           f"{len(set(vals))}")
    # The dedupe is what makes iup a share of players; it also silently
    # reshaped the existing "ilvl" median from per-parse to per-character.
    # Report the blast radius so a moved pooled-tile tiebreak is
    # attributable to this commit rather than mysterious.
    health(f"[{name}] [iup] dedupe: {parses:,} entry-parses collapsed to "
           f"{wearers:,} distinct wearers ({st.get('dedup_moved', 0):,} of "
           f"{ent:,} entries carry more parses than wearers); those "
           f"entries' \"ilvl\" medians are now per-character and may have "
           f"moved by up to a track step")
    # The counterfactual: the SHIPPED document with every iup key deleted,
    # gzipped at the level the file is written at. Not a rebuild -- the same
    # bytes minus the field, so the two numbers cannot diverge for any
    # reason other than the field itself. iup is always preceded by a comma
    # (it is emitted after "ilvl", never first) and a JSON string can never
    # contain a bare unescaped quote, so the pattern cannot match inside a
    # value. This exists because the ladder's FIRST degradation step trades
    # away the enchant block: without these two numbers side by side, a
    # future run that lost enchants could not say whether iup was why.
    try:
        without = gz(re.sub(r',"iup":\d+', "", doc))
    except Exception as exc:                 # a health note never fails a build
        health(f"[{name}] [iup] size: counterfactual unavailable ({exc})")
        return
    health(f"[{name}] [iup] size: shipped rung {shipped:,} B gz "
           f"({shipped / 1e6:.3f} MB) vs {without:,} B with iup suppressed "
           f"(+{(shipped - without) / 1000:.1f} KB, "
           f"+{100 * (shipped - without) / max(without, 1):.2f}%, "
           f"{(shipped - without) / max(em, 1):.2f} B/emitted entry); target "
           f"{target / 1e6:.1f} MB, hard cap {cap / 1e6:.1f} MB"
           + ("" if without <= target else
              " -- this rung was over the target WITHOUT iup too, so iup is "
              "not what cost it"))


def _emb_health(name, embc, markers, crafted, EMB, labels, cfgs, tallies,
                rung) -> None:
    """The embellishment proof block, published in site/build_health.txt.

    Two versions of this feature failed in production and BOTH were
    invisible, because the only thing the build ever said about
    embellishments was nothing. Every line here is computed from data this
    run already holds; the first is a greppable verdict so a human (or the
    workflow) can check one token. v2's signature would have read
    "verdict: DEAD" with "named 0 (0.0%)"; v1's would have surfaced on the
    AUDIT line as a non-identity bonus id scoring ratio 1.000 at real
    support.
    """
    run = embc.get("run") or {}
    ids, names = embc["ids"], embc["names"]
    gaps = sorted(b for b in ids if not names.get(b))
    bad = list(run.get("bad_children") or [])
    leaked = list(run.get("leaked") or [])
    unbacked = list(run.get("unbacked") or [])
    marked = EMB["marked"]
    named = EMB["named"]
    share = (100.0 * named / marked) if marked else 0.0
    problems = []
    if not ids:
        problems.append("no identity map (db2 never answered)")
    if marked and not named:
        problems.append(f"{marked:,} marked carries, 0 named")
    elif share < 50.0 and marked:
        problems.append(f"only {share:.1f}% of embellished carries named")
    elif marked >= 50 and len(labels) <= 1:
        # v2's exact signature: healthy detection, ONE label everywhere.
        # Volume-guarded so a fixture with one embellishment is not an alarm.
        problems.append("one distinct label across every spec")
    if EMB["conflict"]:
        problems.append(f"{EMB['conflict']:,} CONFLICT carries")
    if bad:
        problems.append(f"{len(bad)} marker trees with != 2 children")
    if leaked:
        problems.append(f"leak guard dropped {len(leaked)}")
    if ids & markers:
        problems.append("identity set intersects the marker set")
    if run.get("empty_derivation"):
        problems.append("derivation returned 0 ids; cached map retained")
    if not run.get("ok"):
        problems.append("db2 did not answer this run (map is the cached one)")
    # ---- AUDIT: journal co-occurrence, the validator (never the classifier).
    # Computed BEFORE the verdict because it is evidence the verdict must
    # weigh: the realistic v1 shape (optional reagents wrongly in the identity
    # set, all named, no conflicts) trips nothing else, so a verdict blind to
    # this audit printed "ok" over exactly the failure it was built to catch.
    seen: Counter = Counter()
    withmk: Counter = Counter()
    items_of: dict = {}
    for iid, tup in cfgs:
        s = set(tup)
        mk = bool(s & markers)
        for b in s:
            if b in markers:
                continue
            seen[b] += 1
            items_of.setdefault(b, set()).add(iid)
            if mk:
                withmk[b] += 1
    SUP, NITEM = 12, 3
    qual = [b for b in seen
            if seen[b] >= SUP and len(items_of[b]) >= NITEM]
    id_r = [(withmk[b] / seen[b], b) for b in qual if b in ids]
    no_r = [(withmk[b] / seen[b], b) for b in qual if b not in ids]
    warn = []
    if id_r and min(id_r)[0] < 1.0:
        warn.append(f"identity id {min(id_r)[1]} rides un-embellished items "
                    f"(ratio {min(id_r)[0]:.3f}) -- the db2 model broke")
    hot = sorted(b for r, b in no_r if r >= 1.0)
    if hot:
        warn.append(f"non-identity ids at ratio 1.000 with support: {hot} -- "
                    f"a new embellishment, or a false name from the other side")
    if warn:
        problems.append("co-occurrence audit: " + "; ".join(warn))

    verdict = ("ok" if not problems
               else ("DEAD" if marked and not named else "DEGRADED"))
    health(f"[{name}] [emb] verdict: {verdict}"
           + ("" if verdict == "ok" else " -- " + "; ".join(problems)))
    bym = run.get("by_marker") or {}
    health(f"[{name}] [emb] db2 map: {run.get('marker_trees', '?')} marker "
           f"trees ("
           + ", ".join(f"{k}:{v}" for k, v in sorted(bym.items()))
           + f", nested:{(run.get('marker_trees') or 0) - (run.get('direct') or 0)}"
           f"), {run.get('backed', '?')} reagent-backed -> {len(ids)} "
           f"identity ids, {len(names)} named, {len(gaps)} unnamed "
           f"{gaps if gaps else '[]'} | fetched {run.get('fetched', 0)}, "
           f"failures {run.get('failures', 0)} | wago "
           f"{'OK' if run.get('ok') else 'UNAVAILABLE'}")
    health(f"[{name}] [emb] invariants: direct marker trees with != 2 "
           f"children {len(bad)}/{run.get('direct', 0)} | max recursion "
           f"depth {run.get('depth', 0)} | identity&markers "
           f"{'EMPTY' if not (ids & markers) else sorted(ids & markers)} | "
           f"leak-guard dropped {len(leaked)}{leaked if leaked else ''} | "
           f"{len(unbacked)} unbacked trees skipped | intrinsic "
           f"{len(embc['intrinsic'])} | overrides {embc['overrides']}")
    health(f"[{name}] [emb] migrated {run.get('migrated', 0)} names from "
           f"names_bonus_emb2 (dropped {run.get('dropped_nulls', 0)} nulls)")

    # ---- vocab entries, pre-cap (the shipped counts are a subset of these)
    ent_emb = ent_cr = 0
    for t in tallies.values():
        for col in t["it"]:
            for (iid, emb) in col:
                if iid in crafted:
                    ent_cr += 1
                if emb is not None:
                    ent_emb += 1
    top = ", ".join(f"{n} {c:,}" for n, c in labels.most_common(5)) or "none"
    health(f"[{name}] [emb] journal: {ent_cr:,} crafted vocab entries "
           f"(pre-cap), {ent_emb:,} embellished | {marked:,} embellished "
           f"carries -> named {named:,} ({share:.1f}%), known-unnamed "
           f"{EMB['known_unnamed']:,}, unidentified {EMB['unidentified']:,}, "
           f"CONFLICT {EMB['conflict']:,} | labels {len(labels)} distinct | "
           f"top {top}")

    # ---- AUDIT: journal co-occurrence, the validator (never the classifier)
    # An identity bonus is the marker's SIBLING in one tree, so it can only
    # ever ride an embellished item: ratio exactly 1.000. A missive or spark
    # spreads over a partly-embellished recipe family and lands near the base
    # rate. Counted per DISTINCT crafted configuration, not per carry, so one
    # popular item cannot dominate. WARN BOTH WAYS.
    if not qual:
        health(f"[{name}] [emb] AUDIT co-occurrence: no bonus id reaches "
               f"support>={SUP} over >={NITEM} items -- not evaluated "
               f"({len(cfgs):,} crafted configurations seen)")
    else:
        health(f"[{name}] [emb] AUDIT co-occurrence: identity ids min "
               f"withMarker/seen "
               f"{(min(id_r)[0] if id_r else float('nan')):.3f} "
               f"({len(id_r)} ids, support>={SUP}, >={NITEM} items) | "
               f"non-identity max "
               f"{(max(no_r)[0] if no_r else 0.0):.3f} ({len(no_r)} ids) -> "
               + ("CLEAN" if not warn else "WARN: " + "; ".join(warn)))

    # ---- what the identity split costs, PREDICTED rather than discovered
    item_cap, item_cap_big = rung[0], rung[1]
    sat = sat_emb = evicted = 0
    tail = []
    winners = win_emb = flips = 0
    for t in tallies.values():
        for k, s in enumerate(BUILDS_SLOTS):
            capk = item_cap_big if s in BUILDS_BIG_SLOTS else item_cap
            col = t["it"][k]
            if not col:
                continue
            ranked = sorted(col.items(),
                            key=lambda kv: (-kv[1], kv[0][0], kv[0][1] or 0))
            tot = sum(col.values())
            if len(ranked) > capk:
                sat += 1
                if any(e[0][1] is not None for e in ranked[:capk]):
                    sat_emb += 1
                for (iid, emb), c in ranked[capk:]:
                    if emb is not None:
                        evicted += 1
                        tail.append(100.0 * c / max(tot, 1))
            winners += 1
            if ranked[0][0][1] is not None:
                win_emb += 1
            fr = sorted(t["flat"][k].items(),
                        key=lambda kv: (-kv[1], kv[0][0], kv[0][1] or 0))
            if fr and fr[0][0][0] != ranked[0][0][0]:
                flips += 1
    med = float(np.median(tail)) if tail else 0.0
    health(f"[{name}] [emb] vocab: {sat}/{winners} columns saturated at caps "
           f"{item_cap}/{item_cap_big}, {sat_emb} of them hold an emb entry | "
           f"the cap evicted {evicted} emb entries (median tail share "
           f"{med:.2f}%) | rank-1 entries carrying emb {win_emb}/{winners}, "
           f"{flips} of them differ from the un-split identity (doll tiles "
           f"that move)")

# --- the single gear-journal walk (blueprint partitioned_payload.md §7.4) --
# The three readers above (stats/meta/_trait_journal_pass) each walked the
# whole journal and parsed every line: four O(season) passes at ~140 us per
# record-pass, which by season week 6 would have pushed the build from ~7 to
# ~28 minutes and crossed the 50-minute job timeout around week 8. The
# stats/meta consumers only ever LOOK UP keys of the payload's rows, and
# the payload is a MAX_RUNS sample of whole runs -- so for THEM records of
# unsampled runs are parsed for nothing. gear_journal_pass() walks once,
# parses each kept line once, feeds those three consumers, and skips a record
# whose report_code is not sampled on a byte-level test (a regex on the raw
# line, ~2 us) before any JSON parsing. The granularity is the REPORT, not
# the run: every fight of a sampled report passes (measured ~1.8x the sampled
# records). The trait material is the exception -- talents_doc needs the
# union over EVERY record, not the sampled ones -- and is kept complete by
# the persisted, incremental TraitUnion below; the sampled trait material
# this pass retains only supplies the tree-hash builds' blobs to it. The
# build is O(sample) + O(new records) for the rest of the season.
BUILD_WALL_TRIPWIRE_S = 600        # §7.4: build.wall_s over 10 min = warn
# The writer (parse_summary -> json.dumps) puts report_code first; a code is
# a 16-char [A-Za-z0-9] token, so no real line needs escaping. A line that
# does not match (null code, an escape, a foreign shape) is PARSED, never
# skipped: the prefilter may only ever drop what a full parse would also
# have kept out of every consumer's lookups.
_CODE_RE = re.compile(rb'"report_code"\s*:\s*"([^"\\]*)"')


class GearJournalPass:
    """What one walk over the gear journal yields.

    stats/meta are the dicts stats_from_gear_journal() and
    meta_from_gear_journal() return, restricted
    to the sampled report codes when a prefilter was given (identical for
    every key a consumer can look up: consumers only read the payload rows'
    keys, and every payload row is a sampled run). traits is the per-spec
    talent material over the SAMPLED records only -- build() completes it
    to the whole journal with TraitUnion.complete() before any consumer
    sees it; on its own it is not what talents_doc needs. The counters are
    for build_health.txt.
    """
    __slots__ = ("stats", "meta", "traits", "folio", "lines", "parsed",
                 "prefiltered", "wall_s", "src")

    def __init__(self):
        self.stats: dict[tuple, dict] = {}
        self.meta: dict[tuple, dict] = {}
        self.traits: dict[str, dict] = {}
        # the Omnium Folio record of each player that has one (scripts/folio.py):
        # its own dict, never a field of `meta`, which skips a record with
        # neither gear nor a build and is compared with the legacy reader
        self.folio: dict[tuple, dict] = {}
        self.lines = 0               # raw lines seen
        self.parsed = 0              # lines json-parsed (<= lines)
        self.prefiltered = 0         # lines skipped on the byte-level test
        self.wall_s = 0.0
        self.src = None


def gear_journal_pass(codes=None) -> GearJournalPass:
    """ONE walk over the gear journal, parsing each kept line ONCE.

    codes: the report codes the caller will look up (the sampled payload's
    df["report_code"]), as str or bytes; None disables the prefilter and the
    result equals the three original readers exactly, key for key. With a
    prefilter, records of other runs cost a substring test, not a parse.

    Per record the work is exactly the union of the three readers' work,
    shared where they overlapped: the JSON parse, the key, the tree blob
    (the meta reader hashed it and the trait reader split it -- once now)
    and the build identity. The prefilter is exact for stats/meta and
    NOT for the trait material (entry union, modal specID, the selection
    blobs behind a build), which talents_doc needs over the whole journal:
    that is what the persisted TraitUnion is for (§7.4). The sampled trait
    material kept here is its input, not a consumer's.
    """
    out = GearJournalPass()
    src = GEAR_JOURNAL if GEAR_JOURNAL.exists() else GEAR_EXPORT
    if not src.exists():
        return out
    out.src = src
    want = None
    if codes is not None:
        want = {c.encode("utf-8") if isinstance(c, str) else bytes(c)
                for c in codes}
    # an 8 MB read buffer halves the per-line cost of the skip path (the
    # file iteration IS the cost of a skipped record: ~1-2 us at 2.7 KB)
    fh = (gzip.open(src, "rb") if src.suffix == ".gz"
          else open(src, "rb", buffering=8 << 20))
    stats, meta, traits, folio_recs = out.stats, out.meta, out.traits, out.folio
    shapes = {"string": 0, "tree": 0, "neither": 0}
    core = SPECSTATS_CORE
    lines = parsed = skipped = 0
    t0 = time.perf_counter()
    with fh:
        for raw in fh:
            lines += 1
            if want is not None:
                m = _CODE_RE.search(raw)
                if m is not None and m.group(1) not in want:
                    skipped += 1
                    continue
            line = raw.strip()
            if not line:
                continue
            try:
                rec = _loads(line)
            except ValueError:
                continue                       # tolerate a torn trailing line
            parsed += 1
            key = _gear_key(rec.get("report_code"), rec.get("fight_id"),
                            rec.get("character"), rec.get("server"))
            gear = rec.get("gear")
            if not isinstance(gear, list):
                gear = None                    # talents only: gear unknown
            tal = rec.get("talents")
            tal_ok = isinstance(tal, dict)
            # ---- the Omnium Folio: the last copy that HAS one. A later copy
            # of the record without the key (a run re-appended by a path that
            # did not ask) erases nothing, and neither does a later copy that
            # knows less (its events errored or its page was cut) when the
            # one already kept has its events whole.
            fo = rec.get("folio")
            if isinstance(fo, dict) and (_folio_whole(fo) or not _folio_whole(folio_recs.get(key))):
                folio_recs[key] = fo
            # ---- stats_from_gear_journal
            st = tal.get("stats") if tal_ok else None
            if isinstance(st, dict):
                vals = {k: v for k, v in st.items()
                        if isinstance(v, (int, float))
                        and not isinstance(v, bool) and not pd.isna(v)}
                if not any(s not in vals for s in core):
                    stats[key] = {"stats": vals}   # else torn: skip
            # ---- meta_from_gear_journal (build identity, _record_build_id)
            blob = _tree_blob(tal.get("tree")) if tal_ok else None
            build = tal.get("talentImportString") if tal_ok else None
            if not (isinstance(build, str) and build):
                build = (None if blob is None else
                         "t:" + hashlib.md5(blob.encode()).hexdigest()[:12])
            shapes["neither" if build is None
                   else "tree" if build.startswith("t:")
                   else "string"] += 1
            if build is not None or gear is not None:
                meta[key] = {"build": build, "gear": gear}
            # ---- _trait_journal_pass material
            if tal_ok:
                sk = f"{rec.get('class')}|{rec.get('spec')}"
                o = traits.get(sk)
                if o is None:
                    o = traits[sk] = {"specid": Counter(), "entries": set(),
                                      "sel": {}}
                spec_id = tal.get("specID")
                if isinstance(spec_id, int) and spec_id:
                    o["specid"][spec_id] += 1
                if blob is not None:
                    ent = o["entries"]
                    for part in blob.split("|"):
                        ent.add(int(part.split(":", 1)[0]))
                    s = o["sel"].get(build)
                    if s is None:
                        s = o["sel"][build] = Counter()
                    s[blob] += 1
    out.lines, out.parsed, out.prefiltered = lines, parsed, skipped
    out.wall_s = time.perf_counter() - t0
    print(f"[journal] build identities: {shapes['string']:,} import "
          f"strings, {shapes['tree']:,} tree hashes, {shapes['neither']:,} "
          f"without either")
    print(f"[journal] single pass over {src.name}: {lines:,} records, "
          f"{parsed:,} parsed, {skipped:,} skipped by the sample prefilter "
          f"({out.wall_s:.1f}s)", flush=True)
    return out


# --------------------------------------------------------------------------
# The trait union: COMPLETE over the whole journal, INCREMENTAL per run
# --------------------------------------------------------------------------
# The sample prefilter above is exact for stats/meta -- those consumers
# only look up keys of sampled rows -- but it is NOT invisible to the talent
# material: talents_doc draws a spec's tree from the union of entries its
# players EVER allocated and its hero panes from the subtrees ever seen,
# journal-wide, and builds_sidecar's sel pairs take the modal blob of a build
# over every record of it. Over the sampled records only (~34% of reports
# today, ~11% by season end) an entry or a whole hero subtree allocated only
# by unsampled players vanished from the tree -- verified 2026-09-02 on an
# adversarial journal: one node lost in 40/40 specs, Retribution's hero panes
# [Lightsmith, Templar] -> [Templar]. So the union is kept complete here, and
# incremental: the journal is append-only and the union only grows, so it is
# persisted in data/processed (inside the Actions cache; NO new cache path --
# see the warning above the cache step in refresh.yml) with a checkpoint
# {source, byte offset, size, sha of the first 64 KB, sha of the 64 KB before
# the offset, counts}, and each run parses only the bytes appended since. A
# checkpoint that no longer describes the file (evicted cache, a reseed that
# rewrote the journal, a file shorter than the offset) triggers ONE whole-
# journal rebuild, reported as build.trait_union_mode=rebuild in
# build_health.txt. Per-run cost is O(new records) + O(|state|) to load/save.
TRAIT_UNION = ROOT / "data" / "processed" / "trait_union.json.gz"
TRAIT_UNION_V = 1
TRAIT_UNION_HEAD = 65536          # bytes hashed at the head / before the offset


def _sha_range(path: pathlib.Path, start: int, length: int) -> str:
    with open(path, "rb") as fh:
        fh.seek(start)
        return hashlib.sha1(fh.read(length)).hexdigest()[:16]


class TraitUnion:
    """The whole-journal talent material and its checkpoint.

    specs, per "Class|Spec": "specid" -- Counter of WCL spec ids in first-
    appearance order (so the modal tie-break is the one a single walk makes);
    "entries" -- the set of TraitNodeEntry ids ever allocated; "sel" -- per
    STRING-identified build the Counter of its selection blobs (a string
    build's blob can vary, the modal one ships); "tn" -- per tree-hash build
    its record count. A tree-hash build's blob is deliberately NOT persisted:
    the hash IS the blob's md5, so every record of the build carries the same
    blob, and any build a run can want (builds_sidecar ranks builds from the
    SAMPLED records) had one of its records parsed by gear_journal_pass() in
    that very run. complete() puts that blob and the whole-journal count back
    together, which keeps the state at ~30 bytes per distinct build instead
    of ~1 KB. Production journals carry no import strings at all (430,507 /
    430,507 records), so "sel" is empty there and "tn" is the state.
    """
    __slots__ = ("specs", "checkpoint", "mode", "reason", "lines", "parsed",
                 "records", "wall_s")

    def __init__(self):
        self.specs: dict[str, dict] = {}
        self.checkpoint: dict = {}
        self.mode = "rebuild"        # incremental | rebuild
        self.reason = "no_journal"   # why a rebuild happened; "" when not
        self.lines = 0               # raw lines walked THIS run
        self.parsed = 0              # lines json-parsed THIS run
        self.records = 0             # talent records merged THIS run
        self.wall_s = 0.0

    # ---- merging ----------------------------------------------------------
    def merge(self, rec: dict) -> bool:
        """One journal record into the union. Same reading of the record as
        gear_journal_pass()'s trait block and the original walk: the spec
        key exists for any record with a talents dict, the entry ids come
        from the canonical blob, the build identity is _record_build_id()."""
        tal = rec.get("talents")
        if not isinstance(tal, dict):
            return False
        sk = f"{rec.get('class')}|{rec.get('spec')}"
        o = self.specs.get(sk)
        if o is None:
            o = self.specs[sk] = {"specid": Counter(), "entries": set(),
                                  "sel": {}, "tn": Counter()}
        spec_id = tal.get("specID")
        if isinstance(spec_id, int) and spec_id:
            o["specid"][spec_id] += 1
        blob = _tree_blob(tal.get("tree"))
        if blob is None:
            return True
        ent = o["entries"]
        for part in blob.split("|"):
            ent.add(int(part.split(":", 1)[0]))
        build = tal.get("talentImportString")
        if isinstance(build, str) and build:
            s = o["sel"].get(build)
            if s is None:
                s = o["sel"][build] = Counter()
            s[blob] += 1
        else:
            o["tn"]["t:" + hashlib.md5(blob.encode()).hexdigest()[:12]] += 1
        return True

    def merge_line(self, raw: bytes) -> bool:
        """One raw journal line; False when blank or unparseable."""
        line = raw.strip()
        if not line:
            return False
        try:
            rec = _loads(line)
        except ValueError:                     # a torn line, a garbage join
            return False
        self.parsed += 1
        if self.merge(rec):
            self.records += 1
        return True

    def walk(self, fh, pos: int) -> tuple[int, bytes | None]:
        """Lines from the open binary handle, positioned at byte `pos`, into
        the union. Returns (offset after the last COMPLETE line, the torn
        tail without a newline or None). The tail is never merged here: the
        checkpoint must not move past bytes the writer may still be adding
        to (fetch_data's _repair_tail closes such a line with "\\n" on the
        next fetch, and the next run reads it from this offset)."""
        off = pos
        tail = None
        with fh:
            for raw in fh:
                pos += len(raw)
                if not raw.endswith(b"\n"):
                    tail = raw                 # by construction the last chunk
                    break
                self.lines += 1
                off = pos
                self.merge_line(raw)
        return off, tail

    # ---- the consumers' view ---------------------------------------------
    def complete(self, sampled: dict[str, dict]) -> dict[str, dict]:
        """gear_journal_pass()'s SAMPLED trait material -> the whole-journal
        material, in the shape _trait_journal_pass(wanted, traits) reads.

        Whole-journal specid Counter and entry set per spec; sel: string
        builds from the union, tree-hash builds as {blob seen in the sample:
        whole-journal count} -- exactly the Counter the original whole-
        journal walk built for them (one blob per hash by construction).
        """
        out: dict[str, dict] = {}
        for sk, o in self.specs.items():
            sel = {b: Counter(c) for b, c in o["sel"].items()}
            s = sampled.get(sk)
            if s:
                tn = o["tn"]
                for b, c in s["sel"].items():
                    if b in sel:
                        continue               # string build: union wins
                    if b in tn and len(c) == 1:
                        sel[b] = Counter({next(iter(c)): tn[b]})
                    else:                      # never expected: keep, not drop
                        sel[b] = Counter(c)
            out[sk] = {"specid": Counter(o["specid"]),
                       "entries": set(o["entries"]), "sel": sel}
        for sk, s in sampled.items():          # never expected after update()
            if sk not in out:
                out[sk] = {"specid": Counter(s["specid"]),
                           "entries": set(s["entries"]),
                           "sel": {b: Counter(c) for b, c in s["sel"].items()}}
        return out

    # ---- persistence ------------------------------------------------------
    def save(self) -> None:
        doc = {"v": TRAIT_UNION_V, "checkpoint": self.checkpoint,
               "specs": {sk: {"specid": list(o["specid"].items()),
                              "entries": sorted(o["entries"]),
                              "sel": {b: list(c.items())
                                      for b, c in o["sel"].items()},
                              "tn": dict(o["tn"])}
                         for sk, o in self.specs.items()}}
        TRAIT_UNION.parent.mkdir(parents=True, exist_ok=True)
        tmp = TRAIT_UNION.with_name(TRAIT_UNION.name + ".tmp")
        with gzip.open(tmp, "wb", compresslevel=6) as fh:
            fh.write(json.dumps(doc, separators=(",", ":")).encode("utf-8"))
        os.replace(tmp, TRAIT_UNION)

    @classmethod
    def load(cls) -> tuple["TraitUnion | None", str]:
        """(union, "") or (None, reason)."""
        if not TRAIT_UNION.exists():
            return None, "no_state"
        try:
            with gzip.open(TRAIT_UNION, "rb") as fh:
                doc = json.loads(fh.read().decode("utf-8"))
            if not isinstance(doc, dict) or doc.get("v") != TRAIT_UNION_V:
                return None, "state_version"
            tu = cls()
            tu.checkpoint = dict(doc["checkpoint"])
            for sk, o in doc["specs"].items():
                tu.specs[sk] = {
                    "specid": Counter(dict((int(k), int(n))
                                           for k, n in o["specid"])),
                    "entries": set(int(e) for e in o["entries"]),
                    "sel": {b: Counter(dict((blob, int(n)) for blob, n in c))
                            for b, c in o["sel"].items()},
                    "tn": Counter({b: int(n) for b, n in o["tn"].items()}),
                }
            return tu, ""
        except (OSError, EOFError, ValueError, KeyError, TypeError):
            return None, "corrupt_state"


def _checkpoint_mismatch(cp: dict, src: pathlib.Path, size: int,
                         gz: bool) -> str:
    """Why the checkpoint no longer describes `src`; "" when it does."""
    if cp.get("src") != src.name:
        return "source_changed"
    off = cp.get("offset")
    if not isinstance(off, int) or off < 0 or not isinstance(cp.get("head_len"), int):
        return "corrupt_state"
    if size < off:
        return "journal_shorter"
    if gz and size != off:               # an export is rewritten whole
        return "export_changed"
    head_len = min(TRAIT_UNION_HEAD, off)
    if cp.get("head_len") != head_len or \
            _sha_range(src, 0, head_len) != cp.get("head_sha"):
        return "head_changed"
    # a reseed that kept the head but rewrote the body (export_gear dedups)
    # almost surely changed the bytes just before the offset
    if _sha_range(src, off - head_len, head_len) != cp.get("tail_sha"):
        return "body_changed"
    return ""


def trait_union_update(src: pathlib.Path | None) -> TraitUnion:
    """Bring the persisted trait union up to date with the journal at `src`
    (gear_journal_pass().src: the live journal, else the committed export)
    and return it. Incremental when the checkpoint validates, else ONE
    whole-journal rebuild; the result is saved before a torn trailing line
    is merged in memory, so the checkpoint never covers bytes still being
    written. mode/reason/lines/parsed/records/wall_s describe this run."""
    t0 = time.perf_counter()
    tu = TraitUnion()
    if src is None or not src.exists():
        tu.wall_s = time.perf_counter() - t0
        return tu
    gz = src.suffix == ".gz"
    size = src.stat().st_size
    prev, reason = TraitUnion.load()
    start = 0
    if prev is not None:
        reason = _checkpoint_mismatch(prev.checkpoint, src, size, gz)
        if not reason:
            tu, start = prev, prev.checkpoint["offset"]
    tu.mode, tu.reason = ("incremental", "") if not reason else ("rebuild", reason)
    tail = None
    if gz:
        if tu.mode == "rebuild":
            _, tail = tu.walk(gzip.open(src, "rb"), 0)
            if tail is not None:               # an export is complete: keep it
                tu.lines += 1
                tu.merge_line(tail)
                tail = None
        new_off = size
    else:
        fh = open(src, "rb", buffering=8 << 20)
        fh.seek(start)
        new_off, tail = tu.walk(fh, start)
    cp = tu.checkpoint if tu.mode == "incremental" else {}
    head_len = min(TRAIT_UNION_HEAD, new_off)
    tu.checkpoint = {
        "src": src.name, "offset": new_off, "size": size,
        "head_len": head_len, "head_sha": _sha_range(src, 0, head_len),
        "tail_sha": _sha_range(src, new_off - head_len, head_len),
        "lines": int(cp.get("lines", 0)) + tu.lines,
        "records": int(cp.get("records", 0)) + tu.records,
    }
    tu.save()
    if tail is not None:
        # this run's consumers see what a whole walk over the current bytes
        # sees; the checkpoint (already saved) does not
        tu.lines += 1
        tu.merge_line(tail)
    tu.wall_s = time.perf_counter() - t0
    if tu.mode == "rebuild":
        print(f"[traits] union REBUILT from the whole {src.name} ({tu.reason}): "
              f"{tu.lines:,} lines, {tu.parsed:,} parsed, "
              f"{len(tu.specs)} specs ({tu.wall_s:.1f}s)", flush=True)
    else:
        print(f"[traits] union incremental: {tu.lines:,} new lines since byte "
              f"{start:,}, {tu.parsed:,} parsed, {len(tu.specs)} specs, "
              f"{tu.checkpoint['records']:,} records in the union "
              f"({tu.wall_s:.1f}s)", flush=True)
    return tu



def build(name: str, cfg: dict) -> None:
    t_build = time.perf_counter()
    csv = ROOT / "data" / cfg["csv"]
    if not csv.exists():                       # tolerate an un-gzipped copy
        csv = csv.with_suffix("")
    if not csv.exists():
        print(f"[{name}] {cfg['csv']} missing — skipped")
        return
    df = pd.read_csv(csv)
    dps_clock_note(df, name)
    df = apply_retention(df, name)
    df = sample_runs(df, name)
    for col in ("class", "spec", "hero_talent", "role", "region", "dungeon"):
        df[col] = df[col].fillna("Unknown").replace("", "Unknown")
    unknown_before = int((df["hero_talent"] == "Unknown").sum())
    hero_filled = resolve_hero_talents(df)
    if hero_filled:
        print(f"[{name}] hero talent recovered from abilities for "
              f"{hero_filled:,} of {unknown_before:,} Unknown parses")

    started = pd.to_datetime(pd.to_numeric(df["started_at"], errors="coerce"),
                             unit="ms", errors="coerce")
    day = ((started - EPOCH).dt.days).fillna(-1).astype(int)
    # UTC hour of the start, beside the day. The dashboard buckets a run into
    # a weekly reset by comparing its start against the region's reset
    # INSTANT (US Tuesday 15:00 UTC, EU Wednesday 04:00 UTC); with the day
    # alone it could only compare calendar days, which put up to fifteen
    # hours of pre-reset US Tuesday play into "this reset" -- a quarter of a
    # normal reset's runs appearing "within a few hours", as the owner
    # noticed. -1 where the start is unknown, like day.
    hr = started.dt.hour.fillna(-1).astype(int)
    # Machine-readable liveness, first in build_health.txt. The watchdog
    # workflow reads these: a build that keeps landing while newest_row stops
    # advancing is a collection outage with green runs -- the failure that
    # went five days unnoticed. Anything a human or a script needs to judge
    # "is the data moving" belongs here, not in a log tail.
    # WCL fight times come from the uploader's combat log, i.e. their PC
    # clock: the first live build reported newest_row three hours in the
    # FUTURE. A max() over those would let one wrong clock make the data look
    # fresh forever, which is precisely the outage the watchdog exists to
    # catch. Rows dated after the build instant are ignored for this signal.
    now_utc = pd.Timestamp.now("UTC")
    plausible = started[started <= now_utc.tz_localize(None)]
    newest = plausible.max() if len(plausible) else pd.NaT
    future_n = int((started > now_utc.tz_localize(None)).sum())
    health(f"built={now_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    health(f"rows={len(df)}")
    ri = RETENTION_INFO
    health(f"retention.resets={ri['resets']}")
    health(f"retention.max_age_days={ri['max_age_days']}")
    health(f"retention.anchor={ri['anchor'] or 'none'}")
    health(f"retention.lag_h={ri['lag_h'] if ri['lag_h'] is not None else 'none'}")
    health(f"retention.stale={int(bool(ri['stale']))}")
    health(f"retention.floored_regions={ri['floored']}")
    health(f"retention.cut={'|'.join(f'{r}={t}' for r, t in (ri['cut'] or {}).items()) or 'none'}")
    health(f"retention.days_kept={'|'.join(f'{r}={d}' for r, d in (ri['days_kept'] or {}).items()) or 'none'}")
    health(f"retention.rows_in={ri['rows_in']}")
    health(f"retention.rows_dropped={ri['dropped']}")
    health(f"retention.runs_in={ri['runs_in']}")
    health(f"retention.runs_dropped={ri['runs_dropped']}")
    health(f"retention.undated_kept={ri['undated']}")
    health(f"retention.runs_region_mixed={ri['runs_region_mixed']}")
    health(f"retention.oldest_kept={ri['oldest_kept'] or 'none'}")
    health(f"retention.oldest_seen={ri['oldest_seen'] or 'none'}")
    health(f"retention.window_before_data={int(bool(ri['window_before_data']))}")
    health(f"retention.held_from={ri.get('held_from') or 'none'}")
    health(f"runs_collected={SAMPLE_INFO['collected']}")
    health(f"runs_published={SAMPLE_INFO['published']}")
    health(f"newest_row={newest.strftime('%Y-%m-%dT%H:%M:%SZ') if pd.notna(newest) else 'none'}")
    if future_n:
        health(f"future_dated_rows={future_n}")
    # the clock every DPS figure stands on (dps_clock_note), after the liveness block
    health("dps.clock=fight")
    if _DPS_CLOCK:
        health(f"dps.keystone_over_fight_median={_DPS_CLOCK[0]:.4f}")
        health(f"dps.keystone_over_fight_p95={_DPS_CLOCK[1]:.4f}")
    fh_path = ROOT / "data" / "processed" / "fetch_health.txt"
    # the sweep's coverage facts ride into the payload (payload["coverage"])
    # so the page can say what the leaderboards listed and what they could
    # not give: public runs, anonymous entries (unfetchable), boards the API's
    # page cap truncated and at which key levels (a top-score slice there)
    coverage = {}
    if fh_path.exists():
        for line in fh_path.read_text().splitlines():
            if line.strip():
                health(f"fetch.{line.strip()}")
            if line.startswith("sweep.") and "=" in line:
                k, v = line.strip().split("=", 1)
                k = k[len("sweep."):]
                if k == "keys_capped":
                    coverage[k] = [int(x) for x in v.split("|") if x.strip().isdigit()]
                else:
                    try:
                        coverage[k] = int(float(v))
                    except ValueError:
                        coverage[k] = v

    def enc(col):
        cats = sorted(df[col].unique())
        idx = {c: i for i, c in enumerate(cats)}
        return cats, df[col].map(idx).astype(int).tolist()

    classes, cls_arr = enc("class")
    specs, spec_arr = enc("spec")
    heroes, hero_arr = enc("hero_talent")
    dungeons, dun_arr = enc("dungeon")
    regions, reg_arr = enc("region")
    roles, role_arr = enc("role")
    run_ids = (df["report_code"].astype(str) + ":" + df["fight_id"].astype(str))
    run_arr = pd.factorize(run_ids)[0].tolist()
    # The gear journal, walked ONCE for everything below (the specstats
    # block, the stats sidecar, specmeta, the builds sidecar and
    # the talents doc), prefiltered to the runs this payload samples: df is
    # already the sample_runs() output, so its report codes are exactly the
    # keys any consumer can look up (§7.4).
    codes = set(df["report_code"].dropna().astype(str).unique())
    gj = gear_journal_pass(codes)
    health(f"build.gear_records_seen={gj.lines}")
    health(f"build.gear_records_parsed={gj.parsed}")
    health(f"build.gear_records_prefiltered={gj.prefiltered}")
    health(f"build.gear_pass_s={gj.wall_s:.1f}")
    # The talent material must be COMPLETE (journal-wide), not sampled: the
    # persisted union is brought up to date with only the bytes appended
    # since its checkpoint, or rebuilt once when the checkpoint no longer
    # describes the file (see TraitUnion). The sampled material from the
    # pass above supplies the tree-hash builds' blobs; the union, the rest.
    tu = trait_union_update(gj.src)
    health(f"build.trait_union_mode={tu.mode}")
    if tu.mode == "rebuild":
        health(f"build.trait_union_rebuild={tu.reason}")
    health(f"build.trait_records_parsed={tu.parsed}")
    health(f"build.trait_union_records={tu.checkpoint.get('records', 0)}")
    health(f"build.trait_union_s={tu.wall_s:.1f}")
    traits = tu.complete(gj.traits)

    # character identity (name@server@region), for distinct-player counts
    char_ids = (df["character"].fillna("?").astype(str) + "@"
                + df["server"].fillna("?").astype(str) + "@" + df["region"])
    char_codes, char_keys = pd.factorize(char_ids)
    char_arr = char_codes.tolist()
    # Player rating is a property of the character, not the parse, so it ships
    # once per character rather than once per row -- an array parallel to the
    # factorize codes. Rounded to whole points: season scores run to four
    # digits and the decimal is noise at that scale. -1 = not rated.
    rio = player_scores()
    charscore = [int(round(rio.get(k, -1))) if rio.get(k) is not None else -1
                 for k in char_keys]
    # per-row item level for the page's range filter (owner, 2026-09-17)
    if "item_level" in df.columns:
        _il = pd.to_numeric(df["item_level"], errors="coerce")
        _il = _il.where(_il > 0)                       # 0/negative = unknown too
        ilvl_arr = _il.fillna(0).round(0).astype(int).tolist()
        _known = _il.dropna()
        health(f"ilvl.unknown_rows={int(_il.isna().sum())}")
        health(f"ilvl.range={int(_known.min()) if len(_known) else 'none'}-{int(_known.max()) if len(_known) else 'none'}")
    else:
        ilvl_arr = [0] * len(df)
        health("ilvl.unknown_rows=all (no item_level column)")
    # the outage annotations the page may still be under-counted by
    gaps_pub, gaps_sup = _gaps_in_window(
        _load_json(ROOT / "data" / "collection_gaps.json", []))
    health(f"retention.gaps_published={len(gaps_pub)}")
    health(f"retention.gaps_suppressed={gaps_sup}")
    # what DISK holds: the pruner's last decision (scripts/prune_journals.py
    # writes data/processed/prune_state.json), shipped beside the page's own
    # window so the reader can see both halves of the policy
    disk = _load_json(ROOT / "data" / "processed" / "prune_state.json", None)
    if isinstance(disk, dict):
        RETENTION_INFO["disk"] = {k: disk.get(k) for k in
                                  ("days", "mode", "at", "anchor", "cut", "counts", "refused")}
        health(f"retention.disk.days={disk.get('days')}")
        health(f"retention.disk.mode={disk.get('mode')}")
        health(f"retention.disk.at={disk.get('at')}")
        health(f"retention.disk.cut={disk.get('cut')}")
        for k, v in (disk.get("counts") or {}).items():
            health(f"retention.disk.{k}={v}")
    else:
        RETENTION_INFO["disk"] = None
        health("retention.disk.mode=never_run")
    rated = sum(1 for v in charscore if v >= 0)
    if charscore:
        print(f"[{name}] player rating: {rated:,} of {len(charscore):,} "
              f"characters rated ({rated / len(charscore) * 100:.1f}%)")
    # beat-the-timer flag from the run's medal: 1 = timed (any chest count;
    # from the ranking medal), 0 = over timer, -1 = unknown
    timed = df["medal"].map(MEDAL_TIMED).fillna(-1).astype(int)
    patch = latest_tuning()
    post = post_tuning_flag(started, df["region"], patch)
    if patch:
        health(f"tuning.post_runs={int((post == 1).sum())}")
        health(f"tuning.pre_runs={int((post == 0).sum())}")
    # per-parse projected-tuning multiplier. This is a property of the parse
    # itself — derived from that player's own ability breakdown — so the client
    # can apply it row by row and every aggregate stays exact under any filter.
    tmul, proj = tuning_multipliers(df, post)
    # per-spec secondary-stat quantiles and best-player meta aggregates for
    # the spec frame; each absent until the gear journal carries its inputs,
    # feature-detected client-side like rating. Both journals come from
    # the single pass above and are shared with the sidecars below.
    stats_journal = gj.stats
    specstats = spec_stats_block(df, started, timed, name,
                                 journal=stats_journal)
    meta_journal = gj.meta
    specmeta = spec_meta_block(df, started, timed, name,
                               journal=meta_journal)

    payload = {
        "built": pd.Timestamp.now("UTC").strftime("%Y-%m-%d %H:%M UTC"),
        # the clock rows.dps stands on (dps_clock_note). A payload without this
        # field was built before 2026-11-13, on the keystone clock; the page's
        # footer reads it and says which one its figures are on
        "dps_clock": "fight",
        # runs collected vs published on this build; equal unless a MAX_RUNS
        # cap is back, in which case the client shows it (never a silent sample)
        "sample": dict(SAMPLE_INFO),
        "retention": {**RETENTION_INFO, "reset_rules": reset_rules_doc()},
        # what the leaderboard sweep listed / could not list (see above);
        # {} until a fetch on or after 2026-09-08 has run
        "coverage": coverage,
        # known collection outages, committed by hand when one is diagnosed
        # (data/collection_gaps.json: [{from, to, note}]); the page shades any
        # period that overlaps one (fleet finding F2, 2026-09-08)
        "gaps": gaps_pub,
        "gaps_suppressed": gaps_sup,
        "season": cfg["season"],
        "epoch": str(EPOCH.date()),
        "tuning": ({"label": patch.get("label"), "date": patch.get("date"),
                    "regions": patch.get("regions"),
                    "note": patch.get("note", ""),
                    "runs": int((post == 1).sum()),
                    # rows BEFORE the patch inside the window: the control
                    # group the "since tuning" split compares against. Under
                    # retention it goes to 0 once a patch is older than the window,
                    # and the page must say so rather than compare to nothing
                    "pre_runs": int((post == 0).sum())} if patch else None),
        "classes": classes, "specs": specs, "heroes": heroes,
        "dungeons": dungeons, "regions": regions, "roles": roles,
        "pars": derive_pars(df, dungeons),   # keystone timer per dungeon, seconds

        "rows": {
            "cls": cls_arr, "spec": spec_arr, "hero": hero_arr,
            "dun": dun_arr, "reg": reg_arr, "role": role_arr,
            "key": df["key_level"].astype(int).tolist(),
            # item level at the pull (WCL maxItemLevel), whole points; 0 =
            # unknown (47 of 1.66M rows on 2026-09-17). The page's item-level
            # range filter reads this; an unknown row passes only an
            # untouched range and the page prints how many it excluded.
            "ilvl": ilvl_arr,
            "deaths": df["deaths"].astype(int).tolist(),
            "dps": df["dps"].round(0).astype(int).tolist(),
            "dur": pd.to_numeric(df["duration_s"], errors="coerce")
                     .fillna(0).round(0).astype(int).tolist(),
            "kdur": (pd.to_numeric(df["keystone_s"], errors="coerce")
                     if "keystone_s" in df.columns
                     else pd.Series(0, index=df.index))
                    .fillna(0).round(0).astype(int).tolist(),
            "timed": timed.tolist(),
            "post": post.tolist(),
            "day": day.tolist(),
            "hr": hr.tolist(),
            "run": run_arr,
            "char": char_arr,
            **({"tmul": tmul} if tmul is not None else {}),
        },
        "charscore": charscore,
    }
    if proj:
        payload["projection"] = proj
    if specstats:
        payload["specstats"] = specstats
    if specmeta:
        payload["specmeta"] = specmeta
    blob = json.dumps(payload, separators=(",", ":"))
    # Big datasets ship pre-compressed: GitHub Pages' deploy step has a hard
    # 10-minute publish budget and a multi-tens-of-MB artifact blows it. The
    # client inflates via DecompressionStream, falling back to the plain file.
    gz = len(blob) > 8_000_000
    for d in SITE_DIRS:
        d.mkdir(exist_ok=True)
        out = d / cfg["out"]
        plain, packed = out, out.with_suffix(out.suffix + ".gz")
        if gz:
            plain.unlink(missing_ok=True)
            with gzip.open(packed, "wb", compresslevel=9) as fh:
                fh.write(blob.encode())
            print(f"[{name}] {len(df):,} rows -> {packed} "
                  f"({packed.stat().st_size / 1e6:.1f} MB gz, "
                  f"{len(blob) / 1e6:.1f} MB raw)")
        else:
            packed.unlink(missing_ok=True)
            plain.write_text(blob)
            print(f"[{name}] {len(df):,} rows -> {plain} "
                  f"({plain.stat().st_size / 1e6:.1f} MB raw)")
    # per-parse stats sidecar, row-aligned with the rows arrays above; it is
    # rewritten (or removed) in the same build as the payload, so a stale
    # copy can never sit next to a fresh data.json and misalign
    sidecar = stats_sidecar(df, stats_journal, name)
    for d in SITE_DIRS:
        out = d / "stats.json.gz"
        if sidecar is None:
            out.unlink(missing_ok=True)
        else:
            with gzip.open(out, "wt", encoding="utf-8",
                           compresslevel=9) as fh:
                fh.write(sidecar)
    if sidecar is not None:
        sz = (SITE_DIRS[0] / "stats.json.gz").stat().st_size
        print(f"[{name}] stats sidecar -> stats.json.gz "
              f"({sz / 1e6:.2f} MB gz, {len(sidecar) / 1e6:.1f} MB raw)")
    else:
        # The unlink itself goes on the record. stats_sidecar() has already
        # said WHY on the health channel; this line says the file is gone,
        # which is what the watchdog and a reader of build_health.txt can
        # check against the published site.
        health(f"[{name}] stats.json.gz REMOVED from the site directory")
    # the Omnium Folio sidecar, same discipline: rewritten or unlinked with the
    # payload, so a copy from an older build can never sit beside newer rows.
    # It is an extra: whatever goes wrong in it, the build goes on without it
    # and says so (the page then has no Folio tab).
    try:
        fdoc = folio_sidecar(df, gj.folio, name, built=payload.get("built"))
    except Exception as e:      # noqa: BLE001
        fdoc = None
        health(f"[{name}] folio sidecar FAILED and is not shipped: {type(e).__name__}: {e}")
        print(f"::warning::the Omnium Folio sidecar could not be built ({type(e).__name__}: {e}); "
              f"the site is published without it", flush=True)
    for d in SITE_DIRS:
        out = d / "folio.json.gz"
        if fdoc is None:
            out.unlink(missing_ok=True)
        else:
            with gzip.open(out, "wt", encoding="utf-8",
                           compresslevel=9) as fh:
                fh.write(fdoc)
    if fdoc is not None:
        sz = (SITE_DIRS[0] / "folio.json.gz").stat().st_size
        health(f"folio.size_gz={sz}")
        print(f"[{name}] folio sidecar -> folio.json.gz "
              f"({sz / 1e3:.0f} KB gz, {len(fdoc) / 1e6:.1f} MB raw)")
    # builds sidecar, same discipline: rewritten or unlinked with the payload
    builds = builds_sidecar(df, meta_journal, name, traits=traits)
    for d in SITE_DIRS:
        out = d / "builds.json.gz"
        if builds is None:
            out.unlink(missing_ok=True)
        else:
            with gzip.open(out, "wt", encoding="utf-8",
                           compresslevel=9) as fh:
                fh.write(builds)
    if builds is not None:
        sz = (SITE_DIRS[0] / "builds.json.gz").stat().st_size
        print(f"[{name}] builds sidecar -> builds.json.gz "
              f"({sz / 1e6:.2f} MB gz, {len(builds) / 1e6:.1f} MB raw)")
        n_imp, imp_no = getattr(builds_sidecar, "imports", (0, {}))
        health(f"builds.import_strings={n_imp}")
        health(f"builds.import_strings_refused={sum(imp_no.values())}")
        health("builds.import_strings_game_build="
               f"{getattr(builds_sidecar, 'game', None) or 'unknown'}")
    # (the Lightspire trinket sidecar, procs.json.gz, was removed 2026-09-30 on
    # the owner's word; a stale copy in a site dir is unlinked so no build ships it)
    for d in SITE_DIRS:
        (d / "procs.json.gz").unlink(missing_ok=True)
    # lazy talent-tree document, same rewritten-or-unlinked discipline; the
    # trait material is the whole-journal union, never a re-walk
    talents = talents_doc(name, usage=getattr(builds_sidecar, "usage", None),
                          traits=traits)
    for d in SITE_DIRS:
        out = d / "talents.json.gz"
        if talents is None:
            out.unlink(missing_ok=True)
        else:
            with gzip.open(out, "wt", encoding="utf-8",
                           compresslevel=9) as fh:
                fh.write(talents)
    if talents is not None:
        sz = (SITE_DIRS[0] / "talents.json.gz").stat().st_size
        print(f"[{name}] talents doc -> talents.json.gz "
              f"({sz / 1024:.0f} KB gz, {len(talents) / 1024:.0f} KB raw)")
        # nodes logged under a spec's label that the game does not show that
        # spec (left out of its panes), and specs the cache could not judge
        health("talents.foreign_nodes="
               f"{sum(getattr(talents_doc, 'foreign', {}).values())}")
        health(f"talents.foreign_specs={len(getattr(talents_doc, 'foreign', {}))}")
        health(f"talents.unjudged_specs={getattr(talents_doc, 'blind', 0)}")
    sync_icons(name)
    # The legacy builder's own clock (§7.4). Dual-emit's hard stop is this
    # line over 10 minutes on two consecutive days; the watchdog and a human
    # read it here, the Actions log API returns only tails.
    wall = time.perf_counter() - t_build
    health(f"build.wall_s={wall:.1f}")
    if wall > BUILD_WALL_TRIPWIRE_S:
        health("build.wall_tripped=1")
        print(f"::warning::legacy build took {wall / 60:.1f} min, over the "
              f"{BUILD_WALL_TRIPWIRE_S // 60}-minute tripwire "
              f"(partitioned_payload.md §7.4)", flush=True)
    write_health()


# --------------------------------------------------------------------------
# Weekly reset schedule, mirroring the dashboard's client-side rules (the
# partition tests assert the two tables agree). The LLM export that used to
# live here was removed on 2026-09-02 at the owner's request.
# --------------------------------------------------------------------------
RESET_RULES = {"US": (1, 15), "EU": (2, 4)}   # (weekday, hour UTC), Mon = 0
# Everything else (Korea, Taiwan, China, and a row with no region): Wednesday
# 23:00 UTC, Thursday 07:00 in Taipei and Beijing, 08:00 in Seoul. This read
# 22 until 2026-12-05. The data settles it. A key started after the reset
# cannot carry the outgoing week's affix, and the weekly affix shows from +5.
# Over the six Wednesdays from 2026-10-28 (the seeds of 2026-11-12 and
# 2026-12-05), every Asian run at +5 to +11 started in the 22:00 hour carries
# the OUTGOING affix (3 of 3: China 10-28 22:13 and 11-04 22:36, Korea 11-11
# 22:07) and every one in the 23:00 hour the incoming (7 of 7, the earliest
# at 23:40). Taiwan has no such run in either hour and rests on Raider.IO,
# whose season starts for kr, tw and cn are at 23:00 UTC in three seasons.
# One hour a week of Asian runs (4 of 34,216 in a 24-day seed) sat in the
# wrong reset.
RESET_DEFAULT = (2, 23)


def reset_rules_doc() -> dict:
    """The table as the payload carries it (retention.reset_rules): the page
    buckets by THIS, so a boundary cannot differ between the two. "*" is the
    rule for every region without one of its own."""
    return {**{reg: list(v) for reg, v in RESET_RULES.items()}, "*": list(RESET_DEFAULT)}


def reset_instants(now, regions):
    """Each region's most recent weekly reset, as a UTC instant."""
    out = {}
    for reg in regions:
        wd, hh = RESET_RULES.get(reg, RESET_DEFAULT)
        b = now.replace(hour=hh, minute=0, second=0, microsecond=0, nanosecond=0)
        b -= pd.Timedelta(days=(b.weekday() - wd + 7) % 7)
        if b > now:
            b -= pd.Timedelta(days=7)
        out[reg] = b
    return out


def reset_bounds(now, regions):
    """Day index (from EPOCH) of each region's most recent weekly reset.

    Calendar-day labels only. Bucketing a run must use reset_instants(): a
    day index cannot tell a US run at Tuesday 14:00 UTC (old reset) from one
    at 16:00 (new reset), and that fifteen-hour smear was visible on the
    dashboard as a reset that "began" with thousands of runs already in it.
    """
    return {reg: (b.normalize() - EPOCH.tz_localize("UTC")).days
            for reg, b in reset_instants(now, regions).items()}


# The build stamp main() compares against inputs_fingerprint(). It sat at the
# tail of the LLM-export region and was cut with it on 2026-09-02; every run
# for the next 2.5 hours failed on NameError because no suite runs main().
# test_build_entry.py now does.
STAMP_FILE = ROOT / "data" / ".build_stamp"


def inputs_fingerprint() -> str:
    """Hash of everything a build's output depends on.

    Every output embeds a "generated at" timestamp, so rebuilding unchanged
    data still rewrites ~45 MB of files that differ only by that line. During
    a long backfill the build runs often, and committing that churn is worse
    than useless. Fingerprinting the inputs makes a rebuild a no-op when
    nothing that matters moved.
    """
    h = hashlib.md5()
    for f in (ROOT / "data" / SEASON["csv"],
              ROOT / "data" / "tuning_patches.json",
              ROOT / "data" / "raw" / "abilities.jsonl",
              # the gear journal feeds the specstats
              # block; live copy first, committed export as the cold-start
              # fallback, matching the read order in the builders above
              GEAR_JOURNAL, GEAR_EXPORT,
              ROOT / "site" / "index.html",
              pathlib.Path(__file__)):
        h.update(f.name.encode())
        h.update(str(f.stat().st_size if f.exists() else 0).encode())
        if f.exists() and f.stat().st_size < 4_000_000:
            h.update(f.read_bytes())              # small inputs: hash content
        elif f.exists():
            h.update(str(int(f.stat().st_mtime)).encode())
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true",
                    help="rebuild even when no input has changed")
    args = ap.parse_args()
    fp = inputs_fingerprint()
    if not args.force and STAMP_FILE.exists() and \
            STAMP_FILE.read_text().strip() == fp:
        print("[build] inputs unchanged since the last build; nothing to do "
              "(--force to rebuild anyway)")
        return
    build("season", SEASON)
    # docs/ mirrors site/ for repo browsing; the payload is already written to
    # both, but the page itself was not, so the mirror served stale UI
    shutil.copyfile(ROOT / "site" / "index.html", ROOT / "docs" / "index.html")
    index = ROOT / "site" / "index.html"
    docs_index = ROOT / "docs" / "index.html"
    docs_index.write_text(index.read_text())
    print(f"mirrored {index} -> {docs_index}")
    STAMP_FILE.write_text(inputs_fingerprint())


if __name__ == "__main__":
    main()
