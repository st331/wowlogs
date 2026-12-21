#!/usr/bin/env python3
"""A fake Warcraft Logs for the test realm's collector (scripts/fetch_ptr.py), and a small test realm to put
in it. Used by scripts/test_ptr_fetch.py; nothing in the pipeline imports it.

The fake stands where the network is: install(fake) puts fake.post in the place of the client's HTTP session,
so the REAL client (scripts/wcl_client.py: its governor, its retries, its deadline) and the real collector run
against it. It answers the four requests the collector sends, in the shapes Warcraft Logs returned on
2026-12-21 (scripts/diag_ptr_zone.py and scripts/diag_ptr_census.py, runs 50743015273 and 50744151894):

  the probe        { rateLimitData { ... } }
  a zone's list    aN: reports(zoneID, startTime, endTime, limit, page) { has_more_pages current_page data
                   { code startTime endTime region { compactName } } }: bounded by a report's START, not in
                   start order, a page past the end is an empty page and not an error
  fight lists      aN: report(code) { code startTime endTime region { compactName } fights(killType: All) {..} }
                   with a fight's times relative to its report's start
  Summary tables   aN: report(code) { table(fightIDs: [n], dataType: Summary) [folio: events(..) folioDmg: table(..)] }

and it keeps every request it saw (fake.requests), so a test can assert on what was asked and what was not.
rateLimitData rides in every answer; with lag=True (the default, as Warcraft Logs does) an answer's reading
does not hold that request's own cost.

A report here is a dict: {code, zone, startTime, endTime, region, fights: [...]}. A fight is the fight-list
entry as Warcraft Logs gives it; a completed key also carries "_run", what its Summary table is made from.
"""
from __future__ import annotations

import json
import pathlib
import random
import re
import struct
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAY_MS = 86_400_000

# the test season's dungeons (data/ptr.json) and the timers their rated runs named on 2026-12-21, in seconds
ENCOUNTERS = {161195: "Iron Docks", 162811: "Magisters' Terrace", 162874: "Maisara Caverns",
              112284: "Sanguine Depths", 60725: "The Stonecore", 161841: "The Underrot",
              63062: "Thraegar's Stand", 162451: "Uldaman: Legacy of Tyr"}
PARS = {161195: 1800, 162811: 2040, 162874: 1980, 112284: 1980, 60725: 1980, 161841: 1860, 63062: 1920,
        162451: 1980}
AFFIXES = [10, 9, 147]

RE_LIST = re.compile(r"(a\d+): reports\(zoneID: (\d+), startTime: (\d+), endTime: (\d+), limit: (\d+), page: (\d+)\)")
RE_FIGHTS = re.compile(r'(a\d+): report\(code: "([^"]+)"\) \{ code startTime endTime')
RE_SUMMARY = re.compile(r'(a\d+): report\(code: "([^"]+)"\) \{ table\(fightIDs: \[(\d+)\], dataType: Summary\)( folio: events)?')

GONE = "You do not have permission to view this report."


def f32(x: float) -> float:
    """A rating as Warcraft Logs returns it: a hundredth, held in a 32-bit float (384.28 -> 384.2799987792969)."""
    return struct.unpack("f", struct.pack("f", round(x, 2)))[0]


def rating_base(level: int) -> float:
    return 320.0 if level <= 10 else 335.0 if level == 11 else 365.0 + 15.0 * (level - 12)


def rating_for(level: int, keystone_ms: float, par_s: float):
    """The in-game rating of a completed key of +10 or above: 320 - 15 x over / 0.4 over the timer (305 at
    40 % over and beyond), base + 15 x under / 0.4 in time (capped at 40 % under)."""
    over = keystone_ms / 1000.0 / par_s - 1.0
    if over > 0:
        return f32(320.0 - 15.0 * min(over, 0.4) / 0.4)
    return f32(rating_base(level) + 15.0 * min(-over, 0.4) / 0.4)


def clock_over(par_s: float, rating: float) -> int:
    """The keystone clock (ms) of an over-time key that the game rates `rating` (between 305 and 320)."""
    return int(round(par_s * (1.0 + (320.0 - rating) / 15.0 * 0.4) * 1000))


def clock_in(level: int, par_s: float, rating: float) -> int:
    """The keystone clock (ms) of an in-time key of this level that the game rates `rating`."""
    return int(round(par_s * (1.0 - (rating - rating_base(level)) / 15.0 * 0.4) * 1000))


# ---------------------------------------------------------------------------------------------------------
# players and Summary tables
# ---------------------------------------------------------------------------------------------------------

# class, spec, role, hero talents (names the committed hero map knows), tier set id, the stat it stacks
SPECS = [
    ("DeathKnight", "Blood", "Tank", ["San'layn", "Deathbringer"], 2116, "Strength"),
    ("Druid", "Guardian", "Tank", ["Elune's Chosen", "Druid of the Claw"], 2118, "Agility"),
    ("Paladin", "Protection", "Tank", ["Lightsmith", "Templar"], 2123, "Strength"),
    ("Warrior", "Protection", "Tank", ["Mountain Thane"], 2128, "Strength"),
    ("DemonHunter", "Vengeance", "Tank", ["Annihilator"], 2117, "Agility"),
    ("Monk", "Brewmaster", "Tank", ["Master of Harmony", "Shado-Pan"], 2122, "Agility"),
    ("Paladin", "Holy", "Healer", ["Lightsmith", "Herald of the Sun"], 2123, "Intellect"),
    ("Shaman", "Restoration", "Healer", ["Totemic", "Farseer"], 2126, "Intellect"),
    ("Priest", "Holy", "Healer", ["Oracle", "Archon"], 2124, "Intellect"),
    ("Monk", "Mistweaver", "Healer", ["Conduit of the Celestials"], 2122, "Intellect"),
    ("Druid", "Restoration", "Healer", ["Wildstalker", "Keeper of the Grove"], 2118, "Intellect"),
    ("Evoker", "Preservation", "Healer", ["Flameshaper"], 2119, "Intellect"),
    ("Rogue", "Subtlety", "DPS", ["Trickster", "Deathstalker"], 2125, "Agility"),
    ("Warrior", "Arms", "DPS", ["Slayer"], 2128, "Strength"),
    ("Shaman", "Elemental", "DPS", ["Farseer", "Stormbringer"], 2126, "Intellect"),
    ("Mage", "Arcane", "DPS", ["Sunfury", "Spellslinger"], 2121, "Intellect"),
    ("Paladin", "Retribution", "DPS", ["Herald of the Sun", "Templar"], 2123, "Strength"),
    ("Hunter", "BeastMastery", "DPS", ["Pack Leader"], 2120, "Agility"),
    ("Warlock", "Demonology", "DPS", ["Diabolist"], 2127, "Intellect"),
    ("DemonHunter", "Devourer", "DPS", ["Annihilator", "Void-Scarred"], 2117, "Intellect"),
    ("DemonHunter", "Havoc", "DPS", ["Fel-Scarred", "Aldrachi Reaver"], 2117, "Agility"),
    ("DeathKnight", "Frost", "DPS", ["Deathbringer"], 2116, "Strength"),
    ("DeathKnight", "Unholy", "DPS", ["San'layn", "Rider of the Apocalypse"], 2116, "Strength"),
    ("Priest", "Shadow", "DPS", ["Archon", "Voidweaver"], 2124, "Intellect"),
    ("Monk", "Windwalker", "DPS", ["Conduit of the Celestials", "Shado-Pan"], 2122, "Agility"),
    ("Mage", "Frost", "DPS", ["Frostfire", "Spellslinger"], 2121, "Intellect"),
    ("Druid", "Balance", "DPS", ["Elune's Chosen"], 2118, "Intellect"),
    ("Warlock", "Affliction", "DPS", ["Soul Harvester", "Hellcaller"], 2127, "Intellect"),
    ("Evoker", "Devastation", "DPS", ["Scalecommander"], 2119, "Intellect"),
    ("Hunter", "Survival", "DPS", ["Sentinel"], 2120, "Agility"),
    ("Rogue", "Outlaw", "DPS", ["Trickster", "Fatebound"], 2125, "Agility"),
]
SERVERS = ["Fyrakk", "Iridikron", "Vyranoth", "Raszageth", "Zinfandormu", "Gorgonzormu", "XPTRTBRealm228"]
# the head piece of each class's test-realm tier set: (item id, name as the logs give it, icon file, the word
# the set's other pieces are named with); the first seven heads are the logs' own (diag_ptr_census.py), the
# rest follow their numbering
TIER_HEAD = {
    "Paladin": (281766, "Wrathful Judicator's Enshrouded Casque", "inv_helm_plate_raidpaladinworldsoul_d_01.jpg", "Wrathful Judicator's"),
    "DeathKnight": (281775, "Plaguefiend's Piercing Horns", "8172309.jpg", "Plaguefiend's"),
    "Shaman": (281784, "Locus of the Radiant Song", "8474479.jpg", "Radiant Song"),
    "Rogue": (281811, "Blacktalon Enforcer's Grim Veil", "8427344.jpg", "Blacktalon Enforcer's"),
    "Monk": (281820, "Goring Mask of the Ox's Chosen", "8470117.jpg", "Ox's Chosen"),
    "Druid": (281829, "Radiant Horns of Elune's Chosen", "8523057.jpg", "Elune's Chosen"),
    "DemonHunter": (281838, "Shivarra's Unerring Vision", "8030563.jpg", "Shivarra's"),
    "Warlock": (281793, "Hexflame Summoner's Cowl", "8301144.jpg", "Hexflame Summoner's"),
    "Priest": (281802, "Veil of the Hollow Choir", "8344901.jpg", "Hollow Choir"),
    "Hunter": (281847, "Stormfang Tracker's Crest", "8551270.jpg", "Stormfang Tracker's"),
    "Mage": (281856, "Circlet of the Sundered Ley", "8560033.jpg", "Sundered Ley"),
    "Evoker": (281865, "Crown of the Ember Brood", "8571902.jpg", "Ember Brood"),
    "Warrior": (281757, "Warhelm of the Broken Vanguard", "8160412.jpg", "Broken Vanguard"),
}
TIER_REST = [(2, "Mantle"), (4, "Chestguard"), (9, "Grips"), (6, "Leggings")]      # slot, the piece's noun
# what sits in a tier slot when the set's piece does not: test-realm items too
OFF_SET = {0: (282200, "Stonecore Delver's Helm"), 2: (282202, "Pauldrons of the Iron Tide"),
           4: (282204, "Sanguine Courtier's Vest"), 9: (282209, "Handwraps of the Cavern Mother"),
           6: (282206, "Legguards of Tyr's Legacy")}
# rings, necks and cloaks the LIVE name caches hold (data/names_items.json), so a sample has both kinds of id
LIVE_ITEMS = {
    1: [(268251, "Amulet of the Twin Fangs"), (277886, "Pendant of Venomous Vigil"), (250247, "Amulet of the Abyssal Hymn")],
    10: [(268252, "Apex Brute's Claw Ring"), (272150, "Ouroboric Signet"), (277897, "Bloodmark Signet")],
    11: [(268249, "Vile Alchemist's Band"), (272147, "Colubrine Band"), (281029, "Band of the Swarmcaller")],
    14: [(271451, "Cloak of the Jade Warlord"), (271460, "Cloak of the Consecrated Flame"), (276799, "Riftstalker's Shade Cloak")],
}
# test-realm items for the other slots: (slot, [(id, name)]); ids the live caches do not hold
PTR_ITEMS = {
    5: [(282101, "Girdle of the Calibrated Depths"), (282102, "Cord of Sundered Stone")],
    7: [(282111, "Treads of the Iron Tide"), (282112, "Stonecore Striders")],
    8: [(282121, "Bindings of the Sanguine Court"), (282122, "Magister's Runed Cuffs")],
    12: [(282301, "Vessel of Tormented Souls"), (282302, "Resonant Geode of Deepholm"), (282303, "Thraegar's Battle Standard")],
    13: [(282311, "Maisara Venom Phial"), (282312, "Titan Keeper's Failsafe"), (282313, "Bloodtide Compass")],
    15: [(282401, "Dockmaster's Riveted Cleaver"), (282402, "Spire of the Sunwell Archive"), (282403, "Fang of the Cavern Mother")],
    16: [(282411, "Aegis of the Legacy of Tyr"), (282412, "Tome of Unraveled Wards")],
}
# enchants by slot: (id, the name the logs give). 8801 is a test-realm id the live cache does not hold.
ENCHANTS = {
    0: [(8015, "Enchant Helm - Rune of Avoidance"), (8017, "Enchant Helm - Empowered Rune of Avoidance"),
        (7989, "Enchant Helm - Blessing of Speed"), (7961, "Enchant Helm - Empowered Hex of Leeching")],
    4: [(8012, "Enchant Chest - Mark of the Magister")],
    7: [(8018, "Enchant Boots - Farstrider's Hunt")],
    10: [(8020, "Enchant Ring - Thalassian Haste"), (8022, "Enchant Ring - Thalassian Versatility")],
    11: [(8020, "Enchant Ring - Thalassian Haste"), (8024, "Enchant Ring - Silvermoon's Alacrity")],
    14: [(8801, "Enchant Cloak - Calibrated Winds")],
    15: [(8036, "Enchant Weapon - Flames of the Sin'dorei"), (8038, "Enchant Weapon - Acuity of the Ren'dorei")],
}
GEMS = [(240983, "inv_12_profession_jewelcrafting_epic_gem_cut_green.jpg"),
        (240890, "inv_12_profession_jewelcrafting_rare_gem_cut_fire_green.jpg"),
        (240906, "inv_12_profession_jewelcrafting_rare_gem_cut_nature_red.jpg")]
_HERO = None


def _hero_nodes() -> dict:
    """{hero talent name: ([node ids], [entry ids])} from the committed hero map, so a fake player's tree
    resolves to a real hero talent through fetch_data.HeroResolver."""
    global _HERO
    if _HERO is None:
        m = json.loads((ROOT / "data" / "hero_talent_map.json").read_text(encoding="utf-8"))
        names = {int(k): v for k, v in m["subtree_names"].items()}
        out: dict = {}
        for node, sub in m["node_to_subtree"].items():
            out.setdefault(names[sub], ([], []))[0].append(int(node))
        for entry, sub in m["entry_to_subtree"].items():
            out.setdefault(names[sub], ([], []))[1].append(int(entry))
        _HERO = {k: (sorted(v[0]), sorted(v[1])) for k, v in out.items()}
    return _HERO


def character(i: int, rng: random.Random, role: str | None = None) -> dict:
    """One test-realm character: a name, a realm, a spec of the role asked for, a hero talent."""
    pool = [s for s in SPECS if role is None or s[2] == role]
    cls, spec, role, heroes, tier, stat = pool[rng.randrange(len(pool))]
    syl = ["ka", "zu", "mor", "el", "tha", "rin", "vex", "dro", "sha", "lun", "gri", "bal", "ny", "ox", "fen", "qui"]
    abc = "abcdefghijklmnopqrstuvwxyz"
    name = "".join(rng.choice(syl) for _ in range(rng.choice((2, 3)))).capitalize()
    if i % 23 == 5:
        name = "那笑容是夏季"[: 2 + i % 4]              # the logs hold names that are not Latin
    name += abc[i % 26] + abc[(i // 26) % 26]            # two letters of the index: no two characters share a name
    return {"name": name, "server": SERVERS[i % len(SERVERS)], "class": cls, "spec": spec,
            "role": role, "hero": heroes[i % len(heroes)], "tier": tier, "stat": stat, "seed": 1000 + i,
            "guid": 5_260_000 + i * 37}


_ICONS = None


def _live_icon(item_id: int) -> str:
    """The icon file of an item the live caches know (data/names_icons.json), as a log would name it."""
    global _ICONS
    if _ICONS is None:
        try:
            _ICONS = json.loads((ROOT / "data" / "names_icons.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ICONS = {}
    return f"{_ICONS.get(str(item_id), 'inv_misc_questionmark')}.jpg"


def _gear(ch: dict, rng: random.Random) -> list:
    """Eighteen slots as a Summary table's combatantInfo.gear gives them: every entry with the item's name,
    icon and quality, enchant names, gems, bonus ids; every item at level 324 (a test-realm template
    character's gear reads one level; its maxItemLevel is what follows the key)."""
    out: list = [{"id": 0, "slot": s, "quality": 1, "icon": "inv_axe_02.jpg", "itemLevel": 0} for s in range(18)]

    def put(slot, iid, name, icon, **kw):
        ent = {"id": iid, "slot": slot, "quality": 4, "icon": icon, "name": name, "itemLevel": 324,
               "bonusIDs": [12902, 13335, 13918, 40, 13898, 13933, 13897] if "setID" in kw else [12902, 13440, 40, 13668]}
        ent.update(kw)
        en = ENCHANTS.get(slot)
        if en and rng.random() < 0.9:
            eid, ename = en[rng.randrange(len(en))]
            ent["permanentEnchant"], ent["permanentEnchantName"] = eid, ename
        if slot in (0, 1, 10, 11) and rng.random() < 0.8:
            gid, gicon = GEMS[rng.randrange(len(GEMS))]
            ent["gems"] = [{"id": gid, "itemLevel": 295, "icon": gicon}]
        out[slot] = ent

    hid, hname, hicon, word = TIER_HEAD[ch["class"]]
    tier_slots = [0] + [s for s, _ in TIER_REST]
    worn = set(rng.sample(tier_slots, 4 if rng.random() < 0.6 else 5))
    for k, (slot, noun) in enumerate([(0, None)] + TIER_REST):
        if slot not in worn:
            iid, name = OFF_SET[slot]
            put(slot, iid, name, f"{8_600_000 + iid}.jpg")
        elif slot == 0:
            put(slot, hid, hname, hicon, setID=ch["tier"])
        else:
            put(slot, hid - k, f"{word} {noun}", f"{8_000_000 + (hid - k) * 7 % 600_000}.jpg", setID=ch["tier"])
    for slot, items in LIVE_ITEMS.items():
        iid, name = items[rng.randrange(len(items))]
        put(slot, iid, name, _live_icon(iid))
    for slot, items in PTR_ITEMS.items():
        if slot == 16 and rng.random() < 0.5:
            continue                                    # a two-hander: the off hand is empty
        iid, name = items[rng.randrange(len(items))]
        put(slot, iid, name, f"{8_600_000 + iid}.jpg")
    out[3] = {"id": 4334, "slot": 3, "quality": 1, "icon": "inv_shirt_white_01.jpg", "name": "Formal White Shirt", "itemLevel": 1}
    return out


def _talents(ch: dict, rng: random.Random) -> list:
    """About seventy nodes: the spec's own (ids of this fake, the same for every player of the spec) and the
    hero talent's (node ids of the committed hero map). Each entry as the raw answer gives it: id, rank, nodeID."""
    spec_ix = next(i for i, s in enumerate(SPECS) if s[0] == ch["class"] and s[1] == ch["spec"])
    base = 100_000 + spec_ix * 200
    picked = sorted(rng.sample(range(74), 62))
    tree = [{"id": base + k, "rank": 2 if k % 9 == 0 else 1, "nodeID": base - 20_000 + k} for k in picked]
    nodes, entries = _hero_nodes().get(ch["hero"], ([], []))
    for j, node in enumerate(nodes[:11]):
        tree.append({"id": entries[j] if j < len(entries) else 900_000 + node, "rank": 1, "nodeID": node})
    return tree


def player_details(ch: dict, actor: int, ilvl: int, rng: random.Random, bare: bool = False) -> dict:
    """A playerDetails entry. No "region": a test-realm player carries none. bare=True is a player whose
    report gave no combatantInfo (about 3 % of live rows)."""
    p = {"name": ch["name"], "id": actor, "guid": ch["guid"], "type": ch["class"], "server": ch["server"],
         "icon": f"{ch['class']}-{ch['spec']}", "specs": [ch["spec"]], "minItemLevel": ilvl, "maxItemLevel": ilvl,
         "potionUse": rng.randrange(0, 6), "healthstoneUse": rng.randrange(0, 3)}
    if bare:
        p["combatantInfo"] = []
        return p
    stats = {ch["stat"]: 9000 + rng.randrange(0, 900), "Stamina": 60_000 + rng.randrange(0, 5000)}
    for s in ("Crit", "Haste", "Mastery", "Versatility"):
        stats[s] = 800 + rng.randrange(0, 2400)
    for s, top in (("Leech", 400), ("Speed", 500), ("Avoidance", 300)):
        stats[s] = rng.randrange(0, top)
    p["combatantInfo"] = {"stats": {k: {"min": v, "max": v} for k, v in stats.items()},
                          "talentTree": _talents(ch, rng), "gear": _gear(ch, rng), "specIDs": [250 + actor],
                          "factionID": 1, "artifact": [], "heartOfAzeroth": [], "pvpTalents": [], "talents": []}
    return p


def make_table(run: dict) -> dict:
    """The Summary table of a completed key, as report.table(dataType: Summary) returns it: {"data": {...}}.
    Deterministic in the run's seed and roster, so two uploads of one run give the same players."""
    rng = random.Random(run["seed"])
    secs = run["fight_ms"] / 1000.0
    details: dict = {"tanks": [], "healers": [], "dps": []}
    damage, healing, comp, deaths = [], [], [], []
    for n, ch in enumerate(run["roster"]):
        actor = 3 + n * (2 + run["seed"] % 3)
        prng = random.Random(ch["seed"])
        p = player_details(ch, actor, run["ilvl"], prng, bare=(ch["seed"] in run.get("bare", ())))
        p["potionUse"], p["healthstoneUse"] = rng.randrange(0, 6), rng.randrange(0, 3)
        details[{"Tank": "tanks", "Healer": "healers", "DPS": "dps"}[ch["role"]]].append(p)
        per_s = {"Tank": 180_000, "Healer": 45_000, "DPS": 330_000}[ch["role"]] * (0.75 + rng.random() * 0.5)
        ident = {"name": ch["name"], "id": actor, "guid": ch["guid"], "type": ch["class"], "icon": p["icon"]}
        damage.append({**ident, "total": int(per_s * secs)})
        healing.append({**ident, "total": int((300_000 if ch["role"] == "Healer" else 40_000) * secs)})
        comp.append({"name": ch["name"], "id": actor, "guid": ch["guid"], "type": ch["class"],
                     "specs": [{"spec": ch["spec"], "role": ch["role"].lower() if ch["role"] != "DPS" else "dps"}]})
        for _ in range(rng.choice((0, 0, 0, 1, 1, 2))):
            deaths.append({**ident, "deathTime": rng.randrange(60_000, max(int(run["fight_ms"]), 120_000)),
                           "ability": {"name": "Melee", "guid": 1, "type": 1, "abilityIcon": "inv_axe_02.jpg"}})
    data = {"totalTime": run["fight_ms"], "itemLevel": run["ilvl"], "composition": comp, "damageDone": damage,
            "healingDone": healing,
            "damageTaken": [{"name": "Melee", "guid": 1, "type": 1, "abilityIcon": "inv_axe_02.jpg", "total": 9_000_000}],
            "deathEvents": sorted(deaths, key=lambda d: d["deathTime"]), "exploitDetails": [],
            "playerDetails": details, "logVersion": 17, "gameVersion": 1, "logFileDetails": ""}
    return {"data": data}


def make_folio(run: dict, fid: int) -> tuple[list, list]:
    """(events, damage table entries) as the Omnium Folio's two sub-queries return them for the run: each
    player's stat aura, the core rune's damage and heal."""
    import folio
    rng = random.Random(run["seed"] + 17)
    table = make_table(run)["data"]
    events, entries = [], []
    for role in ("tanks", "healers", "dps"):
        for p in table["playerDetails"][role]:
            aura = folio.STAT_AURAS[p["id"] % len(folio.STAT_AURAS)]
            total = 0
            for k in range(3 + rng.randrange(4)):
                events.append({"timestamp": 1000 * k, "type": "applybuff", "sourceID": p["id"], "targetID": p["id"],
                               "abilityGameID": aura, "fight": fid})
            for k in range(4 + rng.randrange(5)):
                amount = 10_000 + rng.randrange(40_000)
                total += amount
                events.append({"timestamp": 2000 * k, "type": "damage", "sourceID": p["id"], "targetID": 900 + k,
                               "abilityGameID": folio.DAMAGE[0], "fight": fid, "amount": amount, "absorbed": 0})
            events.append({"timestamp": 5000, "type": "heal", "sourceID": p["id"], "targetID": p["id"],
                           "abilityGameID": folio.HEALS[1], "fight": fid, "amount": 21_000, "absorbed": 0})
            entries.append({"name": p["name"], "id": p["id"], "guid": p["guid"], "type": p["type"],
                            "icon": p["icon"], "total": total + rng.randrange(100_000)})
    return events, entries


# ---------------------------------------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------------------------------------

def make_run(seed: int, enc: int, level: int, keystone_ms: int, rating="formula", roster=None, ilvl=None,
             fight_ms=None, bare=()) -> dict:
    """What a completed key is made from: its dungeon, level, clock and rating, and its five players."""
    rng = random.Random(seed)
    if roster is None:
        roster = [character(seed * 5 + 0, rng, "Tank"), character(seed * 5 + 1, rng, "Healer")] + \
                 [character(seed * 5 + 2 + k, rng, "DPS") for k in range(3)]
    if rating == "formula":
        rating = rating_for(level, keystone_ms, PARS[enc]) if level >= 10 else None
    return {"seed": seed, "enc": enc, "level": level, "keystone_ms": keystone_ms, "rating": rating,
            "roster": roster, "ilvl": ilvl or (380 if level >= 15 else 367),
            "fight_ms": fight_ms if fight_ms is not None else int(keystone_ms * 0.96), "bare": tuple(bare)}


def key_fight(fid: int, run: dict, start_rel_ms: int, fight_ms=None) -> dict:
    """A completed key as a fight list gives it. keystoneBonus is 0 on every test-realm key."""
    length = fight_ms if fight_ms is not None else run["fight_ms"]
    return {"id": fid, "encounterID": run["enc"], "keystoneLevel": run["level"], "keystoneAffixes": list(AFFIXES),
            "keystoneTime": run["keystone_ms"], "keystoneBonus": 0, "kill": True, "rating": run["rating"],
            "startTime": start_rel_ms, "endTime": start_rel_ms + length, "_run": run}


def wipe(fid: int, enc: int, level: int, start_rel_ms: int, length_ms: int) -> dict:
    """An abandoned key: a keystone level, no kill, no clock."""
    return {"id": fid, "encounterID": enc, "keystoneLevel": level, "keystoneAffixes": list(AFFIXES),
            "keystoneTime": None, "keystoneBonus": None, "kill": False, "rating": None,
            "startTime": start_rel_ms, "endTime": start_rel_ms + length_ms}


def plain_fight(fid: int, enc: int, start_rel_ms: int, length_ms: int, kill: bool = True) -> dict:
    """A fight that is not a keystone (the Calibration Chamber's own encounters)."""
    return {"id": fid, "encounterID": enc, "keystoneLevel": None, "keystoneAffixes": None, "keystoneTime": None,
            "keystoneBonus": None, "kill": kill, "rating": None, "startTime": start_rel_ms,
            "endTime": start_rel_ms + length_ms}


def report(code: str, zone: int, start_ms: int, fights: list, region: str = "US", end_ms=None) -> dict:
    last = max((f["endTime"] for f in fights), default=0)
    return {"code": code, "zone": zone, "startTime": int(start_ms),
            "endTime": int(end_ms if end_ms is not None else start_ms + last + 30_000), "region": region,
            "fights": fights}


def code_of(n: int, salt: int = 0) -> str:
    """A report code: sixteen letters and digits, stable for (n, salt)."""
    rng = random.Random(n * 7919 + salt)
    return "".join(rng.choice("ABCDEFGHJKLMNPQRTVWXYZabcdfghjkmnpqrtvwxyz1234679") for _ in range(16))


# ---------------------------------------------------------------------------------------------------------
# the fake
# ---------------------------------------------------------------------------------------------------------

class Resp:
    def __init__(self, status: int, body: dict, headers: dict | None = None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeWCL:
    """One account hour of Warcraft Logs over a dict of reports.

    What a test can set:
      script       a list of faults, one taken per request that is not a probe: "net" (the connection fails),
                   an int (that HTTP status; 429 comes with Retry-After 3600), None (answer normally)
      rule         a function(request) -> fault or None, asked when the script is empty
      null_pages   {(zone, page)}: that page of the list comes back null, with an error on the alias
      gone         {code: message}: the report's alias comes back null with that error ON the report
      flaky        {code}: the report's alias comes back null with an error that is not final
      no_table     {(code, fid)} or {(code, fid): message}: the report answers, its table does not, with that
                   error on the TABLE (under the report's alias)
      probe_fails  the rateLimitData probe fails (the governor stays blind)
      on_answer    a function(request) called after each answered request (to move a clock, to grow a report)
    What it records: requests (each {n, kind, aliases, query, fault}), probes, spent."""

    COST = {"page": 1.0, "fights": 1.0, "summary": 2.5, "folio": 3.3}

    def __init__(self, reports: dict, spent: float = 3300.0, limit: float = 18000.0, reset_in: float = 1800.0,
                 lag: bool = True):
        self.reports, self.spent, self.limit, self.reset_in, self.lag = reports, float(spent), float(limit), reset_in, lag
        self.requests: list = []
        self.probes = 0
        self.script: list = []
        self.rule = None
        self.on_answer = None
        self.null_pages: set = set()
        self.gone: dict = {}
        self.flaky: set = set()
        self.no_table: set = set()
        self.probe_fails = False

    # what was asked, for a test's assertions
    def of(self, kind: str) -> list:
        return [r for r in self.requests if r["kind"] == kind]

    def asked(self, kind: str) -> list:
        """Every alias of every request of the kind that was answered: list -> (zone, page, startTime, endTime,
        limit), fights -> code, summary -> (code, fid)."""
        out = []
        for r in self.of(kind):
            if r["fault"] is None:
                out.extend(r["aliases"])
        return out

    def _rate(self, reading: float) -> dict:
        return {"limitPerHour": self.limit, "pointsSpentThisHour": reading, "pointsResetIn": self.reset_in}

    def listing(self, zone: int, lo: int, hi: int) -> list:
        """The zone's reports that STARTED inside [lo, hi], in an order that is not the start's."""
        inside = [r for r in self.reports.values() if r["zone"] == zone and lo <= r["startTime"] <= hi]
        return sorted(inside, key=lambda r: zlib.crc32(r["code"].encode()))

    def post(self, url, json=None, timeout=None, **kw):
        import requests
        q = (json or {}).get("query", "")
        if "reportData" not in q:
            self.probes += 1
            if self.probe_fails:
                raise requests.RequestException("probe endpoint down")
            return Resp(200, {"data": {"rateLimitData": self._rate(self.spent)}})
        lists, fights, sums = RE_LIST.findall(q), RE_FIGHTS.findall(q), RE_SUMMARY.findall(q)
        if lists:
            kind, aliases = "list", [(int(z), int(p), int(lo), int(hi), int(lim)) for _a, z, lo, hi, lim, p in lists]
        elif fights:
            kind, aliases = "fights", [c for _a, c in fights]
        else:
            kind, aliases = "summary", [(c, int(f)) for _a, c, f, _fo in sums]
        req = {"n": len(self.requests) + 1, "kind": kind, "aliases": aliases, "query": q, "fault": None,
               "folio": [bool(fo) for *_x, fo in sums] if sums else []}
        self.requests.append(req)
        fault = self.script.pop(0) if self.script else (self.rule(req) if self.rule else None)
        if fault is not None:
            req["fault"] = fault
            if fault == "net":
                raise requests.RequestException("connection reset by peer")
            return Resp(int(fault), {}, {"Retry-After": "3600"} if fault == 429 else {})
        data, errors, cost = {}, [], 0.0
        if kind == "list":
            for alias, z, lo, hi, lim, p in lists:
                z, lo, hi, lim, p = int(z), int(lo), int(hi), int(lim), int(p)
                if (z, p) in self.null_pages:
                    data[alias] = None
                    errors.append({"message": "Internal server error", "path": ["reportData", alias]})
                    continue
                rows = self.listing(z, lo, hi)
                page = rows[(p - 1) * lim: p * lim]
                data[alias] = {"has_more_pages": len(rows) > p * lim, "current_page": p,
                               "data": [{"code": r["code"], "startTime": r["startTime"], "endTime": r["endTime"],
                                         "region": {"compactName": r["region"]} if r["region"] else None}
                                        for r in page]}
                cost += self.COST["page"] if page else 0.1
        else:
            for alias, code, *rest in (fights or sums):
                rep = self.reports.get(code)
                if code in self.gone or rep is None:
                    data[alias] = None
                    errors.append({"message": self.gone.get(code, "This report does not exist."),
                                   "path": ["reportData", alias]})
                    continue
                if code in self.flaky:
                    data[alias] = None
                    errors.append({"message": "Something went wrong while loading this report.",
                                   "path": ["reportData", alias]})
                    continue
                if kind == "fights":
                    data[alias] = {"code": code, "startTime": rep["startTime"], "endTime": rep["endTime"],
                                   "region": {"compactName": rep["region"]} if rep["region"] else None,
                                   "fights": [{k: v for k, v in f.items() if not k.startswith("_")}
                                              for f in rep["fights"]]}
                    cost += self.COST["fights"]
                    continue
                fid, with_folio = int(rest[0]), bool(rest[1])
                fight = next((f for f in rep["fights"] if f["id"] == fid and "_run" in f), None)
                if fight is None or (code, fid) in self.no_table:
                    why = self.no_table.get((code, fid)) if isinstance(self.no_table, dict) else None
                    data[alias] = {"table": None}
                    errors.append({"message": why or "Unable to compute the table for this fight.",
                                   "path": ["reportData", alias, "table"]})
                    continue
                run = fight["_run"]
                node = {"table": run["table"] if "table" in run else make_table(run)}
                cost += self.COST["summary"]
                if with_folio:
                    events, entries = make_folio(run, fid)
                    node["folio"] = {"data": events, "nextPageTimestamp": None}
                    node["folioDmg"] = {"data": {"entries": entries, "totalTime": run["fight_ms"]}}
                    cost += self.COST["folio"]
                data[alias] = node
        reading = self.spent
        self.spent += cost
        req["cost"] = cost
        body = {"data": {"reportData": data, "rateLimitData": self._rate(reading if self.lag else self.spent)}}
        if errors:
            body["errors"] = errors
        if self.on_answer:
            self.on_answer(req)
        return Resp(200, body)


def install(fake: FakeWCL):
    """Put the fake where the network is: the client's HTTP session and its token. Returns the undo."""
    import wcl_client as W
    saved = (W.requests.Session.post, W.get_token)
    W.requests.Session.post = lambda self, url, **kw: fake.post(url, **kw)
    W.get_token = lambda session: ("fake", "static")

    def undo():
        W.requests.Session.post, W.get_token = saved
    return undo


# ---------------------------------------------------------------------------------------------------------
# a small test realm
# ---------------------------------------------------------------------------------------------------------

def realm(now_ms: int, seed: int = 7, n64: int = 46, n66: int = 14, n_keys: int = 120, days: float = 18.0,
          n_dup: int = 12, join: float = 0.9) -> dict:
    """{code: report}: a test realm in small. At least n64 reports of the test season's zone and n66 of the
    Calibration Chamber's (a key joins a report that is still open with probability `join`, else it opens one),
    n_keys completed keys over `days` days (more of them early, as on the realm),
    n_dup of them uploaded a second time by another member of the group, ratings that follow the formula,
    wipes, reports without a completed key, a few keys that are not rated, one log whose clock and rating are
    whole numbers. Iron Docks has no run, as on 2026-12-21. Deterministic in (now_ms, seed)."""
    rng = random.Random(seed)
    chars = [character(i, rng) for i in range(140)]
    by_role = {r: [c for c in chars if c["role"] == r] for r in ("Tank", "Healer", "DPS")}
    groups = []
    for _ in range(34):
        groups.append([rng.choice(by_role["Tank"]), rng.choice(by_role["Healer"])] + rng.sample(by_role["DPS"], 3))
    dungeons = [(63062, 37), (162811, 31), (112284, 25), (162874, 22), (162451, 22), (60725, 18), (161841, 18)]
    levels = [(15, 74), (16, 30), (17, 30), (12, 24), (10, 4), (11, 4), (13, 3), (14, 1), (18, 2), (19, 1)]
    regions = [("US", 40), ("EU", 34), ("CN", 18), ("TW", 7), ("", 1)]

    def pick(pairs):
        return rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs])[0]

    runs = []
    for k in range(n_keys):
        enc, level = pick(dungeons), pick(levels)
        par = PARS[enc]
        if rng.random() < 0.38:
            over = rng.random() * 0.46                  # some beyond 40 %: the rating sits on its floor
            clock = int(par * (1 + over) * 1000) + rng.randrange(1000)
        else:
            clock = int(par * (1 - rng.random() * 0.27) * 1000) + rng.randrange(1000)
        run = make_run(10_000 + k, enc, level, clock, roster=rng.choice(groups))
        if rng.random() < 0.06:
            run["rating"] = None                        # about 6 % of completed keys carry no rating
        age = (rng.random() ** 1.7) * days              # more keys early in the realm's life
        run["start_abs"] = int(now_ms - (days - age) * DAY_MS - rng.randrange(3_600_000)) - clock
        runs.append(run)
    if runs:
        r = runs[len(runs) // 2]                        # one coarse log: a whole-second clock, a whole rating
        r["level"] = max(r["level"], 12)
        r["start_abs"] += r["keystone_ms"]
        r["keystone_ms"] = int(round(PARS[r["enc"]] * 0.958)) * 1000
        r["start_abs"] -= r["keystone_ms"]
        r["fight_ms"] = int(r["keystone_ms"] * 0.96)
        r["rating"] = float(round(rating_for(r["level"], r["keystone_ms"], PARS[r["enc"]])))
    runs.sort(key=lambda r: r["start_abs"])
    reports: dict = {}
    n_rep = 0

    def new_report(zone, start_abs, region=None):
        nonlocal n_rep
        n_rep += 1
        code = code_of(n_rep, seed)
        reports[code] = {"code": code, "zone": zone, "startTime": int(start_abs), "endTime": int(start_abs),
                         "region": pick(regions) if region is None else region, "fights": []}
        return reports[code]

    def add(rep, fight_abs_start, make):
        fid = len(rep["fights"]) + 1
        f = make(fid, int(fight_abs_start - rep["startTime"]))
        rep["fights"].append(f)
        rep["endTime"] = max(rep["endTime"], rep["startTime"] + f["endTime"] + 20_000)
        return f

    n66_keys = max(1, n_keys // 12)                     # a share of the keys sit in Calibration Chamber reports
    in66 = set(rng.sample(range(len(runs)), min(n66_keys, len(runs))))
    open64: list = []                                   # reports of zone 64 a later run can still join
    for i, run in enumerate(runs):
        st = run["start_abs"]
        if i in in66:
            rep = new_report(66, st - 600_000 - rng.randrange(1_200_000))
            for j in range(rng.randrange(2, 6)):        # the chamber's own fights first
                add(rep, rep["startTime"] + 60_000 + j * 100_000, lambda fid, rel: plain_fight(fid, 53728 + j % 5, rel, 90_000))
        else:
            rep = next((r for r in open64 if 0 < st - r["endTime"] < 8 * 3_600_000 and len(r["fights"]) < 12
                        and rng.random() < join), None)
            if rep is None:
                rep = new_report(64, st - 900_000 - rng.randrange(600_000))
                open64.append(rep)
            if rng.random() < 0.5 and st - 700_000 > rep["endTime"]:      # an abandoned key before the finished one
                add(rep, st - 700_000, lambda fid, rel: wipe(fid, run["enc"], run["level"] + 1, rel, 400_000 + rng.randrange(200_000)))
        add(rep, st, lambda fid, rel: key_fight(fid, run, rel))
    for n, run in enumerate(rng.sample(runs, min(n_dup, len(runs)))):     # the same key, uploaded by another member
        # the two uploaders' clocks: mostly a second or two apart, 34 s in the case measured in August 2026, and
        # once more than the live collector's 120 s (on the test realm up to 302 s for one run, 2026-12-21: the
        # keystone clock is the same to the millisecond, so that pair is collapsed before the fetch too)
        skew = (190_000, 34_000)[n] if n < 2 else rng.choice((0, 0, 900, 2_100, -1_500))
        rep = new_report(64, run["start_abs"] + skew - 90_000 - rng.randrange(300_000))
        add(rep, run["start_abs"] + skew, lambda fid, rel: key_fight(fid, run, rel, fight_ms=run["fight_ms"] + rng.randrange(-300, 300)))
    while sum(1 for r in reports.values() if r["zone"] == 64) < n64:           # reports with no completed key
        st = int(now_ms - rng.random() * days * DAY_MS)
        rep = new_report(64, st)
        for j in range(rng.randrange(1, 4)):
            add(rep, st + 60_000 + j * 800_000, lambda fid, rel: wipe(fid, pick(dungeons), pick(levels), rel, 300_000 + rng.randrange(700_000)))
    while sum(1 for r in reports.values() if r["zone"] == 66) < n66:           # the chamber's ordinary reports
        st = int(now_ms - rng.random() * days * DAY_MS)
        rep = new_report(66, st)
        for j in range(rng.randrange(3, 10)):
            add(rep, st + 30_000 + j * 200_000, lambda fid, rel: plain_fight(fid, 53728 + j % 9, rel, 150_000, kill=bool(j % 2)))
    return reports
