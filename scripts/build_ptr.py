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
  no item level,   three things the live files have and these must not, or must have otherwise: each has its
  its own icons,   paragraph below.
  its own links
  nothing of live  no Raider.IO rating, no tuning pass, no outage list, no pruner state, no copy of live's icon
                   store, and no talents document or import string unless a trait geometry of the test realm's
                   own game build stands at P/data/trait_geometry.json: trees laid out on the live game's tables
                   would be wrong wherever a tree changed on the test realm.

NO ITEM LEVEL IS PUBLISHED (decided 2026-12-21). A test-realm report gives every equipped item one and the same
level, 324, while the game scales the characters, and the level it gives a player, 367 or 380, follows the key.
Neither says anything about gear: left in, every tile of the Gear tab would end in 324 and every slot would lean
0%. So the files carry none. Before the builder reads a gear record its items lose their level, and a gem (which
arrives with a level and an icon of its own) becomes its bare id; the export loses its item_level column. The
page then draws the forms it has for a file without levels. What was built is searched for a level before it is
put in place, and a build that still holds one is refused (LEVEL_KEYS).

ICONS. The page takes an icon's image from the site's one icons/ folder, which holds what the LIVE game has. An
item only the test realm has would name an image nobody holds: the page asks twice, fails twice and draws a
letter. So an icon is named in the published files ONLY when its image exists: in live's store (site/icons, read
only), or in the test realm's own store (ptr_source.ICONS_DIR), and then it is copied into this build's site
folder as icons/<name>.jpg and listed in "own_icons" (meta.json and the payload), so the page knows where to ask.
Every other name is taken out of the files. Nothing here writes into a folder of live's.
    The store is filled HERE, by the one request this script ever sends (fetch_icon: an image from zamimg, the
host the live names step takes them from). It is asked after the builder has written its files and before the
names in them are settled, so an image that comes is in THIS build; the previous site stays in place while it is
asked. Asked: the icon of every item the reports name, and of every gem they carry (an enchant carries none),
that neither store holds; the icons of the files' talents are the trait reader's to fetch. At most ICON_MAX_ASKED
requests and ICON_BUDGET_S seconds a run, whatever a request does; every answer is checked to be a JPEG under
20 KB before it is kept; a name that failed is asked again no sooner than a day later (the state file beside the
store); a name whose request was still out when a run's time ran out is asked after every other next run, and
after two such runs in a row waits a day like a failure; a name outside [a-z0-9_.-], or one that does not begin
with a letter or a digit, is never a file or a request. A fault there is a warning and the build goes on with the
images already held. Nothing is asked outside the hourly run unless PTR_ICONS=1 says so (fetch_allowed), so a test
or a probe that runs this script, or a root made up by scripts/ptr_fixture.py, asks nobody.

LINKS. meta.json and the payload carry "wowhead_env", the switch's word for wowhead's test environment ("ptr-2";
"" when the switch names none): a link to an item or a spell only the test realm has opens nothing on wowhead's
live site.

THE EXPORT IS CHECKED FIRST. The builder turns key_level, deaths, dps and fight_id into whole numbers without a
guard, so one blank cell in any of them stops a build, and a row without a report code is published as run -1. Such
rows are taken out of the builder's frame before anything in it reads them, and counted in the health file
(ptr.csv.rows_dropped, by column). A missing column is not repaired: the build is refused, with the column's name.

WHAT IT WRITES, all under P: site/ (data.json.gz, stats.json.gz, builds.json.gz, folio.json.gz, talents.json.gz
when a geometry is there, icons/, build_health.txt, meta.json), the three name caches and six copies under data/,
the builder's own data/processed/trait_union.json.gz, and the icon store with its state file. The payload is
gzipped whatever its size: the builder leaves a small one plain, and the page asks for the gzipped form first.
With no export yet, or one without a row, site/ holds meta.json with rows 0 and a short health file, and the page
offers no toggle. With the switch off (data/ptr.json) site/ is removed. The health file also carries the lines of
the trait reader's own health file (ptr.traits.*) when there is one. Every one of these places is under P by
name, and a link is the one way such a name leads elsewhere; so while P is a link or holds one (tree_faults),
nothing at all is written or removed.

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
import stat
import sys
import threading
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

# Item levels are withheld (see the top). False only to see what the files would hold: the test builds once that
# way, to prove its own search finds a level when one is there.
WITHHOLD_LEVELS = True
# The keys the builder files an item level under: rows.ilvl in the payload; in the builds sidecar cols.il and lv
# (the level of every equipped item, row by row), ibase (the level a slot's lean is measured against), and ilvl
# and iup on a vocabulary entry. What is built is searched for these before it is put in place.
LEVEL_KEYS = ("ilvl", "il", "lv", "ibase", "iup")

# Runs played on the players' own gear (measured 2026-12-21 on the first read). The test realm sets every character
# to a template item level, 324, 367 or 380 by key level; 27 of its 870 runs (135 rows) were played on the players'
# own gear instead, every player between item level 240 and 288, at about a quarter of the template's damage. They
# are another game: they topped Top Comps and turned Pulse's words, and with item levels withheld nothing on the page
# could tell them apart. A run with any player above 0 and under this item level is left out of the test realm's
# figures and counted in its health file (ptr.own_gear.*); its rows stay in the journals. 0 is "not known".
OWN_GEAR_BELOW = 300.0
# The builder lists a spec's 40 most common talent builds and folds the rest into "other". On the first read that
# was 21 % of the builds-known parses (a new tree, and few players settled on a build), with at most 144 distinct
# builds in a spec; the build column is one byte. The test realm lists up to this many.
BUILD_LIST_CAP = 200

# An icon's name is a file name and a part of an address: this alphabet and nothing else, so no name can leave
# the folder it is joined to; and a letter or a digit first, so none is "..", a hidden file or an option.
ICON_NAME = re.compile(r"[a-z0-9][a-z0-9_.\-]{0,119}")
SITE_ICONS = "icons"                # the folder inside the site directory: published as ptr/icons/
ICON_URL = "https://wow.zamimg.com/images/wow/icons/medium/{}.jpg"      # fetch_names.ZAM_ICON
ICON_HEADERS = None                 # None: what the live names step sends the same host (fetch_names.HEADERS)
ICON_MAX_ASKED = 150                # requests a run
ICON_BUDGET_S = 60.0                # seconds a run, whatever a request does
ICON_GAP_S = 0.35                   # between two requests
ICON_TIMEOUT_S = 10.0               # one request
ICON_MAX_BYTES = 20_000             # an icon of this store is about 1 KB (653 to 1,485 bytes in live's, 2026-12-21)
ICON_RETRY_S = 86_400               # a name that failed is asked again no sooner than this
ICON_FORGET_S = 30 * 86_400         # a failure nobody has asked about for this long leaves the state file
ICON_LATE_MAX = 2                   # runs in a row a name's request may still be out when the time runs out
TRAITS_LINES_MAX = 200              # lines of the trait reader's health file that are carried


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


def lands_in(path: pathlib.Path, root: pathlib.Path) -> bool:
    """Whether `path`, once written, is a file inside `root` ON THE DISK: judged by the folder the system really
    writes into, links and ".." followed. A root that is itself a link holds nothing of its own, and a folder
    under it that is a link to another place is outside it. (scripts/fetch_ptr_traits.py, the other writer of
    the icon store, holds the same rule.)"""
    base = os.path.realpath(root)
    if base != os.path.join(os.path.realpath(root.parent), root.name):
        return False
    where = os.path.realpath(path.parent)
    return root in path.parents and (where == base or where.startswith(base + os.sep))


def tree_faults(S) -> list[str]:
    """Why nothing may be written under the test realm's root this run; empty when nothing is wrong.

    Everything this script and the moved builder write is under P BY NAME. A link makes such a name a place
    elsewhere: a folder that is a link (the icon store pointing at live's), or a file name that a writer opens (a
    temporary name pointing at a live cache: written through by whoever opens it, this script or the builder).
    So P is not itself a link, the places named here are under it, and nothing under it is a link of either kind:
    a symbolic link, or a file that has a second name somewhere else."""
    root = S.P

    def shown(p: pathlib.Path):
        return p.relative_to(S.ROOT) if S.ROOT in p.parents else p
    faults = [f"{shown(p)} is not inside {shown(root)} on the disk"
              for p in (S.SITE_DIR, S.ICONS_DIR, icons_state_file(S)) if not lands_in(p, root)]
    if faults or not os.path.isdir(root):
        return faults
    for top, dirs, files in os.walk(root):          # a link to a folder is listed here, never entered
        for n in dirs + files:
            p = os.path.join(top, n)
            try:
                st = os.lstat(p)
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink > 1):
                faults.append(f"{os.path.relpath(p, root)} is a link")
    return faults


def write_new(path: pathlib.Path, data: bytes) -> None:
    """`data` as a NEW file at `path`: whatever had that name (what a stopped run left there, or a link that would
    carry the write to the place it points at) is taken away first and never written through."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def write_json(path: pathlib.Path, obj, indent=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write_new(tmp, (json.dumps(obj, ensure_ascii=False, indent=indent,
                               separators=None if indent else (",", ":")) + "\n").encode("utf-8"))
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


def drop_own_gear(df):
    """(the rows without the runs played on the players' own gear, {"runs": n, "rows": n}). A run leaves when any
    of its players has an item level above 0 and under OWN_GEAR_BELOW. The frame comes back untouched otherwise."""
    facts = {"runs": 0, "rows": 0}
    if not len(df) or "item_level" not in df.columns:
        return df, facts
    import pandas as pd
    lv = pd.to_numeric(df["item_level"], errors="coerce")
    low = ((lv > 0) & (lv < OWN_GEAR_BELOW)).to_numpy(dtype=bool)
    if not low.any():
        return df, facts
    ids = df["report_code"].astype("object").map(str) + ":" + df["fight_id"].astype("object").map(str)
    runs = set(ids[low])
    out = ids.isin(runs).to_numpy(dtype=bool)
    facts = {"runs": len(runs), "rows": int(out.sum())}
    return df[~out].copy(), facts


def own_gear_lines(facts) -> list[str]:
    facts = facts or {"runs": 0, "rows": 0}
    return [f"ptr.own_gear.below={OWN_GEAR_BELOW:g}", f"ptr.own_gear.runs={facts['runs']}",
            f"ptr.own_gear.rows={facts['rows']}"]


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
    lower case, and only the alphabet a file in icons/ can have (ICON_NAME). A space or a dot inside the name
    becomes a hyphen: that is how the image host spells the game's file names that have one (live's store holds
    "ability_druid_mangle-tga" and 28 more such names, and none with a dot)."""
    if not isinstance(raw, str):
        return None
    s = raw.strip().lower()
    for ext in (".jpg", ".jpeg", ".png"):
        if s.endswith(ext):
            s = s[: -len(ext)]
            break
    s = s.replace(" ", "-").replace(".", "-")
    return s if ICON_NAME.fullmatch(s) else None


def is_icon_name(name) -> bool:
    return isinstance(name, str) and ICON_NAME.fullmatch(name) is not None


def icon_path(folder: pathlib.Path, name) -> pathlib.Path:
    """<folder>/<name>.jpg. Refuses a name that is not one: nothing built from this can be outside `folder`."""
    if not is_icon_name(name):
        raise ValueError(f"not the name of an icon: {str(name)[:60]!r}")
    return folder / f"{name}.jpg"


def icon_fault(data) -> str | None:
    """Why these bytes are not kept as an icon's image; None when they are a whole JPEG under 20 KB."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        return "nothing came"
    if len(data) >= ICON_MAX_BYTES:
        return f"{ICON_MAX_BYTES // 1000} KB or more"
    if bytes(data[:3]) != b"\xff\xd8\xff" or bytes(data[-2:]) != b"\xff\xd9":
        return "not a JPEG image"
    return None


def read_icon(folder: pathlib.Path, name) -> bytes | None:
    """The image `folder` holds under `name`, or None: no such file, no such name, or not an image to publish."""
    try:
        data = icon_path(folder, name).read_bytes()
    except (OSError, ValueError):
        return None
    return None if icon_fault(data) else data


def write_name_caches(live: dict, dest: dict, names_file: pathlib.Path) -> tuple[list[str], set]:
    """The name caches the builder reads under P: live's, plus the reports' own names where live has none.
    Returns (health lines, the icon each item the reports name ends up with: live's where live has one, else the
    report's; these are the item icons the test realm's files can name, and so the ones worth an image).

    live / dest: the builder's path of each cache before and after the move. The three MERGED files are written
    in the shapes fetch_names.py writes and build_site_data._name_caches reads: items {"<id>": {"n", "q"}},
    enchants {"<id>": "name"}, icons {"<id>": "icon name"}. A live entry always stands; one that says "asked, no
    name" (null) counts as none. The COPIED files are byte copies, or absent when live has none.

    Every icon name goes into the cache, with or without an image: the builder writes the names it is given, the
    images nobody holds are asked for (ask_for_icons), and then the files it wrote are gone through
    (settle_icons), where a name still without an image is taken out."""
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
    worn = set()                            # the icon each item of a report ends up with: live's, or the report's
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
        if isinstance(icons.get(k), str) and icons.get(k):
            worn.add(icons[k])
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
            write_new(tmp, live[key].read_bytes())
            os.replace(tmp, dest[key])
            copied.append(dest[key].name)
        else:
            dest[key].unlink(missing_ok=True)
    return [f"ptr.names.reports_file={'present' if isinstance(doc, dict) else 'absent'}",
            f"ptr.names.live=items:{n_live[0]}|enchants:{n_live[1]}|icons:{n_live[2]}",
            f"ptr.names.from_reports=items:{add_items}|enchants:{add_enchs}|icons:{add_icons}",
            f"ptr.names.enchant_cleaner={cleaner}",
            f"ptr.names.copied={'|'.join(copied) or 'none'}"], worn


# --------------------------------------------------------------------------
# no item level
# --------------------------------------------------------------------------
def new_tally() -> dict:
    return {"rows": 0, "row_values": 0, "items": 0, "values": set(), "gems": 0, "gem_icons": set()}


def without_level(item, tally: dict):
    """One item of a gear record as the builder may read it here: without its level, its gems as bare ids.

    A gem arrives as {"id", "itemLevel", "icon"}. The builder prints a gem as text into the payload (its
    specmeta block), so the gem's level and icon name would go out with it; the id is all that block is meant to
    hold. The icon's name is kept aside: it is one of the images to ask for."""
    if not isinstance(item, dict):
        return item
    out = {k: v for k, v in item.items() if k != "ilvl"}
    lv = item.get("ilvl")
    if lv not in (None, 0, ""):
        tally["items"] += 1
        if isinstance(lv, (int, float)):
            tally["values"].add(lv)
    gems = item.get("gems")
    if isinstance(gems, list):
        ids = []
        for gm in gems:
            if isinstance(gm, dict):
                tally["gems"] += "itemLevel" in gm
                ic = icon_name(gm.get("icon"))
                if ic:
                    tally["gem_icons"].add(ic)
                gm = gm.get("id")
            if gm and not isinstance(gm, (dict, list)):
                ids.append(gm)
        if ids:
            out["gems"] = ids
        else:
            out.pop("gems", None)
    return out


def level_lines(tally: dict) -> list[str]:
    if not WITHHOLD_LEVELS:
        return ["ptr.item_levels=published"]
    return ["ptr.item_levels=withheld",
            f"ptr.item_levels.rows={tally['rows']}",                    # exported rows that gave their player one
            f"ptr.item_levels.row_values={tally['row_values']}",        # ...and how many different levels
            f"ptr.item_levels.items={tally['items']}",                  # equipped items that gave one
            f"ptr.item_levels.item_values={len(tally['values'])}",
            f"ptr.item_levels.gems={tally['gems']}"]


def levels_left(doc) -> list[str]:
    """Where a built document still says an item level: a key of LEVEL_KEYS that holds something, or a record
    printed as text with its level in it. Empty when it says none.

    "ilvl" stays in the files as a column of zeros (rows.ilvl) and as null on a vocabulary entry: that is the
    builder's "unknown", and the page reads it so. The four other keys are written only when a level is known,
    so there any value at all is one, a zero included (iup 0 is a lean of 0%)."""
    def says(v) -> bool:
        if v is None or isinstance(v, bool):
            return False
        if isinstance(v, (int, float)):
            return v != 0
        if isinstance(v, (list, tuple)):
            return any(says(x) for x in v)
        if isinstance(v, dict):
            return any(says(x) for x in v.values())
        return bool(v)

    found, stack = [], [("", doc)]
    while stack:
        at, cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                here = f"{at}.{k}"
                if k in LEVEL_KEYS and (says(v) if k == "ilvl" else v not in (None, [], {}, "")):
                    found.append(here)
                elif isinstance(v, str) and "itemLevel" in v:
                    found.append(here + " (a record as text)")
                if isinstance(v, (dict, list)):
                    stack.append((here, v))
        elif isinstance(cur, list):
            for v in cur:
                if isinstance(v, (dict, list)):
                    stack.append((at + "[]", v))
                elif isinstance(v, str) and "itemLevel" in v:
                    found.append(at + "[] (a record as text)")
    return sorted(set(found))


# --------------------------------------------------------------------------
# icons: only a name with an image is published, and the test realm's own images are asked for here
# --------------------------------------------------------------------------
class IconFault(Exception):
    """An answer that is not an image: the status, said short."""


def icon_headers() -> dict:
    """One identity for everything the project asks of the image host: the live names step's own header."""
    if ICON_HEADERS is not None:
        return dict(ICON_HEADERS)
    try:
        from fetch_names import HEADERS
        return dict(HEADERS)
    except Exception:                       # noqa: BLE001 -- without that module: a plain header, never no icons
        return {"User-Agent": "icon-reader/1.0"}


def fetch_icon(name: str, timeout: float) -> bytes:
    """THE ONE REQUEST this script ever sends: the image of an icon, from the host the live names step takes
    them from, by the address it builds. A redirect is not followed and no more than 20 KB is read. Raises on
    anything but a 200; whether what came is an image is the caller's check (icon_fault)."""
    import requests
    with requests.get(ICON_URL.format(name), headers=icon_headers(), timeout=timeout, stream=True,
                      allow_redirects=False) as r:
        if r.status_code != 200:
            raise IconFault(f"HTTP {r.status_code}")
        data = b""
        for chunk in r.iter_content(8192):
            data += chunk
            if len(data) >= ICON_MAX_BYTES:
                break
        return data[:ICON_MAX_BYTES]


def fetch_allowed() -> tuple[bool, str]:
    """(whether this run may ask for images, why). PTR_ICONS=1 or =0 decides; without it, only the hourly run
    asks (GitHub sets GITHUB_ACTIONS there). A test, a probe or a run by hand asks nobody unless it says so."""
    v = (os.environ.get("PTR_ICONS") or "").strip().lower()
    if v in ("1", "on", "true", "yes"):
        return True, "PTR_ICONS"
    if v in ("0", "off", "false", "no"):
        return False, "PTR_ICONS"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return True, "the hourly run"
    return False, "not the hourly run"


def icons_state_file(S) -> pathlib.Path:
    """Where the downloads are remembered: beside the store, never in it (the store holds images only)."""
    named = getattr(S, "ICONS_STATE", None)
    return named if named is not None else S.ICONS_DIR.with_name(S.ICONS_DIR.name + "_state.json")


def traits_health_file(S) -> pathlib.Path:
    named = getattr(S, "TRAITS_HEALTH", None)
    return named if named is not None else S.PARS_FILE.with_name("ptr_traits_health.txt")


def read_icon_state(path: pathlib.Path) -> dict:
    """{"failed": {name: {"at": epoch seconds, "n": times, "why"}}, "late": {name: {"at", "n": runs in a row}},
    "last": {...}}; empty when there is no file or it cannot be read (every name is then asked afresh).
    late: the names whose request was still out when a run's time ran out (download_icons)."""
    doc = load_json(path, None)
    last = doc.get("last") if isinstance(doc, dict) else None

    def entries(key: str) -> dict:
        got = doc.get(key) if isinstance(doc, dict) else None
        ok = {}
        for k, v in (got.items() if isinstance(got, dict) else ()):
            at = v.get("at") if isinstance(v, dict) else None
            if is_icon_name(k) and isinstance(at, (int, float)) and not isinstance(at, bool) and at == at:
                n = v.get("n")
                ok[k] = {"at": float(at), "n": n if isinstance(n, int) and not isinstance(n, bool) else 1}
                if key == "failed":
                    ok[k]["why"] = str(v.get("why") or "")[:80]
        return ok
    return {"failed": entries("failed"), "late": entries("late"), "last": last if isinstance(last, dict) else {}}


def icon_holders(doc):
    """Every object of a built document that names an icon (the key "ic", whatever it holds)."""
    stack = [doc]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if cur.get("ic"):
                yield cur
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            stack.extend(v for v in cur if isinstance(v, (dict, list)))


def settle_icons(out_dir: pathlib.Path, docs: dict, live_icons: pathlib.Path, store: pathlib.Path) -> dict:
    """Leave in the built documents only the icons that have an image, and give the site folder the test
    realm's own.

    docs: {file name: the document}, changed in place. A name stays when live's store holds its image (the page
    asks the site's one icons/ folder for it, as always), or when the test realm's own store holds one: that
    image is copied to <out_dir>/icons/ and the name listed, so the page asks ptr/icons/ for it. Any other name
    is deleted from the object that carried it: the page then draws its letter and asks for nothing.
    Returns {"own": sorted names, "lacking": names taken out, "changed": file names, and the counts}."""
    verdict: dict = {}
    own: dict = {}
    facts = {"entries": 0, "entries_out": 0, "refused": 0, "changed": []}
    for fname, doc in docs.items():
        changed = False
        for holder in list(icon_holders(doc)):
            name = holder["ic"]
            facts["entries"] += 1
            if not is_icon_name(name):
                del holder["ic"]
                facts["refused"] += 1
                changed = True
                continue
            if name not in verdict:
                if icon_path(live_icons, name).is_file():
                    verdict[name] = "live"
                else:
                    data = read_icon(store, name)
                    verdict[name] = "own" if data is not None else ""
                    if data is not None:
                        own[name] = data
            if not verdict[name]:
                del holder["ic"]
                facts["entries_out"] += 1
                changed = True
        if changed:
            facts["changed"].append(fname)
    if own:
        (out_dir / SITE_ICONS).mkdir(parents=True, exist_ok=True)
        for name, data in own.items():
            icon_path(out_dir / SITE_ICONS, name).write_bytes(data)
    facts.update(own=sorted(own), lacking={n for n, v in verdict.items() if not v},
                 named=len(verdict), live=sum(1 for v in verdict.values() if v == "live"))
    return facts


def download_icons(wanted: list, store: pathlib.Path, state_file: pathlib.Path, now: float | None = None) -> dict:
    """Ask for the images of `wanted`, in that order, and keep those that are images. Returns what happened.

    At most ICON_MAX_ASKED requests, one at a time and ICON_GAP_S apart. The requests run beside this function,
    which waits ICON_BUDGET_S for them and then goes on whatever they do: a request still out then (late) holds
    the run up no longer, and what it brings after that is found in the store by the next run. An image is
    checked (icon_fault) and reaches the store whole or not at all. A name that fails is remembered with the time,
    and passed over until ICON_RETRY_S later.
        A late name is remembered too, and the next run asks it after every other name: one host that answers one
    name slowly must not hold up every name after it, hour after hour. A name late ICON_LATE_MAX runs in a row is
    a failure ("no answer within the time box") and waits a day like any other; an answer of any kind ends the
    count. late_s: how long the late request had been out when the time ran out."""
    now = time.time() if now is None else float(now)
    state = read_icon_state(state_file)
    failed, late = state["failed"], state["late"]
    facts = {"asked": 0, "kept": 0, "failed": 0, "refused": 0, "waiting": 0, "left": 0, "late": False,
             "late_name": None, "late_s": 0.0, "late_failed": False, "why": {}}
    todo, seen = [], set()
    for name in wanted:
        if not is_icon_name(name):
            facts["refused"] += 1
            continue
        if name in seen:
            continue
        seen.add(name)
        if name in failed and 0 <= now - failed[name]["at"] < ICON_RETRY_S:
            facts["waiting"] += 1
            continue
        todo.append(name)
    todo.sort(key=lambda n: n in late)      # late names last, the rest in the order given
    facts["left"] = max(0, len(todo) - ICON_MAX_ASKED)
    todo = todo[:ICON_MAX_ASKED]
    done: list[tuple] = []
    if todo:
        store.mkdir(parents=True, exist_ok=True)
        for p in store.glob("*.jpg.tmp"):   # what a run that was stopped in the middle of a file left
            p.unlink(missing_ok=True)
        fetch = fetch_icon                  # the module's, as it stands now: a test puts its own there
        stop = threading.Event()
        current = [None, 0.0]               # the name a request is out for, and since when
        t0 = time.monotonic()

        def work() -> None:
            for i, name in enumerate(todo):
                if i and stop.wait(ICON_GAP_S):
                    return
                left = ICON_BUDGET_S - (time.monotonic() - t0)
                if stop.is_set() or left <= 0.2:
                    return
                current[:] = [name, time.monotonic()]
                try:
                    data = fetch(name, min(ICON_TIMEOUT_S, left))
                    why = icon_fault(data)
                    if why is None and not stop.is_set():
                        dest = icon_path(store, name)
                        tmp = dest.with_name(dest.name + ".tmp")
                        write_new(tmp, data)
                        os.replace(tmp, dest)
                except IconFault as e:
                    why = str(e)[:80]
                except Exception as e:      # noqa: BLE001 -- one name's fault is that name's
                    why = type(e).__name__
                if stop.is_set():
                    return
                done.append((name, why))
                current[0] = None

        worker = threading.Thread(target=work, name="ptr-icons", daemon=True)
        worker.start()
        worker.join(max(0.0, ICON_BUDGET_S - 0.1))
        stop.set()
        # A worker between two requests ends when told to (it may take a moment to wake); only one that is still
        # inside a request is late.
        worker.join(0.1)
        if worker.is_alive() and current[0] is not None:
            facts.update(late=True, late_name=current[0], late_s=round(time.monotonic() - current[1], 1))
    for name, why in list(done):
        facts["asked"] += 1
        late.pop(name, None)                # answered: the count of late runs ends
        if why is None:
            facts["kept"] += 1
            failed.pop(name, None)
        else:
            facts["failed"] += 1
            facts["why"][why] = facts["why"].get(why, 0) + 1
            failed[name] = {"at": now, "n": failed.get(name, {}).get("n", 0) + 1, "why": why}
    name = facts["late_name"]
    if facts["late"] and name not in {n for n, _why in done}:
        runs = late.get(name, {}).get("n", 0) + 1
        if runs >= ICON_LATE_MAX:
            why = "no answer within the time box"
            late.pop(name, None)
            facts["late_failed"] = True
            facts["asked"] += 1
            facts["failed"] += 1
            facts["why"][why] = facts["why"].get(why, 0) + 1
            failed[name] = {"at": now, "n": failed.get(name, {}).get("n", 0) + 1, "why": why}
        else:
            late[name] = {"at": now, "n": runs}
    facts["left"] += len(todo) - facts["asked"]
    stale = [k for k, v in failed.items() if now - v["at"] >= ICON_FORGET_S]
    stale += [k for k, v in late.items() if now - v["at"] >= ICON_FORGET_S]
    for k in stale:
        failed.pop(k, None)
        late.pop(k, None)
    if facts["asked"] or facts["late"] or stale:
        write_json(state_file, {"v": 1, "failed": {k: failed[k] for k in sorted(failed)},
                                "late": {k: late[k] for k in sorted(late)},
                                "last": {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                                         **{k: facts[k] for k in ("asked", "kept", "failed", "left", "waiting")},
                                         "late": facts["late"], "why": facts["why"]}}, indent=1)
    return facts


def icons_to_ask(docs: dict, report_icons, gem_icons, live_icons: pathlib.Path, store: pathlib.Path) -> list:
    """The images to ask for, in the order they are asked: the icons of the reports' items that the built files
    name (the page draws those), then the icons of the reports' other items, then the gems'. Only a name nobody
    holds an image of: not live's store, nor a whole image in the test realm's. The talents' icons are not here:
    the trait reader fetches those, and one it has not is taken out of the files like any other."""
    named = {h["ic"] for d in docs.values() for h in icon_holders(d) if isinstance(h["ic"], str)}
    report_icons = {n for n in report_icons if isinstance(n, str)}
    out, seen = [], set()
    for group in (sorted(report_icons & named), sorted(report_icons - named),
                  sorted(n for n in gem_icons if isinstance(n, str))):
        for name in group:
            if name in seen or not is_icon_name(name):
                continue
            seen.add(name)
            if not icon_path(live_icons, name).is_file() and read_icon(store, name) is None:
                out.append(name)
    return out


def ask_for_icons(S, docs: dict, seen: dict) -> dict:
    """Ask for the images the reports name and nobody holds, before the names in the built files are settled:
    an image that comes is in this build. Never raises: a fault here is one warning, and the build goes on with
    the images the stores already hold. Returns what happened, for the health file."""
    on, why_on = fetch_allowed()
    out = {"on": on, "why_on": why_on, "wanted": 0, "asked": 0, "kept": 0, "failed": 0, "waiting": 0, "left": 0,
           "late": False, "why": {}, "fault": ""}
    try:
        wanted = icons_to_ask(docs, seen["report_icons"], seen["levels"]["gem_icons"], seen["live_icons"],
                              S.ICONS_DIR)
        out["wanted"] = len(wanted)
        if not wanted or not on:
            log(f"icons: {len(wanted)} the reports name without an image"
                + ("" if on or not wanted else f", none asked for ({why_on})"))
            return out
        got = download_icons(wanted, S.ICONS_DIR, icons_state_file(S))
        out.update({k: got[k] for k in ("asked", "kept", "failed", "waiting", "left", "late", "why")})
        log(f"icons: {len(wanted)} the reports name without an image; asked {got['asked']}, kept {got['kept']}, "
            f"failed {got['failed']}"
            + (" (" + ", ".join(f"{w} x{c}" for w, c in sorted(got["why"].items())) + ")" if got["why"] else "")
            + f"; {got['waiting']} failed less than a day ago, {got['left']} left for a later run")
        # The time runs out inside a request on many healthy runs (whenever more images are wanted than fit): that
        # is a line of the log. A request held open for longer than one request is given is the host's doing.
        if got["late"] and got["late_s"] >= ICON_TIMEOUT_S:
            print(f"::warning::test realm: a request for an icon did not end in the {ICON_BUDGET_S:.0f} s a run "
                  f"gives them all and was left ({got['late_name']}); this build goes on without that image",
                  flush=True)
        elif got["late"]:
            log(f"icons: the time ran out while {got['late_name']} was asked for ({got['late_s']:.1f} s); "
                + ("it was left the run before as well and waits a day" if got["late_failed"]
                   else "it is asked last next run"))
    except Exception as e:                      # noqa: BLE001 -- an icon is never a build's fault
        traceback.print_exc()
        out["fault"] = type(e).__name__
        print("::warning::test realm: icons could not be asked for ("
              + " ".join(f"{type(e).__name__}: {e}".split())[:300] + "); this build goes on with the images "
              "already held", flush=True)
    return out


def icon_lines(S, facts: dict, asked: dict) -> list[str]:
    """What the health file says of the icons: what the built files name and where its image is, and what this
    run asked for."""
    state = read_icon_state(icons_state_file(S))
    held = sum(1 for _ in S.ICONS_DIR.glob("*.jpg")) if S.ICONS_DIR.is_dir() else 0
    why = "|".join(f"{w}:{c}" for w, c in sorted(asked["why"].items()))
    return [f"ptr.icons.named={facts['named']}",                       # different names in the built files
            f"ptr.icons.live={facts['live']}",                         # ...whose image live's store holds
            f"ptr.icons.own={len(facts['own'])}",                      # ...served from this site's own folder
            f"ptr.icons.left_out={len(facts['lacking'])}",             # ...taken out: nobody holds an image
            f"ptr.icons.entries_left_out={facts['entries_out']} of {facts['entries']}",
            f"ptr.icons.not_a_name={facts['refused']}",
            f"ptr.icons.store={held}",                                 # images in the test realm's store
            f"ptr.icons.asking={'on' if asked['on'] else 'off'} ({asked['why_on']})",
            f"ptr.icons.wanted={asked['wanted']}",                     # the reports' icons without an image
            f"ptr.icons.asked={asked['asked']}",                       # ...asked for by this run
            f"ptr.icons.kept={asked['kept']}",
            f"ptr.icons.failed={asked['failed']}" + (f" ({why})" if why else ""),
            f"ptr.icons.waiting={asked['waiting']}",                   # failed less than a day ago: not asked
            f"ptr.icons.left={asked['left']}",                         # over the cap or the time: a later run
            f"ptr.icons.late={int(bool(asked['late']))}",              # a request left hanging at the time box
            f"ptr.icons.fault={asked['fault'] or 'none'}",
            f"ptr.icons.failed_names={len(state['failed'])}"]          # in the state file, each waiting a day


def traits_lines(S) -> list[str]:
    """The trait reader's own health lines, to ride in this health file. They begin "ptr.traits." already; one
    that does not is given that beginning, so nothing of that file can pass for a line of the build's."""
    path = traits_health_file(S)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for ln in text.splitlines():
        ln = " ".join(ln.split())[:400]
        if ln:
            out.append(ln if ln.startswith("ptr.traits.") else "ptr.traits." + ln)
    if len(out) > TRAITS_LINES_MAX:
        out = out[:TRAITS_LINES_MAX] + [f"ptr.traits.lines_not_carried={len(out) - TRAITS_LINES_MAX}"]
    return out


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
    """Import the builder and make it the test realm's: paths, output, reset, timers, names, no item level, and
    nothing of live. Returns (the builder, the timers by dungeon, what was seen on the way: the export's check,
    the levels withheld, live's icon folder and the icons the reports name)."""
    b = importlib.import_module(BUILDER)
    mods = [importlib.import_module(m) for m in local_modules(BUILDER)]
    real, P = S.ROOT, S.P
    if b.ROOT != real:
        raise RuntimeError(f"the builder's root is {b.ROOT}, ptr_source's is {real}")
    live = {k: getattr(b, k) for k in MERGED + COPIED}
    # live's published icons, where they are before the move: read, never written
    live_icons = b.SITE_DIRS[0] / SITE_ICONS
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
    b.BUILDS_BUILD_CAP = BUILD_LIST_CAP
    notes.append(f"ptr.builds.list_cap={BUILD_LIST_CAP}")
    notes.append(f"ptr.pars.file={pars_file}")

    # build() reads the export itself. The rows it cannot take leave here, where it hands the frame to its first
    # consumer: the same rule run() applied to decide there was something to build. The player's item level
    # leaves here too, as a whole column: without it the builder writes "unknown" for every row.
    window = b.apply_retention
    state = {"facts": None, "levels": new_tally(), "live_icons": live_icons}
    tally = state["levels"]

    def apply_retention(df, name, now=None):
        df, state["facts"] = clean_export(df)
        df, state["own_gear"] = drop_own_gear(df)
        if WITHHOLD_LEVELS and "item_level" in df.columns:
            import pandas as pd
            lv = pd.to_numeric(df["item_level"], errors="coerce")
            lv = lv[lv > 0]
            tally["rows"], tally["row_values"] = int(len(lv)), int(lv.nunique())
            df = df.drop(columns=["item_level"])
        return window(df, name, now)
    b.apply_retention = apply_retention

    # The gear records reach every consumer of the builder through its one walk of the journal: what that walk
    # hands on is changed here, in memory. The journal on disk keeps what the report gave.
    walk = b.gear_journal_pass

    def gear_journal_pass(codes=None):
        gj = walk(codes)
        for rec in gj.meta.values():
            if isinstance(rec.get("gear"), list):
                rec["gear"] = [without_level(it, tally) for it in rec["gear"]]
        return gj
    if WITHHOLD_LEVELS:
        b.gear_journal_pass = gear_journal_pass

    lines, state["report_icons"] = write_name_caches(live, {k: getattr(b, k) for k in MERGED + COPIED},
                                                     S.NAMES_FILE)
    notes.extend(lines)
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


def meta_doc(sw: dict, built, rows: int, runs: int, newest, resets, own: list) -> dict:
    """meta.json: what the page asks before it asks for anything else of the test realm, and what a deploy
    that carries the files one by one needs to know (own_icons names every file of icons/)."""
    return {"v": 1, "source": "ptr", "label": sw["label"], "built": built, "rows": rows, "runs": runs,
            "newest_row": newest, "resets": resets,
            "wowhead_env": str(sw.get("wowhead") or ""), "own_icons": list(own)}


def publish_empty(S, sw: dict, site, tmp, old, why: str, lines: list[str]) -> None:
    """Nothing to build: the site is meta.json with rows 0 and a health file that says why. The page asks
    meta.json one question, and rows 0 is the answer that draws no toggle."""
    _gone(tmp)
    tmp.mkdir(parents=True)
    body = [f"built={stamp()}", "rows=0", f"ptr.empty={why}", *lines]
    if S.FETCH_HEALTH.is_file():
        body += [f"fetch.{ln.strip()}" for ln in S.FETCH_HEALTH.read_text(encoding="utf-8").splitlines()
                 if ln.strip()]
    body += traits_lines(S)
    (tmp / "build_health.txt").write_text("\n".join(body) + "\n", encoding="utf-8")
    write_json(tmp / S.META_NAME, meta_doc(sw, time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
                                           0, 0, None, None, []))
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
    # before anything is written or removed, the switch-off branch included
    faults = tree_faults(S)
    if faults:
        raise RuntimeError(f"nothing was written: {len(faults)} place{'s' if len(faults) > 1 else ''} under "
                           f"{S.P.relative_to(S.ROOT)} could lead a write out of it ({'; '.join(faults[:3])}"
                           f"{'; ...' if len(faults) > 3 else ''})")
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
        publish_empty(S, sw, site, tmp, old, "no export yet", [])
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
        publish_empty(S, sw, site, tmp, old,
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
    # every other document the builder wrote, read once: {file name: [the document, was its text plain ASCII]}
    sides: dict = {}
    for p in sorted(tmp.glob("*.json.gz")):
        if p != payload_file:
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                text = fh.read()
            sides[p.name] = [json.loads(text), text.isascii()]
    for side in ("stats.json.gz", "builds.json.gz", "folio.json.gz"):
        if side in sides and sides[side][0].get("n") != rows:
            raise RuntimeError(f"{side} is for {sides[side][0].get('n')} rows, the payload has {rows}")
    docs = {cfg["out"] + ".gz": payload, **{name: v[0] for name, v in sides.items()}}
    # No item level leaves this build. The two changes that take them out sit on names of the builder's; if one
    # of those names stops meaning what it did, the levels are back without a word. So the files are searched.
    if WITHHOLD_LEVELS:
        left = {name: levels_left(doc) for name, doc in docs.items()}
        left = {name: where for name, where in left.items() if where}
        if left:
            raise RuntimeError("an item level is in what was built, and the test realm publishes none: "
                               + "; ".join(f"{name} in {len(where)} places, the first {where[0]}"
                                           for name, where in sorted(left.items())))
    notes.extend(level_lines(seen["levels"]))
    # The images the reports name and nobody holds are asked for now, while the previous site is still in place,
    # so what comes is in this build; then only an icon with an image stays named, and the test realm's own
    # images come with the site (see the top).
    asked = ask_for_icons(S, docs, seen)
    icons = settle_icons(tmp, docs, seen["live_icons"], S.ICONS_DIR)
    for name in icons["changed"]:
        if name in sides:
            with gzip.open(tmp / name, "wt", encoding="utf-8", compresslevel=9) as fh:
                fh.write(json.dumps(sides[name][0], ensure_ascii=sides[name][1], separators=(",", ":")))
    notes.extend(icon_lines(S, icons, asked))
    # What the page needs to know of this source before it draws a link or asks for an icon.
    payload["wowhead_env"] = str(sw.get("wowhead") or "")
    payload["own_icons"] = icons["own"]
    notes.append(f"ptr.wowhead_env={payload['wowhead_env'] or 'none'}")
    # ONE form of the payload, always (2026-12-21). The builder writes it plain under 8 MB of JSON and gzipped
    # above, and the page asks for the gzipped one first: left plain, a source this small would cost every reader
    # a failed request, and the day it crossed the line the published folder could hold both forms at once.
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    packed = tmp / (cfg["out"] + ".gz")
    with gzip.open(packed, "wb", compresslevel=9) as fh:
        fh.write(raw)
    if payload_file != packed:
        payload_file.unlink()
        payload_file = packed
    notes.append(f"ptr.payload_json_bytes={len(raw)}")
    known = {d: s for d, s in zip(payload["dungeons"], payload["pars"]) if s}
    notes[:0] = export_lines(facts) + own_gear_lines(seen.get("own_gear"))
    notes.append("ptr.pars=" + ("|".join(f"{d}={s}" for d, s in known.items()) or "none"))
    notes.append("ptr.pars.none=" + ("|".join(d for d in payload["dungeons"] if d not in known) or "none"))
    stray = sorted(set(pars) - set(payload["dungeons"]))
    notes.append("ptr.pars.unused=" + ("|".join(stray) or "none"))
    for p in sorted(tmp.iterdir()):
        if p.is_dir():
            inside = [f.stat().st_size for f in p.iterdir() if f.is_file()]
            notes.append(f"ptr.size.{p.name}/={sum(inside)} in {len(inside)} files")
        elif p.name != "build_health.txt":      # this file: its size is not known until these lines are in it
            notes.append(f"ptr.size.{p.name}={p.stat().st_size}")
    notes.extend(traits_lines(S))
    notes.append(f"ptr.wall_s={time.perf_counter() - t0:.1f}")
    for line in notes:
        b.health(line)
    b.write_health()
    if not (tmp / "build_health.txt").is_file():
        raise RuntimeError("the health file could not be written")
    newest = next((ln.split("=", 1)[1] for ln in b._HEALTH if ln.startswith("newest_row=")), "none")
    # meta.json is the last file written: where it stands, the whole set stands
    write_json(tmp / S.META_NAME, meta_doc(
        sw, payload.get("built"), rows, int((payload.get("sample") or {}).get("published") or 0),
        None if newest == "none" else newest, (payload.get("retention") or {}).get("resets"), icons["own"]))
    files = sorted(p.name + ("/" if p.is_dir() else "") for p in tmp.iterdir())
    swap_in(site, tmp, old)
    log(f"{rows:,} rows, {payload_file.name} and {len(files) - 1} more in {site.relative_to(S.ROOT)}/ "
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
            if not tree_faults(S):              # a root with a link in it is not touched, not even to tidy it
                settle(site, site.with_name(site.name + ".tmp"), site.with_name(site.name + ".old"))
        except Exception:                       # noqa: BLE001
            traceback.print_exc()
        msg = " ".join(f"{type(e).__name__}: {e}".split())[:400]
        print(f"::warning::test realm: its site files were not rebuilt ({msg}); the previous ones stay",
              flush=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
