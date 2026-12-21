#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_decks.py — Store, PlayerDeck, and TableDeck tests

import unittest
from collections import Counter

from harmonictook import Blue, BusinessCenter, Game, Green, Red, Stadium, TableDeck, TVStation, UpgradeCard

# The market, card by card: rolls and payouts from docs/rules.md; costs are the published game's.
# Categories (Green._category_names): 1 Grain, 2 Ranch, 3 Bakery, 4 Café, 5 Gear, 6 Factory, 7 Major,
# 8 Fruit. A factory's "multiplies" is the category it pays per card of, as the rules table says
# (Cheese × Ranch, Furniture × Gear, Farmer's Market × Grain).
# name: (class, category, cost, payout, hitsOn, multiplies, copies)
CATALOGUE = {
    "Wheat Field": (Blue, 1, 1, 1, [1], None, 6),
    "Ranch": (Blue, 2, 1, 1, [2], None, 6),
    "Bakery": (Green, 3, 1, 1, [2, 3], None, 6),
    "Cafe": (Red, 4, 2, 1, [3], None, 6),
    "Convenience Store": (Green, 3, 2, 3, [4], None, 6),
    "Forest": (Blue, 5, 3, 1, [5], None, 6),
    "Cheese Factory": (Green, 6, 5, 3, [7], 2, 6),
    "Furniture Factory": (Green, 6, 3, 3, [8], 5, 6),
    "Mine": (Blue, 5, 6, 5, [9], None, 6),
    "Family Restaurant": (Red, 4, 3, 2, [9, 10], None, 6),
    "Apple Orchard": (Blue, 1, 3, 3, [10], None, 6),
    "Farmer's Market": (Green, 8, 2, 2, [11, 12], 1, 6),
    "Stadium": (Stadium, 7, 6, 2, [6], None, 1),
    "TV Station": (TVStation, 7, 7, 5, [6], None, 1),
    "Business Center": (BusinessCenter, 7, 8, 0, [6], None, 1),
}


class TestStoreOperations(unittest.TestCase):
    """Tests for Store, PlayerDeck, and TableDeck query methods."""

    def setUp(self):
        self.bot = Game(players=2).players[0]

    def testPlayerDeckStartingCards(self):
        """Verify a new PlayerDeck contains exactly Wheat Field and Bakery."""
        names = self.bot.deck.names()
        self.assertIn("Wheat Field", names)
        self.assertIn("Bakery", names)
        self.assertEqual(len(names), 2)

    def testFreqCountsEachDistinctCard(self):
        """freq() maps each distinct card to its number of copies."""
        freq = TableDeck().freq()
        self.assertEqual(
            {card.name: count for card, count in freq.items()}, {name: row[-1] for name, row in CATALOGUE.items()}
        )
        self.assertEqual(
            {card.name: count for card, count in self.bot.deck.freq().items()}, {"Wheat Field": 1, "Bakery": 1}
        )

    def testTableDeckMatchesTheRulebook(self):
        """Every market card has its rulebook class, category, cost, payout, rolls, multiplier and copy count."""
        deck = TableDeck().deck
        self.assertEqual(Counter(c.name for c in deck), {name: row[-1] for name, row in CATALOGUE.items()})
        for card in deck:
            with self.subTest(card=card.name):
                cls, category, cost, payout, hits_on, multiplies, _ = CATALOGUE[card.name]
                self.assertIs(type(card), cls)
                self.assertEqual(
                    (card.category, card.cost, card.payout, card.hitsOn, card.multiplies, card.owner),
                    (category, cost, payout, hits_on, multiplies, None),
                )
        self.assertEqual(len({id(c) for c in deck}), len(deck), "each copy must be its own card object")

    def testLandmarkCostsMatchTheRulebook(self):
        """Landmark costs from docs/rules.md."""
        for name, cost in {"Train Station": 4, "Shopping Mall": 10, "Amusement Park": 16, "Radio Tower": 22}.items():
            with self.subTest(landmark=name):
                self.assertEqual(UpgradeCard(name).cost, cost)

    def testStoreNamesFiltering(self):
        """Verify names() respects the maxcost filter."""
        table = TableDeck()
        cheap = table.names(maxcost=1)
        self.assertIn("Wheat Field", cheap)
        self.assertIn("Ranch", cheap)
        self.assertNotIn("Mine", cheap)  # costs 6
        self.assertNotIn("Stadium", cheap)  # costs 6

    def testStoreAppendNonCard(self):
        """Verify Store.append() raises TypeError for non-Card objects and leaves deck unchanged."""
        table = TableDeck()
        size_before = len(table.deck)
        for bad in ("not a card", 42, None):
            with self.assertRaises(TypeError):
                table.append(bad)  # pyright: ignore[reportArgumentType] -- testing the runtime check
        self.assertEqual(len(table.deck), size_before)

    def testPlayerDeckStrWithUpgradeCard(self):
        """Verify PlayerDeck.__str__() uses str(card) for UpgradeCards without raising."""
        player = Game(players=2).players[0]
        upgrade = UpgradeCard("Train Station")
        upgrade.owner = player
        player.deck.deck.append(upgrade)
        result = str(player.deck)
        # Wheat Field and Bakery go through the Red/Green/Blue branch
        self.assertIn("Wheat Field", result)
        self.assertIn("Bakery", result)
        # Train Station goes through the else → str(card) branch
        self.assertIn("Train Station", result)

    def testStoreRemoveNonCard(self):
        """Verify Store.remove() raises TypeError for non-Card objects and leaves deck unchanged."""
        table = TableDeck()
        size_before = len(table.deck)
        for bad in ("not a card", 42):
            with self.assertRaises(TypeError):
                table.remove(bad)  # pyright: ignore[reportArgumentType] -- testing the runtime check
        self.assertEqual(len(table.deck), size_before)


if __name__ == "__main__":
    unittest.main(buffer=True)
