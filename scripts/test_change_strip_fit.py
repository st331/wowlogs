#!/usr/bin/env python3
"""How many cards the Talents change strip shows: the page's own csFitRail(), run under node.

The strip is a rail of cards and, beside it, a button that counts the cards folded away ("+18 more · open the diff
ledger"). The button is the rail's flex sibling, so showing it narrows the rail, and a count of two digits is a
digit wider than a count of one. The fit measured the rail while the button still read "+0 more" and wrote the real
count afterwards: with ten cards or more folded the button grew by a digit, the rail shrank by as much, and the card
that had just fitted overran it, cut at the rail's edge over a scrollbar (found by the sweep of 2026-12-25 for text
drawn over text or cut: the test realm's Priest Shadow, Build 1 against Build 5, "+18 more", the card "Binding
Heals" losing its right edge). The button now holds the count it will print while the rail is measured.

The widths are a browser's, so this file stands a strip of plain objects in for the page's elements: cards of given
widths, a strip of a given width, a button whose width follows its text. Held here:

  * the cards shown fit the rail as it is once the button reads its final count, for every strip tried;
  * as many are shown as fit (one more would overrun), and the button counts the rest;
  * the old order of work overran on the same strips, so this file fails without the fix;
  * nothing is folded when every card fits, nor when the rail is not laid out; one card is always shown.

Needs node; without it the status is 3 (SKIP), never 0.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the change strip's fit was NOT executed")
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


HARNESS = r"""
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
let GAP=0;
function getComputedStyle(){ return {columnGap:GAP+"px"} }
%(FIT)s
// the old order of work: the rail measured while the button read "+0 more", the count written afterwards
function oldFit(rl,more){
  const cs=[...rl.querySelectorAll(".ccard")];
  more.hidden=true; cs.forEach(c=>c.classList.remove("hid"));
  const gp=parseFloat(getComputedStyle(rl).columnGap)||0, cw=cs.map(c=>c.getBoundingClientRect().width);
  const nfit=w=>{ let used=0,n=0; for(let i=0;i<cs.length;i++){ const t=used+(n?gp:0)+cw[i]; if(t>w+0.5) break; used=t; n++ } return Math.max(1,Math.min(n,cs.length)) };
  let n=(cs.length&&rl.clientWidth>50)?nfit(rl.clientWidth):cs.length;
  if(n<cs.length){ more.hidden=false; n=nfit(rl.clientWidth) }
  cs.forEach((c,i)=>c.classList.toggle("hid",i>=n));
  const held=cs.length-n; more.hidden=!(held>0);
  if(held>0) more.textContent="+"+held+" more · open the diff ledger";
  return n;
}
// a strip of plain objects: the button's width is its text's, a digit of the count P.digit px; shown, it takes its
// width and one gap from the rail
function strip(c){
  const cards=c.cards.map((w,i)=>{ const k={i,hid:false,getBoundingClientRect:()=>({width:w})};
    k.classList={remove(n){ if(n==="hid") k.hid=false; else throw new Error(n) }, toggle(n,on){ if(n==="hid") k.hid=!!on; else throw new Error(n) }}; return k; });
  const more={hidden:true, textContent:"+0 more · open the diff ledger",
    get width(){ const m=/^\+(\d+) more/.exec(more.textContent); return c.more+P.digit*(m?m[1].length:1) }};
  const rl={querySelectorAll(sel){ if(sel!==".ccard") throw new Error(sel); return cards },
    get clientWidth(){ return c.laidOut===false?0:c.strip-(more.hidden?0:more.width+GAP) }};
  return {cards,more,rl};
}
const run=(c,f)=>{ GAP=c.gap; const s=strip(c); const n=f(s.rl,s.more);
  const shown=s.cards.filter(k=>!k.hid), used=shown.reduce((a,k)=>a+k.getBoundingClientRect().width,0)+Math.max(0,shown.length-1)*GAP;
  const next=s.cards[shown.length];
  return {n, shown:shown.length, firstHid:s.cards.findIndex(k=>k.hid), used, rail:s.rl.clientWidth, over:+(used-s.rl.clientWidth).toFixed(3),
    moreHidden:s.more.hidden, text:s.more.textContent, oneMoreFits:!!next&&used+GAP+next.getBoundingClientRect().width<=s.rl.clientWidth+0.5};
};
console.log(JSON.stringify({now:P.cases.map(c=>run(c,csFitRail)), old:P.cases.map(c=>run(c,oldFit))}));
""" % {"FIT": fn("csFitRail")}

DIGIT, MORE, GAP = 8.0, 190.0, 8.0          # a digit of the count, the rest of the button, the rail's gap
def strip_for(n_shown, card, extra=0.0):    # a strip that holds exactly n_shown cards beside a button of ONE digit
    return n_shown * card + (n_shown - 1) * GAP + GAP + MORE + DIGIT + extra
CASES = [
    {"name": "18 folded: the card that fitted beside +0 does not fit beside +18", "cards": [200.0] * 22, "strip": strip_for(4, 200.0, 3.0), "more": MORE, "gap": GAP},
    {"name": "10 folded, the rail exact to the pixel", "cards": [200.0] * 14, "strip": strip_for(4, 200.0), "more": MORE, "gap": GAP},
    {"name": "9 folded: one digit, as measured", "cards": [200.0] * 13, "strip": strip_for(4, 200.0), "more": MORE, "gap": GAP},
    # four fit with no button; beside "+9 more" three do, exactly; "+10 more" is a digit wider and then only two do
    {"name": "the count grows a digit while it is fitted", "cards": [200.0] * 13, "strip": 4 * 200.0 + 3 * GAP + 2.0, "more": MORE, "gap": GAP},
    {"name": "120 folded: three digits", "cards": [200.0] * 125, "strip": strip_for(5, 200.0, 9.0), "more": MORE, "gap": GAP},
    {"name": "cards of many widths", "cards": [180.0, 240.5, 199.3, 210.0, 150.0, 260.0, 205.0, 190.0, 222.0, 201.0, 199.0, 230.0, 180.0, 175.0, 244.0, 208.0], "strip": 1030.0, "more": MORE, "gap": GAP},
    {"name": "every card fits", "cards": [200.0] * 4, "strip": 1030.0, "more": MORE, "gap": GAP},
    {"name": "one card wider than the rail", "cards": [1400.0, 200.0, 200.0], "strip": 1030.0, "more": MORE, "gap": GAP},
    {"name": "not laid out", "cards": [200.0] * 12, "strip": 1030.0, "more": MORE, "gap": GAP, "laidOut": False},
    {"name": "no card", "cards": [], "strip": 1030.0, "more": MORE, "gap": GAP},
]
# every strip width in a range, against 30 cards: the property, not the hand-made cases alone
SWEEP = [{"name": f"sweep {w}", "cards": [200.0 + (i * 37 % 23) for i in range(30)], "strip": float(w), "more": MORE, "gap": GAP} for w in range(300, 2400, 7)]
with tempfile.TemporaryDirectory() as td:
    pj, js = pathlib.Path(td) / "p.json", pathlib.Path(td) / "h.js"
    pj.write_text(json.dumps({"cases": CASES + SWEEP, "digit": DIGIT})); js.write_text(HARNESS)
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the page's function threw in node:\n" + run.stderr[-1500:]
    got = json.loads(run.stdout)
now = {c["name"]: g for c, g in zip(CASES + SWEEP, got["now"])}
old = {c["name"]: g for c, g in zip(CASES + SWEEP, got["old"])}

a = "18 folded: the card that fitted beside +0 does not fit beside +18"
check(old[a]["over"] > 0 and old[a]["shown"] == 4 and old[a]["text"].startswith("+18 more"),
      f"the old order of work: 4 cards beside \"+18 more\" overrun the rail by {old[a]['over']} px (the published defect)")
check(now[a]["over"] <= 0.5 and now[a]["shown"] == 3 and now[a]["text"] == "+19 more · open the diff ledger" and now[a]["firstHid"] == 3,
      f"now 3 cards are shown beside \"+19 more\", {-now[a]['over']} px inside the rail")
b = "10 folded, the rail exact to the pixel"
check(old[b]["over"] > 0 and now[b]["over"] <= 0.5 and now[b]["shown"] == 3 and now[b]["text"].startswith("+11 more"),
      f"the first count of two digits: the old fit overran by {old[b]['over']} px, the new one folds one card more")
c9 = "9 folded: one digit, as measured"
check(now[c9] == old[c9] and now[c9]["shown"] == 4 and now[c9]["over"] <= 0.5 and now[c9]["text"].startswith("+9 more"),
      "a count of one digit is fitted as it always was")
g2 = now["the count grows a digit while it is fitted"]
check(g2["shown"] == 2 and g2["text"] == "+11 more · open the diff ledger" and g2["over"] <= 0.5,
      f"a count that grows a digit while it is fitted is fitted again: {g2['shown']} cards beside \"{g2['text'].split(' ·')[0]}\", none past the rail")
d = "120 folded: three digits"
check(old[d]["over"] > 0 and now[d]["over"] <= 0.5 and now[d]["text"] == "+%d more · open the diff ledger" % (125 - now[d]["shown"]),
      f"a count of three digits: {now[d]['shown']} cards shown, none past the rail (the old fit overran by {old[d]['over']} px)")
e = "every card fits"
check(now[e]["shown"] == 4 and now[e]["moreHidden"] is True and now[e]["firstHid"] == -1, "when every card fits none is folded and the button is not shown")
check(now["one card wider than the rail"]["shown"] == 1 and now["one card wider than the rail"]["text"].startswith("+2 more"),
      "one card is always shown, even one wider than the rail")
check(now["not laid out"]["shown"] == 12 and now["not laid out"]["moreHidden"] is True, "a rail that is not laid out folds nothing")
check(now["no card"]["shown"] == 0 and now["no card"]["moreHidden"] is True, "a strip with no card is nothing to fit, and nothing throws")
bad = [k for k, g in now.items() if k != "not laid out" and g["shown"] > 1 and g["over"] > 0.5]      # a rail of no width holds nothing: it is left alone
check(not bad, f"over {len(SWEEP)} strip widths and the cases above, the cards shown never overrun a rail that is laid out" + (f": {bad[:3]}" if bad else ""))
loose = [k for k, g in now.items() if not g["moreHidden"] and g["oneMoreFits"]
         and (lambda cnt: len(str(cnt - 1)) == len(str(cnt)))(int(g["text"][1:].split(" ")[0]))]
check(not loose, "and as many are shown as fit: one more card would overrun the rail" + (f": {loose[:3]}" if loose else ""))
texts = [k for k, g in now.items() if not g["moreHidden"] and g["text"] != "+%d more · open the diff ledger" % (len(next(c for c in CASES + SWEEP if c["name"] == k)["cards"]) - g["shown"])]
check(not texts, "the button counts exactly the cards folded")
old_over = sum(1 for k, g in old.items() if k != "not laid out" and g["shown"] > 1 and g["over"] > 0.5)
check(old_over > 0, f"the old order of work overran on {old_over} of the same strips: this file fails without the fix")
check("if(rl&&more) csFitRail(rl,more);" in html and html.count("function csFitRail(") == 1 and '+0 more · open the diff ledger</button>' in html,
      "the Character screen fits its strip with csFitRail")
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
