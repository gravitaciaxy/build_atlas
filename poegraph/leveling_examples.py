"""Synthetic PoB 2 examples. No player profiles, saved stats or recommendations."""
import json
from xml.etree import ElementTree as ET

from .store import ROOT


# Tree position and classInternalId differ for several PoE 2 1.0 classes.
# Keep both to match the identifiers used by real exports.
# Class, classId, classInternalId, gem name, base item, primary effect (if non-standard).
_CASES = (
    ("Druid", 10, 11, "Furious Slam", "Nettle Talisman", None),
    ("Duelist", 3, 3, "Charged Slash", "Bastard Sword", None),
    ("Huntress", 7, 8, "Rake", "Ironhead Spear", None),
    ("Mercenary", 8, 9, "High Velocity Rounds", "Makeshift Crossbow", "HighVelocityRoundsAmmoPlayer"),
    ("Monk", 9, 10, "Glacial Cascade", "Wrapped Quarterstaff", None),
    ("Ranger", 2, 2, "Lightning Arrow", "Shortbow", None),
    ("Shadow", 4, 4, "Viper Strike", "Crone Knife", None),
    ("Sorceress", 6, 7, "Fireball", "Ashen Staff", None),
    ("Warrior", 5, 6, "Rolling Slam", "Felled Greatclub", None),
    ("Witch", 1, 1, "Essence Drain", "Withered Wand", None),
)

_GRANTS = {
    "Ashen Staff": "Level 3 Firebolt",
    "Ironhead Spear": "Spear Throw",
    "Withered Wand": "Level 3 Chaos Bolt",
}


def examples() -> dict[str, str]:
    """Return a level 17 PoB XML for each base class, before choosing an ascendancy."""
    # Share the bundled demo's Act 2 encounter and quest flags. Without explicit
    # settings, PoB grants rewards from later acts even to a low-level character.
    config = ET.tostring(ET.parse(ROOT / "data/example.xml").find("Config"), encoding="unicode")
    builds = {}
    for hero, index, internal, skill, weapon, effect in _CASES:
        variant = skill.replace(" ", "")
        effect = effect or variant + "Player"
        # SkillsTab.lua saves gameId, which can differ from the key in Gems.lua.
        folder = "Gem" if variant in ("Rake", "HighVelocityRounds", "Fireball") else "Gems"
        grant = _GRANTS.get(weapon)
        implicits = f"1\nGrants Skill: {grant}" if grant else "0"
        builds[hero] = f'''<PathOfBuilding2>
  <Build level="17" className="{hero}" ascendClassName="None" targetVersion="0_1"
         viewMode="TREE" mainSocketGroup="1" characterLevelAutoMode="false"/>
  <Tree activeSpec="1">
    <Spec treeVersion="1_0" classId="{index}" classInternalId="{internal}"
          ascendClassId="0" ascendancyInternalId="" nodes=""/>
  </Tree>
  <Skills activeSkillSet="1">
    <SkillSet id="1">
      <Skill enabled="true" includeInFullDPS="true" set1="true" set2="true" mainActiveSkill="1">
        <Gem nameSpec="{skill}" skillId="{effect}" gemId="Metadata/Items/{folder}/SkillGem{variant}"
             variantId="{variant}" level="3" quality="0" enabled="true"/>
      </Skill>
    </SkillSet>
  </Skills>
  <Items activeItemSet="1">
    <Item id="1">
Rarity: NORMAL
{weapon}
Quality: 0
Item Level: 8
Implicits: {implicits}
    </Item>
    <ItemSet id="1" weaponSet="1"><Slot name="Weapon 1" itemId="1"/></ItemSet>
  </Items>
  {config}
</PathOfBuilding2>'''
    return builds


if __name__ == "__main__":
    print(json.dumps(examples()))
