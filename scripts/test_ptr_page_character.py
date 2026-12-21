#!/usr/bin/env python3
"""The Character screen and its lens window on both sources: the page's own functions, cut out of site/index.html
and run under node (as test_ptr_page.py does for the rest of the source switch).

Owner, 2026-12-21, on the public test realm (PTR) as a second source: "evaluate all features to see if they need
changes to work with PTR. don't leave anything in a broken state." What the Character screen needed, read on the
test realm's first real collection (870 runs), each RUN here:

  * the lens window's half-width is the source's (SOURCES.lensHalf): 10 on live, where the window is computed as it
    always was (held against the old computation, 420 cases: 20 views from 1 to 2,500 parses, ties included, at
    every fifth lens), 25 on the test realm, where a spec with three or more parses in view always has one in its
    window wherever the lens sits. One or two parses in view (one reads as p50, two as p0 and p100) left it empty
    around most lenses, and the opening gate admits two there: on the test realm (SOURCES.lensFit) a window that
    holds no parse widens to its nearest parse. The band and the Spec Frame's stats block print the half-width
    they used; the stats block prints no dps range over a window that holds no parse (live keeps such windows), and
    prints it over a window of parses none of whose stats are known;
  * the Enchants table judges whether a slot can be enchanted at all over the view's gear-known parses, not over
    the lens window: a window of a few players none of whom enchanted a slot keeps the slot's row ("none 100%"), a
    window of two unenchanted players keeps every row, and a slot the view does not enchant has no row even where a
    straggler sits in the window. A slot at exactly the 5% line keeps its row. The Off hand is the exception: a
    window in which no gear-known player carries a listed off hand or an off-hand enchant is two-handed, and has no
    Off hand row (the Gear tab draws no Off hand tile for it). Every share of the table, an opened expander's
    included, prints with its n, and its header sorts;
  * a window whose parses carry a Folio record and no gear or build record draws its tabs; "no builds data for this
    spec yet" is for a window whose parses carry no record of any kind;
  * a count of one is singular: the band's "1 parse", the Spec Frame's "1 parse · 1 run · 1 char"; the band's
    second line holds the lens, its counts and the coverage, nothing else, and on the test realm each coverage share
    with its n beside it (SOURCES.csShareN), live's as it always printed;
  * a place restored from the address (a reload, a shared link, the switch of source) under the opening role filter
    that holds none of its rows selects the spec's own role, in place, once; a place that filter holds, a page with
    every role, and a place the payload does not hold change no filter; a place the opening chart does not list (the
    gate leaves it off) opens all the same, merged or by hero tree; no other filter changes, and nothing is stored in
    the browser;
  * Crafted & embellishments: the head's share with its n on the test realm, a table over the unnamed remainder alone,
    and no table of headers over no row; the Enchants tab over a window with nothing enchanted or crafted says so;
  * every wowhead address on the screen (item icons, Folio runes, talent nodes) is written by whURL with the
    payload's environment.

Needs node on the PATH; without it the test says so and exits with status 3 (SKIP), never 0.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
if not NODE:
    print("SKIP: node is not installed, so the Character screen's logic was NOT executed")
    sys.exit(3)

html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
fails = 0


def check(cond, msg):
    global fails
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails += 1


def block(name, prefix=""):
    m = re.search(r"^%sfunction %s\(.*?^\}\n" % (prefix, re.escape(name)), html, re.S | re.M)
    assert m, f"{name}() not found in the page"
    return m.group(0)


def line(name):
    m = re.search(r"^function %s\([^\n]*\n" % re.escape(name), html, re.M)
    assert m, f"{name}() not found in the page"
    return m.group(0)


def const(name):
    """A top-level const of the page: its line, and the lines after it until its braces close."""
    m = re.search(r"^const %s=" % re.escape(name), html, re.M)
    assert m, f"const {name} not found in the page"
    out, depth = "", 0
    for ln in html[m.start():].split("\n"):
        out += ln + "\n"
        depth += ln.count("{") - ln.count("}")
        if depth <= 0:
            return out
    raise AssertionError(f"const {name} does not close")


m = re.search(r"^const SOURCES=\{.*?^\};\n", html, re.S | re.M)
assert m, "the table of sources not found in the page"
SOURCES_JS = m.group(0)
m = re.search(r"^const LENS_HALF=[^\n]*;\n", html, re.M)
assert m, "the lens window's half-width not found in the page"
LENS_JS = m.group(0)
m = re.search(r"^const CS_THIN=([^;\n]+);", html, re.M)
assert m, "the Character screen's thin floor not found in the page"
THIN_JS = m.group(1)

BASE = "".join([SOURCES_JS, block("srcRecord"), line("fmtInt"), line("esc"), const("escA"), block("qp"),
                const("fmtDps"), const("fmtDpsM")])
WINDOW = "".join([line("frameLensSlice"), line("lensSliceFor"), block("lensWindow")])
BAND = block("csNBeside") + block("csBandHTML")   # the band prints a share's n through csNBeside where the source asks
STATS = "".join([block("statRowsHTML"), block("frameLiveStatsHTML")])
FOOT = block("frameIdentityHTML")
ENCH = "".join([const("CS_SLOT_LABEL"), const("ENCH_DEAD_SLOT"), const("bldEnV"), const("bldItV"), block("enchNameHTML"),
                block("csSecOpen"), block("csThinHTML"), block("cmpCells"), block("sortState"), block("sortHead"),
                block("sortRows"), block("csEnchHTML")])
SCREEN = block("renderScreen")
# the Crafted & embellishments section, over a model handed in (csCraftedModel reads the builds file; here its output is given)
CRAFTED = "".join([const("CS_EMB_GENERIC"), const("CS_EMB_CAP"), block("csNBeside"), block("csCraftedHTML")])
RESTORE = "".join([block("csParseHash"), block("csPlacePk"), block("csRestoreFromHash")])
TILES = "".join([block("srcIconURL"), block("srcWhEnv"), block("whURL"), block("csIcoHTML"), block("folioRuneHTML")])

# the window as it was computed before the half-width became the source's: live must still read exactly this
OLD_WINDOW = r"""
function lensWindowOld(idx,P){
  const Y=idx.length;
  const lo=Math.max(0,P-10), hi=Math.min(100,P+10);
  if(!Y) return {lo, hi, inWin:[]};
  const order=[...idx].sort((a,b)=>dpsAt(a)-dpsAt(b));
  const pctOf=new Map();
  for(let p=0;p<Y;p++) pctOf.set(order[p], Y>1?100*p/(Y-1):50);
  const inWin=[];
  for(const i of idx){const p=pctOf.get(i); if(p>=lo&&p<=hi) inWin.push(i);}
  return {lo, hi, inWin};
}
"""

HARNESS = r"""
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
const out={};
@@BASE@@
const strip=h=>h.replace(/<[^>]+>/g," ").replace(/\s+/g," ").trim();
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), CS_THIN=@@THIN@@;
@@LENS@@
  const o=out[id]={half:LENS_HALF, fit:LENS_FIT, thin:CS_THIN};
  // ---- the window: rows 0..Y-1 with DPS rising with the index, lens at P
  let DPS=[];
  const dpsAt=i=>DPS[i];
  const state={pctl:50, frameKey:7, merge:true};
  let LIVE_IDX=[];
  const liveIdxFor=()=>LIVE_IDX;
@@WINDOW@@
@@OLD_WINDOW@@
  const range=n=>Array.from({length:n},(_,i)=>i);
  o.win=P.windows.map(([Y,p])=>{ DPS=range(Y).map(i=>1000+i); const L=lensWindow(range(Y),p);
    return {lo:L.lo, hi:L.hi, n:L.inWin.size, half:L.half}; });
  // live against the old computation, on uneven DPS (ties included) and every lens from 0 to 100
  let same=0, diff=0;
  if(id==="live") for(const [Y,seed] of P.oldCases){
    let s=seed; DPS=range(Y).map(()=>{ s=(s*1103515245+12345)%2147483648; return Math.floor(s/65536)%997; });
    for(let p=0;p<=100;p+=5){ const a=lensWindow(range(Y),p), b=lensWindowOld(range(Y),p);
      const A=[...a.inWin].sort((x,y)=>x-y).join(), B=b.inWin.sort((x,y)=>x-y).join();
      if(a.lo===b.lo&&a.hi===b.hi&&A===B&&a.half===10) same++; else diff++; } }
  o.old={same, diff};
  // every view of 1 to 12 parses at every lens from 0 to 100: how many windows hold no parse, and whether the
  // half-width used is the source's, or on the test realm the distance to the nearest parse when that is wider
  o.emptyAt=[]; let halfOK=0, halfBad=[];
  for(let Y=1;Y<=12;Y++){ DPS=range(Y).map(i=>1000+i); let empty=0;
    for(let p=0;p<=100;p++){ const L=lensWindow(range(Y),p); if(!L.inWin.size) empty++;
      let near=Infinity; for(let q=0;q<Y;q++) near=Math.min(near,Math.abs((Y>1?100*q/(Y-1):50)-p));
      const want=LENS_FIT?Math.max(LENS_HALF,Math.ceil(near)):LENS_HALF;
      if(L.half===want&&L.lo===Math.max(0,p-want)&&L.hi===Math.min(100,p+want)) halfOK++; else if(halfBad.length<5) halfBad.push([Y,p,L.half,want]); }
    o.emptyAt.push([Y,empty]); }
  o.halfOK=halfOK; o.halfBad=halfBad;
  // the frame's default argument: the lens the page holds
  state.pctl=90; DPS=range(101).map(i=>1000+i); { const L=lensWindow(range(101)); o.held=[L.lo,L.hi,L.inWin.size]; } state.pctl=50;

  // ---- the band (csBandHTML): the half-width it used, a count of one, and nothing else on its second line
  { const CLASS_COLORS={}, hasTimed=false, R={}, frameScope=()=>"scope", dpsLabel=()=>"Median DPS",
      csDigestHTML=()=>"<span id=\"cs-digest\">DIGEST</span>";
    let BUILDSC={};
@@BAND@@
    o.band=P.bands.map(([n,Y,p])=>{
      DPS=range(Y).map(i=>1000+i);
      const L=lensWindow(range(Y),p), win=[...L.inWin];
      const ctx={cls:"Rogue", spec:"Assassination", hero:"", g:{n, med:666000}};
      const d={win, gearIdx:win, bldIdx:win, L};
      state.pctl=p; const h=csBandHTML(ctx,d); state.pctl=50;
      const sub=(h.match(/<div class="cssub"><span>(.*?)<\/span><span id="cs-digest">/)||[,null])[1];
      return {text:strip(h), sub}; });
  }
  // ---- the Spec Frame's stats block: the half-width it used, the window it read, and its dps range
  { let NOSTATS=false;   // a view whose parses carry no stat at all: the window holds parses, none of them stats-known
    const C={stats:["Haste","Crit"], all:["Haste","Crit"], scale:1, window:null, map:range(101), at:(r,s)=>NOSTATS?0:100+r+s};
    const STATSC=C, dsfxA=()=>" ⚖", FRAME_A={groups:new Map()}, windowNote=()=>"";
@@STATS@@
    o.stats=P.stats.map(([Y,p])=>{ DPS=range(Y).map(i=>1000+100*i); LIVE_IDX=range(Y); state.pctl=p;
      const h=frameLiveStatsHTML({}); state.pctl=50;
      return strip((h.match(/<div class="fsub">(.*?)<\/div>/)||[,""])[1]); });
    o.statsNone=P.stats.map(([Y,p])=>{ DPS=range(Y).map(i=>1000+100*i); LIVE_IDX=range(Y); state.pctl=p; NOSTATS=true;
      const h=frameLiveStatsHTML({}); state.pctl=50; NOSTATS=false;
      return [...h.matchAll(/<div class="fsub">(.*?)<\/div>/g)].map(x=>strip(x[1])); });
  }
  // ---- the Spec Frame's foot: each count singular at one
  { const twoSided=()=>false, skillOn=()=>false, dpsLabel=()=>"Median DPS", dsfxA=()=>"", hasRating=false,
      FRAME_A={dmin:0, dmax:6}, fmtDay=d=>"day"+d;
@@FOOT@@
    o.foot=P.feet.map(([n,runs,chars])=>{ const h=frameIdentityHTML({g:{n, runs, chars, med:5e5, lmed:null,
      q30:4e5, q85:6e5, adeaths:1, deathless:50, dn:0}});
      return strip((h.match(/<div class="foot">(.*?)<br>/)||[,""])[1]); });
  }
  // ---- Enchants: which slots have a row, judged over the view's gear-known parses; the Off hand of a two-handed
  // window; the expander's rows and the sortable header
  { const SORTS=new Map(), screenEnchOpen=new Set(P.ench.open||[]), screenSecClosed=new Set();
    let BUILDSC=null;
@@ENCH@@
    o.ench=P.ench.cases.map(c=>{
      // rows: one per parse; en: one enchant code per slot (0 none); oh: the off hand's item code (0 none or not
      // listed); fl: 1 when the parse's gear is known
      const n=c.rows.length, map=range(n), fl=c.rows.map(r=>r.known?1:0);
      const en=[]; for(let b=0;b<Math.ceil(P.ench.eslots.length/2);b++) en.push(c.rows.map(r=>(r.en[2*b]||0)|((r.en[2*b+1]||0)<<4)));
      BUILDSC={en, eslots:P.ench.eslots, map, fl, slots:[16], it:[c.rows.map(r=>r.oh)]};
      const win=c.win, gearIdx=win.filter(i=>c.rows[i].known);
      const d={vocab:{ench:P.ench.vocab}, gearIdx, L:{idx:range(n)}};
      const h=csEnchHTML({}, d);
      const trs=[...h.matchAll(/<tr([^>]*)>(.*?)<\/tr>/g)].slice(1);
      const cells=x=>[...x.matchAll(/<td[^>]*>(.*?)<\/td>/g)].map(y=>strip(y[1]));
      const rows=trs.filter(t=>!/class="ealt"/.test(t[1])).map(t=>cells(t[2]));
      const alts=trs.filter(t=>/class="ealt"/.test(t[1])).map(t=>cells(t[2]).slice(1,4).join(" | "));
      const head=(h.match(/<thead>.*?<\/thead>/)||[""])[0];
      return {rows:rows.map(r=>r.slice(0,4).join(" | ")), marks:rows.map(r=>r[4]), alts, empty:h==="", text:strip(h).slice(0,120),
        expanders:(h.match(/class="erow"/g)||[]).length, sortCols:[...head.matchAll(/data-c="([^"]+)"/g)].map(x=>x[1]),
        sorted:(head.match(/class="[^"]*sorted (asc|desc)"[^>]*data-c="([^"]+)"/)||[]).slice(1)}; });
  }
}

// ---- the Crafted & embellishments section: its head's share with its n, and what its table holds
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), CS_THIN=@@THIN@@, CS_ENTRY_MIN=SRC.csEntryMin, SORTS=new Map(), screenSecClosed=new Set();
  let MODEL=null;
  const csCraftedModel=()=>MODEL, csIcoHTML=()=>"[icon]", csFoldPh=()=>"", itemNameHTML=e=>esc(e.n);
@@ENCHHELP@@
@@CRAFTED@@
  out[id].crafted=P.crafted.map(c=>{ MODEL=c.M;
    const h=csCraftedHTML({}, {vocab:{}, gearIdx:Array.from({length:c.M.total},(_,i)=>i)});
    return {head:strip((h.match(/<span class="s">(.*?)<\/span>/)||[,""])[1]), table:/id="cs-embtbl"/.test(h),
      rows:[...h.matchAll(/<tr[^>]*><td class="txt">(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map(x=>strip(x[1])+" | "+x[2]+" | "+x[3]),
      prev:strip((h.match(/<div id="cs-emb-prev">(.*?)<\/div>/)||[,""])[1])}; });
}

// ---- renderScreen: which windows draw the tabs and which print "no builds data"
{ let screenTab="gear", folioGone=false, FOLIOC={}, BUILDSC={}, buildsDead=false, __csCopy=[], __screenRemapPres=null, screenBaseS=null;
  const host={innerHTML:"", hidden:true};
  const $=id=>id==="charscreen"?host:null;
  const document={body:{classList:{add(){}}}};
  const state={screen:true, frameKey:7, merge:true};
  const D={}, CHART_KEYS=[], N=0, R={};
  let CASE=null;
  const csLadderHTML=()=>"[ladder]", frameCtx=()=>({g:CASE.g}), screenData=()=>CASE.d, csBandHTML=()=>"[band]",
    csSubnavHTML=()=>"[tabs]", csGearPaneHTML=()=>"[gear]", csFolioHTML=()=>"[folio]", csEnchHTML=()=>CASE.ench!=null?CASE.ench:"[ench]",
    csCraftedHTML=()=>"", csNoEnchHTML=()=>"[noench]", csThinHTML=()=>"[under the floor]", csTalentsHTML=()=>"[tal]", wireScreen=()=>{}, resetScreenPerSpec=()=>{};
@@SCREEN@@
  out.screen=P.screen.map(c=>{ CASE={g:c.g?{n:c.win.length}:null, d:{win:c.win, gearIdx:c.gear, bldIdx:c.bld, folIdx:c.fol}, ench:c.ench};
    screenTab=c.tab||"gear"; renderScreen(); return strip(host.innerHTML.replace(/<div class="cs-thin">(.*?)<\/div>/g,"[$1]")); });
}

// ---- a place restored from the address: the role filter it opens under
{ const ROLES=["DPS","Healer","Tank"];
  out.restore=P.restore.cases.map(c=>{
    const D={classes:P.restore.classes, specs:P.restore.specs, roles:ROLES};
    const R={cls:[], spec:[], role:[], hero:[]};
    for(const [ci,si,ri] of P.restore.rows){ R.cls.push(ci); R.spec.push(si); R.role.push(ri); R.hero.push(0); }
    const N=R.cls.length;
    const clsSpecs=new Map();
    for(let i=0;i<N;i++){ const cn=D.classes[R.cls[i]]; if(!clsSpecs.has(cn)) clsSpecs.set(cn,new Set()); clsSpecs.get(cn).add(D.specs[R.spec[i]]); }
    // the filters the page opens with: only the role may change, and only as the place decides
    const state={screen:c.screen||null, merge:c.merge!==false, role:new Set(c.role), frameKey:null, minchars:5, klo:14, khi:19,
      weeksA:new Set([0]), weeksB:new Set(), dun:new Set(), reg:new Set(), timedOnly:true, pctl:50, compare:false, elite:false};
    const filters=()=>JSON.stringify(Object.entries(state).filter(([k])=>!["role","frameKey","screen"].includes(k))
      .map(([k,v])=>[k, v instanceof Set?[...v]:v]));
    const before=filters();
    const roleObj=state.role;
    const calls={chips:[], render:0, enter:[], replace:[], stored:[]};
    // nothing is stored in the browser: every write to either store is recorded
    const store=name=>({setItem:(k,v)=>calls.stored.push(name+" "+k), removeItem:k=>calls.stored.push(name+" -"+k),
      getItem:()=>null, clear:()=>calls.stored.push(name+" clear")});
    const localStorage=store("localStorage"), sessionStorage=store("sessionStorage");
    // the chart lists every class*100+spec the role filter holds (by hero tree when they are split), but where the case's
    // gate leaves some off: then it lists only those the case names (c.chart)
    let CHART_KEYS=[];
    const render=()=>{ calls.render++; const s=new Set();
      for(let i=0;i<N;i++) if(!state.role.size||state.role.has(D.roles[R.role[i]])){ const pk=R.cls[i]*100+R.spec[i];
        if(!c.chart||c.chart.includes(pk)) s.add(state.merge?pk:pk*200+R.hero[i]); }
      CHART_KEYS=[...s]; };
    render(); calls.render=0;
    const chipGroup=(el,items,sel)=>calls.chips.push({el, items, on:items.filter(x=>sel.has(x)), same:sel===roleObj});
    const $=id=>id;
    const location={hash:c.hash, pathname:"/wowlogs/", search:c.search||""};
    const history={replaceState:(a,b,u)=>calls.replace.push(u)};
    let screenTab="gear", __csPendingLean=null;
    const enterScreen=()=>calls.enter.push({k:state.frameKey, tab:screenTab, onChart:CHART_KEYS.includes(state.frameKey)});
@@RESTORE@@
    csRestoreFromHash();
    return {role:[...state.role], sameSet:state.role===roleObj, chips:calls.chips, render:calls.render, enter:calls.enter,
      replace:calls.replace, lean:__csPendingLean, filtersKept:filters()===before, stored:calls.stored};
  });
}

// ---- wowhead addresses on the screen
out.tiles=P.tiles.map(c=>{
  const SRC=srcRecord(c.src), OWN_ICONS=null, WH_ENV=srcWhEnv(c.pay);
@@TILES@@
  return [csIcoHTML({id:285241, n:"Perfected Ingenuity Band", ic:"inv_misc_60raid_ring_3a"},"P",true),
          folioRuneHTML({n:"Rune of Haste", s:1234567, ic:"spell_rune"})].map(h=>(h.match(/href="([^"]*)"/)||[,""])[1]);
});
console.log(JSON.stringify(out));
"""
ENCHHELP = "".join([block("csSecOpen"), block("cmpCells"), block("sortState"), block("sortHead"), block("sortRows")])
for k, v in {"@@CRAFTED@@": CRAFTED, "@@ENCHHELP@@": ENCHHELP, "@@BASE@@": BASE, "@@WINDOW@@": WINDOW, "@@OLD_WINDOW@@": OLD_WINDOW, "@@BAND@@": BAND, "@@STATS@@": STATS,
             "@@FOOT@@": FOOT, "@@ENCH@@": ENCH, "@@SCREEN@@": SCREEN, "@@RESTORE@@": RESTORE, "@@TILES@@": TILES,
             "@@LENS@@": LENS_JS, "@@THIN@@": THIN_JS}.items():
    HARNESS = HARNESS.replace(k, v)

# ---- the cases ------------------------------------------------------------------------------------------
# [parses in view, lens] -> the window's bounds, how many parses it holds and the half-width used, per source
WINDOWS = [((101, 50), {"live": (40, 60, 21, 10), "ptr": (25, 75, 51, 25)}),
           ((101, 0), {"live": (0, 10, 11, 10), "ptr": (0, 25, 26, 25)}),
           ((101, 99), {"live": (89, 100, 12, 10), "ptr": (74, 100, 27, 25)}),
           ((101, 10), {"live": (0, 20, 21, 10), "ptr": (0, 35, 36, 25)}),
           ((4, 50), {"live": (40, 60, 0, 10), "ptr": (25, 75, 2, 25)}),        # 4 parses sit at 0, 33, 67 and 100
           ((3, 30), {"live": (20, 40, 0, 10), "ptr": (5, 55, 1, 25)}),
           ((3, 85), {"live": (75, 95, 0, 10), "ptr": (60, 100, 1, 25)}),
           ((1, 50), {"live": (40, 60, 1, 10), "ptr": (25, 75, 1, 25)}),          # one parse reads as p50
           # the test realm widens a window that holds no parse to the nearest one; live keeps it empty
           ((2, 50), {"live": (40, 60, 0, 10), "ptr": (0, 100, 2, 50)}),          # two parses sit at p0 and p100
           ((2, 30), {"live": (20, 40, 0, 10), "ptr": (0, 60, 1, 30)}),
           ((2, 99), {"live": (89, 100, 1, 10), "ptr": (74, 100, 1, 25)}),
           ((1, 85), {"live": (75, 95, 0, 10), "ptr": (50, 100, 1, 35)}),
           ((1, 0), {"live": (0, 10, 0, 10), "ptr": (0, 50, 1, 50)}),
           ((0, 50), {"live": (40, 60, 0, 10), "ptr": (25, 75, 0, 25)})]
OLD_CASES = [(Y, 7919 * Y + 13) for Y in (1, 2, 3, 4, 5, 7, 9, 12, 17, 25, 40, 64, 99, 150, 233, 400, 777, 1000, 1500, 2500)]
# [the spec's parses in view (g.n), parses in view (the window's Y), lens]
BANDS = [(1, 1, 50), (2, 2, 50), (1001, 1001, 50), (2, 2, 30), (1, 1, 85)]
# [parses in view, lens] for the Spec Frame's stats block
STATS_CASES = [(101, 50), (2, 50), (1, 85), (2, 30)]
FEET = [(1, 1, 1), (2, 1, 2), (5, 5, 1), (36, 33, 21), (1, 1, 2)]

# Enchants: slots Head, Shoulder, Off hand (codes 1-based into the slot's vocabulary, 0 = none)
ESLOTS = [0, 2, 16]
VOCAB = [[{"n": "Arcane Gleam"}, {"n": "Silver Thread"}], [{"n": "Stormguard"}], [{"n": "Dawnblade"}]]


def rows(spec):
    """[(count, known, [head, shoulder, offhand enchant], offhand item)...] -> one row per parse; the off hand's item
    code is 1 (a listed off hand) unless given, 0 for a two-handed player"""
    out = []
    for s in spec:
        cnt, known, en = s[:3]
        oh = s[3] if len(s) > 3 else 1
        out += [{"known": known, "en": en, "oh": oh} for _ in range(cnt)]
    return out


ENCH_CASES = [
    # a window of two unenchanted players in a view that enchants head and shoulder; nobody wears an off-hand
    # enchant: the window rule dropped every row, the view keeps head and shoulder at "none 100%"
    ("two unenchanted players", rows([(2, True, [0, 0, 0]), (18, True, [1, 1, 0])]), [0, 1]),
    # a dead slot (off hand: 1 of 40 in view, 2.5%) with its straggler in a window of ten (10%): no row
    ("a straggler in the window", rows([(1, True, [1, 1, 1]), (39, True, [1, 1, 0])]), list(range(10))),
    # off hand enchanted by 30% of the view; the window's five carry two-handers: no off hand, no Off hand row
    ("a two-handed window", rows([(5, True, [2, 1, 0], 0), (9, True, [1, 1, 1]), (16, True, [1, 1, 0], 0)]), list(range(5))),
    # the same view, a window of five who carry an off hand and left it bare: "none 100%"
    ("a window that left its off hands bare", rows([(5, True, [2, 1, 0]), (9, True, [1, 1, 1]), (16, True, [1, 1, 0], 0)]), list(range(5))),
    # an off hand outside the slot's listed items still shows by its enchant: the row stays
    ("an unlisted off hand, enchanted", rows([(3, True, [1, 1, 1], 0), (2, True, [1, 1, 0], 0), (15, True, [1, 1, 1])]), list(range(5))),
    # four two-handers and one bare off hand: someone carries one, so the row stays, and as on live the two-handers
    # count among "none" (reading the row over the off hands carried alone is a change of live's figures, left open)
    ("a mostly two-handed window with one bare off hand", rows([(1, True, [1, 1, 0]), (4, True, [1, 1, 0], 0), (15, True, [1, 1, 1])]), list(range(5))),
    # parses whose gear is not known count for nothing: 30 unknown carrying an off-hand code would make 30 of 50
    # enchanted; over the 20 known parses the slot is dead
    ("unknown gear does not count", rows([(30, False, [0, 0, 1]), (20, True, [1, 1, 0])]), list(range(30, 50))),
    # a view that enchants nothing at all: no row, and the tab says so through csNoEnchHTML (an empty pane here)
    ("a view that enchants nothing", rows([(12, True, [0, 0, 0])]), list(range(12))),
    # ten players who all agree: one row each, nothing behind it, so no expander
    ("a window that agrees", rows([(12, True, [1, 1, 0]), (8, True, [2, 1, 0])]), list(range(10))),
    # windows of ten, so live's floor is met: ten two-handers in a view half of which enchants its off hand
    ("ten two-handers", rows([(10, True, [1, 1, 0], 0), (10, True, [1, 1, 1])]), list(range(10))),
    # ...and ten one-handers who left it bare
    ("ten bare off hands", rows([(10, True, [1, 1, 0]), (10, True, [1, 1, 1])]), list(range(10))),
    # a slot at exactly the line (shoulder: 1 of 20 in view, 5.0%) is enchantable: the window's ten keep its row
    ("a slot at exactly 5%", rows([(1, True, [1, 1, 0]), (19, True, [1, 0, 0])]), list(range(1, 11))),
    # a window that disagrees on its head, with the Head row opened: the alternative prints its share with its n
    ("a window that disagrees, opened", rows([(6, True, [1, 1, 0]), (4, True, [2, 1, 0]), (10, True, [1, 1, 1])]), list(range(10))),
]
ENCH_OPEN = [0]          # the Head row is opened in every case; only a row with alternatives has anything to open

# renderScreen: the window's parses and their records (indices), and whether the spec has parses in view
SCREEN_CASES = [
    ("a window of a Folio record alone", {"g": True, "win": [0], "gear": [], "bld": [], "fol": [0]}),
    ("a window of gear", {"g": True, "win": [0, 1], "gear": [0], "bld": [], "fol": []}),
    ("a window of parses with no record", {"g": True, "win": [0], "gear": [], "bld": [], "fol": []}),
    ("a window that holds no parse", {"g": True, "win": [], "gear": [], "bld": [], "fol": []}),
    ("a spec with no parse in view", {"g": False, "win": [], "gear": [], "bld": [], "fol": []}),
    # Enchants & Crafted: a window at or above the floor whose players wear no enchant and no crafted piece says so with its n
    ("Enchants over a window with nothing enchanted or crafted", {"g": True, "win": [0, 1], "gear": [0, 1], "bld": [], "fol": [], "tab": "ench", "ench": ""}),
    ("Enchants over a window with an enchant", {"g": True, "win": [0, 1], "gear": [0, 1], "bld": [], "fol": [], "tab": "ench"}),
]

PLACE_CLASSES = ["DeathKnight", "Paladin", "Priest", "Rogue", "Warrior"]
PLACE_SPECS = ["Arms", "Assassination", "Blood", "Discipline", "Frost", "Holy", "Protection", "Shadow"]
# class index, spec index, role index (0 DPS, 1 Healer, 2 Tank)
PLACE_ROWS = [(0, 4, 0), (0, 4, 0), (0, 2, 2), (1, 5, 1), (1, 6, 2), (2, 3, 1), (2, 7, 0), (3, 1, 0), (4, 0, 0), (4, 6, 2)]
PK = {"DeathKnight Frost": 4, "DeathKnight Blood": 2, "Paladin Holy": 105, "Paladin Protection": 106,
      "Priest Discipline": 203, "Priest Shadow": 207, "Rogue Assassination": 301, "Warrior Protection": 406}
RESTORE_CASES = [
    ("a healer's place by number under the opening DPS filter", {"hash": "#cs=203.gear", "role": ["DPS"]}),
    ("a tank's place by name (the switch of source)", {"hash": "#cs=Warrior|Protection.ench", "role": ["DPS"]}),
    ("a DPS place", {"hash": "#cs=4.tal", "role": ["DPS"]}),
    ("a healer's place on a page with every role", {"hash": "#cs=105.folio", "role": []}),
    ("a healer's place the filter holds already", {"hash": "#cs=203.gear", "role": ["Healer"]}),
    ("a tank's place under DPS and Healer", {"hash": "#cs=DeathKnight|Blood.gear~lean", "role": ["DPS", "Healer"]}),
    ("a place this payload does not hold", {"hash": "#cs=Monk|Mistweaver.gear", "role": ["DPS"]}),
    ("a number past the lists", {"hash": "#cs=4242.gear", "role": ["DPS"]}),
    ("not a place", {"hash": "#ptr", "role": ["DPS"]}),
    ("the screen is open already", {"hash": "#cs=203.gear", "role": ["DPS"], "screen": True}),
    # a place the chart the page opens with does not list (the gate, a key range, a role): it returns all the same
    ("a DPS place the opening chart does not list", {"hash": "#cs=301.gear", "role": ["DPS"], "chart": [4, 207, 400]}),
    ("a tank's place the chart of its role does not list either", {"hash": "#cs=406.tal", "role": ["DPS"], "chart": [4]}),
    ("hero talents split: a place the chart does not list opens on the hero tree of its first row", {"hash": "#cs=301.5.gear", "role": ["DPS"], "merge": False, "chart": [4]}),
]

# Crafted & embellishments over a window's model: (name, model) -> what the head and the table hold
def craft_model(total, any_n, emb, un_n=0, by_slot=()):
    return {"bySlot": [{"slot": 1, "lab": lab, "c": c, "e": {"n": n, "cr": 1}} for lab, n, c in by_slot],
            "emb": [{"name": n, "n": c} for n, c in emb], "sets": [[n] for n, c in emb for _ in range(c)],
            "anyN": any_n, "oneN": any_n, "twoN": 0, "unN": un_n, "total": total}


# windows of ten or more, so live's floor of 10 known parses is met and both sources draw the section
CRAFTED_CASES = [
    ("twelve players, five embellished with one piece each", craft_model(12, 5, [("Darkmoon Sigil", 3), ("Blessed Weapon Grip", 2)])),
    ("ten players, the one embellished piece unnamed: the table holds the remainder alone", craft_model(10, 1, [], un_n=1)),
    ("eleven players, a crafted neck and nobody embellished: no table of headers over no row", craft_model(11, 0, [], by_slot=[("Neck", "Crafted Neck", 4)])),
]
payload = {"windows": [list(w) for w, _ in WINDOWS], "oldCases": OLD_CASES, "bands": BANDS, "stats": STATS_CASES, "feet": FEET,
           "crafted": [{"M": m} for _, m in CRAFTED_CASES],
           "ench": {"eslots": ESLOTS, "vocab": VOCAB, "open": ENCH_OPEN, "cases": [{"rows": r, "win": w} for _, r, w in ENCH_CASES]},
           "screen": [c for _, c in SCREEN_CASES],
           "restore": {"classes": PLACE_CLASSES, "specs": PLACE_SPECS, "rows": PLACE_ROWS, "cases": [c for _, c in RESTORE_CASES]},
           "tiles": [{"src": "live", "pay": {}}, {"src": "ptr", "pay": {"wowhead_env": "ptr-2"}}, {"src": "ptr", "pay": {"wowhead_env": "../x"}}]}

with tempfile.TemporaryDirectory() as td:
    js = pathlib.Path(td) / "h.js"; pj = pathlib.Path(td) / "p.json"
    js.write_text(HARNESS, encoding="utf-8"); pj.write_text(json.dumps(payload), encoding="utf-8")
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
if run.returncode != 0:
    print(run.stderr[-3000:])
    print("FAIL  the harness did not run")
    sys.exit(1)
O = json.loads(run.stdout)
L, T = O["live"], O["ptr"]

# ---- the window -----------------------------------------------------------------------------------------
check(L["half"] == 10 and T["half"] == 25 and L["fit"] is False and T["fit"] is True,
      f"the half-width and the widening are the source's: live ±{L['half']} fit {L['fit']}, the test realm ±{T['half']} fit {T['fit']}")
for (w, want), lw, tw in zip(WINDOWS, L["win"], T["win"]):
    got = {"live": (lw["lo"], lw["hi"], lw["n"], lw["half"]), "ptr": (tw["lo"], tw["hi"], tw["n"], tw["half"])}
    check(got == want, f"view of {w[0]}, lens p{w[1]}: window, count and half-width {got}")
check(L["old"]["diff"] == 0 and L["old"]["same"] == len(OLD_CASES) * 21,
      f"live's window is the one it always was, at ±10: {L['old']['same']} cases equal to the old computation, {L['old']['diff']} differ")
emptyT = dict((y, e) for y, e in T["emptyAt"]); emptyL = dict((y, e) for y, e in L["emptyAt"])
check(all(emptyT[y] == 0 for y in range(1, 13)),
      "on the test realm a view of 1 to 12 parses has a parse in its window at every lens from p0 to p100: " + str([emptyT[y] for y in range(1, 13)]))
check(all(emptyL[y] > 0 for y in range(1, 6)) and all(emptyL[y] == 0 for y in range(6, 13)),
      "on live (±10, no widening) a view of 1 to 5 parses has an empty window at some lens and one of 6 or more never: " + str([emptyL[y] for y in range(1, 13)]))
check(T["halfOK"] == 12 * 101 and L["halfOK"] == 12 * 101,
      f"the half-width used is the source's, or on the test realm the nearest parse's distance in whole points where that is wider, at every lens of every view of 1 to 12 parses: live {L['halfOK']}, the test realm {T['halfOK']} of {12 * 101} {T['halfBad'] or L['halfBad']}")
check(L["held"] == [80, 100, 21] and T["held"] == [65, 100, 36], f"with no lens given the window reads the page's lens (p90): live {L['held']}, the test realm {T['held']}")

# ---- what the band and the stats block print ------------------------------------------------------------
BAND_SUB = {"live": ["players around p50 (lens ±10) · n=1 of 1 in view · gear known 100% · builds known 100%",
                     "players around p50 (lens ±10) · n=0 of 2 in view",
                     "players around p50 (lens ±10) · n=201 of 1,001 in view · gear known 100% · builds known 100%",
                     "players around p30 (lens ±10) · n=0 of 2 in view",
                     "players around p85 (lens ±10) · n=0 of 1 in view"],
            # the test realm prints each share with its n beside it (SOURCES.csShareN, #27)
            "ptr": ["players around p50 (lens ±25) · n=1 of 1 in view · gear known 100% n=1 · builds known 100% n=1",
                    "players around p50 (lens ±50) · n=2 of 2 in view · gear known 100% n=2 · builds known 100% n=2",
                    "players around p50 (lens ±25) · n=501 of 1,001 in view · gear known 100% n=501 · builds known 100% n=501",
                    "players around p30 (lens ±30) · n=1 of 2 in view · gear known 100% n=1 · builds known 100% n=1",
                    "players around p85 (lens ±35) · n=1 of 1 in view · gear known 100% n=1 · builds known 100% n=1"]}
for src, O2 in (("live", L), ("ptr", T)):
    got = [b["sub"] for b in O2["band"]]
    check(got == BAND_SUB[src], f"{src}: the band's second line is the lens with the half-width it used, its counts and the coverage, and nothing else: {got}")
    b1, b2, b3 = (b["text"] for b in O2["band"][:3])
    check("1 parse · median dps 666k" in b1 and "1 parses" not in b1 and "2 parses · median dps" in b2 and "1,001 parses ·" in b3,
          f"{src}: the band's count is singular at one only: '{b1[:60]}'")
# the small views of STATS_CASES (the first, of 101 parses, is held by its prefix and suffix below)
STATS_WANT = {"live": [None, "players around p50 (lens ±10) · n=0", "players around p85 (lens ±10) · n=0",
                       "players around p30 (lens ±10) · n=0"],
              "ptr": [None, "players around p50 (lens ±50) · n=2 · 1,000–1,100 dps ⚖", "players around p85 (lens ±35) · n=1 · 1,000–1,000 dps ⚖",
                      "players around p30 (lens ±30) · n=1 · 1,000–1,060 dps ⚖"]}
check(L["stats"][0].startswith("players around p50 (lens ±10) · n=21 · ") and L["stats"][0].endswith(" dps ⚖")
      and T["stats"][0].startswith("players around p50 (lens ±25) · n=51 · ") and T["stats"][0].endswith(" dps ⚖"),
      "the Spec Frame's stats block prints the half-width, the window it reads and its dps range: " + L["stats"][0] + " | " + T["stats"][0])
for src, O2 in (("live", L), ("ptr", T)):
    got = O2["stats"][1:]
    check(got == STATS_WANT[src][1:], f"{src}: over a small view the stats block prints the half-width it used, and no dps range over a window that holds no parse: {got}")
# a window that holds parses none of whose stats are known: the window's dps range is printed (it is the window's), and
# the block says there is no stats-known parse in it; only a window that holds no parse goes without the range
STATS_NONE_WANT = {"live": [["players around p50 (lens ±10) · n=0 · 5,000–7,000 dps ⚖", "no stats-known parses in this window"], None, None, None],
                   "ptr": [["players around p50 (lens ±25) · n=0 · 3,500–8,500 dps ⚖", "no stats-known parses in this window"],
                           ["players around p50 (lens ±50) · n=0 · 1,000–1,100 dps ⚖", "no stats-known parses in this window"],
                           ["players around p85 (lens ±35) · n=0 · 1,000–1,000 dps ⚖", "no stats-known parses in this window"],
                           ["players around p30 (lens ±30) · n=0 · 1,000–1,060 dps ⚖", "no stats-known parses in this window"]]}
for src, O2 in (("live", L), ("ptr", T)):
    got = [g if w is not None else None for g, w in zip(O2["statsNone"], STATS_NONE_WANT[src])]
    check(got == STATS_NONE_WANT[src], f"{src}: a window of parses with no stat known prints its dps range and says it holds no stats-known parse: {got}")
check([g[0] for g in L["statsNone"][1:]] == STATS_WANT["live"][1:],
      "live, the same small views with no stat known: a window that holds no parse has no range, as before: " + str([g[0] for g in L["statsNone"][1:]]))
FOOT_WANT = ["1 parse · 1 run · 1 char · day0 – day6", "2 parses · 1 run · 2 chars · day0 – day6", "5 parses · 5 runs · 1 char · day0 – day6",
             "36 parses · 33 runs · 21 chars · day0 – day6", "1 parse · 1 run · 2 chars · day0 – day6"]
for src, O2 in (("live", L), ("ptr", T)):
    got = [f[:f.index("day6") + 4] for f in O2["foot"]]
    check(got == FOOT_WANT, f"{src}: the Spec Frame's foot takes the singular at one, count by count: {got}")

# ---- Enchants -------------------------------------------------------------------------------------------
HS = ["Head | Arcane Gleam | 100.0% | n=10", "Shoulder | Stormguard | 100.0% | n=10"]
ENCH_WANT = {
    "two unenchanted players": {"live": "thin", "ptr": ["Head | none | 100.0% | n=2", "Shoulder | none | 100.0% | n=2"]},
    "a straggler in the window": {"both": HS},
    "a two-handed window": {"live": "thin", "ptr": ["Head | Silver Thread | 100.0% | n=5", "Shoulder | Stormguard | 100.0% | n=5"]},
    "a window that left its off hands bare": {"live": "thin", "ptr": ["Head | Silver Thread | 100.0% | n=5", "Shoulder | Stormguard | 100.0% | n=5", "Off hand | none | 100.0% | n=5"]},
    "an unlisted off hand, enchanted": {"live": "thin", "ptr": ["Head | Arcane Gleam | 100.0% | n=5", "Shoulder | Stormguard | 100.0% | n=5", "Off hand | Dawnblade | 60.0% | n=3"]},
    "a mostly two-handed window with one bare off hand": {"live": "thin", "ptr": ["Head | Arcane Gleam | 100.0% | n=5", "Shoulder | Stormguard | 100.0% | n=5", "Off hand | none | 100.0% | n=5"]},
    "unknown gear does not count": {"both": ["Head | Arcane Gleam | 100.0% | n=20", "Shoulder | Stormguard | 100.0% | n=20"]},
    "a view that enchants nothing": {"both": "empty"},
    "a window that agrees": {"both": HS},
    "ten two-handers": {"both": HS},
    "ten bare off hands": {"both": HS + ["Off hand | none | 100.0% | n=10"]},
    "a slot at exactly 5%": {"both": ["Head | Arcane Gleam | 100.0% | n=10", "Shoulder | none | 100.0% | n=10"]},
    "a window that disagrees, opened": {"both": ["Head | Arcane Gleam | 60.0% | n=6", "Shoulder | Stormguard | 100.0% | n=10", "Off hand | none | 100.0% | n=10"]},
}
for (name, _, _), le, te in zip(ENCH_CASES, L["ench"], T["ench"]):
    want = ENCH_WANT[name]
    for src, e in (("live", le), ("ptr", te)):
        w = want.get("both", want.get(src))
        if w == "thin":
            ok = e["text"].startswith("Enchants n=") and "under 10" in e["text"] and not e["rows"]
        elif w == "empty":
            ok = e["empty"]
        elif name == "a window that disagrees, opened":
            # the opened Head row: its mark, and its alternative with its share and its n (#27)
            ok = e["rows"] == w and e["marks"] == ["−", "", ""] and e["expanders"] == 1 and e["alts"] == ["Silver Thread | 40.0% | n=4"]
        elif name == "an unlisted off hand, enchanted":
            # the Off hand row has the two bare players behind it, closed
            ok = e["rows"] == w and e["marks"] == ["", "", "+"] and e["expanders"] == 1 and not e["alts"]
        else:
            ok = e["rows"] == w and e["expanders"] == 0 and all(m == "" for m in e["marks"])
        check(ok, f"{src}, {name}: {e['rows'] if e['rows'] else ('(no pane)' if e['empty'] else e['text'])}{' alts ' + str(e['alts']) if e['alts'] else ''}")
tables = [e for e in L["ench"] + T["ench"] if e["rows"]]
check(tables and all(e["sortCols"] == ["slot", "ench", "share", "n"] and e["sorted"] == ["asc", "slot"] for e in tables),
      f"every Enchants table's header sorts (#12): columns {tables[0]['sortCols']}, sorted {tables[0]['sorted']}, on {len(tables)} tables")
check(all(re.search(r"\| n=[\d,]+$", a) for e in L["ench"] + T["ench"] for a in e["alts"]) and sum(len(e["alts"]) for e in L["ench"] + T["ench"]) == 2,
      "an opened Enchants row's alternatives print their share with their n (#27): " + str([a for e in T["ench"] for a in e["alts"]]))

# ---- Crafted & embellishments ----------------------------------------------------------------------------
CRAFTED_WANT = {  # (head, table drawn, rows) per source; the head's share carries its n on the test realm (#27)
    "twelve players, five embellished with one piece each": {
        "live": ("0 slots · 42% of players embellished", True, ["Darkmoon Sigil | 3 | 25.0%", "other named (1) | 2 | 16.7%"]),
        "ptr": ("0 slots · 42% of players embellished n=5", True, ["Darkmoon Sigil | 3 | 25.0%", "Blessed Weapon Grip | 2 | 16.7%"])},
    "ten players, the one embellished piece unnamed: the table holds the remainder alone": {
        "live": ("0 slots · 10% of players embellished · naming degraded", True, ["unidentified | 1 | 10.0%"]),
        "ptr": ("0 slots · 10% of players embellished n=1 · naming degraded", True, ["unidentified | 1 | 10.0%"])},
    "eleven players, a crafted neck and nobody embellished: no table of headers over no row": {
        "live": ("1 slot · 0% of players embellished", False, []),
        "ptr": ("1 slot · 0% of players embellished n=0", False, [])},
}
for (name, _), lc, tc in zip(CRAFTED_CASES, L["crafted"], T["crafted"]):
    for src, g in (("live", lc), ("ptr", tc)):
        got = (g["head"], g["table"], g["rows"])
        check(got == CRAFTED_WANT[name][src], f"{src}, Crafted & embellishments, {name}: {got}")
check(all(g["prev"].startswith("carried by ") for g in L["crafted"] + T["crafted"]), "the prevalence line is there in every case, a table or none")

# ---- renderScreen: tabs or "no builds data" ---------------------------------------------------------------
SCREEN_WANT = {"a window of a Folio record alone": "[ladder][band][tabs][gear]",
               "a window of gear": "[ladder][band][tabs][gear]",
               "a window of parses with no record": "[ladder][band][no builds data for this spec yet]",
               "a window that holds no parse": "[ladder][band]",
               "a spec with no parse in view": "[ladder][band]",
               "Enchants over a window with nothing enchanted or crafted": "[ladder][band][tabs][noench]",
               "Enchants over a window with an enchant": "[ladder][band][tabs][ench]"}
for (name, _), got in zip(SCREEN_CASES, O["screen"]):
    check(got.replace(" ", "") == SCREEN_WANT[name].replace(" ", ""), f"the screen over {name}: {got}")

# ---- the place restored from the address ----------------------------------------------------------------
R0 = dict(zip([n for n, _ in RESTORE_CASES], O["restore"]))
def r(name): return R0[name]
x = r("a healer's place by number under the opening DPS filter")
check(x["role"] == ["Healer"] and x["sameSet"] and x["render"] == 1 and len(x["chips"]) == 1 and x["chips"][0]["on"] == ["Healer"]
      and x["chips"][0]["same"] and x["chips"][0]["items"] == ["DPS", "Healer", "Tank"] and x["enter"] == [{"k": 203, "tab": "gear", "onChart": True}],
      f"a healer's place opens under Healer: the chips redrawn on the same set, one render, the screen on the spec: {x['role']} {x['enter']}")
x = r("a tank's place by name (the switch of source)")
check(x["role"] == ["Tank"] and x["render"] == 1 and x["enter"] == [{"k": 406, "tab": "ench", "onChart": True}], f"a tank's place by name opens under Tank: {x['role']} {x['enter']}")
x = r("a DPS place")
check(x["role"] == ["DPS"] and x["render"] == 0 and not x["chips"] and x["enter"] == [{"k": 4, "tab": "tal", "onChart": True}], f"a DPS place changes no filter: {x['role']} {x['enter']}")
x = r("a healer's place on a page with every role")
check(x["role"] == [] and x["render"] == 0 and not x["chips"] and x["enter"] == [{"k": 105, "tab": "folio", "onChart": True}], f"every role: no filter changes: {x['role']} {x['enter']}")
x = r("a healer's place the filter holds already")
check(x["role"] == ["Healer"] and x["render"] == 0 and not x["chips"], f"a filter that holds the place stays: {x['role']}")
x = r("a tank's place under DPS and Healer")
check(x["role"] == ["Tank"] and x["render"] == 1 and x["enter"] == [{"k": 2, "tab": "gear", "onChart": True}] and x["lean"] is True,
      f"a filter of several roles that holds none of the place's rows gives way to the spec's role: {x['role']} {x['enter']}")
for name in ("a place this payload does not hold", "a number past the lists", "not a place", "the screen is open already"):
    x = r(name)
    check(x["role"] == ["DPS"] and x["render"] == 0 and not x["chips"] and not x["enter"], f"{name}: no filter changes and no screen opens {x['replace']}")
x = r("a DPS place the opening chart does not list")
check(x["role"] == ["DPS"] and x["render"] == 0 and not x["chips"] and x["enter"] == [{"k": 301, "tab": "gear", "onChart": False}] and not x["replace"],
      f"a place the opening chart does not list opens all the same, no filter changed: {x['role']} {x['enter']}")
x = r("a tank's place the chart of its role does not list either")
check(x["role"] == ["Tank"] and x["render"] == 1 and x["enter"] == [{"k": 406, "tab": "tal", "onChart": False}],
      f"a tank's place off its role's chart opens under Tank: {x['role']} {x['enter']}")
x = r("hero talents split: a place the chart does not list opens on the hero tree of its first row")
check(x["enter"] == [{"k": 301 * 200 + 0, "tab": "gear", "onChart": False}] and x["render"] == 0,
      f"hero talents split, a place off the chart: the spec's first hero tree ({x['enter']})")
check(r("a place this payload does not hold")["replace"] == ["/wowlogs/"] and r("not a place")["replace"] == [],
      "a place the payload does not hold is taken out of the address; an address with no place is left alone")
check(all(x["filtersKept"] for x in O["restore"]),
      "a restored place changes no filter but the role: the gate, keys, periods, dungeons, regions, timed, lens and modes as the page opened: "
      + str([n for (n, _), x in zip(RESTORE_CASES, O["restore"]) if not x["filtersKept"]]))
check(all(not x["stored"] for x in O["restore"]),
      "nothing is stored in the browser when a place is restored (the address is the only state): " + str([x["stored"] for x in O["restore"] if x["stored"]]))

# ---- wowhead addresses -----------------------------------------------------------------------------------
check(O["tiles"][0] == ["https://www.wowhead.com/item=285241", "https://www.wowhead.com/spell=1234567"]
      and O["tiles"][1] == ["https://www.wowhead.com/ptr-2/item=285241", "https://www.wowhead.com/ptr-2/spell=1234567"]
      and O["tiles"][2] == O["tiles"][0], f"item and rune links carry the payload's wowhead environment, and only a plain one: {O['tiles']}")
anchors = re.findall(r"""<a class="whico" href="'\+([^\n]*)""", html)
check(len(anchors) == 3 and all(a.startswith("whURL(WH_ENV,") for a in anchors) and html.count("https://www.wowhead.com/") == 1
      and 'return "https://www.wowhead.com/"+(env?env+"/":"")+kind+"="+(+id);' in html,
      "every wowhead link of the screen (item icons, Folio runes, talent nodes) is written by whURL with the payload's environment: "
      + ", ".join(a[:a.index(")") + 1] for a in anchors))

if fails:
    print(f"\nFAIL  {fails} check(s) failed")
    sys.exit(1)
print("\nPASS")
