"""Exercise the actual bundled PoB runtime and graph without opening a user profile."""
from contextlib import closing
import sys
from xml.etree import ElementTree as ET

from poegraph.adaptive import adaptive_plan
from poegraph.build_upgrades import build_upgrades
from poegraph.calculator import _prepare, calculate
from poegraph.engine import _worker_stream
from poegraph.leveling import passive_route
from poegraph.leveling_examples import examples
from poegraph.farming import atlas_paths
from poegraph.gear_plan import gear_plan
from poegraph.planner import plan_build
from poegraph.store import ROOT, connect, latest
from poegraph.campaign_plans import campaign_plans
from poegraph.drop_sources import drop_sources
from poegraph.mechanic_review import mechanic_review
from poegraph.market import market_report


def gear_example():
    """Offline regression case. Neither offer is safe in isolation."""
    root = ET.fromstring((ROOT / "data/example.xml").read_text("utf8"))
    root.find("Build").set("level", "65")
    items = root.find("Items")

    def ring(name, *mods):
        return "\n".join(("Rarity: RARE", name, "Iron Ring", "Item Level: 65",
                          "Implicits: 1", "Adds 1 to 4 Physical Damage to Attacks", *mods))

    def extra(key, slot):
        ET.SubElement(items.find("ItemSet"), "Slot", name=slot, itemId=key)
        return ET.SubElement(items, "Item", id=key)

    old = ("+15% to Fire Resistance", "+15% to Cold Resistance")
    items.find("Item[@id='2']").text = ring("Old Fire", *old)
    extra("5", "Ring 2").text = ring("Old Frost", *old)
    items.find("Item[@id='4']").text = (
        "Rarity: RARE\nStarting Plate\nRusted Cuirass\nItem Level: 65\nImplicits: 0\n"
        "+18 to maximum Life\n+30% to Fire Resistance\n+30% to Cold Resistance\n+35% to Lightning Resistance")
    extra("6", "Boots").text = (
        "Rarity: RARE\nStarting Walk\nIron Greaves\nItem Level: 65\nImplicits: 0\n"
        "+20% to Fire Resistance\n+10% to Cold Resistance\n+30% to Lightning Resistance")
    extra("7", "Helmet").text = (
        "Rarity: RARE\nStarting Helmet\nWrapped Greathelm\nItem Level: 65\nImplicits: 0\n"
        "+20% to Lightning Resistance")
    return dict(build=ET.tostring(root, encoding="unicode"), source="manual", budget=10, items=[
        dict(slot="auto", cost=4, item=ring("Storm Coil", "+35% to Fire Resistance", "+38 to maximum Life")),
        dict(slot="auto", cost=6, item=ring("Frost Eye", "+35% to Cold Resistance", "+41 to maximum Life"))])


def verify_gear_plan(db):
    result = gear_plan(db, gear_example())
    plan = result["plan"]
    if (not result["verified"] or not plan["code"] or not plan["together"]
            or plan["cost"] != 10 or plan["remaining"] != 0
            or {item["slot"] for item in plan["items"]} != {"Ring 1", "Ring 2"}
            or any(plan["after"][e+"Resist"] != 75 for e in ("Fire", "Cold", "Lightning"))):
        raise RuntimeError("The bundled equipment planner did not reproduce the two-item purchase")
    return result


def verify_classes(report):
    with closing(connect(readonly=True)) as db:
        sid = latest(db, "1.0")["sid"]
        classes = {row[0] for row in db.execute(
            "SELECT name FROM nodes WHERE sid=? AND kind='class'", (sid,))}
        samples = examples()
        routes = campaign_plans(db, sid)["routes"]
        if set(routes) != classes or any(len(r["stages"]) != 4 for r in routes.values()):
            raise RuntimeError("Incomplete campaign plans")
        if not drop_sources(db, sid, "unique:Ingenuity")["sources"]:
            raise RuntimeError("Missing item sources")
        if drop_sources(db, sid, "unique:Death Articulated")["wiki"]["source"] != "The Skittermind":
            raise RuntimeError("Missing wiki data")
        if mechanic_review(db, sid, key="inherited", limit=1)["matched"] < 6:
            raise RuntimeError("Missing imported mechanic rules")
        prices = market_report(db, sid, {})
        if len(prices["catalogue"]) < 4 or len(prices["groups"]) != 24:
            raise RuntimeError("Missing market snapshots")
        if not classes or classes != set(samples):
            raise RuntimeError("Demo coverage differs from the bundled classes")
        # Preserve the original Act 2 example used by item and optimizer checks.
        samples["Duelist"] = (ROOT / "data/example.xml").read_text("utf8")
        if not {"essence", "shrines", "stones", "delirium", "breach"} <= atlas_paths(db, sid).keys():
            raise RuntimeError("Missing Atlas advice")
        for hero, xml in samples.items():
            base = calculate(xml)["before"]
            if base["className"] != hero or base["disabled"] or not base["stats"]["Life"]:
                raise RuntimeError(f"{hero} could not be calculated in the bundled engine")
            proof = base["crosscheck"]
            if proof["failed"] or len(proof["checks"]) < 45:
                raise RuntimeError(f"{hero} failed the bundled formula checks")
            plan = adaptive_plan(db, sid, _prepare(xml), base)
            if not plan.get("supports") or len(plan["ranks"]) < 2:
                raise RuntimeError(f"{hero} is missing the support or leveling plan")
            route = passive_route(db, {"build": xml, "focus": plan["focus"]})
            if not route["path"] or not route["map"]["nodes"]:
                raise RuntimeError(f"{hero} has no passive route")
            if hero == "Duelist":
                items = build_upgrades(db, {"build": xml})
                slots = {u["slot"] for u in items["upgrades"]}
                if not {"Weapon 1", "Ring 1", "Ring 2", "Amulet"} <= slots or not items["upgrades"][0]["major"]:
                    raise RuntimeError("No verified gear targets in the packaged engine")
                forecast = plan_build(db, dict(build=xml, focus=plan["focus"], stats=base["stats"],
                    weapons=list(base["weaponTypes"].values()), forecast=True))
                winner = forecast["winner"]
                if not winner or winner["points"] != 15 or len(winner["map"]["nodes"]) < 16:
                    raise RuntimeError("No 15-point forecast in the packaged engine")
                report(f"ADVISOR_OK / {items['evaluated']} gear trials / {winner['points']} future points")
                kit = verify_gear_plan(db)
                report(f"GEAR_PLAN_OK / {kit['evaluated']} trials / 4 + 6 ex / 75 75 75")
            report(f"{hero} / {plan['primary']} / {plan['supports'][0]} / {route['goal']}")


def main():
    output = _worker_stream(sys.stdout, "wb")

    def report(message):
        output.write((message + "\n").encode("utf-8"))
        output.flush()

    try:
        verify_classes(report)
    except Exception as exc:
        report(str(exc))
        return 1
    report("ALL_CLASSES_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
