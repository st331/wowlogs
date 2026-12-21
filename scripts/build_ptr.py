#!/usr/bin/env python3
"""Build the test realm's site files: the unchanged builder, run against the test realm's own root.

    Owner, 2026-12-21: "add back in a PTR toggle and start reading reports from PTR."

WHAT IT IS. scripts/build_site_data.py has one source wired in as module globals: its paths, its reset table,
the names of the files it writes. This script imports it in a process of its own, moves every one of those paths
from the repository's root onto P = data/processed/ptr (scripts/ptr_source.py; P mirrors the repository's
layout), and calls its build() once. The builder is not edited and is not told: it reads P/data/mythic_runs.csv.gz
and P/data/processed/gear.jsonl where it reads the live export and journal, and writes its payload, sidecars and
health file where it is pointed. The live build's process, files and health file are never touched from here.

WHAT IS THE TEST REALM'S OWN. Everything else is the live build's, the three kept resets included.
  the root         every module-level path of the builder, and of the scripts/ modules it imports, that sits under
                   the repository's root becomes the same relative path under P. Found by walking the modules,
                   not from a list of names, so a path added to the builder later moves too. One this script has
                   not been told about is named in a warning and in the health file (KNOWN_PATHS).
  the output       ONE directory, built from nothing beside P/site and put in its place only after a whole build,
                   meta.json written last. Whatever goes wrong, P/site is what it was.
  the reset        Tuesday 15:00 UTC for every row: the test realm is one realm group and every row of its export
                   carries one region.
  the timers       from P/data/ptr_pars.json, which the collector reads off the in-game ratings; 0 for a dungeon
                   it names none for. The builder's own derive_pars infers a timer from the verdicts and is 30 to
                   90 s low on a few hundred runs.
  the names        P/data/names_items.json, names_enchants.json and names_icons.json are written here before the
                   build: the live committed caches, read only, plus what the reports themselves name
                   (P/data/ptr_names.json) for ids the live caches do not hold. The crafted list, the
                   embellishment files and the Folio's rune table are the live ones, copied.
  nothing of live  no Raider.IO rating, no tuning pass, no outage list, no pruner state, no icon store copied (the
                   page reads the one icons/ folder at the site's root), and no talents document or import string:
                   the trait geometry has no file under P, and trees laid out on the live game's tables would be
                   wrong wherever a tree changed on the test realm. A geometry of the test realm's own game build
                   put at P/data/trait_geometry.json is all the builder needs to draw them.

THE EXPORT IS CHECKED FIRST. The builder turns key_level, deaths, dps and fight_id into whole numbers without a
guard, so one blank cell in any of them stops a build, and a row without a report code is published as run -1. Such
rows are taken out of the builder's frame before anything in it reads them, and counted in the health file
(ptr.csv.rows_dropped, by column). A missing column is not repaired: the build is refused, with the column's name.

WHAT IT WRITES, all under P: site/ (data.json.gz, stats.json.gz, builds.json.gz, folio.json.gz, build_health.txt,
meta.json), the three name caches and six copies under data/, and the builder's own
data/processed/trait_union.json.gz. The payload is gzipped whatever its size: the builder leaves a small one
plain, and the page asks for the gzipped form first. With no export yet, or one without a row, site/ holds
meta.json with rows 0 and a short health file, and the page offers no toggle. With the switch off (data/ptr.json)
site/ is removed.

IT NEVER FAILS THE HOURLY RUN. Exit status 0 whatever happens; a fault is one "::warning::" line and the previous
P/site stays where it is. Annotations the builder prints on the way are passed on as warnings that say "test
realm", so none of them reads as the live build's.

    python3 scripts/build_ptr.py
"""
from __future__ import annotations

import ast
import contextlib
import gzip
import importlib
import json
import os
import pathlib
import re
import shutil
import sys
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

BUILDER = "build_site_data"
NAME = "ptr"                        # the builder's log and health prefix for this source
TAG = "[ptr-build]"

# Every path the walk is expected to find, as module.NAME. A path outside this set is moved under P like the
# rest, so nothing of the test realm can reach a live file through it, and it is said aloud: whoever added it to
# the builder decides here what the test realm gets in its place (a copy, a file of its own, or nothing).
KNOWN_PATHS = frozenset((
    "build_site_data.ROOT", "build_site_data.SITE_DIRS", "build_site_data.STAMP_FILE",
    "build_site_data.TUNING_FILE", "build_site_data.RIO_FILE", "build_site_data.RIO_SEED",
    "build_site_data.GEAR_JOURNAL", "build_site_data.GEAR_EXPORT", "build_site_data.TRAIT_UNION",
    "build_site_data.FOLIO_RUNES_FILE", "build_site_data.NAMES_ITEMS", "build_site_data.NAMES_ENCHANTS",
    "build_site_data.NAMES_ICONS", "build_site_data.CRAFTED_IDS", "build_site_data.EMB_MARKERS",
    "build_site_data.EMB_IDENTITY", "build_site_data.EMB_ITEMS", "build_site_data.EMB_OVERRIDES",
    "build_site_data.ICONS_SRC", "build_site_data.TRAIT_GEOMETRY", "build_site_data.NAMES_SPELLS",
    "project_tuning.ROOT", "project_tuning.CSV", "project_tuning.ABIL", "project_tuning.TUNING",
))
# The live caches the test realm is given, by the builder's own names for them. MERGED: the live file plus the
# names the reports gave. COPIED: the live file as it is.
MERGED = ("NAMES_ITEMS", "NAMES_ENCHANTS", "NAMES_ICONS")
COPIED = ("CRAFTED_IDS", "EMB_MARKERS", "EMB_IDENTITY", "EMB_ITEMS", "EMB_OVERRIDES", "FOLIO_RUNES_FILE")

# Columns build() reads without asking whether they exist. Without one of them it raises, so the build is refused
# before it starts, with the column's name.
REQUIRED = ("character", "server", "region", "class", "spec", "hero_talent", "role", "dungeon", "key_level",
            "duration_s", "dps", "deaths", "medal", "report_code", "fight_id", "started_at")
# The four the builder casts to whole numbers (key_level, deaths and dps in build(), fight_id in _gear_key): a
# blank, a word or an infinity in one of them raises there.
NUMBERS = ("key_level", "deaths", "dps", "fight_id")
WHOLE = ("key_level", "deaths", "fight_id")

ICON_NAME = re.compile(r"[a-z0-9_\-]+")     # the alphabet of a file in icons/ (fetch_names.ICON_NAME_RE)


def log(msg: str) -> None:
    print(f"{TAG} {msg}", flush=True)


# --------------------------------------------------------------------------
# the output directory
# --------------------------------------------------------------------------
def _gone(path: pathlib.Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def settle(site: pathlib.Path, tmp: pathlib.Path, old: pathlib.Path) -> None:
    """Leftovers of a run that died: a half-built directory goes, and a swap that stopped between its two
    renames is undone, so the site this run starts from is the last whole one."""
    if not site.exists() and old.exists():
        os.replace(old, site)
        log(f"restored {site.name}/ from an interrupted swap")
    _gone(tmp)
    _gone(old)


def swap_in(site: pathlib.Path, tmp: pathlib.Path, old: pathlib.Path) -> None:
    """tmp takes site's place whole. The previous site is set aside first and comes back if the second rename
    fails; settle() does the same for a run killed between the two."""
    _gone(old)
    had = site.exists()
    if had:
        os.replace(site, old)
    try:
        os.replace(tmp, site)
    except OSError:
        if had:
            os.replace(old, site)
        raise
    _gone(old)


def write_json(path: pathlib.Path, obj, indent=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent,
                              separators=None if indent else (",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_json(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------------------
# the export, checked before the builder reads it
# --------------------------------------------------------------------------
def read_export(csv: pathlib.Path):
    """The export as the builder will read it: None when there is no file (the builder's own fallback to the
    un-gzipped name included), a frame without rows when the file holds none."""
    import pandas as pd
    if not csv.exists():
        csv = csv.with_suffix("")
    if not csv.exists():
        return None
    try:
        return pd.read_csv(csv)
    except pd.errors.EmptyDataError:        # a file without even a header: what an export of no rows can be
        return pd.DataFrame()


def clean_export(df):
    """(the rows the builder can take, what was left out and why).

    A row leaves when key_level, deaths, dps or fight_id is not a finite number, or when it has no report code.
    The row, not its run: the other players of the run are rows the builder can publish. A run left with fewer
    rows than it had is counted (runs_short) where the row that left still says which run it was: one without a
    fight id or a report code cannot. The frame comes back untouched when nothing is wrong with it."""
    import numpy as np
    import pandas as pd
    facts = {"rows": int(len(df)), "dropped": 0, "by": {}, "runs_short": 0}
    if not len(df):
        return df, facts
    bad = np.zeros(len(df), dtype=bool)
    nums = {}
    for col in NUMBERS:
        num = pd.to_numeric(df[col], errors="coerce")
        nums[col] = num
        b = ~np.isfinite(num.to_numpy(dtype="float64", na_value=np.nan))
        facts["by"][col] = int(b.sum())
        bad |= b
    code = df["report_code"]
    b = (code.isna() | code.astype("object").map(lambda v: not str(v).strip())).to_numpy(dtype=bool)
    facts["by"]["report_code"] = int(b.sum())
    bad |= b
    facts["dropped"] = int(bad.sum())
    retype = [c for c in NUMBERS if not pd.api.types.is_numeric_dtype(df[c])
              or (c in WHOLE and not pd.api.types.is_integer_dtype(df[c]))]
    if not facts["dropped"] and not retype:
        return df, facts
    keep = ~bad
    out = df[keep].copy()
    for col in NUMBERS:
        num = nums[col][keep]
        whole = col in WHOLE and bool(len(num)) and bool((num % 1 == 0).all())
        out[col] = num.astype("int64") if whole else num.astype("float64")
    if facts["dropped"]:
        ids = code.astype("object").map(str) + ":" + df["fight_id"].astype("object").map(str)
        facts["runs_short"] = int(len(set(ids[bad]) & set(ids[keep])))
    return out, facts


def export_lines(facts: dict) -> list[str]:
    by = "|".join(f"{c}:{n}" for c, n in facts["by"].items()) or "none"
    return [f"ptr.csv.rows={facts['rows']}",
            f"ptr.csv.rows_dropped={facts['dropped']}",
            f"ptr.csv.rows_dropped_by={by}",
            f"ptr.csv.runs_short={facts['runs_short']}"]


# --------------------------------------------------------------------------
# the builder, moved onto the test realm's root
# --------------------------------------------------------------------------
def local_modules(name: str) -> list[str]:
    """`name` and every scripts/ module it imports, at any depth and through one another: the places a path of the
    builder can be. Read from the source, because the builder imports two of them inside functions."""
    found, todo = [name], [name]
    while todo:
        src = HERE / f"{todo.pop()}.py"
        for node in ast.walk(ast.parse(src.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                mods = [node.module]
            else:
                continue
            for m in mods:
                m = m.split(".")[0]
                if m not in found and (HERE / f"{m}.py").exists():
                    found.append(m)
                    todo.append(m)
    return found


def _moved(val, real: pathlib.Path, new: pathlib.Path):
    """`val` with every path under `real` re-rooted under `new`; `val` itself when it holds none. Paths, text
    that is such a path, and lists, tuples, sets and dicts of them."""
    if isinstance(val, pathlib.PurePath):
        if val == new or new in val.parents:
            return val
        if val == real:
            return new
        return new / val.relative_to(real) if real in val.parents else val
    if isinstance(val, str):
        if val == str(real) or val.startswith(str(real) + os.sep):
            to = _moved(pathlib.Path(val), real, new)
            return val if str(to) == val else str(to)
        return val
    if type(val) in (list, tuple, set, frozenset):
        out = [_moved(v, real, new) for v in val]
        return type(val)(out) if any(a is not b for a, b in zip(out, val)) else val
    if type(val) is dict:
        out = {k: _moved(v, real, new) for k, v in val.items()}
        return out if any(out[k] is not val[k] for k in val) else val
    return val


def _under(val, real: pathlib.Path, new: pathlib.Path) -> bool:
    """True when `val` still holds a path of the repository outside the test realm's root."""
    if isinstance(val, pathlib.PurePath):
        return (val == real or real in val.parents) and not (val == new or new in val.parents)
    if isinstance(val, str):
        return (val == str(real) or val.startswith(str(real) + os.sep)) and _under(pathlib.Path(val), real, new)
    if type(val) in (list, tuple, set, frozenset):
        return any(_under(v, real, new) for v in val)
    if type(val) is dict:
        return any(_under(v, real, new) for v in val.values())
    return False


def rebase(mods: list, real: pathlib.Path, new: pathlib.Path) -> list[str]:
    """Move every module-level path of `mods` from `real` onto `new`. Returns what moved, as module.NAME."""
    moved = []
    for mod in mods:
        for name, val in list(vars(mod).items()):
            if name.startswith("__"):
                continue
            to = _moved(val, real, new)
            if to is not val:
                setattr(mod, name, to)
                moved.append(f"{mod.__name__}.{name}")
    left = [f"{mod.__name__}.{name}" for mod in mods for name, val in vars(mod).items()
            if not name.startswith("__") and _under(val, real, new)]
    if left:
        raise RuntimeError(f"paths still under the repository's root after the move: {', '.join(left)}")
    return moved


def icon_name(raw) -> str | None:
    """A report's icon ("8030563.jpg", "inv_helm_plate_d_01.jpg") as the name caches hold one: no extension,
    lower case, and only the alphabet a file in icons/ can have."""
    if not isinstance(raw, str):
        return None
    s = raw.strip().lower()
    for ext in (".jpg", ".jpeg", ".png"):
        if s.endswith(ext):
            s = s[: -len(ext)]
    return s if ICON_NAME.fullmatch(s) else None


def write_name_caches(live: dict, dest: dict, names_file: pathlib.Path, icon_dirs: list) -> list[str]:
    """The name caches the builder reads under P: live's, plus the reports' own names where live has none.

    live / dest: the builder's path of each cache before and after the move. The three MERGED files are written
    in the shapes fetch_names.py writes and build_site_data._name_caches reads: items {"<id>": {"n", "q"}},
    enchants {"<id>": "name"}, icons {"<id>": "icon name"}. A live entry always stands; one that says "asked, no
    name" (null) counts as none. The COPIED files are byte copies, or absent when live has none."""
    try:                                    # the one rule for an enchant's printed name; live's cache is made by it
        from fetch_names import clean_enchant_name
        cleaner = "fetch_names"
    except Exception as e:                  # noqa: BLE001 -- without that module: untidy names, never no build
        def clean_enchant_name(raw):
            return raw.strip() if isinstance(raw, str) and raw.strip() else None
        cleaner = f"unavailable ({type(e).__name__})"
    items = load_json(live["NAMES_ITEMS"], {})
    enchs = load_json(live["NAMES_ENCHANTS"], {})
    icons = load_json(live["NAMES_ICONS"], {})
    items, enchs, icons = (c if isinstance(c, dict) else {} for c in (items, enchs, icons))
    n_live = (len(items), len(enchs), len(icons))
    doc = load_json(names_file, None)
    seen_items = doc.get("items") if isinstance(doc, dict) and isinstance(doc.get("items"), dict) else {}
    seen_enchs = doc.get("enchants") if isinstance(doc, dict) and isinstance(doc.get("enchants"), dict) else {}
    add_items = add_icons = add_enchs = 0
    new_icons = set()
    for k, v in seen_items.items():
        if not str(k).isdigit() or not isinstance(v, dict):
            continue
        k = str(int(k))
        held = items.get(k)
        name = v.get("n")
        if isinstance(name, str) and name.strip() and not (isinstance(held, dict) and held.get("n")):
            q = v.get("q")
            items[k] = {"n": name.strip(), **({"q": q} if isinstance(q, int) and not isinstance(q, bool) else {})}
            add_items += 1
        ic = icon_name(v.get("ic"))
        if ic and not (isinstance(icons.get(k), str) and icons.get(k)):
            icons[k] = ic
            add_icons += 1
            new_icons.add(ic)
    for k, v in seen_enchs.items():
        if not str(k).isdigit():
            continue
        k = str(int(k))
        name = clean_enchant_name(v)
        if name and not (isinstance(enchs.get(k), str) and enchs.get(k)):
            enchs[k] = name
            add_enchs += 1
    for key, cache in (("NAMES_ITEMS", items), ("NAMES_ENCHANTS", enchs), ("NAMES_ICONS", icons)):
        order = sorted(cache, key=lambda s: (0, int(s), "") if str(s).isdigit() else (1, 0, str(s)))
        write_json(dest[key], {k: cache[k] for k in order}, indent=1)
    copied = []
    for key in COPIED:
        if live[key].is_file():
            dest[key].parent.mkdir(parents=True, exist_ok=True)
            tmp = dest[key].with_name(dest[key].name + ".tmp")
            shutil.copyfile(live[key], tmp)
            os.replace(tmp, dest[key])
            copied.append(dest[key].name)
        else:
            dest[key].unlink(missing_ok=True)
    # An icon is a file in the site's one icons/ folder, fetched by the live names step for the names in the
    # LIVE cache. A name only the test realm's reports gave is fetched by nobody, so the page draws its glyph.
    no_file = sorted(ic for ic in new_icons if not any((d / f"{ic}.jpg").is_file() for d in icon_dirs))
    return [f"ptr.names.reports_file={'present' if isinstance(doc, dict) else 'absent'}",
            f"ptr.names.live=items:{n_live[0]}|enchants:{n_live[1]}|icons:{n_live[2]}",
            f"ptr.names.from_reports=items:{add_items}|enchants:{add_enchs}|icons:{add_icons}",
            f"ptr.names.icons_from_reports_without_file={len(no_file)} of {len(new_icons)}",
            f"ptr.names.enchant_cleaner={cleaner}",
            f"ptr.names.copied={'|'.join(copied) or 'none'}"]


def read_pars(path: pathlib.Path) -> tuple[dict, str]:
    """({dungeon: seconds}, what the file was) from the collector's ptr_pars.json:
    {"v": 1, "pars": {dungeon: {"s": seconds, ...}}}. A dungeon it names no positive timer for has none."""
    doc = load_json(path, None)
    pars = doc.get("pars") if isinstance(doc, dict) else None
    if not isinstance(pars, dict):
        return {}, "absent" if doc is None else "unreadable"
    out = {}
    for name, v in pars.items():
        s = v.get("s") if isinstance(v, dict) else v
        if isinstance(s, (int, float)) and not isinstance(s, bool) and s == s and 0 < s < 1e6:
            out[str(name)] = int(round(s))
    return out, "present"


def prepare_builder(S, out_dir: pathlib.Path, notes: list[str]):
    """Import the builder and make it the test realm's: paths, output, reset, timers, names, and nothing of live.
    Returns (the builder, the timers by dungeon, what the builder's own read of the export will leave out)."""
    b = importlib.import_module(BUILDER)
    mods = [importlib.import_module(m) for m in local_modules(BUILDER)]
    real, P = S.ROOT, S.P
    if b.ROOT != real:
        raise RuntimeError(f"the builder's root is {b.ROOT}, ptr_source's is {real}")
    live = {k: getattr(b, k) for k in MERGED + COPIED}
    icon_dirs = [b.ICONS_SRC, b.SITE_DIRS[0] / "icons"]
    moved = rebase(mods, real, P)
    unknown = sorted(set(moved) - KNOWN_PATHS)
    notes.append(f"ptr.paths_moved={len(moved)}")
    notes.append(f"ptr.paths_unknown={'|'.join(unknown) or 'none'}")
    if unknown:
        print(f"::warning::test realm: the builder has paths build_ptr.py does not know ({', '.join(unknown)}); "
              f"they were moved under {P.relative_to(real)} and whatever they name is absent there", flush=True)
    # The collector and the builder must mean the same files: one writes them from ptr_source's names, the other
    # reads them at its own relative paths under the moved root.
    for mine, theirs, what in ((b.GEAR_JOURNAL, S.GEAR_FILE, "the gear journal"),
                               (b.ROOT / "data" / "processed" / S.FETCH_HEALTH.name, S.FETCH_HEALTH,
                                "the collector's health file"),
                               (b.ROOT / "data" / S.CSV_FILE.name, S.CSV_FILE, "the export")):
        if mine != theirs:
            raise RuntimeError(f"{what}: the builder would read {mine}, the collector writes {theirs}")
    if not (out_dir == P or P in out_dir.parents):
        raise RuntimeError(f"the output directory {out_dir} is not under {P}")

    b.SITE_DIRS = [out_dir]
    # One reset instant for every row (2026-12-21). The live table is per region because the live game resets
    # per region; a test-realm report's region is its uploader's and says nothing about the realm.
    b.RESET_RULES = {}
    b.RESET_DEFAULT = (1, 15)
    # retention.HELD_FROM is where the LIVE journals begin. The test realm's own beginning is said by the
    # builder's window_before_data.
    b.HELD_FROM = None
    b.sync_icons = lambda name: None
    b.player_scores = lambda: {}
    b.latest_tuning = lambda: None
    # payload.retention.exceptions names what on the page is not limited to the window. The live list names the
    # Raider.IO rating, which the test realm does not have, and the talent trees, which it has only with a
    # geometry of its own.
    defaults = b._retention_defaults
    keep = {"talents"} if b.TRAIT_GEOMETRY.is_file() else set()

    def retention_defaults() -> dict:
        d = defaults()
        d["exceptions"] = [e for e in d.get("exceptions") or [] if e.get("key") in keep]
        return d
    b._retention_defaults = retention_defaults

    pars, pars_file = read_pars(S.PARS_FILE)
    b.derive_pars = lambda df, dungeons: [int(pars.get(d, 0)) for d in dungeons]
    notes.append(f"ptr.pars.file={pars_file}")

    # build() reads the export itself. The rows it cannot take leave here, where it hands the frame to its first
    # consumer: the same rule run() applied to decide there was something to build.
    window = b.apply_retention
    state = {"facts": None}

    def apply_retention(df, name, now=None):
        df, state["facts"] = clean_export(df)
        return window(df, name, now)
    b.apply_retention = apply_retention

    notes.extend(write_name_caches(live, {k: getattr(b, k) for k in MERGED + COPIED}, S.NAMES_FILE, icon_dirs))
    return b, pars, state


class Tagged:
    """Standard output while the builder runs. A line that is a workflow annotation is passed on as a WARNING that
    says "test realm": the builder words them for the live site ("the site is published without it"), and an
    error annotation from this build must never stand on the hourly run's page."""

    def __init__(self, out):
        self.out, self.buf = out, ""

    def write(self, s: str) -> int:
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            for mark in ("::error::", "::warning::"):
                if line.startswith(mark):
                    line = "::warning::test realm: " + line[len(mark):]
                    break
            self.out.write(line + "\n")
        return len(s)

    def flush(self) -> None:
        self.out.flush()

    def close(self) -> None:
        if self.buf:
            self.out.write(self.buf)
            self.buf = ""
        self.out.flush()

    def __getattr__(self, name):            # encoding, isatty and the rest are the real stream's
        return getattr(self.out, name)


# --------------------------------------------------------------------------
# the three outcomes
# --------------------------------------------------------------------------
def stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def publish_empty(S, label: str, site, tmp, old, why: str, lines: list[str]) -> None:
    """Nothing to build: the site is meta.json with rows 0 and a health file that says why. The page asks
    meta.json one question, and rows 0 is the answer that draws no toggle."""
    _gone(tmp)
    tmp.mkdir(parents=True)
    body = [f"built={stamp()}", "rows=0", f"ptr.empty={why}", *lines]
    if S.FETCH_HEALTH.is_file():
        body += [f"fetch.{ln.strip()}" for ln in S.FETCH_HEALTH.read_text(encoding="utf-8").splitlines()
                 if ln.strip()]
    (tmp / "build_health.txt").write_text("\n".join(body) + "\n", encoding="utf-8")
    write_json(tmp / S.META_NAME, {"v": 1, "source": "ptr", "label": label,
                                   "built": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
                                   "rows": 0, "runs": 0, "newest_row": None, "resets": None})
    swap_in(site, tmp, old)
    log(f"nothing to build ({why}); {site.name}/ holds {S.META_NAME} with rows 0")


def read_payload(d: pathlib.Path, out: str) -> tuple[dict, pathlib.Path]:
    plain, packed = d / out, d / (out + ".gz")
    if packed.is_file():
        with gzip.open(packed, "rt", encoding="utf-8") as fh:
            return json.load(fh), packed
    if plain.is_file():
        return json.loads(plain.read_text(encoding="utf-8")), plain
    raise RuntimeError("the builder wrote no payload")


def run() -> int:
    t0 = time.perf_counter()
    import ptr_source as S
    sw = S.read_switch(log=log)
    site = S.SITE_DIR
    tmp, old = site.with_name(site.name + ".tmp"), site.with_name(site.name + ".old")
    if not sw["enabled"]:
        for d in (site, tmp, old):
            _gone(d)
        log(f"the test realm is off ({S.SWITCH_FILE.name}); {site.name}/ removed, nothing built")
        return 0
    label = sw["label"]
    settle(site, tmp, old)

    df = read_export(S.CSV_FILE)
    if df is None:
        publish_empty(S, label, site, tmp, old, "no export yet", [])
        return 0
    if len(df):
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise RuntimeError(f"the export lacks the column{'s' if len(missing) > 1 else ''} "
                               f"{', '.join(missing)}")
        kept, facts = clean_export(df)
    else:
        kept, facts = df, {"rows": 0, "dropped": 0, "by": {}, "runs_short": 0}
    if not len(kept):
        publish_empty(S, label, site, tmp, old,
                      "every row of the export was dropped" if facts["dropped"] else "the export holds no row",
                      export_lines(facts))
        return 0
    if facts["dropped"]:
        print(f"::warning::test realm: {facts['dropped']:,} of {facts['rows']:,} exported rows cannot be built "
              f"(not a number, or no report code: "
              + ", ".join(f"{c} {n}" for c, n in facts["by"].items() if n) + ") and are left out", flush=True)
    del df, kept

    notes: list[str] = []
    b, pars, seen = prepare_builder(S, tmp, notes)
    tmp.mkdir(parents=True)
    cfg = {"csv": S.CSV_FILE.name, "out": "data.json", "season": label}
    tagged = Tagged(sys.stdout)
    try:
        with contextlib.redirect_stdout(tagged):
            b.build(NAME, cfg)
    finally:
        tagged.close()

    payload, payload_file = read_payload(tmp, cfg["out"])
    rows = len(payload["rows"]["dps"])
    if payload.get("season") != label:
        raise RuntimeError(f"the payload is labelled {payload.get('season')!r}, not {label!r}")
    if seen["facts"] != facts:
        raise RuntimeError("the builder did not read the export that was checked")
    for side in ("stats.json.gz", "builds.json.gz", "folio.json.gz"):
        if (tmp / side).is_file():
            with gzip.open(tmp / side, "rt", encoding="utf-8") as fh:
                n = json.load(fh).get("n")
            if n != rows:
                raise RuntimeError(f"{side} is for {n} rows, the payload has {rows}")
    # ONE form of the payload, always (2026-12-21). The builder writes it plain under 8 MB of JSON and gzipped
    # above, and the page asks for the gzipped one first: left plain, a source this small would cost every reader
    # a failed request, and the day it crossed the line the published folder could hold both forms at once.
    if payload_file.suffix != ".gz":
        raw = payload_file.read_bytes()
        packed = payload_file.with_name(payload_file.name + ".gz")
        with gzip.open(packed, "wb", compresslevel=9) as fh:
            fh.write(raw)
        payload_file.unlink()
        payload_file = packed
        notes.append(f"ptr.payload_json_bytes={len(raw)}")
    known = {d: s for d, s in zip(payload["dungeons"], payload["pars"]) if s}
    notes[:0] = export_lines(facts)
    notes.append("ptr.pars=" + ("|".join(f"{d}={s}" for d, s in known.items()) or "none"))
    notes.append("ptr.pars.none=" + ("|".join(d for d in payload["dungeons"] if d not in known) or "none"))
    stray = sorted(set(pars) - set(payload["dungeons"]))
    notes.append("ptr.pars.unused=" + ("|".join(stray) or "none"))
    for p in sorted(tmp.iterdir()):
        if p.name != "build_health.txt":        # this file: its size is not known until these lines are in it
            notes.append(f"ptr.size.{p.name}={p.stat().st_size}")
    notes.append(f"ptr.wall_s={time.perf_counter() - t0:.1f}")
    for line in notes:
        b.health(line)
    b.write_health()
    if not (tmp / "build_health.txt").is_file():
        raise RuntimeError("the health file could not be written")
    newest = next((ln.split("=", 1)[1] for ln in b._HEALTH if ln.startswith("newest_row=")), "none")
    # meta.json is the last file written: where it stands, the whole set stands
    write_json(tmp / S.META_NAME, {
        "v": 1, "source": "ptr", "label": label, "built": payload.get("built"),
        "rows": rows, "runs": int((payload.get("sample") or {}).get("published") or 0),
        "newest_row": None if newest == "none" else newest,
        "resets": (payload.get("retention") or {}).get("resets")})
    files = sorted(p.name for p in tmp.iterdir())
    swap_in(site, tmp, old)
    log(f"{rows:,} rows, {payload_file.name} and {len(files) - 1} more files in {site.relative_to(S.ROOT)}/ "
        f"({', '.join(files)}); {time.perf_counter() - t0:.1f} s")
    return 0


def main(argv=None) -> int:
    try:
        return run()
    except (Exception, SystemExit) as e:        # noqa: BLE001 -- the hourly run is never failed from here
        traceback.print_exc()
        try:                                    # a half-built directory goes; the previous site is put back
            import ptr_source as S              # if the fault fell between the two renames of the swap
            site = S.SITE_DIR
            settle(site, site.with_name(site.name + ".tmp"), site.with_name(site.name + ".old"))
        except Exception:                       # noqa: BLE001
            traceback.print_exc()
        msg = " ".join(f"{type(e).__name__}: {e}".split())[:400]
        print(f"::warning::test realm: its site files were not rebuilt ({msg}); the previous ones stay",
              flush=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
