#!/usr/bin/env python3
"""The test realm's build (scripts/build_ptr.py), run for real in a temporary copy of the tree.

The copy holds scripts/, the committed name caches, a switch of its own, and LIVE files with known bytes wherever
the live side keeps one: an export, journals, a fetch-health file with the sweep's facts, a pruner state, a
Raider.IO journal that rates a test-realm character, a tuning pass, an outage, and a whole published site with its
health file. The test realm's root under it is made by scripts/ptr_fixture.py (140 keys over 13 days, so every row
is inside the three kept resets on any weekday). Then build_ptr.py is run as the workflow runs it, a process of its
own, for twelve cases:

  1   as it is. Not one file outside data/processed/ptr is written, changed or removed. The site directory holds
      the payload, three sidecars, the health file and meta.json, and no talents document. The payload is the
      test realm's and nothing of live is in it; the names are live's where live has one and the report's own
      where it has none.
  2   again, unchanged: the same site, nothing left behind.
  3   with a path in the builder that build_ptr.py has not been told about: moved, and said aloud. And with the
      builder printing an error annotation: passed on as a warning that says whose it is.
  4-7 a build that cannot be made (the builder raising half way, or writing a sidecar for another row count; an
      export without a column; a torn export; a swap that a killed run left half done): exit status 0, a warning,
      and the previous site byte for byte.
  8   an export with a blank key level, deaths, DPS, fight id and report code: those five rows are left out and
      counted, the rest is built.
  9-10 an export without a row, and no export: meta.json says rows 0, and no payload is left to be read.
  11  live without its rune table: the test realm has none either and no Folio sidecar, and the builder's own
      warning is passed on as the test realm's.
  12  the switch off: the site directory is gone, and still nothing outside the root has moved.

Needs pandas and numpy, as the builder does; about 20 s. Without them it exits with status 3 (SKIP), never 0.
"""
import collections
import datetime
import gzip
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import numpy  # noqa: F401
    import pandas as pd
except ImportError as e:
    print(f"SKIP: {e}; the builder was NOT run")
    sys.exit(3)
import ptr_fixture  # noqa: E402
import ptr_source  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


LABEL = "A Season Of The Switch (PTR)"
SWITCH = {"enabled": True, "label": LABEL, "zones": [64], "region": "PTR", "minutes": 8, "reserve": 5500,
          "folio": True,
          "encounters": {"161195": "Iron Docks", "162811": "Magisters' Terrace", "162874": "Maisara Caverns",
                         "112284": "Sanguine Depths", "60725": "The Stonecore", "161841": "The Underrot",
                         "63062": "Thraegar's Stand", "162451": "Uldaman: Legacy of Tyr"}}
LIVE_DATA = ("names_items.json", "names_enchants.json", "names_icons.json", "crafted_ids.json", "emb_markers.json",
             "emb_identity.json", "emb_items.json", "emb_overrides.json", "folio_runes.json",
             "trait_geometry.json", "names_spells.json")
RAISE = ("import sys; sys.path.insert(0, 'scripts'); import build_site_data as B, build_ptr as W\n"
         "def boom(*a, **k):\n    raise ValueError('a corrupt record')\n"
         "B.stats_sidecar = boom\nsys.exit(W.main())\n")
WRONG_N = ("import sys; sys.path.insert(0, 'scripts'); import build_site_data as B, build_ptr as W\n"
           "B.stats_sidecar = lambda *a, **k: '{\"n\": 1}'\nsys.exit(W.main())\n")
NEW_PATH = ("import sys; sys.path.insert(0, 'scripts'); import build_site_data as B, build_ptr as W\n"
            "B.SOMETHING_NEW = B.ROOT / 'data' / 'something_new.json'\n"
            "real = B.folio_sidecar\n"
            "def loud(*a, **k):\n    print('::error::something the builder says of the site', flush=True)\n"
            "    return real(*a, **k)\n"
            "B.folio_sidecar = loud\nsys.exit(W.main())\n")
UNIT = r'''
import io, json, pathlib, sys, types
sys.path.insert(0, "scripts")
import build_ptr as W
real, new = pathlib.Path("/r/repo"), pathlib.Path("/r/repo/data/processed/ptr")
m = types.ModuleType("fake")
m.ROOT, m.A, m.DIRS = real, real / "data" / "x.json", [real / "site", real / "docs"]
m.PAIR, m.MAP = (real / "a", pathlib.Path("/elsewhere/b")), {"k": real / "data" / "y.json", "n": 3}
m.INSIDE, m.OUTSIDE, m.TEXT, m.WORD = new / "data" / "z.json", pathlib.Path("/usr/share"), "/r/repo/data/t.txt", "/r/repository"
moved = W.rebase([m], real, new)
out = io.StringIO()
t = W.Tagged(out)
t.write("::error::x\npla"); t.write("in\n::warning::y\nrest"); t.close()
print(json.dumps({"moved": sorted(moved), "ROOT": str(m.ROOT), "A": str(m.A), "DIRS": [str(p) for p in m.DIRS],
                  "PAIR": [str(p) for p in m.PAIR], "MAP": {k: str(v) for k, v in m.MAP.items()},
                  "INSIDE": str(m.INSIDE), "OUTSIDE": str(m.OUTSIDE), "TEXT": m.TEXT, "WORD": m.WORD,
                  "tagged": out.getvalue(),
                  "icons": [W.icon_name(x) for x in ("8030563.jpg", "INV_Helm_Plate_D_01.JPG", "../x.jpg", None, "a b")],
                  "modules": W.local_modules("build_site_data")}))
'''


def iso(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))


def tree(base: pathlib.Path, skip: pathlib.Path | None = None) -> dict:
    """Every file under `base` -> the sha1 of its bytes, but for what is under `skip` and Python's own caches."""
    out = {}
    for p in sorted(base.rglob("*")):
        if "__pycache__" in p.parts or (skip is not None and (p == skip or skip in p.parents)):
            continue
        if p.is_file():
            out[str(p.relative_to(base))] = hashlib.sha1(p.read_bytes()).hexdigest()
        elif p.is_dir() and not any(p.iterdir()):
            out[str(p.relative_to(base)) + "/"] = "empty directory"
    return out


def gz_json(path: pathlib.Path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def tuesday_15(anchor_ms: float) -> float:
    """The newest Tuesday 15:00 UTC at or before the instant: the test realm's one reset, written out again
    here from the calendar and not from the builder's function."""
    t = datetime.datetime.fromtimestamp(anchor_ms / 1000, datetime.timezone.utc)
    b = t.replace(hour=15, minute=0, second=0, microsecond=0)
    while b.weekday() != 1 or b > t:
        b -= datetime.timedelta(days=1)
    return b.timestamp() * 1000


with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp).resolve()
    shutil.copytree(ROOT / "scripts", tp / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (tp / "data" / "processed" / "icons").mkdir(parents=True)
    for d in ("site/icons", "docs"):
        (tp / d).mkdir(parents=True)
    for f in LIVE_DATA:
        shutil.copyfile(ROOT / "data" / f, tp / "data" / f)
    (tp / "data" / "ptr.json").write_text(json.dumps(SWITCH, indent=1))
    # where LIVE's journals begin, set in the copy to three days ago: an edge inside the window, which the
    # builder publishes as retention.held_from. It is not the test realm's edge
    rp = tp / "scripts" / "retention.py"
    held = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3 * 86400))
    planted_held = "\nHELD_FROM = None\n" in rp.read_text()
    rp.write_text(rp.read_text().replace("\nHELD_FROM = None\n", f'\nHELD_FROM = "{held}"\n'))
    P = tp / ptr_source.P.relative_to(ptr_source.ROOT)
    sw = ptr_source.read_switch(tp / "data" / "ptr.json")
    now_ms = time.time() * 1000
    facts = ptr_fixture.make_root(P, runs=140, days=13, seed=7, now_ms=now_ms, switch=sw)
    csv_path = P / "data" / "mythic_runs.csv.gz"
    csv_bytes = csv_path.read_bytes()
    df = pd.read_csv(csv_path)
    one = df.iloc[0]

    # ---- the report's own names: one item live knows is given another name, to see whose name is printed ----
    live_items = json.loads((tp / "data" / "names_items.json").read_text())
    live_icons = json.loads((tp / "data" / "names_icons.json").read_text())
    live_enchs = json.loads((tp / "data" / "names_enchants.json").read_text())
    names_path = P / "data" / "ptr_names.json"
    seen = json.loads(names_path.read_text())
    shared = sorted(k for k in seen["items"] if (live_items.get(k) or {}).get("n"))
    renamed = shared[0] if shared else None
    if renamed:
        seen["items"][renamed] = {"n": "A Name Only The Report Gives", "q": 4, "ic": "only_the_report.jpg"}
    names_path.write_text(json.dumps(seen, ensure_ascii=False))
    pars_file = json.loads((P / "data" / "ptr_pars.json").read_text())["pars"]

    # ---- the live side: a file with known bytes wherever it keeps one -----------------------------------------
    live = {
        "data/mythic_runs.csv.gz": gzip.compress(b"character,server\nlive,export\n"),
        # a rating for a test-realm character under the test realm's own region: joined by name, it would show
        "data/rio_scores.csv.gz": gzip.compress(
            f"{one['character']},{one['server']},PTR,3000.0,2026-12-20\n".encode("utf-8")),
        "data/processed/rio_scores.csv.gz": gzip.compress(
            f"{one['character']},{one['server']},PTR,3100.0,2026-12-20\n".encode("utf-8")),
        "data/tuning_patches.json": json.dumps({"patches": [{
            "label": "a live tuning pass", "date": iso(now_ms - 5 * 86_400_000)[:10],
            "regions": {"default": iso(now_ms - 5 * 86_400_000)}}]}).encode(),
        "data/collection_gaps.json": json.dumps([{"from": iso(now_ms - 2 * 86_400_000),
                                                  "to": iso(now_ms - 86_400_000), "note": "a live outage"}]).encode(),
        "data/processed/prune_state.json": json.dumps({"days": 24, "mode": "applied", "at": iso(now_ms),
                                                       "cut": iso(now_ms - 24 * 86_400_000), "counts": {}}).encode(),
        "data/processed/fetch_health.txt": b"fetched_at=2026-12-21T06:00:00Z\nsweep.public_runs=52930\n"
                                           b"export.rows=189809\n",
        # the live journal answers for the same player with an item nobody on the test realm wears
        "data/processed/gear.jsonl": (json.dumps({
            "report_code": one["report_code"], "fight_id": int(one["fight_id"]), "character": one["character"],
            "server": one["server"], "class": one["class"], "spec": one["spec"], "actor": 1,
            "gear": [{"id": 999999, "ilvl": 700}] * 18, "talents": None, "flask": None}) + "\n").encode("utf-8"),
        "data/processed/players.jsonl": b'{"live": "journal"}\n',
        "data/processed/trait_union.json.gz": gzip.compress(b'{"v": 1, "live": true}'),
        "data/processed/icons/inv_live_icon.jpg": b"\xff\xd8 a live icon",
        "site/index.html": (ROOT / "site" / "index.html").read_bytes(),
        "site/data.json.gz": gzip.compress(b'{"live": "payload"}'),
        "site/stats.json.gz": gzip.compress(b'{"live": "stats"}'),
        "site/builds.json.gz": gzip.compress(b'{"live": "builds"}'),
        "site/folio.json.gz": gzip.compress(b'{"live": "folio"}'),
        "site/talents.json.gz": gzip.compress(b'{"live": "talents"}'),
        "site/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=189809\nnewest_row=2026-12-21T05:40:00Z\n"
                                 b"retention.resets=3\nretention.stale=0\n[season] [emb] verdict: ok\n",
        "site/icons/inv_live_icon.jpg": b"\xff\xd8 a live icon",
        "docs/data.json.gz": gzip.compress(b'{"live": "payload"}'),
        "docs/build_health.txt": b"built=2026-12-21T06:05:00Z\nrows=189809\n",
    }
    for rel, body in live.items():
        (tp / rel).parent.mkdir(parents=True, exist_ok=True)
        (tp / rel).write_bytes(body)
    # ...and under the test realm's root, at the three places the moved builder would look for a rating journal,
    # a tuning pass and an icon store. Nothing writes them today; the test realm has none of the three whatever
    # is there.
    (P / "data" / "rio_scores.csv.gz").write_bytes(live["data/rio_scores.csv.gz"])
    (P / "data" / "tuning_patches.json").write_bytes(live["data/tuning_patches.json"])
    (P / "data" / "processed" / "icons").mkdir()
    (P / "data" / "processed" / "icons" / "inv_only_here.jpg").write_bytes(b"\xff\xd8 an icon")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    site = P / "site"

    def build(code=None):
        cmd = [sys.executable, "-B", "-u"] + (["-c", code] if code else [str(tp / "scripts" / "build_ptr.py")])
        return subprocess.run(cmd, cwd=tp, capture_output=True, text=True, timeout=900, env=env)

    def leftovers():
        return sorted(p.name for p in P.iterdir() if p.name.startswith("site") and p.name != "site")

    before = tree(tp, skip=P)

    # ---- 1: the build as it is ---------------------------------------------------------------------------
    r1 = build()
    after1 = tree(tp, skip=P)
    clean1 = r1.returncode == 0 and "::warning::" not in r1.stdout
    check(clean1, f"run 1: build_ptr.py exits 0 without a warning (exit {r1.returncode})"
          + ("" if clean1 else "\n" + (r1.stdout + r1.stderr)[-3000:]))
    moved = {k for k in set(before) | set(after1) if before.get(k) != after1.get(k)}
    check(not moved and len(before) > 100 and all((tp / rel).read_bytes() == body for rel, body in live.items()),
          f"run 1: NOT ONE of the {len(before)} files outside data/processed/ptr was written, changed or removed, "
          f"the {len(live)} live files with known bytes among them ({sorted(moved)[:6]})")
    names = sorted(p.name for p in site.iterdir()) if site.is_dir() else []
    payload_name = "data.json.gz"
    check(names == sorted(["build_health.txt", "builds.json.gz", payload_name, "folio.json.gz", "meta.json",
                           "stats.json.gz"]) and not leftovers(),
          f"run 1: the site directory holds the payload (gzipped, the form the page asks for first), three sidecars, "
          f"the health file and meta.json, no talents document, no icon store, and nothing is left beside it "
          f"({names}, {leftovers()})")
    if not names or r1.returncode != 0:
        print((r1.stdout + r1.stderr)[-4000:])
        print(f"\nFAILED ({fails} failures): nothing more can be checked")
        sys.exit(1)
    payload = gz_json(site / payload_name)
    health = (site / "build_health.txt").read_text()
    hl = dict(ln.split("=", 1) for ln in health.splitlines() if "=" in ln and not ln.startswith("["))
    meta = json.loads((site / "meta.json").read_text())
    builds, stats, folio = (gz_json(site / f) for f in ("builds.json.gz", "stats.json.gz", "folio.json.gz"))
    R, ret = payload["rows"], payload["retention"]
    N = len(R["dps"])

    # the test realm's own facts
    check(payload["season"] == LABEL == meta["label"], f"run 1: the payload's season is the switch's label ({payload['season']!r})")
    anchor = float(df["started_at"].max())
    cut = tuesday_15(anchor) - 14 * 86_400_000
    check(ret["resets"] == 3 and ret["reset_rules"] == {"*": [1, 15]} and ret["cut"].get("PTR") == iso(cut)
          and len(set(ret["cut"].values())) == 1,
          f"run 1: three resets kept, ONE reset rule for every row, Tuesday 15:00 UTC, and the window is cut on it "
          f"(reset_rules {ret['reset_rules']}, cut {ret['cut']}, expected {iso(cut)})")
    check(N == len(df) == facts["rows"] and ret["dropped"] == 0 and float(df["started_at"].min()) >= cut,
          f"run 1: every one of the {len(df):,} exported rows is published ({N:,}; {ret['dropped']} set aside)")
    check(payload["regions"] == [SWITCH["region"]], f"run 1: one region, the switch's ({payload['regions']})")
    check(len(payload["charscore"]) == max(R["char"]) + 1 > 100 and set(payload["charscore"]) == {-1},
          f"run 1: no character is rated, although live's Raider.IO journals rate {one['character']} "
          f"({len(payload['charscore'])} characters, scores {sorted(set(payload['charscore']))[:4]})")
    want_pars = [int(pars_file.get(d, {}).get("s", 0)) for d in payload["dungeons"]]
    check(payload["pars"] == want_pars and payload["dungeons"] == sorted(SWITCH["encounters"].values())
          and want_pars[payload["dungeons"].index("Iron Docks")] == 0 and sum(1 for s in want_pars if s) == 7,
          f"run 1: the timers are the file's, in the dungeons' order, 0 for the dungeon it names none for "
          f"({dict(zip(payload['dungeons'], payload['pars']))})")
    want_timed = [{"timed": 1, "none": 0}.get(m, -1) for m in df["medal"].astype(object).where(df["medal"].notna(), None)]
    c_timed = collections.Counter(R["timed"])
    check(R["timed"] == want_timed and min(c_timed[1], c_timed[0], c_timed[-1]) >= 5,
          f"run 1: timed is 1 / 0 / -1 for the medal timed / none / blank, row for row ({dict(c_timed)})")
    check(R["key"] == df["key_level"].tolist() and R["ilvl"] == df["item_level"].tolist()
          and set(R["ilvl"]) == {367, 380} and R["kdur"] == df["keystone_s"].round(0).astype(int).tolist(),
          "run 1: key level, item level and the keystone clock are the export's, row for row")

    # nothing of live
    check(payload["tuning"] is None and set(R["post"]) == {-1} and payload["gaps"] == [] and payload["coverage"] == {}
          and ret["disk"] is None and ret["held_from"] is None,
          f"run 1: no tuning pass, no outage, no sweep facts, no pruner state, no edge of live's journals: live has "
          f"all five (tuning {payload['tuning']}, gaps {payload['gaps']}, coverage {payload['coverage']}, "
          f"disk {ret['disk']}, held_from {ret['held_from']}"
          + ("" if planted_held else "; retention.py no longer reads HELD_FROM = None, so no edge was planted") + ")")
    text = json.dumps(payload) + health
    said = [w for w in ("Raider.IO", "8 dungeons", "Midnight Season 2", "sweep.") if w in text]
    check(not said and ret["exceptions"] == [],
          f"run 1: neither the payload nor the health file names Raider.IO, eight dungeons, the live season or the "
          f"leaderboard sweep ({said}, exceptions {ret['exceptions']})")

    # the health file
    check(health.startswith("built=") and hl.get("rows") == str(N) and hl.get("retention.resets") == "3"
          and hl.get("fetch.runs.distinct") == str(facts["runs"]) and "fetch.sweep.public_runs" not in hl
          and hl.get("ptr.csv.rows") == str(len(df)) and hl.get("ptr.csv.rows_dropped") == "0"
          and hl.get("ptr.paths_unknown") == "none" and hl.get("ptr.pars.none") == "Iron Docks",
          f"run 1: the health file is the test realm's own: its build, its collector's lines, the export's check "
          f"(rows {hl.get('rows')}, fetch.runs.distinct {hl.get('fetch.runs.distinct')}, "
          f"ptr.csv.rows_dropped {hl.get('ptr.csv.rows_dropped')}, ptr.paths_unknown {hl.get('ptr.paths_unknown')})")
    check((tp / "site" / "build_health.txt").read_bytes() == live["site/build_health.txt"]
          and not (tp / "site" / "ptr").exists(),
          "run 1: site/build_health.txt, the file the watchdog and the timer read, is byte for byte live's")

    # meta.json
    newest = iso(float(df["started_at"].max()))
    runs = df.groupby(["report_code", "fight_id"]).ngroups
    check(meta == {"v": 1, "source": "ptr", "label": LABEL, "built": payload["built"], "rows": N, "runs": runs,
                   "newest_row": newest, "resets": 3},
          f"run 1: meta.json holds the label, the payload's build stamp, rows, runs, the newest row and the resets ({meta})")
    mt = {p.name: p.stat().st_mtime_ns for p in site.iterdir()}
    check(all(mt["meta.json"] >= v for v in mt.values()),
          f"run 1: meta.json is the last file written ({sorted(mt, key=mt.get)})")

    # the sidecars
    check(builds["n"] == stats["n"] == folio["n"] == N and folio.get("built") == payload["built"],
          f"run 1: every sidecar is for the payload's {N:,} rows, the Folio for its build stamp as well")
    vocab = {}
    for sp in builds["specs"].values():
        for col in sp["items"]:
            for e in col:
                vocab[str(e["id"])] = e
    from_live = {k: e for k, e in vocab.items() if (live_items.get(k) or {}).get("n")}
    from_report = {k: e for k, e in vocab.items() if k not in from_live}
    check(len(from_live) >= 8 and all(e["n"] == live_items[k]["n"] and e.get("ic") == live_icons.get(k)
                                      for k, e in from_live.items()),
          f"run 1: an item the live cache names keeps live's name and icon ({len(from_live)} such items)")
    check(renamed in from_live and from_live[renamed]["n"] != "A Name Only The Report Gives",
          f"run 1: also where the report calls it something else ({renamed}: {from_live.get(renamed, {}).get('n')!r})")
    check(len(from_report) >= 40 and all(e["n"] == facts["items"][k][0] and e.get("ic") == facts["items"][k][2]
                                         for k, e in from_report.items())
          and "281838" in from_report and from_report["281838"]["n"] == "Shivarra's Unerring Vision"
          and from_report["281838"]["ic"] == "8030563",
          f"run 1: an item the live cache does not hold gets the report's own name and icon "
          f"({len(from_report)} such items)")
    check("999999" not in vocab, "run 1: the gear is the test realm's journal's: live's record of the same player is not read")
    ench = {str(e["id"]): e["n"] for sp in builds["specs"].values() for col in sp.get("ench") or [] for e in col}
    new_e = str(facts["new_enchant"])
    check(ench.get(new_e) == "Titan's Resonance" and new_e not in live_enchs
          and all(n == live_enchs[k] for k, n in ench.items() if k in live_enchs) and len(ench) >= 10,
          f"run 1: an enchant live names keeps live's name, one it does not gets the report's, cleaned as live's "
          f"are ({new_e}: {ench.get(new_e)!r}; {len(ench)} enchants)")
    check(not any("sel" in b or "imp" in b for sp in builds["specs"].values() for b in sp["builds"])
          and not any("game" in sp for sp in builds["specs"].values())
          and hl.get("builds.import_strings") == "0" and (tp / "data" / "trait_geometry.json").is_file(),
          "run 1: no build carries a tree or an import string, although live's trait geometry is in the tree")
    for f, shape in (("names_items.json", dict), ("names_enchants.json", str), ("names_icons.json", str)):
        mine, theirs = json.loads((P / "data" / f).read_text()), json.loads((tp / "data" / f).read_text())
        check(all(mine.get(k) == v for k, v in theirs.items()) and len(mine) > len(theirs)
              and all(isinstance(v, shape) for v in mine.values()),
              f"run 1: data/processed/ptr/data/{f} is live's file, entry for entry, and {len(mine) - len(theirs)} more "
              f"in the same shape")
    check(all((P / "data" / f).read_bytes() == (tp / "data" / f).read_bytes()
              for f in LIVE_DATA[3:9]) and not (P / "data" / "trait_geometry.json").exists(),
          "run 1: the crafted list, the embellishment files and the rune table are copies of live's; the geometry is not copied")
    site1 = tree(site)

    # ---- 2: again --------------------------------------------------------------------------------------------
    caches1 = tree(P / "data", skip=P / "data" / "processed")
    r2 = build()
    payload2 = gz_json(site / payload_name)
    for doc in (payload, payload2):
        doc["built"] = doc["retention"]["now"] = doc["retention"]["lag_h"] = None
    folio2 = gz_json(site / "folio.json.gz")
    folio["built"] = folio2["built"] = None
    check(r2.returncode == 0 and tree(tp, skip=P) == before and sorted(p.name for p in site.iterdir()) == names
          and not leftovers() and payload2 == payload and gz_json(site / "builds.json.gz") == builds
          and gz_json(site / "stats.json.gz") == stats and folio2 == folio
          and tree(P / "data", skip=P / "data" / "processed") == caches1,
          "run 2: a second run gives the same site (but for the build stamps) and the same name caches, leaves "
          "nothing beside them and moves nothing outside the root")

    # ---- 3: a path the wrapper has not been told about ----------------------------------------------------
    r3 = build(NEW_PATH)
    h3 = (site / "build_health.txt").read_text()
    check(r3.returncode == 0 and "::warning::test realm: the builder has paths build_ptr.py does not know "
          "(build_site_data.SOMETHING_NEW)" in r3.stdout and "ptr.paths_unknown=build_site_data.SOMETHING_NEW\n" in h3
          and tree(tp, skip=P) == before,
          "run 3: a path added to the builder is moved under the root with the rest and named in a warning and in "
          "the health file")
    check("\n::warning::test realm: something the builder says of the site\n" in r3.stdout
          and not any(ln.startswith("::error::") for ln in r3.stdout.splitlines()) and (site / "folio.json.gz").is_file(),
          "run 3: an error annotation the builder prints reaches the log as a warning that says test realm")
    u = subprocess.run([sys.executable, "-B", "-c", UNIT], cwd=tp, capture_output=True, text=True, timeout=120, env=env)
    got = json.loads(u.stdout) if u.returncode == 0 else {"crash": u.stderr[-800:]}
    new = "/r/repo/data/processed/ptr"
    check(got.get("moved") == ["fake.A", "fake.DIRS", "fake.MAP", "fake.PAIR", "fake.ROOT", "fake.TEXT"]
          and got["ROOT"] == new and got["A"] == new + "/data/x.json" and got["DIRS"] == [new + "/site", new + "/docs"]
          and got["PAIR"] == [new + "/a", "/elsewhere/b"] and got["MAP"] == {"k": new + "/data/y.json", "n": "3"}
          and got["INSIDE"] == new + "/data/z.json" and got["OUTSIDE"] == "/usr/share"
          and got["TEXT"] == new + "/data/t.txt" and got["WORD"] == "/r/repository",
          f"the move: a path, a list, a tuple, a dict and a text path under the repository go under the root; one "
          f"already there, one elsewhere and a word that only begins like the root stay ({got if 'crash' in got else 'as expected'})")
    check(got.get("tagged") == "::warning::test realm: x\nplain\n::warning::test realm: y\nrest"
          and got.get("icons") == ["8030563", "inv_helm_plate_d_01", None, None, None]
          and got.get("modules", [])[:1] == ["build_site_data"] and "project_tuning" in got.get("modules", [])
          and "ptr_source" not in got.get("modules", []),
          "an annotation of the builder is passed on as a warning that says test realm; an icon name is taken only "
          "in the alphabet of a file name; the modules moved are the builder and what it imports")

    # ---- 4 to 7: builds that cannot be made -----------------------------------------------------------------
    build()                                 # a clean site again, after run 3's health line
    site_ok = tree(site)
    r4 = build(RAISE)
    check(r4.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "::warning::test realm: its site files were not rebuilt (ValueError: a corrupt record)" in r4.stdout
          and tree(tp, skip=P) == before,
          f"run 4: the builder raising half way: exit 0, one warning with the reason, the previous site byte for "
          f"byte, no half-built directory (exit {r4.returncode}, left {leftovers()})")
    r4b = build(WRONG_N)
    check(r4b.returncode == 0 and tree(site) == site_ok and not leftovers()
          and f"its site files were not rebuilt (RuntimeError: stats.json.gz is for 1 rows, the payload has {N})"
          in r4b.stdout,
          f"run 4: a sidecar written for another row count than the payload's is not published: exit 0, the reason, "
          f"the previous site (exit {r4b.returncode})")
    bad = df.drop(columns=["medal"])
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        bad.to_csv(fh, index=False)
    r5 = build()
    check(r5.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "its site files were not rebuilt (RuntimeError: the export lacks the column medal)" in r5.stdout,
          f"run 5: an export without the medal column is refused by name: exit 0, the previous site stays (exit {r5.returncode})")
    csv_path.write_bytes(csv_bytes[: len(csv_bytes) // 2])
    r6 = build()
    check(r6.returncode == 0 and tree(site) == site_ok and not leftovers()
          and "::warning::test realm: its site files were not rebuilt (" in r6.stdout,
          f"run 6: a torn export: exit 0, a warning, the previous site stays (exit {r6.returncode})")
    os.replace(site, P / "site.old")        # a run killed between the two renames of its swap
    (P / "site.tmp").mkdir()
    (P / "site.tmp" / "data.json").write_text("{half a payload")
    r7 = build()                            # the export is still torn: nothing can be built
    check(r7.returncode == 0 and tree(site) == site_ok and not leftovers(),
          f"run 7: a swap left half done is undone before anything else: the last whole site is back (left {leftovers()})")

    # ---- 8: blank cells ------------------------------------------------------------------------------------
    holes = df.copy()
    order = holes.groupby(["report_code", "fight_id"], sort=False).ngroup()
    first = [int(holes.index[order == g][0]) for g in range(5)]              # one row in each of five runs
    for i, col in zip(first, ("key_level", "deaths", "dps", "fight_id", "report_code")):
        holes[col] = holes[col].astype(object)
        holes.loc[i, col] = None
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        holes.to_csv(fh, index=False)
    r8 = build()
    p8 = gz_json(site / payload_name)
    h8 = dict(ln.split("=", 1) for ln in (site / "build_health.txt").read_text().splitlines()
              if "=" in ln and not ln.startswith("["))
    keep = [i for i in range(len(df)) if i not in first]
    check(r8.returncode == 0 and len(p8["rows"]["dps"]) == len(df) - 5
          and p8["rows"]["key"] == df["key_level"].iloc[keep].tolist()
          and p8["rows"]["dps"] == df["dps"].iloc[keep].round(0).astype(int).tolist() and min(p8["rows"]["run"]) == 0,
          f"run 8: five rows with a blank key level, deaths, DPS, fight id or report code are left out and the other "
          f"{len(df) - 5:,} are published as they are (exit {r8.returncode}, {len(p8['rows']['dps']):,} rows)")
    check(h8.get("ptr.csv.rows_dropped") == "5" and h8.get("ptr.csv.rows") == str(len(df))
          and h8.get("ptr.csv.rows_dropped_by") == "key_level:1|deaths:1|dps:1|fight_id:1|report_code:1"
          and h8.get("ptr.csv.runs_short") == "3" and "::warning::test realm: 5 of " in r8.stdout
          and json.loads((site / "meta.json").read_text())["rows"] == len(df) - 5,
          f"run 8: and counted: in the health file by column, in a warning, and in meta.json "
          f"({h8.get('ptr.csv.rows_dropped')} dropped: {h8.get('ptr.csv.rows_dropped_by')}; "
          f"{h8.get('ptr.csv.runs_short')} runs known to be left short: a row without a fight id or a report "
          f"code names no run)")

    # ---- 9 and 10: nothing to build ---------------------------------------------------------------------------
    with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as fh:
        df.iloc[0:0].to_csv(fh, index=False)
    r9 = build()
    m9 = json.loads((site / "meta.json").read_text()) if (site / "meta.json").is_file() else {}
    check(r9.returncode == 0 and sorted(p.name for p in site.iterdir()) == ["build_health.txt", "meta.json"]
          and m9.get("rows") == 0 and m9.get("source") == "ptr" and m9.get("label") == LABEL and not leftovers()
          and "rows=0\n" in (site / "build_health.txt").read_text()
          and "fetch.runs.distinct=" in (site / "build_health.txt").read_text(),
          f"run 9: an export without a row: meta.json says rows 0, the health file says why and carries the "
          f"collector's lines, and no payload is left to be read ({sorted(p.name for p in site.iterdir())}, {m9})")
    csv_path.unlink()
    shutil.rmtree(site)
    r10 = build()
    m10 = json.loads((site / "meta.json").read_text()) if (site / "meta.json").is_file() else {}
    check(r10.returncode == 0 and m10.get("rows") == 0 and "ptr.empty=no export yet" in (site / "build_health.txt").read_text(),
          f"run 10: no export yet: meta.json with rows 0 ({m10})")

    # ---- 11: live without its rune table ------------------------------------------------------------------
    csv_path.write_bytes(csv_bytes)
    runes = (tp / "data" / "folio_runes.json").read_bytes()
    (tp / "data" / "folio_runes.json").unlink()
    r11 = build()
    check(r11.returncode == 0 and not (site / "folio.json.gz").exists() and (site / "builds.json.gz").is_file()
          and not (P / "data" / "folio_runes.json").exists()
          and "\n::warning::test realm: data/folio_runes.json is missing or malformed; the site is published "
              "without the Omnium Folio\n" in r11.stdout,
          f"run 11: live without its rune table: the copy under the root goes too, the site is built without the "
          f"Folio, and the builder's own warning says whose site it is (exit {r11.returncode})")
    (tp / "data" / "folio_runes.json").write_bytes(runes)

    # ---- 12: the switch off -------------------------------------------------------------------------------
    had = (site / "meta.json").is_file() and json.loads((site / "meta.json").read_text())["rows"] == N
    (tp / "data" / "ptr.json").write_text(json.dumps({**SWITCH, "enabled": False}, indent=1))
    off_before = tree(tp, skip=site)
    r12 = build()
    check(had and r12.returncode == 0 and not site.exists() and not leftovers() and tree(tp, skip=site) == off_before
          and "::warning::" not in r12.stdout,
          f"run 12: with the switch off the site directory is removed and nothing else is touched, in the root or "
          f"outside it (exit {r12.returncode}, site there: {site.exists()})")
    final = tree(tp, skip=P)
    final.pop("data/ptr.json", None)
    start = dict(before)
    start.pop("data/ptr.json", None)
    check(final == start, "after all twelve cases every file outside data/processed/ptr is what it was")

print("\nPASS" if not fails else f"\nFAILED ({fails} failures)")
sys.exit(1 if fails else 0)
