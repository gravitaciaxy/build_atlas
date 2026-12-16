"""Build separate clearing and boss encounters from the same PoB character."""

from xml.etree import ElementTree as ET

from .calculator import _active, _prepare
from .leveling_guides import active_gems


def socket_groups(root):
    """PoB keeps disabled groups in the index but stores removed groups separately."""
    skills = root.find("Skills")
    if skills is None:
        return []
    return [g for g in _active(skills, "SkillSet").findall("Skill") if g.get("removed") != "true"]


def enabled_gems(group, weapon_set):
    """An ordinary socket group usable with the current weapon set."""
    return [] if group.get("source") else active_gems(group, weapon_set)


def _skill_name(groups, index, weapon_set):
    if type(index) is not int or not 1 <= index <= len(groups):
        raise ValueError("Такой группы умений нет в активном наборе.")
    gems = enabled_gems(groups[index - 1], weapon_set)
    if (not gems or "/SupportGem" in gems[0].get("gemId", "")
            or gems[0].get("skillId", "").startswith("Support")):
        raise ValueError("Группа отключена или недоступна с текущей экипировкой.")
    name = gems[0].get("nameSpec", "").strip()
    if not 0 < len(name) <= 120:
        raise ValueError("Проверь названия камней в PoB.")
    return name


def scenarios(xml: bytes, roles: dict) -> list[dict]:
    """Keep PoB's 1-based group indices, including disabled but not removed groups."""
    if (not isinstance(roles, dict) or set(roles) - {"clear", "boss", "bossWeight"}
            or not {"clear", "boss"} <= roles.keys() or roles["clear"] == roles["boss"]
            or type(roles.get("bossWeight", 50)) is not int or roles.get("bossWeight", 50) not in (25, 50, 75)):
        raise ValueError("Проверь поля запроса оптимизации.")
    boss_weight = roles.get("bossWeight", 50) / 100
    if not isinstance(xml, bytes):
        raise ValueError("Не удалось прочитать XML из Path of Building 2.")
    try:
        root = ET.fromstring(_prepare(xml.decode("utf-8-sig")))
    except UnicodeError:
        raise ValueError("Не удалось прочитать XML из Path of Building 2.") from None
    groups, items = socket_groups(root), root.find("Items")
    weapon_set = int(_active(items, "ItemSet").get("weaponSet", "1")) if items is not None else 1
    config = root.find("Config")
    if config is None:
        config = ET.SubElement(root, "Config", activeConfigSet="1")
        ET.SubElement(config, "ConfigSet", id="1")
    current = _active(config, "ConfigSet")
    for node in list(current):
        if node.tag in ("Input", "Placeholder") and node.get("name") == "enemyIsBoss":
            current.remove(node)
    target = ET.SubElement(current, "Input", name="enemyIsBoss")
    build = root.find("Build")
    build.attrib.pop("mainSkillIndex", None)
    result = []
    for role, enemy, weight in (("clear", "None", 1 - boss_weight), ("boss", "Boss", boss_weight)):
        index = roles[role]
        name = _skill_name(groups, index, weapon_set)
        build.set("mainSocketGroup", str(index))
        target.set("string", enemy)
        result.append(dict(role=role, group=index, skill=name, enemy=enemy, weight=weight,
                           xml=ET.tostring(root, encoding="utf-8")))
    return result
