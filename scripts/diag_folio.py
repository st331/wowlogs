#!/usr/bin/env python3
"""How does the Omnium Folio reach a Warcraft Logs report, before and after patch 12.1.7?

The Omnium Folio (patch 12.0.7) is a tree of runes outside the class talents. Patch 12.1.7 (2026-12-01 in the
Americas, 2026-12-02 in Europe) added two runes and reset everyone's points. The collector keeps three things
from a player's combatantInfo: gear, talentTree and stats (fetch_data.compact_gear / compact_talents). Nothing
here says where the Folio's runes are, or whether they are in the report at all. This prints, for three fights
after the patch and two before it, picked from the committed seed:

  * every key of the Summary table's playerDetails entry and of its combatantInfo;
  * the three custom power sets in full (customPowerSet, secondaryCustomPowerSet, tertiaryCustomPowerSet),
    which is where Warcraft Logs has put earlier systems of this kind;
  * every other combatantInfo value the collector does not keep, cut to 500 characters;
  * the talentTree as name:rank, and which of its ids the cached class trees (data/trait_geometry.json) do not
    know;
  * for one fight after the patch, the raw CombatantInfo events: their keys, and every value that is not gear.

Costs five Summary tables and one small events page, about 20 points. Read-only: it writes nothing.
"""
import gzip
import io
import json
import pathlib
import sys

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402

CSV = ROOT / "data" / "mythic_runs.csv.gz"
GEO = ROOT / "data" / "trait_geometry.json"
PATCH_US = pd.Timestamp("2026-12-01T15:00:00Z")
KEPT = ("gear", "talentTree", "stats")
POWER = ("customPowerSet", "secondaryCustomPowerSet", "tertiaryCustomPowerSet")


def picks():
    df = pd.read_csv(CSV, usecols=["region", "class", "spec", "character", "key_level", "report_code", "fight_id", "started_at"])
    df["t"] = pd.to_datetime(df["started_at"], unit="ms", utc=True, errors="coerce")
    df = df.dropna(subset=["t"]).sort_values("t")
    # the Americas and Europe only (their patch instants are known), and high keys, whose players have the Folio filled
    df = df[df["region"].isin(["US", "EU"]) & (df["key_level"] >= 18)]
    runs = df.drop_duplicates(["report_code", "fight_id"], keep="first")
    after = runs[runs["t"] >= PATCH_US + pd.Timedelta(days=1, hours=12)].drop_duplicates("report_code", keep="last").tail(3)
    before = runs[(runs["t"] < PATCH_US - pd.Timedelta(hours=6)) & (runs["t"] >= PATCH_US - pd.Timedelta(days=6))].drop_duplicates("report_code", keep="last").tail(2)
    out = []
    for tag, part in (("AFTER", after), ("BEFORE", before)):
        for r in part.itertuples():
            out.append((tag, r.report_code, int(r.fight_id), r.t.strftime("%Y-%m-%dT%H:%MZ"), r.region, int(r.key_level)))
    return out


def short(v, n=500):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f" ...[{len(s)} chars]"


def main():
    geo = json.loads(GEO.read_text())
    known_entries = set(geo.get("entries") or {})
    known_nodes = set()
    for t in (geo.get("trees") or {}).values():
        for n in (t.get("nodes") or {}) if isinstance(t, dict) else ():
            known_nodes.add(str(n))
    print(f"[diag] trait cache build {geo.get('build')}: {len(known_entries)} entries, {len(known_nodes)} nodes")
    p = picks()
    if not p:
        sys.exit("[diag] the seed holds no fight to look at")
    for row in p:
        print("[diag] pick", row)
    parts = [f'a{i}: report(code: "{c}") {{ table(fightIDs: [{f}], dataType: Summary) }}' for i, (_, c, f, *_r) in enumerate(p)]
    _, c0, f0, *_r = p[0]
    parts.append(f'ev: report(code: "{c0}") {{ events(fightIDs: [{f0}], dataType: CombatantInfo, limit: 10) {{ data }} }}')
    client = WCLClient(verbose=True)
    data = client.query("{ reportData { " + " ".join(parts) + " } }", est_cost=2.6 * len(p) + 3)
    rd = data.get("reportData") or {}
    seen_power = {}
    for i, (tag, code, fid, when, region, key) in enumerate(p):
        table = (rd.get(f"a{i}") or {}).get("table") or {}
        d = table.get("data") if isinstance(table, dict) else None
        if not isinstance(d, dict):
            print(f"\n[diag] {tag} {code}#{fid}: no summary data")
            continue
        print(f"\n[diag] ===== {tag} {code}#{fid} {when} {region} +{key}: summary keys {sorted(d)}")
        details = d.get("playerDetails") or {}
        shown = 0
        for role in ("dps", "tanks", "healers"):
            for pl in details.get(role) or []:
                ci = pl.get("combatantInfo")
                if not isinstance(ci, dict):
                    continue
                for k in POWER:
                    v = ci.get(k)
                    seen_power.setdefault((tag, k), []).append(len(v) if isinstance(v, list) else (0 if v in (None, "") else -1))
                if shown >= 2:
                    continue
                shown += 1
                print(f"  -- {pl.get('type')} {pl.get('specs')} ({role}): player keys {sorted(pl)}")
                print(f"     combatantInfo keys: {sorted(ci)}")
                for k in POWER:
                    print(f"     ci.{k} = {short(ci.get(k), 1800)}")
                for k, v in ci.items():
                    if k not in KEPT and k not in POWER:
                        print(f"     ci.{k} = {short(v)}")
                tree = ci.get("talentTree") or []
                names = [f"{n.get('name')}:{n.get('rank')}" for n in tree if isinstance(n, dict)]
                print(f"     talentTree: {len(tree)} entries; first entry raw {short(tree[0]) if tree else None}")
                print(f"     talentTree names: {short(names, 2500)}")
                unk = [n for n in tree if isinstance(n, dict) and str(n.get("id")) not in known_entries and str(n.get("id")) not in known_nodes]
                print(f"     talentTree ids the class-tree cache does not know: {len(unk)} {short(unk, 900)}")
    print("\n[diag] ===== custom power sets over every player of the five fights (length per player; -1 = not a list)")
    for (tag, k), v in sorted(seen_power.items()):
        print(f"  {tag:6s} {k:26s} {v}")
    ev = ((rd.get("ev") or {}).get("events") or {}).get("data") or []
    print(f"\n[diag] ===== raw CombatantInfo events of {c0}#{f0}: {len(ev)}")
    for e in ev[:2]:
        if not isinstance(e, dict):
            continue
        print(f"  event keys: {sorted(e)}")
        for k, v in e.items():
            if k in ("gear", "auras"):
                print(f"    {k}: {len(v) if isinstance(v, list) else v} entries; first {short(v[0] if isinstance(v, list) and v else v, 300)}")
            else:
                print(f"    {k} = {short(v, 1500)}")


if __name__ == "__main__":
    main()
