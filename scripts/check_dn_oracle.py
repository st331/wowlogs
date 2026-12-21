#!/usr/bin/env python3
"""The figures the page PRINTS, checked against the payload: step 2 of 2 (see check_dn_oracle.js).

  python3 scripts/check_dn_oracle.py <data.json.gz | data.json> <dump.json>

Recomputes, from the payload and the rule alone, everything the page computed for every spec in every view
the browser step walked: par per role x key level x dungeon (median of the rows the window keeps, counted
only with 30+ parses and a 95% bracket within +-4%), the factors (mean par of the dungeons in view / own
dungeon's par, nearest full level, a tie goes down, a role with no full level as logged), then the adjusted
and the logged average and percentiles, average key, dungeon mix, the flag (largest share, as printed, at
least 2.5x an even split, never under 35% nor over 80%), the there / elsewhere split and,
in the Archon replica, the key floor, the kept share and the every-dungeon pool. In a time comparison period B
is recomputed at period A's key mix (weights by key level, a missing level handing its share to the levels on
either side by closeness, or to the last level past the end of the ladder; weighted mean, weighted
percentile), with deaths, the deathless share and the key it is read at, and so is the Pulse board: this
reset, last reset at this reset's key mix, the change, what last reset's parses count as and the thin mark
decided on it, both ranks and the word. No page code is used.
Exits 1 on any mismatch. A dump written on another source than live (CHECK_SRC in step 1) lists the views step 1
skipped there for want of what they read (a second reset, a second region, key +22, item levels, the Archon replica):
each is printed and counted on the last line, never checked as if it held nothing. On such a source a time compare
whose payload leaves no B spec to re-read at A's key mix is printed and counted the same way (on live it fails).
"""
import collections, gzip, json, math, sys
if len(sys.argv) != 3: sys.exit("usage: python3 scripts/check_dn_oracle.py <data.json.gz | data.json> <dump.json>")
_raw = open(sys.argv[1], "rb").read()      # the site serves the payload gzipped above 8 MB and plain below
D = json.loads(gzip.decompress(_raw) if _raw[:2] == b"\x1f\x8b" else _raw); R = D["rows"]; N = len(R["dps"])
X = json.load(open(sys.argv[2]))
if X["n"] != N or X["built"] != D.get("built"):
    sys.exit(f'the dump was written from another payload (dump: {X["n"]} rows built {X["built"]}; file: {N} rows built {D.get("built")})')
ND, NR, K = len(D["dungeons"]), len(D["roles"]), 40
dps, key, dun, role, cls, spec, hero, day, reg = (R[k] for k in ("dps", "key", "dun", "role", "cls", "spec", "hero", "day", "reg"))
deaths = R["deaths"]
outw = set(X["outw"]); E = X["elite"]
def med(a):
    n = len(a); return a[(n - 1) // 2] if n % 2 else (a[n // 2 - 1] + a[n // 2]) / 2
def qp(a, f):
    x = (len(a) - 1) * f; i = math.floor(x)
    return a[i] + (x - i) * (a[i + 1] - a[i]) if i + 1 < len(a) else a[i]
def wqp(pairs, f):
    """The f-quantile of (value, weight) pairs: sorted by value (equal values in the order given), each at the
    middle of its own weight on the cumulative scale, the first at 0 and the last at 1, linear in between."""
    pts = sorted((x for x in pairs if x[1] > 0), key=lambda x: x[0])
    if not pts: return None
    W = sum(w for _, w in pts); x = f * (W - pts[0][1] / 2 - pts[-1][1] / 2)
    pp, pv, cum = 0.0, pts[0][0], pts[0][1]
    for v, w in pts[1:]:
        pos = cum + w / 2 - pts[0][1] / 2
        if x < pos: return pv + (x - pp) / (pos - pp) * (v - pv)
        pp, pv, cum = pos, v, cum + w
    return pts[-1][0]
def kmix_weights(rows_a, rows_b):
    """Weight of one B parse per key level: A's share of the spec's parses there / B's own share. A level B has no
    parse at hands its A share to the levels B has on either side, in proportion to how near each is (the share
    keeps its average key); past the end of B's ladder, to B's last level. None: the two mixes already agree."""
    ha = collections.Counter(min(key[i], K - 1) for i in rows_a); hb = collections.Counter(min(key[i], K - 1) for i in rows_b)
    na, nb = len(rows_a), len(rows_b)
    if not na or not nb: return None
    t = collections.defaultdict(float)
    for k, n in ha.items():
        below, above = [j for j in hb if j < k], [j for j in hb if j > k]
        if k in hb: t[k] += n
        elif not below: t[min(above)] += n
        elif not above: t[max(below)] += n
        else:
            lo, hi = max(below), min(above)
            t[lo] += n * (hi - k) / (hi - lo); t[hi] += n * (k - lo) / (hi - lo)
    w = {k: (t[k] / na) / (hb[k] / nb) for k in hb}
    return None if all(abs(x - 1) <= 1e-9 for x in w.values()) else w
def kmix_neff(ws):
    """How many equally counted parses a weighted read is worth."""
    ws = [w for w in ws if w > 0]; return sum(ws) ** 2 / sum(w * w for w in ws) if ws else 0.0
PULSE_THIN = X["pulseThin"]
cells = collections.defaultdict(list)
for i in range(N):
    if i not in outw: cells[(role[i], min(key[i], K - 1), dun[i])].append(dps[i])
par, known = {}, {}
for c, a in cells.items():
    a.sort(); n = len(a); m = med(a); par[c] = m; h = 0.98 * math.sqrt(n)
    known[c] = n >= 30 and m > 0 and m - a[max(0, math.floor(n / 2 - h))] <= 0.04 * m and a[min(n - 1, math.ceil(n / 2 + h))] - m <= 0.04 * m
def factors(S0):
    S = [d for d in S0 if any(known.get((r, k, d)) for r in range(NR) for k in range(K))]
    F = {}; anyr = [False] * NR
    if len(S) < 2: return S, F, anyr
    for r in range(NR):
        full = [k for k in range(K) if all(known.get((r, k, d), False) for d in S)]
        anyr[r] = bool(full)
        if not full: continue
        for k in range(K):
            if not any((r, k, d) in cells for d in S): continue
            use = min(full, key=lambda g: (abs(g - k), g))          # nearest full level; a tie goes down
            bar = sum(par[(r, use, d)] for d in S) / len(S)
            for d in S: F[(r, k, d)] = bar / par[(r, use, d)]
    return S, F, anyr
bad = 0; checked = 0
unexercised = []   # on another source: time compares whose payload left no B spec to re-read (see the COVERAGE line)
def chk(view, who, name, page, exp, tol):
    global bad, checked
    checked += 1
    if page is None and exp is None: return
    if page is None or exp is None or isinstance(page, str) or abs(page - exp) > tol:      # a str is a NaN the page held
        bad += 1; print(f"   MISMATCH [{view}] {who} {name}: page {page} oracle {exp}")
def elite_groups(v):
    """The replica's recipe: the last ELITE_DAYS days, per spec the top ELITE_KEEP of key levels, ELITE_MIN+ kept parses."""
    S = set(v["dungeons"]); roles = {D["roles"].index(r) for r in v["roles"]} or set(range(NR))
    regs = {D["regions"].index(r) for r in v["regs"]} or set(range(len(D["regions"])))
    day_lo = max(day) - (E["days"] - 1)
    el = [i for i in range(N) if day[i] >= day_lo and dun[i] in S and role[i] in roles and reg[i] in regs and i not in outw]
    hist = collections.defaultdict(collections.Counter)
    for i in el: hist[cls[i] * 100 + spec[i]][min(key[i], K - 1)] += 1
    floor = {}
    for g, h in hist.items():
        n = sum(h.values())
        if n < E["min"]: continue
        cum = 0
        for lv in range(K - 1, -1, -1):
            cum += h.get(lv, 0)
            if cum >= E["keep"] * n: floor[g] = lv; break
    kept = collections.defaultdict(list)
    for i in el:
        g = cls[i] * 100 + spec[i]
        if g in floor and key[i] >= floor[g]: kept[g].append(i)
    return {g: r for g, r in kept.items() if len(r) >= E["min"]}, floor, {g: sum(h.values()) for g, h in hist.items()}
for v in X["views"]:
    S, F, anyr = factors(v["dungeons"]); on = len(S) > 1; inS = set(S)
    roles_in_view = [D["roles"].index(r) for r in v["roles"]] or list(range(NR))
    dn_on = on and any(anyr[r] for r in roles_in_view)
    if dn_on != v["dnOn"]: bad += 1; print(f'   MISMATCH [{v["name"]}] adjusting: page {v["dnOn"]} oracle {dn_on}')
    hot_at = min(0.8, max(0.35, 2.5 / len(v["dungeons"]))) if on else None      # an even split counts every dungeon in view
    pct = lambda x: math.floor(100 * x + 0.5)                                      # the share as printed (Math.round)
    p = v["pctl"] / 100
    fa = lambda i: F.get((role[i], min(key[i], K - 1), dun[i]), 1.0)
    # the replica's pool: the adjusted parse once at every dungeon's par; a parse from a left-out dungeon as logged
    spread = lambda rows: sorted(x for i in rows for x in ([dps[i] * fa(i) / F.get((role[i], min(key[i], K - 1), d), 1.0) for d in S]
                                                             if dun[i] in inS else [dps[i]] * len(S)))
    nspec = nhot = nsplit = nstd = 0
    groupsA = collections.defaultdict(list)
    if v.get("kmix"):
        for i in v["sides"]["A"]["rows"]: groupsA[(cls[i] * 100 + spec[i]) if v["merge"] else (cls[i] * 100 + spec[i]) * 200 + hero[i]].append(i)
    for sname, side in v["sides"].items():
        if v["elite"]: groups, floors, pools = elite_groups(v)
        else:
            groups = collections.defaultdict(list)
            for i in side["rows"]:
                groups[(cls[i] * 100 + spec[i]) if v["merge"] else (cls[i] * 100 + spec[i]) * 200 + hero[i]].append(i)
        if len(groups) != len(side["groups"]): bad += 1; print(f'   MISMATCH [{v["name"]}] {sname}: page {len(side["groups"])} specs, oracle {len(groups)}')
        for g in side["groups"]:
            ix = groups.get(g["k"]); who = f'{sname} {g["cls"]} {g["spec"]} {g["hero"] or ""}'.strip(); nspec += 1
            if not ix: bad += 1; print(f'   MISSING [{v["name"]}] {who}'); continue
            adjd = dn_on and anyr[role[ix[0]]]                      # this spec's figures are adjusted at all
            adj = sorted(dps[i] * fa(i) for i in ix); log = sorted(dps[i] for i in ix)
            pool = spread(ix) if v["elite"] and dn_on else adj
            tol = lambda x: max(1.0, 3e-6 * abs(x)) if isinstance(x, (int, float)) else 1.0     # the page keeps its factors in Float32; a str is a NaN, and chk() says so
            chk(v["name"], who, "parses", g["n"], len(ix), 0)
            # Compare: Time reads period B at period A's key mix; a B spec with no A counterpart is never drawn and reads plain
            W = kmix_weights(groupsA.get(g["k"]) or [], ix) if v.get("kmix") and sname == "B" else None
            if W:
                nstd += 1; wt = lambda i: W[min(key[i], K - 1)]; sw = sum(wt(i) for i in ix)
                wavg = lambda val, rows: sum(val(i) * wt(i) for i in rows) / sum(wt(i) for i in rows)
                wq = lambda val, rows, f: wqp([(val(i), wt(i)) for i in rows], f)
                av = lambda i: dps[i] * fa(i)
                e_avg, e_q = wavg(av, ix), (lambda f: wq(av, ix, f))
                e_lavg, e_lmed = wavg(lambda i: dps[i], ix), wq(lambda i: dps[i], ix, p)
                e_dth, e_dl = wavg(lambda i: deaths[i], ix), 100 * sum(wt(i) for i in ix if deaths[i] == 0) / sw
                e_key = wavg(lambda i: key[i], ix)
                assert abs(sw - len(ix)) <= 1e-6 * len(ix), (v["name"], who, sw, len(ix))     # the oracle's own weights: not a page value, not counted
            else:
                e_avg, e_q = sum(adj) / len(adj), (lambda f: qp(pool, f))
                e_lavg, e_lmed = sum(log) / len(log), qp(log, p)
                e_dth, e_dl = sum(deaths[i] for i in ix) / len(ix), 100 * sum(1 for i in ix if deaths[i] == 0) / len(ix)
                e_key = sum(key[i] for i in ix) / len(ix)
            chk(v["name"], who, "average", g["avg"], e_avg, tol(g["avg"]))
            chk(v["name"], who, "lens percentile", g["med"], e_q(p), tol(g["med"]))
            chk(v["name"], who, "p30", g["q30"], e_q(.30), tol(g["q30"]))
            chk(v["name"], who, "p85", g["q85"], e_q(.85), tol(g["q85"]))
            chk(v["name"], who, "second lens", g["qb"], e_q(v["pctlB"] / 100), tol(g["qb"]))
            if "adeaths" in g:
                chk(v["name"], who, "average deaths", g["adeaths"], e_dth, 1e-9); chk(v["name"], who, "deathless share", g["deathless"], e_dl, 1e-9)
            if bool(g["adj"]) != bool(adjd): bad += 1; print(f'   MISMATCH [{v["name"]}] {who} adjusted mark: page {g["adj"]} oracle {adjd}')
            chk(v["name"], who, "logged average", g["lavg"], e_lavg if adjd else None, 1e-6 * e_lavg + 0.01)
            chk(v["name"], who, "logged percentile", g["lmed"], e_lmed if adjd else None, 0.01)
            chk(v["name"], who, "average key", g["akey"], e_key, 1e-9)     # of B under a time compare: the key it is read at
            cnt = collections.Counter(dun[i] for i in ix); top = max(range(ND), key=lambda d: (cnt.get(d, 0), -d))
            chk(v["name"], who, "top dungeon", g["dtop"], top, 0)
            chk(v["name"], who, "top dungeon share", g["dshare"], cnt[top] / len(ix), 1e-12)
            hot = bool(on and pct(cnt[top] / len(ix)) >= pct(hot_at))                 # tested on the printed share
            if hot != g["hot"]: bad += 1; print(f'   MISMATCH [{v["name"]}] {who} flag: page {g["hot"]} oracle {hot}')
            checked += 2; nhot += hot
            ein = eout = None; nin = nout = 0
            if adjd and hot:
                a = [i for i in ix if dun[i] == top]; b = [i for i in ix if dun[i] != top]; nin, nout = len(a), len(b)
                sp = spread if v["elite"] else (lambda rows: sorted(dps[i] * fa(i) for i in rows))
                if W: ein, eout = wq(av, a, p) if a else None, wq(av, b, p) if b else None
                else:
                    if a: ein = qp(sp(a), p)
                    if b: eout = qp(sp(b), p)
                nsplit += 1
            chk(v["name"], who, "there", g["din"], ein, tol(ein or 0)); chk(v["name"], who, "elsewhere", g["dout"], eout, tol(eout or 0))
            chk(v["name"], who, "parses there", g["nin"], nin, 0); chk(v["name"], who, "parses elsewhere", g["nout"], nout, 0)
            if v["elite"]:
                chk(v["name"], who, "key floor", g["floorK"], floors[g["k"]], 0)
                chk(v["name"], who, "spec's parses in the window", g["kpool"], pools[g["k"]], 0)
                chk(v["name"], who, "share kept", g["kshare"], len(ix) / pools[g["k"]], 1e-12)
    if v.get("pulse"):
        # Pulse: this reset's lens percentile, last reset's read at this reset's key mix, the change, both ranks, the word
        P = v["pulse"]; gk = lambda i: (cls[i] * 100 + spec[i]) if v["merge"] else (cls[i] * 100 + spec[i]) * 200 + hero[i]
        now, prev = collections.defaultdict(list), collections.defaultdict(list)
        for i in P["now"]: now[gk(i)].append(i)
        for i in P["prev"]: prev[gk(i)].append(i)
        av = lambda i: dps[i] * fa(i); exp = {}
        for e in P["entries"]:
            a, b = now.get(e["k"], []), prev.get(e["k"], []); pm = None; ne = float(len(b))
            if b:
                W = kmix_weights(a, b)
                pm = wqp([(av(i), W[min(key[i], K - 1)]) for i in b], p) if W else qp(sorted(av(i) for i in b), p)
                if W: ne = kmix_neff([W[min(key[i], K - 1)] for i in b])
            exp[e["k"]] = (qp(sorted(av(i) for i in a), p) if a else None, pm, ne)
        nthin = 0
        rn = {k: j + 1 for j, k in enumerate(sorted(exp, key=lambda k: -exp[k][0]))}
        rp = {k: j + 1 for j, k in enumerate(sorted((k for k in exp if exp[k][1] is not None), key=lambda k: -exp[k][1]))}
        word = lambda d: "New" if d is None else "Steady" if abs(d) < 1 else ("Drifting up" if d > 0 else "Drifting down") if abs(d) < 3 else ("Surging" if d > 0 else "Falling")
        for e in P["entries"]:
            who = f'Pulse {e["cls"]} {e["spec"]} {e["hero"] or ""}'.strip(); d, pm, ne = exp[e["k"]]
            tolp = lambda x: max(1.0, 3e-6 * abs(x or 0))
            delta = 100 * (d - pm) / abs(pm) if pm is not None and abs(pm) > 1e-9 else None
            chk(v["name"], who, "parses this reset", e["nNow"], len(now.get(e["k"], [])), 0); chk(v["name"], who, "parses last reset", e["nPrev"], len(prev.get(e["k"], [])), 0)
            chk(v["name"], who, "this reset", e["dps"], d, tolp(d)); chk(v["name"], who, "last reset at this reset's key mix", e["prevMed"], pm, tolp(pm))
            chk(v["name"], who, "change", e["delta"], delta, 1e-3)
            # the thin mark: on what last reset's figure rests on, the parses as they count at this reset's key mix
            if pm is not None:
                chk(v["name"], who, "what last reset's parses count as", e["nEff"], ne, 1e-6 * max(1.0, ne))
                if abs(ne - PULSE_THIN) > 1e-6 and e["thin"] != (ne < PULSE_THIN): bad += 1; print(f'   MISMATCH [{v["name"]}] {who} thin mark: page {e["thin"]} oracle {ne < PULSE_THIN} ({ne:.2f} of {len(prev.get(e["k"], []))} parses)')
                nthin += e["thin"] and len(prev.get(e["k"], [])) >= PULSE_THIN
            # a rank or a word can only differ where two figures sit within the Float32 tolerance of each other or of a threshold
            near = delta is not None and min(abs(abs(delta) - 1), abs(abs(delta) - 3), abs(delta)) < 2e-3
            if e["verdict"] != word(delta) and not near: bad += 1; print(f'   MISMATCH [{v["name"]}] {who} word: page {e["verdict"]} oracle {word(delta)}')
            chk(v["name"], who, "rank this reset", e["rn"], rn[e["k"]], 0); chk(v["name"], who, "rank last reset", e["rp"], rp.get(e["k"]), 0)
            checked += 1
        print(f'   Pulse: {len(P["entries"])} specs, {sum(1 for e in P["entries"] if e["prevMed"] is not None)} with a last reset, {nthin} marked thin with {PULSE_THIN} parses or more')
    # a time compare that re-reads nothing checks nothing of the rule: only the one-level view may (one level has one mix).
    # On live that is a view gone vacuous, and fails. On another source (a dump that lists its skipped views) the payload
    # can hold too little for it: the test realm's first read has 3 parses this reset and 9 last reset in its first
    # dungeon, one spec on both sides at one key level each, so nothing is re-read. That is printed and counted on the
    # last line, as a skipped view is, never passed in silence and never failed as a mismatch of the page's
    if v.get("kmix") and not nstd and "one key level" not in v["name"]:
        if "skipped" in X: unexercised.append(v["name"]); print(f'   NOT EXERCISED [{v["name"]}] no period B spec was re-read at period A\'s key mix: this payload holds nothing to re-read in this view')
        else: bad += 1; print(f'   COVERAGE [{v["name"]}] no period B spec was re-read at period A\'s key mix: the view no longer exercises the rule on this payload')
    print(f'{v["name"]}: {len(S)} dungeons in the average, adjusting {dn_on}; {nspec} specs, {nhot} flagged, {nsplit} with a split' + (f', {nstd} B specs read at A\'s key mix' if v.get("kmix") else ''))
# a dump written on another source than live names the views step 1 did not walk there, and why (check_dn_oracle.js)
for s in X.get("skipped", []):
    print(f'{s["name"]}: SKIPPED ({s["why"]})')
print(f"ORACLE: {checked} values checked, {bad} mismatches (payload built {D.get('built')}, {N} rows)"
      + (f'; {len(X["skipped"])} views skipped on this source, {len(X["views"])} walked' if "skipped" in X else "")
      + (f'; {len(unexercised)} walked without exercising the key-mix rule ({", ".join(unexercised)})' if unexercised else ""))
sys.exit(1 if bad else 0)
