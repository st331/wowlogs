# Owner preferences — standing, verbatim-in-substance. These override conflicting specs.

1. **No full-width bars or hover targets.** "The bar spreading across the whole screen is
   very annoying, particularly since it triggers the bar tooltip." Live hotfixes (kept):
   chart capped 960px; tooltip triggers only from the bar itself or the label TEXT (inline
   span — never empty label-column space); tooltip positions once on entry, never follows
   the cursor. Wide monitors must never turn a data row into a screen-wide hover trap.

2. **Centered measure.** "Bars starting from the leftmost part of the screen is still
   distracting." Live hotfix (kept): `main` is a centered ~1200px column; nothing full-bleed.

3. **No rotating affordances.** The rotating section chevron "looks odd, disbalanced."
   Open/closed state via static marker swap (+/−) or tick length/color — no rotating parts.

4. **Corner radii.** "A bit less rounded. not sharp… somewhere half way in between": ~6px
   panels, ~4px controls, never fully square.

5. **Prediction is a first-class use case.** "I am constantly trying to stay ahead of the
   game and use data to predict trends — which is why the compare-to-previous-periods
   feature. I also like looking for trends, hence the Trends tab." Compare and Trends must
   stay prominent and effortless. 2026-09-18: "add the ability to compare on not just skill and
   time, but also on ilevel. I want to be able to see how classes scale with gear" — the third
   Compare axis (checklist §AA); same rule, same ghost vocabulary (A solid, B grey ghost), and
   the key-level confound printed beside the badge (median key per cohort), never assumed away.
   2026-09-19: "the current mechanism for picking item level is really painful ... the slider I
   want to move should ideally not require two different sliders moving independently. for doing
   a comparison I need to get 4 sliders precisely to where I want" — a control whose scale is the
   raw data range is unusable when the data is skewed: draw it over the population and give the
   common case ONE thumb (checklist §AB). Same day: "I want to be able to see how a class scales
   with item level" — Trajectory's third axis.

6. **Archon distance.** "I like the archon color scheme, so take inspiration from there but
   don't give me something that looks similar to Archon. make sure that does not happen…
   inspired by in the real sense, not just a copy or even looking like it." Archon's current
   identity: pure black ground + purple/violet accent + heavy bold geometric sans. Never
   introduce purple/violet accents; ground stays warm graphite, accent champagne, serif
   wordmark, docked inspector.

7. **Calm UI.** "I don't want the UI to be as reactive. I just need it to look very elegant
   and be functional." No cursor-chasing tooltips; color-only hover; nothing grows/glows/moves
   on cursor pass.

8. **Who the owner is.** Top-2% M+ player, 3850 last season, chasing the 1% title. Daily
   question: "is the meta shifting — do I need to start gearing an alt, as early as
   possible?" DPS primary axis, survivability minor-but-important, comps inform meta.
   Self-eval: p30-vs-p85 across specs; set-bonus cohorts exist because they play a
   no-tier-set Arcane Mage and wanted "is it gear or me" (aha moment: 0-set <20% of +12
   population). Archon mode is their external trust check. Temporary tuning/PTR analyses
   come and go — transient features need a designed home (the 4pc filter will be removed
   eventually). Main must be meta, moderately hard, NOT highest skill ceiling; alt easier
   and relaxing. Likes visible dates covered, run counts, groups, sample sizes.
   "This site is an organically grown version of my needs… it has become quite disorganized."

9. **Delivery decision (2026-08-25):** build THREE distinct versions, deploy side by side,
   owner chooses; Claude provides ranked #1/#2/#3 recommendation with reasons.

10. **Screen size (revised 2026-08-30): minimum 1920×1080.** Earlier: "my screen
    is not that tall - I don't want to have to scroll a lot... scrolling down not
    required often, scrolling right almost never." Then: "the entire text/icons
    everything is way too small. it is hard to read. you can expect the
    screensize to be a minimum of 1080p." So: viewport-fit-first layouts sized
    for a 1080p browser viewport (~940-1000px usable height) — READABLE first,
    compact second; vertical growth only from explicit user expansion; no
    horizontal scroll at 1920w. Never shrink type/icons to buy fit again.

11a. **Model fallback at 95% Fable 5 weekly usage (2026-08-30).** "Switch my
    model to Opus 5 on Ultracode once I reach 95% of my fable5 weekly usage."
    Claude cannot read the /usage meter from inside a session, so the trigger
    is owner-side: when the owner says the usage threshold is hit (any phrasing,
    e.g. "switch to opus now"), or when a session actually hits the usage hard
    stop, IMMEDIATELY (a) run all subsequent subagents/workflows with
    model:'opus', and (b) write {"model":"claude-opus-5"} into
    .claude/settings.json and commit it so future sessions on this repo default
    to Opus 5. The live session's own model is switched by the owner via
    /model. Revert both when the weekly window resets and the owner says so.
    EFFECTIVE NOW (owner, 2026-08-30): "run simpler tasks on opus, use fable
    only for more complex pieces." Subagents/workflow stages that are
    mechanical or well-specified — searches, data harvesting, file sweeps,
    doc edits, screenshot/QA walks, straightforward fixes with a clear spec —
    run with model:'opus'. Fable (inherit, no override) is reserved for the
    genuinely hard pieces: architecture/design, complex builds, subtle
    debugging, adversarial verification of non-obvious logic, judge panels.
    When unsure which bucket a task is in, it is a simple task -> opus.

11. **Wowhead tooltips/links — ICON-ONLY surface (2026-08-30).** "item ids are
    completely useless to me, remove them"; "show the wowhead tooltip on
    hovering on the icon, and that's it"; "take me to the wowhead page only on
    clicking the icon directly, nowhere else." The item icon is the single
    wowhead surface (hover = tooltip, click = wowhead page); names are plain
    text. SCOPED exception to pref #7's no-cursor-tooltips rule and to the
    no-third-party-scripts stance: wowhead's official tooltips.js is sanctioned,
    attached to icon anchors (items; later talent-spell nodes) only. Raw numeric
    ids must never render anywhere in the UI.

12. **Every table sorts, on every column — standing (2026-08-30).** "any of the
    tables in the character screen tabs (or in the future, anywhere else) should
    have their columns sortable." This is a rule, not a request: a table that
    ships without sorting is a defect, and "I forgot" is not available as an
    excuse. Mechanism (fleet/blueprints/upgrade_surface.md Part 3): the ONE
    comparator `cmpCells` stays; four shared helpers beside it —
    `sortState`/`sortHead`/`sortRows`/`wireSort` — make it automatic by
    construction. `sortHead` is the only path to a `<thead>`, so a future table
    physically cannot ship an unsortable header; `wireSort` selects
    `th[data-c]` with the attribute filter; a `null` column key emits a bare
    `<th>` for the genuinely non-sortable column (expander, copy button, icon).
    First click descending, a repeat flips. Accessors return numbers, strings or
    `null`/`NaN` — never the string "–", so dashes park LAST in both directions
    instead of interleaving as text. Caps are applied AFTER the sort. Sort state
    lives outside render, survives every filter change and lens tick, and
    reverts to the table's default only when its column disappears. Header
    affordance is the static §GG one — accent ink plus a 2px accent rule on the
    header's own baseline, ALWAYS underneath the label. Direction is texture:
    SOLID = descending, SEGMENTED = ascending. No arrows, no carets, nothing
    rotates (see #3).
    REVISED 2026-08-31, from live use. The first build used an OVERLINE for
    ascending. The owner rejected it on sight: "the line that is supposed to be
    underneath the text to show the sorted column, is instead above", and
    earlier, "I still see that weird two lines." A rule above a header reads as
    that header's underline gone astray, and on a table whose first row sits
    under a section title's own accent rule it produced two short champagne bars
    stacked ~20px apart that looked like a rendering fault. Enchants was the
    only table defaulting to ascending, which is why it was the one that looked
    broken. Do not reintroduce an overline anywhere: a horizontal accent rule
    above a text label is not available as an affordance on this site.
    Mechanism note, load-bearing: `box-shadow` REPLACES rather than adds, so the
    direction mark cannot live in that property without erasing the 1px baseline
    rule under exactly the sorted column. Descending overrides it deliberately
    (same edge, 2px accent instead of 1px line); ascending paints a
    `repeating-linear-gradient` background at `bottom left`, `100% 2px`, and
    leaves the box-shadow alone.
    Exempt only: transposed key/value blocks with no column axis (the hover tip,
    the frame identity block).

13. **Per-slot item level is off the paper doll — standing (2026-08-30).** "I
    don't care about the ilevels for the slots; get rid of them." An item level
    printed beside a slot is a fact about Blizzard's loot table restated sixteen
    times, and it answers no question the owner has. It never returns as a slot
    statistic. It may appear only as the *baseline* a percentage is measured
    against, inside the surface that states the percentage. The live question it
    stood in for — which pieces a spec's players carry above that piece's own
    usual level — is answered by Upgrade lean (upgrade_surface.md Part 2).
    NARROWED 2026-12-13 (#53): in the Upgrade lean reading's fold-out the
    baseline's own level row carries a dot and names the baseline in its hover.
    The level is already a row there (#49); nothing is printed beside a slot.
    Naming rule that comes with it: "upgrade" may label a control, and must
    never sit attached to a number; the log carries no upgrade track, so the UI
    never says "upgraded", "crests", "invested" or "priority".
    NARROWED 2026-12-06 (#49): the owner asked for the same item at 334, 341 and
    344 to be separate entries, clustered by level. A level is now part of an
    ENTRY's identity on the Gear tab. What this entry still forbids is a level
    as a statistic OF A SLOT (a median, an average, "the slot's item level").

14. **Ultracode is ON for this project — standing (2026-08-31).** The owner
    enabled it in the UI before the session began: "ultracode is on - I have
    turned it on from the UI even before I sent the first message this
    morning", and "/config does not give me any options to change ultracode"
    (so do NOT send them there; that pointer was wrong). The per-turn
    system line has read "Ultracode is off" on some turns anyway — the
    owner's standing instruction OUTRANKS that flag. Default to orchestrating
    substantive work through the Workflow tool: fan out, verify adversarially,
    and treat token cost as a non-constraint. Solo only for conversational
    turns, trivial edits, or when another agent is already editing the same
    file (never two implementers on site/index.html at once).

15. **Newest runs first — standing (2026-09-02).** "prioritize getting new runs
    first." The summary stage fetches strictly newest-first (`order_pending`),
    and nothing else -- not region tag, not dungeon balance -- decides the
    order. A run that stops at the budget ceiling must have spent it on the
    most recent play, because "this reset" is the period the site opens on and
    the daily question is whether the meta is moving NOW. Any future
    prioritisation (a regear pass, a backfill) is added BEHIND this rule, never
    in front of it.

16. **No LLM export, no crawler welcome mat — standing (2026-09-02).** "remove the llm
    export feature." build_llms(), the /llms/ tree, llms.txt, robots.txt/sitemap.xml
    and the footer links are gone and stay gone. The site publishes the payload and
    sidecars for its own page and nothing else.

17. **Key-level drop-off is a first-class question (2026-09-03).** "I want to be able
    to see how much the unique characters of a spec drops off as the key level
    increases ... compare which specs are dropping off faster as the keys go up."
    Lives in Trajectory as a second AXIS (Over: resets | Key level) plus a Retention
    normalisation, because the panel already compares per-spec series with a gate,
    top-N and a slope sort.
    REVISED 2026-09-04, same day, by the owner: "I want to be able to zoom into the
    retention by key level; not just starting from 10. starting from 10 makes it very
    difficult to see the actual differences between the specs in the higher keys."
    The key axis was built to IGNORE the key slider so the whole ladder showed at once.
    That was my call and it was wrong for how this is read: indexed from +10 the high
    keys are squeezed into a corner where the specs cannot be told apart. The chart now
    spans the keys the slider selects, so narrowing it zooms and re-indexes every line
    from the new low key. Do not put the "whole ladder always" rule back.
    Two rules that DO stand: it floors at +10 whatever the slider says, because the
    leaderboards below that are swept ~5x shallower and a character count there cannot
    sit on the same curve; and retention indexes every line to the SAME bucket, since
    per-series baselines would compare a spec measured from +14 against one measured
    from +16 and present that as a comparison.

18. **The page opens on the Overview alone — standing (2026-09-04).** "start with all
    sections collapsed except the overview." Top Comps, Data Table, Pulse and Trajectory (and, until its removal on
    2026-09-07, Set Bonus Gain) all start closed; each is one click away and the choice then
    persists per browser. The storage key is VERSIONED (wowlogs.collapsed.v2): the
    default changed, so a browser holding the old preference had to be migrated once
    or it would keep opening everything forever. An explicit "everything open" choice
    still survives. Any new section starts closed unless it is added to
    SEC_OPEN_FIRST. Load-bearing consequence: a hidden section has ZERO width while it
    renders, so anything sized from clientWidth (the Trajectory chart, the comps rail)
    would draw to a fallback -- opening a section re-renders.

19. **A sort must measure the line that is drawn — standing (2026-09-04).** Trajectory's
    "Sort: Slope" took least-squares over the RAW metric while the chart drew a
    normalised line, so under Retention it ranked by absolute change; absolute change in
    a headcount is spec size (measured: correlation -1.00). One helper, drawn(key,
    bucket), is now the single definition of the plotted value and both the sort and the
    series read it. Any future normalisation goes in there, never as a pass over the
    series afterwards.


20. **A degradation that silences a live surface must reach build_health.txt —
    standing (2026-09-06).** "the character pinned screen is not working correctly.
    as i adjust key levels, the stats don't seem to change at all." The Spec Frame's
    Character stats block had two modes: LIVE off stats.json.gz, and a fixed
    build-time cohort when that file is absent. On 2026-09-02 the packer breached
    its 4 MB gz cap, returned None, and the caller unlinked the file. The block fell
    back and stayed there for four days. Every run was green, every test passed, and
    the only record was a job log, because stats_sidecar() reported through print()
    while its sibling builds_sidecar() reported through health().
    Three rules stand from this:
    (a) Any ladder that can silently drop a feature reports EVERY rung on the
        published health channel, and shouts (::warning:: degraded, ::error:: omitted).
        A cap with no telemetry is a trapdoor.
    (b) Shipping something beats shipping nothing. The ladder now has five rungs and
        degrades losslessly first (drop the tertiary stats, then shorten the window)
        before it quantises, because a quantised rung visibly lumps every printed
        number. Omission is the last resort, not the second.
    (c) A cap is a measurement, not a number someone liked once. 4 MB was set against
        a 3.2 MB document and never revisited while the payload grew 71%; meanwhile
        the same build happily shipped a 6.12 MB builds sidecar. Sizes in the
        blueprints are stale by default -- read build_health.txt.
    Also standing: when a fallback surface cannot follow the filters, it says so
    ABOVE its numbers, and it withholds them entirely when the live view is empty.
    A block printing a full distribution under an Overview that reads "no parses
    match the current filters" is a contradiction, not a disclaimer.

21. **70% cap waived for 2026-09-06 (IST) only — "ignore the 70% limit for today".**
    Context: the refresh chain had been dead 68 h (a queued run held the concurrency
    group); the first run back at 70% cleared ~14k of a ~29k-run backlog. The waiver
    is the per-operation relaxation pref #-standing allows, and it is scoped to the
    day: drain mode (fresh 1.0 / backfill 0.8, alternating, chained at the quota
    window) runs until the backlog is gone and then reverts to 70% on its own. Nothing
    about the standing cap changes tomorrow.
    Learned the same hour: a push to the branch while a run is between its checkout
    and its "Commit the export" step makes that step's `git push` non-fast-forward,
    which fails the run -- and a failed run does not chain. Do not push mid-run while
    a drain is in flight; batch pushes into the gap after a run's commit step.

22. **The 4-piece feature is gone — standing (2026-09-07).** "get rid of the 4 pc feature
    and all related code." Removed in one commit: the Set Bonus Gain section, the
    Set-bonus-cohorts Lab card (t0/t2/t4 + tier hint), tierPass/setBucket and the
    anyTier escape in rowPass, the tier fields in the Archon snapshot/presets/predicate,
    every scope-line/period-note/pulse-note/strip-chip tier fragment, the Spec Frame's
    4pc standing row, hasTier, and on the pipeline side tier_pieces, unpack_sets,
    sets_from_gear_journal, SEASON_SET_MIN_SHARE, the journal pass's per-parse set
    counts and the payload's `rows.tier` column. Kept deliberately: fetch_data.py's
    gear_sets/pack_sets and the CSV's `set_counts` column, because project_tuning.py's
    set-bonus scalars (the tuning-projection feature) read set counts, and they are raw
    capture rather than the feature. An old client tab still reads a payload without
    `rows.tier` cleanly (hasTier was feature-detected); the new client ignores a payload
    that still has it. Do not reintroduce a tier filter outside the LAB manifest.

23. **Tier pieces cannot be split by inherited stat pair — the data does not exist
    (2026-09-08).** Asked for: group each tier item by the secondary pair it inherited
    through the 12.1 Catalyst ("go ahead with just tier items. crafted gear shouldn't be
    separated by missives"). Established with three read-only diagnostics against the
    4 GB gear journal and one live API call: of 3,663,022 set-item wears over 265 items,
    zero carry an ItemBonus type-2 secondary-stat allocation; every bonus id a tier
    piece carries decodes to upgrade track (128xx), item-level delta (15xx), drop-context
    tag (13440 Mythic+, 13334 Heroic, 13333/13439), the Catalyst slot marker (type-38
    ids 13690-13694, one per slot), a tertiary (40-43) or a socket; and the raw
    Summary-table gear entry has exactly these keys -- id, slot, quality, icon, name,
    itemLevel, bonusIDs, gems, permanent/temporary/onUse enchant (+Name), setID -- no
    modifiers, no per-item stats. The combat log's COMBATANT_INFO item tuple is
    (id, ilvl, enchants, bonusIDs, gems); the inherited pair is an item modifier and is
    never logged, so Warcraft Logs cannot expose it. Crafted missives are the same
    mechanism, which is why they were never decodable either. The stat-bonus table
    refresh added on 2026-09-08 for this was removed the same day; diag_tier_pairs.py
    and diag_raw_gear.py stay as the evidence. Only a second data source (Blizzard's
    profile API, current gear only, own credentials and quota) could answer it; that
    is the owner's call, not a default.

24. **⚗ Lightspire Core "in the light" (2026-09-08) — a Lab feature, off by default.** **REMOVED 2026-09-30 — see #39.**
    Owner's metric, verbatim: "of the time that the trinket was active, what percentage
    of time did the player stay in the buff to get its effect ... the uptime of the buff
    on the player as a percentage of when the buff was actually available." NOT classic
    uptime. What the log records (two read-only diagnostics, 50 procs): the area-trigger
    spell 1263762 is never logged; 1263768 "Light's Blessing" is applied to the wearer
    the instant a beam spawns (cast and applybuff coincide to the ms, 50/50) and drops
    when they step out or at the 12 s expiry (bands 0.1–12.0 s, capped). So a band's
    START is a spawn, the beam is available 12 s from there, and per wearer-fight
    benefit = |bands ∩ ∪[start, start+12 s]| / |∪[start, start+12 s]|, overlapping beams
    merged; a spawn is an apply/refresh whose source is the wearer (own beams only in the
    denominator; a teammate's beam counts as buff time only inside those windows).
    Journal records carry "v": 2 -- v1 (table-era) records are redone. Reference: 41.4 % and
    35.9 % against classic uptimes of 8.2 % / 8.7 %. Zero beams in a run = no evidence
    (255 in the sidecar), counted separately, never 0 %.
    Pipeline: fetch_procs.py after Fetch, ONE buff-events sub-query per wearer-fight
    (the aura's apply/refresh/remove on the wearer, any source) plus the fight clock,
    newest first, four concurrent requests, ≤1,500 pts and ≤8 min a run under the STANDING
    70 % ceiling (raised from 400/4 min on 2026-09-08, "backfill the runs first": three runs
    an hour at Fetch ~2k + 1.5k stay under the 12.6k ceiling; the ~73k backlog clears in
    about a day instead of a week, and once it is gone a run costs ~60 pts). Scope: `--since-days 8`
    (owner, 2026-09-08: "just 1 reset of data is enough") -- one reset plus a margin, newest
    first; the ~40k older wearer-fights stay in the gear journal and are never fetched, so one
    reset (~30k wearer-fights, ~66k pts) is collected in ~12-15 h at the standing cap. The record,
    corrected: run 827 asked the Buffs table with abilityID+targetID -- the shape the
    diagnostic read 23/27 bands with -- and got 240 of 240 empty because the collector's
    table parser kept only auras with guid == 1263768, which an abilityID-filtered table
    does not key by; the sourceID+targetID variant blamed at the time never ran. Events
    sidestep the table. Measured on run 829 (first events run): 192 wearer-fights, 430
    points (2.2 each blended with masterData look-ups for pre-actor-id records), "126 of
    46,678 wearer rows covered, 0 with no beam". The point budget counts only positive
    spend deltas (rollover-safe); a run whose first 20+ results are ≥50 % no-beam
    journals nothing, warns and stops (systemic stop); regear runs skip the step
    (never the drain fraction); ~73k wearer-fights in the journal, ~30k/week new (7.6 %
    of gear-known parses). Journal data/processed/procs.jsonl keeps the bands; the
    sidecar site/procs.json.gz is row-aligned, tens of KB, no ladder; procs_spec.py is
    the one tracked-trinket table (adding a trinket = one entry, after its log signature
    is established the same way). Gear rows now carry the actor id.
    Client: the LAB entry "beam" (card "✨ Lightspire Core · in the light", badge LIGHT)
    exists only while the sidecar decoded; stamp:false — it adds numbers and changes none,
    so it never badges scope lines. The words carry the denominator so it can never be
    read as classic uptime: "in the light 38 % of beam time · n=143 of 312". Surfaces, all
    on the lens window (liveIdxMulti → lensWindow), so the same figure prints everywhere:
    PRIMARY the Spec Frame's Overview row (one click from every bar; skill compare shows
    "38 % · 51 %"; hidden with the frame while the Character screen is open), the
    Character screen's identity line (the pooled trinket tiles show only the #1/#2
    trinket and on the default window Lightspire is neither for any of its big wearer
    specs), the trinket tile + its fold-out row when the item is present, and, while the toggle is on, a
    per-spec table (median, p25-p75, time-weighted, n; every spec with a measured parse, gated
    like the Overview) in `#light-card` inside the "⚗ Labs" top-level section -- the LAST
    section, after Trajectory (owner, 2026-09-08: "put the lightspire table in a separate
    'Labs' top level. put this top level at the bottom of the current ones"), hidden until a
    Lab sidecar decodes, folded by default like every non-Overview section, unfolded
    automatically when a Lab is switched on. Placement history, same day: the table first
    lived in the sidebar's ⚗ card ("on the left, completely scrolled off screen"), then as
    the first top-level section ("do not overcorrect!"), then as a card under the KPIs; the
    toggle itself stays in the sidebar's ⚗ Lab card ("its a labs feature").
    Median of per-parse ratios is the headline; p25/p75/time-weighted (Σinside/Σavailable,
    the sidecar's b column is the INSIDE seconds) and the no-beam count ride the tooltip
    with the definition. Floor n=10 (CS_THIN echo): below it "thin", never a number.
    The toggle IS remembered across reloads (owner, 2026-09-08: "Keep the toggle
    remembered across reload") in localStorage "wowlogs.lab.beam" -- the one exception to
    queue.md's scrapped session persistence, asked for by name; a remembered ON renders
    every surface the moment the sidecar lands. Deliberately not built (design panel
    2026-09-08): a Data Table column, A·B compare columns on the card, a per-row status
    byte, an N-trinket decoder.
    DURABILITY, as audited 2026-09-08 (three lenses, each adversarially checked): the procs
    journal is cache-only AND its work list is enumerated from gear.jsonl, which is also
    cache-only with no working restore (gear.jsonl.gz was never committed; the Release-assets
    home is unbuilt). So "an eviction restarts the backfill" is WRONG for a whole-cache loss:
    gear goes too, the ~73.7k historical wearer-fights can never be enumerated again, and the
    feature restarts from post-loss fights only (rankings survive via the daily CSV; the
    Character screen self-disables). The cache holds ~24 entries of ~416 MB = ~7 h of history;
    the documented loss mode is an empty/failed restore followed by a successful save of an
    impoverished key (happened once, run 32625724812, 2026-08-23), and no guard checks
    cache-matched-key or journal presence. A bands-stripped seed carrying v>=2 and
    report_code/fight_id/character/server/key/actor/f/n/a/i/r would restore the SHIPPED
    feature fully (the sidecar joins to CSV-seeded player rows): measured 54 B/record gz,
    4.0 MB today, +1.6 MB/week, ~30 MB at season end; it must be its own git add in the daily
    list (the panel's "Monday slot beside gear.jsonl.gz" is gated on a file that never exists
    on the scheduled path). Not built; the owner has the numbers.

25. **Journal guard (owner, 2026-09-08: "go ahead with the feature then").** Every
    collection journal lives only in the Actions cache, and actions/cache/restore never
    fails a job -- an empty restore used to be fetched over, built over and SAVED as the
    newest key (run 32625724812, 2026-08-23). `scripts/journal_guard.sh` runs right after
    the restore: matched key AND non-empty gear.jsonl + players.jsonl ⇒ `ok`; nothing
    restored but `fresh_start=true` dispatched ⇒ `fresh`; otherwise `missing`. Fetch, the
    trinket collector, names, traits, Build, Publish, Pages deploy, Raider.IO, Save and the
    export commit are all gated on ok-or-fresh (fail-CLOSED: no verdict = shut); "Chain the
    next run" is not, so a tripped run costs one 20-minute cycle and the successor retries
    the restore. Persistent trips stop deploys, which the watchdog already reports as a
    stalled build; only then, and only if the journals are truly gone, dispatch with
    `fresh_start=true` (it seeds players from the committed CSV; gear and trinket history
    cannot come back). A drain in flight ends on a tripped run (empty BACKLOG reads as
    done) -- re-dispatch drain by hand if it mattered. The guard is unit-tested over all
    eight key/files/fresh combinations plus the matched-key-but-empty-file case.

26. **[REMOVED with the Lab, 2026-09-30 — #39]** **Trinket drain window (owner, 2026-09-08 08:38 UTC): "pause fresh runs, remove all
    limits and drain as much as you can over the next 3 hours. keep backfilling as the
    data keeps landing."** The per-operation relaxation the standing 70 % cap allows,
    scoped by a clock: `data/procs_drain.json` carries `until` = 2026-09-08 11:38:05 UTC
    (17:08 IST). While the clock is before it, every refresh run skips Fetch (fresh runs
    paused), and the collector runs with WCL_QUOTA_FRACTION 1.0, margin 20, up to 18,000
    pts / 20 min a run -- i.e. whatever the hour has left -- newest first inside the
    one-reset window. The file is inert once `until` passes: Fetch resumes and the
    collector returns to 1,500 pts / 8 min under 70 % on its own, with the backfill
    continuing at that pace ("keep backfilling"). Nothing to revert by hand; the watchdog's
    6-hour data-staleness rule is not reached by a 3-hour pause. Ends EARLY on its own: when
    a drain run's collector stops for lack of work (no `stopped=` reason in its last
    fetch_health block), the run leaves `data/processed/procs_drain_done` carrying the
    window's `until`, and the next run's Drain mode treats the window as over -- fresh runs
    resume rather than staying paused for nothing (Fetch is what discovers NEW wearer-fights,
    so a paused drain with an empty backlog collects nothing). First drain run, 14:28-14:45
    IST: 6,585 wearer-fights in 17 min for 17,958 pts (the whole hour), live at 14:47 IST as
    12 % of payload wearer rows, median 34 %; the one-reset window held ~17.7k wearer-fights
    in total (56k older ones left alone).

27. **No minimum-n floor on the Lightspire surfaces (owner, 2026-09-08; the surfaces are gone since 2026-09-30, #39 — the RULE stands everywhere): "I don't want data
    hidden from me, even if it is not statsig."** BEAM_MIN_N is gone: every spec with at
    least one measured wearer-parse is listed, and every tile/line/row prints its percent
    with its n beside it at any n. The reader judges significance from n; the page never
    withholds a number. One gate does apply, the same one the Overview uses (owner, same
    day): "do have the shown specs adhere to the minimum characters gate. if a spec doesn't
    have enough minimum characters to match, it shouldn't show up in the trinket uptime list
    either." The table lists exactly the groups past the trust gate (GATED_KEYS, every group
    in the gated ranking -- the gate, not the chart's top-N cap); raising the slider shrinks
    both together, the "show every group" override widens both.

28. **Times to the owner in IST, always (owner, 2026-09-08: "when communicating with me,
    don't use UTC. Use IST. Only for communicating with me -- internally use whatever time
    zone makes the most engineering sense").** Every time in a message to the owner is IST
    (UTC+5:30), written as e.g. "14:28 IST"; UTC stays in code, workflows, journals,
    build_health.txt and the site's own labels. A UTC figure lifted from a log is converted
    before it is quoted. This had been the standing practice and slipped in the drain
    messages; it is a rule now, not a habit.

29. **Top-level fold state is remembered across refreshes (owner, 2026-09-08).** It already
    was: `localStorage["wowlogs.collapsed.v2"]` stores the folded set per browser on every
    header click (guarded; a blocked store just opens the defaults), and the Labs section
    joins that mechanism unchanged. Verified in headless Chromium on the mirror: Overview
    folded + Top Comps unfolded survive a reload exactly. Not persisted by design: filters,
    lens, period (queue.md's scrapped session persistence).

30. **Standing WCL cap is 85 %, permanently (owner, 2026-09-08: "this time make the 70% limit
    be 85% instead. permanently change the 70% limit to 85%").** DEFAULT_QUOTA_FRACTION 0.85
    in wcl_client.py, the refresh workflow's quota_fraction default and every fallback
    ('0.85'), the backfill mode's fraction (was 0.80, below the old cap; now the cap), the
    Drain-mode step's off-window fraction, diagnose.yml, test_quota_ceiling. The ceiling is
    15,300 pts/h; the remaining 15 % stays free for anything else on the account. Every
    earlier note that says 70 % describes the cap as it was on its date. The per-operation
    relaxation rule (#21) is unchanged: 100 % only when the owner asks, and only for the
    operation named.

31. **[REMOVED with the Lab, 2026-09-30 — #39]** **Trinket scope after the drain (owner, 2026-09-08): "once this drain is over, finish
    draining the trinket data for this entire reset. don't need data from the previous reset.
    after this reset's data is backfilled for the trinket, resume the regular refreshes."**
    The collector now runs with `--since-reset`: only fights since each region's most recent
    weekly reset instant (build_site_data.reset_instants, the same rule the site buckets
    "this reset" with) minus a 6-hour grace for runs played in the old week's last hour and
    swept after the rollover; regionless fights (~1/3 of the sweep) take the earliest
    region's instant. Sequence: the drain window finishes the enumerated backlog and ends
    itself (marker), regular refreshes resume, and because Fetch is what discovers new
    wearer-fights, "this reset's" remainder is collected by the standing collector (1,500
    pts / 8 min under 85 %) within a run or two of each fight being fetched -- newest first,
    so the current reset is always the most complete. At the rollover the window follows the
    site's "this reset"; the grace covers the boundary.
    Outcome (2026-09-08, IST): the first drain runs dated fights from the sweep's rankings
    journal alone, so fights that had dropped off the leaderboards were undated, counted as
    older than the reset, and the window reported "0 pending" at 56 % of this reset's payload
    wearer rows. Fix: `fight_times()` dates (and regions) every fight from players.jsonl
    (240,097 dated vs 54,592 from the sweep). Re-armed 16:52 IST (until 18:52 IST): 12,434
    pending appeared; runs 849/851 took 4,438 + 6,800 (each the whole WCL hour), runs
    852-854 drew HTTP 429 in ~17 s each and stopped (see checklist 167), the `until` passed
    during run 856's pace step, Fetch resumed there at 85 % and the standing collector
    finished the tail (702, 606, ...). Live 19:20 IST: this reset 99.2 % (17,993 of 18,147
    wearer rows; EU 99.5, CN 99.6, KR 99.5, US 98.1), last reset 3.8 % (excluded by design),
    older 0. Fresh runs were paused 16:50-18:56 IST; the newest row moved 16:30 -> 18:30 IST
    in run 856 and the feed is current again.
    Queue empty in run 858 (19:39 IST): +212, 0 failed, no stop reason -- this reset 99.5 %
    (18,082 of 18,177; every region >= 99.3 %, 1 Sep 100 %). The ~95 rows without a record
    match the ~125 fights WCL refused during the drain (failed permanently: report gone or
    private); they are not retried.

32. **Every collected run is published; nothing is sampled, capped or hidden silently
    (owner, 2026-09-08: "you are missing runs ... figure out what you are doing wrong and
    fix it").** What was wrong, in order of damage: (1) `MAX_RUNS = 150_000` in the builder
    published a uniform hash SAMPLE of whole runs -- 150,307 of 241,067 (62 %) on 8 Sep --
    so 38 % of every spec's runs were absent from every surface, including one of the
    owner's four example +19 hunter logs (pTcwhgPD2Zxz1J46 f24). Now `MAX_RUNS = 0`;
    the payload carries `sample: {collected, published}` and build_health.txt
    `runs_collected=`/`runs_published=`; the client shows "⚠ Sampled payload: X of Y" in
    the period note whenever the two differ, so a cap can never again be silent. Cost:
    data.json.gz 7.5 -> 11.8 MB (1.19M rows), build +~40 s, browser heap ~1.6x. (2) The ⚗
    Lightspire table computed each spec over the LENS BAND (p±10 by DPS) and dropped the
    spec when no measured parse fell inside it -- a spec with eleven +20 parses has three in
    the band. Now the table counts every wearer-parse in the current filters, with the
    lens band as its own column ("–" when empty), and the Spec Frame row / Character
    screen surfaces fall back to every parse (labelled) when the band holds none.
    (3) Not a bug, but the owner's +20 example (pTcwhgPD2Zxz1J46 f35) was OVER the timer
    (keystone clock 32:22 on a 30:00 timer; WCL medal none) and the dashboard's default
    "⏱ Timed only" excludes untimed runs; "All completed" shows it (41 %, n=1). (4) A
    fourth example (QqKhJgCN3d2wHfb4 f2) never reached the journals at all -- fetch-level;
    scripts/diag_missing_fights.py via diagnose.yml tells the sweep's side. Standing rule:
    a size cap is a UI-visible fact, never a silent thinning; the partitioned payload
    (fleet/blueprints/partitioned_payload.md) is the real answer when the full payload
    outgrows a page.

33. **Hidden-data audit (owner, 2026-09-08: "spawn a fleet of agents to verify that this
    kind of missing of data is not happening at other places") -- what the fleet confirmed
    and what changed.** Eight lenses (fetch sweep, fetch summaries/export, build rows,
    sidecars, client overview/comps, character screen, trajectory, cross-cutting), each
    finding refuted by a skeptic and reproduced by a second agent. Confirmed and fixed or
    labelled the same night: (a) the run cap (#32); (b) the Labs table's lens band (#32);
    (c) with 1.6x rows the builds sidecar breached its cap and NO builds document shipped
    -- the live Character screen went dark with a console warning only (S2); stats had
    stepped to 7 stats /16 on a 3-reset window (S4); enchants had vanished (S1); the
    3-reset window silently dropped the first US week from gear/stats (S3); item caps at
    12/20 pooled ~600k observations into 'other' (S5) -> caps raised for the full payload
    (builds 11.5/13 MB, stats 12/14 MB), both headers carry window/cuts, caps and the full
    stat list, and the page prints every rung it is on (frame line when builds are
    missing, empty-enchants notice, gear-pane caps + window + rows older than it, stats
    footer step/withheld/window); (d) 21% of runs had no keystone clock and fell out of
    Top Comps / Pulse presence / the Spec Frame mini table while the KPI counted them
    (BR-1, F1-export) -> the clock now rides on every fetched row, the map has a cached
    copy, a standing 800-report backfill step tops up the rest, and the comps sub-line
    prints 'scored over X of Y runs (Z have no keystone clock)'; (e) the score-sorted
    20-page window fills with timed runs, so no depleted run can enter it at saturated
    brackets -- 0 untimed at <= +10 all season, none at <= +17 since 3 Sep -- and 'All
    completed' equalled 'Timed only' there without a word (F1) -> a hint under the toggle
    names the key levels with no untimed run in the newest 7 days; (f) two outages
    (27 Aug-2 Sep parser bug, 3-6 Sep no refresh) lost ~22-25k runs that scrolled off the
    boards before collection resumed, with nothing on any time axis (F2, F2') -> an
    append-only discovery ledger keeps every listed run pending until fetched, and
    data/collection_gaps.json shades the period note and the Trend caption; (g) 38.5% of
    ranked entries are anonymous (no report to fetch) and the footer counted them as
    collected (F3) -> footer + Coverage line carry the live fetchable share; (h) WCL files
    Taiwanese realms under KR (F4) -> hover notes on the KR/TW chips. Open, needs the
    owner: WCL's fightRankings lists at most ~1,000 entries per dungeon x key level and
    omits completed public runs outright (7 of 9 probed at +19/+20; ~9% of a sampled hour's
    completed public keys were in the export, 0 of 68 at +12..+18) -- a leaderboard sweep
    can never be a census; the only route to 'all public runs' is a second discovery
    source over reportData.reports(zoneID: 55), whose point cost is unmeasured and whose
    row volume (3-5x) exceeds what the single-payload client can carry without the
    partitioned payload. Standing rule from this night: a cap, window, sample, quantisation
    or filter that changes what the reader sees is printed where the number is; the
    ladders may still step down, never silently.
    Round two (owner, 2026-09-09, picking from the unverified list): the pooled ring and
    trinket fold-out, the US-dated reset labels and the chart's cut-before-sort are fixed
    and verified headless. The owner deferred the Top Comps and Trajectory caps as "cutting
    very sparse data, if that is the case"; it is not the case, so both now print their
    count (109 of 134 qualifying comps, each with 20+ runs, were undrawn; 3 of 19 gated
    specs missing from the Trajectory) while the caps themselves stand. Still deferred and
    unverified: CS_THIN withholds the Character screen for specs under ten parses in the
    lens band (CC-2 argues for the beamStatsWin fallback there too), the talent-build cap
    of 24, the mixed DPS denominator on clock-less rows (±0.17%), and the dead
    hero-talent recovery path (3.1% Unknown).

34. **Upgrade lean is slot based (owner, 2026-09-09: "upgrade lean should be slot based,
    not item based").** Each piece used to be its own baseline, so the Character screen's
    lean ranking averaged answers to different questions and a slot whose players were all
    a track ahead in different pieces read zero. The baseline is now the slot's modal item
    level, taken over the slot's whole tally so the size ladder cannot restate it, shipped
    as `ibase` and named on every surface that prints a lean. The wearer floor fell from 20
    to 3 because a count against a shared line is exact rather than an estimate. Full
    reasoning in fleet/blueprints/upgrade_surface.md §4; the rest of that blueprint is the
    superseded rule and says so.
    SINCE 2026-12-13 (#53) the page counts the lean from the level columns (`cols.il`)
    against `ibase`, and names the baseline in the ranking row's hover and on the fold-out's
    baseline level. `iup` is read only on a file without levels; the builder still ships it,
    because that reading and its gate need it.

35. **Refresh cadence: minimum time, maximum frequency (owner, 2026-09-09: "for today and
    tomorrow, make updates much more frequent - whatever is the minimum that is feasible
    without breaking things. if there is no cost to it and things are stable, keep the
    updates at that cadence afterwards as well" / "minimum time, maximum frequency").**
    Supersedes the 20-minutes-between-starts pacing of 2026-09-02. Measured before the
    change: a run took ~28 min of which Raider.IO ratings were 15 min (a 900 s budget at
    96.4 % coverage) and the build 7-8 min; the sweep costs ~1,900 points a run, the only
    fixed WCL cost. Now: chained runs start immediately; the trinket collector, the
    keystone backfill (400 reports) and Raider.IO (180 s) run detached in the background
    under name resolution and the build, and the job waits for them only before the cache
    save (the build's procs reader tolerates a torn tail, Raider.IO replaces its file
    atomically, the clock map feeds the next run's export); the sweep is SHALLOW four runs
    in five (page 1-5 of the max-score boards +10..+16 where a new run is always on page 1,
    two pages below +10, every board in full from +17 where score still varies) and DEEP
    at least every 50 minutes, with the discovery ledger holding anything a shallow sweep
    skipped; the query asks WCL for logged entries only (leaderboard: LogsOnly, probed
    2026-09-09: anonymous entries vanish, same top runs), which deepens the fetchable
    window for free; the daily seed commits when the committed copy is 20 h old instead of
    in a clock slot two runs would now share. Expected: ~12 min a run, ~5 runs an hour,
    ~10-11k of the 15.3k-point ceiling an hour while the keystone backfill runs, less
    after. Costs: none in money (public repo, Actions minutes free, Pages deploys well
    under any limit); the journal cache retains ~5 h of history instead of ~7 (guard
    unchanged). Stability watch: run duration, `sweep.depth`, quota stops in the collector
    logs, deploys landing. If stable it stays -- the owner asked for that explicitly.

36. **DATA RETENTION — two weeks, and the page cannot look past them (owner, 2026-09-14).**
    Owner, verbatim: "don't keep data for longer than 2 weeks. only data in the last two
    weeks is ever relevant, beyond that is useless. remove any features that allow looking
    at data older than 2 weeks. Just to give it a grace period and mitigate boundary
    conditions, it is fine to keep a day or two extra of data."
    (Not the Trajectory "Retention" normalisation of #17 — that is a chart axis. This
    entry is about deleting data.)

    MY READING, not the owner's words — if it is wrong, this paragraph is what to change;
    the quote stands either way. "Two weeks" on the PAGE is the newest TWO WEEKLY RESETS
    per region (`RETENTION_RESETS = 2`, scripts/retention.py; applied once, in
    `build_site_data.apply_retention`), because a reset is the unit the page buckets by and
    a flat day-count would slice a reset in half and leave a ragged third chip. That is 7.00
    to just under 14.00 days of wall clock per region depending where the region sits in its
    own week, and the page PRINTS the span it actually holds (US 13.6 d / EU 13.1 d on
    2026-09-15) rather than the round number. A hard ceiling of 15 days from the wall clock
    (`RETENTION_MAX_AGE_DAYS`, 14 + one day of grace) sits on top, because the reset cut is
    anchored to the DATA (so an outage cannot blank the page) and a long stall would drag it
    backwards. "A day or two extra" lives on DISK: the journals, the committed seed, the
    keystone map and the Raider.IO journal keep 16 days (`RETENTION_DISK_DAYS`) measured
    back from the NEWEST ROW ON DISK, never from the clock — strictly wider than anything
    the page can want, in a stall too. The alternative reading — a flat 14 days regardless
    of reset — is defensible; it would always show a partial third bucket and was not taken.

    Rules that fall out, all pinned by tests:
    - ONE dating rule everywhere: only a run DATED before the cut is ever refused, dropped
      or set aside. Undated and implausibly dated rows are KEPT and counted apart — a
      missing field must never be able to delete data (a parser bug must not become loss).
    - The cut is decided per RUN (modal known region, ties toward keeping), never per row:
      a roster is never split across the boundary.
    - Nothing is silent (#33): the page renders `payload.retention` on every build — the
      policy, the span held per region as of the anchor, the lag, a STALE flag when the
      newest run held is older than the ceiling, this build's set-aside counts, undated
      parses, the two measurements NOT limited to the window (player rating is a Raider.IO
      season total; talent trees are the whole retained gear journal), and any outage notes
      older than the window. Every window in the builder binds to the same constant.
    - Removed under it: the All season / Last month / Prev month / Last 2 months presets,
      the Custom weeks chips, the "Last vs prev month" quick compare, the Pulse season
      sparkline, every "whole season" caption. "Everything kept" (the no-filter chip) stays
      because it is the only selection that reaches undated parses.
    - Disk deletion is one-way. gear.jsonl has no copy outside the Actions cache; the
      committed seed and keystone map keep only the window from 2026-09-15 on; git history
      holds the daily seeds from 2026-08-18 to 2026-09-14 (player rows only). No history
      rewrite — sunk cost, and the owner said older data is useless.
    - The pruner (scripts/prune_journals.py) deletes only on proof of age, refuses when
      the arithmetic looks like a parser regression (> 85% would leave), when players.jsonl
      is missing, or when the anchor is > 30 days behind the clock; its first invocation is
      a dry run; the watchdog alerts on a row floor, a reset count other than 2, or STALE.

    **THE NUMBERS ARE SUPERSEDED BY THE OWNER (2026-11-28) — see #46: three weeks and three
    days.** Everything else in this entry stands as written: the quote, the reading that a
    reset is the unit, the dating rule, the per-run cut, the one-way deletion, the pruner's
    refusals, and the features removed under it (none of which #46 brings back). Two things
    in the text above are no longer true for other reasons: the page stopped printing the
    retention paragraph on 2026-11-26 (#45; the facts are in `payload.retention` and
    `build_health.txt`), and the watchdog's row floor is 50,000, not 200,000 (#46).

37. **Data refreshes are PAUSED (owner, 2026-09-28: "pause data refreshes till I tell you to start
    again.")** — until the owner says to start again, no collection runs: `refresh.yml` and
    `watchdog.yml` have their crons commented out AND `if: false` on their only job, so even a
    stray dispatch is a skipped, zero-cost run. The published site keeps serving the last build
    and its dates age visibly; the page's own retention note says what window it holds. Resume
    ONLY on the owner's word, by restoring both `schedule:` blocks, deleting both `if: false`
    lines, pushing, and dispatching `refresh.yml` once by hand (the chain restarts from there).
    Do not "helpfully" resume, and do not let a review or a follow-up undo the pause.
    SUPERSEDED BY THE OWNER (2026-09-29/30): through another session the owner said "restart data
    collection and use all quota. keep going till it is done or I tell you to pause." (2026-09-29
    09:47 IST), and told this session on 2026-09-30 that the jobs were unpaused and made 4 h
    each — that is commit bbc3bf6 (#16, "Cadence: refresh every 4 hours, every collector capped at
    70 % of the WCL quota; backfill switch removed"). That other session owns the collector state;
    this one left every workflow untouched.

38. **Trinket (and ring) pairs on the Character screen (owner, 2026-09-30).** "I need you to add
    the ability to the character screen, for me to see combinations of trinkets. So I want to know
    how many people have trinket 1 AND trinket 2 equipped, versus just what percentage have
    trinket 1 and what percentage have trinket 2. Figure out where this should fit and implement
    the feature." Built as the pooled fold-out's second reading, By trinket | By pair
    (`#cs-poolview`): Both (the AND, against the same gear-known denominator as every tile) beside
    Each (each member's own share — the "versus"), one row per pair so the column sums to 100%,
    every residual a named row, and `with #1 N%` on the rank-2 tile at rest. Two defaults the owner
    may flip, each one line: the reading resets to By trinket on a spec switch; the tile's `with #1`
    prints with no floor, 0% included. Checklist §AD; blueprint addendum 2026-09-30.
    FLOOR IS ONE (owner, same day: "for pairs, reduce the minimum n to 1. it is still useful to see
    if even one person is using a trinket pair."): `CS_PAIR_MIN=1`; a pair's members come from the
    unfiltered tally, so a pair of two rare trinkets is named even where the By-trinket face (which
    keeps n≥3) folds those trinkets into "other / none".

39. **The Lightspire trinket Lab is GONE, and so is its collection (owner, 2026-09-30: "remove
    the lightspire trinket labs feature and stop any data collection for it").** Removed in one
    commit: the ⚗ Labs top-level section and the sidebar Lab card, the Spec Frame "in the light"
    row, the Character screen band line, tile foot and fold-out sub-line, the procs sidecar loader
    and every `beam*` function and its CSS; the builder's `procs_sidecar` and `site/procs.json.gz`;
    the collector `scripts/fetch_procs.py`, `scripts/procs_spec.py`, the two `diag_lightspire*.py`;
    the refresh workflow's Drain mode step, the trinket launch in the background collectors and the
    drain-done marker; `data/procs_drain.json`; the pruner's `procs.jsonl` / `procs_failed.txt`
    handling. The static page pins moved from `test_procs.py` to `scripts/test_site_contract.py`.
    The ⚗ LAB_FEATURES manifest itself stays (the tuning projection and "Since latest tuning"
    still live in it). Not resurrected without the owner's word; the blueprints stay as history
    under a REMOVED banner. Leftover `procs.jsonl` / `procs_failed.txt` in the Actions cache are
    inert: nothing reads, prunes or ships them.

40. **A two-day 30-minute burst under the 70% cap (owner, 2026-10-07 23:09 IST: "over the next 2
    days, keep refreshing every 30 minutes, starting now. adhere to the 70% wcl quota maximum.")**
    Done as a time-boxed `burst` block in `data/cadence.json` (`every_minutes: 30`, `until:
    2026-10-09T17:45:00Z`) that `scripts/cadence.py` turns into `period_min`; every refresh arms the
    timer that many minutes after its own start and re-reads the file, so the 4-hour cadence resumes
    on its own when `until` passes. `quota_fraction` stays 0.70 — the governor measures it against
    the account's live spend, so the burst cannot pass the cap however many runs it makes. Earlier
    the same day the owner asked for two one-off force refreshes at the full quota (dispatched with
    `quota_fraction=1.0`; they spent 4,118 and 5,582 points — the cap was never the limit).

41. **A three-day 15-minute burst (owner, 2026-10-14 07:21 IST: "refresh the data and keep
    refreshing every 15 minutes for the next 3 days.")** The same `burst` block as #40, now
    `every_minutes: 15`, `until: 2026-10-17T02:00:00Z`; the cap stays the standing 70% (#40, the
    owner's own ceiling) — nothing in this request lifted it. A refresh was dispatched at once and
    the chain arms itself from there; the 4-hour cadence resumes on its own at `until`.

42. **Hourly cadence, standing (owner, 2026-10-25 20:56 IST: "run every hour so you can get the
    max out of the 70% quota.")** `data/cadence.json` every_hours 1 (was 4 since 2026-09-30),
    quota_fraction unchanged at 0.70; watchdog EVERY_HOURS 1 / STALE_SUCCESS_MIN 120 / ALERT 300.
    The reason, in the owner's framing: the cap is per hour, so hourly runs spend up to the same
    12,600 in every window — the only lever that drains the backlog without touching the cap.
    Cadence runs stop at the ceiling when the reset is more than 8 minutes away (the next window
    is the next slot's) and carry a 45-minute wall clock. Supersedes the "4 hours or so" of #40's
    source instruction; the 70% rule (#40, #41) stands.

43. **A dungeon's damage level must not move a spec's figure (owner, 2026-11-13: "the DPS for
    assassination rogue shows as much higher than sub, for almost any key level, including archon
    mode. however, archon (with high keys enabled or not), shows either sub rogue as higher on
    average, median or 85%ile or the same as assassination ... investigate this and see if there is
    something to fix.")** Cause: statistics pooled across dungeons. Since the 2026-10-27 Subtlety
    nerf the same rogues play Assassination in Ruby Life Pools, the highest-damage dungeon, and
    Subtlety elsewhere, so the pooled figure compared a Ruby Life Pools number with an
    eight-dungeon number. The adjustment removes the dungeon's damage level only: a spec played
    mostly in one dungeon is still measured mostly there, and is named for it. Standing rules
    that follow:
    (a) every DPS figure is **dungeon-adjusted** by default (`state.dnorm`, the ⚖ chip): each parse
    × the average dungeon's par ÷ its own dungeon's par at its key level, through the single
    accessor `dpsAt`. A new consumer of DPS reads `dpsAt`, never `R.dps`, and marks its caption
    with ⚖ (section heads carry the bare mark, `dsfxA` gives the per-spec mark, off for a spec
    whose role has no factors); the logged figure stays one tick away and beside the adjusted one
    in the tooltip and the Spec Frame. A par counts only when its median is known to within 4% (95%, at
    least 30 parses); a key level without one in every dungeon borrows the nearest level that has,
    and a role with no such level (healers on that day) **stays as logged and says so**. Only DPS
    is adjusted: Top Comps' Strength, margins and deaths are pooled, and the caption says so.
    (b) the **Archon replica** reads its percentiles off each kept parse counted once in every
    dungeon in view (`dnSpread`), because its level is the thing checked against archon.gg; a
    change to that recipe is a change to what the owner compares with archon.gg and needs the
    owner's word.
    (c) **key level is NOT adjusted** and nothing may start adjusting it silently: the Data Table
    prints each spec's average key (in Archon mode its key floor and the share of its parses the
    floor keeps) and the note prints what a level is worth. Standardising key level as well
    re-ranks evenly played specs by 4-10% and is the owner's decision, not made here.
    QUALIFIED 2026-12-13 (#52): a comparison of two PERIODS holds the key mix equal (Compare:
    Time and Pulse). A period selected alone, and every comparison between specs, is still
    not adjusted for key level.
    (d) a spec whose largest dungeon share is at least 2.5× an even split (never under 35%, never
    over 80%) is **named for it** on its bar and under its Spec, with the same read there and
    elsewhere, never hidden and never dropped.
    (e) **DPS is damage ÷ the fight clock**, the figure Warcraft Logs ranks; the builder must not
    recompute it on the keystone clock (which adds 15 s per party death).

44. **A spec's talent trees show that spec's talents, and a build can be exported (owner,
    2026-11-21: "when looking at the talent build for devourer fel scarred, the talent build
    seems to have weird formatting - it seems wider than other specs like rogue. fix this. also
    add a button to export talents for a selected talent build.")** Cause: the panes are drawn
    from the union of talents a spec's players took, and a record carries the spec Warcraft Logs
    gives the player. 15 of 274,007 records held another spec's talents under the label, and one
    such record puts that spec's whole tree, and a third hero tree, on screen. Six specs were
    drawn that way (Devourer, Beast Mastery, Devastation, Restoration Shaman, Vengeance,
    Protection Warrior). Standing rules that follow:
    (a) a talent is drawn for a spec **only if the game shows it to that spec**, and a hero tree
    only if the spec's own hero selector offers it (`fetch_traits.py` reads the game's own
    tables; `vis` in `data/trait_geometry.json`). What is left out is **counted**
    (`talents.foreign_nodes`, `talents.foreign_specs` in `build_health.txt`), never dropped in
    silence. A class talent the game shows a spec stays on its tree even when none of its
    players took it. On a hero tree two specs share, the other spec's node is left out where
    this spec has its own at the same place. Every node left out is counted, also one the game
    gives a spec without showing it (Restoration Druid has one): a combat log does not list
    those for the spec, so one that turns up came with a mislabelled record. Without the game tables the document is built as before and says how many
    specs it could not judge (`talents.unjudged_specs`); the absence of the table is never read
    as "nothing is hidden".
    (b) the game's tables are read **at the live retail build**. Asked without a build, the
    tables' site answers with its newest build of any product, which on the day was the public
    test realm. A build staged for background download is **not** the live build either: it is
    listed under the live product, with a higher version, for up to six days before a patch.
    The cache records the build; every hourly run asks for the live build and re-reads the
    trees when it has moved; a refresh that lost its nodes, or that would take a spec's hero
    selector away, is refused and the cache stays. The refreshed file rides the collector's
    cache to the next run and is used only when it is newer than the committed one.
    (c) **export** hands over the game's own import string, written by the builder for every
    listed build from its logged talents (`talent_string.py`). It is **never guessed**: a tree
    that is not a loadout of the spec gets no string and no button, and the count and reason are
    in `build_health.txt` (`builds.import_strings`, `builds.import_strings_refused`). The page
    says "copied" only when the clipboard took the string; otherwise it shows the string,
    selected, under a line that names the build, and no chip moves. The button works from the
    keyboard. The footnote names the game build the strings stand on and speaks for the build
    on screen: one without a string is said to have none.
    (d) the encoder is held against **strings the game itself exported** (160, four per spec,
    `scripts/fixtures/talent_strings.json`), not against itself. After a patch that changes a
    class tree those strings are for the old tree: `test_talent_string.py` says how many it did
    not run, and `collect_talent_vectors.py` collects new ones.

45. **The page explains nothing (owner, 2026-11-26: "there is a ton of text above the overview
    that is completely useless. examine the UI for all of these places you've placed
    informational text that no one cares about. this is my site, I already know how what works.
    clean it all up. only leave something if it is particularly relevant and important or
    because it is information I have asked you to display in the past.")** 296 pieces of prose
    were decided on over every screen and mode: 154 removed, 81 cut down to the number they
    carried, 61 kept. Standing rules that follow:
    (a) **No sentence that explains** how a statistic, a control, a mode, the collection, the
    retention or the method works. Not above the Overview, not in the sidebar, not under a
    chart or a table, not after a section head, not in the footer, not as a prose line in a
    tooltip, and not as a notice that only confirms a click.
    (b) **What the page still says:** a number that qualifies a figure, where the figure is
    (n=, a count, a share, "N of M shown", a spec's dungeon share, a key floor, the B side's
    parse count and medians under a compare); the state a section reflects (lens · period ·
    keys · timed · ⚖); and something abnormal right now (a sampled payload, an outage inside
    the window, stale or late data, ⚖ ticked with nothing to adjust, a sidecar that did not
    load, a control that refused and why).
    (c) This **overrides my own earlier reading** of #32, #33 and #36, where "a cap is printed
    where the number is" had grown into paragraphs on coverage, retention and method. The
    owner asked for missing data to be fixed and for numbers to carry their counts; the
    paragraphs were mine. The counts stay, the paragraphs are gone, and what they described is
    in `build_health.txt`.
    (d) Before any new sentence goes on the page it must pass (b). `test_site_contract.py`
    holds what was removed in three ways: 43 named blocks pinned absent; a list of every prose
    fragment the cleanup took out of a string or out of the static markup
    (`scripts/fixtures/removed_prose.json`, 365 phrases); and a limit on every static text
    node (60 characters) and static hover title (120). Measured: putting back any one of the
    removed texts fails the suite for 151 of the 152 that can be tested that way. A NEW
    sentence built in script is not caught by anything, so it has to be judged against (b) by
    whoever writes it.
    (e) Hover titles (`title=""`): the ones that carried a recipe or a method were removed or
    cut to their numbers with the rest (the ⚔ Archon chip's recipe; the Data Table headers
    p-spread, Key floor and Dungeon mix; the ⚖ chip and the ⚖ mark in section heads; the Avg
    key header; the dungeon-share tags; Everything kept). Every other title is as it was,
    since a title shows only on a resting cursor. The ⚖ chip's title is where the dungeon
    factors can still be read.
    (f) **A number cut out of a sentence keeps its own name.** When a sentence is shortened to
    its figure, the label beside the figure comes from the code that names that statistic
    (`dpsLabel()` for a figure read at the lens), never retyped. The first cut typed "median
    DPS" over the gear compare's per-item-level figure, which is the lens read: at p85 it
    printed 11.5% under "median" where the median gap was 13.7% (the build of 08:37 UTC).

46. **THREE WEEKS OF DATA (owner, 2026-11-28: "start keeping 3 weeks of data (+3 days to
    accomodate resets)").** This replaces the two weeks of #36 in its numbers and nothing else.

    MY READING, not the owner's words — if it is wrong, this paragraph is what to change; the
    quote stands either way. It follows #36's reading step for step. "Three weeks" on the
    PAGE is the newest THREE WEEKLY RESETS per region (`RETENTION_RESETS = 3`): this reset,
    last reset and the one before it. That is 14.00 to just under 21.00 days of wall clock
    depending where a region sits in its week: about 15 days on a Thursday, 21 only in the
    last hours before a reset. "+3 days" is what is KEPT: disk holds 21 + 3 = 24 days
    (`RETENTION_DISK_DAYS`) measured back from the newest row, the same place #36 put the
    owner's "day or two extra" (14 + 2). The page's wall-clock ceiling sits one day inside
    disk, 23 (`RETENTION_MAX_AGE_DAYS`), and binds only after collection has stalled for more
    than two days. THE OTHER READING, which I did not take and which the owner may have
    meant: at least 21 days on the page at all times. That is four resets (21 to 28 days) and
    is one constant away; the owner was told this in the report of 2026-11-28.

    What follows from it:
    - EVERY KEPT RESET HAS A PERIOD CHIP. The page gained "2 resets ago" beside "This reset"
      and "Last reset", for A and for B, so two complete resets can be compared for the
      first time. `test_site_contract.py` fails if the policy keeps a reset the page cannot
      select. This is a preset in the existing list, NOT the Custom weeks chips of #36,
      which stay retired with the month presets, the season sparkline and the "whole season"
      captions: three weeks makes none of them meaningful and the owner asked for none.
    - "START KEEPING" MEANS FROM NOW. The days the 16-day prune had already removed are not
      bought back: `summaries_done.txt` remembers every run ever fetched, so widening the
      window costs no quota for them, and the 70% cap (#40, #42) was not touched. What IS
      bought, once: listed runs of those days that were never fetched (about 63 on the first
      widened run, all but one older than the page's cuts and so never shown; checklist
      282). The disk
      number went first (06e0c74, 04:21 UTC) so that the prune due that afternoon could not
      cut a further 20 hours. On the day, the oldest reset was whole for CN and KR and short
      by 29 hours for US and 16 for EU; it is whole for each at its next reset (1 and 2
      December) and disk reaches its full 24 days on 5 December.
    - WHILE THE OLDEST RESET IS PART-FILLED THE PAGE SAYS SO, in the period note of the main
      page, with the hours per region: only while period A or B reads that reset, only for
      regions the Region filter holds, and never under Archon. The Character screen reads
      period A and does not repeat it. This is an abnormal state
      with a number, which #45(b) keeps; it prints nothing once the journals have grown in.
      It is measured from the instant the journals begin (`retention.HELD_FROM`), not from
      the oldest row held: the collector buys the few runs of the pruned days it had never
      fetched, and those sit a week before the data starts.
    - THE TRUST GATE DID NOT MOVE. Its reference pool was "every kept row", which a third
      week would have grown by two thirds, loosening the gate on every view (11 groups on
      the default Overview instead of 7). The reference is fixed at the newest two resets.
    - THE ⚖ ADJUSTED FIGURES MOVED A LITTLE, AND THAT IS LEFT. The dungeon par table uses
      every kept row, so the third reset changed default adjusted figures by up to about 0.3%
      with no row of the selection changed (two specs swapped ranks 4 and 5 on Last reset;
      measured on a two-reset and a three-reset build of the 27 November seed). More rows make a better par, and a par is not a threshold like the trust
      gate. As-logged figures did not move. The owner was told.
    - COMPARE: TIME NEVER SHOWS A PERIOD AGAINST ITSELF. Period B used to default to last
      reset whatever A was, and the period chips wrote A and B with nothing looking, so one
      click could put both on the same reset and every badge read +0.0%. The rule: a B the
      owner picks (a B chip, the quick chip) stands while it is not A's period; any other B
      is the reset next to A, the one before it or, for the oldest, the one after it; a B
      chip naming A's period is refused and says so; with one reset holding data Compare
      does not switch on. `test_retention_warn.py` walks every sequence of up to four
      clicks (checklist 289, 290).
    - SEPARATE 14-DAY NUMBERS THAT DID NOT MOVE, because each is its own decision: the Archon
      replica's window (`ELITE_DAYS`, the recipe the owner compares with archon.gg, #43(b));
      the bundle quota gate and the bundle backfill (`execution.QUOTA_DAYS`,
      `backfill.WINDOW_DAYS`). One consequence the owner was told: the replica used to read
      everything the page held, because two resets were never more than 14 days; it now
      reads the newest 14 of up to 21, so its figures shifted on the day with no change to
      its recipe.
    - THE WATCHDOG'S FLOORS WERE STALE AND ARE RECALIBRATED. `MIN_ROWS` and the seed's
      `SEED_FLOOR` were 200,000, set when the window held about 800k rows. Play fell off and
      the healthy two-reset page published 95,755 to 196,119 rows, so issue #28 "Refresh stalled" stood open
      from 2026-11-18 to 2026-11-28 and the false reason was in all 107 of its comments. 37 of them
      also carried a true one, failed Pages deploys from 21 to 26 November, which went unread
      for the noise (checklist 276, 281; this entry first said "nothing wrong"). Both are 50,000 now:
      a floor for an emptied journal, not a gauge of volume. `EXPECT_RESETS` is 3 and
      `test_watchdog_probe.py` ties it to `scripts/retention.py`, which nothing did before.
    - The payload is gzipped at this size (above 8 MB), so the site serves `data.json.gz`
      again; nothing reads the plain form's absence as a fault.

47. **PATCH 12.1.7 (owner, 2026-12-05: "update all the code to match the latest patch, including
    any changes to the omnium folio or other things").**

    MY READING, not the owner's words. "Match the latest patch" means: find everything in the
    code and the committed data that depends on the game's version, bring what is stale up to
    12.1.7, and say what was checked and needed nothing. It does not, by itself, order a new
    feature. The Omnium Folio is named because it is what the patch changed; the dashboard
    held nothing about it before, so there was nothing of it to update.

    What follows from it (fleet/checklist.md, section AO):
    - THE PATCH MOVED NO FIGURE THE PAGE SHOWS. No class, talent, dungeon, timer, item level,
      enchant or embellishment changed, and measured damage at the same key and dungeon is
      within 0.6% of the week before. (It renamed one item on the page; see FIXED.) So the
      page says nothing about the patch (#45: a sentence only qualifies a figure with a
      number or reports something abnormal now).
    - NO ENTRY IN `data/tuning_patches.json`. That file is for class tuning; an entry would
      have hidden nine rows in ten by default.
    - FIXED: the names fetcher read the game tables from the 12.2 test realm (14 crafted ids
      that are not in the game) and never re-read a name, so an item the patch renamed kept
      its old one and 26 enchants had none; names now follow the live build. Fifteen enchant
      names showed raw client codes. The Asian weekly reset was an hour early in the code,
      and the page now takes the reset table from the payload instead of keeping a copy.
    - THE OMNIUM FOLIO WAS NOT COLLECTED, AND I DID NOT START COLLECTING IT UNASKED (the owner
      asked for it the same day: #48, which also corrects the costs below). Warcraft Logs
      does not put a player's runes in the table the collector reads. Two more requests per
      run would give, for every player: the stat rune and a defensive rune (buff events,
      about 2 points), and the core rune, whether they run the new Critical Mass, Echoes,
      and the Folio's damage (damage events, 5 to 6 points as measured, less with
      Lingering's ticks left out). At 65 to 80 new runs an hour that is 300 to 650 points
      on about 3,000, under the cap of 12,600. The Folio's damage was 0.1% to 0.9% of a
      damage dealer's in the keys sampled. Three runes, the new Empowerment among them,
      leave no trace in a log. Why I asked instead of building it: it is per-fight event
      data, a new request per run and a new panel. The Spec Frame's design puts that "out
      of scope without a separate decision" (fleet/feature_specframe.md), the flask column
      that needed such a fetch was dropped by the owner (fetch_data.batch_query), and the
      trinket Lab's collection was removed on the owner's word (#39). Put to the owner in
      the report of 2026-12-05.
    - FOUND AND LEFT FOR THE OWNER: Pulse and Compare pool key levels, so a week with more
      +23s reads as specs "Surging". Key level is the owner's to decide (#43c). Put to the
      owner in the same report. ANSWERED 2026-12-13 (#51) and done (#52).

48. **THE OMNIUM FOLIO, COLLECTED AND SHOWN (owner, 2026-12-05: "please get the folio information
    and display it where appropriate").** The owner's answer to what #47 put to them.

    MY READING, not the owner's words. "Get the folio information": collect, for every player of
    every run from now on, which runes the log shows. "Display it where appropriate": where the
    page already shows what a spec's players run, which is the Character screen (gear, enchants,
    talents). Not the Overview, the Data Table, Pulse or Trajectory, and not the Spec Frame's
    rail, which is full at 1920 and reads no build data.

    What I decided, and why (fleet/checklist.md, section AP):
    - A FOURTH TAB, "Folio", ON THE CHARACTER SCREEN: one table built like Enchants. One row per
      node a log can show (Core, Defensive, Stat, Amplifier, Critical Mass): the most-run rune,
      its share of the Folio-known parses in the lens window, its n, the others behind the
      expander. Its own tab because its known count is not the gear's, and the tab row is
      where the screen prints "n known". No tab at all while there is no sidecar.
    - NO FLOOR (#27): a share prints with its n at any n. In the first days most specs have a
      handful of Folio-known parses in a window; they are shown, with their n.
    - A ROW IS HEADED BY THE MOST-RUN NAMED RUNE, AND THE RESIDUAL IS LISTED LAST BEHIND THE
      EXPANDER (the gear tiles' rule, from the owner's "20% are showing as other/none. fix
      this" of 2026-08-30), WITH TWO EXCEPTIONS the page review forced. A node none of whose
      runes anyone in the window shows is headed by "none seen", never by a rune at n=0. And
      the Amplifier: two of its three runes leave nothing in a log, Echoes was on one player
      of forty in the first keys measured, so its residual is a choice of its own, is worded
      "Overload, Residual Energy or none", and holds the row when it leads. The first form
      printed "Amplifier: Echoes 0.0% n=0" on nearly every spec.
    - WHAT A LOG CANNOT SHOW IS NOT GUESSED. Overload and Residual Energy only enlarge another
      rune's numbers. The ratio of Lingering's damage to the core rune's does split players
      (about 0.45, 0.9 and 1.9 in the keys sampled), but with strays at 0.7 and 1.7, so it is
      not shown as a rune. The raw numbers are stored, so the question can be reopened.
    - "NONE SEEN" IS NOT "NOT TAKEN": a rune that never fired in a key is not in its log. The
      residual's wording carries that; nothing else is said (#45).
    - RAW COUNTS ARE STORED, CONCLUSIONS ARE NOT. The collector writes what it saw per player;
      the builder decides which rune that means from `data/folio_runes.json`. A wrong reading
      is corrected in the builder with no run asked again (the owner's rule: no run twice).
    - FORWARD ONLY. Runs fetched before 2026-12-05 14:46 UTC have no Folio and never will. The
      first reset whose every run has one is the reset of 8 and 9 December.
    - THE FOLIO'S DAMAGE is one figure in the section head: the median share of the players'
      own damage over the Folio-known rows, with its n when smaller. Not dungeon-adjusted (a
      ratio). NOT PRINTED FOR A HEALER: against a healer's own small damage it read several
      times a damage dealer's, and the Folio's heals are not in it.
    - NAMES AND ICONS as everywhere (#11): plain names, the wowhead link on the icon, no ids.
      The rune names are in the sidecar, not in the page. The short names drop "Rune of".
    - COST, CORRECTING #47: about 1.5 points a run on top of the Summary in the collector's own
      request (2.8 together, 9.0 with the bundle), not the 7 to 8 the single-request
      diagnostics suggested. Those read each cost one request late. At 65 to 150 new runs an
      hour that is 100 to 230 points on about 3,300; the cap is 12,600 and is not approached.
    - THE FOLIO NEVER COSTS A RUN. It is asked only when the hour affords the whole queue with
      it, in the first round only, with one try per request, one batch at a time until one
      has come back with its events, and the asking stops for the hour when two batches in a
      row bring none of them or under half of eight answered runs do. It can be paused by
      committing `data/folio.paused`. A run that goes without it is lost to the Folio for
      good, and that is the accepted price of the owner's first priority, fresh runs every
      hour.
    - NOT ASKED OF THE OWNER, AND OPEN: whether a tripped Folio should also turn the workflow
      red or reach the watchdog (today: a workflow warning and `fetch.folio.tripped`).

49. **GEAR COUNTED PER ITEM LEVEL (owner, 2026-12-06: "for the items like weapons, break out
    334 vs 341 vs 344 versions into separate weapons/trinkets/armor etc. cluster 344s with
    other 344s, 341s with 341s, etc.").**

    MY READING, not the owner's words. On the Character screen's Gear tab the same item at two
    item levels is two entries, and entries of one level are shown together. "etc." means every
    slot, not only weapons.

    What I decided, and why (fleet/checklist.md, section AQ):
    - BOTH READINGS (the lean reading since 2026-12-13, #53; until then it stayed on items). A
      tile is the slot's most-worn item AT A LEVEL, with the level as a small chip beside the
      n. The Upgrade lean reading draws the same tiles with its tint and counts Lean % from
      the level columns.
      The By-pair reading stays on items: it answers "trinket 1 AND trinket 2" (2026-09-30).
    - THE FOLD-OUT HAS A LEVEL COLUMN AND OPENS SORTED ON IT, and that order is the clustering:
      one head row per level worn in the slot, the higher level first, with the share of
      gear-known players wearing any piece at that level and its n; under it the listed items
      at that level. A click on Item, Share or n gives one flat list, each row with its level;
      Level brings the clusters back. The first form kept Share as the sort and clustered
      underneath it, so a click on a header changed the indicator and moved nothing (#12,
      every table sorts): the review caught it.
    - LISTING STAYS ON THE ITEM. Which ten items are listed, the floor of three wearers,
      "N more listed" and "other / none" are decided on items, so splitting by level never
      pushes an item off the list or under the floor. A level only unlisted pieces are worn
      at still has its head row (no data hidden, #27), with no row under it.
    - THE POOLED TILES (trinkets, rings) are two ITEMS (2026-12-13, #51, mine to decide): the
      most-worn (item, level) entry, then the most-worn entry of another item id. "with #1"
      counts the players wearing both, each at the level its tile shows, and is always
      printed. Until then the second could be the first's item at another level (the literal
      reading of the request), and "with #1", which could only be 0% there, was left out.
    - NOTHING IS EXPLAINED ON THE PAGE (#45). The level is a number beside the entry.
    - ASKED AND ANSWERED 2026-12-13 (#51): the second pooled tile is another item; the lean
      reading splits by level (#53).

50. **THE FOLIO'S ONE BACKFILL (owner, 2026-12-06: asked "is the folio feature active and has it
    been backfilled?", told it had not been because that means pulling runs a second time, the
    owner answered "do the backfill.").** The single exception to "no run is ever pulled from
    Warcraft Logs twice".

    MY READING, not the owner's words. "The backfill" is what I had put to the owner: this
    reset's runs that were fetched before the collector asked for the Omnium Folio (2026-12-05
    14:46 UTC), asked once more, for the Folio alone. Not earlier resets, not the execution
    bundle, not gear.

    What I decided, and why (fleet/checklist.md, section AR):
    - THE EXCEPTION IS BOUNDED IN THE SWITCH FILE ITSELF, `data/folio_backfill.json`: `since`
      (the reset's instant per region), `before` (the moment the collector began asking),
      `until` (the next US reset, 2026-12-08 15:00 UTC). Without all three the stage is off.
    - A RUN THE LIVE COLLECTOR FETCHED WITHOUT ITS FOLIO IS NOT PART OF IT (held for the hour's
      budget, lost, tripped). The standing rule holds for those: never asked again.
    - "ONCE MORE" MEANS: one request that worked. Every run that is sent is marked. A run whose
      request did not work for it (lost, refused, answered without the events) is asked ONE
      more time, alone, and then given up. So the backfill sends a run twice at most, and the
      second time only when the first brought nothing. This is my reading of "once more"; the
      owner was not asked about the second try.
    - IT NEVER COSTS THE HOURLY RUN. After the hour's own runs; its own requests (one try,
      always with the Folio); its own clock, which is the governor's deadline while it runs;
      a reserve of 5,500 points under the ceiling of 12,600 so an hourly run that shares the
      quota window still has its hour. The cap of 70% is not touched.
    - WHAT IT COSTS THE OWNER: the hourly runs publish up to six minutes later while it runs
      (about five runs on 2026-12-06), and about 4 points a run, about 17,000 points in all.
    - WHAT IT CANNOT KNOW, written down and accepted: an hour whose cache save is lost is an
      hour whose runs are asked again.
    - NEVER AGAIN WITHOUT THE OWNER'S WORD. The switch file is deleted when it is done. A later
      backfill of anything is a new question for the owner.

51. **THE OWNER'S ANSWERS OF 2026-12-13 to six questions I had left open.** Verbatim, each after
    the question as I had put it:
    - "Should the second trinket or ring tile always be a different item from the first?" :
      "I don't care, whatever you think works better". MINE TO DECIDE: yes, a different item
      (#49, checklist AT).
    - "Should Upgrade lean also split by level?" : "yes". What I made of that yes: #53.
    - "Should a tripped Folio also alert through the watchdog?" : "I don't know what this
      means". NOT AN ANSWER. The question was mine and was put in my words, not the owner's.
      Put again in plain words in the report of that day; nothing is changed until answered.
    - "Three resets or four?" : "three". The page keeps three resets (#46). Closed.
    - "Do you want any of the 19 removed live figures back?" : "I have no idea what this
      means". NOT AN ANSWER, and again my wording. It referred to numbers that sat inside the
      explanatory text removed on 2026-11-26 (#45), such as the counts in the Coverage and
      Retention paragraphs above the Overview. The owner asked for that text to go and has not
      missed a number since. Closed as: nothing comes back unless the owner names a number
      they miss.
    - "Should Pulse be standardised for key mix?" : "sure". What I made of that: #52.
    LESSON, mine: two of six questions were unreadable to the person they were for. A question
    to the owner names the thing on the page and what would change for them, never a label
    from these notes.

52. **A COMPARISON OF TWO PERIODS HOLDS THE KEY MIX EQUAL (owner, 2026-12-13, asked "Should
    Pulse be standardised for key mix?": "sure").**

    MY READING, not the owner's words. The owner's word names Pulse. What I had found and put
    to them on 2026-12-05 (#47) was "Pulse and Compare pool key levels"; the question I then
    asked named only Pulse. I applied one rule to both places that set two periods side by
    side:
    - PULSE reads last reset at this reset's key mix: the change, the earlier rank, the word.
    - COMPARE: TIME reads period B at period A's key mix: the ghost bar, the % badge, the
      gain/loss sort, the tooltip's B column, the Data Table's B and Δ columns and the Spec
      Frame's B figures, for DPS, average deaths and Deathless %. THE OWNER WAS NOT ASKED
      ABOUT COMPARE IN THOSE WORDS, AND IT HAS A CONSEQUENCE THEY MAY NOT EXPECT: a period's
      figure as B is not what that period prints when it is selected alone (Windwalker on
      2026-12-13, +10..+24, all completed runs, p85: 394,547 alone, 436,503 as B). Said in
      plain words in the report of that day. Undone in one place if the owner says so
      (`render`: `kmixStd(A, aggregate(state.weeksB))` back to `aggregate(state.weeksB)`).

    What I decided, and why (fleet/checklist.md, section AS):
    - THE RULE is the one named in the queue since 2026-12-05: one side is the reference, and
      a parse of the other counts `reference share at its key level ÷ own share there`, per
      spec as drawn and inside the filters in force. A level the re-read side has no parse at
      hands its share to the levels on either side in proportion to how near each is, so the
      share keeps its average key (the first form gave all of it to the nearer level, the
      lower on a tie, and read Unholy +4.5% where the plain figure was -1.0%; the review
      caught it). No floor and no cap on what a parse may count (#27).
    - NOT TOUCHED: period A; every count (parses, runs, characters, the gate, "thin B"); the
      median key; ratings; a period selected alone; every comparison between specs (#43c
      stands); the Gear and Skill axes; the Archon replica (#43b); Trajectory.
    - B's "AVERAGE KEY" in the tooltip is the key B is read at (A's own when the levels
      match), because a key the figure beside it is not read at would mislead.
    - PULSE'S THIN MARK is decided on what last reset's parses count as at this reset's keys
      (25, the number unchanged), and its hover prints both numbers when they differ
      ("33 parses last reset count as 19 at this reset's key levels": Unholy on 2026-12-13
      with the minimum-characters gate at 1).
    - NOTHING ELSE NEW IS PRINTED (#45).
    - OPEN, not asked: Trajectory is left with the key mix in; under Compare nothing marks a
      period B whose weight rests on a few parses; the page has no switch for the re-read.

53. **UPGRADE LEAN COUNTED FROM THE LEVELS (owner, 2026-12-13, asked "Should Upgrade lean also
    split by level?": "yes").**

    MY READING, not the owner's words. The "yes" covers, literally: the lean reading's tiles
    and fold-outs by level, as the Share reading has them. The rest is mine (fleet/checklist.md,
    section AU). Points 1 and 3 move figures the owner reads, and were said in plain words in
    the report of that day:
    1. LEAN % IS RECOUNTED from the level columns over the parses in view, against the slot's
       baseline (`ibase`, unchanged, #34), where it was a mix of per-item rates fixed at build
       time. With a level on every row the per-item rate is not needed, and a mix of fixed
       rates cannot follow the filters. IT READS HIGHER: on the build of 2026-12-06, opening
       lens, 136 cells had a figure; higher in 82, the same in 54 (53 of them 0% both ways),
       lower in none (Assassination's head 32% then, 78% counted, on the same data).
    2. IT COUNTS PARSES in view, as the Share reading counts. `iup` was counted per character
       (fleet/blueprints/builds_tab.md 1.8).
    3. A POOLED ROW (rings, trinkets) counts a player with a piece above the line in EITHER
       socket, once, against the higher of the two baselines. The item reading pooled the
       pieces of both sockets. Assassination's trinkets on 2026-12-13: 80%, where the two
       sockets read 55% and 24%. Such a row is ranked among single slots.
    4. THE FLOORS ARE GONE where the file ships levels (40 wearers, half the slot covered, six
       cells; the `csLeanAvail` gate), in line with #27. A spec with a baseline has the
       reading (Devourer, 36 gear-known on 2026-12-06: none before, 14 rows now).
    5. No Cov column and no "lean covers" in the head.
    6. "Fixed lean %" and "Field" are not on screen whenever the file ships levels, which on
       the published site is always. They remain for a file without levels.
    7. The n column reads "n=A of W" and sorts on A. A slot without a baseline prints a dash
       and its wearers alone, and sorts last.
    8. A mark on the fold-out's Level cells: a wash on a level above the baseline, a dot
       before the baseline's number, and the hover "measured against item level N" (#13
       narrowed). First drawn as a rule under the number: under the sorted Level head that
       was two short champagne bars, the picture the owner rejected in #12. The review
       caught it before it shipped.
    The baseline hover lost "the level most wearers of this slot carry": the baseline is
    fixed over the kept resets and the count is of the view, so the clause sat beside rows
    reading above 50%; and the baseline is the slot's most common level, not a majority's.
    OPEN, not asked: whether the owner wants the two fixed per-item columns back beside the
    levels.

54. **THE TEST REALM (PTR) IS A SECOND SOURCE AGAIN (owner, 2026-12-21).**

    > "add back in a PTR toggle and start reading reports from PTR. keep the data window for
    > PTR to be one reset, however, keep data for the same period as you keep for live. read
    > as many reports as available already to populate the PTR toggle. evaluate all features
    > to see if they need changes to work with PTR. don't leave anything in a broken state."

    The sentence about the window can be read more than one way, so I said my reading to the
    owner the same day (the page opens on this reset, the two earlier resets are one click
    away, 24 days are kept) and named the other one (this reset only). The owner's answer:

    > "you should open on this reset, but keep older resets available."

    So the test realm behaves as live does: the page opens on "This reset", the three kept
    resets are in the file and one click away, and 24 days are kept on disk (#36 as widened
    on 2026-11-28). This is the owner's word, not a reading. One consequence, by the same
    rule as live and said to the owner: a week of test-realm runs leaves the page when it
    becomes the fourth reset back (the runs of 3 to 8 December do so on Tuesday 2026-12-22
    at 15:00 UTC; in a sample of 173 runs they were about 4 in 10).

    HOW FAST, AND AT WHOSE COST. I gave an estimate of about nine hours; the owner asked
    what was blocking it and said:

    > "It is fine to completely block live runs to get this feature out sooner."

    MY READING, not the owner's words: it is leave for the ROLL-OUT, not a new standing
    order. The first read of everything the test zones hold may take the live run's share
    of an hour, and I push and dispatch when the code is ready and not only after a live
    run. Once the backlog is read the test realm goes back to its standing share (8 minutes
    and 5,500 points left for the next live run; `data/ptr.json`). It does not touch the
    70 % cap (never raised without the owner's word) and it does not let a run be read
    twice. What had made the estimate long, as told to the owner: about six of the nine
    hours were the live-first rule (four hourly runs to read the backlog, pushing only
    after a live run, the test realm published one hour behind). Used once: the first read
    ran as a one-off workflow ahead of the 10:27 UTC live run, which waited 21 minutes
    (fleet/checklist.md item 356).

    THE OWNER'S OWN QUOTA (2026-12-21, mid-roll-out): "I am at 98% of my fable limit. I was
    at 3% (or lower) when this project started." They then moved the session to Opus 5.5,
    set it to its highest effort, turned ultracode on and said: "restart the agents to use
    those settings", then "paralleize as much as possible to speed up and keep highquality.
    maximize quality and minimize time." Lesson, mine: before a fan-out of agents, say
    what it will cost of the owner's own model quota, in their units, and ask when it is
    large; a day of this roll-out cost about 95 points of a weekly limit. (TAKEN BACK on
    2026-12-27, on the owner's word: #59. The lesson was mine and never their instruction.)

    "read as many reports as available already" is the owner's word for the first read of
    everything the test zones list (#50 asks for it before any backfill). It is not a word
    for reading a run a second time: no run is pulled twice here either.

    What I decided, and why (fleet/checklist.md, section AX). None of it is the owner's words:
    - WHERE THE RUNS ARE. Warcraft Logs keeps no leaderboard for a test zone, so runs are
      found by listing the zone's reports and reading each report's fights, as in July. Two
      zones are listed: the test season (64) and "Calibration Chamber (PTR)" (66), whose
      reports also hold keys of the same eight dungeons.
    - LIVE FIRST, ONCE THE BACKLOG IS READ. The test realm is collected and built AFTER the
      live site is published each hour, by a step that cannot fail the run, under the same
      70 % cap, leaving 5,500 points under the ceiling for the next live run. What the page
      shows of the test realm is what the hour before collected.
    - ITS OWN FILES. Nothing of the test realm is written where the live side reads, and
      the watchdog never sees it. A stopped test-realm collection is a warning in the run
      and lines in the test realm's own health file; it does not open the issue that emails
      the owner. (The same question about the Folio is still open, #51.)
    - ONE REGION, ONE RESET. A report's region on the test realm is its uploader's, not a
      player's, and the test realm is one realm group. Every row carries the region "PTR"
      and is put in a reset by one instant, Tuesday 15:00 UTC (the Americas' convention;
      not measured, and one number to change).
    - THE TIMER. Warcraft Logs gives no chest count on a test zone. The in-game rating of a
      run names the dungeon's timer exactly, so a run is in time when its clock is at or
      under that timer.
    - HOW IT ENDS. `data/ptr.json` with `enabled` false: nothing is read, nothing is built,
      the files leave the site and the control with them.
    - WHAT THE REAL DATA DECIDED, MINE (fleet/checklist.md items 359 to 362): runs played on the
      players' own gear were left out of the test realm (27 of 870 on the first read, at a quarter
      of the template's damage), said to the owner, who answered on 2026-12-22, asked whether they
      should count: "Count them". They count with the rest since (checklist 368). Item levels are
      withheld there; the test realm opens on the top band of keys,
      a gate of 5 with the slider's top at 48, Top Comps 1 to 3 (each slider's top the last
      position where some view still shows something; at 50 and 5 no view showed anything), the
      late-run line at 12 h, a lens window of ±25 and the Character screen's floors at 1 with
      every share's n beside it. Each is one value in the page's SOURCES table or the wrapper,
      measured on the first read.
    - THE SLIDER AT 1 SHOWS EVERY GROUP, ON BOTH SOURCES (mine, from #27: "the 'show every
      group' override widens both"). Scaled like every other setting, 1 asked a view wider
      than the default for more: on live "→ ≥ 3" with every key level, so the "N of M shown"
      chip, which sets 1 to show every group, left groups hidden (73 of 80 at the files of
      2026-12-13, DPS, hero talents split). From 2026-12-21 the slider at 1 is 1 in every
      view; every other setting scales as before. A live change, said to the owner.
    - LEFT AS THE OWNER'S RULES SAY, though the test realm strains them: the dungeon adjustment
      keeps its 4 % bracket (#43a; on the first read 3 of 7 dungeons get no par and stay as
      logged, which the page now names) and the dungeon tag on a bar keeps its rule (#43d; this
      reset is 87 % one dungeon, so every bar carries it).

55. **A PERIOD IS ANY SET OF THE KEPT RESETS (owner, 2026-12-21: "why can't I select multiple
    resets? this is a bug, fix it").** Each period chip had replaced the period with its one reset,
    unlike every other chip of the sidebar, so two resets could never be selected together. A reset
    chip now adds its reset to the period or takes it out, on live and on the test realm, for
    period A and for Compare's period B; "Everything kept" empties the period (every row the window
    holds, the undated ones too), and taking a period's last reset out lands there. What follows is
    mine: a period of several resets is named by its chips ("this reset + last reset"); under
    Compare: Time two periods are the same period when they read the same rows (while no row lacks
    a start time, every reset by its chips IS everything kept; the first build of this let Compare
    set the one against the other, and every change read +0.0%); a B chip that would make B the
    period A shows is refused ("That would make B the period A shows."); a B nobody picked goes to
    the reset next to A (before A's oldest, else after A's newest, else between A's resets), and
    when A reads every reset a B that is A's period goes to last reset, so Compare never switches
    itself off. In the Archon replica, which reads its own 14 days, period A's chips are dimmed
    and out of play, as the Compare segment is.

56. **TEXT IS NEVER DRAWN OVER TEXT, ANYWHERE ON THE PAGE (owner, 2026-12-25, with a screenshot of
    the Overview chart's Average Deaths tab: "on certain situations, the text on the bars seems to
    overlap and write over each other. here is an example, find ways to repro this, then find all
    the places it is happening then fix it, wherever it may be happening.").** A bar shorter than
    the small text inside it let that text run out of the bar and over the value printed after
    it. What follows is mine:
    - A text that does not fit its bar is printed after the value, in the page's dim ink. Where
      the row would then leave the section's body it stands on the bare track after its bar,
      when the row's tick stands far enough beyond the bar (the value stands after that tick).
      It is not drawn only where the row has no room at all: on the day's files no row from
      1380 px up, and 4 of 26,136 rows at 1280 px. Said to the owner.
    - A tick mark that stands in a bar splits it: the text stands before or after the tick. It
      is drawn over its tick only where the row has no other place for it, never left out for a
      tick alone.
    - "Wherever" is every view of the page, on live and on the test realm, in a browser as a
      reader's (its scrollbar drawn). I took it to cover text that cannot be read where it
      stands, not only two inks on one spot: text hidden under another box (a tooltip under the
      Spec Frame, a pip under its node's chip), text pushed out of its box (the top bar's second
      row, a series name past the drawing's edge), a figure eaten by an ellipsis, ink with no
      contrast on its ground.
    - Left as they are, each named to the owner: the Data Table scrolls sideways by design (15 or
      16 columns), so its edge can fall inside a column; Top Comps and the Talents trees below
      the minimum screen (#10), at 1366 and 1440 px; the tooltip, which can cover the row it
      describes (its clamp keeps its last row on the screen); the top bar's right half, which
      moves 15 px when the page's scrollbar comes or goes (the rankings to the Character screen
      at 1920x1080), as it did before: keeping the scrollbar's room always would hold it still
      and leave a bare 15 px strip beside the bar on a page too short to scroll, so it was asked
      of the owner on 2026-12-25 and done on their word the day after (#57).
    - The page's checks draw the browser's scrollbars from now on. Playwright hides them unless
      told otherwise, and a page laid out 15 px wider than a reader's is how the bar's second row
      and the rows that left the window went unseen on 2026-12-21.

57. **NOTHING IN THE TOP BAR MOVES WHEN THE PAGE'S SCROLLBAR COMES OR GOES (owner, 2026-12-26: "Fix
    bar shift", their answer to "Should the top bar stay still when the page's scrollbar
    disappears?").** The Live | PTR switch and the Compare buttons stood 15 px further right
    wherever the page was too short to scroll: the Character screen at 1920x1080. What follows is
    mine:
    - The page's scrollbar is always there (`html{overflow-y:scroll}`), so its room is always
      kept; on a page too short to scroll the browser draws it idle in that room. It was first
      done with `scrollbar-gutter:stable`, an empty strip (said to the owner with the question,
      before they chose), and changed the same day, when the owner said they read the page in
      Safari (#58): WebKit keeps such a room and paints nothing in it.
    - It holds for every page and window, not the Character screen at 1920x1080 alone: the same
      15 px came and went between that screen's own tabs, and at 2560x1440 when a section or a
      Spec Frame was opened.
    - Where the browser's own scrollbars lie over the page (a touch screen; a Mac with a
      trackpad) there is no room to keep, nothing is drawn, and nothing changes there.
    - Safari before 26.2 does not know `scrollbar-color` and draws the page's own 10 px
      scrollbar, always there too. Its track is the page's colour: a WebKit that draws without
      its compositor paints white under it (Safari does not draw that way and shows the page's
      ground there either way).

58. **THE OWNER READS THE PAGE IN SAFARI (2026-12-26: "I use Safari", their answer to "Do you read
    the page in Safari on a Mac?").** Every browser check until that day drove Chromium. What
    follows is mine:
    - What the page draws is looked at in WebKit, Safari's engine, before it ships:
      `scripts/check_webkit_page.py` for the top bar and the scrollbar's room, and the text
      check, the bar check and the figures check through `scripts/webkit_shim.js`.
    - WebKitGTK is that engine with GTK's scrollbars and FreeType's glyphs. It is not Safari on
      a Mac. What only a Mac can show is said to the owner as not seen, and asked of them when
      it matters; it is never reported as checked.
    - Safari always draws with its compositor. What WebKit paints is looked at with the
      compositor on before it is believed: the first pictures of 2026-12-26 were taken without
      it and showed a black strip and a white one that Safari would not show.
    - Which Safari, and whether their Mac always shows scrollbars, the owner has not said. Both
      engines and both scrollbar settings are held to the same rule, so the page does not
      depend on the answer.
    - On macOS 26 and later Safari paints no track for the page's scrollbar; its room shows the
      colour behind the page. The scrollbar's second colour and body's ground stay one colour.

59. **NO TOKEN COSTS IN WHAT THE OWNER IS TOLD (2026-12-27: "why do you keep telling me about the
    token costs? they mean nothing to me and I didn't ask for them.").** Said after the reports of
    2026-12-25 and 2026-12-26 had each carried the tokens a review had used. What follows is mine:
    - No count of tokens and no cost of any kind in a report, a status line or a question, unless
      the owner asks for it. This takes back the lesson I drew in #54: the owner asked about
      their limit once, on 2026-12-21, when it was nearly spent, and I made a standing rule of it.
    - I take it to cover the "points of the weekly limit" too. They were my own estimates, made
      from token counts, and the owner did not ask for those either. The owner has not said so
      in as many words.
    - The work is not made smaller for it. The owner's standing word is "maximize quality" (#54).
    - The checklist keeps what a review used where it already says so (384, 392). That is a
      record for later sessions, not something told to the owner.
