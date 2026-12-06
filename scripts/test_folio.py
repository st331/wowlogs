"""The Omnium Folio's collection: scripts/folio.py and its wiring in fetch_data.py.

The Folio rides beside a run's Summary table as two more sub-queries. What must hold:

  * the request text is exactly the measured one (scripts/diag_folio_one.py), and a run that is not marked for
    the Folio is asked byte for byte as before, plain, bundled or lean;
  * the estimate the governor reserves grows by folio.EST_COST for a marked run and by nothing otherwise;
  * the parser counts by event type and attributes by SOURCE; a row from no party member is counted and
    dropped; a cut page is flagged on every record; "asked and saw nothing" is a record, "nothing came back"
    is not;
  * through the caller's seam (parse_node) the record lands as the LAST key of the gear journal record, and a
    record of a run that was not asked has exactly the keys it had before;
  * the Folio can never cost a run: with both sub-queries errored the run parses and is journaled as before;
  * the switches: data/folio.paused, FOLIO=off, and whether the hour affords the queue with the Folio;
  * a request that carries the Folio gives up on transport failures and comes back; one that does not is
    retried as before;
  * the summary stage itself (fetch_summaries, with a faked fetch): which runs it marks, what reaches the
    journals and the done-markers, the fetch.folio.* health lines, the probe (one marked batch first) and the
    three ways the stage stops asking.
"""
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
lists = ex.load_lists(fetch=False, log=lambda *_: None)
fd.LISTS = lists

# --- 1. the request ------------------------------------------------------------------------
EXPECT = ('folio: events(fightIDs: [8], dataType: All, limit: 10000, filterExpression: "'
          '(type = \\"applybuff\\" and ability.id in (1287770, 1287771, 1287772, 1287774, 1287425, 1287955, 1287978)) '
          'or (type = \\"damage\\" and ability.id in (1286970, 1286716, 1303048, 1325140, 1325431)) '
          'or (type = \\"heal\\" and ability.id in (1287908, 1263002, 1286721, 1325540, 1325432, 1303071)) '
          'or (type = \\"applydebuff\\" and ability.id in (1289063))") { data nextPageTimestamp } '
          'folioDmg: table(fightIDs: [8], dataType: DamageDone, filterExpression: '
          '"ability.id in (1286970, 1286716, 1303048, 1325140, 1325431, 1287663)")')
sq = folio.subquery(8)
check(sq == EXPECT, "subquery: one events page over all types and one damage table, the measured ids")
check(sq.count("(") == sq.count(")") and sq.count("{") == sq.count("}") and sq.count('\\"') % 2 == 0
      and sq.count('"') % 2 == 0, "subquery: brackets, braces and quotes balance")
check(len(set(folio.AURAS)) == 7 and set(folio.STAT_AURAS) < set(folio.AURAS) and folio.LINGERING_DAMAGE not in folio.DAMAGE
      and not (set(folio.AURAS) & set(folio.DAMAGE)) and not (set(folio.HEALS) & set(folio.DAMAGE)),
      "ids: seven auras of which four stat runes, Lingering's ticks only in the table, no id in two lists")


def fight(code, i=0, **kw):
    node = rd["a0"]
    comp = node["table"]["data"]["composition"]
    return {"code": code, "fid": 8, "dungeon": "Altar of Fangs", "key_level": 15 + i, "region": "EU",
            "score": 400.0, "medal": "gold", "affixes": [9, 10], "start_time": int(time.time() * 1000) - 3_600_000 - i,
            "rank_duration_ms": node["table"]["data"]["totalTime"] + 20_000,
            "specs": [ex.spec_key(c["type"], c["specs"][0]["spec"]) for c in comp], **kw}


plain, bundled, lean = fight("PlainCode0000001"), fight("BundleCode000002", _bundle=True), \
    fight("LeanCode00000003", _bundle=True, _lean=True)
before = fd.batch_query([plain, bundled, lean], lists)
check(before.startswith('{ reportData { a0: report(code: "PlainCode0000001") { table(fightIDs: [8], dataType: Summary) } a1: ')
      and "folio" not in before, "batch_query: an unmarked run is asked as before (plain literal pinned)")
marked = [dict(f, _folio=True) for f in (plain, bundled, lean)]
after = fd.batch_query(marked, lists)
parts_b = before[len("{ reportData { "):-len(" } } }")].split(" } a")     # each run's node, its closing brace off
parts_a = after[len("{ reportData { "):-len(" } } }")].split(" } a")
check(len(parts_b) == len(parts_a) == 3 and all(a == b + " " + EXPECT for a, b in zip(parts_a, parts_b)),
      "batch_query: a marked run is the same request with the two sub-queries last, plain, bundled and lean")
check(after.count("{") == after.count("}") and after.count("folio: events(") == 3 and after.count("folioDmg: table(") == 3,
      "batch_query: braces balance; one events page and one table per marked run")
mixed = fd.batch_query([plain, dict(bundled, _folio=True)], lists)
check(mixed.count("folio: events(") == 1 and mixed.index("folio: events(") > mixed.index("BundleCode000002"),
      "batch_query: only the marked run of a batch carries them")
check(fd.batch_est_cost([plain, bundled, lean]) == 2.6 + 7.5 + 3.0
      and fd.batch_est_cost(marked) == 2.6 + 7.5 + 3.0 + 3 * folio.EST_COST and folio.EST_COST == 3.5,
      "batch_est_cost: 3.5 more per marked run, nothing more for the others")

# --- 2. the parser -----------------------------------------------------------------------------
PARTY = [162, 165, 230, 163, 231]


def ev(src, typ, ab, **kw):
    return {"timestamp": 1, "type": typ, "sourceID": src, "targetID": 7, "abilityGameID": ab, "fight": 8, **kw}


ROWS = ([ev(162, "applybuff", 1287772)] * 3 + [ev(162, "applybuff", 1287955, absorb=900)]
        + [ev(162, "damage", 1286970, amount=100), ev(162, "damage", 1286970, amount=250, absorbed=10)]
        + [ev(162, "heal", 1287908, amount=500, overheal=40, absorbed=7)]
        + [ev(165, "applybuff", 1287770)] * 2 + [ev(165, "applybuff", 1287771)] * 5
        + [ev(165, "heal", 1263002, amount=30), ev(165, "heal", 1263002, amount=None)]
        + [ev(230, "applybuff", 1287425)] * 4 + [ev(230, "applybuff", 1287774)]
        + [ev(230, "damage", 1286716, amount=70), ev(230, "damage", 1325431, amount=9), ev(230, "damage", 1325431, amount=1)]
        + [ev(230, "damage", 1303048, amount=5), ev(230, "applydebuff", 1289063)]
        + [ev(999, "damage", 1286970, amount=77)]                    # a pet or a stranger: no party member
        + [{"type": "damage", "sourceID": 162}]                       # no ability id
        + [ev([162], "damage", 1286970, amount=5), ev(162, "damage", {"id": 1}, amount=5)]   # a source or an ability that is no plain id
        + ["not a row", None]
        + [ev(163, "cast", 1286970)])                                 # a type that is not asked: nothing is counted
TABLE = {"data": {"entries": [{"id": 162, "name": "Cuteholy", "total": 1000}, {"id": 230, "total": 333.9},
                              {"id": 999, "total": 5}, "junk"]}}
node = {"table": {}, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE}
out, facts = folio.parse(node, PARTY)
check(out[162] == {"v": 1, "a": {"1287772": 3, "1287955": 1}, "d": {"1286970": [2, 350, 10]}, "h": {"1287908": [1, 500, 7]}, "t": 1000},
      "parse: the request's version, auras counted, damage and heals as [events, amount, absorbed], the table's total")
check(out[165] == {"v": 1, "a": {"1287770": 2, "1287771": 5}, "d": {}, "h": {"1263002": [2, 30, 0]}, "t": 0},
      "parse: a player with no row in the table has a total of 0; a null amount adds nothing")
check(folio.VERSION == 1 and list(out[162])[0] == "v", "the record leads with the form of the request that made it")
check(out[230] == {"v": 1, "a": {"1287425": 4, "1287774": 1},
                   "d": {"1286716": [1, 70, 0], "1325431": [2, 10, 0], "1303048": [1, 5, 0]},
                   "c": {"1289063": 1}, "t": 333},
      "parse: the Orbs player, both damage forms, the curse; a fractional total is cut to an integer")
check(out[163] == {"v": 1, "a": {}, "d": {}, "t": 0} and out[231] == {"v": 1, "a": {}, "d": {}, "t": 0},
      "parse: asked and saw nothing is a record with empty counts (an unasked type counts nowhere)")
check(facts == {"events": 1, "table": 1, "cut": 0, "rows": len(ROWS) - 2, "stray": 4},
      f"parse: facts count the page, the table, the rows and the four rows that belong to no party member ({facts})")
check(folio.stat_rune(out[162]) == 1287772 and folio.stat_rune(out[165]) == 1287771 and folio.stat_rune(out[163]) is None
      and folio.stat_rune({"t": 5}) is None and folio.stat_rune(None) is None,
      "stat_rune: the stat aura with the most applications, None when none was seen or the events are missing")

cut, fc = folio.parse({folio.EVENTS: {"data": ROWS[:4], "nextPageTimestamp": 123456}, folio.TABLE: None}, PARTY)
check(all(r.get("x") == 1 and "t" not in r for r in cut.values()) and fc["cut"] == 1 and fc["table"] == 0
      and cut[162]["a"] == {"1287772": 3, "1287955": 1},
      "parse: a cut page flags every record; with the table missing there is no total")
only_t, ft = folio.parse({folio.EVENTS: None, folio.TABLE: TABLE}, PARTY)
check(only_t[162] == {"v": 1, "t": 1000} and only_t[165] == {"v": 1, "t": 0} and ft == {"events": 0, "table": 1, "cut": 0, "rows": 0, "stray": 0},
      "parse: the table alone gives records with a total and no counts")
for label, n in (("both null", {folio.EVENTS: None, folio.TABLE: None}), ("both absent", {"table": {}}),
                 ("malformed", {folio.EVENTS: {"data": "x"}, folio.TABLE: {"data": {"entries": None}}}),
                 ("not a dict", None)):
    o, f2 = folio.parse(n, PARTY)
    check(o == {} and not any(f2.values()), f"parse: {label} -> no record at all")
big, _f = folio.parse({folio.EVENTS: {"data": [ev(162, "damage", 1286970, amount=1e999), ev(162, "heal", 1287908, amount=float("nan"))]},
                        folio.TABLE: {"data": {"entries": [{"id": 162, "total": 1e999}]}}}, PARTY)
check(big[162]["d"] == {"1286970": [1, 0, 0]} and big[162]["t"] == 0 and big[162]["h"] == {"1287908": [1, 0, 0]},
      "parse: an infinite or not-a-number amount counts the event and adds nothing")
check(folio.asked({folio.EVENTS: None}) and folio.asked({folio.TABLE: {}}) and not folio.asked({"table": {}})
      and not folio.asked(None), "asked: an alias that errored is present and null, and still means asked")

# --- 3. through the caller's seam ---------------------------------------------------------------
table = json.loads(json.dumps(rd["a0"]["table"]))
for rk in ("tanks", "healers", "dps"):
    for p in table["data"]["playerDetails"].get(rk) or []:
        if p["id"] != 231:                                   # one player keeps no combatantInfo: no gear record
            p["combatantInfo"] = {"gear": [{"id": 1001, "itemLevel": 720}], "talentTree": [{"id": 11, "rank": 1}]}
GEAR_KEYS = ["report_code", "fight_id", "character", "server", "class", "spec", "actor", "gear", "talents", "flask"]
fd.FOLIO_TALLY.clear()
rows0, gear0 = fd.parse_node(plain, {"table": table}, _Hero())
check(len(rows0) == 5 and len(gear0) == 4 and all(list(g) == GEAR_KEYS for g in gear0) and not fd.FOLIO_TALLY,
      "parse_node (not asked): the gear record has exactly the ten keys it had; nothing is tallied")
rows1, gear1 = fd.parse_node(plain, {"table": table, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None},
                                     folio.TABLE: TABLE}, _Hero())
by = {g["actor"]: g for g in gear1}
check(rows1 == rows0 and len(gear1) == 5 and all(list(g) == GEAR_KEYS + ["folio"] for g in gear1)
      and by[162]["folio"] == out[162] and by[163]["folio"] == out[163],
      "parse_node (asked): player rows unchanged; the record lands last on each gear record, by actor id")
check(by[231]["gear"] is None and by[231]["talents"] is None and by[231]["folio"] == out[231]
      and [g["actor"] for g in gear1 if g["actor"] != 231] == [g["actor"] for g in gear0],
      "parse_node (asked): the player with no combatantInfo gets a record for the Folio alone; the others keep their order")
check(dict(+fd.FOLIO_TALLY) == {"runs_parsed": 1, "runs": 1, "events": 1, "table": 1, "rows": len(ROWS) - 2, "stray": 4,
                                "players": 5, "players_stat": 3},
      f"parse_node (asked): the tally ({dict(+fd.FOLIO_TALLY)})")
fd.FOLIO_TALLY.clear()
rows2, gear2 = fd.parse_node(plain, {"table": table, folio.EVENTS: None, folio.TABLE: None}, _Hero())
check(rows2 == rows0 and gear2 == gear0 and dict(+fd.FOLIO_TALLY) == {"runs_parsed": 1},
      "parse_node (asked, both errored): the run parses exactly as a run that was not asked")
# the parser can never raise into the caller, which would mark the run FAILED for good
_real_parse = folio.parse
for label, boom in (("raises", lambda *a: (_ for _ in ()).throw(KeyError("boom"))), ("returns junk", lambda *a: (None, None)),
                    ("raises something odd", lambda *a: (_ for _ in ()).throw(RecursionError("deep")))):
    fd.FOLIO_TALLY.clear()
    folio.parse = boom
    try:
        rr, gg = fd.parse_node(plain, {"table": table, folio.EVENTS: {"data": ROWS}, folio.TABLE: TABLE}, _Hero())
        ok_ = rr == rows0 and gg == gear0 and dict(+fd.FOLIO_TALLY) == {"runs_parsed": 1, "errors": 1}
    except Exception as e:      # noqa: BLE001
        ok_ = False
        print("   raised", type(e).__name__, e)
    finally:
        folio.parse = _real_parse
    check(ok_, f"parse_node: a Folio parser that {label} costs the Folio, not the run")
fd.FOLIO_TALLY.clear()
rows3, gear3 = fd.parse_node(dict(bundled), {**rd["a0"], "table": table, folio.EVENTS: {"data": ROWS}, folio.TABLE: TABLE}, _Hero())
check(len(rows3) == 5 and rows3[0]["exec"] == 1 and all("folio" in g for g in gear3),
      "parse_node (bundled and asked): the bundle's columns and the Folio record together")

# --- 4. the switches ----------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    pf = pathlib.Path(tmp) / "folio.paused"
    check(not folio.paused(env={}, pause_file=pf), "paused: no file, no flag -> on")
    pf.write_text("")
    check(folio.paused(env={}, pause_file=pf) and not folio.paused(env={"FOLIO": "on"}, pause_file=pf),
          "paused: the file pauses; FOLIO=on overrides it")
    absent = pathlib.Path(tmp) / "absent"
    check(all(folio.paused(env={"FOLIO": v}, pause_file=absent) for v in ("off", "0", "false", "no", "paused", "OFF", " Off ")),
          "paused: every spelling of off pauses without the file")
    check(not any(folio.paused(env={"FOLIO": v}, pause_file=pf) for v in ("on", "1", "true", "yes", " ON ")),
          "paused: every spelling of on overrides the file")
    check(folio.paused(env={"FOLIO": "maybe"}, pause_file=pf) and not folio.paused(env={"FOLIO": "maybe"}, pause_file=absent),
          "paused: an unknown value leaves it to the file")
check(folio.PAUSE_FILE == ROOT / "data" / "folio.paused", "the pause file is data/folio.paused")
A = folio.affordable
check(A(300, 7.5, 2560, 12600) and A(1, 2.6, 12193, 12600) and not A(1, 2.6, 12194, 12600)
      and A(876, 7.5, 2560, 12600) and not A(877, 7.5, 2560, 12600) and not A(24000, 2.6, 2560, 12600),
      "affordable: every unanswered run must fit under the ceiling less the reserve, with the Folio on each")
check(not A(1, 2.5, 12194, 12600) and A(1, 2.5, 12193.9, 12600),
      "affordable: a queue that exactly fills what is left is not affordable (strictly under)")
check(not A(1, 2.6, 0, 12600, observed=False) and not A(1, 2.6, 0, 0) and not A(1, 2.6, 0, None) and A(0, 2.6, 0, 12600)
      and folio.RESERVE == 400.0 and folio.EST_COST == 3.5,
      "affordable: never without a quota reading or a ceiling")

# --- 4b. a request that carries the Folio comes back after two transport failures --------------
import wcl_client as W                       # noqa: E402


class _Resp:
    def __init__(self, status=200, payload=None, junk=False):
        self.status_code, self._p, self._junk = status, payload, junk
        self.headers = {"Retry-After": "1"} if status == 429 else {}

    def json(self):
        if self._junk:
            raise ValueError("not json")
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise W.requests.HTTPError(f"HTTP {self.status_code}")


class _Sess:
    def __init__(self, script):
        self.script, self.calls, self.headers = list(script), 0, {}

    def post(self, url, json=None, timeout=None, **kw):
        self.calls += 1
        self.sent = (json or {}).get("query")
        step = self.script.pop(0) if self.script else "ok"
        if step == "net":
            raise W.requests.ConnectionError("connection reset")
        if step == "504":
            return _Resp(504)
        if step == "429":
            return _Resp(429)
        if step == "400":
            return _Resp(400)
        if step == "junk":
            return _Resp(200, junk=True)
        if step == "401":
            return _Resp(401)
        if step == "gone":           # one report deleted: the error's path ends at its alias, the data holds a null there
            return _Resp(200, {"errors": [{"message": "This report does not exist.", "path": ["reportData", "a0"]},
                                          {"message": "Internal server error", "path": ["reportData", "a1", "folio"]}],
                               "data": {"reportData": {"a0": None, "a1": {"table": {"data": {}}, "folio": None}},
                                        "rateLimitData": {"limitPerHour": 18000, "pointsSpentThisHour": 100, "pointsResetIn": 1800}}})
        if step == "gql":            # HTTP 200, the whole query refused: errors and no data
            return _Resp(200, {"errors": [{"message": "Internal server error"}], "data": None})
        return _Resp(200, {"data": {"reportData": {"a0": {"table": {"data": {}}}},
                                    "rateLimitData": {"limitPerHour": 18000, "pointsSpentThisHour": 100, "pointsResetIn": 1800}}})


def scripted_client(script):
    c = W.WCLClient.__new__(W.WCLClient)
    c.session, c.budget_margin, c.verbose, c.token, c.token_source = _Sess(script), 0.0, False, "x", "env"
    return c


class _quota_and_no_sleep:
    """A quota with a reading and room, sleeps that return at once, and every reservation recorded."""
    def __enter__(self):
        self.q = (fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline)
        self.real_sleep, self.real_admit, self.reserved = W.time.sleep, fd.QUOTA.admit, []
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = 18000.0, 0.7, 100.0, 0.0, True, None
        W.time.sleep = lambda s: None

        def admit(est, margin):
            self.reserved.append(est)
            return self.real_admit(est, margin)
        fd.QUOTA.admit = admit
        return self

    def __exit__(self, *a):
        self.inflight_after = fd.QUOTA.inflight
        W.time.sleep, fd.QUOTA.admit = self.real_sleep, self.real_admit
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed, fd.QUOTA.deadline = self.q


def fetch_through(script, marked, batch=None, keep_hot=False):
    if not keep_hot:
        fd.FOLIO_RUN["hot"] = 0             # each case starts with no marked request lost before it
    c = scripted_client(script)
    real_client = fd._worker_client
    fd._worker_client = lambda: c
    try:
        with _quota_and_no_sleep() as env:
            _b, rep_, _e, _s = fd._fetch_batch(batch if batch is not None else [dict(plain, _folio=marked)])
    finally:
        fd._worker_client = real_client
    fetch_through.last = (c.session, env, _e)
    return rep_, c.session.calls


for label, script in (("a network error", ["net", "ok"]), ("a 504", ["504", "ok"]), ("a reply that is not JSON", ["junk", "ok"]),
                      ("a 400", ["400", "ok"]), ("a query refused whole", ["gql", "ok"])):
    rep_, calls = fetch_through(script, marked=True)
    check(rep_ is None and calls == 1, f"transport: a marked request meeting {label} comes back at once, to be asked plain")
rep_, calls = fetch_through(["ok"], marked=True)
check(rep_ is not None and calls == 1, "transport: a marked request that is answered is an answer")
rep_, calls = fetch_through(["net", "504", "junk", "net", "504", "ok"], marked=False)
check(rep_ is not None and calls == 6, "transport: an unmarked request is retried until it answers, as before")
try:
    fetch_through(["400"], marked=False)
    raised = False
except W.requests.HTTPError:
    raised = True
check(raised, "transport: a 4xx on an unmarked request raises, as it always did")
check(folio.TRANSPORT_TRIES == 1 and folio.LOST_TRIP == 2, "transport: one try for a marked request; two in a row without the events stop the asking")
rep_, calls = fetch_through(["gql", "gql", "gql", "ok"], marked=False)
check(rep_ is not None and calls == 4, "transport: an unmarked request whose query is refused whole is sent three more times, as before")
rep_, calls = fetch_through(["gql", "gql", "gql", "gql", "ok"], marked=False)
check(rep_ is None and calls == 4 and fd.FOLIO_RUN["hot"] == 0,
      "transport: refused four times it comes back to be requeued, and an unmarked loss is not counted against the Folio")
rep_, calls = fetch_through(["gql"], marked=True)
check(rep_ is None and calls == 1 and fd.FOLIO_RUN["hot"] == 1 and fetch_through.last[1].inflight_after == 0.0,
      "transport: a marked request refused whole is counted by the workers and leaves no reservation behind")
# what _fetch_batch hands the stage when single aliases fail: the stage's FAILED rule reads `top` off it
rep_, calls = fetch_through(["gone"], marked=True, batch=[dict(plain, _folio=True), dict(plain, code="SecondOfBatch001", _folio=True)])
em = fetch_through.last[2]
check(rep_ is not None and rep_.get("a0") is None and isinstance(em, fd.AliasErrors) and em.get("a0", "").startswith("This report does not exist")
      and em.top == {"a0"} and em.get("a1") == "Internal server error",
      "fetch: the error map the stage gets says which error sits on a report itself and which on a sub-query under it")
# an expired or refused token is not the Folio's: a marked request meeting a 401 ends the run as an unmarked one does
for marked_ in (True, False):
    try:
        fetch_through(["401", "ok"], marked=marked_)
        ended = False
    except SystemExit as e:
        ended = "auth failure" in str(e)
    check(ended and fd.FOLIO_RUN["hot"] == 0, f"transport: a 401 on {'a marked' if marked_ else 'an unmarked'} request is an auth failure, not a lost Folio request")
rep_, calls = fetch_through(["net"], marked=True)
check(rep_ is None and fetch_through.last[1].inflight_after == 0.0,
      "transport: a marked request that gives up leaves no reservation behind")
# a batch marked before the stage stopped asking, picked up by a worker after: sent plain, and counted
fd.FOLIO_RUN.update(tripped=1, unsent=0)
late = [dict(plain, _folio=True), dict(bundled, _folio=True), dict(lean, _folio=False)]
rep_, calls = fetch_through(["ok"], marked=True, batch=late)
check("folio" not in fetch_through.last[0].sent and fetch_through.last[1].reserved == [2.6 + 7.5 + 3.0]
      and not any(f["_folio"] for f in late) and fd.FOLIO_RUN["unsent"] == 2,
      "fetch: a marked batch a worker starts after the stage stopped asking is sent plain, reserved plain and counted")
fd.FOLIO_RUN.update(tripped=0, unsent=0, hot=0)
# the workers' own count: marked requests that failed in a row, as the workers saw them
rep_, calls = fetch_through(["net"], marked=True)
rep_, calls = fetch_through(["504"], marked=True, keep_hot=True)
check(fd.FOLIO_RUN["hot"] == 2, "fetch: each marked request a worker loses is counted where the next worker reads it")
hot_b = [dict(plain, _folio=True)]
rep_, calls = fetch_through(["ok"], marked=True, batch=hot_b, keep_hot=True)
check(rep_ is not None and "folio" not in fetch_through.last[0].sent and fd.FOLIO_RUN["unsent"] == 1 and fd.FOLIO_RUN["hot"] == 2,
      "fetch: after two lost in a row the next marked batch is sent plain at once, before the stage has read the losses")
fd.FOLIO_RUN.update(hot=1, unsent=0)
rep_, calls = fetch_through(["ok"], marked=True, keep_hot=True)
check(rep_ is not None and "folio: events(" in fetch_through.last[0].sent and fd.FOLIO_RUN["hot"] == 0,
      "fetch: one loss does not hold the next marked request back, and an answer starts the count again")
fd.FOLIO_RUN.update(tripped=0, unsent=0, hot=0)
rep_, calls = fetch_through(["429", "429", "ok"], marked=True)
check(rep_ is not None and calls == 3, "transport: a 429 is not a transport failure: a marked request waits it out")
c0 = scripted_client(["504", "504", "net", "ok"])
with _quota_and_no_sleep():
    d0 = c0.query("{ worldData { x } }", est_cost=1.0)
check(c0.session.calls == 4 and "rateLimitData" in d0,
      "transport: a caller that does not ask for the bound is retried until answered, as every other caller relies on")
# what a batch actually sends and reserves: the request text is batch_query's, the reservation batch_est_cost's
mixed3 = [dict(plain, _folio=True), dict(bundled, _folio=True), dict(lean, _folio=False)]
rep_, calls = fetch_through(["ok"], marked=True, batch=mixed3)
sess, env = fetch_through.last[:2]
check(sess.sent.startswith(fd.batch_query(mixed3).rstrip()[:-1]) and sess.sent.count("folio: events(") == 2
      and sess.sent.count("folioDmg: table(") == 2 and "rateLimitData" in sess.sent,
      "fetch: the text that leaves the process is batch_query's, with the two sub-queries for each marked run")
check(env.reserved == [fd.batch_est_cost(mixed3)] and env.reserved[0] == 2.6 + 7.5 + 3.0 + 2 * 3.5,
      "fetch: the governor is asked for batch_est_cost of the batch, the Folio's share included")
rep_, calls = fetch_through(["ok"], marked=False, batch=[dict(plain), dict(bundled)])
sess, env = fetch_through.last[:2]
check("folio" not in sess.sent and env.reserved == [2.6 + 7.5], "fetch: an unmarked batch sends and reserves what it always did")
rr = fd._fetch_batch.__code__.co_names
errs_ = fd.alias_error_map([{"message": "x", "path": ["reportData", "a0"]}])
check(isinstance(errs_, fd.AliasErrors) and errs_.top == {"a0"}, "fetch: the error map the stage reads says which errors sit on the report")
import inspect                               # noqa: E402
_main = inspect.getsource(fd.main)
_h = _main[_main.index("except QuotaDeadline"):]
check("folio_report()" in _h[:_h.index("export()")],
      "main: after a quota stop the Folio's lines are written before the export")
check(folio.stat_rune({"a": {"1287770": 5, "1287774": 5}}) == 1287774 and folio.stat_rune({"a": {"1287770": 6, "1287774": 5}}) == 1287770,
      "stat_rune: the most applications; on a tie the larger id, always the same one")

# --- 5. the summary stage, end to end with a faked fetch ---------------------------------------
NOW_MS = int(time.time() * 1000)


def ranking(code, minutes_ago):
    # an hour apart and each with its own clock: two listings closer than two minutes with one clock are one run
    r = {"report": {"code": code, "fightID": 8}, "server": {"region": "EU"}, "duration": 1_100_000 + 7_000 * minutes_ago,
         "score": 400.0, "medal": "gold", "affixes": [9, 10], "bracketData": 16,
         "startTime": NOW_MS - minutes_ago * 60_000}
    if code.startswith("Team"):
        r["team"] = ROSTER                    # a roster: the quota gate admits the run to the six-table bundle
    return r


sent = []
SLOT = {}          # code -> its own hour, so no two fixture runs look like one
ROSTER = [{"class": c["type"], "spec": c["specs"][0]["spec"]} for c in rd["a0"]["table"]["data"]["composition"]]
lost_once = set()  # runs the fake has already lost once (it answers them the next time)
calls_log = []     # per call of the fake: (marked, start, end)
import threading                             # noqa: E402
_lock = threading.Lock()


def fake_fetch(batch):
    t_start = time.monotonic()
    marked_b = bool(batch) and bool(batch[0].get("_folio"))
    if any(f["code"].startswith("Strip") for f in batch):
        for f in batch:                              # what a worker does to a marked batch it picks up after the stop
            f["_folio"] = False
        fd.FOLIO_RUN["unsent"] += len(batch)
    rep, errs = {}, fd.AliasErrors()
    lose = False
    for i, f in enumerate(batch):
        with _lock:
            sent.append((f["code"], bool(f.get("_folio")), fd.batch_query([f]), fd.batch_est_cost([f]), bool(f.get("_bundle"))))
        n = {"table": table}
        c = f["code"]
        if c.startswith("LoseOnce") or (c.startswith("LoseMarked") and f.get("_folio")):
            with _lock:
                if c not in lost_once:
                    lost_once.add(c)
                    lose = True
        if f.get("_folio"):
            if c.startswith("Err"):
                n.update({folio.EVENTS: None, folio.TABLE: None})
                errs[f"a{i}"] = "Internal server error"
            elif c.startswith("Cut"):
                n.update({folio.EVENTS: {"data": ROWS, "nextPageTimestamp": 99}, folio.TABLE: None})
            elif c.startswith("TabOnly"):
                n.update({folio.EVENTS: None, folio.TABLE: TABLE})
            elif c.startswith("NoSummary"):
                n = {"table": None, folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE}
                errs[f"a{i}"] = "Internal server error"
            else:
                n.update({folio.EVENTS: {"data": ROWS, "nextPageTimestamp": None}, folio.TABLE: TABLE})
        if c.startswith("GoneSoft") and f.get("_folio"):
            n = None
            errs[f"a{i}"] = "This report does not exist."     # a permanent-looking message, NOT on the report node
        if f["code"].startswith("Gone") and not f["code"].startswith("GoneSoft"):
            n = None
            errs[f"a{i}"] = "This report does not exist."
            if f["code"].startswith("GoneTop"):
                errs.top.add(f"a{i}")              # the error's path ends at the alias: it is on the report itself
        rep[f"a{i}"] = n
    if SLOW[0]:
        time.sleep(SLOW[0])
    with _lock:
        calls_log.append((marked_b, t_start, time.monotonic()))
    if lose or any(f["code"].startswith("Boom") and f.get("_folio") for f in batch):
        return batch, None, {}, 0.0                  # the whole request failed, as _fetch_batch reports it
    return batch, rep, errs, 0.0


SLOW = [0.0]       # seconds each faked request takes (so what is in flight together can be seen)


def stage(tp, codes, spent, observed=True, env=None, regear=None):
    """One summary stage over `codes` (newest first), the quota reading set as given."""
    raw = tp / "raw"
    raw.mkdir(exist_ok=True)
    with (raw / "rankings.jsonl").open("w") as fh:
        fh.write(json.dumps({"enc": 12993, "bracket": 15, "rankings": [ranking(c, 30 + 60 * SLOT.setdefault(c, len(SLOT))) for c in codes]}) + "\n")
    fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed = 18000.0, 0.7, float(spent), 0.0, observed
    old_env = os.environ.get("FOLIO")
    if env is not None:
        os.environ["FOLIO"] = env
    sent.clear()
    calls_log.clear()
    fd._OUTPUTS.clear()
    try:
        fd.fetch_summaries(None, regear=regear)
    finally:
        if env is not None:
            if old_env is None:
                os.environ.pop("FOLIO", None)
            else:
                os.environ["FOLIO"] = old_env
    health = dict(line.split("=", 1) for line in (fd.PROCESSED / "fetch_health.txt").read_text().splitlines() if "=" in line)
    gear = [json.loads(line) for line in fd.GEAR_FILE.read_text().splitlines()]
    done = dict(line.split("\t", 1) for line in fd.SUMMARIES_DONE.read_text().splitlines())
    return health, gear, done


saved = {k: getattr(fd, k) for k in ("ROOT", "RAW", "PROCESSED", "RANKINGS_FILE", "SUMMARIES_DONE", "PLAYERS_FILE", "GEAR_FILE",
                                     "RUNS_FILE", "EXEC_GATE_FILE", "LEDGER_FILE", "SWEEP_STATS_FILE", "GEAR_CSV", "CSV_FILE",
                                     "_fetch_batch")}
qsaved = (fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed)
psaved = folio.PAUSE_FILE
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    folio.PAUSE_FILE = tp / "folio.paused"        # the stage below must not see the repository's own switch
    (tp / "data").mkdir()
    fd.ROOT, fd.RAW, fd.PROCESSED = tp, tp / "raw", tp / "processed"
    fd.PROCESSED.mkdir()
    fd.RANKINGS_FILE = fd.RAW / "rankings.jsonl"
    fd.SUMMARIES_DONE = fd.PROCESSED / "summaries_done.txt"
    fd.PLAYERS_FILE = fd.PROCESSED / "players.jsonl"
    fd.GEAR_FILE = fd.PROCESSED / "gear.jsonl"
    fd.RUNS_FILE = fd.PROCESSED / "runs.jsonl"
    fd.EXEC_GATE_FILE = fd.PROCESSED / "exec_quota.json"
    fd.LEDGER_FILE = fd.PROCESSED / "discovered.jsonl"
    fd.SWEEP_STATS_FILE = fd.PROCESSED / "sweep_stats.json"
    fd.GEAR_CSV = tp / "gear.jsonl.gz"
    fd.CSV_FILE = tp / "data" / "mythic_runs.csv.gz"
    fd.fetch_summaries.hero = _Hero()
    fd._fetch_batch = fake_fetch
    os.environ["EXPORT_GEAR"] = "0"
    os.environ.pop("FOLIO", None)
    try:
        # (a) room in the hour: every run is asked; one answers, one errors on both sub-queries, one is cut
        h, gear, done = stage(tp, ["GoodRunCode00001", "ErrRunCode000002", "CutRunCode000003"], spent=3000)
        check(sorted(s[:2] for s in sent) == [("CutRunCode000003", True), ("ErrRunCode000002", True), ("GoodRunCode00001", True)]
              and all("folio: events(fightIDs: [8]" in s[2] and s[3] == 2.6 + 3.5 for s in sent),
              "stage: with room in the hour every run is marked, asked with the sub-queries and reserved 6.1")
        check(done == {"GoodRunCode00001:8": "OK", "ErrRunCode000002:8": "OK", "CutRunCode000003:8": "OK"},
              "stage: all three runs are journaled OK, the one whose Folio errored included")
        g = {(r["report_code"], r["actor"]): r for r in gear}
        check(len(gear) == 14 and g[("GoodRunCode00001", 162)]["folio"] == out[162]
              and all("folio" not in r for r in gear if r["report_code"] == "ErrRunCode000002")
              and all(r["folio"].get("x") == 1 and "t" not in r["folio"] for r in gear if r["report_code"] == "CutRunCode000003"),
              "stage: the gear journal carries the record for the run that answered, none for the errored one, a flagged one for the cut page")
        check(h["folio.paused"] == "0" and h["folio.asked"] == "3" and h["folio.held"] == "0" and h["folio.runs"] == "2"
              and h["folio.runs_parsed"] == "3" and h["folio.events"] == "2" and h["folio.table"] == "1" and h["folio.cut"] == "1"
              and h["folio.players"] == "10" and h["folio.players_stat"] == "6" and h["folio.stray"] == "8"
              and h["folio.errors"] == "0" and h["folio.rows"] == str(2 * (len(ROWS) - 2))
              and h["folio.lost_batches"] == "0" and h["folio.tripped"] == "0",
              f"stage: the health lines ({ {k: v for k, v in h.items() if k.startswith('folio.')} })")
        # (b) an hour that cannot afford even one run with it: the run goes without, and nothing journaled is asked again
        h, gear, done = stage(tp, ["LateRunCode00004", "GoodRunCode00001"], spent=12194)
        check([s[:2] for s in sent] == [("LateRunCode00004", False)] and "folio" not in sent[0][2] and sent[0][3] == 2.6
              and h["folio.asked"] == "0" and h["folio.held"] == "1" and h["folio.players"] == "0"
              and done.get("LateRunCode00004:8") == "OK"
              and all("folio" not in r for r in gear if r["report_code"] == "LateRunCode00004"),
              "stage: an hour that cannot afford it asks the run as before, counted as held; a journaled run is not asked again")
        # (c) no quota reading at all: not asked
        h, gear, done = stage(tp, ["BlindRunCode0005"], spent=0, observed=False)
        check([s[:2] for s in sent] == [("BlindRunCode0005", False)] and h["folio.held"] == "1",
              "stage: without a quota reading the run goes without the Folio")
        # (e) a request that fails whole while it carries the Folio: the retry round asks without it
        h, gear, done = stage(tp, ["BoomRunCode00007"], spent=100)
        check([s[:2] for s in sent] == [("BoomRunCode00007", True), ("BoomRunCode00007", False)]
              and "folio" not in sent[1][2] and done.get("BoomRunCode00007:8") == "OK"
              and h["folio.asked"] == "1" and h["folio.held"] == "0" and h["folio.players"] == "0"
              and h["folio.lost_batches"] == "1" and h["folio.tripped"] == "0"
              and all("folio" not in r for r in gear if r["report_code"] == "BoomRunCode00007"),
              "stage: a request that fails with the Folio in it is retried without and the run is journaled; one loss does not stop the asking")
        # (f) a report that is gone: never marked FAILED on the answer to a Folio request, only on the retry's
        h, gear, done = stage(tp, ["GoneRunCode00008"], spent=100)
        check([s[:2] for s in sent] == [("GoneRunCode00008", True), ("GoneRunCode00008", False)]
              and done.get("GoneRunCode00008:8", "").startswith("FAILED\tThis report does not exist"),
              "stage: a gone report is marked FAILED by the plain retry, not by the Folio request")
        # (g) a quota stop out of a worker: fetch_summaries never reaches its last lines; folio_report still writes them
        class _Stop(fd.QuotaDeadline):
            pass

        def stop_fetch(batch):
            if any(f["code"].startswith("Stop") for f in batch):
                raise _Stop("the hour is spent")
            return fake_fetch(batch)
        fd._fetch_batch = stop_fetch
        try:
            stage(tp, ["StopRunCode00009"], spent=100)
            stopped = False
        except fd.QuotaDeadline:
            stopped = True
        finally:
            fd._fetch_batch = fake_fetch
        before_report = (fd.PROCESSED / "fetch_health.txt").read_text()
        fd.folio_report()
        after_report = dict(line.split("=", 1) for line in (fd.PROCESSED / "fetch_health.txt").read_text().splitlines() if "=" in line)
        check(stopped and "folio.asked=" not in before_report and after_report.get("folio.asked") == "1"
              and after_report.get("folio.players") == "0",
              "stage: after a quota stop the Folio lines are missing until folio_report() writes them, as main() does")
        # (h) the committed switch itself, seen by the stage
        folio.PAUSE_FILE.write_text("")
        h, gear, done = stage(tp, ["FileRunCode00010"], spent=100)
        folio.PAUSE_FILE.unlink()
        check(sorted(s[:2] for s in sent) == [("FileRunCode00010", False), ("StopRunCode00009", False)] and h["folio.paused"] == "1",
              "stage: data/folio.paused asks no run for it; the run the quota stop left behind is fetched plain")
        # (i) the gear export: last copy wins, and the Folio of an earlier copy is carried onto the copy that is kept
        n_before = sum(1 for r in gear if r["report_code"] == "GoodRunCode00001")
        g0 = next(r for r in gear if r["report_code"] == "GoodRunCode00001" and r["actor"] == 162)
        bare = {k: v for k, v in g0.items() if k != "folio"}
        with fd.GEAR_FILE.open("a") as fh:
            for r in gear:                       # the whole run journaled again by a path that did not ask
                if r["report_code"] == "GoodRunCode00001":
                    fh.write(json.dumps({**{k: v for k, v in r.items() if k != "folio"}, "gear": "regeared"}, ensure_ascii=False) + "\n")
            fh.write(json.dumps({**bare, "report_code": "PlainTwiceCode01", "gear": "first"}) + "\n")       # no Folio on either copy
            fh.write(json.dumps({**bare, "report_code": "PlainTwiceCode01", "gear": "second"}) + "\n")
            fh.write(json.dumps({**bare, "report_code": "BothCarryCode001", "gear": "first", "folio": {"v": 1, "t": 1}}) + "\n")
            fh.write(json.dumps({**bare, "report_code": "BothCarryCode001", "gear": "second", "folio": {"v": 1, "t": 2}}) + "\n")
            fh.write(json.dumps({**bare, "report_code": "NullThenNone0001", "gear": "first", "folio": None}) + "\n")
            fh.write(json.dumps({**bare, "report_code": "NullThenNone0001", "gear": "second"}) + "\n")
        fd.export_gear()
        import gzip as _gz
        exp = [json.loads(line) for line in _gz.open(fd.GEAR_CSV, "rt")]
        one = lambda code: [r for r in exp if r["report_code"] == code]      # noqa: E731
        good = one("GoodRunCode00001")
        check(len(good) == n_before == 5 and all(r["gear"] == "regeared" for r in good)
              and {r["actor"]: r["folio"] for r in good} == {r["actor"]: r["folio"] for r in gear if r["report_code"] == "GoodRunCode00001"},
              "export: the later copy of each record is kept, with the Folio of the earlier copy put onto it")
        check([r["gear"] for r in one("PlainTwiceCode01")] == ["second"] and "folio" not in one("PlainTwiceCode01")[0],
              "export: two copies without a Folio: the last one, as ever")
        check([(r["gear"], r["folio"]) for r in one("BothCarryCode001")] == [("second", {"v": 1, "t": 2})],
              "export: two copies with a Folio: the last one, with its own")
        check([r["gear"] for r in one("NullThenNone0001")] == ["second"] and "folio" not in one("NullThenNone0001")[0],
              "export: a null is not a Folio and is not carried")
        fd.GEAR_FILE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in gear))     # the journal as it was
        # (i2) one rule, two keepers: the export and the builder's journal pass give the builder the same Folio AND the same gear
        import build_site_data as bsd
        WHOLE = {"v": 1, "a": {"1287772": 60}, "d": {"1286970": [70, 400000, 0]}, "t": 6000000}
        WHOLE2 = {"v": 1, "a": {"1287774": 55}, "d": {"1286716": [90, 500000, 0]}, "t": 7000000}
        TAB, CUT = {"v": 1, "t": 5}, dict(WHOLE2, x=1)
        G, B, T = True, False, "talents"        # a copy with gear, a copy with neither gear nor talents, a copy with talents and no gear
        # label -> (the copies in journal order as (Folio or None, geared), the Folio wanted, the copy wanted)
        two = {"whole, then the table alone": ([(WHOLE, G), (TAB, G)], WHOLE, 1),
               "whole, then a cut page": ([(WHOLE, G), (CUT, G)], WHOLE, 1),
               "whole, then no key": ([(WHOLE, G), (None, G)], WHOLE, 1),
               "the table alone, then whole": ([(TAB, G), (WHOLE, G)], WHOLE, 1),
               "a cut page, then the table alone": ([(CUT, G), (TAB, G)], TAB, 1),
               "whole, whole, then no key": ([(WHOLE, G), (WHOLE2, G), (None, G)], WHOLE2, 2),
               "whole, a cut page, the table alone": ([(WHOLE, G), (CUT, G), (TAB, G)], WHOLE, 2),
               "no key twice": ([(None, G), (None, G)], None, 1),
               # what the Folio's backfill writes: a record with the Folio and nothing else, after the geared one
               "a geared record, then the Folio alone": ([(None, G), (WHOLE, B)], WHOLE, 0),
               "the Folio alone, then a geared record without it": ([(WHOLE, B), (None, G)], WHOLE, 1),
               "geared with a whole Folio, then the table alone on a bare record": ([(WHOLE, G), (TAB, B)], WHOLE, 0),
               "geared with the table alone, then a whole Folio on a bare record": ([(TAB, G), (WHOLE2, B)], WHOLE2, 0),
               "two bare records with a Folio": ([(WHOLE, B), (WHOLE2, B)], WHOLE2, 1),
               "geared, the Folio alone, geared again without": ([(None, G), (WHOLE, B), (None, G)], WHOLE, 2),
               "geared, the Folio alone, then the table alone on a bare record": ([(None, G), (WHOLE, B), (TAB, B)], WHOLE, 0),
               "geared, a bare record without a Folio": ([(None, G), (None, B)], None, 0),
               "a bare record, then a bare record with the Folio": ([(None, B), (WHOLE, B)], WHOLE, 1),
               # a Folio set aside from a line that is not kept must not outlive a later Folio on a line that is
               "geared, the Folio alone, geared with a whole Folio, geared without": ([(None, G), (WHOLE, B), (WHOLE2, G), (None, G)], WHOLE2, 3),
               "the Folio alone, geared with the table alone, the Folio alone again": ([(WHOLE, B), (TAB, G), (WHOLE2, B)], WHOLE2, 1),
               "geared with a cut page, the Folio alone, geared with the table alone": ([(CUT, G), (WHOLE, B), (TAB, G)], WHOLE, 2),
               # talents without gear are a record's content too: the Folio alone never takes its place
               "talents without gear, then the Folio alone": ([(None, T), (WHOLE, B)], WHOLE, 0),
               "the Folio alone, talents without gear, the Folio alone again": ([(TAB, B), (None, T), (WHOLE, B)], WHOLE, 1)}
        jf = tp / "two_rules.jsonl"
        gear_of = lambda n_, c_: [{"id": 1000 + 10 * n_ + c_, "ilvl": 344}]      # noqa: E731
        with jf.open("w") as fh:
            for n_, (copies, _want, _kept) in enumerate(two.values()):
                for c_, (fo, geared) in enumerate(copies):
                    rec = {**bare, "report_code": f"TwoRules{n_:08d}", "gear": gear_of(n_, c_) if geared is True else None,
                           "talents": [[n_, c_, 1]] if geared == T else None, "actor": c_}
                    if fo is not None:
                        rec["folio"] = fo
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        keep_paths = (fd.GEAR_FILE, fd.GEAR_CSV, bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT)
        fd.GEAR_FILE, fd.GEAR_CSV = jf, tp / "two_rules.jsonl.gz"
        try:
            fd.export_gear()
            exp_rows = [json.loads(line) for line in _gz.open(fd.GEAR_CSV, "rt")]
            exp2 = {r["report_code"]: r for r in exp_rows}
            bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = jf, tp / "absent.gz"
            gj_j = bsd.gear_journal_pass(None)
            bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = tp / "absent.jsonl", fd.GEAR_CSV
            gj_e = bsd.gear_journal_pass(None)
        finally:
            fd.GEAR_FILE, fd.GEAR_CSV, bsd.GEAR_JOURNAL, bsd.GEAR_EXPORT = keep_paths
        check(len(exp_rows) == len(two), "export: one record per player, whatever the copies")
        for n_, (label, (copies, want_fo, kept)) in enumerate(two.items()):
            code = f"TwoRules{n_:08d}"
            k_ = bsd._gear_key(code, bare["fight_id"], bare["character"], bare["server"])
            want_gear = gear_of(n_, kept) if copies[kept][1] is True else None
            check(exp2[code].get("folio") == want_fo and exp2[code]["actor"] == kept and exp2[code]["gear"] == want_gear
                  and exp2[code]["talents"] == ([[n_, kept, 1]] if copies[kept][1] == T else None),
                  f"export, {label}: copy {kept} is kept ({'geared' if want_gear else 'talents alone' if copies[kept][1] == T else 'bare'}), with the Folio the rule names")
            check(gj_j.folio.get(k_) == want_fo and gj_e.folio.get(k_) == want_fo
                  and (gj_j.meta.get(k_) or {}).get("gear") == (gj_e.meta.get(k_) or {}).get("gear") == ([g for g in want_gear] if want_gear else None),
                  f"export and builder, {label}: read from the journal or from the export, the builder gets the same Folio and the same gear")
        check(all(folio.whole(r) == bsd._folio_whole(r) for r in (WHOLE, WHOLE2, TAB, CUT, None, {}, {"a": {}}, {"a": {}, "d": {}}, {"a": [], "d": {}},
                                                                 {"a": {}, "d": {}, "x": 0}, {"a": {}, "d": {}, "x": 1}, "x", 3)),
              "export and builder: one definition of a whole Folio record")
        # (j) the probe: the first marked batch goes out alone; lost, the other batches go plain and every run is journaled
        codes = ["BoomProbe%07d" % 0] + ["ProbeRun%08d" % i for i in range(1, 20)]
        h, gear, done = stage(tp, codes, spent=100)
        first8 = {c for c in codes[:8]}
        order = [c[0] for c in sorted(calls_log, key=lambda c: c[1])]
        check({s[0] for s in sent if s[1]} == set(codes) and [s[1] for s in sent[:16]] == [True] * 16 and order[:2] == [True, True]
              and all(done.get(c + ":8") == "OK" for c in codes) and len(sent) == 20 + 8
              and h["folio.asked"] == "20" and h["folio.lost_batches"] == "1" and h["folio.tripped"] == "0" and h["folio.players"] == "60",
              "stage: the first marked batch is lost; the next goes out alone too, answers, and the rest follow; all twenty runs are journaled")
        mc = sorted((c for c in calls_log if c[0]), key=lambda c: c[1])
        check(len(mc) >= 3 and mc[1][1] >= mc[0][2] and mc[2][1] >= mc[1][2], "stage: each of the two probes was out alone")
        codes = ["BoomProbe%07d" % i for i in range(100, 116)] + ["AfterTwo%08d" % i for i in range(16)]
        h, gear, done = stage(tp, codes, spent=100)
        check({s[0] for s in sent if s[1]} == set(codes[:16]) and all(done.get(c + ":8") == "OK" for c in codes) and len(sent) == 32 + 16
              and h["folio.asked"] == "16" and h["folio.lost_batches"] == "2" and h["folio.tripped"] == "1" and h["folio.players"] == "0",
              "stage: two probes lost in a row stop the asking; the rest of the queue goes plain and every run is journaled")
        # (k) the answers come back without the events: after one batch of them the stage stops paying
        codes = ["ErrEmpty%08d" % i for i in range(24)]
        h, gear, done = stage(tp, codes, spent=100)
        check(sum(1 for s in sent if s[1]) == 8 and len(sent) == 24 and all(done.get(c + ":8") == "OK" for c in codes)
              and h["folio.asked"] == "8" and h["folio.tripped"] == "1" and h["folio.events"] == "0" and h["folio.runs_parsed"] == "8"
              and h["folio.lost_batches"] == "1",
              "stage: eight answers without the events and the stage stops asking; the runs are journaled")
        h, gear, done = stage(tp, ["ErrFew%010d" % i for i in range(5)], spent=100)
        check(h["folio.asked"] == "5" and h["folio.answered"] == "5" and h["folio.lost_batches"] == "1" and h["folio.tripped"] == "0",
              "stage: five answers without the events are a request that brought nothing, and too few to stop the asking on")
        # (l) a healthy stage of several batches: the probe first, then every batch marked
        codes = ["ManyRuns%08d" % i for i in range(40)]
        h, gear, done = stage(tp, codes, spent=100)
        check([s[1] for s in sent] == [True] * 40 and {s[0] for s in sent[:8]} == set(codes[:8]) and h["folio.asked"] == "40"
              and h["folio.tripped"] == "0" and h["folio.runs"] == "40" and h["folio.players"] == "200",
              "stage: a healthy stage marks every batch, the newest eight first and alone")
        # (m) a queue the hour cannot afford with the Folio: nothing is marked until what is left fits
        codes = ["Backlog%09d" % i for i in range(400)]
        SLOW[0] = 0.01
        h, gear, done = stage(tp, codes, spent=12600 - 400 - 3300)      # room for 299 runs at 7.5 + 3.5: every waiting run is priced as a bundled one
        SLOW[0] = 0.0
        marked_ = [s[0] for s in sent if s[1]]
        mcalls = sorted((c for c in calls_log if c[0]), key=lambda c: c[1])
        check(len(mcalls) >= 2 and all(o[1] >= mcalls[0][2] for o in mcalls[1:]),
              "stage: when a queue becomes affordable midway, its first marked request still goes out before any other marked one")
        check(len(sent) == 400 and all(done.get(c + ":8") == "OK" for c in codes) and 0 < len(marked_) < 400 - 224 + 8
              and set(marked_) <= set(codes[-180:]) and h["folio.held"] == str(400 - len(marked_)) and h["folio.asked"] == str(len(marked_))
              and h["folio.tripped"] == "0",
              f"stage: a queue too long for the hour goes unmarked; only its tail, once it fits, is asked ({len(marked_)} of 400)")
        h, gear, done = stage(tp, ["Backlog2%08d" % i for i in range(400)], spent=12600 - 400 - 2400)   # 218 runs: fewer than are in flight
        check(not any(s[1] for s in sent) and h["folio.asked"] == "0" and h["folio.held"] == "400",
              "stage: when the batches in flight alone would not fit, no run of the queue is marked")
        # (n) a gone report whose error sits on the report node: marked FAILED on the first answer, marked or not
        h, gear, done = stage(tp, ["GoneTopRun000011"], spent=100)
        check([s[:2] for s in sent] == [("GoneTopRun000011", True)]
              and done.get("GoneTopRun000011:8", "").startswith("FAILED\tThis report does not exist") and h["folio.tripped"] == "0",
              "stage: an error on the report itself marks the run FAILED at once, with no second request")
        em = fd.alias_error_map([{"message": "This report does not exist.", "path": ["reportData", "a3"]},
                                 {"message": "Internal server error", "path": ["reportData", "a5", "folio"]},
                                 {"message": "no path"}, {"message": "odd", "path": ["reportData", "a7", "table", "data"]}])
        check(dict(em) == {"a3": "This report does not exist.", "a5": "Internal server error", "a7": "odd"} and em.top == {"a3"},
              "alias_error_map: the message per alias as before, and which errors sit on the report node itself")
        # (o) a queue of BUNDLED runs is priced as bundled: 40 runs at 7.5 + 3.5 need 440 points
        h, gear, done = stage(tp, ["TeamRun%09d" % i for i in range(40)], spent=12600 - 400 - 400)
        check(len(sent) == 40 and all(s[4] for s in sent) and not any(s[1] for s in sent) and h["folio.held"] == "40",
              "stage: forty bundled runs do not fit in 400 points with the Folio (they would as plain runs): none is marked")
        h, gear, done = stage(tp, ["TeamTwo%09d" % i for i in range(40)], spent=12600 - 400 - 500)
        check(len(sent) == 40 and all(s[4] and s[1] for s in sent) and sum(s[3] for s in sent) == 40 * (7.5 + 3.5) < 500
              and h["folio.asked"] == "40",
              "stage: in 500 points they fit: every one is marked, and what is reserved for the queue stays under what was left")
        h, gear, done = stage(tp, ["PlainQ%010d" % i for i in range(40)], spent=12600 - 400 - 400)
        check(len(sent) == 40 and not any(s[4] for s in sent) and not any(s[1] for s in sent) and h["folio.held"] == "40",
              "stage: forty plain runs are priced as bundled too (the queue behind a batch may be): 400 points do not afford them")
        real_bp = ex.PAUSE_FILE
        ex.PAUSE_FILE = tp / "bundle.paused"
        ex.PAUSE_FILE.write_text("")
        try:
            h, gear, done = stage(tp, ["PausedB%09d" % i for i in range(40)], spent=12600 - 400 - 400)
        finally:
            ex.PAUSE_FILE.unlink()
            ex.PAUSE_FILE = real_bp
        check(len(sent) == 40 and all(s[1] and not s[4] for s in sent) and h["folio.asked"] == "40",
              "stage: with the bundle paused every run is a plain one, 6.1 points each, and 400 points afford forty")
        # (p) what is in flight: the probe alone, then the stage's usual fourteen at once
        SLOW[0] = 0.03
        h, gear, done = stage(tp, ["ConcRun%09d" % i for i in range(240)], spent=100)
        SLOW[0] = 0.0
        log_ = sorted(calls_log, key=lambda c: c[1])
        probe = log_[0]
        peak = max(sum(1 for o in log_ if o[1] <= c[1] < o[2]) for c in log_)
        check(probe[0] and all(o[1] >= probe[2] for o in log_[1:]) and peak == fd.SUMMARY_WORKERS and len(log_) == 30
              and h["folio.asked"] == "240" and h["folio.tripped"] == "0",
              f"stage: the first marked request is out alone; after its answer {peak} run at once, as before the Folio")
        # (p2) one marked request lost in mid-stage stops nothing
        codes = ["MidRun%010d" % i for i in range(160)] + ["LoseMarked%06d" % i for i in range(8)] + ["MidTail%09d" % i for i in range(312)]
        h, gear, done = stage(tp, codes, spent=100)
        check(h["folio.lost_batches"] == "1" and h["folio.tripped"] == "0" and h["folio.asked"] == "480" and h["folio.runs"] == "472"
              and all(done.get(c + ":8") == "OK" for c in codes),
              "stage: one marked request lost in mid-stage: its eight runs go plain, every other run keeps its Folio, nothing stops")
        # (q) three marked requests lost in a row stop the asking; two, then an answer, then two, do not
        real_workers = fd.SUMMARY_WORKERS
        fd.SUMMARY_WORKERS = 1                     # one request at a time: the order of answers is the order of the queue
        try:
            def queue(tag, lost_batches, n=12):
                return [("LoseMarked" if b in lost_batches else "SeqRun") + "%s%02d%02d" % (tag, b, i) for b in range(n) for i in range(8)]
            import contextlib as _cl
            import io as _io
            buf = _io.StringIO()
            with _cl.redirect_stdout(buf):
                h, gear, done = stage(tp, queue("A", {1, 2, 3}), spent=100)
            said = buf.getvalue()
            check(h["folio.tripped"] == "1" and h["folio.lost_batches"] in ("2", "3") and 24 <= int(h["folio.asked"]) <= 40
                  and all(done.get(c + ":8") == "OK" for c in queue("A", {1, 2, 3})),
                  f"stage: two marked requests in a row that bring nothing stop the asking; every run is journaled (asked {h['folio.asked']} of 96)")
            check("::warning::the Omnium Folio is not being collected this run: " in said
                  and "requests in a row that carried it brought none of its events" in said and "STOPPED ASKING: " in said,
                  "stage: the stop is a workflow warning and is in the stage's own line")
            h, gear, done = stage(tp, queue("B", {1, 3, 5}), spent=100)
            check(h["folio.tripped"] == "0" and h["folio.lost_batches"] == "3" and h["folio.asked"] == "96"
                  and all(done.get(c + ":8") == "OK" for c in queue("B", {1, 3, 5})),
                  "stage: lost, answered, lost, answered, lost: the count starts again at an answer and the asking goes on")
        finally:
            fd.SUMMARY_WORKERS = real_workers
        # (r) a lost request that carried no Folio is not the Folio's
        h, gear, done = stage(tp, ["LoseOnce%08d" % i for i in range(16)], spent=100, env="off")
        check(h["folio.lost_batches"] == "0" and h["folio.tripped"] == "0" and h["folio.paused"] == "1"
              and all(done.get("LoseOnce%08d:8" % i) == "OK" for i in range(16)) and len(sent) == 32,
              "stage: lost requests that carried no Folio count nowhere against it; the runs are retried and journaled")
        # (s) the events judged, not the table; and where the line is
        h, gear, done = stage(tp, ["CutMany%09d" % i for i in range(16)], spent=100)
        check(h["folio.tripped"] == "0" and h["folio.asked"] == "16" and h["folio.events"] == "16" and h["folio.table"] == "0",
              "stage: answers with the events and no table are not a reason to stop")
        h, gear, done = stage(tp, ["TabOnly%09d" % i for i in range(16)], spent=100)
        check(h["folio.tripped"] == "1" and h["folio.asked"] == "8" and h["folio.events"] == "0" and h["folio.table"] == "8",
              "stage: answers with the table and no events are")
        h, gear, done = stage(tp, ["HalfGood%08d" % i for i in range(4)] + ["ErrHalf%09d" % i for i in range(4)] + ["HalfNext%08d" % i for i in range(8)], spent=100)
        check(h["folio.tripped"] == "0" and h["folio.asked"] == "16" and h["folio.answered"] == "16",
              "stage: four of eight answers with the events: the asking goes on")
        h, gear, done = stage(tp, ["ThreeOk%09d" % i for i in range(3)] + ["ErrFive%09d" % i for i in range(5)] + ["ThreeNxt%08d" % i for i in range(8)], spent=100)
        check(h["folio.tripped"] == "1" and h["folio.asked"] == "8", "stage: three of eight: it stops")
        # (t) marked runs that come back without their Summary: answered, nothing parsed, and the asking stops
        codes = ["NoSummary%07d" % i for i in range(16)]
        h, gear, done = stage(tp, codes, spent=100)
        check(h["folio.tripped"] == "1" and h["folio.asked"] == "8" and h["folio.answered"] == "8" and h["folio.runs_parsed"] == "0"
              and len(sent) == 24 and all(done.get(c + ":8") == "OK" for c in codes),
              "stage: eight marked runs answered without their Summary stop the asking; they are journaled by the plain retry")
        # (u) in one batch: an error on the report itself, and a permanent-looking one that is not
        h, gear, done = stage(tp, ["GoneTopB0000012", "GoneSoftB000013"], spent=100)
        check(sorted(s[:2] for s in sent) == [("GoneSoftB000013", False), ("GoneSoftB000013", True), ("GoneTopB0000012", True)]
              and done.get("GoneTopB0000012:8", "").startswith("FAILED") and done.get("GoneSoftB000013:8") == "OK",
              "stage: only the run whose error is on its own report is marked FAILED on a marked answer; its batch mate goes round again")
        # (v) a run fetched again for its gear is not asked for its Folio again; a new run beside it is
        SLOT["RegearNew0000014"] = 0.5       # an hour old: beside the first stage's runs, inside the window their newest anchors
        h, gear, done = stage(tp, ["RegearNew0000014", "GoodRunCode00001", "ManyRuns00000003"], spent=100, regear=(1, 60))
        # (the ledger remembers every run of the stages above, so the regear takes them all)
        check([s[0] for s in sent if s[1]] == ["RegearNew0000014"] and len(sent) > 500 and ("GoodRunCode00001", False) in {s[:2] for s in sent}
              and h["folio.asked"] == "1" and h["folio.answered"] == "1" and h["folio.players"] == "5",
              f"stage: {len(sent) - 1} runs fetched again for their gear go without the Folio (they have it, or never will); the one new run is asked")
        again_ = [r for r in gear if r["report_code"] == "GoodRunCode00001"]
        check(len(again_) == 9 and sum(1 for r in again_ if "folio" in r) == 5,
              "stage: the regear appends the four records that have gear again, without the key; the first five copies keep it")
        # (w) a quota stop in the sweep, before the stage ever ran: the report says what the switch says
        fd.FOLIO_RUN.update(paused=None, asked=0, held=0, lost=0, answered=0, unsent=0, tripped=0, why="")
        fd.FOLIO_TALLY.clear()
        os.environ["FOLIO"] = "off"
        try:
            fd.folio_report()
        finally:
            os.environ.pop("FOLIO", None)
        hh = dict(line.split("=", 1) for line in (fd.PROCESSED / "fetch_health.txt").read_text().splitlines() if "=" in line)
        fd.folio_report()
        hh2 = dict(line.split("=", 1) for line in (fd.PROCESSED / "fetch_health.txt").read_text().splitlines() if "=" in line)
        check(hh["folio.paused"] == "1" and hh2["folio.paused"] == "0" and fd.FOLIO_RUN["paused"] is None,
              "report: with no stage run it reads the switch itself, off and on")
        fd.FOLIO_RUN.update(paused=0, asked=24, unsent=8)
        fd.folio_report()
        hh3 = dict(line.split("=", 1) for line in (fd.PROCESSED / "fetch_health.txt").read_text().splitlines() if "=" in line)
        check(hh3["folio.asked"] == "16" and hh3["folio.unsent"] == "8" and fd.FOLIO_RUN["asked"] == 24,
              "report: runs marked and then sent plain are not counted as asked; the tally itself is left alone")
        # (x) a probe whose marks a worker took off: it is still the probe, and the stage goes on behind it
        strip = [f"StripRun{i:08d}" for i in range(8)] + [f"AfterStrip{i:06d}" for i in range(16)]
        h, gear, done = stage(tp, strip, spent=100)
        check(all(done.get(f"{c}:8") == "OK" for c in strip)
              and [s[1] for s in sent] == [False] * 8 + [True] * 16 and calls_log[0][0] and calls_log[0][2] <= calls_log[1][1]
              and sum(1 for r in gear if r["report_code"].startswith("AfterStrip") and "folio" in r) == 16 * 5
              and not any("folio" in r for r in gear if r["report_code"].startswith("StripRun"))
              and h["folio.asked"] == "16" and h["folio.unsent"] == "8" and h["folio.answered"] == "16"
              and h["folio.lost_batches"] == "0" and h["folio.tripped"] == "0",
              "stage: a probe that comes back without its marks still opens the queue; the batches behind it are asked and journaled")
        # (y) a first batch of deleted reports: marked FAILED at once, and neither proof nor loss for the Folio
        goneq = [f"GoneTopY{i:08d}" for i in range(8)] + [f"AfterGone{i:07d}" for i in range(16)]
        h, gear, done = stage(tp, goneq, spent=100)
        check(all(done.get(f"{c}:8", "").startswith("FAILED") for c in goneq[:8]) and all(done.get(f"{c}:8") == "OK" for c in goneq[8:])
              and [s[1] for s in sent] == [True] * 24
              and sum(1 for r in gear if r["report_code"].startswith("AfterGone") and "folio" in r) == 16 * 5
              and h["folio.asked"] == "24" and h["folio.answered"] == "16" and h["folio.lost_batches"] == "0" and h["folio.tripped"] == "0"
              and calls_log[0][2] <= calls_log[1][1] and calls_log[1][2] <= calls_log[2][1],
              "stage: eight deleted reports at the head of the queue do not stop the asking; the next batch is the probe, and the runs behind get their Folio")
        # (z) one deleted report among seven that answer without the events: the seven are judged, and seven are under the eight it takes
        mixq = ["GoneTopZ00000001"] + [f"ErrRunZ{i:09d}" for i in range(7)]
        h, gear, done = stage(tp, mixq, spent=100)
        check(h["folio.answered"] == "7" and h["folio.lost_batches"] == "1" and h["folio.tripped"] == "0"
              and done.get("GoneTopZ00000001:8", "").startswith("FAILED") and all(done.get(f"{c}:8") == "OK" for c in mixq[1:]),
              "stage: a deleted report is left out of the answered count; the rest of its batch is judged as before")
        # (z2) a deleted report in an hour that cannot afford the Folio: nothing was asked, nothing is counted
        h, gear, done = stage(tp, ["GoneTopHeld00001"], spent=12194)
        check([s[:2] for s in sent] == [("GoneTopHeld00001", False)] and h["folio.held"] == "1" and h["folio.answered"] == "0"
              and done.get("GoneTopHeld00001:8", "").startswith("FAILED"),
              "stage: a deleted report that was not asked for its Folio is not taken off the answered count")
        # (d) paused: not asked, and not counted as held
        h, gear, done = stage(tp, ["PausedRunCode006"], spent=100, env="off")
        check([s[:2] for s in sent] == [("PausedRunCode006", False)]
              and h["folio.paused"] == "1" and h["folio.asked"] == "0" and h["folio.held"] == "0"
              and done.get("PausedRunCode006:8") == "OK" and done.get("StopRunCode00009:8") == "OK",
              "stage: FOLIO=off asks no run for it and says so")
        # (z3) a stop signal: nothing more is submitted, marked or not (the last case: it leaves 72 runs unfetched)
        def stop_at_first(batch):
            fd.STOP = True
            return fake_fetch(batch)
        fd._fetch_batch = stop_at_first
        try:
            h, gear, done = stage(tp, [f"StopSig{i:09d}" for i in range(80)], spent=100)
        finally:
            fd._fetch_batch, fd.STOP = fake_fetch, False
        check(len(sent) == 8 and sum(1 for c in done if c.startswith("StopSig")) == 8,
              f"stage: after a stop signal the batch that is out is journaled and no other is sent ({len(sent)} runs sent of 80)")
    finally:
        folio.PAUSE_FILE = psaved
        for k, v in saved.items():
            setattr(fd, k, v)
        fd.QUOTA.limit, fd.QUOTA.fraction, fd.QUOTA.spent, fd.QUOTA.inflight, fd.QUOTA.observed = qsaved

print(f"\n{'ALL OK' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
