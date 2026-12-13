#!/usr/bin/env python3
"""gear_baseline_fixture.py <builds.json.gz> <out builds.json.gz>

A copy of a published builds.json.gz with slot baselines the published files do not have, so that
scripts/check_gear_page.js can be run over the rules of the lean reading that the site's data cannot show
(on 2026-12-13 no pooled pair had two different baselines and no drawn slot lacked one):

  every seventh spec   no baseline list at all, and the spec after it a list of nulls: no lean reading
  every other spec     the rings' first socket one known level below the second's and the trinkets' second one
                       below the first's: a pooled pair is counted against the HIGHER of its two baselines
  every second of      no baseline for the head and the chest: a dash, the wearers alone, the row parked last
  those

Serve the result in place of the site's builds.json.gz beside its other files and run the check over it; the
check's "seen on the way" line counts the rows without a baseline and the pooled rows with two baselines it
met. The figures of such a page are not the site's: never quote them.
"""
import gzip
import json
import sys

if len(sys.argv) != 3:
    sys.exit(__doc__)
F = json.load(gzip.open(sys.argv[1]))
slots, lv = F["slots"], F.get("lv") or []
if not lv:
    sys.exit("this file ships no item levels: the lean reading is not counted from levels on it")
at = slots.index


def below(x):
    lower = [v for v in lv if v < x]
    return lower[-1] if lower else x


for q, key in enumerate(sorted(F["specs"])):
    sp = F["specs"][key]
    ib = sp.get("ibase")
    if not isinstance(ib, list):
        continue
    if q % 7 == 3:
        del sp["ibase"]
        continue
    if q % 7 == 4:
        sp["ibase"] = [None] * len(slots)
        continue
    if ib[at(11)] is not None:
        ib[at(10)] = below(ib[at(11)])
    if ib[at(12)] is not None:
        ib[at(13)] = below(ib[at(12)])
    if q % 2 == 0:
        ib[at(0)] = ib[at(4)] = None
with open(sys.argv[2], "wb") as f:
    f.write(gzip.compress(json.dumps(F, separators=(",", ":")).encode(), 6))
# counted from the finished document, not from what the loop meant to do
lists = [sp["ibase"] for sp in F["specs"].values() if isinstance(sp.get("ibase"), list) and any(x is not None for x in sp["ibase"])]
two = sum(1 for ib in lists if any(ib[at(a)] is not None and ib[at(b)] is not None and ib[at(a)] != ib[at(b)] for a, b in ((10, 11), (12, 13))))
bare = sum(1 for ib in lists if ib[at(0)] is None and ib[at(4)] is None)
print(f"{len(F['specs'])} specs: {two} with two baselines on a pooled pair, {bare} with a list and no head and chest baseline, "
      f"{len(F['specs']) - len(lists)} without any baseline")
