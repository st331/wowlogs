#!/usr/bin/env python3
"""The page's static contract: exact strings scripts and design decisions pin in
site/index.html (and a few in the builder), so a later edit that quietly drops a
guard, a label or an honesty sentence fails here first.

Until 2026-09-30 these pins lived at the end of test_procs.py, the Lightspire
trinket Lab's test; that feature is gone (owner: "remove the lightspire trinket
labs feature and stop any data collection for it") and the pins moved here.
Run: python3 scripts/test_site_contract.py
"""
import json
import pathlib
import re as _re

ROOT = pathlib.Path(__file__).resolve().parent.parent

# --- static client contract -------------------------------------------------------
html = (ROOT / "site" / "index.html").read_text()
assert "Sampled payload:" in html and '"sample": dict(SAMPLE_INFO)' in (ROOT / "scripts" / "build_site_data.py").read_text(), "never a silent sample"
# 2026-09-08 fleet S1-S5: what a sidecar rung withheld is printed, never silent
assert 'id="frame-dead"' in html and "function windowNote(win,idx)" in html and "enchants not published" in html, "sidecar notices"
# 2026-09-09: the chart selects with the sort and then cuts; bucket labels come from the
# rows the bucket holds; the pooled fold names its ranked-11+ tail; every cap says N of M
assert "let view=pool.slice(0,CHART_MAX)" in html and "CHART_CUT=cutWord" in html, "chart cuts AFTER the sort"
assert "function bucketLo(w)" in html and "usB0-7*w" not in html.split("function bucketLo")[1][:4000].split("function renderTrend")[0].replace("return s?s.lo:usB0-7*w","").replace("return s?s.hi:usB0-7*w+7",""), "week labels read bucketSpan, not the US bound"
assert "function resetNote()" in html and "no runs there in this reset yet" in html, "per-region reset straddle note"
assert "more listed '+lc" in html and "const E=new Set(M.ent.map(x=>x.k))" in html, "pooled fold names its tail"
# 2026-09-30 (owner: "how many people have trinket 1 AND trinket 2 equipped, versus just what
# percentage have trinket 1 and what percentage have trinket 2"): the pooled fold-out's By-pair
# reading — a partition of the gear-known rows, its own sortable table, every residual a named row
assert 'let screenPoolView="each";' in html and html.index('screenPoolView="each";', html.index("function resetScreenPerSpec(")) < html.index("function setScreenSpec("), "pair reading is a per-spec reading, reset with the fold"
assert 'id="cs-poolview"' in html and 'data-pv="each"' in html and 'data-pv="pair"' in html and '#cs-poolview button[data-pv]' in html, "By trinket | By pair control, wired"
assert ">By pair</button>" in html and ">By '+lc+'</button>" in html, "seg labels name the unit"
assert "function csPairModel(M)" in html and 'const csPairKey=(a,b)=>a<b?a+"\\u0000"+b:b+"\\u0000"+a;' in html, "pair key is order-free and NUL-joined"
assert "const CS_PAIR_ROWS=10;" in html and ".slice(0,CS_PAIR_ROWS)" in html and html.index(".slice(0,CS_PAIR_ROWS)") < html.index('sortState("cs:pair"'), "pair cap applied BEFORE the sort; its complement is a rendered row"
assert 'data-sid="cs:pair"' in html and 'sortState("cs:pair","both",cols)' in html and "const csPairVal=(r,k)=>r.pin?null" in html, "pair table sorts under its own registry id; pinned rows outside the sort"
assert '["both","Both",""' in html and '["each","Each",""' in html and '["pair","Pair","txt"' in html, "pair columns: Pair · Both · Each · n"
assert "' more pair'" in html and " below the n≥'+CS_PAIR_MIN+' floor</span>" in html and "other / none in both slots</span>" in html and '" in both slots":"other / none"' in html, "every residual is a named row; A + other / none and same-item are ranked classes"
# 2026-09-30 (owner: "reduce the minimum n to 1. it is still useful to see if even one person is using a trinket pair."):
# the pair floor is 1, members come from the UNFILTERED tally, the By-trinket face keeps n>=3
assert "const CS_PAIR_MIN=1;" in html and "if(o.c<CS_PAIR_MIN||!a||(o.b&&!b))" in html and "const src=M.all||M.ent;" in html and "return {ent, all, rowKeys, rowRaw, n:d.gearIdx.length, ok:sa>=0&&sb>=0};" in html and "if((byLevel?(icnt.get(x.ik)||0):c)<CS_ENTRY_MIN) continue;" in html, "pair floor 1 over the unfiltered tally; By-trinket floor unchanged (by level it is the item's wearers that must clear it)"
assert "with #1 " in html and "\" gear-known wear both \"+lab.toLowerCase()+\"s shown\"" in html and "2nd most used" not in html and 'const CS_POOL_RANK ={1:"most used", 2:"most used other"};' in html and """title:lab+"s — "+CS_POOL_RANK[rank]+(rank===2?" "+lab.toLowerCase():"")+" across both "+lab.toLowerCase()""" in html and "const pairOf=p=>PAIRS[p]||(PAIRS[p]=csPairModel(poolOf(p)));" in html and "PAIRS[screenFold]" in html, "rank-2 pooled tile carries the #1+#2 pair share with its denominator, from the one memoised model"
assert "or the pairs worn together" in html, "the pooled tile names its By-pair reading"
_pt = html[html.index("function csPairTR"):html.index("function csPairBodyHTML")]
assert "ilvl" not in _pt and "csFoldCols(" not in _pt, "no item level, no lean columns on a pair row"
assert ".cs-fold td.fi2{width:62px" in html and "#cs-fold .fh.pv .fht{min-width:0; flex:1 1 auto}" in html, "pair CSS: two-icon cell; the header wraps, never ellipsizes"
assert "ratings rounded to steps of" in html and "not published in this build (size ladder)" in html, "stats scale / withheld labels"
_b = (ROOT / "scripts" / "build_site_data.py").read_text()
assert '"caps": {"items": item_cap' in _b and '"stats_all": list(SIDECAR_STATS)' in _b and _b.count("_retention_header(df, ") >= 2, "sidecar headers carry caps/window/stats_all, the window from retention"
# 2026-09-14 retention: the build drops rows; the payload ships what it dropped and where it cut,
# every sidecar window is BOUND to the retention constant, and the sentence leads with the policy
assert '"retention": {**RETENTION_INFO, "reset_rules": reset_rules_doc()},' in _b and "function resetRules(){" in html and 'const [wd,hh]=RR[reg]||RR["*"];' in html and "SIDECAR_WINDOW_RESETS = RETENTION_RESETS" in _b and "BUILDS_WINDOW_RESETS = RETENTION_RESETS" in _b, "retention facts ship, the builder's reset table with them, and the page buckets by that table (scripts/test_reset_buckets.py runs it); sidecar windows bind to retention"
assert '"coverage": coverage' in (ROOT / "scripts" / "build_site_data.py").read_text() and 'persist_sweep_stats({"sweep.public_runs"' in (ROOT / "scripts" / "fetch_data.py").read_text(), "coverage facts flow fetch -> build; the payload carries them and the page prints none of it"
# 2026-09-14 retention (owner): the page buckets on the builder's anchor and has no control that reaches
# past the resets the policy keeps (two until 2026-11-28, three since). (It no longer STATES the window in a
# paragraph: owner, 2026-11-26.)
assert "D.retention" in html, "the page reads the payload's retention block"
assert '["Everything kept", ()=>[]]' in html and '["This reset", ()=>[0]]' in html and '["Last reset", ()=>[1]]' in html and '["2 resets ago", ()=>[2]]' in html, "the period presets: no filter, and one per kept reset"
# 2026-11-28 (owner: "start keeping 3 weeks of data (+3 days to accomodate resets)"): every reset the policy keeps
# can be selected on its own. A three-reset payload on the two-chip page held 47% of its rows in a reset that could
# only be read blended into "Everything kept".
import sys as _sys
_sys.path.insert(0, str(ROOT / "scripts"))
import retention as _ret
for _w in range(_ret.RETENTION_RESETS):
    assert ", ()=>[%d]],\n" % _w in html[html.index("const PRESETS=["):html.index("function presetWeeks")], f"the policy keeps {_ret.RETENTION_RESETS} resets and the page has no period chip for reset {_w}"
for gone in ('"All season"', '"Last month"', '"Prev month"', '"Last 2 months"', "Custom weeks", 'id="f-weeksA"', "whole season", "pulseSpark(", "wkBag", "Last vs prev month"):
    assert gone not in html, f"{gone!r} must not survive the retention window"
assert "if(w===OUTW) return false;" in html and "KEEP_BUCKETS=(Number.isFinite(+r)&&+r>0)?+r:2" in html, "rows past the window never pass, and the clamp fails closed on an old payload"
assert "const now=(aD&&!isNaN(+aD))?aD:wallNow;" in html and "Math.floor((wallNow-epoch)/36e5)" in html, "buckets on the builder's anchor (NaN-guarded); reset-age on the wall clock"
assert "function retPhrase()" in html, "the window is read from the payload"
assert "Compare needs two resets" in html, "compare refuses without a baseline inside the window"
assert "Avg Player Rating (season)" in html, "the one season-wide figure says so where it prints"
print("client      : sample banner")
# 2026-09-17 item-level range filter (owner: "add a filter for ilevel as well"): the same
# shape as the key range, applied in rowPass through baseMasks (so every surface that
# filters rows inherits it), printed in the scope line, the frame scope and a scope chip
# whenever narrowed, parked and restored by the Archon replica, hidden on a payload
# without rows.ilvl, and honest about the unknown rows a narrowed range excludes.
assert 'id="ilo"' in html and 'id="ihi"' in html and 'id="ilvl-fill"' in html and 'id="ilvl-v"' in html, "item-level dual slider"
assert "il:il?true:(ilvlNarrowed()||gearOn())" in html and "if(m.il){const v=R.ilvl[i]; if(v<m.ilo||v>m.ihi) return false;}" in html, "rowPass applies the range only when narrowed or under the Gear axis; unknown (0) fails a narrowed range"
assert html.count("else if(ilvlNarrowed()) p.push(ilvlText());") == 2 and 'if(gearOn()) p.push(ilvlAText()+" (cohort A)");' in html and 'if(gearOn()) p.push(withB?ilvlAText()+" vs "+ilvlBText():ilvlAText()+" (cohort A)");' in html and '$("frame-scope").textContent=frameScope(true);' in html, "printed in the scope line (cohort A) and the frame scope (A vs B) under the Gear axis"
assert 'scopeChip(box,ilvlText()' in html, "the scope chip names the item-level range"
assert "ilo:ILVL.min, ihi:ILVL.max," in html and "&& !ilvlNarrowed()" in html and "ilo:state.ilo, ihi:state.ihi," in html, "Archon parks, matches and snapshots the range"
assert "ibox.hidden=true;" in html, "hidden on a payload without rows.ilvl"
assert "'the key, '+(ILVL.has?'item-level, ':'')" in html, "the fixed-cohort warning names item level when the page has it"
assert "if(ILVL.has&&(DEF.ilo>ILVL.min||DEF.ihi<ILVL.max))" in html, "the trust-gate reference pool mirrors the item-level default"
assert '"ilvl": ilvl_arr' in _b, "the builder ships rows.ilvl"
print("client      : item-level range: dual slider under Key Level; rowPass gate; scope line + frame scope; the hint counts parses with no item level; Archon park/match/snap; hidden without rows.ilvl")

# Gear compare axis (owner, 2026-09-18: "compare on ... ilevel. I want to be able to see how
# classes scale with gear"): a third XOR axis next to Time and Skill. The same period and
# filters are aggregated twice, once per item-level cohort (A = the Item Level slider, B = a
# ghost twin in the sidebar), and joined on A's groups exactly like the Time axis. Turning it
# on splits an open slider at the median item level of the current selection (A at or above,
# B below) or keeps a narrowed A and gives B the complement; every surface that prints
# "period A/B" under Time prints the two item-level ranges under Gear; parses with no item
# level sit in neither cohort; Archon parks it and restores it; hidden without rows.ilvl.
assert 'data-a="gear" data-l="Gear" id="axis-gear-btn"' in html and 'id="axis-gear"' in html and 'id="axis-gear-chip"' in html, "Gear segment button + reserved axis sub-slot"
assert 'id="blockG"' in html and 'id="ilob"' in html and 'id="ihib"' in html and 'id="ilvlb-v"' in html and 'id="ilvlb-fill"' in html and 'id="gearquick"' in html, "B cohort panel: dual slider + quick chips"
assert "const gearOn=()=>state.gear&&!state.compare&&!state.skill&&!state.elite&&ILVL.has;" in html and "const twoSided=()=>state.compare||gearOn();" in html, "gearOn and twoSided predicates"
assert "const skillOn=()=>state.skill&&!state.compare&&!state.gear&&!state.elite;" in html and "if(on){state.skill=false; if(state.gear) gearOff();}" in html and "function gearOff()" in html and 'else if(a==="gear"){ if(!state.gear) setGear(true); }' in html, "strict XOR across the three axes"
assert "function gearIlvls()" in html and "function gearMedian()" in html and "const gearQuantile=f=>" in html and "function gearSplitApply(){" in html and "function setGear(on)" in html and "function gearOverlapNote()" in html and "function gearCensus()" in html, "gear engine"
assert "const m=baseMasks(); m.il=false;" in html and "const x=R.ilvl[i]; if(x>0) v.push(x);" in html and "state.ilo=med; state.ihi=ILVL.max; state.ilob=ILVL.min; state.ihib=med-1;" in html and "if(below){ state.ilob=ILVL.min; state.ihib=state.ilo-1; }" in html and "else { state.ilob=state.ihi+1; state.ihib=ILVL.max; }" in html and "if(gearPrevA&&state.ilo===gearPrevA.setLo&&state.ihi===gearPrevA.setHi){" in html and "ilo:il?il.lo:state.ilo, ihi:il?il.hi:state.ihi};" in html, "the arithmetic: median over the un-narrowed selection, known item levels only, lower median; split and complement cohorts adjacent and disjoint; B's bounds ride the mask; leaving restores A only while the axis's own range still stands"
assert "gearPrevA=null;   // a fresh activation" in html, "a fresh activation never inherits a restore memory"
assert "Gear compare needs item levels — this build carries none." in html and "cannot be split at its median item level" in html and "no parse in it sits below that" in html, "a refused gear compare says why"
assert "function aggregate(weeks,il){" in html and "const m=baseMasks(il), cut=periodCut(weeks);" in html and "aggregate(state.weeksA,{lo:state.ilob,hi:state.ihib})" in html, "B is period A aggregated over the B cohort"
assert "const cmpA=twoSided()||skillTab;" in html and "if(twoSided()) b=B?B.groups.get(key)||null:null;" in html and "b:(twoSided()&&FRAME_B)?(FRAME_B.groups.get(key)??null):null," in html and "const compare=twoSided()||skill;" in html and html.count("if(twoSided())") == 4, "every two-aggregation surface reads twoSided(), not state.compare: the join, the caption gate, the frame ctx and its three identity rows, the table"
assert "A and B overlap on ilvl" in html, "period note: an overlap of A and B is said"
assert 'scopeChip(box,"compare: gear vs "+ilvlBText(),"blockG")' in html and "'<b>A</b><br><span style=\"white-space:nowrap\">'+esc(ilvlAText())+'</span>'" in html, "scope chip and tooltip header name the ranges"
assert "(gearOn()?'no B':'new')" in html and 'gearOn()?" · item-level cohort A":""' in html, "no time words under the Gear axis"
assert 'state.gear=("gear" in st)?!!st.gear:false;' in html and 'if("ilob" in st){state.ilob=st.ilob; state.ihib=st.ihib;}' in html and "gear:state.gear, ilob:state.ilob, ihib:state.ihib," in html and "&& state.merge && !state.compare && !state.gear" in html and "function setGear(on){\n  if(state.elite) return;" in html, "Archon parks the Gear axis and restores it with both cohorts; the axis cannot be turned on inside the replica"
assert 'srcGearButton(SRC,$("axis-gear-btn"),ILVL.has);' in html and "state.gear=false; state.ilob=0; state.ihib=0;" in html and "const any=state.compare||state.skill||state.gear;" in html and 'gear?(band?"Item Level A":"Item Level split"):"Item Level"' in html and '$("axis-gear-chip").textContent="B: "+ilvlBText();' in html, "hidden without rows.ilvl; opens off; gain/loss sorts, the A label and the B chip follow the axis"
# review follow-up (2026-09-18): the split is tried before the other axis is switched off; the
# degenerate case is "nothing below the median"; the restore memory rides the Archon snapshot;
# leaving the axis always says where A stands; the selection-scoped unknown count; shared
# characters; Pulse names the cohort; compare columns say Parses; the B slider is grey.
assert "const open=!ilvlNarrowed();" in html and "if(open&&!gearSplitApply()){ syncAxisUI(); return; }" in html, "a refused split leaves Time/Skill on"
assert "return {med:v[Math.floor((v.length-1)/2)], lo:v[0]};" in html and "if(r==null||r.lo>=med){" in html, "refused when no parse sits below the median"
assert "gearPrev:gearPrevA," in html and 'gearPrevA=("gearPrev" in st)?st.gearPrev:null;' in html, "the restore memory travels with the Archon snapshot"
assert '" <b>Median item level "+gc.ilA+" in A vs "+gc.ilB+" in B · median key +"+gc.kA+" in A vs +"+gc.kB+" in B.</b>"' in html and '"% per item level</b>"' in html, "the census: each cohort's median item level and key, and the gain per item level"
assert '["⚡ Median split",' in html and '["⚡ Quartile split",' in html and '["⇄ Swap A and B",' in html and "gearTrack(hi,ILVL.max); state.ilo=hi; state.ihi=ILVL.max; state.ilob=ILVL.min; state.ihib=lo;" in html, "quick chips: median split, quartile split, swap"
assert 'mil:(g.il.sort((a,b)=>a-b),g.il[Math.floor((g.il.length-1)/2)]),' in html and "if(ILVL.has) g.il.push(R.ilvl[i]);" in html and 'h+=row("Median item level", f(r.a,"mil",' in html and 'h+=row("Median key", f(r.a,"mkey",' in html, "the tooltip prints the spec's own cohort centres under Gear"
assert "thinB:!!(b&&b.chars<effMinB)});" in html and '">thin B</span>' in html, "a B side under the gate is badged, never hidden"
assert 'scopeChip(box,"compare: gear vs "+ilvlBText(),"blockG")' in html, "the gear scope chip jumps to the B slider"
assert "function gearSharedCharsNote(A,B)" in html and "charSet:charSeen," in html, "shared characters are counted and said in the note"
assert 'cols.push(["a_n","Parses A"],["b_n","Parses B"],' in html and 'cols.push(["a_n","Parses"],' in html and '"Runs A"' not in html, "compare columns carry parses and say so"
assert "#blockG .dual .fill{background:#8E8C86}" in html and '<b id="ilvlb-v" style="color:#D8D6CF">' in html, "B slider is the ghost side"
assert "@media(max-width:955px){" in html and "@media(min-width:956px){aside{position:sticky;" in html, "the header wraps before the fourth button squeezes it"
# Item-level picker (owner, 2026-09-19: "picking a top and a bottom value, from 70-371, is quite
# difficult ... the slider I want to move should ideally not require two different sliders moving
# independently. for doing a comparison I need to get 4 sliders precisely"). One thumb over the
# levels that actually hold players in the CURRENT selection, with a density strip behind it; the
# two-range form is one click away and still drives the same four inputs, so every downstream
# reader (rowPass, the cohorts, Archon, gearCensus) is untouched.
assert 'id="ilvl-spark"' in html and 'id="ilvl-single"' in html and 'id="ilvl-one"' in html and 'id="ilvl-band"' in html and 'id="ilvl-mode"' in html and 'id="ilvlb-band"' in html, "one-thumb form, density strip, two-range form and the toggle"
assert "const ILVL_DOMAIN_SHARE = 0.005;" in html and "function ilvlWindow()" in html and "function ilvlSig()" in html and "function ilvlShare(lo,hi)" in html, "the window: domain, cache signature and share"
assert "const m=baseMasks(); m.il=false;" in html and "if(!ILW||ILW.sig!==sig){" in html and "coreLo:core.length?core[0]:ILVL.min" in html, "the window ignores the item-level term, so moving the thumb cannot move the ground under it; only the histogram and core are cached, so the drawn ends shrink back"
assert "let core=all.filter(v=>counts.get(v)>=pool*ILVL_DOMAIN_SHARE);" in html and "if(core.length<2) core=all;" in html, "the domain is the populated core, and it fails open"
assert "if(state.ilo>ILVL.min){ lo=Math.min(lo,state.ilo); hi=Math.max(hi,state.ilo); }" in html and "if(gearOn()){   // B's ends belong to the Gear axis" in html and "let lo=ILW.coreLo, hi=ILW.coreHi;" in html, "a value the reader already set is never stranded outside the drawn domain, and the ends are derived fresh so they shrink back"
assert "state.ilo=(v<=w.lo)?ILVL.min:v; state.ihi=ILVL.max;" in html, "off the Gear axis the thumb is a minimum, and its far left clears the filter"
assert "state.ilo=v; state.ihi=ILVL.max; state.ilob=ILVL.min; state.ihib=v-1;" in html and "one.min=gear?w.lo+1:w.lo;" in html, "on the Gear axis the same thumb is the split, and it always leaves B a level"
assert 'ilBand:false,' in html and "function ilvlOneSays()" in html and "const band=state.ilBand||!ilvlOneSays();" in html and '$("ilvl-single").hidden=band; $("ilvl-band").hidden=!band;' in html, "the two-range form stays up whenever one thumb could not say the setting"
assert '" are not one split — two ranges kept."' in html and '" is a band — two ranges kept."' in html, "the toggle is refused with its reason rather than printing a cut nobody set"
assert html.count("state.ilBand=true;   //") == 3, "the quartile split and the swap show both ranges, and a refused toggle keeps the flag with the form, because one thumb cannot say any of them"
assert '(inA?"a":inB?"b":"")' in html and "' parses in this selection\"></i>'" in html and "thinner parses sit outside this span and are still reachable at the ends" in html, "the density strip colours A and B and says what sits beyond its ends"
assert '"· "+Math.round(shA.pct)+"% of the selection"' in html and '" ("+fmtInt(ILVL.unknown)+" parses in the whole build carry none)"' in html, "the readout is selection-scoped and the build-wide count stays in the title"
assert 'id="ilvl-num"' in html and "const numCommit=e=>{" in html and "numTimer=setTimeout(" in html and '$("ilvl-num").onchange=e=>{ clearTimeout(numTimer); numCommit(e); };' in html and "num.min=gear?ILVL.min+1:ILVL.min; num.max=ILVL.max;" in html, "a typed number lands exactly, reaches the levels the drawn scale trims, and does not re-filter the page on every keystroke"
# review follow-up (2026-09-19): the trim is visible, not only in a title; the share's denominator
# is named; the axis reports its clip per side over a CONTIGUOUS domain and counts the parses it
# cannot place; the confound is judged across every drawn bucket, not just the two ends.
assert "const fat=all.filter(v=>ilTot.get(v)>=pool*TREND_ILVL_SHARE);" in html and "for(let v=fat[0];v<=fat[fat.length-1];v++) if(ilsSeen.has(v)) buckets.push(v);" in html, "the item-level axis draws a contiguous span, so the x-axis cannot lie about distance"
assert "ilBelow+=ilTot.get(v);" in html and "ilAbove+=ilTot.get(v);" in html and 'extraCap+=(ilClipped?" Not drawn: "' in html and '" below ilvl "+b0' in html and '" above ilvl "+b1' in html, "the clip is counted and printed per side, never as a range that spans the drawn band"
assert "ilNoLvl++; continue; }" in html, "the axis counts the parses it cannot place"
assert "let kLo=Infinity, kHi=-Infinity;" in html and "const flat=isFinite(kLo)&&kLo===kHi;" in html, "the key confound is judged across every drawn bucket"
assert 'norm==="ret"' in html and "-parse floor at enough points to draw a line here." in html, "the empty chart says which rule stranded it"
assert "#ilvl-single input{pointer-events:auto}" in html and 'sp.style.gap=(w.hi-w.lo)>60?"0":"1px";' in html, "the single track is clickable; a wide window does not draw bars thinner than their gaps"
print("client      : item-level picker: one thumb over the populated window (density strip, share readout); on the Gear axis the same thumb is the split; two-range form one click away over the same four inputs")

# Trajectory item-level axis (owner, 2026-09-19: "I want to be able to see how a class scales
# with item level"). A third option beside Over: time and Key level, out of the same single walk:
# one point per item level, domain = the levels holding at least TREND_ILVL_SHARE of the filtered
# pool (item level is enormously skewed), whatever that clips counted and printed, the key-level
# confound printed as the median key at each end, and time-only furniture (tuning hairline, outage
# sentence) suppressed. Hidden, and never selected, on a payload without rows.ilvl.
assert 'data-x="ilvl" id="trendaxis-ilvl"' in html, "the Trajectory axis segment offers item level"
assert "const TREND_ILVL_MINP = 15;" in html and "const TREND_ILVL_SHARE = 0.005;" in html, "its point floor and domain share"
assert 'const ilAxis=state.trendAxis==="ilvl"&&ILVL.has;' in html and "if(ilAxis&&!(R.ilvl[i]>0)){ ilNoLvl++; continue; }" in html, "the axis needs item levels, and a parse without one has no place on it (and is counted)"
assert "const fat=all.filter(v=>ilTot.get(v)>=pool*TREND_ILVL_SHARE);" in html and "if(fat.length<2) buckets=all;" in html and "ilClipped+=ilTot.get(v);" in html, "the domain is where the players are, and it fails open"
assert "const shTot=ilAxis?ilTot:keyAxis?kTot:(daily?dTot:wTot);" in html, "Share reads the item-level denominator"
assert "if(!keyAxis&&!ilAxis&&hasTune&&D.tuning&&D.tuning.date){" in html and "if(!keyAxis&&!ilAxis&&buckets.length){" in html, "tuning hairlines and outage spans are time-axis furniture"
assert '$("trendaxis-ilvl").style.display=ILVL.has?"":"none";' in html and 'if(state.trendAxis==="ilvl"&&!ILVL.has){ state.trendAxis="time";' in html, "hidden without item levels, and never left selected"
print("client      : Trajectory item-level axis: one point per item level; domain = the populated band, clip counted; per-point floor 15; key confound printed; Share/Rank/Retention inherit; hidden without rows.ilvl")

# the gear read's two honesty controls (2026-09-19, from the design panel): the note says what a
# point of item level is worth across the selection, and ⚑ Hold key pins both cohorts to one rung
# of the key ladder so the rest of the badge is gear — released explicitly, and on leaving the axis.
assert "dA:q(dpsA), dB:q(dpsB), kAll:med(kAll)" in html and "const q=a=>{ if(!a.length) return NaN;" in html, "the census carries each cohort's pooled read and the selection's median key"
assert 'state.keyHeld?"↺ Release key":"⚑ Hold key"' in html and "state.keyHeld={klo:state.klo, khi:state.khi};" in html and "state.klo=state.khi=gc.kAll;" in html, "Hold key pins the ladder and remembers what to give back"
assert "  const held=state.keyHeld;\n  if(held){" in html and '(state.keyHeld?" (held)":"")' in html and "  gearPrevA=null;\n  if(held) buildControls();" in html, "a held key range is labelled in its chip, never outlives the axis, and the key slider is redrawn when the axis gives it back"
assert "function ilvlSpan(lo,hi)" in html and 'atHi?"≥ "+lo:atLo?"≤ "+hi:lo+"–"+hi' in html, "a floor is printed as a floor, not as a range against the payload's end"
print("client      : gear read: % per item level in the note; ⚑ Hold key pins both cohorts to one key level and says what it costs; floors print as ≥/≤")

print("client      : Gear compare axis: Off|Time|Skill|Gear XOR; B = period A over the B item-level cohort; median split / complement / swap; period note, chip, tooltip, table, frame; Archon park+restore; hidden without rows.ilvl")
print("client      : presets Everything kept / This reset / Last reset / 2 resets ago (one per kept reset); anchor-bucketed; no month presets, custom weeks, season sparkline or 'whole season' text")

# 2026-11-13: the page's DPS is the collector's damage / fight clock, the figure Warcraft Logs
# ranks (scripts/diag_rogue_dps.py: 175 of 175 players). The keystone clock carries 15 s per party
# death; the builder recomputed DPS on it until this date and must not start again.
_bsd = (ROOT / "scripts" / "build_site_data.py").read_text()
assert "def dps_clock_note(df: pd.DataFrame, name: str) -> None:" in _bsd and "    dps_clock_note(df, name)\n" in _bsd, "the builder states which clock DPS stands on"
assert "use_keystone_clock" not in _bsd and 'df.loc[ok, "dps"] =' not in _bsd, "nothing in the builder rewrites the dps column"
assert 'health("dps.clock=fight")' in _bsd and "dps.keystone_over_fight_median=" in _bsd, "and says so in build_health.txt, with how far apart the two clocks are"
assert '"dps_clock": "fight",' in _bsd, "the payload names its clock"
assert "DPS is per-player overall damage ÷ run duration" not in html, "no sentence on the page leaves the denominator unnamed"
print("builder     : DPS = damage / fight clock (the figure Warcraft Logs ranks); the keystone clock is printed beside it, never the denominator")

# 2026-11-13 (owner: "the DPS for assassination rogue shows as much higher than sub, for almost any key
# level, including archon mode ... investigate this and see if there is something to fix"): pooled
# across dungeons, a spec is ranked on the dungeons it is PLAYED in. Every parse is scaled by its
# dungeon's par before anything is pooled, through the ONE accessor every consumer reads; the logged
# figure, the factors, each spec's dungeon mix and where its parses sit on the key ladder are printed
# where the figure is; one tick restores the page as it was.
assert "const dpsAt=i=>R.dps[i]*projMul(i)*dnMul(i);" in html and "const dnMul=i=>(state.dnorm&&DNF)?DNF[i]:1;" in html, "ONE accessor carries the factor: no consumer can pool unadjusted values by accident"
assert "dnorm:true," in html and 'id="dnorm" checked' in html and "  refreshDnf();   // ⚖ factors follow the dungeons in view" in html and "  syncDnUI();   // after the Archon predicate above" in html, "on by default, a visible control, refreshed before anything reads dpsAt"
assert "function buildDnPar(){" in html and "buildDnPar();   //" in html and "if(R.rbucket[i]===OUTW) continue;          // never shown, so never part of a par" in html, "par is built once per payload from the rows the window keeps, whatever the filters say"
assert "const DN_MIN=30;" in html and "const DN_CI=0.04;" in html and "const {nd,nr,par,cnt,ok}=DNP;" in html and "for(const d of S) fac[(r*DN_K+k)*nd+d]=(s/S.length)/par[(r*DN_K+use)*nd+d];" in html, "factor = mean par of the dungeons in view / own dungeon's par; one dungeon in view = 1; a thin level borrows"
# a par counts only when its median is KNOWN (30+ parses and a distribution-free 95% bracket within 4%): thirty parses
# alone let a healer cell of 100 parses hand 5-9% of noise to every parse. A role with no such level stays as logged.
assert "ok[c]=(n>=DN_MIN&&m>0&&m-a[Math.max(0,Math.floor(n/2-h))]<=DN_CI*m" in html and "const full=k=>{for(const d of S) if(!ok[(r*DN_K+k)*nd+d]) return false; return true};" in html, "a cell sets a par only when its median is known to +-4%; a level is full only when every dungeon in view passes"
assert "any[r]=good.length?1:0;" in html and "const dnOn=()=>state.dnorm&&!!DNI&&DNI.on&&dnRoles().some(r=>DNI.any[r]);" in html, "a role with no measurable factors is left as logged, and the page says so instead of calling it adjusted"
assert "{const rv=R.dps[i]*dnMul(i); g.rsum+=rv; g.rdps.push(rv)}" in html and html.count("{const rv=R.dps[i]*dnMul(i); g.rsum+=rv;") == 2 and "...dnFields(g,state.pctl/100)});" in html and "...dnFields(g,ELITE_PCTL)});" in html, "both aggregations carry the mix and the logged figure; the recorded figure rides the same scale"
# the tooltip must stay on a 1080 screen: the mix is a full-width line (as a value cell it wrapped every label and
# doubled the box), the box is clamped on its measured height, and a tag under a Spec name never sizes its column
assert 'tip.style.top=Math.max(8,Math.min(y+14,innerHeight-tip.offsetHeight-8))+"px";' in html and '<tr><td class="tmix" colspan="' in html and "#tip td.tmix{" in html, "the tooltip is clamped on its measured height and the dungeon mix sits on a full-width line"
assert ".dmxtag.in{margin-left:0; display:inline-block; max-width:132px; overflow:hidden; text-overflow:ellipsis;" in html, "a long dungeon name in the tag cannot push a column off a 1920 screen, and the headline tag (63% in Ruby Life Pools, 127.05px) is not cut"
assert '+(DNI&&DNI.on?" ·&nbsp;"+(dnOn()?"⚖&nbsp;adjusted&nbsp;DPS":"DPS&nbsp;as&nbsp;logged"):"")+labStamp("pulse");' in html and '["dps","DPS @ p"+state.pctl+dsfx()]' in html, "Pulse says which DPS its figures, deltas and verdicts stand on, the label on one line"
assert "const dnFewPars=()=>!!DNI&&!DNI.on&&DNI.thin.length>0&&DNI.S.length+DNI.thin.length>1;" in html, "dungeons without a par are never reported as 'one dungeon in view'"
# the Archon replica is compared with archon.gg on LEVEL, and a percentile read in the average dungeon sits about 5% under the
# pooled one for 23 of 25 specs. So the replica reads its percentiles off each kept parse counted once in EVERY dungeon
# in view: an evenly played spec then reads what the pooled recipe gave, and only a lopsided mix moves.
assert "function dnSpread(out,i,v){" in html and "for(const d of DNI.S) out.push(v/f[b+d]);" in html, "the replica's pool: the adjusted parse at every dungeon's par"
assert "if(dnL){dnSpread(g.dps,i,dv); if(state.proj) dnSpread(g.rdps,i,rv)} else {g.dps.push(dv); g.rdps.push(rv)}}" in html, "aggregateElite reads percentiles off the spread pool; sums (averages) are per parse either way"
assert "const sdps=order.map(dpsAt);" in html, "the lens band prints its members' range (a range read off the pool held 29% of them)"
assert "if(state.elite&&dnOn()){dps=[]; for(const i of a) dnSpread(dps,i,dpsAt(i))} else dps=a.map(dpsAt);" in html, "in the replica a build's median is read off the same pool as the bar"
assert "const can=d=>{for(let c=d;c<ok.length;c+=nd) if(ok[c]) return true; return false};" in html and "const S=S0.filter(can), thin=S0.filter(d=>!can(d)), on=S.length>1;" in html and "if(!DNI.inS[R.dun[i]]){for(let j=0;j<DNI.S.length;j++) out.push(v); return}" in html, "a dungeon with no par at all is left out of the average and named; it never switches the adjustment off for the rest"
assert "for(const r of roles){            // every role in view: each row is scaled with its OWN role's factors" in html, "borrowed levels are listed for every role in view"
assert 'const dnLoggedLbl=()=>state.proj?"Projected, before ⚖":"As logged";' in html and 'h+=row("Recorded average"+dsfxA(r.a), fmtInt(r.a.ravg), "–");' in html, "with the tuning projection on, no row is called logged that is not, and the recorded rows carry the mark"
assert "+dnNote()+" in html and 'return dnFewPars()?"<b>⚖ DPS as logged here:</b> "+esc(dnOneTxt().replace(/^N/,"n"))+". ":"";' in html, "the period note says when several dungeons are in view and too few pars are known to adjust any of it"
assert "const someAdj=dnOn()&&(!FRAME_A||!FRAME_A.groups||!FRAME_A.groups.size||[...FRAME_A.groups.values()].some(g=>g.adj!==false));" in html and """+'">⚖</span>';""" in html and 'let s=esc(p.join(" · "))+dnFrag+labStamp(sec);' in html and 'p.push(adj?"⚖ adjusted DPS":"DPS as logged");' in html and "for(let i=0;i<N;i++) if(groupKey(i)===state.frameKey){adj=!!DNI.any[R.role[i]]; break}" in html and 'scopeChip(box,"DPS as logged","dnorm-chip")' in html, "every section caption, the frame and the strip say which DPS is on screen"
assert "function dnKeyRise(){" in html and ':["akey","Avg key",,dnAkeyTitle()],' in html, "what a key level is worth is read off the pars and sits on the Avg key header"
assert 'h+=row(dnLoggedLbl()+", average"' in html and "the same read before the dungeon adjustment" in html and "'+dnLoggedLbl()+(skill?" in html, "the logged figure stays beside the adjusted one in the tooltip and the Spec Frame"
assert 'case "dmix": return r.a.dshare;' in html and ".data th.kf,.data td.kf{padding-left:2.6rem}" in html and ':["akey","Avg key",,' in html, "the table carries each spec's dungeon mix and its place on the key ladder, and both sort"
assert """if(k==="floorK") return v>=0?'<span style="white-space:nowrap">≥ +'+v+" · "+Math.round(100*r.a.kshare)+"%</span>""" in html and 'h+=wide("Key floor +"+r.a.floorK+": keeps "+Math.round(100*r.a.kshare)+"% of the spec’s "+fmtInt(r.a.kpool)+" parses");' in html and "kshare:g.n/hist.get(k).n, kpool:hist.get(k).n," in html, "the replica's floor is whole key levels, so the share of a spec's parses it keeps is printed beside it"
assert "if(o.adj&&dmixHot(o)){" in html and 'const dmixHasSplit=a=>!!a&&a.din!=null&&a.dout!=null;' in html and "function dmixLine(a){" in html and """rows+='<tr><td class="fmix" colspan="2">Dungeon mix: '+dmixCell(g)""" in html and ".frows td.fmix{text-align:left;" in html, "a spec that rests on one dungeon shows the same read there and in the rest, on the same scale"
assert "const DN_FLAG=0.35;" in html and "const dnHotAt=()=>Math.min(0.8,Math.max(DN_FLAG,2.5/(DNI.S.length+DNI.thin.length)));" in html and "const dmixHot=a=>!!DNI&&DNI.on&&Math.round(100*a.dshare)>=Math.round(100*dnHotAt());" in html and "+(dmixHot(r.a)?dmixTag(r.a):'');" in html and 'dmixHot(r.a)?"<br>"+dmixTag(r.a,"in"):""' in html, "a spec played mostly in one dungeon is named on its bar and under its Spec"
assert '(a.dshare>=1?"all in ":Math.round(100*a.dshare)+"% in ")' in html, "the dungeon-mix tag reads the share and the dungeon"
assert "adj:dnOn()&&g.ix.length>0&&!!DNI.any[R.role[g.ix[0]]]};" in html and "if(o.adj&&g.ldps.length){" in html and 'const dsfxA=a=>a&&a.adj?' in html and html.count("dsfx()") == 1, "the ⚖ mark and the logged pair are decided per GROUP: a role with no factors (healers) is as logged and carries neither; only Pulse's header reads the view-level mark"
assert "built before 2026-11-13" not in html, "the footer makes no calendar claim the build stamp beside it can contradict"
print("client      : ⚖ dungeon-adjusted DPS through dpsAt; par per role x key x dungeon, counted only when known to +-4%, other levels borrow, a role with none stays as logged, one dungeon = as logged; note, chip, tooltip, frame; Avg key / Key floor / Dungeon mix columns; concentrated specs named; Archon replica reads its percentiles off each parse counted once in every dungeon")

# 2026-11-21 (owner: "the talent build for devourer fel scarred ... seems wider than other specs like rogue. fix
# this. also add a button to export talents for a selected talent build"). The panes are drawn from the union of
# talents a spec's players took, and a record carries the spec Warcraft Logs gives the player: 15 of 274,007
# records held another spec's talents, and one is enough to put that spec's whole tree and a third hero tree
# on screen (six specs). A node is drawn for a spec only if the GAME shows it to that spec.
_ft = (ROOT / "scripts" / "fetch_traits.py").read_text()
_ts = (ROOT / "scripts" / "talent_string.py").read_text()
assert "if own_sub is not None and st not in own_sub:" in _bsd and "elif (vis is not None and str(nid) in vis\n                  and sid not in vis[str(nid)]):" in _bsd and "foreign[sk] = n_foreign" in _bsd, "a hero tree the spec's own selector does not offer, and a talent the game does not show the spec, are left out of its panes and counted"
assert "and (g[3], g[0], g[1]) in seen_at):" in _bsd and "_granted_to" not in _bsd and 'if variant in ("per-spec", "classRef"):   # forced, for tests' in _bsd, "on a hero tree two specs share, the other spec's node is left out where this spec has its own; every node left out is counted, with no exception for one the game gives the spec without showing it (a log does not list those)"
assert 'health("talents.foreign_nodes="' in _bsd and 'health(f"talents.unjudged_specs=' in _bsd and '"judged": vis is not None, "sid": sid,' in _bsd, "build_health.txt says how many nodes were left out and how many specs could not be judged"
assert 'cx = sorted(nids - v["cls_nodes"]) if v["judged"] else []' in _bsd and 'v["cls_nodes"] = {n for n in cn if str(n) not in cvis\n                              or v["sid"] in cvis[str(n)]}' in _bsd, "a spec's class pane is every shared class node the game shows it; a cache without the game tables hides nothing"
assert "if(ok(cls)&&Array.isArray(t.cx)&&t.cx.length){" in html and "t.__cls={nodes:cls.nodes.filter(n=>!hide.has(+n.id))," in html and "edges:cls.edges.filter(e=>!hide.has(+e[0])&&!hide.has(+e[1]))};" in html, "the page leaves a spec's hidden class nodes and their edges out at the one place the class pane is read"
# the trees are read at the LIVE game build: asked without one, the tables' site answers with its newest build of
# any product, which on the day was the public test realm's
assert 'and not r.get("is_bgdl")]' in _ft and "and _ver(carried.get(\"build\")) > _ver(geo.get(\"build\"))" in _ft and "and plausible(carried, geo) is None):" in _ft, "a build staged for background download is not the live build; the copy carried between runs is used only when it is newer than the committed file"
assert 'LIVE_PRODUCT = "wow"' in _ft and 'return fn._get_csv(table, {**(params or {}), "build": build})' in _ft and "    if not build:\n        return None\n" in _ft and _ft.count("fn._get_csv(") == 1, "every geometry table is requested at the live build, through one getter; with no build nothing is fetched"
assert 'patched = live is not None and geo.get("build") != live' in _ft and "if args.refresh or not geo.get(\"trees\") or patched:" in _ft and "why = None if fresh is None else plausible(fresh, geo)" in _ft and "lost = playable(old) - playable(fresh)" in _ft, "a new live build re-reads the trees; a snapshot that lost its nodes or a spec's hero selector is refused"
# the export: the game's own import string, written by the builder from the logged tree, proven against 160
# strings the game exported (test_talent_string.py). The page only hands it over.
assert "VERSION = 2" in _ts and 'ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"' in _ts and "tree_hash: bytes = bytes(_HASH_BYTES)" in _ts, "format version 2, the game's alphabet, an all-zero tree hash"
assert "import talent_string  # noqa: E402" in _bsd and "imp_by[(sk, build)] = talent_string.encode(\n                        stree.spec_id, stree.order, picked)" in _bsd and "except (ValueError, KeyError, IndexError, TypeError) as e:" in _bsd and 'b["imp"] = imp' in _bsd and 'entry["game"] = str(geo["build"])' in _bsd, "the builder writes the string per listed build and names the game build it was written for"
assert 'health(f"builds.import_strings={n_imp}")' in _bsd and 'health(f"builds.import_strings_refused={sum(imp_no.values())}")' in _bsd and 'health("builds.import_strings_game_build="' in _bsd, "written, refused and the game build are in build_health.txt"
assert "function csImportOf(vocab,vb){" in html and 'return (typeof vb.imp==="string"&&vb.imp)?vb.imp:null;' in html and "imp:csImportOf(d.vocab,vb)," in html, "a build's string is the builder's, or there is none: the page never makes one up"
assert "+((r.imp&&(lit||!r.hash)&&(clip||r.hash))" in html and """?csExportBtn(x+1,r.imp,"Build "+(x+1)+(r.hero?" ("+r.hero+")":""),!r.hash):'')""" in html, "the export button sits on the lit build's chip (a build that is its own string keeps its copy button on every chip)"
assert """'">'+(own?"copy":"export")+'</button>';""" in html and "const CS_COPY_BASE=900;" in html and """?csExportBtn(CS_COPY_BASE,dx.baseImp,"the pinned base"):'')""" in html, "export on a written string, copy on a build that is its own string; the pinned base has its own"
assert 'navigator.clipboard.writeText(s).then(()=>{ if(b.isConnected){ b.textContent="copied"; back() } },fail);' in html and 'b.textContent="below"; back();' in html and "box.value=s; box.focus(); box.select();" in html and "if(!navigator.clipboard){ fail(); return }" in html, "it says copied only when the clipboard took the string; otherwise the string is shown, selected"
# the review of 2026-11-21 (seven findings on the page, six confirmed by a second agent):
assert "      if(e.target!==c) return;\n      if(e.key===\"Enter\"||e.key===\" \"){ e.preventDefault(); light() }" in html, "Enter/Space on a button inside a chip is the button's: export and base work from the keyboard"
assert 'const anchor=host.querySelector("#cs-bldchips")||b.closest("table")||b.parentElement;' in html and 'data-copy="\'+slot+\'" data-what="\'+escA(what)+\'" title="' in html, "the refused-copy box sits under the chip row or under the table, never in a table row, and names the build it holds"
assert '.cbtn[data-copy]{min-width:4.8em; text-align:center}' in html and ".bldchip.base .cbtn{border-color:#4a3b12; color:#241d0e; background:transparent}" in html, "the button keeps one width across export / copied / below, and is drawn for the gold base chip"
assert "    if(screenBuild===-1&&base){\n      const j=T.rows.findIndex(r=>r.s===base.s&&r.sel);\n      if(j>=0) screenBuild=j;\n    }" in html, "a pinned base that is back on the chip row is the lit chip, so it has its export"
print("talents     : a spec's panes hold what the game shows that spec (foreign nodes counted, not drawn); export = the game's own import string per listed build, written at the live game build")

# 2026-11-26 (owner: "there is a ton of text above the overview that is completely useless. examine the UI for all of
# these places you've placed informational text that no one cares about. this is my site, I already know how what
# works. clean it all up. only leave something if it is particularly relevant and important or because it is
# information I have asked you to display in the past."). 296 pieces of prose were decided on: 154 removed, 81 cut
# down to the number they carried, 61 kept. THE RULE FROM HERE ON: the page prints a sentence only when it qualifies
# a figure with a number (a count, a share, n=), or reports something abnormal right now. It does not explain how a
# statistic, a control, a mode or the collection works. The pins below hold one phrase from each removed block (not
# every removed sentence), and a length budget holds the static note elements; one that fails means a paragraph is back.
for _gone, _what in (
        ('id="coverage-note"', "the Coverage paragraph above the Overview"),
        ('id="retention-note"', "the Retention paragraph above the Overview"),
        ("Runs enter this site through", "the Coverage paragraph"),
        ("This dashboard holds the newest", "the Retention paragraph"),
        ("Dungeon-adjusted DPS:</b> each parse", "the ⚖ rule above the Overview"),
        ("Key level is not adjusted", "what a key level is worth, as a paragraph"),
        ('id="minchars-help"', "the trust-gate paragraph in the sidebar"),
        ("How many distinct players must have", "the trust-gate paragraph"),
        ("Untimed (over-timer) runs reach this site", "the timed-only paragraph in the sidebar"),
        ("Empty selections mean", "the sidebar's closing paragraph"),
        ("click any bar for its Spec Frame", "the Overview head's instruction"),
        ("click a column to sort", "sort instructions in section heads"),
        ("DPS is per-player overall damage", "the footer's methodology"),
        ('id="foot-src"', "the footer's source paragraph"),
        ("90 the ceiling view sites like Archon publish", "the chart footnote that explains the lens"),
        ("Timed runs only.", "the period note restating the timed switch"),
        ("controls are bypassed while active", "the Archon recipe in the period note and its card"),
        ("grey ghost", "the solid/ghost legends in the sidebar, the period note and the captions"),
        ('+" (ghost)"', "the last solid/ghost legend in the Spec Frame scope"),
        ("median = the middle DPS", "the Talents footnote that defines a median"),
        ("Rank view: each point is", "the Trajectory rank caption"),
        ("Share view: each point is", "the Trajectory share caption"),
        ("Retention is measured inside the leaderboard", "the Trajectory retention caption"),
        ("one point per key level", "the Trajectory key-axis caption"),
        ("key range released", "a notice confirming Release key"),
        ("Gear compare off", "a notice confirming Compare: Off"),
        ("Lean = the share of this spec", "the Gear tab's Lean footnote"),
        ("dungeon adjustment is for DPS only", "the Top Comps caption on what ⚖ covers"),
        ("Deaths are whole numbers, so percentile reads step", "the deaths footnote on percentiles"),
        ("so the badge is not a clean gear read", "the gear overlap paragraph"),
        ("(solid)", "a solid/ghost legend, in any spelling"),
        ("Brighter bar = higher", "chart footnotes that explain the bar's shade"),
        ("Solid bar: period A", "compare legends under the chart"),
        ("Strength scores each run against", "the Top Comps method caption"),
        ("Sorted by DPS at the current lens by default", "the Pulse method caption"),
        ("Dash patterns distinguish specs", "the Trajectory legend sentence"),
        ("picked talents in full color", "the Talents tab's how-to-read footnote"),
        ("the game's import strings are not present in combat logs", "the Talents tab's provenance footnote"),
        ("click a tile to unfold", "the Gear tab's instruction"),
        ("Lens set to p", "a notice confirming a click on a lens chip"),
        ("Archon replica on — filters rewritten", "a notice confirming the Archon switch"),
        ("built from Warcraft Logs fight rankings", "the long page subtitle")):
    assert _gone not in html, "this explanatory text was removed on the owner's word and must not return: " + _what
assert '<footer>Data from Warcraft Logs · <span id="built"></span> · <a id="rawlink" href="data.json">data.json</a></footer>' in html and '$("built").textContent="built "+d.built;' in html, "the footer is one line: the source, the build time, the payload"
assert 'if(gz.ok){ PAYLOAD_FILE=file+".gz"; return new Response(' in html and 'if(a&&PAYLOAD_FILE){ a.href=PAYLOAD_FILE; a.textContent=PAYLOAD_FILE; }' in html, "the payload link names the file that was loaded: the builder ships it plain under 8 MB and gzipped above, and the link used to be dead in the first days of a reset"
assert 'sub:"Midnight Season 2",' in html and '<div class="hero-sub" id="hero-sub">Midnight Season 2</div>' in html and '$("hero-sub").textContent=srcTitle(cfg,d);' in html and 'return rec.sub||(payload&&typeof payload.season==="string"&&payload.season)||rec.label;' in html, "the page is titled with the season and nothing else: live's own, and on another source the season label its payload carries (2026-12-21)"
assert ".hint:empty,.caption:empty,.kpi-note:empty,.cs-foot:empty{display:none}" in html, "a note element with nothing to say takes no room"
# what still speaks: numbers beside the figures they qualify, and abnormal states
assert "function retentionWarnHTML(){" in html and '+" "+retentionWarnHTML()).replace(/ {2,}/g," ").trim();' in html and "⚠ Stale: the newest run held is older than " in html, "stale data and a late newest run are still said, in the period note, only when they happen"
assert "⚠ Sampled payload: " in html and "⚠ Collection was down " in html, "a sampled payload and a collection outage inside the window are still said"
assert 'p.push(sec==="trajectory"?"all resets":describePeriod(state.weeksA));' in html and '$("overview-sub").innerHTML=scopeLine("overview");' in html and '$("trend-sub").innerHTML=scopeLine("trajectory");' in html, "section heads keep the state they reflect (lens, period, keys, timed, ⚖) and nothing after it; Trajectory reads all resets"
assert '?["floorK","Key floor","kf"]' in html and '["dmix","Dungeon mix","txt"]);' in html, "the Data Table keeps its Dungeon mix and Key floor columns"
assert "let __noticeHold=false;" in html and 'function setNotice(t){ const n=$("notice"); if(n) n.textContent=t; __noticeHold=!!t; }' in html and 'for(const ev of ["pointerdown","keydown","click","input","change"]) window.addEventListener(ev,()=>{ __noticeHold=false; },true);' in html and '  if(!__noticeHold){ const n=$("notice"); if(n&&n.textContent) n.textContent=""; }' in html, "a notice lives until the reader's next action: render clears it unless it is held, and the next press, key, click or input releases the hold before its own handler runs"
assert "__renderGen" not in html and not _re.search(r"""setNotice\(\s*(""|\'\')\s*\)""", html) and not _re.search(r"setTimeout\([^)]*__noticeHold", html), "no handler clears the slot by hand and no timer releases it: the render counter of 2026-11-26 kept a notice through the action that undid it (Hold key, then Release key), and the zero timer that replaced it lost to a second click queued behind a slow handler and let a resize wipe a notice nobody had acted on"
assert 'function syncTimedHint(){ const el=$("timed-hint"); if(el) el.innerHTML=state.timedOnly?"":TIMED_HINT; }' in html, "the key levels with no untimed run are named only while All completed is selected, which is what they qualify"
print("text        : the page explains nothing; it prints a sentence only beside a number it qualifies or for something abnormal")

# 2026-11-26, the independent review of the cleanup (four reviewers, each finding put to a skeptic). What it found
# in the page and what now holds it:
import re as _re
from html.parser import HTMLParser as _HTMLParser
# THE STATIC PAGE HOLDS LABELS: every text node of the markup the page ships (everything before the script) is at
# most 60 characters and every title attribute at most 120. Before the cleanup nine text nodes were longer (the
# longest 473) and two titles. The first form of this check read three note classes only and missed a paragraph in
# a class-less <p>, in the footer, in a nested div and in a title.
class _Static(_HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.texts, self.titles = [], []
    def handle_starttag(self, tag, attrs):
        t = dict(attrs).get("title")
        if t: self.titles.append(t)
    def handle_data(self, data):
        t = _re.sub(r"\s+", " ", data).strip()
        if t: self.texts.append(t)
# (the script meant is the body's: since 2026-12-21 the head holds one line of script of its own, see "sources" below)
_sp = _Static(); _sp.feed(html[html.index("<body"):html.index("<script", html.index("<body"))])
assert len(_sp.texts) > 80 and max(map(len, _sp.texts)) <= 60, "static text is a label, never a paragraph: " + repr(max(_sp.texts, key=len))
assert _sp.titles and max(map(len, _sp.titles)) <= 120, "a static hover title stays short: " + repr(max(_sp.titles, key=len))
# EVERYTHING THAT WAS REMOVED STAYS REMOVED: the fixture lists each prose fragment that sat in a string or a text node
# before the cleanup and is nowhere in the page now. The 43 hand-written pins above name the blocks; this holds the rest.
_removed = json.loads((ROOT / "scripts" / "fixtures" / "removed_prose.json").read_text(encoding="utf-8"))["phrases"]
assert len(_removed) > 300, "the removed-prose fixture is truncated"
_flat = _re.sub(r"\s+", " ", html)   # line breaks collapsed: a paragraph may be wrapped in the source
_back = [_p for _p in _removed if _p in _flat]
assert not _back, "text the owner had removed is back on the page (or quoted in a comment of it): " + repr(_back[:3])
# the gear compare's per-item-level figure is read at the lens, so it carries the lens's own label: the cut typed
# "median DPS" over a figure that was the p85 read at p85 (11.5% printed under "median" where the median gap was 13.7%, on the build of 08:37 UTC)
assert '? " A "+dpsLabel().replace(/^M/,"m")+" "+(gc.dA>=gc.dB?"+":"")' in html and '" A median DPS "' not in html, "the gear note names the statistic it prints: the lens's own label"
# one reset boundary per run, as the builder cuts: a row filed under no region took the default boundary and was
# hidden past a window its four group mates were inside (1 row on the 2026-11-26 payload)
assert 'const unkRi=D.regions.indexOf("Unknown"), runReg=new Int16Array(runCount).fill(-1);' in html and "const rr=runReg[R.run[i]], rg=rr>=0?rr:R.reg[i];" in html and "b0=boundsH[rg];" in html and "const b0=boundsD[rg];" in html and "boundsH[R.reg[i]]" not in html, "a row is bucketed by its run's region, the rule build_site_data.py _run_regions cuts on"
assert "' parse'+(outWindowRows===1?'':'s')+' past the kept resets, not shown.</b>'" in html and "if(outWindowRows>0) h+=" in html and 'console.warn("parses past' not in html, "parses the payload carries past the window are counted on the page while there are any, not in the console"
assert 'h+=\'<div class="foot">\'+esc((D.specstats.keyMin?"timed +"+D.specstats.keyMin+" and higher · ":"")+"n="+fmtInt(S.n))+\'</div>\';' in html, "the Spec Frame's fixed stats print their key floor and their n, not the builder's method paragraph"
assert 'note.textContent="";\n    sub.textContent="not available in the Archon replica";' in html, "Pulse under Archon says so in its head, not as a lone dash over a one-line body"
assert 'if(k==="a_runs"||k==="a_n"||k==="chars") return fmtInt(v);' in html, "Runs takes the thousands separator Parses and Characters have"
assert 'id="comps-caption"' not in html and "function dnNote(){" in html, "what the removed text left behind is gone: an element only ever written empty, parameters nothing read"
# what still speaks, pinned as it now reads (the review deleted each of these from a copy and the suite stayed green)
for _kept, _what in (
        ('+(rows.length>COMPS_MAX?" · top "+COMPS_MAX+" shown":""))', "Top Comps says when it lists the top N only"),
        ('" distinct field it, top "+sorted.length+" shown"', "Top Comps, With a spec: how many comps field it and how many are listed"),
        ('  if(!(ofN>shown)) return "";\n  const rest=ofN-shown;\n  return "Showing "+shown+" of "+ofN+" groups"+(none>0', "Trajectory says when it draws fewer groups than qualify"),
        ('if(ranked.length>CHART_MAX) cap+=" Showing "+CHART_CUT+" of "+ranked.length+" groups.";', "the Overview chart says when it draws fewer groups than qualify"),
        ('$("showncount").textContent=fmtInt(rows.length)+" of "+fmtInt(A.groups.size)+" shown";', "the strip counts the groups shown of those in view"),
        ('setNotice("Gear compare: key held at +"+gc.kAll', "Hold key prints what the hold costs in parses"),
        ('+" · A "+fmtInt(beforeA)+" → "+fmtInt(afterA)+" parses · B "+fmtInt(beforeB)+" → "+fmtInt(afterB)+".");', "Hold key prints both cohorts before and after"),
        ('"⚖ on — nothing in view can be adjusted."', "ticking ⚖ with nothing to adjust says so"),
        ('return \'<div class="cs-foot">No export string for \'+esc(lab)+\'</div>\';', "a build with no export string says so"),
        ('+(on&&w.unk?" · "+fmtInt(w.unk)+" no ilvl":"");', "the item-level hint counts parses with no item level"),
        ('+(gc.unk?" "+fmtInt(gc.unk)+" parses have no item level.":"")', "the gear note counts parses with no item level"),
        ('+\'</b> hidden (under \'+ELITE_MIN+\' qualifying parses)\';', "the Archon card counts the specs the replica hides"),
        ('return "B: "+ilvlBText()+(B?" · "+fmtInt(B.parses)+" parses":"")+"."', "the gear note prints the B cohort and its parse count"),
        ('if(game&&b.textContent==="export") b.title+=" · game build "+game;', "the export button names the game build its string is written for"),
        ('<span id="frame-dead" class="fs" hidden>Character screen unavailable — builds data missing</span>', "a missing builds sidecar is said where the button was")):
    assert _kept in html, "this count or abnormal-state text is still owed to the reader: " + _what
print("review      : gear note carries the lens label; notices clear on the next action; rows bucket with their run; kept counts pinned as they read")

# the skeptics' round on the fixes above (three readers told to break them)
assert not _re.search(r"specstats\W{1,6}cohort", html), "the builder's method paragraph under the Spec Frame's fixed stats stays off the page, however it is reached"
assert "keyHeld:state.keyHeld," in html and 'state.keyHeld=("keyHeld" in st)?st.keyHeld:null;' in html, "a held key range travels with the Archon snapshot: the Archon route skips gearOff(), and a hold it left behind made a later Gear, Off hand back the wrong key range"
assert "runReg[r]=best;" in html and "const ri=R.reg[i]; if(ri===unkRi) continue;" in html and "if(w>=KEEP_BUCKETS){R.rbucket[i]=OUTW; outWindowRows++; continue}" in html and "R.rreg[i]=rg;" in html, "the run's region is assigned, a row with no region casts no vote, rows past the window are counted (test_reset_buckets.py runs the function against the builder)"
assert "const c=cutMs[D.regions[R.rreg?R.rreg[i]:R.reg[i]]];" in html and "const ri=R.rreg[i];" in html, "the sidecar note and the reset-hole notice judge a row by the region it was bucketed by: the row the fix un-hid was at once reported as 'older than ... and carry none' though it carried everything"
assert "if(R.day[i]<dayLo||R.rbucket[i]===OUTW) return false;" in html and "if(R.day[i]<dayLo||R.key[i]<fk||R.rbucket[i]===OUTW) continue;" in html, "rows past the window are in no view: the Archon replica read them through its own 14-day window while the note said 'not shown'"
assert "function settleB(){" in html and "function nextToA(){" in html and "if(on&&!settleB()){" in html and "c.onclick=()=>periodChipClick(prefix, sel, target);" in html and "if(state.compare&&!settleB()){" not in html and 'if(state.compare&&samePeriod(state.weeksA,next)){ setNotice("That would make B the period A shows."); return; }' in html and "state.weeksA=new Set(av); state.weeksB=new Set(bv); state.bPicked=true;" in html and "state.weeksB.clear(); state.bPicked=false;" in html and "Compare needs a reset in A or B" not in html and "Compare off —" not in html and "    if(state.compare) settleB();\n" in html and "  const same=()=>samePeriod(state.weeksA,state.weeksB);\n" in html and 'setNotice("Compare needs two resets — only one reset has data inside the window right now.");' in html and "Compare needs one reset in A" not in html, "Compare: Time never shows a period against itself: one rule, settleB(), for the switch and for the period chips; a B chip that would make B A's period is refused; an A chip re-settles B and never switches Compare off; the one refusal left (one reset of data) says so. scripts/test_retention_warn.py runs it over every sequence of up to four clicks"
# two periods are the same period when they read the same rows: while no row lacks a start time, every reset by its
# chips IS everything kept (2026-12-21: Compare took the one against the other and every change read +0.0%)
assert "function samePeriod(a,b){ return setsEqual(periodReads(a),periodReads(b)); }" in html and "  if(undatedRows) all.add(999);\n" in html and "    if(w===999) undatedRows++;\n" in html, "periods are compared by the rows they read, the undated rows counted"
# the Archon replica reads its own 14 days: period A's chips are out of play there, dimmed and unclickable as the Compare segment is
assert '  $("presetA").classList.toggle("dis",state.elite);' in html and "#cmpseg.dis,#presetA.dis{opacity:.45; pointer-events:none}" in html, "in the Archon replica period A's chips are out of play"
# a period is any set of the kept resets: a reset chip adds its reset or takes it out, as every chip of the sidebar does,
# and is lit while its reset is in the period; "Everything kept" is the empty period (owner, 2026-12-21: "why can't I
# select multiple resets? this is a bug, fix it"). test_retention_warn.py runs the chips and the period's name
assert "  const next=periodToggled(sel,target);\n" in html and "function periodToggled(sel,target){\n  if(!target.size) return new Set();\n" in html and "const lit=noFilter?!sel.size:[...target].every(w=>sel.has(w));" in html and "setsEqual(sel,target)?\" on\"" not in html and 'names.join(" + ")' in html, "a reset chip adds its reset to the period or takes it out, and is lit while its reset is in it; a period of several resets is named by its chips"
print("skeptics    : notice hold released by input; key hold parked with Archon; one region per run everywhere; removed prose held by fixture (%d phrases)" % len(_removed))

# 2026-11-28, three weeks of data. While the journals are younger than the window (they had been pruned to 16 days
# and grow a day a day), the oldest reset is part-filled for the regions whose cut is earlier than the oldest row
# held. The page says so, with the hours, only while the selection reads that reset and never under Archon.
assert "function retentionShort(r,only){" in html and "if(only&&!only.has(reg)) continue;" in html and "if(!r||!r.held_from||!r.cut) return null;" in html and "r.oldest_seen" not in html and "const h=(t0-Date.parse(r.cut[reg]))/36e5;" in html and "if(h>=1&&h<168) parts.push(reg+\" \"+Math.min(167,Math.round(h))+\" h\");" in html, "a region is short by the hours between its cut and the instant the journals begin (retention.held_from, never the oldest row: the first three-reset build held a row a week older than its data); a week or more is not a part-filled reset, so the hours printed stop at 167; a region the Region filter leaves out is not named. scripts/test_retention_warn.py runs the function and requires the sentence"
assert "const old=KEEP_BUCKETS-1, reads=w=>!w.size||w.has(old);" in html and "const sh=(!state.elite&&weekCounts.has(old)&&(reads(state.weeksA)||(state.compare&&reads(state.weeksB))))?retentionShort(r,state.reg.size?state.reg:null):null;" in html and "⚠ Oldest reset held from '+sh.from+': short by '+sh.parts.join(\" · \")+'.</b>'" in html, "the part-filled oldest reset is said while period A or B reads it, with the hours short per region"
# The trust gate is a share of the players in view, measured against a reference pool. That pool was "every kept
# row", which was two resets until the policy changed; left alone it would have grown by two thirds and the same
# slider value would have asked this reset's view for 47 characters where it asked for 77 (11 groups on the default
# Overview instead of 7, with not one row changed). The reference stays the newest two resets.
assert "const TRUST_REF_RESETS=2;" in html and "{ const w=R.rbucket[i]; if(w>=TRUST_REF_RESETS&&w<999) continue; }" in html, "how much history is kept does not move the trust gate: its reference is the newest two resets"
print("retention   : %d resets kept, each with its own period chip; a part-filled oldest reset is said with its hours" % _ret.RETENTION_RESETS)

# 2026-12-05 (owner: "please get the folio information and display it where appropriate"): the Omnium Folio is a
# fourth tab of the Character screen, read from its own lazy sidecar. No sidecar, no tab. Every share prints
# with its n at any n (#27). The residual holds a node's row only when no named rune was seen in the window, or
# when the node says its residual is a choice of its own and it leads. Names come from the sidecar, never from the page.
_fo = html[html.index("function csFolioHTML"):html.index("/* crafted & embellishments", html.index("function csFolioHTML"))]
_fm = html[html.index("function csFolioModel"):html.index("function csFolioHTML")]
assert "let FOLIOC=null, folioCP=null, folioGone=false;" in html and 'fetch(srcFile(SRC,"folio.json.gz"),{cache:"no-cache",signal:sig})' in html and "AbortSignal.timeout(30000)" in html and "function decodeFolioSidecar(j){" in html, "the Folio sidecar is its own lazy document, read from its source's folder (2026-12-21), and a request that never answers ends"
_fd = html[html.index("function decodeFolioSidecar"):html.index("/* ---- talent-tree document", html.index("function decodeFolioSidecar"))]
assert "if(j.n!==N){" in _fd and 'if(typeof j.built==="string"&&D&&typeof D.built==="string"&&j.built!==D.built){' in _fd and 'console.warn("folio sidecar ignored: n="' in _fd and "j.v!==1" in _fd and "if(fl.length<N) return null;" in _fd and "if(bb.length<2*N) return null;" in _fd and "if(col.length<N) return null;" in _fd, "the Folio decoder refuses a document that is not row-aligned, whole, of its version and of the payload's own build"
assert "if(dec) FOLIOC=dec; else folioGone=true;\n    if(state.screen) renderScreen();" in html and "loadFolioSidecar();" in html[html.index("function enterScreen("):html.index("function exitScreen(")], "kicked on screen entry; an absent document is remembered; the answer, either way, redraws the screen"
assert '+(FOLIOC?t("folio","Folio",d.folIdx.length):"")' in html and "(gear|ench|tal|folio)(~lean)?$/" in html, "the tab exists only with the sidecar; the hash knows it"
assert html.index('if(screenTab==="folio"&&folioGone) screenTab="gear";') < html.index("h+=csSubnavHTML(d);") and 'try{ h+=FOLIOC?csFolioHTML(ctx,d):""; }' in html, "a restored Folio tab with no sidecar falls back to Gear before the tab row is drawn; a pane that throws costs the pane"
_rs = html[html.index("function renderScreen("):html.index("function wireScreen(")]
assert (_rs.index('waiting=screenTab==="folio"&&!FOLIOC;') < _rs.index('if(waiting) screenTab="gear";') < _rs.index("h+=csSubnavHTML(d);")
        < _rs.index('if(waiting) screenTab="folio";') < _rs.rindex("wireScreen(host,ctx,d);")), "while the sidecar is on its way a restored Folio tab draws Gear with its tab lit, and the place is kept in the URL"
assert "let screenFolioOpen=new Set();" in html and html.index("screenFolioOpen=new Set();", html.index("function resetScreenPerSpec(")) < html.index("function setScreenSpec("), "open Folio rows are a per-spec reading"
assert 'data-sid="cs:folio"' in _fo and 'sortState("cs:folio","node",cols,1)' in _fo, "the Folio table sorts under its own registry id, tree order by default"
assert """'<a class="whico" href="'+whURL(WH_ENV,"spell",r.s)""" in html and "esc(r.n)" in html[html.index("function folioRuneHTML"):html.index("function csFolioModel")], "the icon is the one wowhead surface; the name is plain text"
_fh = html[html.index("function csFolioHead"):html.index("function csFolioHTML")]
assert '" Folio-known of "+fmtInt(wN)+" in window"' in _fh and '"% of damage, median"' in _fh and '(b.length!==known?" (n="+fmtInt(b.length)+")":"")' in _fh and "n=0 Folio known of '" in _fo, "known of in-window, the damage median with its n when smaller, and the empty window, all with their numbers"
assert "const fs=FOLIOC?csFolioSlice(win,FOLIOC.fl,FOLIOC.bp):{idx:[],bps:[]};" in html and "folIdx:fs.idx, folBp:fs.bps" in html and "csFolioModel(FOLIOC.nodes,d.folIdx)" in _fo and "csFolioHead(total,wN,d.folBp,!healer)" in _fo and 'const healer=D.roles[R.role[d.win[0]]]==="Healer";' in _fo, "the pane is fed by the pure slice, model and head that test_folio_sidecar.py runs; no damage clause for a healer"
assert "CS_THIN" not in _fo and "CS_THIN" not in _fm and "title=" not in _fo, "no minimum-n floor and no hover prose on the Folio pane"
assert "let wv=1;" in _fm and "if(cnt[wv]===0||(nd.rl&&cnt[0]>cnt[wv])) wv=0;" in _fm and "if(wv&&cnt[0]) alts.push(cat(0));" in _fm, "the residual holds the row only with no named rune seen, or where the node says it is a choice and it leads; otherwise it is listed last"
assert "    if(open) for(const a of r.alts)\n      rows+='<tr class=\"ealt\"><td></td><td class=\"txt\">'+cell(a.r,r.rest)" in _fo, "an open row's alternatives are emitted directly under it, so a sort cannot part them"
assert """'<tr'+(r.alts.length?' class="erow" data-fn="'+escA(r.k)+'"':'')+'><td class="txt gsl">'""" in _fo, "a row with nothing behind it is not a row to click"
assert '.cs-ench tr.erow[data-es]' in html and '.cs-folio tr.erow[data-fn]' in html and html.count('if(e.target.closest("a")) return;') >= 2, "each table's expander by its own attribute; the wowhead icon stays a link"
for _nm in ("Unleashed Fire", "Void-Touched Orbs", "Self-Mending", "Void-Tainted Shell", "Lynxlike Reflexes", "Critical Power", "Burning Haste",
            "Masterful Cunning", "Versatile Warrior", "Critical Mass", "Echoes", "Overload", "Residual Energy", "Empowerment", "Lingering", "Rune of"):
    assert _nm not in html, "rune names come from the sidecar, never from the page: " + _nm
assert 'fdoc = folio_sidecar(df, gj.folio, name, built=payload.get("built"))' in _b and '**({"built": built} if built else {})' in _b and 'out = d / "folio.json.gz"' in _b and "folio sidecar FAILED and is not shipped" in _b and '"window": _retention_header(df, SIDECAR_WINDOW_RESETS)' in _b, "the builder writes or unlinks the Folio sidecar with the payload, and a failure in it never costs the build"
assert "folio.json.gz" in (ROOT / ".github" / "workflows" / "deploy-site.yml").read_text() and "site/folio.json.gz" in (ROOT / ".gitignore").read_text() and "docs/folio.json.gz" in (ROOT / ".gitignore").read_text(), "a UI-only deploy carries the live Folio sidecar over; it is never committed"
print("folio       : a fourth Character-screen tab from its own sidecar of the same build; shares with n at any n; a row is never headed by a rune nobody runs; names from the sidecar")

# 2026-12-06 (owner: "for the items like weapons, break out 334 vs 341 vs 344 versions into separate
# weapons/trinkets/armor etc. cluster 344s with other 344s, 341s with 341s, etc."): in Share mode a tile and a
# fold-out row are an item AT ONE LEVEL. Which items are listed, the ten-item cap, "more listed" and "other / none"
# stay decided on items, so nothing listed before the split is lost to it. The By-pair reading stays on items.
# 2026-12-13 (owner, asked "Should Upgrade lean also split by level?": "yes"): the lean reading reads the same variants,
# and its figure is COUNTED from the levels: the share of a slot's wearers in the window above the slot's baseline.
# test_gear_levels.py runs the pure pieces under node; these hold the wiring.
_gp = html[html.index("function csGearPaneHTML("):html.index("function ", html.index("return csSecOpen(\"geargrid\",\"Gear overview\",esc(scope),toggle)"))]
assert "const split=!!BUILDSC.il;" in _gp and _gp.index("const split=!!BUILDSC.il;") < _gp.index('const lean=gearMode==="lean";') and "!lean&&!!BUILDSC.il" not in html, "both readings read variants, and only when the sidecar ships levels: the split is decided before the mode is"
assert "const top=new Set(csSlotEntries(ic,Vs).slice(0,10).map(x=>x.v));" in _gp and "w=csVarWinner(csVarCounts(d.gearIdx,i=>bldItV(si,i),i=>bldIlV(si,i)),Vs,bldLvOf,top.size?top:null);" in _gp and "const winN=split?w.n:p.winN;" in _gp and "+((split&&e)?lvTag(w.lv):'')" in _gp, "a slot's tile is the most-worn variant among the items its fold-out lists, with that variant's count and its level"
assert "const top=new Set(poolOf(p).ent.slice(0,10).map(x=>x.k));" in _gp and "const l=vpoolOf(p).all.filter(x=>top.has(x.ik));" in _gp and "return VRANK[p]=csPoolTwo(l.length?l:vpoolOf(p).ent);" in _gp and "R=split?vrankOf(p):csPoolTwo(M.ent), x=R[rank-1]||null" in _gp and "+(split?lvTag(x.lv):'')" in _gp and "for(const ks of M.rowKeys) if(ks.indexOf(k1)>=0&&ks.indexOf(k2)>=0) c12++;" in _gp, "the pooled tiles are the most-worn variant among the items the pooled fold-out lists and the most-worn variant of another item, in both readings through the one election; 'with #1' is counted off the rows that wear both"
assert "if(rank===2&&e&&R[0]){" in _gp and "R[0].ik===x.ik" not in html and "const b=list.find(x=>x!==a&&(x.e?x.e.id:null)!==id);" in html and '(split?", each at the level shown (n="+fmtInt(c12)+")"' in _gp and """:" together (n="+fmtInt(c12)+") — open the tile and pick By pair for every combination"))""" in _gp, "the second pooled tile is never the first tile's item (owner, 2026-12-13), so 'with #1' is always printed beside it; by level the hover does not send the reader to By pair, which counts items"
assert "const lvLean=split&&csLeanBase(d.vocab.ibase,slots.map((_,si)=>si))!=null;" in _gp and "const leanFeat=split?lvLean:csLeanAvail(d,ctx);" in _gp and "const LR=leanFeat?(lvLean?csLeanRowsLv(d,ALL):csLeanRows(d,ALL,per,poolOf)):null;" in _gp and "const leanOK=!!LR&&(LR.lv?LR.rows.some(r=>r.lean!=null)\n    :LR.rows.filter(r=>r.lean!=null).length>=CS_LEAN_MIN_CELLS);" in _gp, "with levels the lean is counted from them and needs a baseline and nothing else (no cell floor, no floor on the cells); without levels it is the item reading with its floors, as it was"
assert "const pairOf=p=>PAIRS[p]||(PAIRS[p]=csPairModel(poolOf(p)));" in _gp, "the By-pair reading stays on items"
assert 'TOP.set("s"+si,e);' in _gp and "if(rank===1) TOP.set(p,e);" in _gp and "if(LR&&LR.lv) for(const r of LR.rows) r.e=TOP.has(r.fid)?TOP.get(r.fid):null;" in _gp and _gp.index("if(LR&&LR.lv) for(const r of LR.rows)") > _gp.index("const L=draw(CL), Rr=draw(CR), B=draw(CB);"), "the ranking's top piece is the piece the cell's first tile shows"
assert "const scope=(lean&&!LR.lv)" in _gp, "counted from levels the head states no coverage"
_lr = html[html.index("function csLeanRowsLv("):html.index("function csGearPaneHTML(")]
assert "const sis=c.p?[c.sa,c.sb]:[c.si], base=csLeanBase(ib,sis);" in _lr and "const k=csLeanCount(d.gearIdx,sis,lvAt,base);" in _lr and "const lvAt=(si,i)=>bldLvOf(bldIlV(si,i));" in _lr and "return {rows, cov:1, lv:true};" in _lr, "a cell's lean is counted over the window's gear-known rows from the level columns, a pooled pair as one cell against one baseline"
assert 'if(!LR.lv) cols.push(["cov","Cov"]);' in _lr and ':k==="n"?(LR.lv?(r.base?r.A:null):r.W)' in _lr and "+(LR.lv?'<td>n='+(r.base?fmtInt(r.A)+' of ':'')+fmtInt(r.W)+'</td>'" in _lr and '["lean","Lean %","",LR.lv?"":CS_LEAN_TITLE],["n","n"]];' in _lr and 'const csLeanBaseTitle=b=>"measured against item level "+b;' in html and "(r.lean==null?\"–\":r.lean.toFixed(0)+\"%\")+'</td>'" in _lr and "+((LR.lv&&r.base)?' title=\"'+escA('n='+fmtInt(r.A)+' of '+fmtInt(r.W)+', '+csLeanBaseTitle(r.base))+'\"':'')" in _lr, "the ranking by level prints the players above the baseline of the slot's wearers, and no coverage column; a row without a baseline prints no count against it and parks last; the baseline hover is its number (the build-wide sentence belongs to the item reading: the count is of the view)"
assert "LT.set(r.fid, r.lean==null?null:(mx>0?r.lean/mx:0));" in _gp and 'const lc=!lean?"":(t==null?" leanx":" lean");' in _gp, "a tile's tint is its lean against the highest lean in view; a cell with no figure takes the dashed rule and no wash"
assert "  border-left:2px solid rgba(217,168,63,calc(.18 + .52*var(--t)))}" in html and ".gtile.leanx{border-left:2px dashed var(--line2)}" in html and html.count("border-left:2px") == 2 and ".gtile.lean,.gtile.leanx{padding-left:calc(.32rem - 1px)}" in html and ".dcol.r .gtile.lean,.dcol.r .gtile.leanx{padding-left:calc(.6rem - 1px)}" in html and "padding:.26rem .6rem .3rem .32rem;" in html and "padding:.2rem .34rem .26rem .6rem}" in html, "the lean tile's second border pixel comes off its padding: nothing in a tile moves between the two readings (the 2 px border and the 1 px it takes back are a pair; check_gear_page.js measures it)"
assert 'if(gearMode==="lean"&&!byLevel)' in html, "the two fixed per-item columns belong to the item table: a row that is one item at one level has no rate"
assert "csFoldHTML(d,screenFold,POOLS[screenFold],PAIRS[screenFold],split,VPOOLS[screenFold])" in _gp, "the open fold-out gets the same split the tiles have"
_sf = html[html.index("function csSlotFoldHTML("):html.index("/* ---- upgrade lean, the ranking's row model")]
assert "const top=new Set(entries.slice(0,10).map(x=>x.v));" in _sf and "if(k<=0||!top.has(k>>8)) continue;" in _sf and "const entries=csSlotEntries(cnt,V);" in _sf and "const tail=entries.slice(10);" in _sf and "for(const [v,c] of cnt){ if(v===0||c<CS_ENTRY_MIN||!V[v-1]) continue; out.push({v,c}) }" in html, "slot fold: the floor, the ten-item cap and the residual rows are decided on items; the rows are those items' variants"
assert "lvG={tot, n:total, base:csLeanBase(d.vocab.ibase,[si])};" in _sf and "if(l<=0&&bldItV(si,i)<=0) continue;" in _sf and "csFoldTable(list,pinned,csIbaseTxt(d,[si]),lvG)" in _sf, "slot fold: a level's head row counts every piece at that level in the slot, listed or not"
_pf = html[html.index("function csPoolFoldHTML("):html.index("function csSlotFoldHTML(")]
assert "? MV.all.filter(x=>L.has(x.ik)).map(x=>({e:x.e, lv:x.lv, nm:itemNameHTML(x.e)," in _pf and "const shown=M.ent.slice(0,10);" in _pf and "csFoldTable(list,pinned,csIbaseTxt(d,sis),\n      MV?{tot:MV.lvT,n:total,base:csLeanBase(d.vocab.ibase,sis)}:null)" in _pf, "pooled fold: the same ten items as before, each as its variants; the residual rows are the item model's"
assert "if(pair) return head+csPairBodyHTML(p,M,P||csPairModel(M))+'</div>';" in _pf, "the By-pair reading is built from the item model"
_ft = html[html.index("function csFoldTable("):html.index("// the FIELD annotation is computed only when the mode is on")]
assert 'const sid=lvG?"cs:foldlv":"cs:fold";' in _ft and 'const st=sortState(sid,lvG?"level":"share",cols);' in _ft and """data-sid="'+sid+'">'""" in _ft and '["level","Level"]' in html and ':k==="level"?(r.lv==null?null:r.lv)' in html, "by level the fold table has a Level column and opens sorted on it, under a sort id of its own (every table sorts, and the header never claims an order the rows do not have)"
assert 'if(lvG&&st.col==="level"){' in _ft and "for(const g of csLevelGroups(byShare,lvG.tot.keys(),st.dir)){" in _ft and """rows+='<tr class="flv" data-lv="'+(g.lv==null?"":g.lv)+'"><td></td><td></td><td class="flvl'+lvC(g.lv)+'"'+lvH(g.lv)+'>'""" in _ft and "(100*t/(lvG.n||1)).toFixed(1)" in _ft and "+'%</b></td><td>n='+fmtInt(t)+'</td></tr>';" in _ft, "sorted on Level, the rows are clustered under one head row per level worn in the slot, with that level's share and n"
assert _ft.index("for(const r of sortRows(list,st,csFoldVal))") > _ft.index('if(lvG&&st.col==="level"){') and 'first?"fres":""' in _ft and ".cs-fold tr.fres td{" in html, "sorted on any other column the rows are one list; the residual rows are set off from the last cluster"
assert "return {map, fl, it, en, bld, il, lv, slots:j.slots, eslots:j.eslots," in html and "}catch(e){ il=null; lv=null }" in html and "&&j.lv.every((x,q)=>Number.isInteger(x)&&x>0&&(q===0||x>j.lv[q-1]))){" in html and "if(ok) for(let q=0;q<M;q++) if(a[q]>top){ ok=false; break }" in html, "the level columns are an extra of the builds sidecar: malformed (a level twice, a row pointing past the list), they are dropped and the document is kept"
assert ".gtile .gmeta.lvm{flex-wrap:wrap; row-gap:0}" in html and ".gtile .gmeta.lvm i{flex:none; overflow:visible; text-overflow:clip}" in html and """'<div class="gmeta'+(o.lvm?' lvm':'')+'">'""" in _gp and _gp.count("lvm:split,") == 2, "by level the meta line wraps: the level chip never costs a tile its n"
assert ".fold-w.bylv{max-height:27rem; overflow-y:auto}" in html and ".fold-w.bylv thead th{position:sticky; top:0; z-index:1; background:var(--surface1)}" in html and "scroll-margin-top:calc(var(--barh) + 8px);" in html and 'if(wireScreen.foldShown!==screenFold&&r.bottom>innerHeight) fold.scrollIntoView({block:"nearest"});' in html and "wireScreen.foldShown=fold?screenFold:null;" in html, "a tall table by level scrolls inside its panel under its own heads; the page scrolls to a fold-out when it opens, never on a sort"
assert 'const lean=gearMode==="lean"&&!lvG;' in _ft and 'const lvB=(lvG&&gearMode==="lean"&&lvG.base!=null)?lvG.base:null;' in _ft and 'const lvC=x=>(lvB==null||x==null)?"":(x>lvB?" up":(x===lvB?" base":""));' in _ft and "extra(r),r.sub,lvTD(r));" in _ft and """const lvH=x=>(lvB!=null&&x===lvB)?' title="'+escA(csLeanBaseTitle(lvB))+'"':"";""" in _ft and "extra(r),r.sub,lvTD(r,true));" in _ft and _ft.index("lvTD(r,true)") > _ft.index("for(const r of sortRows(list,st,csFoldVal))") and ".cs-fold td.flvl.up{color:var(--ink);\n  background-image:linear-gradient(90deg,transparent,rgba(217,168,63,.24))}" in html and '.cs-fold td.flvl.base::before{content:""; display:inline-block; width:5px; height:5px;\n  border-radius:50%; background:rgba(217,168,63,.75); margin-right:.35rem; vertical-align:.12em}' in html and ".cs-fold td.flvl.base{" not in html, "the lean reading by level marks the levels above the slot's baseline (a wash) and the baseline (a dot before its number, never a rule under it: under the sorted Level head that reads as two stacked sort marks): on a cluster's head row, on every row of a flat list; Share prints neither"
# 2026-12-13 (found by the review of the key-mix change, older than it): with ratings in the payload, a group none
# of whose characters is rated has no figure on the two rating tabs. The chart printed "NaN" for it, "NaN%" or
# "NaNnew" under Compare, and sorted on a comparator that returned NaN. It prints a dash, has no rank and no bar
# and comes last both ways. The Archon replica reads no ratings at all and listed every spec that way: the two
# tabs are not offered there. test_chart_order.py runs the order under node; these hold what is drawn.
assert """function deltaHTML(a,b,tab){\n  if(a==null||!isFinite(a)) return '<span class="delta na">–</span>';""" in html and 'valEl.innerHTML=esc(isFinite(v)?tab.fmt(v):"–")' in html and "const xv=isFinite(v)?X(v):zero;" in html and "const bl=Math.min(zero,xv), br=Math.max(zero,xv);" in html and 'if(!isFinite(v)) bar.style.display="none";' in html and "if(tab.tick&&!cmpA&&isFinite(v)){" in html and """+(cmpA?(!isFinite(v)?'':(r.b&&!isFinite(r.b[col]))?'<span class="delta na">–</span>'\n              :deltaHTML(r.a[col], r.b?r.b[col]:null, tab))""" in html, "a group with no figure on the tab prints a dash for the value, no change beside it, no bar, inlay or tick; a period B that is there without a figure is a dash, not 'new'"
assert "const fin=r=>isFinite(r.a[col]);" in html and "const byVal=dir=>(x,y)=>fin(x)&&fin(y)?(y.a[col]-x.a[col])*dir:fin(y)-fin(x);" in html and "ranked.sort(byVal(bestDir));" in html and "ranked.forEach((r,i)=>r.rank=fin(r)?i+1:undefined);" in html and "pool=[...ranked].sort(byVal(-bestDir));" in html and "const pct=r=>r.b&&fin(r)&&isFinite(r.b[col])&&Math.abs(r.b[col])>1e-9?" in html and "(y.a[col]-x.a[col])*bestDir" not in html and 'const label=(r.rank!=null?r.rank+". ":"")+r.cls+" "+r.spec' in html, "a group with no figure has no rank, comes last best-first and worst-first, and has no gain or loss to sort on"
assert 'if(rateOff&&(TABS.find(t=>t.id===state.tab)||{}).rating) state.tab="med";' in html and 'if((TABS.find(t=>t.id===b.dataset.tid)||{}).rating) b.style.display=rateOff?"none":"";' in html and "const rateOff=!!state.elite;" in html and "arating:NaN, mrating:NaN, rn:0, floorK:g.floorK," in html, "the Archon replica reads no ratings, so its two rating tabs are not offered and one left open gives way to DPS"
print("no figure   : a group with no figure on a rating tab prints a dash, has no rank and no bar and comes last; the replica offers no rating tab")
print("gear levels : both readings read (item, level) variants on tiles and fold-outs, clustered by level; listing, caps and residuals stay on items; the lean is counted from the levels; pairs stay on items")

# 2026-12-13 (owner, asked "Should Pulse be standardised for key mix?": "sure"): a time comparison holds the key
# mix equal. Compare: Time reads period B at period A's key mix and Pulse reads last reset at this reset's: a
# parse of the re-read side counts (reference share at its key level) / (own share there). Counts and ratings
# stay each period's own, period B's average key becomes the key it is read at, period A is never touched, and
# the Gear axis, the Skill axis, the replica and Trajectory are not re-read. Pulse's thin mark is decided on what
# last reset's parses count as. test_kmix_math.py runs the maths under node and check_dn_oracle.js + .py recompute
# every figure the page prints from it; these hold the wiring.
assert "  const B=state.compare?kmixStd(A,aggregate(state.weeksB))\n         :gear?aggregate(state.weeksA,{lo:state.ilob,hi:state.ihib}):null;" in html, "Compare: Time re-reads period B against period A; the Gear axis's B is a plain read"
assert "function kmixW(ha,hb){" in html and "if(hb[k]){t[k]+=ha[k]; continue}" in html and "if(lo<0) t[hi]+=ha[k];" in html and "else if(hi>=DN_K) t[lo]+=ha[k];" in html and "else{const u=(k-lo)/(hi-lo); t[lo]+=ha[k]*(1-u); t[hi]+=ha[k]*u}" in html and "w[k]=(t[k]/na)/(hb[k]/nb); if(Math.abs(w[k]-1)>1e-9) same=false}" in html and "return same?null:w;" in html, "the weight is reference share / own share; a missing level hands its share to the levels on either side by closeness, or to the last level past the end of the ladder; equal mixes are left alone"
assert "return {n:v.length, neff:s2?sw*sw/s2:0, avg:sw?s/sw:NaN, q:f=>wqp(v,w,f)};" in html, "a weighted read says how many equally counted parses it is worth"
assert "const x=f*(W-w[a]/2-w[z]/2);" in html and "const pos=cum+w[j]/2-w[a]/2;" in html and "if(a<0) return NaN;" in html, "the weighted percentile: each value at the middle of its weight, the first at 0 and the last at 1"
_ks = html[html.index("function kmixStd(A,B){"):html.index("\n}\n", html.index("function kmixStd(A,B){"))]
assert "if(!a||!a.ix||!b.ix) continue;" in _ks and "if(!W) continue;" in _ks and "const W=kmixW(kmixHist(a.ix),kmixHist(b.ix));" in _ks, "a period B spec with no period A counterpart, or with A's own mix, is left as the period holds it"
assert "b.avg=d.avg; b.med=d.q(p); b.q30=d.q(.30); b.q85=d.q(.85); b.qb=d.q(state.pctlB/100);" in _ks and "b.adeaths=ds/sw; b.deathless=100*dz/sw; b.akey=ks/sw;" in _ks and "b.din=t.n?t.q(p):null; b.dout=e.n?e.q(p):null;" in _ks and "const l=kmixRead(b.ix,i=>R.dps[i]*projMul(i),wt); b.lavg=l.avg; b.lmed=l.q(p)" in _ks, "every per-parse figure of period B is re-read by the one rule: DPS, deaths, the logged pair, the split, and the average key it is then read at"
for kept in ("b.n=", "b.mkey=", "b.mil=", "b.chars=", "b.runs=", "b.arating=", "b.mrating=", "b.ravg=", "b.rmed=", "b.nin=", "b.nout=", "a.med=", "a.avg=", "a.akey="):
    assert kept not in _ks, f"kmixStd writes {kept[:-1]}: a count, the median key, a rating or period A must stay as aggregated"
assert "const o={dn:g.dn, ix:g.ix, dtop:top," in html, "every aggregated spec carries its row list for the re-read"
_rp = html[html.index("function renderPulse("):html.index("\n}\n", html.index("function renderPulse("))]
assert "now:[],prev:[],dsum:0,nix:[],pix:[]}" in _rp and "g.now.push(v); g.nix.push(i);" in _rp and "g.prev.push(v); g.pix.push(i);" in _rp, "Pulse keeps the rows of its two windows"
_kp = html[html.index("function kmixPrev(nix,pix,f){"):html.index("\n}\n", html.index("function kmixPrev(nix,pix,f){"))]
assert "const W=kmixW(kmixHist(nix),kmixHist(pix));" in _kp and "if(!W){ const v=pix.map(dpsAt).sort((a,b)=>a-b); return {med:qp(v,f), neff:pix.length} }" in _kp and "const rd=kmixRead(pix,dpsAt,i=>W[Math.min(R.key[i],DN_K-1)]);" in _kp and "return {med:rd.q(f), neff:rd.neff};" in _kp and _kp.count("\n") == 4, "Pulse's read of last reset: at this reset's key mix, plain when the mixes agree, with what its parses count as; and nothing else in it (no floor, no cap)"
assert "const pr=kmixPrev(g.nix,g.pix,state.pctl/100);" in _rp and "prevMed=pr.med; nEff=pr.neff;" in _rp and _rp.count("prevMed=") == 2 and "qp(g.prev" not in _rp, "Pulse reads last reset through kmixPrev and nowhere else"
assert "let prevMed=null, thin=false, nEff=g.prev.length;" in _rp and "thin=nEff<PULSE_THIN-1e-6; }" in _rp and "g.prev.length<PULSE_THIN" not in _rp and _rp.count("thin=") == 2 and "nNow:g.now.length, nPrev:g.prev.length," in _rp, "Pulse's thin mark is decided on what last reset's parses count as at this reset's key mix (never more than there are); the counts printed stay the real ones"
assert """? '<span class="na" title="'+escA(pulseThinTitle(e.nPrev,e.nEff))""" in _rp and "thin=nEff<PULSE_THIN-1e-6; }" in _rp and "Math.round(e.nEff)" not in html and html.count("pulseThinTitle(") == 2, "a thin baseline says how many parses there are and, when fewer carry the figure, how many they count as (test_kmix_math.py holds the sentence); the mark is decided a hair under 25 so float residue on an exact 25 cannot set it"
assert "b.akey=ks/sw; if(Math.abs(b.akey-a.akey)<1e-9) b.akey=a.akey;" in _ks, "a key B is read at that is A's own is A's number: the two never print 0.1 apart on float residue"
assert html.count("kmixW(") == 3 and html.count("kmixStd(") == 2 and html.count("kmixPrev(") == 2 and html.count("kmixHist(") == 5 and html.count("kmixRead(") == 6, "the re-read has exactly two readers (Compare: Time through kmixStd, Pulse through kmixPrev): a third must be decided, not picked up"
assert "const wt=i=>W[Math.min(R.key[i],DN_K-1)];" in _ks and _ks.count("continue;") == 2 and "return B;\n" not in _ks[:-10] and _ks.count("\n") == 19, "kmixStd skips a spec for two reasons only (no period A counterpart, nothing to weight) and returns once, at its end: no filter, tab or gate switches the re-read off"
print("key mix     : Compare: Time reads period B at period A's key mix, Pulse reads last reset at this reset's; counts and ratings stay the period's own; B's average key is the key it is read at; Pulse's thin mark counts weight; Gear, Skill, the replica and Trajectory are not re-read")

# 2026-12-21 (owner: "add back in a PTR toggle and start reading reports from PTR. ... don't leave anything in a
# broken state."). The test realm is a second SOURCE: its own payload and sidecars in a folder of their own
# (ptr/), read by the same page. One source per page load, named in the query string (?src=ptr), so nothing one
# payload left in memory is read against the other's rows; a switch is a full page load. test_ptr_page.py runs the
# source logic under node; these hold the wiring.
_src = html[html.index("const SOURCES={"):html.index("srcBoot();\n")]
assert 'live:{id:"live", label:"Live", base:"", file:"data.json",\n' in _src and 'ptr:{id:"ptr", label:"PTR", base:"ptr/", file:"data.json",\n' in _src and "const SRC=srcRecord(srcFromQuery(location.search));" in _src, "the table of sources: live at the site root, the test realm under ptr/; the source is read from the query string"
assert html.index("const SRC=srcRecord(srcFromQuery(location.search));") < html.index("\nloadSource();\n") and html.count("loadSource(") == 2 and "loadSeason" not in html and "const SEASON" not in html, "the source is known before the first data request, and there is one load"
assert "const got=loadJSON(srcFile(cfg,cfg.file));" in html and all('fetch(srcFile(SRC,"%s"),{cache:"no-cache"' % f in html for f in ("stats.json.gz", "builds.json.gz", "folio.json.gz", "talents.json.gz")), "the payload and the four sidecars are asked for in the source's folder"
assert html.count('fetch("') == 1 and 'fetch("index.html",{method:"HEAD",cache:"no-cache"})' in html and len(_re.findall(r"""fetch\((?!file|srcFile\()""", html)) == 1, "no data file is asked for by a bare name: every request but the page's own version check goes through the source"
assert 'const byId=e&&e.id?"icons/i"+(+e.id)+".jpg":"";' in html and 'const byName=e&&e.ic?"icons/"+encodeURIComponent(String(e.ic))+".jpg":"";' in html and "srcFile(SRC,\"icons" not in html, "the icons are the site root's one folder, plus what a source lists as its own (srcIconURL, pinned below)"
assert 'if(a&&PAYLOAD_FILE){ a.href=PAYLOAD_FILE; a.textContent=PAYLOAD_FILE; }' in html, "the footer's payload link follows the file that was loaded, in whichever folder"
# the control: a two-button .seg, static, hidden, after the stretch spacer and before the Compare group
_bar = html[html.index('<header id="lensbar">'):html.index("</header>")]
assert _bar.index('<span class="lspace"></span>') < _bar.index('<div class="seg" id="srcseg" hidden>') < _bar.index('<div class="lens-group" id="cmp-grp">') and '<button data-src="live" data-l="Live" class="on">Live</button>' in _bar and '<button data-src="ptr" data-l="PTR">PTR</button>' in _bar and _bar.count("data-src=") == 2, "the switch sits between the spacer and Compare, so the spacer alone gives way when it is drawn; it ships hidden"
assert "#srcseg[hidden]{display:none}" in html and "#cmpseg button::after,#srcseg button::after{content:attr(data-l); font-weight:600; height:0;" in html and "#srcseg{flex:none; flex-wrap:nowrap}" in html, "hidden means not drawn (a .seg is inline-flex); one width whichever side is lit; one row"
# when it is drawn: on live only after ptr/meta.json answered with rows > 0, asked once, after the first render
_ask = html[html.index("function srcAskOther(){"):html.index("\n}\n", html.index("function srcAskOther(){"))]
assert 'if(SRC.id!=="live") return;' in _ask and 'fetch(srcFile(SOURCES.ptr,"meta.json"),{cache:"no-cache"})' in _ask and 'if(srcMetaOffers(m)) $("srcseg").hidden=false;' in _ask and ".catch(()=>{});" in _ask and html.count('"meta.json"') == 1, "live asks one thing of the test realm, with no-cache; rows above zero draw the switch, any failure draws nothing"
assert html.count("srcAskOther(") == 2 and "  setCompare(false);   // also resets gain/loss sort state, then renders\n  csRestoreFromHash(); // #cs=… survives refresh AND the reload-based reset\n  srcAskOther(); " in html, "the question is asked once, at the end of initData: after the first render, never before the payload"
assert "console." not in _src, "nothing in the source's code prints: a test realm that is not there is not an error of the page (check_gear_page.js and check_folio_page.js count a console warning as a failure)"
assert 'if(SRC.id!=="live"){ seg.hidden=false; $("hero-sub").textContent="\\u00a0"; }' in _src and 'if(!SRC.archon) $("archon-chip").style.visibility="hidden";' in _src, "on the test realm the switch is drawn before any data (it is the way back), live's season leaves the title line, and the Archon chip is not drawn (its box stays, so no control of the bar changes place between the sources)"
assert "if(b.dataset.src!==SRC.id) location.assign(srcHref(b.dataset.src,location.pathname,srcPlace()));" in _src, "a click on the other source is a full page load on the same path"
# before the script: live's title and its Archon chip are static markup, painted before the page's script runs. On a
# slow line the test realm's page stood under live's season (2.1 s at 1.6 Mbit/s, measured). One line in the head
# holds both back when the address names a source; the boot, which has the table, sets them right and releases them
assert '</style>\n<script>if(/[?&]src=/.test(location.search)) document.documentElement.classList.add("src-wait");</script>\n</head>\n<body>\n' in html and html[:html.index("<body")].count("<script") == 1 and html.count("<script") == 5, "one line of script in the head and nothing else there; the body's three scripts and the tooltip script as they were"
assert ".src-wait #hero-sub,.src-wait #archon-chip,.src-wait #axis-gear-btn{visibility:hidden}" in html and html.count("src-wait") == 5 and '  if(!SRC.archon) $("archon-chip").style.visibility="hidden";\n  if(SRC.gearHeld) srcGearButton(SRC,$("axis-gear-btn"),false);\n  // the title and the chip are now this source\'s own: what the head held back while the page loaded is released\n  document.documentElement.classList.remove("src-wait");\n}\n' in _src, "held back means unseen with its place kept, and the boot's last line releases it on every source: a title is never left unseen; the Compare: Gear button stays unseen past the boot only where the source holds it (gearHeld) until the payload shows item levels"
# a test realm with nothing to show sends the page to live, once, with the query dropped and nothing said
assert "    if(srcFallsBack(cfg.id,d)){ srcGoLive(); return; }\n    initData(d,cfg);" in html and '    if(cfg.id!=="live"){ srcGoLive(); return; }\n    $("loading").textContent="Failed to load data: "+e;' in html and 'location.replace(srcHref("live",location.pathname,""));' in html and "return id!==\"live\"&&srcRows(payload)<1;" in html, "no payload, or one with no rows: to live by location.replace, the query dropped; live itself stays and says what failed"
# the place: a #cs= number indexes one payload's lists, so a switch hands the Character screen's spec over BY NAME
assert "function csNameHash(cls,spec,tab,lean){" in html and "function csParseHash(h){" in html and "function csPlacePk(p,classes,specs,pairs){" in html and "const pk=csPlacePk(p,D.classes,D.specs,clsSpecs);" in html and "const p=csParseHash(location.hash);" in html, "a place crosses sources by class and spec name and is looked up in the lists of the payload it lands on"
assert "      if(state.merge) k=pk;\n      else for(let i=0;i<N;i++) if(R.cls[i]*100+R.spec[i]===pk){ k=pk*200+R.hero[i]; break }" in html and "if(k==null) return;                      // spec not in the default view" not in html, "a fresh load with #cs= returns to the spec even when the opening chart does not list it (an empty opening view listed none)"
assert '  if(k==null){\n    // a place this payload does not hold: the address must not go on naming it\n    try{ history.replaceState(null,"",location.pathname+location.search); }catch(e){}\n    return;\n  }\n  state.frameKey=k;' in html, "a #cs= that names nothing in this payload (a number written on the other source, a spec nobody logged here) is taken out of the address, query kept: it would otherwise be handed back on the next switch and on every copy of the link"
assert 'history.replaceState(null,"",h||location.pathname+location.search);' in html and 'onclick="location.reload()">↺ Reset filters</button>' in html, "leaving the Character screen keeps the query, and Reset filters is a reload: both keep the source"
# per source: the gate, its slider, the key range, the Top Comps minimum, the late-run hours, the Archon replica
assert 'minchars:250, maxchars:1200, keys:"top", compMin:20, compMax:100, lagH:3, archon:true, gearHeld:false,\n    untimedHint:true, csThin:10, csEntryMin:3, csShareN:false, lensHalf:10, lensFit:false},' in _src and 'minchars:5, maxchars:48, keys:"top", compMin:1, compMax:3, lagH:12, archon:false, gearHeld:true,\n    untimedHint:false, csThin:1, csEntryMin:1, csShareN:true, lensHalf:25, lensFit:true},' in _src, "live's values as they were: its gate scaled at 1, its Top Comps slider's top and lens half-width the ones it always had and no widening; the test realm's settled on its first read (1 asking one character in every view, the gate's slider top 48 and the Top Comps slider's top 3, the last positions where some view shows something; the opening keys, the late-run hours 12, a lens of +-25 that widens an empty window), with the Gear button held, no untimed-runs hint, the Character screen's floors at 1 and each share there beside its n (2026-12-21)"
assert "{ const kd=srcKeyDefault(cfg,kmin,kmax); state.klo=kd.klo; state.khi=kd.khi; }" in html and "state.compMin=cfg.compMin;" in html and "r.lag_h>SRC.lagH" in html and "r.lag_h>3" not in html, "the opening key range, the Top Comps minimum and the late-run threshold are the source's"
# safety on a small or odd payload, for both sources
assert html.count("const kmin=keys.length?keys[0]:0, kmax=keys.length?keys[keys.length-1]:0;") == 2 and '$("key-box").hidden=!keys.length;' in html and 'return {kmin:keys.length?Math.min(...keys):0, kmax:keys.length?Math.max(...keys):0,' in html and '    if(N) p.push("keys +"+state.klo+"–+"+state.khi);' in html, "a payload with no row has no key level: nothing reads NaN, the Key Level control is not drawn and no head names a range"
assert "function effMinFor(pool){\n  if(state.minchars<=1) return 1;\n" in html and "gateOne" not in html, "the minimum-characters slider at 1 is 1 in every view on every source: the chip that shows every group (it sets 1) shows every group (user_prefs #27; test_ptr_page.py runs both)"
# a board or a panel the gate empties says the gate did it, with the characters it asks, as the chart does: "no groups in
# the current reset" under Pulse's own n of the reset, and "the minimum-runs threshold" (the page has no such control),
# sent the reader to the wrong control. test_ptr_page_overview.py runs both
assert "renderPulse(rows);" in html and "function renderPulse(rowsGated){" in html and '"No group in the current reset passes the gate (≥ "+fmtInt(effMinFor(FRAME_A.chars))+" characters here)."' in html and "minimum-runs" not in html and "No group passes the gate (≥ '+fmtInt(trendMin)+' characters here)." in html and "No group passes the gate (≥ '+fmtInt(effMinA)+' characters here)." in html and "  const trendMin=effMinFor(charsAll.size);\n" in html, "Pulse and Trajectory name the gate when it is what empties them, the number as the sidebar prints it; Trajectory's gate is over its own pool (every kept reset)"
# Pulse names each cause of an empty board with its number: no parse this reset, the gate, or a period in view that holds
# none of this reset's groups (test_ptr_page_overview.py runs the three)
assert '"None of this reset\'s "+fmtInt(nowKeys.length)+" groups is in the period in view."' in html and "const inView=FRAME_A?nowKeys.filter(key=>FRAME_A.groups.has(key)).length:0;" in html, "Pulse: the period in view holding none of this reset's groups is said as that"
# the bar check's two holds of 2026-12-21 stay tight: the segment ends at its last button drawn, the switch at one place
_bar = (ROOT / "scripts" / "check_bar_page.js").read_text(encoding="utf-8")
assert "if (cr.right - bw - end > 0.5) bad.push(" in _bar and "Math.abs(at[''][w] - at.ptr[w]) > 0.5)" in _bar and "Math.abs(x - grp.ptr[w][i]) > 0.5))" in _bar, "check_bar_page.js holds the segment's end, the switch's place and the Compare group's place to half a pixel"
# the Data Table over no row draws no heads that would sort nothing; the chart above says what emptied the view
assert '  if(!rows.length){ $("tbl").innerHTML=""; $("tbl-sub").innerHTML=scopeLine("breakdown"); return; }\n' in html, "no Data Table heads over no row"
# the bar keeps one row beside the switch in a reader's browser, which draws a scrollbar, and with a lens saved
# (2026-12-25): the ⚖ chip shows its mark alone up to 1675 px and the wordmark its mark alone up to 1560 px, the widths
# the bar needs with the saved-lens chip drawn, and the same for everyone: with widths of their own for a saved lens
# the title collapsed under the pointer at the click that saved it. The widths of 2026-12-21 (1580 and 1470) were
# measured with no scrollbar and no lens saved, and the lens chips and the Compare segment took a second row at
# 1471-1478 and 1581-1590 px, with a lens saved at 1471-1543 and 1581-1656 px. From 1280 px no group of the bar can
# take a second row, whatever the fonts; narrower, the bar wraps as it always has (with the net from 956 px the
# Compare group left the window and the page scrolled sideways below 1083 px). The lens popover hangs from its group's
# left edge wherever the title is at its mark, the condensed bar of a short window included
# (scripts/check_bar_page.js measures it in a browser on both sources, with the scrollbar and with the lens)
assert "@media(max-width:1675px){#dnorm-chip .dn-l{display:none}}" in html and "@media(max-width:1560px){#lensbar .wordmark .full{display:none} #lensbar .wordmark .mark{display:inline; font-size:1.1rem}\n  #lens-pop{right:auto; left:0}}" in html and "max-width:1580px" not in html and "max-width:1470px" not in html and "#lensbar:has(#lens-me" not in html, "the bar's two narrow-width rules leave room for the switch, a scrollbar and the saved-lens chip, and do not depend on the chip"
assert "@media(min-width:1280px){\n  #lensbar>*{flex-shrink:0}\n  #lensbar .wordmark{flex-shrink:1; min-width:0; overflow:hidden; text-overflow:ellipsis}\n  #lens-chips,#cmpseg{flex-wrap:nowrap}\n}" in html and "@media(min-width:956px){\n  #lensbar>*" not in html, "from 1280 px no group of the bar is squeezed onto a second row: the title alone gives way"
assert "  #lensbar .wordmark .mark{display:inline; font-size:1.1rem}\n  #lens-pop{right:auto; left:0}   /* the title at its mark" in html, "in the condensed bar too the lens popover hangs from its group's left edge"
assert "const w=ilvlWindow(), v=Math.max(+e.target.min,Math.min(+e.target.value,w.top));" in html and "  ILW.top=hi;" in html and html.index("  ILW.top=hi;") < html.index("  if(hi<=lo) hi=lo+1;\n"), "the one-thumb item-level control cannot be set past the top level the window holds"
assert "      if(d.win.length) h+='<div class=\"cs-thin\">no builds data for this spec yet</div>';" in html and html.count("no builds data for this spec yet</div>") == 1, "a lens window that holds no parse (a spec of two or four parses has none within ten points of p50) is said by the band, with its numbers; the sentence about missing records is for a window that holds parses and no record of them"
assert '    $("keys-v").textContent=keys.length?"+"+state.klo+" – +"+state.khi:"";' in html, "no key range is named when the payload holds no key level"
# the switch of 2026-07-27 to 2026-08-19 swapped a second payload into the page in place; none of it is back
for _gone in ("DATA_CACHE", "data_ptr", '"#ptr"', "loadSource(src)", "PTR data isn", "self-selected tester population"):
    assert _gone not in html, "the in-page switch of August 2026 and its texts must not return: " + _gone
print("sources     : one source per page load, from ?src=; five data files from the source's folder, icons shared; the switch between the spacer and Compare, drawn on live only after ptr/meta.json says rows > 0; nothing to show on the test realm goes to live; a place crosses by name")

# 2026-12-21, what the test realm's files are (the decisions of 2026-12-21, A to H; test_ptr_page.py runs the logic,
# these hold the wiring). A: the payload is asked for gzipped first on every source, so a load of what the test realm's
# builder writes (always data.json.gz) never begins with a request that answers 404.
_lj = html[html.index("async function loadJSON(file){"):html.index("function loadSource(){")]
assert "plainFirst" not in html and _lj.index('const gz=await fetch(file+".gz",{cache:"no-cache"});') < _lj.index('const r=await fetch(file,{cache:"no-cache"});') and _lj.count("fetch(") == 2, "A: gzipped first, plain second, each once, on every source"
# B: item levels are withheld on the test realm. Without them the Compare: Gear button is not drawn on live (the bar
# closes up, as it always has) and is held where the source says so: out of its segment, unseen, the segment keeping its
# width as its margin, so the switch beside it sits where it sits on live (out of the flow it moved 60.09 px, measured)
# and the segment's border ends at its last button drawn (held inside it, it read as an empty fourth cell). One function
# decides it, from the boot and from the payload.
assert 'function srcGearButton(rec,btn,has){\n  if(!rec.gearHeld){ btn.style.display=has?"":"none"; return; }\n  btn.classList.toggle("held",!has);\n  const seg=btn.parentNode, keep=()=>{ seg.style.marginRight=btn.classList.contains("held")?btn.getBoundingClientRect().width+"px":""; };\n  keep();\n  if(!has&&typeof document!=="undefined"&&document.fonts) document.fonts.ready.then(keep);\n}\n' in html and html.count("srcGearButton(") == 3 and '$("axis-gear-btn").style.' not in html and "#cmpseg button.held{position:absolute; visibility:hidden; pointer-events:none}" in html, "B: the Gear button without item levels: not drawn on live; on the test realm held out of its segment, unseen, the segment keeping its width as its margin (so the switch sits where it does on live, and the segment's border ends at its last button drawn), from the boot on and set in one place"
assert '$("trendaxis-ilvl").style.display=ILVL.has?"":"none";' in html and "ibox.hidden=true; paintIlvl=null;" in html and 'if(on&&!ILVL.has){ setNotice("Gear compare needs item levels — this build carries none."); syncAxisUI(); return; }' in html, "B: no item-level axis on Trajectory, no Item Level box and no Gear axis on a payload without item levels"
# C: the test realm's own icons. A name the payload lists (own_icons) is asked for in the source's folder, every other
# name at the site root; with the list present no image is asked by item id or a second time after a miss. Live, and
# a payload without the list, find icons as they always did.
assert 'function srcOwnIcons(rec,payload){\n  if(rec.id==="live"||!payload||!Array.isArray(payload.own_icons)) return null;\n' in html and 'return ((own&&own.has(String(name)))?rec.base:"")+"icons/"+encodeURIComponent(String(name))+".jpg";' in html, "C: own icons are the payload's list, never live's; a listed name is in the source's folder"
assert 'if(OWN_ICONS){ first=(e&&e.ic)?srcIconURL(SRC,OWN_ICONS,e.ic):""; second=""; }' in html and html.count("srcIconURL(SRC,OWN_ICONS,") == 5 and html.count('src="icons/') == 0 and html.count('"icons/') == 3, "C: every icon address the page writes goes through srcIconURL (items with a list, Folio runes, talent nodes, the change strip, the ledger) or csIcoHTML's two stores of live"
assert "  OWN_ICONS=srcOwnIcons(cfg,d); WH_ENV=srcWhEnv(d);\n" in html and html.index("OWN_ICONS=srcOwnIcons(cfg,d);") > html.index("function initData(d,cfg){"), "C, D: the icon list and wowhead's environment are the payload's, set with it"
# D: wowhead's test environment. Every wowhead address the page writes is built by whURL, with the payload's
# environment as a path segment when it is a plain one; the links carry the attributes they carried (no data-wowhead:
# the tooltip script reads the segment off the href).
assert 'return (typeof e==="string"&&/^[a-z0-9-]{1,16}$/.test(e))?e:"";' in html and 'return "https://www.wowhead.com/"+(env?env+"/":"")+kind+"="+(+id);' in html and html.count("https://www.wowhead.com/") == 1 and html.count("whURL(WH_ENV,") == 3 and "data-wowhead" not in html, "D: one builder of wowhead addresses (items, Folio runes, talent nodes), the environment used only as a plain segment"
assert 'var whTooltips={colorLinks:false,iconizeLinks:false,renameLinks:false};' in html and '\'" target="_blank" rel="noopener">\'+h+\'</a>\':h;' in html, "D: the tooltip script's settings and the link's attributes as they were"
# E: the untimed-runs hint reports a hole in live's collection; the test realm reads every completed key
assert "  if(SRC.untimedHint&&hasTimed&&R.timed){\n" in html and html.count("SRC.untimedHint") == 1, "E: the hint is computed only on a source collected the way that loses over-time runs"
# F: a run with no timer verdict (timed -1) leaves under Timed only; the period note under the KPIs counts the runs of
# period A that All completed would hold and Timed only leaves out, beside period A's figures and before B is named.
assert "  if(state.timedOnly&&!m.anyClock&&R.timed[i]!==1) return false;" in html and html.count("anyClock") == 3 and "  m.anyClock=true;\n" in html[html.index("function noVerdictRuns("):html.index("function noVerdictNote(")], "F: only the no-verdict count reads the selection as All completed"
assert '    +dnNote()+" "\n    // the runs period A\'s figures above leave out for want of a timer verdict: said beside them, before B is named\n    +noVerdictNote(noVerdictRuns(state.weeksA))+" "\n    +(state.compare\n' in html and html.count("noVerdictRuns(") == 2 and html.count("noVerdictNote(") == 2, "F: said once, in the period note, beside the figures it qualifies"
# G: the Character screen's floors are the source's: 10 known parses and 3 wearers on live, 1 and 1 on the test realm,
# where every tab prints what the window holds with its n. A sentence names a floor only where there is one to be under.
assert "const CS_THIN=SRC.csThin;" in html and "const CS_ENTRY_MIN=SRC.csEntryMin;" in html and "+' known in window'+(CS_THIN>1?' · under '+CS_THIN:'')+'</div>';" in html, "G: the floors are the source's; 'under 1' is never printed"
assert "        h+=(eh||ch)?eh+ch:csNoEnchHTML(gN);" in html and '(CS_ENTRY_MIN>1?lab.toLowerCase()+" above the n≥"\n        +CS_ENTRY_MIN+" floor":"listed "+lab.toLowerCase())' in html and '(CS_ENTRY_MIN>1?" below the n≥"+CS_ENTRY_MIN+" floor or":"")+" outside the top "+CS_EMB_CAP' in html, "G: a window at or above the floor with nothing to list says so with its n; no floor is named that is not there"
assert "  if(!show.length&&!rest.length&&!M.unN) return h+'</div></div></div>';" in html, "G: nobody in the window carries an embellishment: the line says so with its n, and no table of headers over no row is drawn"
assert """rows+='<tr'+(r.alts.length?' class="erow" data-es="'+r.slot+'"':'')+'><td class="txt gsl">'+r.lab""" in html and html.count("""'<td class="expm">'+(r.alts.length?(open?"−":"+"):"")+'</td></tr>';""") == 2, "G: an Enchants row with nothing behind it has no expander (a window of one player is every row; on live a slot the whole window enchants alike)"
# H: Trajectory's caption counts the cards DRAWN of the candidates, and a sentence names its bucket by date, never "now"
assert html.count('$("trend-caption").textContent=(groupsCap+extraCap).trim();') == 2 and "  const groupsCap=trendCap(series.length,cand.length,retNone,bWhen(retAt));\n" in html and html.count("trendCap(") == 2 and "trendCap(top.length" not in html, "H: the caption is cards drawn of candidates, on both views, written once"
assert "?'No group has a reading to index against.'" in html and "bWhen(buckets[0])" not in html and "bLabel(buckets[0])" not in html and "bWhen=b=>fmtDay(daily?b:bucketLo(b));" in html, "H: the indexed view's caption names its base, the first bucket where any candidate has a reading, by its date; with no reading anywhere it names none (test_ptr_page_overview.py runs it)"
assert '  const retNone=norm==="ret"?cand.filter(([k])=>{const g=store.get(k*1000+retAt); return !g||g.length<MINP}).length:0;\n' in html and """    ?"; "+(none===rest?(rest===1?"the other has":"the other "+rest+" have")\n                      :none+" of the other "+rest+(none===1?" has":" have"))+" no reading at "+at\n""" in html and "retDropped" not in html and '" with no reading at "' not in html and '" not shown.";' not in html, "H: one caption, every number true: indexed, the groups with no reading at the base are counted inside the sentence that counts the cards, as the rest or a part of it, never again in a second sentence (live's item-level Retention read 'Showing 3 of 7 groups. 4 groups with no reading at 333 not shown.' of the same four groups; test_ptr_page.py and test_ptr_page_overview.py run it)"
print("ptr files   : payload gzipped first; Gear button held in place without levels; own icons and wowhead's environment from the payload; no untimed hint, a no-verdict count, floors of 1 on the test realm; Trajectory counts cards drawn")

# 2026-12-21 (I): the four browser checks were written for live's views. With CHECK_SRC naming another source each one
# either holds the page for the right reason there or says, in its header and its output, which views do not apply
# and are skipped (counted and printed, never silent); unset, each walks what it always walked and prints what it
# printed. These hold the parts a later edit could quietly undo.
_ck = {n: (ROOT / "scripts" / n).read_text() for n in ("check_dn_oracle.js", "check_dn_oracle.py", "check_folio_page.js", "check_gear_page.js", "check_talent_page.js")}
assert "SKIPPED" in _ck["check_dn_oracle.js"] and "const lacks = src ? await page.evaluate(" in _ck["check_dn_oracle.js"] and "if (src) dump.skipped = skipped;" in _ck["check_dn_oracle.js"] and 'for s in X.get("skipped", []):' in _ck["check_dn_oracle.py"], "I: the oracle skips, on another source only, the views that read what the payload lacks, writes them into the dump and step 2 prints them"
assert all(w in _ck["check_dn_oracle.js"][:_ck["check_dn_oracle.js"].index("const fs = require")] for w in ("fewer than two resets", "one-region payload", "+22", "without item levels", "does not offer the replica", "hold a timed\n// parse")), "I: the oracle's header names each view it may skip and why, and the dungeons its views of one to seven dungeons pass over"
assert """    if v.get("kmix") and not nstd and "one key level" not in v["name"]: bad += 1; print(f'   COVERAGE [{v["name"]}] no period B spec was re-read at period A\\'s key mix: the view no longer exercises the rule on this payload')""" in _ck["check_dn_oracle.py"] and "NOT EXERCISED" not in _ck["check_dn_oracle.py"] and "unexercised" not in _ck["check_dn_oracle.py"], "I: a time compare that re-reads nothing fails, on every source: on another source the one-dungeon view reads a dungeon that has something to re-read, or is skipped with its reason"
assert "if (lacks && lacks.resets >= 2) {" in _ck["check_dn_oracle.js"] and "if (lacks.untimed.includes(name)) continue;" in _ck["check_dn_oracle.js"] and "kmixW(kmixHist(a.ix), kmixHist(b.ix))" in _ck["check_dn_oracle.js"] and "(name === 'time compare, one dungeon' && !pick) ? 'no dungeon holds a spec in both resets at two key mixes: nothing to re-read'" in _ck["check_dn_oracle.js"], "I: on another source the one-dungeon time compare reads the first dungeon with a timed parse where a period B spec is re-read, or is skipped"
assert "new Function('DU', js)(k => new Set(src && pick && k === 1 ? [pick] : (has ? D.dungeons.filter((_, d) => has[d]) : D.dungeons).slice(0, k)));" in _ck["check_dn_oracle.js"] and "const has = src ? D.dungeons.map(" in _ck["check_dn_oracle.js"], "I: on another source a dungeon with no timed parse is passed over by the views of k dungeons and DU(1) is the one-dungeon time compare's pick; on live DU(k) is the payload's first k"
_fl = _re.search(r"const FLOORS = \{ '': \{ thin: (\d+), entry: (\d+) \}, ptr: \{ thin: (\d+), entry: (\d+) \} \};", _ck["check_gear_page.js"])
_recs = {m.group(1): (m.group(2), m.group(3)) for m in _re.finditer(r'(live|ptr):\{id:"\w+".*?csThin:(\d+), csEntryMin:(\d+)[,}]', _src, _re.S)}
assert _fl and _recs == {"live": _fl.group(1, 2), "ptr": _fl.group(3, 4)} and "if (floors[0] !== THIN || floors[1] !== ENTRY_MIN) fail(" in _ck["check_gear_page.js"], "I: the gear check holds the page to the source's floors, written in the check as the page's table of sources has them, source by source"
assert all("SKIPPED on ' + SRC" in _ck[n] and "await page.waitForSelector(SRC ? '#cs-band' : '#cs-tabs', { timeout: 60000 });" in _ck[n] for n in ("check_folio_page.js", "check_gear_page.js")) and "const spellURL = s => 'https://www.wowhead.com/' + (whEnv ? whEnv + '/' : '') + 'spell=' + s;" in _ck["check_folio_page.js"], "I: the Folio and gear checks count a spec with no parse in its window as skipped on another source, and the Folio link is held against the payload's wowhead environment"
assert "    if (SRC) await page.evaluate(async () => { if (taldocCP) await taldocCP; });\n    try { await page.waitForFunction(() => !!document.querySelector('#cs-trees .ttpane'), null, { timeout: SRC ? 5000 : 60000 }); }\n    catch (e) {\n      if (!SRC) return false;\n" in _ck["check_talent_page.js"] and _ck["check_talent_page.js"].count("timeout: SRC ? 5000 : 60000") == 1 and "process.exit(bad ? 1 : 3);" in _ck["check_talent_page.js"], "I: on another source the talent check waits for the lazy document, not a minute per spec; on live each spec has the minute it always had, and a spec whose trees never come is the skip it always was"
assert all("src ? document.getElementById('app').style.display !== 'none' && !!document.getElementById('showncount').textContent" in _ck[n] and ": document.querySelectorAll('#tbl tbody tr').length > 5, " in _ck[n] for n in ("check_dn_oracle.js", "check_talent_page.js")), "I: on another source the page counts as loaded once it shows its count of groups (a small payload opens on fewer than six); on live, six rows of the Data Table as before"
print("checks      : on another source the four browser checks skip, count and print what does not apply there; the gear check's floors are the page's")

# 2026-12-21, after the review of the test realm's page. Each pin holds one repair; test_ptr_page.py runs what it can.
# (1) Every share on the Character screen beside its n on the test realm (#27): at its floor of 1 a share can stand on one
# parse. The band's coverage and digest, the Talents head's hero shares, a slot tile's "other", the off hand's two-handed
# share, the pooled tile's "with #1" and the crafted head printed their percent with the n in the line's head, the foot
# or a hover; live keeps that format (SOURCES csShareN), and its tiles keep the n they always printed beside the share.
assert 'function csNBeside(n){\n  return SRC.csShareN?" n="+fmtInt(n):"";\n}\n' in html and html.count("csNBeside(") == 11 and html.count("SRC.csShareN") == 1, "one helper prints a share's n, where the source asks, at ten places"
for _site in ('.map(([h,c])=>({name:D.heroes[h]||"?", share:100*c/d.win.length, n:c}));',
              'seg=" · "+hd.map(e=>esc(e.name)+" "+e.share.toFixed(0)+"%"+csNBeside(e.n)).join(" / ");',
              "+'%'+csNBeside(top.n)+' · median '+fmtDpsM(top.med)+seg+'</span>'",
              'if(tn) timed=" · "+(100*t/tn).toFixed(0)+"% timed"+csNBeside(t);',
              '?" · gear known "+Math.round(100*d.gearIdx.length/wN)+"%"+csNBeside(d.gearIdx.length)\n        +" · builds known "+Math.round(100*d.bldIdx.length/wN)+"%"+csNBeside(d.bldIdx.length):"";',
              "+'</span> <b>'+e.share.toFixed(0)+'%</b>'+csNBeside(e.n)).join(' · ')+'</span>';",
              "+(p.otherN>0?'<i>other '+(100*p.otherN/total).toFixed(0)+'%'+csNBeside(p.otherN)+'</i>':''),",
              "+(100*per[ohSi].otherN/total).toFixed(0)+'%'+csNBeside(per[ohSi].otherN)+'</div>':''});",
              "+'\">with #1 '+pct.toFixed(0)+'%'+csNBeside(c12)+'</i>';",
              '+(100*M.anyN/total).toFixed(0)+"% of players embellished"+csNBeside(M.anyN)'):
    assert _site in html, "a share on the Character screen without its n on the test realm: " + _site[:70]
assert "meta:'<b>'+share.toFixed(0)+'%</b><i>n='+fmtInt(winN)+'</i>'" in html and "meta:(e?('<b>'+share.toFixed(0)+'%</b><i>n='+fmtInt(c)+'</i>'" in html, "a slot tile's and a pooled tile's share print their n beside them, on every source (#27)"
# (2) The floors are the source's where they are applied, not only where they are declared
for _fn in ("csTalentRows", "csGearPaneHTML", "csEnchHTML", "csCraftedHTML"):
    _b = html[html.index("function %s(" % _fn):html.index("\n}\n", html.index("function %s(" % _fn))]
    assert "length<CS_THIN" in _b and not _re.search(r"length\s*<\s*\d", _b), "G: %s applies the source's floor (CS_THIN), never a number of its own" % _fn
# (3) No dormant control on a small payload: a Region box of one chip, and an empty row of quick comparisons
assert '<details id="reg-box" style="margin-top:.4rem"><summary>Region <span class="cnt" id="cnt-reg"></span></summary><div class="chips" id="f-reg"></div></details>' in html and '  $("f-reg").closest("details").hidden=D.regions.filter(r=>r!=="Unknown").length<2;\n' in html and html.count("reg-box") == 1, "a payload of one region other than Unknown (the test realm's) draws no Region box: a filter of one chip changes no figure; live's regions draw it"
assert "#quickcmp[hidden]{display:none}" in html and "  qbox.hidden=!qbox.children.length;\n" in html and html.index("  qbox.hidden=!qbox.children.length;\n") > html.index('const qbox=$("quickcmp");'), "a payload of one reset has no 'This vs last reset' chip, and the row it sits in is not drawn"
# (4) The source is the address's alone: nothing of the source's code stores anything in the browser
_srcall = html[html.index("/* ---------------- data sources"):html.index("/* Known collection outages")]
assert "Storage" not in _srcall and "indexedDB" not in _srcall and "cookie" not in _srcall and "function loadSource(){" in _srcall, "the source's code keeps nothing in the browser: the address is the only state"
# (5) The switch is drawn by these rules and no other: one width whichever side is lit, nothing keyed on the lit side
_sw = [l for l in html[:html.index("</style>")].split("\n") if "srcseg" in l]
assert _sw == ["#cmpseg,#srcseg{margin:0}", "#cmpseg button,#srcseg button{display:inline-flex; flex-direction:column; align-items:center}",
               "#cmpseg button::after,#srcseg button::after{content:attr(data-l); font-weight:600; height:0;", "#srcseg{flex:none; flex-wrap:nowrap}",
               "#srcseg[hidden]{display:none}"], "the switch's own rules: " + repr(_sw)
# (6) Calm, never purple: the one purple the page holds is the game's own class colour of the Demon Hunter
import colorsys as _cs
_purple = []
for _m in _re.finditer(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", html):
    if _m.group(1):
        _x = _m.group(1) if len(_m.group(1)) == 6 else "".join(c * 2 for c in _m.group(1))
        _rgb = [int(_x[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    else:
        _rgb = [int(_m.group(i)) / 255 for i in (2, 3, 4)]
    _h, _l, _s = _cs.rgb_to_hls(*_rgb)
    if 250 / 360 <= _h <= 330 / 360 and _s > 0.2 and 0.15 < _l < 0.9:
        _purple.append(_m.group(0))
assert _purple == ["#A330C9"] and 'DemonHunter:"#A330C9"' in html, "no purple in the page but the Demon Hunter's class colour: " + repr(_purple)
# (7) The talent check on a source whose builds carry no node selections: nothing of it applies there, whatever document
# is served (it failed after 40 specs and four minutes); and the page must not have asked for the document
_tk = _ck["check_talent_page.js"]
assert "if (SRC && builds && (!talents || !nSel)) {" in _tk and "(s.builds || []).filter((b) => b && Array.isArray(b.sel) && b.sel.length).length" in _tk and "if (await page.evaluate(() => !!taldocCP)) fail('the page asked for the talents document: ' + why);" in _tk and "'SKIP  the Talents tab\\'s trees and export: ' + why + ' on this source'" in _tk, "I: no talents document or no node selections: the talent check says so, holds that no tree is drawn and nothing was asked, and exits 3"
# (8) The gear check holds the By-pair reading on a file without item levels too (the test realm's files have none)
_gk = _ck["check_gear_page.js"]
assert _gk.count("const pairFold = async (fid, kind) => {") == 1 and _gk.count("await pairFold(fid, kind);") == 2 and "        if (mode === 'no levels') await pairFold(fid, kind);\n" in _gk and _gk.index("const pairFold = async") < _gk.index("const itemFold = async"), "I: the By-pair reading is held against the file by level and in the item table alike"
# (9) Comments say why in plain words and name no one (the owner's rule for comments): no workflow role, no model, no
# session in the files this feature touches (the words are spelt in pieces so this pin does not find itself)
_who = [w for w in ("coord" + "inator", "cla" + "ude", "op" + "us", "son" + "net", "anthr" + "opic", "sess" + "ion_0")]
for _f in ("site/index.html", "scripts/test_ptr_page.py", "scripts/test_site_contract.py", "scripts/check_gear_page.js", "scripts/check_talent_page.js",
           "scripts/check_folio_page.js", "scripts/check_dn_oracle.js", "scripts/check_dn_oracle.py", "scripts/check_bar_page.js",
           "scripts/test_ptr_page_character.py", "scripts/test_ptr_page_overview.py", "scripts/check_text_overlap.js",
           "scripts/test_chart_inlay.py", "scripts/test_trend_room.py", "scripts/test_change_strip_fit.py"):
    _t = (ROOT / _f).read_text(encoding="utf-8").lower()
    assert not any(w in _t for w in _who), "a comment of %s names a role, a model or a session: %s" % (_f, [w for w in _who if w in _t])
print("review      : shares beside their n on the test realm; the floors applied where they are read; no Region box of one chip, no empty quick-compare row; the source stores nothing; the switch's own rules; no purple; the talent check skips a source with no node selections; By pair held without levels")

# ---- TEXT OVER TEXT (owner, 2026-12-25: "the text on the bars seems to overlap and write over each other ... find all
# the places it is happening then fix it, wherever it may be happening"). The chart's inside texts and tags, the
# overlay's names and ticks and the change strip's fit are functions with tests of their own (test_chart_inlay.py,
# test_trend_room.py, test_change_strip_fit.py); what is a rule of the style sheet or one line of script is held here,
# and scripts/check_text_overlap.js holds all of it in a browser. Each line names what the page did before.
import re as _re
_zi = lambda sel: int(_re.search(_re.escape(sel) + r"\{[^}]*?z-index:(\d+)", html).group(1))
assert _zi("#frame-pos") < _zi("#tip") < _zi("#upd-toast,#archon-toast"), "the tooltip is drawn above the Spec Frame and under the toasts (at 45 it lay under an open frame, docked where the tooltip is clamped to)"
assert '.fblock[data-block="comps"] table.data th,.fblock[data-block="comps"] table.data td{padding-left:.4rem; padding-right:.4rem}' in html, "the frame's mini comps table stays inside its 375 px block (its last column was cut: STRENG)"
assert ".fhead>b,.fhead>.fh,.fhead>button{flex:none; white-space:nowrap}\n.fhead>.fs{min-width:0}" in html, "in the frame's header the scope line alone gives way (the name, the hero talent and the button's label each broke onto two lines)"
assert "#pulse .verd{color:var(--ink3); font-size:.74rem; white-space:normal}" in html and """+'<td class="txt verd">'+e.verdict.split(" · ").map(p=>esc(p).replace(/ /g,"&nbsp;")).join("&nbsp;· ")+'</td></tr>';""" in html, "Pulse's verdict folds between its parts and never inside one (one unbreakable line made the table wider than its wrap, whose edge cut the column)"
_jc = html[html.index("function jumpToComps(k){"):html.index("/* ================= Spec Frame")]
assert "scrollIntoView" not in _jc and 'block:"start"' not in html and 'if(el&&getComputedStyle(el).position==="sticky") foot+=el.offsetHeight;' in _jc and "window.scrollTo({top:Math.max(0,h.getBoundingClientRect().top+window.scrollY-foot), behavior:\"smooth\"});" in _jc, "an in-K-of-Q link lands Top Comps under the sticky bars (at the window's top its title and the table's heads lay behind them)"
assert "#cs-trees.diff .ttn.dd.drk .ttr{bottom:3px}" in html and ".ttr{top:-3px; bottom:auto}" not in html, "a rank-down's pip keeps its own corner, lifted clear of the loss tick (on the top edge the node's chip hid its first digit)"
assert ".cs-fold td.fi>*,.cs-fold td.fi2>*,.cs-lean td.lit>.gico{display:inline-flex; vertical-align:middle}" in html, "a lean row with no top piece draws its tile as a tile (a bare span was a 2 px bar, its dash on the name's first letter)"
assert ".bldchip.base .mi,.bldchip.base .htag,.bldchip.base .med i,.bldchip.base .dcnt.dsame{color:#4a3b12}" in html and ".bldchip.base .pbtn:hover{border-color:#241d0e; color:#241d0e; background:transparent}" in html, "the base chip's own inks on its gold: the word base (1.9:1 in the page's grey) and unpin under the pointer (1.1:1 on the plain hover rule's dark ground)"
assert ".bldchip.base .pbtn:focus-visible,.bldchip.base .cbtn:focus-visible{outline-color:#241d0e}" in html, "the base chip's buttons show keyboard focus in the chip's dark ink (the page's gold ring was 1.2:1 on the gold chip)"
for _f in ("check_text_overlap.js", "check_bar_page.js"):
    assert "ignoreDefaultArgs: ['--hide-scrollbars']" in (ROOT / "scripts" / _f).read_text(encoding="utf-8"), _f + " draws the browser's scrollbars: hidden, as Playwright leaves them, the page is laid out 15 px wider than a reader's, which is how the bar's second row and the rows past the window went unseen"
# the page's scrollbar is always there (owner, 2026-12-26: "Fix bar shift"): the top bar's right half stood a
# scrollbar's width further right wherever the page was too short to scroll (the Character screen at 1920x1080).
# Not by scrollbar-gutter, which kept the room for half a day (owner, the same day: "I use Safari"): WebKit keeps that
# room and paints nothing in it, black beside the bar in WebKitGTK 2.52.6 (scripts/check_webkit_page.py sees it)
_rules = _re.sub(r"/\*.*?\*/", "", html, flags=_re.S)   # the style sheet's statements, not its remarks
assert _re.search(r"^html\{scrollbar-color:#3A362E var\(--bg0\); overflow-y:scroll\}$", html, _re.M) and html.count("overflow-y:scroll") == 1, "the page's scrollbar is always there, so its room is kept on a page too short to scroll and nothing in the top bar moves when the page begins or ceases to scroll"
assert not _re.search(r"scrollbar-gutter\s*:", _rules) and "scrollbarGutter" not in html and "@supports not (scrollbar-color" not in html, "no rule keeps an empty room for the scrollbar: WebKit paints nothing in it"
# Every rule of the style sheets with the elements it is for, whatever @media or @supports block it stands in: a
# rule kept to the letter can be undone by a later one, by one on a line that does not begin with html, or by
# standing inside "@media print" (the review of 387 passed all three by the pins as first written). These are
# tripwires for a plain edit; what the page does is held by the browser checks.
_css = _re.sub(r"/\*.*?\*/", "", "\n".join(_re.findall(r"<style[^>]*>(.*?)</style>", html, _re.S)), flags=_re.S)
_blocks = [(_m.start(), [_x.strip() for _x in _m.group(1).split(",")], _m.group(2)) for _m in _re.finditer(r"([^{}]+)\{([^{}]*)\}", _css)]
def _for(_name):   # the rules whose subject is that element itself, and how deep in blocks each stands
    _hit = _re.compile(r"(^|[\s>+~])" + _name + r"([.:#\[][^\s>+~]*)?$")
    return [(_css[:_at].count("{") - _css[:_at].count("}"), _sels, _body) for _at, _sels, _body in _blocks if any(_hit.search(_x) for _x in _sels)]
_over = lambda _rs: [_v for _d, _sels, _body in _rs for _v in _re.findall(r"overflow(?:-[xy])?\s*:\s*([a-z]+)", _body)]
assert _over(_for("html") + _for(":root")) == ["scroll"] and [_d for _d, _sels, _body in _for("html") if "overflow" in _body] == [0], "one rule sets the root's overflow, it stands in no @media or @supports block, and no other rule for the root takes the scrollbar away again"
assert _over(_for("body")) == [], "body sets no overflow: with the root's own overflow set, body's would no longer be the window's, body would become the sticky bars' scroller, and the top bar and the strip would scroll away with the page"
assert not _re.search(r"\.style\.overflow[XY]?\s*=", html) and not _re.search(r"setProperty\(\s*[\"']overflow", html) and not _re.search(r"[\"']scrollbar-gutter[\"']", html), "no script sets an overflow or a gutter: the root's scrollbar is the style sheet's alone"
assert len(_re.findall(r"scrollbar-color\s*:", _css)) == 1 and not _re.search(r"scrollbar-width\s*:", _css), "the scrollbar's colours are named once, and nothing narrows or removes the scrollbar (scrollbar-width)"
_own = sorted(_x for _at, _sels, _body in _blocks for _x in _sels if "::-webkit-scrollbar" in _x)
assert _own == sorted(["::-webkit-scrollbar", "::-webkit-scrollbar-thumb", "::-webkit-scrollbar-thumb:hover", "::-webkit-scrollbar-track", "::-webkit-scrollbar-corner", "body::-webkit-scrollbar-track", "body::-webkit-scrollbar-corner"]), "the page's own scrollbar is drawn by seven rules and no eighth (a track piece, a width for the root's alone, a second track colour in some window)"
assert all(_l in html for _l in ("\n::-webkit-scrollbar-thumb{background:#3A362E; border-radius:4px; border:2px solid #1C1914}\n", "\n::-webkit-scrollbar-thumb:hover{background:#46413A}\n", "\n::-webkit-scrollbar-track{background:transparent}\n", "\n::-webkit-scrollbar-corner{background:transparent}\n")), "the page's own scrollbar keeps its thumb, its thumb under the pointer, and the clear track and corner of every scrollbar but the page's"
assert [_d for _d, _sels, _body in _for("body") if "::-webkit-scrollbar-track" in " ".join(_sels)] == [0], "the track rule of the page's own scrollbar stands in no @media or @supports block"
assert "\n::-webkit-scrollbar{width:10px; height:10px}\n" in html and "\nbody::-webkit-scrollbar-track, body::-webkit-scrollbar-corner{background:var(--bg0)}\n" in html, "a browser that does not know scrollbar-color (Safari before 26.2) draws the page's own 10 px scrollbar, and WebKit paints its window's white under it: its track and corner are the page's colour, on body, where WebKit reads them"
assert "\nbody{color:var(--ink); font:16px/1.5 var(--font);\n" in html and "    var(--bg0);\n  background-attachment:fixed}\n" in html and "theme-color" not in html, "the scrollbar's second colour is the colour body is filled with: Safari on macOS 26 paints no track of its own (WebKit bug 314751), and the scrollbar's room there shows the colour WebKit keeps behind the page"
assert "documentElement.clientWidth" not in html and "const view=document.documentElement.getBoundingClientRect().right-VIEW_PAD;" in html, "the chart fits its rows to the root's own box, which ends where the scrollbar's room begins in every engine (where a room is kept with no scrollbar in it, Chromium's clientWidth counts that room, 15 px the content does not have)"
# The checks' own statements, not their remarks: each line below is code that does the measuring, and the old measure
# must be gone from the code (a phrase kept in a comment held the first form of these pins, found by review)
def _code(_f):
    return "\n".join(_l for _l in (ROOT / "scripts" / _f).read_text(encoding="utf-8").split("\n") if not _l.lstrip().startswith("//"))
_ov, _bar, _fo, _ta = _code("check_text_overlap.js"), _code("check_bar_page.js"), _code("check_folio_page.js"), _code("check_talent_page.js")
_wk = "\n".join(_l for _l in (ROOT / "scripts" / "check_webkit_page.py").read_text(encoding="utf-8").split('"""', 2)[2].split("\n") if not _l.lstrip().startswith("#"))
for _src, _name, _lines in (
    (_ov, "check_text_overlap.js", ("const de = document.documentElement; const lay = de.getBoundingClientRect().right;",
                                    "const lim = Math.min(document.getElementById('chart').parentNode.getBoundingClientRect().right, lay - (typeof VIEW_PAD === 'number' ? VIEW_PAD : 0));",
                                    "scrollTo({ left: 1e6, top: y0, behavior: 'instant' }); r.over = Math.round(scrollX);",
                                    "r.win = +lay.toFixed(1); r.scrolls = de.scrollHeight > innerHeight;",
                                    "for (const w of [1440, 1400]) {\n        beat(tag + ' chart in a window ' + w + ' px wide and too tall to scroll'); await page.setViewportSize({ width: w, height: 6000 });",
                                    "for (let w = 1380; w <= 1460; w += 2) {\n        beat(tag + ' chart, the rows\\' facts in a tall window ' + w + ' px wide'); await page.setViewportSize({ width: w, height: 6000 });",
                                    "const all = views.concat(narrow, tall),",
                                    "const sw = all.concat(sweep).filter(v => v.over > 0 || v.end > v.win + 0.5)",
                                    "const tg = all.concat(sweep).filter(v => v.tags === 'drawn' && v.end > v.win)",
                                    "const tl = tall.concat(sweep).filter(v => !v.error && !v.scrolls), tb = tl.filter(v => v.over > 0 || (v.tags === 'drawn' && v.end > v.win))",
                                    "say(tl.length ? !tb.length : null,",
                                    "if (Date.now() - beatAt > STALL) { console.error('CHECK FAILED TO RUN: the page has not answered for '")),
    (_bar, "check_bar_page.js", ("if (!bars && st.room !== 0) bad.push(",
                                 "for (const src of offered ? ['', 'ptr'] : ['']) for (const [W, H] of [[1920, 1080], [1920, 1400], [2560, 1440], [1440, 900]]) await still(src, W, H);",
                                 "const sticky = await page.evaluate(async () => { scrollTo({ top: 400, left: 0, behavior: 'instant' });",
                                 "if (sticky.y > 0 && (Math.abs(sticky.bar) > 0.5 || (sticky.shown && Math.abs(sticky.strip) > 0.5))) moved.push(",
                                 "for (const name of ['the lens popover opened', 'the lens popover closed']) {", "if (await press('time')) {",
                                 "for (const [W, H] of [[1920, 1080], [2560, 1440]]) await still('', W, H, true);",
                                 "if (moved.length) { fails++; shifted++; } else if (flips) judged++;",
                                 "if (!judged && !shifted) { fails++;",
                                 "let notSeen = inScreen ? null : 'the Character screen was not entered';",
                                 "if (!built) notSeen = 'the Character screen\\'s builds did not arrive in 30 s';",
                                 "if (notSeen) moved.push(notSeen);",
                                 "await page.addStyleTag({ content: 'html{scrollbar-color:auto}' }); await page.waitForTimeout(150);",
                                 "if (o.bar !== 10) own.push(", "if (o.track !== o.bg0) own.push(", "if (o.corner !== o.bg0) own.push(",
                                 "const moved = own.slice();")),
    (_wk, "check_webkit_page.py", ('ENGINES = (("knows scrollbar-color", []), ("does not know scrollbar-color", ["CSSScrollbarColor"]))',
                                   "WINDOWS = ((1920, 1080), (1920, 1400), (2560, 1440), (1440, 900))", "ABOVE = 60 ", "LIT = 20 ",
                                   'Gtk.Settings.get_default().set_property("gtk-overlay-scrolling", bool(cfg["overlay"]))',
                                   "for overlay in (False, True):", 'loads.append((ei, overlay, W, H, "", False))', 'if offered: loads.append((ei, False, 1920, 1080, "ptr", False))',
                                   'loads.append((ei, False, W, H, "", True))', 'st.set_hardware_acceleration_policy(Policy.ALWAYS if cfg["compositor"] else Policy.NEVER)',
                                   "composited: matchMedia('(-webkit-transform-3d)').matches,", 'if f.get("composited") is not compositor: faults.append(',
                                   'env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"))',
                                   'if found != set(cfg["off"]): res["faults"].append(',
                                   'pb = Gdk.pixbuf_get_from_window(win.get_window(), W - p["room"], 0, p["room"], H)',
                                   "hi = [g + ABOVE for g in ground]; off = 0; eg = None; lit = 0",
                                   'idle = not cfg["compositor"] and not p["scrolls"]',
                                   "if (any(abs(c[k] - ground[k]) > 3 for k in range(3)) if idle and xx else any(c[k] < ground[k] - 3 or c[k] > hi[k] for k in range(3))):",
                                   "if xx and c[0] >= ground[0] + LIT: lit += 1",
                                   "Gdk.Display.get_default().get_default_seat().get_pointer().warp(win.get_screen(), 5, H - 5)",
                                   'res["sticky"] = js("""scrollTo({ top: 400, left: 0, behavior: \'instant\' });',
                                   'for name in ("the lens popover opened", "the lens popover closed"):', 'if js(press % "time"):',
                                   "elif model_off and rooms != [10]: faults.append(", "elif not overlay and rooms == [0]: faults.append(",
                                   'if p["room"] and p["scrolls"] and not compositor and not p.get("lit"): faults.append(',
                                   'if not k: faults.append("the sticky bars were not looked at")',
                                   'elif k["y"] > 0 and (abs(k["bar"]) > 0.5 or (k["shown"] and abs(k["strip"]) > 0.5)): faults.append(',
                                   'if not js("state.frameKey = CHART_KEYS[0]; enterScreen(); return !!state.screen;"): res["faults"].append("the Character screen was not entered")',
                                   'if f.get("color") is not (not model_off): faults.append(',
                                   "if v is not None and first[\"at\"][i] is not None and abs(v - first[\"at\"][i]) > 0.5: faults.append(",
                                   "if len(rooms) > 1: faults.append(", 'if p["over"] > 0: faults.append(', 'if p.get("off"): faults.append(',
                                   "if faults: fails += 1", "if not judged and not fails: fails += 1;", "return 1 if fails else 0")),
    (_fo, "check_folio_page.js", ("scrollW: document.documentElement.scrollWidth, clientW: Math.ceil(document.documentElement.getBoundingClientRect().width) };",
                                  "if (closed.scrollW > closed.clientW) fail(")),
    (_ta, "check_talent_page.js", ("docW: document.documentElement.scrollWidth, winW: Math.ceil(document.documentElement.getBoundingClientRect().width),",
                                   "m.docW <= m.winW + 1")),
):
    for _l in _lines:
        assert _l in _src, _name + " no longer holds this statement: " + _l
for _src, _name in ((_ov, "check_text_overlap.js"), (_fo, "check_folio_page.js"), (_ta, "check_talent_page.js")):
    assert "documentElement.clientWidth" not in _src.replace("innerWidth - document.documentElement.clientWidth", "") and "de.clientWidth" not in _src and "winW: window.innerWidth" not in _src, _name + " measures the page against the root's box: against clientWidth or the window a page 15 px too wide would pass where the scrollbar's room is kept"
assert "const TAG_GAP=8, VIEW_PAD=6;" in html, "a row keeps 6 px to the page's edge and a dungeon tag 8 px after its value: the two figures fitInlays reckons with (no test read their values)"
assert "scrollbar-gutter" not in _bar, "the top bar check takes no gutter rule off: the page has none"
print("overlap     : the tooltip above the frame; the frame's mini table and header; Pulse's verdict; the comp link's landing; the pip, the lean tile and the base chip; both browser checks draw scrollbars; the page's scrollbar always there, its track the page's colour; the WebKit check's statements")

print("\nPASS")
