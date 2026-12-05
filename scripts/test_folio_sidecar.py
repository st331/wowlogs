"""The Omnium Folio from the gear journal to the page: the rune table, the builder's sidecar, the page's decoder.

  * data/folio_runes.json and scripts/folio.py agree: every id the table reads is asked for, every id asked for
    is read by some rune, and every rune's icon is in site/icons;
  * folio_row turns a journal record into one code per node: known only when the events came back whole, a cut
    page is not known, the table's damage is separate from the events, two runes of one node keep the one with
    more events and are counted;
  * the journal pass keeps the last record that HAS a Folio: a later copy without the key erases nothing, and
    the sample prefilter changes nothing for sampled runs;
  * folio_sidecar is row-aligned with the frame in any order, ships nothing when no row has a record or the
    table is unreadable, and says what it did on the health channel; a record made by an older form of the
    request than a rune of the table is not known; one corrupt number costs one row;
  * the page's decoder (lifted out of site/index.html, run under node) reads back exactly what the builder
    wrote, and refuses a document whose n is not the payload's or whose columns are short.
"""
import base64
import contextlib
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_site_data as bsd                  # noqa: E402
import folio                                   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = 0


def check(cond, msg):
    global fails
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


def quiet(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = fn(*a, **kw)
    return out, buf.getvalue()


# --- 1. the rune table against the request ---------------------------------------------------
nodes = bsd.load_folio_runes()
doc = json.loads((ROOT / "data" / "folio_runes.json").read_text())
check(len(nodes) == 5 and [n["key"] for n in nodes] == ["core", "def", "stat", "amp", "mass"],
      "the rune table loads: five nodes in tree order")
read = {p: {i for nd in nodes for r in nd["runes"] for i in r["seen"].get(p, [])} for p in "adhc"}
asked = {"a": set(folio.AURAS), "d": set(folio.DAMAGE), "h": set(folio.HEALS), "c": set(folio.CURSES)}
check(read == asked, f"every id the table reads is asked for and every id asked for is read ({ {p: sorted(read[p] ^ asked[p]) for p in 'adhc'} })")
ids = [i for nd in nodes for r in nd["runes"] for v in r["seen"].values() for i in v]
check(len(ids) == len(set(ids)), "no id means two runes")
check({r["seen"]["a"][0] for r in nodes[2]["runes"]} == set(folio.STAT_AURAS) and len(nodes[2]["runes"]) == 4,
      "the stat node's four runes are the four stat auras")
missing = [r["icon"] for nd in nodes for r in nd["runes"] if not (ROOT / "site" / "icons" / (r["icon"] + ".jpg")).exists()]
check(not missing, f"every rune's icon is in site/icons ({missing})")
check(all(len(nd["name"]) <= 24 and len(nd["rest"]) <= 36 and all(len(r["name"]) <= 24 for r in nd["runes"]) for nd in nodes),
      "names are short enough for the page's table (the residual's wording has no icon beside it and may run to 36)")
check(doc["tree"] == 1186 and len({r["spell"] for nd in nodes for r in nd["runes"]}) == 11,
      "tree 1186; eleven runes, each with its own trait spell for the wowhead link")
with tempfile.TemporaryDirectory() as tmp:
    bad = pathlib.Path(tmp) / "r.json"
    for label, text in (("missing", None), ("not json", "{"), ("no nodes", "{}"),
                        ("a key named fl", json.dumps({"nodes": [dict(nodes[0], key="fl")]})),
                        ("a duplicate key", json.dumps({"nodes": [nodes[0], nodes[0]]})),
                        ("a part that is not a/d/h/c", json.dumps({"nodes": [dict(nodes[0], runes=[dict(nodes[0]["runes"][0], seen={"z": [1]})])]}))):
        if text is None:
            bad.unlink(missing_ok=True)
        else:
            bad.write_text(text)
        check(bsd.load_folio_runes(bad) == [], f"load_folio_runes: {label} -> no table")

# the table itself, once, as a literal: which logged id means which rune (the four stat auras' names are the logs' own:
# 1287772 "Rune of Critical Power", 1287774 "Rune of Burning Haste", 1287771 "Rune of Masterful Cunning", 1287770 "Rune of
# the Versatile Warrior"). A swap of two names, or an id moved to another rune, fails here and nowhere else.
PINNED = [
    ("core", "Core", "none seen", False, [
        ("Unleashed Fire", 1279599, "inv_summerfest_firespirit", {"d": [1286970], "h": [1263002]}),
        ("Void-Touched Orbs", 1279596, "inv_12_dh_void_ability_soulfragments", {"d": [1286716], "h": [1286721], "a": [1287425]})]),
    ("def", "Defensive", "none seen", False, [
        ("Self-Mending", 1279603, "spell_shadow_felmending", {"h": [1287908]}),
        ("Void-Tainted Shell", 1279604, "ability_rhyolith_magmaflow_wave", {"a": [1287955]}),
        ("Lynxlike Reflexes", 1279605, "inv_babyarathilynx_gold", {"a": [1287978]})]),
    ("stat", "Stat", "none seen", False, [
        ("Critical Power", 1279609, "spell_mage_overpowered", {"a": [1287772]}),
        ("Burning Haste", 1279610, "spell_fire_burningspeed", {"a": [1287774]}),
        ("Masterful Cunning", 1279612, "ability_hunter_fervor", {"a": [1287771]}),
        ("Versatile Warrior", 1279613, "ability_warrior_stalwartprotector", {"a": [1287770]})]),
    ("amp", "Amplifier", "Overload, Residual Energy or none", True, [
        ("Echoes", 1279616, "spell_rogue_shadow_reflection", {"d": [1303048], "c": [1289063], "h": [1303071]})]),
    ("mass", "Critical Mass", "none seen", False, [
        ("Critical Mass", 1324904, "inv_12_dualityphoenix_lightvoid_explosion", {"d": [1325140, 1325431], "h": [1325540, 1325432]})]),
]
check([(nd["key"], nd["name"], nd["rest"], bool(nd.get("rest_leads")), [(r["name"], r["spell"], r["icon"], r["seen"]) for r in nd["runes"]])
       for nd in nodes] == PINNED, "the rune table: every node's name and residual, every rune's name, trait spell, icon and ids, as pinned")

# --- 2. one record -> one row ---------------------------------------------------------------------
FIRE = {"a": {"1287772": 60, "1287955": 25}, "d": {"1286970": [70, 400000, 0], "1325140": [200, 5000000, 9]}, "t": 6000000}
ORBS = {"a": {"1287425": 140, "1287770": 66}, "d": {"1286716": [150, 800000, 0]}, "h": {"1287908": [12, 90000]}, "t": 1200000}
HEALER = {"a": {"1287771": 50, "1287978": 9}, "d": {}, "h": {"1263002": [80, 700000]}, "t": 0}
ECHO = {"a": {"1287774": 3}, "d": {"1286970": [5, 1, 0], "1303048": [2, 9, 0]}, "c": {"1289063": 4}, "t": 10}
check(bsd.folio_row(dict(FIRE, v=1), nodes) == bsd.folio_row(FIRE, nodes), "row: the record's version key changes nothing")
check(bsd.folio_row(FIRE, nodes) == (3, [1, 2, 1, 0, 1], 6000000, 0), "row: Unleashed Fire, Shell, Critical Power, no Echoes, Critical Mass")
check(bsd.folio_row(ORBS, nodes) == (3, [2, 1, 4, 0, 0], 1200000, 0), "row: Orbs by aura and damage, Versatile Warrior, Self-Mending by its heal")
check(bsd.folio_row(HEALER, nodes) == (3, [1, 3, 3, 0, 0], 0, 0), "row: a healer's core rune by its heal alone; a table total of 0 is known")
check(bsd.folio_row(ECHO, nodes) == (3, [1, 0, 2, 1, 0], 10, 0), "row: Echoes by damage and curse; no defensive rune seen is code 0")
check(bsd.folio_row({"a": {}, "d": {}, "t": 0}, nodes) == (3, [0, 0, 0, 0, 0], 0, 0), "row: asked and saw nothing is known, every node 0")
for label, rec, want in (("the Orbs' heal alone", {"a": {}, "d": {}, "h": {"1286721": [3, 9]}}, [2, 0, 0, 0, 0]),
                         ("Critical Mass by the damage of its Orbs form", {"a": {}, "d": {"1325431": [4, 9, 0]}}, [0, 0, 0, 0, 1]),
                         ("Critical Mass by the heal of its Fire form", {"a": {}, "d": {}, "h": {"1325540": [4, 9]}}, [0, 0, 0, 0, 1]),
                         ("Critical Mass by the heal of its Orbs form", {"a": {}, "d": {}, "h": {"1325432": [4, 9]}}, [0, 0, 0, 0, 1]),
                         ("Echoes by its heal alone", {"a": {}, "d": {}, "h": {"1303071": [2, 9]}}, [0, 0, 0, 1, 0]),
                         ("Echoes by its curse alone", {"a": {}, "d": {}, "c": {"1289063": 2}}, [0, 0, 0, 1, 0]),
                         ("Lynxlike Reflexes", {"a": {"1287978": 1}, "d": {}}, [0, 3, 0, 0, 0]),
                         ("Masterful Cunning", {"a": {"1287771": 1}, "d": {}}, [0, 0, 3, 0, 0]),
                         ("Burning Haste", {"a": {"1287774": 1}, "d": {}}, [0, 0, 2, 0, 0])):
    check(bsd.folio_row(rec, nodes)[1] == want, f"row: {label} -> {want}")
asked_ids = {str(i) for i in folio.AURAS + folio.DAMAGE + folio.HEALS + folio.CURSES}
check(all(any(bsd.folio_row({"a": {i: 1}, "d": {i: [1, 1, 0]}, "h": {i: [1, 1]}, "c": {i: 1}}, nodes)[1]) for i in asked_ids),
      f"row: every one of the {len(asked_ids)} ids the request asks for lights a rune")
check(bsd.folio_row({"t": 77}, nodes) == (2, [0, 0, 0, 0, 0], 77, 0), "row: the table alone -> damage known, runes not")
check(bsd.folio_row(dict(FIRE, x=1), nodes) == (6, [0, 0, 0, 0, 0], 6000000, 0), "row: a cut page is NOT known and carries no codes; its table still counts")
check(bsd.folio_row({k: v for k, v in FIRE.items() if k != "t"}, nodes) == (1, [1, 2, 1, 0, 1], None, 0), "row: events without the table -> runes known, damage not")
two = {"a": {"1287772": 60, "1287774": 61, "1287955": 2}, "d": {"1286970": [70, 1, 0], "1286716": [3, 1, 0]}, "h": {"1287908": [9, 1]}}
check(bsd.folio_row(two, nodes) == (1, [1, 1, 2, 0, 0], None, 3), "row: two runes of a node -> the one with more events, counted as a conflict per node")
for label, rec in (("a is a list", {"a": [], "d": {}}), ("d missing", {"a": {}}), ("empty", {}),
                   ("junk counts", {"a": {"1287772": "x", "1287771": None, "1287770": True, "1287774": -4}, "d": {"1286970": [], "1286716": "y"}})):
    f, codes, t, c = bsd.folio_row(rec, nodes)
    check(codes == [0] * 5 and c == 0 and (f & 1) == int(label == "junk counts"), f"row: {label} -> no code, no crash")
check(bsd.folio_row({"a": {}, "d": {}, "t": -5}, nodes)[0] == 1 and bsd.folio_row({"a": {}, "d": {}, "t": True}, nodes)[2] is None,
      "row: a negative or boolean total is not a total")

# --- 3. the journal pass ---------------------------------------------------------------------------
def gear_line(code, fid, ch, fo=None, sv="Srv", **kw):
    rec = {"report_code": code, "fight_id": fid, "character": ch, "server": sv, "class": "Mage", "spec": "Arcane",
           "actor": 1, "gear": None, "talents": None, "flask": None, **kw}
    if fo is not None:
        rec["folio"] = fo
    return json.dumps(rec, ensure_ascii=False) + "\n"


saved_j, saved_e = bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = tp / "gear.jsonl", tp / "absent.gz"
    bsd.GEAR_JOURNAL.write_text(
        gear_line("AAA", 1, "Fire", FIRE) + gear_line("AAA", 1, "Orbs", ORBS) + gear_line("AAA", 1, "Bare")
        + gear_line("BBB", 2, "Again", HEALER) + gear_line("BBB", 2, "Again")           # a later copy without the key
        + gear_line("CCC", 3, "Twice", FIRE) + gear_line("CCC", 3, "Twice", ECHO)        # a later copy with it wins
        + gear_line("DDD", 4, "NoSrv", ORBS, sv=None) + gear_line("EEE", 5, "Bad", "not a dict")
        + '{"report_code": "FFF", "fight_id": 6, "character": "Torn", "folio": {"a"')    # a torn last line
    try:
        g, _ = quiet(bsd.gear_journal_pass, None)
        K = bsd._gear_key
        check(g.folio == {K("AAA", 1, "Fire", "Srv"): FIRE, K("AAA", 1, "Orbs", "Srv"): ORBS, K("BBB", 2, "Again", "Srv"): HEALER,
                          K("CCC", 3, "Twice", "Srv"): ECHO, K("DDD", 4, "NoSrv", None): ORBS},
              "journal pass: the last copy that HAS a Folio; a copy without it erases nothing; a null server joins; junk and a torn line are skipped")
        check(g.meta == {} and g.stats == {}, "journal pass: a record with only a Folio lands in no other dict")
        bsd.GEAR_JOURNAL.write_text(
            gear_line("WWW", 1, "Whole", FIRE) + gear_line("WWW", 1, "Whole", {"v": 1, "t": 5})          # then the table alone
            + gear_line("WWW", 1, "Whole2", FIRE) + gear_line("WWW", 1, "Whole2", dict(ORBS, x=1))        # then a cut page
            + gear_line("WWW", 1, "Whole3", FIRE) + gear_line("WWW", 1, "Whole3", ORBS)                   # then another whole one
            + gear_line("WWW", 1, "Less", {"v": 1, "t": 5}) + gear_line("WWW", 1, "Less", dict(ORBS, x=1))  # two lesser ones
            + gear_line("WWW", 1, "Up", {"v": 1, "t": 5}) + gear_line("WWW", 1, "Up", ECHO))               # a lesser one, then a whole one
        g3, _ = quiet(bsd.gear_journal_pass, None)
        W3 = lambda ch: g3.folio[K("WWW", 1, ch, "Srv")]      # noqa: E731
        check(W3("Whole") == FIRE and W3("Whole2") == FIRE and W3("Whole3") == ORBS and W3("Less") == dict(ORBS, x=1) and W3("Up") == ECHO,
              "journal pass: a later copy that knows less does not displace a whole one; a later whole one, or a later lesser one over a lesser one, does")
        bsd.GEAR_JOURNAL.write_text(
            gear_line("AAA", 1, "Fire", FIRE) + gear_line("AAA", 1, "Orbs", ORBS) + gear_line("AAA", 1, "Bare")
            + gear_line("BBB", 2, "Again", HEALER) + gear_line("DDD", 4, "NoSrv", ORBS, sv=None) + gear_line("CCC", 3, "Twice", ECHO))
        g, _ = quiet(bsd.gear_journal_pass, None)
        g2, _ = quiet(bsd.gear_journal_pass, {"AAA", "DDD"})
        check(g2.folio == {k: v for k, v in g.folio.items() if k[0] in ("AAA", "DDD")} and len(g2.folio) == 3 and g2.prefiltered == 2,
              "journal pass: with the sample prefilter, exactly the sampled runs' records")
    finally:
        bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = saved_j, saved_e

# --- 4. the sidecar ---------------------------------------------------------------------------------
rows = [("AAA", 1, "Fire", "Srv", 1_000_000_000.0), ("AAA", 1, "Orbs", "Srv", 600_000_000.0), ("AAA", 1, "Bare", "Srv", 5.0),
        ("BBB", 2, "Again", "Srv", 0.0), ("CCC", 3, "Twice", "Srv", 100.0), ("DDD", 4, "NoSrv", float("nan"), 2_400_000.0),
        ("GGG", 7, "Cut", "Srv", 50_000_000.0), ("HHH", 8, "Tiny", "Srv", 1.0)]
journal = {bsd._gear_key("AAA", 1, "Fire", "Srv"): FIRE, bsd._gear_key("AAA", 1, "Orbs", "Srv"): ORBS,
           bsd._gear_key("BBB", 2, "Again", "Srv"): HEALER, bsd._gear_key("CCC", 3, "Twice", "Srv"): ECHO,
           bsd._gear_key("DDD", 4, "NoSrv", None): ORBS, bsd._gear_key("GGG", 7, "Cut", "Srv"): dict(FIRE, x=1),
           bsd._gear_key("HHH", 8, "Tiny", "Srv"): dict(two, t=9_999_999, b={"777": 1}, a=dict(two["a"], **{"424242": 5}))}
EXPECT = {"Fire": (3, [1, 2, 1, 0, 1], 60), "Orbs": (3, [2, 1, 4, 0, 0], 20), "Bare": (0, [0] * 5, 65535),
          "Again": (1, [1, 3, 3, 0, 0], 65535),            # no damage done: the share cannot be said, the bit is off
          "Twice": (3, [1, 0, 2, 1, 0], 1000), "NoSrv": (3, [2, 1, 4, 0, 0], 5000),
          "Cut": (6, [0] * 5, 1200), "Tiny": (3, [1, 1, 2, 0, 0], 65534)}   # a share past the scale is clamped below "unknown"


def frame(order):
    # started_at and region are what the sidecar's `window` header is computed from
    return pd.DataFrame([dict(zip(("report_code", "fight_id", "character", "server", "damage_done"), rows[i]),
                              started_at=1_796_400_000_000 + 1000 * i, region="EU") for i in order])


def decode(doc_s):
    d = json.loads(doc_s)
    col = lambda k, t=np.uint8: np.frombuffer(base64.b64decode(d["cols"][k]), dtype=t)   # noqa: E731
    return d, col("fl"), [col(nd["k"]) for nd in d["nodes"]], col("bp", "<u2")


for label, order in (("payload order", list(range(8))), ("reversed", list(range(7, -1, -1))), ("shuffled", [3, 7, 0, 5, 2, 6, 1, 4])):
    bsd._HEALTH.clear()
    df = frame(order)
    out, _ = quiet(bsd.folio_sidecar, df, journal, "t", nodes)
    d, fl, cols, bp = decode(out)
    got = {df["character"][i]: (int(fl[i]), [int(c[i]) for c in cols], int(bp[i])) for i in range(len(df))}
    check(d["n"] == 8 and d["v"] == 1 and got == EXPECT and all(len(c) == 8 for c in cols) and len(bp) == 8,
          f"sidecar ({label}): each row carries its own record's flags, codes and damage share" + ("" if got == EXPECT else f" {got}"))
h = "\n".join(bsd._HEALTH)
check("folio.rows=8" in h and "folio.rows_with_record=7" in h and "folio.rows_known=6" in h and "folio.rows_damage_known=6" in h
      and "folio.rows_cut=1" in h and "folio.conflicts=3" in h and "folio.unmapped_ids=1 (424242x1)" in h
      and "folio.core=Unleashed_Fire:4 Void-Touched_Orbs:2 none_seen:0" in h and "folio.amp=Echoes:1 Overload,_Residual_Energy_or_none:5" in h,
      "sidecar: the health lines count records, known rows, cut pages, conflicts and ids the table does not name")
check([n["k"] for n in d["nodes"]] == ["core", "def", "stat", "amp", "mass"] and d["nodes"][0]["r"][0] == {"s": 1279599, "n": "Unleashed Fire", "ic": "inv_summerfest_firespirit"}
      and d["nodes"][3]["rest"] == "Overload, Residual Energy or none" and set(d["cols"]) == {"fl", "core", "stat", "def", "amp", "mass", "bp"},
      "sidecar: the header names each node's runes (spell, name, icon) and the rest; one column per node, flags and share")
check(d["nodes"][3].get("rl") == 1 and all("rl" not in n for i, n in enumerate(d["nodes"]) if i != 3) and "built" not in d,
      "sidecar: only the amplifier's residual is marked as a choice of its own; no build stamp unless one is given")
dB = json.loads(quiet(bsd.folio_sidecar, frame(range(8)), journal, "t", nodes, "2026-12-05 16:41 UTC")[0])
check(dB.get("built") == "2026-12-05 16:41 UTC" and list(dB)[:3] == ["v", "n", "built"],
      "sidecar: the payload's build stamp rides in the header")
bad_flag = json.loads(json.dumps(doc))
bad_flag["nodes"][3]["rest_leads"] = "yes"
with tempfile.TemporaryDirectory() as _td:
    _p = pathlib.Path(_td) / "r.json"
    _p.write_text(json.dumps(bad_flag))
    check(bsd.load_folio_runes(_p) == [], "rune table: a rest_leads that is not true or false refuses the table")
check("folio.nodes_unseen=none" in h, "sidecar: every node of the fixture has been seen, and health says none is held back")
# a node whose runes no known row shows still ships, at zero, and health names it
bsd._HEALTH.clear()
no_echo = {k: v for k, v in journal.items() if v is not ECHO}
d4, fl4, cols4, bp4 = decode(quiet(bsd.folio_sidecar, frame(range(8)), no_echo, "t", nodes)[0])
check([n["k"] for n in d4["nodes"]] == ["core", "def", "stat", "amp", "mass"] and not cols4[3].any()
      and any(x == "folio.nodes_unseen=amp" for x in bsd._HEALTH) and any(x.startswith("folio.amp=Echoes:0 ") for x in bsd._HEALTH),
      "sidecar: a node no known row has shown ships at zero and is named in health")
only_cut = {bsd._gear_key("GGG", 7, "Cut", "Srv"): dict(FIRE, x=1)}
d5, fl5, cols5, bp5 = decode(quiet(bsd.folio_sidecar, frame(range(8)), only_cut, "t", nodes)[0])
check(len(d5["nodes"]) == 5 and not any(int(f) & 1 for f in fl5) and int(bp5[list(frame(range(8))["character"]).index("Cut")]) == 1200,
      "sidecar: with no known row at all the document still carries every node (the page reads it) and the damage shares")
# a rune added to the table later: a record made by an older form of the request never asked for it
later = json.loads(json.dumps(nodes))
later[2]["runes"].append({"spell": 1, "name": "A Fifth Stat Rune", "icon": "x", "seen": {"a": [999001]}, "since": 2})
check(bsd.folio_row(dict(FIRE, v=1), later)[0] & 1 == 0 and bsd.folio_row(FIRE, later)[0] & 1 == 0
      and bsd.folio_row(dict(FIRE, v=1), later)[2] == 6000000,
      "row: a record older than a rune of the table is not known (it was never asked for that rune); its damage still counts")
check(bsd.folio_row(dict(FIRE, v=2), later) == (3, [1, 2, 1, 0, 1], 6000000, 0)
      and bsd.folio_row(dict(FIRE, v=2, a={"999001": 9}), later)[1][2] == 5,
      "row: a record of the newer form is known, and shows the new rune")
with tempfile.TemporaryDirectory() as tmp:
    f2 = pathlib.Path(tmp) / "r.json"
    f2.write_text(json.dumps({"nodes": later}))
    check(len(bsd.load_folio_runes(f2)) == 5, "load_folio_runes: a rune may say since which request version it is asked")
    bad_since = json.loads(json.dumps(later))
    bad_since[2]["runes"][-1]["since"] = "2"
    f2.write_text(json.dumps({"nodes": bad_since}))
    seen_list = json.loads(json.dumps(nodes))
    seen_list[0]["runes"][0]["seen"] = [1286970]
    check(bsd.load_folio_runes(f2) == [], "load_folio_runes: a since that is no whole number -> no table")
    f2.write_text(json.dumps({"nodes": seen_list}))
    check(bsd.load_folio_runes(f2) == [], "load_folio_runes: a rune whose seen is a list -> no table, and no exception")
# one corrupt number costs one row, never the document
inf = float("inf")
for label, rec, want in (("an infinite total", dict(FIRE, t=inf), (1, [1, 2, 1, 0, 1], None, 0)),
                         ("an infinite count", dict(FIRE, a={"1287772": inf, "1287955": 25}), (3, [1, 2, 0, 0, 1], 6000000, 0)),
                         ("a not-a-number count", dict(FIRE, d={"1286970": [float("nan"), 1, 0]}), (3, [0, 2, 1, 0, 0], 6000000, 0))):
    try:
        got = bsd.folio_row(rec, nodes)
    except Exception as e:      # noqa: BLE001
        got = repr(e)
    check(got == want, f"row: {label} is no number: that part is not seen, nothing raises" + ("" if got == want else f" ({got})"))
nan_dmg = frame(range(8))
nan_dmg.loc[0, "damage_done"] = inf
d6, fl6, _c6, bp6 = decode(quiet(bsd.folio_sidecar, nan_dmg, journal, "t", nodes)[0])
check(int(bp6[0]) == 65535 and not int(fl6[0]) & 2 and int(fl6[0]) & 1, "sidecar: a row whose own damage is not finite has no share and keeps its runes")
bsd._HEALTH.clear()
none, _ = quiet(bsd.folio_sidecar, frame(range(8)), {}, "t", nodes)
check(none is None and any("OMITTED: no row in the payload has a Folio record" in x for x in bsd._HEALTH), "sidecar: no record at all -> nothing ships, and health says so")
bsd._HEALTH.clear()
none, _ = quiet(bsd.folio_sidecar, frame(range(8)), journal, "t", [])
check(none is None and any("folio_runes.json is missing or malformed" in x for x in bsd._HEALTH), "sidecar: an unreadable rune table -> nothing ships, and health says so")
only_t, _ = quiet(bsd.folio_sidecar, frame([2, 0]), {bsd._gear_key("AAA", 1, "Fire", "Srv"): {"t": 50_000_000}}, "t", nodes)
d2, fl2, cols2, bp2 = decode(only_t)
check(fl2.tolist() == [0, 2] and bp2.tolist() == [65535, 500] and all(c.tolist() == [0, 0] for c in cols2),
      "sidecar: a record with the table alone ships a share and no rune codes")
nodmg = frame(range(8)).drop(columns=["damage_done"])
d3, fl3, _c3, bp3 = decode(quiet(bsd.folio_sidecar, nodmg, journal, "t", nodes)[0])
check(set(bp3.tolist()) == {65535} and not any(int(f) & 2 for f in fl3), "sidecar: a frame without damage ships no share at all")

# --- 5. the page's decoder reads it back ---------------------------------------------------------------
PAGE = (ROOT / "site" / "index.html").read_text()


def extract_js(name):
    start = PAGE.index("function " + name + "(")
    depth, i = 0, PAGE.index("{", start)
    while True:
        depth += PAGE[i] == "{"
        depth -= PAGE[i] == "}"
        i += 1
        if depth == 0:
            return PAGE[start:i]


node_bin = shutil.which("node")
if "function decodeFolioSidecar(" not in PAGE:
    check(False, "the page has a decodeFolioSidecar")
elif not node_bin:
    print("SKIP the page's decoder, row model, slice and scope line: node is not installed (exit status 3 when nothing else failed)")
else:
    bsd._HEALTH.clear()
    df = frame([3, 7, 0, 5, 2, 6, 1, 4])
    out, _ = quiet(bsd.folio_sidecar, df, journal, "t", nodes)
    js = ("const A=process.argv, N=+A[A.length-2], D={built:A[A.length-1]||undefined}; let warned=[]; const console2={warn:m=>warned.push(String(m))};\n"
          + extract_js("decodeFolioSidecar").replace("console.warn", "console2.warn") + "\n"
          + "const j=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
          + "const C=decodeFolioSidecar(j);\n"
          + "if(!C){console.log(JSON.stringify({ok:false,warned}));}\n"
          + "else{const rows=[];for(let i=0;i<N;i++)rows.push([C.fl[i],C.nodes.map(nd=>nd.col[i]),C.bp[i]]);\n"
          + "console.log(JSON.stringify({ok:true,rows,names:C.nodes.map(nd=>nd.n),keys:C.nodes.map(nd=>nd.k),rl:C.nodes.map(nd=>nd.rl),warned,"
          + "rest:C.nodes.map(nd=>nd.rest),runes:C.nodes.map(nd=>nd.r.map(r=>[r.n,r.s,r.ic]))}));}\n")

    def run_js(doc_s, n, built=""):
        r = subprocess.run([node_bin, "-e", js, str(n), built], input=doc_s, capture_output=True, text=True, timeout=60)
        if r.returncode:
            return {"ok": False, "crash": r.stderr[-400:]}
        return json.loads(r.stdout)

    res = run_js(out, 8)
    want = [list(EXPECT[df["character"][i]]) for i in range(8)]
    check(res.get("ok") and res["rows"] == want and res["keys"] == ["core", "def", "stat", "amp", "mass"],
          "page decoder: every row's flags, codes and share exactly as the builder wrote them" + ("" if res.get("ok") else f" {res}"))
    check(res.get("ok") and res["rl"] == [0, 0, 0, 1, 0], "page decoder: the amplifier's residual, and only it, is a choice of its own")
    check(res.get("ok") and res["names"] == [n[1] for n in PINNED] and res["rest"] == [n[2] for n in PINNED]
          and res["runes"] == [[[r[0], r[1], r[2]] for r in n[4]] for n in PINNED],
          "page decoder: each node's name and residual wording, each rune's name, trait spell and icon, as the table has them")
    check(run_js(out, 9).get("ok") is False, "page decoder: a document whose n is not the payload's is refused")
    for label, nv in (("a string", "8"), ("a fraction past it", 8.5), ("wrapped past 2^32", 8 + 2 ** 32)):
        jn = json.loads(out)
        jn["n"] = nv
        check(run_js(json.dumps(jn), 8).get("ok") is False, f"page decoder: n as {label} is refused")
    stamped = json.loads(out)
    stamped["built"] = "2026-12-05 16:41 UTC"
    r_same = run_js(json.dumps(stamped), 8, "2026-12-05 16:41 UTC")
    r_other = run_js(json.dumps(stamped), 8, "2026-12-05 17:41 UTC")
    check(r_same.get("ok") and r_same["rows"] == want and r_other.get("ok") is False
          and any("built 2026-12-05 16:41 UTC" in w for w in r_other.get("warned", [])),
          "page decoder: a document of the payload's own build is taken; one of another build with the same row count is refused, with a warning")
    check(run_js(out, 8, "2026-12-05 17:41 UTC").get("ok") and run_js(json.dumps(stamped), 8).get("ok"),
          "page decoder: a document or a payload without a stamp is judged by its row count alone")
    short = json.loads(out)
    short["cols"]["stat"] = base64.b64encode(b"\x01\x02").decode()
    check(run_js(json.dumps(short), 8).get("ok") is False, "page decoder: a short column refuses the whole document")
    shortbp = json.loads(out)
    shortbp["cols"]["bp"] = base64.b64encode(b"\x01" * 15).decode()
    check(run_js(json.dumps(shortbp), 8).get("ok") is False, "page decoder: a short share column refuses the whole document")
    for label, mut in (("no cols", lambda j: j.pop("cols")), ("nodes not a list", lambda j: j.__setitem__("nodes", {})),
                       ("a node without runes", lambda j: j["nodes"][0].pop("r")), ("v from the future", lambda j: j.__setitem__("v", 2))):
        j = json.loads(out)
        mut(j)
        r = run_js(json.dumps(j), 8)
        check(r.get("ok") is False and "crash" not in r, f"page decoder: {label} -> refused, not thrown")

# --- 6. the page's row model, under node, against a reference ------------------------------------------
if node_bin and "function csFolioModel(" in PAGE:
    import random
    rnd = random.Random(11)
    NN = 400
    mnodes = [{"k": "core", "n": "Core", "rest": "none seen", "r": [{"s": 1, "n": "A", "ic": None}, {"s": 2, "n": "B", "ic": None}]},
              {"k": "stat", "n": "Stat", "rest": "none seen", "r": [{"s": 3 + i, "n": "S%d" % i, "ic": None} for i in range(4)]},
              {"k": "amp", "n": "Amplifier", "rest": "O, R or none", "rl": 1, "r": [{"s": 9, "n": "E", "ic": None}]},
              {"k": "tie", "n": "Tie", "rest": "none seen", "r": [{"s": 10, "n": "T1", "ic": None}, {"s": 11, "n": "T2", "ic": None}]},
              {"k": "dead", "n": "Dead", "rest": "none seen", "r": [{"s": 12, "n": "D1", "ic": None}, {"s": 13, "n": "D2", "ic": None}]},
              {"k": "few", "n": "Few", "rest": "none seen", "r": [{"s": 14, "n": "F1", "ic": None}]},
              {"k": "amp2", "n": "Amplifier 2", "rest": "O, R or none", "rl": 1, "r": [{"s": 15, "n": "E2", "ic": None}]},
              {"k": "amp3", "n": "Amplifier 3", "rest": "O, R or none", "rl": 1, "r": [{"s": 16, "n": "E3", "ic": None}]},
              {"k": "full", "n": "Full", "rest": "none seen", "r": [{"s": 17, "n": "U1", "ic": None}]}]
    colsm = [[rnd.choice([0, 1, 1, 1, 2]) for _ in range(NN)], [rnd.choice([0, 1, 2, 2, 3, 4, 9]) for _ in range(NN)],
             [1 if i % 9 == 0 else 0 for i in range(NN)], [1 + (i % 2) for i in range(NN)],
             [0] * NN, [1 if i % 9 == 0 else 0 for i in range(NN)], [0 if i % 9 == 0 else 1 for i in range(NN)], [0] * NN, [1] * NN]
    idx = sorted(rnd.sample(range(NN), 137))
    idx = idx[:136]                                    # an even count, and the tie column split exactly in half over it
    for pos, i in enumerate(idx):
        colsm[3][i] = 1 + (pos % 2)
    jsm = (extract_js("csFolioModel") + "\nconst inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
           "const nodes=inp.nodes.map((nd,i)=>Object.assign({},nd,{col:Uint8Array.from(inp.cols[i])}));\n"
           "console.log(JSON.stringify({m:csFolioModel(nodes,inp.idx).map(r=>({k:r.k,rune:r.rune,win:r.win?r.win.n:null,n:r.n,share:r.share,"
           "alts:r.alts.map(a=>[a.r?a.r.n:null,a.n,a.share])})), z:csFolioModel(nodes,[]).map(r=>[r.rune,r.n,r.share,r.alts.length])}));\n")
    r = subprocess.run([node_bin, "-e", jsm], input=json.dumps({"nodes": mnodes, "cols": colsm, "idx": idx}), capture_output=True, text=True, timeout=60)
    got = json.loads(r.stdout) if r.returncode == 0 else {"crash": r.stderr[-300:]}
    ref = []
    for nd, col in zip(mnodes, colsm):
        k = len(nd["r"])
        cnt = [0] * (k + 1)
        for i in idx:
            cnt[col[i] if col[i] <= k else 0] += 1
        wv = max(range(1, k + 1), key=lambda v: (cnt[v], -v))
        if cnt[wv] == 0 or (nd.get("rl") and cnt[0] > cnt[wv]):
            wv = 0                                 # the residual holds the row
        alts = sorted(([nd["r"][v - 1]["n"], cnt[v], 100 * cnt[v] / len(idx)] for v in range(1, k + 1) if v != wv), key=lambda a: -a[1])
        if wv and cnt[0]:
            alts.append([None, cnt[0], 100 * cnt[0] / len(idx)])
        ref.append({"k": nd["k"], "rune": nd["r"][wv - 1]["n"] if wv else nd["rest"], "win": nd["r"][wv - 1]["n"] if wv else None,
                    "n": cnt[wv], "share": 100 * cnt[wv] / len(idx), "alts": alts})
    same = "m" in got and len(got["m"]) == len(ref) and all(
        g["k"] == w["k"] and g["rune"] == w["rune"] and g["win"] == w["win"] and g["n"] == w["n"] and abs(g["share"] - w["share"]) < 1e-9
        and [a[:2] for a in g["alts"]] == [a[:2] for a in w["alts"]] for g, w in zip(got["m"], ref))
    check(same, "page model: per node the row's rune (the name it sorts by AND the rune it draws), its n and share, the others by n, the residual last"
          + ("" if same else f" {str(got)[:300]}"))
    check(same and got["m"][1]["win"] not in (None, mnodes[1]["r"][0]["n"]),
          "page model: the fixture's stat row is led by a rune that is not the node's first, so a pane drawing the first would differ")
    check(same and all(g["n"] + sum(a[1] for a in g["alts"]) == len(idx) for g in got["m"]),
          "page model: a node's named counts and its residual add up to the Folio-known count")
    m = {g["k"]: g for g in got.get("m", [])} if same else {}
    n_e = sum(1 for i in idx if i % 9 == 0)
    check(same and 0 < n_e < len(idx) / 2 and m["amp"]["rune"] == "O, R or none" and m["amp"]["win"] is None and m["amp"]["n"] == len(idx) - n_e
          and m["amp"]["alts"] == [["E", n_e, 100 * n_e / len(idx)]],
          "page model: the amplifier's residual holds the row when it outnumbers the rune a log shows, which is listed below")
    check(same and m["amp2"]["rune"] == "E2" and m["amp2"]["win"] == "E2" and m["amp2"]["n"] == len(idx) - n_e and m["amp2"]["alts"] == [[None, n_e, 100 * n_e / len(idx)]],
          "page model: where the amplifier's named rune leads, it holds the row and the residual is listed last")
    check(same and m["few"]["rune"] == "F1" and m["few"]["n"] == n_e and m["few"]["alts"] == [[None, len(idx) - n_e, 100 * (len(idx) - n_e) / len(idx)]],
          "page model: on any other node a residual that leads does not take the row from a rune someone runs")
    check(same and m["dead"]["rune"] == "none seen" and m["dead"]["win"] is None and m["dead"]["n"] == len(idx) and m["dead"]["share"] == 100.0
          and m["dead"]["alts"] == [["D1", 0, 0.0], ["D2", 0, 0.0]]
          and m["amp3"]["rune"] == "O, R or none" and m["amp3"]["n"] == len(idx) and m["amp3"]["alts"] == [["E3", 0, 0.0]],
          "page model: a node none of whose runes anyone shows is headed by the residual, never by a rune at n=0")
    check(same and m["full"]["rune"] == "U1" and m["full"]["n"] == len(idx) and m["full"]["alts"] == [],
          "page model: a one-rune node everyone shows has nothing behind its row")
    check(same and m["tie"]["rune"] == "T1" and m["tie"]["n"] * 2 == len(idx),
          "page model: an exact tie goes to the rune listed first")
    check(same and m["stat"]["alts"][-1][0] is None and m["stat"]["alts"][-1][1] == sum(1 for i in idx if colsm[1][i] in (0, 9)),
          "page model: a code past the node's runes counts as the residual")
    check("z" in got and all(z[0] == nd["rest"] and z[1] == 0 and z[2] == 0 and z[3] == len(nd["r"]) for z, nd in zip(got["z"], mnodes)),
          "page model: no known row -> the residual at zero, no NaN")

    # --- 7. the window's slice and the section's scope line, under node ---------------------------------
    FL = [3, 1, 2, 0, 6, 4, 3, 3, 1, 2]                # bit0 known, bit1 share known, bit2 cut (a cut page is never known)
    BP = [100, 50, 900, 0, 300, 65535, 65535, 20, 65535, 40]
    WIN = [0, 1, 2, 3, 4, 5, 6, 7, 9]
    jss = (extract_js("csFolioSlice") + "\n" + extract_js("csFolioHead") + "\n" + extract_js("qp") + "\n" + extract_js("fmtInt") + "\n"
           "const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
           "const s=csFolioSlice(inp.win,Uint8Array.from(inp.fl),Uint16Array.from(inp.bp));\n"
           "console.log(JSON.stringify({idx:s.idx,bps:s.bps,head:csFolioHead(s.idx.length,inp.win.length,s.bps,true),"
           "plain:csFolioHead(s.idx.length,inp.win.length,s.bps,false),all:csFolioHead(3,1234,[10,30,20],true),"
           "none:csFolioHead(2,5,[],true),e:csFolioSlice([],Uint8Array.from(inp.fl),Uint16Array.from(inp.bp))}));\n")
    r = subprocess.run([node_bin, "-e", jss], input=json.dumps({"win": WIN, "fl": FL, "bp": BP}), capture_output=True, text=True, timeout=60)
    gs = json.loads(r.stdout) if r.returncode == 0 else {"crash": r.stderr[-300:]}
    check(gs.get("idx") == [0, 1, 6, 7] and gs.get("bps") == [100, 20],
          "page slice: the Folio-known rows of the window, a cut page or the table alone left out; a damage share only from a known row whose table gave one"
          + ("" if "idx" in gs else f" {gs}"))
    check(gs.get("head") == "n=4 Folio-known of 9 in window \u00b7 Folio 0.60% of damage, median (n=2)",
          f"page head: known of window, the median of the shares in percent, its n when it is smaller ({gs.get('head')})")
    check(gs.get("all") == "n=3 Folio-known of 1,234 in window \u00b7 Folio 0.20% of damage, median",
          f"page head: no n beside the median when every known row has a share ({gs.get('all')})")
    check(gs.get("plain") == "n=4 Folio-known of 9 in window" and gs.get("none") == "n=2 Folio-known of 5 in window" and gs.get("e") == {"idx": [], "bps": []},
          "page head: no damage clause for a healer or without a share; an empty window slices to nothing")
elif node_bin:
    check(False, "the page has a csFolioModel")

print(f"\n{'ALL OK' if not fails else f'{fails} FAILED'}" + ("" if node_bin or fails else " (the page's half was SKIPPED: no node)"))
sys.exit(1 if fails else (0 if node_bin else 3))
