#!/usr/bin/env python3
"""Does the collector's own request, with the Omnium Folio in it, work for a whole batch?

The diagnostics before this asked one fight per request. The collector asks eight runs per request, each under
its own alias. This sends exactly what the collector would send, built by fetch_data.batch_query from fights
marked for the Folio, and reads the answer through the collector's own parse_node:

  batch 1   eight plain runs (Summary + the Folio's two sub-queries)
  batch 2   eight bundled runs (the six-table execution bundle + the Folio's two sub-queries)

For each batch it prints: the seconds the request took (the client gives up at 120), the bytes of the answer,
the points it cost (a bare quota reading after the request), the GraphQL errors, and per run what parse_node
made of it: player rows, gear records, records carrying a Folio, how many of those show a stat rune, the event
rows and whether the page was cut. Then the event rows of the whole batch by type and spell id (the request
asks three heal ids and a curse no earlier diagnostic asked as events), the most rows any run returned, and the
collector's own tally (fetch_data.FOLIO_TALLY).

The sixteen fights are already journaled; nothing here writes a journal. Read-only, about 130 points. Dispatch
it away from the hourly refresh.
"""
import json
import pathlib
import sys
import time

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from wcl_client import WCLClient, QUOTA  # noqa: E402
import execution as ex  # noqa: E402
import fetch_data as fd  # noqa: E402
import folio  # noqa: E402

CSV = ROOT / "data" / "mythic_runs.csv.gz"
PATCH_US = pd.Timestamp("2026-12-01T15:00:00Z")
# every report an earlier Folio diagnostic asked
ASKED = {"A1zyPvHxwrdNjbZR", "7k42h6mjGKzFpXdR", "G3v8cmh946rwZYKJ", "m7fTQMP1ZN96WA28", "QW3NPq8kMBzjvd1D",
         "tpZcr1RvnGwFHNPW", "4KG7maYnWHxgv2dT", "pW6aCn4jwvXcBMfN", "yw9HdM7BJ3RCtkrV", "m4Hyf63WnPqhdACg",
         "KpQ6APf1qdvRBL2n", "74akBtN8X9hFmDqA", "cp2qk6tNngQd4VPK", "3ZRybt8xh6qLDJcQ", "12C3GfTbyLdNYZVr",
         "1GPWczC3hn8qBH6Y", "VwcDzRCgW62Q4maj", "AQZyDX1L3cjvx24G", "RQNC3c8vthpgVYA1", "jNfv7zHnc24Lwp1m",
         # this diagnostic's own first run (47531227595)
         "YPC6cyR8dAQa7Xwt", "6g8YMfCLRjcDtydA", "x9WajkJc26zfYwZm", "9qmpr1G47wYBQTax", "76wxfd1Dc8rYnFB3",
         "dJXPwAYnrN3yCW7R", "JVHpah4Xy9BtD6CN", "xhaCZ3fBpjVYzbGg", "wYbaX8WJky4r2vgj", "cwYyDhBj1WJZ6TRr",
         "93KRrt47pcG8vbm1", "69RgPDdFHANaGbK2", "wqaN9Z8BtmGfR2zn", "DPJNQZ12xW3VTnXL", "LQZANB8nKGvC7q4a",
         "8xVXp2NZk3YhPy4H"}


class _Hero:
    def resolve(self, tree):
        return ""


def picks(n):
    df = pd.read_csv(CSV)
    df["t"] = pd.to_datetime(df["started_at"], unit="ms", utc=True, errors="coerce")
    df = df.dropna(subset=["t"])
    df = df[df["region"].isin(["US", "EU"]) & (df["key_level"] >= 14) & (df["t"] >= PATCH_US + pd.Timedelta(days=1, hours=12))]
    df = df[~df["report_code"].isin(ASKED)].sort_values("t")
    out = []
    for (code, fid), g in df.groupby(["report_code", "fight_id"], sort=False):
        r = g.iloc[0]
        out.append({"code": code, "fid": int(fid), "dungeon": r["dungeon"], "key_level": int(r["key_level"]),
                    "region": r["region"], "score": float(r["score"]) if pd.notna(r.get("score")) else None,
                    "medal": r.get("medal") if isinstance(r.get("medal"), str) else None,
                    "affixes": [int(a) for a in str(r.get("affixes") or "").split("|") if a.strip().isdigit()],
                    "start_time": int(r["started_at"]),
                    "rank_duration_ms": int(float(r["keystone_s"]) * 1000) if pd.notna(r.get("keystone_s")) else None,
                    "specs": [ex.spec_key(c, s) for c, s in zip(g["class"], g["spec"])],
                    "_when": r["t"].strftime("%Y-%m-%dT%H:%MZ")})
    seen, uniq = set(), []
    for f in reversed(out):                      # newest first, one fight per report
        if f["code"] not in seen:
            seen.add(f["code"])
            uniq.append(f)
    return uniq[:n]


def main():
    fd.LISTS = ex.load_lists(fetch=False, log=lambda *_: None)
    fights = picks(16)
    if len(fights) < 16:
        sys.exit(f"[batch] the seed holds only {len(fights)} untouched fights")
    client = WCLClient(verbose=True)

    def spent():
        d = client.query("{ rateLimitData { limitPerHour pointsSpentThisHour pointsResetIn } }", est_cost=0.1)
        return (d.get("rateLimitData") or {}).get("pointsSpentThisHour")

    fd.FOLIO_TALLY.clear()
    for label, batch, bundle in (("plain", fights[:8], False), ("bundled", fights[8:], True)):
        for f in batch:
            f["_bundle"], f["_folio"] = bundle, True
        q = fd.batch_query(batch)
        est = fd.batch_est_cost(batch)
        s0 = spent()
        t0 = time.time()
        try:
            data = client.query(q, est_cost=est)
        except Exception as e:
            print(f"\n[batch] ===== {label}: REFUSED after {time.time() - t0:.1f}s {type(e).__name__}: {str(e)[:600]}")
            continue
        dt = time.time() - t0
        s1 = spent()
        rep = data.get("reportData") or {}
        errs = data.get("_errors") or []
        size = len(json.dumps(rep, ensure_ascii=False, separators=(",", ":")))
        print(f"\n[batch] ===== {label}: 8 runs in one request of {len(q):,} characters: {dt:.1f}s, answer {size:,} B, "
              f"{None if None in (s0, s1) else round(s1 - s0, 2)} points (reserved {est:.1f}); {len(errs)} GraphQL errors")
        for e in errs[:6]:
            print(f"     error at {e.get('path')}: {str(e.get('message'))[:200]}")
        by_type, most = {}, 0
        for i, f in enumerate(batch):
            node = rep.get(f"a{i}")
            if not node or not node.get("table"):
                print(f"     a{i} {f['code']}#{f['fid']} {f['_when']} +{f['key_level']}: NO SUMMARY (node {type(node).__name__})")
                continue
            evn = node.get(folio.EVENTS)
            rows_n = len(evn.get("data") or []) if isinstance(evn, dict) else None
            most = max(most, rows_n or 0)
            for e in (evn.get("data") or []) if isinstance(evn, dict) else ():
                if isinstance(e, dict):
                    k = (str(e.get("type")), e.get("abilityGameID"))
                    by_type[k] = by_type.get(k, 0) + 1
            cut = evn.get("nextPageTimestamp") if isinstance(evn, dict) else None
            try:
                rows, gear = fd.parse_node(f, node, _Hero(), {})
            except Exception as e:
                print(f"     a{i} {f['code']}#{f['fid']}: parse_node RAISED {type(e).__name__}: {e}")
                continue
            fol = [g["folio"] for g in gear if "folio" in g]
            stat = sum(1 for r in fol if folio.stat_rune(r) is not None)
            core = sum(1 for r in fol if any(k in (r.get("d") or {}) for k in ("1286970", "1286716"))
                       or any(k in (r.get("h") or {}) for k in ("1263002", "1286721")))
            print(f"     a{i} {f['code']}#{f['fid']} {f['_when']} {f['region']} +{f['key_level']}: {len(rows)} rows, "
                  f"{len(gear)} gear records, {len(fol)} with a Folio, {stat} show a stat rune, {core} a core rune; "
                  f"exec {rows[0].get('exec')}; events {rows_n} rows, next page {cut}; "
                  f"table {'yes' if isinstance(node.get(folio.TABLE), dict) else node.get(folio.TABLE)}")
            if i == 0 and fol:
                print(f"        first record: {json.dumps(fol[0])}")
        print(f"     most event rows in one run: {most:,} of a page of {folio.EVENT_LIMIT:,}")
        print("     event rows of the batch by type and spell: "
              + ", ".join(f"{t} {a}: {n:,}" for (t, a), n in sorted(by_type.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))))
    print(f"\n[batch] the collector's tally: {dict(fd.FOLIO_TALLY)}")
    print(f"[batch] spent this hour at the end: {QUOTA.spent:.0f} of {QUOTA.limit:.0f}")


if __name__ == "__main__":
    main()
