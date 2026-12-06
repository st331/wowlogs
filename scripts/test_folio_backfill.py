#!/usr/bin/env python3
"""The Omnium Folio's backfill (scripts/folio_backfill.py), driven through its real run() with a faked fetch.

Owner, 2026-12-06: "do the backfill." It asks runs a second time, which the owner's standing rule forbids, so
what this test holds is mostly what the backfill may NOT do: ask a run outside the reset it was ordered in, ask
a run a third time, write anything but gear records, reach the hour's ceiling, outlast its minutes, go on when
its requests bring nothing, or fail the hourly run.

  1. the switch: off unless the file says exactly which runs are in scope and until when
  2. selection: journaled OK, in scope by the region's own instant (the region read from the export), no Folio
     yet, not marked; highest key first
  3. one run of the stage: what is sent and reserved, what is journaled (one record per player with the Folio
     and nothing else), what is left alone (the journaled gear records, players, summaries_done, the summary
     stage's tallies), the health lines
  4. never a third time: OK, FAILED and three TRYs; a parse error marks nothing
  5. the stops: the probe, two lost in a row, the reserve under the ceiling, the minutes, the cap, the stop
     signal, a paused or tripped Folio; a batch of reports that are gone is neither proof nor loss
  6. nothing is counted twice: the builder's trait union sees no new record with talents
  7. the builder reads the Folio off the journal the backfill wrote, and the player's gear off the record that
     was there before; the gear export keeps that record and puts the Folio onto it
  8. fetch_data.main() calls it after the summary stage, inside try/except; the committed switch names the
     reset instants the builder computes for the day it was ordered
"""
import inspect
import json
import os
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import execution as ex                       # noqa: E402
import fetch_data as fd                      # noqa: E402
import folio                                 # noqa: E402
import folio_backfill as fb                  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "scripts" / "fixtures" / "bundle_shape_f.json"
fails = 0


def check(cond, msg):
    global fails
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


class _Hero:
    def resolve(self, tree):
        return "Hero"


rd = json.loads(FIXTURE.read_text())["data"]["reportData"]
fd.LISTS = ex.load_lists(fetch=False, log=lambda *_: None)
table = json.loads(json.dumps(rd["a0"]["table"]))
PARTY = [162, 165, 230, 163, 231]
# the fixture's players carry no combatantInfo: give four of the five gear and talents, so a journaled record has
# something a re-fetched copy could lose; the healer stays without (the 3% of rows a report gives no gear for)
for _role, _ps in table["data"]["playerDetails"].items():
    for _n, _p in enumerate(_ps):
        if _role != "healers":
            _p["combatantInfo"] = {"gear": [{"id": 1000 + _p["id"], "itemLevel": 344}, {"id": 2000 + _p["id"], "itemLevel": 341}],
                                   "talentTree": [{"id": 11, "rank": 1}], "specID": 260}


def ev(src, typ, ab, **kw):
    return {"timestamp": 1, "type": typ, "sourceID": src, "targetID": 7, "abilityGameID": ab, "fight": 8, **kw}


ROWS = [ev(162, "applybuff", 1287772)] * 3 + [ev(162, "damage", 1286970, amount=100)] + [ev(165, "applybuff", 1287771)] * 5
TABLE = {"data": {"entries": [{"id": 162, "name": "Cuteholy", "total": 1000}]}}
MS = lambda iso: fb._iso_ms(iso)             # noqa: E731
SINCE = {"US": "2026-12-01T15:00:00Z", "EU": "2026-12-02T04:00:00Z", "*": "2026-12-02T23:00:00Z"}
NOW_S = MS("2026-12-06T08:00:00Z") / 1000.0

# --- 1. the switch -------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    sw = pathlib.Path(tmp) / "folio_backfill.json"
    good = {"since": SINCE, "until": "2026-12-08T15:00:00Z", "minutes": 6, "max_runs": 240, "reserve": 2000}

    def m(doc, env=None, now=NOW_S):
        sw.write_text(doc if isinstance(doc, str) else json.dumps(doc))
        return fb.mode(now, sw, env if env is not None else {})
    got = m(good)
    check(got is not None and got["since"] == {k: MS(v) for k, v in SINCE.items()} and got["minutes"] == 6.0 and got["max_runs"] == 240
          and got["reserve"] == 2000.0, "switch: the file's scope, minutes, cap and reserve")
    check(fb.mode(NOW_S, pathlib.Path(tmp) / "absent.json", {}) is None and m("{not json") is None and m([1]) is None,
          "switch: no file, a file that is not JSON, or not an object -> off")
    check(m({**good, "since": {}}) is None and m({k: v for k, v in good.items() if k != "since"}) is None
          and m({**good, "since": {"US": "yesterday"}}) is None and m({**good, "since": {"US": SINCE["US"], "EU": None}}) is None,
          "switch: no scope, or one instant that cannot be read -> off, no scope is guessed")
    check(m({k: v for k, v in good.items() if k != "until"}) is None and m({**good, "until": "2026-12-06T07:59:59Z"}) is None
          and m({**good, "until": "2026-12-06T08:00:01Z"}) is not None, "switch: off without an end, and after it")
    for flag in ("off", "OFF", " 0 ", "false", "no", "paused"):
        check(m(good, {"FOLIO_BACKFILL": flag}) is None, f"switch: FOLIO_BACKFILL={flag!r} -> off")
    check(m(good, {"FOLIO_BACKFILL": "on"}) is not None, "switch: any other value of FOLIO_BACKFILL leaves the file in force")
    d = m({"since": SINCE, "until": good["until"]})
    check(d["minutes"] == fb.MINUTES and d["max_runs"] is None and d["reserve"] == fb.RESERVE, "switch: defaults for minutes, cap and reserve")
    d = m({**good, "minutes": 500, "max_runs": 0, "reserve": 10})
    check(d["minutes"] == fb.MINUTES and d["max_runs"] is None and d["reserve"] == fb.RESERVE,
          "switch: minutes past the most allowed, a cap under 1, a reserve under the Folio's own -> the defaults")
    d = m({**good, "minutes": True, "max_runs": 2.5, "reserve": "all"})
    check(d["minutes"] == fb.MINUTES and d["max_runs"] is None and d["reserve"] == fb.RESERVE, "switch: values of the wrong type -> the defaults")

# --- 2. selection ---------------------------------------------------------------------------------------
since = {k: MS(v) for k, v in SINCE.items()}


def fight(code, start_iso, region="", level=18):
    return {"code": code, "fid": 8, "dungeon": "Den of Nalorakk", "key_level": level, "region": region, "score": 400.0,
            "medal": "gold", "affixes": [9, 10], "start_time": int(MS(start_iso)) if start_iso else None,
            "rank_duration_ms": 1_100_000, "specs": []}


F = lambda f: {f"{f['code']}:{f['fid']}": f}     # noqa: E731
check(fb.in_scope(fight("a", "2026-12-01T15:00:00Z", "US"), since) and not fb.in_scope(fight("a", "2026-12-01T14:59:59Z", "US"), since),
      "scope: a US run from its reset instant on, not a second before")
check(fb.in_scope(fight("a", "2026-12-02T04:00:00Z", "EU"), since) and not fb.in_scope(fight("a", "2026-12-02T03:59:00Z", "EU"), since)
      and fb.in_scope(fight("a", "2026-12-02T23:00:00Z", "CN"), since) and not fb.in_scope(fight("a", "2026-12-02T22:59:00Z", "KR"), since),
      "scope: EU by its own instant; every other region by the instant under \"*\"")
check(not fb.in_scope(fight("a", "2026-12-02T22:59:00Z"), since) and fb.in_scope(fight("a", "2026-12-02T23:00:00Z"), since),
      "scope: a run whose region is not known is held to the latest instant")
check(fb.in_scope(fight("a", "2026-12-01T16:00:00Z"), since, "US") and not fb.in_scope(fight("a", "2026-12-01T16:00:00Z", "US"), since, "EU"),
      "scope: the region read from the export decides, over the listing's own")
check(not fb.in_scope(fight("a", None, "US"), since) and not fb.in_scope({**fight("a", None), "start_time": True}, since)
      and not fb.in_scope({**fight("a", None), "start_time": float("nan")}, since), "scope: a run with no start time is never in scope")
fights = {}
for f in (fight("HighNew", "2026-12-04T10:00:00Z", "US", 22), fight("HighOld", "2026-12-03T10:00:00Z", "US", 22),
          fight("LowNew", "2026-12-05T10:00:00Z", "US", 12), fight("NotDone", "2026-12-04T10:00:00Z", "US", 25),
          fight("Marked", "2026-12-04T10:00:00Z", "US", 25), fight("TooOld", "2026-11-30T10:00:00Z", "US", 25),
          fight("ByExport", "2026-12-01T16:00:00Z", "", 20), fight("ExportSaysEU", "2026-12-01T16:00:00Z", "", 24)):
    fights.update(F(f))
ok_done = {k for k in fights if not k.startswith("NotDone")}
sel = fb.select(fights, ok_done, {"Marked:8"}, since, {"ByExport:8": "US", "ExportSaysEU:8": "EU"})
check([f["code"] for f in sel] == ["HighNew", "HighOld", "ByExport", "LowNew"],
      f"select: journaled, unmarked, in scope by the export's region; highest key first, newest first within a level ({[f['code'] for f in sel]})")
check(all(f["_folio"] is True and f["_bundle"] is False and f["_lean"] is False for f in sel) and "_folio" not in fights["HighNew:8"],
      "select: copies marked for the Folio and for no bundle; the summary stage's own dicts are untouched")

# --- the stage harness ----------------------------------------------------------------------------------
sent = []          # (code, marked, bundled, reserved) per run handed to the fake
calls = []         # (start, end) per faked request
SLOW = [0.0]
COST = [0.0]       # points a served run adds to the account's spend (the client reads it off every response)
state = {"lose": set(), "nofolio": set(), "gone": set(), "strip": set(), "uniform": False}


def fake_fetch(batch):
    t0 = time.monotonic()
    if any(f["code"] in state["strip"] for f in batch):
        for f in batch:                              # what a worker does once the Folio is failing
            f["_folio"] = False
    rep, errs = {}, fd.AliasErrors()
    for i, f in enumerate(batch):
        sent.append((f["code"], bool(f.get("_folio")), bool(f.get("_bundle")), fd.batch_est_cost([f])))
        c = f["code"]
        if c in state["gone"]:
            rep[f"a{i}"] = None
            errs[f"a{i}"] = "This report does not exist."
            errs.top.add(f"a{i}")
        elif c in state["nofolio"] or not f.get("_folio"):
            rep[f"a{i}"] = {"table": table, folio.EVENTS: None, folio.TABLE: None} if f.get("_folio") else {"table": table}
            if f.get("_folio"):
                errs[f"a{i}"] = "Internal server error"
        else:
            rep[f"a{i}"] = {"table": table, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE}
    if SLOW[0]:
        time.sleep(SLOW[0])
    fd.QUOTA.spent += COST[0] * len(batch)
    calls.append((t0, time.monotonic()))
    if any(f["code"] in state["lose"] for f in batch):
        return batch, None, {}, 0.0
    return batch, rep, errs, 0.0


saved = {k: getattr(fd, k) for k in ("ROOT", "PROCESSED", "SUMMARIES_DONE", "GEAR_FILE", "PLAYERS_FILE", "CSV_FILE", "_fetch_batch", "STOP")}
qsaved = (fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline)
psaved, hsaved = folio.PAUSE_FILE, fd.fetch_summaries.hero
SW = {"since": since, "until": "2026-12-08T15:00:00Z", "minutes": 5.0, "max_runs": None, "reserve": 1500.0, "note": None}
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    folio.PAUSE_FILE = tp / "folio.paused"
    fd.ROOT, fd.PROCESSED = tp, tp / "processed"
    fd.PROCESSED.mkdir()
    fd.SUMMARIES_DONE, fd.GEAR_FILE = fd.PROCESSED / "summaries_done.txt", fd.PROCESSED / "gear.jsonl"
    fd.PLAYERS_FILE, fd.CSV_FILE = fd.PROCESSED / "players.jsonl", tp / "mythic_runs.csv.gz"
    fd.fetch_summaries.hero = _Hero()
    fd._fetch_batch = fake_fetch
    os.environ.pop("FOLIO", None)
    os.environ.pop("FOLIO_BACKFILL", None)
    MARK = fd.PROCESSED / fb.MARKERS_NAME

    def journal(fs):
        """Journal runs as the summary stage did before the Folio existed: OK, gear records without it."""
        with fd.GEAR_FILE.open("a") as gh, fd.SUMMARIES_DONE.open("a") as dh:
            for f in fs:
                _rows, gear = fd.parse_node(dict(f), {"table": table}, fd.fetch_summaries.hero, {})
                for g in gear:
                    gh.write(json.dumps(g, ensure_ascii=False) + "\n")
                dh.write(f"{f['code']}:{f['fid']}\tOK\n")

    def go(fs, spent=3700.0, switch=None, observed=True, **over):
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = 18000.0, 0.7, float(spent), 0.0, observed, None
        sent.clear()
        calls.clear()
        fd._OUTPUTS.clear()
        fd.FOLIO_TALLY.clear()
        fd.FOLIO_TALLY.update(players=905, events=181)
        fd.FOLIO_RUN.update(paused=0, asked=181, held=0, lost=0, answered=181, unsent=0, hot=0, tripped=0, why="")
        fd.FOLIO_RUN.update(over)
        rec = fb.run({f"{f['code']}:{f['fid']}": f for f in fs}, NOW_S, dict(SW, **(switch or {})), log=lambda *a, **k: None)
        hp = fd.PROCESSED / "fetch_health.txt"
        health = dict(line.split("=", 1) for line in hp.read_text().splitlines() if "=" in line) if hp.exists() else {}
        return rec, health

    gear_lines = lambda: [json.loads(x) for x in fd.GEAR_FILE.read_text().splitlines()]      # noqa: E731
    marks = lambda: [x.split("\t") for x in MARK.read_text().splitlines()] if MARK.exists() else []   # noqa: E731
    try:
        # --- 3. one run of the stage ---
        A = [fight(f"GoodRun{i:09d}", "2026-12-04T10:00:00Z", "US", 20 - i) for i in range(3)]
        OLD = fight("OldReset00000001", "2026-11-30T10:00:00Z", "US")
        FAILED = fight("FailedRun0000001", "2026-12-04T10:00:00Z", "US")
        HAS = fight("HasFolio00000001", "2026-12-05T16:00:00Z", "US")
        journal(A + [OLD])
        with fd.SUMMARIES_DONE.open("a") as dh:
            dh.write("FailedRun0000001:8\tFAILED\tThis report does not exist.\n")
        _r, hg = fd.parse_node(dict(HAS, _folio=True), {"table": table, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE},
                               fd.fetch_summaries.hero, {})
        with fd.GEAR_FILE.open("a") as gh, fd.SUMMARIES_DONE.open("a") as dh:
            for g in hg:
                gh.write(json.dumps(g, ensure_ascii=False) + "\n")
            dh.write("HasFolio00000001:8\tOK\n")
        before = gear_lines()
        done_before = fd.SUMMARIES_DONE.read_text()
        ALL = A + [OLD, FAILED, HAS]
        rec, h = go(ALL)
        check([s[0] for s in sent] == [f["code"] for f in A] and all(s[1] and not s[2] and s[3] == 2.6 + 3.5 for s in sent),
              f"stage: only the reset's journaled runs without a Folio are sent, each with the Folio, no bundle, 6.1 points reserved ({[s[0] for s in sent]})")
        after = gear_lines()
        new = after[len(before):]
        orig = {(g["report_code"], g["character"]): g for g in before}
        had = [g for g in new if (g["report_code"], g["character"]) in orig]
        ident = ("report_code", "fight_id", "character", "server", "class", "spec", "actor")
        check(after[:len(before)] == before and len(new) == 15 and all(isinstance(g.get("folio"), dict) for g in new),
              "stage: the gear journal is appended to, never rewritten: one new record per player, each with the Folio")
        check(all(g["gear"] is None and g["talents"] is None and g["flask"] is None and list(g)[-1] == "folio"
                  and set(g) == set(ident) | {"gear", "talents", "flask", "folio"} for g in new),
              "stage: a new record carries the Folio and nothing else: no gear, no talents, the shape the summary stage writes for a player without gear")
        check(len(had) == sum(1 for g in before if g["report_code"].startswith("GoodRun")) == 12
              and all(all(g[k] == orig[(g["report_code"], g["character"])][k] for k in ident) for g in had)
              and all(orig[(g["report_code"], g["character"])]["gear"] is not None for g in had),
              f"stage: for each of the {len(had)} players with a journaled gear record, the new one names the same player, class, spec and actor")
        check(any(g["folio"].get("a") == {"1287772": 3} and g["folio"].get("t") == 1000 for g in new),
              "stage: the Folio on the record is what folio.parse makes of the answer")
        check(fd.SUMMARIES_DONE.read_text() == done_before and not fd.PLAYERS_FILE.exists() and not (fd.PROCESSED / "runs.jsonl").exists(),
              "stage: summaries_done, the players journal and runs.jsonl are not touched")
        check(sorted(marks()) == sorted([f"GoodRun{i:09d}:8", "OK"] for i in range(3)), "stage: each run that got its Folio is marked OK")
        check(h.get("folio_backfill.on") == "1" and h.get("folio_backfill.candidates") == "3" and h.get("folio_backfill.sent") == "3"
              and h.get("folio_backfill.runs") == "3" and h.get("folio_backfill.players") == "15" and h.get("folio_backfill.left") == "0"
              and h.get("folio_backfill.stop") == "done" and h.get("folio_backfill.lost_batches") == "0" and h.get("folio_backfill.tries") == "0",
              f"stage: the health lines ({ {k: v for k, v in h.items() if k.startswith('folio_backfill.')} })")
        check(dict(fd.FOLIO_TALLY) == {"players": 905, "events": 181} and fd.FOLIO_RUN["asked"] == 181 and fd.FOLIO_RUN["hot"] == 0,
              "stage: the summary stage's own Folio tallies are as they were")
        # --- 4. never a third time ---
        rec, h = go(ALL)
        check(sent == [] and h.get("folio_backfill.stop") == "done" and h.get("folio_backfill.candidates") == "0",
              "again: a second run of the stage finds nothing left and sends nothing")
        MARK.unlink()
        rec, h = go(ALL)
        check(sent == [], "again: with the markers lost, the Folio on the gear journal itself keeps a run from being asked again")
        T = fight("TryRun0000000001", "2026-12-04T11:00:00Z", "US", 25)
        G = fight("GoodAfter0000001", "2026-12-04T12:00:00Z", "US", 24)
        journal([T, G])
        state["nofolio"] = {"TryRun0000000001"}
        n0 = len(gear_lines())
        rec, h = go([T, G])
        check([s[0] for s in sent] == ["TryRun0000000001", "GoodAfter0000001"] and h.get("folio_backfill.tries") == "1"
              and h.get("folio_backfill.runs") == "1" and h.get("folio_backfill.left") == "1" and len(gear_lines()) == n0 + 5
              and ["TryRun0000000001:8", "TRY"] in marks(),
              "again: a run that answers without its Folio is marked TRY and journals nothing; its batch mate is journaled")
        go([T, G])
        rec, h = go([T, G])
        check([s[0] for s in sent] == ["TryRun0000000001"] and sum(1 for x in marks() if x == ["TryRun0000000001:8", "TRY"]) == 3,
              "again: it is asked a second and a third time")
        rec, h = go([T, G])
        check(sent == [] and h.get("folio_backfill.candidates") == "0", "again: after three tries it is given up and never asked again")
        state["nofolio"] = set()
        PF = fight("ParseFail0000001", "2026-12-04T13:00:00Z", "US", 23)
        journal([PF])
        real_parse = fd.parse_node

        def bad_parse(f, node, hero, run_out=None):
            raise KeyError("boom")
        fd.parse_node = bad_parse
        try:
            rec, h = go([PF])
        finally:
            fd.parse_node = real_parse
        check(not any(x[0] == "ParseFail0000001:8" for x in marks()) and h.get("folio_backfill.runs") == "0" and h.get("folio_backfill.left") == "1",
              "again: a parse error marks nothing; the run stays selectable")
        rec, h = go([PF])
        check(h.get("folio_backfill.runs") == "1", "again: and is journaled once the parser works")
        # --- 5. the stops ---
        NQ = 480
        Q = [fight(f"Queue{i:011d}", "2026-12-04T10:00:00Z", "US", 20) for i in range(NQ)]
        journal(Q)
        state["lose"] = {Q[0]["code"]}
        rec, h = go(Q)
        check(len(sent) == 8 and h.get("folio_backfill.stop") == "probe" and h.get("folio_backfill.lost_batches") == "1"
              and not any(x[0].startswith("Queue") for x in marks()) and h.get("folio_backfill.left") == str(NQ),
              f"stops: the first batch goes out alone; lost, the stage ends for the hour with nothing marked ({len(sent)} runs sent of {NQ})")
        state["lose"] = set()
        state["strip"] = {Q[0]["code"]}
        rec, h = go(Q)
        check(len(sent) == 8 and h.get("folio_backfill.stop") == "probe" and h.get("folio_backfill.runs") == "0",
              "stops: a batch a worker sent without the Folio is not an answer: nothing is journaled or marked, the stage ends")
        state["strip"] = set()
        state["lose"] = {Q[i]["code"] for i in range(8, NQ)}                # the probe answers, everything after it is lost
        SLOW[0] = 0.03
        rec, h = go(Q)
        SLOW[0] = 0.0
        n_sent = int(h.get("folio_backfill.sent"))
        check(h.get("folio_backfill.stop") == "lost" and h.get("folio_backfill.runs") == "8" and len(sent) == n_sent
              and 24 <= n_sent <= 8 * (2 * fd.SUMMARY_WORKERS + 3) and h.get("folio_backfill.left") == str(NQ - 8),
              f"stops: two batches in a row without the events end the stage; what no worker had started is taken back, not sent ({n_sent} runs sent of {NQ})")
        check(calls[0][1] <= calls[1][0], "stops: nothing is in flight beside the probe")
        check(not any(x[0].startswith("Queue") and x[1] != "OK" for x in marks()), "stops: a lost run is not marked: the next hour asks it again")
        state["lose"] = set()
        left_q = NQ - 8
        COST[0] = 2.8
        rec, h = go(Q, spent=12600 - 1500 - 48.8 + 0.1)
        check(sent == [] and h.get("folio_backfill.stop") == "budget", "stops: a batch that would come within the reserve of the ceiling is not sent")
        rec, h = go(Q, spent=12600 - 1500 - 48.8 - 0.1)
        left_q -= 8
        check(len(sent) == 8 and h.get("folio_backfill.stop") == "budget" and h.get("folio_backfill.runs") == "8" and h.get("folio_backfill.left") == str(left_q),
              "stops: one batch fits under the reserve, the next does not: one is sent")
        rec, h = go(Q, spent=12600 - 1500 - 600)
        n_b = len(sent)
        left_q -= n_b
        check(h.get("folio_backfill.stop") == "budget" and 0 < n_b < left_q + n_b and fd.QUOTA.spent < 12600 - 1500 + 14 * 48.8
              and fd.QUOTA.spent + 0 < 12600, f"stops: the stage ends with the reserve intact ({n_b} runs sent, {fd.QUOTA.spent:,.0f} of 12,600 spent)")
        COST[0] = 0.0
        rec, h = go(Q, observed=False)
        check(sent == [] and h.get("folio_backfill.stop") == "budget", "stops: without a quota reading nothing is sent")
        rec, h = go(Q, switch={"max_runs": 20})
        left_q -= 20
        check(len(sent) == 20 and h.get("folio_backfill.stop") == "done" and h.get("folio_backfill.selected") == "20" and h.get("folio_backfill.left") == str(left_q),
              "stops: the cap is the most one hourly run sends")
        SLOW[0] = 0.6                                  # the probe alone outlasts the half second the stage is given
        rec, h = go(Q, switch={"minutes": 0.5 / 60})
        SLOW[0] = 0.0
        n_wall = len(sent)
        check(h.get("folio_backfill.stop") == "wall" and 8 <= n_wall < left_q, f"stops: the minutes end the stage ({n_wall} runs sent of {left_q})")
        fd.QUOTA.deadline = None
        left_now = left_q - n_wall
        fd.STOP = True
        rec, h = go(Q)
        fd.STOP = False
        check(sent == [] and h.get("folio_backfill.stop") == "signal", "stops: a stop signal sends nothing")
        rec, h = go(Q, tripped=1)
        check(sent == [] and h.get("folio_backfill.stop") == "tripped", "stops: when the summary stage stopped asking for the Folio this hour, the backfill does not start")
        os.environ["FOLIO"] = "off"
        rec, h = go(Q)
        os.environ.pop("FOLIO")
        check(sent == [] and h.get("folio_backfill.stop") == "paused", "stops: a paused Folio pauses its backfill")
        rec = fb.run({f"{f['code']}:{f['fid']}": f for f in Q}, NOW_S + 10 * 86400, None, log=lambda *a, **k: None)
        fd._OUTPUTS.clear()
        check(rec == {"folio_backfill.stop": "off"}, "stops: with the switch off the stage does nothing and writes no line")
        deadline_case = [f for f in Q]
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed = 18000.0, 0.7, 3700.0, 0.0, True
        fd.QUOTA.deadline = time.time() + 60          # the run's own wall clock is a minute away: the stage keeps two minutes clear of it
        sent.clear()
        rec = fb.run({f"{f['code']}:{f['fid']}": f for f in deadline_case}, NOW_S, dict(SW), log=lambda *a, **k: None)
        fd.QUOTA.deadline = None
        check(sent == [] and rec["folio_backfill.stop"] == "wall", "stops: nothing is sent within two minutes of the run's own deadline")
        GONE = [fight(f"GoneRun{i:09d}", "2026-12-04T10:00:00Z", "US", 30) for i in range(8)]
        journal(GONE)
        state["gone"] = {f["code"] for f in GONE}
        rec, h = go(GONE + Q)
        check(h.get("folio_backfill.failed") == "8" and h.get("folio_backfill.stop") == "done" and int(h.get("folio_backfill.runs")) == left_now
              and sum(1 for x in marks() if x[0].startswith("GoneRun") and x[1] == "FAILED") == 8,
              f"stops: eight reports that are gone at the head are marked FAILED and are neither proof nor loss; the {left_now} runs behind get their Folio")
        rec, h = go(GONE + Q)
        check(sent == [], "stops: a report that is gone is never asked again")
        state["gone"] = set()
        # --- 6. nothing is counted twice ---
        import build_site_data as bsd
        raw_lines = fd.GEAR_FILE.read_bytes().splitlines(keepends=True)
        u_all, u_orig = bsd.TraitUnion(), bsd.TraitUnion()
        for ln in raw_lines:
            u_all.merge_line(ln)
            if b'"gear": null, "talents": null' not in ln:
                u_orig.merge_line(ln)
        check(u_all.records == u_orig.records > 0 and u_all.parsed > u_orig.parsed
              and {k: (dict(v["specid"]), sorted(v["entries"]), dict(v["tn"])) for k, v in u_all.specs.items()}
              == {k: (dict(v["specid"]), sorted(v["entries"]), dict(v["tn"])) for k, v in u_orig.specs.items()},
              f"count: the builder's trait union holds the same {u_all.records:,} records with talents with the backfill's lines as without them")
        # --- 7. the builder reads it ---
        keep = (bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT)
        bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = fd.GEAR_FILE, tp / "absent.gz"
        try:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                gj = bsd.gear_journal_pass(None)
        finally:
            bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = keep
        g_had = had[0]
        k0 = bsd._gear_key(g_had["report_code"], 8, g_had["character"], g_had["server"])
        kold = bsd._gear_key("OldReset00000001", 8, g_had["character"], g_had["server"])
        check(isinstance(gj.folio.get(k0), dict) and gj.folio[k0] == g_had["folio"] and kold not in gj.folio,
              "builder: the journal pass finds the backfilled Folio for the player, and none on a run outside the scope")
        check((gj.meta.get(k0) or {}).get("gear") == orig[(g_had["report_code"], g_had["character"])]["gear"] is not None,
              "builder: the player's gear is still the journaled record's")
        keep_e = (fd.GEAR_CSV,)
        fd.GEAR_CSV = tp / "gear_export.jsonl.gz"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fd.export_gear()
            import gzip
            exp = [json.loads(x) for x in gzip.open(fd.GEAR_CSV, "rt")]
        finally:
            fd.GEAR_CSV = keep_e[0]
        e0 = [r for r in exp if (r["report_code"], r["character"]) == (g_had["report_code"], g_had["character"])]
        check(len(e0) == 1 and e0[0]["gear"] == orig[(g_had["report_code"], g_had["character"])]["gear"] and e0[0].get("folio") == g_had["folio"]
              and len(exp) == len({(r["report_code"], r["fight_id"], r["character"], r["server"]) for r in exp}),
              "export: one record per player; the backfilled player's is the geared one, with the Folio put onto it")
    finally:
        for k, v in saved.items():
            setattr(fd, k, v)
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = qsaved
        folio.PAUSE_FILE, fd.fetch_summaries.hero = psaved, hsaved

# --- 8. the wiring and the committed switch ----------------------------------------------------------------
src = inspect.getsource(fd.main)
i_sum, i_bf = src.index("fetch_summaries(regions, args.limit_fights, regear, release,"), src.index("folio_backfill.run()")
block = src[src.rindex("try:", 0, i_bf):src.index("flush=True)", i_bf)]
check(i_sum < i_bf and "import folio_backfill" in block and "except (Exception, SystemExit) as e:" in block
      and 'if (ROOT / "data" / "folio_backfill.json").exists():\n                        import folio_backfill' in block
      and "::warning::the Omnium Folio backfill failed and was skipped" in block,
      "main: the backfill runs after the summary stage, only while the switch file exists, inside try/except: an exception, a budget stop or the client's exit in it is a warning, never the run's")
check(fb.SWITCH_FILE == fd.ROOT / "data" / "folio_backfill.json", "main and the module read the same switch file")
check(src.index("folio_backfill.run()") < src.rindex("\n    export()\n"), "main: before the export, so the export step is the hourly run's as ever")
check("fetch_summaries.fights = fights" in inspect.getsource(fd.fetch_summaries), "the summary stage leaves its list of runs for the backfill")
committed = ROOT / "data" / "folio_backfill.json"
if committed.exists():
    doc = json.loads(committed.read_text())
    import pandas as pd
    import build_site_data as bsd
    inst = bsd.reset_instants(pd.Timestamp("2026-12-06T08:00:00Z"), ["US", "EU", "CN"])
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")       # noqa: E731
    check(doc.get("since") == {"US": iso(inst["US"]), "EU": iso(inst["EU"]), "*": iso(inst["CN"])},
          f"the committed switch names the reset instants the builder computes for 2026-12-06 ({doc.get('since')})")
    check(fb._iso_ms(doc.get("until")) is not None and fb._iso_ms(doc["until"]) <= fb._iso_ms("2026-12-09T04:00:00Z"),
          "the committed switch ends by itself before the next reset is a day old")
    sw_now = fb.mode(NOW_S, committed, {})
    check(sw_now is not None and sw_now["reserve"] >= 1500 and sw_now["minutes"] <= 10,
          "the committed switch keeps at least 1,500 points clear of the ceiling and takes at most ten minutes of an hourly run")
else:
    print("note: data/folio_backfill.json is not committed; the backfill is off")

print(f"\n{'ALL OK' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
