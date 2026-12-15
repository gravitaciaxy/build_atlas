"""Cross-reference public card facts only when identity and context agree."""
from collections import defaultdict
import json
import re
from urllib.parse import urlsplit

from .store import ROOT


def canon(text):
    return "".join(text.translate(str.maketrans("–—−", "---")).split())


def import_cards(g, rows=None):
    if rows is None:
        rows = json.loads((ROOT / "data/poe2db-bases.json").read_text(encoding="utf-8"))
    by_id, lines, templates, targets = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    gems, display = defaultdict(list), defaultdict(list)
    for key,n in g.nodes.items():
        if n.kind == "base":
            code = json.loads(n.props).get("baseTypeId")
            if code:
                by_id[code].append(key)
        if n.kind == "gem":
            gems[n.name].append(key)
    for (src,rel,dst,_props) in g.edges:
        if rel == "HAS_STAT_LINE" and g.nodes[src].kind == "base":
            lines[src].append(dst)
        elif rel == "MATCHES_TEMPLATE":
            templates[src].append(dst)
        elif rel == "DESCRIBES_STAT":
            targets[src].append(dst)
        elif rel == "DISPLAY_GEM":
            display[src].append(dst)
    for row in rows:
        code = row["baseTypeId"]
        source = row["source"]
        url = urlsplit(source)
        if url.scheme != "https" or url.netloc != "poe2db.tw" or not url.path.startswith("/us/"):
            raise ValueError("Invalid card origin")
        ref = "poe2db:"+code
        bases = by_id.get(code, [])
        base = bases[0] if len(bases)==1 and g.nodes[bases[0]].name == row["name"] else None
        g.node(ref,"db_card",row["name"],{**row, "matchedBase":base},source)
        if not base:
            continue
        g.edge(base,"VERIFIED_BASE_ID",ref,{"baseTypeId":code},source)
        for line in json.loads(g.nodes[base].props).get("implicit","").splitlines():
            match = re.fullmatch(r"(?:\{variant:\d+\})?Grants Skill: (?:Level \(\d+-\d+\) )?(.+)",line)
            if not match or match[1] not in row.get("skills",[]):
                continue
            # A matching skill label is not an independent proof of a gem ID.
            ids = [k for k in display[base] if g.nodes[k].name == match[1]] or gems[match[1]]
            if len(ids) == 1:
                g.edge(base, "SKILL_LABEL_MATCH", ids[0],
                       {"card":ref,"implicit":line,"by":"display" if ids[0] in display[base] else "name"},source)
        for i, mod in enumerate(row["mods"],1):
            matches = set(k for k in lines[base] if canon(g.nodes[k].name)==canon(mod["text"]))
            candidates = {stat for line in matches for desc in templates[line] for stat in targets[desc]}
            for j, entry in enumerate(mod["stats"],1):
                # The public site prints underscores as spaces. Never guess by
                # family or by the text of the header alone.
                exact = [k for k in candidates if g.nodes[k].name.replace("_"," ") == entry["name"]]
                if len(matches) != 1 or len(exact) != 1:
                    continue
                stat = exact[0]
                local = g.nodes[stat].name.startswith("local_")
                if entry["scope"] == "Global" and local:
                    continue
                if entry["scope"] == "Local" and not local:
                    continue
                facts = {"family":mod["family"],"scope":entry["scope"],"value":entry["value"],
                         "lineId":next(iter(matches)),"card":ref,"observed_utc":row["observed_utc"],
                         "mod":i,"stat":j}
                # Keep the conclusion on this base. Other items can share the
                # identical line and still have a different scope.
                g.edge(base,"VERIFIED_IMPLICIT_STAT",stat,facts,source)
