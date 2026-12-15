"""Offline integrity, provenance and regression checks for all pinned snapshots."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json

from .audit import audit
from . import __version__
from .campaign_plans import campaign_plans
from .mechanic_review import mechanic_review
from .build import ARCHIVE, CURRENT, EARLY, INTERIM, PREVIOUS
from .history import releases, history
from .market import market_report
from .store import ROOT, connect, latest, encode


def source_digest():
    """Tie a full test run to the actual packaged code and input files."""
    out = hashlib.sha256()
    for folder in ("poegraph", "tools", "web", "locales", "desktop", "tests", "data"):
        for path in sorted((ROOT / folder).rglob("*")):
            if (not path.is_file() or "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")
                    or path.is_symlink()):
                continue
            data = path.read_bytes()
            if path.suffix in (".py", ".cs", ".txt", ".json", ".lua", ".js", ".cjs", ".html", ".css"):
                data = data.replace(b"\r\n", b"\n")
            out.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return out.hexdigest()


def digest(db, stamp):
    """Recompute the original Graph.save hash directly from ordered SQLite rows."""
    sid = stamp["sid"]
    checksum = hashlib.sha256(encode([stamp["patch"], stamp["pob"], stamp["revision"]]).encode())
    for key, kind, name, props, source in db.execute(
            "SELECT id,kind,name,props,source FROM nodes WHERE sid=? ORDER BY id", (sid,)):
        checksum.update(encode([key, [kind, name, props, source]]).encode())
    for src, rel, dst, props, source in db.execute(
            "SELECT src,rel,dst,props,source FROM edges WHERE sid=? ORDER BY src,rel,dst,props", (sid,)):
        checksum.update(encode([[src, rel, dst, props], source]).encode())
    return checksum.hexdigest()


def verify(db):
    failures = []
    def check(ok, issue):
        if not ok:
            failures.append(issue)
    check([row[0] for row in db.execute("PRAGMA quick_check")] == ["ok"], "SQLite quick_check")
    check(db.execute("PRAGMA foreign_key_check").fetchone() is None, "foreign keys")
    pinned = [(patch, CURRENT.revision) for patch in ARCHIVE]
    pinned += [(rel.game,rel.revision) for rel in (*EARLY,PREVIOUS,INTERIM,CURRENT)]
    versions = releases(db)
    known = {(s["patch"],s["revision"]):s for s in versions}
    reports = []
    for patch, rev in pinned:
        stamp = known.get((patch,rev))
        if not stamp:
            failures.append("No snapshot for " + patch + " " + rev)
            continue
        sid = stamp["sid"]
        check(digest(db,stamp)==stamp["digest"], f"#{sid} SHA-256")
        counts = dict(db.execute("SELECT kind,COUNT(*) FROM nodes WHERE sid=? GROUP BY kind", (sid,)))
        edges = db.execute("SELECT COUNT(*) FROM edges WHERE sid=?", (sid,)).fetchone()[0]
        if patch in ARCHIVE and rev == CURRENT.revision:
            check(not set(counts)-{"class","ascendancy","passive","option"}, f"#{sid} mixed sources")
        elif patch in ARCHIVE:
            i = ARCHIVE.index(patch)
            for kind, expected in {
                    "base": (915,1094,1140,1186), "mod": (5723,6486,7023,7561),
                    "unique": (263,370,387,388), "gem": (427,590,820,900),
                    "map_mod": (74,74,74,74), "cost": (14,15,15,16), "essence": (0,0,81,81),
                    "skill": (850,809,1125,1248), "mechanic_rule": (967,1147,1396,1482),
                    "monster_level": (100,100,100,100), "spectre": (0,367,470,469),
                    "world_area": (354,306,350,358), "boss_name": (74,85,142,146)}.items():
                check(counts.get(kind, 0) == expected[i], f"#{sid} archive {kind}")
            if i == 0:
                check(counts["world_record"] == 354 and counts["monster_pack"] == 500,
                      f"#{sid} archived world data")
        if rev != CURRENT.revision:
            check(not set(counts)&{"guide","db_card","atlas_map"}, f"#{sid} mixed observations")
        report = audit(db,sid,all_gaps=True)
        if rev in (PREVIOUS.revision, INTERIM.revision):
            proof = report["reconciliation"]
            expected = 72 if rev == PREVIOUS.revision else 8
            check(proof["resolved"] == proof["total"] == expected and not proof["uncertain"]
                  and not proof["unreviewed"], f"#{sid} historical source conflicts")
        checks = {r["code"]:r for r in report["checks"]}
        for r in checks.values():
            check(r["gaps"] == len(r["examples"]) == r["externalConfirmed"] + r["unresolved"],
                  f"#{sid} missing evidence for {r['code']}")
            # The interactive audit exports all IDs. Keep this proof compact.
            r["examples"] = r["examples"][:4]
        if patch not in ARCHIVE:
            for code in ("weights","base_mods","trade","query"):
                check(code in checks and checks[code]["gaps"]==0, f"#{sid} {code}")
            check(counts.get("atlas_passive")=={"1.0":281,"0.5":575}[patch], f"#{sid} Atlas")
        if patch==CURRENT.game and rev==CURRENT.revision:
            for kind,total in (("external_effect",9963),("external_gem",1492),("game_mod",18697),
                               ("game_base",5921),("game_level",100),("world_record",544)):
                check(counts.get(kind)==total, f"#{sid} {kind}")
            for code in ("spectre","minion","gem","pair","mod","base","rune",
                         "craft","verisium","levels","world"):
                check(checks.get("ext_"+code,{}).get("gaps")==0, f"#{sid} RePoE {code}")
            for field,code in (("level","ext_mod_level"),("name","ext_base_name")):
                num = sum(r["count"] for r in report["repoeDifferences"] if r["field"]==field)
                check(num==checks.get(code,{}).get("gaps"), f"#{sid} missing differences for {code}")
            resolved = report["reconciliation"]
            n = len(report["discrepancies"]) + sum(r["count"] for r in report["repoeDifferences"])
            check(n == resolved["total"] == len(resolved["records"]), f"#{sid} incomplete conflict report")
            check(resolved["unreviewed"] == 0 and resolved["uncertain"] == 0 and
                  resolved["resolved"] == 313, f"#{sid} unreviewed source changes")
            for code in ("spectre","minion","gem","equipment","craft","verisium","implicit"):
                check(checks[code]["unresolved"] == 0, f"#{sid} external identity {code}")
            for code, total, linked in (("gem",1243,1235),("unique",443,442),("poe2db",667,667),
                                        ("treeId",5422,5422),("spectre",609,169)):
                row=checks.get(code,{})
                check(row.get("total")==total and row.get("linked",-1)>=linked, f"#{sid} {code}")
            check(sid==latest(db)["sid"], "Unexpected active snapshot")
            check(bool(history(db,sid,"skill:ArcPlayer")["observations"][-1]["fields"]),
                  "Missing Arc history")
            market = market_report(db,sid,{})
            check(bool(market["before"]) and len(market["catalogue"])>=4,"Market archive")
            book = campaign_plans(db, sid)["routes"]
            check(len(book) == counts["class"] == 10 and all(len(r["stages"]) == 4 for r in book.values()),
                  "Missing class campaign steps")
            review = mechanic_review(db, sid, limit=1)
            check(review["missingEvidence"]["values"] == review["counts"]["missing"] == 9764,
                  "Missing mechanic inputs")
            check(review["evidence"]["corroborated"] >= 10099 and review["evidence"]["inherited"] >= 6,
                  "Missing mechanic source checks")
        reports.append({**stamp,"counts":counts,"nodes":sum(counts.values()),"edges":edges,
                        "checks":report["checks"],"discrepancies":report["discrepancies"],
                        "repoeDifferences":report["repoeDifferences"],
                        "reconciliation":report["reconciliation"],
                        "missingGemEffects":report["missingGemEffects"],
                        "missingSpectreSkills":report["missingSpectreSkills"]})
    return {"version":__version__, "verified_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "failures":failures, "observations":reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report",action="store_true",help="Save var/verification.json")
    parser.add_argument("--full",action="store_true",help="Run tests and all single-support / level comparisons")
    args = parser.parse_args()
    extra = {}
    if args.full:
        before = source_digest()
        import unittest
        import traceback
        from tests.test_mechanics import exhaustive_checks
        suite = unittest.defaultTestLoader.discover(str(ROOT/"tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        extra["tests"] = {"run":result.testsRun, "failures":len(result.failures), "errors":len(result.errors),
                          "skipped":len(result.skipped), "successful":result.wasSuccessful()}
        try:
            extra["lua"] = exhaustive_checks()
        except Exception:
            traceback.print_exc()
            extra["lua"] = None
    print("Checking SQLite, SHA-256 and source coverage...",flush=True)
    with closing(connect(readonly=True)) as db:
        db.execute("PRAGMA mmap_size=2147418112")
        db.execute("PRAGMA cache_size=-65536")
        db.execute("BEGIN")
        report = verify(db)
    if args.full:
        report.update(extra)
        report["source_sha256"] = before
        if before != source_digest():
            report["failures"].append("Source files changed during verification")
        if not (result.wasSuccessful() and result.testsRun and not result.skipped):
            report["failures"].append("Test suite failed, empty or skipped")
        if not extra["lua"]:
            report["failures"].append("Lua comparison failed")
    for row in report["observations"]:
        print(f"#{row['sid']} {row['patch']} / {row['pob']}    {row['nodes']} nodes, "
              f"{row['edges']} edges, {len(row['discrepancies'])} PoE2DB differences, "
              f"{sum(x['count'] for x in row['repoeDifferences'])} RePoE differences")
    if args.report:
        filename=ROOT/"var/verification.json"
        tmp=filename.with_suffix(".tmp")
        tmp.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n","utf8")
        tmp.replace(filename)
    if report["failures"]:
        raise SystemExit(", ".join(report["failures"]))
    print("Integrity and regression checks passed. See the audit for coverage gaps.")


if __name__=="__main__":
    main()
