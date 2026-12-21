#!/usr/bin/env python3
"""How much is there to read on the test realm, and do the collector's later stages work on it?

diag_ptr_zone.py (run 50743015273, 2026-12-21) found the zone: 64, "Mythic+ Season 3 (PTR)", eight dungeons,
reports with regions, completed keys with keystoneTime and the in-game rating, keystoneBonus always 0, no
leaderboard ("Invalid raid zone specified."), and a Summary table of the usual shape. It also found the list
endpoint returns no totals (total -1), and keystone runs inside reports filed under another test zone
(66, "Calibration Chamber (PTR)"). This counts, before a sweep is designed:

  A. zone 64's whole report list, page by page: how many reports, by day and by region, and whether the list
     can be bounded in time (startTime / endTime) so a sweep need not walk the whole list every hour
  B. zone 66's list, the newest 1,500 at most
  C. the fight lists of about 150 of zone 64's reports spread over the whole list and of 40 of zone 66's:
     completed keys by day, dungeon, level and region; how often one run is in several reports; how many
     carry a rating; and whether the in-game rating gives the dungeon's timer (a key over time reads
     320 - 15 x over / 0.4, one in time base + 15 x under / 0.4, so each rated run names a par time: if the runs
     of one dungeon agree on it, the timer verdict Warcraft Logs does not give a test zone can be had from them)
  D. three completed keys through the collector's own request and parser (parse_node): the rows and the gear
     records a live run gives; and one of them with the execution bundle and the Omnium Folio asked as the
     live stage asks them

Read-only, about 300 points against a ceiling of 12,600 an hour. It writes nothing.
"""
import collections
import datetime
import json
import pathlib
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient  # noqa: E402
import fetch_data as fd  # noqa: E402
import execution as ex  # noqa: E402
import folio  # noqa: E402

PTR_ZONE = 64
CAL_ZONE = 66
DAY_MS = 86_400_000
ENC = {161195: "Iron Docks", 162811: "Magisters' Terrace", 162874: "Maisara Caverns", 112284: "Sanguine Depths",
       60725: "The Stonecore", 161841: "The Underrot", 63062: "Thraegar's Stand", 162451: "Uldaman: Legacy of Tyr"}
FIGHTS = ("fights(killType: All) { id encounterID keystoneLevel keystoneAffixes keystoneTime keystoneBonus kill "
          "rating startTime endTime averageItemLevel }")


def short(v, n=700):
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + f" ...[{len(s)} chars]"


def when(ms, fmt="%Y-%m-%d %H:%M"):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime(fmt) if ms else "?"


def mmss(ms):
    return f"{int(ms // 60000)}:{(ms % 60000) / 1000:04.1f}"


def ask(client, q, cost=3.0, what=""):
    try:
        d = client.query(q, est_cost=cost, fail_after=2)
    except RuntimeError as e:
        print(f"   REFUSED {what}: {str(e)[:400]}")
        return None
    for e in (d.get("_errors") or [])[:3]:
        print(f"   partial error {what}: {short(e, 300)}")
    return d


def spent(client, label):
    print(f"   [{label}: {client.spent:.0f} points spent this hour by the account, {client.requests_made} requests by this script]")


def list_zone(client, zone, max_pages, extra=""):
    """The zone's report list as far as max_pages: [{code, startTime, endTime, region}], and whether it ended."""
    out, page, ended = [], 1, False
    while page <= max_pages and not ended:
        n = min(5, max_pages - page + 1)
        parts = [f'a{i}: reports(zoneID: {zone}{extra}, limit: 100, page: {page + i}) '
                 "{ has_more_pages current_page data { code startTime endTime region { compactName } } }" for i in range(n)]
        d = ask(client, "{ reportData { " + " ".join(parts) + " } }", float(n), f"zone {zone} pages {page}..{page + n - 1}")
        rd = (d or {}).get("reportData") or {}
        for i in range(n):
            node = rd.get(f"a{i}")
            if not node:
                ended = True
                print(f"   zone {zone} page {page + i}: no answer; the list is taken as ended here")
                break
            for r in node.get("data") or []:
                out.append({"code": r["code"], "start": r.get("startTime") or 0, "end": r.get("endTime") or 0,
                            "region": ((r.get("region") or {}).get("compactName") or "none").upper()})
            if not node.get("has_more_pages"):
                ended = True
                break
        page += n
    return out, ended


def describe(reports, label, now_ms):
    codes = [r["code"] for r in reports]
    print(f" {label}: {len(reports)} reports listed, {len(set(codes))} distinct codes")
    if not reports:
        return
    starts = [r["start"] for r in reports]
    print(f"   started between {when(min(starts))} and {when(max(starts))}")
    for days in (1, 3, 8, 16, 24, 40):
        print(f"   started in the last {days:>2} days: {sum(1 for s in starts if s >= now_ms - days * DAY_MS)}")
    by_day = collections.Counter(when(s, "%m-%d") for s in starts)
    print("   by day: " + " ".join(f"{d}:{n}" for d, n in sorted(by_day.items())))
    print("   by region: " + str(dict(collections.Counter(r["region"] for r in reports).most_common())))
    # is the list in order? a sweep that stops at the first known report needs it to be newest first
    inv = sum(1 for a, b in zip(reports, reports[1:]) if b["start"] > a["start"])
    inv_end = sum(1 for a, b in zip(reports, reports[1:]) if b["end"] > a["end"])
    print(f"   order: {inv} of {len(reports) - 1} neighbours out of start order, {inv_end} out of end order")


def part_a(client, now_ms):
    print("\n=== A. zone 64's report list")
    reports, ended = list_zone(client, PTR_ZONE, 60)
    print(f" the list {'ended' if ended else 'did NOT end within 60 pages'}")
    describe(reports, "zone 64", now_ms)
    # can the list be bounded in time?
    lo, hi = now_ms - 3 * DAY_MS, now_ms - 2 * DAY_MS
    win, _ = list_zone(client, PTR_ZONE, 3, f", startTime: {lo}, endTime: {hi}")
    inside = sum(1 for r in win if lo <= r["start"] <= hi)
    want = sum(1 for r in reports if lo <= r["start"] <= hi)
    over = sum(1 for r in reports if r["start"] <= hi and r["end"] >= lo)
    print(f" bounded to [{when(lo)}, {when(hi)}]: {len(win)} reports, {inside} of them started inside; the whole list has "
          f"{want} that started inside and {over} that overlap the window")
    if win:
        print(f"   the bounded answer spans starts {when(min(r['start'] for r in win))} to {when(max(r['start'] for r in win))}, "
              f"ends {when(min(r['end'] for r in win))} to {when(max(r['end'] for r in win))}")
    spent(client, "after A")
    return reports


def part_b(client, now_ms):
    print("\n=== B. zone 66's report list (the newest 1,500 at most)")
    reports, ended = list_zone(client, CAL_ZONE, 15)
    print(f" the list {'ended' if ended else 'did not end within 15 pages'}")
    describe(reports, "zone 66", now_ms)
    spent(client, "after B")
    return reports


def fight_lists(client, reports, label):
    """[(report, fights)] for the reports given."""
    out = []
    for i in range(0, len(reports), 10):
        batch = reports[i:i + 10]
        parts = [f'a{j}: report(code: "{r["code"]}") {{ code startTime region {{ compactName }} {FIGHTS} }}'
                 for j, r in enumerate(batch)]
        d = ask(client, "{ reportData { " + " ".join(parts) + " } }", float(len(batch)), f"{label} fight lists")
        rd = (d or {}).get("reportData") or {}
        for j, r in enumerate(batch):
            rep = rd.get(f"a{j}")
            if rep:
                out.append((r, rep.get("fights") or [], rep.get("startTime") or r["start"]))
    return out


def par_candidates(keys):
    """Per dungeon: the par times the rated runs name. Over time: rating = 320 - 15 x over / 0.4 (over up to 40%).
    In time: rating = base + 15 x under / 0.4, with base 185 + 15 x level as the test zone of July read."""
    dep, tim = collections.defaultdict(list), collections.defaultdict(list)
    for k in keys:
        r, t, lv = k["rating"], k["ktime"], k["level"]
        if not r or not t:
            continue
        if 305.01 < r <= 320.004:
            dep[k["enc"]].append(t / (1 + (320 - r) / 15 * 0.4))
        elif r > 320.004 and lv >= 10:
            under = (r - (185 + 15 * lv)) / 15 * 0.4
            if -0.0005 <= under <= 0.4:
                tim[k["enc"]].append(t / (1 - max(under, 0.0)))
    return dep, tim


def part_c(client, r64, r66, now_ms):
    print("\n=== C. the fight lists of a sample")
    step = max(1, len(r64) // 150)
    sample = r64[::step][:170]
    got = fight_lists(client, sample, "zone 64")
    print(f" zone 64: {len(got)} of {len(sample)} sampled reports answered (every {step}th of {len(r64)})")
    keys, seen = [], collections.defaultdict(set)
    per_report = collections.Counter()
    all_key_fights = 0
    other_enc = collections.Counter()
    for r, fights, base in got:
        n = 0
        for f in fights:
            if not f.get("keystoneLevel"):
                continue
            all_key_fights += 1
            if f.get("encounterID") not in ENC:
                other_enc[f.get("encounterID")] += 1
                continue
            if not f.get("kill"):
                continue
            n += 1
            k = {"code": r["code"], "fid": f["id"], "enc": f["encounterID"], "level": f["keystoneLevel"],
                 "ktime": f.get("keystoneTime") or 0, "rating": f.get("rating"), "bonus": f.get("keystoneBonus"),
                 "start": base + (f.get("startTime") or 0), "region": r["region"], "ilvl": f.get("averageItemLevel"),
                 "len": (f.get("endTime") or 0) - (f.get("startTime") or 0), "affixes": f.get("keystoneAffixes") or []}
            keys.append(k)
            seen[(k["enc"], k["level"], k["ktime"])].add(r["code"])
        per_report[min(n, 6)] += 1
    print(f"   fights with a key level: {all_key_fights}; completed keys on the zone's dungeons: {len(keys)}; "
          f"on other encounters: {dict(other_enc)}")
    print(f"   completed keys per report (6 = six or more): {dict(sorted(per_report.items()))}")
    uniq = len(seen)
    dup = sum(1 for v in seen.values() if len(v) > 1)
    print(f"   distinct runs by (dungeon, level, keystoneTime): {uniq}; {dup} of them are in more than one sampled report "
          f"(the sample is every {step}th report, so the true share is higher)")
    if got:
        scale = len(r64) / len(got)
        print(f"   scaled to the whole list: about {len(keys) * scale:.0f} completed-key fights before duplicates are collapsed")
    print("   by dungeon: " + str({ENC[e]: n for e, n in collections.Counter(k["enc"] for k in keys).most_common()}))
    print("   by level: " + str(dict(sorted(collections.Counter(k["level"] for k in keys).items()))))
    print("   by region of the report: " + str(dict(collections.Counter(k["region"] for k in keys).most_common())))
    print("   by day: " + " ".join(f"{d}:{n}" for d, n in sorted(collections.Counter(when(k["start"], "%m-%d") for k in keys).items())))
    print(f"   with a rating: {sum(1 for k in keys if k['rating'])} of {len(keys)}; keystoneBonus values: "
          f"{dict(collections.Counter(k['bonus'] for k in keys))}; with a keystoneTime: {sum(1 for k in keys if k['ktime'])}")
    il = [k["ilvl"] for k in keys if k["ilvl"]]
    if il:
        print(f"   average item level of the party: median {statistics.median(il):.1f}, from {min(il):.1f} to {max(il):.1f}")
    aff = collections.Counter(tuple(sorted(k["affixes"])) for k in keys)
    print(f"   affix sets: {dict(aff.most_common(6))}")
    # the rating by level, to see the ladder the rating is built on
    print("   rating by level (min .. max, n), keys with a rating:")
    by_lv = collections.defaultdict(list)
    for k in keys:
        if k["rating"]:
            by_lv[k["level"]].append(k["rating"])
    for lv in sorted(by_lv):
        v = sorted(by_lv[lv])
        hi = [x for x in v if x > 320.004]
        lo = [x for x in v if x <= 320.004]
        print(f"      +{lv}: n={len(v)}  at or under 320: {len(lo)}" + (f" ({lo[0]:.2f} .. {lo[-1]:.2f})" if lo else "")
              + f"  above 320: {len(hi)}" + (f" ({hi[0]:.2f} .. {hi[-1]:.2f})" if hi else ""))
    dep, tim = par_candidates(keys)
    print("   the par time each rated run names, by dungeon (over-time runs first, in-time runs second):")
    pars = {}
    for e in ENC:
        d, t = sorted(dep.get(e, [])), sorted(tim.get(e, []))
        line = f"      {ENC[e]:<24}"
        if d:
            line += f" over: n={len(d)} median {mmss(statistics.median(d))} ({mmss(d[0])} .. {mmss(d[-1])})"
        if t:
            line += f" | in time: n={len(t)} median {mmss(statistics.median(t))} ({mmss(t[0])} .. {mmss(t[-1])})"
        print(line if d or t else line + " no rated run")
        both = d + t
        if both:
            pars[e] = statistics.median(both)
    # does the par so found agree with the rating's own verdict, run by run?
    agree = disagree = 0
    for k in keys:
        if not k["rating"] or not k["ktime"] or k["enc"] not in pars or k["level"] < 10:
            continue
        by_rating = k["rating"] > 320.004
        by_par = k["ktime"] <= pars[k["enc"]] * 1.0005
        if by_rating == by_par:
            agree += 1
        else:
            disagree += 1
            if disagree <= 8:
                print(f"      DISAGREE {k['code']} fight {k['fid']} {ENC[k['enc']]} +{k['level']} time {mmss(k['ktime'])} "
                      f"rating {k['rating']:.2f} par {mmss(pars[k['enc']])}")
    print(f"   keys of +10 and above where the rating's verdict and the found par agree: {agree}, disagree: {disagree}")
    low = [k for k in keys if k["level"] < 10 and k["rating"]]
    for k in low[:12]:
        print(f"      low key {ENC[k['enc']]} +{k['level']} time {mmss(k['ktime'])} rating {k['rating']:.2f}"
              + (f" par {mmss(pars[k['enc']])}" if k["enc"] in pars else ""))
    spent(client, "after C, zone 64")

    step66 = max(1, len(r66) // 40)
    got66 = fight_lists(client, r66[::step66][:40], "zone 66")
    n_rep = n_keys = 0
    for r, fights, base in got66:
        ks = [f for f in fights if f.get("keystoneLevel") and f.get("kill") and f.get("encounterID") in ENC]
        n_rep += bool(ks)
        n_keys += len(ks)
    print(f" zone 66: {len(got66)} sampled reports (every {step66}th of {len(r66)}): {n_rep} hold a completed key on the "
          f"test season's dungeons, {n_keys} such keys in all")
    spent(client, "after C")
    return keys


def part_d(client, keys):
    print("\n=== D. the collector's own request and parser on three completed keys")
    if not keys:
        print(" no completed key in the sample")
        return
    ks = sorted(keys, key=lambda k: k["start"])
    pick = [ks[-1], ks[len(ks) // 2], ks[0]]
    hero = fd.HeroResolver()
    lists = ex.load_lists(fetch=False)
    first = True
    for k in pick:
        fight = {"code": k["code"], "fid": k["fid"], "dungeon": ENC[k["enc"]], "key_level": k["level"],
                 "region": k["region"], "score": k["rating"], "medal": None, "affixes": k["affixes"],
                 "start_time": k["start"], "rank_duration_ms": k["ktime"], "specs": []}
        batch = [dict(fight, _bundle=first, _folio=first)]
        q = fd.batch_query(batch, lists=lists)
        d = ask(client, q, 12.0 if first else 3.0, f"{k['code']} fight {k['fid']}")
        node = ((d or {}).get("reportData") or {}).get("a0")
        print(f" {k['code']} fight {k['fid']} {ENC[k['enc']]} +{k['level']} started {when(k['start'])} region {k['region']}"
              + (" WITH the bundle and the Folio" if first else ""))
        if not isinstance(node, dict):
            print(f"   no node: {short(node, 200)}")
            first = False
            continue
        print(f"   aliases back: " + ", ".join(f"{a}={'null' if v is None else type(v).__name__}" for a, v in node.items()))
        data = (node.get("table") or {}).get("data") if isinstance(node.get("table"), dict) else None
        if isinstance(data, dict):
            pd = data.get("playerDetails") or {}
            for role in ("tanks", "healers", "dps"):
                for p in (pd.get(role) or [])[:1]:
                    ci = p.get("combatantInfo")
                    print(f"   raw {role[:-1]}: keys {sorted(p)}")
                    print(f"      name {p.get('name')!r} server {p.get('server')!r} region {p.get('region')!r} guid {p.get('guid')} "
                          f"type {p.get('type')} specs {short(p.get('specs'), 160)} ilvl {p.get('minItemLevel')}-{p.get('maxItemLevel')}")
                    if isinstance(ci, dict):
                        print(f"      combatantInfo keys {sorted(ci)}: {len(ci.get('gear') or [])} gear, "
                              f"{len(ci.get('talentTree') or [])} talent nodes, specIDs {ci.get('specIDs')}")
                        if ci.get("gear"):
                            print("      gear[0]: " + short(ci["gear"][0], 300))
                            print("      gear item levels: " + str([g.get("itemLevel") for g in ci["gear"]]))
                        if ci.get("talentTree"):
                            print("      talentTree[:3]: " + short(ci["talentTree"][:3], 220))
                    else:
                        print(f"      combatantInfo is {type(ci).__name__}: {short(ci, 120)}")
        try:
            run_out = {}
            rows, gear_rows = fd.parse_node(fight, node, hero, run_out=run_out)
        except Exception as e:      # the question is exactly whether this raises
            print(f"   parse_node RAISED {type(e).__name__}: {e}")
            first = False
            continue
        print(f"   parse_node: {len(rows)} player rows, {len(gear_rows)} gear records")
        for row in rows:
            print("      " + short({c: row.get(c) for c in ("character", "server", "region", "class", "spec", "hero_talent", "role",
                                                             "dps", "deaths", "item_level", "set_counts", "score", "medal",
                                                             "keystone_s", "duration_s", "exec")}, 420))
        if rows:
            print("      all columns of a row: " + ", ".join(rows[0]))
            extra_cols = {c: rows[0].get(c) for c in rows[0] if c not in ("character", "server")}
            print("      first row in full: " + short(extra_cols, 1100))
        for g in gear_rows[:1]:
            gear = g.get("gear") or []
            print(f"      gear record: {len(gear)} items, talents {short(g.get('talents'), 260)}")
            print("      gear[:2]: " + short(gear[:2], 420))
            if "folio" in g:
                print("      folio on the record: " + short(g["folio"], 300))
        print(f"      hero talents resolved: {collections.Counter(r['hero_talent'] for r in rows)}")
        if first:
            print("   run record: " + short(run_out, 500))
            for a in ("interrupts", "dispels", "dmgTaken", "casts", "healing"):
                t = (node.get(a) or {}).get("data") if isinstance(node.get(a), dict) else None
                print(f"      {a}: " + ("not asked or not back" if not isinstance(t, dict) else f"{len(t.get('entries') or [])} entries"))
            ev = node.get(folio.EVENTS)
            print(f"      Folio events: " + ("null" if not isinstance(ev, dict) else f"{len(ev.get('data') or [])} rows, next page {ev.get('nextPageTimestamp')}"))
            if isinstance(ev, dict) and ev.get("data"):
                print("         by ability: " + str(dict(collections.Counter((e.get("type"), e.get("abilityGameID")) for e in ev["data"]).most_common(12))))
            ft = (node.get(folio.TABLE) or {}).get("data") if isinstance(node.get(folio.TABLE), dict) else None
            print(f"      Folio damage table: " + ("null" if not isinstance(ft, dict) else f"{len(ft.get('entries') or [])} entries"))
            print(f"      Folio tally in the parser: {short(dict(fd.FOLIO_TALLY), 300)}")
        first = False
    spent(client, "after D")


def guarded(name, fn, *a):
    try:
        return fn(*a)
    except Exception as e:      # a diagnostic prints what it has; one part's fault must not hide the next
        import traceback
        print(f"\n!!! {name} stopped: {type(e).__name__}: {e}")
        traceback.print_exc(limit=5, file=sys.stdout)
        return None


def main():
    client = WCLClient(verbose=True)
    now_ms = int(time.time() * 1000)
    print(f"now {when(now_ms)} UTC")
    r64 = guarded("part A", part_a, client, now_ms) or []
    r66 = guarded("part B", part_b, client, now_ms) or []
    keys = guarded("part C", part_c, client, r64, r66, now_ms) or []
    guarded("part D", part_d, client, keys)
    print("\ndone")


if __name__ == "__main__":
    main()
