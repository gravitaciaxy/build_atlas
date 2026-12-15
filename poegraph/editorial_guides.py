"""Published MetaBot.GG 1.0 guide links and their endgame allocations."""
import base64
import html
import json
import re

from .guide_sources import slug


INDEX = "https://metabot.gg/en/path-of-exile-2/builds"
_LINK = re.compile(r'href="/en/path-of-exile-2/builds/([a-z0-9-]{1,90})"')


def _allocation(code):
    """Read the published planner's sorted, delta-encoded skill IDs."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{20,1800}", code):
        raise ValueError("Invalid tree code")
    raw = base64.urlsafe_b64decode(code + "===")
    if raw[:2] != b"\x01\x00" or not 60 <= raw[4] <= 165:
        raise ValueError("Unknown allocation format")
    cursor, number, ids = 5, 0, []
    for _ in range(raw[4]):
        previous = number
        for shift in (0, 7, 14):
            part = raw[cursor]
            cursor += 1
            number += (part & 127) << shift
            if part < 128:
                break
        else:
            raise ValueError("Overlong passive ID")
        if not previous < number <= 65535 or raw[cursor] > 3:
            raise ValueError("Unexpected passive node")
        cursor += 1  # Attribute encoding is not the PoB override format.
        ids.append(number)
    if cursor != len(raw):
        raise ValueError("Trailing tree data")
    return ids


def _guide(catalogue, path, page):
    title = re.search(r"<title>([^<]+?) Build Guide 1\.0 - (.+?) \(PoE 2\)</title>", page)
    main = re.search(r"<dt>Main links</dt><dd>(.{1,640}?)</dd>", page)
    modified = re.search(r'"dateModified":"(\d{4}-\d\d-\d\d)T', page)
    if not title or not main or not modified:
        raise ValueError("Missing versioned guide metadata")
    asc = html.unescape(title[1])
    hero, = [h for h, a in catalogue.classes if a == asc and slug(a) == path]
    skill, supports = html.unescape(re.sub("<[^>]+>", "", main[1])).split(" — ")
    if skill != html.unescape(title[2]):
        raise ValueError("Conflicting main skills")
    text = page.replace('\\"', '"')
    prefix = '"allocationsLabel":"Build plan","allocations":'
    plans, _ = json.JSONDecoder().raw_decode(text, text.index(prefix) + len(prefix))
    end, = [plan for plan in plans if plan["key"] == "endgame"]
    return catalogue.validate(dict(className=hero, ascendancy=asc, skill=skill,
                                   author="MetaBot.GG", url=INDEX + "/" + path, date=modified[1],
                                   level=end["level"], nodes=_allocation(end["code"]), attributes={},
                                   gems=supports.split(", "), items=[]))


def discover(catalogue, fetch, *, select=lambda url: True, error=lambda url, exc: None):
    pages = list(dict.fromkeys(_LINK.findall(fetch(INDEX))))
    if not pages:
        raise ValueError("Build list unavailable")
    for path in pages[:60]:
        url = INDEX + "/" + path
        if select(url):
            try:
                yield _guide(catalogue, path, fetch(url))
            except (OSError, ValueError, LookupError, TypeError, RecursionError) as exc:
                error(url, exc)
