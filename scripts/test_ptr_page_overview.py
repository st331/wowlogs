#!/usr/bin/env python3
"""The test realm (PTR) on the Overview and beside it (Compare, Pulse, Top Comps, Trajectory): the page's own
functions, cut out of site/index.html and run under node.

Owner, 2026-12-21: "evaluate all features to see if they need changes to work with PTR. don't leave anything in a
broken state."

The test realm's first read (870 runs, 3 to 21 December) showed five things in this area, each held here on the
page's own code:

  * a payload of one region (every row of the test realm is "PTR") drew a Region filter of one chip that changes no
    figure, a dormant control: buildControls does not draw the block when the payload holds fewer than two regions
    other than "Unknown";
  * ⚖ adjusted DPS in four of its seven dungeons; the parses of the other three stayed as logged beside adjusted
    ones and only the chip's hover said so. The period note names those dungeons once, when the view holds parses of
    adjusted groups there (dnLeftOut, dnNote); its sentence for "too few pars to adjust anything" is as it was;
  * the test realm plays other dungeons every week, so two periods compared two sets of dungeons. When the two
    periods' dungeon mixes are 0.5 or more apart (total-variation distance), each period's leading dungeons (largest
    first, until 80% is covered, at most three) are named: in Compare: Time's period note (dmixCompareNote) and in
    Pulse's sub-line beside each window's n (renderPulse, run whole on made-up rows);
  * Trajectory picked its sixteen groups by the metric alone, so groups under the parse floor everywhere took places
    and drew nothing while groups that could draw were left out; and its indexed reading took the axis's first bucket
    as the base, the thinnest one, and drew nothing. It now picks among the groups that draw a point, and indexes
    against the first bucket where any candidate has a reading, which its sentences name (renderTrend, run whole);
  * the Top Comps minimum's slider tops out at the source's compMax: 100 on live, as the static markup ships it, and
    3 on the test realm, where no comp held more than three runs (at 4 and 5 no view of the first read showed a comp);
  * with both windows' dungeons named, Pulse's sub-line ran to a second line at 1920 and broke inside its reading's
    label ("⚖ adjusted" / "DPS"): the label is kept whole with its separator;
  * at the gate's top Pulse read "No groups in the current reset under these filters." under its own n of the reset,
    and Trajectory "No groups pass the minimum-runs threshold" (a control the page does not have). Where the gate is
    what empties them each now names it with the characters it asks, as the chart does; Pulse says what it said when
    the reset itself holds nothing under the filters, or when the view holds none of the reset's groups.

The review of the first round added cases its single wrong edits went through: render() sets the frames the ⚖ line
reads before it writes the period note; one parse of a group in a dungeon without a par is named (#27); a group that
draws one point is drawable, under Sort: Slope too; the indexed base is the first bucket where one group has a
reading, and a reading of 0 is none; a point of 0 (Deathless 0%) draws; Pulse names the shares at any n (#27).

Needs node on the PATH; without it the test says so and exits with status 3 (SKIP), never 0.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the page's Overview logic for the test realm was NOT executed")
    sys.exit(3)

html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
fails = 0
checks = 0


def check(cond, msg):
    global fails, checks
    checks += 1
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


def block(name, prefix=""):
    m = re.search(r"^%sfunction %s\(.*?^\}\n" % (prefix, re.escape(name)), html, re.S | re.M)
    assert m, f"{name}() not found in the page"
    return m.group(0)


def line(name):
    m = re.search(r"^function %s\([^\n]*\n" % re.escape(name), html, re.M)
    assert m, f"{name}() not found in the page"
    return m.group(0)


def const(name):
    """a top-level const: from its name to the first line that ends the statement before the next top-level line"""
    m = re.search(r"^const %s\s*=.*?;[^\n]*\n(?=\S)" % re.escape(name), html, re.S | re.M)
    assert m, f"const {name} not found in the page"
    return m.group(0)


m = re.search(r"^const SOURCES=\{.*?^\};\n", html, re.S | re.M)
assert m, "the table of sources not found in the page"
SOURCES_JS = m.group(0)
m = re.search(r"^const TABS = \[.*?^\];\n", html, re.S | re.M)
assert m, "the metric tabs not found in the page"
TABS_JS = m.group(0)
BASE = "".join([line("fmtInt"), line("esc"), const("escA"), block("qp")])

# initData's lines for the Top Comps minimum and its slider
m = re.search(r"^  state\.compMin=cfg\.compMin;[^\n]*\n.*?^  \$\(\"compmin-v\"\)\.textContent=state\.compMin;\n", html, re.S | re.M)
assert m, "initData's Top Comps minimum not found in the page"
COMPMIN_JS = m.group(0)
# buildControls' line for the Region block
m = re.search(r"^  \$\(\"f-reg\"\)\.closest\(\"details\"\)\.hidden=[^\n]*\n", html, re.M)
assert m, "buildControls' line that draws or holds the Region block not found in the page"
REGION_JS = m.group(0)
DN_JS = "".join([const("dnFewPars"), const("dnOneTxt"), block("dnLeftOut"), block("dnNote")])
MIX_JS = "".join([const("DMIX_APART"), block("dmixCount"), block("dmixLead"), block("dmixApart"), block("dmixCompareNote")])
m = re.search(r"^const PULSE_MAX = [^\n]*\n", html, re.M)
assert m, "Pulse's constants not found in the page"
PULSE_CONST = m.group(0)
SORT_JS = "".join([block("cmpCells"), const("SORTS"), block("sortState"), block("sortHead"), block("sortRows"), block("wireSort")])
KMIX_JS = "".join([const("DN_K"), block("kmixHist"), block("kmixW"), block("wqp"), block("kmixRead"), block("kmixPrev")])
PULSE_JS = "".join([block("pulseThinTitle"), block("pulseVerdict"), block("renderPulse")])
TREND_CONST = "".join(re.search(r"^const %s = [^\n]*\n" % n, html, re.M).group(0)
                      for n in ("TREND_MAX", "TREND_KEY_FLOOR", "TREND_KEY_MINP", "TREND_ILVL_MINP", "TREND_ILVL_SHARE"))
# the overlay's placements by room (trendStack, trendTicks, trendNameRoom, trendPad), which renderTrend calls: the page's
# own, and a stand-in for the one that measures glyphs on a canvas, which node has not
TREND_ROOM_JS = ("".join(re.search(r"^const %s=\d+;[^\n]*\n" % k, html, re.M).group(0) for k in ("TREND_TICK_GAP", "TREND_MR", "TREND_MARK_W"))
                 + block("trendStack") + block("trendTicks") + block("trendNameRoom") + block("trendPad") + line("trendMarkLeft")
                 + "function trendGlyphs(){ return t=>t.length*6.5 }\n")
TREND_JS = "".join([TREND_ROOM_JS, block("renderTrend"), block("trendCap"), block("renderTrendGrid")])

HARNESS = r"""
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
const out={};
%(SOURCES_JS)s
%(BASE)s
out.table={live:SOURCES.live.compMax, ptr:SOURCES.ptr.compMax};

// ---- the Top Comps minimum and its slider's top, as initData sets them
out.compmin={};
for(const id of ["live","ptr"]){
  const cfg=SOURCES[id], state={compMin:null}, el={max:"100", value:"20"}, lbl={textContent:"20"}, order=[];
  const $=x=>x==="compmin"?new Proxy(el,{set(t,k,v){ order.push(k); t[k]=String(v); return true; }}):x==="compmin-v"?lbl:null;
%(COMPMIN_JS)s
  out.compmin[id]={max:el.max, value:el.value, label:String(lbl.textContent), order};
}

// ---- the Region block, as buildControls draws or holds it
out.region=P.regions.map(regs=>{ const D={regions:regs}, det={hidden:"untouched"};
  const $=x=>x==="f-reg"?{closest:s=>s==="details"?det:null}:null;
%(REGION_JS)s
  return det.hidden; });

// ---- the period note's ⚖ line
out.dn=P.dn.map(c=>{
  const D={dungeons:c.dungeons}, DNI=c.DNI, dnOn=()=>c.dnOn;
  const mk=s=>s?{groups:new Map(s.map((g,i)=>[i,{adj:g.adj, dn:Uint32Array.from(g.dn)}]))}:null;
  const FRAME_A=mk(c.A), FRAME_B=mk(c.B);
%(DN_JS)s
  return {note:dnNote(), left:dnLeftOut()};
});

// ---- two periods' dungeon mixes
{ const D={dungeons:P.mixDungeons};
%(MIX_JS)s
  out.apartAt=DMIX_APART;
  out.apart=P.apart.map(([a,b])=>dmixApart(Float64Array.from(a),Float64Array.from(b)));
  out.lead=P.lead.map(c=>dmixLead(Float64Array.from(c)));
  const grp=c=>({groups:new Map([[7,{dn:Uint32Array.from(c.slice(0,3).concat(c.slice(3).map(()=>0)))}],[9,{dn:Uint32Array.from(c.slice(0,3).map(()=>0).concat(c.slice(3)))}]])});   // two groups that add up to the mix
  out.note=P.notes.map(([a,b])=>dmixCompareNote(a?grp(a):null,b?grp(b):null));
  out.count=[...dmixCount(new Map([[1,{dn:[1,2,0,0,0,0]}],[2,{dn:[0,3,4,0,0,0]}],[3,{}]]))];
}

// ---- Pulse, run whole: its sub-line over two windows of made-up rows
%(PULSE_CONST)s
%(SORT_JS)s
out.pulse=P.pulse.map(c=>{
  const D=c.D, R=c.R, N=R.dun.length, state={elite:false, merge:true, pctl:50, compMin:1};
  // the payload's resets (every reset any row holds, whatever the filters leave): the rows' own, or those the case names
  const weekCounts=new Map(); for(const w of (c.weeks||R.rbucket)) weekCounts.set(w,(weekCounts.get(w)||0)+1);
  const availWeeks=[...weekCounts.keys()].sort((a,b)=>a-b);
  const el=id=>({id, innerHTML:"", textContent:"", classList:{add(){}, remove(){}}, querySelectorAll:()=>[]});
  const els={"sec-pulse":el("sec-pulse"), pulse:el("pulse"), "pulse-sub":el("pulse-sub"), "pulse-note":el("pulse-note"), "pulse-caption":el("pulse-caption")};
  const $=x=>els[x];
  const window={__compPresence:{den:0, map:new Map()}}; const __compPresence=window.__compPresence;
  const baseMasks=()=>({}), rowPass=()=>true, projSkip=()=>false, groupKey=i=>R.cls[i]*100+R.spec[i], dpsAt=i=>R.dps[i];
  const fmtDay=d=>"day"+d, DNI=c.dni?{on:true}:null, dnOn=()=>!!c.dnOn, dsfx=()=>"", labStamp=()=>"", gearOn=()=>false, ilvlAText=()=>"", render=()=>{}, jumpToComps=()=>{};
  const CLASS_COLORS={};
  // the view's groups (period A's), which the gate reads: those named, else none; and its characters, from which the gate
  // asks what the case gives (effMinFor here is a stand-in: the page's own scaling is held in test_ptr_page.py)
  const FRAME_A=c.frameA?{groups:new Map(c.frameA.map(k=>[k,{}])), chars:7*(c.effMin||0)}:null, effMinFor=n=>n/7;
  let __pulse=null;
%(KMIX_JS)s
%(PULSE_JS)s
  renderPulse(c.gated.map(key=>({key})));
  return {sub:els["pulse-sub"].innerHTML, rows:(els.pulse.innerHTML.match(/<tr data-k=/g)||[]).length, cap:els["pulse-caption"].textContent};
});

// ---- Trajectory, run whole on made-up rows
%(TABS_JS)s
%(TREND_CONST)s
out.trend=P.trend.map(c=>{
  const D=c.D, R=c.R, N=R.dps.length;
  const state=Object.assign({trendMetric:"avg", pctl:50, trendAxis:"time", klo:10, khi:20, merge:true, trendNorm:"dps", trajSort:"metric", trendView:"grid"}, c.state);
  const box={innerHTML:"", clientWidth:900, querySelectorAll:()=>[]}, cap={textContent:"?"};
  const $=x=>x==="trendbox"?box:x==="trend-caption"?cap:null;
  const ILVL={has:false}, baseMasks=()=>({}), rowPass=()=>true, projSkip=()=>false, dpsAt=i=>R.dps[i], groupKey=i=>R.cls[i]*100+R.spec[i];
  const weekCounts=new Set(R.rbucket), availWeeks=[...weekCounts].sort((a,b)=>a-b);
  const fmtDay=d=>"day"+d, bucketLo=w=>100-7*w, bucketHi=w=>107-7*w, ilvlNarrowed=()=>false, ilvlText=()=>"";
  const effMinFor=n=>c.gate||1, gapsIn=()=>[], gapText=()=>"", hasTune=false, usB0=0, CLASS_COLORS={};
%(TREND_JS)s
  renderTrend();
  const h=box.innerHTML;
  const names=state.trendView==="grid"?[...h.matchAll(/<div class="tname"[^>]*>\d+\. ([^<]*?) <span/g)].map(x=>x[1])
    :[...h.matchAll(/<text [^>]*data-si="\d+">(?:┄ )?([^<]*)<\/text>/g)].map(x=>x[1]);
  const empty=(h.match(/^<div class="caption"[^>]*>(.*)<\/div>$/)||[])[1]||"";
  return {caption:cap.textContent, cards:names.length, names, empty, bad:/NaN|Infinity|undefined/.test(h+cap.textContent)};
});
console.log(JSON.stringify(out));
""" % {"SOURCES_JS": SOURCES_JS, "BASE": BASE, "COMPMIN_JS": COMPMIN_JS, "REGION_JS": REGION_JS, "DN_JS": DN_JS, "MIX_JS": MIX_JS,
       "PULSE_CONST": PULSE_CONST, "SORT_JS": SORT_JS, "KMIX_JS": KMIX_JS, "PULSE_JS": PULSE_JS, "TABS_JS": TABS_JS,
       "TREND_CONST": TREND_CONST, "TREND_JS": TREND_JS}

# ---- the cases ------------------------------------------------------------------------------------------
REGIONS = [  # (regions of the payload) -> the Region block held back
    (["PTR"], True), (["PTR", "Unknown"], True), (["Unknown"], True), ([], True),
    (["CN", "EU", "KR", "US", "Unknown"], False), (["EU", "US"], False), (["US", "Unknown", "EU"], False),
]
PTR7 = ["Magisters' Terrace", "Maisara Caverns", "Sanguine Depths", "The Stonecore", "The Underrot", "Thraegar's Stand", "Uldaman: Legacy of Tyr"]
ON = {"on": True, "S": [0, 1, 4, 5], "thin": [2, 3, 6]}       # the first read's par set: four dungeons with a par, three without
DN = [  # (name, ⚖ adjusting, DNI, period A's groups, period B's, expected sentence)
    ("the test realm's opening view: nine parses of The Stonecore beside 270 adjusted ones", True, ON,
     [{"adj": True, "dn": [3, 9, 0, 9, 0, 250, 0]}, {"adj": True, "dn": [0, 0, 0, 0, 0, 8, 0]}], None,
     "<b>⚖ DPS as logged in The Stonecore:</b> no par. "),
    ("Compare: Time against last reset: B's parses in Sanguine Depths and Uldaman are named too, in the payload's order", True, ON,
     [{"adj": True, "dn": [0, 0, 0, 9, 0, 270, 0]}], [{"adj": True, "dn": [0, 170, 10, 160, 100, 0, 8]}],
     "<b>⚖ DPS as logged in Sanguine Depths, The Stonecore, Uldaman: Legacy of Tyr:</b> no par. "),
    ("a dungeon without a par that the view holds no parse of is not named", True, ON,
     [{"adj": True, "dn": [5, 5, 0, 0, 5, 5, 4]}], None,
     "<b>⚖ DPS as logged in Uldaman: Legacy of Tyr:</b> no par. "),
    ("one parse of a group there is named too (#27, no floor): two groups with one each in A, one group with one in B", True, ON,
     [{"adj": True, "dn": [5, 5, 0, 1, 5, 5, 0]}, {"adj": True, "dn": [4, 4, 0, 1, 4, 4, 0]}], [{"adj": True, "dn": [3, 0, 0, 0, 3, 3, 1]}],
     "<b>⚖ DPS as logged in The Stonecore, Uldaman: Legacy of Tyr:</b> no par. "),
    ("every parse in a dungeon with a par: nothing to say", True, ON,
     [{"adj": True, "dn": [5, 5, 0, 0, 5, 5, 0]}], [{"adj": True, "dn": [1, 0, 0, 0, 0, 9, 0]}], ""),
    ("a group whose role has no factors (healers) is as logged everywhere: its parses there name nothing", True, ON,
     [{"adj": False, "dn": [0, 0, 7, 7, 0, 0, 7]}, {"adj": True, "dn": [4, 4, 0, 0, 4, 4, 0]}], None, ""),
    ("⚖ off: nothing is adjusted, nothing is said here", False, ON,
     [{"adj": False, "dn": [0, 0, 7, 7, 0, 0, 7]}], None, ""),
    ("⚖ off decides, whatever a group's own mark says", False, ON,
     [{"adj": True, "dn": [0, 0, 7, 7, 0, 0, 7]}], None, ""),
    ("every dungeon in view has a par (live): nothing to say", True, {"on": True, "S": [0, 1, 2, 3, 4, 5, 6], "thin": []},
     [{"adj": True, "dn": [9, 9, 9, 9, 9, 9, 9]}], None, ""),
    ("two dungeons in view, one with a par: nothing is adjusted, and the sentence is the one it was", False,
     {"on": False, "S": [5], "thin": [3]}, [{"adj": False, "dn": [0, 0, 0, 4, 0, 9, 0]}], None,
     "<b>⚖ DPS as logged here:</b> no par for The Stonecore. "),
    ("one dungeon in view: nothing to say in the note", False, {"on": False, "S": [5], "thin": []},
     [{"adj": False, "dn": [0, 0, 0, 0, 0, 9, 0]}], None, ""),
]
MIXD = ["Thraegar's Stand", "Maisara Caverns", "The Stonecore", "The Underrot", "Sanguine Depths", "Uldaman: Legacy of Tyr"]
FIRST_A = [258, 9, 9, 3, 0, 0]          # the opening view this reset: 258 of 279 parses in Thraegar's Stand
FIRST_B = [0, 179, 170, 104, 10, 8]     # last reset: 471 parses, none in Thraegar's Stand
APART = [  # (A by dungeon, B by dungeon) -> (A's leading dungeons, B's) or None
    ((FIRST_A, FIRST_B), ("Thraegar's Stand 92%", "Maisara Caverns 38%, The Stonecore 36%, The Underrot 22%")),
    (([50, 50, 0, 0, 0, 0], [100, 0, 0, 0, 0, 0]), ("Thraegar's Stand 50%, Maisara Caverns 50%", "Thraegar's Stand 100%")),   # exactly 0.5 apart
    (([51, 49, 0, 0, 0, 0], [100, 0, 0, 0, 0, 0]), None),                                                                     # 0.49 apart
    (([13, 12, 13, 12, 13, 12], [12, 13, 12, 13, 12, 13]), None),                                                             # live: every dungeon about even
    (([1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0]), ("Thraegar's Stand 100%", "Maisara Caverns 100%")),                           # one parse a side still prints its share
    (([0, 0, 0, 0, 0, 0], [5, 5, 0, 0, 0, 0]), None), (([5, 5, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0]), None), (([0] * 6, [0] * 6), None),
]
LEAD = [  # a mix -> its leading dungeons: largest first, until 80% is covered, at most three
    ([50, 30, 20, 0, 0, 0], "Thraegar's Stand 50%, Maisara Caverns 30%"),
    ([79, 11, 10, 0, 0, 0], "Thraegar's Stand 79%, Maisara Caverns 11%"),
    ([30, 25, 20, 15, 10, 0], "Thraegar's Stand 30%, Maisara Caverns 25%, The Stonecore 20%"),
    ([10, 40, 0, 40, 10, 0], "Maisara Caverns 40%, The Underrot 40%"),     # a tie keeps the payload's order
    ([0, 0, 0, 0, 0, 7], "Uldaman: Legacy of Tyr 100%"),
    ([875, 125, 0, 0, 0, 0], "Thraegar's Stand 88%"),                        # 87.5% rounds as printed elsewhere
    ([0] * 6, ""),
]
NOTES = [  # Compare: Time's period note, after B's parse count
    ((FIRST_A, FIRST_B), ". A: Thraegar's Stand 92% · B: Maisara Caverns 38%, The Stonecore 36%, The Underrot 22%."),
    (([13, 12, 13, 12, 13, 12], [12, 13, 12, 13, 12, 13]), ""),
    ((FIRST_A, None), ""), ((None, FIRST_B), ""),
]


def pulse_rows(now, prev):
    """two specs; per window a list of dungeon indices, one parse each, the same for both specs (or, given as
    {spec: list}, each spec's own)"""
    R = {k: [] for k in ("dun", "cls", "spec", "hero", "deaths", "day", "rbucket", "dps", "key")}
    for w, per in ((0, now), (1, prev)):
        for s in (0, 1):
            duns = per.get(s, []) if isinstance(per, dict) else per
            for j, d in enumerate(duns):
                R["dun"].append(d); R["cls"].append(s); R["spec"].append(s); R["hero"].append(0); R["deaths"].append(j % 3)
                R["day"].append((0 if w == 0 else 7) + j % 7); R["rbucket"].append(w); R["dps"].append(500000 + 1000 * j + 7000 * s)
                R["key"].append(15 + j % 3)
    return R


PD = {"classes": ["Mage", "Rogue"], "specs": ["Fire", "Outlaw"], "heroes": ["H"], "dungeons": ["Thraegar's Stand", "Maisara Caverns", "The Stonecore", "The Underrot"]}
FIRST_SUB = ("this reset (day0 – day6, n=60; Thraegar's Stand 100%) vs last reset (day7 – day13, n=60; Maisara Caverns 37%, "
             "The Stonecore 37%, The Underrot 27%)")


def label(s):
    """the reading's label after the sub-line, held whole with its separator: a line can break before the "·" only"""
    return " ·&nbsp;" + s.replace(" ", "&nbsp;")


PULSE = [  # (name, this reset's parses by dungeon, last reset's, ⚖: None (no factors in the payload), "on" or "off", expected sub-line)
    ("the test realm's two weeks: one dungeon this reset, three others last reset", [0] * 30, [1] * 11 + [2] * 11 + [3] * 8, None, FIRST_SUB),
    ("live's two weeks: the same dungeons, the sub-line as it was", [0, 1, 2, 3] * 8, [3, 2, 1, 0] * 8, None,
     "this reset (day0 – day6, n=64) vs last reset (day7 – day13, n=64)"),
    ("no earlier reset", [0] * 30, [], None, "this reset (day0 – day6, n=60) — no earlier reset yet"),
    ("one parse a spec this reset, three last reset, in other dungeons: the shares print at any n (#27)", [0], [1, 1, 2], None,
     "this reset (day0 – day0, n=2; Thraegar's Stand 100%) vs last reset (day7 – day9, n=6; Maisara Caverns 67%, The Stonecore 33%)"),
    ("the test realm's two weeks, ⚖ adjusting: the label kept whole with its separator", [0] * 30, [1] * 11 + [2] * 11 + [3] * 8, "on",
     FIRST_SUB + label("⚖ adjusted DPS")),
    ("the test realm's two weeks, ⚖ off: the label kept whole with its separator", [0] * 30, [1] * 11 + [2] * 11 + [3] * 8, "off",
     FIRST_SUB + label("DPS as logged")),
    ("live's two weeks, ⚖ adjusting, no dungeons named: the label kept whole all the same", [0, 1, 2, 3] * 8, [3, 2, 1, 0] * 8, "on",
     "this reset (day0 – day6, n=64) vs last reset (day7 – day13, n=64)" + label("⚖ adjusted DPS")),
]
# Pulse with no row to list: the sentence names what empties it. (name, this reset's parses by dungeon, last reset's, the
# groups the gate keeps, period A's groups, the characters the gate asks here, expected caption)
PULSE_EMPTY = [
    ("the gate leaves out both specs of the current reset (the test realm at its gate's top: the sub-line says n=60)", [0] * 30, [1] * 10,
     [], [0, 101], 24, "No group in the current reset passes the gate (≥ 24 characters here)."),
    ("the gate keeps one spec of the view, which has no run this reset, and leaves out the one that has", [0] * 30, [1] * 10,
     [7], [0, 101, 7], 1700, "No group in the current reset passes the gate (≥ 1,700 characters here)."),
    ("no run of the current reset under these filters (the payload holds the reset; the filters leave none of it)", [], [1] * 10,
     [], [0, 101], 24, "No groups in the current reset under these filters."),
    ("period A holds none of the current reset's specs: not the gate's doing, and said so with their number (the old sentence "
     "said the reset held none, under the reset's own n)", [0] * 30, [1] * 10,
     [], [], 1, "None of this reset's 2 groups is in the period in view."),
    ("period A holds only the spec of last reset, not the one of this reset", {0: [0] * 30}, {1: [1] * 10},
     [], [101], 1, "This reset's 1 group is not in the period in view."),
    ("a spec of last reset only beside one of this reset the gate leaves out: the gate's doing (any such spec, not every)",
     {0: [0] * 30}, {1: [1] * 10}, [], [0, 101], 24, "No group in the current reset passes the gate (≥ 24 characters here)."),
    ("a board with rows: no sentence", [0] * 30, [1] * 10, [0, 101], [0, 101], 24, ""),
]


def trend_rows(per_group):
    """per_group: list of (dps, {bucket: parses}[, deaths]); bucket is a day on the time axis (rbucket from the day) or a
    key level; deaths, when given, is every parse's deaths (a number) or that number per bucket (a dict); else 0 and 1
    by turns"""
    R = {k: [] for k in ("dps", "key", "day", "rbucket", "char", "deaths", "cls", "spec", "hero")}
    ch = 0
    for s, (dps, at, *dz) in enumerate(per_group):
        for b, n in at.items():
            for j in range(n):
                dd = dz[0] if dz else None
                deaths = j % 2 if dd is None else dd.get(b, j % 2) if isinstance(dd, dict) else dd
                R["dps"].append(dps + j); R["deaths"].append(deaths); R["cls"].append(0); R["spec"].append(s); R["hero"].append(0)
                R["char"].append(ch); ch += 1
                R["day"].append(b); R["rbucket"].append(2 if b <= 2 else 1 if b <= 6 else 0); R["key"].append(b)
    return R


TD = {"classes": ["Mage"], "specs": ["S%02d" % s for s in range(20)], "heroes": ["H"], "dungeons": ["X"], "epoch": "2026-12-01", "tuning": None}
# by day: ten groups with the best DPS hold 3 parses a day (never the 8 a day needs), ten hold 10 a day from day 2,
# four of those from day 1; day 0 holds 2 parses of each
DAYS = [(1000 + 10 * s, {d: 3 for d in range(10)}) for s in range(10)] + \
       [(100 + s, {0: 2, **{d: 10 for d in range(1 if s < 14 else 2, 10)}}) for s in range(10, 20)]
NONE_DRAWS = [(1000 + s, {d: 3 for d in range(10)}) for s in range(20)]
FULL_FIRST = [(100 + s, {d: 10 for d in range(10)}) for s in range(20)]          # the first day already holds a reading
# by key level (floor +10, 15 a level): the best ten hold 4 a level; ten hold 20 at +12 to +15, two of them at +11 too
KEYS = [(1000 + 10 * s, {k: 4 for k in range(10, 16)}) for s in range(10)] + \
       [(100 + s, {10: 3, **{k: 20 for k in range(11 if s < 12 else 12, 16)}}) for s in range(10, 20)]
LOW = ["S%02d Mage" % s for s in range(19, 9, -1)]  # the ten that can draw, best first
# by day: ten that never reach the floor (the best DPS, first in the payload), eight that draw nine points and one, S18,
# that draws a single point. Sort: Slope gives a group of one point the same slope as a group of none, so only choosing
# among the groups that draw keeps S18 there
ONE_POINT = [(1000 + 10 * s, {d: 3 for d in range(10)}) for s in range(10)] + \
            [(100 + s, {d: 10 for d in range(1, 10)}) for s in range(10, 18)] + [(118, {5: 10})]
# by day, indexed: only S00 has a reading on day 0, five more from day 1, one never
ONE_BASE = [(100, {d: 10 for d in range(10)})] + [(100 + s, {d: 10 for d in range(1, 10)}) for s in range(1, 6)] + \
           [(1000, {d: 3 for d in range(10)})]
# Average Deaths, indexed: S00's first day at the floor averages 0 deaths; S01 starts on day 1
ZERO_FIRST = [(100, {d: 10 for d in range(10)}, {0: 0}), (101, {d: 10 for d in range(1, 10)})]
# Average Deaths, indexed: S00 reads 0 deaths on day 0, the base (S01 reads 0.5 there); S02 starts on day 1
ZERO_MIXED = [(100, {d: 10 for d in range(10)}, {0: 0}), (101, {d: 10 for d in range(10)}), (102, {d: 10 for d in range(1, 10)})]
# Deathless %: S00 died in every run, so it reads 0% at every point
NO_DEATHLESS = [(100, {d: 10 for d in range(1, 10)}, 1), (101, {d: 10 for d in range(1, 10)})]
TREND = [  # (name, rows, state, gate, expected caption, card names, empty sentence)
    ("by day, plain: the sixteen are picked among the ten that can draw", DAYS, {}, 1, "Showing 10 of 20 groups.", LOW, ""),
    ("by day, plain, the lines view: the same ten", DAYS, {"trendView": "lines"}, 1, "Showing 10 of 20 groups.", None, ""),
    ("by day, rank", DAYS, {"trendNorm": "rank"}, 1, "Showing 10 of 20 groups.", LOW, ""),
    ("by day, share", DAYS, {"trendNorm": "share"}, 1, "Showing 10 of 20 groups.", LOW, ""),
    ("by day, Average Deaths", DAYS, {"trendMetric": "adeaths"}, 1, "Showing 10 of 20 groups.", None, ""),
    ("by day, indexed: against day 1, the first day where any candidate has a reading; it names that day", DAYS, {"trendNorm": "ret"}, 1,
     "Showing 4 of 20 groups; the other 16 have no reading at day1.", ["S13 Mage", "S12 Mage", "S11 Mage", "S10 Mage"], ""),
    ("by day, indexed, the lines view", DAYS, {"trendNorm": "ret", "trendView": "lines"}, 1,
     "Showing 4 of 20 groups; the other 16 have no reading at day1.", None, ""),
    ("by day, indexed, where the first day holds a reading (live): indexed against it, as before", FULL_FIRST, {"trendNorm": "ret"}, 1,
     "Showing 16 of 20 groups.", None, ""),
    ("nothing clears the floor anywhere, plain", NONE_DRAWS, {}, 1, "", [], "No group clears the 8-parse floor at enough points to draw a line here."),
    ("nothing clears the floor anywhere, indexed: no reading to index against, no day named", NONE_DRAWS, {"trendNorm": "ret"}, 1, "", [],
     "No group has a reading to index against."),
    ("no group passes the gate: the gate is named with the characters it asks here", DAYS, {}, 10 ** 9, "", [], "No group passes the gate (≥ 1,000,000,000 characters here)."),
    ("the gate at 31 leaves out the ten groups of 30 characters, none of which can draw: the ten left are all drawn", DAYS, {}, 31, "", LOW, ""),
    ("the gate one above the largest groups (S10 to S13 hold 92 characters, S14 to S19 82, S00 to S09 30): no group passes", DAYS, {}, 93, "", [],
     "No group passes the gate (≥ 93 characters here)."),
    ("by key, plain", KEYS, {"trendAxis": "key"}, 1, "Showing 10 of 20 groups.", LOW, ""),
    ("by key, indexed: against +11, the lowest level where any candidate has a reading", KEYS, {"trendAxis": "key", "trendNorm": "ret"}, 1,
     "Showing 2 of 20 groups; the other 18 have no reading at +11.", ["S11 Mage", "S10 Mage"], ""),
    ("by day, plain: a group that draws one point is drawable and drawn", ONE_POINT, {}, 1,
     "Showing 9 of 19 groups.", ["S%02d Mage" % s for s in range(18, 9, -1)], ""),
    ("by day, Sort: Slope: still chosen among the groups that draw, the one-point group too", ONE_POINT, {"trajSort": "slope"}, 1,
     "Showing 9 of 19 groups.", {"S%02d Mage" % s for s in range(10, 19)}, ""),
    ("by day, indexed: the first day where one group has a reading is the base", ONE_BASE, {"trendNorm": "ret"}, 1,
     "Showing 1 of 7 groups; the other 6 have no reading at day0.", ["S00 Mage"], ""),
    ("Average Deaths, indexed: a first reading of 0 deaths is no base, the next day is", ZERO_FIRST, {"trendMetric": "adeaths", "trendNorm": "ret"}, 1,
     "", ["S00 Mage", "S01 Mage"], ""),
    ("Average Deaths, indexed: a group that reads 0 at the base is not drawn and is not one with no reading there", ZERO_MIXED,
     {"trendMetric": "adeaths", "trendNorm": "ret"}, 1, "Showing 1 of 3 groups; 1 of the other 2 has no reading at day0.", ["S01 Mage"], ""),
    ("Deathless %, plain: a group at 0% at every point draws its card", NO_DEATHLESS, {"trendMetric": "deathless"}, 1,
     "", ["S01 Mage", "S00 Mage"], ""),
]

payload = {
    "regions": [r for r, _ in REGIONS],
    "dn": [{"dungeons": PTR7, "dnOn": on, "DNI": dni, "A": a, "B": b} for _, on, dni, a, b, _ in DN],
    "mixDungeons": MIXD, "apart": [list(x) for x, _ in APART], "lead": [c for c, _ in LEAD], "notes": [list(x) for x, _ in NOTES],
    "pulse": [{"D": PD, "R": pulse_rows(now, prev), "gated": [0, 101], "dni": dn is not None, "dnOn": dn == "on"} for _, now, prev, dn, _ in PULSE]
    + [{"D": PD, "R": pulse_rows(now, prev), "gated": gated, "frameA": fa, "effMin": em, "dni": False, "dnOn": False, "weeks": [0, 1]}
       for _, now, prev, gated, fa, em, _ in PULSE_EMPTY],
    "trend": [{"D": TD, "R": trend_rows(rows), "state": st, "gate": gate} for _, rows, st, gate, *_ in TREND],
}
with tempfile.TemporaryDirectory() as td:
    pj, js = pathlib.Path(td) / "p.json", pathlib.Path(td) / "h.js"
    pj.write_text(json.dumps(payload)); js.write_text(HARNESS)
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the page's functions threw in node:\n" + run.stderr[-2500:]
got = json.loads(run.stdout)

# ---- the Top Comps minimum's slider ------------------------------------------------------------------------
check(got["table"] == {"live": 100, "ptr": 3}, f"the slider's top per source: {got['table']}")
C = got["compmin"]
check(C["live"] == {"max": "100", "value": "20", "label": "20", "order": ["max", "value"]},
      f"live: the slider tops out at 100 and opens on 20, as it always has: {C['live']}")
check(C["ptr"] == {"max": "3", "value": "1", "label": "1", "order": ["max", "value"]},
      f"the test realm: the slider tops out at 3 and opens on 1, the top set before the value: {C['ptr']}")
check('<b id="compmin-v">20</b><input type="range" id="compmin" min="1" max="100" value="20">' in html,
      "the static markup ships live's top and minimum, so nothing moves on a live load")

# ---- the Region block ----------------------------------------------------------------------------------------
for (regs, want), hid in zip(REGIONS, got["region"]):
    check(hid is want, f"regions {regs}: the Region block {'held back' if hid is True else 'drawn' if hid is False else hid}")
check(re.search(r'<details[^>]*><summary>Region <span class="cnt" id="cnt-reg"></span></summary><div class="chips" id="f-reg"></div></details>', html) is not None,
      "the Region block is the <details> around the chips the line holds back")
_bc = block("buildControls")
check(REGION_JS in _bc and _bc.index('chipGroup($("f-reg"),D.regions,state.reg);') < _bc.index(REGION_JS),
      "it is decided in buildControls, once the chips are drawn")

# ---- the period note's ⚖ line --------------------------------------------------------------------------------
for (name, *_, want), g in zip(DN, got["dn"]):
    check(g["note"] == want, f"{name}: {g['note']!r}")
check(html.count("dnNote()") == 2 and html.count("+dnNote()+\" \"") == 1 and html.count("dnLeftOut()") == 2,
      "said once, in the period note, where the sentence for 'nothing can be adjusted' was")
_rd = block("render")
check("FRAME_A=A; FRAME_B=B;" in _rd and '$("period-note").innerHTML' in _rd
      and _rd.index("FRAME_A=A; FRAME_B=B;") < _rd.index('$("period-note").innerHTML'),
      "render() sets the frames the ⚖ line reads before it writes the period note, so the line names this view's dungeons")

# ---- two periods' dungeon mixes -------------------------------------------------------------------------------
check(got["apartAt"] == 0.5, "the two mixes are named from a total-variation distance of 0.5")
for (pair, want), g in zip(APART, got["apart"]):
    exp = None if want is None else {"a": want[0], "b": want[1]}
    check(g == exp, f"A {pair[0]} against B {pair[1]}: {g}")
for (mix, want), g in zip(LEAD, got["lead"]):
    check(g == want, f"leading dungeons of {mix}: {g!r}")
for (pair, want), g in zip(NOTES, got["note"]):
    check(g == want, f"Compare: Time's note after B's count, A {pair[0]} against B {pair[1]}: {g!r}")
check(got["count"] == [1, 5, 4, 0, 0, 0], f"a period's parses by dungeon add its groups' and skip a group without a mix: {got['count']}")
check('? "B: "+describePeriod(state.weeksB)+(B?" · "+fmtInt(B.parses)+" parses":"")+dmixCompareNote(A,B)\n' in html
      and html.count("dmixCompareNote(") == 2, "Compare: Time's period note carries the two mixes after B's parse count, nowhere else")
for (name, _, _, gated, fa, em, want), g in zip(PULSE_EMPTY, got["pulse"][len(PULSE):]):
    check(g["cap"] == want and g["rows"] == (2 if want == "" else 0), f"Pulse, {name}: {g['rows']} rows, {g['cap']!r}")
check(got["pulse"][len(PULSE)]["sub"].startswith("this reset (day0 – day6, n=60"),
      "the board the gate empties still gives the reset's own n above the sentence that names the gate")
for (name, _, _, dn, want), g in zip(PULSE, got["pulse"]):
    check(g["sub"] == want, f"Pulse, {name}: {g['sub']!r}")
    check(g["rows"] == 2, f"Pulse, {name}: the board still lists both specs ({g['rows']})")
    if dn:  # what the reader sees is what it was: the no-break spaces only keep the label on one line
        seen = re.sub(r"<[^>]+>", "", g["sub"]).replace("&nbsp;", " ")
        check(seen.endswith(" · " + ("⚖ adjusted DPS" if dn == "on" else "DPS as logged")) and seen.count("·") == 1,
              f"Pulse, {name}: the text read is unchanged: {seen[-40:]!r}")

# ---- Trajectory ------------------------------------------------------------------------------------------------
for (name, _, st, _, cap, names, empty), g in zip(TREND, got["trend"]):
    check(g["caption"] == cap, f"Trajectory {name}: caption {g['caption']!r}")
    if isinstance(names, set):  # the order within equal slopes is not the point
        check(len(g["names"]) == len(names) and set(g["names"]) == names, f"Trajectory {name}: cards {g['names']}")
    elif names is not None:
        check(g["names"] == names, f"Trajectory {name}: cards {g['names']}")
    else:
        n = int(re.match(r"Showing (\d+) of", cap).group(1)) if cap else 0
        check(g["cards"] == n, f"Trajectory {name}: {g['cards']} cards, as the caption says")
    check(g["empty"] == empty, f"Trajectory {name}: empty sentence {g['empty']!r}")
    check(not g["bad"], f"Trajectory {name}: no NaN, Infinity or undefined drawn")
check("bWhen(buckets[0])" not in html and html.count("bWhen(retAt)") == 1, "the indexed reading's caption names its base bucket, never the axis's first")

print()
if fails:
    print(f"FAIL  {fails} check(s) failed")
    sys.exit(1)
print(f"PASS  the test realm beside the Overview: the slider's top on both sources, the Region block over {len(REGIONS)} region lists, "
      f"the ⚖ line over {len(DN)} views, two periods' mixes over {len(APART)} pairs, {len(LEAD)} mixes and {len(NOTES)} notes, "
      f"Pulse's sub-line over {len(PULSE)} pairs of windows, Trajectory over {len(TREND)} views ({fails} failed of {checks} checks)")
