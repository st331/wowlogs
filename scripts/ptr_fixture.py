#!/usr/bin/env python3
"""A made-up test realm, in the files and the shapes the real one is collected in.

WHAT IT IS FOR. scripts/build_ptr.py builds the test realm's site files from what the collector leaves under
data/processed/ptr. No test may need Warcraft Logs, so this writes that root from nothing: the export, the gear
journal, the timers, the names the reports give and the collector's health lines. scripts/test_ptr_build.py builds
from it, and so can whoever works on the page and wants a test-realm site to look at:

    python3 scripts/ptr_fixture.py <a directory to be the root> [--runs 1000] [--days 20] [--seed 21] [--now EPOCH]
                                   [--icons]

    <root>/data/mythic_runs.csv.gz             the export: the columns of a live export, in their order
    <root>/data/processed/gear.jsonl           one gear record a player
    <root>/data/processed/fetch_health.txt     the collector's health lines
    <root>/data/ptr_pars.json                  the timers the ratings name
    <root>/data/ptr_names.json                 the names the reports give their items and enchants
    <root>/icons/<name>.jpg                    with --icons: a grey square for every icon the reports name

The collector downloads no image: the builder does, while it builds, and only in the hourly run (or when
PTR_ICONS=1 says so). So a root made here has no icon store, and a build of it names only the icons the
checkout's site/icons holds. --icons (or make_root(icons=True)) fills the store as if every image had come, so a
build of the root shows an icon on every tile and asks the network for nothing.

HOW A RUN IS MADE. Each run is a Summary table of the shape Warcraft Logs returns for a test-realm key (the two
diagnostics of 2026-12-21 printed real ones), with the Omnium Folio's two sub-queries beside it, and it goes
through the collector's own parser, fetch_data.parse_node, with a fight of the shape the test-realm collector
hands it (no medal, the in-game rating as the score, the report's region). So a player row and a gear record here
ARE what parse_summary returns. What the export adds is added the way the collector's export does it: the region
of the switch on every row, and a verdict from the timer and the rating (timed, none, or blank when neither
says).

WHAT IS MEASURED AND WHAT IS MADE UP. Measured on zone 64 on 2026-12-21: the eight dungeons and seven of their
timers (Iron Docks had no run; here its keys are unrated, so it has no timer and its runs no verdict); key levels
mostly +15 to +17 and +12; a party item level of 367 below +15 and 380 from there; item level 324 on EVERY equipped
item; the realms; the rating formula; 5.3% of a player's damage from the Folio; the gear entry's fields and the ids
and names of seven tier helms and five helm enchants. Taken from the live game's files: the specs and their weights
(flattened, testers play everything), the talent builds (scripts/fixtures/talent_strings.json, four loadouts the
game exported per spec), the hero trees (resolved by the collector's own map), items the live game shares, the
enchants, the Folio's ids. Made up: every character, every party, every figure of a run, and the names of the items
the live game does not have, other than those seven helms. Nothing here is a finding about the test realm.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import pathlib
import random
import struct
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

DAY_MS = 86_400_000
ITEM_LEVEL = 324                    # what every equipped item reads on the test realm (142 of 142, 2026-12-21)
REALMS = ("Fyrakk", "Iridikron", "Vyranoth", "Raszageth", "Zinfandormu", "Gorgonzormu", "XPTRTBRealm228")
REPORT_REGIONS = (("US", 40), ("EU", 34), ("CN", 18), ("TW", 7), ("KR", 1))
# seconds; read off the ratings on 2026-12-21. A dungeon of the switch that is not here (Iron Docks: no run that
# day) is run against TIMER_UNKNOWN, its keys carry no rating, and so it has NO entry in ptr_pars.json and its
# runs no verdict.
TIMERS = {"Magisters' Terrace": 2040, "Maisara Caverns": 1980, "Sanguine Depths": 1980, "The Stonecore": 1980,
          "The Underrot": 1860, "Thraegar's Stand": 1920, "Uldaman: Legacy of Tyr": 1980}
TIMER_UNKNOWN = 1800
DUNGEON_WEIGHT = {"Thraegar's Stand": 21, "Magisters' Terrace": 18, "Sanguine Depths": 14, "Maisara Caverns": 13,
                  "Uldaman: Legacy of Tyr": 13, "The Stonecore": 10, "The Underrot": 10, "Iron Docks": 4}
KEY_WEIGHT = {6: 3, 8: 4, 9: 5, 10: 23, 11: 23, 12: 140, 13: 30, 14: 25, 15: 420, 16: 155, 17: 140, 18: 16,
              19: 8, 20: 4}

# (class, spec, role, rows in the live export of 2026-12-21, primary stat)
SPECS = (
    ("DeathKnight", "Blood", "Tank", 18442, "Strength"), ("Druid", "Guardian", "Tank", 14770, "Agility"),
    ("Paladin", "Protection", "Tank", 9451, "Strength"), ("Warrior", "Protection", "Tank", 5498, "Strength"),
    ("DemonHunter", "Vengeance", "Tank", 3571, "Agility"), ("Monk", "Brewmaster", "Tank", 1990, "Agility"),
    ("Paladin", "Holy", "Healer", 20948, "Intellect"), ("Shaman", "Restoration", "Healer", 12727, "Intellect"),
    ("Priest", "Holy", "Healer", 7847, "Intellect"), ("Monk", "Mistweaver", "Healer", 4089, "Intellect"),
    ("Druid", "Restoration", "Healer", 3834, "Intellect"), ("Priest", "Discipline", "Healer", 2360, "Intellect"),
    ("Evoker", "Preservation", "Healer", 1898, "Intellect"),
    ("Rogue", "Subtlety", "DPS", 23156, "Agility"), ("Warrior", "Arms", "DPS", 22478, "Strength"),
    ("Shaman", "Elemental", "DPS", 20057, "Intellect"), ("Mage", "Arcane", "DPS", 14999, "Intellect"),
    ("Paladin", "Retribution", "DPS", 12613, "Strength"), ("Hunter", "BeastMastery", "DPS", 12147, "Agility"),
    ("Warlock", "Demonology", "DPS", 8996, "Intellect"), ("DemonHunter", "Devourer", "DPS", 5499, "Intellect"),
    ("DemonHunter", "Havoc", "DPS", 4822, "Agility"), ("DeathKnight", "Frost", "DPS", 4699, "Strength"),
    ("Rogue", "Assassination", "DPS", 3384, "Agility"), ("Shaman", "Enhancement", "DPS", 3340, "Agility"),
    ("Priest", "Shadow", "DPS", 2728, "Intellect"), ("Monk", "Windwalker", "DPS", 2492, "Agility"),
    ("Druid", "Balance", "DPS", 2483, "Intellect"), ("Mage", "Frost", "DPS", 2405, "Intellect"),
    ("Warrior", "Fury", "DPS", 2378, "Strength"), ("Druid", "Feral", "DPS", 2085, "Agility"),
    ("DeathKnight", "Unholy", "DPS", 1730, "Strength"), ("Hunter", "Marksmanship", "DPS", 1585, "Agility"),
    ("Mage", "Fire", "DPS", 1194, "Intellect"), ("Warlock", "Affliction", "DPS", 1176, "Intellect"),
    ("Hunter", "Survival", "DPS", 959, "Agility"), ("Evoker", "Devastation", "DPS", 885, "Intellect"),
    ("Warlock", "Destruction", "DPS", 878, "Intellect"), ("Evoker", "Augmentation", "DPS", 826, "Intellect"),
    ("Rogue", "Outlaw", "DPS", 325, "Agility"),
)
ARMOR = {"Warrior": "Plate", "Paladin": "Plate", "DeathKnight": "Plate", "Hunter": "Mail", "Shaman": "Mail",
         "Evoker": "Mail", "Rogue": "Leather", "Druid": "Leather", "Monk": "Leather", "DemonHunter": "Leather",
         "Mage": "Cloth", "Priest": "Cloth", "Warlock": "Cloth"}
# Tier sets: (set id, the helm's item id, the pattern of a piece's name, the helm's name, the helm's icon). The
# seven helms with a name were printed by the diagnostic of 2026-12-21 with these ids and icons; five set ids were
# read off its rows (2116, 2117, 2118, 2124, 2127). Which class three of the helms belong to was not printed, and
# the other six classes' helms are made up, on the ids the measured ones leave free (they are nine apart).
TIER = {
    "Paladin": (2123, 281766, "Wrathful Judicator's {}", "Wrathful Judicator's Enshrouded Casque",
                "inv_helm_plate_raidpaladinworldsoul_d_01"),
    "DeathKnight": (2116, 281775, "Plaguefiend's {}", "Plaguefiend's Piercing Horns", "8172309"),
    "Priest": (2124, 281784, "{} of the Radiant Song", "Locus of the Radiant Song", "8474479"),
    "Hunter": (2120, 281793, "Thornstalker's {}", None, None),
    "Mage": (2121, 281802, "Spellwarden's {}", None, None),
    "Rogue": (2125, 281811, "Blacktalon Enforcer's {}", "Blacktalon Enforcer's Grim Veil", "8427344"),
    "Monk": (2122, 281820, "{} of the Ox's Chosen", "Goring Mask of the Ox's Chosen", "8470117"),
    "Druid": (2118, 281829, "{} of Elune's Chosen", "Radiant Horns of Elune's Chosen", "8523057"),
    "DemonHunter": (2117, 281838, "Shivarra's {}", "Shivarra's Unerring Vision", "8030563"),
    "Evoker": (2119, 281847, "Skyshard Warden's {}", None, None),
    "Shaman": (2126, 281856, "Stonespeaker's {}", None, None),
    "Warlock": (2127, 281865, "Sanguine Summoner's {}", None, None),
    "Warrior": (2137, 281874, "Iron Vanguard's {}", None, None),
}
TIER_SLOTS = (0, 2, 4, 9, 6)
PIECE = {"Plate": {0: "Helm", 2: "Pauldrons", 4: "Breastplate", 9: "Gauntlets", 6: "Legplates",
                   5: "Girdle", 7: "Sabatons", 8: "Vambraces"},
         "Mail": {0: "Coif", 2: "Spaulders", 4: "Hauberk", 9: "Grips", 6: "Leggings",
                  5: "Chain Belt", 7: "Treads", 8: "Bracers"},
         "Leather": {0: "Mask", 2: "Shoulderpads", 4: "Jerkin", 9: "Gloves", 6: "Breeches",
                     5: "Cinch", 7: "Boots", 8: "Wristwraps"},
         "Cloth": {0: "Hood", 2: "Mantle", 4: "Robes", 9: "Handwraps", 6: "Trousers",
                   5: "Cord", 7: "Slippers", 8: "Cuffs"}}
# Items the live game has too, as its own caches name them on 2026-12-21 (id, name, quality, icon). A report
# carries the name whether or not anybody else knows the id.
SHARED = {
    "neck": ((133364, "Crystal-Chained Lodestone", 3, "inv_misc_necklacea2"),
             (268265, "Aqirbane Reliquary", 4, "inv_121_jewelry_neck03_green"),
             (273781, "Strand of Warding Fangs", 3, "inv_121_jewelry_neck03_teal")),
    "ring": ((281029, "Band of the Swarmcaller", 4, "8268560"),
             (268252, "Apex Brute's Claw Ring", 4, "inv_121_jewelry_ring03_red"),
             (268249, "Vile Alchemist's Band", 4, "inv_121_jewelry_ring01_purple")),
    "trinket": ((281215, "Twisted Horror's Tendril", 4, "8268563"),
                (270175, "Voracious Heart of Ula'tek", 4, "inv_121_trinket_raid_ulatek_heart"),
                (270164, "Gebbo's Bottomless Bag", 4, "inv_10_tailoring_bag1_color2"),
                (250215, "Freightrunner's Flask", 3, "inv_alchemy_90_flask_red")),
    "back": ((268253, "Silken Voodoo Drape", 4, "inv_cape_leather_raidrogueulatek_d_01"),),
}
# crafted in the live game and embellished here: (id, name, quality, icon, slot kind, embellishment bonus id)
CRAFTED = ((239656, "Adherent's Silken Shroud", 4, "inv_cape_cloth_questbloodelf_b_01", "back", 8932),
           (240949, "Masterwork Sin'dorei Band", 4, "inv_12_profession_jewelcrafting_ring4_gold", "ring", 8188))
EMB_MARKER = 8960
# weapons by how a spec arms itself: (main hand, off hand or None) of the live game, then a made-up pair's names
WEAPONS = {
    "str2h": (((268213, "Maze-roa, Warlord's Fury", 4, "inv_axe_2h_ulatek_d_01"), None),
              ("Iron Docks Greataxe", None)),
    "strshield": (((268209, "Aman'muso, Warlord's Vengeance", 4, "inv_axe_1h_ulatek_d_01"),
                   (268196, "Venom-Slashed Scuteward", 4, "inv_shield_1h_ulatek_d_01")),
                  ("Thraegar's Warmace", "Stonecore Bulwark")),
    "intshield": (((271092, "Jan'thrazet, the Soul Fang", 4, "inv_knife_1h_ulatekfang_d_01_spirit"),
                   (268196, "Venom-Slashed Scuteward", 4, "inv_shield_1h_ulatek_d_01")),
                  ("Magister's Gavel", "Uldaman Ward")),
    "agi2h": (((268215, "Abyssal Broodfiend's Bardiche", 4, "inv_polearm_2h_ulatek_d_01"), None),
              ("Maisara Glaive", None)),
    "agidual": (((271093, "Zatha'tek, Breath of Corruption", 4, "inv_knife_1h_ulatekfang_d_01_poison"),
                 (272268, "Mask-Etcher", 4, "inv_knife_1h_outdooramaniloa_c_01")),
                ("Underrot Shiv", "Sanguine Stiletto")),
    "bow": (((268207, "Caustic Repose Greatbow", 4, "inv_bow_1h_ulatek_d_01"), None),
            ("Thraegar's Longbow", None)),
    "caster": (((271092, "Jan'thrazet, the Soul Fang", 4, "inv_knife_1h_ulatekfang_d_01_spirit"),
                (268263, "Frostscale's Mystic Frond", 4, "inv_offhand_1h_ulatek_d_01")),
               ("Magister's Greatstaff", None)),
}
ARMS = {("Warrior", "Protection"): "strshield", ("Paladin", "Protection"): "strshield",
        ("Paladin", "Holy"): "intshield", ("Shaman", "Restoration"): "intshield",
        ("Shaman", "Elemental"): "intshield", ("Hunter", "BeastMastery"): "bow", ("Hunter", "Marksmanship"): "bow"}
MADE_UP = {  # names for the items the live game does not have, by slot kind
    "neck": ("Sanguine Locket", "Uldaman Titan Chain"),
    "ring": ("Band of the Stonecore", "Signet of Thraegar", "Maisara Coil"),
    "trinket": ("Uldaman Keeper's Disc", "Thraegar's Battle Standard", "Maisara Venom Idol",
                "Magister's Focusing Lens", "Sanguine Chalice", "Stonecore Geode", "Underrot Spore Sac",
                "Iron Docks Signal Flare"),
    "back": ("Magister's Drape", "Cloak of the Underrot"),
}
OFF_PIECE_FROM = ("Stonecore", "Sanguine")       # two made-up waist, feet and wrist pieces per armour type
# Enchants: (slot, ((id, the name as a report gives it), ...)). All are the live game's; the five helm names were
# printed by the diagnostic, the others are written the same way ("Enchant <slot> - <name>").
ENCHANTS = {
    0: ((8017, "Enchant Helm - Empowered Rune of Avoidance"), (7961, "Enchant Helm - Empowered Hex of Leeching"),
        (7991, "Enchant Helm - Empowered Blessing of Speed"), (8015, "Enchant Helm - Rune of Avoidance"),
        (7989, "Enchant Helm - Blessing of Speed")),
    2: ((8001, "Enchant Shoulders - Amirdrassil's Grace"), (8031, "Enchant Shoulders - Silvermoon's Mending")),
    4: ((7987, "Enchant Chest - Mark of the Worldsoul"), (8013, "Enchant Chest - Mark of the Magister")),
    7: ((7963, "Enchant Boots - Lynx's Dexterity"), (7993, "Enchant Boots - Shaladrassil's Roots")),
    10: ((7967, "Enchant Ring - Eyes of the Eagle"), (8025, "Enchant Ring - Silvermoon's Alacrity"),
         (7969, "Enchant Ring - Zul'jin's Mastery")),
    15: ((8689, "Enchant Weapon - Rite of the Hash'ey"), (8039, "Enchant Weapon - Acuity of the Ren'dorei")),
}
# an enchant the live game does not have (made up): the only name it can get is the report's own
NEW_ENCHANT = (8801, "Enchant Weapon - Titan's Resonance")
# A gem as a report carries it, level and icon included (both printed by the diagnostic of 2026-12-21). The
# head and the waist take the first, the neck and the wrist the second.
GEM = {"id": 240983, "itemLevel": 295, "icon": "inv_12_profession_jewelcrafting_epic_gem_cut_green.jpg"}
GEM_2 = {"id": 240890, "itemLevel": 295, "icon": "inv_12_profession_jewelcrafting_rare_gem_cut_fire_green.jpg"}
GEM_SLOTS = {0: GEM, 5: GEM, 1: GEM_2, 8: GEM_2}
BONUS_TIER = [12902, 13335, 13918, 40, 13898, 13933, 13897]     # as printed for a tier helm
BONUS_PLAIN = [12902, 13440, 40, 13668]                         # as printed for a neck
# A whole JPEG image, a grey square eight pixels a side (159 bytes): what stands in for an icon's image.
_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDACgcHiMeGSgjISMtKygwPGRBPDc3PHtYXUlkkYCZlo+AjIqgtObDoKrarYqMyP/L2u71////"
    "m8H////6/+b9//j/wAALCAAIAAgBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8A"
    "F//Z")

# The Omnium Folio (scripts/folio.py, data/folio_runes.json): the aura a player's log shows for each stat rune.
STAT_AURA = {"Crit": 1287772, "Haste": 1287774, "Mastery": 1287771, "Versatility": 1287770}
SYLLABLES = ("ka zu mor thal ren dor vy el ash ban qui sto nik bar az lok coo gie den om ix far gru hel jin "
             "kor lum mae nar ox pyr sal tor ul vex wyn yor zan bri cal dra fen").split()
CJK = "桃君呐男童久仰燃烧之刃月影风雪龙虎星辰夜雨"
HANGUL = "가나다라마바사아자차카타파하늘별빛"


def _f32(x: float) -> float:
    """A rating as Warcraft Logs prints one: a 32-bit float widened (384.28 arrives as 384.2799987792969)."""
    return struct.unpack("f", struct.pack("f", float(x)))[0]


def icon_jpeg(name: str, size: int = 0) -> bytes:
    """A stand-in for the image of the icon `name`: the grey square, with the name written into it as a JPEG
    comment, so the bytes of two icons differ and a file can be told from another's. size pads the comment so
    the whole image is at least that many bytes (a test's image that is too big to be an icon)."""
    out, text = _JPEG[:2], name.encode("utf-8")
    text += b" " * max(0, size - len(_JPEG) - len(text) - 4)
    while text:                                 # a comment segment holds 65,533 bytes
        part, text = text[:65_000], text[65_000:]
        out += b"\xff\xfe" + struct.pack(">H", len(part) + 2) + part
    return out + _JPEG[2:]


def rating_base(level: int) -> float | None:
    """The rating of a key timed with nothing to spare: 320 at +10, 335 at +11, 365 at +12, then 15 a level."""
    if level < 10:
        return None
    return {10: 320.0, 11: 335.0}.get(level, 365.0 + 15.0 * (level - 12))


def rating_of(level: int, keystone_s: float, par_s: float) -> float | None:
    """The in-game rating of a completed key, as the test realm logs it; None below +10 (not modelled here)."""
    base = rating_base(level)
    if base is None:
        return None
    if keystone_s <= par_s:
        return base + 15.0 * min(1.0 - keystone_s / par_s, 0.4) / 0.4
    return max(305.0, 320.0 - 15.0 * (keystone_s / par_s - 1.0) / 0.4)


def verdict(level: int, keystone_s: float, rating, par_s) -> str | None:
    """timed, none, or None for unknown: the collector's rule for a run's medal.

    With a timer, the clock decides; within a second of it, a rating at +10 or above decides. Without one, only
    a rating at +10 or above can say."""
    rated = rating is not None and level >= 10
    by_rating = None
    if rated:
        by_rating = "timed" if (rating >= 320.0 if level == 10 else rating > 327.5) else "none"
    if par_s:
        if rated and abs(keystone_s - par_s) <= 1.0:
            return by_rating
        return "timed" if keystone_s <= par_s else "none"
    return by_rating


def par_candidates(level: int, keystone_s: float, rating) -> tuple[str, float] | None:
    """The timer a rated run names, as (which side, seconds): an over-time run between the floor and 320, an
    in-time run between its level's base and the cap."""
    if rating is None or level < 10:
        return None
    if 305.0 < rating < 320.0:
        return "over", keystone_s / (1.0 + (320.0 - rating) / 15.0 * 0.4)
    base = rating_base(level)
    if 0.0 < rating - base < 15.0:
        return "in", keystone_s / (1.0 - (rating - base) / 15.0 * 0.4)
    return None


class Vocabulary:
    """Every item a made-up character can wear, and what a report says of each."""

    def __init__(self):
        self.items: dict[int, tuple] = {}          # id -> (name, quality, icon)
        self.made_up: set[int] = set()
        self._next = 284100
        self.kind = {k: [self._shared(e) for e in v] for k, v in SHARED.items()}
        for k, names in MADE_UP.items():
            self.kind[k] = self.kind.get(k, []) + [self._new(n) for n in names]
        self.tier, self.off, self.weapons = {}, {}, {}
        for cls, (set_id, first, pattern, helm, helm_icon) in TIER.items():
            pieces = {}
            for j, slot in enumerate(TIER_SLOTS):
                name = helm if (slot == 0 and helm) else pattern.format(PIECE[ARMOR[cls]][slot])
                icon = helm_icon if (slot == 0 and helm_icon) else str(8600000 + (first + j) % 100000)
                self.items[first + j] = (name, 4, icon)
                self.made_up.add(first + j)
                pieces[slot] = first + j
            self.tier[cls] = (set_id, pieces)
        for armor, nouns in PIECE.items():
            self.off[armor] = {slot: [self._new(f"{src} {nouns[slot]}") for src in OFF_PIECE_FROM]
                               for slot in (5, 7, 8)}
        for arm, (live, made) in WEAPONS.items():
            self.weapons[arm] = ((self._shared(live[0]), self._shared(live[1]) if live[1] else 0),
                                 (self._new(made[0]), self._new(made[1]) if made[1] else 0))
        self.crafted = {kind: (self._shared((iid, n, q, ic)), emb) for iid, n, q, ic, kind, emb in CRAFTED}
        self.shirt = self._shared((45, "Squire's Shirt", 1, "inv_shirt_01"))

    def _shared(self, e) -> int:
        self.items[e[0]] = (e[1], e[2], e[3])
        return e[0]

    def _new(self, name: str) -> int:
        iid = self._next
        self._next += 3
        self.items[iid] = (name, 4, str(8700000 + iid % 100000))
        self.made_up.add(iid)
        return iid

    def raw(self, slot: int, iid: int, ench=None, gem=False, set_id=None, bonus=None) -> dict:
        """One entry of combatantInfo.gear as a test-realm report carries it (diagnostic of 2026-12-21)."""
        if not iid:
            return {"id": 0, "slot": slot, "quality": 1, "icon": "inv_axe_02.jpg", "itemLevel": 0}
        name, quality, icon = self.items[iid]
        e = {"id": iid, "slot": slot, "quality": quality, "icon": icon + ".jpg", "name": name,
             "itemLevel": 1 if slot == 3 else ITEM_LEVEL}
        if ench:
            e["permanentEnchant"], e["permanentEnchantName"] = ench
        e["bonusIDs"] = list(bonus if bonus is not None else (BONUS_TIER if set_id else BONUS_PLAIN))
        if gem:
            e["gems"] = [dict(GEM_SLOTS.get(slot, GEM))]
        if set_id:
            e["setID"] = set_id
        return e


def _weighted(rng: random.Random, pairs):
    """One key of (key, weight) pairs."""
    total = sum(w for _, w in pairs)
    x = rng.random() * total
    for k, w in pairs:
        x -= w
        if x < 0:
            return k
    return pairs[-1][0]


class World:
    """The made-up players: who they are, what they wear and how they play. Everything is drawn from one seeded
    generator, so a seed and a clock give the same root every time."""

    def __init__(self, rng: random.Random, vectors: dict, hero):
        self.rng, self.vectors, self.hero = rng, vectors, hero
        self.voc = Vocabulary()
        self.chars: list[dict] = []
        self.by_role: dict[str, list[dict]] = {"Tank": [], "Healer": [], "DPS": []}
        self.names: set[tuple] = set()
        # testers play everything: the live weights flattened (their 0.6 power)
        self.spec_w = {role: [(s, s[3] ** 0.6) for s in SPECS if s[2] == role] for role in self.by_role}
        self.spec_mult = {(s[0], s[1]): rng.uniform(0.88, 1.12) for s in SPECS}

    def _name(self, region: str) -> str:
        r = self.rng
        if region in ("CN", "TW"):
            return "".join(r.choice(CJK) for _ in range(r.randint(2, 4)))
        if region == "KR":
            return "".join(r.choice(HANGUL) for _ in range(r.randint(2, 4)))
        return "".join(r.choice(SYLLABLES) for _ in range(r.randint(2, 3))).capitalize()

    def new_char(self, role: str, region: str) -> dict:
        r = self.rng
        cls, spec, _role, _w, primary = _weighted(r, self.spec_w[role])
        while True:
            who = (self._name(region), r.choice(REALMS))
            if who not in self.names:
                self.names.add(who)
                break
        vecs = self.vectors[f"{cls}|{spec}"]
        vec = vecs[_weighted(r, list(zip(range(len(vecs)), (50, 25, 15, 10))))]
        voc, armor = self.voc, ARMOR[cls]
        set_id, tier = voc.tier[cls]
        gear = {s: tier[s] for s in TIER_SLOTS}
        for slot in (5, 7, 8):
            gear[slot] = voc.off[armor][slot][0 if r.random() < 0.7 else 1]
        gear[1] = r.choice(voc.kind["neck"])
        gear[10], gear[11] = r.sample(voc.kind["ring"], 2)
        gear[12], gear[13] = r.sample(voc.kind["trinket"], 2)
        gear[14] = r.choice(voc.kind["back"])
        emb = {}
        if r.random() < 0.05:                       # a tester who crafted: one embellished piece
            kind = r.choice(sorted(voc.crafted))
            iid, bonus = voc.crafted[kind]
            slot = 14 if kind == "back" else 10
            gear[slot] = iid
            emb[slot] = [EMB_MARKER, bonus, 12902]
        arm = ARMS.get((cls, spec)) or {"Strength": "str2h", "Agility": "agidual", "Intellect": "caster"}[primary]
        if (cls, spec) in (("Druid", "Guardian"), ("Druid", "Feral"), ("Monk", "Brewmaster"),
                           ("Hunter", "Survival")):
            arm = "agi2h"
        gear[15], gear[16] = voc.weapons[arm][0 if r.random() < 0.55 else 1]
        ench = {}
        for slot, options in ENCHANTS.items():
            if r.random() < 0.9:
                ench[slot] = options[_weighted(r, list(zip(range(len(options)), (60, 25, 10, 3, 2))))]
        if 10 in ench:
            ench[11] = ench[10]
        if 15 in ench and r.random() < 0.12:
            ench[15] = NEW_ENCHANT
        if gear[16] and 15 in ench and arm == "agidual":
            ench[16] = ench[15]
        second = sorted(STAT_AURA, key=lambda _s: r.random())
        stats = {primary: 3000 + r.randint(-160, 160), "Stamina": 21000 + r.randint(-900, 900),
                 second[0]: 1500 + r.randint(-150, 150), second[1]: 1150 + r.randint(-150, 150),
                 second[2]: 700 + r.randint(-120, 120), second[3]: 420 + r.randint(-100, 100),
                 "Leech": r.choice((0, 0, 0, 120, 240)), "Speed": r.choice((0, 0, 110, 220)),
                 "Avoidance": r.choice((0, 0, 0, 130, 260))}
        core = "fire" if r.random() < 0.65 else "orbs"
        c = {"name": who[0], "server": who[1], "class": cls, "spec": spec, "role": role, "sid": vec["sid"],
             "tree": [{"id": e, "rank": k} for e, k in vec["t"]], "gear": gear, "emb": emb, "ench": ench,
             "set": set_id, "stats": stats, "skill": math.exp(r.gauss(0.0, 0.12)), "bare": r.random() < 0.02,
             "folio": {"core": core, "def": _weighted(r, (("mend", 40), ("shell", 35), ("lynx", 25))),
                       "stat": STAT_AURA[second[0] if r.random() < 0.8 else second[1]],
                       "echoes": r.random() < 0.35, "mass": r.random() < 0.6}}
        c["n"] = len(self.chars)
        self.chars.append(c)
        self.by_role[role].append(c)
        return c

    def party(self, region: str) -> list[dict]:
        """One tank, one healer, three damage dealers: mostly new faces, sometimes somebody seen before."""
        out = []
        for role in ("Tank", "Healer", "DPS", "DPS", "DPS"):
            pool = [c for c in self.by_role[role][-400:] if c not in out]
            out.append(self.rng.choice(pool) if pool and self.rng.random() < 0.3 else self.new_char(role, region))
        return out


def _folio_node(rng: random.Random, party: list[tuple], damage: dict) -> tuple[dict, dict]:
    """The Folio's two aliases for one run, as Warcraft Logs answers them: an events page and a damage table.
    Every event of one kind from one player is the same object repeated; the parser only counts and sums."""
    events, entries = [], []
    for pid, c in party:
        f, total = c["folio"], int(damage[pid] * rng.uniform(0.035, 0.065))
        entries.append({"id": pid, "total": total})

        def add(kind, ability, n, amount=0):
            ev = {"type": kind, "sourceID": pid, "abilityGameID": ability}
            if amount:
                ev["amount"], ev["absorbed"] = max(1, amount // n), 0
            events.extend([ev] * n)
        if f["core"] == "fire":
            add("damage", 1286970, rng.randint(150, 260), int(total * 0.17))
            add("heal", 1263002, rng.randint(60, 110), int(total * 0.08))
        else:
            add("damage", 1286716, rng.randint(120, 200), int(total * 0.15))
            add("heal", 1286721, rng.randint(50, 100), int(total * 0.07))
            add("applybuff", 1287425, rng.randint(30, 55))
        if f["def"] == "mend":
            add("heal", 1287908, rng.randint(8, 40), int(total * 0.02))
        else:
            add("applybuff", 1287955 if f["def"] == "shell" else 1287978, rng.randint(15, 60))
        add("applybuff", f["stat"], rng.randint(35, 75))
        if f["echoes"]:
            add("damage", 1303048, rng.randint(90, 220), int(total * 0.10))
            add("applydebuff", 1289063, rng.randint(25, 70))
        if f["mass"]:
            fire = f["core"] == "fire"
            add("damage", 1325140 if fire else 1325431, rng.randint(200, 320), int(total * 0.55))
            add("heal", 1325540 if fire else 1325432, rng.randint(90, 150), int(total * 0.18))
    return {"data": events, "nextPageTimestamp": None}, {"data": {"entries": entries}}


def make_root(root, runs: int = 1000, days: int = 20, seed: int = 21, now_ms: float | None = None,
              switch: dict | None = None, icons: bool = False) -> dict:
    """Write a made-up test realm under `root` (the collector's P) and say what is in it.

    About `runs` completed keys of five players over the `days` before `now_ms`, the newest under an hour old.
    The dungeons, the label and the region come from the switch (data/ptr.json unless one is handed in).
    icons: also fill the test realm's icon store with a stand-in image for every icon the reports name."""
    import pandas as pd
    import fetch_data as fd
    import ptr_source as S

    root = pathlib.Path(root)
    sw = switch or S.read_switch()
    if not sw.get("encounters"):
        raise SystemExit("the switch names no dungeon (data/ptr.json): nothing to make a test realm of")
    rng = random.Random(seed)
    now_ms = float(time.time() * 1000 if now_ms is None else now_ms)
    start_ms = now_ms - days * DAY_MS
    hero = fd.HeroResolver()
    vectors: dict[str, list] = {}
    for v in json.loads((HERE / "fixtures" / "talent_strings.json").read_text(encoding="utf-8"))["vectors"]:
        vectors.setdefault(v["k"], []).append(v)
    world = World(rng, vectors, hero)
    voc = world.voc
    dungeons = sorted(sw["encounters"].items(), key=lambda kv: kv[1])            # (encounter id, name)
    dun_w = [((enc, name), DUNGEON_WEIGHT.get(name, 8)) for enc, name in dungeons]
    dun_mult = {name: rng.uniform(0.93, 1.07) for _, name in dungeons}
    key_w = sorted(KEY_WEIGHT.items())
    # a realm that opened busy and went quiet, with an evening in Europe and one in America every day
    day_w = [(d, 0.25 + math.exp(-d / 6.0)) for d in range(days)]
    hour_w = [(h, (3.0 if 18 <= h <= 22 else 2.2 if h <= 3 else 0.5 if 7 <= h <= 12 else 1.0)) for h in range(24)]

    fights, rows, gear_rows, raw_gear = [], [], [], []
    tally = {"asked": 0, "answered": 0, "reports": 0}
    while len(fights) < runs:
        tally["reports"] += 1
        region = _weighted(rng, REPORT_REGIONS)
        code = "".join(rng.choice("abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(16))
        t = start_ms + (_weighted(rng, day_w) + (_weighted(rng, hour_w) + rng.random()) / 24.0) * DAY_MS
        # the newest key of all is under an hour old: the first report is the one being uploaded now
        if not fights:
            t = now_ms - rng.uniform(40, 55) * 60_000
        party, fid = world.party(region), rng.randint(1, 4)
        for _ in range(_weighted(rng, ((1, 65), (2, 19), (3, 10), (4, 4), (6, 2)))):
            if len(fights) >= runs:
                break
            (enc, dungeon), level = _weighted(rng, dun_w), _weighted(rng, key_w)
            par = float(TIMERS.get(dungeon, TIMER_UNKNOWN))
            if rng.random() < min(0.95, max(0.5, 0.80 - 0.03 * (level - 15))):
                ks = par * (1.0 - rng.uniform(0.01, 0.32))
            else:
                ks = par * (1.003 + min(rng.expovariate(10.0), 0.55))
            ks = round(ks, 3)
            if t + (ks + 60) * 1000 > now_ms or t < start_ms:
                break                                   # a key cannot end after now, nor start before the realm
            # 163 of 173 sampled keys carried a rating. A dungeon without a timer here is one whose keys carry
            # none: nothing names its timer, so the collector has no verdict for its runs either
            rated = dungeon in TIMERS and rng.random() < 0.94
            rating = rating_of(level, ks, par) if rated else None
            p_death = 0.16 if ks > par else 0.07
            deaths = {i: sum(rng.random() < p_death for _ in range(4)) for i in range(5)}
            penalty = 15 if level >= 12 else 5 if level >= 6 else 0
            duration = max(600.0, ks + 8.6 - penalty * sum(deaths.values()))
            ilvl = 380 if level >= 15 else 367
            week = int(t // (7 * DAY_MS)) % 2
            affixes = ([[10, 9, 147], [9, 10, 147]][week] if level >= 12 else [[10, 9], [9, 10]][week]
                       if level >= 10 else [[10], [9]][week] if level >= 7 else [])
            ask = rng.random() < 0.88
            fight = {"code": code, "fid": fid, "enc": int(enc), "dungeon": dungeon, "key_level": level,
                     "rank_duration_ms": int(round(ks * 1000)), "score": None if rating is None else _f32(rating),
                     "medal": None, "affixes": affixes, "region": region, "start_time": int(t), "specs": [],
                     "_bundle": False, "_folio": ask}
            details = {"tanks": [], "healers": [], "dps": []}
            damage, death_events, with_ids = [], [], []
            for i, c in enumerate(party):
                pid = 3 + 4 * i
                base = {"Tank": 215_000.0, "Healer": 95_000.0, "DPS": 400_000.0}[c["role"]]
                dps = (base * (1.13 if ilvl == 380 else 1.0) * (1.0 + 0.012 * (level - 12)) * c["skill"]
                       * world.spec_mult[(c["class"], c["spec"])] * dun_mult[dungeon] * math.exp(rng.gauss(0, 0.08)))
                damage.append({"id": pid, "total": int(dps * duration)})
                death_events += [{"id": pid, "deathTime": int(rng.uniform(60, duration) * 1000)}
                                 for _ in range(deaths[i])]
                p = {"name": c["name"], "id": pid, "guid": 5_260_000 + c["n"], "type": c["class"],
                     "server": c["server"], "icon": f"{c['class']}-{c['spec']}", "specs": [c["spec"]],
                     "minItemLevel": ilvl, "maxItemLevel": ilvl, "potionUse": rng.choice((0, 1, 1, 2, 2, 3)),
                     "healthstoneUse": rng.choice((0, 0, 0, 1))}
                if not c["bare"]:
                    g = c["gear"]
                    entries = [voc.raw(s, g.get(s, 0), ench=c["ench"].get(s), gem=s in (0, 1, 5, 8),
                                       set_id=c["set"] if s in TIER_SLOTS else None, bonus=c["emb"].get(s))
                               for s in range(18)]
                    entries[3] = voc.raw(3, voc.shirt if i % 3 else 0, bonus=[])
                    raw_gear.extend(entries)
                    p["combatantInfo"] = {
                        "stats": {k: {"min": int(v * (1.12 if ilvl == 380 and k != "Stamina" else 1)), "max": 0}
                                  for k, v in c["stats"].items()},
                        "talentTree": c["tree"], "gear": entries, "specIDs": [c["sid"]]}
                details[{"Tank": "tanks", "Healer": "healers", "DPS": "dps"}[c["role"]]].append(p)
                with_ids.append((pid, c))
            node = {"table": {"data": {"totalTime": int(duration * 1000), "itemLevel": float(ilvl),
                                       "damageDone": damage, "deathEvents": death_events,
                                       "playerDetails": details, "logVersion": 17, "gameVersion": 1}}}
            if ask:
                tally["asked"] += 1
                ev, tb = _folio_node(rng, with_ids, {d["id"]: d["total"] for d in damage})
                lost = rng.random()
                node["folioDmg"] = tb
                node["folio"] = None if lost < 0.03 else ev          # an alias that errored is there, and null
                if 0.03 <= lost < 0.04:
                    ev["nextPageTimestamp"] = 1                      # a page cut at its limit
                tally["answered"] += int(lost >= 0.03)
            r_, g_ = fd.parse_node(fight, node, hero)
            for row in r_:
                row["report_region"] = region
            rows += r_
            gear_rows += g_
            fights.append(fight)
            fid += rng.randint(1, 5)
            t += (duration + rng.uniform(300, 900)) * 1000

    # ---- the timers the ratings name: the median of what each rated run says, to the whole second ----------
    named: dict[str, dict] = {}
    for f in fights:
        c = par_candidates(f["key_level"], f["rank_duration_ms"] / 1000.0, f["score"])
        if c and f["dungeon"] in TIMERS:
            named.setdefault(f["dungeon"], {"over": [], "in": []})[c[0]].append(c[1])
    pars = {}
    for dungeon, sides in sorted(named.items()):
        cands = sorted(sides["over"] + sides["in"])
        if cands:
            pars[dungeon] = {"s": int(round(cands[len(cands) // 2])), "n_over": len(sides["over"]),
                             "n_in": len(sides["in"]), "lo": round(cands[0], 1), "hi": round(cands[-1], 1)}

    # ---- the export: the collector's rows, with what its export adds ----------------------------------------
    order = sorted(range(len(fights)), key=lambda i: -fights[i]["start_time"])     # fetched newest first
    rank = {(fights[i]["code"], fights[i]["fid"]): n for n, i in enumerate(order)}
    medal = {(f["code"], f["fid"]): verdict(f["key_level"], f["rank_duration_ms"] / 1000.0, f["score"],
                                            (pars.get(f["dungeon"]) or {}).get("s")) for f in fights}
    rows.sort(key=lambda r: rank[(r["report_code"], r["fight_id"])])
    gear_rows.sort(key=lambda r: rank[(r["report_code"], r["fight_id"])])
    columns = [k for k in rows[0] if k != "report_region"]
    for r in rows:
        r["region"] = sw["region"]
        r["medal"] = medal[(r["report_code"], r["fight_id"])]
    csv = root / S.CSV_FILE.relative_to(S.P)
    csv.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(csv, "wt", encoding="utf-8", newline="") as fh:
        pd.DataFrame(rows, columns=columns).to_csv(fh, index=False)
    journal = root / S.GEAR_FILE.relative_to(S.P)
    journal.parent.mkdir(parents=True, exist_ok=True)
    with journal.open("w", encoding="utf-8") as fh:
        for g in gear_rows:
            fh.write(json.dumps(g, ensure_ascii=False) + "\n")
    (root / S.PARS_FILE.relative_to(S.P)).write_text(
        json.dumps({"v": 1, "pars": pars}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    # every gear entry's id -> what the report says of it; every enchant -> its name as the report gives it
    seen_items, seen_enchants = {}, {}
    for e in raw_gear:
        if e.get("id"):
            seen_items[str(e["id"])] = {"n": e.get("name"), "q": e.get("quality"), "ic": e.get("icon")}
        if e.get("permanentEnchant"):
            seen_enchants[str(e["permanentEnchant"])] = e.get("permanentEnchantName")
    (root / S.NAMES_FILE.relative_to(S.P)).write_text(
        json.dumps({"v": 1, "items": seen_items, "enchants": seen_enchants}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    spent = int(tally["reports"] * 1.1 + len(fights) * 2.6 + tally["asked"] * 3.5)
    health = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ms / 1000)), "enabled": 1,
              "reports.listed": tally["reports"] * 2, "reports.read": tally["reports"] * 2, "reports.unread": 0,
              "reports.grown": 3, "runs.found": len(fights) + 31, "runs.distinct": len(fights), "runs.pending": 0,
              "runs.fetched": len(fights), "runs.failed": 0, "runs.left": 0, "rows": len(rows),
              "points.start": 4410, "points.end": 4410 + spent, "points.spent": spent, "stopped": "done",
              "wall_s": 212.4, "restored_from_seed": 0, "folio.asked": tally["asked"],
              "folio.answered": tally["answered"], "other_encounters": "none",
              "pars.found": len(pars), "fixture": f"scripts/ptr_fixture.py seed {seed}"}
    (root / S.FETCH_HEALTH.relative_to(S.P)).write_text(
        "".join(f"{k}={v}\n" for k, v in health.items()), encoding="utf-8")
    # the icons the reports name, as a file of the store is named: without the ".jpg" a report writes
    item_icons = sorted({v["ic"][:-4] for v in seen_items.values() if v.get("ic")})
    gem_icons = sorted({g["icon"][:-4] for e in raw_gear for g in e.get("gems") or []})
    if icons:
        store = root / S.ICONS_DIR.relative_to(S.P)
        store.mkdir(parents=True, exist_ok=True)
        for name in item_icons + gem_icons:
            (store / f"{name}.jpg").write_bytes(icon_jpeg(name))
    medals = {}
    for f in fights:
        m = medal[(f["code"], f["fid"])]
        medals[m or "blank"] = medals.get(m or "blank", 0) + 1
    return {"root": str(root), "runs": len(fights), "rows": len(rows), "gear_records": len(gear_rows),
            "characters": len(world.chars), "reports": tally["reports"], "pars": {d: p["s"] for d, p in pars.items()},
            "dungeons": sorted({f["dungeon"] for f in fights}), "runs_by_medal": medals,
            "folio_asked": tally["asked"], "items": {str(i): v for i, v in voc.items.items()},
            "items_made_up": sorted(voc.made_up), "new_enchant": NEW_ENCHANT[0], "columns": columns,
            "item_icons": item_icons, "gem_icons": gem_icons, "icon_store": bool(icons),
            "newest_start_ms": max(f["start_time"] for f in fights),
            "oldest_start_ms": min(f["start_time"] for f in fights)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root", help="the directory to write: the collector's data/processed/ptr, or a stand-in for it")
    ap.add_argument("--runs", type=int, default=1000)
    ap.add_argument("--days", type=int, default=20)
    ap.add_argument("--seed", type=int, default=21)
    ap.add_argument("--now", type=float, default=None, help="epoch seconds the realm is seen at (default: now)")
    ap.add_argument("--icons", action="store_true",
                    help="also write a stand-in image for every icon the reports name into <root>/icons")
    a = ap.parse_args(argv)
    facts = make_root(a.root, runs=a.runs, days=a.days, seed=a.seed,
                      now_ms=None if a.now is None else a.now * 1000, icons=a.icons)
    facts.pop("items")
    facts.pop("columns")
    for k in ("items_made_up", "item_icons", "gem_icons"):
        facts[k] = len(facts[k])
    print(json.dumps(facts, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
