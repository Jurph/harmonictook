#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_tournament.py — Tests for the Swiss tournament harness

from __future__ import annotations

import io
import json
import os
import random
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import pytest

import tournament
from bots import CoverageBot, EVBot, FromageBot, ImpatientBot, KinematicBot, MarathonBot, ThoughtfulBot
from events import Event
from harmonictook import Blue, Bot, Game, PassBot, UpgradeCard
from tournament import (
    RoundResult,
    TournamentPlayer,
    _avoid_pair_repeats,
    _default_swiss_field,
    _run_table,
    _seeded_tables,
    _striped_tables,
    _write_game_record,
    make_evbot,
    print_standings,
    run_swiss_tournament,
)


def _tp(label: str, rating: float = 1500.0) -> TournamentPlayer:
    """Helper: create a TournamentPlayer with given label and rating."""
    return TournamentPlayer(label=label, player_factory=Bot, rating=rating)


class TestGlicko(unittest.TestCase):
    """Glicko-1 math against the worked example in Glickman, "The Glicko system" (1995).

    Player r=1500, RD=200 plays three opponents in one rating period:
    beats (1400, RD 30), loses to (1550, RD 100), loses to (1700, RD 300).
    The paper's published values are rounded; places/delta below match its precision.
    """

    EXAMPLE = [(1400.0, 30.0, 1.0), (1550.0, 100.0, 0.0), (1700.0, 300.0, 0.0)]

    def test_g_matches_reference_values(self):
        """g(RD) discounts an uncertain opponent: 0.9955, 0.9531, 0.7242 for RD 30, 100, 300."""
        for rd, expected in ((30.0, 0.9955), (100.0, 0.9531), (300.0, 0.7242)):
            with self.subTest(rd=rd):
                self.assertAlmostEqual(tournament._glicko_g(rd), expected, places=4)

    def test_expected_score_matches_reference_values(self):
        """E against each example opponent is 0.639, 0.432, 0.303."""
        for (r_j, rd_j, _), expected in zip(self.EXAMPLE, (0.639, 0.432, 0.303)):
            with self.subTest(opponent=r_j):
                self.assertAlmostEqual(tournament._glicko_e(1500.0, r_j, rd_j), expected, places=3)

    def test_400_point_gap_is_ten_to_one_odds(self):
        """The rating scale's definition: against a certain opponent (RD 0, g = 1), +400 points means 10:1 odds."""
        self.assertEqual(tournament._glicko_g(0.0), 1.0)
        self.assertAlmostEqual(tournament._glicko_e(1900.0, 1500.0, 0.0), 10.0 / 11.0, places=9)
        self.assertAlmostEqual(tournament._glicko_e(1100.0, 1500.0, 0.0), 1.0 / 11.0, places=9)

    def test_update_matches_worked_example(self):
        """One rating period takes the example player to r' = 1464, RD' = 151.4."""
        new_r, new_rd = tournament._glicko_update(1500.0, 200.0, self.EXAMPLE)
        self.assertAlmostEqual(new_r, 1464.0, delta=0.5)
        self.assertAlmostEqual(new_rd, 151.4, delta=0.05)

    def test_rd_never_drops_below_floor(self):
        """A long run of games against well-known opponents stops RD at the floor, not below it."""
        results = [(1500.0, 30.0, 0.5)] * 200
        _, new_rd = tournament._glicko_update(1500.0, 60.0, results)
        self.assertEqual(new_rd, tournament._GLICKO_RD_MIN)

    def test_no_games_leaves_rating_and_rd_unchanged(self):
        """A period with no games changes nothing: RD does not grow while a player sits out (see #34)."""
        self.assertEqual(tournament._glicko_update(1612.5, 87.0, []), (1612.5, 87.0))


class TestMakeEvbot(unittest.TestCase):
    """make_evbot factory helper."""

    def test_produces_evbot_with_correct_horizon(self):
        """make_evbot(N) returns a factory whose instances have n_horizon == N."""
        factory = make_evbot(7)
        bot = factory("TestBot")
        self.assertIsInstance(bot, EVBot)
        self.assertEqual(bot.n_horizon, 7)


class TestSeededTables(unittest.TestCase):
    """_seeded_tables: sorts by rating descending, groups, highest rated sits last."""

    def test_two_players_higher_rated_sits_last(self):
        """In a pair table, the higher-rated player is at index 1 (last turn)."""
        strong = _tp("Strong", rating=1700.0)
        weak = _tp("Weak", rating=1300.0)
        tables = _seeded_tables([weak, strong], table_size=2)
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0][0].label, "Weak", "Lower-rated player should sit first (index 0)")
        self.assertEqual(tables[0][1].label, "Strong", "Higher-rated player should sit last (index 1)")

    def test_six_players_form_three_pair_tables(self):
        """6 players at table_size=2 → exactly 3 tables."""
        players = [_tp(f"P{i}", rating=1500.0 + i * 50) for i in range(6)]
        tables = _seeded_tables(players, table_size=2)
        self.assertEqual(len(tables), 3)
        for t in tables:
            self.assertEqual(len(t), 2)

    def test_top_seeds_grouped_together(self):
        """First table contains the two highest-rated players."""
        ratings = [1900, 1800, 1700, 1600]
        players = [_tp(f"P{r}", rating=float(r)) for r in ratings]
        tables = _seeded_tables(players, table_size=2)
        top_table_labels = {t.label for t in tables[0]}
        self.assertEqual(top_table_labels, {"P1900", "P1800"}, "Top two seeds must share the first table")

    def test_triple_tables_contain_three_players(self):
        """table_size=3 with 6 players → two tables of exactly 3."""
        players = [_tp(f"P{i}", rating=float(1500 + i * 10)) for i in range(6)]
        tables = _seeded_tables(players, table_size=3)
        self.assertEqual(len(tables), 2)
        for t in tables:
            self.assertEqual(len(t), 3)

    def test_each_player_appears_exactly_once(self):
        """Every player appears in exactly one table with no duplicates."""
        players = [_tp(f"P{i}") for i in range(12)]
        tables = _seeded_tables(players, table_size=4)
        all_labels = [tp.label for table in tables for tp in table]
        self.assertEqual(len(all_labels), 12)
        self.assertEqual(len(set(all_labels)), 12, "Duplicate player in seeded tables")


class TestStripedTables(unittest.TestCase):
    """_striped_tables: interleaves ratings so each table spans the full range."""

    def test_twelve_players_form_three_quad_tables(self):
        """12 players at table_size=4 → exactly 3 tables of 4."""
        players = [_tp(f"P{i}", rating=float(1500 + i * 20)) for i in range(12)]
        tables = _striped_tables(players, table_size=4)
        self.assertEqual(len(tables), 3)
        for t in tables:
            self.assertEqual(len(t), 4)

    def test_each_player_appears_exactly_once(self):
        """Every player appears in exactly one table."""
        players = [_tp(f"P{i}") for i in range(12)]
        tables = _striped_tables(players, table_size=4)
        all_labels = [tp.label for table in tables for tp in table]
        self.assertEqual(len(set(all_labels)), 12, "Duplicate player in striped tables")

    def test_first_table_contains_rank_1_4_7_10(self):
        """First striped table contains players ranked 1, 4, 7, 10 by rating."""
        ratings = list(range(1, 13))
        players = [_tp(f"R{r}", rating=float(r)) for r in ratings]
        tables = _striped_tables(players, table_size=4)
        top_table_ratings = {tp.rating for tp in tables[0]}
        self.assertEqual(
            top_table_ratings, {12.0, 9.0, 6.0, 3.0}, "First striped table should contain interleaved top/bottom seeds"
        )

    def test_highest_rated_in_each_table_sits_last(self):
        """In each striped table, the highest-rated player is at the last index."""
        players = [_tp(f"P{i}", rating=float(1500 + i * 10)) for i in range(12)]
        tables = _striped_tables(players, table_size=4)
        for table in tables:
            ratings = [tp.rating for tp in table]
            self.assertEqual(ratings[-1], max(ratings), "Highest-rated player must sit last in each striped table")


class TestAvoidPairRepeats(unittest.TestCase):
    """_avoid_pair_repeats: swaps adjacent pair tables to prevent same-day rematches."""

    def test_no_swap_when_no_conflict(self):
        """Tables without same-day conflicts are returned unchanged."""
        a, b, c, d = _tp("A"), _tp("B"), _tp("C"), _tp("D")
        tables = [[a, b], [c, d]]
        recent: dict = {"A": {"X"}, "B": {"Y"}, "C": {}, "D": {}}
        result = _avoid_pair_repeats(tables, recent)
        self.assertEqual(result[0][0].label, "A")
        self.assertEqual(result[0][1].label, "B")
        self.assertEqual(result[1][0].label, "C")
        self.assertEqual(result[1][1].label, "D")

    def test_swap_happens_when_conflict_exists(self):
        """If A and B played in round 1, table [A,B] is swapped with table [C,D]."""
        a, b, c, d = _tp("A"), _tp("B"), _tp("C"), _tp("D")
        tables = [[a, b], [c, d]]
        recent = {"A": {"B"}, "B": {"A"}, "C": set(), "D": set()}
        result = _avoid_pair_repeats(tables, recent)
        labels = [{t.label for t in table} for table in result]
        self.assertNotEqual(labels[0], {"A", "B"}, "A and B must be split into different tables after deconflict")

    def test_no_swap_when_alternative_also_conflicts(self):
        """If the proposed swap would also be a rematch, no swap occurs."""
        a, b, c, d = _tp("A"), _tp("B"), _tp("C"), _tp("D")
        tables = [[a, b], [c, d]]
        recent = {"A": {"B", "C"}, "B": {"A", "D"}, "C": set(), "D": set()}
        result = _avoid_pair_repeats(tables, recent)
        self.assertEqual(result[0][0].label, "A")
        self.assertEqual(result[0][1].label, "B")


class TestRunTable(unittest.TestCase):
    """_run_table: run one game, update Glicko, return RoundResult. PassBot always loses."""

    def test_run_table_completes_and_winner_beats_passbot(self):
        """With PassBot vs ThoughtfulBot, game completes; ThoughtfulBot wins and gains rating."""
        random.seed(42)
        players = [
            TournamentPlayer(label="Pass", player_factory=PassBot),
            TournamentPlayer(label="Think", player_factory=ThoughtfulBot),
        ]
        result = _run_table(players)
        self.assertIsInstance(result, RoundResult)
        self.assertEqual(len(result.table), 2)
        self.assertEqual(result.table[0], "Think", "ThoughtfulBot should win vs PassBot")
        self.assertEqual(result.table[1], "Pass")
        self.assertIn("Pass", result.finish_scores)
        self.assertIn("Think", result.finish_scores)
        self.assertGreater(result.finish_scores["Think"], result.finish_scores["Pass"])
        # Winner gains rating, loser loses
        self.assertGreater(players[1].rating, 1500.0)
        self.assertLess(players[0].rating, 1500.0)


class TestWriteGameRecord(unittest.TestCase):
    """_write_game_record: JSONL line has expected keys and winner flag."""

    def test_record_written_with_winner_and_players(self):
        """After _run_table with records_path, file contains one JSON object with players and winner."""
        random.seed(99)
        with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
            path = f.name
        try:
            players = [
                TournamentPlayer(label="P", player_factory=PassBot),
                TournamentPlayer(label="T", player_factory=ThoughtfulBot),
            ]
            _run_table(players, records_path=path)
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertIn("turns", record)
            self.assertIn("n_players", record)
            self.assertIn("players", record)
            self.assertEqual(len(record["players"]), 2)
            labels = {p["label"] for p in record["players"]}
            self.assertEqual(labels, {"P", "T"})
            winner_entry = next(p for p in record["players"] if p["winner"])
            self.assertEqual(winner_entry["label"], "T")
        finally:
            os.unlink(path)


class TestGameRecordContents(unittest.TestCase):
    """_write_game_record: every field of a record, from a hand-built end state and event history."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "records.jsonl")
        self.game = Game(players=2)
        self.ann, self.bob = self.game.players
        self.ann.name, self.bob.name = "Ann", "Zoë"  # tournament players are named by their label
        self.instances = {"Ann": self.ann, "Zoë": self.bob}
        station = UpgradeCard("Train Station")
        station.owner = self.ann
        self.ann.deck.append(station)
        for _ in range(2):
            ranch = Blue("Ranch", 2, 1, 1, [2])
            ranch.owner = self.bob
            self.bob.deck.append(ranch)
        self.ann.bank, self.bob.bank = 9, 4
        self.game.winner = self.ann
        self.game.turn_number = 17

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, events: list) -> dict:
        _write_game_record(self.path, self.game, self.instances, {"Ann": 50, "Zoë": 31}, events)
        with open(self.path, encoding="utf-8") as f:
            return json.loads(f.readlines()[-1])

    def test_card_payouts_count_only_paying_events_by_their_recipient(self):
        record = self._write(
            [
                Event(type="payout", player="Ann", value=3),  # no card: not a card payout
                Event(type="payout", player="Ann", card="Wheat Field", value=1),
                Event(type="buy", player="Ann", card="Ranch", value=1),  # spending, not income
                Event(type="payout", player="Ann", card="Wheat Field", value=1),
                Event(type="card_activates", player="Zoë", card="Ranch", value=2),
                Event(type="steal", player="Ann", target="Zoë", card="Cafe", value=2),
                Event(type="payout", player="Zed", card="Mine", value=5),  # not at this table
                Event(type="collect", player="Zoë", target="Ann", card="Stadium", value=4),
            ]
        )
        payouts = {p["label"]: p["card_payouts"] for p in record["players"]}
        self.assertEqual(
            payouts,
            {
                "Ann": {"Wheat Field": {"fires": 2, "total": 2}, "Cafe": {"fires": 1, "total": 2}},
                "Zoë": {"Stadium": {"fires": 1, "total": 4}},
            },
        )

    def test_record_fields(self):
        record = self._write([])
        self.assertEqual((record["turns"], record["n_players"]), (17, 2))
        ann, bob = record["players"]
        self.assertEqual(
            {k: ann[k] for k in ("label", "bot_type", "winner", "score", "bank", "landmarks", "deck")},
            {
                "label": "Ann",
                "bot_type": type(self.ann).__name__,
                "winner": True,
                "score": 50,
                "bank": 9,
                "landmarks": ["Train Station"],
                "deck": {"Wheat Field": 1, "Bakery": 1},
            },
        )
        self.assertEqual((bob["winner"], bob["score"], bob["landmarks"]), (False, 31, []))
        self.assertEqual(bob["deck"], {"Wheat Field": 1, "Bakery": 1, "Ranch": 2})
        self.assertEqual(bob["label"], "Zoë")
        for player in (ann, bob):
            self.assertIsInstance(player["eruv"], float)
            self.assertIsInstance(player["income_ev"], float)
            self.assertGreater(player["income_ev"], 0)
            self.assertEqual(player["income_ev"], round(player["income_ev"], 4))

    def test_records_append_one_line_per_game(self):
        self._write([])
        self._write([])
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(len(f.readlines()), 2)


class TestRunTableOutputs(unittest.TestCase):
    """_run_table: the stats line, the score bookkeeping, and how a draw rates."""

    def test_stats_line_and_scores(self):
        random.seed(7)
        players = [
            TournamentPlayer(label="Pass", player_factory=PassBot),
            TournamentPlayer(label="Thinké", player_factory=ThoughtfulBot),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            stats, records = os.path.join(tmp, "stats.txt"), os.path.join(tmp, "records.jsonl")
            result = _run_table(players, stats_path=stats, records_path=records)
            with open(stats, encoding="utf-8") as f:
                lines = f.readlines()
            with open(records, encoding="utf-8") as f:
                record = json.loads(f.read())
        scores = result.finish_scores
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], rf"^turns=\d+  n=2  Pass={scores['Pass']}  Thinké={scores['Thinké']}\n$")
        self.assertEqual([tp.scores for tp in players], [[scores["Pass"]], [scores["Thinké"]]])
        thinker = next(p for p in record["players"] if p["label"] == "Thinké")
        self.assertTrue(thinker["card_payouts"], "the players' events are credited to their table labels")

    def test_each_pair_is_scored_once_against_pre_game_ratings(self):
        """Every pair at the table is one result for each side: win 1, draw 0.5, loss 0, at the opponent's old rating."""
        players = [
            TournamentPlayer(label="A", player_factory=ThoughtfulBot, rating=1400.0, rd=100.0),
            TournamentPlayer(label="B", player_factory=ThoughtfulBot, rating=1500.0, rd=200.0),
            TournamentPlayer(label="C", player_factory=ThoughtfulBot, rating=1600.0, rd=300.0),
        ]
        finish = {"A": 20, "B": 10, "C": 20}
        seen = {}

        def record_update(rating, rd, results):
            seen[rating] = results
            return rating + 1.0, rd

        with patch("tournament.finish_score", side_effect=lambda player, game: finish[player.name]), patch(
            "tournament._glicko_update", side_effect=record_update
        ):
            result = _run_table(players)
        self.assertEqual(seen[1400.0], [(1500.0, 200.0, 1.0), (1600.0, 300.0, 0.5)])
        self.assertEqual(seen[1500.0], [(1400.0, 100.0, 0.0), (1600.0, 300.0, 0.0)])
        self.assertEqual(seen[1600.0], [(1400.0, 100.0, 0.5), (1500.0, 200.0, 1.0)])
        self.assertEqual(result.rating_deltas, {"A": 1.0, "B": 1.0, "C": 1.0})
        self.assertEqual(result.table, ["A", "C", "B"])

    def test_a_draw_moves_neither_rating(self):
        players = [
            TournamentPlayer(label="A", player_factory=ThoughtfulBot),
            TournamentPlayer(label="B", player_factory=ThoughtfulBot),
        ]
        with patch("tournament.finish_score", return_value=30):
            result = _run_table(players)
        for tp in players:
            self.assertAlmostEqual(tp.rating, 1500.0)
            self.assertAlmostEqual(result.rating_deltas[tp.label], 0.0)
            self.assertLess(tp.rd, tournament._GLICKO_RD_INIT, "a game played still shrinks the rating deviation")


def _fast_field(n: int) -> list[TournamentPlayer]:
    return [TournamentPlayer(label=f"P{i}", player_factory=ThoughtfulBot if i % 2 else Bot) for i in range(n)]


class TestPrintStandings(unittest.TestCase):
    def test_print_standings_ranks_by_rating_with_average_score(self):
        players = [
            TournamentPlayer(label="Low", player_factory=Bot, rating=1400.4, rd=80.6, scores=[30, 40]),
            TournamentPlayer(label="High", player_factory=Bot, rating=1600.0, rd=50.0, scores=[50]),
            TournamentPlayer(label="New", player_factory=Bot, rating=1500.0, rd=350.0, scores=[]),
        ]
        with redirect_stdout(io.StringIO()) as out:
            print_standings(players, after_round=3)
        self.assertIn("Standings after Round 3", out.getvalue())
        rows = [line.split() for line in out.getvalue().splitlines() if re.match(r"\s+\d+\s", line)]
        self.assertEqual(
            rows,
            [
                ["1", "High", "1600", "±", "50", "50.0"],
                ["2", "New", "1500", "±", "350", "0.0"],
                ["3", "Low", "1400", "±", "81", "35.0"],
            ],
        )


@pytest.mark.slow
class TestSwissTournament(unittest.TestCase):
    """run_swiss_tournament and tournament.main on a small, fast field (about a second per tournament day)."""

    def _run(self, entries: list[TournamentPlayer], n_days: int = 1, verbose: bool = True):
        random.seed(3)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as out:
            stats, records = os.path.join(tmp, "stats.txt"), os.path.join(tmp, "records.jsonl")
            ranked = run_swiss_tournament(
                entries, n_days=n_days, verbose=verbose, stats_path=stats, records_path=records
            )
            with open(stats, encoding="utf-8") as f:
                table_sizes = [int(re.search(r"  n=(\d+)  ", line).group(1)) for line in f]  # type: ignore[union-attr]
            with open(records, encoding="utf-8") as f:
                n_records = len(f.readlines())
        return ranked, table_sizes, n_records, out.getvalue()

    def test_one_day_plays_pairs_pairs_triples_quads(self):
        entries = _fast_field(10)
        ranked, table_sizes, n_records, _ = self._run(entries)
        self.assertEqual(table_sizes, [2] * 6 + [2] * 6 + [3] * 4 + [4] * 3)
        self.assertEqual(n_records, 19)
        self.assertEqual(
            sorted(tp.label for tp in ranked), sorted([f"P{i}" for i in range(10)] + ["Random1", "Random2"])
        )
        self.assertTrue(all(tp.player_factory is Bot for tp in ranked if tp.label.startswith("Random")))
        self.assertEqual([len(tp.scores) for tp in ranked], [4] * 12)
        self.assertEqual([tp.rating for tp in ranked], sorted((tp.rating for tp in ranked), reverse=True))

    def test_each_day_adds_four_rounds(self):
        ranked, table_sizes, _, out = self._run(_fast_field(12), n_days=2)
        self.assertEqual(table_sizes, ([2] * 6 + [2] * 6 + [3] * 4 + [4] * 3) * 2)
        self.assertEqual([len(tp.scores) for tp in ranked], [8] * 12)
        self.assertEqual(re.findall(r"Day (\d) of 2", out), ["1", "2"])
        self.assertEqual(re.findall(r"Standings after Round (\d)", out), [str(n) for n in range(1, 9)])

    def test_quiet_run_prints_nothing(self):
        *_, out = self._run(_fast_field(12), verbose=False)
        self.assertEqual(out, "")

    def test_main_runs_the_default_field_with_cli_options(self):
        def run_main(argv: list[str]) -> list[str]:
            with tempfile.TemporaryDirectory() as tmp:
                stats = os.path.join(tmp, "stats.txt")
                records = os.path.join(tmp, "records.jsonl")
                with patch("tournament._default_swiss_field", return_value=_fast_field(12)), patch(
                    "sys.argv", ["tournament.py", *argv, "--stats", stats, "--records", records]
                ), redirect_stdout(io.StringIO()):
                    tournament.main()
                with open(records, encoding="utf-8") as f:
                    self.assertEqual(len(f.readlines()), 19 * (2 if "2" in argv else 1))
                with open(stats, encoding="utf-8") as f:
                    return f.readlines()

        first = run_main(["--seed", "11"])
        self.assertEqual(len(first), 19)
        self.assertEqual(run_main(["--seed", "11"]), first, "--seed makes the tournament reproducible")
        self.assertEqual(len(run_main(["--days", "2", "--seed", "5"])), 38)


class TestDefaultSwissField(unittest.TestCase):
    """_default_swiss_field: 24 players, 3 per family, each family's bot built with its parameters."""

    FAMILIES = [
        (Bot, {}),
        (ThoughtfulBot, {}),
        (MarathonBot, {}),
        (ImpatientBot, {}),
        (EVBot, {"n_horizon": 3}),
        (CoverageBot, {}),
        (FromageBot, {}),
        (KinematicBot, {"a": 0.45, "eruv_offset": 1}),
    ]

    def test_three_of_each_family_built_with_its_parameters(self):
        field = _default_swiss_field()
        self.assertEqual(len(field), 3 * len(self.FAMILIES))
        for i, entry in enumerate(field):
            cls, params = self.FAMILIES[i // 3]
            with self.subTest(label=entry.label):
                bot = entry.player_factory(entry.label)
                self.assertIs(type(bot), cls)
                self.assertEqual(bot.name, entry.label)
                for attr, value in params.items():
                    self.assertEqual(getattr(bot, attr), value)

    def test_labels_are_unique(self):
        """Labels key the standings, records and pairings, so two entries may not share one."""
        labels = [entry.label for entry in _default_swiss_field()]
        self.assertEqual(len(set(labels)), len(labels))


if __name__ == "__main__":
    unittest.main(buffer=True)
