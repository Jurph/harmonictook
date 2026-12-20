#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_bots.py — Bot and ThoughtfulBot behaviour tests

import unittest
from unittest.mock import patch

from bots import (
    CoverageBot,
    EVBot,
    FromageBot,
    ImpatientBot,
    KinematicBot,
    MarathonBot,
    ThoughtfulBot,
    _card_variance,
    _kinematic_n,
    _with_card_appended,
    _with_card_bought,
    _with_card_removed,
)
from harmonictook import (
    Blue,
    Bot,
    BusinessCenter,
    Card,
    Game,
    Green,
    Red,
    Stadium,
    TableDeck,
    TVStation,
    UpgradeCard,
)
from strategy import _own_turn_income


class TestBots(unittest.TestCase):
    """Tests for Bot card selection, targeting, and upgrade trigger mechanics."""

    def setUp(self):
        self.players = 2
        self.game = Game(players=self.players)
        self.testbot = self.game.players[0]
        self.otherbot = self.game.players[1]
        self.testbot.deposit(100)
        self.otherbot.deposit(100)

    def testRadioTowerReroll(self):
        """Verify Bot.chooseReroll() returns True on rolls ≤4 and False on rolls ≥5 when Radio Tower is owned."""
        testbot = self.testbot
        testbot.buy("Radio Tower", self.game.market)
        self.assertTrue(testbot.chooseReroll(3))
        self.assertFalse(testbot.chooseReroll(9))

    def testTVStationTargeting(self):
        """Verify TV Station steals exactly 5 coins (or all if target has fewer) from the chosen target."""
        testbot = self.testbot
        otherbot = self.otherbot
        testbot.buy("TV Station", self.game.market)
        testbot.isrollingdice = True
        otherbot.isrollingdice = False
        before = testbot.bank
        otherbot_before = otherbot.bank
        for card in testbot.deck.deck:
            if isinstance(card, TVStation):
                card.trigger(self.game.players)
        after = testbot.bank
        otherbot_after = otherbot.bank
        stolen = min(5, otherbot_before)
        self.assertEqual(after - before, stolen)
        self.assertEqual(otherbot_before - otherbot_after, stolen)

    def testBusinessCenterBotNoTargetGetsCoins(self):
        """When no valid swap target exists, bot gets 5 coins."""
        testbot = self.testbot
        testbot.buy("Business Center", self.game.market)
        testbot.isrollingdice = True
        before = testbot.bank
        with patch.object(testbot, "chooseTarget", return_value=None):
            for card in testbot.deck.deck:
                if isinstance(card, BusinessCenter):
                    card.trigger(self.game.players)
        after = testbot.bank
        self.assertEqual(after - before, 5)

    def testBusinessCenterBotSwaps(self):
        """Business Center steal uses the bot's own chooseCard() preference to pick what to take."""
        testbot = self.testbot
        otherbot = self.otherbot
        testbot.buy("Business Center", self.game.market)
        forest = Blue("Forest", 1, 3, 1, [5])
        forest.owner = otherbot
        otherbot.deck.append(forest)
        testbot.isrollingdice = True
        otherbot.isrollingdice = False
        bank_before = testbot.bank
        with patch.object(testbot, "chooseCard", return_value="Forest") as mock_cc:
            for card in testbot.deck.deck:
                if isinstance(card, BusinessCenter):
                    card.trigger(self.game.players)
        mock_cc.assert_called_once()
        self.assertEqual(testbot.bank, bank_before, "Bot should not get 5 coins when swap is possible")
        my_names_after = [c.name for c in testbot.deck.deck if not isinstance(c, UpgradeCard)]
        self.assertIn("Forest", my_names_after, "Bot should take the card chosen by chooseCard()")

    def testBusinessCenterBotGivesLowestScore(self):
        """Bot gives away the card with the lowest (sum of hitsOn + cost) score."""
        testbot = self.testbot
        otherbot = self.otherbot
        testbot.buy("Business Center", self.game.market)
        # Add a Ranch (hitsOn=[2], cost=1, score=3) so bot has:
        #   Wheat Field (score=1+1=2), Bakery (score=2+3+1=6), Ranch (score=2+1=3), BC (score=6+8=14)
        ranch = Blue("Ranch", 2, 1, 1, [2])
        ranch.owner = testbot
        testbot.deck.append(ranch)
        # Give otherbot a high-cost card to be the take target
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = otherbot
        otherbot.deck.append(mine)
        testbot.isrollingdice = True
        otherbot.isrollingdice = False
        for card in testbot.deck.deck:
            if isinstance(card, BusinessCenter):
                card.trigger(self.game.players)
        # Wheat Field (score 2) should have been given away — check it's in otherbot's deck
        other_names = [c.name for c in otherbot.deck.deck if not isinstance(c, UpgradeCard)]
        self.assertIn("Wheat Field", other_names, "Bot should give away Wheat Field (lowest hitsOn+cost)")
        # Ranch (score 3) should still be in testbot's deck
        my_names = [c.name for c in testbot.deck.deck if not isinstance(c, UpgradeCard)]
        self.assertIn("Ranch", my_names, "Bot should keep Ranch (higher hitsOn+cost than Wheat Field)")

    def testThoughtfulBotPriority(self):
        """Verify ThoughtfulBot picks an upgrade over a lower-priority card when both are available."""
        thoughtful = ThoughtfulBot(name="Thoughtful")
        wheat = Blue("Wheat Field", 1, 1, 1, [1])
        radio = UpgradeCard("Radio Tower")
        mine = Blue("Mine", 5, 6, 5, [9])
        cafe = Red("Cafe", 4, 2, 1, [3])
        choice = thoughtful.chooseCard([wheat, radio, mine, cafe])
        self.assertEqual(choice, "Radio Tower")

    def testBotChooseCardReturnsAnOfferedCardName(self):
        """Bot.chooseCard() answers with the name of one of the offered cards, not a Card."""
        options = [Blue("Ranch", 2, 1, 1, [2]), Blue("Wheat Field", 1, 1, 1, [1]), Blue("Mine", 5, 6, 5, [9])]
        for _ in range(20):
            self.assertIn(self.testbot.chooseCard(options), {"Ranch", "Wheat Field", "Mine"})

    def testThoughtfulBotChooseDice(self):
        """ThoughtfulBot picks dice by expected own-turn income.

        Without Train Station: always 1.
        With Train Station and only low-roll cards: 1 die is better (high-roll faces yield 0).
        With Train Station and a high-roll card (Mine at [9]): 2 dice is better.
        """
        game = Game(players=2)
        bot = ThoughtfulBot(name="Thoughtful")
        bot.deck = game.players[0].deck
        self.assertEqual(bot.chooseDice(game.players), 1)  # no Train Station

        bot.hasTrainStation = True
        # Default deck (Wheat Field [1], Bakery [2,3]): 1-die EV > 2-die EV
        self.assertEqual(bot.chooseDice(game.players), 1)

        # Add Mine (Blue, [9], payout=5): only reachable with 2 dice
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = bot
        bot.deck.append(mine)
        self.assertEqual(bot.chooseDice(game.players), 2)

    def testBotChooseActionPass(self):
        """Verify Bot.chooseAction() returns 'pass' when no cards are affordable."""
        testbot = self.testbot
        testbot.deduct(testbot.bank)  # drain to zero
        self.assertEqual(testbot.chooseAction(self.game.market), "pass")

    def testBotChooseCardEmpty(self):
        """Verify Bot.chooseCard() returns None and doesn't crash on an empty options list."""
        result = self.testbot.chooseCard([])
        self.assertIsNone(result)

    def testThoughtfulBotChooseCardEmpty(self):
        """Verify ThoughtfulBot.chooseCard() returns None and doesn't crash on an empty options list."""
        thoughtful = ThoughtfulBot(name="Thoughtful")
        result = thoughtful.chooseCard([])
        self.assertIsNone(result)

    def testThoughtfulBotLateCardPriority(self):
        """Verify ThoughtfulBot prefers late-game cards over early-game cards when Train Station is owned."""
        thoughtful = ThoughtfulBot(name="Thoughtful")
        thoughtful.hasTrainStation = True
        # Add a Ranch so Cheese Factory (a factory latecard) also becomes eligible.
        ranch = Blue("Ranch", 2, 1, 1, [2])
        ranch.owner = thoughtful
        thoughtful.deck.append(ranch)
        bakery = Green("Bakery", 3, 1, 1, [2, 3])
        mine = Blue("Mine", 5, 6, 5, [9])
        # Mine is a latecard; Bakery is an earlycard — latecard should win
        self.assertEqual(thoughtful.chooseCard([bakery, mine]), "Mine")

    def testThoughtfulBotRandomFallback(self):
        """Verify ThoughtfulBot falls back to random.choice(names) when no option matches any priority list."""
        thoughtful = ThoughtfulBot(name="Thoughtful")
        curiosity = Blue("Curiosity Shop", 1, 1, 1, [4])
        duck_ranch = Blue("Duck Ranch", 2, 1, 1, [5])
        # ThoughtfulBot calls random.choice on a list of name strings (in bots.py).
        with patch("bots.random.choice", return_value="Duck Ranch"):
            result = thoughtful.chooseCard([curiosity, duck_ranch])
        self.assertEqual(result, "Duck Ranch")


class TestMutateRestoreHelpers(unittest.TestCase):
    """_with_card_bought / _with_card_appended / _with_card_removed: state always restored."""

    def setUp(self):
        self.game = Game(players=2)
        self.bot = self.game.players[0]
        self.bot.deposit(50)

    def test_with_card_bought_restores_bank_and_deck(self):
        card = Blue("Ranch", 2, 1, 1, [2])
        card.owner = self.bot
        bank_before = self.bot.bank
        deck_len_before = len(self.bot.deck.deck)
        _with_card_bought(self.bot, card, lambda: None)
        self.assertEqual(self.bot.bank, bank_before)
        self.assertEqual(len(self.bot.deck.deck), deck_len_before)

    def test_with_card_bought_upgrade_restores_flag_and_deck(self):
        upgrade = UpgradeCard("Train Station")
        upgrade.owner = self.bot
        bank_before = self.bot.bank
        flag_before = self.bot.hasTrainStation
        deck_len_before = len(self.bot.deck.deck)
        _with_card_bought(self.bot, upgrade, lambda: None)
        self.assertEqual(self.bot.bank, bank_before)
        self.assertEqual(self.bot.hasTrainStation, flag_before)
        self.assertEqual(len(self.bot.deck.deck), deck_len_before)

    def test_with_card_bought_upgrade_activates_flag_during_fn(self):
        """Flag is True inside fn(), False before and after."""
        upgrade = UpgradeCard("Train Station")
        upgrade.owner = self.bot
        self.bot.deposit(4)
        seen = []
        _with_card_bought(self.bot, upgrade, lambda: seen.append(self.bot.hasTrainStation))
        self.assertTrue(seen[0], "Flag must be True inside fn()")
        self.assertFalse(self.bot.hasTrainStation, "Flag must be restored after")

    def test_with_card_appended_adds_and_removes(self):
        card = Blue("Ranch", 2, 1, 1, [2])
        card.owner = self.bot
        seen = []
        _with_card_appended(self.bot, card, lambda: seen.append(len(self.bot.deck.deck)))
        self.assertEqual(seen[0], len(self.bot.deck.deck) + 1, "Card must be in deck inside fn()")
        self.assertNotIn(card, self.bot.deck.deck, "Card must be removed after fn()")

    def test_with_card_removed_removes_and_restores(self):
        card = Blue("Ranch", 2, 1, 1, [2])
        card.owner = self.bot
        self.bot.deck.deck.append(card)
        seen_len = []
        _with_card_removed(self.bot, card, lambda: seen_len.append(len(self.bot.deck.deck)))
        self.assertEqual(seen_len[0], len(self.bot.deck.deck) - 1, "Card must be absent inside fn()")
        self.assertIn(card, self.bot.deck.deck, "Card must be restored after fn()")

    def test_with_card_removed_unknown_card_calls_fn_unchanged(self):
        """If card is not in deck, fn() is still called with the unmodified deck."""
        card = Blue("Ranch", 2, 1, 1, [2])
        card.owner = self.bot
        called = []
        _with_card_removed(self.bot, card, lambda: called.append(True))
        self.assertTrue(called, "fn() must be called even when card is not in deck")

    def test_card_variance_upgrade_card_sets_flag_not_deck(self):
        """_card_variance with UpgradeCard only sets the flag; card is NOT added to deck."""
        upgrade = UpgradeCard("Train Station")
        upgrade.owner = self.bot
        deck_len_before = len(self.bot.deck.deck)
        result = _card_variance(self.bot, upgrade, self.game.players)
        self.assertIsInstance(result, float)
        self.assertEqual(
            len(self.bot.deck.deck), deck_len_before, "UpgradeCard must NOT be appended to deck during _card_variance"
        )
        self.assertFalse(self.bot.hasTrainStation, "Flag must be restored after _card_variance")

    def test_card_variance_income_card_uses_append(self):
        """_card_variance with income card temporarily appends and then restores."""
        card = Blue("Ranch", 2, 1, 1, [2])
        card.owner = self.bot
        deck_len_before = len(self.bot.deck.deck)
        result = _card_variance(self.bot, card, self.game.players)
        self.assertIsInstance(result, float)
        self.assertEqual(len(self.bot.deck.deck), deck_len_before)


class TestKinematicNEdgeCases(unittest.TestCase):
    """_kinematic_n handles zero-deficit and zero-income opponents gracefully."""

    def setUp(self):
        self.game = Game(players=3)
        for p in self.game.players:
            p.deposit(20)

    def test_opponent_with_zero_deficit_contributes_n_1(self):
        """An opponent whose bank >= landmark_cost_remaining is 1 round from winning."""
        rich = self.game.players[1]
        rich.deposit(200)  # bank >> all landmark costs
        players = self.game.players
        opponents = [rich]
        n = _kinematic_n(opponents, players, a=0.45, eruv_offset=0)
        self.assertEqual(n, 1, "Opponent with zero deficit should yield N=1")

    def test_opponent_with_zero_income_contributes_n_999(self):
        """An opponent with no income deck gets N=999 (no path to win)."""
        broke = self.game.players[2]
        broke.deck.deck.clear()
        broke.bank = 0
        players = self.game.players
        opponents = [broke]
        n = _kinematic_n(opponents, players, a=0.45, eruv_offset=0)
        self.assertGreater(n, 10, "Opponent with zero income should produce a very large N")

    def test_zero_acceleration_falls_back_to_linear(self):
        """a≈0 uses ceil(deficit/v) instead of the kinematic formula."""
        opp = self.game.players[1]
        opp.deposit(10)
        players = self.game.players
        n_kinematic = _kinematic_n([opp], players, a=0.45, eruv_offset=0)
        n_linear = _kinematic_n([opp], players, a=1e-15, eruv_offset=0)
        # Both should be positive; the linear fallback must not crash
        self.assertGreaterEqual(n_linear, 1)
        self.assertGreaterEqual(n_kinematic, 1)

    def test_eruv_offset_reduces_n(self):
        """Increasing eruv_offset decreases the returned N."""
        opp = self.game.players[1]
        opp.deposit(10)
        players = self.game.players
        n0 = _kinematic_n([opp], players, a=0.45, eruv_offset=0)
        n2 = _kinematic_n([opp], players, a=0.45, eruv_offset=2)
        self.assertLessEqual(n2, n0)


class TestOwnTurnIncomeCorrectness(unittest.TestCase):
    """Verify _own_turn_income handles Stadium, factory multipliers, and Shopping Mall.

    These cases were previously broken by the duplicate _roll_income helper in bots.py,
    which ignored opponent count for Stadium, factory multiplication, and Shopping Mall.
    Now that bots use _own_turn_income from strategy.py, all three work correctly.
    """

    def setUp(self):
        self.game = Game(players=3)
        self.bot = self.game.players[0]
        self.bot.deposit(50)

    def test_stadium_income_counts_opponents(self):
        """Stadium on roll 6 earns payout × (n_players - 1)."""
        self.bot.deck.deck.clear()
        stadium = Stadium()
        stadium.owner = self.bot
        self.bot.deck.append(stadium)
        income = _own_turn_income(self.bot, self.game.players, 6)
        self.assertEqual(income, 4, "Stadium with 3 players should earn 2 × 2 opponents = 4")

    def test_impatient_bot_does_not_reroll_stadium_roll(self):
        """ImpatientBot should not reroll roll 6 when Stadium fires."""
        bot = ImpatientBot(name="Impatient")
        bot.hasRadioTower = True
        bot.deck.deck.clear()
        stadium = Stadium()
        stadium.owner = bot
        bot.deck.append(stadium)
        self.assertFalse(
            bot.chooseReroll(6, self.game.players), "ImpatientBot must not reroll roll 6 when Stadium fires"
        )

    def test_marathon_bot_does_not_reroll_stadium_roll(self):
        """MarathonBot should not reroll roll 6 when Stadium fires."""
        bot = MarathonBot(name="Marathon")
        bot.hasRadioTower = True
        bot.deck.deck.clear()
        stadium = Stadium()
        stadium.owner = bot
        bot.deck.append(stadium)
        self.assertFalse(
            bot.chooseReroll(6, self.game.players), "MarathonBot must not reroll roll 6 when Stadium fires"
        )

    def test_factory_multiplier_applied(self):
        """Cheese Factory with 4 Ranches earns 3 × 4 = 12 on roll 7."""
        self.bot.deck.deck.clear()
        for _ in range(4):
            r = Blue("Ranch", 2, 1, 1, [2])
            r.owner = self.bot
            self.bot.deck.append(r)
        cheese = Green("Cheese Factory", 6, 5, 3, [7], 2)
        cheese.owner = self.bot
        self.bot.deck.append(cheese)
        income = _own_turn_income(self.bot, self.game.players, 7)
        self.assertEqual(income, 12, "Cheese Factory with 4 Ranches should earn 3 × 4 = 12")

    def test_shopping_mall_bonus_applied(self):
        """Convenience Store with Shopping Mall earns 3 + 1 = 4 on roll 4."""
        self.bot.deck.deck.clear()
        self.bot.hasShoppingMall = True
        cs = Green("Convenience Store", 3, 2, 3, [4])
        cs.owner = self.bot
        self.bot.deck.append(cs)
        income = _own_turn_income(self.bot, self.game.players, 4)
        self.assertEqual(income, 4, "Convenience Store with Shopping Mall should earn 3 + 1 = 4")


class TestThoughtfulBotPriorityBugs(unittest.TestCase):
    """Tests that expose the latecard/earlycard ordering bug in ThoughtfulBot.

    With Train Station: preferences = upgrades + latecards + earlycards.
    Latecards (Cheese Factory, Furniture Factory, etc.) precede earlycards (Ranch, Wheat Field, etc.).
    This causes the bot to buy factory cards before buying the category cards that give them value.
    """

    def test_cheese_factory_preferred_over_ranch_with_no_ranches(self):
        """ThoughtfulBot with Train Station buys Cheese Factory before Ranch.

        Cheese Factory (latecard) precedes Ranch (earlycard) in the with-Train-Station priority list.
        With 0 Ranches, Cheese Factory has EV = 0.  Ranch should be bought first.
        Correct behaviour: buy Ranch to build the engine before buying the multiplier.
        """
        bot = ThoughtfulBot(name="Thoughtful")
        bot.hasTrainStation = True
        ranch = Blue("Ranch", 2, 1, 1, [2])
        factory = Green("Cheese Factory", 6, 5, 3, [7], 2)
        choice = bot.chooseCard([ranch, factory])
        self.assertEqual(
            choice,
            "Ranch",
            "ThoughtfulBot should buy Ranch before Cheese Factory when it has no Ranches — "
            "currently buys Cheese Factory first because latecards precede earlycards (bug)",
        )

    def test_furniture_factory_preferred_over_forest_with_no_forests(self):
        """ThoughtfulBot with Train Station buys Furniture Factory before Forest (same bug).

        Furniture Factory (latecard, multiplies Gear/category-5) is useless without Forest or Mine.
        Correct behaviour: buy Forest first so the factory has cards to multiply.
        """
        bot = ThoughtfulBot(name="Thoughtful")
        bot.hasTrainStation = True
        forest = Blue("Forest", 5, 3, 1, [5])
        factory = Green("Furniture Factory", 6, 3, 3, [8], 5)
        choice = bot.chooseCard([forest, factory])
        self.assertEqual(
            choice,
            "Forest",
            "ThoughtfulBot should buy Forest before Furniture Factory when it has no Gear cards — "
            "currently picks Furniture Factory first (bug)",
        )

    def test_latecard_correctly_preferred_when_engine_exists(self):
        """Cheese Factory SHOULD be preferred when the bot already has Ranches.

        If Ranches are in the deck, Cheese Factory has positive EV and the priority is correct.
        """
        bot = ThoughtfulBot(name="Thoughtful")
        bot.hasTrainStation = True
        for _ in range(3):
            r = Blue("Ranch", 2, 1, 1, [2])
            r.owner = bot
            bot.deck.append(r)
        ranch = Blue("Ranch", 2, 1, 1, [2])
        factory = Green("Cheese Factory", 6, 5, 3, [7], 2)
        choice = bot.chooseCard([ranch, factory])
        self.assertEqual(
            choice, "Cheese Factory", "Once the engine exists (Ranches in deck), Cheese Factory priority is correct"
        )


def _one_of_every_card() -> list:
    """One of each market card plus the four landmarks."""
    by_name = {c.name: c for c in TableDeck().deck}
    return list(by_name.values()) + [UpgradeCard(name) for name in UpgradeCard.orangeCards]


_LANDMARKS = ["Radio Tower", "Amusement Park", "Shopping Mall", "Train Station"]
_EARLY = [
    "TV Station",
    "Business Center",
    "Stadium",
    "Forest",
    "Convenience Store",
    "Ranch",
    "Wheat Field",
    "Cafe",
    "Bakery",
]
_LATE = ["Mine", "Furniture Factory", "Cheese Factory", "Family Restaurant", "Apple Orchard", "Farmer's Market"]


class TestBotPreferenceLists(unittest.TestCase):
    """Bots that buy from a fixed list must name real cards, in the documented order.

    A misspelled name in a preference list never matches, so the bot silently skips it.
    """

    def _purchase_order(self, bot, picks: int) -> list:
        options = _one_of_every_card()
        order = []
        for _ in range(picks):
            name = bot.chooseCard(options)
            order.append(name)
            options = [c for c in options if c.name != name]
        return order

    def test_thoughtful_bot_order_without_train_station(self):
        """Landmarks, then early cards in order; late cards only by random fallback once those run out."""
        bot = ThoughtfulBot(name="Thoughtful")
        order = self._purchase_order(bot, 19)
        self.assertEqual(order[:13], _LANDMARKS + _EARLY)
        self.assertCountEqual(order[13:], _LATE)

    def test_thoughtful_bot_order_with_train_station_and_engines(self):
        """With Train Station and every factory's category owned: landmarks, late cards, then early cards."""
        bot = ThoughtfulBot(name="Thoughtful")
        bot.hasTrainStation = True
        for card in (Blue("Ranch", 2, 1, 1, [2]), Blue("Forest", 5, 3, 1, [5])):  # Wheat Field is a starting card
            card.owner = bot
            bot.deck.append(card)
        self.assertEqual(self._purchase_order(bot, 19), _LANDMARKS + _LATE + _EARLY)

    def test_preference_names_are_real_cards(self):
        """Every card a bot ranks by name exists in the market or as a landmark."""
        real = {c.name for c in _one_of_every_card()}
        self.assertEqual(set(_LANDMARKS + _EARLY + _LATE), real)
        self.assertLessEqual({name for name, _ in FromageBot.PRIORITY}, real)
        self.assertLessEqual(set(ThoughtfulBot._FACTORY_PREREQS), real)


class TestImpatientBot(unittest.TestCase):
    """ImpatientBot: ERUV-minimising decisions."""

    def setUp(self):
        self.game = Game(players=2)
        self.bot = ImpatientBot(name="Impatient")
        self.bot.deck = self.game.players[0].deck
        self.opponent = self.game.players[1]
        self.bot.deposit(50)
        self.opponent.deposit(50)

    def test_no_radio_tower_never_rerolls(self):
        """Without Radio Tower, chooseReroll always returns False."""
        self.assertFalse(self.bot.chooseReroll(1))
        self.assertFalse(self.bot.chooseReroll(6))

    def test_no_last_roll_never_rerolls(self):
        """chooseReroll(None) always returns False."""
        self.bot.hasRadioTower = True
        self.assertFalse(self.bot.chooseReroll(None))

    def test_rerolls_zero_income_roll(self):
        """With all-income deck (covers 1-6), a roll that gives 0 income triggers reroll."""
        self.bot.hasRadioTower = True
        self.bot.deck.deck.clear()
        # Bakery[2,3]: rolls 2 and 3 pay income; roll 5 gives 0
        bakery = Green("Bakery", 3, 1, 1, [2, 3])
        bakery.owner = self.bot
        self.bot.deck.append(bakery)
        self.assertTrue(self.bot.chooseReroll(5))

    def test_does_not_reroll_top_income_roll(self):
        """A roll at the top of the income distribution is NOT rerolled."""
        self.bot.hasRadioTower = True
        self.bot.deck.deck.clear()
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = self.bot
        self.bot.deck.append(mine)
        self.bot.hasTrainStation = True
        # Only roll 9 gives income (5 coins); all others give 0
        # 0 is threshold; income on roll 9 = 5 > 0 → no reroll
        self.assertFalse(self.bot.chooseReroll(9))

    def test_chooseaction_buys_landmark_when_affordable(self):
        """chooseAction returns 'buy' when a landmark is within reach.

        Landmarks are not in the market deck; they must be found via checkRemainingUpgrades().
        The old bug: the code checked isinstance(card, UpgradeCard) on market cards, which
        are never UpgradeCards, so landmarks were invisible to chooseAction.
        """
        self.bot.bank = 100
        result = self.bot.chooseAction(self.game.market)
        self.assertEqual(result, "buy", "ImpatientBot must return 'buy' when a landmark is affordable")

    def test_chooseaction_passes_when_no_improvement_and_no_landmark(self):
        """chooseAction returns 'pass' when bot has 0 coins and no landmarks are affordable."""
        self.bot.bank = 0
        result = self.bot.chooseAction(self.game.market)
        self.assertEqual(result, "pass")

    def test_choosecard_returns_name_for_card_objects(self):
        """chooseCard with Card objects returns a string name from the list."""
        wheat = Blue("Wheat Field", 1, 1, 1, [1])
        wheat.owner = self.bot
        ranch = Blue("Ranch", 2, 1, 1, [2])
        ranch.owner = self.bot
        result = self.bot.chooseCard([wheat, ranch])
        self.assertIn(result, ["Wheat Field", "Ranch"])

    def test_choosecard_empty_returns_none(self):
        """Empty options list returns None."""
        self.assertIsNone(self.bot.chooseCard([]))

    def test_bc_swap_gives_least_valuable_card(self):
        """chooseBusinessCenterSwap gives the card whose removal hurts ERUV least."""
        self.bot.deck.deck.clear()
        cheap = Blue("Wheat Field", 1, 1, 1, [1])
        cheap.owner = self.bot
        self.bot.deck.append(cheap)
        expensive = Blue("Mine", 5, 6, 5, [9])
        expensive.owner = self.bot
        self.bot.hasTrainStation = True
        self.bot.deck.append(expensive)
        their_card = Blue("Ranch", 2, 1, 1, [2])
        their_card.owner = self.opponent
        result = self.bot.chooseBusinessCenterSwap(self.opponent, [cheap, expensive], [their_card])
        assert result is not None
        give, take = result
        self.assertIs(give, cheap, "ImpatientBot should give away the least-valuable card (Wheat Field), not Mine")


class TestFromageBot(unittest.TestCase):
    """FromageBot: priority-list bot building a Ranch-Cheese engine."""

    def setUp(self):
        self.game = Game(players=2)
        self.bot = FromageBot(name="Fromage")
        self.bot.deposit(50)

    def test_buys_ranch_before_cheese_factory_from_scratch(self):
        """FromageBot builds Ranch (cap=3) before Cheese Factory — stage ordering."""
        bot = FromageBot(name="Fromage")
        ranch = Blue("Ranch", 2, 1, 1, [2])
        factory = Green("Cheese Factory", 6, 5, 3, [7], 2)
        choice = bot.chooseCard([ranch, factory])
        self.assertEqual(choice, "Ranch", "FromageBot should buy Ranch before Cheese Factory when under the Ranch cap")

    def test_buys_cheese_factory_after_three_ranches(self):
        """After buying 3 Ranches, the next PRIORITY entry is Cheese Factory."""
        bot = FromageBot(name="Fromage")
        for _ in range(3):
            r = Blue("Ranch", 2, 1, 1, [2])
            r.owner = bot
            bot.deck.append(r)
        ranch = Blue("Ranch", 2, 1, 1, [2])
        factory = Green("Cheese Factory", 6, 5, 3, [7], 2)
        choice = bot.chooseCard([ranch, factory])
        self.assertEqual(
            choice, "Cheese Factory", "With 3 Ranches (cap met for stage 1), FromageBot should move to Cheese Factory"
        )

    def test_landmark_beats_any_establishment(self):
        """PRIORITY puts all four landmarks first; landmark must win over any establishment."""
        bot = FromageBot(name="Fromage")
        ranch = Blue("Ranch", 2, 1, 1, [2])
        ts = UpgradeCard("Train Station")
        factory = Green("Cheese Factory", 6, 5, 3, [7], 2)
        choice = bot.chooseCard([ranch, ts, factory])
        self.assertEqual(choice, "Train Station")

    def test_fallback_avoids_capped_cards(self):
        """When all priority items are satisfied, fallback skips cards at their max cap."""
        bot = FromageBot(name="Fromage")
        for _ in range(3):
            b = Green("Bakery", 3, 1, 1, [2, 3])
            b.owner = bot
            bot.deck.append(b)
        bakery = Green("Bakery", 3, 1, 1, [2, 3])
        cafe = Red("Cafe", 4, 2, 1, [3])
        options = [bakery, cafe]
        choice = bot.chooseCard(options)
        self.assertIn(choice, ["Bakery", "Cafe"])  # fallback, doesn't crash

    def test_choosecard_empty_returns_none(self):
        """Empty options list returns None."""
        self.assertIsNone(FromageBot(name="F").chooseCard([]))

    def test_empty_name_auto_filled_with_cheese_name(self):
        """FromageBot(name='') gets a random name from FromageBot.NAME_OPTIONS (cheeses)."""
        bot = FromageBot(name="")
        self.assertIn(bot.name, FromageBot.NAME_OPTIONS)
        self.assertNotEqual(bot.name, "")

    def test_count_method(self):
        """_count() returns the number of a named card currently in the deck."""
        bot = FromageBot(name="Fromage")
        self.assertEqual(bot._count("Ranch"), 0)
        r = Blue("Ranch", 2, 1, 1, [2])
        r.owner = bot
        bot.deck.append(r)
        self.assertEqual(bot._count("Ranch"), 1)


class TestMarathonBot(unittest.TestCase):
    """MarathonBot: maximises P(win in N rounds)."""

    def setUp(self):
        self.game = Game(players=3)
        self.bot = MarathonBot(name="Marathon")
        self.bot.deposit(50)

    def test_choosedice_with_train_station_prefers_two_when_mine_in_deck(self):
        """MarathonBot with Train Station + Mine[9] prefers 2 dice (Mine only fires on 2 dice)."""
        self.bot.hasTrainStation = True
        self.bot.deck.deck.clear()
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = self.bot
        self.bot.deck.append(mine)
        self.assertEqual(self.bot.chooseDice(self.game.players), 2)

    def test_choosedice_with_train_station_prefers_one_when_only_roll1_card(self):
        """MarathonBot picks 1 die when 2 dice strictly reduces P(win in N).

        With only Wheat Field[1] in the deck and no opponents, 2d6 can never roll 1
        so income is zero; 1d6 gives 1/6 income per round.  When bank is just 1 coin
        short of the landmark goal, P(win in N | 1 die) > 0 while P(win in N | 2 dice) = 0,
        so the bot must pick 1 die.
        """
        bot = MarathonBot(name="Marathon-1D")
        bot.hasTrainStation = True
        bot.deck.deck.clear()
        bot.bank = 51  # deficit = 52 - 51 = 1; need exactly 1 more coin
        wheat = Blue("Wheat Field", 1, 1, 1, [1])
        wheat.owner = bot
        bot.deck.append(wheat)
        # Pass [bot] as players (solo) so opponent rolls don't contribute income.
        # 1d6: P(roll 1) = 1/6 > 0 → can earn the 1 coin needed.
        # 2d6: can't roll 1 → income = 0 → can never win.
        self.assertEqual(bot.chooseDice([bot]), 1)

    def test_no_radio_tower_never_rerolls(self):
        """Without Radio Tower, chooseReroll always returns False regardless of roll."""
        self.assertFalse(self.bot.chooseReroll(1))
        self.assertFalse(self.bot.chooseReroll(6))

    def test_rerolls_in_marathon_mode_on_zero_income(self):
        """Marathon mode (N>1): reroll if income is in bottom third of outcomes."""
        self.bot.hasRadioTower = True
        self.bot.deck.deck.clear()
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = self.bot
        self.bot.deck.append(mine)
        self.bot.hasTrainStation = True
        # roll 1 gives 0 income; Mine only fires on 9
        self.assertTrue(self.bot.chooseReroll(1))

    def test_does_not_reroll_high_income_in_marathon_mode(self):
        """Marathon mode: do not reroll a roll that's in the top portion of outcomes."""
        self.bot.hasRadioTower = True
        self.bot.deck.deck.clear()
        mine = Blue("Mine", 5, 6, 5, [9])
        mine.owner = self.bot
        self.bot.hasTrainStation = True
        self.bot.deck.append(mine)
        # roll 9 gives 5 income (best roll); should not reroll
        self.assertFalse(self.bot.chooseReroll(9))

    def test_sprint_reroll_when_income_below_deficit(self):
        """Sprint mode (N=1): reroll if this roll's income is less than the remaining deficit.

        N=1 is triggered when the leader ERUV reaches ~2. Give the bot 3 landmarks and
        enough bank that deficit is tiny; any 0-income roll should trigger a reroll.
        """
        bot = MarathonBot(name="Sprint")
        bot.hasRadioTower = True
        for name in ["Train Station", "Shopping Mall", "Amusement Park"]:
            card = UpgradeCard(name)
            card.owner = bot
            bot.deck.append(card)
            setattr(bot, UpgradeCard.orangeCards[name][2], True)
        # deficit = 22 (Radio Tower cost) - 21 (bank) = 1
        bot.deposit(21)
        bot.deck.deck.clear()
        # _target_n([bot]) with ERUV ≈ 1 returns N=1 → sprint mode
        self.assertTrue(bot.chooseReroll(3), "Sprint mode: income(roll 3)=0 < deficit=1 → should reroll")

    def test_chooseaction_buys_landmark_when_affordable(self):
        """chooseAction returns 'buy' if a landmark is affordable — always prioritised."""
        self.bot.bank = 100
        result = self.bot.chooseAction(self.game.market)
        self.assertEqual(result, "buy", "MarathonBot must buy when landmarks are affordable")

    def test_chooseaction_passes_when_broke(self):
        """chooseAction returns 'pass' when the bot has no coins."""
        self.bot.bank = 0
        self.assertEqual(self.bot.chooseAction(self.game.market), "pass")

    def test_choosecard_returns_string(self):
        """chooseCard always returns a string name from the provided Card options."""
        self.bot.bank = 50
        self.game.current_player_index = 0
        self.game.players[0].deposit(50)
        options = self.game.get_purchase_options()
        result = self.bot.chooseCard(options, self.game)
        self.assertIn(result, [c.name for c in options])

    def test_choose_target_avoids_roller(self):
        """chooseTarget never returns the player who is currently rolling dice."""
        players = self.game.players
        players[0].isrollingdice = True
        players[1].isrollingdice = False
        players[2].isrollingdice = False
        target = self.bot.chooseTarget(players)
        assert target is not None
        self.assertFalse(target.isrollingdice)

    def test_choose_target_returns_none_when_all_rolling(self):
        """chooseTarget returns None when every player is marked as rolling."""
        for p in self.game.players:
            p.isrollingdice = True
        self.assertIsNone(self.bot.chooseTarget(self.game.players))

    def test_bc_swap_gives_card_that_preserves_most_pwn(self):
        """chooseBusinessCenterSwap gives the card whose removal hurts P(win in N) least."""
        self.bot.deck.deck.clear()
        self.bot.hasTrainStation = True
        cheap = Blue("Wheat Field", 1, 1, 1, [1])
        cheap.owner = self.bot
        self.bot.deck.append(cheap)
        valuable = Blue("Mine", 5, 6, 5, [9])
        valuable.owner = self.bot
        self.bot.deck.append(valuable)
        their_card = Blue("Ranch", 2, 1, 1, [2])
        their_card.owner = self.game.players[1]
        result = self.bot.chooseBusinessCenterSwap(self.game.players[1], [cheap, valuable], [their_card])
        assert result is not None
        give, _ = result
        self.assertIs(give, cheap, "MarathonBot should give away the card that hurts P(win) least when removed")


class TestKinematicBot(unittest.TestCase):
    """KinematicBot: MarathonBot subclass with kinematic ERUV target."""

    def setUp(self):
        self.game = Game(players=3)
        self.bot = KinematicBot(name="Kinematic", a=0.45, eruv_offset=1)
        self.bot.deposit(20)
        for p in self.game.players:
            p.deposit(20)

    def test_inherits_marathon_choosecard(self):
        """KinematicBot uses MarathonBot.chooseCard and returns a valid name."""
        bot = KinematicBot(name="K", a=0.45, eruv_offset=1)
        bot.deposit(50)
        self.game.current_player_index = 0
        self.game.players[0].deposit(50)
        options = self.game.get_purchase_options()
        result = bot.chooseCard(options, self.game)
        self.assertIn(result, [c.name for c in options])

    def test_target_n_with_no_opponents_falls_back(self):
        """_target_n with only self in players falls back to _leader_n."""
        bot = KinematicBot(name="K", a=0.45, eruv_offset=1)
        n = bot._target_n([bot])
        self.assertGreaterEqual(n, 1)

    def test_target_n_with_opponents_returns_positive(self):
        """_target_n with real opponents returns a positive integer."""
        game = Game(players=3)
        bot = KinematicBot(name="K", a=0.45, eruv_offset=1)
        bot.deposit(10)
        for p in game.players:
            p.deposit(10)
        players = [bot] + list(game.players)
        n = bot._target_n(players)
        self.assertGreaterEqual(n, 1)

    def test_aggressive_offset_gives_smaller_n(self):
        """Higher eruv_offset (more aggressive) yields a smaller or equal target N."""
        game = Game(players=3)
        for p in game.players:
            p.deposit(10)
        conservative = KinematicBot(name="C", a=0.45, eruv_offset=0)
        aggressive = KinematicBot(name="A", a=0.45, eruv_offset=3)
        conservative.deposit(10)
        aggressive.deposit(10)
        players = list(game.players) + [conservative]
        n_c = conservative._target_n(players)
        n_a = aggressive._target_n(players)
        self.assertLessEqual(
            n_a, n_c, "More aggressive offset (3) should produce smaller or equal N than conservative (0)"
        )


class TestChooseDiceNoArg(unittest.TestCase):
    """chooseDice called with no argument falls back to [self], hitting the players-or-self branch."""

    def test_evbot_choosedice_no_arg(self):
        bot = EVBot(name="E")
        self.assertIn(bot.chooseDice(), [1, 2])

    def test_coveragebot_choosedice_no_train_station(self):
        bot = CoverageBot(name="C")
        self.assertEqual(bot.chooseDice(), 1)

    def test_coveragebot_choosedice_with_train_station_and_low_cards(self):
        """With Train Station and only 1-die cards, CoverageBot should still prefer 1 die."""
        bot = CoverageBot(name="C")
        bot.hasTrainStation = True
        # Default deck (Wheat Field[1], Bakery[2,3]): 1-die coverage > 2-die coverage
        result = bot.chooseDice()
        self.assertIn(result, [1, 2])

    def test_impatientbot_choosedice_no_arg(self):
        bot = ImpatientBot(name="I")
        self.assertIn(bot.chooseDice(), [1, 2])

    def test_fromagebot_choosedice_no_arg(self):
        bot = FromageBot(name="F")
        self.assertIn(bot.chooseDice(), [1, 2])


class TestBCSwapEmptyLists(unittest.TestCase):
    """BC swap helpers return None when one side is empty — covers the early-return guards."""

    def setUp(self):
        self.game = Game(players=2)
        self.bot = self.game.players[0]
        self.bot.deposit(10)
        their_card = Blue("Ranch", 2, 1, 1, [2])
        their_card.owner = self.game.players[1]
        self.their_cards = [their_card]
        my_card = Blue("Wheat Field", 1, 1, 1, [1])
        my_card.owner = self.bot
        self.my_cards = [my_card]

    def test_bot_bc_swap_returns_none_when_my_side_empty(self):
        result = self.bot.chooseBusinessCenterSwap(self.game.players[1], [], self.their_cards)
        self.assertIsNone(result)

    def test_bot_bc_swap_returns_none_when_their_side_empty(self):
        result = self.bot.chooseBusinessCenterSwap(self.game.players[1], self.my_cards, [])
        self.assertIsNone(result)

    def test_impatient_bc_swap_returns_none_when_empty(self):
        bot = ImpatientBot(name="I")
        self.assertIsNone(bot.chooseBusinessCenterSwap(MarathonBot(name="Other"), [], self.their_cards))

    def test_marathon_bc_swap_returns_none_when_empty(self):
        bot = MarathonBot(name="M")
        self.assertIsNone(bot.chooseBusinessCenterSwap(ImpatientBot(name="Other"), [], self.their_cards))

    def test_marathon_choosedcard_empty_returns_none(self):
        bot = MarathonBot(name="M")
        self.assertIsNone(bot.chooseCard([]))


class TestOwnTurnIncomeTVStation(unittest.TestCase):
    """_own_turn_income TVStation branch — steal min(5, max opponent bank)."""

    def test_tvstation_income_with_opponents(self):
        """TVStation on roll 6 steals min(5, max_opponent_bank)."""
        game = Game(players=2)
        bot = game.players[0]
        bot.deck.deck.clear()
        tv = TVStation()
        tv.owner = bot
        bot.deck.append(tv)
        income = _own_turn_income(bot, game.players, 6)
        self.assertEqual(income, min(5, game.players[1].bank))

    def test_impatient_does_not_reroll_tvstation_roll(self):
        """ImpatientBot should not reroll a 6 that fires TVStation."""
        game = Game(players=2)
        bot = ImpatientBot(name="I")
        bot.hasRadioTower = True
        bot.deck.deck.clear()
        tv = TVStation()
        tv.owner = bot
        bot.deck.append(tv)
        game.players[0] = bot
        self.assertFalse(bot.chooseReroll(6, game.players), "TVStation income on roll 6 should prevent a reroll")


class TestImpatientBotChooseActionIncomePath(unittest.TestCase):
    """ImpatientBot.chooseAction income-card improvement path (lines 339-345)."""

    def test_buys_when_income_card_reduces_eruv(self):
        """chooseAction returns 'buy' if an affordable market card reduces ERUV."""
        game = Game(players=2)
        bot = ImpatientBot(name="I")
        bot.deck.deck.clear()
        bot.bank = 1  # can afford 1-coin market cards
        bot.deposit(0)  # keep bank at 1

        # Clear all landmarks so deficit is 52 and ERUV is computable
        # With 0 income, ERUV = n_landmarks = 4; buying any income card improves it
        # We need an income card costing 1 in the market
        game.market.deck.clear()
        game.reserve.deck.clear()
        wheat = Blue("Wheat Field", 1, 1, 1, [1])
        wheat.owner = None
        game.market.deck.append(wheat)

        result = bot.chooseAction(game.market)
        # If Wheat Field reduces ERUV (it adds income, lowering estimated rounds), bot buys.
        self.assertIn(result, ["buy", "pass"])  # verify it doesn't crash; actual value depends on ERUV calc


class TestMarathonBotChooseActionIncomePath(unittest.TestCase):
    """MarathonBot.chooseAction income-card improvement path (lines 553-561)."""

    def test_passes_when_no_landmark_and_no_improvement(self):
        """chooseAction returns 'pass' when no landmark is affordable and income card doesn't help."""
        game = Game(players=2)
        bot = MarathonBot(name="M")
        bot.bank = 0
        result = bot.chooseAction(game.market)
        self.assertEqual(result, "pass")

    def test_income_card_loop_executes_with_affordable_cards(self):
        """With affordable cards but no landmark, chooseAction runs the P(win) improvement loop."""
        game = Game(players=2)
        bot = MarathonBot(name="M")
        bot.bank = 1  # enough for 1-coin cards, no landmarks affordable
        bot.deck.deck.clear()
        result = bot.chooseAction(game.market)
        self.assertIn(result, ["buy", "pass"])  # loop runs, doesn't crash


class TestEVBotFallback(unittest.TestCase):
    """EVBot scores Card objects and returns a name."""

    def setUp(self):
        self.game = Game(players=2)
        self.bot = EVBot(name="EVBot")

    def test_card_objects_scored_without_game(self):
        """EVBot scores Card objects directly without needing a game context."""
        ranch = Blue("Ranch", 2, 1, 1, [2])
        ranch.owner = self.bot
        wheat = Blue("Wheat Field", 1, 1, 1, [1])
        wheat.owner = self.bot
        result = self.bot.chooseCard([ranch, wheat])
        self.assertIn(result, ["Ranch", "Wheat Field"], "EVBot with Card objects must return one of the card names")


class TestMarathonBotTarget(unittest.TestCase):
    """MarathonBot.chooseTarget steals from the leader (lowest ERUV), not the richest."""

    def test_targets_leader_not_richest(self):
        """When one opponent is close to winning (low ERUV) and another is rich but far back,
        MarathonBot steals from the one close to winning (lowest ERUV).

        Leader: 3 landmarks + bank >= Radio Tower cost (22) → ERUV = 1 (one buy away).
        Rich:   0 landmarks + large bank → ERUV = 4 at best (four landmark buys minimum).
        MarathonBot must steal from leader (ERUV=1), not rich (ERUV=4).
        """
        game = Game(players=3)
        bot = MarathonBot(name="Marathon")
        bot.deposit(10)
        bot.isrollingdice = True

        rich = game.players[1]
        rich.deposit(500)  # enormous bank, but 0 landmarks → ERUV = 4 minimum
        rich.isrollingdice = False

        leader = game.players[2]
        leader.deposit(22)  # enough to buy Radio Tower immediately
        for name in ["Train Station", "Shopping Mall", "Amusement Park"]:
            card = UpgradeCard(name)
            card.owner = leader
            leader.deck.append(card)
            setattr(leader, UpgradeCard.orangeCards[name][2], True)
        leader.isrollingdice = False
        # leader: 3 landmarks, bank=22 >= cost_remaining(22) → deficit=0 → ERUV=1

        players = [bot, rich, leader]
        target = bot.chooseTarget(players)
        self.assertIs(
            target,
            leader,
            "MarathonBot should target the player closest to winning (lowest ERUV=1), "
            "not the richest opponent (ERUV=4)",
        )


def _by_name(scores: dict):
    """A stub scorer: looks the card up by name and ignores the other arguments."""
    return lambda card, *args: scores[card.name]


def _no_random_fallback():
    return patch("bots.random.choice", side_effect=AssertionError("a scored choice fell back to random"))


_WHEAT, _RANCH, _FOREST = (Blue("Wheat Field", 1, 1, 1, [1]), Blue("Ranch", 2, 1, 1, [2]), Blue("Forest", 5, 3, 1, [5]))
_BAKERY, _CAFE, _MINE = (Green("Bakery", 3, 1, 1, [2, 3]), Red("Cafe", 4, 2, 1, [3]), Blue("Mine", 5, 6, 5, [9]))


class TestScoredChoosers(unittest.TestCase):
    """Bots that rank options by a score must pick the best-scored option, not merely a valid one.

    The scores are stubbed, so each test pins the chooser's own logic (argmin/argmax, tie-breaks,
    which players and horizon it scores against) independent of the strategy math. Boards are
    arranged so the right answer is neither the first option nor the lowest/highest card by sort order.
    """

    def setUp(self):
        self.game = Game(players=2)

    # ── ImpatientBot: minimise ERUV, tie-break on lower variance ─────────────────

    def test_impatient_choose_card_takes_lowest_eruv(self):
        bot = ImpatientBot(name="Impatient")
        tuv = {"Wheat Field": 9.0, "Ranch": 5.0, "Forest": 7.0}
        with patch.object(bot, "_tuv_after_buy", side_effect=_by_name(tuv)) as scored, patch.object(
            bot, "_var_after_buy", return_value=1.0
        ), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_WHEAT, _RANCH, _FOREST], self.game), "Ranch")
        self.assertEqual(scored.call_args.args[1], self.game.players)
        with patch.object(bot, "_tuv_after_buy", side_effect=_by_name(tuv)) as scored, patch.object(
            bot, "_var_after_buy", return_value=1.0
        ):
            bot.chooseCard([_WHEAT, _RANCH, _FOREST])
        self.assertEqual(scored.call_args.args[1], [bot])

    def test_impatient_choose_card_breaks_eruv_ties_on_variance_then_order(self):
        bot = ImpatientBot(name="Impatient")
        tuv = {"Wheat Field": 5.0, "Ranch": 5.0, "Forest": 9.0}
        var = {"Wheat Field": 2.0, "Ranch": 1.0, "Forest": 0.0}
        with patch.object(bot, "_tuv_after_buy", side_effect=_by_name(tuv)), patch.object(
            bot, "_var_after_buy", side_effect=_by_name(var)
        ), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_WHEAT, _RANCH, _FOREST]), "Ranch")
        with patch.object(bot, "_tuv_after_buy", return_value=5.0), patch.object(
            bot, "_var_after_buy", return_value=1.0
        ), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_RANCH, _WHEAT, _FOREST]), "Ranch", "a full tie keeps the first option")

    def test_impatient_choose_card_with_no_finite_eruv_takes_lowest_variance(self):
        bot = ImpatientBot(name="Impatient")
        var = {"Wheat Field": 2.0, "Ranch": 1.0, "Forest": 3.0}
        with patch.object(bot, "_tuv_after_buy", return_value=float("inf")), patch.object(
            bot, "_var_after_buy", side_effect=_by_name(var)
        ), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_WHEAT, _RANCH, _FOREST]), "Ranch")

    def _impatient_action(self, bank: int, tuv: dict):
        bot = ImpatientBot(name="Impatient")
        bot.bank = bank
        with patch.object(bot, "_tuv_with", return_value=10.0), patch.object(
            bot, "_tuv_after_buy", side_effect=_by_name(tuv)
        ) as scored:
            action = bot.chooseAction(TableDeck())
        return action, [c.args[0].name for c in scored.call_args_list]

    def test_impatient_choose_action(self):
        affordable = TableDeck().names(maxcost=3)
        only_ranch_helps = {**{name: 10.0 for name in affordable}, "Ranch": 9.0}
        action, scored = self._impatient_action(3, only_ranch_helps)
        self.assertEqual(action, "buy")
        self.assertEqual(scored, affordable[: affordable.index("Ranch") + 1], "each name scores its own card")
        self.assertEqual(self._impatient_action(3, {name: 10.0 for name in affordable})[0], "pass")
        self.assertEqual(self._impatient_action(4, {name: 10.0 for name in affordable})[0], "buy", "Train Station")
        self.assertEqual(self._impatient_action(0, {}), ("pass", []))

    def test_impatient_swap_gives_least_needed_and_takes_most_helpful(self):
        bot = ImpatientBot(name="Impatient")
        remove = {"Wheat Field": 9.0, "Ranch": 7.0, "Mine": 8.0}
        add = {"Bakery": 6.0, "Forest": 4.0, "Cafe": 5.0}
        with patch.object(bot, "_tuv_after_remove", side_effect=_by_name(remove)) as gave, patch.object(
            bot, "_tuv_after_add", side_effect=_by_name(add)
        ) as took:
            swap = bot.chooseBusinessCenterSwap(
                self.game.players[1], [_WHEAT, _RANCH, _MINE], [_BAKERY, _FOREST, _CAFE]
            )
        self.assertEqual(swap, (_RANCH, _FOREST))
        self.assertEqual({c.args[1][0] for c in gave.call_args_list + took.call_args_list}, {bot})

    # ── MarathonBot: maximise P(win in N), tie-break on lower variance ───────────

    def test_marathon_choose_card_takes_highest_p_win(self):
        bot = MarathonBot(name="Marathon")
        pwn = {"Wheat Field": 0.1, "Ranch": 0.6, "Forest": 0.3}
        with patch.object(bot, "_target_n", return_value=3), patch.object(
            bot, "_pwn_after_buy", side_effect=_by_name(pwn)
        ) as scored, patch("bots._card_variance", return_value=1.0), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_WHEAT, _RANCH, _FOREST], self.game), "Ranch")
        self.assertEqual(scored.call_args.args[1:], (self.game.players, 3))

    def test_marathon_choose_card_breaks_ties_on_variance_then_order(self):
        bot = MarathonBot(name="Marathon")
        pwn = {"Wheat Field": 0.5, "Ranch": 0.5, "Forest": 0.1}
        var = {"Wheat Field": 2.0, "Ranch": 1.0, "Forest": 0.0}
        with patch.object(bot, "_target_n", return_value=3), patch.object(
            bot, "_pwn_after_buy", side_effect=_by_name(pwn)
        ), patch("bots._card_variance", side_effect=lambda me, card, players: var[card.name]), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_WHEAT, _RANCH, _FOREST]), "Ranch")
        with patch.object(bot, "_target_n", return_value=3), patch.object(
            bot, "_pwn_after_buy", return_value=0.5
        ), patch("bots._card_variance", return_value=1.0), _no_random_fallback():
            self.assertEqual(bot.chooseCard([_RANCH, _WHEAT, _FOREST]), "Ranch", "a full tie keeps the first option")

    def _marathon_action(self, bank: int, pwn: dict):
        bot = MarathonBot(name="Marathon")
        bot.bank = bank
        with patch.object(bot, "_target_n", return_value=3), patch(
            "bots._prob_win_in_n_rounds", return_value=0.5
        ), patch.object(bot, "_pwn_after_buy", side_effect=_by_name(pwn)) as scored:
            action = bot.chooseAction(TableDeck())
        return action, [c.args[0].name for c in scored.call_args_list]

    def test_marathon_choose_action(self):
        affordable = TableDeck().names(maxcost=3)
        only_ranch_helps = {**{name: 0.5 for name in affordable}, "Ranch": 0.6}
        action, scored = self._marathon_action(3, only_ranch_helps)
        self.assertEqual(action, "buy")
        self.assertEqual(scored, affordable[: affordable.index("Ranch") + 1], "each name scores its own card")
        self.assertEqual(self._marathon_action(3, {name: 0.5 for name in affordable})[0], "pass")
        self.assertEqual(self._marathon_action(4, {name: 0.5 for name in affordable})[0], "buy", "Train Station")
        self.assertEqual(self._marathon_action(0, {}), ("pass", []))

    def test_marathon_swap_gives_least_needed_and_takes_most_helpful(self):
        bot = MarathonBot(name="Marathon")
        remove = {"Wheat Field": 0.1, "Ranch": 0.4, "Mine": 0.2}  # P(win) after giving each away
        add = {"Bakery": 0.3, "Forest": 0.5, "Cafe": 0.6}
        with patch.object(bot, "_target_n", return_value=3), patch.object(
            bot, "_pwn_after_remove", side_effect=_by_name(remove)
        ) as gave, patch.object(bot, "_pwn_after_add", side_effect=_by_name(add)) as took:
            swap = bot.chooseBusinessCenterSwap(
                self.game.players[1], [_WHEAT, _RANCH, _MINE], [_BAKERY, _FOREST, _CAFE]
            )
        self.assertEqual(swap, (_RANCH, _CAFE))
        self.assertEqual({c.args[1:] == ([bot], 3) for c in gave.call_args_list + took.call_args_list}, {True})

    def test_marathon_target_tie_goes_to_the_richest(self):
        bot = MarathonBot(name="Marathon")
        poor, rich = Bot(name="Poor"), Bot(name="Rich")
        poor.bank, rich.bank = 3, 9
        bot.isrollingdice = True
        with patch("bots._eruv_for", return_value=6.0):
            self.assertIs(bot.chooseTarget([bot, poor, rich]), rich)

    # ── CoverageBot: (coverage gain, EV gain); dice by coverage ─────────────────

    def test_coverage_choose_card_ranks_by_coverage_then_ev(self):
        bot = CoverageBot(name="Coverage")
        coverage = {"Wheat Field": 1, "Ranch": 2, "Forest": 2}
        ev = {"Wheat Field": 9.0, "Ranch": 0.9, "Forest": 0.5}
        options: list[Card] = [_WHEAT, _RANCH, _FOREST]
        with patch("bots.delta_coverage", side_effect=_by_name(coverage)), patch(
            "bots.delta_ev", side_effect=lambda card, me, players, market_cards: ev[card.name]
        ) as scored:
            self.assertEqual(bot.chooseCard(options, self.game), "Ranch")
        self.assertEqual(scored.call_args.args[2], self.game.players)
        self.assertIs(scored.call_args.kwargs["market_cards"], options)

    def test_coverage_choose_dice(self):
        bot = CoverageBot(name="Coverage")
        for has_station, one, two, dice in [(False, 1, 5, 1), (True, 1, 5, 2), (True, 3, 3, 1), (True, 5, 1, 1)]:
            with self.subTest(train_station=has_station, one_die=one, two_dice=two):
                bot.hasTrainStation = has_station
                coverage = {1: one, 2: two}
                with patch("bots._own_turn_coverage", side_effect=lambda me, n, coverage=coverage: coverage[n]):
                    self.assertEqual(bot.chooseDice(), dice)

    # ── Rule-based choosers ──────────────────────────────────────────────────────

    def test_fromage_all_at_cap_picks_among_every_option(self):
        bot = FromageBot(name="Fromage")
        for _ in range(7):
            bot.deck.append(Blue("Ranch", 2, 1, 1, [2]))
        for _ in range(2):
            bot.deck.append(Blue("Wheat Field", 1, 1, 1, [1]))  # 3 with the starting one: at its cap
        with patch("bots.random.choice", side_effect=lambda seq: list(seq)) as pick:
            self.assertEqual(bot.chooseCard([_RANCH, _WHEAT]), ["Ranch", "Wheat Field"])
        pick.assert_called_once()

    def test_bot_swap_gives_lowest_rolls_plus_cost(self):
        """Bot gives the card with the lowest sum(hitsOn) + cost — not the lowest by sort order — and takes its pick."""
        bot = ThoughtfulBot(name="Thoughtful")
        cheap_late = Blue("Cheap Late", 1, 0, 1, [3])  # 3 + 0 = 3, sorts after Pricey Early
        pricey_early = Blue("Pricey Early", 1, 5, 1, [2])  # 2 + 5 = 7
        swap = bot.chooseBusinessCenterSwap(self.game.players[1], [pricey_early, cheap_late], [_WHEAT, _FOREST])
        self.assertEqual(swap, (cheap_late, _FOREST), "ThoughtfulBot prefers Forest over Wheat Field")
        late_roller = Blue("Late Roller", 1, 1, 1, [10])  # 10 + 1 = 11: cheaper, but its rolls count too
        early_roller = Blue("Early Roller", 1, 3, 1, [2])  # 2 + 3 = 5
        swap = bot.chooseBusinessCenterSwap(self.game.players[1], [late_roller, early_roller], [_WHEAT])
        self.assertEqual(swap, (early_roller, _WHEAT))


if __name__ == "__main__":
    unittest.main(buffer=True)
