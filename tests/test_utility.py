#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_utility.py — Tests for utility.card_menu()

import unittest
from unittest.mock import patch
import utility
from harmonictook import Blue, Green, UpgradeCard


class TestCardMenu(unittest.TestCase):
    """Verify card_menu() displays the table and returns the chosen card's name."""

    @patch('builtins.print')
    def testCardMenuReturnsChosenName(self, mock_print):
        cards = [Blue("Wheat Field", 1, 1, 1, [1]), Green("Bakery", 3, 1, 1, [2, 3])]
        with patch('builtins.input', return_value='2'):
            result = utility.card_menu(cards)
        self.assertEqual(result, "Bakery")

    @patch('builtins.print')
    def testCardMenuShowsUpgradeCardWithDash(self, mock_print):
        """Verify UpgradeCards (hitsOn=[99]) show '—' instead of the sentinel value."""
        cards = [UpgradeCard("Train Station")]
        with patch('builtins.input', return_value='1'):
            utility.card_menu(cards)
        printed = " ".join(str(c) for c in mock_print.call_args_list)
        self.assertIn("—", printed)
        self.assertNotIn("99", printed)

    @patch('builtins.print')
    def testCardMenuRejectsOutOfBounds(self, mock_print):
        """Verify card_menu() retries on out-of-range input before accepting a valid selection."""
        cards = [Blue("Wheat Field", 1, 1, 1, [1])]
        with patch('builtins.input', side_effect=['5', '1']):
            result = utility.card_menu(cards)
        self.assertEqual(result, "Wheat Field")


if __name__ == "__main__":
    unittest.main(buffer=True)
