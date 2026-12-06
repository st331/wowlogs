#!/usr/bin/env python3
"""The Gear tab's split by item level: the page's own functions, cut out of site/index.html and run under node.

Owner, 2026-12-06: "for the items like weapons, break out 334 vs 341 vs 344 versions into separate
weapons/trinkets/armor etc. cluster 344s with other 344s, 341s with 341s, etc."

The builder ships each equipped item's level beside its vocabulary index (cols.il, an index into lv;
test_builds_sidecar.py holds that half). This holds the page's half:

  1. the decoder: the level columns are an EXTRA. Present and whole they are read; absent, short, of the wrong
     count or malformed they are ignored and the document is taken as it always was, never refused
  2. csVarCounts / csVarWinner: a variant is a listed item at one level; value 0 never wins a tile; a tie goes to
     the higher level, then the lower key
  3. csLevelGroups: a fold-out's rows clustered by level, the higher level first, rows without one last, the
     order inside a cluster untouched
  4. csPoolModel by level (rings and trinkets pooled over their two sockets): the same item at the same level in
     both sockets is one wearer, at two levels it is two variants; the floor is the ITEM's wearers; a level's
     rows are a row set; and without the flag the model is what it was

Needs node; without it the status is 3 (SKIP), never 0.
"""
import base64
import json
import pathlib
import random
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "site" / "index.html").read_text()
node_bin = shutil.which("node")
if not node_bin:
    print("SKIP: node is not installed, so the page's functions were NOT run")
    sys.exit(3)
fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def extract_js(name):
    start = PAGE.index("function " + name + "(")
    depth, i = 0, PAGE.index("{", start)
    while True:
        depth += PAGE[i] == "{"
        depth -= PAGE[i] == "}"
        i += 1
        if depth == 0:
            return PAGE[start:i]


def const_line(name):
    m = re.search(r"^const " + re.escape(name) + r"=.*$", PAGE, re.M)
    assert m, name
    return m.group(0)


def run(js, inp):
    r = subprocess.run([node_bin, "-e", js], input=json.dumps(inp), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


b64 = lambda xs: base64.b64encode(bytes(xs)).decode()     # noqa: E731

# --- 1. the decoder ---------------------------------------------------------------------------------------
N = 6
base = {"v": 1, "n": N, "enc": "dense", "slots": [0, 15], "eslots": [],
        "cols": {"fl": b64([1] * N), "it": [b64([1, 1, 2, 0, 1, 2]), b64([1, 2, 2, 1, 0, 0])], "bld": b64([0] * N),
                 "il": [b64([1, 2, 2, 0, 0, 1]), b64([2, 2, 1, 2, 0, 0])]},
        "lv": [341, 344], "specs": {}}
js = ("const A=process.argv; const inp=JSON.parse(require('fs').readFileSync(0,'utf8')); const out=[];\n"
      + extract_js("decodeBuildsSidecar") + "\n"
      "for(const [n,doc] of inp){ globalThis.N=n; const C=decodeBuildsSidecar(doc);\n"
      " out.push(C?{ok:true,it:C.it.map(a=>[...a].slice(0,n)),il:C.il?C.il.map(a=>[...a]):null,lv:C.lv,map:[...C.map]}:{ok:false}); }\n"
      "console.log(JSON.stringify(out));").replace("const N=", "var N=")
js = "var N=0; const console2=console;\n" + js


def variant(**kw):
    d = json.loads(json.dumps(base))
    for k, v in kw.items():
        if k == "il":
            if v is None:
                d["cols"].pop("il", None)
            else:
                d["cols"]["il"] = v
        elif v is None:
            d.pop(k, None)
        else:
            d[k] = v
    return d


cases = [("whole", base, True),
         ("no level columns", variant(il=None, lv=None), False),
         ("levels without their list", variant(lv=None), False),
         ("a list without columns", variant(il=None), False),
         ("one column too few", variant(il=[b64([1] * N)]), False),
         ("a short column", variant(il=[b64([1] * N), b64([1] * (N - 1))]), False),
         ("a column that is no text", variant(il=[b64([1] * N), 5]), False),
         ("a column that is not base64", variant(il=[b64([1] * N), "@@@@"]), False),
         ("an empty list of levels", variant(lv=[]), False),
         ("a level that is no whole number", variant(lv=[341, 344.5]), False),
         ("a level of zero", variant(lv=[0, 344]), False),
         ("levels as text", variant(lv=["341", "344"]), False),
         ("256 levels", variant(lv=list(range(1, 257))), False),
         ("a level listed twice", variant(lv=[341, 341]), False),
         ("levels out of order", variant(lv=[344, 341]), False),
         ("a row that points past the list", variant(il=[b64([1, 2, 2, 0, 0, 1]), b64([2, 2, 1, 3, 0, 0])]), False),
         ("a row that points far past the list", variant(il=[b64([1, 2, 200, 0, 0, 1]), b64([2, 2, 1, 2, 0, 0])]), False)]
got = run(js, [[N, c[1]] for c in cases])
for (label, doc, has), g in zip(cases, got):
    want_it = [[1, 1, 2, 0, 1, 2], [1, 2, 2, 1, 0, 0]]
    if has:
        check(g["ok"] and g["il"] == [[1, 2, 2, 0, 0, 1], [2, 2, 1, 2, 0, 0]] and g["lv"] == [341, 344] and g["it"] == want_it,
              f"decoder, {label}: the level columns and their list are read beside the items")
    else:
        check(g["ok"] and g["il"] is None and g["lv"] is None and g["it"] == want_it,
              f"decoder, {label}: the levels are ignored and the document is taken as it always was")
sparse = {"v": 1, "n": 6, "enc": "sparse", "slots": [0, 15], "eslots": [], "idx": base64.b64encode(bytes([4, 0, 0, 0, 1, 0, 0, 0])).decode(),
          "cols": {"fl": b64([1, 1]), "it": [b64([2, 1]), b64([1, 1])], "bld": b64([0, 0]), "il": [b64([2, 1]), b64([1, 2])]},
          "lv": [341, 344], "specs": {}}
g = run(js, [[6, sparse]])[0]
check(g["ok"] and g["il"] == [[2, 1], [1, 2]] and g["map"] == [-1, 1, -1, -1, 0, -1], "decoder, sparse: the level columns are as long as the covered rows and read through the same row map")

# --- 2. variants and the tile's winner --------------------------------------------------------------------
helpers = ("const CS_ENTRY_MIN=3;\n" + extract_js("csSlotEntries") + "\n" + extract_js("csVarCounts") + "\n" + extract_js("csVarWinner")
           + "\n" + extract_js("csLevelGroups") + "\n")
rnd = random.Random(3)
it = [rnd.choice([0, 1, 1, 1, 2, 2, 3, 9]) for _ in range(400)]
ilc = [rnd.choice([0, 1, 2, 2, 3]) for _ in range(400)]
idx = sorted(rnd.sample(range(400), 180))
LV = [334, 341, 344]
V = [{"id": 11}, {"id": 22}, {"id": 33}]           # value 9 resolves to no entry
js2 = (helpers + "const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
       "const lvOf=l=>(l>0&&inp.lv[l-1])||null;\n"
       "const cnt=csVarCounts(inp.idx,i=>inp.it[i],i=>inp.il[i]);\n"
       "const tie=new Map([[1*256+1,5],[1*256+3,5],[2*256+3,5],[0,50],[9*256+3,60]]);\n"
       "const tie2=new Map([[2*256+2,4],[1*256+2,4]]);\n"
       "console.log(JSON.stringify({cnt:[...cnt.entries()],w:csVarWinner(cnt,inp.V,lvOf),tie:csVarWinner(tie,inp.V,lvOf),tie2:csVarWinner(tie2,inp.V,lvOf),"
       "none:csVarWinner(new Map([[0,9],[9*256+1,4]]),inp.V,lvOf),empty:csVarWinner(new Map(),inp.V,lvOf),"
       "nolv:csVarWinner(new Map([[2*256+0,7],[1*256+1,3]]),inp.V,lvOf),"
       "split:new Map([[1*256+2,2],[1*256+1,2],[2*256+3,2]]),"
       "ent:csSlotEntries(new Map([[0,40],[1,4],[2,2],[3,3],[9,50]]),inp.V),"
       "only:csVarWinner(new Map([[1*256+2,2],[1*256+1,2],[2*256+3,2]]),inp.V,lvOf,new Set([1])),"
       "all:csVarWinner(new Map([[1*256+2,2],[1*256+1,2],[2*256+3,2]]),inp.V,lvOf),"
       "onlyNone:csVarWinner(new Map([[2*256+3,2]]),inp.V,lvOf,new Set([1]))}));")
g = run(js2, {"idx": idx, "it": it, "il": ilc, "lv": LV, "V": V})
ref = {}
for i in idx:
    k = it[i] * 256 + ilc[i] if it[i] > 0 else 0
    ref[k] = ref.get(k, 0) + 1
check(dict((int(k), c) for k, c in g["cnt"]) == ref and sum(ref.values()) == len(idx),
      "variants: one count per (item, level) over the rows given; value 0 is one key whatever its level; the counts add up to the rows")
elig = [(c, (LV[(k & 255) - 1] if k & 255 else 0), -k, k) for k, c in ref.items() if k > 0 and (k >> 8) <= 3]
best = max(elig)
check(g["w"] == {"k": best[3], "v": best[3] >> 8, "n": best[0], "lv": (LV[(best[3] & 255) - 1] if best[3] & 255 else None)},
      f"winner: the most-worn variant of a listed item ({g['w']})")
check(g["tie"] == {"k": 1 * 256 + 3, "v": 1, "n": 5, "lv": 344},
      "winner: on a tie the higher level, then the lower key; neither value 0 nor an item the vocabulary cannot name competes, however many wear it")
check(g["tie2"] == {"k": 1 * 256 + 2, "v": 1, "n": 4, "lv": 341}, "winner: a tie at one level goes to the lower key, whatever order the counts came in")
check(g["none"] == {"k": 0, "v": 0, "n": 0, "lv": None} and g["empty"] == {"k": 0, "v": 0, "n": 0, "lv": None},
      "winner: with no listed item there is none, and n is 0")
check(g["nolv"] == {"k": 2 * 256, "v": 2, "n": 7, "lv": None}, "winner: an item whose level was not given can win, with no level")
check(g["ent"] == [{"v": 1, "c": 4}, {"v": 3, "c": 3}],
      "listing: the items the vocabulary names with three wearers or more, most worn first; value 0 and a value it cannot name are not items")
# item 1 is worn by four, two at 341 and two at 334; item 2 by two, both at 344: on the count alone the tie goes to the higher
# level, an item under the floor, which the slot's own fold-out does not list
check(g["all"] == {"k": 2 * 256 + 3, "v": 2, "n": 2, "lv": 344} and g["only"] == {"k": 1 * 256 + 2, "v": 1, "n": 2, "lv": 341},
      "winner: elected among the items the fold-out lists, an item under the floor cannot take the tile on a tie")
check(g["onlyNone"] == {"k": 0, "v": 0, "n": 0, "lv": None}, "winner: with none of the listed items worn there is none")

# --- 3. clusters -------------------------------------------------------------------------------------------
rows = [{"id": "a", "lv": 341}, {"id": "b", "lv": 344}, {"id": "c", "lv": None}, {"id": "d", "lv": 341}, {"id": "e", "lv": 334},
        {"id": "f", "lv": 344}, {"id": "g"}, {"id": "h", "lv": 341}]
js3 = helpers + ("const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
                 "const P=x=>[x.lv,x.rows.map(r=>r.id)];\n"
                 "console.log(JSON.stringify({g:csLevelGroups(inp).map(P),e:csLevelGroups([]),"
                 "up:csLevelGroups(inp,null,1).map(P),"
                 "more:csLevelGroups(inp,new Map([[337,2],[344,9],[null,1],[321,1]]).keys(),-1).map(P),"
                 "moreUp:csLevelGroups([],[341,null,344],1).map(P)}));")
g = run(js3, rows)
check(g["g"] == [[344, ["b", "f"]], [341, ["a", "d", "h"]], [334, ["e"]], [None, ["c", "g"]]] and g["e"] == [],
      "clusters: the higher level first, rows without a level last, the order inside a cluster as given")
check(g["up"] == [[334, ["e"]], [341, ["a", "d", "h"]], [344, ["b", "f"]], [None, ["c", "g"]]],
      "clusters: sorted ascending the lower level comes first, and rows without a level are still last")
check(g["more"] == [[344, ["b", "f"]], [341, ["a", "d", "h"]], [337, []], [334, ["e"]], [321, []], [None, ["c", "g"]]]
      and g["moreUp"] == [[341, []], [344, []], [None, []]],
      "clusters: a level that is worn but has no listed row gets a cluster of its own, with no rows")

# --- 4. the pooled model by level --------------------------------------------------------------------------
pool_js = ("const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));\n"
           "const BUILDSC={slots:inp.slots,map:inp.map,it:inp.it.map(a=>Uint8Array.from(a)),il:inp.il.map(a=>Uint8Array.from(a)),lv:inp.lv};\n"
           "const CS_ENTRY_MIN=3;\n" + const_line("bldItV") + "\n" + const_line("bldIlV") + "\n" + const_line("bldLvOf") + "\n"
           + extract_js("csPoolModel") + "\n"
           "const d={gearIdx:inp.idx,vocab:{items:inp.vocab}};\n"
           "const pack=M=>({ent:M.ent.map(x=>[x.k,x.c,x.lv===undefined?'-':x.lv,x.ik||null,x.e&&x.e.id]),all:M.all.map(x=>[x.k,x.c]),"
           "rowKeys:M.rowKeys,rowRaw:M.rowRaw,n:M.n,ok:M.ok,lvT:M.lvT?[...M.lvT.entries()]:null});\n"
           "console.log(JSON.stringify({by:pack(csPoolModel(d,12,13,true)),plain:pack(csPoolModel(d,12,13)),plain2:pack(csPoolModel(d,12,13,false))}));")
Va = [{"id": 100, "ilvl": 341}, {"id": 200, "ilvl": 341}, {"id": 300, "emb": "X", "ilvl": 334}]
Vb = [{"id": 200, "ilvl": 341}, {"id": 100, "ilvl": 344}, {"id": 400, "ilvl": 341}, {"ilvl": 1}]      # the last has no id: it never merges
#        row: (value in socket A, level index A, value in socket B, level index B)
R = [(1, 2, 1, 2),      # 100@341 + 200@341
     (1, 2, 2, 2),      # 100@341 in both sockets: one wearer of one variant
     (1, 2, 2, 3),      # 100@341 + 100@344: two variants of one item
     (1, 3, 1, 2),      # 100@344 + 200@341
     (2, 2, 3, 2),      # 200@341 + 400@341
     (2, 2, 3, 3),      # 200@341 + 400@344
     (3, 1, 0, 2),      # 300X@334 + an unlisted piece at 341
     (0, 0, 0, 0),      # nothing in either socket
     (1, 0, 4, 2),      # 100 with no level given + an entry with no id
     (9, 3, 1, 3)]      # a value the vocabulary cannot name + 200@344
# The rows are read THROUGH the row map, as the page reads a sparse file: the columns hold the rows in another order than
# the payload has them, and one payload row in the window is not covered at all (it wears nothing, at no level).
perm = [7, 2, 9, 0, 5, 3, 8, 1, 6, 4]            # payload row i is column row perm[i]
col = lambda j: [R[perm.index(c)][j] for c in range(len(R))]      # noqa: E731
inp = {"slots": [12, 13], "map": perm + [-1], "it": [col(0), col(2)],
       "il": [col(1), col(3)], "lv": [334, 341, 344], "idx": list(range(len(R) + 1)), "vocab": [Va, Vb]}
g = run(pool_js, inp)
by = g["by"]
cnt = {k: c for k, c in by["all"]}
check(cnt == {"100||2": 3, "200||2": 4, "100||3": 2, "400||2": 1, "400||3": 1, "300|X|1": 1, "100||0": 1, "200||3": 1},
      f"pool by level: one count per (item, level); the same item at the same level in both sockets is one wearer, at two levels two variants ({cnt})")
ent = by["ent"]
check([e[0] for e in ent] == ["200||2", "100||2", "100||3", "200||3", "100||0"],
      f"pool by level: listed when the ITEM has three wearers (so 200 at 344 with one wearer is listed, 400 and 300 with two and one are not), "
      f"ordered by count, then the higher level ({[e[0] for e in ent]})")
check(all(e[3] == e[0].rsplit("|", 1)[0] for e in ent) and [e[2] for e in ent] == [341, 341, 344, 344, None],
      "pool by level: each variant carries its item's key and its level; a level that was not given is none")
lvt = {(None if k is None else k): v for k, v in by["lvT"]}
check(lvt == {341: 8, 344: 4, 334: 1, None: 1},
      f"pool by level: a level's rows are the rows wearing any piece at it in either socket, listed or not, each row once ({lvt})")
check(by["rowKeys"][1] == ["100||2"] and by["rowKeys"][2] == ["100||2", "100||3"] and by["rowRaw"] == [False] * 6 + [True, True, True, True, True]
      and by["rowKeys"][10] == [] and by["n"] == len(R) + 1 and by["ok"] is True,
      "pool by level: a row's keys are its variants, read through the row map; a row with an unlisted or empty socket, or one the file does not cover, is marked as before")
plain = g["plain"]
check(plain == g["plain2"] and plain["lvT"] is None and {k: c for k, c in plain["all"]} == {"100|": 5, "200|": 5, "400|": 2, "300|X": 1}
      and [e[0] for e in plain["ent"]] == ["100|", "200|"] and all(e[2] == "-" and e[3] is None for e in plain["ent"])
      and plain["rowKeys"][2] == ["100|"],
      "pool without the flag: the model is the item's, as it was: keys without a level, the floor on the entry's own count, no level totals")

print(f"\n{'ALL OK' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
