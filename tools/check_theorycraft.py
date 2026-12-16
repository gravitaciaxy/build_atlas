"""Reproduce the offline build audit on Windows. Optional positional files are PoB2 XML or codes."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from poegraph.adaptive import _gem, adaptive_plan
from poegraph.build import CURRENT
from poegraph.calculator import _prepare
from poegraph.campaign_plans import ROUTES
from poegraph.leveling_examples import examples
from poegraph.optimizer import _alternative
from poegraph.store import ROOT, connect, latest
from poegraph.theorycraft import compare_supports, gem_node, probes


def campaign_case(db, sid, template, group):
    """Test each link in isolation at a fixed level, with the original class weapon."""
    root = ET.fromstring(template)
    root.find("Build").set("level", "41")
    root.find("Config/ConfigSet/Input[@name='enemyLevel']").set("number", "41")
    skill = root.find("Skills/SkillSet/Skill")
    skill[:] = []
    for i, name in enumerate(group):
        gem = _gem(db, sid, {"nameSpec": name})[1]
        skill.append(gem_node(gem, level=1 if i else gem["Tier"]))
    return ET.tostring(root, encoding="unicode"), [n.get("skillId") for n in skill[1:]]


def summary(row):
    audit = row["crosscheck"]
    fields = ("className", "ascendancy", "level", "skill", "mainGroup", "enemy", "enemyLevel", "disabled")
    stats = ("TotalDPS", "CombinedDPS", "TotalEHP", "Life", "ManaCostPerSecond")
    return {**{k: row.get(k) for k in fields}, "stats": {k: row["stats"].get(k) for k in stats},
            "checks": len(audit["checks"]), "failed": audit["failed"], "skipped": audit["skipped"],
            "unverified": audit["unverified"], "warnings": len(row["warnings"]),
            "shortfall": {k: missing for k in ("Str", "Dex", "Int")
                          if (missing := row["stats"].get("Req" + k, 0) - row["stats"].get(k, 0)) > 0}}


def campaign(db, sid, hero, template):
    cases = [(level, group, *campaign_case(db, sid, template, group))
             for level, *groups in ROUTES[hero][1] for group in groups]
    rows = probes([c[2] for c in cases])
    results = []
    for (level, group, _, expected), row in zip(cases, rows, strict=True):
        missing = Counter(expected) - Counter(row["applied"])
        results.append(dict(stage=level, link=group, missing=sorted(missing.elements()), **summary(row)))
    return results


def run(db, files, include_examples):
    stamp = latest(db, CURRENT.game)
    if stamp["revision"] != CURRENT.revision:
        raise ValueError("The active graph and PoB version differ")
    sid = stamp["sid"]
    report = dict(pob=CURRENT.revision, graph=stamp["digest"], supports={}, campaign=[], imports=[], failures=[])
    if include_examples:
        for hero, xml in examples().items():
            print(hero, flush=True)
            plan = adaptive_plan(db, sid, _prepare(xml), dict(mainGroup=1, className=hero, weaponSet=1))
            result = compare_supports(db, sid, dict(build=xml, group=1, supports=plan["supports"]))
            report["supports"][hero] = result
            for trial in result["rows"]:
                for case in trial["scenarios"]:
                    if case.get("failed") or not case["applied"]:
                        report["failures"].append([hero, trial["support"], case.get("failed")])
            for c in campaign(db, sid, hero, xml):
                report["campaign"].append(c)
                if (c["skill"] != c["link"][0] or c["className"] != hero or c["level"] != 41
                        or c["disabled"] or c["failed"] or c["missing"] or not c["checks"]):
                    report["failures"].append([hero, c["stage"], c["link"], c["failed"], c["missing"]])
    for path in files:
        code = path.read_text("utf-8-sig").strip()
        key = hashlib.sha256(code.encode()).hexdigest()
        print("PoB", key[:12], flush=True)
        try:
            xml = _prepare(code)
            cases = [xml, _alternative(xml, "None"), _alternative(xml, "Boss")]
            rows = [summary(r) for r in probes([x.decode("utf8") for x in cases])]
        except (ValueError, RuntimeError) as exc:
            report["failures"].append([key, type(exc).__name__])
            continue
        report["imports"].append(dict(sha256=key, scenarios=rows))
        if (any(r["failed"] or not r["checks"] or r["disabled"] for r in rows)
                or [r["enemy"] for r in rows[1:]] != ["None", "Boss"]
                or len({(r["className"], r["level"], r["skill"], r["mainGroup"]) for r in rows}) != 1):
            report["failures"].append([key, "import or arithmetic"])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--imports-only", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "var/theorycraft.json")
    args = parser.parse_args()
    if args.imports_only and not args.files:
        parser.error("--imports-only requires at least one PoB export")
    with closing(connect(readonly=True)) as db:
        report = run(db, args.files, not args.imports_only)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", "utf8")
    print("Classes, campaign links, imports, failures:",
          *(len(report[k]) for k in ("supports", "campaign", "imports", "failures")))
    if report["failures"]:
        raise SystemExit("See failures in " + str(args.out))


if __name__ == "__main__":
    main()
