# WoW Mythic+ Performance Dashboard — Midnight Season 2

A data-collection pipeline and interactive dashboard that tracks, aggregates
and visualizes Mythic+ performance for **Midnight Season 2**, built on the
[Warcraft Logs v2 GraphQL API](https://www.warcraftlogs.com/api/docs).

```
scripts/wcl_client.py        quota-aware WCL GraphQL client
scripts/build_hero_map.py    trait-node → hero-talent mapping from SimC data
scripts/fetch_data.py        checkpointed collection pipeline → data/mythic_runs.csv.gz
scripts/execution.py         the execution bundle: five extra tables per gated run + the quota gate
scripts/build_site_data.py   packs the CSV into site/data.json (+ sidecars)
scripts/build_baselines.py   site/baselines.json.gz + site/runs/<hh>.json.gz for the Key Level Logs site
scripts/fetch_abilities.py   per-ability damage breakdown (tuning projection)
scripts/project_tuning.py    re-scores parses under an announced tuning pass
scripts/hero_from_abilities.py  recovers hero talents from the abilities cast
scripts/backfill_keystone.py    tops up keystone clock times for aged-out reports
scripts/fetch_traits.py      the game's talent trees (who sees and who is granted each node), at the live game build
scripts/talent_string.py     the game's talent import string, written from a logged talent tree
site/                        static dashboard — index.html + data.json (docs/ mirrors it)
```

## Quick start

```bash
pip install -r requirements.txt

# 1. credentials (either env vars or files under .secrets/)
export WCL_TOKEN="<bearer token>"            # or:
export WCL_CLIENT_ID="..."                   #   client-credentials flow is
export WCL_CLIENT_SECRET="..."               #   used when no token is given

# 2. build the hero-talent lookup (one-off; downloads SimC game data)
python3 scripts/build_hero_map.py

# 3. collect (checkpointed — kill/re-run any time, it resumes)
python3 scripts/fetch_data.py                # sweep → summaries → export
python3 scripts/fetch_data.py --stage status # progress at a glance

# 4. pack for the site
python3 scripts/build_site_data.py
```

`site/` is a dependency-free single-page dashboard: all filtering and
aggregation runs client-side over a compact columnar `data.json`, so it loads
fast and needs no server. `docs/` is a byte-identical mirror because GitHub
Pages serves only from the repo root or `/docs`.

## How the pipeline stays inside the API budget

The WCL client API allows **18,000 points/hour**. The pipeline maximises data
per point:

1. **`fightRankings`, not `characterRankings`.** Fight rankings return one
   entry per *run* (report code, fight ID, keystone level, duration, medal,
   score and the 5-player roster); character rankings repeat every run once
   per ranked player.
2. **One `Summary` table query per run.** A single ~1-point report query
   returns, for all five players at once: total damage done, the raw death
   events and the full combatant talent trees.
3. **GraphQL alias batching.** Rankings pages and report tables are batched
   ~10–12 sub-queries per HTTP request, so quota — not latency — is the limit.
4. **Live budget tracking.** Every response piggybacks `rateLimitData`; when
   spend approaches the cap the pipeline sleeps until the window resets.
5. **Checkpoint everything.** Rankings pages, fetched summaries and parsed
   player rows are journaled to `data/raw/` and `data/processed/`; re-running
   skips completed work.

## Scope and caveats

**Retention (owner policy, 2026-11-28: "start keeping 3 weeks of data (+3 days to accomodate
resets)"): the site holds the newest three weekly resets per region, which is 14 to 21 days
depending on the day of the week, and nothing older than 23 days; disk keeps 24 days
measured from the newest row.** (From 2026-09-14 to 2026-11-28 it was two resets, 15 days
and 16 days.) The numbers live in `scripts/retention.py`; `payload.retention` and
`build_health.txt` carry the span actually held on every build, and the page has one period
chip per kept reset; the collector refuses older runs at discovery, the
committed seed is windowed by `export()`, and `scripts/prune_journals.py` prunes the
journals (dry run first, then at most every 20 h). Nothing older exists anywhere on the
site; git history keeps the daily seeds up to 2026-09-14 only.


* **Population:** every run WCL serves through fight rankings for zone 55
  (Midnight M+ Season 2), keystone brackets 1–29 = key levels 2–30
  (bracket = key − 1). WCL caps each dungeon × bracket leaderboard at 20
  pages × 50 runs; below +10 the collector takes only the first 4 pages,
  since those leaderboards are effectively bottomless and the dashboard
  opens on +10 and up anyway.
* **This is a top-of-leaderboard sample, not a census.** The API serves the
  top runs *by score* per dungeon × key, so the dataset skews toward faster,
  higher-DPS runs. Read it as "what strong runs pull," not "the average run."
* **Unlogged runs are skipped by necessity.** A large share of ranked entries
  are Blizzard-leaderboard imports or anonymized logs with no report attached
  — there is no per-player data to fetch for them, via API or website alike.
* **Duplicate uploads are collapsed.** Several members of a group often each
  upload the same fight, so one real run arrives under multiple report codes.
  A run is identified by dungeon + key + keystone clock + exact roster.
  Start timestamps cannot be used: each uploader's report begins at a
  different moment, tens of seconds apart for the same fight.
* **Keystone timers are derived, not published.** WCL exposes no par time, so
  each dungeon's timer is inferred as the threshold separating timed from
  depleted runs on the keystone clock, snapped to the nearest 30s. Every
  derived value landing on an exact round minute is the check that it worked.
* **DPS** = per-player total damage done ÷ the fight clock (the report's own
  `totalTime`: the fight's start to its end, downtime included; it opens about
  8.4 s before the keystone timer does). It is the figure Warcraft Logs ranks:
  `scripts/diag_rogue_dps.py` read 35 runs back on 2026-11-13 and the ranked
  amount equalled damage ÷ `totalTime` for 175 of 175 players. The **keystone
  clock** (`keystone_s`) is the timer: that span less the 8.4 s, plus 15 s for
  every party death at +12 and up (5 s at +6..+11, none below). Until
  2026-11-13 the builder recomputed DPS on it, which lowered a player's DPS by
  about 0.9% for each death in the group at +18..+23 (1.35% at +12..+17, 0.5%
  at +6..+11) and read 0.6-1.3% under the ranked figure for a typical
  +18..+23 spec, and 0.3-0.9% over it below +12, where the lead-in outweighs
  the penalties; it no longer does (`build_site_data.dps_clock_note`, health
  keys `dps.*`, the payload's `dps_clock`, which the page's footer reads).
* **Dungeon-adjusted DPS (2026-11-13, on by default; the ⚖ chip in the lens
  bar switches to DPS as logged).**
  - *Why.* Damage depends on the dungeon as much as on the spec: at +22 the
    median DPS of every DPS-role parse ran from 318k in Kings' Rest to 520k in
    Ruby Life Pools. A statistic pooled across dungeons therefore ranks a spec
    on the dungeons it is *played* in. After the 2026-10-27 Subtlety nerf the
    same rogues played Assassination in Ruby Life Pools and Subtlety elsewhere
    (70% of Assassination's +19-and-up parses on the two resets the page held,
    two thirds on the 16-day export, and 71% of the Archon replica's), and the
    pooled figure read Assassination 17-21% over Subtlety while, same
    character, same dungeon, same key level, it was about 7% ahead there and
    3% behind across the other seven (16-day export: 93 and 105 pairs; the two
    resets alone give +8% and -1% on 21 and 35 pairs).
  - *Rule.* Every parse is scaled, before anything is pooled, by `mean par of
    the dungeons in view ÷ par of its own dungeon at its key level`; par is
    the median DPS of every parse of the same role in that dungeon at that key
    level (all specs, every row the page holds, whatever the filters say). One
    dungeon in view is factor 1. A cell sets a par only when its median is
    known: 30+ parses and a distribution-free 95% bracket within ±4%. A key
    level where a dungeon in view fails borrows the factors of the nearest
    level where all pass; a role with no such level stays as logged and the
    page says so; a dungeon with no par at all is left out of the average and
    named. On 2026-11-13 DPS set their own factors at +10 and +12..+23, tanks
    at six or seven levels and healers at none (a healer cell of 100 parses carried
    5-9% of noise in its factor). The ⚖ mark and the logged pair are decided
    per spec: a spec whose role has no factors carries neither.
  - *What reads it.* Everything that reads a parse's DPS (table, chart, trend,
    Pulse, lens band, gear compare, build medians), through the one accessor
    `dpsAt`. A percentile is then read in the average dungeon: the spread
    between dungeons is no longer inside it, so a p85 read 4-5% under its
    logged figure for the typical spec and a p30 2-3% over (default view, the
    builds of 13 November), while medians and averages kept their level. The
    note under the title prints that shift for the lens in use.
  - *The Archon replica* is compared with archon.gg on level, so it reads its
    percentiles off each kept parse counted once in *every* dungeon in view,
    at that dungeon's par. A spec that is played evenly then reads what the
    pooled recipe gave (the other 24 specs sat at a median of 0.998 of it,
    0.960-1.046; Spearman 0.992 over all 25) and only a lopsided mix moves:
    Assassination from 21.1% over Subtlety to 6.9%, a little over half of the
    rest being its higher key floor (+23 against +22; about 3% at an equal
    floor). Neither form has a dated check against archon.gg in this
    repository, and archon.gg cannot be fetched from the build environment.
    Its FAQ, as a search engine excerpts it, takes the High Keys sample "for
    each spec in each dungeon" and does not say how the dungeons are combined.
    A third-party copy of its 25 October table for the +7..+23 bracket tracks
    a plain all-keys p85 of this site's rows (Spearman 0.986, level +3%), not
    the replica (0.876, +21%); that bracket is not the High Keys table, and
    the rows compared start on 28 October, after that table and after the
    nerf.
  - *Key level is not adjusted.* Par rises 31% from +18 to +23, about 5.5% a
    level, so a spec whose parses sit a level higher reads about that much
    higher. The Data Table prints each spec's average key, and in Archon mode
    its key floor with the share of its parses the floor keeps; the note
    there prints the rise per level from the median key floor up. Holding key
    level equal as well would move evenly played specs by 4-10% and re-rank
    them (on the 16-day export Demonology is within 1% of Subtlety at every
    level from +16 to +22; on the two resets it reads 11% behind it in
    +18..+23, because 58% of its parses there are +18/+19 against 18%). That
    changes what every figure means and is left to the owner. One comparison
    does hold it equal: a spec against itself across time (Pulse on the
    owner's word, Compare: Time by extension; next point).
  - *What it cannot do.* The factor removes a dungeon's damage level, not how
    well a spec does there against the others, so a spec played mostly in one
    dungeon is still measured mostly there: Assassination read 3% over
    Subtlety after the adjustment where, with the dungeons counted equally at
    equal key level, it was 1.5-2% behind. Such a spec (largest share at
    least 2.5× an even split, never under 35% nor over 80%) is named on its
    bar and under its Spec, and its tooltip and Spec Frame print the same read
    there and elsewhere. Par includes the spec itself: leaving Assassination
    out of it adds 1-1.5 points to its lead in the standard view and 2.4 in
    the replica. Only DPS is adjusted: Top Comps'
    Strength, the margins and the death figures are pooled across dungeons
    (under one Strength point and a few hundredths of a death that day), and
    the Top Comps caption says so.
  - Figures above: the payload built 2026-11-13 13:05 UTC on the fight clock
    (186,430 parses, the two resets the page held), except where the 16-day
    export (28 October to 13 November) is named. The 15:40 UTC build of the
    same day read 18.3% and 3.4% in the default view, 21.3% and 6.6% in the
    replica (2.8% at an equal floor).
* **A time comparison holds the key mix equal (2026-12-13; the owner, asked
  whether Pulse should be standardised for key mix: "sure").**
  - *Why.* A spec's key mix differs from one period to the next, and DPS
    rises about 5.5% a level, so a change between two periods was partly a
    change in which keys were logged. On the build of 2026-12-13 06:34 UTC,
    +10..+24, all completed runs, p85, this reset against the last:
    Windwalker read +11.6% with an average key of 14.21 against 13.74, and
    +0.8% at an equal key mix; Retribution +8.8% and +1.1%. In the view the
    page opened on that day (+19..+24, timed) the ten specs with 100 or more
    parses on both sides moved by a median of 0.5 point and at most 2.0
    (Demonology from -1.7% to +0.3%); the mix does not always climb (ten
    specs sat higher than last reset there, sixteen lower).
  - *Rule.* One side is the reference and the other is re-read at the
    reference's key mix, per spec as drawn (with its hero talent when the
    split is on) and inside the filters in force. A parse of the re-read side
    counts `reference share of the spec's parses at its key level ÷ own share
    there`; the weights add up to that side's real parse count. A level the
    re-read side has no parse at hands the reference's share there to the
    levels it has on either side, in proportion to how near each is, so that
    share keeps its average key (a level half way between two gives each a
    half); past the end of the re-read side's ladder the share goes to its
    last level. A level only the re-read side has counts 0. The average is
    then the weighted mean and a percentile the weighted quantile: values
    ascending, each at the middle of its own weight, the first at 0 and the
    last at 1, linear in between, which with equal weights is the page's
    ordinary percentile. No parse's value changes; only how much a parse of
    one side counts in a comparison does. Every figure of a period selected
    alone, and every comparison between specs, is still unadjusted for key
    level. Equal mixes, or one key level in view, leave the side exactly as
    it was.
  - *What reads it.* The owner was asked about Pulse; Compare: Time is the
    maintainer's reading of that answer (`fleet/user_prefs.md` #52).
    **Compare: Time** re-reads period B at period A's mix:
    the ghost bar, the % badge, the gain/loss sort, the tooltip's B column,
    the Data Table's B and Δ columns and the Spec Frame's B figures, for DPS
    (average, lens percentile, the logged pair, there/elsewhere), average
    deaths and Deathless %. Period B's figure under Compare is therefore not
    what that period prints when it is selected alone (Windwalker above:
    394,547 alone, 436,503 as B). The tooltip's **Average key** of B is the
    key B is read at: equal to A's whenever A's levels sit inside B's
    ladder, and off it by what could not be matched when they do not, short
    of it where A reaches above B's ladder and past it where A reaches below
    (Fire with the minimum-characters gate at 1, 9 against 12 parses: A
    +23.0, B +21.8 as read, +20.6 its own).
    **Pulse** re-reads last reset at this reset's mix: the change, the
    earlier rank and the word. Its thin mark is decided on what last reset's
    parses count as there (the weights' sum squared ÷ the sum of their
    squares: all of them when they count alike), and its hover prints both
    numbers when the second, rounded down, is the smaller (that day with
    the gate at 1: Unholy "33 parses last reset count as 19 at this reset's
    key levels"; under 25 parses, Fire "only 12 parses last reset, counting
    as 3 ...").
  - *What stays as the period holds it.* Period A, always. Every count
    (parses, runs, characters, the minimum-characters gate and "thin B"),
    the median key, ratings, and everything with Compare off except the
    Pulse board. The Gear and Skill axes and the Archon replica are not
    re-read (the Gear axis prints each cohort's median key as its own
    qualifier). Trajectory draws each day's or reset's own level, and its
    Slope sort ranks the change in those levels with the key mix left in.
  - *What it cannot do.* There is no floor and no cap: a spec with a handful
    of parses can rest on one of them (Devastation, with the
    minimum-characters gate at 1: two parses on each side of that day's
    Pulse, moved from +11.2% to +52.3%; it is marked thin).
    Under Compare the parse counts printed are the real ones and nothing
    marks a period B whose weight rests on a few of them. Where the
    reference holds levels past the end of the other side's ladder the mix
    is brought closer, not made equal. The reference is A in Compare and
    this reset in Pulse, so with A = last reset and B = this reset the two
    read the same pair of resets from opposite ends and a thin spec can
    point one way on each. A parse that counts for several sits at the
    middle of its weight, so a heavy parse at the top of the list makes
    every percentile read lower than counting it as that many parses would
    (the top parse counting 3 among 100: p85 reads where the repeat count
    has p84.2; counting 5 among 30: p79.8). A share handed across a gap
    keeps its average key, not its DPS: the figure then leans on the few
    parses at the gap's two ends. The dungeon adjustment is applied first
    and is not part of the weights.
* **Deaths** are counted per player from the report's raw death events.
* **Hero talents** come from an offline SimulationCraft trait-tree mapping
  (`build_hero_map.py`). Parses whose log carries no combatant info arrive
  labelled `Unknown`; `hero_from_abilities.py` recovers most of them from the
  abilities they cast, since each tree grants abilities its siblings do not.

## Tuning projection

`data/tuning_patches.json` records each class-tuning pass with the UTC instant
it went live, powering the "Since latest tuning" filter. **It is empty at the
Season 2 launch** — the Aug 18 pass shipped with the season, so every recorded
run already postdates it and there is nothing to split on. Add an entry at the
top of `patches` after each future pass.

The dashboard can also project an *announced but unreleased* pass onto recorded
runs. `fetch_abilities.py` collects a per-ability damage breakdown, and
`project_tuning.py` re-scores each parse line by line against the announced
changes, shipping a per-parse multiplier so any aggregate stays exact under any
filter. Both are dormant until rules are configured: `RULES` is empty, with the
Aug 18 2026 pass kept as `RULES_AUG18_2026` for reference on the rule
vocabulary (spec auras, named abilities, set-bonus scalars, compensating auras,
time- and hero-gated hotfixes). The dashboard hides the toggle when there is
nothing to project.

## When the game patches

Checked against patch 12.1.7 on 2026-12-05 (`fleet/checklist.md`, section AO).

**Follow the game by themselves, at the live retail build** (the newest build of product `wow`
on wago.tools that is not staged for download; the list is one for the world, so for a day or
two at a patch it is ahead of the regions still waiting):

- The talent trees (`fetch_traits.py`, `data/trait_geometry.json`) are read again the hour the
  build changes, and the import strings with them.
- Item and enchant names (`fetch_names.py`) are asked once per id and kept. The hour the build
  changes, every cached name is put against the live tables: a renamed item takes its new
  name, an enchant that had none gets one, and nothing is blanked. The crafted-item list is
  the live table as read. The embellishment map is derived whole every run.
- A table asked without a build is answered from the newest build of any product, which is the
  test realm for weeks before a patch, so neither script asks without one, and neither
  believes a build older than the last it used.
- Derived from the data on every build: dungeon timers, item-level bounds, the default key
  range.

**By hand, and only when the patch touches them:**

- `data/tuning_patches.json`: a class-tuning pass, with the instant it went live per region. Not
  a content patch. An entry switches the page to rows after it by default, and it must give
  `default`: a region with no instant of its own and no `default` disappears while the filter
  is on.
- `scripts/fixtures/talent_strings.json`: when a class tree changes, `test_talent_string.py`
  says how many strings it left out (see Tests).
- `data/hero_talent_map.json` (`build_hero_map.py`): when hero trees change.
- The weekly reset table: `RESET_RULES` and `RESET_DEFAULT` in `build_site_data.py` (Americas
  Tuesday 15:00 UTC, Europe Wednesday 04:00, everything else Wednesday 23:00). The payload
  carries it and the page buckets by the payload's, so there is one copy; the page keeps the
  table as it was before 2026-12-05 only for a payload built before then.
  `test_reset_buckets.py` runs both. (`dashboard.py`, the retired Season 1 page, has its own.)
- A new season: `ZONE_ID`, `ENCOUNTERS` and `BRACKETS` in `fetch_data.py`.
- The spell lists of the execution bundle live in the addon's repository (`execution.LISTS_URL`).
- The Omnium Folio's runes, when a patch adds or changes one: the ids `scripts/folio.py` asks
  Warcraft Logs for, and `data/folio_runes.json`, which says which logged id means which rune.
  `test_folio_sidecar.py` fails while the two disagree. Raise `folio.VERSION` with any change to
  what is asked, and add the rune's icon to `site/icons`. See The Omnium Folio.

## Dashboard

* Groups by **Class / Spec / Hero Talent**, with tabs for Average and Median
  DPS, Mean − Median, Average Deaths, Deathless %, Unique Characters, Score,
  and a Trend view whose metric is selectable.
* Filters: class, spec and hero-talent multiselects, a key-level range, an
  **item level** control (one thumb over the levels that actually hold players,
  with a density strip; a two-range form is one click away), region, role, a
  **minimum unique characters** threshold that scales with the sample,
  weekly-reset and day-granularity pickers, timed-only, and a **Compare**
  axis — Off | Time (a second period) | Skill (a second percentile of the same
  parses) | Gear (a second item-level cohort of the same period, set by that
  same single thumb) — with the B side drawn as grey ghost bars and a % badge
  for A's change vs B. On the Time axis B is read at A's key mix (see Scope
  and caveats).
* Trajectory plots over **time**, **key level** or **item level** — the last
  answers how a spec scales with gear, with the key-level confound printed.
* **⚖ Dungeon-adjusted** (lens bar, on by default): DPS scaled to the average
  dungeon before pooling, see Scope and caveats. The period note prints the
  factors and what key level does inside the range; the tooltip and the Spec
  Frame keep the logged figure beside the adjusted one; the Data Table adds
  **Avg key** (or **Key floor** in Archon mode) and **Dungeon mix**, both
  sortable.
* A **Top Comps** table ranks 5-player compositions by a key-normalised
  Strength score, sortable on every column.
* The Character screen's **Folio** tab: which Omnium Folio rune the players
  around the chosen percentile run on each node, with shares and counts (see
  The Omnium Folio).
* The Character screen's **Gear** tab counts an item **per item level**: the
  344 version of a weapon, trinket or armour piece is one entry and its 341
  version another, and a slot's fold-out lists them clustered by level; its
  **Upgrade lean** reading ranks the slots by the share of players in view
  wearing a piece above the slot's usual level (see Gear by item level).

## Data dictionary (`data/mythic_runs.csv.gz`)

One row per player per run.

| column | meaning |
|---|---|
| `character`, `server`, `region` | player identity |
| `class`, `spec`, `hero_talent`, `role` | e.g. `Warlock`, `Demonology`, `Diabolist`, `DPS` |
| `dungeon`, `key_level`, `affixes` | encounter, keystone level, affix IDs (`\|`-separated) |
| `duration_s`, `keystone_s` | the fight clock (the fight's start to its end, downtime included: the DPS denominator) and the keystone clock (the timer: that span less about 8.4 s of lead-in, plus the death penalties) |
| `damage_done`, `dps` | total damage and overall DPS for the run |
| `deaths` | this player's deaths in the run |
| `item_level` | player max item level during the run |
| `score`, `medal` | WCL points/medal for the run |
| `report_code`, `fight_id`, `started_at` | provenance of the parse |
| `exec` | 1 when the execution bundle was fetched for the run, 0 when not, empty on rows older than the bundle |
| `pots`, `hs`, `deaths_chain` | potions and healthstones used; own deaths within 5 s of another party death (from the Summary; empty on older rows) |
| `kicks`, `kicks_by` | interrupts landed, and per enemy spell id (`guid:n\|guid:n`, `none` when zero); empty unless `exec` = 1 |
| `stops` | interrupts landed with anything but the spec's kick (stuns, knocks, incapacitates, silences...): the Interrupts table's per-ability breakdown minus the spec's `kick.name` in `lists.json`; 0 when fetched and none, empty when the table was not fetched or on rows older than the column (2026-09-28) |
| `dispels`, `dispels_by` | dispels landed, same shape |
| `avoid_dmg`, `def_casts` | damage taken from the dungeon's avoidable list; casts of the spec's defensives/self-heals/consumables |
| `heal_total`, `heal_over` | healing done and overhealing |

## Execution bundle and baselines sidecars

The [Key Level Logs](https://st331.github.io/keylevel_addon/) vetting site scores an
applicant's runs against this collector's population. Its contract is
`keylevel_addon/design/baselines-from-wowlogs.md`; the rule it enforces is that no run is
ever pulled from Warcraft Logs twice (§1). What this repository adds:

* **The bundle** (`scripts/execution.py`, wired into `fetch_data.py`). For a gated run the
  per-run request carries five more tables under the same alias as its Summary --
  Interrupts, Dispels, DamageTaken filtered to the dungeon's avoidable list, Casts filtered
  to the roster's defensive/self-heal/consumable kit, Healing (design doc §4, exact
  GraphQL in `execution.bundle_subquery`). They parse into the per-player columns above
  (zero-filled for a player a table omits, empty when the table was not fetched) and a
  run-level record in `data/processed/runs.jsonl` (the run's per-spell interrupt and
  dispel sums). The curated spell lists are the addon's
  `https://st331.github.io/keylevel_addon/data/lists.json`, fetched at the start of every
  refresh run with the last fetched copy, then the vendored `data/lists.json`, as fallbacks.
* **Kicks vs stops, and the lean bundle.** `kicks` is every interrupt the player landed;
  `stops` is the part of it landed with anything but the spec's kick (the Interrupts table
  names the interrupting ability per player; `lists.json` names the spec's kick, so a
  Warrior's Shockwave counts and his Pummel does not). A spec the lists know without a kick
  (Holy Priest, Restoration Druid) has every interrupt as a stop; a class the lists do not
  know at all gets `stops` empty rather than a guess. The **lean bundle** the backfill
  (`scripts/backfill.py`) asks for is the Summary + Interrupts + Dispels only -- kicks, stops
  and the healers' dispels are what the vetting site scores -- at `est_cost` 3.0 a run
  (`execution.EST_COST_BUNDLE_LEAN`) instead of the full bundle's 7.5; a backfilled row has
  `avoid_dmg`, `def_casts`, `heal_total`, `heal_over` empty. The baselines carry `stops_min`
  (per minute, better high) over the rows that carry `stops`, with `n_stops` on every cell.
* **Pausing the bundle.** Commit an empty `data/bundle.paused` (or set
  `EXEC_BUNDLE=off` in the environment) and no run gets the bundle: the Summary
  sweep, the baselines and the run store go on with what is already journaled,
  and the WCL points the bundle was spending (about 2,900 an hour while the
  cells fill) stay free for other clients. Delete the file to resume; the gate
  picks up exactly where its counts left off. `exec.paused` in the health
  lines says which state a run was in.
* **The quota gate.** A run gets the bundle only while any of its five
  (spec, dungeon, 2-level band) cells holds fewer than 100 bundled player-rows over the
  trailing 14 days (specs from the sweep roster, class-level when the ranking carries no
  spec). The counter is rebuilt from the players journal at every start, consulted per
  batch as it is submitted, and saved beside the checkpoints (`data/processed/exec_quota.json`).
  Measured on the CSV: ~4,600 of ~9,000 runs/day at key >= 10 are admitted, every cell the
  population can fill reaches its quota, rare specs stay at ~100 % coverage.
* **The cost.** +1.0 point per table per run inside the same request (6.0 warm, 6.5--8.5
  cold for the six); the governor reserves `est_cost` 7.5 for a bundled run and 2.6 as
  before for a Summary-only one. Measured at the 20-minute cadence: **+≈960 points/hour**,
  ≈11,000/hour in total; at the 4-hour cadence (below) the same work lands in the hour a
  run starts, under the standing 70 % ceiling of 12,600 -- the retention policy is untouched.
* **The sidecars** (`scripts/build_baselines.py`, run by the refresh workflow right after
  `build_site_data.py`, from the same retention-windowed frame; `site/**` deploys as before):
  `site/baselines.json.gz` (design doc §2: per spec x dungeon x level cell at three tiers,
  quantiles [5,10,25,50,75,90,95] of every measure over timed leaderboard runs, plus the
  per-dungeon priority and dispellable tables) and `site/runs/<hh>.json.gz` (§3: every run
  in the window at +10 and up, whatever its medal, in 256 shards keyed by a hash of the
  report code -- `h = (h*31 + ord(ch)) mod 256` over its first four characters, two
  lowercase hex digits, the same arithmetic as the client's `charCodeAt` form -- every
  shard written so a fetch never 404s, with the stored per-player rows; a field the
  collector did not fetch is omitted and `"exec": false` says so). Health lines
  `baselines.*` land in `build_health.txt`, sizes and the largest shard included, with a
  flag when the set is over the 40 MB budget (13 MB gzipped today with no
  bundled rows; ~27 MB projected once half the runs carry the bundle).

## The Omnium Folio

The Folio is a tree of runes outside the class talents (seven nodes since patch 12.1.7).
Warcraft Logs carries a player's runes nowhere it carries a build: not in the Summary table,
not in the talent tree. A rune is in a report only through what it does in the fight. So
since 2026-12-05 each run is asked, beside its Summary table and under the same report alias,
for two more things (`scripts/folio.py`, which lists every spell id and what it is):

* one page of events over every event type, filtered to the rune auras, the rune damage, the
  rune heals and the curse of Echoes;
* one damage table filtered to every rune's damage, which gives each player's Folio damage.

In the collector's own request of eight runs this costs about 1.5 points a run on top of the
Summary (2.8 together, 9.0 with the six-table bundle; `scripts/diag_folio_batch.py`).

* **What is stored is raw.** Counts per player, by the event's source, on the player's gear
  journal record under `folio`; the layout is in `folio.py`. Which rune a count means is
  decided in the builder from `data/folio_runes.json`, so a correction needs no run asked
  again. A player with no gear in the report gets a record for the Folio alone.
* **Forward only.** A run fetched before 2026-12-05 14:46 UTC has no record and never will:
  no run is asked twice. The same goes for a run fetched while the Folio was paused, held
  back or tripped (below).
* **The one exception: the backfill of 2026-12-06** (the owner, that day: "do the backfill.").
  DONE: it ran in five hourly runs from 11:45 to 15:46 UTC that day. 4,277 runs were waiting;
  4,267 got their Folio (21,335 player records), 10 reports were gone, none was given up, no
  run was asked more than twice; 14,028 points, never above 38.7% of the hourly limit after a
  fetch. The switch file was deleted when it finished, so the stage is not even imported and
  the rule above holds again without exception. What follows is how it worked, kept because
  the code is kept; a later backfill of anything needs the owner's word.
  The runs of the reset the Folio went live in, fetched before it, were asked ONCE more, for
  the Folio alone (`scripts/folio_backfill.py`, called at the end of the hourly Fetch step and
  only while a committed `data/folio_backfill.json` is in force). In scope is a run journaled
  OK that started at or after its region's reset instant (the file's `since`, one instant per
  region; the region is read from the export as the builder reads it, a run the export does
  not hold is judged by its listing or held to the latest instant) and before the file's
  `before` (the moment the collector began asking, 2026-12-05 14:46 UTC), whose gear records carry
  no Folio events, which is not marked in `data/processed/folio_backfill_done.txt`, and which
  was fetched BEFORE the collector asked for the Folio: a run fetched since, whatever became
  of its Folio, is left alone (it is told apart in the gear journal, where it has a record
  with gear or talents after the journal's first record that carries a Folio). Each
  is asked for the Summary and the Folio (about 2.8 points, no bundle) and gets, per player,
  ONE more gear journal line that carries the identity and the Folio and neither gear nor
  talents, so nothing that counts gear records counts a player twice; the builder and the
  gear export put that Folio onto the player's geared record.
  **Every run that is sent is marked, whatever comes back:** `OK` when the Folio's events came
  back for it, `FAILED` when its report is gone or private, `TRY` for everything else (the
  request was lost or refused, the run's answer did not come or could not be parsed, the
  events did not come, the stage was stopping). `OK` and `FAILED` are final; a run with a
  `TRY` is asked ONE more time, after every run not asked yet and alone in its request, and
  after a second `TRY` it is given up. So the backfill sends a run twice at most, and the
  second time only when the first request did not work for it. A request of several runs
  whose every report reads as gone is the request's fault (its runs are marked `TRY`; asked
  alone, a report that really is gone is `FAILED`), and a request that never left the process
  (no connection, no name, a refused token) is not a try at all.
  It runs after the hour's own runs, on what the hour left under the ceiling less the file's
  `reserve` (1,500 at least), for at most the file's `minutes`, and stops by itself: the first
  batch goes out alone and must bring the events, after any batch without them it goes one
  request at a time, two in a row without them end the hour's pass, and it does not start
  when the gear journal holds no line of at least half the runs it would ask (a journal lost
  to a fresh start: the marks are gone with it). **The reserve is what an hourly run needs**
  (5,500 in the file of 2026-12-06): a run started by hand, by the watchdog or a few seconds
  early is charged to the same quota window, and must find room for its own hour. When a
  reading shows the window has rolled under the stage, the stage ends (`stop=window`): the
  new window is the next run's. Its requests are its own (`folio_backfill.ask`, not the
  summary stage's worker): each is sent once, always with the Folio, never again plain; six
  are out at once and none waits in the pool. While it runs, its own clock (the minutes plus
  20 s) is the governor's deadline, so a server that fails, answers 429 or is at the ceiling
  ends the stage there and not at the run's 45-minute clock; a request the governor turned
  away is not marked. A failure inside it is a workflow warning,
  `fetch.folio_backfill.stop=error`, and costs the hourly run nothing. Health lines: `fetch.folio_backfill.*`
  (`candidates`, `selected`, `after_live` left alone, `sent`, `runs` and `players` that got their Folio, `tries`,
  `given_up`, `failed`, `lost_batches`, `left` still to ask, `stop` the reason the hour's
  pass ended, `points`, `wall_s`). Deleting the file, its `until` passing or
  `FOLIO_BACKFILL=off` ends it; the marks stay. What it cannot know: the marks and the gear
  lines of an hour reach the next run through the cache save at the end of the job, so an
  hour whose save is lost is an hour whose runs are asked again. Do NOT dispatch `fresh_start` while the file
  is there, and do NOT name such a file `data/backfill.json`: that is the bundle backfill's
  switch (Cadence and quota) and changes how every run is fetched.
* **What keeps it from costing the sweep anything** (all in `fetch_data.fetch_summaries`):
  a batch is marked for the Folio only when every run still unanswered fits under the hour's
  ceiling with it, each priced at what the governor reserves for a bundled run with the Folio
  (11 points) while the bundle is on, so a backlog hour marks nothing; first round only, a
  retry is asked as before, and a run fetched again for its gear is not asked for its Folio
  again; a marked request gets one try, and on a network error, a timeout, a 4xx, a 5xx, a
  reply that is not JSON or a query GraphQL refuses whole it comes back to be asked plain in
  the retry round; marked batches go out one at a time until one has come back with the
  Folio's events; when two marked batches in a row bring none of the events, or eight marked
  runs have been answered and under half brought them (a deleted or private report is in
  neither count), the stage stops asking, the batches not yet sent go out plain, it prints a
  workflow warning and writes `fetch.folio.tripped=1`, and the next hour tries again; a marked
  run is not marked FAILED on that answer unless the error is on the report itself; the parser
  cannot raise into the caller.
* **Pausing it.** Commit an empty `data/folio.paused` (or set `FOLIO=off` in the environment)
  and no run is asked for its Folio; everything else goes on. `fetch.folio.paused` says which
  state a run was in.
* **Health lines.** From the collector, as `fetch.folio.*` in `build_health.txt`: `paused`,
  `asked`, `held` (sent without it because the hour could not afford the queue with it),
  `lost_batches`, `answered` (marked runs whose request came back), `unsent` (marked, then
  sent plain because the stage had stopped asking), `tripped`, `runs` of `runs_parsed`,
  `events`, `table`, `cut`, `errors`, `players`, `players_stat`, `rows`, `stray`. From the
  builder, as `folio.*`: `rows`,
  `records`, `rows_with_record`, `rows_known`, `rows_damage_known`, `rows_cut`, `conflicts`
  (a player showing two runes of one node), `unmapped_ids` (an id the rune table does not
  name), one line of counts per node, `nodes_unseen` (a node none of whose runes any known
  row shows), `size_gz`.

## Gear by item level

The owner, 2026-12-06: "for the items like weapons, break out 334 vs 341 vs 344 versions into
separate weapons/trinkets/armor etc. cluster 344s with other 344s, 341s with 341s, etc."

* **The file.** `builds.json.gz` carries, beside each row's item per slot (`cols.it`, an index
  into the spec's vocabulary of that slot), the item's level (`cols.il`, one byte per row per
  slot, an index into the document's list `lv`; 0 = no level logged). The vocabulary stays
  keyed by item and embellishment: a slot has a few hundred items and over a thousand
  (item, level) pairs (`scripts/diag_gear_ilvl.py`), which a vocabulary column cannot hold.
  Health lines `builds.item_levels`, `_known`, `_items`, `_unnamed`.
* **The page, Share reading.** An entry is an item AT a level. A slot's tile is the most-worn
  one among the items the slot's fold-out lists (the count, then the higher level, then the
  vocabulary's order) with its level beside the name. A slot's fold-out lists the same ten
  most-worn items as before, each as the levels it is worn at. It has a **Level** column and
  opens sorted on it: the rows are then clustered under one head row per level worn in the
  slot, the higher level first, and the head row carries the share of gear-known players
  wearing any piece of the slot at that level and its n (a level only unlisted pieces are
  worn at has its head and no row under it). A click on Item, Share or n sorts the rows as one
  list, each row with its level; a click on Level brings the clusters back. Past the height
  the item table could reach, the table scrolls inside its panel under its own column heads,
  so the doll keeps its size. Which items are
  listed, the floor of three wearers, "N more listed" and "other / none" are decided on the
  item, so a level never pushes an item off the list. The two pooled tiles of the trinkets
  and of the rings are two items (the owner, 2026-12-13, asked whether the second tile should
  always be a different item: "I don't care, whatever you think works better"): over both
  sockets, among the listed items, the first is the most-worn (item, level) entry and the
  second the most-worn entry of another item, never the first's item at another level or
  under another embellishment. So "with #1" (the players wearing both, each at the level
  shown) is always printed, and the first item's other levels are in the fold-out. A pool
  with one listed item has no second tile to fill. The item reading elects its two tiles
  the same way.
* **The page, Upgrade lean reading (the owner, 2026-12-13, asked "Should Upgrade lean also
  split by level?": "yes").** Its tiles are the Share reading's tiles, item at a level, with
  the lean's tint. The figure itself is now counted from the levels: for a slot, **Lean %**
  is the share of the players in view wearing a piece of known level there whose piece sits
  above the slot's baseline (`ibase` in the file: the slot's most common level, which need
  not be a majority's, over the spec's whole tally of the kept resets; the owner, 2026-09-09: "upgrade lean should
  be slot based, not item based"). The ranking prints both counts (`n=35 of 49`), the rings
  and the trinkets are one line each (a player wearing a piece above the line in either
  socket counts once; a pair with two baselines takes the higher), and the hover of a slot
  is its baseline and nothing else ("measured against item level 334"): the baseline is
  fixed over the kept resets while the count is of the view, so a row can read above 50%
  against it. A slot without a baseline prints a dash and its wearers alone, and sorts last.
  The count is over the gear-known parses in view, as the Share reading counts (the per-item
  rates were counted per character), it follows every filter and needs no floor: there is no
  floor of 40 wearers, of half the slot covered or of six slots any more, no coverage column
  and no "lean covers" in the head, because every equipped piece has a level. Until that day
  the figure was a mix of per-item rates fixed at build time over three resets, weighted by
  the items in view. On the build of 2026-12-06 the opening lens had a figure in 136 cells:
  the count read higher in 82, the same in 54 (53 of them 0% both ways) and lower in none, by
  a median of 33 points over the 83 cells not at 0% in both (Assassination's head 32% then,
  78% counted). A pooled row counts a player with a piece above the line in either socket, so
  it reads at least what either socket reads alone (Assassination's trinkets on 2026-12-13:
  80%, the two sockets 55% and 24%). The fold-outs are the Share reading's tables by level, with the
  levels above the baseline washed and a dot before the baseline's number (on the head rows;
  on every row once the table is one list); the two per-item columns, "Fixed lean %" and
  "Field", are not drawn by level.
* **What stays on the item.** The By-pair reading of the pooled sockets counts items and
  prints no level. A slot's median level is still not printed (the owner, 2026-08-30: "I
  don't care about the ilevels for the slots"); a baseline appears only in a hover and as a
  mark on a level that is already a row.
* **A file without the level columns** (an older build), or with level columns the decoder
  cannot trust (a level listed twice, a row pointing past the list), draws the tab as it was:
  item tiles, item tables, and the lean reading from the per-item rates with its floors, every
  figure unchanged. What differs from before 2026-12-13: the second pooled tile is never the
  first's item under another embellishment, and three hovers are reworded (the second tile's
  and its "with #1", and a ranking row's, which reads "measured against item level N" and no
  more).

## The test realm (PTR)

Since 2026-12-21 (owner: "add back in a PTR toggle and start reading reports from PTR") the
game's public test realm is a **second source beside live**. It has its own collector, its own
files and its own folder on the site. Nothing of it is written where the live side reads, and
no live file is written by its code.

| | |
|---|---|
| the switch | **`data/ptr.json`**: `enabled`, the zones and the eight dungeons, the collection's `minutes` and `reserve`, whether the Omnium Folio is asked, the game-data `product` and wowhead's test environment. `enabled: false` retires the source: nothing is read, nothing is built, its files leave the site. `scripts/ptr_source.py` reads it (`read_switch`, never raises; minutes 1 to 45, a missing reserve is 5,500) |
| the paths | **`scripts/ptr_source.py`**, and nowhere else. `data/processed/ptr/` holds everything and rides the journals cache; it mirrors the repository's layout. `data/ptr/` is the committed recovery seed, six small gzip files. `site/ptr/` is what a run publishes |
| the collector | **`scripts/fetch_ptr.py`**. Warcraft Logs keeps no leaderboard for a test zone, so runs are found by listing the zones' reports (64 "Mythic+ Season 3 (PTR)" and 66 "Calibration Chamber (PTR)", which also holds keys of the same dungeons), reading the fight list of every new or grown report, and asking the Summary of every completed key **once**, with the Folio |
| the builder | **`scripts/build_ptr.py`**: the unchanged `build_site_data.build()`, with every module-level path moved onto `data/processed/ptr`. It writes `data.json.gz`, the `stats`, `builds` and `folio` sidecars, `talents.json.gz` (the test realm's own trees, read at its game build by **`scripts/fetch_ptr_traits.py`**), `icons/` (the images only the test realm has), `build_health.txt` and, last, `meta.json`. It withholds every item level; runs played on the players' own gear count with the rest (the owner, 2026-12-22) |
| the workflow | two steps of `refresh.yml`: **"Carry the test realm's files into the site"** before the upload, and **"Test realm (collect and build)"** after the deploy |

**Live first.** The test realm is collected and built AFTER the run's live site is published,
in a step that cannot fail the run (`continue-on-error`, every script ends with exit 0, the
step keeps a clock of its own). What it builds is carried into `site/ptr/` by the NEXT run, so
the page's test realm is one hour behind. `site/ptr/meta.json` is always published: with the
switch off or nothing built it says `rows: 0`.

**The cap, and the live run's share.** The collector runs under the same 70 % cap as every
client (`WCL_QUOTA_FRACTION`, the governor in `scripts/wcl_client.py`) and, of that, leaves the
switch's `reserve` under the ceiling for the next live run: 5,500 points standing, with 8
minutes of wall clock. It never sleeps for a quota window.

**The first read** of everything the zones held was done once, on 2026-12-21, by a one-off
workflow run apart from the hourly refresh (`ptr-first-read.yml`, deleted with this change), with
no reserve, on the owner's word that day: "It is fine to completely block live runs to get this
feature out sooner." It listed 1,886 reports, read their fight lists, found 1,316 uploads of
877 distinct completed keys and read 874 of them (3 reports were gone) in 241 requests, 5,532
points and 32 minutes; the live run of that hour waited 21 minutes behind it. It committed its
recovery seed, and the hourly step restored from it, so no run it read was read again.

**No run twice.** Every answer is written whole to `raw/summaries.jsonl` before it is parsed,
rows and gear reach disk before the run's marker, and a run whose answer is held is journaled
from there without a request. Markers (`state/done.txt`) are never pruned. Uploads of one run
by several members of a group are collapsed before a point is spent (same dungeon, key level
and keystone clock; a clock logged to the millisecond chains uploads whose starts lie within
15 minutes, because the uploaders' own clocks differ by up to five minutes on the test realm),
and the copy already journaled stands for the run. A key whose fight list spans less than a
minute is a broken log and is marked without a request. A request that fails whole is split:
each of its runs is asked alone, then once without the Folio; a run that cannot be answered
goes to the end of the line and never holds the others. The first read's 877 raw answers are
committed once (`data/ptr/raw.jsonl.gz`) and unpacked only into an empty raw journal.
The seed in `data/ptr/` is rewritten by every collection and committed with the daily export,
so a lost cache costs at most the runs fetched since that commit.

**The timer.** Warcraft Logs gives no chest count on a test zone. The in-game rating of a run
names its dungeon's timer exactly (over time: `320 - 15 x over / 0.4`; in time: the level's
base plus `15 x under / 0.4`), so the collector reads the timers off the ratings
(`data/ptr_pars.json` under the test realm's root: a timer stands when four in five of its
candidates agree within 1.5 s) and a run is in time when its clock is at or under the timer.
A dungeon with no timer yet has runs with no verdict.

**One region, one reset.** A report's region on the test realm is its uploader's, not a
player's, and the same key is filed under US and EU by two uploaders. Every row carries the
region `PTR` and falls into a reset by one instant, Tuesday 15:00 UTC. The page keeps the same
three resets and the disk the same 24 days as live (owner, 2026-12-21: "you should open on
this reset, but keep older resets available.").

**On the page.** A `Live | PTR` switch in the top bar, between the stretch spacer and Compare. On live it is
drawn only after `ptr/meta.json` answers with rows (one request, after the first render); on the test realm it
is drawn at once. The source is a place in the address, `?src=ptr`, never stored: a click is a full page load,
a reload or Reset filters keeps the source, and the Character screen's `#cs=` place crosses by class and spec
name (each payload numbers its specs its own way). A test-realm payload that cannot be loaded sends the page to
live. Every data file of the test realm is asked for under `ptr/`; its own icons under `ptr/icons/`, links in
wowhead's test environment. The browser tab says `PTR · ` first.

What the test realm opens on, and why (SOURCES in `site/index.html`, measured on the first read): This reset,
the top band of keys as on live (items follow the key level there, so all keys at once rank specs by their key
mix), a trust gate of 5 characters with the slider's top at 50 (above it every view is empty), Top Comps from
1 run with the slider to 5 (no comp had more than 3 runs), the late-run line at 12 h (twice the longest quiet
spell), a lens window of ±25 percentile points (±10 left most specs an empty or one-player window) and the
Character screen's floors at 1, every share with its n beside it. No untimed-runs hint (that sentence is about
live's collection), no Region filter (one region), no Archon replica (archon.gg has no test realm), no item
level anywhere. Compare: Time and Pulse print each period's leading dungeons when the two periods' mixes
differ (the test realm rotates its dungeons weekly), and the dungeon adjustment names the dungeons it leaves as
logged.

**What it does not have.** No Raider.IO rating, no execution bundle, no tuning pass, no
baselines. The watchdog, the timer and `diagnose.yml` do not know it: a stopped collection is
a warning in the run and lines in `ptr/build_health.txt`, not the issue that emails the owner.

## Cadence and quota

Since 2026-09-30 (owner: "a cadence of updating the data every 4 hours or so ... never end
up using more than 70% of my API quota") the refresh is a **timer, not a self-chain and not a
cron**, and every collector runs under one cap. Both knobs are in **`data/cadence.json`**
(`scripts/cadence.py` reads it; a missing or bad value is its default, said in the log):

```json
{"every_hours": 1, "quota_fraction": 0.70}
```

Since 2026-10-25 the period is **one hour** (owner: "run every hour so you can get the max out
of the 70% quota"): the Warcraft Logs limit is per hour and the cap is enforced against the
account's live spend, so an hourly run uses every window at the same 70% — four times the
throughput of the 4-hour cadence, which a ~20k-run backlog (from 2026-10-22) had outgrown.
Each cadence run also carries a 45-minute fetch wall clock (`FETCH_WALL_S`) and stops at the
ceiling rather than sleeping into the next window, which belongs to the next slot.

A time-boxed **`burst`** in the same file overrides the period alone: `{"burst": {"every_minutes": 30,
"until": "2026-10-09T17:45:00Z"}}` makes every run arm the timer 30 minutes after its own start
until `until`, after which the next arm is `every_hours` again with nothing to revert by hand
(`cadence.read_cadence` reports `period_min`; every run and every timer re-read the file). The
cap is untouched, and the watchdog keeps `every_hours` as its backstop throughout. First used
2026-10-07 (owner: "over the next 2 days, keep refreshing every 30 minutes, starting now. adhere
to the 70% wcl quota maximum.").

* **Every 4 hours, by timer.** Every refresh run's last step arms **`timer.yml`** for
  `every_hours` after the run's own start (`cadence.next_fire_at`), whatever the outcome short
  of a cancellation; the timer sleeps until then (`cadence.timer_wait_s`, capped at 5.5 h) and
  dispatches the next refresh, which arms the next timer. One timer sleeps at a time (its
  concurrency group cancels the previous one when a new one is armed), so a hand dispatch or a
  drain chain resets the clock to its own start. Before it dispatches, the timer stands down
  if a refresh is running or the newest one started less than a period minus 30 min ago
  (`cadence.fresh_min`), so the watchdog's revival or a hand dispatch is never doubled. It is
  a timer and **not a cron** because GitHub fired this repository's schedules 5-8 times a day
  with gaps of 2-6.5 h over 12-28 September 2026, whatever the expression asked for, and a
  freshly enabled schedule missed its first ticks; a dispatched run starts within seconds. A
  cadence run (a timer's dispatch, a hand dispatch, the watchdog's revival) dispatches **no
  successor of its own**: the "Chain the next run" step chains only while
  `data/backfill.json` is in force or an explicitly dispatched `drain` still has a backlog
  (`cadence.chain_decision`). Every run at this period sweeps deep (~2,000 points) and fetches
  ~4 hours of new runs with the bundle where the gate admits; the keystone collector runs in
  the background of the build as before.
* **Never above 70 %.** `quota_fraction` is the share of the hourly limit (18,000 points, so
  12,600) **any** process on the account may spend. `wcl_client.quota_fraction()` reads it
  whenever `WCL_QUOTA_FRACTION` is not in the environment, and `refresh.yml` passes it into
  every step that runs a client (the Cadence step -> Fetch, the background collectors)
  besides. The governor measures the ceiling against the account's **live**
  `pointsSpentThisHour`, so the sweep, the bundle, the trinket and keystone collectors and
  the owner's own lookups from the vetting site add up under the one cap; a process that
  starts with the hour already over it sleeps to the reset within its cap (8 min for Fetch,
  30 s for the collectors) or stops cleanly with what it has -- it never pushes past. Two
  details make that hold at the edges: a worker that slept for the reset **re-reads the live
  spend** before it sends anything (WCL's `pointsResetIn` under-reports by tens of seconds;
  the old hour is still being billed when the sleep ends) and sleeps again while the old hour
  is reported, at most `WCL_RESET_GRACE_S` (5 min) past the first sleep; and a process whose
  starting reading fails (the probe is retried three times) is **blind**, admitting one
  request at a time until a response brings the reading, so a blind start costs one request,
  never a wave. `scripts/test_quota_ceiling.py` drives all of it against a fake WCL. The
  health lines say what happened: `fetch.cadence.every_hours`, `fetch.cadence.quota_fraction`,
  `fetch.quota.fraction` (the ceiling the run ran under) and `fetch.quota.share_at_end` (the
  account's spend share of the limit when Fetch ended; over `quota_fraction` is the number
  that must never happen).
* **The watchdog** (`watchdog.yml`) is the backstop, on its own (throttled, hours-apart) cron:
  when no timer is sleeping and nothing is running it arms one for the last success's start
  plus a period (`EVERY_HOURS: 4`), and when no refresh has succeeded for `every_hours + 1 h`
  (`STALE_SUCCESS_MIN: 300`; alert at 540, stale data at 600) it dispatches a run itself. A
  healthy cadence never trips the second rule; a lost timer (a runner reclaimed, an arm that
  failed) is re-armed on the watchdog's next tick. Both the watchdog and the timer take the
  published site's `built=` stamp as a **second witness** next to the runs list, and act on the
  younger of the two: on 2026-09-30 the runs API answered ten days stale (newest success
  2026-09-19 while the site said built that morning), and the watchdog dispatched an extra run
  and opened the alert on it. `scripts/test_cadence.py` pins the arm step, the timer, the
  second witness and these thresholds to the file.
* **To change either knob:** edit `data/cadence.json`; for the period also edit `EVERY_HOURS`
  and `STALE_SUCCESS_MIN` in `watchdog.yml` (the test tells you if they disagree); the
  fraction needs nothing else. A `workflow_dispatch` may set `quota_fraction` for one
  deliberate run; the timer's dispatch never does. To pause everything: cancel the sleeping
  timer run, comment the watchdog's cron out and put `if: false` on both jobs (the 2026-09-28
  pause was held the same way, with the then-cron commented out).
* **The backfill switch overrides it.** A committed `data/backfill.json` with a future
  `until` (`execution.backfill_mode`, `scripts/backfill.py`) puts every run at its `share` of
  the limit instead of `quota_fraction`, admits every run to the bundle, backfills the
  window's unbundled runs after the sweep and chains runs back to back until `until`; once it
  passes (or the file is deleted) the cadence and the cap are back with nothing else to touch.
  The 2026-09-27..30 backfill's file was deleted when it finished; a future backfill is one
  file away.

## Tests

Every suite is a standalone script and prints `PASS`; no workflow runs them, so run them
before a push:

```bash
for t in scripts/test_*.py; do python3 "$t" >/dev/null; case $? in 0) echo "ok   $t";; 3) echo "SKIP $t";; *) echo "FAIL $t";; esac; done
```

`test_retention.py` (the page's window), `test_retention_fetch.py` (the collector's),
`test_prune_journals.py` (the pruner), `test_site_contract.py` (the page's static contract),
`test_builds_sidecar.py`, `test_stats_sidecar_roundtrip.py`, `test_spec_stats.py`,
`test_trait_union.py`, `test_legacy_single_pass.py`, `test_names_scan.py`,
`test_gear_parse.py`, `test_export_stream.py`, `test_quota_ceiling.py`, `test_build_entry.py`,
`test_execution_bundle.py` (the bundle's parsers on the real fixture), `test_exec_gate.py`
(the quota gate), `test_exec_wiring.py` (the request, the caller's path, export and seed),
`test_folio.py` (the Omnium Folio's request, parser and switches, and the real summary stage
driven with a faked fetch and the real client driven with scripted replies: what it marks and
reserves, the probe, the ways it stops asking, the retry that asks plain, one journal handed to the builder directly and through the export),
`test_folio_sidecar.py` (the rune table pinned and held against the request, the builder's
sidecar row for row, and the page's decoder, window slice, row model and scope line cut out of
`site/index.html` and executed under node), `test_folio_build.py` (the real `build()` twice
in a temporary copy on the export: the sidecar beside the payload it belongs to, row-aligned,
taken by the page's decoder; and a sidecar that raises costing itself, never the build),
`test_folio_backfill.py` (the Folio's one backfill: the switch, the scope by region and reset,
a mark for every run that is sent and two requests at most, the stops, the Folio-only journal
line, and that the trait union, the builder and the gear export read the journal after it as
before, with the Folio), `test_gear_levels.py`
(the Gear tab's count per item level: the decoder's level columns, the variant counts, the
tile's pick, the level clusters, the pooled sockets, the election of the two pooled tiles
and the lean counted from levels, cut out of `site/index.html` and executed under node),
`test_build_baselines.py` (cells, tiers, shards, the round trip), `test_backfill.py` (the
backfill switch and mode), `test_cadence.py` (the cadence file, the cap every client
resolves, the Chain step's decision, the cron and the watchdog threshold pinned to the file),
`test_watchdog_probe.py` (the watchdog's probe step run for real against stubbed witnesses),
`test_dps_clock.py` (the real builder run in a temporary copy on the export: the published DPS is
the collector's own column, on the fight clock), `test_dn_math.py` (the page's dungeon-adjustment
functions cut out of `site/index.html` and executed under node against a reference written from
the rule), `test_kmix_math.py` (the key-mix weights, the weighted percentile, what Compare: Time
re-reads of period B and Pulse's read of last reset, cut out of `site/index.html` and executed
under node against a reference written from the rule), `test_chart_order.py` (the Overview chart's order, ranks and gain / loss when a
group has no figure on the tab, the page's own lines executed under node), `test_retention_warn.py` (the page's part-filled-reset sentence and its Compare: Time
rule, cut out of `site/index.html` and executed under node: the sentence in four time zones,
Compare over every sequence of up to four clicks), `test_talent_string.py` (the game's talent import string: the bit layout by hand, and
160 strings the game itself exported, four per spec, reproduced character for character from the
logged talents alone), `test_talent_trees.py` (a spec's talent panes hold what the game shows
that spec, and every listed build carries its import string), `test_ptr_fetch.py` (the test realm's
collector, the real client and the live parser against a fake Warcraft Logs, `scripts/ptr_fake_wcl.py`, in
temporary trees: the sweep, the fetch, a request that fails whole, the reserve and the clock, the timers read
off the ratings, the export, the seed and its restore, and the collector as a process in a copy holding live
files of known bytes), `test_ptr_build.py` (the test realm's build wrapper in a temporary copy, every file
outside `data/processed/ptr` hashed before and after) and `test_ptr_workflow.py` (the test realm's two steps
of `refresh.yml` run under bash against stand-ins on fast clocks, the daily commit's lines and the UI-only
deploy in throwaway repositories, and where the steps sit pinned), `test_ptr_traits.py` (the test realm's talent trees read from recorded real answers, no network) and `test_ptr_page.py`, `test_ptr_page_character.py`, `test_ptr_page_overview.py` (the page's source mechanics and its test-realm settings, cut out of `site/index.html` and run under node), and the three that hold where text is placed by measure, each the page's own
functions run under node over plain objects that stand in for the page's elements: `test_chart_inlay.py` (the Overview
chart: a bar's inside text in the bar, after the value, on the bare track after a short bar or not drawn, and the
dungeon tags drawn all or none against the window), `test_trend_room.py` (Trajectory's overlay: the stack of series names, the ticks named, the room the names
take, the value axis's padding) and `test_change_strip_fit.py` (how many cards the Talents change strip shows beside
its count). The workflow tests need PyYAML, the
builder's need pandas and numpy.
`test_dn_math.py`, `test_kmix_math.py`, `test_gear_levels.py`, `test_chart_order.py`, `test_retention_warn.py`, `test_chart_inlay.py`, `test_trend_room.py` and `test_change_strip_fit.py` need node and `test_dps_clock.py` the export: without them they print SKIP and
exit with status 3, which the loop above reports as SKIP, not ok.

The 160 strings in `scripts/fixtures/talent_strings.json` stand on the talent trees of the game
build named in that file. `fetch_traits.py` re-reads the trees by itself when the live game moves
to a new build, and after a patch that changes a class tree `test_talent_string.py` no longer runs
that class's strings and says how many it left out. Collect new ones then:
`python3 scripts/collect_talent_vectors.py` (about 200 requests to Raider.IO's public profile API,
talents only, no character identity is written).

Not in the loop, because it needs a browser (Playwright with Chromium): the figures the page
PRINTS. `node scripts/check_dn_oracle.js <site URL> dump.json` walks 27 views of the published
page (nine of them Compare: Time) and writes down what it computed for every spec and what the
Pulse board holds in each, and holds the drawn Pulse changes, their hovers and the Data Table's
B column against those; `python3 scripts/check_dn_oracle.py
data.json.gz dump.json` recomputes all of it from the payload that site serves (download
`<site URL>/data.json.gz`, or `<site URL>/data.json` when the site serves that instead: the
builder ships the payload plain under 8 MB, which at three resets needs a very quiet week, and
the check reads either) and the rule (25,504 values and 777 drawn cells on 2026-12-13, 0 mismatches). It holds the dungeon factors in 32 bits, as the page does: in 64, two adjusted values that are all but equal can stand in the other order, and a key-mix weighted percentile read between them then differs by a few DPS (one figure of 26,468 on 2026-12-25). `PAGE=site/index.html` checks the working tree's page against the
live data before a push. Run it after any change to `aggregate`, `aggregateElite`, `dnFields`,
`kmixStd`, `kmixPrev` or `renderPulse`: `test_dn_math.py` and `test_kmix_math.py` cover the maths, not what
reads it.

`node scripts/check_talent_page.js <site URL>` opens the Talents tab of every spec at 1920x1080:
the three panes fit with no horizontal scroll, no spec shows more than two hero trees or a node
the talents document hides from it, and **export** on the lit build puts on the clipboard exactly
the string `builds.json.gz` holds for that build (and, with the clipboard refused, shows it
selected). Run it after any change to the tree panes, the build chips or `talents_doc`.

`node scripts/check_folio_page.js <site URL>` opens the Folio tab of every spec on the ladder
under each role at 1920x1080 and holds what it prints against `folio.json.gz`, which it
fetches and decodes itself: the tab's count, the scope line and its median, every rune's share
and n, which rune heads a node's row, the expander, the sort of each column, the wowhead link
on the icon alone, the icons. Exit status 3 when the site has no sidecar (the page must then
show no Folio tab). Run it after any change to the Folio pane, `folio_sidecar` or the rune
table.

`node scripts/check_gear_page.js <site URL>` opens the Gear tab of every spec on the ladder
under each role at 1920x1080 and holds what it prints against `builds.json.gz`, which it
fetches and decodes itself: every slot tile's item, level, share and n; the two pooled tiles
of the trinkets and of the rings, their share and their "with #1", and that the two are never
one item; in the fold-outs of the
main hand, the chest, the trinkets and the rings, each level's head row and the variants
listed under it, the residual rows, and the sort of every column; the By-pair reading (each
pair once, with the players wearing exactly those two items); in the lean reading, that every
spec with a baseline has it, that its tiles are the Share reading's, every row of the ranking
recounted from the file (baseline, both counts, share, hover, top piece, tint), that nothing
inside a tile sits elsewhere than in the Share reading, the ranking's four sorts (n both ways),
and the same four fold-outs row for row with their marks as drawn (a wash above
the baseline, a dot on it, no rule), clustered and as one list;
on a file without levels, the lean reading as item tables with their two fixed columns; that
no figure on a tile is cut and an
open fold-out's column heads stay on the screen through a sort click; that a spec with ten
gear-known parses or more has its doll. The pooled sockets are named in the check, not taken
from the page. It does all of it twice, at the lens the page opens with and with everything
kept, every key level and all completed runs, where slots have more than ten listed items
(3,277 fold-out rows, 327 ranking rows, 5,814 level cells of the lean reading, 411 By-pair
rows and 33 fold-outs past the cap on 2026-12-13). Exit status 3 when every check passed on a site whose file carries no item
levels: the page must then print none and draw the item tables, which are held against the
item counts. The site's data cannot show every rule of the lean reading (on 2026-12-13 no
pooled pair had two different baselines and no drawn slot lacked one): `python3
scripts/gear_baseline_fixture.py <builds.json.gz> <out>` writes a copy with such baselines to
serve in its place, and the check's "seen on the way" line counts the rows without a baseline
and the pooled rows with two that it met. Run it after any change to the Gear pane or to
`builds_sidecar`'s item columns.

`node scripts/check_bar_page.js <site URL>` loads the page at twenty widths from 1366 to 1920
px (1080 high), a fresh load each, on live and, where the site publishes the test realm, on
`?src=ptr`, and holds the top bar to one row at each: every control inside the bar, none over
another, none wrapping its words or cut, the Compare segment's border ending at its last button
drawn (the test realm holds its Gear button out of the segment, its width kept beside it), and the
Live | PTR switch, where it is drawn, on the Compare segment's line one gap left of it and at the
same place on live and on the test realm at each width; where the site publishes no test realm,
the switch must not be drawn at all. The browser draws its scrollbar, as a reader's does, and after
the loads the bar is walked through every second width from 1366 to 1700 px on each source: with a
lens saved (the ★ chip), without one, and without one in a browser that draws no scrollbar.
Then four windows on each source (1440x900 among them) are taken through the page beginning and
ceasing to scroll (the Data Table opened and folded, a Spec Frame and the lens popover opened and
closed, the Character screen entered, each of its tabs, and left, Compare: Time switched on and
off) and the bar must stand still: the page's scrollbar is always there, idle on a
page too short to scroll (`html{overflow-y:scroll}`), without which the bar's right half stood 15 px
further right there. On the long page of the Data Table, scrolled 400 px, the bar must stay at the
window's top and the strip under it: with the root's overflow set, an overflow on body would make
body their scroller. Two more loads stand in for a browser that does not know `scrollbar-color`
(Safari before 26.2), which draws the page's own 10 px scrollbar: with the property taken off, the
room must be those 10 px throughout and the scrollbar's track and corner the page's colour.
Narrow-width rules leave the switch its room: the ⚖ chip shows its mark alone up to 1675 px and
the wordmark up to 1560 px, a lens saved or not (one pair of widths for every reader: with a lower
pair for those without a saved lens, saving one folded the title away under the pointer). (The
rules of 2026-12-21, 1580 and 1470 px, were measured with no scrollbar drawn and no lens saved; in a
reader's browser the lens chips and the Compare segment took a second row at 1471-1478 and 1581-1590
px, and with a lens saved at 1471-1543 and 1581-1656 px.) Run it after any change to the bar.

`python3 scripts/check_webkit_page.py <site URL>` loads the page in WebKit, Safari's engine, which
the owner reads the page in (2026-12-26: "I use Safari") and the other browser checks, driving
Chromium, cannot show. Twenty-six loads in WebKitGTK, one process each: an engine that knows
`scrollbar-color` and one with it switched off (Safari before 26.2, which draws the page's own
scrollbar), the system's scrollbars always shown and lying over the page, four windows, and the
test realm where published, drawn without WebKit's compositor (18 loads) and, scrollbars always
shown, with it, as Safari always draws (8). Each takes the bar check's walk, and at every step the bar stands
where it stood, the scrollbar's room is the same number of px, and every pixel of that room, read
off the screen, is of the page's scrollbar colours; without the compositor the room of a screen
too short to scroll is the page's ground itself and a screen that scrolls shows a thumb; a room
is taken wherever scrollbars are always shown, the page's own scrollbar takes its 10 px, and the
sticky bars stay with the window on a long page. It fails on the page of 2026-12-25 (the bar
moves 21 px, or 10) and on the page as first repaired with `scrollbar-gutter:stable`, whose kept
room WebKit does not paint (16 loads of 26). Without the compositor that room is black every
time and the window's white shows under the page's own scrollbar; with it the room is the grey
of GTK's window where the page opens too short to scroll and a leftover picture of the last
scrollbar after a screen that scrolled, and the white does not show at all. WebKitGTK is WebKit
with GTK's scrollbars, not Safari on a Mac: the Mac's own scrollbar is not seen here. Needs
`xvfb-run` and a python with gi, GTK 3 and WebKit2 4.1 (apt:
`xvfb gir1.2-gtk-3.0 gir1.2-webkit2-4.1`; `WEBKIT_PYTHON=<path>` if it is not `python3.12` or
`python3`). `PAGE=site/index.html` loads the working tree's page against the site's data. About
five minutes. Run it after any change to the scrollbar's rules or to the top bar.

`PLAYWRIGHT=$PWD/scripts/webkit_shim.js node scripts/check_text_overlap.js <site URL>` runs that
check in WebKit instead of Chromium, and so for `check_bar_page.js` and `check_dn_oracle.js`, the
three checks that read `PLAYWRIGHT`: `webkit_shim.js` is the part of Playwright's API they use,
driving a WebKitGTK window (`webkit_driver.py`), with clicks, hovers and key presses sent as the X
server's own events. `WK_OFF=CSSScrollbarColor` is Safari before 26.2. It fulfils no route, so
`PAGE` and `FONTS` are not served: give it a URL that serves the page wanted. The bar check's two
stand-in loads fail there by their own premise (WebKit does not swap a running page's scrollbar for
the page's own; `WK_OFF` is that engine), and under `WK_OFF` its two walks without a scrollbar
fail by theirs (the page's own scrollbar never lies over the page): 54 of its 56 loads are the
ones to read either way. Needs what
`check_webkit_page.py` needs and `xdotool`. Run the text check this way after any change to what
the chart draws: the owner reads the page in Safari.

`node scripts/check_text_overlap.js <site URL> [probe ...]` walks the page for text drawn over
text, or cut where it cannot be read, in a browser that draws its scrollbars, on live and, where
published, the test realm. Nine probes, each of which fails on the page as it was before
2026-12-25: `chart` (the Overview chart over about 460 views at five window widths and in two windows
too tall to scroll, where the scrollbar stands idle in its room: no text over text,
no inside text wider than its bar, crossed by a tick mark where it had another place to stand, left
undrawn where its bar or the bare track before its tick holds it, or unreadable on its ground, no
row without a figure printing one, no row that widens the page),
`overlay` and `grid` (Trajectory: every metric, axis, reading and sort under four filter sets at
two widths: no text over text, every series name inside the drawing lit or not, the overlay
drawn again when fonts arrive behind the Character screen, no card's figure cut), `pulse` (the table inside its wrap), `tip` (the tooltip above an open Spec Frame), `frame`
(its mini comps table inside its block; its name, hero talent and button on one line), `jump`
(an "in K of Q" link lands Top Comps under the sticky bars), `talents` (a rank-down's pip clear of
its node's chip, the change strip's cards inside their rail, the base chip's texts readable at
rest and under the pointer) and `lean` (a row with no top piece draws its tile). A probe that
meets nothing to judge in the day's files says so and is counted as not judged, never as passed.
A stage whose page has not answered for 10 minutes (`STALL_MIN`) ends the check with CHECK FAILED
TO RUN and status 1: a stalled browser, not a finding; run it again.
It finds text over text with a detector of its own: one box per line of each text node, cut to
what its clipping ancestors let through, two boxes overlapping when both are painted at the
shared spot (glass counts as opaque). `PAGE=site/index.html` checks the working tree's page
against the site's data; `FONTS=<dir>` serves the page's two web fonts from a local copy. About
ten minutes. Run it after any change to the chart's rows, Trajectory, Pulse, the Spec Frame, the
tooltip, the Talents tab or the lean ranking, and after any change to a width, a margin or a font.
