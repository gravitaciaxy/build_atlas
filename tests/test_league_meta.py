from datetime import datetime, timezone
import unittest
from unittest.mock import Mock, patch

from poegraph.league_meta import SOURCE, _parse, refresh


NOW = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
LEAGUE = "Conquerors of Wraeclast"
NAMES = ("Knight", "Infiltrator", "Assassin", "Lich", "Master at Arms",
         "Deadeye", "Invoker", "Titan", "Oracle", "Amazon")


def report(league=LEAGUE, stamp="Dec 15, 17:43", sample="120,000"):
    # Synthetic board. A second league has different numbers on the same page.
    def board(name, count, first):
        rows = "".join(f'<li title="#{i} {asc}: {first-i}.5% of ladder characters"></li>'
                       for i, asc in enumerate(NAMES, 1))
        return (f'<p><span>{name}</span><span>{count} ladder characters</span>'
                f'<span>Updated {stamp} UTC</span></p>'
                f'<ol aria-label="Most played ascendancies in {name}, by share of ladder characters">'
                f'{rows}</ol>')
    return (f'<link rel="canonical" href="{SOURCE}"/>'
            '<h1>PoE 2 Meta: Most Played Ascendancies in 1.0</h1>'
            + board("SSF " + LEAGUE, "5,000", 12) + board(league, sample, 13))


class LeagueMetaTests(unittest.TestCase):
    def test_only_the_public_trade_report_and_its_own_timestamp(self):
        fetch = Mock(return_value=report())
        with patch("poegraph.league_meta.datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            result = refresh(fetch)
        fetch.assert_called_once_with("https://metabot.gg/en/path-of-exile-2/meta")
        self.assertEqual(result, dict(league=LEAGUE, patch="1.0", publisher="MetaBot.GG",
                                      source=SOURCE, sample=120000, retrieved="2026-12-15",
                                      observed="2026-12-15T17:43:00+00:00",
                                      shares={name: 12.5-i for i, name in enumerate(NAMES)}))

    def test_calendar_boundary_uses_board_time_in_utc(self):
        now = datetime(2027, 1, 1, 1, tzinfo=timezone.utc)
        result = _parse(report(stamp="Dec 31, 23:11"), now)
        self.assertEqual(result["observed"], "2026-12-31T23:11:00+00:00")
        self.assertEqual(result["retrieved"], "2027-01-01")

    def test_wrong_game_version_league_source_or_sample_rejected(self):
        for page in (None, "", report("HC " + LEAGUE), report("Other league"),
                     report().replace(SOURCE, "https://example.com/"),
                     report().replace("in 1.0", "in 1.1"),
                     report(sample="0"), report(sample="12,3"),
                     report(stamp="Dec 16, 00:01"), report(stamp="Feb 31, 00:00")):
            with self.subTest(page=str(page)[:30]), self.assertRaises(ValueError):
                _parse(page, NOW)

    def test_partial_duplicate_unordered_unknown_and_overlapping_rows_rejected(self):
        page = report()
        for bad in (page + page, page[:-5], page.replace("title=", "aria-label="),
                    page.replace("Knight", "Deadeye"), page.replace("Knight", "Duelist"),
                    page.replace("#2 ", "#1 "), page.replace("12.5%", "1.5%"),
                    page.replace("12.5%", "101%"), page.replace("12.5%", "90%")):
            with self.assertRaises(ValueError):
                _parse(bad, NOW)

    def test_network_failure_is_not_an_empty_or_fabricated_snapshot(self):
        fetch = Mock(side_effect=TimeoutError)
        with self.assertRaises(ValueError):
            refresh(fetch)
        fetch.assert_called_once_with(SOURCE)
