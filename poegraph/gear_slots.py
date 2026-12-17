"""Equipment dependent on sockets, belt capacity and the active item set."""
import re
from xml.etree import ElementTree as ET

from .calculator import BUY_SLOTS, CHARMS, COINS, FLASKS, LIMBS, _active


SUPPLIES = FLASKS + CHARMS
SPECIAL = SUPPLIES + LIMBS + COINS
MAX_CHANGES = 24


def known(slot):
    return isinstance(slot, str) and (slot in BUY_SLOTS or slot in SPECIAL
                                      or bool(re.fullmatch(r"Jewel [1-9]\d{0,8}", slot)))


def without_temporary_effects(xml):
    """Never use a manually ticked charm or flask to plug a permanent gap."""
    root = ET.fromstring(xml)
    items = root.find("Items")
    if items is None:
        return xml, []
    changed = []
    for node in _active(items, "ItemSet").findall("Slot"):
        key = node.get("name")
        if key in SUPPLIES and node.get("active") == "true":
            node.set("active", "false")
            if node.get("itemId", "0") != "0":
                changed.append(key)
    return ET.tostring(root, encoding="utf-8"), changed


def slots_for(before):
    """Only PoB can unlock a third ring, passive sockets or assassin coins."""
    active = [s for s in BUY_SLOTS if s != "Ring 3" or before.get("extraRing")]
    active.extend(s for s in before.get("sockets", ()) if known(s))
    if before.get("coins"):
        active.extend(COINS)
    # A missing limb is not proof the character unlocked an implant slot.
    active.extend(s for s in LIMBS if s in before["items"])
    active.extend(SUPPLIES)
    return active


def preserve_capacity(before, after, changed):
    original, actual = before.get("charmLimit", 0), after.get("charmLimit", 0)
    occupied = [s for s in CHARMS if s in before["items"]]
    if actual < min(original, len(occupied)):
        return False
    if not any(s in changed for s in CHARMS):
        return True
    # A new belt may open sockets or remove them. Never assume a third
    # charm works because PoB's item editor accepted a paste into slot 3.
    equipped = [s for s in CHARMS if s in after["items"]]
    if len(equipped) > actual or equipped != list(CHARMS[:len(equipped)]):
        return False
    bases = [after["gear"][s]["base"] for s in equipped]
    return len(set(bases)) == len(bases)


def supply_gain(slot, old, new, stats):
    """Secondary benefit, independent of permanent EHP and damage.

    A flask's own recovery is per use. No assumptions about uptime, global
    recovery multipliers or automatic charm triggers are made.
    """
    if slot in FLASKS:
        if slot == "Flask 1" and stats.get("Life", 0) <= 1:
            return 0
        if slot == "Flask 2" and not stats.get("ManaUnreserved", 0):
            return 0
        value, previous = new.get("recovery", 0), old.get("recovery", 0)
        if not value or new.get("instant", 0) < old.get("instant", 0):
            return 0
        if not previous:
            return 13
        def uses(item):
            return item.get("capacity", 0) // max(1, item.get("charges", 0))
        if (value < 1.15 * previous or value*uses(new) < previous*uses(old)
                or value*old.get("duration", 0) < previous*new.get("duration", 0)):
            return 0
        return min(20, 9 + 12*(value/previous-1))
    if slot in CHARMS:
        if not old:
            return 10
        # A longer effect cannot replace a different trigger by accident.
        if (old.get("base") == new.get("base") and new.get("charges", 0) <= old.get("charges", 0)
                and new.get("duration", 0) >= old.get("duration", 0)*1.15):
            return 9
    return 0


def supply_points(before, gear, changed):
    return sum(supply_gain(s, before["gear"].get(s, {}), gear.get(s, {}), before["stats"])
               for s in changed if s in SUPPLIES)
