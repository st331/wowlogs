#!/usr/bin/env python3
"""The test realm (PTR) in the workflows: what refresh.yml, deploy-site.yml and .gitignore hold for it, read
and RUN (owner, 2026-12-21: "add back in a PTR toggle and start reading reports from PTR. ... don't leave anything
in a broken state."). The steps' own `run:` text is executed under bash against stand-in trees, scripts and
servers; nothing here asks Warcraft Logs or GitHub anything.

  * refresh.yml, "Carry the test realm's files into the site": directly after the build and before the artifact
    is made, under the build's own condition, continue-on-error with a short limit. Run on eight trees: a built
    site is carried whole and byte for byte; with nothing built, the switch off or absent, the switch's reader
    broken or missing, a torn or absent meta.json, site/ptr holds the one file that says rows 0 and nothing else;
  * refresh.yml, "Test realm (collect and build)": directly after the wait for the background collectors and
    directly before the prune, so before the save. Its condition is evaluated on every case that matters: an
    ordinary green run and nothing else (not after a failed step, not on a cancel, not in a gear refetch, a
    drain or a bundle-backfill run). continue-on-error, the cap from the Cadence step, a 20 s sleep cap, and a
    55-minute limit that is only the backstop: the step's own clock is the collection's share (the switch's
    minutes, up to 45 since the owner's "It is fine to completely block live runs to get this feature out
    sooner." of 2026-12-21; anything unreadable is the standing 480 s) and six minutes, and never later than five
    minutes before the next run's slot, nor later than minute 70 of the job (its limit is 80 minutes, and a job
    stopped at its limit arms nothing: a period over 75 minutes counts as 75, and the scripts are handed that
    PERIOD_MIN); its last 60 s are the build's. Between the collector and the build it reads the test realm's own
    talent trees (scripts/fetch_ptr_traits.py) on what the collector left: AVAIL, the clock's seconds before the
    build's minute, is read afresh; with 60 or more the fetch is started with --seconds min(AVAIL - 30, 240) and
    `timeout` gets 15 s more, with less a plain line says it is not. Run with stand-in scripts: the three in
    order, collector, trees, build; what they write on stderr reaches the step's log, and what they print reaches
    it even when the clock stops them (python -u); a failing or missing script is a warning and a green step; every
    way the share can be asked wrongly; a late hour skips the collection and still builds; and no script can reach
    the files that hand outputs and environment to the steps after it. The text is POSIX: under dash, the sh of
    ubuntu's runners, the three start with their words as under bash; and nothing in the workflow names a shell or
    a folder for the step: the runner runs it as this test does. Where a case has to wait for the step's clock it
    runs on a FAST CLOCK: the real `timeout` stops the script after two seconds, and the clock is then put forward
    by what the step had asked for, so the step's own figures are read exactly. There, at a share of 480 and of
    2400 s, a collector that hangs is stopped at the step's start + the share + 300 s and the build still gets its
    60 s; in a late hour the step ends five minutes before the next run's slot; at the standing 480 it is over by
    840 s after it began whatever the collector does (a build that ignores the stop is killed 10 s past that, as
    before); a collector that ignores the stop is killed 10 s later, which leaves that hour unbuilt; at a period
    of 2 or 4 hours, or none that can be read, the step is over by minute 70 of the job from whatever minute it
    starts. The trees' box is read at every edge of its rule (AVAIL 59, 60, 61, 239, 269, 270, 271, 779), and
    after a collector that ends by itself late (700 or 730 s of 840, 2600 of 2760) it is counted from the clock as
    it then stands, not as it stood when the step began; the comment above the trees gives the code's figures; trees
    that hang are stopped 15 s after their box, trees that do not go are killed 10 s later, and either way the
    build still gets 65 s; trees that fail are one warning and the build runs; and at the hourly period and at a
    4-hour period 67 minutes in (job minute 70) the step ends inside its clock whatever the three scripts do.
    A CANCEL, as GitHub cancels a step (SIGINT to the step's shell alone, SIGTERM 7.5 s later, a kill 2.5 s after
    that), on the real `timeout`: the collector hears it, sends nothing more, exports and ends before the shell;
    one that ignores it is killed 10 s later; the trees likewise; a build stops at once; and nothing is started
    after a cancel;
  * the daily commit's lines: the seed folder is staged, a missing one is no error, a file over the step's
    95 MB rule keeps the seed out with a warning (the push after it is not guarded); the step says beside them
    that nothing else commits under data/ptr and that the switch alone retires the test realm, and the whole
    step, run against a throwaway branch on this machine, shows why: a hand commit under data/ptr that lands
    mid-run costs that run its whole export (a warning, never a red run), and the next run commits;
  * what did not move: the three cache path lists, byte for byte, in refresh.yml (twice) and diagnose.yml; the
    last three steps Chain, Arm, Wake; the job's and the Fetch step's limits; watchdog.yml, timer.yml and
    diagnose.yml, by their hashes of 2026-12-21;
  * deploy-site.yml: every test-realm file is on the list the live-site seed fetches, each optional. The step is
    run against a stand-in API and live site on 127.0.0.1: carried on the fallback and older-data paths, never
    taken from a checkout, a pair of payload forms leaves one and never fails the deploy, and a site with
    nothing of the test realm gets the one file that says rows 0. The test realm's own icons (the names in
    ptr/meta.json's own_icons) are fetched from the live site with the rest: a missing or slow image is left
    out, a name that is not a plain icon name is never asked for, 400 at most, and a meta.json without the list
    changes nothing;
  * .gitignore, asked of git itself in a throwaway repository: site/ptr and docs/ptr are ignored, the switch
    and the seed are not (an ignore line that caught the seed would stop the daily commit of it without a word).

Needs PyYAML, bash and GNU timeout, and for the deploy step curl, unzip and tar; git for the ignore and commit
cases; dash for the run of the step under sh. What cannot be run for want of a tool is said, and the status is
then 3 (SKIP) when nothing failed. The talent trees' cap is read from scripts/fetch_ptr_traits.py: without that
script in the checkout, the one check that needs it fails and says so, and every other check still runs.
"""
import ast
import concurrent.futures
import gzip
import hashlib
import http.server
import io
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import types
import zipfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ptr_source as S  # noqa: E402

WF = ROOT / ".github" / "workflows"
TOOLS = "/usr/bin:/bin"
STOP_REAL, KILL_REAL = "2", "0.5"   # on the fast clock: the real seconds `timeout` gives a script, and one that does not go
fails = 0
skipped = []


def check(cond, msg):
    global fails
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


def have(*tools):
    return all(shutil.which(t, path=TOOLS) for t in tools)


def shim(path: pathlib.Path, text: str):
    path.write_text(text)
    path.chmod(0o755)


def bin_dir(box: pathlib.Path, clock=None) -> pathlib.Path:
    """A folder to put first on PATH: `python` and `python3` are this interpreter, and `timeout` writes down what
    it was asked for (timeout.log, the step's own figures) before the real one takes over.

    With `clock` (a start, in epoch seconds) the step runs on a FAST CLOCK, for the cases that would otherwise
    wait many minutes for a script that hangs. `date +%s` reads the clock from a file. `timeout` hands the script
    to the real timeout with a limit of two seconds (and 0.5 s more before the kill), then puts the clock forward:
    by the seconds the step asked for when the limit stopped the script (status 124), by those and the kill-after
    seconds when it had to be killed (137), by one second when it ended by itself, or by N when it ended by itself
    after writing N to the file `took` (a stand-in in mode took<N>: a script that used N seconds of its limit; N
    must be under that limit, or the stand-in says so and ends with 125). So the real timeout still does the
    stopping and the killing, and every figure the step reads afterwards is exact. Both are bash, with no
    interpreter to start between two readings of the clock."""
    b = box / "bin"
    b.mkdir()
    for name in ("python", "python3"):
        shim(b / name, f'#!/bin/sh\nexec "{sys.executable}" -B "$@"\n')
    sh, real_date, real_timeout = (shutil.which(t, path=TOOLS) for t in ("bash", "date", "timeout"))
    if not (sh and real_date and real_timeout):
        return b
    noted = f'#!{sh}\necho "$*" >> "{box}/timeout.log"\n'
    if clock is None:
        shim(b / "timeout", noted + f'exec "{real_timeout}" "$@"\n')
        return b
    (box / "clock").write_text(f"{int(clock)}\n")
    shim(b / "date", f'#!{sh}\nif [ "$#" -ne 1 ] || [ "$1" != "+%s" ]; then exec "{real_date}" "$@"; fi\n'
                     f'read -r now < "{box}/clock"\necho "$now" >> "{box}/date.log"\necho "$now"\n')
    shim(b / "timeout", noted + f'''if [ "$1" != "-k" ]; then echo "the stand-in timeout expects -k first: $*" >&2; exit 125; fi
grace=$2; asked=$3; shift 3
for n in "$grace" "$asked"; do
  case "$n" in ''|*[!0-9]*) echo "the stand-in timeout reads whole seconds only: -k $grace $asked" >&2; exit 125 ;; esac
done
if [ "$asked" -eq 0 ]; then "$@"; rc=$?; else "{real_timeout}" -k {KILL_REAL} {STOP_REAL} "$@"; rc=$?; fi     # 0 is no limit, as for the real one
took=1
if [ -f "{box}/took" ]; then read -r took < "{box}/took"; rm -f "{box}/took"; fi
if [ "$rc" -eq 0 ] && [ "$asked" -gt 0 ] && [ "$took" -ge "$asked" ]; then echo "the stand-in timeout: no script ends by itself after $took s of $asked" >&2; exit 125; fi
read -r now < "{box}/clock"
case "$rc" in 124) now=$(( now + asked )) ;; 137) now=$(( now + asked + grace )) ;; *) now=$(( now + took )) ;; esac
echo "$now" > "{box}/clock"
exit "$rc"
''')
    return b


def bash(run: str, cwd, env, errexit=True, limit=90, shell="bash"):
    """A step's `run:` text under bash, as the runner starts it (`bash -e`; the deploy step sets its own options), or
    under another `shell` (dash: the sh of ubuntu's runners). A step that is still running after `limit` seconds is
    a fault of the workflow, not of this test: everything it started is stopped (the whole session: `timeout` puts
    what it runs in a process group of its own) and the status is None."""
    p = subprocess.Popen([shell, *(["-e"] if errexit else []), "-c", run], cwd=str(cwd), env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = p.communicate(timeout=limit)
        return types.SimpleNamespace(returncode=p.returncode, stdout=out, stderr=err)
    except subprocess.TimeoutExpired:
        for stat in pathlib.Path("/proc").glob("[0-9]*/stat"):
            try:
                if int(stat.read_text().split(")")[-1].split()[3]) == p.pid:       # field 6: the session id
                    os.kill(int(stat.parent.name), signal.SIGKILL)
            except (OSError, ValueError, IndexError):
                pass
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        out, err = p.communicate()
        return types.SimpleNamespace(returncode=None, stdout=out, stderr=err + f"\n[still running after {limit} s: stopped by the test]")


def tree(d: pathlib.Path) -> dict:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()} if d.is_dir() else {}


# --- GitHub's expression syntax, the part these conditions use -----------------------------------------------
TOKEN = re.compile(r"\s*(\|\||&&|==|!=|!|\(|\)|'(?:[^']|'')*'|[A-Za-z_][\w.\-]*)")
STATUS = ("success", "failure", "cancelled", "always")


def evaluate(text: str, ctx: dict, state: str = "success") -> bool:
    """Whether a step with this `if:` runs. `ctx` maps a dotted name to its value (a name not in it is empty, as
    on the runner); `state` is the job so far: success, failure (an earlier step failed) or cancelled. A condition
    that names no status function is `success() && (...)`, GitHub's rule."""
    m = re.fullmatch(r"\s*\$\{\{(.*)\}\}\s*", text, re.S)
    text = m.group(1) if m else text
    toks, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = TOKEN.match(text, pos)
        assert m, f"cannot read the condition at: {text[pos:pos + 30]!r}"
        toks.append(m.group(1))
        pos = m.end()
    i = 0

    def peek():
        return toks[i] if i < len(toks) else None

    def take(want=None):
        nonlocal i
        t = peek()
        assert t is not None and (want is None or t == want), f"expected {want!r}, found {t!r}"
        i += 1
        return t

    def primary():
        t = take()
        if t == "(":
            v = either()
            take(")")
            return v
        if t.startswith("'"):
            return t[1:-1].replace("''", "'")
        if peek() == "(":
            take("("); take(")")
            assert t in STATUS, f"a function this test does not know: {t}"
            return {"success": state == "success", "failure": state == "failure",
                    "cancelled": state == "cancelled", "always": True}[t]
        return ctx.get(t, "")

    def unary():
        if peek() == "!":
            take()
            return not unary()
        return primary()

    def same(a, b):
        norm = lambda v: v.lower() if isinstance(v, str) else v      # noqa: E731  strings compare without case
        return norm(a) == norm(b)

    def equal():
        v = unary()
        if peek() in ("==", "!="):
            op = take()
            w = unary()
            return same(v, w) if op == "==" else not same(v, w)
        return v

    def both():
        v = equal()
        while peek() == "&&":
            take()
            w = equal()
            v = v and w
        return v

    def either():
        v = both()
        while peek() == "||":
            take()
            w = both()
            v = v or w
        return v

    value = either()
    assert i == len(toks), f"the condition does not end where it should: {toks[i:]}"
    if not any(re.search(rf"\b{f}\s*\(", text) for f in STATUS):
        return state == "success" and bool(value)
    return bool(value)


# --- the workflows ---------------------------------------------------------------------------------------------
refresh_text = (WF / "refresh.yml").read_text()
refresh = yaml.safe_load(refresh_text)
deploy = yaml.safe_load((WF / "deploy-site.yml").read_text())
diagnose_text = (WF / "diagnose.yml").read_text()
diagnose = yaml.safe_load(diagnose_text)
job = refresh["jobs"]["refresh"]
steps = job["steps"]
names = [s.get("name") or s.get("uses") or "" for s in steps]
A_NAME, B_NAME = "Carry the test realm's files into the site", "Test realm (collect and build)"
GUARD = "(steps.guard.outputs.journals == 'ok' || steps.guard.outputs.journals == 'fresh')"
STUB = '{"v": 1, "source": "ptr", "rows": 0}\n'


def step(name):
    hit = [s for s in steps if (s.get("name") or s.get("uses")) == name]
    return hit[0] if len(hit) == 1 else {}


def at(name):
    return names.index(name) if names.count(name) == 1 else -1


def where(text, needle):
    """Where `needle` stands in `text`; a needle that is not there is past the end (so `a < b` reads False)."""
    i = text.find(needle)
    return i if i >= 0 else float("inf")


check(all(isinstance(d, dict) for d in (refresh, deploy, diagnose)), "refresh.yml, deploy-site.yml and diagnose.yml parse")
A, B = step(A_NAME), step(B_NAME)
check(bool(A) and bool(B), "refresh.yml has the two test-realm steps, once each, by name")

# ---- 1. where the two steps sit ---------------------------------------------------------------------------------
iA, iB = at(A_NAME), at(B_NAME)
check(iA == at("Build site") + 1 and iA < at("Publish the newest committed UI, not this checkout's")
      < at("actions/configure-pages@v5") < at("actions/upload-pages-artifact@v3"),
      "the carry step comes directly after the build and before the UI sync, configure-pages and the upload")
check(iB == at("Wait for background collectors") + 1 and iB == at("Prune the journals to the retention window") - 1,
      "the collect-and-build step comes directly after the wait for the background collectors and directly before the prune")
ids = [s.get("id") for s in steps]
id_at = lambda i: ids.index(i) if ids.count(i) == 1 else -1      # noqa: E731
check(at("Save collection journals") > iB > id_at("deploy_retry") > id_at("deploy") > at("actions/upload-pages-artifact@v3") > 0,
      "so it runs after this run's upload and both deploy attempts, and before the journals are saved")
check(names[-3:] == ["Chain the next run", "Arm the timer for the next run", "Wake the watchdog on failure"],
      f"the job still ends Chain, Arm, Wake: nothing between them, nothing after ({names[-3:]})")
check(ids.count("fetch") == 1 and step("Fetch").get("id") == "fetch" and A.get("id") is None and B.get("id") is None,
      "the Fetch step alone has the id the Chain step reads outputs from; the two new steps have none")
chain_env = step("Chain the next run").get("env", {})
check(all(str(chain_env.get(k, "")).startswith("${{ steps.fetch.outputs.") for k in ("BACKLOG", "RESET_AT", "BACKFILL_ON")),
      "and the Chain step still reads backlog, quota_reset_at and backfill_on from the Fetch step")

# ---- 2. the limits that did not move --------------------------------------------------------------------------
check(str(job.get("timeout-minutes")) == "${{ inputs.bundle_backfill == 'true' && 170 || (inputs.regear_min_key != '' || inputs.drain == 'true') && 110 || 80 }}",
      "the job's limit is what it was: 170 / 110 / 80 minutes")
check(str(step("Fetch").get("timeout-minutes")) == "${{ inputs.bundle_backfill == 'true' && 155 || (inputs.regear_min_key != '' || inputs.drain == 'true') && 95 || 65 }}",
      "the Fetch step's limit is what it was: 155 / 95 / 65 minutes")

# ---- 3. the cache path lists, byte for byte ----------------------------------------------------------------------
PATHS = "data/raw\ndata/processed\n"
BLOCK = "          path: |\n            data/raw\n            data/processed\n"
restore, save = step("Restore collection journals").get("with", {}), step("Save collection journals").get("with", {})
dsteps = diagnose["jobs"]["diagnose"]["steps"]
drestore = [s.get("with", {}) for s in dsteps if str(s.get("uses", "")).startswith("actions/cache/restore@")]
drestore = drestore[0] if len(drestore) == 1 else {}
check(restore.get("path") == PATHS and save.get("path") == PATHS and drestore.get("path") == PATHS,
      "the three cache path lists are data/raw and data/processed and nothing else (a changed list orphans every saved cache)")
check(refresh_text.count(BLOCK) == 2 and diagnose_text.count(BLOCK) == 1,
      "and they are the same bytes in refresh.yml (restore and save) and diagnose.yml")
check(restore.get("key") == save.get("key") == "wowlogs-journals-${{ github.run_id }}"
      and restore.get("restore-keys") == "wowlogs-journals-" and drestore.get("key") == "wowlogs-diagnose-never-matches"
      and not any(str(s.get("uses", "")).startswith("actions/cache/save@") or str(s.get("uses", "")).startswith("actions/cache@") for s in dsteps),
      "one key family, saved by refresh.yml alone; diagnose.yml restores it and never saves")
used = sorted({str(s.get("uses")) for s in steps if "cache" in str(s.get("uses", ""))})
check(used == ["actions/cache/restore@v4", "actions/cache/save@v4"] and "ptr" not in json.dumps([restore, save]),
      "the test realm has no cache step and no key of its own: its files ride inside data/processed")
P_REL = S.P.relative_to(S.ROOT).as_posix()
check(P_REL.startswith("data/processed/") and S.SITE_DIR.relative_to(S.ROOT).as_posix() == "data/processed/ptr/site"
      and S.ICONS_DIR.relative_to(S.ROOT).as_posix().startswith(P_REL + "/"),
      f"scripts/ptr_source.py keeps the test realm's root, its own icons among it, inside the cached folder ({P_REL})")

# ---- 4. watchdog.yml, timer.yml, diagnose.yml: not touched ----------------------------------------------------
# The test realm must never be a reason for these three to change: the watchdog and the timer read the FIRST
# built= / rows= / newest_row= of the live health file, and the test realm writes another file. Their hashes as of
# 2026-12-21. A deliberate change to one of them is recorded by putting its new hash here.
UNTOUCHED = {
    "watchdog.yml": "679ec133af4ea0e42d8c84db74064031b5d03d2727da2ce6755f12094ac12936",
    "timer.yml": "c6be666b83daae765b7c900765096f4485618f067391c048423707120e386070",
    "diagnose.yml": "e57a7e3050f6fca5f8410adc3f8cb03e7baaaca981f4cef197013c167a6f0ce9",
}
for name, want in UNTOUCHED.items():
    got = hashlib.sha256((WF / name).read_bytes()).hexdigest()
    check(got == want, f"{name} is byte for byte what it was on 2026-12-21 (sha256 {got[:12]}; if the change is meant, record the new hash in this test)")
for name in ("watchdog.yml", "timer.yml"):
    check("ptr" not in (WF / name).read_text().lower(),
          f"{name} reads nothing of the test realm (the live health file at the site's root is its only witness)")

# ---- 5. the carry step ---------------------------------------------------------------------------------------------
check(A.get("if") == step("Build site").get("if") == GUARD, "the carry step runs under the build's own condition, the journal guard")
check(A.get("continue-on-error") is True and A.get("timeout-minutes") == 2 and "env" not in A,
      "it is continue-on-error with a 2-minute limit: a fault in it is a site published without the test realm")
runA = A.get("run", "")
check(f"SRC={S.SITE_DIR.relative_to(S.ROOT).as_posix()}\n" in runA and S.PUBLISHED_DIR.relative_to(S.ROOT).as_posix() == "site/ptr"
      and S.META_NAME == "meta.json" and '"$SRC/meta.json"' in runA and "site/ptr/meta.json" in runA,
      "it copies from and to the folders scripts/ptr_source.py names, and asks for meta.json by that module's name")
check("python scripts/ptr_source.py enabled" in runA and "echo '" + STUB.strip() + "' > site/ptr/meta.json" in runA,
      "it asks the switch through scripts/ptr_source.py, and the answer for nothing is the three-key meta.json")
check(json.loads(STUB) == {"v": 1, "source": "ptr", "rows": 0}, "that answer reads: version 1, source ptr, rows 0")
check(where(runA, "\nnone\n") < where(runA, "python scripts/ptr_source.py enabled") and "rm -rf site/ptr" in runA,
      "the rows-0 answer is written before anything is tried, over a site/ptr emptied first")


def built_site(rows=6975, built="2026-12-21 07:41 UTC"):
    """What scripts/build_ptr.py leaves in data/processed/ptr/site after a whole build."""
    return {"meta.json": json.dumps({"v": 1, "source": "ptr", "label": "Midnight Season 3 (PTR)", "built": built, "rows": rows,
                                     "runs": rows // 5, "newest_row": "2026-12-21T06:58:10Z", "resets": 3}).encode() + b"\n",
            "data.json": json.dumps({"built": built, "rows": {"dps": [1] * 40}}).encode(),
            "stats.json.gz": gzip.compress(b'{"k": "stats"}', mtime=0), "builds.json.gz": gzip.compress(b'{"k": "builds"}', mtime=0),
            "folio.json.gz": gzip.compress(b'{"k": "folio"}', mtime=0), "build_health.txt": f"built={built}\nrows={rows}\n".encode()}


def carry(switch, site_files, source="real", stale=None):
    """Run the carry step in a stand-in tree; (exit status, site/ptr afterwards, the live files untouched?, output)."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        (box / "scripts").mkdir(); (box / "data").mkdir(); (box / "site").mkdir(); (box / "_temp").mkdir()
        live = {"index.html": b"<html>the page</html>", "data.json.gz": gzip.compress(b"{}", mtime=0), "build_health.txt": b"built=x\nrows=262920\n"}
        for n, b in live.items():
            (box / "site" / n).write_bytes(b)
        if source == "real":
            shutil.copy(ROOT / "scripts" / "ptr_source.py", box / "scripts" / "ptr_source.py")
        elif source == "raises":
            (box / "scripts" / "ptr_source.py").write_text("raise RuntimeError('stand-in: the reader of the switch is broken')\n")
        if switch is not None:
            (box / "data" / "ptr.json").write_text(json.dumps(switch))
        if site_files is not None:
            d = box / S.SITE_DIR.relative_to(S.ROOT)
            d.mkdir(parents=True)
            for n, b in site_files.items():
                (d / n).write_bytes(b)
        for n, b in (stale or {}).items():
            (box / "site" / "ptr").mkdir(exist_ok=True)
            (box / "site" / "ptr" / n).write_bytes(b)
        env = {"PATH": f"{bin_dir(box)}:{TOOLS}", "RUNNER_TEMP": str(box / "_temp"), "HOME": str(box)}
        r = bash(runA, box, env, limit=60)
        same = all((box / "site" / n).read_bytes() == b for n, b in live.items()) and not list((box / "_temp").iterdir())
        return r.returncode, tree(box / "site" / "ptr"), same, r.stdout + r.stderr


ON = {"enabled": True, "label": "Midnight Season 3 (PTR)", "zones": [64, 66], "encounters": {"161195": "Iron Docks"}}
OFF = {**ON, "enabled": False}
ONLY = {"meta.json": STUB.encode()}
if not have("bash"):
    skipped.append("bash: no workflow step was run")
else:
    whole = built_site()
    rc, got, same, out = carry(ON, whole, stale={"data.json.gz": b"stale", "junk.txt": b"junk"})
    check(rc == 0 and got == whole and same,
          f"carry, switch on and a built site: site/ptr is that build, whole and byte for byte, over whatever was there ({sorted(got)})")
    rc, got, same, out = carry(ON, None)
    check(rc == 0 and got == ONLY and same, f"carry, switch on and nothing built yet: site/ptr holds meta.json with rows 0 and nothing else ({sorted(got)})")
    rc, got, same, out = carry(OFF, built_site(4944, "2026-12-20 23:41 UTC"), stale={"data.json": b"stale"})
    check(rc == 0 and got == ONLY and same, f"carry, switch OFF with an old build still in the cache: the one file, the old build is not published ({sorted(got)})")
    rc, got, same, out = carry(None, whole)
    check(rc == 0 and got == ONLY and same, "carry, no switch file at all: the one file")
    rc, got, same, out = carry(ON, whole, source="raises")
    check(rc == 0 and got == ONLY and same and "RuntimeError" in out, "carry, scripts/ptr_source.py raising: the one file, and the step is green")
    rc, got, same, out = carry(ON, whole, source="missing")
    check(rc == 0 and got == ONLY and same, "carry, scripts/ptr_source.py missing: the one file")
    torn = {**whole, "meta.json": b'{"v": 1, "source": "ptr", "ro'}
    rc, got, same, out = carry(ON, torn)
    check(rc == 0 and got == ONLY and same, "carry, a built site whose meta.json is torn: the one file, no part of that build")
    rc, got, same, out = carry(ON, {k: v for k, v in whole.items() if k != "meta.json"})
    check(rc == 0 and got == ONLY and same, "carry, a payload without meta.json: the one file")

# ---- 6. the collect-and-build step: when it runs ---------------------------------------------------------------
IF_B = str(B.get("if", ""))
BASE = {"steps.guard.outputs.journals": "ok", "steps.fetch.outcome": "success", "inputs.chain": "true"}


def runs_b(state="success", **over):
    return evaluate(IF_B, {**BASE, **{k.replace("__", "."): v for k, v in over.items()}}, state)


check(runs_b() and runs_b(steps__guard__outputs__journals="fresh") and runs_b(inputs__chain=""),
      "collect-and-build runs in an ordinary green run: the timer's, a hand's, and a fresh start's")
check(not runs_b(steps__guard__outputs__journals="missing") and not runs_b(steps__guard__outputs__journals=""),
      "not when the journal guard has tripped (nothing it journals would be saved)")
check(not runs_b(steps__fetch__outcome="failure") and not runs_b(steps__fetch__outcome="skipped") and not runs_b(steps__fetch__outcome=""),
      "not unless the Fetch step succeeded")
check(not runs_b(state="failure"),
      "not after any earlier step has failed: a failed live run reaches its watchdog wake-up without waiting for the test realm")
check(not runs_b(state="cancelled"), "not in a cancelled run")
check(all(not runs_b(**{k: v}) for k, v in (("inputs__regear_min_key", "15"), ("inputs__drain", "true"), ("inputs__mode", "fresh"),
                                           ("inputs__mode", "backfill"), ("inputs__bundle_backfill", "true"))),
      "not in a gear refetch, a drain, its fresh or backfill run, or a bundle-backfill run")
check("always()" not in IF_B and "failure()" not in IF_B and all(t in IF_B for t in (
      "success()", GUARD, "steps.fetch.outcome == 'success'", "inputs.regear_min_key == ''", "inputs.drain == ''",
      "inputs.mode == ''", "inputs.bundle_backfill == ''")),
      "its condition names success(), the guard, the Fetch step's outcome and the four inputs, and never always()")
check(evaluate(str(A.get("if")), {"steps.guard.outputs.journals": "ok"}) and not evaluate(str(A.get("if")), {"steps.guard.outputs.journals": "ok"}, "failure")
      and not evaluate(str(A.get("if")), {"steps.guard.outputs.journals": "missing"}),
      "the carry step, like the build, runs only while nothing has failed and the guard is open")

# ---- 7. the collect-and-build step: what bounds it -------------------------------------------------------------
# The step's clock, in its own figures. SHARE is the collection's share of the run in seconds (the switch's
# minutes); the clock ends SHARE + AFTER seconds after the step began, and never later than SLOT_MARGIN seconds
# before the next run's slot; the last BUILD seconds are the build's, so the collector is given what is left less
# them; a collection is started only with ROOM_MIN seconds of its own; KILL is what `timeout -k` waits before it
# kills a script that does not go when told.
AFTER, BUILD, KILL, ROOM_MIN, SLOT_MARGIN, STANDING = 360, 60, 10, 240, 300, 480
SHARE_MIN, SHARE_MAX = 60, 2700
LIMIT_MIN = 55
# The talent trees run between the two on what the collector left. AVAIL is the clock's seconds before the build's
# last minute; the fetch is started only when AVAIL is TREES_MIN or more, with a box (--seconds) of AVAIL less
# TREES_SPARE, at most TREES_MAX, and `timeout` stops it TREES_GRACE seconds after its box (KILL more for one that
# does not go). TREES_MAX is the script's own default, read from its text: importing it would change this process.


def module_constant(path: pathlib.Path, name: str):
    """The value of a plain `NAME = literal` at the top of a module, without running the module. None when the module
    is not there: the check that needs the figure then fails and says why, and every other check still runs."""
    if not path.is_file():
        return None
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    return None


TREES_MIN, TREES_SPARE, TREES_GRACE, TREES_MAX = 60, 30, 15, 240
TREES_DEFAULT = module_constant(ROOT / "scripts" / "fetch_ptr_traits.py", "BOX_S")
# The job's limit in every run the step runs in is JOB_LIMIT minutes, so a period over CAP minutes counts as CAP:
# the step is then over by minute CAP - 5 (70), and TAIL seconds are left for the prune, the save, the daily
# commit, the chain and the Arm step before the job would be stopped (a job stopped at its limit arms nothing).
JOB_LIMIT, CAP, TAIL = 80, 75, 600
check(B.get("continue-on-error") is True and B.get("timeout-minutes") == LIMIT_MIN,
      f"collect-and-build is continue-on-error with a {LIMIT_MIN}-minute limit, which is only the backstop of its own clock")
check(B.get("env") == {"WCL_CLIENT_ID": "${{ secrets.WCL_CLIENT_ID }}", "WCL_CLIENT_SECRET": "${{ secrets.WCL_CLIENT_SECRET }}",
                       "WCL_QUOTA_FRACTION": "${{ steps.cadence.outputs.quota_fraction }}", "WCL_MAX_SLEEP_S": "20",
                       "PERIOD_MIN": "${{ steps.cadence.outputs.period_min || 240 }}"},
      f"its environment: the two secrets, the Cadence step's cap, a 20 s sleep cap, and the period the Arm step uses ({sorted(B.get('env') or {})})")
check(B.get("env", {}).get("PERIOD_MIN") == step("Arm the timer for the next run").get("env", {}).get("PERIOD_MIN"),
      "the period is the very expression the Arm step arms the next slot with")
check('echo "JOB_START=$(date +%s)" >> "$GITHUB_ENV"' in step("Pace the chain").get("run", ""),
      "JOB_START, which its clock counts from, is put in the job's environment by the Pace step")
runB = B.get("run", "")
linesB = [l.strip() for l in runB.splitlines() if l.strip()]
joined = runB.replace("\\\n", " ")
calls = [l.strip() for l in joined.splitlines() if "python" in l]
WARN_FETCH = ('echo "::warning::test realm: the collector ended with exit $? (124 and 137 mean this step\'s clock stopped it); '
              'what it journaled is kept and the next hour carries on"')
WARN_BUILD = ('echo "::warning::test realm: the build ended with exit $? (124 and 137 mean this step\'s clock stopped it); '
              'the files of its last whole build stay"')
WARN_TREES = ('echo "::warning::test realm: the talent trees\' fetch ended with exit $? (124 and 137 mean this step\'s clock stopped it); '
              'the files of its last whole run stay"')
check(len(calls) == 2 and calls[0] == f"SHARE=$(python3 scripts/ptr_source.py seconds 2>/dev/null) || SHARE={STANDING}",
      "it asks scripts/ptr_source.py for the collection's share in seconds, and a reader that fails is the standing 480, not the end of the step")
# T=$1; shift, then "$@": the script and whatever follows it, each word as it was given (the trees' --seconds and its
# figure), in POSIX sh: bash's "${@:2}" would make the step's text bash's alone, and the rest of it is POSIX
BOUNDED = ['bounded() {   # bounded <seconds> <script> [args]: under `timeout`, in the background so that a cancel reaches it',
           '[ -z "$CANCEL" ] || return 0',
           'T=$1; shift   # "$@" is then the script and its words; bash\'s "${@:2}" would make this text bash\'s alone',
           f'PERIOD_MIN=$P timeout -k {KILL} "$T" python -u "$@" & C=$!',
           '[ -z "$CANCEL" ] || kill -TERM "$C" 2>/dev/null || true',
           'RC=0; wait "$C" || RC=$?',
           'while [ -n "$CANCEL" ] && kill -0 "$C" 2>/dev/null; do RC=0; wait "$C" || RC=$?; done',
           'C=""; return "$RC"', '}']
TRAP = """trap 'CANCEL=1; [ -z "$C" ] || kill -TERM "$C" 2>/dev/null || true' INT TERM"""
CANCELLED = ('if [ -n "$CANCEL" ]; then echo "test realm: this run is being cancelled; what the collector journaled is kept, '
             'and the build is not started"; exit 0; fi')
CANCELLED_TREES = 'if [ -n "$CANCEL" ]; then echo "test realm: this run is being cancelled; the build is not started"; exit 0; fi'
at_b = linesB.index(BOUNDED[0]) if BOUNDED[0] in linesB else -1
check(at_b > 0 and linesB[at_b:at_b + len(BOUNDED)] == BOUNDED and len(calls) == 2 and calls[1] == BOUNDED[3],
      "the three scripts are started by one line, in the background under `timeout -k 10`, with the words the step gives after the script "
      "(the trees' --seconds) and nothing bash alone reads, handed the period the clock used; the shell waits for it, and again while a "
      "cancel has it still running, and hands its status back; nothing is started once a cancel has come")
check(not any(k in B for k in ("shell", "working-directory")) and "defaults" not in job and "defaults" not in refresh,
      "it is run as the runner runs a `run:` that names no shell, bash -e from the checkout's root, as this test runs it: no shell: or "
      "working-directory: on the step, no defaults: on the job or the workflow (a shell named there is one this test does not run it under)")
code = [l for l in joined.splitlines() if not l.strip().startswith("#")]        # the trees' comment names their script
fetch_call = [l.strip() for l in joined.splitlines() if "scripts/fetch_ptr.py" in l]
build_call = [l.strip() for l in joined.splitlines() if "scripts/build_ptr.py" in l]
trees_call = [l.strip() for l in code if "scripts/fetch_ptr_traits.py" in l]
check(len(fetch_call) == 1 and re.fullmatch(r'bounded "\$ROOM" scripts/fetch_ptr\.py\s+\|\| ' + re.escape(WARN_FETCH), fetch_call[0])
      and len(build_call) == 1 and re.fullmatch(r'bounded "\$LEFT" scripts/build_ptr\.py\s+\|\| ' + re.escape(WARN_BUILD), build_call[0])
      and where(runB, BOUNDED[0]) < where(runB, fetch_call[0][:30]) < where(runB, build_call[0][:30]),
      "it runs scripts/fetch_ptr.py and then scripts/build_ptr.py that way, each turned by `||` into the warning it had")
check(len(trees_call) == 1 and len(fetch_call) == 1 and len(build_call) == 1
      and re.fullmatch(rf'bounded "\$\(\( BOX \+ {TREES_GRACE} \)\)" scripts/fetch_ptr_traits\.py --seconds "\$BOX"\s+\|\| ' + re.escape(WARN_TREES), trees_call[0])
      and where(runB, fetch_call[0][:30]) < where(runB, trees_call[0][:30]) < where(runB, build_call[0][:30]),
      "and between the two scripts/fetch_ptr_traits.py, given --seconds BOX and `timeout` BOX + 15 s, turned by `||` into a warning of its own")
check(linesB[-1] == "true" and linesB[0] == "unset GITHUB_OUTPUT GITHUB_ENV GITHUB_PATH GITHUB_STATE"
      and linesB[1:3] == ['C=""; CANCEL=""', TRAP],
      "it ends in `true`, and begins by taking the files that feed later steps out of its environment and then, before anything else "
      "runs, by passing a cancel (SIGINT or SIGTERM to its shell) on to the script that runs, as SIGTERM")
check(linesB.count(CANCELLED) == 1 and where(runB, "scripts/fetch_ptr.py") < where(runB, CANCELLED) < where(runB, "LEFT=$(( END - $(date +%s) ))"),
      "after a cancel the build is not started: a plain line, and the step ends there")
# the trees' block, line for line: what stands between the collector's cancel line and the build's reading of the clock
TREES = [f'AVAIL=$(( END - $(date +%s) - {BUILD} ))',
         f'if [ "$AVAIL" -ge {TREES_MIN} ]; then',
         f'BOX=$(( AVAIL - {TREES_SPARE} )); if [ "$BOX" -gt {TREES_MAX} ]; then BOX={TREES_MAX}; fi',
         f'bounded "$(( BOX + {TREES_GRACE} ))" scripts/fetch_ptr_traits.py --seconds "$BOX" \\',
         '|| ' + WARN_TREES,
         'else',
         'echo "test realm: the talent trees are not looked at this hour: ${AVAIL}s left before the build\'s minute"',
         'fi',
         CANCELLED_TREES,
         'LEFT=$(( END - $(date +%s) ))']
at_c = linesB.index(CANCELLED) if CANCELLED in linesB else -1
at_t = linesB.index(TREES[0]) if TREES[0] in linesB else -1
check(0 < at_c < at_t and all(l.startswith("#") for l in linesB[at_c + 1:at_t]) and linesB[at_t:at_t + len(TREES)] == TREES
      and linesB.count(CANCELLED_TREES) == 1 and linesB.count(TREES[0]) == 1,
      f"after the collector's cancel line, and only a comment between, the trees' block: the clock read afresh, AVAIL = what it has before the "
      f"build's {BUILD} s; with {TREES_MIN} s or more the fetch is started with --seconds min(AVAIL - {TREES_SPARE}, {TREES_MAX}) and `timeout` gets "
      f"{TREES_GRACE} s more, with less a plain line says so; then nothing more after a cancel, and the build reads the clock again")
check(TREES_DEFAULT == TREES_MAX and TREES_GRACE + KILL < TREES_SPARE < TREES_MIN and BUILD + TREES_SPARE - TREES_GRACE - KILL == 65,
      f"the trees' box is at most {TREES_MAX} s, the script's own default (BOX_S "
      f"{TREES_DEFAULT if TREES_DEFAULT is not None else 'unread: scripts/fetch_ptr_traits.py is not in this checkout, and it must be merged with this step or before it'}); "
      f"`timeout`'s {TREES_GRACE} s past it and the {KILL} s to kill fit in the {TREES_SPARE} s the box is short of AVAIL, so even a fetch that "
      f"hangs or does not go leaves the build {BUILD + TREES_SPARE - TREES_GRACE - KILL} s; the least box it is started with is "
      f"{TREES_MIN - TREES_SPARE} s")
TREES_NOTE = " ".join(l.lstrip("#").strip() for l in linesB[at_c + 1:at_t]) if 0 < at_c < at_t else ""
NOTE_FIGURES = (f"AVAIL less {TREES_SPARE} s", f"at most its own {TREES_MAX};", f"stops it {TREES_GRACE} s after that", f"kills it {KILL} s later",
                f"leaves the build {BUILD + TREES_SPARE - TREES_GRACE - KILL} s", f"With AVAIL under {TREES_MIN} s it is not started")
check(all(t in TREES_NOTE for t in NOTE_FIGURES),
      f"the trees' comment gives the figures of the code below it: {'; '.join(t.rstrip(';') for t in NOTE_FIGURES)} "
      f"(not in it: {[t for t in NOTE_FIGURES if t not in TREES_NOTE] or 'none'})")
check("""case "$SHARE" in ''|*[!0-9]*|0*|?????*) SHARE=480 ;; esac\n""" in runB
      and f'if [ "$SHARE" -lt {SHARE_MIN} ] || [ "$SHARE" -gt {SHARE_MAX} ]; then SHARE={STANDING}; fi\n' in runB
      and where(runB, "SHARE=$(python3") < where(runB, 'case "$SHARE" in') < where(runB, '[ "$SHARE" -lt') < where(runB, "NOW=$(date +%s)") < where(runB, "END=$((")
      and SHARE_MIN <= S.MINUTES_MIN * 60 and S.MINUTES_MAX * 60 <= SHARE_MAX and S.MINUTES_DEFAULT * 60 == STANDING,
      f"a share that is not a whole number from {SHARE_MIN} to {SHARE_MAX} s is the standing {STANDING}, before the clock is read; that range holds all the switch "
      f"may ask for ({S.MINUTES_MIN:g} to {S.MINUTES_MAX:g} min), and {STANDING} s is its standing {S.MINUTES_DEFAULT:g} min")
check(f"END=$(( NOW + SHARE + {AFTER} )); SLOT=$(( JOB_START + P * 60 - {SLOT_MARGIN} ))" in runB and 'if [ "$SLOT" -lt "$END" ]; then END=$SLOT; fi' in runB
      and S.MINUTES_MAX * 60 + AFTER + KILL < LIMIT_MIN * 60 and STANDING + AFTER == 840,
      f"its own clock ends {AFTER} s after the share (840 s at the standing share, as it was) and never later than five minutes before the next slot; "
      f"the longest there can be, {S.MINUTES_MAX * 60 + AFTER:.0f} s and {KILL} s to kill, is inside the {LIMIT_MIN}-minute limit")
check(f"P=$(( PERIOD_MIN < {CAP} ? PERIOD_MIN : {CAP} ))\n" in runB
      and where(runB, 'case "${PERIOD_MIN:-}" in') < where(runB, "P=$((") < where(runB, "SLOT=$((")
      and CAP * 60 - SLOT_MARGIN + TAIL <= JOB_LIMIT * 60 and CAP >= 60,
      f"the slot is counted at a period of {CAP} minutes at most: the step is then over by minute {CAP - SLOT_MARGIN // 60} of the job "
      f"({KILL} s more for a build that ignores the stop), which leaves {TAIL // 60} minutes of the job's {JOB_LIMIT} for the prune, the save, the "
      f"daily commit, the chain and the Arm step; the hourly period, and a burst of {CAP} minutes or less, are counted as they are")
check(f"LEFT=$(( END - NOW )); ROOM=$(( LEFT - {BUILD} ))" in runB and f'if [ "$ROOM" -ge {ROOM_MIN} ]; then' in runB
      and f'if [ "$LEFT" -ge {BUILD} ]; then' in runB and "LEFT=$(( END - $(date +%s) ))" in runB
      and where(runB, "ROOM=$((") < where(runB, f'if [ "$ROOM" -ge {ROOM_MIN} ]; then') < where(runB, "scripts/fetch_ptr.py")
      < where(runB, "LEFT=$(( END - $(date +%s) ))") < where(runB, f'if [ "$LEFT" -ge {BUILD} ]; then') < where(runB, "scripts/build_ptr.py"),
      f"the last {BUILD} s on that clock are the build's: the collector is given what is left less them, and is started only with {ROOM_MIN} s of its "
      f"own; the clock is read again after it, and the build is given what is left, when that is at least {BUILD} s")
check(str(job.get("timeout-minutes")) == "${{ inputs.bundle_backfill == 'true' && 170 || (inputs.regear_min_key != '' || inputs.drain == 'true') && 110 || 80 }}"
      and LIMIT_MIN < JOB_LIMIT and all(t in IF_B for t in ("inputs.regear_min_key == ''", "inputs.drain == ''", "inputs.bundle_backfill == ''")),
      f"the job's own limit is {JOB_LIMIT} minutes in every run the step runs in (the three inputs that raise it keep the step out), over the step's")

STANDIN = r'''
import json, os, pathlib, signal, sys, time
me = pathlib.Path(sys.argv[0]).stem
box = pathlib.Path(sys.argv[0]).resolve().parent.parent
mode = os.environ.get("STANDIN_" + me, "ok")
seen = {k: os.environ.get(k) for k in ("WCL_CLIENT_ID", "WCL_CLIENT_SECRET", "WCL_QUOTA_FRACTION", "WCL_MAX_SLEEP_S", "JOB_START", "PERIOD_MIN",
                                       "GITHUB_OUTPUT", "GITHUB_ENV", "GITHUB_PATH", "GITHUB_STATE")}
def note(what):
    with (box / "events.log").open("a") as fh:
        fh.write(f"{time.time():.3f} {me} {what}\n")
stop = []
def heard(sig, frame):                                  # busy: the request in hand is the last; stubborn: carries on
    note(f"signal {sig}")
    if mode == "busy":
        stop.append(sig)
if mode == "deaf":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)       # told to stop, it does not go: only the kill ends it
if mode in ("busy", "stubborn"):
    signal.signal(signal.SIGINT, heard)
    signal.signal(signal.SIGTERM, heard)
with (box / "calls.jsonl").open("a") as fh:
    fh.write(json.dumps({"script": me, "pid": os.getpid(), "argv": sys.argv[1:], "env": seen}) + "\n")
print(f"{me}: a word on stderr", file=sys.stderr)      # where a script's traceback goes: the step's log must carry it
for var, lines in (("GITHUB_OUTPUT", "backlog=999\nbackfill_on=1\nquota_reset_at=1\n"), ("GITHUB_ENV", "JOB_START=1\n")):
    if os.environ.get(var):
        open(os.environ[var], "a").write(lines)
if mode == "warn":                                      # the real trees fetch on a fault: one line of its own, and exit 0
    print("::warning::test realm: its talent trees were not refreshed (a stand-in's fault); the previous files stay", flush=True)
if mode in ("hang", "deaf"):
    print(f"{me}: waiting, this line not flushed")      # in the log only if python runs unbuffered (-u): the clock kills it
    time.sleep(36000)
if mode in ("busy", "stubborn"):                        # a request every 0.2 s until it is told to stop
    while not stop:
        note("send")
        time.sleep(0.2)
    time.sleep(0.3)                                     # the answer of the request in hand, then the export
    note("exported")
if mode.startswith("took"):                             # ends by itself having used so many seconds of the fast clock (bin_dir)
    (box / "took").write_text(mode[4:] + "\n")
note("exit")
sys.exit(int(mode[4:]) if mode.startswith("exit") else 0)
'''
READER = "import sys\nsys.stdout.write({text!r})\nsys.exit({status})\n"      # a stand-in scripts/ptr_source.py: what it prints, how it ends


def gone(pid, grace=2.0):
    """Whether the process has ended (a zombie has). One that `timeout -k` has just killed can still be running its
    exit when `timeout` returns (measured 2026-12-21 at a load of 30 on four processors: 75 of 96 such children were
    in state R at that instant, for up to 0.04 s), so it is given `grace` seconds to finish going."""
    t_end = time.time() + grace
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        try:
            if pathlib.Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] in ("Z", "X"):
                return True
        except OSError:
            return True
        if time.time() >= t_end:
            return False
        time.sleep(0.05)


THREE = ["fetch_ptr", "fetch_ptr_traits", "build_ptr"]        # the step's scripts, in the order it starts them
RUNS = []                                                       # every run of the step by collect_and_build, for the last check


def collect_and_build(job_age_s=300, period="60", fetch="ok", trees="ok", build="ok", scripts=tuple(THREE), clock=False, job_start=True,
                      share=S.MINUTES_DEFAULT, shell="bash"):
    """Run the step with stand-in scripts, and say what it did. `fetch`, `trees` and `build` are the stand-ins' modes
    for the collector, the talent trees and the build.

    `share`: a number is the switch's minutes (the real scripts/ptr_source.py reads a switch that names them);
    "off" is a switch turned off, "none" no switch file, "missing" no scripts/ptr_source.py; a (text, status) pair
    is a stand-in reader that prints the text and ends with the status. `clock`: on the stand-in clock (bin_dir).
    `shell`: what runs the step's text, bash as on the runner, or dash for the check that the text is POSIX.

    The result: rc, the scripts started, the warnings, what the first script saw (saw) and what each saw (envs),
    the words each was given after its name (argv), clean (every script gone, the files that feed later steps
    untouched), out; left and share as the step's first line says them; asked, the seconds it gave `timeout` for
    each script; and on the stand-in clock t0 (the step's start), job (JOB_START), dates (each reading of the
    clock) and end (where the clock stood when the step ended)."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        (box / "scripts").mkdir(); (box / "data").mkdir()
        for s in scripts:
            (box / "scripts" / f"{s}.py").write_text(STANDIN)
        if isinstance(share, tuple):
            (box / "scripts" / "ptr_source.py").write_text(READER.format(text=share[0], status=share[1]))
        elif share != "missing":
            shutil.copy(ROOT / "scripts" / "ptr_source.py", box / "scripts" / "ptr_source.py")
            if share != "none":
                (box / "data" / "ptr.json").write_text(json.dumps(OFF if share == "off" else {**ON, "minutes": share}))
        for f in ("gh_output", "gh_env"):
            (box / f).write_text("")
        t0 = int(time.time())
        b = bin_dir(box, clock=t0 if clock else None)
        env = {"PATH": f"{b}:{TOOLS}", "HOME": str(box), "WCL_CLIENT_ID": "id", "WCL_CLIENT_SECRET": "secret",
               "WCL_QUOTA_FRACTION": "0.7", "WCL_MAX_SLEEP_S": "20", "PERIOD_MIN": period,
               "GITHUB_OUTPUT": str(box / "gh_output"), "GITHUB_ENV": str(box / "gh_env"),
               "STANDIN_fetch_ptr": fetch, "STANDIN_fetch_ptr_traits": trees, "STANDIN_build_ptr": build}
        if job_start:
            env["JOB_START"] = str(t0 - job_age_s)
        r = bash(runB, box, env, limit=60, shell=shell)
        read = lambda n: (box / n).read_text().splitlines() if (box / n).exists() else []       # noqa: E731
        cs = [json.loads(l) for l in read("calls.jsonl")]
        asked = {}
        for l in read("timeout.log"):       # -k 10 <seconds> python -u scripts/<name>.py [the script's own words]
            a = l.split()
            named = [w for w in a[3:] if w.endswith(".py")]
            asked[pathlib.Path(named[0] if named else a[-1]).stem] = int(a[2]) if len(a) > 2 and re.fullmatch(r"-?\d+", a[2]) else -1
        first = re.search(r"^test realm: (-?\d+)s on this step's clock \(a share of (\d+)s, ", r.stdout, re.M)
        res = types.SimpleNamespace(
            rc=r.returncode, started=[c["script"] for c in cs], warns=[l for l in r.stdout.splitlines() if l.startswith("::warning::")],
            saw=cs[0]["env"] if cs else {}, envs={c["script"]: c["env"] for c in cs}, argv={c["script"]: c["argv"] for c in cs},
            out=r.stdout, err=r.stderr, asked=asked,
            clean=(all(gone(c["pid"]) for c in cs) and (box / "gh_output").read_text() == "" and (box / "gh_env").read_text() == ""
                   and not any(v for c in cs for k, v in c["env"].items() if k.startswith("GITHUB_")) and not list(box.rglob("*pwned*"))),
            left=int(first.group(1)) if first else None, share=int(first.group(2)) if first else None,
            t0=t0, job=t0 - job_age_s, dates=[int(x) for x in read("date.log")], end=int(read("clock")[0]) if clock else None)
        RUNS.append(res)
        return res


def together(cases, workers=6):
    """Several runs of the step at once, each in its own folder; their results in the order given."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(lambda kw: collect_and_build(**kw), cases))


SLOW_READER = ("import pathlib, sys, time\n"
               "box = pathlib.Path(sys.argv[0]).resolve().parent.parent\n"
               "with (box / 'events.log').open('a') as fh:\n"
               "    fh.write(f'{time.time():.3f} reader start\\n')\n"
               "time.sleep(1.5)\nsys.stdout.write('480\\n')\n")
INT_WAIT, TERM_WAIT = 7.5, 2.5          # actions/runner's ProcessInvoker: SIGINT, 7.5 s, SIGTERM, 2.5 s, then the kill


def cancel_case(fetch="busy", trees="ok", build="ok", at="fetch_ptr"):
    """Run the step on the real `timeout` and cancel it as GitHub cancels a step: SIGINT to the step's shell alone
    (its pid; what the scripts run under `timeout` are in a process group of their own), up to 7.5 s for it to
    end, SIGTERM, up to 2.5 s, then SIGKILL of the shell. `at` is what is running when the cancel comes: the
    collector or the talent trees (after two of their requests), the build, or the reader of the share ("reader":
    a stand-in that takes 1.5 s). A stand-in in mode busy sends a request every 0.2 s and, told to stop, ends the
    one in hand, exports and exits; stubborn writes the signal down and carries on.

    The result: how the shell ended (itself, on a signal, or killed by the last SIGKILL) and when; the signals the script that was cancelled
    heard (the collector's when `at` is not a fetch); its requests more than one send's time after the first signal; whether it exported;
    when it exited; the scripts started; which of them were still running two seconds after the shell had gone (the prune and the save
    come next); the step's output."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        (box / "scripts").mkdir(); (box / "data").mkdir()
        for s in THREE:
            (box / "scripts" / f"{s}.py").write_text(STANDIN)
        if at == "reader":
            (box / "scripts" / "ptr_source.py").write_text(SLOW_READER)
        else:
            shutil.copy(ROOT / "scripts" / "ptr_source.py", box / "scripts" / "ptr_source.py")
            (box / "data" / "ptr.json").write_text(json.dumps({**ON, "minutes": S.MINUTES_DEFAULT}))
        b = bin_dir(box)            # `timeout` here hands over to the real one by exec: the step's $! is timeout itself
        env = {"PATH": f"{b}:{TOOLS}", "HOME": str(box), "WCL_CLIENT_ID": "id", "WCL_CLIENT_SECRET": "secret",
               "WCL_QUOTA_FRACTION": "0.7", "WCL_MAX_SLEEP_S": "20", "PERIOD_MIN": "60", "JOB_START": str(int(time.time()) - 300),
               "STANDIN_fetch_ptr": fetch, "STANDIN_fetch_ptr_traits": trees, "STANDIN_build_ptr": build}
        read = lambda n: (box / n).read_text().splitlines() if (box / n).exists() else []       # noqa: E731
        ev = lambda: [l.split(" ", 2) for l in read("events.log") if l.count(" ") >= 2]          # noqa: E731
        ready = {"fetch_ptr": lambda: sum(1 for e in ev() if e[1:] == ["fetch_ptr", "send"]) >= 2,
                 "fetch_ptr_traits": lambda: sum(1 for e in ev() if e[1:] == ["fetch_ptr_traits", "send"]) >= 2,
                 "build_ptr": lambda: any(json.loads(l)["script"] == "build_ptr" for l in read("calls.jsonl")),
                 "reader": lambda: any(e[1:] == ["reader", "start"] for e in ev())}[at]
        with open(box / "step.out", "w") as out:
            p = subprocess.Popen(["bash", "-e", "-c", runB], cwd=str(box), env=env, stdout=out, stderr=subprocess.STDOUT,
                                 start_new_session=True)
            t_wait = time.time()
            while time.time() - t_wait < 30 and not ready():
                time.sleep(0.05)
            t0 = time.time()
            os.kill(p.pid, signal.SIGINT)
            how = "itself"
            try:
                p.wait(INT_WAIT)
            except subprocess.TimeoutExpired:
                os.kill(p.pid, signal.SIGTERM)
                try:
                    p.wait(TERM_WAIT)
                except subprocess.TimeoutExpired:
                    os.kill(p.pid, signal.SIGKILL)
                    p.wait()
                    how = "killed"
            t_shell = time.time()
            if how == "itself" and p.returncode < 0:
                how = f"on signal {-p.returncode}"
            time.sleep(2.0)
            cs = [json.loads(l) for l in read("calls.jsonl")]
            left = [c["script"] for c in cs if not gone(c["pid"])]
            for c in cs:                # what the job's end would do ("Cleaning up orphan processes")
                try:
                    os.kill(c["pid"], signal.SIGKILL)
                except OSError:
                    pass
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
        e = ev()
        me = at if at in ("fetch_ptr", "fetch_ptr_traits") else "fetch_ptr"
        heard = [(float(t), w.split()[1]) for t, who, w in e if who == me and w.startswith("signal ")]
        sends = [float(t) for t, who, w in e if who == me and w == "send"]
        exits = [float(t) for t, who, w in e if who == me and w == "exit"]
        first = heard[0][0] if heard else None
        return types.SimpleNamespace(
            how=how, rc=p.returncode, shell_s=t_shell - t0, heard=[s for _, s in heard],
            sends_after=None if first is None else sum(1 for t in sends if t > first + 0.3),     # 0.3 s: one already decided on
            exported=any(who == me and w == "exported" for _, who, w in e),
            exit_before_shell=bool(exits) and exits[0] < t_shell, started=[c["script"] for c in cs], left=left,
            out=(box / "step.out").read_text())


BOTH = ["fetch_ptr", "build_ptr"]                  # a run in which the trees are not started
NO_COLLECTION = ["fetch_ptr_traits", "build_ptr"]   # a late hour: the collection skipped, the trees and the build
SKIPPED = "test realm: the collection is skipped this hour: "
NOT_TREES = "test realm: the talent trees are not looked at this hour: "


def trees_box(avail):
    """The --seconds the trees are started with when AVAIL seconds are left before the build's minute (None: not started)."""
    return min(avail - TREES_SPARE, TREES_MAX) if avail >= TREES_MIN else None


if not have("bash", "timeout", "date"):
    skipped.append("bash or GNU timeout: the collect-and-build step was not run")
else:
    r = collect_and_build()
    check(r.rc == 0 and r.started == THREE and not r.warns and r.clean,
          f"collect-and-build, the three scripts fine: the collector, the talent trees, then the build, no warning ({r.started})")
    check(r.share == STANDING and r.left is not None and STANDING + AFTER - 5 <= r.left <= STANDING + AFTER
          and r.asked.get("fetch_ptr") == r.left - BUILD and r.left - 5 <= r.asked.get("build_ptr", 0) <= r.left,
          f"at the standing share the clock has {STANDING + AFTER} s: the collector is given {STANDING + AFTER - BUILD} of them and the build all that is left "
          f"(share {r.share}, clock {r.left}, given {r.asked})")
    check(r.argv.get("fetch_ptr_traits") == ["--seconds", str(TREES_MAX)] and r.asked.get("fetch_ptr_traits") == TREES_MAX + TREES_GRACE
          and r.argv.get("fetch_ptr") == [] and r.argv.get("build_ptr") == [],
          f"between them the trees, with some {STANDING + AFTER - BUILD} s before the build's minute, are given their whole box: --seconds {TREES_MAX}, "
          f"and `timeout` {TREES_MAX + TREES_GRACE} s; the collector and the build are given no word after their names ({r.argv}, {r.asked})")
    check(r.saw.get("WCL_QUOTA_FRACTION") == "0.7" and r.saw.get("WCL_MAX_SLEEP_S") == "20" and r.saw.get("WCL_CLIENT_ID")
          and r.saw.get("JOB_START") == str(r.job) and r.saw.get("PERIOD_MIN") == "60" and not r.saw.get("GITHUB_OUTPUT") and not r.saw.get("GITHUB_ENV")
          and sorted(r.envs) == sorted(THREE) and all(e == r.saw for e in r.envs.values()),
          "a script sees the cap, the sleep cap, the secrets, and JOB_START and PERIOD_MIN for its own clock; neither the outputs file nor the environment "
          "file; and the three see the same")
    said = [l for l in r.err.splitlines() if l.endswith(": a word on stderr")]
    check(said == [f"{s}: a word on stderr" for s in THREE],
          f"what the scripts write on stderr reaches the step's log, the trees' too: a traceback is how a fault nobody foresaw is read ({said})")
    if have("dash"):
        d = collect_and_build(shell="dash")
        noise = [l for l in d.err.splitlines() if not l.endswith(": a word on stderr")]
        check(d.rc == 0 and d.started == THREE and not d.warns and d.clean and not noise and d.argv.get("fetch_ptr") == []
              and d.argv.get("fetch_ptr_traits") == ["--seconds", str(TREES_MAX)] and d.argv.get("build_ptr") == [],
              f"under dash too, the sh of ubuntu's runners, the step's text starts the three in order and the trees with their words: it is POSIX, as "
              f"it was before the trees, so it needs no shell but the one any runner has ({d.started}, {d.argv}, {d.warns or 'no warning'}, "
              f"{noise or 'nothing else on stderr'})")
    else:
        skipped.append("dash: the step's text was not run under sh")
    r = collect_and_build(fetch="exit1")
    check(r.rc == 0 and r.started == THREE and len(r.warns) == 1 and "the collector ended with exit 1 " in r.warns[0] and r.clean,
          "the collector failing is one warning; the trees and the build still run and the step is green")
    r = collect_and_build(fetch="exit3", build="exit7")
    check(r.rc == 0 and len(r.warns) == 2 and "the collector ended with exit 3 " in r.warns[0] and "the build ended with exit 7 " in r.warns[1] and r.clean,
          "both failing is two warnings and a green step")
    r = collect_and_build(scripts=())
    check(r.rc == 0 and r.started == [] and len(r.warns) == 3, "none of the three scripts in the checkout: three warnings, a green step")

    # the talent trees failing: one warning, and the build runs
    tf = together([{"trees": "exit3"}, {"trees": "warn"}, {"scripts": ("fetch_ptr", "build_ptr")}, {"fetch": "exit1", "trees": "exit3", "build": "exit7"}])
    r = tf[0]
    check(r.rc == 0 and r.started == THREE and len(r.warns) == 1 and "the talent trees' fetch ended with exit 3 " in r.warns[0] and r.clean
          and "build_ptr" in r.asked,
          f"the trees' fetch failing is one warning, its own; the build still runs and the step is green ({r.warns})")
    r = tf[1]
    check(r.rc == 0 and r.started == THREE and len(r.warns) == 1 and "its talent trees were not refreshed" in r.warns[0] and r.clean,
          f"a trees' fetch that says its fault itself and ends with 0, as the real one does, is that one line: the step adds none ({r.warns})")
    r = tf[2]
    check(r.rc == 0 and r.started == BOTH and len(r.warns) == 1 and "the talent trees' fetch ended with exit 2 " in r.warns[0] and r.clean,
          f"scripts/fetch_ptr_traits.py missing from the checkout: one warning, and the build runs ({r.warns})")
    r = tf[3]
    check(r.rc == 0 and r.started == THREE and len(r.warns) == 3 and "the collector ended with exit 1 " in r.warns[0]
          and "the talent trees' fetch ended with exit 3 " in r.warns[1] and "the build ended with exit 7 " in r.warns[2] and r.clean,
          "all three failing is three warnings, in their order, and a green step")

    # the collection's share, however it is asked
    asks = [("the switch names 40 minutes", 40, 2400), ("45, the most it may", 45, 2700), ("600, more than it may", 600, 2700), ("one minute", 1, 60),
            ("half a minute, less than it may", 0.5, 60), ("8.5 minutes", 8.5, 510), ("the switch is off", "off", STANDING), ("there is no switch", "none", STANDING),
            ("scripts/ptr_source.py is missing", "missing", STANDING), ("it raises", ("", 1), STANDING), ("it prints nothing", ("", 0), STANDING),
            ("it prints a word", ("soon\n", 0), STANDING), ("59", ("59\n", 0), STANDING), ("2701", ("2701\n", 0), STANDING), ("0", ("0\n", 0), STANDING),
            ("a number of 23 digits", ("9" * 23 + "\n", 0), STANDING), ("0480", ("0480\n", 0), STANDING), ("-480", ("-480\n", 0), STANDING),
            ("480.0", ("480.0\n", 0), STANDING), ("two lines", ("900\n1200\n", 0), STANDING), ("900 and a failing status", ("900\n", 1), STANDING),
            ("a command after the number", ("480; echo x > pwned\n", 0), STANDING), ("a command in place of it", ("$(echo x > pwned)\n", 0), STANDING),
            ("60 itself", ("60\n", 0), 60), ("2700 itself", ("2700\n", 0), 2700), ("1234", ("1234\n", 0), 1234)]
    got = together([{"share": a[1], "job_start": False, "period": ""} for a in asks])
    wrong = [f"{a[0]}: share {g.share}, the collector given {g.asked.get('fetch_ptr')}, exit {g.rc}, started {g.started}" for a, g in zip(asks, got)
             if not (g.rc == 0 and g.share == a[2] and g.left == a[2] + AFTER and g.asked.get("fetch_ptr") == a[2] + AFTER - BUILD
                     and g.started == THREE and not g.warns and g.clean)]
    check(not wrong, f"the share, asked {len(asks)} ways: a whole number of seconds from {SHARE_MIN} to {SHARE_MAX} is taken (the switch's 40 minutes are 2400 s, the "
                     f"collector is then given {2400 + AFTER - BUILD}); a reader that is missing, raises, or prints anything else is {STANDING} s, a green step and the "
                     f"three scripts run ({'; '.join(wrong) or 'all as expected'})")

    # a late hour: the slot bounds the clock, whatever the share
    late = together([{"job_age_s": 50 * 60 + 30}, {"job_age_s": 49 * 60 + 30}, {"job_age_s": 53 * 60, "clock": True}, {"job_age_s": 54 * 60 + 30},
                     {"job_age_s": 50 * 60 + 30, "share": 40}, {"period": "15", "job_age_s": 6 * 60}, {"period": "15", "job_age_s": 4 * 60},
                     {"period": "", "job_start": False}, {"period": "soon", "job_age_s": 53 * 60}])
    r = late[0]
    check(r.rc == 0 and r.started == NO_COLLECTION and not r.warns and r.clean and SKIPPED in r.out and "fetch_ptr" not in r.asked,
          f"50 and a half minutes into an hourly job, {r.left} s on the clock: the collection is skipped, which a plain line says, and the build runs, "
          f"the trees before it ({r.started})")
    r = late[1]
    check(r.rc == 0 and r.started == THREE and r.asked.get("fetch_ptr") == r.left - BUILD and 325 <= r.left <= 330,
          f"49 and a half minutes in, {r.left} s on the clock: the collection still starts, given {r.asked.get('fetch_ptr')} s")
    r = late[2]
    check(r.rc == 0 and r.started == NO_COLLECTION and not r.warns and SKIPPED in r.out and r.left == 2 * 60
          and r.argv.get("fetch_ptr_traits") == ["--seconds", str(TREES_MIN - TREES_SPARE)] and r.asked.get("build_ptr") == 2 * 60 - 1,
          f"53 minutes in, two minutes on the clock: no collection; the trees, with {TREES_MIN} s before the build's minute, get the least box, "
          f"{TREES_MIN - TREES_SPARE} s; then the build, given what is left ({r.argv.get('fetch_ptr_traits')}, the build given {r.asked.get('build_ptr')} s)")
    r = late[3]
    check(r.rc == 0 and r.started == [] and not r.warns and SKIPPED in r.out and NOT_TREES in r.out and "test realm: not built this run: " in r.out,
          "54 and a half minutes in: no script starts, each says so in a plain line, and that is not a warning")
    r = late[4]
    check(r.rc == 0 and r.started == NO_COLLECTION and r.share == 2400 and r.left <= 270,
          f"the same late hour with a share of 2400 s: the slot bounds the clock all the same ({r.left} s), no collection (share {r.share}, "
          f"exit {r.rc}, started {r.started}{'' if r.rc == 0 and r.share == 2400 else '; stderr: ' + r.err.strip()[-300:]})")
    r = late[5]
    check(r.rc == 0 and r.started == NO_COLLECTION, "under a 15-minute burst, 6 minutes in: no collection (it would overrun the next slot)")
    r = late[6]
    check(r.rc == 0 and r.started == THREE and r.left <= 360 and r.asked.get("fetch_ptr") == r.left - BUILD and r.saw.get("PERIOD_MIN") == "15",
          f"under the same burst 4 minutes in: a collection, given {r.asked.get('fetch_ptr')} of the {r.left} s before the slot's margin, and told "
          f"the burst's own period ({r.saw.get('PERIOD_MIN')})")
    r = late[7]
    check(r.rc == 0 and r.started == THREE and r.left == STANDING + AFTER,
          "with no JOB_START and no period in the environment the step still runs the three, on the share's clock alone")
    r = late[8]
    check(r.rc == 0 and r.started == THREE and r.left == STANDING + AFTER and "a run every 240 min" in r.out,
          "a period that is not a number is taken as 240 minutes, as before: 53 minutes in, the job's limit does not bind the clock yet")

    # the trees' box at every edge of its rule, on the fast clock, where every figure is exact. Each case is a minute of an
    # hourly job, in seconds, and the AVAIL it leaves the trees: with under 300 s on the clock the collection is skipped and
    # AVAIL is the clock less the build's minute; from 300 s on the collector runs first, and costs the fast clock its 1 s.
    EDGES = [(3181, 59), (3180, 60), (3179, 61), (3001, 239), (3000, 239), (2970, 269), (2969, 270), (2968, 271), (300, 779)]
    eg = together([{"clock": True, "job_age_s": age} for age, _ in EDGES], workers=9)
    wrong = []
    for (age, avail), r in zip(EDGES, eg):
        bx = trees_box(avail)
        clock_s = min(60 * 60 - SLOT_MARGIN - age, STANDING + AFTER)        # the step's clock at the hourly period, from that minute
        collected = clock_s - BUILD >= ROOM_MIN
        want = (["fetch_ptr"] if collected else []) + (["fetch_ptr_traits"] if bx else []) + ["build_ptr"]
        fine = (avail == clock_s - BUILD - (1 if collected else 0)          # the case table itself
                and r.rc == 0 and not r.warns and r.clean and r.left == clock_s and r.started == want)
        if bx:
            fine = fine and r.argv.get("fetch_ptr_traits") == ["--seconds", str(bx)] and r.asked.get("fetch_ptr_traits") == bx + TREES_GRACE
        else:
            fine = fine and f"{NOT_TREES}{avail}s left before the build's minute" in r.out and "fetch_ptr_traits" not in r.asked
        fine = fine and r.asked.get("build_ptr") == avail + BUILD - (1 if bx else 0)       # the trees, ending by themselves, cost 1 s
        if not fine:
            wrong.append(f"AVAIL {avail}: started {r.started}, given {r.argv.get('fetch_ptr_traits')} and {r.asked}, exit {r.rc}, {len(r.warns)} warnings")
    check(not wrong, f"the trees' box is min(AVAIL - {TREES_SPARE}, {TREES_MAX}) at every edge of the rule, AVAIL being read after the collector: "
                     f"{', '.join(f'{a} -> {trees_box(a)}' for _, a in EDGES)}; under {TREES_MIN} s a plain line says how many, and the build is given what "
                     f"the trees left ({'; '.join(wrong) or 'all as expected'})")

    # a collector that ends by itself late, on the fast clock (mode took<N>: it uses N of the clock's seconds). Above, one that ends by itself
    # costs 1 s, so a box counted from the step's start would be 1 s off; here it would be hundreds. Each case: the share in minutes, a minute of
    # an hourly job in seconds, the seconds the collector takes, and the trees' mode.
    TOOK = ([(S.MINUTES_DEFAULT, 300, 700, t) for t in ("ok", "hang", "deaf")] + [(S.MINUTES_DEFAULT, 300, 730, "ok")]
            + [(40, 300, 2600, t) for t in ("ok", "hang", "deaf")])
    tk = together([{"clock": True, "share": m, "job_age_s": age, "fetch": f"took{took}", "trees": t} for m, age, took, t in TOOK], workers=7)
    wrong, seen = [], []
    for (m, age, took, t), r in zip(TOOK, tk):
        clock_s = min(60 * 60 - SLOT_MARGIN - age, int(m * 60) + AFTER)
        avail = clock_s - took - BUILD                                          # read after the collector, before the build's minute
        bx = trees_box(avail)
        spent = 0 if bx is None else 1 if t == "ok" else bx + TREES_GRACE + (KILL if t == "deaf" else 0)
        seen.append(f"{took} s of {clock_s}: AVAIL {avail}, " + (f"box {bx}, the build given {clock_s - took - spent} s ({t})" if bx else
                                                                   f"no trees, the build given {clock_s - took} s"))
        fine = (r.rc == 0 and r.clean and r.left == clock_s and r.asked.get("fetch_ptr") == clock_s - BUILD
                and r.dates == [r.t0, r.t0 + took, r.t0 + took + spent] and r.asked.get("build_ptr") == clock_s - took - spent
                and r.end == r.t0 + took + spent + 1)
        if bx is None:
            fine = fine and r.started == BOTH and not r.warns and f"{NOT_TREES}{avail}s left before the build's minute" in r.out
        else:
            fine = (fine and r.started == THREE and r.argv.get("fetch_ptr_traits") == ["--seconds", str(bx)] and r.asked.get("fetch_ptr_traits") == bx + TREES_GRACE
                    and len(r.warns) == (0 if t == "ok" else 1) and all(f"the talent trees' fetch ended with exit {137 if t == 'deaf' else 124} " in w for w in r.warns))
        if not fine:
            wrong.append(f"{took} s, trees {t}: started {r.started}, given {r.argv.get('fetch_ptr_traits')} and {r.asked}, clock read {[d - r.t0 for d in r.dates]}, "
                         f"over {r.end - r.t0 if r.end else '?'} s, {len(r.warns)} warnings, exit {r.rc}")
    check(not wrong, f"a collector that ends by itself late leaves the trees a box counted from the clock as it then stands, not as it stood when the step "
                     f"began: {'; '.join(dict.fromkeys(seen))}; with under {TREES_MIN} s a plain line says so ({'; '.join(wrong) or 'all as expected'})")

    # scripts that hang, on the fast clock: each case reads the step's own figures exactly (bin_dir)
    hung = together([{"clock": True, "fetch": "hang", "build": "hang"},                                       # 0 share 480
                     {"clock": True, "fetch": "hang", "build": "hang", "share": 40},                          # 1 share 2400
                     {"clock": True, "fetch": "hang", "share": 40},                                           # 2 share 2400, a build that is fine
                     {"clock": True, "fetch": "hang", "build": "hang", "share": 40, "job_age_s": 20 * 60},    # 3 share 2400 in a late hour
                     {"clock": True, "fetch": "hang", "build": "hang", "job_age_s": 45 * 60},                 # 4 share 480 in a late hour
                     {"clock": True, "build": "hang", "job_age_s": 43 * 60},                                  # 5 a build that hangs late
                     {"clock": True, "fetch": "hang", "build": "hang", "job_age_s": 50 * 60},                 # 6 the latest start of a collection
                     {"clock": True, "fetch": "deaf", "build": "hang"},                                       # 7 share 480, a collector that does not go
                     {"clock": True, "fetch": "deaf", "share": 40}], workers=9)                               # 8 share 2400, the same
    for i, share in ((0, STANDING), (1, 2400)):
        r = hung[i]
        stop = share + AFTER - BUILD
        check(r.rc == 0 and r.started == BOTH and r.clean and r.share == share and len(r.warns) == 2 and "the collector ended with exit 124 " in r.warns[0]
              and r.asked.get("fetch_ptr") == stop and r.dates == [r.t0, r.t0 + stop, r.t0 + stop]
              and f"{NOT_TREES}0s left before the build's minute" in r.out,
              f"share {share}, a collector that hangs: this step's clock stops it at start + share + {AFTER - BUILD} s "
              f"({r.dates[-1] - r.t0 if r.dates else '?'} s after the step began), with a warning, and it is gone; that leaves nothing before the "
              f"build's minute, so the trees are not started, which a plain line says (the clock read there and again for the build: {r.dates})")
        check(r.asked.get("build_ptr") == BUILD and "the build ended with exit 124 " in (r.warns[1:] or [""])[0] and r.end == r.t0 + share + AFTER,
              f"share {share}: the build still gets its {BUILD} s (given {r.asked.get('build_ptr')}); hanging too, it is stopped with the clock, "
              f"{r.end - r.t0} s after the step began")
    r = hung[2]
    check(r.rc == 0 and r.started == BOTH and r.clean and len(r.warns) == 1 and "the collector ended with exit 124 " in r.warns[0]
          and r.asked.get("build_ptr") == BUILD and r.end == r.t0 + 2400 + AFTER - BUILD + 1,
          f"share 2400, a collector that hangs and a build that is fine: the build runs in its {BUILD} s, one warning ({r.end - r.t0} s in all)")
    for i, share, age in ((3, 2400, 20), (4, STANDING, 45)):
        r = hung[i]
        slot = r.job + 60 * 60 - SLOT_MARGIN
        check(r.rc == 0 and r.started == BOTH and r.clean and r.share == share and r.left == slot - r.t0 < share + AFTER
              and r.asked.get("fetch_ptr") == slot - r.t0 - BUILD and r.asked.get("build_ptr") == BUILD and r.end == slot,
              f"share {share} in a late hour ({age} minutes in): the slot bounds the clock; the hung collector is stopped {BUILD} s before it, the build "
              f"gets its {BUILD} s, and the step ends {(r.end - r.job) / 60:g} minutes into the job: JOB_START + the period less {SLOT_MARGIN} s")
    r = hung[5]
    check(r.rc == 0 and r.started == THREE and len(r.warns) == 1 and "the build ended with exit 124 " in r.warns[0] and r.clean
          and r.end == r.job + 60 * 60 - SLOT_MARGIN,
          f"a build that hangs in a late hour is stopped five minutes before the next slot, minute {(r.end - r.job) / 60:g} "
          f"({r.end - r.t0} s after the step began 43 minutes in)")
    r = hung[6]
    check(r.rc == 0 and r.started == BOTH and r.clean and r.left == ROOM_MIN + BUILD and r.asked.get("fetch_ptr") == ROOM_MIN
          and r.asked.get("build_ptr") == BUILD and r.end == r.job + 60 * 60 - SLOT_MARGIN,
          f"the latest start of a collection, {ROOM_MIN} s of its own (minute 50 of an hourly job): a collector that then hangs is stopped at {ROOM_MIN} s, "
          f"the build gets its {BUILD} s, and the step ends at the slot's margin")
    for i, share in ((7, STANDING), (8, 2400)):
        r = hung[i]
        stop = share + AFTER - BUILD
        check(r.rc == 0 and r.started == ["fetch_ptr"] and r.clean and len(r.warns) == 1 and "the collector ended with exit 137 " in r.warns[0]
              and r.dates == [r.t0, r.t0 + stop + KILL, r.t0 + stop + KILL] and "build_ptr" not in r.asked and "fetch_ptr_traits" not in r.asked
              and f"{NOT_TREES}{-KILL}s left before the build's minute" in r.out
              and f"test realm: not built this run: {BUILD - KILL}s left on the clock" in r.out and r.end == r.t0 + stop + KILL,
              f"share {share}, a collector that does not go when told (ours ends the request in hand and exports first): killed {KILL} s later, "
              f"{r.dates[-1] - r.t0 if r.dates else '?'} s in. That leaves {BUILD - KILL} s, under the build's {BUILD}: neither the trees nor this hour's "
              f"build is started, each says so in a plain line, and the step ends there, inside its clock")

    # a period over 75 minutes (2 h, 4 h, or none that can be read, which is 240): the job's own limit bounds the step
    edge = CAP * 60 - SLOT_MARGIN                       # minute 70 of the job, in seconds
    longp = [("240", age, "hang", "hang") for age in (50, 57, 60, 65, 67, 69, 72)] + [(p, age, "hang", "hang") for p in ("120", "") for age in (57, 67)]
    longp += [("240", 60, "deaf", "ok"), ("240", 67, "hang", "deaf"), ("120", 57, "deaf", "deaf")]
    endsl = together([{"clock": True, "fetch": f, "build": b, "period": p, "job_age_s": age * 60} for p, age, f, b in longp], workers=8)
    past = [f"period {p or 'none'}, from minute {age}, {f}/{b}: over at minute {(e.end - e.job) / 60 if e.end else '?'}, exit {e.rc}, clean {e.clean}, "
            f"started {e.started}, told {e.saw.get('PERIOD_MIN')}" for (p, age, f, b), e in zip(longp, endsl)
            if not (e.rc == 0 and e.clean and e.end is not None
                    and e.end - e.job <= max(edge + (KILL if b == "deaf" else 0), age * 60)
                    and (age * 60 < edge or e.started == [])
                    and (not e.started or e.saw.get("PERIOD_MIN") == str(CAP)))]
    check(not past, f"at a period of 4 or 2 hours, or none that can be read, the step is over by minute {edge // 60} of the job from whichever minute it "
                    f"starts ({KILL} s later for a build that ignores the stop), it starts nothing from minute {edge // 60} on, and the scripts are told "
                    f"the period was {CAP} minutes, in {len(longp)} runs{': ' + '; '.join(past) if past else ''}")
    r = endsl[longp.index(("240", 67, "hang", "hang"))]
    bx = trees_box(edge - 67 * 60 - BUILD)
    check(r.rc == 0 and r.left == edge - 67 * 60 and r.started == NO_COLLECTION and SKIPPED in r.out
          and r.argv.get("fetch_ptr_traits") == ["--seconds", str(bx)] and r.asked.get("fetch_ptr_traits") == bx + TREES_GRACE
          and r.asked.get("build_ptr") == edge - 67 * 60 - 1 and r.end == r.job + edge and r.saw.get("PERIOD_MIN") == str(CAP),
          f"the case of the finding, a 4-hour period and the step 67 minutes into the job: {r.left} s on its clock, so no collection; the trees get "
          f"a box of {bx} s of the {edge - 67 * 60 - BUILD} before the build's minute; the build is given what is left and stopped with the clock at minute "
          f"{(r.end - r.job) / 60:g}; before, the step's clock ran to minute 81, past the job's {JOB_LIMIT}")
    r = endsl[longp.index(("240", 60, "hang", "hang"))]
    check(r.rc == 0 and r.started == BOTH and r.asked.get("fetch_ptr") == edge - 3600 - BUILD and r.asked.get("build_ptr") == BUILD
          and r.end == r.job + edge and r.saw.get("PERIOD_MIN") == str(CAP),
          f"60 minutes into a 4-hour job: the collector is given {r.asked.get('fetch_ptr')} s and told PERIOD_MIN={r.saw.get('PERIOD_MIN')} (so its own "
          f"clock sends nothing after minute {CAP - 8} and starts nothing after minute {CAP - 18}), the build its {BUILD} s, and the step ends at minute "
          f"{(r.end - r.job) / 60:g}")

    # at the standing share the step is over by start + 840 s, whatever the collector does
    combos = [(f, b) for f in ("ok", "exit1", "hang", "deaf") for b in ("ok", "exit7", "hang")] + [(f, "deaf") for f in ("ok", "hang", "deaf")]
    ends = together([{"clock": True, "fetch": f, "build": b} for f, b in combos], workers=8)
    past = [f"{f}/{b}: exit {e.rc}, {e.end - e.t0 if e.end else '?'} s" for (f, b), e in zip(combos, ends)
            if not (e.rc == 0 and e.clean and e.end is not None and e.end - e.t0 <= STANDING + AFTER + (KILL if b == "deaf" else 0))]
    told = sorted({e.end - e.t0 for (f, b), e in zip(combos, ends) if b != "deaf" and e.end})
    deaf = sorted({e.end - e.t0 for (f, b), e in zip(combos, ends) if b == "deaf" and e.end})
    check(not past and told and max(told) == STANDING + AFTER and deaf and max(deaf) == STANDING + AFTER + KILL,
          f"at the standing {STANDING} s the step is over by start + {STANDING + AFTER} s in all {len(combos) - 3} runs of a collector that is fine, fails, "
          f"hangs or does not go when told, beside a build that goes when told (over after {told} s); a build that ignores the stop is killed {KILL} s past "
          f"the clock, as before this change (over after {deaf} s){': ' + '; '.join(past) if past else ''}")

    # trees that hang, or do not go when told, on the fast clock: `timeout` stops them their box + 15 s after they began (and kills
    # those that do not go 10 s later), and the build is still given 65 s or more: at the least box, mid-way, at the cap's edge, and
    # at the standing share. Each case: a minute of an hourly job in seconds, and the AVAIL it leaves the trees (as above).
    STUCK = [(age, avail, t, b) for age, avail in ((3180, 60), (3001, 239), (2969, 270), (300, 779)) for t in ("hang", "deaf") for b in ("ok", "hang")]
    st = together([{"clock": True, "job_age_s": age, "trees": t, "build": b} for age, _, t, b in STUCK], workers=8)
    wrong, least = [], []
    for (age, avail, t, b), r in zip(STUCK, st):
        bx = trees_box(avail)
        clock_s = min(60 * 60 - SLOT_MARGIN - age, STANDING + AFTER)
        spent = bx + TREES_GRACE + (KILL if t == "deaf" else 0)            # what the trees cost the clock
        given = avail + BUILD - spent                                       # what it then has for the build
        cost = 1 if clock_s - BUILD >= ROOM_MIN else 0                      # the collector that ran first, ending by itself
        warns_want = [f"the talent trees' fetch ended with exit {137 if t == 'deaf' else 124} "] + (["the build ended with exit 124 "] if b == "hang" else [])
        least.append(given)
        if not (r.rc == 0 and r.clean and r.left == clock_s and r.started == (["fetch_ptr"] if cost else []) + NO_COLLECTION
                and r.argv.get("fetch_ptr_traits") == ["--seconds", str(bx)] and r.asked.get("fetch_ptr_traits") == bx + TREES_GRACE
                and r.asked.get("build_ptr") == given and len(r.warns) == len(warns_want) and all(w in x for w, x in zip(warns_want, r.warns))
                and r.end == r.t0 + cost + spent + (given if b == "hang" else 1) <= r.t0 + clock_s):
            wrong.append(f"AVAIL {avail}, trees {t}, build {b}: started {r.started}, given {r.asked}, warnings {r.warns}, over {r.end - r.t0 if r.end else '?'} "
                         f"s after it began of {r.left}, exit {r.rc}")
    check(not wrong and min(least) == BUILD + TREES_SPARE - TREES_GRACE - KILL,
          f"talent trees that hang are stopped {TREES_GRACE} s after their box, and trees that do not go when told are killed {KILL} s after that, "
          f"with one warning that says 124 or 137; the build is still given {min(least)} s or more (given {sorted(set(least))} in {len(STUCK)} runs), and a "
          f"build that hangs too ends with the clock{': ' + '; '.join(wrong) if wrong else ''}")
    lost = [f"AVAIL {avail}, trees {t}, build {b}" for (age, avail, t, b), r in zip(STUCK, st) if "fetch_ptr_traits: waiting, this line not flushed" not in r.out]
    check(not lost, f"what the scripts print reaches the step's log as they print it (python -u): the lines of trees that the clock stops or kills are "
                    f"not lost with them ({', '.join(lost) or f'in all {len(STUCK)} runs'})")

    # the whole step ends inside its clock whatever its three scripts do: at the hourly period (the standing share from minute 5, and
    # 53 minutes in, where the trees get their least box) and at a 4-hour period 67 minutes in, so by minute 70 of the job
    GRID = ([("60", 5, "ok", t, b) for t in ("ok", "exit3", "hang", "deaf") for b in ("ok", "hang", "deaf")]
            + [("60", 5, f, "deaf", b) for f in ("hang", "deaf") for b in ("ok", "hang", "deaf")]
            + [(p, age, "ok", t, b) for p, age in (("60", 53), ("240", 67)) for t in ("ok", "exit3", "hang", "deaf") for b in ("ok", "hang", "deaf")])
    gr = together([{"clock": True, "period": p, "job_age_s": age * 60, "fetch": f, "trees": t, "build": b} for p, age, f, t, b in GRID], workers=8)
    past = []
    for (p, age, f, t, b), e in zip(GRID, gr):
        clock_s = min(min(int(p), CAP) * 60 - SLOT_MARGIN - age * 60, STANDING + AFTER)
        fine = (e.rc == 0 and e.clean and e.left == clock_s and e.end is not None
                and e.end - e.t0 <= clock_s + (KILL if b == "deaf" else 0)
                and (f == "deaf" or (e.started[-1:] == ["build_ptr"] and e.asked.get("build_ptr", 0) >= BUILD))
                and (p == "60" or (e.end - e.job <= edge + (KILL if b == "deaf" else 0) and e.saw.get("PERIOD_MIN") == str(CAP))))
        if not fine:
            past.append(f"period {p}, minute {age}, {f}/{t}/{b}: exit {e.rc}, over {e.end - e.t0 if e.end else '?'} s after it began of {e.left}, "
                        f"started {e.started}, the build given {e.asked.get('build_ptr')}")
    check(not past, f"the whole step ends inside its clock in {len(GRID)} runs of collector, trees and build each fine, failing, hanging or not going when "
                    f"told: at the hourly period from minute 5 (840 s) and from minute 53 (120 s), and at a 4-hour period from minute 67, by minute "
                    f"{edge // 60} of the job ({KILL} s later only for a build that ignores the stop); the build always gets its {BUILD} s but after a "
                    f"collector that does not go{': ' + '; '.join(past) if past else ''}")

    # a cancel, as GitHub cancels a step: the scripts hear it, and nothing of the step runs on into the save
    CANCELS = [{"fetch": "busy"}, {"fetch": "stubborn"}, {"fetch": "ok", "build": "hang", "at": "build_ptr"}, {"at": "reader"},
               {"fetch": "ok", "trees": "busy", "at": "fetch_ptr_traits"}, {"fetch": "ok", "trees": "stubborn", "at": "fetch_ptr_traits"}]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CANCELS)) as ex:
        cx = list(ex.map(lambda kw: cancel_case(**kw), CANCELS))
    NOTE = "test realm: this run is being cancelled; what the collector journaled is kept, and the build is not started"
    NOTE_TREES = "test realm: this run is being cancelled; the build is not started"
    r = cx[0]       # SIGTERM once or twice: `timeout` sends it to the script and again to its process group
    check(r.heard and set(r.heard) == {"15"} and r.sends_after == 0 and r.exported and r.exit_before_shell and r.how == "itself" and r.rc == 0
          and r.shell_s < INT_WAIT and r.started == ["fetch_ptr"] and not r.left and NOTE in r.out,
          f"a cancel while the collector runs: it hears SIGTERM ({r.heard}), sends nothing more ({r.sends_after} after it), exports and ends; "
          f"the shell then ends by itself ({r.how}, exit {r.rc}, {r.shell_s:.1f} s after the SIGINT), starts neither the trees nor the build "
          f"({r.started}), and nothing of the step is left running when the journals are saved ({r.left or 'none'})")
    r = cx[1]
    check(r.heard and set(r.heard) == {"15"} and not r.exported and r.started == ["fetch_ptr"] and not r.left
          and INT_WAIT <= r.shell_s <= INT_WAIT + TERM_WAIT + 1,
          f"a cancel while a collector that does not go when told runs: it hears it ({r.heard}), and `timeout` kills it {KILL} s later, as GitHub "
          f"kills the shell; no trees, no build, and nothing is left running two seconds after ({r.left or 'none'}; the shell {r.how}, {r.shell_s:.1f} s)")
    r = cx[2]
    said = re.findall(r"the build ended with exit (\d+) ", r.out)
    check(r.how == "itself" and r.rc == 0 and r.shell_s < INT_WAIT and r.started == THREE and not r.left and said in (["143"], ["130"]),
          f"a cancel while the build runs: it stops at once, which a warning says with a signal's status ({said}: 143 when the shell sees the "
          f"build's own end, 130 when the build is gone before it looks), and the shell ends by itself ({r.how}, exit {r.rc}, {r.shell_s:.1f} s); "
          f"nothing left running ({r.left or 'none'})")
    r = cx[3]
    check(r.how == "itself" and r.rc == 0 and r.started == [] and NOTE in r.out and not r.left,
          f"a cancel before the collector starts (while the share is read): no script is started, a plain line says so, and the shell "
          f"ends by itself ({r.how}, exit {r.rc}, {r.shell_s:.1f} s; started {r.started})")
    r = cx[4]
    check(r.heard and set(r.heard) == {"15"} and r.sends_after == 0 and r.exported and r.exit_before_shell and r.how == "itself" and r.rc == 0
          and r.shell_s < INT_WAIT and r.started == ["fetch_ptr", "fetch_ptr_traits"] and not r.left and NOTE_TREES in r.out and NOTE not in r.out,
          f"a cancel while the talent trees are fetched: they hear SIGTERM ({r.heard}), ask nothing more ({r.sends_after} after it) and end; the "
          f"shell then ends by itself ({r.how}, exit {r.rc}, {r.shell_s:.1f} s after the SIGINT), starts no build ({r.started}), which a plain line "
          f"says, and nothing is left running ({r.left or 'none'})")
    r = cx[5]
    check(r.heard and set(r.heard) == {"15"} and not r.exported and r.started == ["fetch_ptr", "fetch_ptr_traits"] and not r.left
          and INT_WAIT <= r.shell_s <= INT_WAIT + TERM_WAIT + 1,
          f"a cancel while trees that do not go when told are fetched: they hear it ({r.heard}), and `timeout` kills them {KILL} s later, as GitHub "
          f"kills the shell; no build, and nothing is left running two seconds after ({r.left or 'none'}; the shell {r.how}, {r.shell_s:.1f} s)")

    # the step never fails: `continue-on-error` is the backstop, not the means
    rcs = sorted({str(x.rc) for x in RUNS})
    check(len(RUNS) > 100 and rcs == ["0"],
          f"in all {len(RUNS)} runs of the step above, whatever its three scripts did (fine, failing, missing, hanging, not going when told, on every "
          f"clock), its own exit status was 0 ({', '.join(rcs)})")

# ---- 8. the daily commit ------------------------------------------------------------------------------------------------
commit = step("Commit the export (daily)").get("run", "")
ADD = "git add data/ptr 2>/dev/null || true"
m = re.search(r'^PTR_BIG=""\n.*?^fi\n', commit, re.S | re.M)
too_big = [l for l in commit.splitlines() if l.startswith("too_big() {")]
check(commit.count(ADD) == 1 and refresh_text.count("git add data/ptr") == 1 and S.SEED_DIR.relative_to(S.ROOT).as_posix() == "data/ptr",
      "the daily commit stages the test realm's seed folder with one guarded line, the folder scripts/ptr_source.py names")
check(bool(m) and ADD in m.group(0) and "too_big" in m.group(0) and len(too_big) == 1
      and where(commit, "too_big() {") < m.start() < where(commit, "git diff --cached --quiet"),
      "that line stands inside the step's 95 MB rule, after too_big() is defined and before the commit is decided")
check(where(commit, ADD) < where(commit, "git push origin HEAD:") < float("inf") and "SEED_FLOOR=50000\n" in commit,
      "the push it must never break comes after it; the live seed floor is where it was")
seed_note = commit[commit.find("# The test realm's recovery seed"):where(commit, 'PTR_BIG=""')] if "# The test realm's recovery seed" in commit else ""
flat_note = " ".join(l.strip().lstrip("#").strip() for l in seed_note.splitlines())
check(all(t in flat_note for t in ("Nothing but this daily export commits under data/ptr", "retired by its switch (data/ptr.json) alone",
                                   "never by removing the folder", "skips its WHOLE export, the live CSV and done-set with it, until the next run",
                                   "while the switch is on the collector writes it again")),
      "beside those lines the step says that nothing but this daily export commits under data/ptr and that the test realm is retired by its "
      "switch alone: a commit there landing mid-run costs that run its whole export, and while the switch is on the folder comes back")
SEEDS = [n for n, _ in S.SEED_FILES]
BRANCH = "claude/wow-mythic-dashboard-jv235l"


def replay_case(move):
    """The WHOLE daily commit step, as a commit_export dispatch runs it (so it asks GitHub's API nothing), in a
    checkout at depth 1 of a throwaway branch on this machine (file:// only; a stand-in curl would say if it were
    ever called). The branch holds the live files and the seed; the run's hour rewrites the live CSV and two seed
    files; then `move` lands on the branch before the step: None, "page" (an edit of site/index.html), "seed" (a
    hand commit of data/ptr/done.txt.gz) or "removed" (data/ptr deleted). Afterwards the NEXT run, checked out from
    the branch as it then stands, runs the step too. [(exit, the branch tip's subject, this run's CSV on the
    branch?, output)] for the run and the next."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        b = box / "bin"
        b.mkdir()
        shim(b / "curl", f'#!/bin/sh\necho "$*" >> "{box}/curl.log"\nexit 7\n')
        genv = {"PATH": f"{b}:{TOOLS}", "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        git = lambda cwd, *a: subprocess.run(["git", *a], cwd=str(cwd), env=genv, capture_output=True, text=True, check=True).stdout   # noqa: E731
        put = lambda d, files: [((d / k).parent.mkdir(parents=True, exist_ok=True), (d / k).write_bytes(v)) for k, v in files.items()]  # noqa: E731
        origin = box / "origin.git"
        git(box, "init", "-q", "--bare", str(origin))
        git(origin, "config", "uploadpack.allowFilter", "true")
        work = box / "w"
        git(box, "init", "-q", "-b", BRANCH, str(work))
        live = {"data/mythic_runs.csv.gz": gzip.compress(b"csv 0", mtime=0), "data/keystone_times.json": b"{}",
                "data/rio_scores.csv.gz": gzip.compress(b"rio", mtime=0), "data/ptr.json": b'{"enabled": true}',
                "data/checkpoints/summaries_done.txt.gz": gzip.compress(b"d", mtime=0), "site/index.html": b"<html>v1</html>"}
        put(work, {**live, **{f"data/ptr/{n}": gzip.compress(f"{n} v1".encode(), mtime=0) for n in SEEDS}})
        git(work, "add", "-A")
        git(work, "commit", "-qm", "the branch, its seed committed")
        git(work, "push", "-q", str(origin), BRANCH)
        step_text = (step("Commit the export (daily)").get("run", "").replace("${{ inputs.commit_export == true && '1' || '' }}", "1")
                     .replace("${{ github.token }}", "x").replace("${{ github.repository }}", "st331/wowlogs").replace("${{ github.ref_name }}", BRANCH))
        results = []
        for n, mv in enumerate((move, None)):
            run = box / f"run{n}"
            git(box, "clone", "-q", "--depth", "1", "--branch", BRANCH, f"file://{origin}", str(run))
            csv = gzip.compress(f"csv of run {n}".encode(), mtime=0)
            put(run, {"data/mythic_runs.csv.gz": csv, "data/keystone_times.json": f'{{"run": {n}}}'.encode(),
                      "data/processed/summaries_done.txt": b"x\ny\n", "data/processed/fetch_health.txt": b"export.rows=250000\n",
                      "data/ptr/done.txt.gz": gzip.compress(f"done of run {n}".encode(), mtime=0),
                      "data/ptr/runs.jsonl.gz": gzip.compress(f"runs of run {n}".encode(), mtime=0)})
            if mv:
                other = box / f"other{n}"
                git(box, "clone", "-q", "--branch", BRANCH, f"file://{origin}", str(other))
                if mv == "page":
                    put(other, {"site/index.html": b"<html>v2</html>"})
                elif mv == "seed":
                    put(other, {"data/ptr/done.txt.gz": gzip.compress(b"a seed committed by hand", mtime=0)})
                else:
                    git(other, "rm", "-rq", "data/ptr")
                git(other, "commit", "-qam", f"by hand: {mv}")
                git(other, "push", "-q", "origin", BRANCH)
            r = bash(step_text, run, genv, limit=120)
            tip = git(origin, "log", "-1", "--format=%s", BRANCH).strip()
            on = subprocess.run(["git", "show", f"{BRANCH}:data/mythic_runs.csv.gz"], cwd=str(origin), env=genv, capture_output=True).stdout == csv
            results.append((r.returncode, tip, on, r.stdout + r.stderr))
        return results, (box / "curl.log").exists()


def commit_case(files, extra_ignore=""):
    """The test realm's lines of the commit step in a throwaway repository; (exit, staged, warned?)."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        genv = {"PATH": TOOLS, "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        (box / ".gitignore").write_text((ROOT / ".gitignore").read_text() + extra_ignore)
        subprocess.run(["git", "init", "-q"], cwd=tmp, env=genv, check=True, capture_output=True)
        for rel, body in files.items():
            p = box / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(body, int):
                with open(p, "wb") as fh:
                    fh.truncate(body)                 # a file of that size without the disk: only its length is read
            else:
                p.write_bytes(body)
        r = bash(too_big[0] + "\n" + m.group(0), box, genv, limit=60)
        st = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=tmp, env=genv, capture_output=True, text=True).stdout.split()
        return r.returncode, sorted(st), "::warning::" in r.stdout


if not (have("bash", "git") and m and too_big):
    skipped.append("git: the daily commit's lines and the ignore rules were not run")
else:
    seeds = {f"data/ptr/{n}": gzip.compress(n.encode(), mtime=0) for n in SEEDS}
    others = {"data/ptr.json": b"{}", "site/ptr/meta.json": b"{}", "docs/ptr/meta.json": b"{}", "data/processed/ptr/state/done.txt": b"x",
              "data/ptr/players.jsonl.gz.tmp": b"half"}
    rc, st, warned = commit_case({**seeds, **others})
    check(rc == 0 and st == sorted(seeds) and not warned and len(SEEDS) == 6 and "data/ptr/names.json.gz" in st,
          f"daily commit: the {len(SEEDS)} seed files are staged, the names among them, and nothing else of the test realm (the switch, site/ptr, "
          f"the cache, a temp file) ({', '.join(SEEDS)})")
    rc, st, warned = commit_case({"data/ptr.json": b"{}"})
    check(rc == 0 and st == [] and not warned, "daily commit: with no seed folder yet the line is no error and stages nothing")
    rc, st, warned = commit_case({**seeds, "data/ptr/gear.jsonl.gz": 99614720 + 1})
    check(rc == 0 and st == [] and warned, "daily commit: a seed file over the step's 95 MB rule keeps the whole seed out, with a warning (a rejected push fails the run)")
    rc, st, warned = commit_case(seeds, extra_ignore="\ndata/ptr/\n")
    check(rc == 0 and st == [], "(what the next pins are for: with data/ptr ignored the same line stages nothing and says nothing)")

    # the whole step, and a branch that moves under it: why nothing but this export may commit under data/ptr
    SKIP = "::warning::export commit could not be replayed onto the moved branch tip; skipped (the seed rule retries next run)"
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        rp = dict(zip((None, "page", "seed", "removed"), ex.map(replay_case, (None, "page", "seed", "removed"))))
    asked = any(c for _, c in rp.values())
    calm = [f"{mv or 'nothing'}: exit {res[0][0]}, tip {res[0][1]!r}" for mv, (res, _) in rp.items()
            if mv in (None, "page") and not (res[0][0] == 0 and res[0][1].startswith("Daily data export (") and res[0][2] and SKIP not in res[0][3])]
    check(not calm and not asked,
          f"daily commit, the whole step on a throwaway branch: with nothing moved, and with a page pushed mid-run, the export is replayed and "
          f"pushed, this run's CSV on the branch ({'; '.join(calm) or 'both'}; GitHub's API never asked)")
    for mv, what in (("seed", "a hand commit of a seed file"), ("removed", "data/ptr removed by hand")):
        (r0, r1), _ = rp[mv]
        check(r0[0] == 0 and r0[1] == f"by hand: {mv}" and not r0[2] and SKIP in r0[3] and "CONFLICT" in r0[3]
              and r1[0] == 0 and r1[1].startswith("Daily data export (") and r1[2] and SKIP not in r1[3],
              f"daily commit, {what} landing mid-run: the replay conflicts on data/ptr and the run's WHOLE export is skipped, the live CSV with "
              f"it, with a warning and never a red run (exit {r0[0]}); the next run commits its own (exit {r1[0]}, tip {r1[1]!r}). This is what "
              f"the step's note beside `git add data/ptr` warns of")

    # ---- 9. .gitignore, asked of git ---------------------------------------------------------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        genv = {"PATH": TOOLS, "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        shutil.copy(ROOT / ".gitignore", pathlib.Path(tmp) / ".gitignore")
        subprocess.run(["git", "init", "-q"], cwd=tmp, env=genv, check=True, capture_output=True)

        def ignored(rel):
            return subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=tmp, env=genv).returncode == 0
        pub = ["site/ptr/" + n for n in ("meta.json", "data.json", "data.json.gz", "stats.json.gz", "builds.json.gz", "folio.json.gz",
                                         "talents.json.gz", "build_health.txt", "icons/inv_ptr_ring_01.jpg")]
        check(all(ignored(p) for p in pub) and ignored("docs/ptr/meta.json") and ignored("docs/ptr/data.json"),
              "git ignores everything under site/ptr and docs/ptr, the test realm's own icons too: the published copy is never committed")
        kept = ["data/ptr.json"] + ["data/ptr/" + n for n in SEEDS] + ["scripts/ptr_source.py", "scripts/fetch_ptr.py", "scripts/fetch_ptr_traits.py",
                                                                       "scripts/build_ptr.py"]
        not_kept = [p for p in kept if ignored(p)]
        check(not not_kept, f"git does not ignore the switch, the seed files or the scripts (ignored: {not_kept or 'none'})")
        check(ignored(P_REL + "/state/done.txt") and ignored(S.ICONS_DIR.relative_to(S.ROOT).as_posix() + "/inv_ptr_ring_01.jpg")
              and ignored("data/ptr/players.jsonl.gz.tmp") and not ignored("site/index.html") and not ignored("site/icons/inv_misc_gem_01.jpg"),
              "the cache's files, the test realm's own icons in it, and a seed's temp file are ignored; the page and the live icons are not")
gi = (ROOT / ".gitignore").read_text().splitlines()
check("site/ptr/" in gi and "docs/ptr/" in gi and not any(l.strip().rstrip("/") in ("data/ptr", "data/ptr.json", "/data/ptr", "data/ptr/*") for l in gi),
      ".gitignore has the lines site/ptr/ and docs/ptr/, and none that names data/ptr or data/ptr.json")

# ---- 10. deploy-site.yml -----------------------------------------------------------------------------------------------
overlay = ([s.get("run", "") for s in deploy["jobs"]["deploy"]["steps"] if s.get("id") == "overlay"] or [""])[0]
PTR_FILES = ["meta.json", "data.json.gz", "data.json", "stats.json.gz", "builds.json.gz", "folio.json.gz", "talents.json.gz", "build_health.txt"]
LIVE_FILES = ["data.json.gz", "data.json", "stats.json.gz", "builds.json.gz", "talents.json.gz", "folio.json.gz", "baselines.json.gz", "build_health.txt"]
flat = overlay.replace("\\\n", " ")
m_ptr = re.search(r'for f in ([^;]+); do echo "ptr/\$f"; done', flat)
m_live = re.search(r'for f in ([^;]+); do echo "\$f"; done', flat)
check(bool(m_ptr) and m_ptr.group(1).split() == PTR_FILES,
      f"the live-site seed lists every test-realm file under ptr/: {PTR_FILES}")
check(bool(m_live) and m_live.group(1).split() == LIVE_FILES and "for i in $(seq 0 255); do printf 'runs/%02x.json.gz\\n' \"$i\"; done" in overlay,
      "and the live files and the 256 run shards as before")
check("""'curl -sfL -o "/tmp/out/{}" "https://st331.github.io/wowlogs/{}" || rm -f "/tmp/out/{}"'""" in overlay and "mkdir -p /tmp/out/runs /tmp/out/ptr" in overlay,
      "each listed file is optional: one the live site lacks is left out, never an error")
check("--exclude='./data.json' --exclude='./data.json.gz' --exclude='./ptr'" in flat, "the UI overlay never takes a test-realm file from a checkout")
tail = overlay[overlay.find("THE TEST REALM NEVER STOPS A DEPLOY"):] if "THE TEST REALM NEVER STOPS A DEPLOY" in overlay else "exit 1"
check(overlay.count("exit 1") == 2 and "exit" not in "\n".join(l for l in tail.splitlines() if not l.lstrip().startswith("#")),
      "the step can still fail for the live payload alone, in the two places it could before; nothing about the test realm exits")
check("echo '" + STUB.strip() + "' > /tmp/out/ptr/meta.json" in overlay, "its answer for a site with nothing of the test realm is the same three-key meta.json")
ICON_FETCH = ("""own_icons /tmp/out/ptr/meta.json | xargs -P 16 -I{} sh -c 'curl -sfL --max-time 5 -o "/tmp/out/$1" "https://st331.github.io/wowlogs/$1" """
              """|| rm -f "/tmp/out/$1"' _ {} || true""")
between = lambda t, a, b: t[t.find(a):t.find(b)] if 0 <= t.find(a) < t.find(b) else ""      # noqa: E731
seed_body = between(flat, "seed_live() {", "# The artifact must come from the REFRESH pipeline")
icons_fn = between(overlay, "own_icons() {", "seed_live() {")
one_space = lambda t: re.sub(r"\s+", " ", t)      # noqa: E731
check(one_space(ICON_FETCH) in one_space(seed_body)
      and where(seed_body, 'do echo "ptr/$f"; done') < where(seed_body, "own_icons /tmp/out/ptr/meta.json") < where(seed_body, "rmdir /tmp/out/ptr 2>/dev/null"),
      "the live-site seed then fetches the test realm's own icons, their names read from the ptr/meta.json it has just fetched: 16 at a time, five seconds "
      "each, each optional through the same `|| rm -f`, the name handed to the shell as one argument, the whole line guarded")
check(all(t in icons_fn for t in ('d.get("own_icons")', "isinstance(n,list)", "isinstance(x,str)", 're.fullmatch("[a-z0-9_.-]{1,80}",x)', "[:400]",
                                  '"ptr/icons/"+x+".jpg"', '"$1" 2>/dev/null || true\n')),
      "a name is passed on only when it is text of a to z, 0 to 9, _ . and -, 80 characters at most; 400 names at most; a meta.json that cannot be read gives none")
check("exit" not in "\n".join(l for l in (icons_fn + seed_body).splitlines() if not l.lstrip().startswith("#"))
      and "mkdir -p /tmp/out/ptr/icons 2>/dev/null || true" in seed_body and "rmdir /tmp/out/ptr/icons 2>/dev/null || true" in seed_body,
      "nothing about the icons can end the step: no exit, and their folder is made and, when it stays empty, removed, each under a guard")


def gz(obj):
    return gzip.compress(json.dumps(obj).encode(), mtime=0)


def live_side(built):
    return {"data.json.gz": gz({"built": built}), "stats.json.gz": gz({"k": "stats", "built": built}),
            "builds.json.gz": gz({"k": "builds", "built": built}), "folio.json.gz": gz({"k": "folio", "built": built}),
            "build_health.txt": f"built={built}\n".encode(), "runs/00.json.gz": gz({"shard": 0}), "index.html": b"<html>OLD UI</html>"}


def ptr_side(built, form="plain", meta=True):
    f = {"ptr/stats.json.gz": gz({"k": "stats", "built": built}), "ptr/build_health.txt": f"built={built}\n".encode()}
    if meta:
        f["ptr/meta.json"] = json.dumps({"v": 1, "source": "ptr", "built": built, "rows": 6975}).encode()
    if form in ("plain", "both"):
        f["ptr/data.json"] = json.dumps({"built": built}).encode()
    if form in ("gz", "both"):
        f["ptr/data.json.gz"] = gz({"built": built})
    return f


def stamp(raw):
    try:
        d = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        return d.get("built", f"rows {d.get('rows')}")
    except Exception:  # noqa: BLE001
        return raw.split(b"\n")[0].decode(errors="replace")[6:] if raw.startswith(b"built=") else "unreadable"


class Site(http.server.SimpleHTTPRequestHandler):
    root = None
    slow = {}           # a path -> the seconds its answer is held back
    asked = []          # every path asked for, in the order it came

    def log_message(self, *a):
        pass

    def translate_path(self, path):
        return str(Site.root / path.split("?", 1)[0].split("#", 1)[0].lstrip("/"))

    def do_GET(self):
        Site.asked.append(self.path)
        if self.path in Site.slow:
            time.sleep(Site.slow[self.path])
        try:
            super().do_GET()
        except OSError:
            pass        # the asker gave up waiting, which is what such a case is about


class Server(http.server.ThreadingHTTPServer):
    # The step asks 16 files at a time. With the default queue of 5 a connection can be refused and is tried again a
    # second later by the system, which a case with a short limit would read as a file that did not come.
    request_queue_size = 128


def deploy_case(live, artifact, checkout=None, slow=None):
    """Run the overlay step; (exit status, {file under ptr/: its build stamp}, the live side as published, output,
    more). The test realm's own icons are not among the stamps: `more` has them (icons, name -> bytes), whether
    their folder is there (icons_dir), which of them the live site was asked for (asked), every file of the site
    to publish (files) and anything a hostile name left behind (stray). `slow` holds a live file's answer back for
    so many seconds."""
    with tempfile.TemporaryDirectory() as tmp:
        box = pathlib.Path(tmp)
        www = box / "www"
        for name, body in live.items():
            p = www / "live" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
        (www / "live").mkdir(parents=True, exist_ok=True)
        (www / "api/actions/workflows/refresh.yml").mkdir(parents=True)
        (www / "api/actions/runs/1").mkdir(parents=True)
        (www / "api/actions/workflows/refresh.yml/runs").write_text(json.dumps({"workflow_runs": [{"id": 1, "run_number": 9}] if artifact is not None else []}))
        port = SERVER.server_address[1]
        (www / "api/actions/runs/1/artifacts").write_text(json.dumps({"artifacts": [{"expired": False, "archive_download_url": f"http://127.0.0.1:{port}/art/pages.zip"}]}))
        if artifact is not None:
            tb = io.BytesIO()
            with tarfile.open(fileobj=tb, mode="w") as tf:
                for name, body in artifact.items():
                    ti = tarfile.TarInfo("./" + name)
                    ti.size = len(body)
                    tf.addfile(ti, io.BytesIO(body))
            zb = io.BytesIO()
            with zipfile.ZipFile(zb, "w") as zf:
                zf.writestr("artifact.tar", tb.getvalue())
            (www / "art").mkdir()
            (www / "art/pages.zip").write_bytes(zb.getvalue())
        for name, body in {"index.html": b"<html>NEW UI</html>", **(checkout or {})}.items():
            p = box / "work" / "site" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
        (box / "tmp").mkdir()
        Site.root, Site.asked, Site.slow = www, [], {"/live/" + k: v for k, v in (slow or {}).items()}
        # the step as it is, with its two fixed places moved: /tmp/ into this folder, the site's address to the stand-in
        script = overlay.replace("/tmp/", str(box / "tmp") + "/").replace("https://st331.github.io/wowlogs/", f"http://127.0.0.1:{port}/live/")
        env = {"PATH": f"{bin_dir(box)}:{TOOLS}", "HOME": tmp, "GH_TOKEN": "x", "API": f"http://127.0.0.1:{port}/api", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        r = bash(script, box / "work", env, errexit=False, limit=120)
        out = tree(box / "tmp" / "out")
        more = types.SimpleNamespace(icons={n[10:]: b for n, b in out.items() if n.startswith("ptr/icons/")}, files=sorted(out),
                                     icons_dir=(box / "tmp" / "out" / "ptr" / "icons").exists(),
                                     asked=sorted(a[len("/live/ptr/icons/"):] for a in Site.asked if a.startswith("/live/ptr/icons/")),
                                     stray=sorted(str(q.relative_to(box)) for q in box.rglob("*pwned*")))
        return (r.returncode, {n[4:]: stamp(b) for n, b in out.items() if n.startswith("ptr/") and not n.startswith("ptr/icons/")},
                {n: stamp(b) for n, b in out.items() if not n.startswith("ptr/") and n != "index.html"} | {"index.html": out.get("index.html", b"").decode()},
                r.stdout + r.stderr, more)


if not have("bash", "curl", "unzip", "tar", "xargs"):
    skipped.append("curl, unzip or tar: the UI-only deploy's step was not run")
else:
    SERVER = Server(("127.0.0.1", 0), Site)       # a port the system picks, this machine only
    threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    try:
        T1, T2 = "2026-12-21 05:35 UTC", "2026-12-21 06:35 UTC"
        want = lambda t, **kw: {n[4:]: t for n in ptr_side(t, **kw)}        # noqa: E731
        live_now = lambda t: {n: stamp(b) for n, b in live_side(t).items() if n != "index.html"} | {"index.html": "<html>NEW UI</html>"}   # noqa: E731
        rc, ptr, pub, out, more = deploy_case({**live_side(T2), **ptr_side(T2)}, {**live_side(T2), **ptr_side(T2)},
                                        checkout={"ptr/meta.json": b'{"built": "stale", "rows": 1}', "ptr/data.json.gz": gz({"built": "stale"})})
        quiet = lambda o: not any("::warning::" in l and ("ptr/" in l or "test-realm" in l) for l in o.splitlines())     # noqa: E731
        check(rc == 0 and ptr == want(T2) and pub == live_now(T2) and "::warning::" not in out,
              f"deploy, the refresh artifact is current: its test-realm files are published without a warning, and a site/ptr in the checkout replaces none of them ({ptr})")
        rc, ptr, pub, out, more = deploy_case({**live_side(T2), **ptr_side(T2)}, None)
        check(rc == 0 and ptr == want(T2) and pub == live_now(T2) and "no live refresh artifact found" in out and quiet(out),
              "deploy, no artifact found (the fallback): the test-realm files are fetched from the live site with the rest, and nothing is said of them")
        rc, ptr, pub, out, more = deploy_case(live_side(T2), None)
        check(rc == 0 and ptr == {"meta.json": "rows 0"} and pub == live_now(T2),
              f"deploy, the fallback and a live site with no test-realm file: not an error; ptr/meta.json says rows 0 ({ptr})")
        rc, ptr, pub, out, more = deploy_case({**live_side(T2), **ptr_side(T2, form="gz")}, {**live_side(T1), **ptr_side(T1, form="plain")})
        check(rc == 0 and ptr == want(T2, form="gz") and pub == live_now(T2) and "keeping the live data files" in out,
              "deploy, the artifact older than live: the test-realm files are the live site's too, in the one form it has (none rolled back a build)")
        rc, ptr, pub, out, more = deploy_case({**live_side(T2), "ptr/meta.json": STUB.encode()}, {**live_side(T1), **ptr_side(T1)})
        check(rc == 0 and ptr == {"meta.json": "rows 0"},
              "deploy, the artifact older than live and the live site switched off since: the older build is not published again")
        pair = {**ptr_side(T1, form="plain"), "ptr/data.json.gz": gz({"built": T2})}
        rc, ptr, pub, out, more = deploy_case(live_side(T2), {**live_side(T2), **pair})
        check(rc == 0 and "data.json" not in ptr and ptr.get("data.json.gz") == T2 and pub == live_now(T2),
              "deploy, both forms of the test-realm payload and the .gz newer: the plain one is left out, the deploy goes on")
        pair = {**ptr_side(T2, form="both")}
        rc, ptr, pub, out, more = deploy_case(live_side(T2), {**live_side(T2), **pair})
        check(rc == 0 and "data.json.gz" not in ptr and ptr.get("data.json") == T2,
              "deploy, both forms with the same stamp: the plain one stays (the .gz is the one the page would read first)")
        pair = {**ptr_side(T2, form="plain"), "ptr/data.json.gz": b"\x1f\x8bnot a gzip"}
        rc, ptr, pub, out, more = deploy_case(live_side(T2), {**live_side(T2), **pair})
        check(rc == 0 and "data.json.gz" not in ptr and ptr.get("data.json") == T2, "deploy, both forms and the .gz unreadable: the plain one stays")
        rc, ptr, pub, out, more = deploy_case(live_side(T2), {**live_side(T2), "data.json": json.dumps({"built": T2}).encode(), **ptr_side(T2)})
        check(rc == 1 and "both data.json.gz and data.json are in the site to publish" in out,
              "deploy, both forms of the LIVE payload: that still stops the deploy, as before")

        # the test realm's own icons, on the paths that seed from the live site
        jpg = lambda n: b"\xff\xd8 the image of " + n.encode()                     # noqa: E731
        listing = lambda t, names: {"ptr/meta.json": json.dumps({"v": 1, "source": "ptr", "built": t, "rows": 6975, "own_icons": names}).encode()}   # noqa: E731
        images = lambda names: {f"ptr/icons/{n}.jpg": jpg(n) for n in names}        # noqa: E731
        two = ["inv_ptr_ring_01", "spell_ptr.frost-2"]
        live = {**live_side(T2), **ptr_side(T2), **listing(T2, two), **images(two)}
        rc, ptr, pub, out, more = deploy_case(live, None)
        check(rc == 0 and more.icons == {f"{n}.jpg": jpg(n) for n in two} and ptr == want(T2) and pub == live_now(T2) and quiet(out),
              f"deploy, the fallback and a meta.json that lists two icons of the test realm's own: both are in ptr/icons, byte for byte ({sorted(more.icons)})")
        rc, ptr, pub, out, more = deploy_case({**live, **listing(T2, two + ["inv_ptr_gone"])}, None)
        check(rc == 0 and sorted(more.icons) == sorted(f"{n}.jpg" for n in two) and "inv_ptr_gone.jpg" in more.asked and ptr == want(T2) and pub == live_now(T2),
              "deploy, a listed image the live site does not have: it is left out (no empty file), the other two are there, the deploy goes on")
        hostile = ["../../index", "a/b", "x; echo x > pwned", "$(echo x > pwned)", "`echo x > pwned`", "x' ; echo x > pwned ; '", "UPPER_case", "a b",
                   "n" * 81, "", "ok\n", 5, None, ["spell_ptr.frost-2"], {"n": 1}, "inv_ptr_ring_01", "inv_ptr_ring_01", "..", "-o"]
        planted = {"index.jpg": b"not an icon", "ptr/icons/UPPER_case.jpg": b"u", f"ptr/icons/{'n' * 81}.jpg": b"n", "ptr/icons/a/b.jpg": b"ab",
                   "ptr/icons/a b.jpg": b"a b", "ptr/icons/ok.jpg": b"ok"}
        rc, ptr, pub, out, more = deploy_case({**live, **planted, **listing(T2, hostile)}, None)
        check(rc == 0 and more.icons == {"inv_ptr_ring_01.jpg": jpg("inv_ptr_ring_01")} and more.asked == sorted(["inv_ptr_ring_01.jpg", "...jpg", "-o.jpg"])
              and not more.stray and "index.jpg" not in more.files and ptr == want(T2) and pub == live_now(T2),
              f"deploy, a list of {len(hostile)} entries (paths, shell text, capitals, a space, 81 characters, a line break, numbers, lists): only names of "
              f"a to z, 0 to 9, _ . and - are asked for, each once, inside ptr/icons; nothing else is fetched, written or run (asked {more.asked}, stray {more.stray or 'none'})")
        rc, ptr, pub, out, more = deploy_case({**live_side(T2), **ptr_side(T2), **images(two)}, None)
        check(rc == 0 and not more.icons and not more.icons_dir and not more.asked and ptr == want(T2) and pub == live_now(T2) and quiet(out),
              "deploy, a meta.json without the list: no image is asked for and no folder is made; the site to publish is what it was before icons were known")
        wrong = []
        shapes = (("torn", b'{"v": 1, "built": "x", "own_icons": ["inv_ptr_ring_01"'),
                  ("a table in place of the list", json.dumps({"v": 1, "built": T2, "rows": 1, "own_icons": {"inv_ptr_ring_01": 1}}).encode()),
                  ("an empty list", json.dumps({"v": 1, "built": T2, "rows": 1, "own_icons": []}).encode()),
                  ("null", json.dumps({"v": 1, "built": T2, "rows": 1, "own_icons": None}).encode()),
                  ("a list at the top", json.dumps(["inv_ptr_ring_01"]).encode()))
        for what, body in shapes:
            rc, ptr, pub, out, more = deploy_case({**live, "ptr/meta.json": body}, None)
            if not (rc == 0 and not more.icons and not more.icons_dir and not more.asked and pub == live_now(T2)):
                wrong.append(f"{what}: exit {rc}, asked {more.asked}, icons {sorted(more.icons)}")
        check(not wrong, f"deploy, a meta.json that is torn, names its icons in a table, lists none, says null, or is a list itself: no image is asked "
                         f"for, no folder is left, and the deploy goes on ({'; '.join(wrong) or f'all {len(shapes)}'})")
        many = [f"inv_ptr_{i:03d}" for i in range(450)]
        t = time.time()
        rc, ptr, pub, out, more = deploy_case({**live, **listing(T2, many), **images(many)}, None, slow={"ptr/icons/inv_ptr_007.jpg": 8})
        took = time.time() - t
        check(rc == 0 and more.asked == sorted(f"{n}.jpg" for n in many[:400]) and sorted(more.icons) == sorted(f"{n}.jpg" for n in many[:400] if n != "inv_ptr_007")
              and pub == live_now(T2),
              f"deploy, 450 names: the first 400 are asked for and no more; one whose answer is held back 8 s is given up at the step's 5 s and left out, "
              f"and the deploy goes on ({len(more.icons)} images, the case over in {took:.1f} s)")
        old = {**ptr_side(T1), **listing(T1, ["inv_ptr_ring_01"]), "ptr/icons/inv_ptr_ring_01.jpg": b"the older build's image"}
        rc, ptr, pub, out, more = deploy_case(live, {**live_side(T1), **old})
        check(rc == 0 and more.icons == {f"{n}.jpg": jpg(n) for n in two} and ptr == want(T2) and pub == live_now(T2) and "keeping the live data files" in out,
              "deploy, the artifact older than live: the icons are the live site's too, the newer build's list and images")
    finally:
        SERVER.shutdown()
        SERVER.server_close()

print()
if fails:
    print(f"FAIL  {fails} check(s) failed")
    sys.exit(1)
if skipped:
    print("SKIP  not everything was run: " + "; ".join(skipped))
    sys.exit(3)
print("PASS  the test realm in the workflows: where its two steps sit and when they run, their bounds run under bash, "
      "the daily commit's lines, the cache lists and the three untouched workflows, the UI-only deploy on its paths, and the ignore rules")
