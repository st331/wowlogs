#!/usr/bin/env python3
"""Where are the test realm's Mythic+ runs on Warcraft Logs, and what does a report there carry?

Owner, 2026-12-21: "add back in a PTR toggle and start reading reports from PTR." The page had a PTR source from
2026-07-27 to 2026-08-19 (zone 56, "Midnight — Mythic+ Season 2 (PTR)"): Warcraft Logs computes no rankings for
a test-realm zone, so the collector listed the zone's reports and read each one's fight list. That zone is
frozen now and the season it tested is the live one (zone 55). This asks what there is to read today, before
anything is built on it:

  1. every zone of the newest expansions: id, name, frozen, its encounters. Which one holds the test realm's
     keystone runs is read off this list, not guessed
  2. for each Mythic+ zone that is not the live one: how many reports it holds in all, in the last 24 days
     (what the live side keeps on disk), in the last 8 days and in the last day; the newest and the oldest
  3. sixteen reports of each such zone (the twelve newest and four from the last page) with their fights:
     dungeon, key level, kill, the timer fields (keystoneTime, keystoneBonus), the in-game rating, the region,
     the game version of the log
  4. whether the leaderboard of a test-realm dungeon answers at all (it did not in July)
  5. for two completed keys: the collector's own Summary request, and whether it comes back with what the
     live side reads from it (composition, damage, deaths, each player's gear and talents)

Read-only, about 60 to 100 points against a ceiling of 12,600 an hour. It writes nothing.
"""
import collections
import datetime
import json
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402
import fetch_data as fd  # noqa: E402

LIVE_ZONE = fd.ZONE_ID
DAY_MS = 86_400_000
MPLUS = re.compile(r"mythic\+|mythic plus|keystone|dungeon", re.I)
TESTY = re.compile(r"ptr|beta|test|alpha", re.I)


def short(v, n=900):
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + f" ...[{len(s)} chars]"


def when(ms):
    if not ms:
        return "?"
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def ask(client, q, cost=3.0, what=""):
    """One exploratory request: a query Warcraft Logs refuses whole comes back as None, with its message printed."""
    try:
        d = client.query(q, est_cost=cost, fail_after=1)
    except RuntimeError as e:
        print(f"   REFUSED {what}: {str(e)[:400]}")
        return None
    for e in (d.get("_errors") or [])[:4]:
        print(f"   partial error {what}: {short(e, 300)}")
    return d


def spent(client, label):
    print(f"   [{label}: {client.spent:.0f} points spent this hour by the account, {client.requests_made} requests by this script]")


def part1(client):
    print("\n=== 1. the zones of the newest expansions")
    d = ask(client, "{ worldData { expansions { id name zones { id name frozen encounters { id name } } } } }", 5, "zones")
    if not d:
        d = ask(client, "{ worldData { expansions { id name zones { id name encounters { id name } } } } }", 5, "zones without frozen")
    exps = ((d or {}).get("worldData") or {}).get("expansions") or []
    exps.sort(key=lambda e: -e["id"])
    cands = []
    for e in exps[:3]:
        print(f" expansion {e['id']} {e['name']}: {len(e.get('zones') or [])} zones")
        for z in sorted(e.get("zones") or [], key=lambda z: -z["id"]):
            enc = z.get("encounters") or []
            mark = ("  <- LIVE" if z["id"] == LIVE_ZONE else "") + ("  [frozen]" if z.get("frozen") else "")
            print(f"   zone {z['id']:>4} {z['name']!r}: {len(enc)} encounters{mark}")
            if MPLUS.search(z["name"]) or TESTY.search(z["name"]):
                print("        " + "; ".join(f"{x['id']} {x['name']}" for x in enc))
                # a zone worth counting: not the live one, and either open or named as a test zone
                if z["id"] != LIVE_ZONE and (not z.get("frozen") or TESTY.search(z["name"])):
                    cands.append(z)
    # the live zone's encounters, for the comparison of ids
    print(" the collector's live encounters: " + "; ".join(f"{k} {v}" for k, v in fd.ENCOUNTERS.items()))
    spent(client, "after part 1")
    cands.sort(key=lambda z: -z["id"])
    if len(cands) > 8:
        print(f" {len(cands)} candidate zones; the 8 with the highest ids are counted: "
              + ", ".join(str(z["id"]) for z in cands[:8]) + "; left out: " + ", ".join(str(z["id"]) for z in cands[8:]))
    return cands[:8]


def page(client, zone, extra="", pg=1, limit=100):
    q = (f'{{ reportData {{ r: reports(zoneID: {zone}{extra}, limit: {limit}, page: {pg}) '
         "{ total per_page current_page last_page has_more_pages "
         "data { code title startTime endTime visibility region { compactName } } } } }")
    d = ask(client, q, 2, f"reports of zone {zone} page {pg}{extra}")
    return ((d or {}).get("reportData") or {}).get("r")


def part2(client, cands, now_ms):
    print("\n=== 2. how many reports each candidate zone holds")
    out = {}
    for z in cands:
        zid = z["id"]
        r = page(client, zid)
        if not r:
            print(f" zone {zid} {z['name']!r}: no answer")
            continue
        data = r.get("data") or []
        print(f" zone {zid} {z['name']!r}: total {r.get('total')}, {r.get('per_page')} a page, last page {r.get('last_page')}, "
              f"more {r.get('has_more_pages')}")
        if data:
            print(f"   newest on page 1: {data[0]['code']} started {when(data[0]['startTime'])}; "
                  f"last on page 1: {data[-1]['code']} started {when(data[-1]['startTime'])}")
            vis = collections.Counter(x.get("visibility") for x in data)
            reg = collections.Counter(((x.get("region") or {}).get("compactName") or "none") for x in data)
            print(f"   page 1 by visibility {dict(vis)}, by region {dict(reg)}")
        recent = {}
        for days in (24, 8, 1):
            rr = page(client, zid, f", startTime: {now_ms - days * DAY_MS}, endTime: {now_ms}", limit=1)
            recent[days] = (rr or {}).get("total")
            print(f"   started in the last {days:>2} days: {rr.get('total') if rr else 'no answer'}")
        last = None
        lp = r.get("last_page") or 1
        if lp > 1:
            last = page(client, zid, pg=lp)
            ld = (last or {}).get("data") or []
            if ld:
                print(f"   oldest (page {lp}): {ld[-1]['code']} started {when(ld[-1]['startTime'])}; {len(ld)} on that page")
            # is a page deep in the list served at all? (the leaderboards stop at page 20)
            for probe in sorted({min(lp, 21), min(lp, 50)} - {1, lp}):
                pr = page(client, zid, pg=probe)
                print(f"   page {probe}: {len((pr or {}).get('data') or [])} reports" + ("" if pr else " (no answer)"))
        out[zid] = {"zone": z, "first": data, "last": (last or {}).get("data") or [], "total": r.get("total") or 0,
                    "recent": recent.get(24) or 0}
    spent(client, "after part 2")
    return out


FIGHTS = ("fights(killType: All) { id encounterID name keystoneLevel keystoneAffixes keystoneTime keystoneBonus kill "
          "rating startTime endTime difficulty averageItemLevel }")


def part3(client, found):
    print("\n=== 3. what the reports hold")
    keys = []
    for zid, f in found.items():
        z = f["zone"]
        known = {x["id"]: x["name"] for x in z.get("encounters") or []}
        codes = [x["code"] for x in f["first"][:12]] + [x["code"] for x in f["last"][-4:]]
        codes = list(dict.fromkeys(codes))
        if not codes:
            continue
        print(f" zone {zid} {z['name']!r}: {len(codes)} reports")
        tally = collections.Counter()
        vers = collections.Counter()
        for i in range(0, len(codes), 8):
            batch = codes[i:i + 8]
            parts = [f'a{j}: report(code: "{c}") {{ code title startTime endTime visibility region {{ compactName }} '
                     f'zone {{ id name }} masterData {{ gameVersion logVersion lang }} {FIGHTS} }}'
                     for j, c in enumerate(batch)]
            d = ask(client, "{ reportData { " + " ".join(parts) + " } }", float(len(batch)), "fight lists")
            if d is None:      # a field the server does not know: ask the fields the July sweep asked
                old = FIGHTS.replace(" name ", " ").replace(" difficulty averageItemLevel", "")
                parts = [f'a{j}: report(code: "{c}") {{ code startTime region {{ compactName }} {old} }}'
                         for j, c in enumerate(batch)]
                d = ask(client, "{ reportData { " + " ".join(parts) + " } }", float(len(batch)), "fight lists, July's fields")
            rd = (d or {}).get("reportData") or {}
            for j, c in enumerate(batch):
                rep = rd.get(f"a{j}")
                if not rep:
                    print(f"   {c}: no answer")
                    continue
                md = rep.get("masterData") or {}
                vers[(md.get("gameVersion"), md.get("logVersion"))] += 1
                fs = rep.get("fights") or []
                ks = [x for x in fs if x.get("keystoneLevel")]
                print(f"   {c} {when(rep.get('startTime'))} region {((rep.get('region') or {}).get('compactName') or 'none')} "
                      f"zone {short(rep.get('zone'), 80)} game {md.get('gameVersion')} log {md.get('logVersion')} "
                      f"lang {md.get('lang')}: {len(fs)} fights, {len(ks)} with a key level, "
                      f"{sum(1 for x in ks if x.get('kill'))} completed | {str(rep.get('title'))[:40]!r}")
                for x in ks[:6]:
                    dur = (x.get("endTime") or 0) - (x.get("startTime") or 0)
                    tally[(x["encounterID"], x["encounterID"] in known)] += 1
                    print(f"        fight {x['id']:>3} enc {x['encounterID']} {x.get('name') or known.get(x['encounterID'], '?')!s:.28} "
                          f"+{x['keystoneLevel']} kill={x.get('kill')} keystoneTime={x.get('keystoneTime')} "
                          f"fightLength={dur} bonus={x.get('keystoneBonus')} rating={x.get('rating')} "
                          f"affixes={x.get('keystoneAffixes')} ilvl={x.get('averageItemLevel')} diff={x.get('difficulty')}")
                    if x.get("kill"):
                        keys.append({"code": c, "fid": x["id"], "enc": x["encounterID"], "zone": zid,
                                     "start": (rep.get("startTime") or 0) + (x.get("startTime") or 0)})
                others = collections.Counter(x["encounterID"] for x in fs if not x.get("keystoneLevel") and x.get("encounterID"))
                if others:
                    print(f"        fights without a key level, by encounter: {dict(others)}")
        print(f"   keystone fights by encounter (id, in the zone's list): {dict(tally)}")
        print(f"   (game version, log version) of the reports: {dict(vers)}")
    spent(client, "after part 3")
    return keys


def part4(client, found):
    print("\n=== 4. does a test-realm dungeon's leaderboard answer")
    for zid, f in found.items():
        enc = (f["zone"].get("encounters") or [])[:1]
        if not enc:
            continue
        e = enc[0]["id"]
        q = (f"{{ worldData {{ a: encounter(id: {e}) {{ name fightRankings(metric: score, bracket: 9, page: 1, leaderboard: LogsOnly) }} "
             f"b: encounter(id: {e}) {{ fightRankings(metric: score, page: 1) }} }} }}")
        d = ask(client, q, 3, f"leaderboard of encounter {e}")
        w = (d or {}).get("worldData") or {}
        for k in ("a", "b"):
            fr = (w.get(k) or {}).get("fightRankings")
            n = len((fr or {}).get("rankings") or []) if isinstance(fr, dict) else None
            print(f"   zone {zid} encounter {e} ({'bracket 9, logs only' if k == 'a' else 'no bracket'}): "
                  f"{'no answer' if fr is None else f'{n} rankings, keys {sorted(fr) if isinstance(fr, dict) else type(fr).__name__}'}"
                  + (f" | {short(fr, 300)}" if fr is not None and not n else ""))
    spent(client, "after part 4")


def part5(client, keys):
    print("\n=== 5. the collector's own Summary request on two completed test-realm keys")
    newest = sorted(keys, key=lambda k: -k["start"])
    pick = newest[:1] + newest[-1:] if len(newest) > 1 else newest
    for k in pick:
        q = fd.batch_query([{"code": k["code"], "fid": k["fid"]}], lists={})
        d = ask(client, q, 3, f"Summary of {k['code']} fight {k['fid']}")
        t = ((((d or {}).get("reportData") or {}).get("a0") or {}).get("table") or {}).get("data")
        if not isinstance(t, dict):
            print(f"   {k['code']} fight {k['fid']}: no Summary table ({short(t, 200)})")
            continue
        print(f"   {k['code']} fight {k['fid']} (zone {k['zone']}, enc {k['enc']}, {when(k['start'])}): keys {sorted(t)}")
        print(f"      totalTime {t.get('totalTime')} itemLevel {t.get('itemLevel')} logVersion {t.get('logVersion')} "
              f"gameVersion {t.get('gameVersion')}")
        comp = t.get("composition") or []
        print(f"      composition: {len(comp)} players: " + "; ".join(
            f"{c.get('name')} {c.get('type')} {[str(s.get('spec')) + '/' + str(s.get('role')) for s in c.get('specs') or []]}" for c in comp))
        print(f"      damageDone {len(t.get('damageDone') or [])} entries, healingDone {len(t.get('healingDone') or [])}, "
              f"deathEvents {len(t.get('deathEvents') or [])}")
        pd = t.get("playerDetails") or {}
        if not isinstance(pd, dict):
            print(f"      playerDetails is {type(pd).__name__}: {short(pd, 300)}")
            pd = {}
        for role, ps in pd.items():
            for p in ps or []:
                ci = p.get("combatantInfo") or {}
                gear = ci.get("gear") or [] if isinstance(ci, dict) else []
                tal = ci.get("talentTree") or [] if isinstance(ci, dict) else []
                print(f"      {role} {p.get('name')} {p.get('type')} server {p.get('server')!r} region {p.get('region')!r} "
                      f"ilvl {p.get('minItemLevel')}-{p.get('maxItemLevel')} specs {[s.get('spec') for s in p.get('specs') or []]}: "
                      f"combatantInfo keys {sorted(ci) if isinstance(ci, dict) else type(ci).__name__}, "
                      f"{len(gear)} gear, {len(tal)} talent nodes, specIDs {ci.get('specIDs') if isinstance(ci, dict) else None}")
                if gear:
                    print("         gear sample: " + short(gear[0], 260))
                if tal:
                    print("         talent sample: " + short(tal[:3], 200))
                break     # one player per role is enough to see the shape
    spent(client, "after part 5")


def live_reference(client):
    """The live zone's newest reports, for the game version a live log carries."""
    r = page(client, LIVE_ZONE, limit=3)
    codes = [x["code"] for x in (r or {}).get("data") or []]
    if not codes:
        print(" the live zone's newest reports: no answer")
        return
    print(f" the live zone {LIVE_ZONE}: total {r.get('total')} reports, last page {r.get('last_page')}")
    parts = [f'a{j}: report(code: "{c}") {{ code startTime region {{ compactName }} masterData {{ gameVersion logVersion }} }}'
             for j, c in enumerate(codes)]
    d = ask(client, "{ reportData { " + " ".join(parts) + " } }", 3, "live reference")
    for j, c in enumerate(codes):
        rep = ((d or {}).get("reportData") or {}).get(f"a{j}") or {}
        md = rep.get("masterData") or {}
        print(f"   live {c} {when(rep.get('startTime'))} region {((rep.get('region') or {}).get('compactName') or 'none')} "
              f"game {md.get('gameVersion')} log {md.get('logVersion')}")


def guarded(name, fn, *a):
    try:
        return fn(*a)
    except Exception as e:      # a diagnostic prints what it has; one part's fault must not hide the next
        import traceback
        print(f"\n!!! {name} stopped: {type(e).__name__}: {e}")
        traceback.print_exc(limit=4, file=sys.stdout)
        return None


def main():
    client = WCLClient(verbose=True)
    now_ms = int(time.time() * 1000)
    print(f"now {when(now_ms)} UTC; live zone {LIVE_ZONE} {fd.ZONE_LABEL!r}")
    cands = guarded("part 1", part1, client)
    if not cands:
        print("\nNO candidate zone: no open Mythic+ zone and no test zone other than the live one in the three newest expansions.")
        guarded("live reference", live_reference, client)
        return
    found = guarded("part 2", part2, client, cands, now_ms) or {}
    # the fight lists are read where there is something recent to read; failing that, the two largest
    live = {z: f for z, f in found.items() if f["first"] and f["recent"]}
    if not live:
        big = sorted((z for z, f in found.items() if f["first"]), key=lambda z: -found[z]["total"])[:2]
        live = {z: found[z] for z in big}
        print(f"\nno candidate zone has a report of the last 24 days; reading the largest instead: {list(live)}")
    print("\n=== 3a. the live zone, for comparison")
    guarded("live reference", live_reference, client)
    keys = guarded("part 3", part3, client, live) or []
    guarded("part 4", part4, client, live)
    guarded("part 5", part5, client, keys)
    print("\ndone")


if __name__ == "__main__":
    main()
