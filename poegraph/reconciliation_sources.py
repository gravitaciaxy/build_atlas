"""Small, versioned witnesses for the offline audit.

The original files and every selected field can be checked separately with
python -m tests.check_reconciliation_sources. No network or Lua at runtime.
"""
from hashlib import sha256

from .store import encode


_REPOE = "https://raw.githubusercontent.com/repoe-fork/poe2/"
_POB = "https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/"
_OLD = "1905f2adc28e07848cb925605c24e2c8bbf82197"
_FIRST = "9f756c1867074254dee86eeb2b1c000653d588ba"
_EXPORT = "d6633d6424df8b22258f37c9746130f0bc0a9ed8"
_MODS = "65d40e46e53487b3c7102f4143c52dd843eb1c9b"
_LAST = "5fd57bd592f1d08a9768e3283aa14ba7fbc71511"
_CURRENT = "70f3cab9de23ffec9f1f514741074f02380405ab"


def _file(url, version, utc, digest):
    return dict(url=url, version=version, utc=utc, sha256=digest)


SOURCES = {
    "tree05": _file(_REPOE + _OLD + "/data/passive_skill_trees/Default.json",
                    "0.5.5.10", "2026-11-19T02:13:48Z",
                    "8983cc6c04e60a85a1f475894d1b1b41de418cec2fd17d18d1a514a88b0073f6"),
    "ascendancies05": _file(_REPOE + _OLD + "/data/ascendancies.json",
                            "0.5.5.10", "2026-11-19T02:13:48Z",
                            "dfa4f28ff5fb3b2f6f12047773721fdb7c25b55f3511ba59ee15a3608fc5616d"),
    "tree10": _file(_REPOE + _FIRST + "/data/passive_skill_trees/Default.json",
                    "1.0.0.2.4", "2026-12-12T02:56:56Z",
                    "d868911b7d01f84a6c4ba812d388aebe75e86c93cfbabc79091eebe7d97801bb"),
    "stat10": _file(_POB + _EXPORT + "/src/Data/StatDescriptions/stat_descriptions.lua",
                    "1.0 Export", "2026-12-11T18:12:34Z",
                    "8b7f8153c5a62ab415156e9d3baa06f858e46e012d4fb946571845b645ec36cf"),
    "passive10": _file(_POB + _EXPORT + "/src/Data/StatDescriptions/passive_skill_stat_descriptions.lua",
                       "1.0 Export", "2026-12-11T18:12:34Z",
                       "fcb30bc82e3634e247749e9c29ef114a2384330dff30e04bccce553e1b9bab9c"),
    "pobCoins": _file(_POB + _MODS + "/src/Data/ModAssassinCoin.lua",
                      "PoB #2732", "2026-12-12T02:57:50Z",
                      "7f6217141697305e65efbbfcee9d56e77e3b7cfe395fb91ac8795b17e3733f1d"),
    "coinsPrevious": _file(_REPOE + _LAST + "/data/mods.json",
                           "1.0.0.2.8", "2026-12-12T20:05:33Z",
                           "f07c3b90cecd2167eb282117fc8cff62a1745b2150fbe8bb452c120c921a0ef3"),
    "coinsCurrent": _file(_REPOE + _CURRENT + "/data/mods.json",
                          "1.0.0.4", "2026-12-14T21:34:20Z",
                          "f56574ac09794186980ff9db1384c292a8db6bece38657c52d6fd8fbe37f392f"),
}

# Exactly those assassin_coin rows whose old required_level exceeded 1.
COIN_LEVELS = {
    "AssassinCoinTurtleCharm1": 75,
    "AssassinThaumaturgicalInfusion1": 76,
    "AssassinThaumaturgicalInfusion2": 76,
    "AssassinThaumaturgicalInfusion3": 76,
    "AssassinCoinWeaponMasteryConviction3": 76,
    "AssassinCoinWeaponMasteryBombardment1": 76,
    "AssassinCoinDefensiveStyles1": 76,
    "AssassinCoinTheStormLord1": 76,
    "AssassinCoinFromtheAshes1": 76,
    "AssassinCoinTurningoftheSeasonsExposure1": 76,
    "AssassinCoinNowandAgainRepeat1": 76,
    "AssassinCoinMartialMaster1": 78,
    "AssassinCoinMartialMaster2": 78,
    "AssassinCoinWeaponMasteryConsideration2": 79,
    "AssassinCoinUnnammedHeartwoodCombined1": 79,
    "AssassinCoinStormsRecollectionRemnantEffect1": 79,
    "AssassinCoinHulkingForm1": 79,
}
SOURCES["coinsPrevious"]["subsetSha256"] = "b84aec82baa3e49475bc811b4e4c768fba55ab047e88f53e412835f00dc49b66"
SOURCES["coinsCurrent"]["subsetSha256"] = "b80375f0ee5f509bddec49f574056aa536b070a5135cbb078e3c9b27501dee95"


def coin_versions_match(nodes):
    """Reconstruct both sets of complete RePoE records, changing only one field."""
    current = {}
    for code in COIN_LEVELS:
        mod = nodes.get("game_mod:" + code, {})
        if mod.get("externalVersion") != SOURCES["coinsCurrent"]["version"]:
            return False
        current[code] = {k: v for k, v in mod.items() if k != "externalVersion"}
    previous = {k: dict(v, required_level=COIN_LEVELS[k]) for k, v in current.items()}
    return all(sha256(encode(rows).encode()).hexdigest() == SOURCES[key]["subsetSha256"]
               for key, rows in (("coinsPrevious", previous), ("coinsCurrent", current)))


# Passive hash, internal ascendancy ID, name of the class, name of its start node.
STARTS = {
    "AscendancyMercenary3Start": (55536, "Mercenary3", "Gemling Legionnaire", "Gambler"),
    "AscendancyMonk2Start": (9994, "Monk2", "Invoker", "Master of the Elements"),
    "AscendancyWarrior2Start": (33812, "Warrior2", "Warbringer", "Brute"),
    "AscendancyWitch3Start_": (23710, "Witch3", "Lich", "Necromancer"),
}

OWL = "owl_feather_max_bonus_to_stack"
SPIRIT = "base_spirit_reservation_efficiency_+%"
PIERCE = "base_chance_to_pierce_%"
PIN = "critical_strike_multiplier_+_per_enemy_pinned_in_past_8_seconds"
ARC = "brinerot_conduit_arcs_on_owner_strike"

# Passive hash, stat ID and raw value in the indicated RePoE tree.
TREE_STATS = {
    "tree05": {
        "AscendancyHuntress2Notable6": (4367, OWL, 2),
        "oracle_self_sacrificing5_": (37778, SPIRIT, -20),
    },
    "tree10": {
        "AscendancyDuelist1Style2Choice3Notable2": (5252, ARC, 1),
        "physical34": (5284, PIN, 10),
        "projectiles23": (42781, PIERCE, 15),
        "ranged34_": (4534, PIERCE, 50),
        "ranged39": (55060, PIERCE, 30),
        "ranged45": (51728, PIERCE, 15),
        "ranged47_": (6505, PIERCE, 15),
        "ranged9": (31918, PIERCE, 15),
    },
}

# First positive English rules from the December 11 export after v0.25.0.
EXPORT_RULES = {
    PIERCE: ("stat10", 1308, "{0:+d}% Surpassing chance to Pierce a target"),
    PIN: ("stat10", 6246, "{0}% increased Critical Damage Bonus for each Enemy you've Pinned in the past 8 seconds, up to 50%"),
    ARC: ("passive10", 83, "Conduit of the Stormy Seas also Triggers Brinerot Arc when you use a Strike within its radius"),
}
