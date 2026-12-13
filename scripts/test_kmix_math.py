#!/usr/bin/env python3
"""A time comparison holds the key mix equal: the page's own functions, cut out of site/index.html, run under node
and compared with a reference written here from the rule.

Owner, 2026-12-13, asked whether Pulse should be standardised for key mix: "sure".

The rule. In Compare: Time, period B is read at period A's key mix, per spec as drawn; Pulse reads last reset at
this reset's key mix the same way. One parse of the side being re-read counts

    w(k) = (the reference side's share of the spec's parses at key level k) / (its own share at k)

A level the re-read side has no parse at hands the reference side's share there to the levels it has on either
side, in proportion to how near each is (so that share keeps its average key; a level half way between two gives
each a half); past the end of the re-read side's ladder, to its last level. The weights add up to the re-read
side's real parse count. Every per-parse figure of that side is then a weighted read: the average is the weighted mean, a percentile is the weighted quantile (values ascending,
each at the middle of its own weight, the first at 0 and the last at 1, linear in between; equal weights give the
page's qp exactly; a weight of 0 is not there). No parse's value changes and the reference side is never touched.

  1. wqp: equal weights are qp; hand-worked figures; a reference on random weights; zero weights never set the
     ends; the scale of the weights does not matter
  2. kmixHist / kmixW: nothing to weight (an empty side, equal mixes, proportional mixes) is null; the weights
     against a reference; they add up to the parses; a missing level between two keeps the average key, one past
     the end of the ladder goes to the last level
  3. kmixRead: the weighted mean and count, equal values in the order given, and how many equally counted
     parses the read is worth (what Pulse's thin mark is decided on)
  4. the point of it: a side made of the reference side's parses at another mix reads the reference side's mean
  5. kmixStd: which fields of a period B spec are re-read (its average key among them: the key it is read at),
     which are left, and which specs are left alone; with keys past the last slot, a weight of 40, one parse on
     the reference side and a lens off the median, so that a floor, a cap on the weights or a fixed percentile
     cannot hide
  6. kmixPrev, Pulse's read of last reset for one spec: the same figure and what its parses count as
  7. pulseThinTitle, the hover of a thin Pulse baseline: the parses, and what they count as when that is fewer

It does NOT run render or renderPulse: the figures the page prints are checked by scripts/check_dn_oracle.js +
check_dn_oracle.py, which need a browser, and test_site_contract.py pins the two call sites.

Needs node; without it the status is 3 (SKIP), never 0. Set KMIX_PAGE=<path> to run it against another copy.
"""
import collections
import fractions
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = pathlib.Path(os.environ.get("KMIX_PAGE") or ROOT / "site" / "index.html")
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the page's key-mix maths was NOT executed")
    sys.exit(3)
html = PAGE.read_text(encoding="utf-8")
fails = 0
K = 40


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def js_function(name):
    """Exactly the one function, by brace matching (none of these holds a brace inside a string)."""
    start = html.index("\nfunction " + name + "(") + 1
    depth, i = 0, html.index("{", start)
    while True:
        depth += html[i] == "{"
        depth -= html[i] == "}"
        i += 1
        if depth == 0:
            return html[start:i] + "\n"


def js_line(start):
    m = re.search(r"^" + re.escape(start) + r"[^\n]*\n", html, re.M)
    assert m, f"line starting {start!r} not found in the page"
    return m.group(0)


assert js_line("const DN_K=").startswith("const DN_K=40;"), "the page's DN_K moved (this test assumes 40)"

# ---------------------------------------------------------------- the reference, from the rule


def ref_qp(sorted_vals, f):
    """The page's unweighted percentile: linear between the two neighbours of f*(n-1)."""
    if not sorted_vals:
        return None
    x = f * (len(sorted_vals) - 1)
    lo = int(x)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (x - lo) * (sorted_vals[hi] - sorted_vals[lo])


def ref_wq(pairs, f):
    """Weighted quantile by positions: each kept value sits at the middle of its weight, rescaled so the first is
    at 0 and the last at 1."""
    pts = sorted((p for p in pairs if p[1] > 0), key=lambda p: p[0])      # stable: equal values in the order given
    if not pts:
        return None
    pos, cum = [], 0.0
    for _, w in pts:
        pos.append(cum + w / 2)
        cum += w
    x = pos[0] + f * (pos[-1] - pos[0])
    for j in range(1, len(pts)):
        if x < pos[j]:
            return pts[j - 1][0] + (x - pos[j - 1]) / (pos[j] - pos[j - 1]) * (pts[j][0] - pts[j - 1][0])
    return pts[-1][0]


def ref_weights(keys_a, keys_b):
    """{level: weight of one parse of b there}, or None when there is nothing to weight. In exact fractions."""
    F_ = fractions.Fraction
    ha = collections.Counter(min(k, K - 1) for k in keys_a)
    hb = collections.Counter(min(k, K - 1) for k in keys_b)
    if not ha or not hb:
        return None
    moved = collections.defaultdict(F_)
    for k, n in ha.items():
        below, above = [j for j in hb if j < k], [j for j in hb if j > k]
        if k in hb:
            moved[k] += n
        elif not below:
            moved[min(above)] += n                                   # under b's ladder: its lowest level
        elif not above:
            moved[max(below)] += n                                   # over it: its highest
        else:
            lo, hi = max(below), min(above)                          # between two: by closeness
            moved[lo] += F_(n * (hi - k), hi - lo)
            moved[hi] += F_(n * (k - lo), hi - lo)
    na, nb = len(keys_a), len(keys_b)
    w = {k: float(moved[k] * nb / (hb[k] * na)) for k in hb}
    return None if all(moved[k] * nb == hb[k] * na for k in hb) else w


def ref_mean_key(keys, w=None):
    ks = [min(k, K - 1) for k in keys]
    return sum(k * (w[k] if w else 1) for k in ks) / sum((w[k] if w else 1) for k in ks)


def close(a, b, rel=1e-9):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) or isinstance(b, str):                     # "NaN": the page held no number
        return False
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


# ---------------------------------------------------------------- the cases
rng = random.Random(20261213)
F = [0, .1, .25, .30, .5, .75, .85, .99, 1]

# 1. wqp
eq_cases = []
for n in [1, 2, 3, 4, 7, 20, 51]:
    vals = sorted(rng.uniform(1e5, 9e5) for _ in range(n))
    if n == 7:
        vals[2] = vals[3]                                            # a tie
    eq_cases.append({"v": vals, "w": [rng.choice([1, .37, 2.5])] * n})
rnd_cases = []
for n in [1, 2, 3, 5, 9, 30, 200]:
    vals = sorted(round(rng.uniform(1e5, 9e5)) for _ in range(n))
    if n >= 5:
        vals[1] = vals[2]                                            # equal values with different weights
    rnd_cases.append({"v": vals, "w": [rng.choice([0, 0, .2, .58, 1, 1.43, 3.7, 12]) for _ in range(n)]})
rnd_cases.append({"v": [1.0, 2.0, 3.0], "w": [0, 0, 0]})             # nothing there at all
HAND = [                                                             # [values, weights, f, the answer]
    [[10, 20, 30], [1, 8, 1], .5, 20],                               # positions 0, 4.5, 9
    [[10, 20, 30], [1, 8, 1], .25, 15],
    [[10, 20, 30], [1, 8, 1], .75, 25],
    [[10, 20, 30], [8, 1, 1], .5, 10 + 2.75 / 4.5 * 10],             # positions 0, 4.5, 5.5: x=2.75 is in the first gap
    [[1, 10, 20, 1000], [0, 1, 1, 0], 0, 10],                        # weight 0 never sets an end
    [[1, 10, 20, 1000], [0, 1, 1, 0], 1, 20],
    [[1, 10, 20, 1000], [0, 1, 1, 0], .5, 15],
    [[1, 10, 15, 20], [1, 1, 0, 1], .5, 10],                         # nor a middle: 1, 10, 20 at 0, 1, 2
    [[7], [3], .5, 7],
    [[1, 5, 5, 9], [1, 1, 3, 1], .3, 5],                             # ties in the order given: x=1.5 between the 5s
    [[1, 5, 5, 9], [1, 3, 1, 1], .3, 1 + 1.5 / 2 * 4],               # the other order: between 1 (0) and 5 (2)
]

# 2. kmixW
def keys_of(hist):
    return [k for k, n in hist.items() for _ in range(n)]


W_CASES = {
    "equal mixes": ({20: 5, 21: 3}, {20: 5, 21: 3}),
    "proportional mixes": ({20: 10, 21: 6, 22: 2}, {20: 5, 21: 3, 22: 1}),
    "no parse on the reference side": ({}, {20: 4}),
    "no parse on the re-read side": ({20: 4}, {}),
    "a higher mix": ({20: 2, 21: 3, 22: 5}, {20: 5, 21: 3, 22: 2}),
    "a level only the re-read side has": ({20: 4, 21: 4}, {19: 6, 20: 2, 21: 2}),
    "a gap half way": ({20: 3, 21: 4, 22: 3}, {20: 6, 22: 4}),
    "a gap nearer the lower level": ({20: 2, 21: 6, 23: 2}, {20: 5, 23: 5}),
    "a gap of two levels": ({20: 1, 21: 3, 22: 6, 24: 2}, {20: 4, 24: 8}),
    "a gap that evens the mixes out": ({20: 1, 21: 2, 22: 1}, {20: 2, 22: 2}),
    "the top level is missing": ({21: 3, 22: 3, 23: 4}, {20: 2, 21: 5, 22: 3}),
    "the bottom level is missing": ({18: 4, 20: 3, 21: 3}, {20: 6, 21: 4}),
    "no level in common": ({25: 7}, {10: 3, 30: 2}),
    "no level in common, between two": ({20: 7}, {18: 3, 22: 2}),
    "two levels borrow one": ({23: 2, 24: 2, 25: 2, 20: 4}, {20: 5, 22: 5}),
    "past the last slot": ({38: 2, 39: 1, 45: 3}, {39: 4, 44: 1, 38: 5}),
    "one level against many": ({21: 9}, {19: 2, 20: 3, 21: 4, 22: 1}),
}
for t in range(12):                                                  # and random ladders, some levels missing
    a = {k: rng.randint(1, 40) for k in range(15, 26) if rng.random() < .7} or {20: 3}
    b = {k: rng.randint(1, 40) for k in range(15, 26) if rng.random() < .7} or {21: 2}
    W_CASES[f"random ladder {t}"] = (a, b)

# 3 + 4. kmixRead over a small row table: key, value
ROWS_A, ROWS_B = [], []
for k, n in {19: 6, 20: 14, 21: 9, 22: 4, 23: 2}.items():
    block = [round(rng.gauss(300000 + 16500 * (k - 19), 30000)) for _ in range(n)]
    ROWS_A += [(k, v) for v in block]
    ROWS_B += [(k, v) for v in block] * {19: 5, 20: 1, 21: 2, 22: 1, 23: 3}[k]      # A's own parses, another mix
rng.shuffle(ROWS_B)

# 5. kmixStd: a payload of two periods. Rows 0..: key, dps, deaths, dungeon, the two multipliers
R = {"key": [], "dps": [], "deaths": [], "dun": [], "pm": [], "dnm": []}


def add_rows(spec_keys, base):
    ix = []
    for k in spec_keys:
        ix.append(len(R["key"]))
        R["key"].append(k)
        R["dps"].append(round(rng.gauss(base + 15000 * (k - 20), 40000)))
        R["deaths"].append(rng.choice([0, 0, 0, 1, 1, 2, 4]) + (1 if k >= 22 and rng.random() < .5 else 0))
        R["dun"].append(rng.choice([0, 0, 0, 1, 2]))
        R["pm"].append(rng.choice([1, 1, 1.03]))
        R["dnm"].append(rng.choice([.96, 1, 1.05]))
    return ix


def group(ix, logged, split):
    """What aggregate hands kmixStd for one spec, as the period holds it (figures here are only markers)."""
    dn = collections.Counter(R["dun"][i] for i in ix)
    return {"n": len(ix), "ix": ix, "avg": -1, "med": -2, "q30": -3, "q85": -4, "qb": -5, "adeaths": -6, "deathless": -7,
            "lavg": -8 if logged else None, "lmed": -9 if logged else None,
            "din": -10 if split else None, "dout": -11 if split else None, "dtop": max(sorted(dn), key=lambda d: dn[d]),
            "akey": 20.5, "mkey": 20, "mil": 340, "ravg": None, "rmed": None, "qdA": 1, "qdB": 2, "chars": 7, "runs": 9,
            "nin": 3, "nout": 4, "arating": 3000, "dshare": .6}


SPECS = {   # name: (A keys, B keys, logged pair?, split?)
    "shifted": ([20] * 6 + [21] * 10 + [22] * 14 + [23] * 4, [20] * 16 + [21] * 12 + [22] * 6 + [23] * 2, True, True),
    "plain, shifted": ([21] * 9 + [22] * 5, [20] * 8 + [21] * 8 + [22] * 2, False, False),
    "same mix": ([20] * 4 + [21] * 6, [20] * 2 + [21] * 3, True, True),
    "B lacks a level": ([20] * 3 + [21] * 6 + [22] * 6, [20] * 7 + [22] * 5, True, False),
    "only in B": (None, [20] * 5 + [21] * 5, True, True),
    "only in A": ([20] * 5, None, False, False),
    "split, a dungeon left with no weight": ([21] * 8 + [22] * 4, [19] * 5 + [21] * 6 + [22] * 6, False, True),
    "past the last slot": ([38] * 3 + [39] * 2 + [42] * 5, [38] * 6 + [41] * 2 + [45] * 2, True, True),
    "an extreme mix": ([20] * 1 + [23] * 40, [20] * 40 + [23] * 1, True, False),
    "one parse on the reference side": ([22], [20] * 3 + [21] * 2 + [22] * 1, False, False),
    # a real pair of the build of 2026-12-13 (Arcane, one dungeon): both sides hold every level, A's average key is 20.75 exactly
    # one parse of a hundred past B's ladder: B is read a hundredth of a level short of A's key, and must stay there
    "a hair short of A's key": ([20] * 99 + [23], [20] * 50 + [22] * 50, False, False),
    "a rounding tie": ([19] * 17 + [20] * 18 + [21] * 18 + [22] * 15 + [23] * 6 + [24] * 2,
                       [19] * 21 + [20] * 26 + [21] * 28 + [22] * 28 + [23] * 12 + [24] * 2, False, False),
}
GA, GB = {}, {}
for name, (ka, kb, logged, split) in SPECS.items():
    if ka is not None:
        GA[name] = group(add_rows(ka, 400000), logged, split)
        GA[name]["akey"] = sum(ka) / len(ka)                         # period A's own average key, as the page holds it
    if kb is not None:
        GB[name] = group(add_rows(kb, 380000), logged, split)
# the last spec: every period B parse in its top dungeon sits at +19, a level A has none at and never borrows from
g = GB["split, a dungeon left with no weight"]
for i in g["ix"]:
    R["dun"][i] = 3 if R["key"][i] == 19 else 4
g["dtop"] = 4                                                      # 12 parses there, the 5 at +19 elsewhere
AT = " at this reset\u2019s key levels"
THIN = [   # parses last reset, what they count as, the hover
    (12, 12, "thin baseline: only 12 parses last reset"),
    (11, 2.3, "thin baseline: only 11 parses last reset, counting as 2" + AT),
    (5, 4.57, "thin baseline: only 5 parses last reset, counting as 4" + AT),            # rounded down, never up to the parses
    (5, 4.9999999999, "thin baseline: only 5 parses last reset"),                       # float residue under a whole count is that count
    (24, 23.999999999999996, "thin baseline: only 24 parses last reset"),
    (2, 1.0000000001, "thin baseline: only 2 parses last reset, counting as 1" + AT),
    (1, 1, "thin baseline: only 1 parse last reset"),
    (86, 24.935, "thin baseline: 86 parses last reset count as 24" + AT),              # a marked row never reads 25, and 86 is not "only"
    (25, 24.3, "thin baseline: 25 parses last reset count as 24" + AT),
    (1234, 19.22, "thin baseline: 1,234 parses last reset count as 19" + AT),
]
STATE = {"pctl": 65, "pctlB": 85}                                    # off the median: a read fixed at .5 must show

HARNESS = js_line("const DN_K=") + js_function("qp") + js_function("kmixHist") + js_function("kmixW") + js_function("wqp") + \
    js_function("kmixRead") + js_function("kmixPrev") + js_function("kmixStd") + js_line("const PULSE_MAX = 12, PULSE_THIN = 25;") + \
    js_function("fmtInt") + js_function("pulseThinTitle") + r"""
const inp=JSON.parse(require("fs").readFileSync(0,"utf8"));
let R=inp.R, state=inp.state;
const projMul=i=>R.pm[i], dnMul=i=>R.dnm[i], dpsAt=i=>R.dps[i]*projMul(i)*dnMul(i);
const num=x=>x==null||Number.isNaN(x)?null:x;
const out={};
out.eq=inp.eq.map(c=>inp.F.map(f=>[num(wqp(c.v,c.w,f)), num(qp(c.v,f))]));
out.rnd=inp.rnd.map(c=>inp.F.map(f=>num(wqp(c.v,c.w,f))));
out.scaled=inp.rnd.map(c=>inp.F.map(f=>num(wqp(c.v,c.w.map(x=>x*7.25),f))));
out.hand=inp.hand.map(h=>num(wqp(h[0],h[1],h[2])));
// kmixW over key lists, through kmixHist on a private row table
out.w={};
for(const [name,[ka,kb]] of Object.entries(inp.w)){
  R={key:ka.concat(kb)};
  const ia=ka.map((_,i)=>i), ib=kb.map((_,i)=>ka.length+i);
  const ha=kmixHist(ia), hb=kmixHist(ib), W=kmixW(ha,hb);
  out.w[name]={ha:Array.from(ha), hb:Array.from(hb), W:W?Array.from(W):null};
}
// kmixRead: period B rows, each counting what its level counts
{
  const A=inp.rowsA, B=inp.rowsB;
  R={key:A.map(r=>r[0]).concat(B.map(r=>r[0])), val:A.map(r=>r[1]).concat(B.map(r=>r[1]))};
  const ia=A.map((_,i)=>i), ib=B.map((_,i)=>A.length+i);
  const W=kmixW(kmixHist(ia),kmixHist(ib));
  const rd=kmixRead(ib,i=>R.val[i],i=>W[Math.min(R.key[i],DN_K-1)]);
  const plain=kmixRead(ia,i=>R.val[i],()=>1);
  const some=kmixRead(ib,i=>R.val[i],i=>R.key[i]===20?2:0);
  out.read={n:rd.n, neff:rd.neff, avg:rd.avg, q:inp.F.map(f=>rd.q(f)), W:Array.from(W), plainAvg:plain.avg, plainNeff:plain.neff, plainQ:inp.F.map(f=>plain.q(f)),
            some:some.n, someNeff:some.neff, none:kmixRead(ib,i=>R.val[i],()=>0),
            heavy:kmixRead([0,1,2,3],i=>R.val[i],i=>i===0?97:1).neff};
  out.read.noneQ=num(out.read.none.q(.5)); out.read.noneAvg=num(out.read.none.avg); out.read.noneNeff=out.read.none.neff; out.read.none=out.read.none.n;
}
// kmixStd
{
  R=inp.R;
  const A={groups:new Map(Object.entries(inp.GA)), tag:"A"}, B={groups:new Map(Object.entries(inp.GB)), tag:"B"};
  const before=JSON.stringify([...A.groups]);
  const ret=kmixStd(A,B);
  out.std={same:ret===B, aTouched:JSON.stringify([...A.groups])!==before, B:Object.fromEntries(B.groups)};
  // kmixPrev: the same pairs of row lists as Pulse would hand it (this reset = A's rows, last reset = B's)
  out.prev={};
  for(const name of Object.keys(inp.GA)) if(inp.GB[name]) out.prev[name]=inp.F.map(f=>kmixPrev(inp.GA[name].ix,inp.GB[name].ix,f));
  out.prevEmpty=kmixPrev([],inp.GB["shifted"].ix,.5);
}
out.thin=inp.thin.map(([n,e])=>pulseThinTitle(n,e));
process.stdout.write(JSON.stringify(out,(k,v)=>typeof v==="number"&&Number.isNaN(v)?"NaN":v));   // NaN must not pass for "no figure"
"""
r = subprocess.run([NODE, "-e", HARNESS], input=json.dumps({
    "F": F, "eq": eq_cases, "rnd": rnd_cases, "hand": HAND, "state": STATE, "R": R, "GA": GA, "GB": GB,
    "w": {name: [keys_of(a), keys_of(b)] for name, (a, b) in W_CASES.items()},
    "rowsA": ROWS_A, "rowsB": ROWS_B, "thin": [c[:2] for c in THIN]}), capture_output=True, text=True, timeout=120)
assert r.returncode == 0, r.stderr[-3000:]
out = json.loads(r.stdout)

# ---------------------------------------------------------------- 1. wqp
bad = [(c, f) for c, row in enumerate(out["eq"]) for f, (a, b) in zip(F, row) if not close(a, b, 1e-12)]
check(not bad, f"wqp with equal weights is qp: {len(eq_cases)} lists x {len(F)} percentiles" + (f" (differs at {bad[:3]})" if bad else ""))
bad = [(c, f) for c, row in enumerate(out["eq"]) for f, (a, _) in zip(F, row) if not close(a, ref_qp(eq_cases[c]["v"], f), 1e-12)]
check(not bad, "and both are the percentile the reference reads" + (f" (differs at {bad[:3]})" if bad else ""))
for (vals, wts, f, want), got in zip(HAND, out["hand"]):
    check(close(got, want, 1e-12), f"wqp({vals}, weights {wts}, {f}) = {want:g}" + ("" if close(got, want, 1e-12) else f" (page: {got})"))
bad = []
for c, row in enumerate(out["rnd"]):
    for f, got in zip(F, row):
        want = ref_wq(list(zip(rnd_cases[c]["v"], rnd_cases[c]["w"])), f)
        if not close(got, want):
            bad.append((c, f, got, want))
check(not bad, f"wqp against the reference on random weights, zeros among them: {len(rnd_cases)} lists x {len(F)} percentiles"
      + (f" (first: {bad[0]})" if bad else ""))
check(out["rnd"][-1] == [None] * len(F), "every weight 0: there is no figure (NaN), not a number")
bad = [(c, f) for c in range(len(rnd_cases)) for f, a, b in zip(F, out["rnd"][c], out["scaled"][c]) if not close(a, b)]
check(not bad, "the scale of the weights does not move a percentile")
mono = all(row[j] <= row[j + 1] + 1e-9 for row in out["rnd"][:-1] for j in range(len(F) - 1))
check(mono, "a higher percentile never reads lower")

# ---------------------------------------------------------------- 2. kmixHist / kmixW
for name in ("equal mixes", "proportional mixes", "no parse on the reference side", "no parse on the re-read side", "a gap that evens the mixes out"):
    check(out["w"][name]["W"] is None, f"kmixW, {name}: nothing to weight (null)")
bad = []
for name, (a, b) in W_CASES.items():
    got, want = out["w"][name], ref_weights(keys_of(a), keys_of(b))
    ha = [0] * K
    for k, n in a.items():
        ha[min(k, K - 1)] += n
    if got["ha"] != ha:
        bad.append((name, "histogram"))
    if (got["W"] is None) != (want is None):
        bad.append((name, "null", got["W"], want))
        continue
    if want is None:
        continue
    for k in range(K):
        if not close(got["W"][k], want.get(k, 0.0), 1e-12):
            bad.append((name, k, got["W"][k], want.get(k, 0.0)))
    nb = sum(b.values())
    if not close(sum(got["W"][k] * got["hb"][k] for k in range(K)), nb, 1e-12):
        bad.append((name, "the weights do not add up to the parses"))
check(not bad, f"kmixHist and kmixW against the reference: {len(W_CASES)} pairs of mixes, weights adding up to the re-read side's parses"
      + (f" (first: {bad[0]})" if bad else ""))
check(out["w"]["past the last slot"]["ha"][K - 1] == 4 and out["w"]["past the last slot"]["hb"][K - 1] == 5,
      "a key level past the last slot counts in the last slot")
W = out["w"]["a higher mix"]["W"]
check(close(W[20], .4) and close(W[21], 1) and close(W[22], 2.5),
      "a higher reference mix: +20 counts 0.4, +21 counts 1, +22 counts 2.5 (reference share / own share)")
W = out["w"]["a level only the re-read side has"]["W"]
check(W[19] == 0 and close(W[20], 2.5) and close(W[21], 2.5), "a level only the re-read side has counts 0, and the rest still add up")
W = out["w"]["a gap half way"]["W"]
check(close(W[20], (5 / 10) / (6 / 10)) and close(W[22], (5 / 10) / (4 / 10)) and W[21] == 0,
      "a level the re-read side lacks half way between two it has: each takes half of its share (+21 to +20 and +22)")
W = out["w"]["a gap nearer the lower level"]["W"]
check(close(W[20], (2 / 10 + 6 / 10 * 2 / 3) / (5 / 10)) and close(W[23], (2 / 10 + 6 / 10 / 3) / (5 / 10)),
      "a level nearer the lower of the two: two thirds of its share go down, a third up (+21 between +20 and +23)")
bad = []
for name in ("a gap half way", "a gap nearer the lower level", "a gap of two levels", "a higher mix", "a level only the re-read side has", "two levels borrow one") + tuple(f"random ladder {t}" for t in range(12)):
    a, b = W_CASES[name]
    inside = all(min(b) <= k <= max(b) for k in a)
    w = ref_weights(keys_of(a), keys_of(b))
    got = out["w"][name]["W"]
    if got is None:
        continue
    read_at = sum(k * n * got[k] for k, n in b.items()) / sum(n * got[k] for k, n in b.items())
    if inside and not close(read_at, ref_mean_key(keys_of(a)), 1e-12):
        bad.append((name, read_at, ref_mean_key(keys_of(a))))
    if not inside and close(read_at, ref_mean_key(keys_of(a)), 1e-12) and name.startswith("a "):
        bad.append((name, "expected a gap to be left"))
check(not bad, "whenever every reference level sits inside the re-read side's ladder, that side is read at exactly the reference's average key"
      + (f" ({bad[:2]})" if bad else ""))
W = out["w"]["the top level is missing"]["W"]
check(close(W[22], (7 / 10) / (3 / 10)) and close(W[21], (3 / 10) / (5 / 10)) and W[20] == 0,
      "a missing top level hands its share to the nearest lower one; a level only the re-read side has counts 0")
W = out["w"]["the bottom level is missing"]["W"]
check(close(W[20], (7 / 10) / (6 / 10)) and close(W[21], (3 / 10) / (4 / 10)), "a missing bottom level hands its share to the nearest higher one")
W = out["w"]["no level in common"]["W"]
check(close(W[10], (1 / 4) / (3 / 5)) and close(W[30], (3 / 4) / (2 / 5)), "no level in common, the reference nearer one of two: by closeness (+25: three quarters on +30, a quarter on +10)")
W = out["w"]["no level in common, between two"]["W"]
check(close(W[18], (1 / 2) / (3 / 5)) and close(W[22], (1 / 2) / (2 / 5)), "no level in common, the reference between the two: half to each (+20 on +18 and +22)")
W = out["w"]["two levels borrow one"]["W"]
check(close(W[22], (6 / 10) / (5 / 10)) and close(W[20], (4 / 10) / (5 / 10)), "several levels past the top of the ladder all go to its last level")

# ---------------------------------------------------------------- 3 + 4. kmixRead
rd = out["read"]
wref = ref_weights([k for k, _ in ROWS_A], [k for k, _ in ROWS_B])
pairs = [(v, wref[k]) for k, v in ROWS_B]
check(rd["n"] == len(ROWS_B) and close(rd["avg"], sum(v * w for v, w in pairs) / sum(w for _, w in pairs)),
      f"kmixRead: the weighted mean over {len(ROWS_B)} rows, every row counted")
bad = [f for f, got in zip(F, rd["q"]) if not close(got, ref_wq(pairs, f))]
check(not bad, "kmixRead: its percentiles are the reference's, equal values in the order the rows came" + (f" (differs at {bad})" if bad else ""))
mean_a = sum(v for _, v in ROWS_A) / len(ROWS_A)
plain_b = sum(v for _, v in ROWS_B) / len(ROWS_B)
check(close(rd["avg"], mean_a) and close(rd["plainAvg"], mean_a) and abs(plain_b - mean_a) > 1000,
      f"a side made of the reference side's own parses at another mix reads the reference side's mean ({mean_a:,.0f}; unweighted it reads {plain_b:,.0f})")
sa = sorted(v for _, v in ROWS_A)
check(all(close(q, ref_qp(sa, f)) for f, q in zip(F, rd["plainQ"])), "kmixRead with every row counting 1 is the plain percentile")
check(rd["some"] == sum(1 for k, _ in ROWS_B if k == 20) and rd["none"] == 0 and rd["noneQ"] is None and rd["noneAvg"] is None,
      "kmixRead: a row counting 0 is not there (n counts the rest; none at all has no figure)")
ws = [w for _, w in pairs]
check(close(rd["neff"], sum(ws) ** 2 / sum(w * w for w in ws)) and rd["neff"] < len(ROWS_B) - 1 and close(rd["plainNeff"], len(ROWS_A))
      and close(rd["someNeff"], rd["some"]) and rd["noneNeff"] == 0 and close(rd["heavy"], 100 ** 2 / (97 ** 2 + 3)),
      f"kmixRead: what the read is worth in equally counted parses: all of them when they count alike ({len(ROWS_A)}), fewer when they do not "
      f"({rd['neff']:.1f} of {len(ROWS_B)}), barely more than one when one parse carries 97% ({rd['heavy']:.2f} of 4)")

# ---------------------------------------------------------------- 5. kmixStd
std = out["std"]
check(std["same"] and not std["aTouched"], "kmixStd returns period B itself and never touches period A")
p, pB = STATE["pctl"] / 100, STATE["pctlB"] / 100
adj = lambda i: R["dps"][i] * R["pm"][i] * R["dnm"][i]             # noqa: E731
logv = lambda i: R["dps"][i] * R["pm"][i]                          # noqa: E731
KEEP = ["n", "ix", "mkey", "mil", "ravg", "rmed", "qdA", "qdB", "chars", "runs", "nin", "nout", "arating", "dshare", "dtop"]
READ = ["avg", "med", "q30", "q85", "qb", "adeaths", "deathless", "akey", "lavg", "lmed", "din", "dout"]
for name in ("same mix", "only in B"):
    check(std["B"][name] == GB[name], f"kmixStd, {name}: the spec is left exactly as the period holds it")
REREAD = ("shifted", "plain, shifted", "B lacks a level", "split, a dungeon left with no weight", "past the last slot", "an extreme mix",
          "one parse on the reference side", "a rounding tie", "a hair short of A's key")
for name in REREAD:
    got, src, ix = std["B"][name], GB[name], GB[name]["ix"]
    w = ref_weights([R["key"][i] for i in GA[name]["ix"]], [R["key"][i] for i in ix])
    wt = lambda i: w[min(R["key"][i], K - 1)]                      # noqa: E731
    sw = sum(wt(i) for i in ix)
    want = {"avg": sum(adj(i) * wt(i) for i in ix) / sw,
            "med": ref_wq([(adj(i), wt(i)) for i in ix], p), "q30": ref_wq([(adj(i), wt(i)) for i in ix], .30),
            "q85": ref_wq([(adj(i), wt(i)) for i in ix], .85), "qb": ref_wq([(adj(i), wt(i)) for i in ix], pB),
            "adeaths": sum(R["deaths"][i] * wt(i) for i in ix) / sw,
            "deathless": 100 * sum(wt(i) for i in ix if R["deaths"][i] == 0) / sw,
            "akey": sum(R["key"][i] * wt(i) for i in ix) / sw,
            "lavg": None, "lmed": None, "din": None, "dout": None}
    if src["lavg"] is not None:
        want["lavg"] = sum(logv(i) * wt(i) for i in ix) / sw
        want["lmed"] = ref_wq([(logv(i), wt(i)) for i in ix], p)
    if src["din"] is not None:
        want["din"] = ref_wq([(adj(i), wt(i)) for i in ix if R["dun"][i] == src["dtop"]], p)
        want["dout"] = ref_wq([(adj(i), wt(i)) for i in ix if R["dun"][i] != src["dtop"]], p)
    bad = [(f, got[f], want[f]) for f in READ if not close(got[f], want[f])]
    check(not bad, f"kmixStd, {name}: {sum(1 for f in READ if want[f] is not None)} figures re-read at period A's mix"
          + (f" (first: {bad[0]})" if bad else ""))
    kept = [f for f in KEEP if got[f] != src[f]]
    check(not kept, f"kmixStd, {name}: the counts, the median key, the ratings and the recorded pair stay the period's own"
          + (f" (moved: {kept})" if kept else ""))
    plain_d = sum(R["deaths"][i] for i in ix) / len(ix)
    if name == "shifted":
        check(abs(want["adeaths"] - plain_d) > 1e-6 and abs(want["med"] - ref_qp(sorted(adj(i) for i in ix), p)) > 1,
              "kmixStd, shifted: the re-read differs from the plain read (the case can tell them apart)")
        check(abs(want["lavg"] - want["avg"]) > 1 and abs(want["din"] - want["dout"]) > 1 and abs(want["qb"] - want["med"]) > 1,
              "kmixStd, shifted: the logged pair, the split and the second lens are distinct figures in this case")
ka = lambda name: ref_mean_key([R["key"][i] for i in GA[name]["ix"]])      # noqa: E731
check(close(std["B"]["shifted"]["akey"], ka("shifted")) and close(std["B"]["B lacks a level"]["akey"], ka("B lacks a level"))
      and abs(ka("shifted") - ref_mean_key([R["key"][i] for i in GB["shifted"]["ix"]])) > .3,
      "kmixStd: period B's average key becomes the key it is read at, which is period A's when A's levels sit inside B's ladder")
tie = std["B"]["a rounding tie"]["akey"]
check(GA["a rounding tie"]["akey"] == 20.75 and tie == 20.75,
      f"kmixStd: a key that is period A's own is A's number to the last bit, so the two never print 0.1 apart ({tie!r} beside 20.75)")
hair = std["B"]["a hair short of A's key"]["akey"]
check(close(hair, 20.02) and close(GA["a hair short of A's key"]["akey"], 20.03),
      f"kmixStd: a key a hundredth short of period A's stays short: only float residue is taken off ({hair!r} beside 20.03)")
g = std["B"]["split, a dungeon left with no weight"]
check(g["dout"] is None and g["din"] is not None,
      "kmixStd: a side of the split whose every parse counts 0 has no figure (null, so the split line is not drawn), not a number")
check(std["B"]["plain, shifted"]["lavg"] is None and std["B"]["plain, shifted"]["din"] is None,
      "kmixStd: a spec with no logged pair and no split gains neither")

wx = ref_weights([R["key"][i] for i in GA["an extreme mix"]["ix"]], [R["key"][i] for i in GB["an extreme mix"]["ix"]])
check(close(wx[23], 40) and close(wx[20], 1 / 40) and close(ref_weights([45], [39, 39, 20])[39], 1.5),
      "the cases reach a weight of 40 and of 1/40 (no cap can hide) and keys past the last slot (+45 counts in slot 39)")

# ---------------------------------------------------------------- 6. kmixPrev
bad = []
for name, rows in out["prev"].items():
    a, b = GA[name]["ix"], GB[name]["ix"]
    w = ref_weights([R["key"][i] for i in a], [R["key"][i] for i in b])
    for f, got in zip(F, rows):
        if w is None:
            want, ne = ref_qp(sorted(adj(i) for i in b), f), len(b)
        else:
            want = ref_wq([(adj(i), w[min(R["key"][i], K - 1)]) for i in b], f)
            ws = [w[min(R["key"][i], K - 1)] for i in b if w[min(R["key"][i], K - 1)] > 0]
            ne = sum(ws) ** 2 / sum(x * x for x in ws)
        if not close(got["med"], want) or not close(got["neff"], ne):
            bad.append((name, f, got, want, ne))
check(not bad and len(out["prev"]) == len(SPECS) - 2, f"kmixPrev (Pulse's read of last reset): {len(out['prev'])} specs x {len(F)} percentiles, the figure and what the parses count as"
      + (f" (first: {bad[0]})" if bad else ""))
pe = out["prev"]["an extreme mix"][4]
check(close(out["prev"]["same mix"][4]["neff"], len(GB["same mix"]["ix"])) and pe["neff"] < 2 and len(GB["an extreme mix"]["ix"]) == 41,
      f"kmixPrev: equal mixes count every parse; 41 parses of which one carries 40/41 of the weight count as {pe['neff']:.2f}")
check(out["prevEmpty"]["neff"] == len(GB["shifted"]["ix"]) and close(out["prevEmpty"]["med"], ref_qp(sorted(adj(i) for i in GB["shifted"]["ix"]), .5)),
      "kmixPrev: nothing this reset to take a mix from: last reset is read plain")

# ---------------------------------------------------------------- 7. pulseThinTitle
bad = [(c, got) for c, got in zip(THIN, out["thin"]) if got != c[2]]
check(not bad, f"Pulse's thin hover: {len(THIN)} cases: the parses of last reset; what they count as when that is fewer, rounded down; "
      "25 parses or more are thin by what they count as and are not called 'only'" + (f" (first: {bad[0]})" if bad else ""))

print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
