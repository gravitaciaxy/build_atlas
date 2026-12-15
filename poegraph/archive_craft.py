"""Import equipment crafting and skill costs from one early PoB 2 checkout."""
from collections import defaultdict
from pathlib import Path
import re

from .catalog import _skills
from .craft import _essences
from .items import _load
from .luautil import plain


_COMMENT = re.compile(r'^\s*\["([^"]+)"\]\s*=\s*\{\s*\},\s*--\s*(.+?)\s*$')


def _map_mods(g, path, lua):
    """Keep the PoB configuration table separate from the live waystone catalogue."""
    data = plain(_load(lua, path))
    # Some entries have just a name and a comment. A comment describes the
    # source file and must never be treated as an implemented effect.
    comments = {}
    for line in path.read_text("utf-8-sig").splitlines():
        if match := _COMMENT.match(line):
            comments[match[1]] = match[2]
    choices = defaultdict(list)
    for section in ("Prefix", "Suffix"):
        for index, choice in enumerate(data[section], 1):
            if choice["val"] != "NONE":
                choices[choice["val"]].append({"section": section, "index": index, "label": choice["label"]})
    for name, row in sorted(data["AffixData"].items()):
        # Never invoke the callback or infer a modifier from its presence.
        if row.pop("apply", None) is not None:
            row["hasApply"] = True
        if name in comments:
            row["sourceComment"] = comments[name]
        if name in choices:
            row["choices"] = choices[name]
        g.node("map_mod:" + name, "map_mod", name, row, "Data/ModMap.lua")


def import_archive_craft(g, data: Path, lua):
    """Call after this release's skills and items. 0.1 and 0.2 have no Essence.lua."""
    essence = data / "Essence.lua"
    if essence.is_file():
        _essences(g, plain(_load(lua, essence)))
    _skills(g, plain(_load(lua, data / "Costs.lua")))
    _map_mods(g, data / "ModMap.lua", lua)
