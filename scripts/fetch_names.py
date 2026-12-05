#!/usr/bin/env python3
"""Resolve item / enchant / embellishment names into committed caches.

The gear journal stores ids only (names are presentation noise at collection
time), but the Builds screen wants "Luminant Verdict's Unwavering Gaze", not
#249961. This script runs BETWEEN fetch_data.py and build_site_data.py: it
scans the journal for ids the caches have never seen and resolves just those
against wago.tools' db2 CSV exports (per-id fetches -- the endpoint's `any:`
multi-id filter verifiably returns nothing), then rewrites the caches sorted
so their diffs stay stable. build_site_data.py never fetches: it reads these
caches only, and a missing cache degrades to all-null names.

Cache files (committed; GROW-ONLY within a game build -- merged, never
overwritten -- and RECONCILED with the live tables when the build changes, see
THE BUILD below):
  data/names_items.json     {"<itemid>": {"n": "...", "q": 4} | {"n": null}}
  data/names_enchants.json  {"<enchid>": "cleaned name" | null}
  data/crafted_ids.json     sorted int list: CraftingData's CraftedItemIDs AT
                            THE LIVE BUILD (the table as read, not a union)
  data/emb_markers.json     sorted int list -- the Embellished limit-category
                            marker bonus ids (whole-table probe, grow-only)
  data/emb_identity.json    {"ids": [...], "names": {"<bonusid>": "name"},
                            "run": {...}} -- the EMBELLISHMENT IDENTITY map,
                            derived whole from db2 every run (§ below).
                            "names" is grow-only and POSITIVE ONLY: a null is
                            never stored, so an unresolved id is simply absent
                            and retried at one request. Hand entries survive.
  data/emb_items.json       {"<itemid>": "name"} -- the handful of items that
                            are INTRINSICALLY embellished (ItemSparse carries
                            an Embellished LimitCategory directly, 6 today).
  data/emb_overrides.json   {"names": {...}, "ids": [...]} -- HUMAN ONLY,
                            never machine-written, highest precedence.
  data/names_bonus_emb2.json RETIRED (v2). Read once by a migration that
                            copies its truthy values and DROPS its nulls.
  data/names_icons.json     {"<itemid>": "inv_..." | null} -- icon NAME per
                            item id (wowhead XML), resolved only for ids the
                            item cache already knows; null = asked, absent

Icon IMAGES are downloaded once per unseen icon name (zamimg medium JPGs,
~2-6 KB each) into data/processed/icons/<icon>.jpg; the build step copies
them into site/icons/ for self-hosting -- the page never hotlinks and never
runs third-party scripts.

THE BUILD (2026-12-05). Every game table is read at the LIVE retail build
(fetch_traits.live_build, the same reading the talent trees are pinned to).
Asked without a build, wago.tools answers from its newest build of any
product. From 2026-12-03 that was the 12.2.0 test realm: fourteen crafted item
ids that are not in the live game entered data/crafted_ids.json the next day,
and the embellishment identity map was being derived from test-realm tables
two days after patch 12.1.7 (in the hours a runner's request was not served
from the site's edge cache, which holds a table per URL for hours). When the
live build cannot be learned no table is asked at all: a wrong answer to a
per-id question is cached as "asked, no name" and never asked again. The same
when the build read is OLDER than the one the caches were last reconciled at:
the game does not go backwards, so that reading is wrong.

"Live" is the newest build listed that is not staged for download. The list
is one for the whole world while the regions patch over two days, so for a
day or two at a patch the tables are a build ahead of some players.

RECONCILED ON A NEW BUILD. Asking only for ids never seen means a name is
read once and kept: an item patch 12.1.7 renamed ("Veilweaver Trousers" to
"Veilweaver's Trousers") kept its old name on the page, and 26 enchants cached
as nameless have had a name in the table since. So when the live build is not
the one in data/processed/names_build.json, two tables are read whole (ItemSparse
streamed, three columns; SpellItemEnchantment) and every cached entry is put
against them: a name the table gives differently is replaced, a cached null
the table now names is filled, and nothing is ever blanked by a table that
lacks an id. A hand-typed name therefore survives only where the table has
none. Refused, with the caches left alone, when the table does not know nine
in ten of the items the cache names or would rename more than one in fifty:
that is the wrong table, not a patch. The crafted list is the live table as
read (the union kept fourteen test-realm ids alive from the Actions cache
after they were removed by hand), unless it comes back under nine tenths of
the cached list.

Failure contract: a value of null means "asked, the source had no name" and
is never re-asked; an ABSENT key means "not asked yet / fetch failed" and is
retried next run. Any network failure logs one line and the script still
exits 0 -- name resolution must never block a build.

EMBELLISHMENT IDENTITY (v3, 2026-08-30) -- the one place that contract does
NOT apply. Two versions failed here, both silently:
  v1 named a bonus id by walking bonus -> ItemBonusTreeNode -> MCRI -> Item
     -> ItemSparse. That chain closes for EVERY optional crafting reagent,
     so stat missives and sparks were named as embellishments.
  v2 guarded the same walk on the reagent's Embellished ItemSparse
     LimitCategory. Measured against live db2: that field is 0 on every
     crafting reagent in the game and non-zero on exactly SIX non-reagent
     WORN items -- the guard rejected 100% of candidates BY CONSTRUCTION,
     and each rejection was cached as a permanent null.
v3 never asks a question per bonus id. It derives ONE global identity set
from two whole-table fetches and tests membership:
  IDENTITY = the non-marker bonus lists emitted (full, cycle-guarded
  recursion) by an ItemBonusTreeNode tree that emits a MARKER and has a
  ModifiedCraftingReagentItem row, minus any id also emitted by a
  non-marker tree (leak guard, counted).
Measured 2026-08-30: 4,410 trees -> 53 emit a marker directly (every one
with exactly 2 children) + 1 through a subtree = 54; 49 are reagent-backed;
49 identity ids, 0 leaked, 48 named. Draconic Missive (8791), Spark of
Tides (13751) and Spark of Radiance (12066) are all absent from the set, so
an item carrying an embellishment AND a missive AND a spark still resolves
to exactly one identity. Because the candidate universe is db2-bounded and
tiny, a failure to name is stored as ABSENCE, never as a null -- the bug
class that made v2 unrecoverable cannot recur.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import time

import requests

try:                               # the journal scan parses a million records;
    import orjson                  # orjson halves the parse. json.dumps writes

    def _loads(b):                 # NaN/Infinity literals that orjson refuses,
        try:                       # so those lines fall back to json and no
            return orjson.loads(b)         # record is lost either way
        except ValueError:
            return json.loads(b)
except ImportError:                # pip line without orjson: same results, slower
    _loads = json.loads

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
GEAR_FILE = DATA / "processed" / "gear.jsonl"
GEAR_CSV = DATA / "gear.jsonl.gz"
NAMES_ITEMS = DATA / "names_items.json"
NAMES_ENCHANTS = DATA / "names_enchants.json"
CRAFTED_IDS = DATA / "crafted_ids.json"
EMB_MARKERS = DATA / "emb_markers.json"
NAMES_BONUS_EMB2 = DATA / "names_bonus_emb2.json"   # RETIRED, migration only
EMB_IDENTITY = DATA / "emb_identity.json"
EMB_ITEMS = DATA / "emb_items.json"
EMB_OVERRIDES = DATA / "emb_overrides.json"
NAMES_ICONS = DATA / "names_icons.json"
ICONS_DIR = DATA / "processed" / "icons"
# The journal scan's checkpoint (2026-09-09): the live journal is append-only
# (fetch_data appends, never rewrites; a reseed changes the head or the bytes
# before the offset and is caught below), so the ids already seen are kept
# here with the byte offset they cover and only the appended lines are read.
# 4.4 GB / 80 s a run before; a few hundred lines after. Same discipline as
# build_site_data's TraitUnion (partitioned_payload.md section 7.4). Rides the
# journal cache (data/processed), not committed.
SCAN_STATE = DATA / "processed" / "names_scan.json"
SCAN_V = 1
SCAN_HEAD = 65536                  # bytes hashed at the head / before the offset

WAGO = "https://wago.tools/db2"
WOWHEAD_XML = "https://www.wowhead.com/item={iid}&xml"
ZAM_ICON = "https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg"
HEADERS = {"User-Agent": "wowlogs-collector/1.0"}
SLEEP_S = 0.15
TIMEOUT_S = 30

# <icon displayId="...">inv_helm_...</icon> in wowhead's item XML
ICON_TAG_RE = re.compile(r"<icon[^>]*>([^<]+)</icon>")
# icon names become filenames and URL segments: anything outside this strict
# alphabet is discarded as junk rather than written to disk
ICON_NAME_RE = re.compile(r"[a-z0-9_\-]+", re.IGNORECASE)

# "Enchant Helm - Empowered Rune of Avoidance |A:...|a" -> the rune name:
# strip the atlas markup and the "Enchant <slot> - " prefix
ATLAS_RE = re.compile(r"\|A:[^|]*\|a")
ENCH_PREFIX_RE = re.compile(r"^Enchant .*? - ")
# Blizzard's client-side substitution tokens. Name_lang on a stat enchantment
# is frequently the stat LINE rather than a name -- "+$k1 Intellect & +$k2
# Stamina" -- because the human name lives on the armour kit item, not on the
# enchantment row. $k1/$k2 are filled in by the game client from the wearer's
# item level, so nothing we can fetch will ever resolve them. Shipping the raw
# string put "+$k1 Intellect & +$k2 Stamina" on screen as the most-used leg
# enchant on every spec. Strip the token and the "+" it belongs to, and keep
# the stats: "Intellect & Stamina" is what the enchant actually is, and it is
# worth far more than blanking a row 98.8% of the field is wearing.
# (also "$13611s1 Mining" and "+$323923s1% Mana": a spell id before the letter, a percent sign after the token)
SUBST_RE = re.compile(r"\+?\s*\$\d*[a-zA-Z]+\d*%?")
TIDY_RE = re.compile(r"\s{2,}")
# The client's colour escapes: "|cnIQ4:Incandescent Essence|r" (a named colour) and "|cffa335ee...|r" (a hex
# one). Five enchant names carried them onto the page.
COLOR_RE = re.compile(r"\|c(?:n[^:|]*:|[0-9a-fA-F]{8})|\|r")

_FAILED = object()   # network failure sentinel: retry next run, store nothing


def clean_enchant_name(raw: str | None) -> str | None:
    """Human name from SpellItemEnchantment.Name_lang, or None when empty."""
    if not isinstance(raw, str) or not raw:
        return None
    s = ENCH_PREFIX_RE.sub("", COLOR_RE.sub("", ATLAS_RE.sub("", raw)))
    s = TIDY_RE.sub(" ", SUBST_RE.sub("", s))
    s = s.strip(" &+,-").strip()
    return s or None


def merge_grow_only(cache: dict, new: dict) -> int:
    """Add keys the cache lacks; NEVER overwrite (manual entries survive)."""
    added = 0
    for k, v in new.items():
        if k not in cache:
            cache[k] = v
            added += 1
    return added


def unseen(ids, cache: dict) -> list[int]:
    """Ids never asked about. A cached null was asked -- not retried."""
    return sorted(i for i in ids if str(i) not in cache)


def _field(row: dict, *names: str) -> str | None:
    """First present column among spelling variants (wago flattens arrays
    as either Value_0 or Value[0] depending on table/export vintage)."""
    for nm in names:
        if nm in row:
            return row[nm]
    return None


def _get_raw(url: str):
    """One raw GET -> response bytes, or _FAILED on any error. Same spacing
    and UA discipline as the CSV fetches; never raises."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT_S)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r.content
    except Exception as e:                       # noqa: BLE001 -- never block
        print(f"[names] fetch failed: {url} ({e})", flush=True)
        return _FAILED
    finally:
        time.sleep(SLEEP_S)


def fetch_icon_name(iid: int):
    """The icon name for an item id off wowhead's item XML, None when the
    page carries no usable <icon> (asked-and-absent: cached as null)."""
    raw = _get_raw(WOWHEAD_XML.format(iid=iid))
    if raw is _FAILED:
        return _FAILED
    m = ICON_TAG_RE.search(raw.decode("utf-8", "replace"))
    if not m:
        return None
    name = m.group(1).strip().lower()
    return name if ICON_NAME_RE.fullmatch(name) else None


def _get_csv(path: str, params: dict | None = None):
    """One wago.tools CSV fetch -> list of row dicts, or _FAILED on any
    error. An empty list is a REAL answer (no such row); _FAILED is not."""
    try:
        r = requests.get(f"{WAGO}/{path}/csv", params=params,
                         headers=HEADERS, timeout=TIMEOUT_S)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        return list(csv.DictReader(io.StringIO(r.text)))
    except Exception as e:                       # noqa: BLE001 -- never block
        print(f"[names] fetch failed: {path} {params or ''} ({e})",
              flush=True)
        return _FAILED
    finally:
        time.sleep(SLEEP_S)


# The game build this run's tables are read at; set by main() before the first table is asked.
BUILD = None
# The build the caches were last reconciled at. Rides the journal cache, not committed: a lost cache costs one
# more reconcile (two table reads), nothing else.
NAMES_STATE = DATA / "processed" / "names_build.json"
RECONCILE_MIN_KNOWN = 0.90      # of the items the cache names, the share the table must know
RECONCILE_MAX_RENAMED = 0.02    # ... and the share it may rename (never fewer than 25 allowed)
CRAFTED_MIN_SHARE = 0.90        # the live crafted table against the cached list


def _ver(v) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return ()


def _get_cols(path: str, cols: tuple, build: str):
    """A WHOLE db2 table at `build`, streamed, keeping only `cols` -> {id: {col: value}}, or _FAILED. ItemSparse is
    52 MB and a hundred columns wide; read whole into dicts it is over a gigabyte."""
    try:
        with requests.get(f"{WAGO}/{path}/csv", params={"build": build}, headers=HEADERS,
                          timeout=TIMEOUT_S * 4, stream=True) as r:
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raw.decode_content = True
            rd = csv.reader(io.TextIOWrapper(r.raw, encoding="utf-8", newline=""))
            head = next(rd, None) or []
            ix = {c: head.index(c) for c in cols if c in head}
            if "ID" not in ix or len(ix) < 2:
                raise RuntimeError(f"columns {cols} not all in the table's header")
            out = {}
            for row in rd:
                if len(row) > ix["ID"] and row[ix["ID"]].isdigit():
                    out[row[ix["ID"]]] = {c: (row[i] if i < len(row) else "") for c, i in ix.items()}
            return out
    except Exception as e:                       # noqa: BLE001 -- never block
        print(f"[names] fetch failed: {path} (whole table at {build}) ({e})", flush=True)
        return _FAILED
    finally:
        time.sleep(SLEEP_S)


def reconcile_names(items_c: dict, enchs_c: dict, build: str, log=print):
    """Put every cached item and enchant name against the live tables. Mutates the two caches; returns the counts,
    {"refused": why} when the tables look wrong (nothing changed), or _FAILED when a table could not be read."""
    it = _get_cols("ItemSparse", ("ID", "Display_lang", "OverallQualityID"), build)
    if it is _FAILED:
        return _FAILED
    en = _get_cols("SpellItemEnchantment", ("ID", "Name_lang"), build)
    if en is _FAILED:
        return _FAILED
    named = [k for k, v in items_c.items() if isinstance(v, dict) and v.get("n")]
    known = sum(1 for k in named if (it.get(k) or {}).get("Display_lang"))
    renames = [(k, items_c[k]["n"], it[k]["Display_lang"]) for k in named
               if (it.get(k) or {}).get("Display_lang") and it[k]["Display_lang"] != items_c[k]["n"]]
    if len(named) >= 50 and known < RECONCILE_MIN_KNOWN * len(named):
        return {"refused": f"the item table at {build} knows {known:,} of the {len(named):,} items the cache names"}
    if len(renames) > max(25, RECONCILE_MAX_RENAMED * len(named)):
        return {"refused": f"the item table at {build} would rename {len(renames):,} of {len(named):,} cached items"}
    out = {"items_renamed": 0, "items_filled": 0, "quality": 0, "enchants_renamed": 0, "enchants_filled": 0,
           "items_checked": len(items_c), "enchants_checked": len(enchs_c)}
    shown = 0
    for k, v in items_c.items():
        row = it.get(k)
        if not isinstance(v, dict) or not row:
            continue
        nm = row.get("Display_lang") or None
        if nm and nm != v.get("n"):
            kind = "items_renamed" if v.get("n") else "items_filled"
            if shown < 40:
                log(f"[names] item {k}: {v.get('n')!r} -> {nm!r}", flush=True)
                shown += 1
            v["n"] = nm
            out[kind] += 1
        q = row.get("OverallQualityID")
        if nm and q is not None and str(q).isdigit() and v.get("q") != int(q):
            v["q"] = int(q)
            out["quality"] += 1
    for k, v in list(enchs_c.items()):
        row = en.get(k)
        nm = clean_enchant_name(row.get("Name_lang")) if row else None
        if nm and nm != v:
            kind = "enchants_renamed" if v else "enchants_filled"
            if shown < 80:
                log(f"[names] enchant {k}: {v!r} -> {nm!r}", flush=True)
                shown += 1
            enchs_c[k] = nm
            out[kind] += 1
    return out


def live_build():
    """The live retail game build, or None when it cannot be learned."""
    import fetch_traits              # late: fetch_traits imports this module
    return fetch_traits.live_build()


def _table(path: str, params: dict | None = None):
    """One db2 table (or a filtered slice of it) at the live game build. With
    no build known nothing is asked and the answer is _FAILED, which every
    caller treats as 'retry next run': the caches are grow-only."""
    if not BUILD:
        return _FAILED
    return _get_csv(path, {**(params or {}), "build": BUILD})


def load_json(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def save_cache(path: pathlib.Path, obj) -> None:
    """Sorted, one entry per line -- stable diffs for the weekly commit."""
    if isinstance(obj, dict):
        obj = {k: obj[k] for k in sorted(obj, key=int)}
    else:
        obj = sorted(set(obj))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    tmp.replace(path)


def _sha_range(path: pathlib.Path, start: int, length: int) -> str:
    with open(path, "rb") as fh:
        fh.seek(start)
        return hashlib.sha1(fh.read(length)).hexdigest()[:16]


def _scan_mismatch(cp: dict, src: pathlib.Path, size: int) -> str:
    """Why the checkpoint no longer describes `src`; "" when it does."""
    if cp.get("v") != SCAN_V:
        return "state_version"
    if cp.get("src") != src.name:
        return "source_changed"
    off, head_len = cp.get("offset"), cp.get("head_len")
    if not isinstance(off, int) or off < 0 or not isinstance(head_len, int):
        return "corrupt_state"
    if size < off:
        return "journal_shorter"
    if head_len != min(SCAN_HEAD, off) or \
            _sha_range(src, 0, head_len) != cp.get("head_sha"):
        return "head_changed"
    # a reseed that kept the head but rewrote the body almost surely changed
    # the bytes just before the offset
    if _sha_range(src, off - head_len, head_len) != cp.get("tail_sha"):
        return "body_changed"
    return ""


def _scan_line(raw: bytes, items: set, enchs: set) -> None:
    line = raw.strip()
    if not line:
        return
    try:
        rec = _loads(line)
    except ValueError:
        return                             # tolerate a torn trailing line
    gear = rec.get("gear") if isinstance(rec, dict) else None
    if not isinstance(gear, list):
        return
    for it in gear:
        if not isinstance(it, dict):
            continue
        if isinstance(it.get("id"), int) and it["id"]:
            items.add(it["id"])
        if isinstance(it.get("ench"), int) and it["ench"]:
            enchs.add(it["ench"])


def scan_journal():
    """(item ids, enchant ids) seen anywhere in the gear journal.

    Incremental over the live journal: the ids from the bytes already walked
    are restored from SCAN_STATE and only the lines appended since are
    parsed, so the result equals a whole walk exactly (the journal is
    append-only; a checkpoint that no longer describes the file triggers one
    whole rebuild). A torn trailing line counts for this run's result but
    not for the checkpoint, which never moves past bytes still being
    written. The committed .gz export (cold start only) is walked whole.
    """
    src = GEAR_FILE if GEAR_FILE.exists() else GEAR_CSV
    items: set[int] = set()
    enchs: set[int] = set()
    if not src.exists():
        print("[names] no gear journal found; table refreshes only")
        return items, enchs
    t0 = time.perf_counter()
    if src.suffix == ".gz":
        with gzip.open(src, "rb") as fh:
            for raw in fh:
                _scan_line(raw, items, enchs)
        print(f"[names] journal scan: whole {src.name} "
              f"({time.perf_counter() - t0:.1f}s)", flush=True)
        return items, enchs
    size = src.stat().st_size
    cp = load_json(SCAN_STATE, None)
    start, reason = 0, "no_state"
    if isinstance(cp, dict):
        reason = _scan_mismatch(cp, src, size)
        if not reason:
            try:
                items = {int(x) for x in cp.get("items", ())}
                enchs = {int(x) for x in cp.get("enchs", ())}
                start = cp["offset"]
            except (TypeError, ValueError):
                items, enchs, start, reason = set(), set(), 0, "corrupt_state"
    lines, off, tail = 0, start, None
    with open(src, "rb", buffering=8 << 20) as fh:
        fh.seek(start)
        pos = start
        for raw in fh:
            pos += len(raw)
            if not raw.endswith(b"\n"):
                tail = raw                     # by construction the last chunk
                break
            lines += 1
            off = pos
            _scan_line(raw, items, enchs)
    head_len = min(SCAN_HEAD, off)
    state = {"v": SCAN_V, "src": src.name, "offset": off, "size": size,
             "head_len": head_len, "head_sha": _sha_range(src, 0, head_len),
             "tail_sha": _sha_range(src, off - head_len, head_len),
             "lines": (int(cp.get("lines", 0)) if not reason else 0) + lines,
             "items": sorted(items), "enchs": sorted(enchs)}
    SCAN_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SCAN_STATE.with_name(SCAN_STATE.name + ".tmp")
    tmp.write_text(json.dumps(state, separators=(",", ":")))
    os.replace(tmp, SCAN_STATE)
    if tail is not None:
        # this run sees what a whole walk over the current bytes sees; the
        # checkpoint (already saved) does not
        _scan_line(tail, items, enchs)
    dt = time.perf_counter() - t0
    if reason:
        print(f"[names] journal scan REBUILT from the whole {src.name} "
              f"({reason}): {lines:,} lines, {len(items):,} item ids, "
              f"{len(enchs):,} enchant ids ({dt:.1f}s)", flush=True)
    else:
        print(f"[names] journal scan incremental: {lines:,} new lines since "
              f"byte {start:,}, {len(items):,} item ids, {len(enchs):,} "
              f"enchant ids ({dt:.1f}s)", flush=True)
    return items, enchs


def fetch_item(iid: int):
    rows = _table("ItemSparse", {"filter[ID]": f"exact:{iid}"})
    if rows is _FAILED:
        return _FAILED
    if not rows:
        return {"n": None}
    nm = _field(rows[0], "Display_lang") or None
    out: dict = {"n": nm}
    q = _field(rows[0], "OverallQualityID", "Quality")
    if q is not None and str(q).isdigit():
        out["q"] = int(q)
    return out


def fetch_enchant(eid: int):
    rows = _table("SpellItemEnchantment", {"filter[ID]": f"exact:{eid}"})
    if rows is _FAILED:
        return _FAILED
    if not rows:
        return None
    return clean_enchant_name(_field(rows[0], "Name_lang"))


def fetch_crafted() -> set[int] | object:
    """Every CraftedItemID in CraftingData -- the crafted-item universe."""
    rows = _table("CraftingData")
    if rows is _FAILED:
        return _FAILED
    out = set()
    for r in rows:
        v = _field(r, "CraftedItemID")
        if v and str(v).isdigit() and int(v) > 0:
            out.add(int(v))
    return out


def fetch_emb_cats() -> set[str] | object:
    """ItemLimitCategory ids whose name contains "Embellished"
    (512 Embellished, 697 Outdoor Embellished today)."""
    cats = _table("ItemLimitCategory")
    if cats is _FAILED:
        return _FAILED
    return {str(r.get("ID")) for r in cats
            if "embellished" in (_field(r, "Name_lang") or "").lower()}


def fetch_markers(emb_cats: set[str]) -> dict[int, None] | object:
    """Embellishment marker bonus ids: ItemBonus rows of Type=35 whose
    ItemLimitCategory is an Embellished category. The marker is generic;
    identity comes from the reagent bonus resolved separately."""
    if not emb_cats:
        return {}
    rows = _table("ItemBonus", {"filter[Type]": "exact:35"})
    if rows is _FAILED:
        return _FAILED
    out: dict[int, None] = {}
    for r in rows:
        if str(_field(r, "Value_0", "Value[0]")) in emb_cats:
            pid = _field(r, "ParentItemBonusListID")
            if pid and str(pid).isdigit():
                out[int(pid)] = None
    return out


def _int(v) -> int:
    """A db2 CSV cell as a positive int; 0 for empty/absent/garbage."""
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def derive_emb_identity(marker_ids: set[int]):
    """The whole embellishment identity map, from two whole-table fetches.

    -> ({bonus id: owning reagent-backed tree}, {tree: MCRI id}, stats)
    or _FAILED (network) -- on _FAILED the caller writes NOTHING, so the
    previous map survives and the site degrades to the generic bucket at
    worst, never to a wrong name.

    An embellishment reagent's ItemBonusTree emits the Embellished MARKER
    bonus list as one of its children; nothing else in the game does. That
    is the entire discriminator, and it is structural rather than
    statistical: no field, flag or threshold anywhere says "embellishment".
    Two guards, each other's insurance (both measured 0-cost today, and
    direct-children-only vs. backed+recursion produce the IDENTICAL set):
      * MCRI-BACKING -- only a tree that is literally some craftable
        reagent's tree may contribute identity. It excludes ids whose
        marker is inherited up an ancestor chain (8809 via unbacked tree
        3902), which is exactly the shape of reasoning that produced v1.
      * the LEAK GUARD -- an id ALSO emitted by a tree unrelated to any
        marker tree is dropped and COUNTED, never silently absorbed.
    Recursion is full and cycle-guarded, not one level: nested chains
    exist (5287 -> 5102 -> 5974).

    The leak guard compares against marker trees AND THEIR DESCENDANTS. A
    marker tree's own subtree emits its identity id too, so comparing
    against the marker trees alone would drop the identity of any nested
    reagent-backed tree -- the exact case the recursion exists to catch.
    Re-derived live 2026-08-30: both readings give the identical 49 ids
    with zero drops today, so this costs nothing and is the only one that
    survives Blizzard nesting a backed tree.
    """
    nodes = _table("ItemBonusTreeNode")
    if nodes is _FAILED:
        return _FAILED
    mcri = _table("ModifiedCraftingReagentItem")
    if mcri is _FAILED:
        return _FAILED

    by_parent: dict[int, list] = {}
    for r in nodes:
        p = _int(_field(r, "ParentItemBonusTreeID"))
        if p:
            by_parent.setdefault(p, []).append(r)
    depth = [0]

    def emits(t: int, seen: frozenset = frozenset()) -> set:
        if t in seen:
            return set()                       # cycle guard: never recurse in
        depth[0] = max(depth[0], len(seen) + 1)
        out = set()
        for n in by_parent.get(t, []):
            c = _int(_field(n, "ChildItemBonusListID"))
            if c:
                out.add(c)
            s = _int(_field(n, "ChildItemBonusTreeID"))
            if s:
                out |= emits(s, seen | {t})
        return out

    tree_lists = {t: emits(t) for t in sorted(by_parent)}
    emitted_by: dict[int, set] = {}
    for t, s in tree_lists.items():
        for b in s:
            emitted_by.setdefault(b, set()).add(t)
    marker_trees = {t for t, s in tree_lists.items() if s & marker_ids}

    def descend(t: int, seen: set) -> None:
        for n in by_parent.get(t, []):
            s = _int(_field(n, "ChildItemBonusTreeID"))
            if s and s not in seen:
                seen.add(s)
                descend(s, seen)

    adjacent = set(marker_trees)
    for t in sorted(marker_trees):
        descend(t, adjacent)
    direct = {t for t in by_parent
              if {_int(_field(n, "ChildItemBonusListID"))
                  for n in by_parent[t]} & marker_ids}
    bad_children = sorted(t for t in direct if len(by_parent[t]) != 2)

    tree2mcri: dict[int, int] = {}
    for r in sorted(mcri, key=lambda r: _int(_field(r, "ID"))):
        t, mid = _int(_field(r, "ItemBonusTreeID")), _int(_field(r, "ID"))
        if t and mid:
            tree2mcri.setdefault(t, mid)       # first row per tree, sorted
    backed = {t for t in marker_trees if t in tree2mcri}

    ident: dict[int, int] = {}
    leaked: list[int] = []
    for t in sorted(backed):                   # sorted => deterministic
        for b in sorted(tree_lists[t] - marker_ids):
            if emitted_by.get(b, set()) - adjacent:
                leaked.append(b)               # LEAK GUARD (0/49 today)
                continue
            ident.setdefault(b, t)             # first backed tree wins
    stats = {"trees": len(by_parent), "direct": len(direct),
             "marker_trees": len(marker_trees), "backed": len(backed),
             "unbacked": sorted(marker_trees - backed),
             "leaked": sorted(set(leaked)), "depth": depth[0],
             "bad_children": bad_children,
             "by_marker": {str(m): sum(1 for t in direct
                                       if m in tree_lists[t])
                           for m in sorted(marker_ids)}}
    return ident, tree2mcri, stats


def fetch_emb_name(mcri_id: int):
    """The reagent's display name for an MCRI id, straight off ItemSparse
    (which carries ModifiedCraftingReagentItemID itself -- the Item hop v1
    and v2 walked is deleted). Quality tiers return several rows; take the
    name only when they AGREE on one string, else refuse rather than pick.
    None = no published name (an absence, retried next run -- never a
    stored null); _FAILED = network."""
    rows = _table("ItemSparse",
                    {"filter[ModifiedCraftingReagentItemID]":
                     f"exact:{mcri_id}"})
    if rows is _FAILED:
        return _FAILED
    disp = {(_field(r, "Display_lang") or "").strip() for r in rows}
    disp.discard("")
    return disp.pop() if len(disp) == 1 else None


def fetch_emb_items(emb_cats: set[str]) -> dict | object:
    """The items that are INTRINSICALLY embellished -- ItemSparse carries an
    Embellished LimitCategory directly. Exactly 6 today (512 -> 6 rows, 697
    -> 0), every one a finished worn item, none a reagent. This is the ONLY
    legitimate reading of ItemSparse.LimitCategory."""
    out: dict[str, str] = {}
    for cat in sorted(emb_cats, key=lambda c: int(c)):
        rows = _table("ItemSparse", {"filter[LimitCategory]": f"exact:{cat}"})
        if rows is _FAILED:
            return _FAILED
        for r in rows:
            iid, nm = _int(_field(r, "ID")), _field(r, "Display_lang")
            if iid and nm:
                out[str(iid)] = nm
    return out


def migrate_emb2(names: dict) -> tuple[int, int]:
    """Read the RETIRED v2 cache exactly once: copy its truthy values in
    (hand-typed names survive) and DROP every null. v2 wrote one null per
    candidate bonus id and `unseen()` never re-asks a present key, so those
    nulls are permanent and unfalsifiable -- the dropped count is the only
    evidence of how large the sticky block was, so it is reported."""
    old = load_json(NAMES_BONUS_EMB2, None)
    if not isinstance(old, dict):
        return 0, 0
    kept = dropped = 0
    for k, v in old.items():
        if not str(k).isdigit():
            continue                        # only bonus-id keys
        if not v:
            dropped += 1                    # the sticky nulls, counted
        elif isinstance(v, str) and k not in names:
            names[k] = v
            kept += 1
    return kept, dropped


def save_emb_identity(ids, names: dict, run: dict) -> None:
    """emb_identity.json: sorted ids, name map sorted by int key, and the
    run's own diagnostics (build_site_data republishes them into
    site/build_health.txt, the only place a human ever reads them).

    THE FLOOR: a run that PARSED but derived nothing never empties the map.
    _FAILED covers the network dying; it does not cover db2 answering 200
    with a table that suddenly yields zero marker trees (a renamed column,
    a schema change, a stub build pointed at the real data dir -- all three
    have happened). Under v3-as-first-written those were "success" and
    rewrote ids to [], which is unrecoverable-by-retry: emb_of then has no
    path to a name, every carry falls into the generic bucket, and the next
    run inherits the wipe. So the previous ids survive and the run is
    marked NOT ok, which puts it on the build_health verdict line where a
    human sees it, instead of shipping a silent regression."""
    new_ids = sorted(ids)
    prev = [i for i in ((load_json(EMB_IDENTITY, {}) or {}).get("ids") or [])
            if isinstance(i, int)]
    if prev and not new_ids:
        new_ids = sorted(prev)
        run["ok"] = False
        run["empty_derivation"] = True
        print(f"[emb] derivation returned 0 identity ids; keeping the "
              f"cached {len(new_ids)} -- a parseable-but-empty table never "
              f"empties the map", flush=True)
    obj = {"ids": new_ids,
           "names": {k: names[k] for k in sorted(names, key=int)},
           "run": run}
    tmp = EMB_IDENTITY.with_name(EMB_IDENTITY.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")
    tmp.replace(EMB_IDENTITY)


def emb_pass(marker_ids: set[int], emb_cats: set[str], got: dict) -> None:
    """The whole embellishment identity pass. Runs FIRST in main() and is
    EXEMPT from --limit: it costs 4 requests plus one per newly-published
    reagent, it is journal-independent, and under v2 it ran last and died
    on the item loop's spent budget -- a second live failure that would
    have survived a naming-only fix."""
    cached = load_json(EMB_IDENTITY, {})
    if not isinstance(cached, dict):
        cached = {}
    names = {str(k): v for k, v in (cached.get("names") or {}).items()
             if str(k).isdigit() and isinstance(v, str) and v}
    ids = [i for i in (cached.get("ids") or []) if isinstance(i, int)]
    mig_kept, mig_dropped = migrate_emb2(names)
    if mig_kept or mig_dropped:
        print(f"[emb] migrated {mig_kept} names from names_bonus_emb2 "
              f"(dropped {mig_dropped} nulls)", flush=True)

    run: dict = {"ok": False, "fetched": 0, "failures": 0,
                 "migrated": mig_kept, "dropped_nulls": mig_dropped,
                 "markers": sorted(marker_ids)}
    derived = derive_emb_identity(marker_ids) if marker_ids else _FAILED
    if derived is _FAILED:
        got["failed"] += 1
        run["failures"] += 1
        run.update({k: cached.get("run", {}).get(k)
                    for k in ("trees", "direct", "marker_trees", "backed",
                              "unbacked", "leaked", "depth", "bad_children",
                              "by_marker")})
        print("[emb] db2 unavailable; identity map unchanged "
              f"({len(ids)} ids, {len(names)} names cached)", flush=True)
        save_emb_identity(ids, names, run)     # names/migration still land
        return
    ident, tree2mcri, stats = derived
    run.update(stats)
    for b in sorted(ident):
        if names.get(str(b)):
            continue                           # a name is never re-asked
        nm = fetch_emb_name(tree2mcri[ident[b]])
        if nm is _FAILED:
            got["failed"] += 1
            run["failures"] += 1
            continue                           # ABSENT, not null: retried
        if nm:
            names[str(b)] = nm
            run["fetched"] += 1
            got["emb"] += 1
    items_c = load_json(EMB_ITEMS, {})
    intrinsic = fetch_emb_items(emb_cats) if emb_cats else _FAILED
    if intrinsic is _FAILED:
        got["failed"] += 1
        run["failures"] += 1
    else:
        merge_grow_only(items_c, intrinsic)
        save_cache(EMB_ITEMS, items_c)
    run["ok"] = True
    run["intrinsic"] = len(items_c)
    save_emb_identity(ident, names, run)       # ids rewritten only on success
    gaps = sorted(b for b in ident if not names.get(str(b)))
    if gaps:
        print("[emb] unnamed identity ids " + ",".join(str(b) for b in gaps)
              + " -- paste into data/emb_overrides.json: "
              + json.dumps({"names": {str(b): "" for b in gaps}}), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0,
                    help="max per-id fetches this run (0 = unlimited); the "
                         "rest are absent from the caches and retried later")
    args = ap.parse_args(argv)

    global BUILD
    BUILD = live_build()
    state = load_json(NAMES_STATE, {})
    if not isinstance(state, dict):
        state = {}
    prev = state.get("build")
    if BUILD and prev and _ver(BUILD) < _ver(prev):
        print(f"[names] the builds list names {BUILD} as live, older than {prev} "
              "which the caches were reconciled at: not believed, no game table "
              "is asked this run", flush=True)
        BUILD = None
    elif BUILD:
        print(f"[names] game tables read at the live build {BUILD}", flush=True)
    else:
        print("[names] the live game build could not be learned: no game table "
              "is asked this run; names, crafted ids and the embellishment map "
              "stay as cached and are retried next run", flush=True)

    items_c = load_json(NAMES_ITEMS, {})
    enchs_c = load_json(NAMES_ENCHANTS, {})
    # RE-CLEAN, not re-fetch. The cache is grow-only by design, so a name that
    # was stored before clean_enchant_name learned a rule stays wrong forever
    # and no amount of re-running fixes it. Re-cleaning is free (no request),
    # idempotent (a clean name cleans to itself) and it cannot resurrect a
    # cached null, which still means "asked, no name".
    recleaned = 0
    for k, v in list(enchs_c.items()):
        if isinstance(v, str):
            nv = clean_enchant_name(v)
            if nv != v:
                enchs_c[k] = nv
                recleaned += 1
    if recleaned:
        print(f"[names] re-cleaned {recleaned} cached enchant names")
    crafted_c = set(load_json(CRAFTED_IDS, []))
    icons_c = load_json(NAMES_ICONS, {})

    # a new game build: the cached names against the live tables, once (module docstring)
    if BUILD and BUILD != prev:
        rec = reconcile_names(items_c, enchs_c, BUILD)
        if rec is _FAILED:
            print(f"[names] reconcile at {BUILD} could not read its tables; retried next run", flush=True)
        elif rec.get("refused"):
            print(f"::warning::[names] reconcile REFUSED: {rec['refused']}; the caches are left as they are "
                  "and no game table is asked this run", flush=True)
            BUILD = None
        else:
            print(f"[names] reconciled at {BUILD} (was {prev or 'never'}): items {rec['items_renamed']} renamed, "
                  f"{rec['items_filled']} named that had no name, {rec['quality']} quality changes, of "
                  f"{rec['items_checked']:,}; enchants {rec['enchants_renamed']} renamed, {rec['enchants_filled']} "
                  f"named, of {rec['enchants_checked']:,}", flush=True)
            NAMES_STATE.parent.mkdir(parents=True, exist_ok=True)
            tmp = NAMES_STATE.with_name(NAMES_STATE.name + ".tmp")
            tmp.write_text(json.dumps({"build": BUILD, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **rec}))
            tmp.replace(NAMES_STATE)

    item_ids, ench_ids = scan_journal()
    budget = [args.limit if args.limit > 0 else float("inf")]

    def spend() -> bool:
        if budget[0] <= 0:
            return False
        budget[0] -= 1
        return True

    got = {"items": 0, "enchants": 0, "emb": 0, "icons": 0, "images": 0,
           "failed": 0}

    # whole-table refreshes: crafted set + embellishment markers (grow-only)
    crafted = fetch_crafted()
    if crafted is _FAILED:
        got["failed"] += 1
    else:
        # the live table AS READ, not a union with the cache: the union is what kept test-realm ids alive. A table
        # that comes back much smaller than the cache is a half-published build, and is not believed
        if len(crafted_c) >= 50 and len(crafted) < CRAFTED_MIN_SHARE * len(crafted_c):
            print(f"::warning::[names] crafted table at {BUILD} holds {len(crafted)} ids against {len(crafted_c)} "
                  "cached: not believed, the cached list is kept", flush=True)
        else:
            gone, new = sorted(crafted_c - crafted), sorted(crafted - crafted_c)
            if gone or new:
                print(f"[names] crafted set at {BUILD}: +{len(new)} -{len(gone)} ({len(crafted)} total)"
                      + (f"; no longer in the game: {gone[:20]}" if gone else ""), flush=True)
            crafted_c = set(crafted)
    emb_cats = fetch_emb_cats()
    if emb_cats is _FAILED:
        got["failed"] += 1
        emb_cats = set()
    markers = fetch_markers(emb_cats)
    if markers is _FAILED:
        got["failed"] += 1
        markers = {}
    # the marker set lives in its OWN committed file (grow-only union) --
    # markers must never mix with reagent-name candidates: treating every
    # cached candidate as a marker is exactly the bug that let stat missives
    # and sparks split item identity and pose as embellishments
    marker_ids = {int(v) for v in load_json(EMB_MARKERS, [])
                  if str(v).isdigit()} | set(markers)
    save_cache(EMB_MARKERS, sorted(marker_ids))

    # embellishment identity FIRST and exempt from the budget (§ module
    # docstring): it is journal-independent, costs 4 requests steady state,
    # and running it last behind --limit 2000 is how v2's emb loop could
    # silently never execute at all
    emb_pass(marker_ids, emb_cats if isinstance(emb_cats, set) else set(), got)

    # per-id item / enchant names, unseen only
    for iid in unseen(item_ids, items_c):
        if not spend():
            break
        got_it = fetch_item(iid)
        if got_it is _FAILED:
            got["failed"] += 1
            continue
        items_c[str(iid)] = got_it
        got["items"] += 1
    for eid in unseen(ench_ids, enchs_c):
        if not spend():
            break
        nm = fetch_enchant(eid)
        if nm is _FAILED:
            got["failed"] += 1
            continue
        enchs_c[str(eid)] = nm
        got["enchants"] += 1

    # icon names for item ids the item cache already knows (icons resolve
    # off a different source, so they trail the name fetch by design), then
    # each unseen icon IMAGE exactly once into the local store -- the build
    # step publishes copies under site/icons/, nothing ever hotlinks
    for iid in unseen(sorted(int(k) for k in items_c), icons_c):
        if not spend():
            break
        ic = fetch_icon_name(iid)
        if ic is _FAILED:
            got["failed"] += 1
            continue
        icons_c[str(iid)] = ic
        got["icons"] += 1
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    for ic in sorted({v for v in icons_c.values() if v}):
        dest = ICONS_DIR / f"{ic}.jpg"
        if dest.exists():
            continue                    # downloaded once, never re-fetched
        if not spend():
            break
        raw = _get_raw(ZAM_ICON.format(icon=ic))
        if raw is _FAILED or not raw:
            got["failed"] += 1
            continue
        dest.write_bytes(raw)
        got["images"] += 1

    save_cache(NAMES_ITEMS, items_c)
    save_cache(NAMES_ENCHANTS, enchs_c)
    save_cache(CRAFTED_IDS, crafted_c)
    save_cache(NAMES_ICONS, icons_c)
    _ec = load_json(EMB_IDENTITY, {})
    n_img = sum(1 for p in ICONS_DIR.glob("*.jpg"))
    print(f"[names] items {got['items']} fetched "
          f"({len(items_c)} cached) | enchants {got['enchants']} "
          f"({len(enchs_c)}) | emb identity: {len(_ec.get('ids') or [])} ids, "
          f"{len(_ec.get('names') or {})} named ({got['emb']} fetched, "
          f"{(_ec.get('run') or {}).get('failures', 0)} failures) | "
          f"crafted {len(crafted_c)} | icons {got['icons']} "
          f"({len(icons_c)} cached, {got['images']} images fetched, "
          f"{n_img} stored) | {got['failed']} fetch failures "
          f"(retried next run)", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                       # noqa: BLE001
        # names are a nicety: whatever went wrong, the pipeline continues
        # and this run's unfinished ids stay absent (= retried next run)
        print(f"[names] aborted without harm: {e}", flush=True)
        sys.exit(0)
