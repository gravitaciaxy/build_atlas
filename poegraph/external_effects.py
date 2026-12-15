"""Independent RePoE tables. ID joins never modify the pinned PoB observations."""
from datetime import datetime
import gzip
import hashlib
import json

from .store import ROOT


REVISION = "70f3cab9de23ffec9f1f514741074f02380405ab"
VERSION = "1.0.0.4"
DIGESTS = {
    "skills": "40d2f14c057fb11c91f3f26e7e99d6cf5b8b0075e867795b6460f7216397dac2",
    "skill_gems": "34b7419b3d46008d2f8b06f08adc1013f6afe946faf75482fba044f1a8720545",
}
MANIFEST = ROOT / "data/external-effects.json"


def archive(table):
    return ROOT / "data" / f"external-effects-{table}.json.gz"


def source(table):
    return f"https://github.com/repoe-fork/poe2/blob/{REVISION}/data/{table}.json"


def verify(table, raw):
    if hashlib.sha256(raw).hexdigest() != DIGESTS[table]:
        raise ValueError(f"Unexpected RePoE {table} digest")


def _load(table, manifest):
    with gzip.open(archive(table), "rb") as f:
        raw = f.read(40 * 1024 * 1024)
    verify(table, raw)
    observation = manifest["tables"][table]
    if (observation["sha256"] != DIGESTS[table]
            or datetime.fromisoformat(observation["observed_utc"]).tzinfo is None):
        raise ValueError("Invalid RePoE observation")
    return json.loads(raw), {"externalVersion": VERSION, "externalRevision": REVISION,
                             "observed_utc": observation["observed_utc"]}


def _stats(graph, key, sets, url):
    def link(stat, params):
        if not stat:
            # E.g. ShockAndAwePlayer contains two anonymous float columns.
            # Their original locations remain available in the effect data.
            return
        target = "stat:" + stat
        if target not in graph.nodes:
            graph.node(target, "stat", stat, source=url)
        graph.edge(key, "EXTERNAL_STAT", target, params, url)

    for number, group in enumerate(sets, 1):
        block = group["static"]
        for index, row in enumerate(block.get("stats", []), 1):
            link(row.get("id"), {"statSet": number, "index": index, "role": "stats",
                                 **{k: row[k] for k in ("value", "type") if k in row}})
        for field in ("quality_stats", "alt_quality_stats"):
            for index, row in enumerate(block.get(field) or [], 1):
                for stat, value in row["stats"].items():
                    link(stat, {"statSet": number, "index": index, "role": field, "value": value})


def _effects(graph, rows, stamp):
    url = source("skills")
    for code, row in rows.items():
        key = "external_effect:" + code
        active = row.get("active_skill", {})
        name = active.get("display_name") or code
        graph.node(key, "external_effect", name, {**stamp, "effectId": code, "data": row}, url)
        if "skill:" + code in graph.nodes:
            graph.edge("skill:" + code, "EFFECT_ID_MATCH", key, source=url)
        _stats(graph, key, row["stat_sets"], url)
        # Keep support expressions intact on the node. Indexed symbols alone
        # are not a test of support compatibility.
        for bucket, fields in ((active, ("types", "minion_types")),
                               (row.get("support_gem", {}), ("allowed_types", "excluded_types",
                                                            "added_types", "added_minion_types"))):
            for field in fields:
                for index, token in enumerate(bucket.get(field) or [], 1):
                    if token in ("AND", "NOT", "OR"):
                        continue
                    target = "skill_type:" + token
                    if target not in graph.nodes:
                        graph.node(target, "skill_type", token, {"externalVersion": VERSION}, url)
                    graph.edge(key, "EXTERNAL_TYPE", target, {"field": field, "index": index}, url)


def _gems(graph, rows, stamp):
    url = source("skill_gems")
    for code, row in rows.items():
        if row["base_item"]["id"] != code:
            raise ValueError(f"RePoE gem identity mismatch {code}")
        key = "external_gem:" + code
        graph.node(key, "external_gem", row["base_item"]["display_name"],
                   {**stamp, "gameId": code, "data": row}, url)
        for index, effect in enumerate(row["grants_skills"], 1):
            target = "external_effect:" + effect
            if target not in graph.nodes:
                raise ValueError(f"Unknown RePoE granted effect {effect}")
            graph.edge(key, "EXTERNAL_GRANTS", target, {"index": index}, url)
        for index, support in enumerate(row.get("recommended_supports") or [], 1):
            if support not in rows:
                raise ValueError(f"Unknown RePoE support recommendation {support}")
            graph.edge(key, "EXTERNAL_RECOMMENDS", "external_gem:" + support, {"index": index}, url)


def join_effects(graph):
    """Match original PoB references only, preserving order and repeated values."""
    for key, node in graph.nodes.items():
        if node.kind not in ("spectre", "minion", "equipment_pair", "gem"):
            continue
        p = json.loads(node.props)
        if node.kind == "equipment_pair":
            for index, code in enumerate(p["gameIds"], 1):
                target = "external_gem:" + code
                if target in graph.nodes:
                    graph.edge(key, "EXACT_GEM_ID", target, {"index": index}, source("skill_gems"))
            continue
        if node.kind == "gem":
            target = "external_gem:" + p["gameId"]
            if target in graph.nodes:
                graph.edge(key, "GEM_ID_MATCH", target, source=source("skill_gems"))
            references = ((value, {"field": field}) for field, value in p.items()
                          if field == "grantedEffectId" or field.startswith("additionalGrantedEffectId"))
        else:
            references = ((value, {"index": i}) for i, value in enumerate(p["skillList"], 1))
        for code, context in references:
            target = "external_effect:" + code
            if target in graph.nodes:
                graph.edge(key, "EXACT_EFFECT_ID", target, context, source("skills"))


def import_external_effects(g):
    manifest = json.loads(MANIFEST.read_text("utf8"))
    if manifest["revision"] != REVISION or manifest["version"] != VERSION:
        raise ValueError("Unexpected RePoE version")
    _effects(g, *_load("skills", manifest))
    _gems(g, *_load("skill_gems", manifest))
    join_effects(g)
