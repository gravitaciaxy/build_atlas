"""Published trade-league ladder percentages. Keep the MetaBot.GG credit and source link."""

from datetime import datetime, timezone
from html.parser import HTMLParser
import re

from .market import DEFAULT_LEAGUE
from .tracking import _CLASS_BY_TITLE


SOURCE = "https://metabot.gg/en/path-of-exile-2/meta"
PATCH = "1.0"
_LABEL = f"Most played ascendancies in {DEFAULT_LEAGUE}, by share of ladder characters"
_HEADING = f"PoE 2 Meta: Most Played Ascendancies in {PATCH}"
_NAMES = {name.decode("ascii") for name, hero in _CLASS_BY_TITLE.items() if name.decode("ascii") != hero}
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_STAMP = re.compile(re.escape(DEFAULT_LEAGUE) + r" ([1-9][0-9]{0,2}(?:,[0-9]{3})*) ladder characters "
                    r"Updated ([A-Z][a-z]{2}) ([0-9]{1,2}), ([0-9]{2}):([0-9]{2}) UTC")
_ROW = re.compile(r"#([1-9][0-9]?) ([A-Za-z ]+): ([0-9]{1,3}(?:\.[0-9]{1,2})?)% of ladder characters")
_INVALID = "Missing or inconsistent MetaBot.GG trade ladder data"


class _Board(HTMLParser):
    """Only read the labelled Trade list and its own immediately preceding sample."""

    def __init__(self):
        super().__init__()
        self.canonicals, self.headings, self.stamps, self.rows = [], [], [], []
        self.capture, self.parts, self.paragraph, self.in_list = "", [], "", False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonicals.append(attrs.get("href"))
        elif tag in ("p", "h1"):
            self.capture, self.parts = tag, []
        elif tag == "ol":
            self.in_list = attrs.get("aria-label") == _LABEL
            if self.in_list:
                self.stamps.append(self.paragraph)
            self.paragraph = ""
        elif tag == "li" and self.in_list:
            self.rows.append(attrs.get("title") or "")

    def handle_data(self, data):
        if self.capture:
            self.parts.extend(data.split())

    def handle_endtag(self, tag):
        if tag == "ol":
            self.in_list = False
        elif tag == self.capture:
            text = " ".join(self.parts)
            if tag == "h1":
                self.headings.append(text)
            else:
                self.paragraph = text
            self.capture = ""


def _parse(page, now):
    if not isinstance(page, str) or not 0 < len(page) <= 5 * 1024 * 1024:
        raise ValueError(_INVALID)
    board = _Board()
    board.feed(page)
    board.close()
    if (board.canonicals != [SOURCE] or board.headings != [_HEADING] or len(board.stamps) != 1
            or board.in_list or len(board.rows) != 10):
        raise ValueError(_INVALID)
    stamp = _STAMP.fullmatch(board.stamps[0])
    if not stamp or stamp[2] not in _MONTHS:
        raise ValueError(_INVALID)
    sample = int(stamp[1].replace(",", ""))
    # The hourly board gives UTC month/day/time. The article modification
    # time can lag behind the observation. Handle the Dec -> Jan boundary.
    month = _MONTHS.index(stamp[2]) + 1
    year = now.year - int(now.month == 1 and month == 12)
    observed = datetime(year, month, int(stamp[3]), int(stamp[4]), int(stamp[5]), tzinfo=timezone.utc)
    if observed > now or sample < len(board.rows):
        raise ValueError(_INVALID)
    shares, previous = {}, 100
    for rank, title in enumerate(board.rows, 1):
        row = _ROW.fullmatch(title)
        if not row or int(row[1]) != rank or row[2] not in _NAMES or row[2] in shares:
            raise ValueError(_INVALID)
        share = float(row[3])
        if not 0 < share <= previous:
            raise ValueError(_INVALID)
        shares[row[2]] = previous = share
    if sum(shares.values()) > 100.1:
        raise ValueError(_INVALID)
    return dict(league=DEFAULT_LEAGUE, patch=PATCH, publisher="MetaBot.GG", source=SOURCE,
                observed=observed.isoformat(), retrieved=now.date().isoformat(), sample=sample, shares=shares)


def refresh(fetch) -> dict:
    """Fetch one public aggregate report, without account access or per-character calls."""
    try:
        page = fetch(SOURCE)
    except OSError as exc:
        raise ValueError("MetaBot.GG ladder report unavailable") from exc
    return _parse(page, datetime.now(timezone.utc))
