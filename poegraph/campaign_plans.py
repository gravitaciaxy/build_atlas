"""Original Build Atlas campaign routes. The graph supplies game requirements."""
from .leveling_guides import gem_catalogue


# The first group is the recommended primary for this stage. Other groups
# are separate buttons to add to the rotation, never supports for that gem.
ROUTES = {
    "Druid": ("melee", [
        (1, ["Furious Slam", "Fist of War I"]),
        (14, ["Furious Slam", "Fist of War I", "Magnified Area I"], ["Fury of the Mountain"]),
        (22, ["Furious Slam", "Fist of War I", "Aftershock I"], ["Ferocious Roar"], ["Fury of the Mountain"]),
        (41, ["Furious Slam", "Fist of War II", "Aftershock I", "Magnified Area I"], ["Ferocious Roar"], ["Rampage"]),
    ]),
    "Duelist": ("melee", [
        (1, ["Charged Slash", "Lightning Attunement"]),
        (14, ["Charged Slash", "Lightning Attunement", "Chain I"]),
        (22, ["Charged Slash", "Lightning Attunement", "Elemental Armament II"]),
        (41, ["Charged Slash", "Lightning Attunement", "Elemental Armament II", "Static Shocks"]),
    ]),
    "Huntress": ("melee", [
        (1, ["Whirling Slash", "Rapid Attacks I"], ["Disengage"]),
        (6, ["Rake", "Brutality I", "Open Wound"], ["Disengage"]),
        (22, ["Rake", "Brutality II", "Open Wound"], ["Blood Hunt"], ["Disengage"]),
        (41, ["Rake", "Brutality II", "Open Wound", "Deep Cuts I"], ["Blood Hunt", "Rapid Attacks I"], ["Disengage"]),
    ]),
    "Mercenary": ("projectile", [
        (1, ["Armour Piercing Rounds", "Armour Demolisher I"]),
        (6, ["High Velocity Rounds", "Double Barrel I"], ["Armour Piercing Rounds", "Armour Demolisher I"]),
        (22, ["High Velocity Rounds", "Double Barrel I", "Brutality I"], ["Armour Piercing Rounds", "Armour Demolisher I"], ["Explosive Grenade"]),
        (41, ["High Velocity Rounds", "Double Barrel II", "Brutality II", "Longshot I"], ["Armour Piercing Rounds", "Armour Demolisher I"], ["Explosive Grenade", "Magnified Area I"]),
    ]),
    "Monk": ("melee", [
        (1, ["Glacial Cascade", "Cold Attunement"], ["Frozen Locus"]),
        (6, ["Glacial Cascade", "Cold Attunement"], ["Tempest Bell"], ["Frozen Locus"]),
        (14, ["Glacial Cascade", "Cold Attunement", "Concentrated Area"], ["Ice Strike"], ["Tempest Bell"]),
        (41, ["Glacial Cascade", "Cold Attunement", "Concentrated Area", "Frozen Spite"], ["Ice Strike"], ["Tempest Bell"], ["Shattering Palm"]),
    ]),
    "Ranger": ("projectile", [
        (1, ["Lightning Arrow", "Lightning Attunement"], ["Lightning Rod"]),
        (14, ["Lightning Arrow", "Lightning Attunement", "Chain I"], ["Lightning Rod", "Multishot I"], ["Barrage"]),
        (22, ["Lightning Arrow", "Lightning Attunement", "Chain I"], ["Lightning Rod", "Multishot I"], ["Voltaic Mark"]),
        (41, ["Lightning Arrow", "Lightning Attunement", "Chain I", "Shock Conduction I"], ["Lightning Rod", "Multishot I", "Elemental Armament II"], ["Voltaic Mark"]),
    ]),
    "Shadow": ("melee", [
        (1, ["Viper Strike", "Escalating Poison"]),
        (6, ["Viper Strike", "Escalating Poison"], ["Pestilent Volley", "Rapid Attacks I"]),
        (22, ["Viper Strike", "Escalating Poison", "Deadly Poison I"], ["Pestilent Volley", "Rapid Attacks I"], ["Whirling Blades"]),
        (41, ["Viper Strike", "Escalating Poison", "Deadly Poison I", "Swift Affliction II"], ["Pestilent Volley", "Rapid Attacks I"], ["Whirling Blades"]),
    ]),
    "Sorceress": ("spell", [
        (1, ["Flame Wall", "Fortress I"]),
        (6, ["Fireball", "Fire Attunement"], ["Flame Wall", "Fortress I"]),
        (22, ["Fireball", "Fire Attunement", "Controlled Destruction"], ["Flame Wall", "Fortress I", "Prolonged Duration I"]),
        (41, ["Fireball", "Fire Attunement", "Controlled Destruction", "Elemental Penetration"], ["Flame Wall", "Fortress I", "Prolonged Duration I"], ["Incinerate"]),
    ]),
    "Warrior": ("melee", [
        (1, ["Rolling Slam", "Fist of War I"], ["Boneshatter"]),
        (6, ["Rolling Slam", "Fist of War I", "Brutality I"], ["Boneshatter", "Impact Shockwave"], ["Armour Breaker"]),
        (22, ["Rolling Slam", "Fist of War I", "Stun I"], ["Boneshatter", "Impact Shockwave"], ["Leap Slam"]),
        (41, ["Rolling Slam", "Fist of War II", "Stun I", "Brutality II"], ["Boneshatter", "Impact Shockwave"], ["Leap Slam"], ["Seismic Cry"]),
    ]),
    "Witch": ("spell", [
        (1, ["Contagion", "Magnified Area I"]),
        (6, ["Essence Drain", "Swift Affliction I"], ["Contagion", "Magnified Area I"]),
        (14, ["Essence Drain", "Swift Affliction I", "Intense Agony"], ["Contagion", "Magnified Area I"]),
        (31, ["Essence Drain", "Swift Affliction II", "Intense Agony", "Considered Casting"], ["Contagion", "Magnified Area I"], ["Despair"], ["Dark Effigy"]),
    ]),
}


def campaign_plans(db, sid):
    names = {name for _, stages in ROUTES.values() for _, *groups in stages for g in groups for name in g}
    gems = gem_catalogue(db, sid, names)
    routes = {}
    for hero, (focus, stages) in ROUTES.items():
        if all(g[0] in gems and (gems[g[0]]["level"] or 0) <= level and all(n in gems for n in g)
               for level, *groups in stages for g in groups):
            routes[hero] = {"focus": focus, "stages": [
                {"level": level, "groups": groups} for level, *groups in stages]}
    from .farming import farming
    return {"routes": routes, "gems": gems, "atlas": farming(db, sid)}
