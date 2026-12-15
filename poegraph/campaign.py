"""Campaign facts and guide suggestions have separate sources and predicates."""
import json
from .store import ROOT
from .tree import node_keys


def import_campaign(g):
    entries = json.loads((ROOT / "data/campaign.json").read_text(encoding="utf8"))
    for order, row in enumerate(entries):
        row["order"] = order
        act = f"act:{row['act']}"
        area = act + ":" + row["area"]
        oid = "objective:" + row["id"]
        reward = "reward:" + row["id"]
        src = row["sources"][0]
        g.node(act, "act", f"Act {row['act']}", source="data/campaign.json")
        g.node(area, "area", row["area"], source="data/campaign.json")
        g.node(oid, row["kind"], row["objective"], row, src)
        g.node(reward, "reward", row["reward"],
               {k: v for k, v in row.items() if k.endswith("_points")}, src)
        g.edge(act, "CONTAINS_AREA", area, source="data/campaign.json")
        g.edge(area, "HAS_OBJECTIVE", oid, source=src)
        g.edge(oid, "REWARDS", reward, {"condition": row["condition"]}, src)
        for attr in ("passive_points", "ascendancy_points"):
            if row[attr]:
                target = "budget:" + attr
                g.node(target, "budget", attr.replace("_", " ").title(), source="data/campaign.json")
                g.edge(reward, "ADDS_POINTS", target, {"amount": row[attr]}, src)


def import_guide(g):
    plan = json.loads((ROOT / "data/knight.json").read_text(encoding="utf8"))
    src = plan["source"]
    key = "guide:madarapoe:act2"
    g.node(key, "guide", plan["name"], {**plan, "status": "author_advice"}, src)
    g.edge(key, "TARGETS", "ascendancy:Knight", source=src)
    g.edge(key, "COVERS", "act:2", source=src)
    gems = node_keys(g, "gem")
    for active, *supports in plan["groups"]:
        gem, = gems[active]
        g.edge(key, "SUGGESTS", gem, source=src)
        for support in supports:
            candidate, = gems[support]
            g.edge(gem, "SUGGESTED_SUPPORT", candidate, {"guide": key}, src)

    # Model actual conditions independently from the author's rotation.
    for name in ("Ready Stance", "Blood Ground"):
        url = "https://poe2db.tw/us/" + name.replace(" ", "_")
        g.node("mechanic:" + name, "mechanic", name, source=url)
    g.edge("skill:ChannelledBloodiedBladePlayer", "CAN_ENTER", "mechanic:Ready Stance",
           {"condition": "Удержание без расхода Frenzy Charge или Parried."},
           "https://poe2db.tw/us/Bloodied_Blade")
    g.edge("mechanic:Ready Stance", "MODIFIES", "skill:ChargedSlashPlayer",
           {"effect": "Вращение с цепными снарядами."}, "https://poe2db.tw/us/Charged_Slash")
    g.edge("skill:CulturalBannerVaalPlayer", "CREATES", "mechanic:Blood Ground",
           {"condition": "При установленном баннере."}, "https://poe2db.tw/us/Vaal_Standard")
    g.edge("mechanic:Blood Ground", "MODIFIES", "skill:CyclonePlayer",
           {"condition": "Cyclone проходит по Blood Ground."}, "https://poe2db.tw/us/Cyclone")


def budget(level, rewards, claimed):
    """Count received rewards only. Specialisation is a subset, never a second grant."""
    if type(level) is not int or not 1 <= level <= 100:
        raise ValueError("Level must be 1..100")
    indexed = {r["id"]: r for r in rewards}
    claimed = set(claimed)
    if not claimed.issubset(indexed):
        raise ValueError("Unknown campaign reward")
    totals = {key: sum(indexed[k][key] for k in claimed) for key in
              ("passive_points", "weapon_set_points", "ascendancy_points")}
    totals.update(level_points=level-1, total=level-1+totals["passive_points"])
    return totals
