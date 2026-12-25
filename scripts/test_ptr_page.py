#!/usr/bin/env python3
"""The page's two sources, live and the public test realm (PTR): the page's own functions, cut out of
site/index.html and run under node.

Owner, 2026-12-21: "add back in a PTR toggle and start reading reports from PTR. ... don't leave anything in a
broken state."

The page reads ONE source per page load. Which one is in the query string (?src=ptr; nothing is live), so Reset
filters and the new-version toast, both reloads, keep it, and nothing one payload left in memory is ever read
against the other's rows. test_site_contract.py pins the wiring as text. This file RUNS the logic:

  * the source a query string names: only ?src=<a source of the table>, whatever else the address carries;
  * the table of sources: the two records, key for key (the folder, the title, the gate and its slider, the key
    range, the Top Comps minimum, the late-run hours, the Archon replica), and live's equal to what the static
    markup ships, so nothing flashes on a live load;
  * every data file is asked for in the source's folder, and in which order: the gzipped payload first and the
    plain one second, on both sources (the test realm's builder writes it gzipped always, so its load never
    begins with a request that answers 404); the footer names the file that loaded;
  * a test realm with nothing to show (no file, a file that is not a payload, no rows, a payload the page cannot
    stand on) sends the page to live by location.replace with the query dropped, once, and prints nothing; live
    with nothing to show stays and says what failed;
  * the one question a live page asks about the test realm: once, after the payload, ptr/meta.json with
    cache "no-cache"; rows above zero draw the switch; no file, bad JSON, rows 0, a refused request draw
    nothing and print nothing; a page on the test realm asks nothing and draws the switch before any data;
  * a click on the other source is a full page load on the same path; the Character screen's place is handed
    over BY NAME (a #cs= number is an index into one payload's lists) and looked up in the lists of the payload
    it lands on; a name or a number that payload does not hold is no place; the lean reading goes with the Gear tab
    only;
  * the minimum-characters slider at 1 is 1 in every view on both sources, so the "N of M shown" chip, which sets 1,
    shows every group (user_prefs #27); at every other setting the gate scales as it did;
  * the browser tab's title: live's the one its page has always set, the test realm's "PTR · " before it;
  * the key range a source opens on; the late-run sentence at each source's hours;
  * before the page's script has run: the one line of script in the head holds live's title, Archon chip and
    Compare: Gear button back whenever the address names a source, and the boot releases them on every source.

The decisions of 2026-12-21 on what the test realm's files are, each RUN here on the page's own code:

  * item levels are withheld there: on a payload without them the Compare: Gear button is held unseen in its
    place on the test realm (so the switch beside it sits where it sits on live) and is not drawn on live;
  * the test realm's own icons (payload.own_icons): a listed name is asked for in the source's folder, every
    other name at the site root, each once; live, and a payload without the list, find icons as they always did;
  * wowhead's test environment (payload.wowhead_env) is a path segment of every wowhead address the page
    writes, when it is a plain segment; the link carries the attributes it carried;
  * the untimed-runs hint is a sentence about live's collection and is not computed on the test realm;
  * a run with no timer verdict leaves under "Timed only": the period note counts the runs so left out;
  * the Character screen's floors are the source's: 10 known parses and 3 wearers on live, 1 and 1 on the test
    realm, where every tab prints what the window holds with its n: the Talents pane's row model on either side of
    each floor, and the band's shares (timed, gear and builds known, the top build, the hero trees) and the Talents
    head's hero shares at n = 1, 2 and 3, each beside its n on the test realm and as live has always printed them on
    live;
  * Trajectory's caption counts the cards drawn, run through the whole of renderTrend on a ladder where one of the
    first groups draws nothing, in both views, and a sentence names a bucket by its date, never "now"; a group with
    exactly the parse floor at the base has a reading there; and over 1,000 ladders made up at random, in every
    reading, view and sort, each caption the page writes is one sentence that counts every group it leaves out once
    and shows as many groups as it draws;
  * every icon and wowhead address the talent trees, the change strip and the ledger write, and a Folio rune's image
    asked for once (a miss removes it, never a second place); a name prints as itself, never with an id.

The switch's x on both sources (the Compare: Gear button held unseen in its place, never taken out of the flow) is a
position: no test here can measure it. It is held by measuring the bar in a browser at 1920x1080 on live and on a
test-realm payload without item levels; this file runs what decides it.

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
    print("SKIP: node is not installed, so the page's source logic was NOT executed")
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


m = re.search(r"^const SOURCES=\{.*?^\};\n", html, re.S | re.M)
assert m, "the table of sources not found in the page"
SOURCES_JS = m.group(0)
SRC_LINE = "const SRC=srcRecord(srcFromQuery(location.search));\n"
assert SRC_LINE in html, "the line that reads the source from the query string not found in the page"

# the one line of script in the head: it runs before the first paint, long before the page's own script
m = re.search(r"</style>\n<script>([^\n]*)</script>\n</head>", html)
assert m, "the head's line of script not found in the page"
HEAD_JS = m.group(1)
assert html[:html.index("<body")].count("<script") == 1, "the head holds one script, the line that holds back live's title"

PURE = "".join([SOURCES_JS] + [block(n) for n in (
    "srcFromQuery", "srcRecord", "srcFile", "srcOwnIcons", "srcIconURL", "srcWhEnv", "whURL", "srcGearButton",
    "srcHref", "srcTitle", "srcRows", "srcFallsBack", "srcMetaOffers",
    "srcKeyDefault", "csNameHash", "csParseHash", "csPlacePk")])
BOOT = "".join([block("srcPlace"), block("srcGoLive"), block("srcBoot"), block("srcAskOther"),
                block("loadJSON", "async "), block("loadSource")])
WARN = "".join([line("retInfo"), line("fmtInt"), block("retentionShort"), block("retentionWarnHTML")])
GATE = block("effMinFor")
TILES = "".join([line("esc"), block("csIcoHTML"), block("folioRuneHTML")])
HINT = "".join([block("keyRangeText"), block("renderTimedHint"), line("syncTimedHint")])
VERDICT = "".join([line("fmtInt"), block("periodCut"), block("periodPass"), block("rowPass"), block("noVerdictRuns"), block("noVerdictNote")])
FLOORS = "".join([line("fmtInt"), block("csSlotEntries"), block("csThinHTML"), block("csNoEnchHTML"), block("trendCap")])
# the Character screen's band, its digest and the Talents head's hero shares: a share with its n where the source asks
SHARE = "".join([line("esc"), line("fmtInt"), block("csNBeside"), block("csHeroDist"), block("csDigestHTML"), block("csBandHTML")])
m = re.search(r"^function csTalentsHTML\(ctx,d\)\{\n(  let scope=\"\";\n.*?)  let h=csSecOpen\(\"talents\",\"Talent builds\",scope\);\n", html, re.S | re.M)
assert m, "the Talents head's hero shares not found in the page"
TALSCOPE_JS = m.group(1)
# the Talents pane's row model, which decides at the floor whether the pane prints
m = re.search(r"^const bldIsHash=.*?\)\);\n", html, re.S | re.M)
assert m, "bldIsHash not found in the page"
TALROWS = m.group(0) + block("csImportOf") + block("csTalentRows")
# the lens window's half-width, the source's (SOURCES.lensHalf): the band prints the window's
m = re.search(r"^const LENS_HALF=[^\n]*;\n", html, re.M)
assert m, "the lens window's half-width not found in the page"
LENS_JS = m.group(0)
# the browser tab's title, as initData sets it from the source and the payload
m = re.search(r"^  document\.title=[^\n]*\n", html, re.M)
assert m and html.count("document.title=") == 1, "the line that sets the browser tab's title not found in the page"
DOCTITLE_JS = m.group(0)
# the icons of the talent trees, the change strip and the ledger: code inside the panes' functions, cut by its text
m = re.search(r"^      let tile='<span class=\"tico'.*?\+'\" target=\"_blank\" rel=\"noopener\">'\+tile\+'</a>';\n", block("csTreePanesHTML"), re.S | re.M)
assert m, "the talent node's tile not found in the page"
TALTILE_JS = m.group(0)
m = re.search(r"^  const cico=\(c,k\)=>.*?onerror=\"this\.remove\(\)\">':'';\n", block("csChangeStripHTML"), re.S | re.M)
assert m, "the change strip's icon not found in the page"
CICO_JS = m.group(0)
m = re.search(r"^  const nmHTML=s=>.*?\n  const ico=\(name,c\)=>.*?\+nmHTML\(name\);\n", block("csDiffLedgerHTML"), re.S | re.M)
assert m, "the ledger's icon not found in the page"
LEDGER_JS = m.group(0)
NAMES_JS = line("esc") + block("itemNameHTML") + block("enchNameHTML")
# Trajectory, the whole of it, and the constants it reads
# the overlay's placements by room (trendStack, trendTicks, trendNameRoom, trendPad), which renderTrend calls: the page's
# own, and a stand-in for the one that measures glyphs on a canvas, which node has not
TREND_ROOM_JS = ("".join(re.search(r"^const %s=\d+;[^\n]*\n" % k, html, re.M).group(0) for k in ("TREND_TICK_GAP", "TREND_MR", "TREND_MARK_W"))
                 + block("trendStack") + block("trendTicks") + block("trendNameRoom") + block("trendPad") + line("trendMarkLeft")
                 + "function trendGlyphs(){ return t=>t.length*6.5 }\n")
TREND_JS = line("esc") + line("fmtInt") + TREND_ROOM_JS + block("renderTrend") + block("trendCap")
TREND_CONST = "".join(re.search(r"^const %s = [^;\n]+;[^\n]*\n" % k, html, re.M).group(0) for k in ("TREND_MAX", "TREND_KEY_FLOOR", "TREND_KEY_MINP", "TREND_ILVL_MINP", "TREND_ILVL_SHARE"))
m = re.search(r"^const CS_THIN=([^;\n]+);[^\n]*\n", html, re.M)
assert m, "the Character screen's thin floor not found in the page"
CS_THIN_JS = m.group(1)
m = re.search(r"^const CS_ENTRY_MIN=([^;\n]+);[^\n]*\n", html, re.M)
assert m, "the Character screen's entry floor not found in the page"
CS_ENTRY_JS = m.group(1)
# Trajectory's two labels of a time bucket: the axis tick and the name a sentence gives it
m = re.search(r"^    (bLabel=b=>daily\?[^\n]*)\n    (bWhen=[^\n]*)\n", html, re.M)
assert m, "Trajectory's bucket labels on the time axis not found in the page"
BUCKET_JS = m.group(1) + "\n" + m.group(2) + "\n"

HARNESS = r"""
const zlib=require('zlib');
const P=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));
const out={};
%(PURE)s
out.table=SOURCES;
out.fromQuery=P.queries.map(q=>srcFromQuery(q));
out.record=["live","ptr","nope","__proto__",undefined].map(id=>srcRecord(id).id);
out.files=["live","ptr"].map(id=>["data.json","stats.json.gz","builds.json.gz","folio.json.gz","talents.json.gz","meta.json"].map(f=>srcFile(SOURCES[id],f)));
out.href=P.hrefs.map(a=>srcHref(a[0],a[1],a[2]));
out.title=P.titles.map(a=>srcTitle(SOURCES[a[0]],a[1]));
out.rows=P.payloads.map(p=>srcRows(p));
out.falls=["live","ptr"].map(id=>P.payloads.map(p=>srcFallsBack(id,p)));
out.meta=P.metas.map(x=>srcMetaOffers(x));
out.keys=P.keys.map(a=>srcKeyDefault(SOURCES[a[0]],a[1],a[2]));
out.nameHash=P.names.map(a=>csNameHash(a[0],a[1],a[2],a[3]));
out.roundTrip=P.names.map(a=>csParseHash(csNameHash(a[0],a[1],a[2],a[3])));
out.parse=P.hashes.map(h=>csParseHash(h));
out.place=P.places.map(c=>{ const L=P.lists[c.on], pairs=new Map(L.pairs.map(([k,v])=>[k,new Set(v)]));
  const p=typeof c.p==="string"?csParseHash(c.p):c.p; return p?csPlacePk(p,L.classes,L.specs,pairs):"unparsed"; });

// ---- icons and wowhead addresses
out.own=P.owns.map(c=>{ const s=srcOwnIcons(srcRecord(c.src),c.pay); return s?[...s].sort():null; });
out.iconURL=P.icons.map(c=>srcIconURL(srcRecord(c.src),c.own?new Set(c.own):null,c.name));
out.whEnv=P.envs.map(x=>srcWhEnv(x));
out.whURL=P.whs.map(a=>whURL(a[0],a[1],a[2]));
out.tiles=P.tileCases.map(c=>{
  const SRC=srcRecord(c.src), OWN_ICONS=srcOwnIcons(SRC,c.pay), WH_ENV=srcWhEnv(c.pay);
%(TILES)s
  return P.tileItems.map(t=>t.rune?folioRuneHTML(t.rune):csIcoHTML(t.e,"X",true));
});
// ---- the Compare: Gear button with and without item levels
function gearFake(){
  const cls=new Set(), seg={style:{marginRight:""}};
  return {style:{display:"",visibility:""}, parentNode:seg, getBoundingClientRect:()=>({width:60.09375}),
    classList:{toggle(n,v){ if(v) cls.add(n); else cls.delete(n); }, contains:n=>cls.has(n)}};
}
const gearSeen=b=>({display:b.style.display, visibility:b.style.visibility, held:b.classList.contains("held"), margin:b.parentNode.style.marginRight});
out.gearBtn=P.gearBtn.map(([id,has])=>{ const b=gearFake(); srcGearButton(srcRecord(id),b,has); return gearSeen(b); });
// the fonts come in after the first measure (the bar's face is a web font): the margin is measured again
{ let cb=null, w=60.09375; globalThis.document={fonts:{ready:{then(f){ cb=f; }}}};
  const b=gearFake(); b.getBoundingClientRect=()=>({width:w});
  srcGearButton(srcRecord("ptr"),b,false); const first=b.parentNode.style.marginRight;
  w=62.5; if(cb) cb();
  out.gearFont=[first, b.parentNode.style.marginRight, !!cb];
  delete globalThis.document; }
// held at the boot, then the payload: with item levels the button comes back into its segment and the margin goes
out.gearSeq=["ptr","live"].map(id=>{ const b=gearFake(); srcGearButton(srcRecord(id),b,false); srcGearButton(srcRecord(id),b,true); return gearSeen(b); });

// ---- the untimed-runs hint: computed where the collection has the hole it reports
out.hint={};
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), state={timedOnly:false}, el={innerHTML:"?"}, $=x=>x==="timed-hint"?el:null;
  let TIMED_HINT="", hasTimed=true; const R=P.hintRows, N=R.day.length;
%(HINT)s
  renderTimedHint(); const all=el.innerHTML; state.timedOnly=true; syncTimedHint();
  out.hint[id]={measured:TIMED_HINT, allCompleted:all, timedOnly:el.innerHTML};
}

// ---- runs with no timer verdict that "Timed only" leaves out
{ const OUTW=1000; let curMaxDay=-1, state, R, N, projSkip=()=>false;
  const baseMasks=()=>({});
%(VERDICT)s
  out.verdict=P.verdict.map(c=>{ R=c.rows; N=R.run.length; curMaxDay=c.curMaxDay!=null?c.curMaxDay:-1;
    projSkip=c.skip?(i=>c.skip.indexOf(i)>=0):()=>false;
    state=Object.assign({postTune:false, timedOnly:true, klo:2, khi:30, merge:true, elite:false, dayCut:0},c.state||{});
    const weeks=new Set(c.weeks||[]), n=noVerdictRuns(weeks), m=baseMasks();
    let shown=0; for(let i=0;i<N;i++) if(rowPass(i,m)&&periodPass(i,weeks,periodCut(weeks))) shown++;
    return {n, note:noVerdictNote(n).replace(/<[^>]+>/g,"").trim(), html:noVerdictNote(n), shown}; });
}

// ---- the Character screen's floors, and Trajectory's caption
out.floors={};
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), CS_THIN=%(CS_THIN_JS)s, CS_ENTRY_MIN=%(CS_ENTRY_JS)s;
%(FLOORS)s
  out.floors[id]={thin:CS_THIN, entry:CS_ENTRY_MIN,
    sentence:P.thin.map(n=>csThinHTML(n,"gear").replace(/<[^>]+>/g,"")),
    noEnch:csNoEnchHTML(1).replace(/<[^>]+>/g,""),
    listed:P.wearers.map(w=>csSlotEntries(new Map(w),[{id:1},{id:2},{id:3}]).map(x=>[x.v,x.c])),
    cap:P.caps.map(([a,b,c,d])=>trendCap(a,b,c,d))};
}
{ const fmtDay=d=>"day"+d, bucketLo=w=>100-7*w; let bLabel, bWhen;
  out.bucket=[true,false].map(daily=>{
%(BUCKET_JS)s
    return {daily, tick:[0,1,2].map(b=>bLabel(b)), sentence:[0,1,2].map(b=>bWhen(b))}; });
}

// ---- the Talents pane's row model on either side of the floor
out.talRows={};
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), CS_THIN=%(CS_THIN_JS)s;
  const state={elite:false, merge:true}, D={heroes:["Sanlayn","Rider","Unknown"]}, R={hero:new Array(12).fill(0)};
  const bldV=i=>1, dpsAt=i=>500000+i, qp=(a,f)=>a[Math.floor(f*(a.length-1))], dnOn=()=>false, dnSpread=()=>{};
%(TALROWS)s
  out.talRows[id]=P.talRowWins.map(k=>{ const T=csTalentRows({vocab:{bkind:"hash", builds:[{s:"t:0a1b2c"}]}, bldIdx:[...Array(k).keys()]});
    return T?T.rows.map(r=>[r.n,Math.round(r.share)]):null; });
}

// ---- the band, the digest and the Talents head: a share and its n
out.share={};
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), CLASS_COLORS={}, frameScope=()=>"lens", dpsLabel=()=>"Median DPS", fmtDpsM=v=>Math.round(v/1000)+"k";
  const navigator={}, __csCopy=[], hasTimed=true, BUILDSC={};
  let R, D, state, T;
%(LENS)s
  const csTalentRows=d=>T;      // the row model is run above; here its rows are handed in
%(SHARE)s
  function talScope(d){
%(TALSCOPE)s
    return scope; }
  const txt=h=>h.replace(/<[^>]+>/g," ").replace(/\s+/g," ").trim();
  out.share[id]=P.shareCases.map(c=>{
    R={timed:c.timed, hero:c.hero}; D={heroes:["Sanlayn","Rider","Unknown"]}; state={merge:true, pctl:50}; T=c.T;
    // a window of one to three parses holds them, so lensWindow keeps the source's half-width (it widens only an empty one)
    const d={win:c.win, gearIdx:c.gear, bldIdx:c.bld, L:{idx:c.win, Y:7, half:LENS_HALF}};
    const ctx={cls:"DeathKnight", spec:"Unholy", g:{n:c.win.length, med:575000}};
    return {band:txt(csBandHTML(ctx,d)), scope:txt(talScope(d))};
  });
}

// ---- the icons and links of the talent trees, the change strip and the ledger; names
out.tal=P.tileCases.map(c=>{
  const SRC=srcRecord(c.src), OWN_ICONS=srcOwnIcons(SRC,c.pay), WH_ENV=srcWhEnv(c.pay);
  %(ESC)s
  function talTile(n,nm,ic,sp){
%(TALTILE)s
    return tile; }
%(CICO)s
%(LEDGER)s
  return P.talNodes.map(x=>({tree:talTile({t:x.t},x.nm,x.ic,x.sp), strip:cico(x.ic,""), ledger:ico(x.nm,x.ic)}));
});
{
%(NAMES)s
  out.names=P.nameItems.map(e=>[itemNameHTML(e),enchNameHTML(e)]);
}

// ---- Trajectory, run whole: what the caption counts against what is drawn
{ %(TREND_CONST)s
  const runTrend=c=>{
    const els={trendbox:{clientWidth:900, innerHTML:"", querySelectorAll:()=>[]}, "trend-caption":{textContent:"?"}};
    const $=id=>els[id];
    const TABS=[{id:"avg", betterUp:true, fmt:v=>String(Math.round(v))}];
    const state=Object.assign({trendMetric:"avg", trendAxis:"time", trendNorm:"dps", trajSort:"metric", trendView:"lines", pctl:50, merge:true, klo:2, khi:30}, c.state||{});
    const ILVL={has:false}, R=c.rows, N=R.cls.length;
    const baseMasks=()=>({}), rowPass=()=>true, projSkip=()=>false, dpsAt=i=>R.dps[i], groupKey=i=>R.cls[i]*100+R.spec[i];
    const availWeeks=[0,1,2], fmtDay=d=>"day"+d, bucketLo=w=>100-7*w, bucketHi=w=>107-7*w;
    const ilvlNarrowed=()=>false, ilvlText=()=>"", effMinFor=()=>1, qp=(a,f)=>a[Math.floor(f*(a.length-1))];
    const D={classes:["DeathKnight","Mage","Rogue"], specs:["Blood","Frost","Outlaw","Arcane","Fire","Unholy","Subtlety"], heroes:[], tuning:null, epoch:"2026-01-01"};
    const CLASS_COLORS={}, hasTune=false, usB0=100, gapsIn=()=>[], gapText=()=>"";
    let grid=null; const renderTrendGrid=(box,series)=>{ grid=series.length; };
%(TREND)s
    renderTrend();
    return {caption:els["trend-caption"].textContent, lines:(els.trendbox.innerHTML.match(/class="fat"/g)||[]).length, grid};
  };
  out.trend=P.trendCases.map(runTrend);
  // ladders made up at random, in every reading and both views: what the page writes where no caption is expected
  out.trendGen=P.trendGen.map(runTrend);
}

// ---- the gate, on each source
out.gate={};
for(const id of ["live","ptr"]){ const SRC=srcRecord(id), state={minchars:0}; let ref=0; const refChars=()=>ref;
%(GATE)s
  out.gate[id]=P.gate.map(([mc,pool,r])=>{ state.minchars=mc; ref=r; return effMinFor(pool); });
}

// ---- the browser tab's title, on each source over each payload
out.docTitle={};
for(const id of ["live","ptr"]){ const SRC=srcRecord(id);
  out.docTitle[id]=P.docTitles.map(d=>{ const document={title:"?"};
%(DOCTITLE)s
    return document.title; });
}

// ---- the late-run sentence, at each source's hours
out.warn={};
for(const id of ["live","ptr"]){
  const SRC=srcRecord(id), state={elite:false, compare:false, weeksA:new Set([0]), weeksB:new Set(), reg:new Set()};
  let D={regions:["PTR"], retention:null}, KEEP_BUCKETS=3, outWindowRows=0, weekCounts=new Map([[0,1]]);
%(WARN)s
  out.warn[id]=P.lags.map(c=>{ D.retention={resets:3, max_age_days:23, lag_h:c.lag, stale:!!c.stale}; outWindowRows=c.out||0;
    return retentionWarnHTML().replace(/<[^>]+>/g,"").trim(); });
}

// ---- the page's own boot and load code, around fakes: an address, a server, the handful of elements it touches
function page(search, o){
  o=o||{};
  const calls={assign:[], replace:[], fetch:[], init:[], printed:[]};
  const location={search, pathname:o.pathname||"/wowlogs/", hash:"", assign(u){calls.assign.push(u)}, replace(u){calls.replace.push(u)}};
  const btn=src=>({dataset:{src}, on:null, onclick:null, classList:{toggle(n,v){ this.b.on=!!v }}});
  const buttons=["live","ptr"].map(btn); buttons.forEach(b=>b.classList.b=b);
  const els={srcseg:{hidden:true, querySelectorAll:()=>buttons}, "hero-sub":{textContent:"Midnight Season 2"},
    "archon-chip":{style:{visibility:""}}, "axis-gear-btn":gearFake(),
    loading:{textContent:"", style:{display:""}}, app:{style:{display:""}}};
  const $=id=>els[id];
  const root=new Set(), document={documentElement:{classList:{add(n){root.add(n)}, remove(n){root.delete(n)}}}};
  (function(){ %(HEAD)s })();          // the head's line, on this address, before the page's own script
  const waited=[...root];
  const console={warn(){calls.printed.push("warn")}, error(){calls.printed.push("error")}, log(){calls.printed.push("log")}};
  const files=o.files||{};
  const fetch=(u,opt)=>{ calls.fetch.push(u+" "+((opt&&opt.cache)||"-"));
    if(o.refuse) return Promise.reject(new TypeError("Failed to fetch"));
    const f=files[u];
    if(f===undefined) return Promise.resolve(new Response("not found",{status:404}));
    if(f&&f.gz) return Promise.resolve(new Response(zlib.gzipSync(Buffer.from(JSON.stringify(f.gz)))));
    return Promise.resolve(new Response(typeof f==="string"?f:JSON.stringify(f),{status:200})); };
  let D=o.D||null, state=o.state||{screen:null, frameKey:null, merge:true}, screenTab=o.tab||"gear", gearMode=o.gearMode||"share";
  let PAYLOAD_FILE=null;
  function initData(d,cfg){ calls.init.push(cfg.id+":"+srcRows(d)); if(o.initThrows) throw new Error("boom"); }
  %(SRC_LINE)s
%(BOOT)s
  return {SRC, calls, els, buttons, srcBoot, srcAskOther, loadSource, loadJSON, file:()=>PAYLOAD_FILE, waited, root};
}
const tick=()=>new Promise(r=>setTimeout(r,40));
(async()=>{
  out.load={};
  for(const c of P.loads){
    const pg=page(c.search,{files:c.files, initThrows:c.initThrows, refuse:c.refuse});
    pg.srcBoot(); pg.loadSource(); await tick(); await tick();
    out.load[c.name]={src:pg.SRC.id, fetch:pg.calls.fetch, init:pg.calls.init, replace:pg.calls.replace, assign:pg.calls.assign,
      printed:pg.calls.printed, loading:pg.els.loading.textContent, file:pg.file(), control:!pg.els.srcseg.hidden};
  }
  out.ask={};
  for(const c of P.asks){
    const pg=page(c.search,{files:c.files, refuse:c.refuse});
    pg.srcBoot(); const before=!pg.els.srcseg.hidden; pg.srcAskOther(); await tick(); await tick();
    out.ask[c.name]={fetch:pg.calls.fetch, before, control:!pg.els.srcseg.hidden, printed:pg.calls.printed, replace:pg.calls.replace};
  }
  out.boot={};
  for(const c of P.boots){
    const pg=page(c.search,{pathname:c.pathname, D:c.D, state:c.state, tab:c.tab, gearMode:c.gearMode});
    pg.srcBoot();
    const lit=pg.buttons.filter(b=>b.on).map(b=>b.dataset.src);
    for(const b of pg.buttons) if(b.dataset.src===c.click) b.onclick();
    out.boot[c.name]={lit, control:!pg.els.srcseg.hidden, heroSub:pg.els["hero-sub"].textContent, archon:pg.els["archon-chip"].style.visibility,
      gear:gearSeen(pg.els["axis-gear-btn"]),
      waited:pg.waited, waiting:[...pg.root],
      assign:pg.calls.assign, replace:pg.calls.replace, fetch:pg.calls.fetch};
  }
  // the head's line over every address: [held back before the script, the source the script then finds, still held after the boot]
  out.head=P.queries.filter(q=>typeof q==="string"&&(q===""||q[0]==="?")).map(q=>{ const pg=page(q); const w=pg.waited.slice(); pg.srcBoot(); return [q, w, pg.SRC.id, [...pg.root]]; });
  console.log(JSON.stringify(out));
})().catch(e=>{ console.error(e); process.exit(1); });
""" % {"PURE": PURE, "GATE": GATE, "WARN": WARN, "BOOT": BOOT, "SRC_LINE": SRC_LINE, "HEAD": HEAD_JS, "TILES": TILES, "HINT": HINT,
       "VERDICT": VERDICT, "FLOORS": FLOORS, "CS_THIN_JS": CS_THIN_JS, "CS_ENTRY_JS": CS_ENTRY_JS, "BUCKET_JS": BUCKET_JS,
       "TALROWS": TALROWS, "SHARE": SHARE, "LENS": LENS_JS, "TALSCOPE": TALSCOPE_JS, "TALTILE": TALTILE_JS, "CICO": CICO_JS, "LEDGER": LEDGER_JS,
       "ESC": line("esc"), "NAMES": NAMES_JS, "TREND": TREND_JS, "TREND_CONST": TREND_CONST, "DOCTITLE": DOCTITLE_JS}

# ---- the cases ------------------------------------------------------------------------------------------
QUERIES = [("", "live"), ("?src=ptr", "ptr"), ("?cb=1766300000000&src=ptr", "ptr"), ("?src=ptr&cb=1", "ptr"), ("src=ptr", "ptr"),
           ("?src=live", "live"), ("?src=PTR", "live"), ("?src=", "live"), ("?src=ptr2", "live"), ("?src=__proto__", "live"),
           ("?src=constructor", "live"), ("?src=toString", "live"), ("?cb=5", "live"), ("?ptr", "live"), ("?source=ptr", "live"),
           ("?src=ptr&src=live", "ptr"), ("?src=%70tr", "ptr"), (None, "live")]
HREFS = [(("ptr", "/wowlogs/", ""), "/wowlogs/?src=ptr"), (("live", "/wowlogs/", ""), "/wowlogs/"),
         (("ptr", "/wowlogs/index.html", "#cs=Mage|Arcane.tal"), "/wowlogs/index.html?src=ptr#cs=Mage|Arcane.tal"),
         (("live", "/wowlogs/index.html", "#cs=Mage|Arcane.gear~lean"), "/wowlogs/index.html#cs=Mage|Arcane.gear~lean"),
         (("ptr", "", ""), "/?src=ptr"), (("live", None, None), "/")]
TITLES = [(("live", {"season": "Midnight Season 2"}), "Midnight Season 2"), (("live", {"season": "anything else"}), "Midnight Season 2"),
          (("live", None), "Midnight Season 2"), (("ptr", {"season": "Midnight Season 3 (PTR)"}), "Midnight Season 3 (PTR)"),
          (("ptr", {}), "PTR"), (("ptr", {"season": 7}), "PTR"), (("ptr", None), "PTR")]
PAYLOADS = [(None, 0), ({}, 0), ({"rows": {}}, 0), ({"rows": {"dps": []}}, 0), ({"rows": {"dps": [1]}}, 1),
            ({"rows": {"dps": [1, 2, 3]}}, 3), ("text", 0), ({"rows": None}, 0), ({"rows": {"dps": 5}}, 0)]
METAS = [(None, False), ({}, False), ({"v": 1, "source": "ptr", "rows": 0}, False), ({"v": 1, "source": "ptr", "rows": 4990}, True),
         ({"rows": 1}, True), ({"rows": "5"}, False), ({"rows": -1}, False), ({"rows": None}, False), ([], False), ("x", False),
         (5, False), ({"runs": 9}, False), ({"rows": True}, False)]
KEYS = [(("live", 2, 25), {"klo": 19, "khi": 24}), (("live", 10, 12), {"klo": 10, "khi": 11}), (("live", 15, 15), {"klo": 15, "khi": 15}),
        (("live", 0, 0), {"klo": 0, "khi": 0}), (("ptr", 10, 18), {"klo": 12, "khi": 17}), (("ptr", 2, 25), {"klo": 19, "khi": 24}),
        (("ptr", 15, 15), {"klo": 15, "khi": 15}), (("ptr", 0, 0), {"klo": 0, "khi": 0})]
NAMES = [(("Rogue", "Assassination", "gear", False), "#cs=Rogue|Assassination.gear"),
         (("DeathKnight", "Blood", "tal", False), "#cs=DeathKnight|Blood.tal"),
         (("Hunter", "BeastMastery", "gear", True), "#cs=Hunter|BeastMastery.gear~lean"),
         (("A.b", "C|d e'f#g", "folio", False), "#cs=A%2Eb|C%7Cd%20e'f%23g.folio"),
         (("", "Blood", "gear", False), ""), (("Rogue", None, "gear", False), "")]
HASHES = [("#cs=903.gear", {"pk": 903, "hero": None, "tab": "gear", "lean": False}),
          ("#cs=903.12.tal", {"pk": 903, "hero": 12, "tab": "tal", "lean": False}),
          ("#cs=903.gear~lean", {"pk": 903, "hero": None, "tab": "gear", "lean": True}),
          ("#cs=0.folio", {"pk": 0, "hero": None, "tab": "folio", "lean": False}),
          ("#cs=Rogue|Assassination.ench", {"cls": "Rogue", "spec": "Assassination", "tab": "ench", "lean": False}),
          ("#cs=Rogue%7CAssassination.gear~lean", {"cls": "Rogue", "spec": "Assassination", "tab": "gear", "lean": True}),
          ("#cs=Death%20Knight|Blood.tal", {"cls": "Death Knight", "spec": "Blood", "tab": "tal", "lean": False}),
          ("", None), ("#", None), ("#ptr", None), ("#cs=903", None), ("#cs=903.bad", None), ("#cs=.gear", None),
          ("#cs=Rogue|Assassination", None), ("#cs=Rogue.gear", None), ("#cs=|Assassination.gear", None),
          ("#cs=Rogue|.gear", None), ("#cs=Rogue|Assassination|Trickster.gear", None), ("#cs=Rogue|%E0%A4%A.gear", None),
          ("#cs=903.gear ", None), ("x#cs=903.gear", None), ("#cs=903.gear#cs=1.tal", None), (None, None)]
# two payloads' own lists: each is the sorted set of names its rows hold, so a spec nobody logged on the test realm
# (here Hunter BeastMastery and the whole Evoker class) shifts every number after it
LISTS = {
    "live": {"classes": ["DeathKnight", "Evoker", "Hunter", "Rogue"], "specs": ["Assassination", "BeastMastery", "Blood", "Devastation", "Frost", "Outlaw"],
             "pairs": [["DeathKnight", ["Blood", "Frost"]], ["Evoker", ["Devastation"]], ["Hunter", ["BeastMastery"]], ["Rogue", ["Assassination", "Outlaw"]]]},
    "ptr": {"classes": ["DeathKnight", "Hunter", "Rogue"], "specs": ["Assassination", "Blood", "Frost", "Marksmanship", "Outlaw"],
            "pairs": [["DeathKnight", ["Blood", "Frost"]], ["Hunter", ["Marksmanship"]], ["Rogue", ["Assassination", "Outlaw"]]]},
}
PLACES = [
    ("Rogue Assassination by name, on live", {"on": "live", "p": "#cs=Rogue|Assassination.gear"}, 300),
    ("the same name on the test realm is another number", {"on": "ptr", "p": "#cs=Rogue|Assassination.gear"}, 200),
    ("live's number for it, read on the test realm, is no pair there (class 3 does not exist)", {"on": "ptr", "p": "#cs=300.gear"}, None),
    ("live's number for DeathKnight Blood (2), read on the test realm, is DeathKnight Frost: why a number never crosses", {"on": "ptr", "p": "#cs=2.gear"}, 2),
    ("DeathKnight Blood by name on the test realm", {"on": "ptr", "p": "#cs=DeathKnight|Blood.tal"}, 1),
    ("a spec nobody logged on the test realm", {"on": "ptr", "p": "#cs=Hunter|BeastMastery.gear"}, None),
    ("a class nobody logged on the test realm", {"on": "ptr", "p": "#cs=Evoker|Devastation.gear"}, None),
    ("a class and a spec that both exist but not together", {"on": "ptr", "p": "#cs=Hunter|Blood.gear"}, None),
    ("a number whose class and spec both exist but not together", {"on": "live", "p": "#cs=302.gear"}, None),
    ("a number past the lists", {"on": "live", "p": "#cs=4242.gear"}, None),
    ("a name in another case is not that name", {"on": "live", "p": "#cs=rogue|assassination.gear"}, None),
    ("not a place at all", {"on": "live", "p": "#ptr"}, "unparsed"),
]
GATE_CASES = [  # (slider, characters in view, reference characters) -> characters a group needs, on live and on the test realm
    # at 1 both sources ask for one character in every view: scaled, 250 in view against a reference of 100 was live's
    # "→ ≥ 3" at 1 with every key level, groups the "N of M shown" chip could not reach
    ((1, 600, 100), (1, 1)), ((1, 250, 100), (1, 1)), ((1, 149, 100), (1, 1)), ((1, 5, 100), (1, 1)), ((1, 100, 100), (1, 1)),
    ((1, 6271, 0), (1, 1)), ((1, 0, 0), (1, 1)),
    ((2, 600, 100), (12, 12)), ((2, 100, 100), (2, 2)), ((250, 6271, 6271), (250, 250)), ((250, 3536, 6271), (141, 141)),
    ((250, 10, 6271), (1, 1)), ((5, 300, 600), (3, 3)), ((5, 599, 599), (5, 5)), ((5, 60, 0), (5, 5)), ((250, 60, 0), (250, 250)),
    ((48, 175, 363), (23, 23))]
# the browser tab's title over a payload: live's is the one the page has always set, the test realm's says so first
DOC_TITLES = [({"season": "Midnight Season 2"}, ("Mythic+ Performance — Midnight Season 2", "PTR · Mythic+ Performance — Midnight Season 2")),
              ({"season": "Midnight Season 3 (PTR)"}, ("Mythic+ Performance — Midnight Season 3 (PTR)", "PTR · Mythic+ Performance — Midnight Season 3 (PTR)")),
              ({}, ("Mythic+ Performance — Midnight", "PTR · Mythic+ Performance — Midnight"))]
LAGS = [  # (case, live's note, the test realm's note)
    ({"lag": 0.3}, "", ""),
    ({"lag": 3.0}, "", ""),
    ({"lag": 3.1}, "Newest run 3.1 h before this build.", ""),
    ({"lag": 5.2}, "Newest run 5.2 h before this build.", ""),
    ({"lag": 12.0}, "Newest run 12.0 h before this build.", ""),
    ({"lag": 12.1}, "Newest run 12.1 h before this build.", "Newest run 12.1 h before this build."),
    ({"lag": 36.0}, "Newest run 36.0 h before this build.", "Newest run 36.0 h before this build."),
    ({"lag": 36.1}, "Newest run 36.1 h before this build.", "Newest run 36.1 h before this build."),
    ({"lag": 41.5}, "Newest run 41.5 h before this build.", "Newest run 41.5 h before this build."),
    ({"lag": None}, "", ""),
    ({"lag": 0.2, "stale": True}, "⚠ Stale: the newest run held is older than 23 days.", "⚠ Stale: the newest run held is older than 23 days."),
    ({"lag": 0.2, "out": 7}, "⚠ 7 parses past the kept resets, not shown.", "⚠ 7 parses past the kept resets, not shown."),
]
PAY = {"season": "x", "rows": {"dps": [1.0, 2.0, 3.0]}}
EMPTY = {"season": "x", "rows": {"dps": []}}
LOADS = [
    # (name, address, the files the server holds, expected: requests in order, initData calls, location.replace calls, the loading line, the file the footer names)
    ("live, the payload gzipped", "", {"data.json.gz": {"gz": PAY}}, ["data.json.gz no-cache"], ["live:3"], [], "", "data.json.gz"),
    ("live, the payload plain (under 8 MB)", "", {"data.json": PAY}, ["data.json.gz no-cache", "data.json no-cache"], ["live:3"], [], "", "data.json"),
    ("live, both forms: the gzipped one wins", "?cb=9", {"data.json.gz": {"gz": PAY}, "data.json": EMPTY}, ["data.json.gz no-cache"], ["live:3"], [], "", "data.json.gz"),
    ("live, no payload: it stays and says so", "", {}, ["data.json.gz no-cache", "data.json no-cache"], [], [], "Failed to load data: Error: HTTP 404", "data.json"),
    ("live, a payload with no rows: shown as it is, never sent anywhere", "", {"data.json": EMPTY}, ["data.json.gz no-cache", "data.json no-cache"], ["live:0"], [], "", "data.json"),
    ("live, the page cannot stand on the payload: it says so", "", {"data.json": PAY, "initThrows": True}, ["data.json.gz no-cache", "data.json no-cache"], ["live:3"], [], "Failed to load data: Error: boom", "data.json"),
    ("live with a test realm beside it reads nothing of it at load", "", {"data.json.gz": {"gz": PAY}, "ptr/data.json.gz": {"gz": PAY}}, ["data.json.gz no-cache"], ["live:3"], [], "", "data.json.gz"),
    ("test realm, the payload gzipped, as its builder always writes it: one request, in its folder, and it is answered", "?src=ptr", {"ptr/data.json.gz": {"gz": PAY}, "data.json.gz": {"gz": EMPTY}}, ["ptr/data.json.gz no-cache"], ["ptr:3"], [], "", "ptr/data.json.gz"),
    ("test realm, both forms: the gzipped one wins", "?src=ptr", {"ptr/data.json.gz": {"gz": PAY}, "ptr/data.json": EMPTY}, ["ptr/data.json.gz no-cache"], ["ptr:3"], [], "", "ptr/data.json.gz"),
    ("test realm, the payload plain only (no builder writes that today): gzipped first, then plain", "?src=ptr", {"ptr/data.json": PAY}, ["ptr/data.json.gz no-cache", "ptr/data.json no-cache"], ["ptr:3"], [], "", "ptr/data.json"),
    ("test realm, no payload: to live, the query dropped, nothing said, each form asked for once", "?src=ptr&cb=1", {"data.json.gz": {"gz": PAY}}, ["ptr/data.json.gz no-cache", "ptr/data.json no-cache"], [], ["/wowlogs/"], "Loading data…", None),
    ("test realm, a payload with no rows: to live", "?src=ptr", {"ptr/data.json.gz": {"gz": EMPTY}}, ["ptr/data.json.gz no-cache"], [], ["/wowlogs/"], "Loading data…", None),
    ("test realm, a file that is not gzip: to live", "?src=ptr", {"ptr/data.json.gz": "<html>not found</html>"}, ["ptr/data.json.gz no-cache"], [], ["/wowlogs/"], "Loading data…", None),
    ("test realm, gzipped JSON that is not a payload: to live", "?src=ptr", {"ptr/data.json.gz": {"gz": {"v": 1, "source": "ptr", "rows": 12}}}, ["ptr/data.json.gz no-cache"], [], ["/wowlogs/"], "Loading data…", None),
    ("test realm, the page cannot stand on the payload: to live", "?src=ptr", {"ptr/data.json.gz": {"gz": PAY}, "initThrows": True}, ["ptr/data.json.gz no-cache"], ["ptr:3"], ["/wowlogs/"], "Loading data…", None),
    ("test realm, the request refused: to live", "?src=ptr", {"refuse": True}, ["ptr/data.json.gz no-cache"], [], ["/wowlogs/"], "Loading data…", None),
    ("an unknown source is live", "?src=beta", {"data.json.gz": {"gz": PAY}, "beta/data.json.gz": {"gz": PAY}}, ["data.json.gz no-cache"], ["live:3"], [], "", "data.json.gz"),
]
ASKS = [
    # (name, address, files, expected: requests, the switch before, the switch after)
    ("live, the test realm has rows", "", {"ptr/meta.json": {"v": 1, "source": "ptr", "rows": 4990}}, ["ptr/meta.json no-cache"], False, True),
    ("live, the test realm has no row yet", "", {"ptr/meta.json": {"v": 1, "source": "ptr", "rows": 0}}, ["ptr/meta.json no-cache"], False, False),
    ("live, no ptr folder at all", "", {}, ["ptr/meta.json no-cache"], False, False),
    ("live, meta.json is not JSON", "", {"ptr/meta.json": "<html>"}, ["ptr/meta.json no-cache"], False, False),
    ("live, meta.json is a list", "", {"ptr/meta.json": [1, 2]}, ["ptr/meta.json no-cache"], False, False),
    ("live, meta.json carries rows as text", "", {"ptr/meta.json": {"rows": "4990"}}, ["ptr/meta.json no-cache"], False, False),
    ("live, the request refused", "", {"refuse": True}, ["ptr/meta.json no-cache"], False, False),
    ("live under another query", "?cb=3", {"ptr/meta.json": {"rows": 5}}, ["ptr/meta.json no-cache"], False, True),
    ("the test realm asks nothing: its switch is drawn before any data", "?src=ptr", {"ptr/meta.json": {"rows": 0}}, [], True, True),
]
DL = {"classes": ["DeathKnight", "Rogue"], "specs": ["Assassination", "Blood", "Outlaw"], "heroes": ["Deathbringer", "Trickster", "Unknown"]}
BOOTS = [
    # (name, address/path/state, the button clicked, expected: lit, drawn at boot, title line, Archon chip visibility, location.assign calls)
    # (the Compare: Gear button follows the Archon chip here: held unseen from the boot on the test realm, untouched on live)
    ("live at boot", {"search": ""}, None, ["live"], False, "Midnight Season 2", "", []),
    ("the test realm at boot", {"search": "?src=ptr"}, None, ["ptr"], True, "\u00a0", "hidden", []),
    ("live, a click on Live", {"search": ""}, "live", ["live"], False, "Midnight Season 2", "", []),
    ("live, a click on PTR", {"search": "?cb=1"}, "ptr", ["live"], False, "Midnight Season 2", "", ["/wowlogs/?src=ptr"]),
    ("the test realm, a click on PTR", {"search": "?src=ptr"}, "ptr", ["ptr"], True, "\u00a0", "hidden", []),
    ("the test realm, a click on Live", {"search": "?src=ptr&cb=1", "pathname": "/wowlogs/index.html"}, "live", ["ptr"], True, "\u00a0", "hidden", ["/wowlogs/index.html"]),
    ("live, the Character screen open on Rogue Assassination, Talents: the place goes by name",
     {"search": "", "D": DL, "state": {"screen": True, "frameKey": 100, "merge": True}, "tab": "tal"}, "ptr", ["live"], False, "Midnight Season 2", "", ["/wowlogs/?src=ptr#cs=Rogue|Assassination.tal"]),
    ("the test realm, the screen open with hero talents split, Gear in the lean reading",
     {"search": "?src=ptr", "D": DL, "state": {"screen": True, "frameKey": 1 * 200 + 0, "merge": False}, "tab": "gear", "gearMode": "lean"}, "live", ["ptr"], True, "\u00a0", "hidden", ["/wowlogs/#cs=DeathKnight|Blood.gear~lean"]),
    ("live, a Spec Frame open but no screen: no place is carried",
     {"search": "", "D": DL, "state": {"screen": None, "frameKey": 100, "merge": True}}, "ptr", ["live"], False, "Midnight Season 2", "", ["/wowlogs/?src=ptr"]),
    ("live, the screen open on a spec that fell off (no key): no place",
     {"search": "", "D": DL, "state": {"screen": True, "frameKey": None, "merge": True}}, "ptr", ["live"], False, "Midnight Season 2", "", ["/wowlogs/?src=ptr"]),
    # the lean reading is the Gear tab's: held from another tab it is not handed over (the page itself never writes it there)
    ("live, the screen open on Talents after the Gear tab's lean reading: the place goes without it",
     {"search": "", "D": DL, "state": {"screen": True, "frameKey": 100, "merge": True}, "tab": "tal", "gearMode": "lean"}, "ptr", ["live"], False, "Midnight Season 2", "", ["/wowlogs/?src=ptr#cs=Rogue|Assassination.tal"]),
    ("the test realm, the screen open on Enchants after the lean reading", {"search": "?src=ptr", "D": DL, "state": {"screen": True, "frameKey": 1, "merge": True}, "tab": "ench", "gearMode": "lean"},
     "live", ["ptr"], True, "\u00a0", "hidden", ["/wowlogs/#cs=DeathKnight|Blood.ench"]),
]


# ---- 2026-12-21, what the test realm's files are -----------------------------------------------------------
OWNS = [  # (source, payload) -> the names it serves from its own folder, or None
    (("ptr", {"own_icons": ["8172309", "inv_helm_x"]}), ["8172309", "inv_helm_x"]),
    (("ptr", {"own_icons": []}), []),
    (("ptr", {}), None), (("ptr", None), None), (("ptr", {"own_icons": "8172309"}), None), (("ptr", {"own_icons": {"a": 1}}), None),
    (("ptr", {"own_icons": ["b", 7, "", None, "a", "b"]}), ["a", "b"]),
    (("live", {"own_icons": ["8172309"]}), None), (("live", {}), None), (("nope", {"own_icons": ["x"]}), None),
]
ICONS = [  # (source, own names, icon) -> the address asked for
    (("ptr", ["8172309"], "8172309"), "ptr/icons/8172309.jpg"),
    (("ptr", ["8172309"], "inv_misc_necklacea2"), "icons/inv_misc_necklacea2.jpg"),
    (("ptr", [], "8172309"), "icons/8172309.jpg"),
    (("ptr", None, "8172309"), "icons/8172309.jpg"),
    (("ptr", ["8172309"], 8172309), "ptr/icons/8172309.jpg"),
    (("ptr", ["a b"], "a b"), "ptr/icons/a%20b.jpg"),
    (("live", None, "inv_misc_necklacea2"), "icons/inv_misc_necklacea2.jpg"),
    (("live", ["x"], "x"), "icons/x.jpg"),     # live's folder is the site root: a set handed to it changes nothing
]
ENVS = [({"wowhead_env": "ptr-2"}, "ptr-2"), ({"wowhead_env": "ptr"}, "ptr"), ({"wowhead_env": "beta3"}, "beta3"), ({"wowhead_env": ""}, ""), ({}, ""), (None, ""),
        ({"wowhead_env": "PTR-2"}, ""), ({"wowhead_env": "ptr_2"}, ""), ({"wowhead_env": "ptr-2/"}, ""), ({"wowhead_env": "../x"}, ""), ({"wowhead_env": "a b"}, ""),
        ({"wowhead_env": "x" * 16}, "x" * 16), ({"wowhead_env": "x" * 17}, ""), ({"wowhead_env": 2}, ""), ({"wowhead_env": ["ptr-2"]}, ""), ({"wowhead_env": "ptr-2\n"}, ""),
        ({"wowhead_env": "javascript:1"}, ""), ({"wowhead_env": "ptr-2?x=1"}, ""), ({"wowhead_env": "ptr-2#"}, ""), ({"wowhead_env": "é"}, "")]
WHS = [(("", "item", 281838), "https://www.wowhead.com/item=281838"), (("ptr-2", "item", 281838), "https://www.wowhead.com/ptr-2/item=281838"),
       (("ptr-2", "spell", "1329246"), "https://www.wowhead.com/ptr-2/spell=1329246"), (("", "spell", 196226), "https://www.wowhead.com/spell=196226")]
# the two tiles the page draws through one function each: an item's icon and a Folio rune's
TILE_ITEMS = [{"e": {"id": 281775, "n": "Horns", "ic": "8172309"}}, {"e": {"id": 133364, "n": "Lodestone", "ic": "inv_misc_necklacea2"}},
              {"e": {"id": 555, "n": "No icon named"}}, {"e": {"n": "No id", "ic": "8172309"}}, {"e": None},
              {"rune": {"s": 1279599, "n": "Unleashed Fire", "ic": "inv_summerfest_firespirit"}}, {"rune": {"s": 1329246, "n": "New rune", "ic": "8172309"}},
              {"rune": {"n": "No spell, no icon"}}]
TILE_CASES = [  # (name, source, payload) -> per tile: (image asked for first, image asked for after a miss, link)
    ("live", "live", {}, [
        ("icons/i281775.jpg", "icons/8172309.jpg", "https://www.wowhead.com/item=281775"),
        ("icons/i133364.jpg", "icons/inv_misc_necklacea2.jpg", "https://www.wowhead.com/item=133364"),
        ("icons/i555.jpg", "", "https://www.wowhead.com/item=555"), ("icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/spell=1279599"), ("icons/8172309.jpg", None, "https://www.wowhead.com/spell=1329246"), (None, None, None)]),
    ("live, a payload that carries the test realm's two keys: live reads neither list", "live", {"own_icons": ["8172309"]}, [
        ("icons/i281775.jpg", "icons/8172309.jpg", "https://www.wowhead.com/item=281775"),
        ("icons/i133364.jpg", "icons/inv_misc_necklacea2.jpg", "https://www.wowhead.com/item=133364"),
        ("icons/i555.jpg", "", "https://www.wowhead.com/item=555"), ("icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/spell=1279599"), ("icons/8172309.jpg", None, "https://www.wowhead.com/spell=1329246"), (None, None, None)]),
    ("the test realm, its own icons listed and wowhead's test environment named", "ptr", {"own_icons": ["8172309"], "wowhead_env": "ptr-2"}, [
        ("ptr/icons/8172309.jpg", "", "https://www.wowhead.com/ptr-2/item=281775"),
        ("icons/inv_misc_necklacea2.jpg", "", "https://www.wowhead.com/ptr-2/item=133364"),
        (None, None, "https://www.wowhead.com/ptr-2/item=555"), ("ptr/icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/ptr-2/spell=1279599"), ("ptr/icons/8172309.jpg", None, "https://www.wowhead.com/ptr-2/spell=1329246"), (None, None, None)]),
    ("the test realm, an empty list: every named icon is at the site root, asked for once", "ptr", {"own_icons": [], "wowhead_env": "ptr-2"}, [
        ("icons/8172309.jpg", "", "https://www.wowhead.com/ptr-2/item=281775"),
        ("icons/inv_misc_necklacea2.jpg", "", "https://www.wowhead.com/ptr-2/item=133364"),
        (None, None, "https://www.wowhead.com/ptr-2/item=555"), ("icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/ptr-2/spell=1279599"), ("icons/8172309.jpg", None, "https://www.wowhead.com/ptr-2/spell=1329246"), (None, None, None)]),
    ("the test realm, a payload with neither key (built before 2026-12-21): icons and links as on live", "ptr", {}, [
        ("icons/i281775.jpg", "icons/8172309.jpg", "https://www.wowhead.com/item=281775"),
        ("icons/i133364.jpg", "icons/inv_misc_necklacea2.jpg", "https://www.wowhead.com/item=133364"),
        ("icons/i555.jpg", "", "https://www.wowhead.com/item=555"), ("icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/spell=1279599"), ("icons/8172309.jpg", None, "https://www.wowhead.com/spell=1329246"), (None, None, None)]),
    ("the test realm, an environment that is not a plain segment: wowhead's live site", "ptr", {"own_icons": ["8172309"], "wowhead_env": "ptr-2/../x"}, [
        ("ptr/icons/8172309.jpg", "", "https://www.wowhead.com/item=281775"),
        ("icons/inv_misc_necklacea2.jpg", "", "https://www.wowhead.com/item=133364"),
        (None, None, "https://www.wowhead.com/item=555"), ("ptr/icons/8172309.jpg", "", None), (None, None, None),
        ("icons/inv_summerfest_firespirit.jpg", None, "https://www.wowhead.com/spell=1279599"), ("ptr/icons/8172309.jpg", None, "https://www.wowhead.com/spell=1329246"), (None, None, None)]),
]
GEAR_BTN = [  # (source, the payload has item levels) -> the button's inline style, whether it is held, its segment's margin
    (("live", True), {"display": "", "visibility": "", "held": False, "margin": ""}),
    (("live", False), {"display": "none", "visibility": "", "held": False, "margin": ""}),
    (("ptr", True), {"display": "", "visibility": "", "held": False, "margin": ""}),
    (("ptr", False), {"display": "", "visibility": "", "held": True, "margin": "60.09375px"}),
]
# the untimed-runs hint: keys +10 to +13 in the newest seven days, an over-time run at +11 only
HINT_ROWS = {"day": [20, 20, 19, 18, 17, 3], "key": [10, 11, 12, 13, 9, 14], "timed": [1, 0, 1, -1, 1, 1]}
HINT_TEXT = "No untimed runs at <b>+10, +12 to +13</b> in the newest 7 days."


def rows_of(runs):
    """runs: (run id, timed flag, key, reset bucket, parses) -> the row columns the page's filters read"""
    R = {k: [] for k in ("run", "timed", "key", "rbucket", "day", "post")}
    for run, timed, key, bucket, n in runs:
        for _ in range(n):
            R["run"].append(run); R["timed"].append(timed); R["key"].append(key); R["rbucket"].append(bucket); R["day"].append(20 - 7 * bucket); R["post"].append(1)
    return R


MIXED = rows_of([(1, 1, 12, 0, 3), (2, 0, 12, 0, 3), (3, -1, 12, 0, 3), (4, -1, 15, 0, 2), (5, -1, 12, 1, 3), (6, 1, 15, 1, 3), (7, -1, 22, 0, 3), (8, -1, 12, 1000, 3)])
VERDICT = [  # (name, case) -> (runs with no verdict that Timed only leaves out, the note, rows Timed only shows)
    ("this reset, Timed only: two runs of three and two parses, counted as runs", {"rows": MIXED, "weeks": [0]}, 3, "3 runs with no timer verdict, left out by Timed only.", 3),
    ("everything kept: the run of last reset joins them; a run past the kept resets never does", {"rows": MIXED, "weeks": []}, 4, "4 runs with no timer verdict, left out by Timed only.", 6),
    ("last reset alone", {"rows": MIXED, "weeks": [1]}, 1, "1 run with no timer verdict, left out by Timed only.", 3),
    ("a key range that holds one of them", {"rows": MIXED, "weeks": [0], "state": {"klo": 14, "khi": 16}}, 1, "1 run with no timer verdict, left out by Timed only.", 0),
    ("a key range that holds none", {"rows": MIXED, "weeks": [0], "state": {"klo": 2, "khi": 9}}, 0, "", 0),
    ("All completed: they are in view, nothing is left out", {"rows": MIXED, "weeks": [0], "state": {"timedOnly": False}}, 0, "", 14),
    ("the Archon replica reads its own rows: no count", {"rows": MIXED, "weeks": [0], "state": {"elite": True}}, 0, "", 3),
    ("every run has a verdict (live, today): nothing printed", {"rows": rows_of([(1, 1, 12, 0, 3), (2, 0, 12, 0, 3), (3, 1, 15, 1, 3)]), "weeks": []}, 0, "", 6),
    ("no run has a verdict", {"rows": rows_of([(1, -1, 12, 0, 3), (2, -1, 13, 0, 3)]), "weeks": [0]}, 2, "2 runs with no timer verdict, left out by Timed only.", 0),
    ("1,200 runs: the count takes its separator", {"rows": rows_of([(i, -1, 12, 0, 1) for i in range(1200)]), "weeks": [0]}, 1200, "1,200 runs with no timer verdict, left out by Timed only.", 0),
]
# a day cut of this reset, and the projection's skipped parses: (run id, timed flag, key, reset bucket, day, parses)
def rows_days(runs):
    R = {k: [] for k in ("run", "timed", "key", "rbucket", "day", "post")}
    for run, timed, key, bucket, day, n in runs:
        for _ in range(n):
            R["run"].append(run); R["timed"].append(timed); R["key"].append(key); R["rbucket"].append(bucket); R["day"].append(day); R["post"].append(1)
    return R


DAYS = rows_days([(1, -1, 12, 0, 20, 2), (2, -1, 12, 0, 18, 2), (3, -1, 12, 0, 15, 1), (4, 1, 12, 0, 20, 2)])
VERDICT += [
    ("the last 3 days of this reset, a day cut read as every count of the page reads it: the run of day 15 is outside it",
     {"rows": DAYS, "weeks": [0], "state": {"dayCut": 3}, "curMaxDay": 20}, 2, "2 runs with no timer verdict, left out by Timed only.", 2),
    ("the whole reset, the same rows: all three", {"rows": DAYS, "weeks": [0], "curMaxDay": 20}, 3, "3 runs with no timer verdict, left out by Timed only.", 2),
    ("the projection skips every parse of one of them: that run is not in view, so it is not counted",
     {"rows": DAYS, "weeks": [0], "skip": [2, 3]}, 2, "2 runs with no timer verdict, left out by Timed only.", 2),
    ("the projection skips one parse of a run of two: the run is still in view", {"rows": DAYS, "weeks": [0], "skip": [2]}, 3, "3 runs with no timer verdict, left out by Timed only.", 2),
]
THIN = [0, 1, 2, 9]
WEARERS = [[[1, 1], [2, 2], [3, 3], [0, 9]], [[1, 1]], [[2, 2], [1, 2]], []]   # (vocabulary value, wearers) per window; value 0 is "other / none"
CAPS = [(10, 27), (16, 27), (16, 16), (27, 27), (0, 5), (1, 2),
        # indexed: (drawn, candidates, of the rest those with no reading at the base, the base's name)
        (3, 7, 4, "333"), (16, 27, 6, "Dec 4"), (2, 3, 1, "day93"), (1, 3, 1, "day93"), (5, 5, 0, "+12"), (4, 9, 0, "+12"),
        (0, 4, 4, "Dec 4")]
CAPS_WANT = ["Showing 10 of 27 groups.", "Showing 16 of 27 groups.", "", "", "Showing 0 of 5 groups.", "Showing 1 of 2 groups.",
             "Showing 3 of 7 groups; the other 4 have no reading at 333.",
             "Showing 16 of 27 groups; 6 of the other 11 have no reading at Dec 4.",
             "Showing 2 of 3 groups; the other has no reading at day93.",
             "Showing 1 of 3 groups; 1 of the other 2 has no reading at day93.",
             "", "Showing 4 of 9 groups.", "Showing 0 of 4 groups; the other 4 have no reading at Dec 4."]


# ---- 2026-12-21, after the review: the floors where they are applied, shares beside their n, the trees' tiles,
# names, and Trajectory run whole
TAL_ROW_WINS = [1, 2, 9, 10]      # known builds in the window, one build listed


def share_case(win, gear, bld, timed, hero, builds):
    known = len(bld)
    return {"win": list(range(win)), "gear": gear, "bld": bld, "timed": timed, "hero": hero,
            "T": {"rows": [{"s": "t:%d" % i, "n": n, "share": 100 * n / known, "med": 575000, "hash": True} for i, n in enumerate(builds)], "known": known}}


SHARE_CASES = [  # n = 1, 2 and 3: (window, gear-known rows, build-known rows, timed flags, hero tree per row, parses per listed build)
    share_case(1, [0], [0], [1], [0], [1]),
    share_case(2, [0, 1], [0], [1, -1], [0, 1], [1]),
    share_case(3, [0, 1], [0, 1, 2], [1, 0, 1], [0, 0, 1], [2, 1]),
]
# (the band, the Talents head's hero shares) as printed, "{N}" where a share's n is beside it on the test realm and "{H}"
# the lens window's half-width, the source's: 10 on live, 25 on the test realm. A count of one is singular ("1 parse")
SHARE_WANT = [
    ("DeathKnight Unholy lens 1 parse · median dps 575k · 100% timed{1} players around p50 (lens ±{H}) · n=1 of 7 in view"
     " · gear known 100%{1} · builds known 100%{1} top build 100%{1} · median 575k · Sanlayn 100%{1}", "Sanlayn 100%{1}"),
    ("DeathKnight Unholy lens 2 parses · median dps 575k · 100% timed{1} players around p50 (lens ±{H}) · n=2 of 7 in view"
     " · gear known 100%{2} · builds known 50%{1} top build 100%{1} · median 575k · Sanlayn 50%{1} / Rider 50%{1}", "Sanlayn 50%{1} · Rider 50%{1}"),
    ("DeathKnight Unholy lens 3 parses · median dps 575k · 67% timed{2} players around p50 (lens ±{H}) · n=3 of 7 in view"
     " · gear known 67%{2} · builds known 100%{3} top build 67%{2} · median 575k · Sanlayn 67%{2} / Rider 33%{1}", "Sanlayn 67%{2} · Rider 33%{1}"),
]


def share_want(t, ptr):
    return re.sub(r"\{(\d+)\}", (lambda m: " n=" + m.group(1)) if ptr else "", t).replace("{H}", "25" if ptr else "10")


TAL_NODES = [{"t": 1, "nm": "Death Strike", "ic": "8172309", "sp": 49998}, {"t": 2, "nm": "Choice Node", "ic": "spell_deathknight_x", "sp": 12345},
             {"t": 1, "nm": "No icon", "ic": None, "sp": 777}, {"t": 1, "nm": "No spell", "ic": "8172309", "sp": None}]
NAME_ITEMS = [{"id": 281775, "n": "Horns of the Ox & Crane"}, {"id": 7, "n": "<b>x</b>"}, {"id": 99, "n": None}, None]
NAME_WANT = [["Horns of the Ox &amp; Crane"] * 2, ["&lt;b>x&lt;/b>"] * 2, ['<span class="na">unnamed item</span>', '<span class="na">unnamed enchant</span>'],
             ['<span class="na">other / none</span>', '<span class="na">none</span>']]


def trend_rows(groups):
    """groups: (class, spec, [(reset bucket, parses)]) -> the row columns Trajectory reads"""
    R = {k: [] for k in ("cls", "spec", "hero", "rbucket", "day", "key", "ilvl", "char", "deaths", "dps")}
    ch = 0
    for cls, spec, pts in groups:
        for b, n in pts:
            for j in range(n):
                R["cls"].append(cls); R["spec"].append(spec); R["hero"].append(0); R["rbucket"].append(b); R["day"].append(20 - 7 * b)
                R["key"].append(12); R["ilvl"].append(0); R["char"].append(ch); R["deaths"].append(0); R["dps"].append(400000 + 1000 * cls + j); ch += 1
    return R


TREND3 = trend_rows([(0, 0, [(0, 30), (1, 30)]), (1, 1, [(0, 5)]), (2, 2, [(0, 30)])])   # the second group clears the 25-parse floor nowhere
TREND2 = trend_rows([(0, 0, [(0, 30), (1, 30)]), (2, 2, [(0, 30)])])
TREND_ONE_LATE = trend_rows([(0, 0, [(0, 30), (1, 30)]), (1, 1, [(0, 30), (1, 30)]), (2, 2, [(0, 30)])])
# eighteen groups with a reading at both resets, two with one only at the newest
TREND_PAST_CAP = trend_rows([(c, s, [(0, 30), (1, 30)]) for c in range(3) for s in range(6)] + [(0, 6, [(0, 30)]), (1, 6, [(0, 30)])])
# two resets (the weekly axis, a floor of 25): the second group holds exactly 25 parses at the older reset, the base
TREND_AT_FLOOR = trend_rows([(0, 0, [(0, 30), (1, 30)]), (1, 1, [(0, 30), (1, 25)]), (2, 2, [(0, 30)])])
TREND_CASES = [  # (name, case) -> (caption, lines drawn, grid cards)
    ("the lines view: three candidates, one of which draws nothing", {"rows": TREND3}, "Showing 2 of 3 groups.", 2, None),
    ("the grid view over the same three", {"rows": TREND3, "state": {"trendView": "grid"}}, "Showing 2 of 3 groups.", 0, 2),
    ("every candidate draws: no caption", {"rows": TREND2}, "", 2, None),
    ("indexed: one group has a reading at the oldest reset; one caption counts the one card and, as the rest, the two with no reading there",
     {"rows": TREND3, "state": {"trendNorm": "ret"}}, "Showing 1 of 3 groups; the other 2 have no reading at day93.", 1, None),
    ("indexed, the grid view over the same three", {"rows": TREND3, "state": {"trendNorm": "ret", "trendView": "grid"}},
     "Showing 1 of 3 groups; the other 2 have no reading at day93.", 0, 1),
    ("indexed: two groups have a reading at the oldest reset, the third only at the newest", {"rows": TREND_ONE_LATE, "state": {"trendNorm": "ret"}},
     "Showing 2 of 3 groups; the other has no reading at day93.", 2, None),
    ("indexed past the cap: 18 groups can draw, 16 are drawn; of the four others two have no reading at the base",
     {"rows": TREND_PAST_CAP, "state": {"trendNorm": "ret"}}, "Showing 16 of 20 groups; 2 of the other 4 have no reading at day93.", 16, None),
    ("the same rows plain: every group draws, so only the cap leaves groups out", {"rows": TREND_PAST_CAP}, "Showing 16 of 20 groups.", 16, None),
    # a group with exactly the parse floor at the base has a reading there: it is drawn and not counted as having none
    ("indexed: a group with exactly the 25-parse floor at the base is indexed and drawn",
     {"rows": TREND_AT_FLOOR, "state": {"trendNorm": "ret"}}, "Showing 2 of 3 groups; the other has no reading at day93.", 2, None),
]


def trend_gen(n, seed=20261221):
    """n ladders made up at random: 1 to 24 groups, each with 0 to 40 parses at each of up to three resets (three resets
    of one day each make the axis daily, with a floor of 8; two make it weekly, with 25), read in every reading, both
    views and both sorts. Nothing here says what the caption must be: one_count holds whatever the page writes"""
    import random
    rnd = random.Random(seed)
    cases = []
    for _ in range(n):
        groups = []
        dense, nb = rnd.choice((0.2, 0.5, 0.85, 0.95)), rnd.choice((2, 3))     # how many points clear a floor; resets on the axis
        for c, s in rnd.sample([(c, s) for c in range(3) for s in range(7)], rnd.randint(1, 21)):
            pts = [(b, rnd.choice((25, 26, 30, 40)) if rnd.random() < dense else rnd.choice((0, 0, 3, 7, 8, 9, 20, 24))) for b in range(nb)]
            pts = [(b, k) for b, k in pts if k]
            if pts:
                groups.append((c, s, pts))
        if not groups:
            continue
        cases.append({"rows": trend_rows(groups), "state": {"trendNorm": rnd.choice(("dps", "ret", "rank", "share")),
                                                            "trendView": rnd.choice(("lines", "grid")), "trajSort": rnd.choice(("metric", "slope"))}})
    return cases


TREND_GEN = trend_gen(1000)


def files_of(f):
    return {k: v for k, v in f.items() if k not in ("initThrows", "refuse")}


payload = {"queries": [q for q, _ in QUERIES], "hrefs": [list(a) for a, _ in HREFS], "titles": [list(a) for a, _ in TITLES],
           "payloads": [p for p, _ in PAYLOADS], "metas": [x for x, _ in METAS], "keys": [list(a) for a, _ in KEYS],
           "names": [list(a) for a, _ in NAMES], "hashes": [h for h, _ in HASHES], "lists": LISTS,
           "places": [c for _, c, _ in PLACES], "gate": [list(a) for a, _ in GATE_CASES], "lags": [c for c, _, _ in LAGS],
           "docTitles": [d for d, _ in DOC_TITLES],
           "loads": [{"name": n, "search": s, "files": files_of(f), "initThrows": bool(f.get("initThrows")), "refuse": bool(f.get("refuse"))}
                     for n, s, f, *_ in LOADS],
           "asks": [{"name": n, "search": s, "files": files_of(f), "refuse": bool(f.get("refuse"))} for n, s, f, *_ in ASKS],
           "boots": [{"name": n, **c, "click": click} for n, c, click, *_ in BOOTS],
           "owns": [{"src": a[0], "pay": a[1]} for a, _ in OWNS], "icons": [{"src": a[0], "own": a[1], "name": a[2]} for a, _ in ICONS],
           "envs": [x for x, _ in ENVS], "whs": [list(a) for a, _ in WHS],
           "tileCases": [{"src": src, "pay": pay} for _, src, pay, _ in TILE_CASES], "tileItems": TILE_ITEMS,
           "gearBtn": [list(a) for a, _ in GEAR_BTN], "hintRows": HINT_ROWS,
           "verdict": [c for _, c, *_ in VERDICT], "thin": THIN, "wearers": WEARERS, "caps": [list(c) for c in CAPS],
           "talRowWins": TAL_ROW_WINS, "shareCases": SHARE_CASES, "talNodes": TAL_NODES, "nameItems": NAME_ITEMS, "trendCases": [c for _, c, *_ in TREND_CASES],
           "trendGen": TREND_GEN}
with tempfile.TemporaryDirectory() as td:
    pj, js = pathlib.Path(td) / "p.json", pathlib.Path(td) / "h.js"
    pj.write_text(json.dumps(payload)); js.write_text(HARNESS)
    run = subprocess.run([NODE, str(js), str(pj)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, "the page's functions threw in node:\n" + run.stderr[-2500:]
got = json.loads(run.stdout)

# ---- the table --------------------------------------------------------------------------------------------
T = got["table"]
check(sorted(T) == ["live", "ptr"], f"two sources: {sorted(T)}")
check(sorted(T["live"]) == sorted(T["ptr"]), "the two records carry the same keys: " + ", ".join(sorted(T["live"])))
check(T["live"] == {"id": "live", "label": "Live", "base": "", "file": "data.json", "sub": "Midnight Season 2",
                    "minchars": 250, "maxchars": 1200, "keys": "top", "compMin": 20, "compMax": 100, "lagH": 3, "archon": True,
                    "gearHeld": False, "untimedHint": True, "csThin": 10, "csEntryMin": 3, "csShareN": False,
                    "lensHalf": 10, "lensFit": False},
      f"live, as the page has opened since before there was a second source (its gate scaled at 1, its Top Comps slider's top and lens half-width the ones it always had): {T['live']}")
check(T["ptr"] == {"id": "ptr", "label": "PTR", "base": "ptr/", "file": "data.json", "sub": None,
                   "minchars": 5, "maxchars": 48, "keys": "top", "compMin": 1, "compMax": 3, "lagH": 12, "archon": False,
                   "gearHeld": True, "untimedHint": False, "csThin": 1, "csEntryMin": 1, "csShareN": True,
                   "lensHalf": 25, "lensFit": True},
      f"the test realm's record (the gate and 1 asking one character, both sliders' tops at the last position some view shows something, the Top Comps minimum, "
      f"the key range, the hours and the lens half-width settled on its first read, 2026-12-21): {T['ptr']}")
# live's record is what the static markup ships, so a live load draws nothing twice
check(re.search(r'<b id="minchars-v"[^>]*>%d</b>' % T["live"]["minchars"], html) is not None
      and '<input type="range" id="minchars" min="1" max="%d" value="%d">' % (T["live"]["maxchars"], T["live"]["minchars"]) in html
      and '<b id="compmin-v">%d</b><input type="range" id="compmin" min="1" max="%d" value="%d">' % (T["live"]["compMin"], T["live"]["compMax"], T["live"]["compMin"]) in html
      and '<div class="hero-sub" id="hero-sub">%s</div>' % T["live"]["sub"] in html
      and '<button data-src="live" data-l="%s" class="on">%s</button>' % (T["live"]["label"], T["live"]["label"]) in html
      and '<button data-src="ptr" data-l="%s">%s</button>' % (T["ptr"]["label"], T["ptr"]["label"]) in html,
      "live's gate, slider top, Top Comps minimum and its slider's top and title are the ones the static markup ships; the switch's two buttons carry the table's labels")
check(got["record"] == ["live", "ptr", "live", "live", "live"], f"an id that is not a source of the table is live: {got['record']}")

# ---- the query string ---------------------------------------------------------------------------------------
for (q, want), g in zip(QUERIES, got["fromQuery"]):
    check(g == want, f"query {q!r}: {g}")
check(got["files"] == [["data.json", "stats.json.gz", "builds.json.gz", "folio.json.gz", "talents.json.gz", "meta.json"],
                       ["ptr/data.json", "ptr/stats.json.gz", "ptr/builds.json.gz", "ptr/folio.json.gz", "ptr/talents.json.gz", "ptr/meta.json"]],
      f"each source's files sit in its folder: live {got['files'][0][:2]}…, the test realm {got['files'][1][:2]}…")
for (a, want), g in zip(HREFS, got["href"]):
    check(g == want, f"the address on {a[0]} from path {a[1]!r} with place {a[2]!r}: {g}")
for (a, want), g in zip(TITLES, got["title"]):
    check(g == want, f"the title line on {a[0]} over payload {a[1]!r}: {g!r}")

# ---- nothing to show ----------------------------------------------------------------------------------------
check(got["rows"] == [w for _, w in PAYLOADS], f"rows of a payload: {got['rows']}")
check(got["falls"][0] == [False] * len(PAYLOADS), "live never goes anywhere, whatever its payload")
check(got["falls"][1] == [w < 1 for _, w in PAYLOADS], f"the test realm goes to live exactly when its payload holds no row: {got['falls'][1]}")
for (x, want), g in zip(METAS, got["meta"]):
    check(g is want, f"meta.json {json.dumps(x)}: the switch is " + ("drawn" if g else "not drawn"))

# ---- the key range, the gate, the late-run sentence ---------------------------------------------------------
for (a, want), g in zip(KEYS, got["keys"]):
    check(g == want, f"{a[0]} opens a ladder +{a[1]} to +{a[2]} on +{g['klo']} to +{g['khi']}")
for (a, want), gl, gp in zip(GATE_CASES, got["gate"]["live"], got["gate"]["ptr"]):
    check((gl, gp) == want, f"minimum characters {a[0]}, {a[1]} in view against a reference of {a[2]}: a group needs {gl} on live, {gp} on the test realm")
check(all(g == 1 for (a, _), g in zip(GATE_CASES, got["gate"]["live"] + got["gate"]["ptr"]) if a[0] == 1)
      and sum(1 for a, _ in GATE_CASES if a[0] == 1) >= 5 and all(a[1] > a[2] for a, _ in GATE_CASES[:2]),
      "on both sources the slider's lowest setting is 1 in every view, also in views wider than the reference, where it scaled to 6 and 3")
for (d, want), gl, gp in zip(DOC_TITLES, got["docTitle"]["live"], got["docTitle"]["ptr"]):
    check((gl, gp) == want, f"the browser tab's title over {json.dumps(d)}: live {gl!r}, the test realm {gp!r}")
check(all(t == "Mythic+ Performance — " + (d.get("season") or "Midnight") for (d, _), t in zip(DOC_TITLES, got["docTitle"]["live"]))
      and "<title>Mythic+ Performance — Midnight</title>" in html,
      "live's title is the one its page has always set (\"Mythic+ Performance — \" and the season), with no prefix; the static title is the one with no season")
for (c, wl, wp), gl, gp in zip(LAGS, got["warn"]["live"], got["warn"]["ptr"]):
    check(gl == wl and gp == wp, f"retention {c}: live {gl!r}, the test realm {gp!r}")

# ---- the place ------------------------------------------------------------------------------------------------
for (a, want), g in zip(NAMES, got["nameHash"]):
    check(g == want, f"the place of {a[0]!r} {a[1]!r} on {a[2]}{' (lean)' if a[3] else ''}: {g!r}")
for (a, _), g in zip(NAMES, got["roundTrip"]):
    if a[0] and a[1]:
        check(g == {"cls": a[0], "spec": a[1], "tab": a[2], "lean": a[3]}, f"read back: {g}")
    else:
        check(g is None, f"no name, no place: {g}")
for (h, want), g in zip(HASHES, got["parse"]):
    check(g == want, f"hash {h!r}: {g}")
for (name, c, want), g in zip(PLACES, got["place"]):
    check(g == want, f"{name}: {g}")

# ---- the load --------------------------------------------------------------------------------------------------
for name, search, f, reqs, init, repl, loading, file in LOADS:
    g = got["load"][name]
    ok = g["fetch"] == reqs and g["init"] == init and g["replace"] == repl and g["assign"] == [] and g["printed"] == [] and g["loading"] == (loading or "Loading data…")
    if file is not None:
        ok = ok and g["file"] == file
    check(ok, f"{name}: asks {g['fetch']}" + (f", goes to {g['replace']}" if g["replace"] else f", init {g['init']}")
          + (f", says {g['loading']!r}" if g["loading"] != "Loading data…" else "") + (f", printed {g['printed']}" if g["printed"] else ""))
check(all(len(got["load"][n]["replace"]) <= 1 for n, *_ in LOADS) and all(r == "/wowlogs/" for n, *_ in LOADS for r in got["load"][n]["replace"]),
      "a page is sent to live at most once, and to the path alone: live sends nobody on")
check(not any(got["load"][n]["replace"] for n, s, *_ in LOADS if "src=ptr" not in s), "no load on live ends in a redirect")
# the test realm's builder always writes its payload gzipped: the first request of a load is for that file, so a
# load of what the builder publishes holds no request that answers 404 (asked for plain first, every load began with one)
_first = {n: got["load"][n]["fetch"][0] for n, s, *_ in LOADS if "src=ptr" in s}
check(_first and all(v == "ptr/data.json.gz no-cache" for v in _first.values()), f"the test realm's first request is its gzipped payload in each of {len(_first)} loads")
_built = [n for n, s, f, *_ in LOADS if "src=ptr" in s and "ptr/data.json.gz" in f]
check(len(_built) >= 5 and all(got["load"][n]["fetch"] == ["ptr/data.json.gz no-cache"] for n in _built),
      f"with the builder's file there, a test-realm load is one request, answered: no 404 in {len(_built)} loads")
check(all(got["load"][n]["fetch"][0] == "data.json.gz no-cache" for n, s, *_ in LOADS if "src=ptr" not in s), "live's order is as it was: gzipped first, then plain")

# ---- the question -------------------------------------------------------------------------------------------------
for name, search, f, reqs, before, after in ASKS:
    g = got["ask"][name]
    check(g["fetch"] == reqs and g["before"] is before and g["control"] is after and g["printed"] == [] and g["replace"] == [],
          f"{name}: asks {g['fetch']}, the switch " + ("drawn" if g["control"] else "not drawn") + (f", printed {g['printed']}" if g["printed"] else ""))

# ---- the switch -----------------------------------------------------------------------------------------------------
for name, c, click, lit, drawn, sub, archon, assign in BOOTS:
    g = got["boot"][name]
    held = ["src-wait"] if "src=" in c["search"] else []
    # the Compare: Gear button: untouched at boot on live; on the test realm held out of its segment, its width kept
    # beside it, until the payload shows item levels
    gear = ({"visibility": "", "display": "", "held": True, "margin": "60.09375px"} if "src=ptr" in c["search"]
            else {"visibility": "", "display": "", "held": False, "margin": ""})
    check(g["lit"] == lit and g["control"] is drawn and g["heroSub"] == sub and g["archon"] == archon and g["assign"] == assign
          and g["replace"] == [] and g["fetch"] == [] and g["waited"] == held and g["waiting"] == [] and g["gear"] == gear,
          f"{name}: lit {g['lit']}, " + ("drawn" if g["control"] else "hidden") + f", goes to {g['assign']}"
          + (", live's title held back until the boot" if held else ""))

# ---- before the script: live's title and Archon chip are static markup, and the page of another source must not
# show them while it loads. The head's line holds them back whenever the address names a source; the boot, which
# knows the table, releases them. So: never live's title on another source, never a title left unseen.
check('.src-wait #hero-sub,.src-wait #archon-chip,.src-wait #axis-gear-btn{visibility:hidden}' in html
      and HEAD_JS == 'if(/[?&]src=/.test(location.search)) document.documentElement.classList.add("src-wait");'
      and block("srcBoot").rstrip().endswith('document.documentElement.classList.remove("src-wait");\n}'),
      "the head's line, the rule it switches on and the boot's last line are the three that belong together")
H = got["head"]
check(len(H) >= 15 and all(w == ["src-wait"] for q, w, src, after in H if src != "live"),
      f"{sum(1 for h in H if h[2] != 'live')} addresses on another source: live's title is held back before the script on each")
check(all(w == [] for q, w, src, after in H if "src=" not in q),
      f"{sum(1 for h in H if 'src=' not in h[0])} addresses that name no source: nothing is held back, live paints as it always did")
check(all(after == [] for q, w, src, after in H), f"{len(H)} addresses: nothing is left held back once the boot has run")

# ---- item levels withheld: the Compare: Gear button ----------------------------------------------------------
for (a, want), g in zip(GEAR_BTN, got["gearBtn"]):
    check(g == want, f"the Gear button on {a[0]}, a payload {'with' if a[1] else 'without'} item levels: "
          + ("drawn" if not g["held"] and g["display"] == "" else "not drawn (out of the flow)" if g["display"] == "none"
             else f"held out of its segment, unseen, the segment's margin {g['margin']} (its width)"))
check(got["gearBtn"][3]["display"] == "" and got["gearBtn"][3]["margin"] == "60.09375px" and not got["gearBtn"][1]["held"],
      "the test realm holds the button out of its segment and keeps its width beside it (the switch beside it would move 60 px, "
      "and held inside the segment's border it read as an empty fourth cell); live never holds it")
check(got["gearSeq"] == [{"display": "", "visibility": "", "held": False, "margin": ""}] * 2,
      "held at the boot and then given a payload with item levels, the button is back in its segment and the margin is gone")
check(got["gearFont"] == ["60.09375px", "62.5px", True],
      f"the fonts come in after the first measure: the margin is measured again ({got['gearFont']})")
check('#cmpseg button.held{position:absolute; visibility:hidden; pointer-events:none}' in html,
      "a held button is out of the segment's flow, unseen and unclickable (the rule the class switches on)")

# ---- the test realm's own icons ----------------------------------------------------------------------------------
for (a, want), g in zip(OWNS, got["own"]):
    check(g == want, f"own icons on {a[0]} from {json.dumps(a[1])[:60]}: {g}")
for (a, want), g in zip(ICONS, got["iconURL"]):
    check(g == want, f"icon {a[2]!r} on {a[0]} with own {a[1]}: {g}")
for (x, want), g in zip(ENVS, got["whEnv"]):
    check(g == want, f"wowhead's environment from {json.dumps(x)[:50]}: {g!r}")
check(all(re.fullmatch(r"[a-z0-9-]{1,16}", g) for g in got["whEnv"] if g) and sum(1 for g in got["whEnv"] if g) == 4,
      "a value is used only when it is 1 to 16 of a-z, 0-9 and the hyphen")
for (a, want), g in zip(WHS, got["whURL"]):
    check(g == want, f"the address of {a[1]} {a[2]} in environment {a[0]!r}: {g}")


def tile(h):
    """(image asked for first, image asked for after a miss or None when the tile has no second place, link, attribute names of the link)"""
    img = re.search(r'<img[^>]* src="([^"]*)"(?: data-alt="([^"]*)")?', h)
    a = re.search(r"<a ([^>]*)>", h)
    return (img.group(1) if img else None, img.group(2) if img else None,
            (re.search(r'href="([^"]*)"', a.group(1)).group(1) if a else None),
            sorted(re.findall(r'([a-z-]+)="', a.group(1))) if a else [])


for (name, src, pay, want), hs in zip(TILE_CASES, got["tiles"]):
    g = [tile(h) for h in hs]
    check([x[:3] for x in g] == [tuple(w) for w in want], f"{name}: " + "; ".join(f"{x[0]}{' then ' + x[1] if x[1] else ''}{' -> ' + x[2].replace('https://www.wowhead.com', '') if x[2] else ''}" for x in g if x[0] or x[2]))
    check(all(x[3] in ([], ["class", "href", "rel", "target"]) for x in g) and all("data-wowhead" not in h and "?bonus" not in h for h in hs),
          f"{name}: a link carries class, href, target and rel, as it always has, and nothing else")
_ptr = [tile(h) for h in got["tiles"][2]]
check(all(x[1] in ("", None) for x in _ptr) and all(x[0] is None or not re.match(r"icons/i\d+\.jpg$", x[0]) for x in _ptr),
      "on a source that lists its own icons no image has a second place to try and none is asked for by item id: a name says where its image is")
check(got["tiles"][0] == got["tiles"][1] and got["tiles"][0] == got["tiles"][4],
      "live's tiles are the same HTML whatever keys its payload carries, and a test-realm payload without the keys draws exactly live's")
check(all(h.count("<img") <= 1 for hs in got["tiles"] for h in hs), "one image per tile")

# ---- the untimed-runs hint -------------------------------------------------------------------------------------
check(got["hint"]["live"] == {"measured": HINT_TEXT, "allCompleted": HINT_TEXT, "timedOnly": ""},
      f"live names the key levels with no untimed run, under All completed only: {got['hint']['live']['allCompleted']!r}")
check(got["hint"]["ptr"] == {"measured": "", "allCompleted": "", "timedOnly": ""},
      "the test realm prints no such sentence over the same rows: its collector reads every completed key")

# ---- runs with no timer verdict ----------------------------------------------------------------------------------
for (name, c, n, note, shown), g in zip(VERDICT, got["verdict"]):
    check(g["n"] == n and g["note"] == note and g["shown"] == shown, f"{name}: {g['n']} left out, {g['shown']} parses shown, note {g['note']!r}")
check(got["verdict"][0]["html"] == " <b>3 runs</b> with no timer verdict, left out by Timed only." and all(not g["html"] for g in got["verdict"] if not g["n"]),
      "the count is in bold, the sentence is one, and no count prints nothing at all")
check(all(g["note"] == "" for (name, *_), g in zip(VERDICT, got["verdict"]) if "live" in name) and sum(1 for name, *_ in VERDICT if "live" in name) == 1,
      "rows that all carry a verdict, as live's do today, add nothing to the period note")

# ---- the Character screen's floors, Trajectory's caption ----------------------------------------------------------
F = got["floors"]
check((F["live"]["thin"], F["live"]["entry"], F["ptr"]["thin"], F["ptr"]["entry"]) == (10, 3, 1, 1),
      f"the page's floors are the source's: live {F['live']['thin']} known parses and {F['live']['entry']} wearers, the test realm {F['ptr']['thin']} and {F['ptr']['entry']}")
check(F["live"]["sentence"] == [f"n={n} gear known in window · under 10" for n in THIN], f"live's thin sentence as it was: {F['live']['sentence'][1]!r}")
check(F["ptr"]["sentence"] == [f"n={n} gear known in window" for n in THIN], f"at a floor of 1 the sentence does not say 'under 1': {F['ptr']['sentence'][0]!r}")
check(F["live"]["noEnch"] == F["ptr"]["noEnch"] == "n=1 gear known in window · no enchant or crafted piece to list",
      f"a window at or above the floor with nothing to list on Enchants & Crafted says so with its n: {F['ptr']['noEnch']!r}")
check(F["live"]["listed"] == [[[3, 3]], [], [], []], f"live lists an item from 3 wearers: {F['live']['listed']}")
check(F["ptr"]["listed"] == [[[3, 3], [2, 2], [1, 1]], [[1, 1]], [[2, 2], [1, 2]], []], f"the test realm lists every worn item of the vocabulary, the one worn once too: {F['ptr']['listed']}")
check(F["live"]["cap"] == F["ptr"]["cap"] == CAPS_WANT,
      f"Trajectory's caption is shown-of-candidates, silent when every candidate is drawn, and indexed counts the groups with no "
      f"reading at the base inside its one sentence, as part of the rest: {F['ptr']['cap']}")
B = {b["daily"]: b for b in got["bucket"]}
check(B[False]["tick"] == ["now", "day93", "day86"] and B[False]["sentence"] == ["day100", "day93", "day86"],
      f"by reset the axis tick of the reset in progress is 'now' and a sentence names its date: ticks {B[False]['tick']}, in a sentence {B[False]['sentence']}")
check(B[True]["tick"] == B[True]["sentence"] == ["day0", "day1", "day2"], "by day both are the day's date")
check(not any("now" in x for b in got["bucket"] for x in b["sentence"]), "no sentence says 'at now'")

# ---- 2026-12-21, after the review --------------------------------------------------------------------------
TR = got["talRows"]
check(TR["live"] == [None, None, None, [[10, 100]]] and TR["ptr"] == [[[1, 100]], [[2, 100]], [[9, 100]], [[10, 100]]],
      f"the Talents pane is drawn from the source's floor, where the floor is applied: live from 10 known builds, the test realm from 1: {TR}")
for i, ((band, scope), c) in enumerate(zip(SHARE_WANT, SHARE_CASES)):
    for src, ptr in (("live", False), ("ptr", True)):
        g = got["share"][src][i]
        check(g["band"] == share_want(band, ptr) and g["scope"] == share_want(scope, ptr),
              f"{src}, a window of {len(c['win'])}: {g['band'][g['band'].index('players'):]!r} | head {g['scope']!r}")
check(all(not re.search(r"%\s*n=", g["band"] + " " + g["scope"]) for g in got["share"]["live"]),
      "live prints the band's, the digest's and the Talents head's shares as it always has, with their n in the line's head")
_nsh = sum(len(re.findall(r"\d%", g["band"] + " " + g["scope"])) for g in got["share"]["ptr"])
check(all(re.search(r"\d%(?!(?: timed)? n=\d)", g["band"] + " " + g["scope"]) is None for g in got["share"]["ptr"]) and _nsh == 22,
      f"on the test realm each of the {_nsh} shares of the three windows is beside its n (the timed share's after its word)")


def img_of(h):
    m = re.search(r'<img[^>]* src="([^"]*)"[^>]* onerror="([^"]*)"', h)
    return (m.group(1), m.group(2)) if m else None


def href_of(h):
    m = re.search(r'<a class="whico" href="([^"]*)" target="_blank" rel="noopener">', h)
    return m.group(1) if m else None


_n_tal = 0
for (name, src, pay, _), tiles_ in zip(TILE_CASES, got["tal"]):
    own = set(x for x in pay.get("own_icons", []) if isinstance(x, str) and x) if src == "ptr" and isinstance(pay.get("own_icons"), list) else None
    env = pay.get("wowhead_env") if isinstance(pay.get("wowhead_env"), str) and re.fullmatch(r"[a-z0-9-]{1,16}", pay.get("wowhead_env") or "") else ""
    for x, t in zip(TAL_NODES, tiles_):
        img = (("ptr/" if own and x["ic"] in own else "") + "icons/" + x["ic"] + ".jpg", "this.remove()") if x["ic"] else None
        href = "https://www.wowhead.com/" + (env + "/" if env else "") + "spell=" + str(x["sp"]) if x["sp"] else None
        ok = img_of(t["tree"]) == img and href_of(t["tree"]) == href and img_of(t["strip"]) == img and img_of(t["ledger"]) == img \
            and t["ledger"].endswith(x["nm"]) and t["tree"].count("<img") <= 1 and "data-wowhead" not in t["tree"]
        _n_tal += 1
        check(ok, f"{name}, talent node {x['nm']!r}: tree {img_of(t['tree'])} -> {href_of(t['tree'])}, strip {img_of(t['strip'])}, ledger {img_of(t['ledger'])}")
_runes = [h for hs in got["tiles"] for h, it in zip(hs, TILE_ITEMS) if "rune" in it and "<img" in h]
check(len(_runes) >= 10 and all(img_of(h) and img_of(h)[1] == "this.remove()" for h in _runes),
      f"a Folio rune's image is asked for once: a miss removes it, never a second place ({len(_runes)} runes)")
for e, want, g in zip(NAME_ITEMS, NAME_WANT, got["names"]):
    check(g == want and not (e and re.search(str(e.get("id")), "".join(g))), f"the name of {json.dumps(e)}: item {g[0]!r}, enchant {g[1]!r}, no id")
for (name, c, cap, lines, grid), g in zip(TREND_CASES, got["trend"]):
    check(g["caption"] == cap and g["lines"] == lines and g["grid"] == grid, f"Trajectory, {name}: {g['caption']!r} over {g['lines']} lines, grid {g['grid']}")


def one_count(cap):
    """A caption counts each group once: one sentence, its drawn count the cards, and the groups it names as having no
    reading at the base are the rest or a part of the rest, said as such"""
    if not cap:
        return True
    m = re.fullmatch(r"Showing (\d+) of (\d+) groups(?:; (?:the other(?: (\d+))?|(\d+) of the other (\d+)) ha(?:s|ve) no reading at [^.;]+)?\.", cap)
    if not m:
        return False
    shown, of = int(m.group(1)), int(m.group(2))
    rest = of - shown
    if m.group(4):
        return int(m.group(5)) == rest and 0 < int(m.group(4)) < rest
    if cap.count("the other"):
        return (int(m.group(3)) if m.group(3) else 1) == rest
    return rest > 0


_caps = CAPS_WANT + [g["caption"] for g in got["trend"]]
check(all(one_count(x) for x in _caps), f"every caption is one sentence and counts each group it leaves out once ({len(_caps)} captions)")
# the same rule over what the page writes on ladders nobody wrote a caption for: each caption one sentence that counts
# every group it leaves out once, and its "Showing N" the cards or lines it drew
_gen = [(c, g) for c, g in zip(TREND_GEN, got["trendGen"])]
_bad = [(c["state"], g["caption"], g["lines"], g["grid"]) for c, g in _gen
        if not one_count(g["caption"])
        or (g["caption"] and int(re.match(r"Showing (\d+) of", g["caption"]).group(1)) != (g["grid"] if c["state"]["trendView"] == "grid" else g["lines"]))]
_kinds = {k: sum(1 for c, g in _gen if k(c, g)) for k in (
    lambda c, g: "no reading" in g["caption"], lambda c, g: "of the other" in g["caption"], lambda c, g: g["caption"].startswith("Showing") and ";" not in g["caption"],
    lambda c, g: not g["caption"])}
_n = list(_kinds.values())
check(not _bad and len(_gen) >= 300 and all(x >= 10 for x in _n),
      f"Trajectory over {len(_gen)} made-up ladders: every caption counts each group once and shows as many as it draws "
      f"({_n[0]} name groups with no reading at the base, {_n[1]} of them a part of the rest, {_n[2]} count the cap alone, {_n[3]} draw every candidate)"
      + (f"; wrong: {_bad[:3]}" if _bad else ""))

print()
if fails:
    print(f"FAIL  {fails} check(s) failed")
    sys.exit(1)
print(f"PASS  two sources: {len(QUERIES)} query strings ({len(H)} through the head's line), {len(LOADS)} loads, {len(ASKS)} questions, {len(BOOTS)} switch states, "
      f"{len(HASHES)} hashes and {len(PLACES)} places, the gate over {len(GATE_CASES)} views, the late-run sentence over {len(LAGS)} states on both sources; "
      f"{len(OWNS)} icon lists, {len(ICONS)} icon addresses, {len(ENVS)} wowhead environments, {len(TILE_CASES) * len(TILE_ITEMS)} tiles, "
      f"the no-verdict count over {len(VERDICT)} selections, both floors, Trajectory's caption and bucket names; after the review: the Talents "
      f"pane at either side of both floors, {len(SHARE_CASES) * 2} bands with their shares, {_n_tal} talent-tree tiles, {len(NAME_ITEMS)} names, "
      f"Trajectory run whole in {len(TREND_CASES)} views")
