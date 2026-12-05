#!/usr/bin/env python3
"""The Omnium Folio: what one run's log shows of each player's runes.

The Omnium Folio (patch 12.0.7; two more runes and a points reset in 12.1.7) is a tree of runes outside the
class talents: trait tree 1186, seven nodes, one rank each. Warcraft Logs does not carry it where it carries a
build. The Summary table's combatantInfo has gear, talents and stats; the custom power sets are empty and the
talent tree is the class tree alone (scripts/diag_folio.py). A rune is in a report only through what it does
during the fight (scripts/diag_folio_shape.py, diag_folio_cost.py, diag_folio_one.py, diag_folio_batch.py, all
run 2026-12-05). Every id below has been seen in a log (Echoes and the core runes' heals in diag_folio_batch's
runs), but for two that the game's tables list and no sampled key showed: Echoes' heal 1303071 and the Orbs form
of Critical Mass's heal 1325432. They are asked for all the same, from the first run collected:

  node                what a log shows of it                                    spell id
  core rune           Unleashed Fire: its damage, its heal                      1286970, 1263002
                      Void-Touched Orbs: its damage, its heal, the Orbs aura    1286716, 1286721, 1287425
  defensive rune      Void-Tainted Shell: its aura                              1287955
                      Lynxlike Reflexes: its aura                               1287978
                      Self-Mending: its heal                                    1287908
  Lingering           (no choice; its damage is thousands of ticks, not asked as events)
  stat rune           the Versatile Warrior, Masterful Cunning, Critical        1287770, 1287771,
                      Power, Burning Haste: the aura each grants                1287772, 1287774
  Empowerment         nothing (it enlarges the stat rune)
  amplifier           Echoes: its damage, its curse, its heal                   1303048, 1289063, 1303071
                      Overload, Residual Energy: nothing (they enlarge the core rune and Lingering)
  Critical Mass       its damage (the Fire and the Orbs form)                   1325140, 1325431
                      its heal (the Fire and the Orbs form)                     1325540, 1325432

Everything is attributed by SOURCE: the Lingering heal and the Orbs land on other players.

THE REQUEST (subquery): two sub-queries beside a run's Summary table, under the same report alias.
  folio     events over every event type, filtered to the ids above by type (applybuff, damage, heal,
            applydebuff). 530 to 2,860 rows a run over sixteen keys from +14 to +24 on 2026-12-05, never a
            second page (a page holds 10,000).
  folioDmg  one DamageDone table filtered to every rune's damage, Lingering included. Warcraft Logs folds
            it into one ability, "Omnium Folio", with a total per player.
Measured alone, cold, on six untouched keys: 2.3 points for the events, 3.1 to 3.3 with the table. Measured as
the collector sends it (diag_folio_batch.py: eight runs in one request, read back through parse_node): 2.8
points a run with the Summary table, 9.0 with the six-table bundle; 7 and 15 seconds a request; 1.5 and 4.2 MB
an answer; no error; a Folio record for each of the 80 players, 77 showing a stat rune. The cost of a request is
read from the NEXT response: rateLimitData rides in the same query and does not hold that query's own cost. A
table costs about a point, an events sub-query less, and the rows hardly matter, so one events sub-query over
all types is cheaper than one per type.

WHAT IS STORED (parse): raw counts per player, never a conclusion, on the gear journal record under "folio":
  v  the form of the request that made it       VERSION below; a count of 0 means "not seen" only for the ids
                                                that form asked for
  a  {aura id: applications}                    present whenever the events came back, {} when none were seen
  d  {damage id: [events, amount, absorbed]}    likewise
  h  {heal id: [events, amount, absorbed]}      only when seen
  c  {curse id: applications}                   only when seen
  t  the table's Folio damage for the player    present whenever the table came back (0 when the player has no row).
                                                It is the sum of amount and absorbed over every rune's damage,
                                                Lingering included: t less the d sums is Lingering's damage
  x  1                                          only when the events page was cut at its limit: counts are a floor
THE RULE FOR A PLAYER WITH SEVERAL RECORDS OF ONE RUN (a run journaled again by a path that did not ask): the
Folio is the last record that HAS the key, unless an earlier one is whole (whole() below) and that one is not.
The builder's journal pass and the gear export both keep to it; test_folio.py holds the one against the other.
A record with no "folio" key was not asked (every run fetched before this existed, a paused run, a run fetched
while the hour's quota was mostly spent). Which rune a count means is decided where it is read (the builder),
so a correction there needs no run asked again. No run is asked twice for this: it starts with the runs
fetched from the day it shipped.

THE SWITCHES. data/folio.paused (committed, so the workflow sees it) or FOLIO=off in the environment: no run is
asked for its Folio.

WHAT KEEPS IT FROM COSTING THE SWEEP ANYTHING (all in fetch_data.fetch_summaries):
  * affordable(): a batch is marked only when every run still unanswered fits in what is left of the hour's
    ceiling WITH the Folio on each, every one priced at what the governor reserves for a bundled run with the
    Folio (11 points) while the bundle is on. In an ordinary hour (up to about 800 runs waiting after a sweep of
    3,500 points) that is every run. In a backlog hour, where the stage would stop at the ceiling anyway, no run
    is marked and the hour reaches as many runs as it did before the Folio existed. Between the two, part of
    the queue goes without: the price of never letting the Folio take a run's place.
  * first round only: a run that comes back for a retry is asked as it always was. A run fetched again for
    its gear (--regear-min-key) is not asked for its Folio again.
  * a marked request gets ONE try (TRANSPORT_TRIES): on a network error, a timeout, a 5xx, a 4xx, a reply that
    is not JSON or a query GraphQL refuses whole it comes back, and the retry round asks it plain. The client otherwise re-sends the same text
    until the deadline.
  * the probe: until a marked batch has come back with the Folio's events, a marked batch goes out alone and
    nothing more is submitted until it is back. So a request that is refused, hangs or errors from the start is
    learned by one batch at a time, two at most.
  * the stage stops marking, prints a workflow warning and writes fetch.folio.tripped=1 when LOST_TRIP marked
    batches in a row bring none of the events (lost, or answered without them), or when EMPTY_MIN marked runs
    have been answered and fewer than EMPTY_SHARE of them brought the events. A run whose error sits on the
    report itself (a deleted or private report) is in neither count: it says nothing about the Folio. A batch a
    worker has not yet started is then sent plain. The next hour probes again.
  * a marked run is never marked FAILED on that answer unless the error sits on the report itself.
  * the parser cannot raise into the caller.
"""
from __future__ import annotations

import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAUSE_FILE = ROOT / "data" / "folio.paused"

STAT_AURAS = (1287770, 1287771, 1287772, 1287774)
AURAS = STAT_AURAS + (1287425, 1287955, 1287978)
DAMAGE = (1286970, 1286716, 1303048, 1325140, 1325431)
LINGERING_DAMAGE = 1287663
HEALS = (1287908, 1263002, 1286721, 1325540, 1325432, 1303071)
CURSES = (1289063,)

# The form of the request. Bump it whenever an id list or the filter below changes: a record's zero says "asked
# and not seen" only for what its own form asked.
VERSION = 1
EVENTS = "folio"            # the two aliases a Folio run carries beside its Summary
TABLE = "folioDmg"
EVENT_LIMIT = 10000         # the most rows Warcraft Logs returns in one events page
EST_COST = 3.5              # per run, reserved before the request (measured 3.05 to 3.33 cold)
RESERVE = 400.0             # points kept clear of the ceiling when judging what the hour affords
TRANSPORT_TRIES = 1         # a marked request gets one try; the retry round is its second, without the Folio
LOST_TRIP = 2               # marked batches in a row that bring none of the events before the stage stops asking
EMPTY_MIN = 8               # marked runs read before the answers are judged...
EMPTY_SHARE = 0.5           # ...and the share of them that must have brought the events


def whole(rec) -> bool:
    """The events of a record came back whole: both count dicts are there and the page was not cut.

    The one definition the collector's export keeps to; build_site_data._folio_whole is the builder's copy of
    it (the builder imports nothing from the collector), and test_folio.py compares the two."""
    return (isinstance(rec, dict) and isinstance(rec.get("a"), dict) and isinstance(rec.get("d"), dict)
            and not rec.get("x"))


def paused(env=None, pause_file=None) -> bool:
    env = os.environ if env is None else env
    flag = str(env.get("FOLIO", "")).strip().lower()
    if flag in ("off", "0", "false", "no", "paused"):
        return True
    if flag in ("on", "1", "true", "yes"):
        return False
    return pathlib.Path(pause_file if pause_file is not None else PAUSE_FILE).exists()


def affordable(unanswered, per_run_est, spent, ceiling, observed=True) -> bool:
    """True when every run still unanswered fits in what is left of the hour with the Folio on each.

    unanswered: runs of this round not yet answered, the ones in flight included (so their reserved cost is
    not counted a second time). per_run_est: what the governor reserves for one of them without the Folio.
    The price is the RESERVATION (per_run_est + EST_COST), not the measured cost, on purpose: the governor
    admits a request against its reservation, so a queue judged affordable at a lower price could still have
    its last requests refused at the ceiling. Without a quota reading the answer is no.
    """
    if not observed or not ceiling or ceiling <= 0:
        return False
    need = max(0, int(unanswered)) * (float(per_run_est) + EST_COST)
    return need < float(ceiling) - RESERVE - float(spent or 0)


def _ids(ids) -> str:
    return ", ".join(str(int(i)) for i in ids)


def subquery(fid) -> str:
    """The two sub-queries for one fight, to sit inside its report alias after the Summary table."""
    f = f"fightIDs: [{int(fid)}]"
    expr = (f'(type = \\"applybuff\\" and ability.id in ({_ids(AURAS)})) '
            f'or (type = \\"damage\\" and ability.id in ({_ids(DAMAGE)})) '
            f'or (type = \\"heal\\" and ability.id in ({_ids(HEALS)})) '
            f'or (type = \\"applydebuff\\" and ability.id in ({_ids(CURSES)}))')
    return (f'{EVENTS}: events({f}, dataType: All, limit: {EVENT_LIMIT}, filterExpression: "{expr}") '
            f'{{ data nextPageTimestamp }} '
            f'{TABLE}: table({f}, dataType: DamageDone, '
            f'filterExpression: "ability.id in ({_ids(DAMAGE + (LINGERING_DAMAGE,))})")')


def asked(node) -> bool:
    """Whether a report node was asked for its Folio: an alias that errored is present and null."""
    return isinstance(node, dict) and (EVENTS in node or TABLE in node)


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError, OverflowError):     # None, text, a list; an infinite float
        return 0


def parse(node, party_ids) -> tuple[dict, dict]:
    """({actor id: record}, facts) from a report node that was asked for its Folio.

    A player gets a record when either sub-query came back, even with nothing seen: "asked and saw nothing"
    is a different fact from "not asked". `facts` counts what happened, for the health lines: events (the
    events came back), table (the table came back), cut (the page was cut at its limit), rows, stray (rows
    whose source is not one of the party's players).
    """
    party = [p for p in party_ids if p is not None]
    facts = {"events": 0, "table": 0, "cut": 0, "rows": 0, "stray": 0}
    ev = node.get(EVENTS) if isinstance(node, dict) else None
    rows = ev.get("data") if isinstance(ev, dict) else None
    have_ev = isinstance(rows, list)
    tb = node.get(TABLE) if isinstance(node, dict) else None
    td = tb.get("data") if isinstance(tb, dict) else None
    entries = td.get("entries") if isinstance(td, dict) else None
    have_tb = isinstance(entries, list)
    if not have_ev and not have_tb:
        return {}, facts
    out = {pid: {"v": VERSION} for pid in party}
    if have_ev:
        facts["events"] = 1
        cut = ev.get("nextPageTimestamp") is not None
        facts["cut"] = int(cut)
        for rec in out.values():
            rec["a"] = {}
            rec["d"] = {}
            if cut:
                rec["x"] = 1
        for e in rows:
            if not isinstance(e, dict):
                continue
            facts["rows"] += 1
            sid = e.get("sourceID")
            rec = out.get(sid) if isinstance(sid, (int, str)) else None
            ab = e.get("abilityGameID")
            if rec is None or not isinstance(ab, (int, str)):
                facts["stray"] += 1
                continue
            k, typ = str(ab), e.get("type")
            if typ == "applybuff":
                rec["a"][k] = rec["a"].get(k, 0) + 1
            elif typ == "damage":
                c = rec["d"].setdefault(k, [0, 0, 0])
                c[0] += 1
                c[1] += _int(e.get("amount"))
                c[2] += _int(e.get("absorbed"))
            elif typ == "heal":
                c = rec.setdefault("h", {}).setdefault(k, [0, 0, 0])
                c[0] += 1
                c[1] += _int(e.get("amount"))
                c[2] += _int(e.get("absorbed"))
            elif typ == "applydebuff":
                c = rec.setdefault("c", {})
                c[k] = c.get(k, 0) + 1
    if have_tb:
        facts["table"] = 1
        totals = {e.get("id"): _int(e.get("total")) for e in entries if isinstance(e, dict)}
        for pid, rec in out.items():
            rec["t"] = totals.get(pid, 0)
    return out, facts


def stat_rune(rec) -> int | None:
    """The stat rune a record shows: the stat aura with the most applications, else None."""
    a = rec.get("a") if isinstance(rec, dict) else None
    if not isinstance(a, dict):
        return None
    seen = [(n, i) for i in STAT_AURAS if (n := _int(a.get(str(i)))) > 0]
    return max(seen)[1] if seen else None
