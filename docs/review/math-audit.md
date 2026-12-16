# Сверка математики и условий боя

Для проверки использован локальный [PoB 2 v0.26.0, ревизия 3d6df1a](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/3d6df1a6600976d50131baa5698e606f31e51db5). Данные и настройки аккаунтов не использовались.

## Исправленные ошибки

| Случай | До исправления | Что проверяет тест |
|---|---|---|
| Автоуровень в XML | У примера 17-го уровня редактор выводил 13-й по числу пассивок. Изменение дерева могло заодно поднять уровень. | [Калькулятор](../../tests/test_calculator.py) сохраняет уровень 17 и 334 здоровья до и после замены. В копии для расчёта автоматическая смена уровня выключена. |
| Неподходящая поддержка | Charged Slash с Ailith’s Chimes ошибочно получал Power. | [Сценарии боя](../../tests/test_combat.py) требуют, чтобы [PoB применил поддержку к этому умению](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/3d6df1a6600976d50131baa5698e606f31e51db5/src/Modules/CalcActiveSkill.lua#L198-L240). Совместимая Frenzied Riposte даёт один Frenzy. |
| Другой комплект | Sniper’s Mark только из второго комплекта давала Frenzy в первом. | В авторежиме источники должны действовать в выбранном наборе. [Список умений PoB объединяет несколько комплектов](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/3d6df1a6600976d50131baa5698e606f31e51db5/src/Modules/CalcSetup.lua#L2620-L2660). |
| Нулевой или неизвестный источник | Строка «Gain 0 Rage on Melee Hit» давала 30 ярости. Произвольный текст после «Gain a Frenzy Charge when» тоже считался источником. | Условия в [combat.py](../../poegraph/combat.py) учитывают положительные величины, известные события, тип оружия и потерю ярости при достижении максимума. |
| Публичное значение удара | Замена `stats.AverageHit` у Fireball не выявлялась при совпадении внутреннего `AverageHit.1`. | [Тест урона](../../tests/test_math_damage.py) меняет показанный результат, отдельно меняет прибавку огня и флаг удачного критического броска. Все подмены обнаруживаются. |

## Численные результаты

На [десяти исходных примерах](../../poegraph/leveling_examples.py) и шести дополнительных случаях для Huntress выполнено 56 расчётов. **3 452 числовых сравнения совпали, расхождений нет.** В десяти случаях с Chaos Inoculation множитель получаемого урона хаосом равен нулю. Конечный `ChaosMaximumHitTaken` отсутствует в ответе, поэтому десять таких сравнений указаны в `skipped`.

| Набор | Случаев | Числовых сравнений | Особенности |
|---|---:|---:|---|
| Исходные | 10 | 598 | Герой и противник 17-го уровня |
| Скорость и крит | 10 | 598 | Скорость атак и чар, множитель критического удара, эффективность расхода маны |
| Защита | 10 | 598 | Броня, уклонение, энергетический щит, блок, урон в ману |
| Конвертация | 10 | 722 | Холод, молния, дополнительный хаос, отравление и кровотечение |
| Chaos Inoculation | 10 | 588 | Единица здоровья, иммунитет к хаосу |
| Huntress | 6 | 348 | Разные типы входящего удара, избегание, восстановление при блоке, худший из 1, 2 или 4 бросков |

Четыре изменённых набора используют героя 93-го уровня, камень 20-го уровня с качеством 20% и противника Pinnacle 84-го уровня. Это искусственные комбинации для проверки арифметики. У части из них требования камней выше имеющихся характеристик. По ним нельзя ранжировать игровые билды.

У Huntress в режиме Average рейтинг отклонения равен 259,2, шанс с удачным броском составляет 53,76%, а доля предотвращённого урона равна 50%. Ожидаемое число попаданий с учётом блока, восстановления и избегания по типам урона равно 12,815715, итоговый EHP равен 992,18. При обнулении восстановления только в операндах Python тест обнаруживает расхождение.

Сверка повторяет [арифметику отдельных этапов](../mathcheck.md). PoB по-прежнему разбирает модификаторы, выбирает применимые эффекты и сообщает диапазоны после защиты врага. Для состояний боя подразумевается срабатывание распознанного условия. Доля времени с баффом и последовательность действий игрока не измерялись.

## Как повторить

Команда запускает регрессионные тесты на Windows с локальным движком и базой проекта.

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_mathcheck tests.test_math_formulas tests.test_math_damage tests.test_class_imports tests.test_calculator tests.test_combat
```

<details>
<summary>Отдельный прогон всех 56 сценариев из корня проекта в PowerShell</summary>

```powershell
@'
from xml.etree import ElementTree as ET
from poegraph.calculator import calculate
from poegraph.leveling_examples import examples

profiles = {
    "plain": "",
    "fast": """100% increased Attack Speed
75% increased Cast Speed
+50 to Dexterity
+50 to Strength
+50 to Intelligence
+20% to Critical Hit Chance
120% increased Critical Hit Chance
150% increased Critical Damage Bonus
30% increased Mana Cost Efficiency
25% increased Skill Effect Duration""",
    "hard": """250% increased maximum Life
+400 to maximum Life
+1500 to maximum Energy Shield
30% of Damage is taken from Mana before Life
+8500 to Armour
+6800 to Evasion Rating
+85% to all Elemental Resistances
+36% to Chaos Resistance
20% additional Physical Damage Reduction
+20% Chance to Block
+5% to all Maximum Elemental Resistances
30% increased Mana Regeneration Rate
Regenerate 2% of Life per second""",
    "combo": """25% increased Damage
Adds 6 to 13 Cold Damage to Attacks
Adds 6 to 13 Cold Damage to Spells
50% of Physical Damage Converted to Cold Damage
50% of Lightning Damage Converted to Cold Damage
Gain 33% of Damage as Extra Chaos Damage
Gain 25% of Physical Damage as Extra Lightning Damage
100% chance to Poison on Hit
100% chance to Bleed on Hit
15% increased Magnitude of Ailments you inflict
20% increased Critical Hit Chance
+40% to Critical Damage Bonus""",
    "ci": """Chaos Inoculation
+1200 to maximum Energy Shield
10% of Damage is taken from Mana before Life
+4500 to Armour
+600 to Evasion Rating
+75% to all Elemental Resistances
Cannot Evade
Resolute Technique""",
}
defence = """+20% Chance to Block
Recover 8 Life when you Block
30% chance to Avoid Physical Damage from Hits
20% chance to Avoid Fire Damage from Hits
10% chance to Avoid Projectiles
+500 to Armour
+300 to Evasion Rating
Gain Deflection Rating equal to 40% of Evasion Rating
Gain Deflection Rating equal to 10% of Armour
50% increased Deflection Rating
Chance to Deflect is Lucky
Prevent +10% of Damage from Deflected Hits"""
extra = """+220 to maximum Energy Shield
30% of Damage is taken from Mana before Life
Recover 5% of Energy Shield when you Block"""
categories = ["Average", "Melee", "Projectile", "Spell", "SpellProjectile", "Untyped"]

def scenarios():
    for hero, xml in examples().items():
        for label, mods in profiles.items():
            root = ET.fromstring(xml)
            if mods:
                cfg = root.find("Config/ConfigSet")
                root.find("Build").set("level", "93")
                root.find("Skills/SkillSet/Skill/Gem").attrib.update(level="20", quality="20")
                cfg.find("Input[@name='enemyLevel']").set("number", "84")
                cfg.find("Input[@name='enemyIsBoss']").set("string", "Pinnacle")
                ET.SubElement(cfg, "CustomModifierBlock", enabled="true").text = mods
            yield label, hero, root
    for i, category in enumerate(categories):
        root = ET.fromstring(examples()["Huntress"])
        cfg = root.find("Config/ConfigSet")
        mods = defence + ("\n" + extra if i % 2 else "")
        ET.SubElement(cfg, "CustomModifierBlock", enabled="true").text = mods
        ET.SubElement(cfg, "Input", name="enemyDamageType", string=category)
        ET.SubElement(cfg, "Input", name="EHPUnluckyWorstOf", number=str((1, 2, 4)[i % 3]))
        yield category, "Huntress", root

total = skipped = 0
for label, hero, root in scenarios():
    row = calculate(ET.tostring(root, encoding="unicode"))["before"]
    audit = row["crosscheck"]
    print(label, hero, len(audit["checks"]), audit["failed"], audit["skipped"])
    assert not row["disabled"] and not audit["failed"] and not audit["unverified"]
    assert audit["skipped"] == (["ChaosMaximumHitTaken"] if label == "ci" else [])
    total += len(audit["checks"])
    skipped += len(audit["skipped"])
print(total, skipped)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

</details>
