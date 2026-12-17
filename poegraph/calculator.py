"""Import a local PoB2 XML or share code and compare a single equipment change."""

import base64
import binascii
from io import StringIO
import re
import subprocess
from xml.etree import ElementTree as ET
import zlib

from . import combat as combat_config
from .engine import _calculate
from .mathcheck import check_snapshot


MAX_XML = 2 * 1024 * 1024
MAX_CODE = 512 * 1024
MAX_ITEM = 32 * 1024
SLOTS = (
    "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots",
    "Amulet", "Ring 1", "Ring 2", "Belt",
)
# Only a character with AdditionalRingSlot can use this in the buying plan.
# Stand-alone single-slot tools deliberately keep their fixed set of ten.
BUY_SLOTS = (*SLOTS, "Ring 3")
FLASKS = ("Flask 1", "Flask 2")
CHARMS = ("Charm 1", "Charm 2", "Charm 3")
LIMBS = ("Arm 1", "Arm 2", "Leg 1", "Leg 2")
COINS = ("Prospero's Coin 1", "Prospero's Coin 2")
_SECTIONS = {"Build", "Tree", "Items", "Skills", "Config", "Calcs", "Party"}
_MESSAGES = {
    "slot": "Предмет несовместим с выбранным слотом или второй рукой.",
    "item": "PoB не распознал базу предмета. Скопируй предмет целиком на английском.",
    "load": "PoB не смог загрузить сборку. Проверь версию дерева и экспорт.",
}


def _indexed(section, tag):
    rows = {}
    for entry in section.findall(tag):
        key = entry.get("id", "")
        if not re.fullmatch(r"[1-9][0-9]{0,9}", key) or key in rows:
            raise ValueError(f"В экспорте неверный или повторяющийся ID в {tag}.")
        rows[key] = entry
    return rows


def _active(section, tag):
    """Prevent PoB from silently falling back to the first set on a stale ID."""
    groups = _indexed(section, tag)
    key = section.get("active" + tag, "1")
    if not groups and key == "1":
        return section  # Older exports put their data directly in the parent.
    if key not in groups:
        raise ValueError(f"Выбранный набор {tag} отсутствует в экспорте.")
    return groups[key]


def _verify_import(xml: bytes, before: dict):
    """Catch active equipment or passives silently dropped while parsing XML."""
    root = ET.fromstring(xml)
    requested = {int(v) for v in root.find("Tree/Spec").get("nodes").split(",") if v}
    missing = requested.difference(before["allocated"])
    if missing:
        ids = ", ".join(map(str, sorted(missing)[:5]))
        raise ValueError(f"PoB не восстановил узлы активного дерева ({ids}). Обнови экспорт.")
    items = root.find("Items")
    if items is None:
        return
    suffix = {1: "", 2: " Swap", 3: " Set 3"}[before["weaponSet"]]
    relevant = {name + suffix if name.startswith("Weapon ") else name for name in SLOTS}
    if before.get("extraRing"):
        relevant.add("Ring 3")
    def check(key, node):
        if str(before["selected"].get(key, 0)) != node.get("itemId", "0"):
            raise ValueError(f"PoB не восстановил исходный слот {key}. Проверь базу и совместимость.")
    if before.get("shopping"):
        relevant.update((*FLASKS, *CHARMS, *LIMBS))
        if before.get("coins"):
            relevant.update(COINS)
        for socket in root.findall("Tree/Spec/Sockets/Socket"):
            key = "Jewel " + socket.get("nodeId", "")
            if key in before["sockets"]:
                check(key, socket)
    for slot in _active(items, "ItemSet").findall("Slot"):
        key = slot.get("name")
        if key in relevant:
            check(key, slot)


def _decode(build: str) -> bytes:
    if not isinstance(build, str) or not build.strip():
        raise ValueError("Вставь код экспорта или XML из Path of Building 2.")
    if len(build) > MAX_XML:
        raise ValueError("Слишком большой билд. Лимит XML — 2 МиБ.")
    source = build.strip().lstrip("\ufeff")
    if source.startswith("<"):
        xml = source.encode("utf-8")
    else:
        code = "".join(source.split())
        if len(code) > MAX_CODE or not code.isascii() or "://" in code:
            raise ValueError("Нужен код PoB2 до 512 КиБ. Ссылки не загружаются.")
        try:
            compressed = base64.b64decode(code + "=" * (-len(code) % 4), b"-_", validate=True)
            inflater = zlib.decompressobj()
            xml = inflater.decompress(compressed, MAX_XML + 1)
        except (binascii.Error, zlib.error):
            raise ValueError("Код PoB2 не распознан. Проверь, что он скопирован полностью.") from None
        if len(xml) <= MAX_XML and (not inflater.eof or inflater.unused_data):
            raise ValueError("Неполный код или лишние данные за кодом PoB2.")
    if len(xml) > MAX_XML:
        raise ValueError("Размер XML превышает 2 МиБ.")
    if b"\0" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ValueError("Требуется XML в UTF-8 без DTD и объявлений сущностей.")
    return xml


def _prepare(build: str) -> bytes:
    raw = _decode(build)
    depth = 0
    try:
        parser = ET.iterparse(StringIO(raw.decode("utf-8-sig")), events=("start", "end"))
        for index, (event, _) in enumerate(parser):
            depth += 1 if event == "start" else -1
            if depth > 32 or index >= 40000:
                raise ValueError("Слишком сложная структура XML.")
        root = parser.root
    except (ET.ParseError, LookupError, UnicodeError):
        raise ValueError("Не удалось прочитать XML из Path of Building 2.") from None
    if root.tag != "PathOfBuilding2" or len(root.findall("Build")) != 1:
        raise ValueError("Поддерживается только экспорт PathOfBuilding2.")
    character = root.find("Build")
    if not re.fullmatch(r"[1-9]\d?|100", character.get("level", ""), re.ASCII):
        raise ValueError("Укажи уровень персонажа от 1 до 100 в билде.")
    if character.get("targetVersion") != "0_1":
        raise ValueError("Нужен экспорт для текущей версии Path of Building 2.")
    tree = root.find("Tree")
    if tree is None or len(root.findall("Tree")) != 1:
        raise ValueError("Нет дерева пассивных умений PoB2.")
    specs = tree.findall("Spec")
    active = tree.get("activeSpec", "1")
    if not re.fullmatch(r"[1-9][0-9]{0,3}", active) or int(active) > len(specs):
        raise ValueError("В экспорте отсутствует выбранное дерево.")
    spec = specs[int(active) - 1]
    if spec.get("treeVersion") != "1_0" or "nodes" not in spec.attrib:
        raise ValueError("Нужно активное дерево PoE 2 версии 1.0. Обнови его в PoB2.")
    if not (spec.get("classInternalId") or spec.get("classId")):
        raise ValueError("У активного дерева не задан класс персонажа.")
    # Keep only the selected tree. Older inactive trees may require data absent
    # from this checkout. Saved links, profiles and UI panels are never imported.
    root[:] = [section for section in root if section.tag in _SECTIONS]
    if len({section.tag for section in root}) != len(root):
        raise ValueError("В экспорте повторяются разделы билда.")
    tree[:] = [spec]
    tree.set("activeSpec", "1")
    character.set("viewMode", "TREE")
    # Compare every variant at the exported level. PoB's editor auto mode
    # derives a new level from allocated points, even during a passive swap.
    character.set("characterLevelAutoMode", "false")
    # Saved statistics are display caches. Never let a stale value into the worker.
    character[:] = [node for node in character if node.tag not in {"PlayerStat", "MinionStat"}]
    nodes = spec.get("nodes").split(",") if spec.get("nodes") else []
    if len(nodes) > 2048 or any(not re.fullmatch(r"[0-9]{1,10}", n.strip()) for n in nodes):
        raise ValueError("Некорректный ID узла дерева.")
    for section, tag in (("Items", "ItemSet"), ("Skills", "SkillSet"), ("Config", "ConfigSet")):
        parent = root.find(section)
        if parent is None:
            continue
        current = _active(parent, tag)
        if section == "Items":
            items = _indexed(parent, "Item")
            seen = set()
            for slot in current.findall("Slot"):
                key, value = slot.get("name"), slot.get("itemId", "0")
                if key in seen or not key or (value != "0" and value not in items):
                    raise ValueError("Слот повторяется или ссылается на отсутствующую вещь.")
                seen.add(key)
    for node in root.iter():
        if node.tag in {"Item", "CustomModifierBlock"} and len(node.text or "") > MAX_ITEM:
            raise ValueError("Слишком большой блок предмета или модификаторов.")
        if node.tag == "ItemSet" and node.get("weaponSet", "1") not in {"1", "2", "3"}:
            raise ValueError("Неизвестный набор оружия.")
    return ET.tostring(root, encoding="utf-8")


def _mod_warnings(snapshot: dict, stage: str, changed_slot: str = "") -> list[str]:
    # PoB sometimes puts clipboard headers such as "Str: 21" in explicitModLines.
    # Attribute requirements come from the engine's Req* output instead.
    issues = [
        mod for mod in snapshot.pop("unsupported")
        if (not changed_slot or mod["slot"] == changed_slot)
        and not re.fullmatch(r"(Str|Dex|Int|Strength|Dexterity|Intelligence):\s*\d+", mod["line"], re.I)
    ]
    messages = []
    for mod in sorted(issues, key=lambda entry: entry["slot"])[:4]:
        line = " ".join(mod["line"].split())
        if len(line) > 160:
            line = line[:159] + "…"
        reason = "распознал лишь часть свойства" if mod["partial"] else "не распознал свойство"
        messages.append(f'{stage}, {mod["slot"]} — PoB {reason} «{line}» и пропустил всю строку.')
    if len(issues) > 4:
        messages.append(f"{stage} — PoB пропустил ещё {len(issues) - 4} строк со свойствами.")
    return messages


def _attribute_warnings(stats: dict, stage: str, warnings: list[str]) -> None:
    for key, en, ru in (("Str", "Strength", "Сила"), ("Dex", "Dexterity", "Ловкость"),
                        ("Int", "Intelligence", "Интеллект")):
        have, need = stats.get(key), stats.get("Req" + key)
        if have is not None and need is not None and have < need:
            # Replace the matching generic notice with the numeric shortfall.
            prefix = f"You do not meet the {en} requirement of "
            warnings[:] = [message for message in warnings if not message.startswith(prefix)]
            warnings.append(f"{stage} — {ru} {have:g} из {need:g}. Не хватает {need - have:g}.")


def _validate_item(item: str, slot: str) -> str:
    if slot not in SLOTS:
        raise ValueError("Неизвестный слот экипировки.")
    return _item_text(item)


def _item_text(item: str) -> str:
    if not isinstance(item, str) or "\0" in item or len(item.encode("utf-8")) > MAX_ITEM:
        raise ValueError("Ожидается текст одного предмета до 32 КиБ.")
    item = item.strip().replace("\r\n", "\n")
    if item and (not re.match(r"^(?:Item Class: [^\n]+\n)?Rarity: (Normal|Magic|Rare|Unique|Relic)\n", item, re.I)
                 or len(re.findall(r"^Rarity: ", item, re.M | re.I)) != 1):
        raise ValueError("Скопируй весь предмет на английском через Ctrl+C, включая строку Rarity.")
    return item


def calculate(build: str, item: str = "", slot: str = "Weapon 1", *, combat=None) -> dict:
    """Run one private PoB process and return independent before/after snapshots."""
    xml = _prepare(build)
    item = _validate_item(item, slot)
    # Data arguments passed with lua_pushlstring. No user text in Lua source.
    payload = b"\0".join((xml, item.encode("utf-8"), slot.encode("ascii")))
    if combat is not None:
        payload += b"\0" + combat_config.encode(combat)
    try:
        result = _calculate(-1, payload)
    except subprocess.TimeoutExpired:
        raise RuntimeError("PoB не успел завершить расчёт за минуту.") from None
    except (RuntimeError, ValueError, OSError):
        raise RuntimeError("Ошибка расчёта PoB2. Проверь экспорт и наличие локального движка.") from None
    if result.get("error"):
        raise ValueError(_MESSAGES.get(result["error"], _MESSAGES["load"]))
    if combat is not None:
        result["cleanBuild"] = combat_config.configured_xml(xml, combat, result.pop("combatInputs", {}))
    warnings = result["warnings"]
    before, after = result["before"], result["after"]
    _verify_import(xml, before)
    stage = "До замены" if after else "В билде"
    warnings.extend(check_snapshot(before))
    warnings.extend(_mod_warnings(before, stage))
    _attribute_warnings(before["stats"], stage, warnings)
    if after:
        warnings.extend(check_snapshot(after))
        warnings.extend(_mod_warnings(after, "После замены", slot))
        _attribute_warnings(after["stats"], "После замены", warnings)
        if before["skill"] != after["skill"]:
            warnings.append("При замене изменилось основное умение. Сравнение урона условное.")
        for key in before["items"].keys() - after["items"].keys():
            warnings.append(f"При замене освободился слот {key}.")
    result["warnings"] = list(dict.fromkeys(warnings))
    return result
