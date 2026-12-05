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

Part 2 asks one request of four tables on two fights for the runes that have no buff of their own.

WHAT IT FOUND (2026-12-05, runs 47509467715 and 47514467250 of the diagnose workflow):
  * a Buffs table is grouped by ability whatever viewBy says (T0 = T1 = T2); one table per rune (T3) is per player
    but costs a request per rune;
  * E1 is the request that works: the applybuff events filtered to the rune auras, 526 and 898 rows for a whole
    +22 and +23, no second page, 2.0 points alone. Grouped by SOURCE it gives each player's stat rune, the Orbs
    core rune and the two defensive runes that proc;
  * in a TABLE Warcraft Logs folds all rune damage into one composite ability, "Omnium Folio" (1302265): one
    total per player, 0.07% to 0.86% of the damage of the six damage dealers in those two keys, 0.17% and 0.29%
    of the two tanks', 0.34% and 2.50% of the two healers';
  * the EVENTS keep each rune's own spell id (part 3): grouped by source and ability they give the core rune
    (Unleashed Fire or Void-Touched Orbs), Critical Mass, Echoes and Lingering per player. 5,950 and 4,159 rows,
    5.0 and 6.1 points; most rows are Lingering's ticks;
  * Overload, Residual Energy and the new Empowerment have no event of their own in the game's tables;
  * the four tables in one request cost between 1.0 and 5.0 points from run to run.
Nothing collects any of this. It is the measured basis for deciding whether to.

Read-only, about 20 points.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402
import diag_folio  # noqa: E402

# the proc auras of the runes that have one (game tables, TraitTree 1186): Void-Touched Orbs stacks (a core rune),
# Lingering (a heal over time that lands on allies: attribute it by SOURCE), the four stat runes, the two defensive
# runes that proc, and the curse of Echoes
RUNES = [1287425, 1287665, 1287770, 1287771, 1287772, 1287774, 1287955, 1287978, 1289063]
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
    print(f"\n[shape] roster of the fight: { {k: v for k, v in roster.items() if not v.endswith('/Unknown')} }")

    # ---- part 2: the runes that have no buff. The game tables (TraitTree 1186, SpellEffect at 12.1.7.71319) give the
    # damage spells: Unleashed Fire 1286970 and Void-Touched Orbs 1286716 (the two core runes), Lingering 1287663,
    # Echoes 1303048, and the patch's Critical Mass 1325140 (with Fire) / 1325431 (with Orbs). One DamageDone table
    # filtered to those ids: who dealt it, how much, and what share of the player's damage it is. Two fights.
    DMG = [1286970, 1286716, 1287663, 1303048, 1325140, 1325431]
    dexpr = f'ability.id in ({", ".join(str(i) for i in DMG)})'
    for tagf, codef, fidf, whenf, *_r in picks[:2]:
        ff = f"fightIDs: [{fidf}]"
        q = ('{ reportData { r: report(code: "' + codef + '") { '
             'masterData { actors(type: "Player") { id name subType } } '
             f'all: table({ff}, dataType: DamageDone) '
             f'runes: table({ff}, dataType: DamageDone, filterExpression: "{dexpr}") '
             f'byab: table({ff}, dataType: DamageDone, filterExpression: "{dexpr}", viewBy: Ability) '
             f'ev: events({ff}, dataType: Buffs, hostilityType: Friendlies, limit: 10000, filterExpression: "{expr} and type = \\"applybuff\\"") {{ data nextPageTimestamp }} '
             '} } }')
        try:
            data = client.query(q, est_cost=8.0)
        except Exception as e:
            print(f"\n[shape] ===== damage, {codef}#{fidf}: REFUSED {type(e).__name__}: {str(e)[:400]}")
            continue
        r = (data.get("reportData") or {}).get("r") or {}
        roster = {a.get("id"): f"{a.get('name')}/{a.get('subType')}" for a in ((r.get("masterData") or {}).get("actors") or [])}
        spent = (data.get("rateLimitData") or {}).get("pointsSpentThisHour")
        print(f"\n[shape] ===== damage runes, {codef}#{fidf} {whenf}: points spent this hour {spent}" + (f" (+{spent - last:.2f} for the four tables in one request)" if last is not None and spent is not None else ""))
        last = spent if spent is not None else last
        tot = {e.get("id"): e.get("total") for e in (((r.get("all") or {}).get("data") or {}).get("entries") or []) if isinstance(e, dict)}
        ent = ((r.get("runes") or {}).get("data") or {}).get("entries") or []
        print(f"   filtered table: {len(ent)} rows; keys of a row {sorted(ent[0]) if ent else None}")
        for e in ent:
            share = (100.0 * e.get("total", 0) / tot[e.get("id")]) if tot.get(e.get("id")) else None
            abil = e.get("abilities")
            print(f"     {e.get('name')}/{e.get('type')} id {e.get('id')}: rune damage {e.get('total')} of {tot.get(e.get('id'))}"
                  + (f" = {share:.2f}%" if share is not None else "") + f"; abilities {short(abil, 500)}")
        ab = ((r.get("byab") or {}).get("data") or {}).get("entries") or []
        print(f"   by ability: {len(ab)} rows; keys of a row {sorted(ab[0]) if ab else None}")
        for e in ab:
            print(f"     {short({k: v for k, v in e.items() if k not in ('subentries', 'targets', 'sources')}, 300)}")
            # the parts the composite ability is made of: which rune each share of the damage was
            subs = e.get("subentries") or []
            print(f"     its {len(subs)} subentries: " + short([{k: x.get(k) for k in ('name', 'guid', 'total', 'hitCount', 'tickCount')} for x in subs if isinstance(x, dict)], 1500))
        ev = ((r.get("ev") or {}).get("data") or [])
        bysrc = {}
        for e in ev:
            bysrc.setdefault(e.get("sourceID"), set()).add(e.get("abilityGameID"))
        print(f"   buff applications: {len(ev)} rows, next page {(r.get('ev') or {}).get('nextPageTimestamp')}; runes by SOURCE:")
        for sid, ab2 in sorted(bysrc.items(), key=lambda kv: str(kv[0])):
            print(f"     source {sid} {roster.get(sid, '?')}: {sorted(ab2)}")
        # part 3: the damage EVENTS filtered to the same ids, on their own so the cost is theirs. The table above
        # matched on the part ids, so the events carry them: grouped by source and ability this says which damage
        # rune each player runs (Unleashed Fire, Orbs, Lingering, Echoes, Critical Mass), if the row count allows.
        q3 = ('{ reportData { r: report(code: "' + codef + '") { '
              f'dev: events({ff}, dataType: DamageDone, limit: 10000, filterExpression: "{dexpr}") {{ data nextPageTimestamp }} '
              '} } }')
        try:
            d3 = client.query(q3, est_cost=4.0)
        except Exception as e:
            print(f"   damage events: REFUSED {type(e).__name__}: {str(e)[:300]}")
            continue
        spent3 = (d3.get("rateLimitData") or {}).get("pointsSpentThisHour")
        dev = (((d3.get("reportData") or {}).get("r") or {}).get("dev")) or {}
        rows3 = dev.get("data") or []
        print(f"   damage events: {len(rows3)} rows, next page {dev.get('nextPageTimestamp')}"
              + (f", +{spent3 - last:.2f} points" if last is not None and spent3 is not None else "")
              + f"; keys of a row {sorted(rows3[0]) if rows3 else None}")
        last = spent3 if spent3 is not None else last
        per = {}
        for e in rows3:
            k = (e.get("sourceID"), e.get("abilityGameID"))
            c = per.setdefault(k, [0, 0])
            c[0] += 1
            c[1] += int(e.get("amount") or 0)
        for (sid, ab3), (n3, amt) in sorted(per.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
            print(f"     source {sid} {roster.get(sid, '?')}: ability {ab3}: {n3} events, {amt:,} damage")


if __name__ == "__main__":
    main()
