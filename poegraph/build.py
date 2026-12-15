"""Reproducible, offline after the first checkout. Only pinned PoB is evaluated."""
from contextlib import closing
from dataclasses import dataclass
import argparse
import hashlib
import json
import subprocess

from .campaign import import_campaign, import_guide
from .atlas import import_atlas
from .archive_items import import_archive_items
from .archive_craft import import_archive_craft
from .archive_world import import_archive_world
from .archive_world_01 import import_archive_world_01
from .mechanics import import_mechanics
from .catalog import import_catalog
from .craft import import_craft
from .evidence import import_evidence
from .skillstats import import_skillstats
from .world import import_world
from .routegraph import import_routes
from .reconcile import import_cards
from .unique_evidence import import_unique_evidence
from .game_items import import_game_items
from .external_effects import import_external_effects
from .world_data import import_world_data
from .items import import_items
from .luautil import runtime
from .skills import import_skills
from .store import ROOT, REPO, DB, Graph, connect, changes, latest
from .tree import import_tree, link_domains


@dataclass(frozen=True)
class Release:
    game: str
    pob: str
    revision: str
    folder: str

    @property
    def tree(self):
        return self.game.replace(".", "_")

    @property
    def checkout(self):
        return ROOT / ".cache" / self.folder


PREVIOUS = Release("0.5", "v0.24.0", "473b801a0c64ab8d735f92077334e49134c4c8c5", "pob-0.24")
INTERIM = Release("1.0", "v0.25.0", "9a094f80853e72e5ca4a71530363dd5ea478dcb0", "pob-0.25")
CURRENT = Release("1.0", "v0.26.0", "3d6df1a6600976d50131baa5698e606f31e51db5", "pob")
ARCHIVE = ("0.1", "0.2", "0.3", "0.4")
EARLY = (
    Release("0.1", "v0.5.0", "01a710d3e7486ab6b417dce64940325bc4d9bf9f", "pob-0.05"),
    Release("0.2", "v0.9.0", "dda5da2aed72a1b68382e26f19958379ef642ae7", "pob-0.09"),
    Release("0.3", "v0.12.2", "e73e9976b35262fe41473a653e6d3498ac09b276", "pob-0.12"),
    Release("0.4", "v0.15.0", "3e1b71c92dc5f7c295031700746a418558117b06", "pob-0.15-archive"),
)


def historical_tree(patch):
    """Read only one pinned Lua blob per early tree, without fetching artwork."""
    if patch not in ARCHIVE:
        raise ValueError("Unknown historical tree")
    tree = patch.replace(".", "_")
    cache = ROOT / ".cache" / f"tree-{tree}.lua"
    git = ["git", "-C", str(CURRENT.checkout)]
    ref = CURRENT.revision + f":src/TreeData/{tree}/tree.lua"
    oid = subprocess.check_output([*git, "rev-parse", ref], text=True).strip()
    raw = cache.read_bytes() if cache.exists() else subprocess.check_output([*git, "show", ref])
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != oid:
        raise ValueError(f"{cache}: unexpected Git blob, expected {oid}")
    if not cache.exists():
        cache.write_bytes(raw)
    graph = Graph()
    import_tree(graph, CURRENT.checkout / "src", tree, runtime(), tree_text=raw.decode("utf-8-sig"))
    return graph


def prepare(release):
    dest = release.checkout
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        subprocess.run(["git", "clone", "--filter=blob:none", "--depth=1", "--sparse",
                        "--single-branch", "--branch", release.pob, REPO + ".git", str(dest)], check=True)
    def git(*args):
        return subprocess.check_output(["git", "-C", str(dest), *args], text=True).strip()
    if git("rev-parse", "HEAD") != release.revision or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"{dest}: expected an unmodified checkout of {release.revision}")
    paths = ["src/Data", "src/Modules", f"src/TreeData/{release.tree}"]
    if release == CURRENT:
        paths += ["src/Classes", "runtime/lua"]
    if any(not (dest / p).is_dir() for p in paths):
        git("sparse-checkout", "add", *paths)
    return dest / "src"


def assemble(release):
    src = prepare(release)
    g = Graph()
    if release in EARLY:
        # Never backfill from later tree re-exports. The missing 0.1 areas
        # are taken from dated exports that predate this PoB revision.
        data = src / "Data"
        import_tree(g, src, release.tree, runtime())
        import_skills(g, data, runtime(), archive=True)
        import_archive_items(g, data, runtime())
        link_domains(g)
        import_archive_world(g, data, runtime())
        if release.game == "0.1":
            import_archive_world_01(g)
        import_skillstats(g, data, runtime())
        import_archive_craft(g, data, runtime())
        import_mechanics(g)
        return g
    # Keep the existing, explicitly derived reference series. No calculator
    # or Windows worker runs while importing game data.
    stats = None
    cached = ROOT / "data" / f"baselines-{release.game}.json"
    if cached.is_file():
        archive = json.loads(cached.read_text("utf8"))
        if archive["revision"] == release.revision:
            stats = archive["levels"]
    trees = json.loads((ROOT / "data" / f"atlas-{release.game}.json").read_text("utf8"))
    if trees["patch"] != release.game:
        raise ValueError("Wrong PoE2DB tree version")
    import_tree(g, src, release.tree, runtime(), stats,
                identity=trees["passive"]["nodes"] if release == INTERIM else None)
    import_skills(g, src / "Data", runtime())
    import_items(g, src / "Data", runtime())
    link_domains(g)
    if release == CURRENT:
        import_campaign(g)
        import_guide(g)
    import_craft(g, src / "Data", runtime())
    import_world(g, src / "Data", runtime())
    import_skillstats(g, src / "Data", runtime())
    import_evidence(g, src / "Data", runtime())
    import_catalog(g, src / "Data", runtime())
    import_atlas(g, trees, current=release == CURRENT, interim=release == INTERIM)
    if release == CURRENT:
        import_routes(g)
        import_cards(g)
        import_unique_evidence(g)
        import_external_effects(g)
        import_game_items(g)
        import_world_data(g)
    return g


def ready():
    """Detect an incomplete first run or an older two-snapshot installation."""
    if not DB.exists():
        return False
    with closing(connect()) as db:
        for patch in ARCHIVE:
            if not db.execute("SELECT 1 FROM snapshots WHERE patch=? AND revision=?",
                              (patch,CURRENT.revision)).fetchone():
                return False
        for rel in (*EARLY,PREVIOUS,INTERIM,CURRENT):
            row = db.execute("SELECT sid FROM snapshots s JOIN activations a USING(sid) "
                             "WHERE patch=? AND revision=? ORDER BY event DESC LIMIT 1",
                             (rel.game,rel.revision)).fetchone()
            if not row:
                return False
            required = ["atlas_passive","monster_level","tree_card","mechanic_rule"]
            if rel in EARLY:
                required = ["class","passive","skill","gem","base","mod","unique","monster_level","mechanic_rule",
                            "map_mod","cost"]
            if rel == CURRENT:
                required.extend(["game_mod","external_effect","world_record","guide","db_card"])
            if rel.game == "0.1":
                required.extend(["world_record", "world_area", "monster_pack"])
            for kind in required:
                if not db.execute("SELECT 1 FROM nodes WHERE sid=? AND kind=? LIMIT 1", (row[0],kind)).fetchone():
                    return False
            if rel in (PREVIOUS, CURRENT) and latest(db, rel.game)["sid"] != row[0]:
                return False
    return True


def build(history=False):
    with closing(connect()) as db:
        ids = []
        if history:
            prepare(CURRENT)
            for release in EARLY:
                g = assemble(release)
                sid = g.save(db, release.game, release.pob, release.revision)
                print(f"#{sid} PoE {release.game} / {release.pob}: {len(g.nodes)} nodes, {len(g.edges)} edges")
                del g
            for patch in ARCHIVE:
                g = historical_tree(patch)
                sid = g.save(db, patch, CURRENT.pob, CURRENT.revision)
                print(f"#{sid} PoE {patch} (tree only): {len(g.nodes)} nodes, {len(g.edges)} edges")
                del g
        for release in ([PREVIOUS, INTERIM, CURRENT] if history else [CURRENT]):
            g = assemble(release)
            sid = g.save(db, release.game, release.pob, release.revision, activate=release != INTERIM)
            print(f"#{sid} PoE {release.game} / {release.pob}: {len(g.nodes)} nodes, {len(g.edges)} edges")
            ids.append(sid)
            del g
        if history:
            print("PoB export changes:", changes(db, ids[0], ids[-1]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Import seven PoB revisions and four tree re-exports")
    parser.add_argument("--ensure", action="store_true", help="Upgrade incomplete and older installations once")
    args = parser.parse_args()
    if not args.ensure or not ready():
        build(args.history or args.ensure)
