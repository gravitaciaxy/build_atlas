"""Shared checks for relative, passive-only comparisons of two skill groups."""
import math
import re


DEFENCES = ("Life", "EnergyShield", "TotalEHP", "FireResist", "ColdResist", "LightningResist", "ChaosResist")
MISSING_DPS = "Для сравнения нужен положительный DPS обоих умений. Проверь связки и оружие."


def valid_dps(dps):
    return type(dps) in (float, int) and math.isfinite(dps) and dps > 0


def defences(stats):
    if any(type(stats.get(key)) not in (float, int) or not math.isfinite(stats[key]) for key in DEFENCES):
        raise ValueError("Не удалось воспроизвести условия боя в PoB.")
    return {key: stats[key] for key in DEFENCES}


_GROUP_COUNT = re.compile(
    r"You have too many gem groups allocated\. Max allowed is \d+\. "
    r"You have \d+ non-item/non-granted gem groups allocated\."
)
_CHARM = re.compile(r"Used when you (?:take (?:Cold|Fire|Lightning|Chaos) damage from a Hit|become Poisoned)")
_RECOVERY = re.compile(r"[1-9][0-9]?% Chance to gain a charge when you kill an enemy")


def _known(mod):
    slot, line = mod["slot"], mod["line"]
    if mod.get("partial") or not isinstance(line, str):
        return False
    charm = slot in ("Charm 1", "Charm 2", "Charm 3")
    return bool((charm and _CHARM.fullmatch(line))
                or ((charm or slot in ("Flask 1", "Flask 2")) and _RECOVERY.fullmatch(line))
                or (slot == "Belt" and line == "Trigger Geyser Skill when you use a Flask"))


def _sword_implicit(mod):
    return (mod.get("purifyImplicit") is True and mod["slot"] in ("Weapon 1", "Weapon 2")
            and mod["line"] == "Purifies on Killing Blow")


def stable_warnings(row, base, *, replaced=None):
    """Compare raw PoB records before truncation, translation or math checks.

    Only identical, recognised import notices can stay in a provisional
    comparison. Never ignore stat requirements or a new warning on a step.
    """
    mods, prior = row["unsupported"], base["unsupported"]
    if replaced is not None:
        # Benchmarks only. PoB omits this on-kill effect on the existing
        # sword. It can disappear with that sword but never enter the build.
        prior = [m for m in prior if not (m["slot"] in replaced and _sword_implicit(m))]
    warnings = row["warnings"]
    return (row["items"] == base["items"] and sorted(warnings) == sorted(base["warnings"])
            and all(_GROUP_COUNT.fullmatch(w) for w in warnings)
            and all(_known(mod) or (replaced is not None and mod["slot"] not in replaced
                                    and _sword_implicit(mod)) for mod in mods)
            and sorted(mods, key=_key) == sorted(prior, key=_key))


def _key(mod):
    return mod["slot"], mod["line"], mod.get("partial", False)


def role_summary(scenario, dps):
    if not valid_dps(dps):
        raise ValueError(MISSING_DPS)
    return {k: scenario[k] for k in ("role", "group", "skill", "enemy", "weight")} | {"dps": dps}


def growth(roles, stats):
    gains = [100 * (row["TotalDPS"] / role["dps"] - 1) for row, role in zip(stats, roles, strict=True)]
    return gains, sum(value * role["weight"] for value, role in zip(gains, roles, strict=True))
