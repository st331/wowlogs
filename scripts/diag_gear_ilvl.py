#!/usr/bin/env python3
"""Which item levels do equipped items come in, slot by slot?

Owner, 2026-12-06: "for the items like weapons, break out 334 vs 341 vs 344 versions into separate
weapons/trinkets/armor etc. cluster 344s with other 344s, 341s with 341s, etc." Before the page splits an item
by its level, this reads the gear journal and says what there is to split:

  * per slot, over this reset's runs (US from 2026-12-01 15:00 UTC, the committed export gives each run's start
    and key level): the item levels worn and their shares, at every key level and at +18 and above;
  * per slot: how many distinct items, how many distinct (item, level) pairs, and how many of each cover 90%
    and 99% of the wearers, which is what a per-slot vocabulary would have to hold;
  * for the five most-worn items of the weapon, trinket and chest slots: their own split by level;
  * the bonus ids that separate one level of an item from another (the upgrade track), for the most-worn weapon.

Read-only: one pass over data/processed/gear.jsonl, no request to Warcraft Logs.
"""
import collections
import json
import pathlib
import re
import sys

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
JOURNAL = ROOT / "data" / "processed" / "gear.jsonl"
CSV = ROOT / "data" / "mythic_runs.csv.gz"
SINCE = pd.Timestamp("2026-12-01T15:00:00Z")
# the position in Warcraft Logs' gear array is the slot
SLOTS = ["head", "neck", "shoulder", "shirt", "chest", "waist", "legs", "feet", "wrist", "hands", "finger1", "finger2",
         "trinket1", "trinket2", "back", "main hand", "off hand", "tabard"]
SKIP = {"shirt", "tabard"}
HEAD = re.compile(r'\{"report_code": "([^"\\]+)", "fight_id": (\d+),')


def cover(counter, share):
    tot = sum(counter.values())
    acc = 0
    for n, (_k, v) in enumerate(counter.most_common(), 1):
        acc += v
        if acc >= share * tot:
            return n
    return len(counter)


def main():
    if not JOURNAL.exists():
        sys.exit("no gear journal restored")
    df = pd.read_csv(CSV, usecols=["report_code", "fight_id", "started_at", "key_level"])
    df = df.drop_duplicates(["report_code", "fight_id"])
    df["t"] = pd.to_datetime(df["started_at"], unit="ms", utc=True, errors="coerce")
    df = df[df["t"] >= SINCE]
    level = {f"{c}:{int(f)}": int(k) for c, f, k in zip(df["report_code"], df["fight_id"], df["key_level"])}
    print(f"[ilvl] {len(level):,} runs of this reset in the export (started {SINCE:%Y-%m-%d %H:%M} UTC or later)")
    by_slot = {s: collections.Counter() for s in SLOTS}            # slot -> level -> wearers
    by_slot_hi = {s: collections.Counter() for s in SLOTS}         # the same at +18 and above
    items = {s: collections.Counter() for s in SLOTS}              # slot -> item id -> wearers
    pairs = {s: collections.Counter() for s in SLOTS}              # slot -> (item id, level) -> wearers
    per_item = {s: collections.defaultdict(collections.Counter) for s in SLOTS}
    bonus = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))   # item -> level -> bonus id -> n
    seen = {}
    lines = recs = 0
    with JOURNAL.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            lines += 1
            m = HEAD.match(line)
            if not m:
                continue
            key = f"{m.group(1)}:{m.group(2)}"
            lvl = level.get(key)
            if lvl is None:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            gear = rec.get("gear")
            if not isinstance(gear, list):
                continue
            seen[(key, rec.get("character"), rec.get("server"))] = (lvl, gear)      # the last copy of a record wins
    for (_key, _ch, _sv), (lvl, gear) in seen.items():
        recs += 1
        for i, it in enumerate(gear[:len(SLOTS)]):
            if not isinstance(it, dict) or not it.get("id"):
                continue
            s = SLOTS[i]
            il = it.get("ilvl")
            il = int(il) if isinstance(il, (int, float)) and il == il else None
            by_slot[s][il] += 1
            if lvl >= 18:
                by_slot_hi[s][il] += 1
            items[s][it["id"]] += 1
            pairs[s][(it["id"], il)] += 1
            per_item[s][it["id"]][il] += 1
            if s == "main hand":
                for b in it.get("bonus") or ():
                    bonus[it["id"]][il][b] += 1
    print(f"[ilvl] {lines:,} journal lines read; {recs:,} player records of this reset with gear")

    def dist(c, top=9):
        tot = sum(c.values()) or 1
        return ", ".join(f"{k}: {100 * v / tot:.1f}%" for k, v in c.most_common(top)) + f"  (n={tot:,}, {len(c)} levels)"

    print("\n[ilvl] ===== item levels worn per slot, every key level")
    for s in SLOTS:
        if s not in SKIP:
            print(f"  {s:10s} {dist(by_slot[s])}")
    print("\n[ilvl] ===== the same at +18 and above")
    for s in SLOTS:
        if s not in SKIP:
            print(f"  {s:10s} {dist(by_slot_hi[s])}")
    print("\n[ilvl] ===== what a per-slot vocabulary would hold: distinct items | distinct (item, level) pairs; "
          "how many cover 90% and 99% of wearers")
    for s in SLOTS:
        if s not in SKIP:
            print(f"  {s:10s} items {len(items[s]):5,} (90%: {cover(items[s], .9):4,}, 99%: {cover(items[s], .99):4,}) | "
                  f"pairs {len(pairs[s]):6,} (90%: {cover(pairs[s], .9):5,}, 99%: {cover(pairs[s], .99):5,})")
    for s in ("main hand", "off hand", "trinket1", "chest"):
        print(f"\n[ilvl] ===== the five most-worn items of {s}, each split by level")
        for iid, n in items[s].most_common(5):
            print(f"  item {iid}: n={n:,}: {dist(per_item[s][iid], 7)}")
    top = items["main hand"].most_common(1)
    if top:
        iid = top[0][0]
        print(f"\n[ilvl] ===== bonus ids of main hand item {iid}, by level (the ids worn by over half of a level's wearers)")
        for il, _n in per_item["main hand"][iid].most_common(6):
            n = per_item["main hand"][iid][il]
            common = [f"{b} ({100 * c / n:.0f}%)" for b, c in bonus[iid][il].most_common(12) if c > 0.5 * n]
            print(f"  level {il} (n={n:,}): {', '.join(common)}")


if __name__ == "__main__":
    main()
