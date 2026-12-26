#!/usr/bin/env python3
"""Where the Overview chart draws a bar's inside text and its dungeon tags: the page's own inlayPlace() and
fitInlays(), run under node.

The owner, 2026-12-25, with a screenshot of Average Deaths: "the text on the bars seems to overlap and write over
each other". A bar carries a small text inside it ("288,376 avg · 263,516 median dps"); a bar shorter than that
text let it run out of the bar, over the value printed after the bar and over the dungeon tag after that, in the
bar's own ink (dark ink on the dark page where the bar is light). On the day's files that was 187 of 357 chart views,
on every tab. The text is now placed by measure:

  * "in" the bar when the bar holds the text with its two margins;
  * else "out": after the value and before the dungeon tag, in the page's ink, when the row then ends inside the
    limit (the right edge of the section's body, or the window's where that is nearer);
  * else "mid": on the bare track after the bar, in the page's ink, where a tick stands so far beyond a short bar
    that the text and a gap on either side fit between them (the value stands after that tick);
  * else "off": not drawn, and still measurable, so it comes back when there is room;
  * measured again when the chart's width, the window's or the fonts change; a chart that is not laid out is left alone;
  * placing twice changes nothing, and a text that is already out is not counted twice when it is measured again.

The sweep that followed (the owner: "find all the places it is happening") found the same row leaving the window: a
row's value, change badge and dungeon tag ended up to 22 px past a 1440 px window once a reader's browser drew its
scrollbar, and the page scrolled sideways (the rule of the day hid the tags by the window's width alone, up to 1400
px). The tags are placed by the same measure now, before the inside texts:

  * every tag is drawn when every row holds its own inside the window, less its scrollbar and a margin;
  * else none is drawn: all or none, so a row without a tag never reads as a spec with no dungeon to name;
  * a row that leaves the window without a tag is not the tags' doing and hides none;
  * the tags are measured drawn each time, so a chart whose tags are hidden gets them back when there is room;
  * the window's edge is the root's own box: the page keeps the scrollbar's room on a page too short to scroll
    (html{scrollbar-gutter}, 2026-12-26), and there Chromium's clientWidth counts that room.

The widths are a browser's, so this file stands a chart of plain objects in for the page's elements and gives them
the widths; scripts/check_text_overlap.js holds the same thing in a real browser over the page's views. The two
margins the function reckons with are the two the style sheet draws: held here, number for number.

Needs node; without it the status is 3 (SKIP), never 0.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the chart's text placement was NOT executed")
    sys.exit(3)
fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def fn(name):
    s = html.index("\nfunction " + name + "(") + 1
    d, i = 0, html.index("{", s)
    while True:
        d += html[i] == "{"
        d -= html[i] == "}"
        i += 1
        if d == 0:
            return html[s:i] + "\n"


m = re.search(r"^const INLAY_PAD=(\d+), INLAY_GAP=(\d+);", html, re.M)
assert m, "the two margins (INLAY_PAD, INLAY_GAP) not found in the page"
PAD, GAP = int(m.group(1)), int(m.group(2))
m2 = re.search(r"^const TAG_GAP=(\d+), VIEW_PAD=(\d+);", html, re.M)
assert m2, "the tag's margin and the window's (TAG_GAP, VIEW_PAD) not found in the page"
PAGE_TAG_GAP, VIEW_PAD = int(m2.group(1)), int(m2.group(2))
CONSTS = m.group(0) + "\n" + m2.group(0) + "\n"
css_in = re.search(r"^\.binlay\{position:absolute; left:(\d+)px; top:50%;[^}]*\}", html, re.M)
css_out = re.search(r"^\.bval \.binlay\{position:static;[^}]*margin-left:(\d+)px;[^}]*\}", html, re.M)
assert css_in and css_out, "the inside text's two style rules not found in the page"
TAG_GAP = int(re.search(r"^\.dmxtag\{[^}]*margin-left:(\d+)px", html, re.M).group(1))

HARNESS = r"""
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
%(CONSTS)s
%(PLACE)s
%(FIT)s
let CHART=null;
function $(id){ return id==="chart"?CHART:null }
// the right edge the page's content has: the root's own box, which is what fitInlays reads. clientWidth answers 15 px
// more here, as Chromium's does where the scrollbar's room is kept (html{scrollbar-gutter}) and no scrollbar is
// drawn: a page that read it would fit its rows to an edge the content does not have. The box's width answers 40 px
// more than its right edge, as on a page scrolled 40 px sideways: the rows are measured from the window's left too
const document={documentElement:{getBoundingClientRect:()=>({right:CHART.c.view, width:CHART.c.view+40}), get clientWidth(){ return CHART.c.view+15 }}};
// a chart of plain objects. A row: a bar of a width, its inside text of a width, a value whose own text has a width and
// which starts where the bar ends, a dungeon tag or none. The value's right edge is what a browser would lay out: its
// own text, then (when the inside text has been moved after it) the gap and that text, then the tag with its own gap.
// A chart with the class "notags" draws no tag: the tag takes no room then and measures 0, as display:none does.
function chartOf(c){
  const chart={c, noTags:false, measuredHidden:0};
  const rows=c.rows.map(r=>{
    const row={r};
    const inl={name:"inlay", parentNode:null, off:false, mid:false, style:{left:""}, classList:{toggle(n,on){ if(n==="off") inl.off=!!on; else if(n==="mid") inl.mid=!!on; else throw new Error("class "+n) }},
               getBoundingClientRect:()=>({width:r.text})};
    const bar={name:"bar", kids:[], getBoundingClientRect:()=>({width:r.bar*c.scale, left:c.left}),
               appendChild(e){ if(e.parentNode) e.parentNode.kids=e.parentNode.kids.filter(x=>x!==e); bar.kids.push(e); e.parentNode=bar }};
    const tag=r.tag?{name:"tag", getBoundingClientRect:()=>{ if(chart.noTags) chart.measuredHidden++; return {width:chart.noTags?0:r.tag} }}:null;
    const val={name:"value", kids:[{name:"figure"}].concat(tag?[tag]:[]),
               querySelector(sel){ if(sel!==".dmxtag") throw new Error("asked the value for "+sel); return tag },
               insertBefore(e,ref){ if(e.parentNode) e.parentNode.kids=e.parentNode.kids.filter(x=>x!==e);
                 const at=ref?val.kids.indexOf(ref):val.kids.length; if(at<0) throw new Error("insertBefore: not a child"); val.kids.splice(at,0,e); e.parentNode=val },
               getBoundingClientRect:()=>({right:c.left+r.bar*c.scale+P.valPad+r.val+(val.kids.includes(inl)?P.GAP+r.text:0)+(tag&&!chart.noTags?P.TAG_GAP+r.tag:0)})};
    if(r.text!=null) bar.appendChild(inl);                 // as render() builds it: inside the bar
    const tick=r.tick!=null?{name:"tick", getBoundingClientRect:()=>({left:c.left+r.tick*c.scale, right:c.left+r.tick*c.scale+P.tickW})}:null;   // a tick mark, so far along the track
    row.querySelector=sel=>sel===".binlay"?(r.text!=null?inl:null):sel===".bbar"?bar:sel===".bval"?val:sel===".btick"?tick:(()=>{throw new Error("asked a row for "+sel)})();
    row.inl=inl; row.bar=bar; row.val=val; row.tag=tag;
    return row;
  });
  return Object.assign(chart,{rows, clientWidth:c.laidOut===false?0:640*c.scale,
    classList:{remove(n){ if(n!=="notags") throw new Error("class "+n); chart.noTags=false },
               toggle(n,on){ if(n!=="notags") throw new Error("class "+n); chart.noTags=!!on }},
    parentNode:{getBoundingClientRect:()=>({right:c.limit})},
    querySelectorAll(sel){ if(sel!==".brow") throw new Error("asked the chart for "+sel); return rows }});
}
const where=row=>row.r.text==null?"none":row.inl.off?"off":row.inl.parentNode===row.val?"out":row.inl.mid?"mid":"in";
const snap=ch=>({notags:ch.noTags, measuredHidden:ch.measuredHidden, rows:ch.rows.map(row=>({where:where(row), parent:row.r.text==null?null:row.inl.parentNode.name, off:row.inl.off, mid:row.inl.mid, left:row.inl.style.left,
  val:row.val.kids.map(k=>k.name), bar:row.bar.kids.map(k=>k.name)}))});
const out={place:P.place.map(a=>inlayPlace(...a)), spot:P.spot.map(a=>inlaySpot(...a)), runs:[]};
for(const c of P.charts){
  c.scale=1; if(c.view==null) c.view=1e6; CHART=chartOf(c);
  const rec={name:c.name, steps:[]};
  for(const s of c.steps){
    if(s.scale!=null) c.scale=s.scale;
    if(s.limit!=null) c.limit=s.limit;
    if(s.view!=null) c.view=s.view;
    if(s.laidOut!=null){ c.laidOut=s.laidOut; CHART.clientWidth=c.laidOut===false?0:640*c.scale; }
    if(s.text!=null) for(const row of CHART.rows) if(row.r.text!=null) row.r.text*=s.text;      // the fonts arrive: every text another width
    fitInlays();
    rec.steps.push(snap(CHART));
  }
  out.runs.push(rec);
}
console.log(JSON.stringify(out));
""" % {"CONSTS": CONSTS, "PLACE": fn("inlaySpot") + fn("inlayPlace"), "FIT": fn("fitInlays")}

# ---- inlayPlace(barW, textW, outEnd, limit) --------------------------------------------------------------
PLACE = [
    ((300, 200, 600, 900), "in"), ((200 + 2 * PAD, 200, 600, 900), "in"), ((200 + 2 * PAD - 0.1, 200, 600, 900), "out"),
    ((40, 200, 900, 900), "out"), ((40, 200, 900.1, 900), "off"), ((0, 200, 300, 900), "out"), ((2, 0, 10, 5), "off"),
    ((300, 200, 5000, 900), "in"),          # it fits the bar: how far the row would run otherwise is not asked
    # with a tick mark in the bar (its left and right edge from the bar's left)
    ((500, 200, 600, 900, [100, 102.5]), "in"),     # no room before the tick, room after it
    ((400, 200, 600, 900, [215.9, 218.4]), "out"),  # no run holds it: after the value while the row ends inside the limit
    ((400, 200, 901, 900, [215.9, 218.4]), "in"),   # no run and no room after the value: in the bar all the same, the tick behind a letter
    ((200, 200, 901, 900, [100, 102.5]), "off"),    # the bar as a whole does not hold it either
    # a tick far beyond a short bar: the track between them is bare (the value stands after the tick)
    ((100, 200, 901, 900, [100 + 2 * GAP + 200, 322.5]), "mid"),        # the bar, a gap, the text, a gap: exactly up to the tick
    ((100, 200, 901, 900, [100 + 2 * GAP + 200 - 0.1, 322.4]), "off"),  # a tenth short of it
    ((100, 200, 900, 900, [320, 322.5]), "out"),    # room after the value comes first
    ((2, 200, 901, 900, [552, 554.5]), "mid"),      # the best row of a low lens: a bar of 2 px, its tick far along
    ((100, 200, 901, 900), "off"),                  # no tick: the value stands right after the bar, the track is not bare
    ((100, 200, 901, 900, [50, 52.5]), "off"),      # a tick in the short bar
]
# ---- inlaySpot(barW, textW, tick): the text's left edge in the bar, or -1 ------------------------------------
SPOT = [
    ((400, 200, None), PAD), ((216, 200, None), PAD), ((215.9, 200, None), -1),
    ((400, 200, [216, 218.5]), PAD),                 # the text and its margins end exactly where the tick begins
    ((400, 200, [215.9, 218.4]), -1),                # a tenth short before it, and 181.6 px after it
    ((500, 200, [100, 102.5]), 102.5 + PAD),         # after the tick
    ((500, 200, [283.9, 286.4]), PAD),               # before it
    ((434.5, 200, [216, 218.5]), PAD), ((434.4, 200, [215.9, 218.4]), -1), ((434.5, 200, [215.9, 218.4]), 218.4 + PAD),
    ((400, 200, [0, 2.5]), PAD),                     # a tick inside the text's own margin
    ((400, 200, [5.6, 8.1]), 8.1 + PAD),             # one that ends a tenth into the text: the text goes after it
    ((400, 200, [400, 402.5]), PAD), ((400, 200, [520, 522.5]), PAD),      # a tick on the bar's end, and beyond it
    ((100, 200, [300, 302.5]), -1),                  # a tick beyond a short bar gives the bar no room
]
# ---- fitInlays() over a chart ----------------------------------------------------------------------------
# rows: bar width, text width (None: the row has no inside text), the value's own width, the tag's width or None
ROWS = [
    {"bar": 400, "text": 200, "val": 30, "tag": None},      # holds its text
    {"bar": 216, "text": 200, "val": 30, "tag": 120},       # holds it exactly: 200 + 8 + 8
    {"bar": 215, "text": 200, "val": 30, "tag": 120},       # one pixel short: after the value, before the tag
    {"bar": 60, "text": 200, "val": 30, "tag": None},       # short: after the value
    {"bar": 2, "text": 200, "val": 30, "tag": 140},         # the best row of Average Deaths
    {"bar": 180, "text": None, "val": 40, "tag": None},     # no inside text (Compare, or no figure)
]
VAL_PAD = 8                                                   # .bval's own padding-left
m = re.search(r"^\.bval\{[^}]*padding-left:(\d+)px", html, re.M)
assert m and int(m.group(1)) == VAL_PAD, "the value's left padding moved: this harness lays a row out with it"
LEFT = 320
def out_end(r, scale=1.0):
    return LEFT + r["bar"] * scale + VAL_PAD + r["val"] + GAP + r["text"] + ((TAG_GAP + r["tag"]) if r["tag"] else 0)
WIDE = 5000
tight = out_end(ROWS[3])            # the limit exactly where the fourth row would end with its text after the value
CHARTS = [
    {"name": "room to the right", "left": LEFT, "limit": WIDE, "rows": ROWS, "steps": [{}, {}, {"scale": 2}, {"scale": 1}, {"scale": 0.5}]},
    {"name": "a limit", "left": LEFT, "limit": tight, "rows": ROWS, "steps": [{}, {}, {"limit": tight - 0.5}, {"limit": WIDE}]},
    {"name": "folded away", "left": LEFT, "limit": WIDE, "laidOut": False, "rows": ROWS, "steps": [{}, {"laidOut": True}, {"laidOut": False, "scale": 2}, {"laidOut": True}]},
    {"name": "the fonts arrive", "left": LEFT, "limit": WIDE, "rows": ROWS, "steps": [{}, {"text": 1.25}, {"text": 0.8}]},
    {"name": "no row", "left": LEFT, "limit": WIDE, "rows": [], "steps": [{}]},
]
# ---- the dungeon tags against the window --------------------------------------------------------------------
TROWS = [
    {"bar": 400, "text": 200, "val": 30, "tag": 120},       # holds its text; a tag
    {"bar": 60, "text": 200, "val": 30, "tag": None},       # short, no tag
    {"bar": 215, "text": 200, "val": 30, "tag": 120},       # a pixel short; a tag
    {"bar": 500, "text": None, "val": 40, "tag": 100},      # no inside text (Compare); the row that ends last, with a tag
    {"bar": 215, "text": 200, "val": 30, "tag": 300},       # a pixel short, beside a long tag: no room for both
]
def row_end(r, tag=True):                                    # where a row ends with its inside text in its bar
    return LEFT + r["bar"] + VAL_PAD + r["val"] + ((TAG_GAP + r["tag"]) if (r["tag"] and tag) else 0)
last = max(row_end(r) for r in TROWS)                        # the fourth row's end, tag drawn
LONG = [{"bar": 600, "text": None, "val": 300, "tag": None}, TROWS[0]]     # the long row has no tag
SHORT = [{"bar": 60, "text": 200, "val": 30, "tag": None}, {"bar": 100, "text": 200, "val": 30, "tag": None}]
TICKS = [
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 150},        # a tick in the middle of the text
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 216},        # a tick exactly where the text's margin ends
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 215.9},      # a tenth of a pixel inside the margin
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 420},        # a tick right of the bar
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 400},        # a tick on the bar's end
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 0},          # a tick on the bar's start, inside the text's margin
    {"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 6},          # a tick that ends half a pixel into the text
    {"bar": 60, "text": 200, "val": 30, "tag": None, "tick": 30},          # a short bar: out with or without its tick
    {"bar": 100, "text": 200, "val": 30, "tag": None, "tick": 300},        # a short bar whose tick stands far beyond it: the tick gives the bar no room
]
NOFIG = [{"bar": 0, "text": 0, "val": 10, "tag": 90}, {"bar": 60, "text": 200, "val": 30, "tag": None}]   # a row whose bar and text are not drawn (no figure), and a plain short one
TIGHT = [{"bar": 400, "text": 200, "val": 30, "tag": None, "tick": 215.9}, {"bar": 100, "text": 200, "val": 30, "tag": None, "tick": 50},
         {"bar": 500, "text": 200, "val": 30, "tag": None, "tick": 100}]
FAR = [{"bar": 100, "text": 200, "val": 30, "tag": 140, "tick": 100 + 2 * GAP + 200},     # the text and its two gaps end exactly on the tick
       {"bar": 100, "text": 200, "val": 30, "tag": None, "tick": 100 + 2 * GAP + 200 - 0.1},   # a tenth short
       {"bar": 2, "text": 200, "val": 30, "tag": None, "tick": 552},                           # a bar of 2 px, its tick far along
       {"bar": 100, "text": 200, "val": 30, "tag": None}]                                      # no tick
CHARTS += [
    {"name": "a tick far beyond a short bar", "left": LEFT, "limit": LEFT + 100, "rows": FAR, "steps": [{}, {}, {"limit": WIDE}, {"limit": LEFT + 100, "scale": 2}, {"scale": 1}]},
    {"name": "a tick in the bar", "left": LEFT, "limit": WIDE, "rows": TICKS, "steps": [{}, {}, {"scale": 2}]},
    {"name": "a tick and no room after the value", "left": LEFT, "limit": LEFT + 100, "rows": TIGHT, "steps": [{}, {}, {"limit": WIDE}]},
    {"name": "a row with no figure", "left": LEFT, "limit": WIDE, "rows": NOFIG, "steps": [{}, {}]},
    {"name": "the window's edge", "left": LEFT, "limit": WIDE, "view": last + VIEW_PAD, "rows": TROWS,
     "steps": [{}, {"view": last + VIEW_PAD - 0.1}, {}, {"view": 2000}, {"view": last + VIEW_PAD - 0.1}, {"view": last + VIEW_PAD}]},
    {"name": "a long row without a tag", "left": LEFT, "limit": WIDE, "view": row_end(LONG[1]) + VIEW_PAD, "rows": LONG, "steps": [{}]},
    {"name": "the nearer of the two edges", "left": LEFT, "limit": WIDE, "view": 700 + VIEW_PAD, "rows": SHORT,
     "steps": [{}, {"view": 660 + VIEW_PAD}, {"view": 5000, "limit": 660}, {"limit": 700}]},
]
m = re.search(r"^\.btick\{[^}]*width:([\d.]+)px", html, re.M)
assert m, "the tick mark's width not found in the page"
TICK_W = float(m.group(1))
payload = {"place": [list(a) for a, _ in PLACE], "spot": [list(a) for a, _ in SPOT], "charts": CHARTS, "GAP": GAP, "TAG_GAP": TAG_GAP, "valPad": VAL_PAD, "tickW": TICK_W}
with tempfile.TemporaryDirectory() as td:
    pj, js = pathlib.Path(td) / "p.json", pathlib.Path(td) / "h.js"
    pj.write_text(json.dumps(payload)); js.write_text(HARNESS)
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the page's functions threw in node:\n" + run.stderr[-1500:]
    got = json.loads(run.stdout)

check(int(css_in.group(1)) == PAD and int(css_out.group(1)) == GAP,
      f"the margins the function reckons with are the ones the style sheet draws: {PAD} px inside a bar (left:{css_in.group(1)}px), "
      f"{GAP} px after a value (margin-left:{css_out.group(1)}px)")
check("font-variant-numeric:normal" in css_in.group(0) and "font-size:.67rem" in css_in.group(0) and "font-size" not in css_out.group(0)
      and "font-weight" not in css_out.group(0) and "font-variant" not in css_out.group(0),
      "the text has one size, weight and digit width in the bar and after the value: a width measured in one place holds in the other")
check("color:var(--inl)" in css_in.group(0) and "color:var(--ink3)" in css_out.group(0)
      and re.search(r"^\.binlay\.off\{visibility:hidden\}", html, re.M) is not None
      and re.search(r"^\.binlay\.mid\{color:var\(--ink3\)\}", html, re.M) is not None,
      "in the bar it takes the bar's ink, after the value and on the bare track the page's; one that is not drawn is unseen and still measured")
for (a, want), g in zip(PLACE, got["place"]):
    check(g == want, f"inlayPlace(bar {a[0]}, text {a[1]}, would end at {a[2]}, limit {a[3]}" + (f", tick {a[4]}" if len(a) > 4 else "") + f") is {g!r}")
check(all(abs(g - want) < 1e-9 for (_, want), g in zip(SPOT, got["spot"])),
      f"inlaySpot: the text stands at the bar's start, after a tick that stands in its way there, or nowhere in the bar ({got['spot']})")

RAW = {r["name"]: r["steps"] for r in got["runs"]}
R = {k: [st["rows"] for st in v] for k, v in RAW.items()}
def places(step):
    return [x["where"] for x in step]
s = R["room to the right"]
check(places(s[0]) == ["in", "in", "out", "out", "out", "none"],
      f"a bar that holds its text keeps it, one a pixel short hands it over, the row without one is untouched: {places(s[0])}")
check(all(x["val"] == ["figure", "inlay", "tag"] for x in (s[0][2], s[0][4])) and s[0][3]["val"] == ["figure", "inlay"]
      and s[0][1]["val"] == ["figure", "tag"] and s[0][0]["bar"] == ["inlay"] and s[0][2]["bar"] == [],
      "after the value the text stands between the figure and the dungeon tag, which ends the row; it is in one place only")
check(s[1] == s[0], "placing a second time changes nothing (a text that is out is not counted twice when measured again)")
check(places(s[2]) == ["in", "in", "in", "out", "out", "none"] and s[2][2]["bar"] == ["inlay"] and s[2][2]["val"] == ["figure", "tag"],
      f"the chart twice as wide: a bar that now holds its text takes it back ({places(s[2])})")
check(s[3] == s[0], "and back at its first width it is as it was")
check(places(s[4]) == ["out", "out", "out", "out", "out", "none"], f"half as wide: every text is after its value ({places(s[4])})")
s = R["a limit"]
check(places(s[0]) == ["in", "in", "off", "out", "off", "none"] and s[0][4]["parent"] == "bar" and s[0][4]["off"] is True and s[0][4]["val"] == ["figure", "tag"]
      and s[0][3]["val"] == ["figure", "inlay"],
      f"a row that would end past the limit with its text after the value (its tag counted) does not draw the text, which waits in its bar; "
      f"a row that would end exactly on the limit draws it ({places(s[0])})")
check(s[1] == s[0], "measured again at the same limit, the row that ends exactly on it keeps its text where it is")
check(places(s[2]) == ["in", "in", "off", "off", "off", "none"], f"the limit half a pixel in: that text is not drawn either ({places(s[2])})")
check(places(s[3]) == ["in", "in", "out", "out", "out", "none"] and not any(x["off"] for x in s[3]),
      "with room again every text is drawn, none left unseen")
s = R["folded away"]
check(places(s[0]) == ["in", "in", "in", "in", "in", "none"], "a chart that is not laid out is left as render() built it: nothing is measured at width 0")
check(places(s[1]) == ["in", "in", "out", "out", "out", "none"], "and placed when it is laid out")
check(s[2] == s[1] and places(s[3]) == ["in", "in", "in", "out", "out", "none"], "folded away again it keeps its places; back, at another width, it is placed at that width")
s = R["the fonts arrive"]
check(places(s[0]) == ["in", "in", "out", "out", "out", "none"] and places(s[1]) == ["in", "out", "out", "out", "out", "none"] and s[2] == s[0],
      f"wider glyphs: the text that fitted exactly no longer does; with the first glyphs back it is as it was ({places(s[1])})")
check(R["no row"] == [[]], "a chart with no row (an empty view) is nothing to place, and nothing throws")
check(all(not st["notags"] for name in ("room to the right", "a limit", "folded away", "the fonts arrive") for st in RAW[name]),
      "with the window far to the right every tag is drawn in every one of those charts")

# ---- the dungeon tags: drawn when every row holds its own inside the window, else none ----------------------
check(PAGE_TAG_GAP == TAG_GAP, f"the tag's margin the function reckons with is the one the style sheet draws: {PAGE_TAG_GAP} px (.dmxtag margin-left:{TAG_GAP}px)")
check(re.search(r"^#chart\.notags \.dmxtag\{display:none\}", html, re.M) is not None and "@media(max-width:1400px){.dmxtag" not in html,
      "a chart told to draw no tag draws none, and no window width hides them any more")
t, traw = R["the window's edge"], RAW["the window's edge"]
check(traw[0]["notags"] is False and places(t[0]) == ["in", "out", "out", "none", "off"],
      f"the last row ends exactly {VIEW_PAD} px inside the window: every tag is drawn, and the text that has no room beside its long tag is not ({places(t[0])})")
check(traw[1]["notags"] is True and places(t[1]) == ["in", "out", "out", "none", "out"] and t[1][2]["val"] == ["figure", "inlay", "tag"],
      f"a tenth of a pixel less and no tag is drawn, the tag of a row that had room among them: all or none; "
      f"and a text is placed against the row as it then stands, the hidden tag not counted ({places(t[1])})")
check(traw[2] == dict(traw[1], measuredHidden=traw[2]["measuredHidden"]) and traw[2]["measuredHidden"] == 0 and traw[1]["measuredHidden"] == 0,
      "measured again at that window the chart stays as it is: the tags are measured drawn, never while hidden")
check(traw[3]["notags"] is False and traw[5]["notags"] is False and traw[4]["notags"] is True and t[5] == t[0],
      "with room the tags come back, and go and come again with the window")
check(RAW["a long row without a tag"][0]["notags"] is False,
      "a row that leaves the window without a tag hides none: the tags that fit stay")
check("  const view=document.documentElement.getBoundingClientRect().right-VIEW_PAD;\n" in fn("fitInlays") and "documentElement.clientWidth" not in html,
      "the window's edge is the root's own box, not clientWidth: where the scrollbar's room is kept and no scrollbar is drawn, "
      "clientWidth counts that room (the stand-in here answers 15 px more, so a page that read it fails the cases above)")
e = R["the nearer of the two edges"]
check(places(e[0]) == ["out", "out"] and places(e[1]) == ["out", "off"] and places(e[2]) == ["out", "off"] and places(e[3]) == ["out", "out"],
      f"an inside text goes after its value only inside the nearer of the section's edge and the window's ({[places(x) for x in e]})")

k = R["a tick in the bar"]
lefts = lambda step: [x["left"] for x in step]
check(places(k[0]) == ["in", "in", "out", "in", "in", "in", "in", "out", "out"] and k[1] == k[0]
      and lefts(k[0]) == ["160.5px", "", "", "", "", "", "16.5px", "", ""],
      f"a tick mark in the bar splits it into two runs: the text stands before the tick where that run holds it, after the tick "
      f"where the second does (at the tick's right edge and a margin), and after the value where neither does; a tick on the "
      f"bar's end, beyond it or inside the text's own margin is in nothing's way, and one beyond a short bar gives the bar no room "
      f"({places(k[0])}, {lefts(k[0])})")
check(places(k[2]) == ["in", "in", "in", "in", "in", "in", "in", "out", "out"] and lefts(k[2]) == ["", "", "", "", "", "", "22.5px", "", ""],
      f"the chart twice as wide: a tick 300 px along leaves the text its room before it, and the text that stood after a tick is back "
      f"at the bar's start ({places(k[2])}, {lefts(k[2])})")
g = R["a tick and no room after the value"]
check(places(g[0]) == ["in", "off", "in"] and lefts(g[0]) == ["", "", "110.5px"] and g[1] == g[0] and not g[0][0]["off"],
      f"where no run holds the text and the row has no room after the value, the text stays in a bar that holds it as a whole, its "
      f"tick behind a letter, and is not drawn only where the bar does not hold it at all ({places(g[0])})")
check(places(g[2]) == ["out", "out", "in"], f"with room after the value the first two go there ({places(g[2])})")
f = R["a tick far beyond a short bar"]
check(places(f[0]) == ["mid", "off", "mid", "off"] and lefts(f[0]) == [f"{100 + GAP}px", "", f"{2 + GAP}px", ""] and f[1] == f[0]
      and all(x["parent"] == "bar" for x in f[0]) and f[0][0]["val"] == ["figure", "tag"] and [x["mid"] for x in f[0]] == [True, False, True, False],
      f"a short bar whose row has no room after the value: the text stands on the bare track, a gap after the bar's end, where it "
      f"and a gap before the tick fit; a tenth short of that, or with no tick (the value then stands right after the bar), it is not drawn "
      f"({places(f[0])}, {lefts(f[0])})")
check(places(f[2]) == ["out", "out", "out", "out"] and lefts(f[2]) == ["", "", "", ""] and not any(x["mid"] or x["off"] for x in f[2]),
      f"with room after the value every one of them goes there, none left on the track ({places(f[2])})")
check(places(f[3]) == ["mid", "mid", "mid", "off"] and lefts(f[3]) == [f"{200 + GAP}px", f"{200 + GAP}px", f"{4 + GAP}px", ""] and f[4] == f[0],
      f"the chart twice as wide: the text follows its bar's end; and back at its first width it is as it was ({places(f[3])}, {lefts(f[3])})")
nf = R["a row with no figure"]
check(nf[0][0]["parent"] == "bar" and nf[0][0]["val"] == ["figure", "tag"] and nf[0][0]["off"] is False and places(nf[0]) == ["in", "out"] and nf[1] == nf[0],
      "a text that measures nothing (its bar is not drawn: a row with no figure) is left where it is, never moved after the value")

# ---- it is called: after the rows are in the page, and when the widths can have changed ---------------------
render = fn("render")
i_row, i_fit, i_cap = render.find("chart.appendChild(row);"), render.find("fitInlays();"), render.find('$("chart-caption").textContent=')
check(0 < i_row < i_fit < i_cap and render.count("fitInlays();") == 1,
      "render() places the texts once, after the last row is in the page")
fonts_in = fn("fontsIn")
check('const ro=new ResizeObserver(()=>fitInlays());\n  ro.observe($("chart"));\n  ro.observe(document.documentElement);' in html and 'window.addEventListener("resize",()=>fitInlays());' in html
      and "document.fonts.ready.then(fontsIn);" in html and 'document.fonts.addEventListener("loadingdone",fontsIn);' in html
      and "fitInlays();" in fonts_in,
      "and they are placed again when the chart's width changes, when the window's does (its scrollbar coming or going too) and when fonts arrive")
check("    if(tab.inlay&&!cmpA&&isFinite(v)){" in render and "if(!isFinite(v)) bar.style.display=\"none\";" in render,
      "render() gives a row with no figure no inside text: its bar is not drawn, and the text was moved after the dash")
check("""inl.insertAdjacentHTML("afterbegin",'<span class="bsp"> </span>');""" in render and re.search(r"^\.binlay \.bsp\{font-size:0\}", html, re.M) is not None
      and render.find('inl.insertAdjacentHTML("afterbegin"') > render.find("inl.textContent=") > 0,
      "a space of no width leads the text, so that read as text the value and the text after it are two words")
check('inl.style.setProperty("--inl",ink(color));' in html and "inl.style.color" not in html,
      "the bar's ink is handed to the text as a property, so the style sheet can give it the page's ink after the value")
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
