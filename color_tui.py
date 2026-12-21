#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# color_tui.py — ColorTUIDisplay: full-screen Textual TUI for Harmonic Took.
#
# Requires: pip install "harmonictook[tui]"  (textual and rich)

from __future__ import annotations

import asyncio
import threading
from typing import Callable, Protocol, TypeVar, cast

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.events import Key
from textual.widgets import RichLog, Static

from events import Event
from harmonictook import (
    Blue,
    BusinessCenter,
    Game,
    Green,
    HumanInput,
    Red,
    Renderer,
    Stadium,
    TVStation,
)

T = TypeVar("T")

# ── Widgets ───────────────────────────────────────────────────────────────────


class MarketPanel(Static):
    """Top strip listing available market cards and their quantities."""

    DEFAULT_CSS = """
    MarketPanel {
        height: auto;
        border: solid $success-darken-1;
        padding: 0 1;
    }
    """


class PlayerPanel(Static):
    """One player's board: name, coins, card stacks, landmark row."""

    DEFAULT_CSS = """
    PlayerPanel {
        width: 1fr;
        height: 100%;
        border: solid grey;
        padding: 0 1;
    }
    PlayerPanel.active {
        border: solid white;
    }
    """


class EventLog(RichLog):
    """Scrolling log of game events."""

    DEFAULT_CSS = """
    EventLog {
        height: 1fr;
        max-height: 7;
        border: solid $primary-darken-1;
        margin-top: 0;
        padding: 0 1;
    }
    """


class IOPanel(Static):
    """Current player's available actions or prompt."""

    DEFAULT_CSS = """
    IOPanel {
        height: 2fr;
        border: solid $warning-darken-1;
        padding: 0 1;
        overflow-y: auto;
        overflow-x: hidden;
    }
    """


# ── Placeholder data ──────────────────────────────────────────────────────────

_PLACEHOLDER_MARKET = (
    "Market\n"
    "[blue]   1[/blue] Wheat Field            [blue]▓▓▓▓▓▓[/blue]    $1  │  "
    "[green]   4[/green] Convenience Store      [green]▓▓▓▓▓▓[/green]    $2  │  "
    "[green]   7[/green] Cheese Factory         [green]▓▓▓▓▓▓[/green]    $5 \n"
    "[blue]   2[/blue] Ranch                  [blue]▓▓▓▓▓▓[/blue]    $1  │  "
    "[blue]   5[/blue] Forest                 [blue]▓▓▓▓▓▓[/blue]    $3  │  "
    "[green]   8[/green] Furniture Factory      [green]▓▓▓▓▓▓[/green]    $3 \n"
    "[green] 2-3[/green] Bakery                 [green]▓▓▓▓▓▓[/green]    $1  │  "
    "[magenta]   6[/magenta] TV Station             [magenta]▓[/magenta]░░░░░ $7  │  "
    "[blue]   9[/blue] Mine                   [blue]▓▓▓▓▓▓[/blue]    $6 \n"
    "[red]   3[/red] Cafe                   [red]▓▓▓▓▓▓[/red]    $2  │  "
    "[magenta]   6[/magenta] Business Center        [magenta]▓[/magenta]░░░░░ $8  │  "
    "[red]9-10[/red] Family Restaurant      [red]▓▓▓▓▓▓[/red]    $3 \n"
    "[dim]   ★ Train Station          ░░░░░░ $4 [/dim] │  "
    "[magenta]   6[/magenta] Stadium                [magenta]▓[/magenta]░░░░░ $6  │  "
    "[blue]  10[/blue] Apple Orchard          [blue]▓▓▓▓▓▓[/blue]    $3 \n"
    "                                      │  "
    "                                      │  "
    "[green]11-12[/green] Farmer's Market         [green]▓▓▓▓▓▓[/green]    $2 "
)

_PLACEHOLDER_PLAYERS = [
    (
        "Alice",
        12,
        " 1│[blue]█[/blue]\n 2│[blue]█[/blue] [green]██[/green]\n 3│[green]██[/green]\n"
        " 4│·\n 5│·\n 6│[magenta]█[/magenta]\n 7│·\n 8│·\n 9│·\n10│·\n11│·\n12│·",
        "[#FF8700]●[/#FF8700] [dim]○[/dim] [dim]○[/dim] [dim]○[/dim]",
        True,
    ),
    (
        "Bob",
        5,
        " 1│[blue]█[/blue]\n 2│[green]█[/green]\n 3│[green]█[/green]\n"
        " 4│·\n 5│·\n 6│·\n 7│·\n 8│·\n 9│·\n10│·\n11│·\n12│·",
        "[dim]○[/dim] [dim]○[/dim] [dim]○[/dim] [dim]○[/dim]",
        False,
    ),
    (
        "Carol",
        0,
        " 1│[blue]█[/blue]\n 2│[green]█[/green]\n 3│[green]█[/green]\n"
        " 4│·\n 5│·\n 6│·\n 7│·\n 8│·\n 9│·\n10│·\n11│·\n12│·",
        "[dim]○[/dim] [dim]○[/dim] [dim]○[/dim] [dim]○[/dim]",
        False,
    ),
]

_PLACEHOLDER_EVENTS = [
    "Alice rolled a 6.",
    "Ranch pays 1 coin to Alice.",
    "Alice bought a Bakery for 1 coin, and now has 11 coins.",
]

_PLACEHOLDER_IO = "[1] Buy a card   [2] Pass   [3] Show available cards"


# ── Helpers ───────────────────────────────────────────────────────────────────


def _player_markup(
    name: str, coins: int, cards: str, landmarks: str, active: bool, outcome: tuple[str, ...] = ()
) -> str:  # pragma: no mutate block
    marker = "▶" if active else " "
    summary = "".join(f"\n[bold #FFD700]{escape(line)}[/]" for line in outcome)
    return f"{marker} {name}\n  {coins} coins\n{cards}\n{landmarks}{summary}"


def _turn_outcomes(events: list[Event], names: list[str]) -> dict[str, tuple[str, ...]]:
    """What the current turn's roll did to each player, as short panel lines.

    The roller gets two lines ("Rolled 6", then "Steal 5 (TV Station)" or "No payout"); everyone
    else one ("6: -5 (TV Station)", "6: no payout"), plus a second when a gain and a loss both land.
    Empty until the turn's dice settle.
    events is everything since the turn started; a Radio Tower re-roll replaces the roll.
    """
    roller = ""
    roll: int | None = None
    doubles = False
    # per player: (label, amount, card); label is "+", "-", a roller's verb, or a swap's full text
    parts: dict[str, list[tuple[str, int, str]]] = {}
    for e in events:
        if e.type == "turn_start":
            roller, roll, parts = e.player, None, {}
        elif e.type == "roll":
            roller, roll, doubles, parts = e.player, e.value, e.is_doubles, {}
        elif e.type == "payout":
            parts.setdefault(e.player, []).append(("+", e.value, e.card))
        elif e.type == "bc_bot_payout":
            parts.setdefault(e.player, []).append(("+", e.value, "Business Center"))
        elif e.type in ("steal", "collect"):
            verb = "Steal" if e.type == "steal" else "Collect"
            parts.setdefault(e.player, []).append((verb if e.player == roller else "+", e.value, e.card))
            parts.setdefault(e.target, []).append(("-", e.value, e.card))
        elif e.type == "bc_swap":
            parts.setdefault(e.player, []).append((f"Swapped {e.card} for {e.target_card}", 0, ""))
            parts.setdefault(e.target, []).append((f"Swapped {e.target_card} for {e.card}", 0, ""))
    if roll is None:
        return {}

    def summarize(entries: list[tuple[str, int, str]]) -> list[str]:
        amounts: dict[str, int] = {}
        cards: dict[str, list[str]] = {}
        for label, amount, card in entries:
            amounts[label] = amounts.get(label, 0) + amount
            if card and card not in cards.setdefault(label, []):
                cards[label].append(card)
        pieces = []
        for label, amount in amounts.items():
            if label in ("+", "-"):
                pieces.append(f"{label}{amount} ({', '.join(cards[label])})")
            elif label in ("Steal", "Collect"):
                pieces.append(f"{label} {amount} ({', '.join(cards[label])})")
            else:
                pieces.append(label)
        return pieces

    outcomes: dict[str, tuple[str, ...]] = {}
    for name in names:
        pieces = summarize(parts.get(name, []))
        if name == roller:
            outcomes[name] = (f"Rolled {roll}" + (" (doubles)" if doubles else ""), ", ".join(pieces) or "No payout")
        elif len(pieces) > 1:
            outcomes[name] = (f"{roll}: {pieces[0]}", ", ".join(pieces[1:]))
        else:
            outcomes[name] = (f"{roll}: {pieces[0] if pieces else 'no payout'}",)
    return outcomes


def _cards_markup(player: object) -> str:  # pragma: no mutate block
    """12-row die-coverage grid: one row per face (1–12), colored by card type."""
    deck = player.deck.deck  # type: ignore[attr-defined]
    lines: list[str] = []
    for face in range(1, 13):
        cards_on_face = [c for c in deck if face in getattr(c, "hitsOn", [])]
        blues = sum(1 for c in cards_on_face if isinstance(c, Blue))
        greens = sum(1 for c in cards_on_face if isinstance(c, Green))
        reds = sum(1 for c in cards_on_face if isinstance(c, Red))
        purples = sum(1 for c in cards_on_face if isinstance(c, (Stadium, TVStation, BusinessCenter)))
        parts: list[str] = []
        if blues:
            parts.append(f"[blue]{'█' * blues}[/blue]")
        if greens:
            parts.append(f"[green]{'█' * greens}[/green]")
        if reds:
            parts.append(f"[red]{'█' * reds}[/red]")
        if purples:
            parts.append(f"[magenta]{'█' * purples}[/magenta]")
        coverage = " ".join(parts) if parts else "·"
        lines.append(f"{face:2d}│{coverage}")
    return "\n".join(lines)


def _landmarks_markup(player: object) -> str:  # pragma: no mutate block
    """Produce ● ○ symbols for each of the four landmark slots."""
    flags = [
        player.hasTrainStation,  # type: ignore[attr-defined]
        player.hasShoppingMall,  # type: ignore[attr-defined]
        player.hasAmusementPark,  # type: ignore[attr-defined]
        player.hasRadioTower,  # type: ignore[attr-defined]
    ]
    return " ".join("[#FF8700]●[/#FF8700]" if f else "[dim]○[/dim]" for f in flags)


def _market_markup(game: Game) -> str:  # pragma: no mutate block
    """Three-column market: face │ name │ colored stack bar │ price.

    Cards sorted by die face, arranged column-major (read down each column).
    Cards the active player cannot afford are dimmed.
    ▓ = cards in stock (colored by type);  ░ = empty slot.

    Field widths are derived from the cards that land in each column, so the
    layout adapts automatically to variant rulesets with different card sets.
    Cell total: face_w + 1 + name_w + 1 + 6(bar) + 1 + 1($) + cost_w = 37.
    Three cells + two " │ " separators = 117 chars ≤ 118-char content area.
    """
    _CELL_WIDTH = 37

    market = game.get_market_state()
    player = game.get_current_player()

    card_lookup: dict[str, object] = {}
    for card in game.market.deck:  # type: ignore[attr-defined]
        if card.name not in card_lookup:
            card_lookup[card.name] = card

    sorted_names = sorted(
        market.keys(),
        key=lambda n: card_lookup[n].sortvalue() if n in card_lookup else 999.0,  # type: ignore[union-attr]
    )

    n_cols = 3
    n_rows = max(1, (len(sorted_names) + n_cols - 1) // n_cols)

    def _face_str(card: object) -> str:
        hits = sorted(card.hitsOn)  # type: ignore[attr-defined]
        if hits == [99]:
            return "★"
        if len(hits) == 1:
            return str(hits[0])
        return f"{hits[0]}-{hits[-1]}"

    # Measure each column's cards to derive tight field widths
    col_face_w: list[int] = []
    col_cost_w: list[int] = []
    for c in range(n_cols):
        col_cards = [card_lookup[n] for n in sorted_names[c * n_rows : (c + 1) * n_rows] if n in card_lookup]
        col_face_w.append(max((len(_face_str(card)) for card in col_cards), default=1))
        col_cost_w.append(max((len(str(card.cost)) for card in col_cards), default=1))  # type: ignore[attr-defined]

    # name fills the remainder so every cell hits _CELL_WIDTH visible chars
    col_name_w = [_CELL_WIDTH - fw - cw - 10 for fw, cw in zip(col_face_w, col_cost_w)]

    cells: list[str] = []
    for i, name in enumerate(sorted_names):
        col = i // n_rows
        fw, nw, cw = col_face_w[col], col_name_w[col], col_cost_w[col]

        qty = market[name]
        card = card_lookup.get(name)
        if card is None:
            continue

        face_str = _face_str(card)
        cost = card.cost  # type: ignore[attr-defined]
        affordable = player.bank >= cost  # type: ignore[attr-defined]

        if isinstance(card, Blue):
            color = "blue"
        elif isinstance(card, Green):
            color = "green"
        elif isinstance(card, Red):
            color = "red"
        else:
            color = "magenta"

        name_str = f"{name[:nw]:<{nw}s}"

        if affordable:
            filled = f"[{color}]{'▓' * qty}[/{color}]" if qty > 0 else ""
            empty = "░" * (6 - qty)
            cells.append(f"[{color}]{face_str:>{fw}s}[/{color}] {name_str} {filled}{empty} ${cost:>{cw}d}")
        else:
            filled = "▓" * qty if qty > 0 else ""
            empty = "░" * (6 - qty)
            cells.append(f"[dim]{face_str:>{fw}s} {name_str} {filled}{empty} ${cost:>{cw}d}[/dim]")

    blank = " " * _CELL_WIDTH
    rows: list[str] = []
    for r in range(n_rows):
        row_cells = [cells[c * n_rows + r] if c * n_rows + r < len(cells) else blank for c in range(n_cols)]
        rows.append(" │ ".join(row_cells))

    return "Market\n" + "\n".join(rows)


def _event_to_str(event: Event) -> str | None:
    """Convert a game Event to a log string, or None if the event is silent in the TUI."""
    t = event.type
    if t in ColorTUIDisplay.SILENT_EVENTS:
        return None
    if t == "turn_start":
        return f"--- {event.player}'s turn ---"
    if t == "roll":
        return f"{event.player} rolled a {event.value}."
    if t == "reroll":
        return f"{event.player} uses the Radio Tower to re-roll!"
    if t == "card_activates":
        return f"{event.player}'s {event.card} activates on a {event.value}..."
    if t == "payout":
        return f"{event.card} pays out {event.value} to {event.player}."
    if t == "payout_skip":
        return f"{event.player} didn't roll the dice — no payout from {event.card}."
    if t == "factory_count":
        cat = Green._category_names.get(event.card_type, str(event.card_type))
        return f"{event.player} has {event.value} {cat} cards..."
    if t == "steal":
        return f"{event.player} collected {event.value} coins from {event.target}."
    if t == "steal_activate":
        return f"{event.player} activates TV Station!"
    if t == "steal_target":
        return f"{event.player} targets {event.target}!"
    if t == "steal_no_target":
        return "No valid targets for TV Station."
    if t == "steal_skip":
        return "TV Station doesn't activate (not die roller's turn)."
    if t == "bc_activate":
        return f"{event.player} activates Business Center!"
    if t == "bc_bot_payout":
        return f"{event.player} gets {event.value} coins (no swap)."
    if t == "bc_swap":
        return f"Swapped {event.card} for {event.target}'s {event.target_card}."
    if t == "bc_skip":
        return "Business Center doesn't activate (not die roller's turn)."
    if t == "buy":
        return f"{event.player} bought {event.card} for {event.value} coins, and now has {event.remaining_bank} coins."
    if t == "buy_failed":
        return f"Sorry: {event.card} costs {event.value} and {event.player} only has {event.remaining_bank}."
    if t == "buy_not_found":
        return f"Sorry: we don't have anything called '{event.card}'."
    if t == "pass":
        return f"{event.player} passes this turn."
    if t == "win":
        return f"{event.player} wins!"
    if t == "doubles_bonus":
        return f"{event.player} rolled doubles and gets to go again!"
    return None  # unknown event type — fail silently


# ── App ───────────────────────────────────────────────────────────────────────


class HarmonicTookApp(App):
    """Full-screen Harmonic Took TUI."""

    TITLE = "Harmonic Took"
    BINDINGS = [("q", "quit", "Quit")]
    CSS = """
    #main { height: auto; }
    #player-area { height: 19; }  /* 15 lines of board + 2 roll-outcome lines + border */
    #bottom-area { height: 1fr; }
    """

    def __init__(self, make_game: Callable[[HumanInput], Game] | None = None, autoplay: bool = True) -> None:
        """Build the app, its ColorTUIDisplay, and (if make_game is given) the game.

        make_game receives the app's display as the prompter for human players and
        returns the Game to play. Without it the app shows a placeholder layout.
        autoplay=False renders the game without starting the game worker thread.
        """
        super().__init__()
        self._answer_ready = threading.Event()
        self._answer: object = None
        self._prompt_mode: str | None = None  # "pick_one" | "confirm" | None
        self._confirm_default: bool | None = None  # answer for Enter in confirm mode, if any
        self._prompt_options: list = []
        self._key_buffer: str = ""
        self._last_prompt: str = ""
        self._prompt_formatter: Callable[..., str] = str
        self._autoplay = autoplay
        self._turn_events: list[Event] = []  # since the current turn started, for the panels' outcome lines
        self.new_match_requested: bool = False
        self.game_display = ColorTUIDisplay(self)
        self.game: Game | None = make_game(self.game_display) if make_game is not None else None

    def compose(self) -> ComposeResult:
        with Vertical(id="main"):
            yield MarketPanel(_PLACEHOLDER_MARKET if self.game is None else "", id="market")
            with Horizontal(id="player-area"):
                if self.game is None:
                    for name, coins, cards, landmarks, active in _PLACEHOLDER_PLAYERS:
                        yield PlayerPanel(
                            _player_markup(name, coins, cards, landmarks, active),
                            classes="active" if active else "inactive",
                        )
                else:
                    active_player = self.game.get_current_player()
                    for player in self.game.players:
                        yield PlayerPanel(
                            "",
                            classes="active" if player is active_player else "inactive",
                        )
        with Vertical(id="bottom-area"):
            yield EventLog(id="event-log")
            yield IOPanel(_PLACEHOLDER_IO if self.game is None else "", id="io-panel")

    def on_mount(self) -> None:
        if self.game is not None:
            self.update_state(self.game)
            if self._autoplay:
                threading.Thread(target=self._game_worker, args=(self.game,), daemon=True).start()
        else:
            log = self.query_one(EventLog)
            for line in _PLACEHOLDER_EVENTS:
                log.write(line)

    def add_events(self, events: list[Event]) -> None:
        """Write renderable events to the EventLog (silent ones are dropped) and refresh the roll outcomes."""
        log = self.query_one(EventLog)
        for event in events:
            if event.type == "turn_start":
                self._turn_events = []
            self._turn_events.append(event)
            text = _event_to_str(event)
            if text is not None:
                log.write(text)
        if self.game is not None:
            self.update_state(self.game)

    def update_state(self, game: Game) -> None:
        """Repopulate all panels from current game state. Safe to call from any thread."""
        self.query_one(MarketPanel).update(_market_markup(game))

        active_player = game.get_current_player()
        outcomes = _turn_outcomes(self._turn_events, [p.name for p in game.players])
        for panel, player in zip(self.query(PlayerPanel), game.players):
            is_active = player is active_player
            state = game.get_player_state(player)
            width = panel.content_size.width  # 0 before the first layout
            outcome = tuple(
                line if width <= 0 or len(line) <= width else line[: width - 1] + "…"
                for line in outcomes.get(player.name, ())
            )
            panel.update(
                _player_markup(
                    state["name"],
                    state["bank"],
                    _cards_markup(player),
                    _landmarks_markup(player),
                    active=is_active,
                    outcome=outcome,
                )
            )
            panel.set_class(is_active, "active")
            panel.set_class(not is_active, "inactive")

    def _game_worker(self, game: Game) -> None:
        """Run the game loop in a background thread.

        After each game, shows a post-game menu. Rematch resets and replays;
        New Match / Quit set new_match_requested and exit the Textual app.
        Exceptions are swallowed silently: the app may exit during test teardown
        while a turn is in progress, causing call_from_thread() to raise.
        """
        _MENU = ["Rematch", "New Match", "Quit"]
        try:
            while True:
                game.run(display=self.game_display)
                choice = self.game_display.pick_one(_MENU, prompt="Play again? ")
                if choice == "Rematch":
                    game.reset()
                    self.call_from_thread(self.query_one(EventLog).clear)
                    self.call_from_thread(self.update_state, game)
                else:
                    self.new_match_requested = choice == "New Match"
                    self.call_from_thread(self.action_quit)
                    return
        except Exception:  # noqa: BLE001
            pass

    # ── TUIBridge: thread-safe entry points used by ColorTUIDisplay ──────────────

    def render_events(self, events: list[Event]) -> None:
        """Append renderable events to the EventLog from any thread."""
        self._on_ui(self.add_events, events)

    def render_state(self, game: Game) -> None:
        """Refresh the market and player panels from any thread."""
        self._on_ui(self.update_state, game)

    def render_info(self, content: str) -> None:
        """Write informational text to the EventLog from any thread."""
        self._on_ui(self._write_info, content)

    def ask_pick_one(self, options: list[T], formatter: Callable[[T], str]) -> T:
        """Show a numbered menu and block until the player picks; return the chosen item.

        Must run on a worker thread: the app's own thread is the one that reads the keys.
        """
        self._refuse_ui_thread("ask_pick_one")
        self._answer_ready.clear()
        self.call_from_thread(self._show_prompt, options, formatter)
        self._answer_ready.wait()
        return cast(T, self._answer)  # on_key resolves pick_one with one of options

    def ask_confirm(self, prompt: str, default: bool | None = None) -> bool:
        """Show a yes/no prompt and block until the player answers; Enter answers default if given.

        Must run on a worker thread: the app's own thread is the one that reads the keys.
        """
        self._refuse_ui_thread("ask_confirm")
        self._answer_ready.clear()
        self.call_from_thread(self._show_confirm_prompt, prompt, default)
        self._answer_ready.wait()
        return bool(self._answer)

    @staticmethod
    def _refuse_ui_thread(method: str) -> None:
        """Raise instead of deadlocking when a blocking prompt is requested on the UI thread."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return  # no event loop in this thread: a worker thread, safe to block
        raise RuntimeError(
            f"HarmonicTookApp.{method}() blocks until a key is pressed, so it must run on the "
            "game worker thread, not the Textual event loop (which would never see the key)"
        )

    def _on_ui(self, fn: Callable[..., object], /, *args: object) -> None:
        """Run fn(*args) on the UI thread: directly if already there, else via call_from_thread()."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self.call_from_thread(fn, *args)
            return
        fn(*args)

    # ── Prompt state (UI thread only) ────────────────────────────────────────────

    def _show_prompt(self, options: list, formatter: Callable[..., str]) -> None:
        """Update IOPanel with a numbered choice list and enter pick_one mode."""
        self._prompt_options = list(options)
        self._prompt_formatter = formatter
        self._prompt_mode = "pick_one"
        self._key_buffer = ""
        self._refresh_io_panel()

    def _show_confirm_prompt(self, prompt: str, default: bool | None) -> None:
        """Update IOPanel with a yes/no prompt and enter confirm mode."""
        self._prompt_mode = "confirm"
        self._confirm_default = default
        self.query_one(IOPanel).update(prompt.replace("[", "\\["))

    def _write_info(self, content: str) -> None:
        """Write informational content to the EventLog."""
        self.query_one(EventLog).write(content)

    def _refresh_io_panel(self) -> None:
        """Redraw the IOPanel with cursor first so it is never scrolled off-screen."""
        if self._prompt_mode == "pick_one":
            self._last_prompt = self._format_prompt_options(self._prompt_options, self._prompt_formatter)
        panel = self.query_one(IOPanel)
        panel.update(f"> {self._key_buffer}_\n{self._last_prompt}")
        panel.scroll_home(animate=False)

    def _io_content_width(self) -> int:
        """Return usable content width for IOPanel text (excluding chrome/padding)."""
        panel = self.query_one(IOPanel)
        return max(20, panel.size.width - 4)

    def _io_content_height(self) -> int:
        """Return number of lines available for the option list (excluding the '> _' input line)."""
        panel = self.query_one(IOPanel)
        return max(1, panel.size.height - 1)

    def _format_prompt_options(self, options: list, formatter: Callable[..., str]) -> str:
        """Format options in one column, or two columns only when the list would overflow."""
        if not options:
            return ""
        index_w = len(str(len(options)))
        labels = [f"{i + 1:{index_w}}. {str(formatter(opt))}" for i, opt in enumerate(options)]
        max_width = self._io_content_width()
        max_lines = self._io_content_height()
        # Use two columns only when single column would exceed the panel height.
        max_cols = 2 if len(labels) > max_lines else 1
        return self._arrange_labels(labels, max_width=max_width, max_cols=max_cols)

    @staticmethod
    def _arrange_labels(labels: list[str], max_width: int, max_cols: int = 2) -> str:
        """Lay out labels in the widest column count that fits within max_width."""

        def _truncate(text: str, width: int) -> str:
            if width <= 0:
                return ""
            if len(text) <= width:
                return text
            if width <= 3:
                return text[:width]
            return text[: width - 3] + "..."

        if not labels:
            return ""
        upper_cols = min(max_cols, len(labels))
        sep = 3
        for n_cols in range(upper_cols, 0, -1):
            n_rows = (len(labels) + n_cols - 1) // n_cols
            per_col_budget = max(8, (max_width - sep * (n_cols - 1)) // n_cols)
            cols = [
                [_truncate(cell, per_col_budget) for cell in labels[c * n_rows : (c + 1) * n_rows]]
                for c in range(n_cols)
            ]
            col_widths = [max((len(cell) for cell in col), default=0) for col in cols]
            if sum(col_widths) + (sep * (n_cols - 1)) > max_width:
                continue
            rows: list[str] = []
            for r in range(n_rows):
                padded_cells = []
                for c in range(n_cols):
                    text = cols[c][r] if r < len(cols[c]) else ""
                    padded_cells.append(f"{text:<{col_widths[c]}}")
                rows.append((" " * sep).join(escape(cell) for cell in padded_cells).rstrip())
            return "\n".join(rows)
        return "\n".join(escape(_truncate(label, max_width)) for label in labels)

    def _resolve(self, value: object) -> None:
        """Answer the pending prompt, clear the IOPanel, and wake the waiting worker thread."""
        self._prompt_mode = None
        self._prompt_options = []
        self._key_buffer = ""
        self.query_one(IOPanel).update("")
        self._answer = value
        self._answer_ready.set()

    def on_key(self, event: Key) -> None:
        """Route keypresses to the pending prompt, if any."""
        if self._prompt_mode == "confirm":
            if event.character in ("y", "Y"):
                event.stop()
                self._resolve(True)
            elif event.character in ("n", "N"):
                event.stop()
                self._resolve(False)
            elif event.key == "enter" and self._confirm_default is not None:
                event.stop()
                self._resolve(self._confirm_default)
        elif self._prompt_mode == "pick_one":
            if event.key == "backspace":
                self._key_buffer = self._key_buffer[:-1]
                self._refresh_io_panel()
                event.stop()
            elif event.key == "enter":
                try:
                    idx = int(self._key_buffer) - 1
                except ValueError:
                    return
                if 0 <= idx < len(self._prompt_options):
                    event.stop()
                    self._key_buffer = ""
                    self._resolve(self._prompt_options[idx])
            elif event.character is not None and event.character.isdigit():
                # Cap buffer at the number of digits needed to express the
                # highest valid index (e.g. 9 options → 1 digit; 10 → 2 digits).
                max_digits = len(str(len(self._prompt_options)))
                if len(self._key_buffer) < max_digits:
                    self._key_buffer += event.character
                    self._refresh_io_panel()
                event.stop()


# ── ColorTUIDisplay ───────────────────────────────────────────────────────────


class TUIBridge(Protocol):
    """What ColorTUIDisplay needs from the full-screen app. HarmonicTookApp implements it.

    A Protocol rather than an ABC because Textual's App has its own metaclass, and
    combining it with ABCMeta raises "metaclass conflict". All methods are safe to call
    from the game worker thread; the ask_* methods block until the player answers and
    refuse (RuntimeError) to run on the UI thread, where they would deadlock.
    """

    def render_events(self, events: list[Event]) -> None: ...
    def render_state(self, game: Game) -> None: ...
    def render_info(self, content: str) -> None: ...
    def ask_pick_one(self, options: list[T], formatter: Callable[[T], str]) -> T: ...
    def ask_confirm(self, prompt: str, default: bool | None = None) -> bool: ...


class ColorTUIDisplay(Renderer, HumanInput):
    """Renderer and HumanInput for the full-screen TUI; forwards everything to a TUIBridge.

    HarmonicTookApp builds its own ColorTUIDisplay (app.game_display) and hands it to
    make_game as the prompter for human players, so a display never exists without
    the app that draws it.
    """

    # Event types deliberately kept out of the EventLog; every other EventType must log a line.
    # The player panels already show coin totals (bank_status) and decks (deck_state).
    SILENT_EVENTS: frozenset[str] = frozenset({"collect", "bank_status", "deck_state"})

    bot_turn_delay = 0.5

    def __init__(self, bridge: TUIBridge) -> None:
        self._bridge = bridge

    def show_events(self, events: list[Event]) -> None:
        self._bridge.render_events(events)

    def show_state(self, game: Game) -> None:
        self._bridge.render_state(game)

    def pick_one(self, options: list[T], prompt: str = "Your selection: ", formatter: Callable[[T], str] = str) -> T:
        """Show a numbered menu and block until the player picks; must run on a worker thread."""
        return self._bridge.ask_pick_one(options, formatter)

    def confirm(self, prompt: str, default: bool | None = None) -> bool:
        """Ask a yes/no question and block until the player answers; must run on a worker thread."""
        return self._bridge.ask_confirm(prompt, default)

    def show_info(self, content: str) -> None:
        self._bridge.render_info(content)


if __name__ == "__main__":
    HarmonicTookApp(make_game=lambda prompter: Game(players=2)).run()
