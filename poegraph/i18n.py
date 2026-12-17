"""Translate only application-owned UI strings, never an imported character or item."""
from functools import lru_cache
import json
import re
from threading import Lock

from .store import ROOT

# Static JS strings, template text and HTML attributes share these boundaries.
# Preserve their whitespace, interpolation expressions and markup.
FRAGMENT = re.compile(r"""[^<>'"`{}$\r\n]+""")
CYRILLIC = re.compile("[а-яА-ЯёЁ]")


def messages(source):
    return list(dict.fromkeys(match[0].strip() for match in FRAGMENT.finditer(source)
                              if CYRILLIC.search(match[0])))


class Language:
    """One preference per profile, shared by the UI and the overlay."""

    def __init__(self, profile, default="ru"):
        self.path = profile / "language.json"
        self.lock = Lock()
        try:
            value = json.loads(self.path.read_text("utf8"))
        except (OSError, ValueError):
            value = None
        self.current = value if value in ("en", "ru") else default

    def set(self, code):
        if code not in ("en", "ru"):
            raise TypeError("Invalid language")
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(code), encoding="utf8")
            temp.replace(self.path)
            self.current = code
        return {"language": code}


@lru_cache(maxsize=None)
def catalog(name):
    path = ROOT / "locales" / "en" / (name + ".json")
    return json.loads(path.read_text("utf8"))


def english_source(filename, source):
    """Render the bundled templates before any user or game data is inserted."""
    translations = catalog("graph-common") | catalog(filename)

    def translate(match):
        raw = match[0]
        key = raw.strip()
        if key in translations:
            return raw.replace(key, translations[key])
        return raw

    result = FRAGMENT.sub(translate, source)
    if filename.endswith(".html"):
        return result.replace('<html lang="ru">', '<html lang="en">')
    return result.replace("'ru-RU'", "'en-US'").replace(",'ru')", ",'en')")


@lru_cache(maxsize=2)
def _messages(reverse):
    """Compile both directions so an old saved build can keep its original warnings."""
    labels, patterns = {}, []
    for ru, en in catalog("backend").items():
        parts = re.split(r"({@?})", ru)
        if len(parts) == 1:
            labels[en if reverse else ru] = ru if reverse else en
            continue
        # {} is a verbatim parameter (item, filename, number). {@} is a UI label.
        localize = [token == "{@}" for token in parts[1::2]]
        if reverse:
            source = re.split(r"{(\d+)}", en)
            order = list(map(int, source[1::2]))
            patterns.append((source[::2], order, localize, re.sub(r"{@?}", "{}", ru)))
        else:
            patterns.append((parts[::2], range(len(localize)), localize, en))
    return labels, patterns


def _message(text, reverse=False):
    labels, patterns = _messages(reverse)
    if text in labels:
        return labels[text]
    for parts, order, localize, output in patterns:
        if not text.startswith(parts[0]) or not text.endswith(parts[-1]):
            continue
        rest = text[len(parts[0]):len(text) - len(parts[-1])]
        args = [None] * len(order)
        # Split on literal separators without backtracking over user-supplied data.
        for i, index in enumerate(order):
            if i + 1 == len(order):
                value = rest
            else:
                value, sep, rest = rest.partition(parts[i+1])
                if not sep:
                    break
            args[index] = labels.get(value, value) if localize[index] else value
        else:
            return output.format(*args)
    return text


def saved_warnings(payload, in_english):
    items = payload.get("warnings")
    if (not isinstance(items, list) or len(items) > 1024 or
            any(not isinstance(s, str) or len(s) > 4096 for s in items)):
        raise TypeError("Invalid warnings")
    return [_message(s, reverse=not in_english) for s in items]


def english(text):
    """An English message, preserving any parameters in the original language."""
    if not CYRILLIC.search(text):
        return text
    labels = catalog("backend")
    if text in labels:
        return labels[text]
    if text in catalog("campaign"):
        return catalog("campaign")[text]
    entry = re.fullmatch(r"№([1-9][0-9]?) · (.+)", text)
    if entry:
        return "Item #" + entry[1] + " · " + _message(entry[2])
    for prefix in ("Второй бой · ", "Экспорт · ", "Зачистка · ", "Босс · ",
                   "Не пройдена проверка повторным импортом. "):
        if text.startswith(prefix):
            return labels[prefix.rstrip()] + " " + english(text[len(prefix):])
    suffix = " В узлах Attribute выбери нужную характеристику."
    if text.endswith(suffix):
        return english(text[:-len(suffix)]) + " " + labels[suffix.strip()]
    return _message(text)


# Restrict translations to presentation fields. Character data, exported XML,
# item text, log paths and graph IDs are never inputs to the message formatter.
_MESSAGES = {"error", "reason", "reasons", "warnings", "importWarnings", "conditions", "invalid"}
_GRAPH = {"/api/map", "/api/node", "/api/search", "/api/history", "/api/changes",
          "/api/overview", "/api/budget", "/api/live", "/api/zones", "/api/market",
          "/api/coverage", "/api/mechanics"}
_GRAPH_LABELS = {"title", "group", "reward", "text", "condition", "name", "label"}


def english_response(route, value):
    if route == "/api/map" and "nodes" in value:
        # The edge index is large and contains only numbers.
        return {**value, "nodes": [[key, english(name), kind] for key, name, kind in value["nodes"]]}
    fields = _MESSAGES | _GRAPH_LABELS if route in _GRAPH else _MESSAGES

    def visit(obj, field=None):
        if isinstance(obj, dict):
            return {k: visit(v, k) for k, v in obj.items()}
        if isinstance(obj, (tuple, list)):
            return [visit(v, field) for v in obj]
        if isinstance(obj, str) and field in fields:
            return english(obj)
        return obj

    return visit(value)
