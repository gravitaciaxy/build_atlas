"""Convert an official GGG PoE 2 Character response to PoB XML, entirely offline.

The API shape is documented at https://www.pathofexile.com/developer/docs/reference
under Character, Item, ItemMod and ItemProperty. Only the fields consumed by
the pinned ImportTab are forwarded. No OAuth, account or profile data is needed.
"""

import json
import re
import subprocess
from xml.etree import ElementTree as ET

from .calculator import _active, _prepare, calculate
from .engine import _calculate
from .leveling_guides import active_gems
from .skill_roles import socket_groups


MAX_JSON = 2 * 1024 * 1024
_RARITY = {"Normal": 0, "Magic": 1, "Rare": 2, "Unique": 3}
_FLAGS = ("corrupted", "doubleCorrupted", "fractured", "mutated", "desecrated", "duplicated",
          "mirrored", "sanctified", "support")

# RePoE 70f3cab9de23ffec9f1f514741074f02380405ab, data/passive_skill_trees/Default.json
# Only QuestFlagRewardPassive* (is_free, no point cost). Values are PoB 0.26
# QuestRewards.lua Info fields. Choice overrides must match a native option.
_QUEST_FLAGS = {
    34570: "Beira", 46213: "King In The Mists", 17386: "Candlemass",
    49308: "Sisters of Garukhan Shrine", 14354: "Ignagduk", 49123: "Blackjaw",
    9654: "Silent Hall", 48343: "Molten Shrine", 55625: "Lythara",
    22820: "Medallion", 52660: "Venom Draught", 30762: "Tawhoa's Test",
    61559: "Tasalio's Test", 7855: "Ngamahu's Test", 64768: "Goddess of Justice",
    61963: "Tribal Medicine",
    # No matching config switch yet. Surface these explicitly as unconfirmed.
    7753: "Uhtred's Boon", 44745: "Vorana's Boon", 57906: "Medved's Boon",
}


def _text(value, size=256, *, empty=False, multiline=False):
    if (not isinstance(value, str) or len(value) > size or (not empty and not value.strip())
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value)
            or (not multiline and ("\n" in value or "\r" in value))):
        raise ValueError("Некорректное текстовое поле в данных героя.")
    return value


def _uint(value, maximum=2**32-1):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Неверное числовое поле в данных героя.")
    return value


def _array(value, maximum=128):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError("Некорректный список в данных героя.")
    return value


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Проверь формат ответа с данными персонажа PoE 2.")
    return value


def _mapping(value):
    # GGG sometimes serializes an empty dictionary as [].
    return {} if value == [] else _object(value)


def _properties(entries):
    result = []
    for prop in _array(entries):
        name = _text(_object(prop).get("name"), 1024, empty=True)
        values = []
        for pair in _array(prop.get("values", []), 32):
            if not _array(pair, 2):
                raise ValueError("Пустое значение свойства.")
            values.append([_text(pair[0], 1024, empty=True), _uint(pair[1]) if len(pair) > 1 else 0])
        if values:
            result.append({"name": name, "values": values})
    return result


def _mod(value):
    if isinstance(value, str):
        return _text(value, 4096, multiline=True)
    flags = _object(_object(value).get("flags", {}))
    return {"description": _text(value.get("description"), 4096, multiline=True),
            "flags": {k: True for k in ("fractured", "crafted", "mutated", "desecrated")
                      if flags.get(k) is True}}


def _item(source, uid, warnings, *, skill=False, nested=False):
    raw = _object(source)
    name = _text(raw.get("typeLine") or raw.get("baseType"))
    item = {"typeLine": name, "baseType": _text(raw.get("baseType") or name),
            "properties": _properties(raw.get("properties", []))}
    for flag in _FLAGS:
        if flag in raw:
            if type(raw[flag]) is not bool:
                raise ValueError("Неверное поле состояния предмета.")
            item[flag] = raw[flag]
    children = _array(raw.get("socketedItems", []), 32)
    if children and nested:
        raise ValueError("Вложенные гнёзда не поддерживаются.")
    if children:
        item["socketedItems"] = [_item(child, f"{uid}-{n}", warnings, skill=skill, nested=True)
                                 for n, child in enumerate(children)]
    if skill:
        # A skill granted by the tree or gear may also appear in skills[].
        # Keep the explicit origin separate from a missing inventoryId on
        # partial exports, which is not evidence that the skill is granted.
        if not nested and raw.get("inventoryId") == "AscendancySkills":
            item["grantSource"] = "tree"
        elif not nested and "inventoryId" in raw and raw["inventoryId"] is None:
            item["grantSource"] = "item"
        item["weaponRequirements"] = _properties(raw.get("weaponRequirements", []))
        if not any(p["name"] == "Level" for p in item["properties"]) and not item.get("support"):
            warnings.append(f"Для {name} не указан уровень. Проверь значение, выбранное PoB.")
        return item
    # Native ImportItem compares uniqueID to detect duplicates. Distinct,
    # process-local ordinals prevent missing IDs collapsing into one item.
    item.update(id=uid, name=_text(raw.get("name", ""), empty=True),
                ilvl=_uint(raw.get("ilvl", 0), 1000))
    frame = raw.get("frameType")
    if frame is None:
        frame = _RARITY.get(_text(raw.get("rarity", ""), empty=True))
    if frame is not None:
        item["frameType"] = _uint(frame, 255)
    if nested and ("socket" in raw or item["baseType"] in {"Diamond", "Emerald", "Ruby", "Sapphire"}):
        item["socket"] = _uint(raw.get("socket"), 63)
    elif not nested:
        item["inventoryId"] = _text(raw.get("inventoryId"), 64)
        if item["inventoryId"] in ("Flask", "Chakra", "PassiveJewels"):
            item["x"] = _uint(raw.get("x"), 2048)
    for key in ("requirements", "grantedSkills"):
        if key in raw:
            item[key] = _properties(raw[key])
    for key in ("explicitMods", "implicitMods"):
        if key in raw:
            item[key] = [_mod(entry) for entry in _array(raw[key])]
    for key in ("runeMods", "enchantMods", "flavourText"):
        if key in raw:
            item[key] = [_text(entry, 4096, multiline=True, empty=True) for entry in _array(raw[key])]
    if "sockets" in raw:
        item["sockets"] = [{"type": _text(_object(s).get("type", ""), empty=True)}
                           for s in _array(raw["sockets"], 64)]
    if raw.get("identified") is False or raw.get("bondedMods"):
        warnings.append(f"Проверь нераскрытые или связанные свойства {name} в PoB.")
    return item


def _prepare_character(data):
    if not isinstance(data, dict):
        raise ValueError("Нужен JSON одного персонажа PoE 2.")
    try:
        size = len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ValueError("Не удалось прочитать данные героя в формате JSON.") from None
    if size > MAX_JSON:
        raise ValueError("Ответ с данными героя превышает 2 МиБ.")
    char = _object(data.get("character", data))
    if not all(key in char for key in ("level", "class", "passives", "equipment", "skills")):
        raise ValueError("Нужна полная запись персонажа PoE 2 с деревом, экипировкой и умениями.")
    if char.get("deleted") or char.get("expired"):
        raise ValueError("Персонаж удалён или недоступен.")
    level = _uint(char["level"], 100)
    if level == 0:
        raise ValueError("Некорректный уровень персонажа.")
    warnings = []
    p = _object(char["passives"])
    if "hashes" not in p or "hashes_ex" in p or p.get("mastery_effects") or p.get("alternate_ascendancy"):
        raise ValueError("Ожидается дерево из ответа PoE 2.")
    hashes = [_uint(v) for v in _array(p["hashes"], 2048)]
    sets = {}
    for key, group in _mapping(p.get("specialisations", {})).items():
        if key not in ("set1", "set2", "set3"):
            raise ValueError("Неизвестный набор пассивок.")
        sets[key] = [_uint(v) for v in _array(group, 256)]
    all_nodes = hashes + [v for group in sets.values() for v in group]
    if len(set(all_nodes)) != len(all_nodes):
        raise ValueError("В дереве повторяются ID распределённых пассивок.")
    overrides, quest_options = {}, {}
    for key, info in _mapping(p.get("skill_overrides", {})).items():
        if not isinstance(key, str) or not re.fullmatch(r"[0-9]{1,10}", key):
            raise ValueError("Неизвестный ID варианта пассивки.")
        # A claimed choice reward (e.g. Medallion) can have a null entry.
        # Its flag still goes through native quest validation below. Never
        # choose an option on the player's behalf or drop a real passive.
        if int(key) in _QUEST_FLAGS and int(key) in hashes:
            if info is None:
                continue
            reward = _object(info)
            if (reward.get("isFree") is not True or not isinstance(reward.get("id"), str)
                    or not re.fullmatch(r"QuestFlagRewardPassive[A-Za-z0-9_]{1,100}", reward["id"])
                    or key != str(int(key))):
                raise ValueError("Награда задания указана как распределяемая пассивка.")
            # Validate the selected reward against PoB's own definitions.
            # Never grant arbitrary stats or forward a free choice to the tree.
            quest_options[_QUEST_FLAGS[int(key)]] = [
                _text(line, 1024, multiline=True) for line in _array(reward.get("stats", []), 16)]
            continue
        if _object(info).get("name"):
            overrides[key] = {"name": _text(info["name"])}
        else:
            warnings.append(f"Узел {key} пришёл без имени варианта. Проверь распределение атрибутов.")
    flags = {_QUEST_FLAGS[n]: True for n in hashes if n in _QUEST_FLAGS}
    if any(n in _QUEST_FLAGS for slot in sets.values() for n in slot) or any(
            int(key) in _QUEST_FLAGS for key in overrides):
        raise ValueError("Награда задания указана как распределяемая пассивка.")
    if "quest_stats" not in p:
        warnings.append("В ответе нет quest_stats. Проверь выбор наград в PoB.")
    if "jewels" not in char:
        warnings.append("В ответе нет списка самоцветов.")
    jewels = {}
    for key, entry in _mapping(p.get("jewel_data", {})).items():
        if not isinstance(key, str) or not re.fullmatch(r"[0-9]{1,6}", key):
            raise ValueError("Некорректный индекс самоцвета.")
        if _object(entry).get("subgraph"):
            raise ValueError("Самоцвет с поддеревом в этом импорте не поддерживается.")
        jewels[key] = {"type": _text(entry.get("type"))}
        for name in ("radius", "radiusMin"):
            if name in entry:
                jewels[key][name] = _uint(entry[name])
    clean = {
        "name": "", "league": "", "class": _text(char["class"], 80), "level": level,
        "questFlags": flags, "questOptions": quest_options,
        "passives": {"hashes": [n for n in hashes if n not in _QUEST_FLAGS],
                     "specialisations": sets, "skill_overrides": overrides,
                     "jewel_data": jewels, "quest_stats": [
                         _text(v, 2048, multiline=True) for v in _array(p.get("quest_stats", []), 512)
                     ]},
    }
    positions = set()
    for field in ("equipment", "jewels", "skills"):
        entries = _array(char.get(field, []))
        clean[field] = []
        for i, raw in enumerate(entries):
            item = _item(raw, f"local-{field}-{i}", warnings, skill=field == "skills")
            if field != "skills":
                slot = item["inventoryId"], item.get("x")
                if slot in positions:
                    raise ValueError("В ответе несколько вещей занимают один слот.")
                positions.add(slot)
            clean[field].append(item)
    if not clean["skills"]:
        warnings.append("Список умений пуст. PoB может показывать стандартную атаку.")
    if not clean["equipment"]:
        warnings.append("Список экипировки пуст.")
    return clean, warnings


def import_character(data: dict) -> dict:
    """Convert either {character: ...} or its inner Character object, then reopen the XML."""
    char, warnings = _prepare_character(data)
    try:
        result = _calculate(-3, json.dumps(char, ensure_ascii=False).encode("utf-8"))
    except subprocess.TimeoutExpired:
        raise RuntimeError("PoB не успел импортировать персонажа за минуту.") from None
    except (RuntimeError, ValueError, OSError):
        raise RuntimeError("Не удалось импортировать героя. Проверь версию данных PoE 2 и локальный PoB.") from None
    if result.get("error") == "class":
        raise ValueError("Класс или восхождение не распознаны этой версией PoB.")
    if result.get("error") == "jewel":
        raise ValueError("PoB не распознал расположение одного из самоцветов дерева.")
    if not result.get("xml"):
        raise RuntimeError("PoB не создал XML персонажа.")
    before = result["snapshot"]
    p = char["passives"]
    requested = set(p["hashes"]).union(*p["specialisations"].values())
    lost = requested.difference(before["allocated"])
    if lost:
        ids = ", ".join(map(str, sorted(lost)[:6]))
        raise ValueError(f"Дерево несовместимо с закреплённым PoB. Не найдены узлы {ids}.")
    pending = sorted(result["unresolvedRewards"])
    if pending:
        warnings.append("PoB не подтвердил награды " + ", ".join(pending) + ". Проверь их вручную.")
    if result["unresolved"]:
        warnings.append("PoB не подтвердил варианты узлов " + ", ".join(sorted(result["unresolved"])[:8]) + ".")
    for item in char["equipment"] + char["jewels"]:
        if item["id"] not in result["imported"]:
            warnings.append(f'PoB не подтвердил импорт {item["inventoryId"]} · {item["typeLine"]}.')
    for notice in result["notices"]:
        names = ", ".join(notice.splitlines()[1:])[:500]
        warnings.append(f"PoB пропустил нераспознанные камни — {names}.")
    xml = _prepare(result["xml"]).decode("utf-8")
    spec = ET.fromstring(xml).find("Tree/Spec")
    saved = {int(n) for n in spec.get("nodes", "").split(",") if n}
    if not requested.issubset(saved):
        raise ValueError("PoB не сохранил все распределённые пассивки в XML.")
    for key, ids in p["specialisations"].items():
        group = spec.find("WeaponSet" + key[-1])
        actual = set(map(int, group.get("nodes").split(","))) if group is not None and group.get("nodes") else set()
        if actual != set(ids):
            raise ValueError("PoB не сохранил распределение очков между наборами.")
    reopened = calculate(xml)
    summary = reopened["before"]
    if summary["level"] != char["level"] or any(
        before.get(k) != summary.get(k)
        for k in ("className", "ascendancy", "items", "weaponSet", "skillId", "mainGroup", "enemy", "enemyLevel")
    ) or any(
        before["stats"].get(k) != summary["stats"].get(k)
        for k in ("Life", "Mana", "Spirit", "FireResist", "ColdResist", "LightningResist")
    ):
        raise RuntimeError("При проверке XML изменились данные героя. Импорт отклонён.")
    # Keep import losses separate from warnings about this specific fight.
    # The latter become stale when using the location from Client.txt.
    import_warnings = list(dict.fromkeys(warnings))
    warnings.extend(reopened["warnings"])
    if act := result.get("act"):
        warnings.append(f"По оценке PoB сейчас акт {act}. Для расчёта выбран обычный противник "
                        f"ур. {summary['enemyLevel']}, штраф сопротивлений {(1 - act) * 10}%.")
    else:
        warnings.append(f'PoB выбрал умение {summary["skill"]} и противника '
                        f'{summary.get("enemy") or "по умолчанию"} ур. {summary.get("enemyLevel", "—")}. '
                        "Проверь бой и оценочный штраф сопротивлений перед сравнением.")
    return {"build": xml, "warnings": list(dict.fromkeys(warnings)), "importWarnings": import_warnings,
            "groups": result["groups"],
            "verified": not pending, "questRewards": sorted(set(char["questFlags"]) - set(pending)),
            **{k: summary.get(k) for k in (
                "className", "ascendancy", "level", "mainGroup", "skill", "enemy", "enemyLevel", "items"
            )}}


def import_character_json(raw: str | bytes) -> dict:
    """Accept the contents of a local UTF-8 JSON file, without resolving paths or URLs."""
    if not isinstance(raw, (str, bytes)) or len(raw) > MAX_JSON:
        raise ValueError("Ожидается файл JSON до 2 МиБ.")
    try:
        text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw.lstrip("\ufeff")
        data = json.loads(text)
    except (UnicodeError, RecursionError, ValueError):
        raise ValueError("Не удалось прочитать JSON персонажа в UTF-8.") from None
    return import_character(data)


def select_group(build: str, index: int) -> dict:
    """Choose one enabled 1-based group on the active skill set of an imported copy."""
    root = ET.fromstring(_prepare(build))
    groups = socket_groups(root)
    if type(index) is not int or not 1 <= index <= len(groups):
        raise ValueError("Такой группы умений нет в активном наборе.")
    group = groups[index - 1]
    items = root.find("Items")
    current = _active(items, "ItemSet").get("weaponSet", "1") if items is not None else "1"
    if current not in ("1", "2", "3") or not active_gems(group, int(current)):
        raise ValueError("Группа отключена или недоступна с текущей экипировкой.")
    hero = root.find("Build")
    hero.attrib.pop("mainSkillIndex", None)  # Legacy selector takes priority over mainSocketGroup.
    hero.set("mainSocketGroup", str(index))
    xml = ET.tostring(root, encoding="unicode")
    confirmed = calculate(xml)["before"]
    if confirmed.get("mainGroup") != index or confirmed.get("disabled"):
        raise ValueError("PoB не подтвердил выбранную группу. Проверь требования умения и предметы.")
    return {"build": xml}
