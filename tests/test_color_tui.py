#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# tests/test_color_tui.py — ColorTUIDisplay and HarmonicTookApp layout tests

from __future__ import annotations

import asyncio
import threading
import unittest
from typing import Callable, TypeVar
from unittest.mock import patch

import pytest

from events import Event, EventType
from harmonictook import Game, Human, HumanInput, Renderer

T = TypeVar("T")

# A bot game running on the worker thread can outlive its test's app; a call_from_thread()
# in flight at shutdown leaves a callback coroutine that Textual never runs. The worker
# already swallows that shutdown race on purpose, so its warning is noise here.
pytestmark = pytest.mark.filterwarnings(
    "ignore:coroutine 'App.call_from_thread.<locals>.run_callback' was never awaited:RuntimeWarning"
)


def _sample_event(event_type: EventType) -> Event:
    """An Event of the given type with every field populated, for render-coverage tests."""
    return Event(
        type=event_type,
        player="Alice",
        card="Wheat Field",
        target="Bob",
        value=3,
        is_doubles=True,
        card_type=1,
        message="sample message",
        remaining_bank=5,
        target_card="Forest",
    )


def _static_app(game: Game):
    """A HarmonicTookApp showing game without starting the game worker thread."""
    from color_tui import HarmonicTookApp  # noqa: PLC0415

    return HarmonicTookApp(make_game=lambda prompter: game, autoplay=False)


def _ask_in_thread(fn, *args):
    """Call fn(*args) on a worker thread (blocking prompts must not run on the UI thread).

    Returns the thread and a list that receives fn's return value once it answers.
    """
    answers: list = []
    thread = threading.Thread(target=lambda: answers.append(fn(*args)), daemon=True)
    thread.start()
    return thread, answers


class _FakeBridge:
    """A TUIBridge without Textual: answers every pick_one with options[pick_index]."""

    def __init__(self, pick_index: int) -> None:
        self.pick_index = pick_index

    def render_events(self, events: list) -> None:
        pass

    def render_state(self, game: Game) -> None:
        pass

    def render_info(self, content: str) -> None:
        pass

    def ask_pick_one(self, options: list[T], formatter: Callable[[T], str]) -> T:
        return options[self.pick_index]

    def ask_confirm(self, prompt: str, default: bool | None = None) -> bool:
        return False


class TestColorTUIDisplaySkeleton(unittest.TestCase):
    """ColorTUIDisplay satisfies the Renderer and HumanInput ABCs and works through any TUIBridge."""

    def setUp(self):
        from color_tui import ColorTUIDisplay  # noqa: PLC0415

        self.cls = ColorTUIDisplay

    def test_is_renderer_and_human_input(self):
        """ColorTUIDisplay renders and takes input: main() hands it to humans as their prompter."""
        self.assertTrue(issubclass(self.cls, Renderer))
        self.assertTrue(issubclass(self.cls, HumanInput))

    def test_human_decides_through_display_backed_by_any_bridge(self):
        """A Human prompted by a ColorTUIDisplay gets the bridge's answer, with no Textual app running."""
        human = Human(name="Ann", prompter=self.cls(_FakeBridge(pick_index=1)))
        human.hasTrainStation = True
        self.assertEqual(human.chooseDice(), 2)

    def test_import_does_not_open_terminal(self):
        """Importing color_tui must not launch a Textual app or touch the terminal.

        Verified implicitly: if this test suite runs at all, the import was safe.
        Explicitly: no App instance is created at module level.
        """
        import color_tui  # noqa: PLC0415

        self.assertFalse(
            hasattr(color_tui, "_app_instance"),
            "color_tui must not create a Textual App at import time",
        )


class TestPlayerMarkup(unittest.TestCase):
    """_player_markup() formats player state correctly for PlayerPanel content."""

    def setUp(self):
        from color_tui import _player_markup  # noqa: PLC0415

        self.markup = _player_markup

    def test_active_player_has_arrow(self):
        """Active player's markup contains the ▶ marker."""
        result = self.markup("Alice", 12, "cards", "landmarks", active=True)
        self.assertIn("▶", result)

    def test_inactive_player_has_no_arrow(self):
        """Inactive player's markup does not contain the ▶ marker."""
        result = self.markup("Bob", 5, "cards", "landmarks", active=False)
        self.assertNotIn("▶", result)

    def test_markup_contains_player_name(self):
        """Player name appears in the markup regardless of active state."""
        for active in (True, False):
            with self.subTest(active=active):
                result = self.markup("Carol", 0, "cards", "landmarks", active=active)
                self.assertIn("Carol", result)

    def test_markup_contains_coin_count(self):
        """Coin count appears in the markup."""
        result = self.markup("Alice", 12, "cards", "landmarks", active=True)
        self.assertIn("12", result)

    def test_markup_contains_cards_and_landmarks(self):
        """Cards and landmarks strings are passed through into the markup."""
        result = self.markup("Alice", 0, "[green]■■[/green]", "● ○ ○ ○", active=True)
        self.assertIn("[green]■■[/green]", result)
        self.assertIn("● ○ ○ ○", result)

    def test_outcome_lines_come_last_so_the_board_never_moves(self):
        """The grid and landmark rows keep their places; roll outcome lines follow them, one per line."""
        plain = self.markup("Alice", 0, "GRID", "LANDMARKS", active=True).split("\n")
        result = self.markup("Alice", 0, "GRID", "LANDMARKS", active=True, outcome=("Rolled 6", "No payout"))
        lines = result.split("\n")
        self.assertEqual(lines[: len(plain)], plain)
        self.assertEqual(lines[len(plain) - 1], "LANDMARKS")
        self.assertIn("Rolled 6", lines[len(plain)])
        self.assertIn("No payout", lines[len(plain) + 1])
        self.assertEqual(len(lines), len(plain) + 2)


class TestTurnOutcomes(unittest.TestCase):
    """_turn_outcomes(): what the current roll did to each player, as panel lines."""

    NAMES = ["Ann", "Ben", "Cy"]

    def outcomes(self, *events: Event) -> dict:
        from color_tui import _turn_outcomes  # noqa: PLC0415

        return _turn_outcomes([Event(type="turn_start", player="Ann"), *events], self.NAMES)

    def test_nothing_to_show_before_the_dice_settle(self):
        self.assertEqual(self.outcomes(), {})

    def test_tv_station_steal(self):
        """The roller's steal, the victim's loss, and a bystander's empty roll."""
        result = self.outcomes(
            Event(type="roll", player="Ann", value=6),
            Event(type="steal_activate", player="Ann"),
            Event(type="steal_target", player="Ann", target="Ben"),
            Event(type="steal", player="Ann", target="Ben", card="TV Station", value=5),
        )
        self.assertEqual(
            result,
            {
                "Ann": ("Rolled 6", "Steal 5 (TV Station)"),
                "Ben": ("6: -5 (TV Station)",),
                "Cy": ("6: no payout",),
            },
        )

    def test_roller_gains_and_losses_and_another_players_cafe(self):
        """Gains and losses sum separately; a non-roller's steal shows as a plain gain."""
        result = self.outcomes(
            Event(type="roll", player="Ann", value=3),
            Event(type="payout", player="Ann", card="Bakery", value=1),
            Event(type="payout", player="Ann", card="Bakery", value=1),
            Event(type="steal", player="Ben", target="Ann", card="Cafe", value=1),
            Event(type="steal", player="Ben", target="Ann", card="Family Restaurant", value=2),
        )
        self.assertEqual(result["Ann"], ("Rolled 3", "+2 (Bakery), -3 (Cafe, Family Restaurant)"))
        self.assertEqual(result["Ben"], ("3: +3 (Cafe, Family Restaurant)",))

    def test_stadium_collects_add_up(self):
        result = self.outcomes(
            Event(type="roll", player="Ann", value=6),
            Event(type="collect", player="Ann", target="Ben", card="Stadium", value=2),
            Event(type="collect", player="Ann", target="Cy", card="Stadium", value=1),
        )
        self.assertEqual(result["Ann"], ("Rolled 6", "Collect 3 (Stadium)"))
        self.assertEqual(result["Cy"], ("6: -1 (Stadium)",))

    def test_a_bystander_who_gains_and_loses_gets_a_second_line(self):
        result = self.outcomes(
            Event(type="roll", player="Ann", value=6),
            Event(type="collect", player="Ann", target="Ben", card="Stadium", value=2),
            Event(type="payout", player="Ben", card="Wheat Field", value=1),
        )
        self.assertEqual(result["Ann"], ("Rolled 6", "Collect 2 (Stadium)"))
        self.assertEqual(result["Ben"], ("6: -2 (Stadium)", "+1 (Wheat Field)"))

    def test_business_center(self):
        """A swap names both cards from each side; a declined swap pays the roller."""
        swap = self.outcomes(
            Event(type="roll", player="Ann", value=6),
            Event(type="bc_swap", player="Ann", card="Ranch", target="Cy", target_card="Mine"),
        )
        self.assertEqual(swap["Ann"], ("Rolled 6", "Swapped Ranch for Mine"))
        self.assertEqual(swap["Cy"], ("6: Swapped Mine for Ranch",))
        paid = self.outcomes(
            Event(type="roll", player="Ann", value=6),
            Event(type="bc_bot_payout", player="Ann", value=5),
        )
        self.assertEqual(paid["Ann"], ("Rolled 6", "+5 (Business Center)"))

    def test_reroll_and_doubles(self):
        """A Radio Tower re-roll replaces the first roll; doubles are called out."""
        result = self.outcomes(
            Event(type="roll", player="Ann", value=2),
            Event(type="reroll", player="Ann"),
            Event(type="roll", player="Ann", value=8, is_doubles=True),
            Event(type="payout", player="Ben", card="Furniture Factory", value=3),
        )
        self.assertEqual(result["Ann"], ("Rolled 8 (doubles)", "No payout"))
        self.assertEqual(result["Ben"], ("8: +3 (Furniture Factory)",))

    def test_a_new_turn_starts_blank(self):
        from color_tui import _turn_outcomes  # noqa: PLC0415

        events = [
            Event(type="turn_start", player="Ann"),
            Event(type="roll", player="Ann", value=1),
            Event(type="payout", player="Ann", card="Wheat Field", value=1),
            Event(type="turn_start", player="Ben"),
        ]
        self.assertEqual(_turn_outcomes(events, self.NAMES), {})


class TestArrangeLabels(unittest.TestCase):
    """_arrange_labels picks the most columns that fit the width, padding columns 3 spaces apart."""

    def test_layouts(self):
        from color_tui import HarmonicTookApp  # noqa: PLC0415

        three = ["1. Wheat", "2. Ranch", "3. Mines"]
        six = ["lab1", "lab2", "lab3", "lab4", "lab5", "lab6"]
        long = ["a" * 25, "b" * 25, "c" * 25]
        cases = [
            ("no labels", [], 20, 2, ""),
            ("one column allowed", ["a", "bb"], 20, 1, "a\nbb"),
            ("two columns fit exactly", three, 19, 2, "1. Wheat   3. Mines\n2. Ranch"),
            ("one too narrow for two columns", three, 18, 2, "1. Wheat\n2. Ranch\n3. Mines"),
            ("a column narrower than its label truncates it", ["1. Wheat", "2. Bakery"], 20, 2, "1. Wheat   2. Ba..."),
            (
                "each column is as wide as its own longest label",
                ["1. A", "2. B", "3. Wheat", "4. Mine"],
                40,
                2,
                "1. A   3. Wheat\n2. B   4. Mine",
            ),
            ("three columns fit exactly", six, 18, 3, "lab1   lab3   lab5\nlab2   lab4   lab6"),
            ("one too narrow for three columns", six, 17, 3, "lab1   lab4\nlab2   lab5\nlab3   lab6"),
            ("columns share the width after the gaps", long, 60, 3, "   ".join(c * 15 + "..." for c in "abc")),
            ("narrower than the 8-character minimum", ["abcdefghij"], 5, 1, "ab..."),
        ]
        for name, labels, max_width, max_cols, expected in cases:
            with self.subTest(name):
                self.assertEqual(HarmonicTookApp._arrange_labels(labels, max_width, max_cols), expected)


@pytest.mark.slow
class TestHarmonicTookAppLayout(unittest.IsolatedAsyncioTestCase):
    """HarmonicTookApp composes the correct widget tree with placeholder data."""

    async def test_app_composes_without_error(self):
        """HarmonicTookApp runs headlessly without raising."""
        from color_tui import HarmonicTookApp  # noqa: PLC0415

        async with HarmonicTookApp().run_test(size=(120, 40)):
            pass

    async def test_market_panel_present(self):
        """A MarketPanel widget with id='market' exists in the layout."""
        from color_tui import HarmonicTookApp, MarketPanel  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            market = app.query_one("#market", MarketPanel)
            self.assertIsNotNone(market)

    async def test_player_area_present(self):
        """The Horizontal player area with id='player-area' exists."""
        from textual.containers import Horizontal  # noqa: PLC0415

        from color_tui import HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            area = app.query_one("#player-area", Horizontal)
            self.assertIsNotNone(area)

    async def test_placeholder_renders_three_player_panels(self):
        """Placeholder data produces exactly three PlayerPanel widgets."""
        from color_tui import _PLACEHOLDER_PLAYERS, HarmonicTookApp, PlayerPanel  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            panels = app.query(PlayerPanel)
            self.assertEqual(len(panels), len(_PLACEHOLDER_PLAYERS))

    async def test_exactly_one_active_player_panel(self):
        """Exactly one PlayerPanel carries the 'active' CSS class."""
        from color_tui import HarmonicTookApp, PlayerPanel  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            active_panels = [p for p in app.query(PlayerPanel) if p.has_class("active")]
            self.assertEqual(len(active_panels), 1)

    async def test_event_log_present(self):
        """An EventLog widget with id='event-log' exists in the layout."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            log = app.query_one("#event-log", EventLog)
            self.assertIsNotNone(log)

    async def test_io_panel_present(self):
        """An IOPanel widget with id='io-panel' exists in the layout."""
        from color_tui import HarmonicTookApp, IOPanel  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            io = app.query_one("#io-panel", IOPanel)
            self.assertIsNotNone(io)

    async def test_inactive_panels_not_marked_active(self):
        """PlayerPanels for non-active players do not carry the 'active' class."""
        from color_tui import HarmonicTookApp, PlayerPanel  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)):
            inactive = [p for p in app.query(PlayerPanel) if p.has_class("inactive")]
            # Two of three placeholder players are inactive
            self.assertEqual(len(inactive), 2)

    async def test_event_log_receives_entries_on_mount(self):
        """EventLog contains at least one rendered line after on_mount() runs."""
        from color_tui import _PLACEHOLDER_EVENTS, EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            log = app.query_one(EventLog)
            self.assertGreaterEqual(len(log.lines), len(_PLACEHOLDER_EVENTS))


class TestEventToStr(unittest.TestCase):
    """_event_to_str() converts Event objects to log strings or None for silent events."""

    def setUp(self):
        from color_tui import _event_to_str  # noqa: PLC0415

        self.to_str = _event_to_str

    def _text(self, event: Event) -> str:
        """The rendered line for an event that must not be silent."""
        result = self.to_str(event)
        assert result is not None, f"{event.type!r} rendered nothing"
        return result

    def test_roll_contains_player_and_value(self):
        """Roll event string names the player and includes the die value."""
        result = self._text(Event(type="roll", player="Alice", value=6))
        self.assertIn("Alice", result)
        self.assertIn("6", result)

    def test_payout_contains_card_player_and_amount(self):
        """Payout event string names the card, player, and coin amount."""
        result = self._text(Event(type="payout", card="Ranch", player="Bob", value=2))
        self.assertIn("Ranch", result)
        self.assertIn("Bob", result)
        self.assertIn("2", result)

    def test_buy_contains_card_and_price(self):
        """Buy event string names the card purchased and the price paid."""
        result = self._text(Event(type="buy", player="Alice", card="Forest", value=3, remaining_bank=7))
        self.assertIn("Forest", result)
        self.assertIn("3", result)

    def test_win_contains_player_name(self):
        """Win event string names the winner."""
        result = self._text(Event(type="win", player="Carol"))
        self.assertIn("Carol", result)

    def test_pass_contains_player_name(self):
        """Pass event string names the player who passed."""
        result = self._text(Event(type="pass", player="Bob"))
        self.assertIn("Bob", result)

    def test_bc_swap_names_both_cards_and_partner(self):
        """A Business Center swap line names the card given, the partner, and the card taken."""
        from events import event_bc_swap  # noqa: PLC0415

        result = self._text(event_bc_swap("Alice", "Wheat Field", "Bob", "Mine"))
        for expected in ("Wheat Field", "Bob", "Mine"):
            self.assertIn(expected, result)

    def test_every_event_type_logs_a_line_unless_declared_silent(self):
        """Each EventType yields text, except those in ColorTUIDisplay.SILENT_EVENTS, which yield None."""
        from typing import get_args  # noqa: PLC0415

        from color_tui import ColorTUIDisplay  # noqa: PLC0415

        all_types = set(get_args(EventType))
        silent = ColorTUIDisplay.SILENT_EVENTS
        self.assertLessEqual(silent, all_types, "SILENT_EVENTS names an event type that does not exist")
        for t in sorted(all_types):
            with self.subTest(event_type=t):
                result = self.to_str(_sample_event(t))
                if t in silent:
                    self.assertIsNone(result)
                else:
                    self.assertTrue(result, f"{t!r} renders nothing and is not declared silent")

    def test_unknown_event_type_is_silent(self):
        """Unrecognised event types return None rather than raising."""
        import dataclasses  # noqa: PLC0415

        e = Event(type="roll", player="X", value=1)
        e = dataclasses.replace(e, type="totally_unknown")  # type: ignore[arg-type]
        self.assertIsNone(self.to_str(e))


class TestCardsAndLandmarksMarkup(unittest.TestCase):
    """_cards_markup() and _landmarks_markup() reflect actual player deck state."""

    def setUp(self):
        from color_tui import _cards_markup, _landmarks_markup  # noqa: PLC0415

        self.cards_markup = _cards_markup
        self.landmarks_markup = _landmarks_markup

    def test_starting_deck_has_blue_and_green(self):
        """A fresh player has one blue card (Wheat Field) and one green card (Bakery)."""
        game = Game(players=2)
        result = self.cards_markup(game.players[0])
        self.assertIn("[blue]", result)
        self.assertIn("[green]", result)

    def test_no_landmarks_gives_all_empty_circles(self):
        """A player with no landmarks gets four ○ symbols."""
        game = Game(players=2)
        result = self.landmarks_markup(game.players[0])
        self.assertEqual(result.count("○"), 4)
        self.assertEqual(result.count("●"), 0)

    def test_owning_train_station_fills_first_circle(self):
        """hasTrainStation=True produces exactly one ● and it appears before any ○."""
        game = Game(players=2)
        player = game.players[0]
        player.hasTrainStation = True
        result = self.landmarks_markup(player)
        self.assertEqual(result.count("●"), 1)
        self.assertLess(result.index("●"), result.index("○"))

    def test_all_landmarks_gives_all_filled_circles(self):
        """A player with all four landmarks gets four ● symbols."""
        game = Game(players=2)
        player = game.players[0]
        player.hasTrainStation = True
        player.hasShoppingMall = True
        player.hasAmusementPark = True
        player.hasRadioTower = True
        result = self.landmarks_markup(player)
        self.assertEqual(result.count("●"), 4)
        self.assertEqual(result.count("○"), 0)

    def test_red_card_in_deck_shows_red_squares(self):
        """A player who owns a red card gets red squares in the card markup."""
        from harmonictook import Red  # noqa: PLC0415

        game = Game(players=2)
        player = game.players[0]
        red_card = Red("Cafe", 2, 1, 1, [3])
        red_card.owner = player
        player.deck.deck.append(red_card)
        result = self.cards_markup(player)
        self.assertIn("[red]", result)

    def test_empty_deck_shows_twelve_uncovered_rows(self):
        """A player with no establishment cards gets twelve '·' rows, one per die face."""
        game = Game(players=2)
        player = game.players[0]
        player.deck.deck.clear()
        result = self.cards_markup(player)
        self.assertEqual(result.count("·"), 12)
        self.assertEqual(result.count("│"), 12)


@pytest.mark.slow
class TestHarmonicTookAppUpdateState(unittest.IsolatedAsyncioTestCase):
    """HarmonicTookApp.update_state() and ColorTUIDisplay.show_state() wire game→widgets."""

    def _panel_content(self, panel: object) -> str:
        return str(getattr(panel, "_Static__content", ""))

    async def test_update_state_sets_market_text(self):
        """Market panel content contains real card names after update_state()."""
        from color_tui import MarketPanel  # noqa: PLC0415

        game = Game(players=2)
        app = _static_app(game)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            content = self._panel_content(app.query_one(MarketPanel))
            self.assertIn("Wheat Field", content)
            self.assertIn("Market", content)

    async def test_update_state_sets_player_names(self):
        """Each PlayerPanel contains the corresponding player's name."""
        from color_tui import PlayerPanel  # noqa: PLC0415

        game = Game(players=2)
        app = _static_app(game)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            panels = list(app.query(PlayerPanel))
            for panel, player in zip(panels, game.players):
                self.assertIn(player.name, self._panel_content(panel))

    async def test_update_state_sets_coin_count(self):
        """PlayerPanel reflects the player's current bank balance."""
        from color_tui import PlayerPanel  # noqa: PLC0415

        game = Game(players=2)
        game.players[0].deposit(7)
        app = _static_app(game)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            content = self._panel_content(list(app.query(PlayerPanel))[0])
            self.assertIn("10", content)  # 3 starting coins + 7 deposited

    async def test_update_state_marks_active_player(self):
        """The panel for the current player carries the 'active' CSS class."""
        from color_tui import PlayerPanel  # noqa: PLC0415

        game = Game(players=3)
        game.current_player_index = 1
        app = _static_app(game)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            panels = list(app.query(PlayerPanel))
            self.assertTrue(panels[1].has_class("active"))
            self.assertFalse(panels[0].has_class("active"))
            self.assertFalse(panels[2].has_class("active"))

    async def test_update_state_panel_count_matches_player_count(self):
        """Exactly N PlayerPanels are created for an N-player game."""
        from color_tui import PlayerPanel  # noqa: PLC0415

        for n in (2, 3, 4):
            with self.subTest(players=n):
                app = _static_app(Game(players=n))
                async with app.run_test(size=(120, 40)):
                    self.assertEqual(len(app.query(PlayerPanel)), n)

    async def test_events_put_the_roll_outcome_on_each_panel(self):
        """After a roll, the roller's panel shows the roll and what it paid; others show their result."""
        from color_tui import PlayerPanel  # noqa: PLC0415

        game = Game(players=2)
        ann, ben = (p.name for p in game.players)
        app = _static_app(game)
        async with app.run_test(size=(120, 40)) as pilot:
            app.add_events(
                [
                    Event(type="turn_start", player=ann),
                    Event(type="roll", player=ann, value=1),
                    Event(type="payout", player=ben, card="Wheat Field", value=1),
                ]
            )
            await pilot.pause()
            first, second = (self._panel_content(p) for p in app.query(PlayerPanel))
            self.assertIn("Rolled 1", first)
            self.assertIn("No payout", first)
            self.assertIn("1: +1 (Wheat Field)", second)

    async def test_show_state_via_display_updates_market(self):
        """The app's ColorTUIDisplay.show_state() refreshes the market panel."""
        from color_tui import MarketPanel  # noqa: PLC0415

        game = Game(players=2)
        app = _static_app(game)
        display = app.game_display
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            game.players[0].deposit(10)  # mutate state
            display.show_state(game)
            await pilot.pause()
            content = self._panel_content(app.query_one(MarketPanel))
            self.assertIn("Wheat Field", content)


@pytest.mark.slow
class TestHarmonicTookAppAddEvents(unittest.IsolatedAsyncioTestCase):
    """HarmonicTookApp.add_events() and ColorTUIDisplay.show_events() feed the EventLog."""

    async def test_single_event_adds_to_log(self):
        """A single renderable event adds exactly one line to the EventLog."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            before = len(app.query_one(EventLog).lines)
            app.add_events([Event(type="roll", player="Alice", value=4)])
            await pilot.pause()
            self.assertEqual(len(app.query_one(EventLog).lines), before + 1)

    def _line_text(self, log: object) -> str:
        """Flatten all rendered EventLog lines into a single searchable string."""
        return " ".join(
            "".join(seg.text for seg in strip)
            for strip in log.lines  # type: ignore[attr-defined]
        )

    async def test_event_text_appears_in_log(self):
        """The player name from a roll event is visible in the rendered EventLog."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            app.add_events([Event(type="roll", player="Zephyr", value=5)])
            await pilot.pause()
            self.assertIn("Zephyr", self._line_text(app.query_one(EventLog)))

    async def test_silent_event_does_not_add_to_log(self):
        """A silent event (collect) does not add a line to the EventLog."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            before = len(app.query_one(EventLog).lines)
            app.add_events([Event(type="collect", player="Alice", value=3)])
            await pilot.pause()
            self.assertEqual(len(app.query_one(EventLog).lines), before)

    async def test_mixed_batch_only_adds_renderable_events(self):
        """A batch with silent and renderable events adds only renderable ones."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            before = len(app.query_one(EventLog).lines)
            app.add_events(
                [
                    Event(type="roll", player="Alice", value=3),  # renderable
                    Event(type="collect", player="Alice", value=2),  # silent
                    Event(type="payout", card="Ranch", player="Alice", value=1),  # renderable
                ]
            )
            await pilot.pause()
            self.assertEqual(len(app.query_one(EventLog).lines), before + 2)

    async def test_show_events_via_display_appends_to_log(self):
        """The app's ColorTUIDisplay.show_events() appends to the EventLog."""
        from color_tui import EventLog  # noqa: PLC0415

        app = _static_app(Game(players=2))
        display = app.game_display
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            before = len(app.query_one(EventLog).lines)
            display.show_events([Event(type="pass", player="Bot1")])
            await pilot.pause()
            self.assertEqual(len(app.query_one(EventLog).lines), before + 1)
            self.assertIn("Bot1", self._line_text(app.query_one(EventLog)))


@pytest.mark.slow
class TestThreadingBridge(unittest.IsolatedAsyncioTestCase):
    """The app's TUIBridge methods cross between the game worker thread and the UI thread."""

    async def test_show_info_writes_to_event_log(self):
        """show_info() writes content to the EventLog."""
        from color_tui import EventLog  # noqa: PLC0415

        app = _static_app(Game(players=2))
        display = app.game_display

        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            before = len(app.query_one(EventLog).lines)
            display.show_info("informational message for the player")
            await pilot.pause()
            self.assertEqual(len(app.query_one(EventLog).lines), before + 1)

    async def test_blocking_prompt_on_ui_thread_raises_instead_of_deadlocking(self):
        """pick_one()/confirm() on the Textual event loop raise RuntimeError rather than hang."""
        from color_tui import HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            with self.assertRaises(RuntimeError):
                app.game_display.pick_one(["A", "B"])
            with self.assertRaises(RuntimeError):
                app.game_display.confirm("Continue?")

    async def test_bot_game_worker_logs_events(self):
        """A bot-only game started via HarmonicTookApp produces event log entries."""
        from color_tui import EventLog, HarmonicTookApp  # noqa: PLC0415

        app = HarmonicTookApp(make_game=lambda prompter: Game(players=2))

        async with app.run_test(size=(120, 40)) as pilot:
            # Worker thread started by on_mount(); let it run a few turns
            await pilot.pause(0.3)
            log = app.query_one(EventLog)
            self.assertGreater(len(log.lines), 0, "No events logged — worker thread may not have started")


class TestPostGameMenu(unittest.IsolatedAsyncioTestCase):
    """After each game the worker asks Rematch / New Match / Quit and acts on the answer."""

    async def _run_worker(self, answers: list[str]):
        """Run _game_worker with game.run stubbed out and pick_one answering from answers.

        Returns (app, game.run call count, game.reset call count, EventLog line counts seen at each prompt).
        """
        from color_tui import EventLog  # noqa: PLC0415

        game = Game(players=2)
        app = _static_app(game)
        log_lines_at_prompt: list[int] = []
        remaining = list(answers)

        def answer(options, prompt=""):
            log_lines_at_prompt.append(len(app.query_one(EventLog).lines))
            return remaining.pop(0)

        with patch.object(game, "run") as run, patch.object(game, "reset", wraps=game.reset) as reset:
            with patch.object(app.game_display, "pick_one", side_effect=answer):
                async with app.run_test(size=(120, 40)) as pilot:
                    await pilot.pause()
                    app.render_info("line from the finished game")
                    await pilot.pause()
                    worker = threading.Thread(target=app._game_worker, args=(game,), daemon=True)
                    worker.start()
                    await asyncio.get_running_loop().run_in_executor(None, worker.join, 5)
                    self.assertFalse(worker.is_alive(), "worker did not exit after the final menu answer")
        return app, run.call_count, reset.call_count, log_lines_at_prompt

    async def test_rematch_resets_clears_log_and_plays_again(self):
        """Rematch resets the game, clears the event log, and runs another game before asking again."""
        app, runs, resets, lines_at_prompt = await self._run_worker(["Rematch", "Quit"])
        self.assertEqual(runs, 2)
        self.assertEqual(resets, 1)
        self.assertGreater(lines_at_prompt[0], 0)
        self.assertEqual(lines_at_prompt[1], 0, "event log was not cleared for the rematch")
        self.assertFalse(app.new_match_requested)

    async def test_new_match_exits_and_requests_new_match(self):
        """New Match exits the app with new_match_requested set, so main() sets up a fresh table."""
        app, runs, resets, _ = await self._run_worker(["New Match"])
        self.assertEqual((runs, resets), (1, 0))
        self.assertTrue(app.new_match_requested)

    async def test_quit_exits_without_new_match(self):
        """Quit exits the app without requesting a new match."""
        app, runs, resets, _ = await self._run_worker(["Quit"])
        self.assertEqual((runs, resets), (1, 0))
        self.assertFalse(app.new_match_requested)


@pytest.mark.slow
class TestHumanKeyHandling(unittest.IsolatedAsyncioTestCase):
    """Keypresses answer the pending pick_one/confirm prompt, which a worker thread is blocked on."""

    def _app(self):
        from color_tui import HarmonicTookApp  # noqa: PLC0415

        return HarmonicTookApp()

    def _io_panel_content(self, app: object) -> str:
        from color_tui import IOPanel  # noqa: PLC0415

        panel = app.query_one(IOPanel)  # type: ignore[attr-defined]
        return str(getattr(panel, "_Static__content", ""))

    async def _press(self, pilot, *keys: str) -> None:
        for key in keys:
            await pilot.press(key)
        await pilot.pause()

    async def _pick(self, options: list, *keys: str) -> list:
        """Ask pick_one(options) on a worker thread, press keys, and return what it answered."""
        app = self._app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            thread, answers = _ask_in_thread(app.game_display.pick_one, options)
            await pilot.pause(0.1)
            await self._press(pilot, *keys)
            thread.join(timeout=2.0)
        return answers

    async def test_number_and_enter_resolve_pick_one(self):
        """Typing a digit and pressing Enter makes pick_one return the matching option."""
        self.assertEqual(await self._pick(["Wheat Field", "Ranch", "Pass"], "2", "enter"), ["Ranch"])

    async def test_multi_digit_and_enter_resolve_pick_one(self):
        """Typing a two-digit number and Enter returns option[idx]."""
        options = [f"Option {i}" for i in range(1, 12)]  # 11 options
        self.assertEqual(await self._pick(options, "1", "1", "enter"), ["Option 11"])

    async def test_backspace_corrects_buffer(self):
        """Backspace removes the last typed digit; Enter answers with the corrected index."""
        self.assertEqual(await self._pick(["A", "B", "C"], "2", "backspace", "3", "enter"), ["C"])

    async def test_extra_digits_rejected_after_cap(self):
        """Once the buffer hits its digit cap, further digits are ignored."""
        # 3 options → 1-digit cap: "12" is held as "1", so the answer is option 1.
        self.assertEqual(await self._pick(["A", "B", "C"], "1", "2", "enter"), ["A"])

    async def test_invalid_entries_leave_prompt_waiting_for_a_valid_one(self):
        """Out-of-range numbers, Enter on an empty buffer, and Backspace on an empty buffer don't answer."""
        cases = {
            "out of range": ("9", "enter", "backspace"),
            "enter on empty buffer": ("enter",),
            "backspace on empty buffer": ("backspace", "backspace"),
        }
        for label, invalid_keys in cases.items():
            with self.subTest(label):
                app = self._app()
                async with app.run_test(size=(120, 40)) as pilot:
                    await pilot.pause()
                    thread, answers = _ask_in_thread(app.game_display.pick_one, ["A", "B"])
                    await pilot.pause(0.1)
                    await self._press(pilot, *invalid_keys)
                    self.assertTrue(thread.is_alive(), "an invalid entry answered the prompt")
                    await self._press(pilot, "2", "enter")
                    thread.join(timeout=2.0)
                self.assertEqual(answers, ["B"])

    async def test_y_and_n_answer_confirm(self):
        """'y' makes confirm return True; 'n' makes it return False."""
        for key, expected in (("y", True), ("n", False)):
            with self.subTest(key=key):
                app = self._app()
                async with app.run_test(size=(120, 40)) as pilot:
                    await pilot.pause()
                    thread, answers = _ask_in_thread(app.game_display.confirm, "Roll two dice?")
                    await pilot.pause(0.1)
                    await self._press(pilot, key)
                    thread.join(timeout=2.0)
                self.assertEqual(answers, [expected])

    async def test_enter_answers_confirm_only_when_it_has_a_default(self):
        """Enter returns the default of a "[y/N]" question; without a default it waits for y or n."""
        app = self._app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            thread, answers = _ask_in_thread(app.game_display.confirm, "Custom names? [y/N] ", False)
            await pilot.pause(0.1)
            await self._press(pilot, "enter")
            thread.join(timeout=2.0)
            self.assertEqual(answers, [False])

            thread, answers = _ask_in_thread(app.game_display.confirm, "Swap cards? ")
            await pilot.pause(0.1)
            await self._press(pilot, "enter")
            await pilot.pause(0.1)
            self.assertTrue(thread.is_alive(), "Enter answered a question that has no default")
            await self._press(pilot, "y")
            thread.join(timeout=2.0)
        self.assertEqual(answers, [True])

    async def test_keys_before_a_prompt_do_not_answer_it(self):
        """Keys pressed while nothing is being asked are not applied to the next prompt."""
        app = self._app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await self._press(pilot, "1", "y", "enter")
            thread, answers = _ask_in_thread(app.game_display.pick_one, ["A", "B"])
            await pilot.pause(0.1)
            self.assertTrue(thread.is_alive(), "stale keys answered the prompt")
            await self._press(pilot, "2", "enter")
            thread.join(timeout=2.0)
        self.assertEqual(answers, ["B"])

    async def test_io_panel_shows_options_and_typed_digits(self):
        """While pick_one waits, the IOPanel lists numbered options and echoes the digits typed."""
        options = [f"Option {i}" for i in range(1, 12)]  # 11 options → 2-digit cap
        app = self._app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            thread, answers = _ask_in_thread(app.game_display.pick_one, options)
            await pilot.pause(0.1)
            listing = self._io_panel_content(app)
            await self._press(pilot, "1")
            after_one = self._io_panel_content(app)
            await self._press(pilot, "1")
            after_two = self._io_panel_content(app)
            await self._press(pilot, "enter")
            thread.join(timeout=2.0)

        for i, opt in enumerate(options, 1):
            self.assertIn(f"{i}.", listing)
            self.assertIn(opt, listing)
        self.assertIn("> 1_", after_one)
        self.assertIn("> 11_", after_two)
        self.assertEqual(answers, ["Option 11"])


if __name__ == "__main__":
    unittest.main(buffer=True)
