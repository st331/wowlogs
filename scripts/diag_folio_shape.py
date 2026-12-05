#!/usr/bin/env python3
"""Which single Warcraft Logs request gives the Omnium Folio's runes PER PLAYER, and what does it cost?

diag_folio.py established that the runes are in a report only as buffs during the fight (Rune of Burning Haste,
Rune of Critical Power, ...), never in the Summary table. The Buffs table over a whole fight is grouped by ability,
not by player. This tries the candidate shapes on one fight after the patch and prints each response's shape, the
(player, rune) pairs it yields, and the points it cost (rateLimitData before and after, one request each):

  T0  table Buffs, filterExpression on the rune ids                       (grouped by ability: the baseline)
  T1  the same with viewBy: Source
  T2  the same with viewBy: Target
  T3  table Buffs, abilityID = one rune                                   (per player, but one request per rune)
  E1  events Buffs, filterExpression on the rune ids and applybuff only   (one row per application)
  E2  events Buffs with no type filter, limit 50                          (what the row types are)

Read-only, about 10 points.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402
import diag_folio  # noqa: E402

RUNES = [1287425, 1287665, 1287770, 1287771, 1287772, 1287774, 1287955, 1287978]
IDS = ", ".join(str(i) for i in RUNES)


def short(v, n=1400):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f" ...[{len(s)} chars]"


def main():
    picks = [r for r in diag_folio.picks() if r[0] == "AFTER"]
    if not picks:
        sys.exit("[shape] no fight after the patch in the seed")
    _, code, fid, when, region, key = picks[0]
    print(f"[shape] fight {code}#{fid} {when} {region} +{key}; rune ids {RUNES}")
    client = WCLClient(verbose=True)
    f = f"fightIDs: [{fid}]"
    expr = f'ability.id in ({IDS})'
    shapes = [
        ("T0", f'table({f}, dataType: Buffs, hostilityType: Friendlies, filterExpression: "{expr}")'),
        ("T1", f'table({f}, dataType: Buffs, hostilityType: Friendlies, filterExpression: "{expr}", viewBy: Source)'),
        ("T2", f'table({f}, dataType: Buffs, hostilityType: Friendlies, filterExpression: "{expr}", viewBy: Target)'),
        ("T3", f'table({f}, dataType: Buffs, hostilityType: Friendlies, abilityID: {RUNES[5]})'),
        ("E1", f'events({f}, dataType: Buffs, hostilityType: Friendlies, limit: 2000, filterExpression: "{expr} and type = \\"applybuff\\"") {{ data nextPageTimestamp }}'),
        ("E2", f'events({f}, dataType: Buffs, hostilityType: Friendlies, limit: 50, filterExpression: "{expr}") {{ data nextPageTimestamp }}'),
    ]
    roster = {}
    last = None
    for tag, body in shapes:
        # (the client appends its own rateLimitData block and reads all three of its fields)
        q = ("{ reportData { r: report(code: \"" + code + "\") { "
             "masterData { actors(type: \"Player\") { id name subType } } x: " + body + " } } }")
        try:
            data = client.query(q, est_cost=2.0)
        except Exception as e:      # a shape the API refuses is a finding, not a crash
            print(f"\n[shape] ===== {tag}: REFUSED {type(e).__name__}: {str(e)[:400]}")
            continue
        spent = (data.get("rateLimitData") or {}).get("pointsSpentThisHour")
        r = (data.get("reportData") or {}).get("r") or {}
        for a in ((r.get("masterData") or {}).get("actors") or []):
            roster[a.get("id")] = f"{a.get('name')}/{a.get('subType')}"
        x = r.get("x")
        print(f"\n[shape] ===== {tag}: points spent this hour {spent}" + (f" (+{spent - last:.2f} since the previous request)" if last is not None and spent is not None else ""))
        last = spent if spent is not None else last
        if tag.startswith("T"):
            d = (x or {}).get("data") if isinstance(x, dict) else None
            if not isinstance(d, dict):
                print(f"   no data: {short(x, 400)}")
                continue
            print(f"   data keys: {sorted(d)}")
            au = d.get("auras") or []
            print(f"   auras: {len(au)} rows; keys of a row {sorted(au[0]) if au else None}")
            for a in au[:12]:
                row = {k: v for k, v in a.items() if k != "bands"}
                row["bands"] = len(a.get("bands") or [])
                print(f"     {short(row, 420)}")
        else:
            ev = (x or {}).get("data") or []
            print(f"   events: {len(ev)}; nextPageTimestamp {(x or {}).get('nextPageTimestamp')}; keys of a row {sorted(ev[0]) if ev else None}")
            for e in ev[:4]:
                print(f"     {short(e, 420)}")
            types = {}
            pairs = {}
            for e in ev:
                types[e.get("type")] = types.get(e.get("type"), 0) + 1
                pairs.setdefault(e.get("targetID"), set()).add(e.get("abilityGameID"))
            print(f"   row types: {types}")
            for tid, ab in sorted(pairs.items(), key=lambda kv: str(kv[0])):
                print(f"     target {tid} {roster.get(tid, '?')}: runes {sorted(ab)}")
    print(f"\n[shape] roster: {roster}")


if __name__ == "__main__":
    main()
