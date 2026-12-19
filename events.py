#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# events.py - Game events: the canonical type list, the Event record, and one factory per type

"""Every game occurrence the engine reports to a Renderer.

Engine code builds events only through the ``event_<type>`` factories below. Their
parameters are named for the role each participant plays (thief, victim, buyer, ...);
each docstring states which Event field that role lands in, because renderers read
the generic fields (``player``, ``target``, ``value``, ...).

This module imports nothing from the rest of the project.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


EventType = Literal[
    "turn_start", "roll", "reroll", "card_activates",
    "payout", "payout_skip", "factory_count",
    "steal", "steal_activate", "steal_target", "steal_no_target", "steal_skip",
    "collect", "bc_activate", "bc_bot_payout", "bc_swap", "bc_no_cards", "bc_no_target", "bc_skip",
    "bank_status", "deck_state", "buy", "buy_failed", "buy_not_found",
    "pass", "win", "doubles_bonus",
]


@dataclass
class Event:
    """A discrete game occurrence passed from logic to a Renderer."""
    type: EventType
    player: str = ""        # primary player name
    card: str = ""          # card name
    target: str = ""        # target player name (steals, swaps)
    value: int = 0          # die value, payout amount, or cost
    is_doubles: bool = False
    card_type: int = 0      # category int for factory_count events
    message: str = ""       # pre-formatted text (deck_state)
    remaining_bank: int = 0 # player's bank after a buy or failed buy
    target_card: str = ""   # the target player's card name (bc_swap: the card taken)


# ── Turn flow ────────────────────────────────────────────────────────────────

def event_turn_start(player: str) -> Event:
    """A player's turn begins. player → ``player``."""
    return Event(type="turn_start", player=player)


def event_roll(roller: str, total: int, is_doubles: bool) -> Event:
    """The dice settle. roller → ``player``, total → ``value``."""
    return Event(type="roll", player=roller, value=total, is_doubles=is_doubles)


def event_reroll(roller: str) -> Event:
    """The roller uses the Radio Tower to roll again. roller → ``player``."""
    return Event(type="reroll", player=roller)


def event_pass(player: str) -> Event:
    """The active player buys nothing this turn. player → ``player``."""
    return Event(type="pass", player=player)


def event_doubles_bonus(player: str) -> Event:
    """Doubles with the Amusement Park grant another turn. player → ``player``."""
    return Event(type="doubles_bonus", player=player)


def event_win(winner: str) -> Event:
    """A player has built all four landmarks. winner → ``player``."""
    return Event(type="win", player=winner)


def event_bank_status(player: str, coins: int) -> Event:
    """A player's current coin total. player → ``player``, coins → ``value``."""
    return Event(type="bank_status", player=player, value=coins)


def event_deck_state(player: str, text: str) -> Event:
    """A pre-formatted listing of a player's cards. player → ``player``, text → ``message``."""
    return Event(type="deck_state", player=player, message=text)


# ── Card activation and income ───────────────────────────────────────────────

def event_card_activates(owner: str, card: str, roll: int) -> Event:
    """One of owner's cards matches the roll. owner → ``player``, roll → ``value``."""
    return Event(type="card_activates", player=owner, card=card, value=roll)


def event_payout(recipient: str, card: str, amount: int) -> Event:
    """The bank pays recipient for card. recipient → ``player``, amount → ``value``."""
    return Event(type="payout", player=recipient, card=card, value=amount)


def event_payout_skip(owner: str, card: str) -> Event:
    """A green card matched but owner was not rolling, so it pays nothing. owner → ``player``."""
    return Event(type="payout_skip", player=owner, card=card)


def event_factory_count(owner: str, category: int, count: int) -> Event:
    """A factory counts owner's cards of category. owner → ``player``, category → ``card_type``, count → ``value``."""
    return Event(type="factory_count", player=owner, card_type=category, value=count)


# ── Taking coins from other players ──────────────────────────────────────────

def event_steal(thief: str, victim: str, card: str, amount: int) -> Event:
    """thief's card takes amount coins from victim (red cards, TV Station).

    thief → ``player``, victim → ``target``, amount → ``value``.
    """
    return Event(type="steal", player=thief, target=victim, card=card, value=amount)


def event_steal_activate(owner: str) -> Event:
    """owner's TV Station activates. owner → ``player``."""
    return Event(type="steal_activate", player=owner)


def event_steal_target(owner: str, victim: str) -> Event:
    """owner picks victim for the TV Station. owner → ``player``, victim → ``target``."""
    return Event(type="steal_target", player=owner, target=victim)


def event_steal_no_target(owner: str) -> Event:
    """owner's TV Station has nobody to take from. owner → ``player``."""
    return Event(type="steal_no_target", player=owner)


def event_steal_skip() -> Event:
    """The TV Station matched but its owner was not rolling."""
    return Event(type="steal_skip")


def event_collect(collector: str, payer: str, card: str, amount: int) -> Event:
    """The Stadium takes amount coins from payer for collector.

    collector → ``player``, payer → ``target``, amount → ``value``.
    """
    return Event(type="collect", player=collector, target=payer, card=card, value=amount)


# ── Business Center ──────────────────────────────────────────────────────────

def event_bc_activate(owner: str) -> Event:
    """owner's Business Center activates. owner → ``player``."""
    return Event(type="bc_activate", player=owner)


def event_bc_swap(swapper: str, gave: str, partner: str, took: str) -> Event:
    """swapper gives card gave to partner and takes partner's card took.

    swapper → ``player``, gave → ``card``, partner → ``target``, took → ``target_card``.
    """
    return Event(type="bc_swap", player=swapper, card=gave, target=partner, target_card=took)


def event_bc_bot_payout(recipient: str, amount: int) -> Event:
    """No swap happens; the Business Center pays recipient instead. recipient → ``player``, amount → ``value``."""
    return Event(type="bc_bot_payout", player=recipient, value=amount)


def event_bc_no_cards() -> Event:
    """Not enough swappable cards for a Business Center swap."""
    return Event(type="bc_no_cards")


def event_bc_no_target() -> Event:
    """No valid partner for a Business Center swap."""
    return Event(type="bc_no_target")


def event_bc_skip() -> Event:
    """The Business Center matched but its owner was not rolling."""
    return Event(type="bc_skip")


# ── Buying ───────────────────────────────────────────────────────────────────

def event_buy(buyer: str, card: str, cost: int, remaining: int) -> Event:
    """buyer pays cost for card. buyer → ``player``, cost → ``value``, remaining → ``remaining_bank``."""
    return Event(type="buy", player=buyer, card=card, value=cost, remaining_bank=remaining)


def event_buy_failed(buyer: str, card: str, cost: int, remaining: int) -> Event:
    """buyer cannot afford card. buyer → ``player``, cost → ``value``, remaining → ``remaining_bank``."""
    return Event(type="buy_failed", player=buyer, card=card, value=cost, remaining_bank=remaining)


def event_buy_not_found(name: str) -> Event:
    """No card called name is for sale. name → ``card``."""
    return Event(type="buy_not_found", card=name)
