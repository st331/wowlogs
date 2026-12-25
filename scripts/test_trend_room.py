#!/usr/bin/env python3
"""The Trajectory overlay's placements that are a matter of room: the page's own trendStack(), trendTicks(),
trendNameRoom() and trendPad(), run under node.

The owner, 2026-12-25, of text written over text: "find all the places it is happening then fix it, wherever it may
be happening". The sweep of the page that followed found four in the overlay, each on the day's files:

  * the series names stand right of the plot, each at least 14 px under the one above. Where the lines' last points
    bunch at the foot of the plot the stack ran through the axis's last tick and out of the drawing ("Arms Warrior"
    printed over "Dec 25", three of eleven names not painted at all: Overlay, Unique Characters, the page as it
    opens; 574 of 1,969 overlay views on live). trendStack pushes the stack back up from the plot's floor;
  * the axis names every step-th bucket and always the last, so the last two could be neighbours: "335" and "336"
    printed into each other on the item-level axis (8 of 295 key ranges). trendTicks drops a regular tick too near
    the last;
  * with hero talents split a name carries its hero talent and the 180 px it was given cut it at the drawing's edge
    ("Assassination Rogue — Deathstalk": 583 of 629 such views). trendNameRoom sizes the margin to the names drawn;
  * two series at 100 and 100.00000000000001 were a spread to the scale: drawn at the top and at the foot of the
    plot under five labels that all read "100%". trendPad takes rounding noise for no spread.

And one in the grid: a card's figure stood after its name on one line, and a long name's ellipsis ate it
("3. Demonology Warlock — Diabolist · 45…" reads as a value). The figure has a line of its own.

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
    print("SKIP: node is not installed, so the overlay's placements were NOT executed")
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


m_gap = re.search(r"^const TREND_TICK_GAP=(\d+);", html, re.M)
m_mr = re.search(r"^const TREND_MR=(\d+);", html, re.M)
m_max = re.search(r"^const TREND_MAX = (\d+);", html, re.M)
m_mark = re.search(r"^const TREND_MARK_W=(\d+);", html, re.M)
assert m_gap and m_mr and m_max and m_mark, "TREND_TICK_GAP, TREND_MR, TREND_MAX or TREND_MARK_W not found in the page"
MARK_W = int(m_mark.group(1))
GAP, MR, TMAX = int(m_gap.group(1)), int(m_mr.group(1)), int(m_max.group(1))

HARNESS = r"""
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
%(CONSTS)s
%(FNS)s
const out={};
out.stack=P.stack.map(c=>trendStack(c.ys.map((y,i)=>({y,i})),c.pitch,c.floor).map(e=>[e.i,e.y]));
out.ticks=P.ticks.map(([n,dx])=>trendTicks(n,dx));
out.sweep=[];
for(let n=1;n<=90;n++) for(const dx of P.dxs){
  const t=trendTicks(n,dx), step=Math.ceil(n/8);
  let ok=t.length>0&&t[t.length-1]===n-1&&t.every((x,i)=>!i||x>t[i-1]);
  for(let i=1;i<t.length;i++) if((t[i]-t[i-1])*dx<Math.min(P.GAP,step*dx)-1e-9) ok=false;   // no two names nearer than the gap (or than a step, where a step is less)
  for(let i=0;i<n-1;i+=step) if(!t.includes(i)&&(n-1-i)*dx>=P.GAP) ok=false;                // a regular tick with room is named
  if(!ok) out.sweep.push([n,dx,t]);
}
const measure=s=>s.length*P.cw;
out.room=P.names.map(a=>trendNameRoom(a,measure));
out.pad=P.pads.map(([a,b])=>trendPad(a,b));
out.mark=P.marks.map(([x,r])=>trendMarkLeft(x,r));
console.log(JSON.stringify(out));
""" % {"CONSTS": m_gap.group(0) + "\n" + m_mr.group(0) + "\n" + m_mark.group(0), "FNS": fn("trendStack") + fn("trendTicks") + fn("trendNameRoom") + fn("trendPad") + fn("trendMarkLeft")}

H, MT, MB, PITCH = 380, 18, 34, 14
FLOOR = H - MB
STACK = [
    {"name": "apart", "ys": [40, 90, 200, 300], "pitch": PITCH, "floor": FLOOR},
    {"name": "bunched in the middle", "ys": [150, 152, 151, 149], "pitch": PITCH, "floor": FLOOR},
    {"name": "bunched at the foot", "ys": [330, 340, 344, 345, 346, 346, 346], "pitch": PITCH, "floor": FLOOR},
    {"name": "the page as it opens, Unique Characters", "ys": [22.5, 300, 310, 318, 322, 326, 330, 336, 338, 340, 342], "pitch": PITCH, "floor": FLOOR},
    {"name": "every name at the foot", "ys": [FLOOR] * TMAX, "pitch": PITCH, "floor": FLOOR},
    {"name": "one name", "ys": [346], "pitch": PITCH, "floor": FLOOR},
    {"name": "no name", "ys": [], "pitch": PITCH, "floor": FLOOR},
    {"name": "given out of order", "ys": [346, 100, 345, 101], "pitch": PITCH, "floor": FLOOR},
]
TICKS = [(58, 15.0), (18, 50.0), (17, 45.0), (17, 43.0), (1, 0), (2, 856.0), (8, 100.0), (9, 100.0), (23, 32.7), (24, 27.5)]
NAMES = [["Arms Warrior", "Arcane Mage"], ["Assassination Rogue — Deathstalker"], [], ["Retribution Paladin — Herald of the Sun", "x"]]
CW = 6.5
PLOT_R = 926                                 # the plot's right edge in a 1116 px drawing with a 190 px margin
MARKS = [(74, PLOT_R), (500, PLOT_R), (PLOT_R - MARK_W, PLOT_R), (PLOT_R - MARK_W + 0.1, PLOT_R), (PLOT_R, PLOT_R), (870.6, PLOT_R)]
PADS = [(100, 100.00000000000001), (0, 0), (100, 110), (0, 1e-12), (0.5, 0.6), (-5, 5), (500000, 500000.0000001), (1, 1 + 1e-6), (427000, 542000)]
payload = {"stack": STACK, "ticks": [list(t) for t in TICKS], "dxs": [5, 14.7, 15, 21.9, 22, 27.5, 39.6, 43.9, 44, 45, 50, 100, 856], "GAP": GAP,
           "names": NAMES, "cw": CW, "pads": [list(p) for p in PADS], "marks": [list(m) for m in MARKS]}
with tempfile.TemporaryDirectory() as td:
    pj, js = pathlib.Path(td) / "p.json", pathlib.Path(td) / "h.js"
    pj.write_text(json.dumps(payload)); js.write_text(HARNESS)
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the page's functions threw in node:\n" + run.stderr[-1500:]
    got = json.loads(run.stdout)

# ---- trendStack ------------------------------------------------------------------------------------------
S = {c["name"]: (c, g) for c, g in zip(STACK, got["stack"])}
def ys(name):
    return [y for _, y in S[name][1]]
def old_rule(v, pitch):                      # the rule this replaces: pushed down, with no floor
    v = sorted(v)
    for i in range(1, len(v)):
        if v[i] - v[i - 1] < pitch:
            v[i] = v[i - 1] + pitch
    return v
check(ys("apart") == [40, 90, 200, 300], "names that stand apart are left at their lines' ends")
check(ys("bunched in the middle") == [149, 163, 177, 191], f"names bunched in the middle of the plot are set {PITCH} px apart, downwards, as before ({ys('bunched in the middle')})")
b = ys("bunched at the foot")
check(max(old_rule(S["bunched at the foot"][0]["ys"], PITCH)) > FLOOR and max(b) == FLOOR and all(b[i] - b[i - 1] >= PITCH - 1e-9 for i in range(1, len(b))),
      f"names bunched at the foot: the old rule ran to {max(old_rule(S['bunched at the foot'][0]['ys'], PITCH))} px, under the plot's floor at {FLOOR}; "
      f"the stack now ends on the floor and keeps its pitch ({b})")
o = ys("the page as it opens, Unique Characters")
old = old_rule(S["the page as it opens, Unique Characters"][0]["ys"], PITCH)
check(max(old) > H and max(o) == FLOOR and o[0] == 22.5 and all(o[i] - o[i - 1] >= PITCH - 1e-9 for i in range(1, len(o))),
      f"eleven names, ten of them near the foot: the old rule put the last at {max(old)} px of a drawing {H} px high (not painted); "
      f"now the last stands on the floor and the one far above is not moved")
e = ys("every name at the foot")
check(len(e) == TMAX and e[-1] == FLOOR and e[0] == FLOOR - PITCH * (TMAX - 1) and e[0] > MT,
      f"all {TMAX} names at the foot stand as one stack of {PITCH * (TMAX - 1)} px, inside the plot ({e[0]} to {e[-1]} of {MT} to {FLOOR})")
check(ys("one name") == [346] and got["stack"][6] == [], "one name stays where it is, and no name is nothing to stack")
g = S["given out of order"][1]
check([i for i, _ in g] == [1, 3, 2, 0] and [y for _, y in g] == [100, 114, 332, 346],
      f"the names are stacked in the order of their lines' ends, whatever order they were given in ({g})")

# ---- trendTicks ------------------------------------------------------------------------------------------
T = {t: g for t, g in zip(TICKS, got["ticks"])}
def old_ticks(n):
    step = -(-n // 8)
    return [i for i in range(n) if i % step == 0 or i == n - 1]
check(old_ticks(58)[-2:] == [56, 57] and T[(58, 15.0)] == [0, 8, 16, 24, 32, 40, 48, 57],
      f"58 item levels 15 px apart: the old rule named 56 and 57, 15 px apart for labels 21 px wide; now 57 alone ends the axis ({T[(58, 15.0)]})")
check(T[(18, 50.0)] == [0, 3, 6, 9, 12, 15, 17], f"18 days 50 px apart are named as before, the last tick 100 px from its neighbour ({T[(18, 50.0)]})")
check(T[(17, 45.0)][-2:] == [15, 16] and T[(17, 43.0)][-2:] == [12, 16],
      f"a neighbour {GAP} px or more from the last tick stays (45 px), one nearer gives way (43 px)")
check(T[(1, 0)] == [0] and T[(2, 856.0)] == [0, 1] and T[(8, 100.0)] == list(range(8)) and T[(9, 100.0)] == [0, 2, 4, 6, 8],
      "one bucket, two, eight and nine are named as before")
check(T[(23, 32.7)][-2:] == [18, 22] and T[(24, 27.5)][-2:] == [21, 23],
      f"23 days at a 1366 px window: the tick one day before the last (32.7 px for dates 36 px wide) gives way; 24 days keep the tick two days before ({T[(23, 32.7)][-3:]}, {T[(24, 27.5)][-3:]})")
check(got["sweep"] == [], "for every count of buckets from 1 to 90 and thirteen spacings: the last bucket is always named, "
      f"no two names stand nearer than {GAP} px (or than a step, where a step is less), and a regular tick with room is named"
      + ("" if not got["sweep"] else f": {got['sweep'][:3]}"))

# ---- trendNameRoom ---------------------------------------------------------------------------------------
import math
def room(names):
    w = max([len("┄ " + n) * CW for n in names], default=0)
    return max(MR, math.ceil(w) + 14)
check(got["room"] == [room(a) for a in NAMES] and got["room"][0] == MR and got["room"][2] == MR and got["room"][1] > MR and got["room"][3] > got["room"][1],
      f"the names' room is the widest name with its dash mark, 14 px more, and never under {MR} px: {got['room']}")

# ---- trendPad --------------------------------------------------------------------------------------------
PD = {p: g for p, g in zip(PADS, got["pad"])}
check(PD[(100, 100.00000000000001)] == 1 and PD[(0, 0)] == 1 and PD[(0, 1e-12)] == 1 and PD[(500000, 500000.0000001)] == 1,
      "a spread of rounding noise is no spread: the scale is padded by 1 on each side, as for equal values")
check(abs(PD[(100, 110)] - 0.8) < 1e-12 and abs(PD[(0.5, 0.6)] - 0.008) < 1e-12 and abs(PD[(-5, 5)] - 0.8) < 1e-12 and abs(PD[(427000, 542000)] - 9200) < 1e-6
      and abs(PD[(1, 1 + 1e-6)] - 8e-8) < 1e-12,
      "a real spread, small or large, is padded by 8% of itself, as before")
a, b2 = 100, 100.00000000000001
pad = PD[(a, b2)]
check(abs(((a - (a - pad)) / ((b2 + pad) - (a - pad))) - 0.5) < 1e-9, "so two such series are drawn on one line in the middle of the plot")

# ---- trendMarkLeft ---------------------------------------------------------------------------------------
check(got["mark"] == [False, False, False, True, True, False],
      f"the tuning mark's word stands right of its hairline while it ends {MARK_W - 36} px or more inside the plot, and left of a "
      f"hairline nearer the edge than {MARK_W} px, the newest day's among them: the series names begin 10 px beyond the plot ({got['mark']})")
check(MARK_W >= 36 + 4, "the room kept for the word is the word's 32 px, its 4 px lead and at least 4 px of air")

# ---- the page uses them ----------------------------------------------------------------------------------
rt = fn("renderTrend")
check("trendStack(ends,14,H-MB);" in rt and "ends[i].y=ends[i-1].y+14" not in rt, "renderTrend stacks the names with trendStack, from the plot's floor")
check("new Set(trendTicks(buckets.length,buckets.length>1?(W-ML-MR)/(buckets.length-1):0))" in rt and "xi%Math.ceil(buckets.length/8)" not in rt,
      "it names the ticks trendTicks gives for the px between buckets")
i_mr, i_xs = rt.find("const MR=trendNameRoom(series.map(s=>s.name),trendGlyphs(box));"), rt.find("const xs=xi=>ML+(W-ML-MR)")
gl = fn("trendGlyphs")
check(0 < i_mr < i_xs and "MR=190" not in rt and 'c.font="700 11px "+getComputedStyle(box).fontFamily;' in gl and "c.measureText(t).width" in gl
      and 'x2="${W-MR}"' in rt and 'x="${W-MR+10}"' in rt and rt.find("MR") > rt.find("const ML=70, MT=18, MB=34;") > 0
      and "W-MR" not in rt[:i_mr] and "W-ML-MR" not in rt[:i_mr],
      "the right margin is sized to the names by their own glyphs, bold as a lit name is, before anything is placed by it")
check("const pad=trendPad(ymin,ymax); ymin-=pad; ymax+=pad;" in rt and "(ymax-ymin)*0.08||1" not in rt, "and the value axis is padded by trendPad")
check("svg+=trendMarkLeft(x,W-MR)" in rt and 'text-anchor="end" fill="#908B80">tuning</text>`' in rt and rt.count(">tuning</text>") == 2,
      "the tuning mark's word is written on the side trendMarkLeft gives")
fi = fn("fontsIn")
check('state.trendView==="lines"' in fi and "renderTrend();" in fi and "!tb.hidden" in fi,
      "an overlay in view is drawn again when the fonts arrive: its margin was measured with the fallback's glyphs")
ex = fn("exitScreen")
check("  if(state.screen){ fontsLate=true; return; }\n  fitInlays();" in fi and "  if(fontsLate){ fontsLate=false; fontsIn(); }" in ex
      and ex.find("fontsLate") > ex.find('document.body.classList.remove("charscreen");') > 0 and ex.find("fontsLate") > ex.find("state.screen=null;") > 0
      and re.search(r"^let fontsLate=false;$", html, re.M) is not None and html.count("fontsLate=true") == 1,
      "fonts that arrive while the Character screen is open are remembered there, and the rankings are measured with them on the way back, "
      "once the screen is closed")
grid = fn("renderTrendGrid")
check(re.search(r"^\.tcard \.tval\{display:block; overflow:hidden; text-overflow:ellipsis;", html, re.M) is not None
      and 'title="${escA(s.name)}">${si+1}. ${esc(s.name)}`' in grid and '+` <span class="tval">${esc(vfmt(last.v))} ${' in grid and "· ${esc(vfmt" not in grid,
      "a grid card's figure has a line of its own, and the name, which alone can be cut short, carries its title")
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
