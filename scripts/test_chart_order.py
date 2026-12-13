#!/usr/bin/env python3
"""The Overview chart's order when a group has no figure on the tab: the page's own lines, run under node.

With ratings in the payload, a group none of whose characters is rated has no average and no median rating
(NaN). Until 2026-12-13 the chart printed "NaN" for it and ranked through a comparator that returned NaN, which
leaves the order to chance. The fix is four short lines inside render(); test_site_contract.py pins their text,
and a review showed four one-line mutants of them passing every test. So this file cuts the lines out of
site/index.html and runs them:

  * best first and worst first, a group with no figure comes last, wherever it stood, and the others keep the
    order their figures give;
  * it has no rank, and the others are ranked 1..k without a gap;
  * under Compare it has no gain or loss, and neither has a group whose period B has no figure; both come
    after every group that has one, in "biggest gain" and in "biggest drop";
  * deltaHTML prints a dash for a change from no figure.

Needs node; without it the status is 3 (SKIP), never 0.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
html = (ROOT / "site" / "index.html").read_text()
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the chart's order was NOT executed")
    sys.exit(3)
fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def line(start):
    m = re.search(r"^[ \t]*" + re.escape(start) + r"[^\n]*\n", html, re.M)
    assert m, f"line starting {start!r} not found in the page"
    return m.group(0)


def fn(name):
    s = html.index("\nfunction " + name + "(") + 1
    d, i = 0, html.index("{", s)
    while True:
        d += html[i] == "{"
        d -= html[i] == "}"
        i += 1
        if d == 0:
            return html[s:i] + "\n"


gain = re.search(r'state\.sort==="gain"\)\{\n\s*pool=\[\.\.\.ranked\]\.sort\((.*?)\);\n', html).group(1)
loss = re.search(r'state\.sort==="loss"\)\{\n\s*pool=\[\.\.\.ranked\]\.sort\((.*?)\);\n', html).group(1)
asc = re.search(r'state\.sort==="asc"\)\{\n\s*pool=\[\.\.\.ranked\]\.sort\((.*?)\);\n', html).group(1)
JS = ("const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
      "const state={gear:false,compare:true,skill:false,elite:false}, ILVL={has:false};\n"
      + line("const gearOn=") + fn("deltaHTML") +
      "const out=[];\n"
      "for(const c of inp.cases){ const col='v', bestDir=c.dir;\n"
      " const rows=c.rows.map(r=>({k:r[0],a:{v:r[1]==null?NaN:r[1]},b:r.length>2?(r[2]===false?null:{v:r[2]==null?NaN:r[2]}):null}));\n"
      " let ranked=rows;\n"
      + line("const fin=") + line("const byVal=") + line("ranked.sort(byVal(bestDir));") + line("ranked.forEach((r,i)=>r.rank=")
      + line("const pct=r=>") +
      " out.push({best:ranked.map(r=>r.k), rank:ranked.map(r=>r.rank===undefined?null:r.rank),\n"
      "  worst:[...ranked].sort(" + asc + ").map(r=>r.k), gain:[...ranked].sort(" + gain + ").map(r=>r.k),\n"
      "  loss:[...ranked].sort(" + loss + ").map(r=>r.k), pct:Object.fromEntries(ranked.map(r=>[r.k,pct(r)]))}); }\n"
      "out.push([deltaHTML(NaN,5,{betterUp:true}), deltaHTML(undefined,5,{betterUp:true}), deltaHTML(6,5,{betterUp:true}), deltaHTML(6,null,{betterUp:true})]);\n"
      "console.log(JSON.stringify(out));")
# rows: key, A's figure (None = no figure), then B's figure (None = B there without a figure, False = no B)
CASES = [
    {"dir": 1, "rows": [["a", 2100], ["x", None], ["b", 2500], ["c", 2300], ["d", 2400]]},
    {"dir": 1, "rows": [["x", None], ["a", 2100], ["y", None], ["b", 2500]]},
    {"dir": -1, "rows": [["a", 1.5], ["x", None], ["b", .5], ["c", 1.0]]},            # a tab where lower is better
    {"dir": 1, "rows": [["x", None], ["y", None]]},
    {"dir": 1, "rows": [["x", None, 3000], ["a", 2100, 2000], ["b", 2500, 2600], ["u", 2400, None], ["n", 2300, False], ["c", 2200, 2200]]},
]
r = subprocess.run([NODE, "-e", JS], input=json.dumps({"cases": CASES}), capture_output=True, text=True, timeout=60)
assert r.returncode == 0, r.stderr[-2000:]
out = json.loads(r.stdout)
check(out[0]["best"] == ["b", "d", "c", "a", "x"] and out[0]["worst"] == ["a", "c", "d", "b", "x"],
      f"a group with no figure is last best first and worst first, and the others keep their order ({out[0]['best']}, {out[0]['worst']})")
check(out[0]["rank"] == [1, 2, 3, 4, None] and out[1]["rank"] == [1, 2, None, None] and out[3]["rank"] == [None, None],
      f"it has no rank, and the others are ranked without a gap ({out[0]['rank']}, {out[1]['rank']}, {out[3]['rank']})")
check(out[1]["best"][:2] == ["b", "a"] and set(out[1]["best"][2:]) == {"x", "y"} and out[1]["worst"][:2] == ["a", "b"] and set(out[1]["worst"][2:]) == {"x", "y"},
      f"two groups with no figure, one of them first in the list: both last, both ways ({out[1]['best']}, {out[1]['worst']})")
check(out[2]["best"] == ["b", "c", "a", "x"] and out[2]["worst"] == ["a", "c", "b", "x"],
      f"on a tab where lower is better the same holds ({out[2]['best']}, {out[2]['worst']})")
p = out[4]["pct"]
check(p["x"] is None and p["u"] is None and p["n"] is None and abs(p["a"] - .05) < 1e-12 and abs(p["b"] + 100 / 2600) < 1e-12 and p["c"] == 0,
      f"no gain or loss without a figure on A, without one on B, or without a B ({p})")
check(out[4]["gain"][:3] == ["a", "c", "b"] and set(out[4]["gain"][3:]) == {"x", "u", "n"}
      and out[4]["loss"][:3] == ["b", "c", "a"] and set(out[4]["loss"][3:]) == {"x", "u", "n"},
      f"biggest gain and biggest drop list the groups that have a change first ({out[4]['gain']}, {out[4]['loss']})")
d = out[5]
check('class="delta na">–<' in d[0] and 'class="delta na">–<' in d[1] and "+20.0%" in d[2] and ">new<" in d[3],
      f"a change from no figure is a dash; from a figure it is the change; with no B it is 'new' ({d})")
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
