"""StatDescriber lookups for the pinned skill graph. No Lua evaluation at request time."""
from collections import defaultdict
import json
import math
import re


_BLOCK = re.compile(r'^\t\[(\d+)\]=\{')
_LOOKUP = re.compile(r'^\t\["([^"]+)"\]=(\d+),?$')
_PLACEHOLDER = re.compile(r"\{(\d?)(?::([+-]?)d)?\}")
_DIVISORS = {"divide_by_ten": 10, "divide_by_one_hundred": 100, "divide_by_one_thousand": 1000,
             "divide_by_ten_thousand": 10000, "milliseconds_to_seconds": 1000, "per_minute_to_per_second": 60}


def _special(value, fmt, op):
    """Only implement transforms emitted by this snapshot. No guessing new formatters."""
    if op in ("canonical_stat", "canonical_line", "reminderstring"):
        return value, fmt
    if op == "negate":
        return -value, fmt
    if op == "multiply_by_one_hundred":
        return value * 100, fmt
    if op == "multiplicative_damage_modifier":
        return value + 100, fmt
    if op == "plus_two_hundred":
        return value + 200, fmt
    if op == "per_minute_to_per_second":
        return math.floor(value / 60 * 10 + 0.0001) / 10, "g"
    stem, precision = op, None
    if m := re.fullmatch(r"(.+)_([012])dp(?:_if_required)?", op):
        stem, precision = m[1], int(m[2])
    if stem not in _DIVISORS:
        raise ValueError(op)
    value /= _DIVISORS[stem]
    if precision is not None:
        factor = 10 ** precision
        value = math.floor(value * factor + 0.5) / factor
    return value, "g" if precision != 0 or stem == "divide_by_one_hundred" else fmt


def _matches(rule, values):
    limits = rule.get("limit", [])
    if len(limits) > len(values):
        return False
    for (low, high), v in zip(limits, values):
        if low == "!":
            if v == high:
                return False
        elif (high != "#" and v > high) or (low != "#" and v < low):
            return False
    return True


def render(rules, values, *, quality=False):
    """Render a single descriptor at one point following Modules/StatDescriber.lua."""
    if None in values:
        return
    selected = next((r for r in rules if (quality or not r.get("gem_quality")) and _matches(r, values)), None)
    if not selected or not selected.get("text"):
        return
    numbers, formats = list(values), ["d"] * len(values)
    try:
        n = 1
        while spec := selected.get(str(n)):
            if "k" in spec:
                i = spec.get("v", 1) - 1
                numbers[i], formats[i] = _special(numbers[i], formats[i], spec["k"])
            n += 1

        def substitute(match):
            i = int(match[1] or "0")
            sign = "+" if match[1] and match[2] == "+" else ""
            return ("%" + sign + formats[i]) % numbers[i]

        text = _PLACEHOLDER.sub(substitute, selected["text"]).replace("%%", "%")
        if "{" not in text and "}" not in text:
            return text.replace("\\n", "\n").strip() or None
    except (IndexError, TypeError, ValueError):
        return


def _anchors(lines):
    """Respect the string-to-index reverse table, including overwritten and empty descriptors."""
    reverse, blocks = {}, {}
    for n, line in enumerate(lines, 1):
        if m := _BLOCK.match(line):
            blocks[int(m[1])] = n
        elif m := _LOOKUP.match(line):
            reverse[m[1]] = int(m[2])
    return reverse, blocks


class Descriptions:
    def __init__(self, db, sid, names, read, url):
        self.read, self.url = read, url
        self.anchors = {}
        self.parents = dict(db.execute("SELECT src,dst FROM edges WHERE sid=? AND src GLOB 'scope:*' "
                                       "AND rel='INHERITS_SCOPE'", (sid,)))
        self.scopes = {(effect, json.loads(raw)["set"]): scope for effect, scope, raw in db.execute(
            "SELECT src,dst,props FROM edges WHERE sid=? AND src GLOB 'skill:*' AND rel='USES_SCOPE'", (sid,))}
        self.descriptions = defaultdict(dict)
        self.references = defaultdict(dict)
        for raw, path in db.execute("SELECT props,source FROM nodes INDEXED BY by_kind "
                                    "WHERE sid=? AND kind='stat_description'", (sid,)):
            d = json.loads(raw)
            if not names.intersection(d["stats"]):
                continue
            for name in d["stats"]:
                for form in d["formats"]:
                    self.descriptions["scope:" + d["scope"], name][form["index"]] = (path, d["stats"], form["rules"])
                    if len(d["stats"]) == 1:
                        for item in form["rules"]:
                            if text := item.get("text"):
                                self.references[name].setdefault(text, []).append((path, form["index"], d["scope"]))

    def reference(self, row):
        """A verbatim template in a different scope is a lead only. Never transfer its values or meaning."""
        name = row["name"]
        refs = self.references.get(name)
        if not refs or len(refs) != 1 or row.get("meaning") or row.get("descriptorSource"):
            return
        text, entries = next(iter(refs.items()))
        for path, index, scope in sorted(entries):
            if not re.fullmatch(r"Data/StatDescriptions/(?:\w+/)?[\w-]+\.lua", path):
                continue
            if path not in self.anchors:
                self.anchors[path] = _anchors(self.read(path))
            reverse, blocks = self.anchors[path]
            if reverse.get(name) == index and index in blocks:
                row.update(referenceText=text, referenceScope=scope, referenceSource=self.url(path, blocks[index]))
                return

    def find(self, effect, number, name):
        scope = self.scopes.get((effect, number))
        visited = set()
        while scope and scope not in visited:
            visited.add(scope)
            candidates = self.descriptions.get((scope, name))
            if candidates:
                path = next(iter(candidates.values()))[0]
                if not re.fullmatch(r"Data/StatDescriptions/(?:\w+/)?[\w-]+\.lua", path):
                    return
                if path not in self.anchors:
                    self.anchors[path] = _anchors(self.read(path))
                reverse, blocks = self.anchors[path]
                index = reverse.get(name)
                if index not in candidates or index not in blocks:
                    return
                _, ids, rules = candidates[index]
                return ids, rules, self.url(path, blocks[index])
            scope = self.parents.get(scope)

    def apply(self, row, sample):
        descriptor = self.find(row["effect"], row["statSet"], row["name"])
        if not descriptor:
            return
        ids, rules, url = descriptor
        row["descriptorSource"] = url
        if not rules:
            row["descriptorEmpty"] = True
            return
        point = row["input"]["sample"]
        if not point or not sample.get(row["name"]):
            return
        values = [sample.get(stat, 0) for stat in ids]
        text = render(rules, values, quality=bool(point["quality"]))
        if text:
            row.update(meaning=text, meaningSource=url, meaningFrom="PoB", meaningStats=ids)
