#!/usr/bin/env python3
"""The Omnium Folio through the REAL build(): what it writes, beside which payload, and what the page makes of it.

test_folio_sidecar.py calls folio_sidecar() and folio_row() directly; nothing there runs build(), so the block in
build() that calls them (the try/except, the unlink, both site directories, the payload's own build stamp) was held
by text pins alone. This runs the builder twice in a temporary copy of scripts/ and data/, on the repository's own
export, with a gear journal that carries a Folio record for every third row:

  run 1  as it is. The sidecar must sit beside the payload in every site directory, carry the payload's row count
         and build stamp, and be ROW-ALIGNED: each record's damage share is a number made from its own row's
         identity, so a share published beside another row's DPS, key, class or spec is caught. The page's own
         decoder (lifted from site/index.html, under node) must accept the file against the payload beside it.
  run 2  folio_sidecar made to raise, a stale folio.json.gz planted in every site directory. The build must
         complete, the stale file must be gone, and build_health.txt and the log must say why.

Needs pandas, numpy and the export (data/mythic_runs.csv.gz); about 30 s. Without the export it exits with status 3
(SKIP), never 0; without node the decoder half is skipped and the status is 3 as well when nothing failed.
"""
import base64
import collections
import gzip
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "mythic_runs.csv.gz"
if not CSV.exists():
    print("SKIP: data/mythic_runs.csv.gz is not in this checkout, so the builder was NOT run")
    sys.exit(3)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


STAT = ["1287772", "1287774", "1287771", "1287770"]         # the stat node's runes in the rune table's order: codes 1..4
CORE = ["1286970", "1286716"]                               # the core node's: codes 1, 2
df = pd.read_csv(CSV, usecols=["report_code", "fight_id", "character", "server", "class", "spec", "key_level", "dps",
                               "damage_done"])
records = {}                            # key -> (the Folio record, known, core code, stat code)
journal_lines = []
keys = []
for i, (code, fid, ch, sv, cls, spec, dmg) in enumerate(zip(
        df["report_code"], df["fight_id"], df["character"], df["server"], df["class"], df["spec"], df["damage_done"])):
    sv = None if pd.isna(sv) else sv
    key = (code, int(fid), ch, sv)
    keys.append(key)
    if i % 3 or key in records:
        continue
    h = zlib.crc32(f"{code}|{fid}|{ch}|{sv}".encode())
    k = 1 + h % 4000                                         # this row's own share, in basis points
    t = int(round(float(dmg) * k / 10000)) if pd.notna(dmg) and dmg > 0 else 5
    kind = (h >> 12) % 10
    si, ci = (h >> 16) % 4, (h >> 20) % 2
    if kind == 0:
        fo = {"v": 1, "t": t}                                # the table alone: not known, a share all the same
    else:
        fo = {"v": 1, "a": {STAT[si]: 40 + si}, "d": {CORE[ci]: [50, 100000, 0]}, "t": t}
        if kind == 1:
            fo["x"] = 1                                      # a cut page: not known
    known = int(kind >= 2)
    records[key] = (t, known, ci + 1 if known else 0, si + 1 if known else 0)
    journal_lines.append(json.dumps({"report_code": code, "fight_id": int(fid), "character": ch, "server": sv, "class": cls,
                                     "spec": spec, "actor": 1, "gear": None, "talents": None, "flask": None, "folio": fo},
                                    ensure_ascii=False) + "\n")
# what every row of the export that has a record must publish (a run listed twice in the export shares its record)
expected = collections.Counter()        # (dps, key level, class, spec, bp, known, core code, stat code)
for key, cls, spec, lvl, dps, dmg in zip(keys, df["class"], df["spec"], df["key_level"], df["dps"], df["damage_done"]):
    rec = records.get(key)
    if rec is None or pd.isna(dps) or pd.isna(lvl):
        continue
    t, known, cc, sc = rec
    share = min(65534, int(round(10000.0 * t / float(dmg)))) if pd.notna(dmg) and dmg > 0 else 65535
    expected[(int(round(dps)), int(lvl), str(cls), str(spec), share, known, cc, sc)] += 1

RAISE = ("import sys; sys.argv=['build_site_data.py','--force']; sys.path.insert(0,'scripts'); import build_site_data as B\n"
         "def boom(*a, **k):\n    raise ValueError('a corrupt record')\n"
         "B.folio_sidecar = boom\nB.main()\n")

with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    shutil.copytree(ROOT / "scripts", tp / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "data", tp / "data")
    (tp / "site").mkdir()
    (tp / "docs").mkdir()
    shutil.copyfile(ROOT / "site" / "index.html", tp / "site" / "index.html")
    (tp / "data" / "processed").mkdir(exist_ok=True)
    (tp / "data" / "processed" / "gear.jsonl").write_text("".join(journal_lines))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

    def plant():
        for d in ("site", "docs"):
            with gzip.open(tp / d / "folio.json.gz", "wt") as fh:
                fh.write('{"stale": true}')

    # ---- run 1: the build as it is -----------------------------------------------------------------------
    plant()
    r = subprocess.run([sys.executable, "-u", str(tp / "scripts" / "build_site_data.py"), "--force"],
                       cwd=tp, capture_output=True, text=True, timeout=1800, env=env)
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    gzp = tp / "site" / "data.json.gz"
    payload = json.load(gzip.open(gzp)) if gzp.exists() else json.loads((tp / "site" / "data.json").read_text())
    health1 = (tp / "site" / "build_health.txt").read_text()
    side = {d: (tp / d / "folio.json.gz").read_bytes() if (tp / d / "folio.json.gz").exists() else None for d in ("site", "docs")}
    doc_s = gzip.decompress(side["site"]).decode() if side["site"] else None

    # ---- run 2: the sidecar raises -----------------------------------------------------------------------
    plant()
    r2 = subprocess.run([sys.executable, "-u", "-c", RAISE], cwd=tp, capture_output=True, text=True, timeout=1800, env=env)
    left = {d: (tp / d / "folio.json.gz").exists() for d in ("site", "docs")}
    payload2_there = (tp / "site" / "data.json.gz").exists() or (tp / "site" / "data.json").exists()
    health2 = (tp / "site" / "build_health.txt").read_text() if (tp / "site" / "build_health.txt").exists() else ""

R = payload["rows"]
N = len(R["dps"])
check(N > 1000 and doc_s is not None and '"stale"' not in doc_s,
      f"run 1: build() published {N:,} rows and wrote folio.json.gz over the stale file")
doc = json.loads(doc_s) if doc_s else {}
check(side["site"] is not None and side["docs"] is not None and gzip.decompress(side["docs"]).decode() == doc_s,
      "run 1: the same sidecar sits in every site directory")
check(doc.get("n") == N and doc.get("built") == payload.get("built") and isinstance(payload.get("built"), str) and doc.get("v") == 1,
      f"run 1: the sidecar carries the payload's own row count and build stamp (n {doc.get('n')}, built {doc.get('built')!r}; "
      f"the payload {N}, {payload.get('built')!r})")
if doc.get("cols"):
    fl = np.frombuffer(base64.b64decode(doc["cols"]["fl"]), dtype=np.uint8)
    bp = np.frombuffer(base64.b64decode(doc["cols"]["bp"]), dtype="<u2")
    col = {k: np.frombuffer(base64.b64decode(doc["cols"][k]), dtype=np.uint8) for k in ("core", "stat")}
    check(len(fl) == N and len(bp) == N and all(len(c) == N for c in col.values()), "run 1: every column has one entry per payload row")
    with_rec = [i for i in range(N) if fl[i] or bp[i] != 65535]
    published = collections.Counter(
        (R["dps"][i], R["key"][i], payload["classes"][R["cls"][i]], payload["specs"][R["spec"][i]], int(bp[i]), int(fl[i] & 1),
         int(col["core"][i]), int(col["stat"][i])) for i in with_rec)
    stray = sum(max(0, c - expected.get(t, 0)) for t, c in published.items())
    check(len(with_rec) > 0.25 * N and stray == 0,
          f"run 1: ROW-ALIGNED: each of the {len(with_rec):,} rows with a record carries its own row's share, known bit and "
          f"runes beside its own DPS, key, class and spec ({stray:,} do not)")
    known = int((fl & 1).sum())
    cutn = int(((fl >> 2) & 1).sum())
    hl = dict(ln.split("=", 1) for ln in health1.splitlines() if ln.startswith("folio.") and "=" in ln)
    check(hl.get("folio.rows") == str(N) and hl.get("folio.rows_known") == str(known) and hl.get("folio.rows_cut") == str(cutn)
          and int(hl.get("folio.rows_with_record", 0)) >= len(with_rec) and 0 < cutn < known < len(with_rec)
          and hl.get("folio.conflicts") == "0" and hl.get("folio.unmapped_ids") == "0",
          f"run 1: build_health.txt counts what the document holds ({len(with_rec):,} rows with a flag or a share, {known:,} known, "
          f"{cutn:,} cut; health: {hl.get('folio.rows_with_record')} with a record, {hl.get('folio.rows_known')} known, {hl.get('folio.rows_cut')} cut)")
    node_bin = shutil.which("node")
    if node_bin:
        PAGE = (ROOT / "site" / "index.html").read_text()

        def extract_js(name):
            start = PAGE.index("function " + name + "(")
            depth, i = 0, PAGE.index("{", start)
            while True:
                depth += PAGE[i] == "{"
                depth -= PAGE[i] == "}"
                i += 1
                if depth == 0:
                    return PAGE[start:i]
        js = ("const A=process.argv, N=+A[A.length-2], D={built:A[A.length-1]}; const w=[];\n"
              + extract_js("decodeFolioSidecar").replace("console.warn", "w.push") + "\n"
              "const C=decodeFolioSidecar(JSON.parse(require('fs').readFileSync(0,'utf8')));\n"
              "let known=0; if(C) for(let i=0;i<N;i++) known+=C.fl[i]&1;\n"
              "console.log(JSON.stringify({ok:!!C,known,w,nodes:C?C.nodes.map(n=>n.k):[]}));")

        def page(n, built):
            rr = subprocess.run([node_bin, "-e", js, str(n), built], input=doc_s, capture_output=True, text=True, timeout=120)
            return json.loads(rr.stdout) if rr.returncode == 0 else {"ok": False, "crash": rr.stderr[-300:]}
        got = page(N, payload["built"])
        check(got.get("ok") and got.get("known") == known and got.get("nodes") == ["core", "def", "stat", "amp", "mass"],
              f"run 1: the page's own decoder takes the file against the payload beside it, {known:,} rows Folio-known ({got})")
        check(page(N, "1999-01-01 00:00 UTC").get("ok") is False and page(N + 1, payload["built"]).get("ok") is False,
              "run 1: the same file against another build's stamp or another row count is refused")
    else:
        print("skip run 1's decoder half: node is not installed")
else:
    check(False, "run 1: the sidecar has its columns")
    node_bin = True

check(r2.returncode == 0 and payload2_there, f"run 2: with the sidecar raising the build completes and publishes its payload (exit {r2.returncode})")
check(not left["site"] and not left["docs"], f"run 2: the stale folio.json.gz is gone from every site directory ({left})")
check("folio sidecar FAILED and is not shipped: ValueError: a corrupt record" in health2
      and "::warning::the Omnium Folio sidecar could not be built (ValueError: a corrupt record)" in r2.stdout,
      "run 2: build_health.txt and the log say the sidecar failed, and why")

print("\nPASS" if not fails else f"\nFAILED ({fails} failures)")
sys.exit(1 if fails else (0 if node_bin else 3))
