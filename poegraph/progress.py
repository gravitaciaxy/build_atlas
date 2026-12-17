"""Apply a named Client.txt observation only to a disposable calculation copy."""
import re
from xml.etree import ElementTree as ET

from .calculator import _active


def _campaign_act(area):
    # WorldAreas also assigns acts to hideouts, trials and league instances.
    # Only a campaign town or numbered story area identifies the current act.
    act = area.get("act")
    if act in range(1, 7) and re.match(rf"G{act}_(?:town$|[0-9])", area.get("zoneId") or ""):
        return act


def _later_progress(area, act):
    zone = area.get("zoneId") or ""
    return (zone in ("G_Endgame_Town", "6-The Ziggurat Refuge")
            or zone.startswith("Map") and area.get("act") == 10
            or (_campaign_act(area) or 0) > act)


def character_progress(tracker, source, source_level):
    if (not isinstance(source, dict) or set(source) != {"name", "mode"}
            or source["mode"] not in ("last", "local", "account")
            or not isinstance(source["name"], str) or not re.fullmatch(r"[\w-]{1,64}", source["name"])
            or type(source_level) is not int or not 1 <= source_level <= 100):
        raise TypeError("Invalid character binding")
    observation = tracker.character_context(source["name"])
    level = observation["level"]
    # A full API response is a real level observation. An XML save can be
    # a plan with the level set to 80, even for a hero still in Act 2.
    matched = bool(level and (source["mode"] == "local" or level >= source_level))
    act = _campaign_act(observation)
    zone = observation["zoneId"] or ""
    # A return to an earlier area cannot undo this hero's progression. In
    # ambiguous locations keep the imported encounter and penalty together.
    campaign = matched and act and not any(
        _later_progress(entry, act) for entry in observation["recent"])
    area = observation["areaLevel"]
    fight = campaign and area and 1 <= area <= 85 and "town" not in zone.lower()
    return {**observation, "act": act, "sourceLevel": source_level,
            "playerLevel": level if matched else None,
            "enemyLevel": (area if fight else min(level, 85)) if campaign else None,
            "penalty": -10 * (act - 1) if campaign else None}


def progress_build(xml, tracker, source):
    """Keep the original sanitized XML available for the next update or opt-out."""
    root = ET.fromstring(xml)
    hero = root.find("Build")
    progress = character_progress(tracker, source, int(hero.get("level")))
    if not progress["playerLevel"]:
        return xml, progress
    hero.set("level", str(progress["playerLevel"]))
    hero.set("characterLevelAutoMode", "false")
    if progress["enemyLevel"]:
        config = root.find("Config")
        if config is None:
            config = ET.SubElement(root, "Config", activeConfigSet="1")
            ET.SubElement(config, "ConfigSet", id="1")
        target = _active(config, "ConfigSet")
        for node in list(target):
            if (node.tag in ("Input", "Placeholder")
                    and node.get("name") in ("enemyLevel", "enemyIsBoss", "resistancePenalty")):
                target.remove(node)
        ET.SubElement(target, "Input", name="enemyIsBoss", string="None")
        ET.SubElement(target, "Input", name="enemyLevel", number=str(progress["enemyLevel"]))
        ET.SubElement(target, "Input", name="resistancePenalty", number=str(progress["penalty"]))
    return ET.tostring(root, encoding="utf-8"), progress
