#!/usr/bin/env python3
"""The test realm (PTR) as a second source: where its files live, and its switch.

Everything the test realm reads or writes is named HERE and nowhere else, so that no test-realm file can land
where the live side reads and no live file can be written by test-realm code:

  data/ptr.json            the committed switch and per-source record (read_switch below)
  data/ptr/                the committed recovery seed: six small gzip files, written by every collection and
                           committed with the daily export. After a lost cache they are what keeps a run from
                           being pulled from Warcraft Logs a second time
  data/processed/ptr/      P, everything else. It rides the Actions cache with the live journals (the cache's path
                           list is data/raw and data/processed and must never change) and mirrors the repository's
                           own layout, so scripts/build_ptr.py can run the unchanged builder against it
  site/ptr/                what the hourly run publishes: a copy of P/site made just before the upload

scripts/fetch_ptr.py collects, scripts/build_ptr.py builds. Both import this module; neither defines a path.
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SWITCH_FILE = ROOT / "data" / "ptr.json"
SEED_DIR = ROOT / "data" / "ptr"
P = ROOT / "data" / "processed" / "ptr"

# the collector's own state
STATE_DIR = P / "state"
REPORTS_FILE = STATE_DIR / "reports.json"          # every listed report and how far it was read
RUNS_FILE = STATE_DIR / "runs.jsonl"               # every completed key found in a fight list
DONE_FILE = STATE_DIR / "done.txt"                 # code:fid <TAB> OK | FAILED <TAB> why
RAW_FILE = P / "raw" / "summaries.jsonl"           # the Summary table of every fetched run, as returned

# what the builder reads, at the places the builder looks for them under a root
PLAYERS_FILE = P / "data" / "processed" / "players.jsonl"
GEAR_FILE = P / "data" / "processed" / "gear.jsonl"
FETCH_HEALTH = P / "data" / "processed" / "fetch_health.txt"
CSV_FILE = P / "data" / "mythic_runs.csv.gz"
PARS_FILE = P / "data" / "ptr_pars.json"           # timers found from the in-game ratings
NAMES_FILE = P / "data" / "ptr_names.json"         # item and enchant names as the logs themselves give them

# the test realm's own icon images (<name>.jpg) for items and spells the live icon store does not hold; the
# builder copies them into its site folder as icons/, so they are published at ptr/icons/ and never mix with live's
ICONS_DIR = P / "icons"
ICONS_STATE = P / "icons_state.json"               # which names were asked for and when, so a failed one waits a day

# the talent trees of the test realm's own game build (scripts/fetch_ptr_traits.py) and its health lines, which
# the builder folds into the test realm's build_health.txt
TRAITS_HEALTH = P / "data" / "ptr_traits_health.txt"

# what the builder writes, and where the hourly run publishes it
SITE_DIR = P / "site"
META_NAME = "meta.json"
PUBLISHED_DIR = ROOT / "site" / "ptr"

# the committed seed: (file in data/ptr/, the file it restores)
SEED_FILES = (
    ("reports.json.gz", REPORTS_FILE),
    ("runs.jsonl.gz", RUNS_FILE),
    ("done.txt.gz", DONE_FILE),
    ("players.jsonl.gz", PLAYERS_FILE),
    ("gear.jsonl.gz", GEAR_FILE),
    ("names.json.gz", NAMES_FILE),
)

# The collection's share of an hourly run. The STANDING values are 8 minutes and a reserve of 5,500 points left
# under the ceiling for the next live run (what an hourly live run needs of the window: measured by the Folio
# backfill of 2026-12-06, where a reserve of 2,500 cost the next hourly run its fresh runs). The file may ask for
# more, up to 45 minutes and a reserve of nothing, for the first read of everything the test zones hold (owner,
# 2026-12-21: "It is fine to completely block live runs to get this feature out sooner."). The 70 % cap is not in
# this file and no value here can pass it.
MINUTES_DEFAULT, MINUTES_MIN, MINUTES_MAX = 8.0, 1.0, 45.0
RESERVE_DEFAULT, RESERVE_MIN = 5500.0, 0.0


def read_switch(path: pathlib.Path | None = None, log=print) -> dict:
    """The switch as the code should act on it. Never raises.

    A missing or unreadable file, a file that is not an object, or enabled other than true is the source turned
    off: {"enabled": False, ...defaults}. Numbers are clamped (minutes to 1..45, reserve to nothing below 0; a
    missing or malformed one is the standing value, 8 minutes and 5,500 points).

    product is the game-data product the test realm's tables are read at (wago.tools, e.g. "wowxptr"); wowhead is
    the path segment of wowhead's test environment (e.g. "ptr-2"). Either is "" when absent or not a plain word,
    and then nothing is asked of that service for the test realm."""
    path = SWITCH_FILE if path is None else pathlib.Path(path)
    off = {"enabled": False, "label": "", "zones": [], "encounters": {}, "minutes": MINUTES_DEFAULT,
           "reserve": RESERVE_DEFAULT, "folio": False, "region": "PTR", "product": "", "wowhead": ""}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return off
    except (OSError, ValueError) as e:
        log(f"[ptr] {path.name} unreadable ({type(e).__name__}: {e}); the test realm is treated as off")
        return off
    if not isinstance(doc, dict) or doc.get("enabled") is not True:
        return off

    def num(key, default, lo, hi):
        v = doc.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return default
        return float(min(max(v, lo), hi))

    def whole(v):
        """A zone id written 64 or 64.0; anything else (a flag, text, a fraction, zero or less) is no zone."""
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return None
        return int(v) if float(v).is_integer() and v > 0 else None

    zr = doc.get("zones")
    zones = [z for z in (whole(v) for v in zr) if z is not None] if isinstance(zr, list) else []
    if isinstance(zr, list) and len(zones) != len(zr):
        log(f"[ptr] {path.name}: {len(zr) - len(zones)} of {len(zr)} zones are not whole positive numbers and are "
            f"left out")
    enc = {}
    for k, v in (doc.get("encounters") or {}).items() if isinstance(doc.get("encounters"), dict) else ():
        try:
            if isinstance(v, str) and v.strip():
                enc[int(k)] = v.strip()
        except (TypeError, ValueError):
            continue
    if not zones or not enc:
        log(f"[ptr] {path.name} names no zone or no encounter; the test realm is treated as off")
        return off
    region = doc.get("region")

    def word(key):
        v = doc.get(key)
        ok = isinstance(v, str) and 0 < len(v) <= 16 and all(c.islower() or c.isdigit() or c in "-_" for c in v)
        return v if ok and v.isascii() else ""

    return {"enabled": True,
            "label": str(doc.get("label") or "PTR"),
            "zones": zones, "encounters": enc,
            "minutes": num("minutes", MINUTES_DEFAULT, MINUTES_MIN, MINUTES_MAX),
            "reserve": num("reserve", RESERVE_DEFAULT, RESERVE_MIN, 1e9),
            "folio": doc.get("folio") is True,
            "region": region.strip() if isinstance(region, str) and region.strip() else "PTR",
            "product": word("product"), "wowhead": word("wowhead")}


if __name__ == "__main__":
    # For the workflow's shell. `python scripts/ptr_source.py enabled` exits 0 when the source is on and 1 when it
    # is off. `python scripts/ptr_source.py seconds` prints the collection's share of the run in whole seconds
    # (480 for the standing 8 minutes, also when the source is off), so the step can size its own clock.
    import sys
    sw = read_switch(log=lambda *_: None) if sys.argv[1:] == ["seconds"] else read_switch()
    if sys.argv[1:] == ["enabled"]:
        raise SystemExit(0 if sw["enabled"] else 1)
    if sys.argv[1:] == ["seconds"]:
        print(int(round(sw["minutes"] * 60)))
        raise SystemExit(0)
    print(json.dumps({k: v for k, v in sw.items()}, indent=1, default=str))
