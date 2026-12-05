#!/usr/bin/env python3
"""Can ONE events request carry a run's whole Omnium Folio, and what does it cost?

diag_folio_cost.py read each request's cost one request late: rateLimitData rides in the same query, so the
reading it returns does not yet hold that query's own cost. Read that way its numbers are: a roster alone 1.0
points; two events sub-queries 1.0 to 1.9; two events and two tables 3.0 to 3.4; one events and six tables 7.0
to 7.4. A table costs about a point, an events sub-query less, and the number of rows hardly matters. So the
cheap request is the one with the fewest sub-queries. This tries the fewest possible:

  one   events(dataType: All) filtered to: the rune auras as applybuff, the rune damage (Lingering left out, it
        is thousands of ticks), Self-Mending's heal, the curse of Echoes as applydebuff
  tot   one DamageDone table filtered to every rune id: each player's Folio damage, Lingering included

Part 1 asks `one` beside the separate requests of diag_folio_cost's set A on that run's four fights and says
whether they name the same things per player. Part 2 asks `one` + `tot` on three untouched fights and `one`
alone on three more, each followed by a bare quota reading, so each cost is read after the request it belongs
to. Part 3 lists every healing ability of two fights whose name looks like a rune: a healer's core rune heals,
and nothing so far says under which spell id.

Read-only, about 60 points. Dispatch it away from the hourly refresh.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient, QUOTA  # noqa: E402
import diag_folio_cost as dc  # noqa: E402

SELF_MENDING = 1287908
ECHO_CURSE = 1289063
A_FIGHTS = [("G3v8cmh946rwZYKJ", 4), ("m7fTQMP1ZN96WA28", 1), ("QW3NPq8kMBzjvd1D", 1), ("tpZcr1RvnGwFHNPW", 8)]
# every report diag_folio_cost asked (run 47526711475): its answers are cached at Warcraft Logs
ASKED = {"G3v8cmh946rwZYKJ", "m7fTQMP1ZN96WA28", "QW3NPq8kMBzjvd1D", "tpZcr1RvnGwFHNPW", "4KG7maYnWHxgv2dT",
         "pW6aCn4jwvXcBMfN", "yw9HdM7BJ3RCtkrV", "m4Hyf63WnPqhdACg", "KpQ6APf1qdvRBL2n", "74akBtN8X9hFmDqA",
         "cp2qk6tNngQd4VPK", "3ZRybt8xh6qLDJcQ"}
NAMES = {**dc.NAMES, SELF_MENDING: "Self-Mending", ECHO_CURSE: "Echoes curse"}
LOOKS = re.compile(r"rune|omni|folio|unleashed|void-touched|linger|mending|critical mass|echo", re.I)


def one(fid):
    expr = (f'(type = \\"applybuff\\" and ability.id in ({dc.ids(dc.AURA)})) '
            f'or (type = \\"damage\\" and ability.id in ({dc.ids(dc.DMG)})) '
            f'or (type = \\"heal\\" and ability.id = {SELF_MENDING}) '
            f'or (type = \\"applydebuff\\" and ability.id = {ECHO_CURSE})')
    return (f'one: events(fightIDs: [{fid}], dataType: All, limit: 10000, filterExpression: "{expr}") '
            '{ data nextPageTimestamp }')


def tot(fid):
    return (f'tot: table(fightIDs: [{fid}], dataType: DamageDone, '
            f'filterExpression: "ability.id in ({dc.ids(dc.DMG)}, {dc.LINGER})")')


def short(v, n=1200):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f" ...[{len(s)} chars]"


def tally(rows):
    """{(source, type, ability): [events, amount, absorbed]}"""
    out = {}
    for e in rows or []:
        c = out.setdefault((e.get("sourceID"), e.get("type"), e.get("abilityGameID")), [0, 0, 0])
        c[0] += 1
        c[1] += int(e.get("amount") or 0)
        c[2] += int(e.get("absorbed") or 0)
    return out


def show(t, roster):
    for (sid, typ, ab), (n, amt, ab2) in sorted(t.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]), str(kv[0][2]))):
        print(f"       {sid} {roster.get(sid, '?')}: {typ} {NAMES.get(ab, ab)}: {n} events"
              + (f", amount {amt:,}" if amt else "") + (f", absorbed {ab2:,}" if ab2 else ""))


def main():
    client = WCLClient(verbose=True)

    def spent():
        # a bare reading: rateLimitData alone, costing nothing, taken AFTER the request it measures
        d = client.query("{ rateLimitData { limitPerHour pointsSpentThisHour pointsResetIn } }", est_cost=0.1)
        return (d.get("rateLimitData") or {}).get("pointsSpentThisHour")

    def rost(code):
        d = client.query('{ reportData { r: report(code: "' + code + '") { masterData { actors(type: "Player") { id name subType } } } } }', est_cost=1.0)
        return {a.get("id"): f"{a.get('name')}/{a.get('subType')}"
                for a in ((((d.get("reportData") or {}).get("r") or {}).get("masterData") or {}).get("actors") or [])}

    print("[one] ===== part 1: `one` beside the separate requests, on fights already asked")
    for code, fid in A_FIGHTS:
        roster = rost(code)
        q = '{ reportData { r: report(code: "' + code + '") { ' + one(fid) + " " + dc.body("A", fid) + ' } } }'
        try:
            d = client.query(q, est_cost=6.0)
        except Exception as e:
            print(f"\n[one] {code}#{fid}: REFUSED {type(e).__name__}: {str(e)[:400]}")
            continue
        r = (d.get("reportData") or {}).get("r") or {}
        rows = (r.get("one") or {}).get("data") or []
        t1 = tally(rows)
        sep = tally(((r.get("bf") or {}).get("data") or []) + ((r.get("dm") or {}).get("data") or []))
        keys_sep = {k: v[:2] for k, v in sep.items()}
        keys_one = {k: v[:2] for k, v in t1.items() if k[1] in ("applybuff", "damage")}
        types = {}
        for e in rows:
            types[e.get("type")] = types.get(e.get("type"), 0) + 1
        print(f"\n[one] ===== {code}#{fid}: one {len(rows)} rows {dc.size(rows):,} B next {(r.get('one') or {}).get('nextPageTimestamp')}; "
              f"types {types}; errors {d.get('_errors')}")
        print(f"     same as the separate buff and damage requests: {keys_sep == keys_one}"
              + ("" if keys_sep == keys_one else f"; only separate {sorted(set(keys_sep) - set(keys_one), key=str)[:8]}; only one {sorted(set(keys_one) - set(keys_sep), key=str)[:8]}"))
        extra = {k: v for k, v in t1.items() if k[1] not in ("applybuff", "damage")}
        print(f"     rows of other types (Self-Mending heals, Echoes curses): {len(extra)} player-ability pairs")
        show(extra, roster)
        tt = {e.get("id"): e.get("total") for e in dc.entries(r.get("tot"))}
        for sid in sorted(tt, key=str):
            dsum = sum(v[1] for k, v in t1.items() if k[0] == sid and k[1] == "damage")
            dabs = sum(v[2] for k, v in t1.items() if k[0] == sid and k[1] == "damage")
            print(f"       {sid} {roster.get(sid, '?')}: table total {tt[sid]:,}; events amount {dsum:,} (+absorbed {dabs:,}); "
                  f"left for Lingering {tt[sid] - dsum - dabs:,}")
        if rows:
            print(f"     keys of a buff row {sorted(next((e for e in rows if e.get('type') == 'applybuff'), {}))}")
            print(f"     keys of a damage row {sorted(next((e for e in rows if e.get('type') == 'damage'), {}))}")

    print("\n[one] ===== part 2: cold cost, each read after its own request")
    fresh = [p for p in dc.picks(60) if p[0] not in ASKED][-6:]
    for i, (code, fid, when, region, key) in enumerate(fresh):
        s0 = spent()
        roster = rost(code)
        s1 = spent()
        body = (one(fid) + " " + tot(fid)) if i < 3 else one(fid)
        try:
            d = client.query('{ reportData { r: report(code: "' + code + '") { ' + body + ' } } }', est_cost=4.0)
        except Exception as e:
            print(f"\n[one] {code}#{fid}: REFUSED {type(e).__name__}: {str(e)[:400]}")
            continue
        s2 = spent()
        r = (d.get("reportData") or {}).get("r") or {}
        rows = (r.get("one") or {}).get("data") or []
        print(f"\n[one] ===== {'one + tot' if i < 3 else 'one alone'} {code}#{fid} {when} {region} +{key}: "
              f"{None if None in (s1, s2) else round(s2 - s1, 2)} points (roster {None if None in (s0, s1) else round(s1 - s0, 2)}); "
              f"one {len(rows)} rows {dc.size(rows):,} B next {(r.get('one') or {}).get('nextPageTimestamp')}; "
              f"tot {dc.size(r.get('tot')):,} B; errors {d.get('_errors')}")
        show(tally(rows), roster)
        for e in dc.entries(r.get("tot")):
            print(f"       table tot {e.get('id')} {e.get('name')}: {e.get('total'):,}")

    print("\n[one] ===== part 3: healing abilities that look like a rune, two fights")
    for code, fid in A_FIGHTS[1:3]:
        f = f"fightIDs: [{fid}]"
        q = ('{ reportData { r: report(code: "' + code + '") { '
             f'h: table({f}, dataType: Healing, viewBy: Ability) '
             f'd: table({f}, dataType: DamageDone, viewBy: Ability) '
             '} } }')
        d = client.query(q, est_cost=3.0)
        r = (d.get("reportData") or {}).get("r") or {}
        for alias, label in (("h", "healing"), ("d", "damage")):
            ent = dc.entries(r.get(alias))
            hits = [e for e in ent if LOOKS.search(str(e.get("name") or ""))
                    or any(LOOKS.search(str(s.get("name") or "")) for s in (e.get("subentries") or []) if isinstance(s, dict))]
            print(f"\n[one] {code}#{fid} {label}: {len(ent)} abilities, {len(hits)} look like a rune")
            for e in hits:
                print(f"       {e.get('name')} guid {e.get('guid')} total {e.get('total')}; subentries "
                      + short([{k: s.get(k) for k in ('name', 'guid', 'total')} for s in (e.get('subentries') or []) if isinstance(s, dict)]))
    print(f"\n[one] spent this hour at the end: {QUOTA.spent:.0f} of {QUOTA.limit:.0f}")


if __name__ == "__main__":
    main()
