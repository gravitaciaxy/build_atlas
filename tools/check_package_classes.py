"""Exercise the actual bundled PoB runtime and graph without opening a user profile."""
from contextlib import closing
import sys

from poegraph.adaptive import adaptive_plan
from poegraph.calculator import _prepare, calculate
from poegraph.engine import _worker_stream
from poegraph.leveling import passive_route
from poegraph.leveling_examples import examples
from poegraph.store import ROOT, connect, latest
from poegraph.campaign_plans import campaign_plans
from poegraph.drop_sources import drop_sources
from poegraph.mechanic_review import mechanic_review
from poegraph.market import market_report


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
