#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_events.py — every event factory fills exactly the fields its docstring maps

import unittest

import events as ev
from events import Event

# (factory, arguments) → the complete Event it must build. Argument values are all distinct, so a
# swapped or dropped field shows up as a mismatch. Both renderers and the game record read these.
# Factories are called inside the test, not at import, so the call is what gets tested.
CASES = [
    (ev.event_turn_start, ("Ann",), Event(type="turn_start", player="Ann")),
    (ev.event_roll, ("Ann", 8, True), Event(type="roll", player="Ann", value=8, is_doubles=True)),
    (ev.event_reroll, ("Ann",), Event(type="reroll", player="Ann")),
    (ev.event_pass, ("Ann",), Event(type="pass", player="Ann")),
    (ev.event_doubles_bonus, ("Ann",), Event(type="doubles_bonus", player="Ann")),
    (ev.event_win, ("Ann",), Event(type="win", player="Ann")),
    (ev.event_bank_status, ("Ann", 17), Event(type="bank_status", player="Ann", value=17)),
    (ev.event_deck_state, ("Ann", "Mine x2"), Event(type="deck_state", player="Ann", message="Mine x2")),
    (ev.event_card_activates, ("Ann", "Mine", 9), Event(type="card_activates", player="Ann", card="Mine", value=9)),
    (ev.event_payout, ("Ann", "Mine", 5), Event(type="payout", player="Ann", card="Mine", value=5)),
    (ev.event_payout_skip, ("Ann", "Bakery"), Event(type="payout_skip", player="Ann", card="Bakery")),
    (ev.event_factory_count, ("Ann", 2, 4), Event(type="factory_count", player="Ann", card_type=2, value=4)),
    (ev.event_steal, ("Ann", "Bob", "Cafe", 2), Event(type="steal", player="Ann", target="Bob", card="Cafe", value=2)),
    (ev.event_steal_activate, ("Ann",), Event(type="steal_activate", player="Ann")),
    (ev.event_steal_target, ("Ann", "Bob"), Event(type="steal_target", player="Ann", target="Bob")),
    (ev.event_steal_no_target, ("Ann",), Event(type="steal_no_target", player="Ann")),
    (ev.event_steal_skip, (), Event(type="steal_skip")),
    (
        ev.event_collect,
        ("Ann", "Bob", "Stadium", 2),
        Event(type="collect", player="Ann", target="Bob", card="Stadium", value=2),
    ),
    (ev.event_bc_activate, ("Ann",), Event(type="bc_activate", player="Ann")),
    (
        ev.event_bc_swap,
        ("Ann", "Mine", "Bob", "Forest"),
        Event(type="bc_swap", player="Ann", card="Mine", target="Bob", target_card="Forest"),
    ),
    (ev.event_bc_bot_payout, ("Ann", 5), Event(type="bc_bot_payout", player="Ann", value=5)),
    (ev.event_bc_skip, (), Event(type="bc_skip")),
    (ev.event_buy, ("Ann", "Mine", 6, 11), Event(type="buy", player="Ann", card="Mine", value=6, remaining_bank=11)),
    (
        ev.event_buy_failed,
        ("Ann", "Mine", 6, 4),
        Event(type="buy_failed", player="Ann", card="Mine", value=6, remaining_bank=4),
    ),
    (ev.event_buy_not_found, ("Mines",), Event(type="buy_not_found", card="Mines")),
]


class TestEventFactories(unittest.TestCase):
    def test_every_factory_builds_its_documented_event(self):
        for factory, args, expected in CASES:
            with self.subTest(factory=factory.__name__):
                self.assertEqual(factory(*args), expected)

    def test_every_factory_is_covered(self):
        """A new factory must get a row above."""
        factories = {name for name in vars(ev) if name.startswith("event_") and callable(getattr(ev, name))}
        self.assertEqual({factory.__name__ for factory, _, _ in CASES}, factories)
        self.assertEqual(len(CASES), len(factories))


if __name__ == "__main__":
    unittest.main(buffer=True)
