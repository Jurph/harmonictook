#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_players.py — Player creation, bank, dice, buying, and win condition tests

import random
import unittest
from unittest.mock import call, patch

from bots import (
    CoverageBot,
    EVBot,
    FromageBot,
    ImpatientBot,
    KinematicBot,
    MarathonBot,
    ThoughtfulBot,
)
from harmonictook import (
    Bot,
    Game,
    Human,
    PlainTextDisplay,
    Player,
    Seat,
    TextInput,
    ask_roster,
    get_die_roller,
    setPlayers,
)


class _ScriptedSetup(TextInput):
    """A TextInput that answers setup questions from scripts; any unscripted question fails the test."""

    def __init__(self, picks, texts=(), confirms=()):
        self.picks, self.texts, self.confirms = list(picks), list(texts), list(confirms)
        self.menus: list[list] = []  # options offered by each pick_one, in order
        self.confirm_calls: list[tuple] = []  # (prompt, default) of each confirm, in order

    def pick_one(self, options, prompt="Your selection: ", formatter=str):
        self.menus.append(list(options))
        return self.picks.pop(0)

    def confirm(self, prompt, default=None):
        self.confirm_calls.append((prompt, default))
        return self.confirms.pop(0)

    def ask_text(self, prompt):
        return self.texts.pop(0)

    def show_info(self, content):
        pass


class TestPlayerBasics(unittest.TestCase):
    """Tests for Player creation, bank mechanics, and dice-rolling behaviour."""

    def setUp(self):
        self.players = 2
        self.game = Game(players=self.players)
        self.testbot = self.game.players[0]
        self.otherbot = self.game.players[1]

    def testPlayerCreation(self):
        """Verify correct player count, type, name, and starting bank."""
        self.assertEqual(len(self.game.players), self.players)
        self.assertIsInstance(self.testbot, Player)
        self.assertIsInstance(self.testbot, Bot)
        self.assertIsNot(self.testbot, Human)
        self.assertEqual(self.testbot.name, "Robo0")
        self.assertEqual(self.testbot.bank, 3)

    def test_bot_empty_name_auto_filled_from_name_options(self):
        """Bot(name='') gets a random name from Bot.NAME_OPTIONS."""
        bot = Bot(name="")
        self.assertIn(bot.name, Bot.NAME_OPTIONS)
        self.assertNotEqual(bot.name, "")

    def testPlayerBank(self):
        """Verify deposit adds correctly and deduct never goes below zero."""
        self.assertEqual(self.testbot.bank, 3)
        self.testbot.deposit(10)
        self.assertEqual(self.testbot.bank, 13)
        debt = self.testbot.deduct(99)
        self.otherbot.deposit(debt)
        self.assertEqual(self.testbot.bank, 0)
        self.assertEqual(self.otherbot.bank, 16)

    def testPlayerDice(self):
        """Verify chooseDice obeys Train Station, and two-die rolls average to 7."""
        self.assertEqual(self.testbot.chooseDice(), 1)
        self.testbot.deposit(10)
        self.testbot.buy("Train Station", self.game.market)
        self.assertEqual(self.testbot.chooseDice(), 2)
        sum = 0
        for _ in range(100000):
            roll, isDoubles = self.testbot.dieroll()
            sum += roll
        self.assertAlmostEqual(sum / 100000, 7.0, 1)


class TestPlayerBuying(unittest.TestCase):
    """Tests for upgrade purchasing, card swapping, and buy-error handling."""

    def setUp(self):
        self.players = 2
        self.game = Game(players=self.players)
        self.testbot = self.game.players[0]
        self.otherbot = self.game.players[1]
        self.testbot.deposit(100)
        self.otherbot.deposit(100)

    def testInsufficientFunds(self):
        """Verify buy() prints a message and leaves the bank unchanged when the player can't afford the card."""
        testbot = self.testbot
        testbot.deduct(testbot.bank)
        testbot.deposit(1)
        bank_before = testbot.bank
        testbot.buy("Forest", self.game.market)  # costs 3
        self.assertEqual(testbot.bank, bank_before)

    def testBuyNonexistentCard(self):
        """Verify buy() does not crash and leaves the bank unchanged for an unknown card name."""
        testbot = self.testbot
        bank_before = testbot.bank
        testbot.buy("Totally Fake Card", self.game.market)
        self.assertEqual(testbot.bank, bank_before)

    def testPlayerSwap(self):
        """Verify swap() moves cards between players and updates ownership correctly."""
        testbot = self.testbot
        otherbot = self.otherbot
        testbot.buy("Forest", self.game.market)
        otherbot.buy("Ranch", self.game.market)
        forest = next(c for c in testbot.deck.deck if c.name == "Forest")
        ranch = next(c for c in otherbot.deck.deck if c.name == "Ranch")
        testbot.swap(forest, otherbot, ranch)
        testbot_names = [c.name for c in testbot.deck.deck]
        otherbot_names = [c.name for c in otherbot.deck.deck]
        self.assertIn("Ranch", testbot_names)
        self.assertNotIn("Forest", testbot_names)
        self.assertIn("Forest", otherbot_names)
        self.assertNotIn("Ranch", otherbot_names)
        self.assertEqual(ranch.owner, testbot)
        self.assertEqual(forest.owner, otherbot)

    def testCheckRemainingUpgrades(self):
        """Verify checkRemainingUpgrades() shrinks by one each time an upgrade is purchased."""
        testbot = self.testbot
        self.assertEqual(len(testbot.checkRemainingUpgrades()), 4)
        testbot.buy("Train Station", self.game.market)
        self.assertEqual(len(testbot.checkRemainingUpgrades()), 3)
        testbot.buy("Shopping Mall", self.game.market)
        self.assertEqual(len(testbot.checkRemainingUpgrades()), 2)
        testbot.buy("Amusement Park", self.game.market)
        self.assertEqual(len(testbot.checkRemainingUpgrades()), 1)
        testbot.buy("Radio Tower", self.game.market)
        self.assertEqual(len(testbot.checkRemainingUpgrades()), 0)

    def testDeterministicDiceRoll(self):
        """Verify dieroll() uses random.randint: non-equal rolls give sum/no-doubles, equal rolls give doubles."""
        testbot = self.testbot
        testbot.buy("Train Station", self.game.market)
        with patch("harmonictook.random.randint", side_effect=[3, 4]):
            roll, isDoubles = testbot.dieroll()
        self.assertEqual(roll, 7)
        self.assertFalse(isDoubles)
        with patch("harmonictook.random.randint", side_effect=[5, 5]):
            roll, isDoubles = testbot.dieroll()
        self.assertEqual(roll, 10)
        self.assertTrue(isDoubles)


class TestWinCondition(unittest.TestCase):
    """Tests for the isWinner() win detection logic."""

    def setUp(self):
        self.bot = Game(players=2).players[0]
        self.bot.deposit(100)

    def testIsWinner(self):
        """Verify isWinner() returns False with 0–3 upgrades and True only when all four are held."""
        self.assertFalse(self.bot.isWinner())
        self.bot.hasTrainStation = True
        self.assertFalse(self.bot.isWinner())
        self.bot.hasShoppingMall = True
        self.assertFalse(self.bot.isWinner())
        self.bot.hasAmusementPark = True
        self.assertFalse(self.bot.isWinner())
        self.bot.hasRadioTower = True
        self.assertTrue(self.bot.isWinner())


class TestSetPlayers(unittest.TestCase):
    """Tests for setPlayers() covering all three dispatch branches."""

    def testCountsSeatHumansFirstThenThoughtfulBots(self):
        """humans= and bots= seat the humans first as Player1.., then ThoughtfulBots as Robo0.., up to four."""
        cases = {
            (0, 2): [(ThoughtfulBot, "Robo0"), (ThoughtfulBot, "Robo1")],
            (1, 1): [(Human, "Player1"), (ThoughtfulBot, "Robo0")],
            (2, 2): [(Human, "Player1"), (Human, "Player2"), (ThoughtfulBot, "Robo0"), (ThoughtfulBot, "Robo1")],
        }
        for (humans, bots), expected in cases.items():
            with self.subTest(humans=humans, bots=bots):
                result = setPlayers(humans=humans, bots=bots, prompter=PlainTextDisplay())
                self.assertEqual([(type(p), p.name) for p in result], expected)

    def testSetPlayersRejectsTablesOutsideTwoToFour(self):
        """setPlayers() raises instead of quietly padding or trimming the table, and says how many it got."""
        cases = {
            "bots=1": (lambda: setPlayers(bots=1), 1),
            "humans=1": (lambda: setPlayers(humans=1, prompter=PlainTextDisplay()), 1),
            "humans=3, bots=2": (lambda: setPlayers(humans=3, bots=2, prompter=PlainTextDisplay()), 5),
            "players=1": (lambda: setPlayers(1), 1),
            "players=5": (lambda: setPlayers(5), 5),
            "one-seat roster": (lambda: setPlayers(roster=[Seat("easy")]), 1),
        }
        for label, (build, count) in cases.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, rf"\b{count}\b"):
                build()

    def testSetPlayersIntBounds(self):
        """setPlayers(2) and setPlayers(4) build tables of exactly that size."""
        self.assertEqual(len(setPlayers(2)), 2)
        self.assertEqual(len(setPlayers(4)), 4)

    def testSetPlayersUnexpectedType(self):
        """setPlayers(3.14) raises ValueError naming the type it was given."""
        with self.assertRaisesRegex(ValueError, "float"):
            setPlayers(3.14)  # pyright: ignore[reportArgumentType] -- testing the runtime check

    def testSetPlayersWithNothingToBuildFromRaises(self):
        """setPlayers() never falls back to asking questions; with no roster or counts it raises."""
        with self.assertRaises(ValueError):
            setPlayers()

    def testEachSeatKindDrawsFromItsOwnPool(self):
        """Each bot seat draws its class at random from that difficulty's pool, with its weights.

        The draw stays random; the test only watches what each seat asks random for.
        """
        with patch.object(random, "choice", wraps=random.choice) as choice, patch.object(
            random, "choices", wraps=random.choices
        ) as choices:
            players = setPlayers(roster=[Seat("hard"), Seat("medium"), Seat("easy"), Seat("surprise")])
        hard = [FromageBot, ImpatientBot]
        medium = [MarathonBot, EVBot, ThoughtfulBot]
        easy = [CoverageBot, Bot]
        surprise = [ThoughtfulBot, MarathonBot, ImpatientBot, EVBot, CoverageBot, FromageBot, KinematicBot]
        self.assertEqual(choices.call_args_list, [call(hard, weights=[50, 50]), call(easy, weights=[75, 25])])
        # Bots also draw their own names with random.choice; keep only the class draws.
        class_draws = [c for c in choice.call_args_list if all(isinstance(x, type) for x in c.args[0])]
        self.assertEqual(class_draws, [call(medium), call(surprise)])
        self.assertEqual(len(players), 4)
        for player, pool in zip(players, (hard, medium, easy, surprise)):
            self.assertIn(type(player), pool)

    def testRosterBuildsEachSeatKind(self):
        """Each seat kind becomes a player of the matching difficulty, in seat order, keeping chosen names."""
        players = setPlayers(
            roster=[Seat("human", "Alice"), Seat("hard"), Seat("medium", "Zed"), Seat("easy")],
            prompter=PlainTextDisplay(),
        )
        self.assertIs(type(players[0]), Human)
        self.assertEqual(players[0].name, "Alice")
        self.assertIn(type(players[1]), (FromageBot, ImpatientBot))
        self.assertIn(type(players[2]), (MarathonBot, EVBot, ThoughtfulBot))
        self.assertEqual(players[2].name, "Zed")
        self.assertIn(type(players[3]), (CoverageBot, Bot))

    def testRosterBlankNamesBecomeAutomatic(self):
        """A blank human name becomes PlayerN (its seat number); a blank bot name lets the bot pick one."""
        players = setPlayers(roster=[Seat("surprise"), Seat("human")], prompter=PlainTextDisplay())
        self.assertIn(
            type(players[0]), (ThoughtfulBot, MarathonBot, ImpatientBot, EVBot, CoverageBot, FromageBot, KinematicBot)
        )
        self.assertTrue(players[0].name)
        self.assertEqual(players[1].name, "Player2")

    def testRosterOutsideTwoToFourRaises(self):
        """A roster of 1 or 5 seats is rejected like the counts are."""
        for size in (1, 5):
            with self.subTest(size=size), self.assertRaises(ValueError):
                setPlayers(roster=[Seat("easy")] * size)

    def testDierollDefensivePath(self):
        """Verify dieroll() raises ValueError when chooseDice() returns an unexpected value."""
        bot = Bot(name="WeirdDice")
        with patch.object(bot, "chooseDice", return_value=99):
            with self.assertRaises(ValueError):
                bot.dieroll()

    def testGetDieRollerValueError(self):
        """Verify get_die_roller() raises ValueError when no player has isrollingdice set."""
        bot1 = Bot(name="A")
        bot2 = Bot(name="B")
        # Neither player has isrollingdice = True (default is False)
        with self.assertRaises(ValueError):
            get_die_roller([bot1, bot2])

    def testGetDieRollerEmptyList(self):
        """Verify get_die_roller() raises ValueError on an empty player list."""
        with self.assertRaises(ValueError):
            get_die_roller([])


class TestAskRoster(unittest.TestCase):
    """ask_roster(): the interactive setup questions, answered by a scripted TextInput."""

    def testHumanAndBotWithDefaultBotNames(self):
        """Humans are asked their name; declining custom bot names leaves bot names blank."""
        setup = _ScriptedSetup(picks=["Human", "Easy", "No more players"], texts=["Alice"], confirms=[False])
        self.assertEqual(ask_roster(setup), [Seat("human", "Alice"), Seat("easy")])
        self.assertEqual(len(setup.confirm_calls), 1)
        self.assertIs(setup.confirm_calls[0][1], False, "bot-names question should default to No")

    def testNoMorePlayersOfferedOnlyOnceTwoSeatsAreFilled(self):
        setup = _ScriptedSetup(picks=["Easy", "Hard", "No more players"], confirms=[False])
        ask_roster(setup)
        self.assertEqual(["No more players" in menu for menu in setup.menus], [False, False, True])

    def testStopsAskingAtFourSeats(self):
        setup = _ScriptedSetup(picks=["Easy"] * 4, confirms=[False])
        self.assertEqual(len(ask_roster(setup)), 4)
        self.assertEqual(len(setup.menus), 4)

    def testCustomBotNamesAskedInSeatOrderAfterSeating(self):
        """Saying yes names each bot seat in order; a blank answer keeps that bot's name automatic."""
        setup = _ScriptedSetup(
            picks=["Hard", "Human", "Medium", "No more players"], texts=["Bob", "Zed", ""], confirms=[True]
        )
        self.assertEqual(ask_roster(setup), [Seat("hard", "Zed"), Seat("human", "Bob"), Seat("medium")])

    def testAllHumanTableIsNotAskedAboutBotNames(self):
        setup = _ScriptedSetup(picks=["Human", "Human", "No more players"], texts=["Ann", "Ben"])
        self.assertEqual(ask_roster(setup), [Seat("human", "Ann"), Seat("human", "Ben")])
        self.assertEqual(setup.confirm_calls, [])


if __name__ == "__main__":
    unittest.main(buffer=True)
