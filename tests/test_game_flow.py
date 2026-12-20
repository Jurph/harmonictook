#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_game_flow.py — Game loop integration tests

from __future__ import annotations

import unittest
from unittest.mock import patch

from events import Event
from harmonictook import (
    Card,
    Game,
    NullDisplay,
    PlainTextDisplay,
    RecordingDisplay,
    TVStation,
)


class TestBotTurnPacing(unittest.TestCase):
    """Bot turns pause only for renderers a person watches; headless runs never sleep."""

    def test_recording_display_game_never_sleeps(self):
        """A full bot game rendered by RecordingDisplay (the tournament's renderer) never calls sleep."""
        with patch("harmonictook.time.sleep") as sleep:
            Game(bots=2).run(display=RecordingDisplay())
        sleep.assert_not_called()

    def test_plain_text_display_paces_bot_turns(self):
        """A bot turn rendered to the terminal pauses after the roll and after the buy."""
        import io  # noqa: PLC0415
        from contextlib import redirect_stdout  # noqa: PLC0415

        game = Game(bots=2)
        with patch("harmonictook.time.sleep") as sleep, redirect_stdout(io.StringIO()):
            game.next_turn(PlainTextDisplay())
        self.assertEqual([c.args for c in sleep.call_args_list], [(0.5,), (0.5,)])


class TestGameFlow(unittest.TestCase):
    """Integration tests for the nextTurn() game loop."""

    def setUp(self):
        self.game = Game(players=2)

    @patch("harmonictook.random.randint", return_value=3)
    def testNextTurnReturnsDoubles(self, mock_randint):
        """Verify next_turn() emits a doubles roll event when a bot with Train Station rolls 3+3."""
        player = self.game.players[0]
        player.deposit(100)
        player.buy("Train Station", self.game.market)
        result = self.game.next_turn()
        self.assertTrue(any(e.type == "roll" and e.is_doubles for e in result))

    @patch("harmonictook.random.randint", return_value=7)
    def testNextTurnPassAction(self, mock_randint):
        """Verify next_turn() emits a 'pass' event when the rolling player has no coins."""
        player = self.game.players[0]
        player.deduct(player.bank)  # drain to zero; roll of 7 hits no starting cards
        events = self.game.next_turn()
        pass_events = [e for e in events if e.type == "pass"]
        self.assertTrue(pass_events)

    @patch("harmonictook.random.randint", side_effect=[2, 4])
    def testNextTurnRadioTower(self, mock_randint):
        """Verify next_turn() uses the Radio Tower re-roll when the initial roll is below 5."""
        player = self.game.players[0]
        player.deposit(100)
        player.buy("Radio Tower", self.game.market)
        self.game.next_turn()
        # randint called twice: initial roll (2 → triggers re-roll) + re-roll (4)
        self.assertEqual(mock_randint.call_count, 2)

    @patch("harmonictook.random.randint", return_value=12)
    def testNextTurnMarketRefresh(self, mock_randint):
        """Verify next_turn() removes a unique card from the market when the current player already owns it."""
        player = self.game.players[0]
        player.deposit(100)
        tv = TVStation()
        tv.owner = player
        player.deck.append(tv)
        self.assertIn("TV Station", self.game.market.names())
        self.game.next_turn()
        self.assertNotIn("TV Station", self.game.market.names())

    def testGetPurchaseOptionsAffordable(self):
        """Verify get_purchase_options() returns Card objects the current player can afford."""
        player = self.game.players[0]
        options = self.game.get_purchase_options()
        self.assertTrue(
            all(isinstance(c, Card) for c in options), "get_purchase_options must return Card objects, not strings"
        )
        for card in options:
            self.assertLessEqual(card.cost, player.bank)

    def testGetPurchaseOptionsEmpty(self):
        """Verify get_purchase_options() returns an empty list when the current player is broke."""
        player = self.game.players[0]
        player.deduct(player.bank)  # drain to zero
        self.assertEqual(self.game.get_purchase_options(), [])

    def testGetPurchaseOptionsIncludesAffordableLandmarks(self):
        """Verify get_purchase_options() includes landmark upgrades the player can afford."""
        player = self.game.players[0]
        player.deposit(100)
        options = self.game.get_purchase_options()
        names = {c.name for c in options}
        self.assertIn(
            "Train Station", names, "get_purchase_options must include affordable landmarks, not just market cards"
        )

    def testRunSimpleWin(self):
        """Verify run() sets game.winner and exits when a player holds all four upgrades."""
        player = self.game.players[0]
        player.hasTrainStation = True
        player.hasShoppingMall = True
        player.hasAmusementPark = True
        player.hasRadioTower = True
        self.game.run(display=NullDisplay())
        self.assertIs(self.game.winner, player)

    def _run_scripted(self, turns: list[list[bool]], display=None) -> tuple[list[int], list]:
        """Run the game with next_turn replaced by a script; return whose turn each call was, and its display.

        Each script entry is one turn's roll events, as their is_doubles flags (a Radio Tower re-roll
        is two; an empty list is a turn with no roll event). Once the script runs out, whoever's turn
        it is wins, so the game always ends.
        """
        script = iter(turns)
        seats = []
        displays = []

        def scripted_next_turn(display=None):
            seat = self.game.current_player_index
            seats.append(seat)
            displays.append(display)
            rolls = next(script, None)
            if rolls is None:
                winner = self.game.players[seat]
                winner.hasTrainStation = winner.hasShoppingMall = winner.hasAmusementPark = winner.hasRadioTower = True
                rolls = [False]
            name = self.game.players[seat].name
            return [Event(type="bank_status", player=name, value=3)] + [
                Event(type="roll", player=name, value=4, is_doubles=d) for d in rolls
            ]

        with patch.object(self.game, "next_turn", side_effect=scripted_next_turn), patch("builtins.print"):
            self.game.run(display=display)
        return seats, displays

    def _bonus_players(self, display: RecordingDisplay) -> list[str]:
        return [e.player for e in display.events if e.type == "doubles_bonus"]

    def testRunAmusementParkDoublesGivesSamePlayerAnotherTurn(self):
        """Doubles with the Amusement Park: the same player takes the next turn, and the bonus is announced."""
        p0 = self.game.players[0]
        p0.hasAmusementPark = True
        display = RecordingDisplay()
        seats, _ = self._run_scripted([[True]], display)
        self.assertEqual(seats, [0, 0])
        self.assertEqual(self._bonus_players(display), [p0.name])
        self.assertIs(self.game.winner, p0)

    def testRunRendersEveryTurnToItsDisplay(self):
        """Every turn, bonus turns included, is rendered to run()'s display; with none given, to the terminal."""
        self.game.players[0].hasAmusementPark = True
        display = RecordingDisplay()
        _, displays = self._run_scripted([[True]], display)
        self.assertEqual(displays, [display, display])
        self.setUp()
        self.game.players[0].hasAmusementPark = True
        _, displays = self._run_scripted([[True]])
        self.assertEqual(len(displays), 2)
        self.assertTrue(all(isinstance(d, PlainTextDisplay) for d in displays))
        self.assertIs(displays[0], displays[1])

    def testRunTurnWithoutARollGrantsNoBonus(self):
        """A turn that produced no roll event counts as not doubles, on a normal or a bonus turn."""
        self.game.players[0].hasAmusementPark = True
        seats, _ = self._run_scripted([[]])
        self.assertEqual(seats, [0, 1])
        self.setUp()
        self.game.players[0].hasAmusementPark = True
        seats, _ = self._run_scripted([[True], []])
        self.assertEqual(seats, [0, 0, 1])

    def testRunAmusementParkChainsDoublesUntilANonDouble(self):
        """Each further doubles roll grants another turn; the first non-double passes the turn on."""
        self.game.players[0].hasAmusementPark = True
        display = RecordingDisplay()
        seats, _ = self._run_scripted([[True], [True], [False]], display)
        self.assertEqual(seats, [0, 0, 0, 1])
        self.assertEqual(len(self._bonus_players(display)), 2)
        self.assertIs(self.game.winner, self.game.players[1])

    def testRunDoublesWithoutAmusementParkPassesTheTurn(self):
        """Doubles without the Amusement Park are an ordinary roll."""
        display = RecordingDisplay()
        seats, _ = self._run_scripted([[True]], display)
        self.assertEqual(seats, [0, 1])
        self.assertEqual(self._bonus_players(display), [])

    def testRunAmusementParkWithoutDoublesPassesTheTurn(self):
        """Owning the Amusement Park grants nothing on a non-double."""
        self.game.players[0].hasAmusementPark = True
        display = RecordingDisplay()
        seats, _ = self._run_scripted([[False]], display)
        self.assertEqual(seats, [0, 1])
        self.assertEqual(self._bonus_players(display), [])

    def testRunAmusementParkUsesTheFinalRollAfterARadioTowerReroll(self):
        """Only the kept roll counts: doubles that were re-rolled away grant no extra turn, and vice versa."""
        self.game.players[0].hasAmusementPark = True
        seats, _ = self._run_scripted([[True, False]])
        self.assertEqual(seats, [0, 1])
        self.setUp()
        self.game.players[0].hasAmusementPark = True
        seats, _ = self._run_scripted([[False, True]])
        self.assertEqual(seats, [0, 0])


class TestReset(unittest.TestCase):
    """Player.reset() and Game.reset() restore starting state for a rematch."""

    def setUp(self):
        self.game = Game(players=2)

    def test_player_reset_restores_bank(self):
        """reset() brings the player back to 3 coins regardless of how many they had."""
        player = self.game.players[0]
        player.deposit(50)
        player.reset()
        self.assertEqual(player.bank, 3)

    def test_player_reset_restores_starting_deck(self):
        """reset() gives the player a fresh Wheat Field + Bakery deck."""
        player = self.game.players[0]
        player.deposit(100)
        player.buy("Ranch", self.game.market)
        player.buy("Forest", self.game.market)
        player.reset()
        names = [c.name for c in player.deck.deck]
        self.assertCountEqual(names, ["Wheat Field", "Bakery"])

    def test_player_reset_clears_landmarks(self):
        """reset() removes all four landmarks."""
        player = self.game.players[0]
        player.hasTrainStation = True
        player.hasShoppingMall = True
        player.hasAmusementPark = True
        player.hasRadioTower = True
        player.reset()
        self.assertFalse(player.hasTrainStation)
        self.assertFalse(player.hasShoppingMall)
        self.assertFalse(player.hasAmusementPark)
        self.assertFalse(player.hasRadioTower)

    def test_player_reset_preserves_name(self):
        """reset() does not change the player's name."""
        player = self.game.players[0]
        original_name = player.name
        player.reset()
        self.assertEqual(player.name, original_name)

    def test_game_reset_restores_all_players(self):
        """Game.reset() restores every player to starting bank and deck."""
        for p in self.game.players:
            p.deposit(50)
        self.game.reset()
        for p in self.game.players:
            self.assertEqual(p.bank, 3)
            self.assertEqual(len(p.deck.deck), 2)

    def test_game_reset_preserves_player_list(self):
        """Game.reset() keeps the same player objects in the same order."""
        original_players = list(self.game.players)
        self.game.reset()
        self.assertEqual(self.game.players, original_players)

    def test_game_reset_clears_turn_counters(self):
        """Game.reset() zeroes turn_number and clears winner."""
        self.game.turn_number = 17
        self.game.winner = self.game.players[0]
        self.game.reset()
        self.assertEqual(self.game.turn_number, 0)
        self.assertIsNone(self.game.winner)

    def test_game_reset_restores_market(self):
        """Game.reset() gives a fresh market with six copies of each card type."""
        # Drain Wheat Fields from the market
        player = self.game.players[0]
        player.deposit(100)
        for _ in range(6):
            player.buy("Wheat Field", self.game.market)
        self.game.reset()
        market = self.game.get_market_state()
        self.assertEqual(market.get("Wheat Field", 0), 6)


if __name__ == "__main__":
    unittest.main(buffer=True)
