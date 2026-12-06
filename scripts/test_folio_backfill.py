#!/usr/bin/env python3
"""The Omnium Folio's backfill (scripts/folio_backfill.py), driven through its real run() with a faked worker,
and its real worker driven through the real client with scripted replies.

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
  4. every run that is sent is marked, whatever comes back, and none is asked hour after hour: OK and FAILED
     are final (a private report is FAILED; the status is taken at its word), TRY twice is given up; a run
     with a TRY goes last and alone; the table without the events is journaled and tried once more
  5. the stops: the probe, two lost in a row, the reserve under the ceiling, the minutes, the cap, the stop
     signal, a paused or tripped Folio; a batch of reports that are gone is neither proof nor loss; a gear
     journal that does not hold the runs; a stage that stops in mid-flight marks what was out; a request the
     governor turned away is taken back, not marked; what no worker has started is taken back at any stop
  5b. the stage's own worker through the real client: one try, always with the Folio, never plain; a server
     that fails every request, or answers 429 to the end, ends the stage inside its own clock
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
BEFORE = "2026-12-05T14:46:00Z"              # the collector began asking for the Folio
NOW_S = MS("2026-12-06T08:00:00Z") / 1000.0

# --- 1. the switch -------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    sw = pathlib.Path(tmp) / "folio_backfill.json"
    good = {"since": SINCE, "before": BEFORE, "until": "2026-12-08T15:00:00Z", "minutes": 6, "max_runs": 240, "reserve": 2000}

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
    check(got is not None and got["before"] == MS(BEFORE) and m({k: v for k, v in good.items() if k != "before"}) is None
          and m({**good, "before": "yesterday"}) is None and m({**good, "before": "2026-12-01T15:00:00Z"}) is None,
          "switch: off without the instant the scope ends at, or with one that leaves nothing in scope")
    d = m({"since": SINCE, "before": BEFORE, "until": good["until"]})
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
check(fb.in_scope(fight("a", "2026-12-05T14:45:59Z", "US"), since, None, MS(BEFORE)) and not fb.in_scope(fight("a", BEFORE, "US"), since, None, MS(BEFORE))
      and fb.in_scope(fight("a", "2026-12-06T07:00:00Z", "US"), since),
      "scope: with an upper bound, a run that started at or after it is not in scope; without one the scope has no end")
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
# the region of a run, read from the export as the builder reads it
with tempfile.TemporaryDirectory() as tmp:
    import gzip as _gzip
    csvp = pathlib.Path(tmp) / "mythic_runs.csv.gz"
    rows_ = [("Modal", 8, "US"), ("Modal", 8, "US"), ("Modal", 8, "EU"),
             ("TieUSEU", 8, "EU"), ("TieUSEU", 8, "US"), ("TieUSEU", 8, "EU"), ("TieUSEU", 8, "US"),
             ("TieEUCN", 8, "CN"), ("TieEUCN", 8, "EU"),
             ("NoRegion", 8, ""), ("NoRegion", 8, ""),
             ("PartNaN", 8, ""), ("PartNaN", 8, "KR"),
             ("Other", 8, "US")]
    with _gzip.open(csvp, "wt") as fh:
        fh.write("report_code,fight_id,region\n" + "".join(f"{c},{f}.0,{r}\n" for c, f, r in rows_))
    want_keys = {"Modal:8", "TieUSEU:8", "TieEUCN:8", "NoRegion:8", "PartNaN:8", "NotInExport:8"}
    rr = fb.run_regions(csvp, want_keys, since)
    check(rr == {"Modal:8": "US", "TieUSEU:8": "US", "TieEUCN:8": "EU", "NoRegion:8": "*", "PartNaN:8": "KR"},
          f"regions: the modal region; a tie goes to the region whose reset comes first, as in the builder; a run the export holds with no region gets \"*\"; a run it does not hold gets nothing ({rr})")
    check(fb.in_scope(fight("TieUSEU", "2026-12-01T16:00:00Z"), since, rr["TieUSEU:8"])
          and fb.in_scope(fight("TieEUCN", "2026-12-02T05:00:00Z"), since, rr["TieEUCN:8"]),
          "regions: a run tied between two regions is in scope from the earlier of their instants, as the builder puts it in the reset")
    check(not fb.in_scope(fight("NoRegion", "2026-12-01T16:00:00Z", "US"), since, rr["NoRegion:8"])
          and fb.in_scope(fight("NoRegion", "2026-12-02T23:00:00Z", "US"), since, rr["NoRegion:8"]),
          "regions: a run the export holds with no region is judged by the instant under \"*\", whatever its listing says: the builder calls it Unknown")
    check(fb.run_regions(pathlib.Path(tmp) / "absent.csv.gz", want_keys, since) == {} and fb.run_regions(csvp, set(), since) == {},
          "regions: an export that cannot be read gives nothing, and every run is judged by its listing")

# --- the stage harness ----------------------------------------------------------------------------------
sent = []          # (code, marked, bundled, reserved) per run handed to the fake
calls = []         # (start, end) per faked request
SLOW = [0.0]
COST = [0.0]       # points a served run adds to the account's spend (the client reads it off every response)
reqs = []          # the codes of each faked request, in the order the requests were started
state = {"lose": set(), "nofolio": set(), "gone": set(), "uniform": False, "tableonly": set(), "raise": set(),
         "gone_msg": "This report does not exist.", "nonode": set(), "busy": set(), "refuse": set(), "roll": None, "breaks": set(), "stale": set()}


class _Breaks(dict):
    """An answer the loop itself cannot read: asking it for a run's node raises."""
    def get(self, k, d=None):
        raise RuntimeError("the answer broke the loop")


def fake_fetch(batch, not_after=None):
    """In place of folio_backfill.ask: (batch, reportData or None, alias errors, sent)."""
    t0 = time.monotonic()
    if any(f["code"] in state["refuse"] for f in batch):
        if SLOW[0]:
            time.sleep(SLOW[0])
        return batch, None, {}, False                # the governor turned it away: it never left the process
    rep, errs = {}, fd.AliasErrors()
    reqs.append([f["code"] for f in batch])
    for i, f in enumerate(batch):
        sent.append((f["code"], bool(f.get("_folio")), bool(f.get("_bundle")), fd.batch_est_cost([f])))
        c = f["code"]
        if c in state["gone"]:
            rep[f"a{i}"] = None
            errs[f"a{i}"] = state["gone_msg"]
            errs.top.add(f"a{i}")
        elif c in state["busy"]:
            rep[f"a{i}"] = None                                     # an error ON the report that does not say it is gone
            errs[f"a{i}"] = "Internal server error"
            errs.top.add(f"a{i}")
        elif c in state["nonode"]:
            rep[f"a{i}"] = None                                     # the run's node did not come; the error names the report
            errs[f"a{i}"] = "This report does not exist."          # as gone, but does not sit on the report itself
        elif c in state["tableonly"] and f.get("_folio"):
            rep[f"a{i}"] = {"table": table, folio.EVENTS: None, folio.TABLE: TABLE}      # the events sub-query failed, the table came
            errs[f"a{i}"] = "Internal server error"
        elif c in state["nofolio"] or not f.get("_folio"):
            rep[f"a{i}"] = {"table": table, folio.EVENTS: None, folio.TABLE: None} if f.get("_folio") else {"table": table}
            if f.get("_folio"):
                errs[f"a{i}"] = "Internal server error"
        else:
            rep[f"a{i}"] = {"table": table, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE}
    if SLOW[0]:
        time.sleep(SLOW[0])
    if state["roll"] is not None and any(f["code"] == state["roll"] for f in batch):
        fd.QUOTA.spent, fd.QUOTA.reset_in = 0.0, 3600.0     # the quota window rolled: the account's reading starts again
    fd.QUOTA.spent += COST[0] * len(batch)
    if any(f["code"] in state["stale"] for f in batch):
        fd.QUOTA.spent -= 15.0                       # an answer read out of order: its reading is a little behind the last
    calls.append((t0, time.monotonic()))
    if any(f["code"] in state["raise"] for f in batch):
        raise RuntimeError("the worker fell over")
    if any(f["code"] in state["lose"] for f in batch):
        return batch, None, {}, True
    if any(f["code"] in state["breaks"] for f in batch):
        return batch, _Breaks(rep), errs, True
    return batch, rep, errs, True


saved = {k: getattr(fd, k) for k in ("ROOT", "PROCESSED", "SUMMARIES_DONE", "GEAR_FILE", "PLAYERS_FILE", "CSV_FILE", "_worker_client", "STOP")}
real_ask = fb.ask
qsaved = (fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline)
psaved, hsaved = folio.PAUSE_FILE, fd.fetch_summaries.hero
SW = {"since": since, "before": MS(BEFORE), "until": "2026-12-08T15:00:00Z", "minutes": 5.0, "max_runs": None, "reserve": 1500.0, "note": None}
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    folio.PAUSE_FILE = tp / "folio.paused"
    fd.ROOT, fd.PROCESSED = tp, tp / "processed"
    fd.PROCESSED.mkdir()
    fd.SUMMARIES_DONE, fd.GEAR_FILE = fd.PROCESSED / "summaries_done.txt", fd.PROCESSED / "gear.jsonl"
    fd.PLAYERS_FILE, fd.CSV_FILE = fd.PROCESSED / "players.jsonl", tp / "mythic_runs.csv.gz"
    fd.fetch_summaries.hero = _Hero()
    fb.ask = fake_fetch
    os.environ.pop("FOLIO", None)
    os.environ.pop("FOLIO_BACKFILL", None)
    MARK = fd.PROCESSED / fb.MARKERS_NAME

    def journal(fs, live=False):
        """Journal runs as the summary stage did before the Folio existed: OK, gear records without it. They go
        to the HEAD of the gear journal, where such runs are: before the first record that carries a Folio.
        live=True journals them as the summary stage does a run it fetched since, without its Folio (held back
        for the hour's budget, lost): at the end, after records that carry one."""
        new = []
        with fd.SUMMARIES_DONE.open("a") as dh:
            for f in fs:
                _rows, gear = fd.parse_node(dict(f), {"table": table}, fd.fetch_summaries.hero, {})
                new += [json.dumps(g, ensure_ascii=False) + "\n" for g in gear]
                dh.write(f"{f['code']}:{f['fid']}\tOK\n")
        old = fd.GEAR_FILE.read_text() if fd.GEAR_FILE.exists() else ""
        fd.GEAR_FILE.write_text(old + "".join(new) if live else "".join(new) + old)

    def go(fs, spent=3700.0, switch=None, observed=True, **over):
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = 18000.0, 0.7, float(spent), 0.0, observed, None
        fd.QUOTA.reset_in = 1800.0
        sent.clear()
        calls.clear()
        reqs.clear()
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
        HAS = fight("HasFolio00000001", "2026-12-05T12:00:00Z", "US")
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
        # --- 4. every run that is sent is marked; none is asked hour after hour ---
        marks_of = lambda code: [x[1] for x in marks() if x[0] == f"{code}:8"]      # noqa: E731
        ever_sent = set()

        def unmarked():
            """Runs the fake was handed that carry no mark: there must never be one."""
            ever_sent.update(s_[0] for s_ in sent)
            have_mark = {x[0].split(":")[0] for x in marks()}
            return sorted(ever_sent - have_mark)
        rec, h = go(ALL)
        check(sent == [] and h.get("folio_backfill.stop") == "done" and h.get("folio_backfill.candidates") == "0",
              "again: a second run of the stage finds nothing left and sends nothing")
        kept_marks = MARK.read_text()
        MARK.unlink()
        rec, h = go(ALL)
        check(sent == [], "again: with the markers lost, the Folio on the gear journal itself keeps a run from being asked again")
        MARK.write_text(kept_marks)
        T = fight("TryRun0000000001", "2026-12-04T11:00:00Z", "US", 25)
        G = fight("GoodAfter0000001", "2026-12-04T12:00:00Z", "US", 24)
        journal([T, G])
        state["nofolio"] = {"TryRun0000000001"}
        n0 = len(gear_lines())
        rec, h = go([T, G])
        check([s[0] for s in sent] == ["TryRun0000000001", "GoodAfter0000001"] and h.get("folio_backfill.tries") == "1"
              and h.get("folio_backfill.runs") == "1" and h.get("folio_backfill.left") == "1" and len(gear_lines()) == n0 + 5
              and marks_of("TryRun0000000001") == ["TRY"] and marks_of("GoodAfter0000001") == ["OK"]
              and h.get("folio_backfill.given_up") == "0",
              "again: a run that answers without its Folio is marked TRY and journals nothing; its batch mate is journaled")
        rec, h = go([T, G])
        check([s[0] for s in sent] == ["TryRun0000000001"] and marks_of("TryRun0000000001") == ["TRY", "TRY"]
              and h.get("folio_backfill.given_up") == "1" and h.get("folio_backfill.left") == "0",
              "again: it is asked ONE more time, and given up")
        rec, h = go([T, G])
        check(sent == [] and h.get("folio_backfill.candidates") == "0", "again: after two tries it is never asked again")
        state["nofolio"] = set()
        PF = fight("ParseFail0000001", "2026-12-04T13:00:00Z", "US", 23)
        journal([PF])
        real_parse = fd.parse_node

        def bad_parse(f, node, hero, run_out=None):
            raise IndexError("boom")                 # not one of the classes the summary stage's own guard names
        fd.parse_node = bad_parse
        try:
            rec, h = go([PF])
        finally:
            fd.parse_node = real_parse
        check(marks_of("ParseFail0000001") == ["TRY"] and h.get("folio_backfill.runs") == "0" and h.get("folio_backfill.left") == "1"
              and any(x[0] == "ParseFail0000001:8" and x[2:] == ["parse: IndexError"] for x in marks()),
              "again: an answer that cannot be parsed, whatever it raises, is a TRY too, so a run that never parses is not asked every hour")
        rec, h = go([PF])
        check(h.get("folio_backfill.runs") == "1" and marks_of("ParseFail0000001") == ["TRY", "OK"],
              "again: and is journaled on its second request once the parser works")
        # the table came, the events did not: what came is journaled, and the run is asked one more time
        TO = fight("TableOnly0000001", "2026-12-04T13:30:00Z", "US", 23)
        journal([TO])
        state["tableonly"] = {"TableOnly0000001"}
        n0 = len(gear_lines())
        rec, h = go([TO])
        part = gear_lines()[n0:]
        check(len(part) == 5 and all(g["folio"].get("t") is not None and "a" not in g["folio"] and g["gear"] is None for g in part)
              and marks_of("TableOnly0000001") == ["TRY"] and h.get("folio_backfill.runs") == "0" and h.get("folio_backfill.stop") == "probe",
              "again: the table without the events is journaled as it came, marked TRY, and is no proof that the request works")
        state["tableonly"] = set()
        rec, h = go([TO])
        whole_ = gear_lines()[n0 + 5:]
        check(len(whole_) == 5 and all(folio.whole(g["folio"]) for g in whole_) and marks_of("TableOnly0000001") == ["TRY", "OK"],
              "again: the second request brings the events; the whole Folio follows the partial one in the journal")
        # a report that went private since it was journaled: the one message of the kind the summary stage's journal holds
        PV = [fight(f"Private{i:09d}", "2026-12-04T14:00:00Z", "US", 26) for i in range(2)]
        journal(PV + [G2 := fight("GoodBehind000001", "2026-12-04T14:00:00Z", "US", 21)])
        state["gone"], state["gone_msg"] = {f["code"] for f in PV}, "You do not have permission to view this report."
        rec, h = go(PV + [G2])
        check(all(marks_of(f["code"]) == ["FAILED"] for f in PV) and h.get("folio_backfill.failed") == "2" and h.get("folio_backfill.runs") == "1"
              and h.get("folio_backfill.left") == "0" and h.get("folio_backfill.tries") == "0",
              "again: a report that is now private is marked FAILED on the summary stage's own rule")
        rec, h = go(PV + [G2])
        check(sent == [], "again: and is never asked again")
        ODD = fight("OddMessage000001", "2026-12-04T14:00:00Z", "US", 26)
        journal([ODD])
        state["gone"], state["gone_msg"] = {"OddMessage000001"}, "Error:\tthe report\nwas deleted " + "x" * 200
        rec, h = go([ODD])
        line = [x for x in MARK.read_text().splitlines() if x.startswith("OddMessage000001:8")]
        check(len(line) == 1 and line[0].split("\t")[1] == "FAILED" and len(line[0].split("\t")) == 3 and len(line[0].split("\t")[2]) <= 100,
              "again: a message with tabs and line breaks is stored on one line, cut at a hundred characters")
        rec, h = go([ODD])
        check(sent == [], "again: FAILED is taken at its word when read back, whatever is left of the message")
        state["gone"], state["gone_msg"] = set(), "This report does not exist."
        NN = fight("NoNode0000000001", "2026-12-04T14:00:00Z", "US", 26)
        journal([NN, G3 := fight("GoodBeside000001", "2026-12-04T14:00:00Z", "US", 21)])
        state["nonode"] = {"NoNode0000000001"}
        rec, h = go([NN, G3])
        check(marks_of("NoNode0000000001") == ["TRY"] and marks_of("GoodBeside000001") == ["OK"] and h.get("folio_backfill.failed") == "0"
              and h.get("folio_backfill.tries") == "1",
              "again: a run whose node did not come is a TRY, and FAILED only when the error sits on the report itself, whatever its words")
        state["nonode"] = set()
        rec, h = go([NN, G3])
        check(marks_of("NoNode0000000001") == ["TRY", "OK"], "again: and gets its Folio on its second request")
        BZ = fight("BusyReport000001", "2026-12-04T14:00:00Z", "US", 26)
        journal([BZ, G4 := fight("GoodBeside000002", "2026-12-04T14:00:00Z", "US", 21)])
        state["busy"] = {"BusyReport000001"}
        rec, h = go([BZ, G4])
        state["busy"] = set()
        check(marks_of("BusyReport000001") == ["TRY"] and h.get("folio_backfill.failed") == "0",
              "again: an error on the report that does not say the report is gone is a TRY, not FAILED")
        # a tie between two regions in the export is decided inside the stage as the builder decides it
        TIE = fight("TieInStage000001", "2026-12-01T16:00:00Z", "", 26)
        journal([TIE])
        import gzip as _gz2
        with _gz2.open(fd.CSV_FILE, "wt") as fh:
            fh.write("report_code,fight_id,region\n" + "".join(f"TieInStage000001,8,{r}\n" for r in ("EU", "US", "EU", "US")))
        rec, h = go([TIE])
        fd.CSV_FILE.unlink()
        check([s_[0] for s_ in sent] == ["TieInStage000001"],
              "again: a run the export ties between US and EU, started after the US reset and before the EU one, is in scope")
        # a request that fails whole: its eight runs are marked, go LAST the next hour, and ONE to a request
        LQ = [fight(f"Lost{i:012d}", "2026-12-04T10:00:00Z", "US", 30 - i // 8) for i in range(24)]
        journal(LQ)
        state["lose"] = {LQ[0]["code"]}
        rec, h = go(LQ)
        check(len(sent) == 8 and h.get("folio_backfill.stop") == "probe" and all(marks_of(f["code"]) == ["TRY"] for f in LQ[:8])
              and not any(marks_of(f["code"]) for f in LQ[8:]) and h.get("folio_backfill.left") == "24" and h.get("folio_backfill.tries") == "8",
              "again: a lost batch marks each of its runs TRY and ends the hour's pass")
        rec, h = go(LQ, switch={"max_runs": 8})
        check(reqs == [[f["code"] for f in LQ[8:16]]] and h.get("folio_backfill.runs") == "8",
              "again: under the cap the runs not asked yet come before the tried ones, though the tried ones are the higher keys")
        rec, h = go(LQ)
        check(reqs[:1] == [[f["code"] for f in LQ[16:24]]] and h.get("folio_backfill.stop") == "done"
              and [len(r) for r in reqs[1:]] == [1] * 8 and {r[0] for r in reqs[1:]} == {f["code"] for f in LQ[:8]}
              and marks_of(LQ[0]["code"]) == ["TRY", "TRY"] and h.get("folio_backfill.runs") == "15" and h.get("folio_backfill.given_up") == "1"
              and all(marks_of(f["code"]) == ["TRY", "OK"] for f in LQ[1:8]) and h.get("folio_backfill.left") == "0",
              f"again: the next hour opens on runs not asked yet; the tried ones follow, one to a request, so the one that fails again takes no other down ({[len(r) for r in reqs]})")
        state["lose"] = set()
        rec, h = go(LQ)
        check(sent == [] and h.get("folio_backfill.candidates") == "0",
              "again: the run that failed twice is given up and never asked again, though it would answer now")
        RZ = [fight(f"Raises{i:010d}", "2026-12-04T10:00:00Z", "US", 30) for i in range(8)]
        journal(RZ)
        state["raise"] = {RZ[3]["code"]}
        rec, h = go(RZ)
        state["raise"] = set()
        check(all(marks_of(f["code"]) == ["TRY"] for f in RZ) and h.get("folio_backfill.stop") == "probe" and h.get("folio_backfill.runs") == "0",
              "again: a request that raises is a request that was lost: its runs are marked, the hourly run goes on")
        check(unmarked() == [], f"again: no run that was sent is without a mark ({unmarked()[:3]})")
        # --- 5. the stops ---
        qn = [0]

        def queue(n, level=20):
            """n more journaled runs of the reset, under a prefix of their own."""
            qn[0] += 1
            q = [fight(f"Q{qn[0]:02d}x{i:012d}", "2026-12-04T10:00:00Z", "US", level) for i in range(n)]
            journal(q)
            return q
        NQ = 480
        Q = queue(NQ)
        state["lose"] = {Q[0]["code"]}
        rec, h = go(Q)
        check(len(sent) == 8 and h.get("folio_backfill.stop") == "probe" and h.get("folio_backfill.runs") == "0"
              and all(marks_of(f["code"]) == ["TRY"] for f in Q[:8]) and calls and len(calls) == 1 and h.get("folio_backfill.sent") == "8",
              "stops: the first batch goes out alone; lost, nothing is journaled, nothing else is sent, the stage ends")
        state["lose"] = set()
        # the governor turns a request away (an outside spend reached the ceiling): it never left, so it is not marked
        Q = queue(64)
        state["refuse"] = {Q[i]["code"] for i in range(16, 64)}
        SLOW[0] = 0.02
        rec, h = go(Q)
        SLOW[0] = 0.0
        state["refuse"] = set()
        check(h.get("folio_backfill.stop") == "budget" and h.get("folio_backfill.runs") == "16" and h.get("folio_backfill.sent") == "16"
              and not any(marks_of(f["code"]) for f in Q[16:]) and all(marks_of(f["code"]) == ["OK"] for f in Q[:16])
              and h.get("folio_backfill.tries") == "0" and h.get("folio_backfill.left") == "48",
              "stops: a request the governor turned away is taken back with everything behind it: not sent, not marked, asked next hour for the first time")
        Q = queue(NQ)
        state["lose"] = {Q[i]["code"] for i in range(8, NQ)}                # the probe answers, everything after it is lost
        SLOW[0] = 0.03
        rec, h = go(Q)
        SLOW[0] = 0.0
        n_sent = int(h.get("folio_backfill.sent"))
        check(h.get("folio_backfill.stop") == "lost" and h.get("folio_backfill.runs") == "8" and len(sent) == n_sent
              and n_sent == 8 * (1 + fb.WORKERS) and h.get("folio_backfill.left") == str(NQ - 8),
              f"stops: two batches in a row without the events end the stage; what no worker had started is taken back, not sent ({n_sent} runs sent of {NQ})")
        check(calls[0][1] <= calls[1][0], "stops: nothing is in flight beside the probe")
        got_mark = {x[0].split(":")[0] for x in marks() if x[0].startswith(Q[0]["code"][:4])}
        check(got_mark == {s_[0] for s_ in sent} and sum(1 for f in Q if marks_of(f["code"]) == ["TRY"]) == n_sent - 8,
              "stops: each run that was sent is marked, each run that was taken back is not")
        state["lose"] = set()
        Q = queue(NQ)
        left_q = NQ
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
        # what is out counts against the reserve from the moment it is handed over, whether a worker has reserved it yet or not
        Q2 = queue(64)
        SLOW[0] = 0.05
        rec, h = go(Q2, spent=12600 - 1500 - 3 * 48.8 + 1)      # room for two requests out, by what is reserved for them; not for a third
        SLOW[0] = 0.0
        most = max(sum(1 for o in calls if o[0] < c_[1] and c_[0] < o[1]) for c_ in calls)
        # (the second of the two may be taken back before a worker has started it: 16 or 24 runs, never more than two out)
        check(h.get("folio_backfill.stop") == "budget" and most <= 2 and h.get("folio_backfill.runs") in ("16", "24")
              and str(len(sent)) == h.get("folio_backfill.runs") == h.get("folio_backfill.sent"),
              f"stops: no more requests are out at once than fit under the reserve with their reservations ({most} at once, {len(sent)} runs sent)")
        check(max(sum(1 for o in calls if o[0] < c_[1] and c_[0] < o[1]) for c_ in calls) <= fb.WORKERS < fd.SUMMARY_WORKERS,
              "stops: never more requests out than the stage has workers, and it has fewer than the summary stage")
        # the quota window rolls under the stage: the points line adds what the readings added, it does not subtract two windows
        Q3 = queue(64)
        COST[0], state["roll"] = 2.8, Q3[32]["code"]
        keep_workers, fb.WORKERS = fb.WORKERS, 1        # one request at a time, so every reading is read
        try:
            rec, h = go(Q3)
        finally:
            fb.WORKERS = keep_workers
        COST[0], state["roll"] = 0.0, None
        check(h.get("folio_backfill.stop") == "window" and h.get("folio_backfill.runs") == "40" and h.get("folio_backfill.sent") == "40"
              and h.get("folio_backfill.left") == "24" and abs(float(h.get("folio_backfill.points")) - 4 * 22.4) < 1
              and not any(marks_of(f["code"]) for f in Q3[40:]),
              f"stops: when the quota window rolls under the stage nothing more is sent (the new window is the next run's), and the points line is what the readings added, not two windows subtracted ({h.get('folio_backfill.points')})")
        # answers read a little out of order: a reading under the last one is not a window that rolled, and is not counted twice
        Q4 = queue(96)
        COST[0], state["stale"] = 2.8, {f["code"] for f in Q4[8::16]}
        rec, h = go(Q4)
        COST[0], state["stale"] = 0.0, set()
        check(h.get("folio_backfill.stop") == "done" and h.get("folio_backfill.runs") == "96" and float(h.get("folio_backfill.points")) <= 96 * 2.8 + 1,
              f"stops: a reading a few points under the last one neither ends the stage nor swells the points line ({h.get('folio_backfill.points')} for 96 runs at 2.8)")
        # a run the summary stage fetched SINCE the collector asks for the Folio, and that has none: not this stage's
        LV = [fight(f"SinceLive{i:07d}", "2026-12-05T10:00:00Z", "US", 31) for i in range(3)]      # played before, fetched since
        journal(LV, live=True)
        LATE = [fight(f"StartedLate{i:05d}", "2026-12-05T18:00:00Z", "US", 31) for i in range(2)]   # played since: fetched since
        journal(LATE)                                    # even were its records at the head of the journal
        OLDQ = queue(8)
        rec, h = go(LV + LATE + OLDQ)
        check({s_[0] for s_ in sent} == {f["code"] for f in OLDQ} and h.get("folio_backfill.after_live") == "3" and h.get("folio_backfill.candidates") == "8"
              and not any(marks_of(f["code"]) for f in LV + LATE),
              "stops: a run fetched since the collector asks for the Folio is left alone, whatever became of its Folio: by the journal's order, and by the instant it started at")
        # second tries only: one run that cannot be answered does not end the pass; two in a row do
        R3 = queue(3)
        with MARK.open("a") as mh:
            for f in R3:
                mh.write(f"{f['code']}:{f['fid']}\tTRY\tlost\n")
        state["lose"] = {R3[0]["code"]}
        rec, h = go(R3)
        check(reqs == [[R3[0]["code"]], [R3[1]["code"]], [R3[2]["code"]]] and marks_of(R3[0]["code"]) == ["TRY", "TRY"]
              and marks_of(R3[1]["code"]) == ["TRY", "OK"] and marks_of(R3[2]["code"]) == ["TRY", "OK"] and h.get("folio_backfill.stop") == "done"
              and h.get("folio_backfill.given_up") == "1",
              "stops: among second tries, one run that fails again is given up and the next is asked")
        R12 = queue(12)
        with MARK.open("a") as mh:
            for f in R12:
                mh.write(f"{f['code']}:{f['fid']}\tTRY\tlost\n")
        state["lose"] = {f["code"] for f in R12[:10]}
        rec, h = go(R12)
        state["lose"] = set()
        check(reqs == [[f["code"]] for f in R12[:fb.LOST_STOP_ALONE]] and h.get("folio_backfill.stop") == "probe" and fb.LOST_STOP_ALONE == 8
              and not marks_of(R12[8]["code"])[1:] and h.get("folio_backfill.given_up") == "8",
              "stops: eight second tries in a row that fail end the pass, so a dead server does not cost every run its last try")
        # the loop itself fails on an answer: what was being read and what is out are marked, the stage ends, the deadline is put back
        BQ = queue(40)
        state["breaks"] = {BQ[8]["code"]}
        SLOW[0] = 0.03
        logged = []
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = 18000.0, 0.7, 3700.0, 0.0, True, None
        sent.clear(); calls.clear(); reqs.clear(); fd._OUTPUTS.clear()
        rec = fb.run({f"{f['code']}:{f['fid']}": f for f in BQ}, NOW_S, dict(SW), log=lambda *a, **k: logged.append(a[0]))
        SLOW[0] = 0.0
        state["breaks"] = set()
        out_ = {s_[0] for s_ in sent}
        check(rec["folio_backfill.stop"] == "error" and {f["code"] for f in BQ if marks_of(f["code"])} == out_ and len(out_) == 40
              and all(marks_of(f["code"]) == ["TRY"] for f in BQ[8:16]) and all(marks_of(f["code"]) in (["TRY"], ["OK"]) for f in BQ)
              and fd.QUOTA.deadline is None
              and any(x.startswith("::warning::the Omnium Folio backfill stopped on RuntimeError") for x in logged),
              f"stops: an answer the loop cannot read ends the stage with a warning; every run that was out is marked ({len(out_)} of 40)")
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
        check(h.get("folio_backfill.failed") == "0" and h.get("folio_backfill.stop") == "probe" and h.get("folio_backfill.runs") == "0"
              and all(marks_of(f["code"]) == ["TRY"] for f in GONE) and len(sent) == 8,
              "stops: a request of eight whose every report reads as gone is the request's fault: no run is marked FAILED on it, and it is a batch without the events")
        rec, h = go(GONE + Q)
        check(h.get("folio_backfill.failed") == "8" and h.get("folio_backfill.stop") == "done" and int(h.get("folio_backfill.runs")) == left_now
              and all(marks_of(f["code"]) == ["TRY", "FAILED"] for f in GONE) and sorted(r[0] for r in reqs if len(r) == 1) == sorted(f["code"] for f in GONE),
              f"stops: asked alone the next hour, each report that really is gone is marked FAILED, and that is neither proof nor loss; the {left_now} runs ahead got their Folio")
        rec, h = go(GONE + Q)
        check(sent == [], "stops: a report that is gone is never asked again")
        state["gone"] = set()
        # the journal guard is judged by the runs that would be asked: runs that carry their Folio are in any journal
        NJ2 = [fight(f"NoJournalB{i:06d}", "2026-12-04T10:00:00Z", "US", 20) for i in range(10)]
        with fd.SUMMARIES_DONE.open("a") as dh:
            for f in NJ2:
                dh.write(f"{f['code']}:{f['fid']}\tOK\n")
        rec, h = go(NJ2 + Q)                           # Q: hundreds of runs of the reset that have their Folio by now
        check(sent == [] and h.get("folio_backfill.stop") == "journal",
              "stops: runs that already carry their Folio do not open the journal guard for runs the journal does not hold")
        # a gear journal that does not hold the runs (a fresh start: the done-set comes back from the checkpoint, the
        # journal and the marks do not): which runs were already asked cannot be known, so none is
        NJ = [fight(f"NoJournal{i:07d}", "2026-12-04T10:00:00Z", "US", 20) for i in range(10)]
        with fd.SUMMARIES_DONE.open("a") as dh:
            for f in NJ:
                dh.write(f"{f['code']}:{f['fid']}\tOK\n")
        rec, h = go(NJ)
        check(sent == [] and h.get("folio_backfill.stop") == "journal" and h.get("folio_backfill.candidates") == "10",
              "stops: runs the gear journal holds no line of are not asked: that journal is not theirs")
        journal(NJ[:5])
        with fd.SUMMARIES_DONE.open("a") as dh:
            pass
        rec, h = go(NJ)
        check(len(sent) == 10 and h.get("folio_backfill.stop") == "done", "stops: with half of them in the journal the stage runs (a run without any gear record is rare, not unknown)")
        # the stage stops in mid-flight (the parser fails run after run): what is out is marked, what never started is not
        Q = queue(240)
        bad_from = {f["code"] for f in Q[8:]}

        def parse_some(f, node, hero, run_out=None):
            if f["code"] in bad_from:
                raise KeyError("boom")
            return real_parse(f, node, hero, run_out)
        fd.parse_node, keep_abort, fb.PARSE_STREAK_ABORT = parse_some, fb.PARSE_STREAK_ABORT, 3
        SLOW[0] = 0.03
        try:
            rec, h = go(Q)
        finally:
            fd.parse_node, fb.PARSE_STREAK_ABORT = real_parse, keep_abort
            SLOW[0] = 0.0
        out_ = {s_[0] for s_ in sent}
        marked_ = {f["code"] for f in Q if marks_of(f["code"])}
        check(h.get("folio_backfill.stop") == "parse" and h.get("folio_backfill.runs") == "8" and marked_ == out_ and 16 <= len(out_) < 240
              and h.get("folio_backfill.sent") == str(len(out_)) and all(marks_of(f["code"]) == ["TRY"] for f in Q if f["code"] in out_ - {g["code"] for g in Q[:8]}),
              f"stops: when the stage aborts, every run that was out is marked and no other ({len(out_)} of 240 out)")
        check(unmarked() == [], f"stops: across every case above, no run that was sent is without a mark ({unmarked()[:3]})")
        Q = queue(16)
        rec, h = go(Q)
        left_now = 16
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
        # --- 5b. the stage's own worker through the real client -------------------------------------------------
        import wcl_client as W
        fb.ask = real_ask
        posts = []          # (the query text, the step it met) per request that reached the session

        class _R:
            def __init__(self, status, payload=None):
                self.status_code, self._p, self.headers = status, payload, ({"Retry-After": "30"} if status == 429 else {})

            def json(self):
                return self._p

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise W.requests.HTTPError(f"HTTP {self.status_code}")

        class _S:
            headers = {}

            def __init__(self, plan):
                self.plan = plan            # called with the query text: the status to answer with, or "ok"

            def post(self, url, json=None, timeout=None, **kw):
                q = (json or {}).get("query") or ""
                step = self.plan(q)
                posts.append((q, step))
                if step == "ok":
                    n = q.count(folio.EVENTS + ": events(")
                    data = {f"a{i}": {"table": table, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE} for i in range(n)}
                    return _R(200, {"data": {"reportData": data, "rateLimitData": {"limitPerHour": 18000, "pointsSpentThisHour": fd.QUOTA.spent + 2.8 * n,
                                                                                   "pointsResetIn": 1800}}})
                return _R(int(step))

        def real(plan):
            c = W.WCLClient.__new__(W.WCLClient)
            c.session, c.budget_margin, c.verbose, c.token, c.token_source = _S(plan), 400.0, False, "x", "env"
            fd._worker_client = lambda: c
            posts.clear()
        slept = []
        real_sleep = W.time.sleep
        W.time.sleep = lambda s_: slept.append(s_)          # the client's own waits return at once; what it asked for is kept
        try:
            Q = queue(96)
            real(lambda q: "ok")
            rec, h = go(Q)
            check(h.get("folio_backfill.runs") == "96" and h.get("folio_backfill.stop") == "done" and len(posts) == 12
                  and all(q.count(folio.EVENTS + ": events(") == 8 for q, _ in posts) and all(marks_of(f["code"]) == ["OK"] for f in Q)
                  and abs(float(h.get("folio_backfill.points")) - 96 * 2.8) < 1 and fd.QUOTA.deadline is None,
                  f"worker: through the real client every request carries the Folio for each of its runs; the points are what the readings added ({h.get('folio_backfill.points')})")
            Q = queue(96)
            n_ok = [0]

            def after_two(q):
                n_ok[0] += 1
                return "ok" if n_ok[0] <= 2 else "504"
            real(after_two)
            rec, h = go(Q)
            asked = {}
            for q, _ in posts:
                for f in Q:
                    if f["code"] in q:
                        asked[f["code"]] = asked.get(f["code"], 0) + 1
            check(h.get("folio_backfill.stop") == "lost" and h.get("folio_backfill.runs") == "16" and max(asked.values()) == 1
                  and all(q.count(folio.EVENTS + ": events(") == q.count("table(") // 2 > 0 for q, _ in posts)
                  and all(marks_of(c_) in (["OK"], ["TRY"]) for c_ in asked) and not any(marks_of(f["code"]) for f in Q if f["code"] not in asked)
                  and int(h.get("folio_backfill.sent")) == len(asked),
                  f"worker: a server that starts failing ends the stage; no request is sent twice and none is sent without the Folio ({len(posts)} requests for {len(asked)} runs)")
            Q = queue(96)
            real(lambda q: "429")
            t_before = time.time()
            rec, h = go(Q, switch={"minutes": 1.0 / 60})        # the stage's clock: one second, and the governor's with it
            check(h.get("folio_backfill.stop") in ("wall", "budget") and h.get("folio_backfill.runs") == "0" and h.get("folio_backfill.sent") == "0"
                  and not any(marks_of(f["code"]) for f in Q) and time.time() - t_before < 60 and fd.QUOTA.deadline is None
                  and len(posts) <= 40,
                  f"worker: HTTP 429 to the end ends the stage at its own clock, with nothing marked and the governor's deadline put back ({len(posts)} requests, stop={h.get('folio_backfill.stop')})")
            fd.QUOTA.deadline = None
            Q = queue(8)
            real(lambda q: "ok")
            fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed = 18000.0, 0.7, 3700.0, 0.0, True
            fd.QUOTA.deadline = time.time() + 3600
            keep_dl = fd.QUOTA.deadline
            sent.clear()
            rec = fb.run({f"{f['code']}:{f['fid']}": f for f in Q}, NOW_S, dict(SW), log=lambda *a, **k: None)
            check(fd.QUOTA.deadline == keep_dl and rec["folio_backfill.runs"] == 8, "worker: the run's own deadline is the governor's again when the stage is over")
            fd.QUOTA.deadline = None
            got = fb.ask([dict(Q[0], _folio=True, _bundle=False, _lean=False)])
            check(got[3] is True and got[1] is not None and len(got) == 4, "worker: an answered request comes back as sent, with its data")
            real(lambda q: "504")
            got = fb.ask([dict(Q[0], _folio=True, _bundle=False, _lean=False)])
            check(got[1] is None and got[3] is True and len(posts) == 1, "worker: a failed request comes back after ONE try, as sent and lost")
            fd.QUOTA.deadline = time.time() - 1
            real(lambda q: "ok")
            got = fb.ask([dict(Q[0], _folio=True, _bundle=False, _lean=False)])
            fd.QUOTA.deadline = None
            check(got[1] is None and got[3] is False and posts == [], "worker: past the governor's deadline nothing leaves the process, and the batch comes back as not sent")
            class _Refused:
                headers = {}

                def post(self, url, json=None, timeout=None, **kw):
                    posts.append(("", self.kind))
                    raise W.requests.ConnectionError(self.text)
            for kind, text, left in (("refused", "HTTPSConnectionPool(host='x', port=443): Max retries exceeded (Caused by NewConnectionError('Failed to establish a new connection: [Errno 111] Connection refused'))", False),
                                     ("no name", "HTTPSConnectionPool(host='x', port=443): Max retries exceeded (Caused by NameResolutionError(\"Failed to resolve 'x'\"))", False),
                                     ("reset", "('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))", True)):
                c = W.WCLClient.__new__(W.WCLClient)
                c.session, c.budget_margin, c.verbose, c.token, c.token_source = _Refused(), 400.0, False, "x", "env"
                c.session.kind, c.session.text = kind, text
                fd._worker_client = lambda c=c: c
                posts.clear()
                got = fb.ask([dict(Q[0], _folio=True, _bundle=False, _lean=False)])
                check(got[1] is None and got[3] is left and len(posts) == 1 and (left or got[2].get("_unsent") == "network"),
                      f"worker: a connection that was {kind} " + ("after the request went out is a request that was sent and lost" if left else "before anything was sent is a request that never left"))
            QN = queue(16)
            c = W.WCLClient.__new__(W.WCLClient)
            c.session, c.budget_margin, c.verbose, c.token, c.token_source = _Refused(), 400.0, False, "x", "env"
            c.session.kind, c.session.text = "refused", "Max retries exceeded (Caused by NewConnectionError('Failed to establish a new connection: [Errno 111] Connection refused'))"
            fd._worker_client = lambda c=c: c
            rec, h = go(QN)
            check(h.get("folio_backfill.stop") == "network" and h.get("folio_backfill.sent") == "0" and not any(marks_of(f["code"]) for f in QN),
                  "worker: a stage whose first request never left ends there, with nothing marked: no run loses a try to a connection that was never made")
            real(lambda q: "ok")
            got = fb.ask([dict(Q[0], _folio=True, _bundle=False, _lean=False)], time.time() - 0.01)
            check(got[1] is None and got[3] is False and posts == [], "worker: past the stage's own clock nothing leaves the process either")
        finally:
            W.time.sleep = real_sleep
            fb.ask = fake_fetch
    finally:
        fb.ask = real_ask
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
    check(doc.get("before") == BEFORE, f"the committed switch ends its scope where the collector began asking for the Folio ({doc.get('before')})")
    sw_now = fb.mode(NOW_S, committed, {})
    check(sw_now is not None and sw_now["reserve"] >= 5000 and sw_now["minutes"] <= 10,
          "the committed switch leaves an hourly run's worth of points in the window and takes at most ten minutes of an hourly run")
else:
    print("note: data/folio_backfill.json is not committed; the backfill is off")

print(f"\n{'ALL OK' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
