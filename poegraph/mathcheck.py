"""Independently aggregate PoB 2 v0.26.0 operands. Scope in docs/mathcheck.md."""

from math import floor, isclose, isfinite

from .math_formulas import ELEMENTS, extend


def naked_life(level: int, strength: int) -> int:
    """Unallocated character, no quests or items, default attribute bonus."""
    if type(level) is not int or not 1 <= level <= 100 or type(strength) is not int or strength < 0:
        raise ValueError("Invalid level or strength")
    return 16 + 12 * level + 2 * strength


def pool(base, extra, total, inc, more, converted, override=None):
    """CalcDefence.doActorLifeManaSpirit, including PoB's half-up rounding."""
    if override is not None:
        return override
    available = base * (1 - min(100, converted) / 100) + extra
    return max(1, floor(available * (1 + inc / 100) * more + total + 0.5))


def _damage(inputs: dict) -> dict:
    """CalcOffence, per-hand averages before dual-wield aggregation."""
    hands = inputs["hands"]
    if not 1 <= len(hands) <= 2:
        raise ValueError("No direct damage")
    damage = dps = 0.0
    intermediate = {}
    for index, hand in enumerate(hands, 1):
        pieces = [hand["components"][name] for name in ELEMENTS]
        crit = hand["crit"] / 100
        average = (sum(piece["ordinary"] for piece in pieces) * (1 - crit)
                   + sum(piece["critical"] for piece in pieces) * crit)
        if inputs.get("fakeHit"):
            average = 0
        intermediate[f"AverageHit.{index}"] = average
        hit = average * hand["hit"] / 100
        damage += hit
        dps += hit * inputs["speed"] * hand["mult"] * inputs["quantity"]
    # Alternating hands share the attack rate. Combined hits use both rolls.
    divisor = 1 if inputs.get("combined") else len(hands)
    return {**intermediate, "AverageDamage": damage / divisor, "TotalDPS": dps / divisor}


def crosscheck(stats: dict, inputs: dict) -> dict:
    """A missing operand is a skipped check, never a successful comparison."""
    calculated, expected = {}, dict(stats)
    for name in ("Life", "Mana", "Spirit"):
        try:
            calculated[name] = (1 if name == "Life" and inputs.get("chaosInoculation")
                                else pool(**inputs["pools"][name]))
        except (KeyError, TypeError, ValueError, OverflowError):
            calculated[name] = None
    try:
        calculated.update(_damage(inputs))
        for index, hand in enumerate(inputs["hands"], 1):
            expected[f"AverageHit.{index}"] = hand.get("averageHit")
        # Spells also expose the public stat. A changed display value must
        # fail independently of the per-pass reference in the Lua operands.
        if len(inputs["hands"]) == 1 and "AverageHit" in stats:
            calculated["AverageHit"] = calculated["AverageHit.1"]
    except (KeyError, TypeError, ValueError, OverflowError):
        calculated.update(AverageDamage=None, TotalDPS=None)
    if isinstance(inputs.get("extended"), dict):
        # dkjson writes an empty Lua table as [] unless it has an object hint.
        for key, reference in (inputs["extended"].get("references") or {}).items():
            expected.setdefault(key, reference)
        extend(stats, inputs, calculated)
    checks, skipped, failed = [], [], []
    for name, actual in calculated.items():
        reference = expected.get(name)
        if not all(type(v) in (float, int) and isfinite(v) for v in (actual, reference)):
            skipped.append(name)
            continue
        ok = isclose(actual, reference, abs_tol=1e-6, rel_tol=1e-8)
        if not ok:
            failed.append(name)
        checks.append({"stat": name, "python": actual, "pob": reference, "ok": ok})
    unverified = set(stats).difference(calculated)
    return {"checks": checks, "failed": failed, "skipped": skipped, "unverified": sorted(unverified)}


def check_snapshot(snapshot: dict) -> list[str]:
    """Attach the cross-check without retaining the internal Lua structures."""
    snapshot.pop("selected", None)
    snapshot.pop("allocated", None)
    report = crosscheck(snapshot["stats"], snapshot.pop("operands"))
    snapshot["crosscheck"] = report
    if report["failed"]:
        return ["Сверка с PoB выявила расхождение по " + ", ".join(report["failed"]) + "."]
    return []
