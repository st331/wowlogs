#!/usr/bin/env python3
"""What does asking a run's Omnium Folio cost, cold, and which request set is the cheapest that is complete?

diag_folio_shape.py found WHERE the runes are (buff events and damage events, by source). Its costs were read on
fights it had asked before, so Warcraft Logs answered part of them from its own cache. The collector asks each run
once, so the number that matters is the cold one. This asks three candidate request sets, each on four fights no
diagnostic has touched, one request per fight, and prints for each: the points it cost (the change in
pointsSpentThisHour over that one request), the bytes of the answer, the rows, and what it says per player.

  A  buff events (stat runes, Orbs, Shell, Lynx; applybuff only)
     + damage events without Lingering (Unleashed Fire, Orbs, Echoes, Critical Mass)
     + one DamageDone table filtered to every rune id (each player's Folio damage, Lingering included)
     + one Healing table filtered to Self-Mending and Lingering
  B  the same buff events + five DamageDone tables (all, Fire, Orbs, Critical Mass, Echoes) + the Healing table
  C  the same buff events + damage events with Lingering (the simplest; the most rows)

Then B is asked on A's first fight (warm, its cost is not the point) to see that tables and events name the same
runes for the same players.

Dispatch it away from the hourly refresh (which runs about :39 to :42 past the hour): anything else spending
points during the run lands in these differences. Read-only, about 120 points.
"""
import json
import pathlib
import sys

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402

CSV = ROOT / "data" / "mythic_runs.csv.gz"
PATCH_US = pd.Timestamp("2026-12-01T15:00:00Z")
# fights the earlier diagnostics asked: their answers are cached at Warcraft Logs
ASKED = {"A1zyPvHxwrdNjbZR", "7k42h6mjGKzFpXdR"}

STAT = {1287770: "Versatile Warrior", 1287771: "Masterful Cunning", 1287772: "Critical Power", 1287774: "Burning Haste"}
AURA = {**STAT, 1287425: "Void-Touched Orbs", 1287955: "Void-Tainted Shell", 1287978: "Lynxlike Reflexes"}
DMG = {1286970: "Unleashed Fire", 1286716: "Void-Touched Orbs", 1303048: "Echoes",
       1325140: "Critical Mass (Fire)", 1325431: "Critical Mass (Orbs)"}
LINGER = 1287663
HEAL = {1287908: "Self-Mending", 1287665: "Lingering"}
NAMES = {**AURA, **DMG, LINGER: "Lingering", **HEAL}


def ids(d):
    return ", ".join(str(i) for i in d)


def picks(n):
    df = pd.read_csv(CSV, usecols=["region", "key_level", "report_code", "fight_id", "started_at"])
    df["t"] = pd.to_datetime(df["started_at"], unit="ms", utc=True, errors="coerce")
    df = df.dropna(subset=["t"])
    df = df[df["region"].isin(["US", "EU"]) & (df["key_level"] >= 16) & (df["t"] >= PATCH_US + pd.Timedelta(days=1, hours=12))]
    df = df[~df["report_code"].isin(ASKED)].sort_values("t")
    runs = df.drop_duplicates("report_code", keep="last").tail(n)
    return [(r.report_code, int(r.fight_id), r.t.strftime("%Y-%m-%dT%H:%MZ"), r.region, int(r.key_level)) for r in runs.itertuples()]


def body(variant, fid):
    f = f"fightIDs: [{fid}]"
    bf = (f'bf: events({f}, dataType: Buffs, hostilityType: Friendlies, limit: 10000, '
          f'filterExpression: "ability.id in ({ids(AURA)}) and type = \\"applybuff\\"") {{ data nextPageTimestamp }}')
    heal = f'heal: table({f}, dataType: Healing, filterExpression: "ability.id in ({ids(HEAL)})")'

    def dt(alias, idlist):
        return f'{alias}: table({f}, dataType: DamageDone, filterExpression: "ability.id in ({idlist})")'
    tot = dt("tot", ids(DMG) + f", {LINGER}")
    if variant == "A":
        dm = (f'dm: events({f}, dataType: DamageDone, limit: 10000, '
              f'filterExpression: "ability.id in ({ids(DMG)})") {{ data nextPageTimestamp }}')
        return " ".join([bf, dm, tot, heal])
    if variant == "B":
        return " ".join([bf, tot, dt("fire", "1286970"), dt("orbs", "1286716"), dt("cm", "1325140, 1325431"),
                         dt("echo", "1303048"), heal])
    dm = (f'dm: events({f}, dataType: DamageDone, limit: 10000, '
          f'filterExpression: "ability.id in ({ids(DMG)}, {LINGER})") {{ data nextPageTimestamp }}')
    return " ".join([bf, dm])


def size(v):
    return len(json.dumps(v, ensure_ascii=False, separators=(",", ":")))


def entries(t):
    d = (t or {}).get("data") if isinstance(t, dict) else None
    return [e for e in ((d or {}).get("entries") or []) if isinstance(e, dict)]


def read(variant, r, roster):
    """What one answer says per player: {actor id: {ability name: [events, amount]}} and the parts' sizes."""
    per = {}
    notes = []
    bf = r.get("bf") or {}
    rows = bf.get("data") or []
    notes.append(f"bf {len(rows)} rows {size(rows):,} B next {bf.get('nextPageTimestamp')}")
    for e in rows:
        c = per.setdefault(e.get("sourceID"), {}).setdefault(NAMES.get(e.get("abilityGameID"), e.get("abilityGameID")), [0, 0])
        c[0] += 1
    if "dm" in r:
        dm = r.get("dm") or {}
        rows = dm.get("data") or []
        notes.append(f"dm {len(rows)} rows {size(rows):,} B next {dm.get('nextPageTimestamp')}")
        for e in rows:
            c = per.setdefault(e.get("sourceID"), {}).setdefault("dmg " + str(NAMES.get(e.get("abilityGameID"), e.get("abilityGameID"))), [0, 0])
            c[0] += 1
            c[1] += int(e.get("amount") or 0)
    for alias in ("tot", "fire", "orbs", "cm", "echo", "heal"):
        if alias not in r:
            continue
        ent = entries(r.get(alias))
        notes.append(f"{alias} {len(ent)} entries {size(r.get(alias)):,} B")
        for e in ent:
            per.setdefault(e.get("id"), {})[f"table {alias}"] = [None, e.get("total")]
    out = []
    for sid in sorted(per, key=str):
        cells = ", ".join(f"{k} {v[0] if v[0] is not None else ''}{'/' if v[0] is not None and v[1] else ''}{v[1] if v[1] else ''}".strip()
                          for k, v in sorted(per[sid].items(), key=lambda kv: str(kv[0])))
        out.append(f"       {sid} {roster.get(sid, '?')}: {cells}")
    return notes, out


def main():
    p = picks(12)
    if len(p) < 12:
        sys.exit(f"[cost] the seed holds only {len(p)} fresh fights")
    client = WCLClient(verbose=True)
    last = None

    def ask(q, est):
        nonlocal last
        data = client.query(q, est_cost=est)
        spent = (data.get("rateLimitData") or {}).get("pointsSpentThisHour")
        delta = (spent - last) if (spent is not None and last is not None) else None
        last = spent if spent is not None else last
        return data, delta

    costs = {}
    first_a = None
    plan = [("A", p[0:4]), ("B", p[4:8]), ("C", p[8:12])]
    for variant, fights in plan:
        for code, fid, when, region, key in fights:
            # the roster first, on its own, so the variant's cost is the variant's
            d0, c0 = ask('{ reportData { r: report(code: "' + code + '") { masterData { actors(type: "Player") { id name subType } } } } }', 1.0)
            roster = {a.get("id"): f"{a.get('name')}/{a.get('subType')}"
                      for a in ((((d0.get("reportData") or {}).get("r") or {}).get("masterData") or {}).get("actors") or [])}
            try:
                d, c = ask('{ reportData { r: report(code: "' + code + '") { ' + body(variant, fid) + ' } } }', 12.0)
            except Exception as e:
                print(f"\n[cost] {variant} {code}#{fid}: REFUSED {type(e).__name__}: {str(e)[:300]}")
                continue
            r = (d.get("reportData") or {}).get("r") or {}
            errs = d.get("_errors")
            notes, lines = read(variant, r, roster)
            costs.setdefault(variant, []).append(c)
            print(f"\n[cost] ===== {variant} {code}#{fid} {when} {region} +{key}: {c if c is None else round(c, 2)} points "
                  f"(roster {c0 if c0 is None else round(c0, 2)}); answer {size(r):,} B; errors {errs}")
            print("     " + "; ".join(notes))
            print("\n".join(lines))
            if variant == "A" and first_a is None:
                first_a = (code, fid, roster)
    print("\n[cost] ===== cold cost per run, points")
    for variant, cs in costs.items():
        ok = [c for c in cs if c is not None]
        print(f"  {variant}: {[round(c, 2) for c in ok]}  mean {sum(ok) / len(ok):.2f}" if ok else f"  {variant}: none")
    if first_a:
        code, fid, roster = first_a
        d, c = ask('{ reportData { r: report(code: "' + code + '") { ' + body("B", fid) + ' } } }', 12.0)
        r = (d.get("reportData") or {}).get("r") or {}
        notes, lines = read("B", r, roster)
        print(f"\n[cost] ===== B asked on A's first fight {code}#{fid} (warm: {c if c is None else round(c, 2)} points)")
        print("     " + "; ".join(notes))
        print("\n".join(lines))


if __name__ == "__main__":
    main()
