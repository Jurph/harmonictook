#!/usr/bin/python3
# -*- coding: UTF-8 -*-
# harmonictook.py - Main game file

from __future__ import annotations

import argparse
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from functools import total_ordering
from typing import Callable, Literal, TypeVar

from events import (
    Event,
    event_bank_status,
    event_bc_activate,
    event_bc_bot_payout,
    event_bc_skip,
    event_bc_swap,
    event_buy,
    event_buy_failed,
    event_buy_not_found,
    event_card_activates,
    event_collect,
    event_deck_state,
    event_doubles_bonus,
    event_factory_count,
    event_pass,
    event_payout,
    event_payout_skip,
    event_reroll,
    event_roll,
    event_steal,
    event_steal_activate,
    event_steal_no_target,
    event_steal_skip,
    event_steal_target,
    event_turn_start,
    event_win,
)


@dataclass
class PlayerSnapshot:
    """A lightweight snapshot of one player's state captured after a turn."""

    name: str
    bank: int
    landmarks: int  # count of completed landmark buildings (0–4)
    cards: int  # non-landmark cards in deck (engine size)


@dataclass
class GameState:
    """A snapshot of the full game state after one completed turn."""

    turn_number: int
    active_player: str
    roll: int | None  # final die result for this turn (post-reroll if any)
    players: list[PlayerSnapshot]
    events: list[Event]  # full event log for this turn


class Player:
    """Base class for all players; holds bank, deck, and upgrade flags."""

    def __init__(self, name: str = "Player"):
        self.name = name
        self.isrollingdice = False
        self.bank = 3  # Everyone starts with 3 coins
        self.deck = PlayerDeck(self)
        self.hasTrainStation = False
        self.hasShoppingMall = False
        self.hasAmusementPark = False
        self.hasRadioTower = False

    def reset(self) -> None:
        """Reinitialize this player for a fresh game; preserves name and type (and a Human's prompter)."""
        self.bank = 3
        self.deck = PlayerDeck(self)
        self.hasTrainStation = False
        self.hasShoppingMall = False
        self.hasAmusementPark = False
        self.hasRadioTower = False
        self.isrollingdice = False

    def isWinner(self) -> bool:
        """Return True if the player holds all four upgrade cards."""
        return self.hasAmusementPark and self.hasRadioTower and self.hasShoppingMall and self.hasTrainStation

    def dieroll(self, players: list | None = None) -> tuple[int, bool]:
        """Roll dice as determined by chooseDice(); return (total, isDoubles)."""
        isDoubles = False
        dice = self.chooseDice(players)
        if dice == 1:
            return random.randint(1, 6), False
        elif dice == 2:
            a = random.randint(1, 6)
            b = random.randint(1, 6)
            if a == b:
                isDoubles = True
            else:
                isDoubles = False
            total = a + b
            return total, isDoubles
        else:
            raise ValueError(f"chooseDice() must return 1 or 2, got {dice}")

    def chooseDice(self, players: list | None = None) -> int:
        """Return 2 if Train Station is owned, otherwise 1."""
        return 2 if self.hasTrainStation else 1

    def chooseReroll(self, last_roll: int | None = None, players: list | None = None) -> bool:
        """Return True if the player wants to use the Radio Tower to re-roll; base always returns False."""
        return False

    def chooseAction(self, availableCards: Store) -> str:
        """Choose a turn action; subclasses must implement this method."""
        raise NotImplementedError

    def chooseCard(self, options: list[Card], game: Game | None = None) -> str | None:
        """Choose a card to buy; subclasses must implement this method."""
        raise NotImplementedError

    def chooseTarget(self, players: list[Player]) -> Player | None:
        """Return a randomly selected non-rolling player to target, or None if no valid targets."""
        # Default: random choice
        valid_targets = [p for p in players if not p.isrollingdice]
        if valid_targets:
            return random.choice(valid_targets)
        return None

    def chooseBusinessCenterSwap(
        self, target: Player, my_swappable: list, their_swappable: list
    ) -> tuple[Card, Card] | None:
        """Choose which card to give and which to take when activating Business Center.
        Subclasses implement their own workflow (e.g. bot heuristic, CLI prompts, or GUI
        "click opponent then choose cards"). Default: decline (return None)."""
        return None

    def deposit(self, amount: int) -> None:
        """Add amount coins to the player's bank."""
        self.bank += amount

    def deduct(self, amount: int) -> int:
        """Deduct up to amount coins (never below zero); return the coins actually taken."""
        if self.bank >= amount:
            deducted = amount
        else:
            deducted = self.bank
        self.bank -= deducted
        return deducted

    def buy(self, name: str, availableCards: Store) -> list[Event]:
        """Purchase the named card from availableCards (or upgrades list) if affordable."""
        events: list[Event] = []
        card = None
        specials = self.checkRemainingUpgrades()
        # Check if the name passed in is on the card list or specials list
        for item in availableCards.deck:
            if item.name.lower() == name.lower():
                card = item
                break
        for item in specials:
            if item.name.lower() == name.lower():
                card = item
                break
        if isinstance(card, Card):
            if self.bank >= card.cost:
                self.deduct(card.cost)
                self.deck.append(card)
                card.owner = self
                events.append(event_buy(self.name, card.name, card.cost, self.bank))
            else:
                events.append(event_buy_failed(self.name, card.name, card.cost, self.bank))
                return events
        if isinstance(card, (Red, Green, Blue, TVStation, Stadium, BusinessCenter)):
            availableCards.deck.remove(card)
        elif isinstance(card, UpgradeCard):
            card.bestowPower()
        else:
            events.append(event_buy_not_found(name))
        return events

    def checkRemainingUpgrades(self) -> list:
        """Return a list of UpgradeCard objects for upgrades this player has not yet purchased."""
        upgrades = []
        if not self.hasTrainStation:
            upgrades.append(UpgradeCard("Train Station"))
        if not self.hasShoppingMall:
            upgrades.append(UpgradeCard("Shopping Mall"))
        if not self.hasAmusementPark:
            upgrades.append(UpgradeCard("Amusement Park"))
        if not self.hasRadioTower:
            upgrades.append(UpgradeCard("Radio Tower"))
        return upgrades

    def swap(self, card: Card, otherPlayer: Player, otherCard: Card) -> None:
        """Exchange card with otherPlayer's otherCard, updating ownership and decks."""
        card.owner = otherPlayer
        otherCard.owner = self
        otherPlayer.deck.remove(otherCard)
        self.deck.append(otherCard)
        self.deck.remove(card)
        otherPlayer.deck.append(card)


class Human(Player):
    """Interactive player subclass that delegates all decisions to self.prompter.

    The prompter is required at construction and must be a HumanInput. All decision
    methods use its pick_one, confirm, and show_info primitives so that any
    HumanInput implementation (terminal, TUI, GUI) can drive Human play. Several
    hot-seat humans may share one prompter.
    """

    def __init__(self, name: str, prompter: HumanInput) -> None:
        if not isinstance(prompter, HumanInput):
            raise TypeError(
                f"Human {name!r} needs a prompter that is a HumanInput "
                f"(e.g. PlainTextDisplay()); got {type(prompter).__name__}"
            )
        super().__init__(name)
        self.prompter = prompter

    def chooseAction(self, availableCards: Store) -> str:
        """Prompt the human for a turn action; returns 'buy' or 'pass'."""
        d = self.prompter
        actions = ["Buy a card", "Pass", "Show available cards"]
        while True:
            choice = d.pick_one(actions, prompt="Your action: ")
            if choice == "Buy a card":
                return "buy"
            elif choice == "Pass":
                return "pass"
            elif choice == "Show available cards":
                d.show_info(f"\n-=-= Available Cards =-=-\n{deck_to_string(availableCards)}")

    def chooseCard(self, options: list[Card], game: Game | None = None) -> str | None:
        """Prompt the human to pick a Card from a list of Card objects."""
        if not options:
            self.prompter.show_info("Oh no - no valid purchase options this turn.")
            return None

        def _card_label(c: Card) -> str:
            rolls = "—" if c.hitsOn == [99] else ", ".join(str(r) for r in c.hitsOn)
            return f"{c.name:<25} {c.cost:>3}   [{rolls:<10}]  {c.describe()}"

        self.prompter.show_info("  -=-= Buy a Card =-=-")
        card = self.prompter.pick_one(options, prompt="Your selection: ", formatter=_card_label)
        return card.name

    def chooseDice(self, players: list | None = None) -> int:
        """Prompt the human (if they own Train Station) to choose 1 or 2 dice; default is 1."""
        if not self.hasTrainStation:
            return 1
        dice_options = [
            (1, "Roll 1 die"),
            (2, "Roll 2 dice"),
        ]
        choice = self.prompter.pick_one(
            dice_options,
            prompt="Roll how many dice? ",
            formatter=lambda item: item[1],
        )
        return choice[0]

    def chooseReroll(self, last_roll: int | None = None, players: list | None = None) -> bool:
        """Prompt the human to use the Radio Tower re-roll if they own it."""
        if not self.hasRadioTower:
            return False
        return self.prompter.confirm("Use Radio Tower to re-roll? ([Y]es / [N]o) ")

    def chooseTarget(self, players: list[Player]) -> Player | None:
        """Prompt the human to pick a target from non-rolling players."""
        valid_targets = [p for p in players if not p.isrollingdice]
        if not valid_targets:
            return None
        return self.prompter.pick_one(
            valid_targets,
            prompt="Choose a target: ",
            formatter=lambda p: f"{p.name} ({p.bank} coins)",
        )

    def chooseBusinessCenterSwap(
        self, target: Player, my_swappable: list, their_swappable: list
    ) -> tuple[Card, Card] | None:
        """Prompt the human to choose cards for a Business Center swap, or decline."""
        if not my_swappable or not their_swappable:
            return None
        if not self.prompter.confirm("Do you want to swap cards? ([Y]es / [N]o) "):
            return None
        self.prompter.show_info("Choose your card to give away:")
        card_to_give = self.prompter.pick_one(my_swappable, formatter=lambda c: c.name)
        self.prompter.show_info(f"Choose {target.name}'s card to take:")
        card_to_take = self.prompter.pick_one(their_swappable, formatter=lambda c: c.name)
        return (card_to_give, card_to_take)


class Bot(Player):
    """Simple automated player that buys affordable cards at random.

    To set a custom list of auto-generated names, override NAME_OPTIONS in your
    subclass; these will supersede the default bot names via normal class variable
    inheritance (MRO). See FromageBot for a working example.
    """

    NAME_OPTIONS: list[str] = [
        "Marvin",
        "Bender",
        "Gort",
        "Robbie",
        "Ash",
        "Bishop",
        "David",
        "Roy",
        "Pris",
        "Ava",
        "Sonny",
        "Chappie",
        "Baymax",
        "Sharon",
        "D'Anna",
        "Tory",
        "Ellen",
        "Leoben",
        "Simon",
        "Cavil",
        "Galen",
        "Dolores",
        "Bernard",
        "Maeve",
        "Charlotte",
        "Rachael",
        "Leon",
        "Zhora",
    ]

    def __init__(self, name: str = "") -> None:
        super().__init__(name=name)
        if not self.name:
            self.name = random.choice(self.NAME_OPTIONS)

    def chooseAction(self, availableCards: Store) -> str:
        """Return 'buy' if any affordable card is available, otherwise 'pass'."""
        if availableCards.names(maxcost=self.bank):
            return "buy"
        return "pass"

    def chooseCard(self, options: list[Card], game: Game | None = None) -> str | None:
        """Return a randomly selected card name, or None if the list is empty."""
        if not options:
            return None
        return random.choice(options).name

    def chooseReroll(self, last_roll: int | None = None, players: list | None = None) -> bool:
        """Return True if the bot owns Radio Tower and the last roll was below 5."""
        return self.hasRadioTower and last_roll is not None and last_roll < 5

    def chooseTarget(self, players: list[Player]) -> Player | None:
        """Return the non-rolling player with the most coins, or None if no valid targets."""
        valid_targets = [p for p in players if not p.isrollingdice]
        if not valid_targets:
            return None
        return max(valid_targets, key=lambda p: p.bank)

    def chooseBusinessCenterSwap(
        self, target: Player, my_swappable: list, their_swappable: list
    ) -> tuple[Card, Card] | None:
        """Choose which card to give and which to take when activating Business Center.

        Take: delegates to chooseCard() so steal preference is consistent with buy preference.
        Give: the card with the lowest (sum of hitsOn + cost) — least valuable to keep.
        Returns (card_to_give, card_to_take) or None to decline.
        """
        if not my_swappable or not their_swappable:
            return None
        steal_name = self.chooseCard(their_swappable)
        if steal_name is None:
            return None
        card_to_take = next(c for c in their_swappable if c.name == steal_name)
        card_to_give = min(
            my_swappable,
            key=lambda c: sum(getattr(c, "hitsOn", [0])) + getattr(c, "cost", 0),
        )
        return (card_to_give, card_to_take)


class PassBot(Bot):
    """Bot that always passes. Useful in tests so the opponent always wins and games terminate predictably."""

    def chooseAction(self, availableCards: Store) -> str:
        return "pass"

    def chooseCard(self, options: list[Card], game: Game | None = None) -> str | None:
        return None


def get_die_roller(players: list[Player]) -> Player:
    """Return the player whose isrollingdice flag is True, or raise ValueError if none."""
    for person in players:
        if person.isrollingdice:
            return person
    raise ValueError("No player is currently rolling the dice")


# === Define Class Card() === #
@total_ordering
class Card:
    """Abstract base card; subclasses implement trigger() to define activation behaviour."""

    name: str
    cost: int
    payout: int
    hitsOn: list[int]
    owner: Player | None = None  # set when a player buys the card
    category: int | None = None
    multiplies: int | None = None  # Green factory cards: the category they count

    def __init__(self):
        self.name = ""
        self.cost = 0
        self.payout = 0
        self.hitsOn = [0]
        self.owner = None  # Cards start with no owner
        self.category = None  # Categories from the list below
        self.multiplies = None  # Also categories

    def describe(self) -> str:  # pragma: no mutate block
        """Return a plain-English description of this card's effect for display in purchase menus."""
        return ""

    @property
    def holder(self) -> Player:
        """The player who owns this card; cards only trigger once someone has bought them."""
        if self.owner is None:
            raise RuntimeError(f"{self.name} triggered without an owner")
        return self.owner

    def sortvalue(self) -> float:
        """Return a float used for stable deck ordering: mean hitsOn, then cost, then name."""
        value = 0.000
        value += sum(self.hitsOn) / len(self.hitsOn)  # Sort by mean hit value
        value += self.cost / 100  # Then by cost
        value += ord(str(self.name)[0]) / 255  # Then by pseudo-alphabetical
        return value

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Card):
            return NotImplemented
        return self.sortvalue() == other.sortvalue()

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Card):
            return NotImplemented
        return self.sortvalue() < other.sortvalue()

    def __hash__(self) -> int:
        return hash((self.name, self.category, self.cost))

    def __str__(self) -> str:  # pragma: no mutate block
        categories = {1: "|🌽|", 2: "|🐄|", 3: "|🏪|", 4: "|☕|", 5: "|⚙️| ", 6: "|🏭|", 7: "|🗼|", 8: "|🍎|"}
        # WARNING: In Unicode, the "gear" emoji is decorated with U+FE0F, an invisible zero-space
        # codepoint. Its full name is 'U+2699 U+FE0F'. Calls to format() double-count it when
        # trying to do fixed width. Adding a space for padding and telling format() to display it
        # as single-width seems to work. There probably are other solutions, but this one works.
        icon = categories.get(self.category, "") if self.category is not None else ""
        cardstring = f"{str(self.hitsOn):7} {icon:3} : {self.name:16}"
        return cardstring


class Green(Card):
    """Green card: pays the bank → die-roller on their own turn; optionally multiplies by category count."""

    def __init__(self, name: str, category: int, cost: int, payout: int, hitsOn: list, multiplies: int | None = None):
        self.name = name
        self.category = category
        self.cost = cost
        self.payout = payout
        self.multiplies = multiplies
        self.hitsOn = hitsOn

    _category_names = {1: "Grain", 2: "Ranch", 3: "Bakery", 4: "Café", 5: "Gear", 6: "Factory", 7: "Major", 8: "Fruit"}

    def describe(self) -> str:  # pragma: no mutate block
        """Describe this Green card's effect; factory cards name the category they multiply."""
        if self.multiplies:
            cat = self._category_names.get(self.multiplies, f"cat-{self.multiplies}")
            return f"Pays {self.payout} coin(s) per {cat} card you own, on your roll"
        suffix = " (+1 with Shopping Mall)" if self.name == "Convenience Store" else ""
        return f"Pays {self.payout} coin(s) from bank when you roll{suffix}"

    def trigger(self, players: list[Player]) -> list[Event]:
        """Pay the die-roller from the bank if it is their turn; factory cards multiply by matching category count."""
        events: list[Event] = []
        owner = self.holder
        if owner.isrollingdice:
            if not self.multiplies:
                payout_amount = self.payout
                # Shopping Mall adds +1 to convenience store payouts
                if owner.hasShoppingMall and self.name == "Convenience Store":
                    payout_amount += 1
                owner.deposit(payout_amount)
                events.append(event_payout(owner.name, self.name, payout_amount))
            else:
                subtotal = 0
                for card in owner.deck.deck:
                    if card.category == self.multiplies:
                        subtotal += 1
                events.append(event_factory_count(owner.name, self.multiplies, subtotal))
                amount = self.payout * subtotal
                owner.deposit(amount)
                events.append(event_payout(owner.name, self.name, amount))
        else:
            events.append(event_payout_skip(owner.name, self.name))
        return events


class Red(Card):
    """Red card: steals coins from the die-roller and gives them to the card owner."""

    def __init__(self, name: str, category: int, cost: int, payout: int, hitsOn: list):
        self.name = name
        self.category = category
        self.cost = cost
        self.payout = payout
        self.hitsOn = hitsOn

    def describe(self) -> str:  # pragma: no mutate block
        """Describe this Red card's steal effect; notes Shopping Mall bonus where applicable."""
        suffix = " (+1 with Shopping Mall)" if self.name in ("Cafe", "Family Restaurant") else ""
        return f"Steals {self.payout} coin(s) from the roller on their turn{suffix}"

    def trigger(self, players: list[Player]) -> list[Event]:
        """Deduct payout coins from the die-roller and deposit them with the card owner."""
        dieroller = get_die_roller(players)
        owner = self.holder
        if owner is dieroller:
            return []
        payout_amount = self.payout
        if owner.hasShoppingMall and self.name in ["Cafe", "Family Restaurant"]:
            payout_amount += 1
        payout = dieroller.deduct(payout_amount)
        owner.deposit(payout)
        return [event_steal(owner.name, dieroller.name, self.name, payout)]


class Blue(Card):
    """Blue card: pays the bank → card owner regardless of who rolled the dice."""

    def __init__(self, name: str, category: int, cost: int, payout: int, hitsOn: list):
        self.name = name
        self.category = category
        self.cost = cost
        self.payout = payout
        self.hitsOn = hitsOn

    def describe(self) -> str:  # pragma: no mutate block
        """Describe this Blue card's passive income effect."""
        return f"Pays {self.payout} coin(s) to owner on any player's roll"

    def trigger(self, players: list[Player]) -> list[Event]:
        """Deposit payout coins from the bank into the card owner's account."""
        owner = self.holder
        owner.deposit(self.payout)
        return [event_payout(owner.name, self.name, self.payout)]


class Stadium(Card):
    """Purple card: on a 6, collects 2 coins from every player for the die-roller."""

    def __init__(self, name="Stadium"):
        self.name = name
        self.category = 7
        self.cost = 6
        self.hitsOn = [6]
        self.payout = 2

    def describe(self) -> str:  # pragma: no mutate block
        """Describe the Stadium's collect-from-all effect."""
        return f"Collect {self.payout} coins from EACH player when you roll 6"

    def trigger(self, players: list[Player]) -> list[Event]:
        """Collect 2 coins from each other player and deposit them with the die-roller."""
        events: list[Event] = []
        dieroller = get_die_roller(players)
        for person in players:
            if person is dieroller:
                continue
            payment = person.deduct(self.payout)
            dieroller.deposit(payment)
            events.append(event_collect(dieroller.name, person.name, self.name, payment))
        return events


class TVStation(Card):
    """Purple card: on a 6, lets the owner steal 5 coins from a chosen target player."""

    def __init__(self, name="TV Station"):
        self.name = name
        self.category = 7
        self.cost = 7
        self.hitsOn = [6]
        self.payout = 5

    def describe(self) -> str:  # pragma: no mutate block
        """Describe the TV Station's targeted-steal effect."""
        return f"Steal {self.payout} coins from a chosen player when you roll 6"

    def trigger(self, players: list[Player]) -> list[Event]:
        """If the owner is the die-roller, steal up to 5 coins from a chosen target."""
        events: list[Event] = []
        dieroller = get_die_roller(players)
        owner = self.holder
        if dieroller == owner:
            events.append(event_steal_activate(owner.name))
            target = dieroller.chooseTarget(players)
            if target:
                events.append(event_steal_target(owner.name, target.name))
                payment = target.deduct(self.payout)
                dieroller.deposit(payment)
                events.append(event_steal(owner.name, target.name, self.name, payment))
            else:
                events.append(event_steal_no_target(owner.name))
        else:
            events.append(event_steal_skip())
        return events


class BusinessCenter(Card):
    """Purple card: on a 6, lets the owner swap a card with another player."""

    def __init__(self, name="Business Center"):
        self.name = name
        self.category = 7
        self.cost = 8
        self.hitsOn = [6]
        self.payout = 0

    def describe(self) -> str:  # pragma: no mutate block
        """Describe the Business Center's card-swap effect."""
        return "Swap one of your cards with any player's card when you roll 6"

    def trigger(self, players: list[Player]) -> list[Event]:
        """If the owner is the die-roller, swap a card with a target (or give the bot 5 coins)."""
        events: list[Event] = []
        dieroller = get_die_roller(players)
        if self.holder == dieroller:
            events.append(event_bc_activate(dieroller.name))
            target = dieroller.chooseTarget(players)
            if target and len(target.deck.deck) > 0:
                my_cards = [c for c in dieroller.deck.deck if not isinstance(c, UpgradeCard)]
                their_cards = [c for c in target.deck.deck if not isinstance(c, UpgradeCard)]
                swap_result = dieroller.chooseBusinessCenterSwap(target, my_cards, their_cards)
                if swap_result:
                    card_to_give, card_to_take = swap_result
                    dieroller.swap(card_to_give, target, card_to_take)
                    events.append(event_bc_swap(dieroller.name, card_to_give.name, target.name, card_to_take.name))
                else:
                    dieroller.deposit(5)
                    events.append(event_bc_bot_payout(dieroller.name, 5))
            else:
                dieroller.deposit(5)
                events.append(event_bc_bot_payout(dieroller.name, 5))
        else:
            events.append(event_bc_skip())
        return events


class UpgradeCard(Card):
    """Orange landmark card that grants a permanent ability when purchased."""

    orangeCards = {
        "Train Station": [4, 7, "hasTrainStation"],
        "Shopping Mall": [10, 7, "hasShoppingMall"],
        "Amusement Park": [16, 7, "hasAmusementPark"],
        "Radio Tower": [22, 7, "hasRadioTower"],
    }

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.cost = self.orangeCards[name][0]
        self.category = self.orangeCards[name][1]
        self.owner = None
        self.hitsOn = [
            99
        ]  # For sorting purposes these cards should be listed last among a player's assets, with a number that can never be rolled

    _descriptions = {
        "Train Station": "Roll 1 or 2 dice on your turn",
        "Shopping Mall": "+1 coin from Cafes, Restaurants, and Convenience Stores",
        "Amusement Park": "Roll doubles -> take an extra turn",
        "Radio Tower": "Once per turn, reroll your dice",
    }

    def describe(self) -> str:  # pragma: no mutate block
        """Return the permanent ability description for this landmark card."""
        return self._descriptions.get(self.name, "")

    def bestowPower(self) -> None:
        """Set the corresponding boolean flag on the owner to activate this upgrade's ability."""
        setattr(self.owner, self.orangeCards[self.name][2], True)


# "Stores" are wrappers for a deck[] list and a few functions; decks hold Card objects
class Store:
    """Generic sorted collection of Card objects with query and mutation helpers."""

    def __init__(self):
        self.deck = []

    def names(self, maxcost: int = 99, flavor: type = Card) -> list[str]:
        """Return a de-duplicated list of card names with cost ≤ maxcost and matching flavor type."""
        namelist = []
        for card in self.deck:
            if (card.name not in namelist) and isinstance(card, flavor) and (card.cost <= maxcost):
                namelist.append(card.name)
        return namelist

    def freq(self) -> dict[Card, int]:
        """Return a {card: count} dict of card occurrences in this deck."""
        f = {}
        for card in self.deck:
            if f.get(card):
                f[card] += 1
            else:
                f[card] = 1
        return f

    def append(self, card: Card) -> None:
        """Add card to the deck and re-sort. Raises TypeError if card is not a Card."""
        if not isinstance(card, Card):
            raise TypeError(f"Expected Card, got {type(card).__name__}")
        self.deck.append(card)
        self.deck.sort()

    def remove(self, card: Card) -> None:
        """Remove card from the deck and re-sort. Raises TypeError if card is not a Card."""
        if not isinstance(card, Card):
            raise TypeError(f"Expected Card, got {type(card).__name__}")
        self.deck.remove(card)
        self.deck.sort()


class PlayerDeck(Store):
    """A player's personal card collection; pre-loaded with Wheat Field and Bakery."""

    def __init__(self, owner: Player):
        self.deck = []
        self.owner = owner
        self.deck.append(Blue("Wheat Field", 1, 1, 1, [1]))
        self.deck.append(Green("Bakery", 3, 1, 1, [2, 3]))
        for card in self.deck:
            card.owner = self.owner

    def __str__(self) -> str:  # pragma: no mutate block
        decktext = ""
        for card in self.deck:
            if isinstance(card, (Red, Green, Blue)):
                decktext += f"{card.hitsOn} - {card.name}\n"
            else:
                decktext += str(card)
        return decktext


class TableDeck(Store):
    """The shared market; populated with six copies of each standard card plus one of each purple card."""

    def __init__(self):
        # Build unsorted and sort once: Store.append re-sorts on every call. The sort is
        # stable, so the result matches appending one card at a time.
        self.deck = []
        for _ in range(0, 6):
            # Add six of every card: Name, category, cost, payout, hitsOn[], and optionally, what it multiplies
            self.deck.append(Blue("Wheat Field", 1, 1, 1, [1]))
            self.deck.append(Blue("Ranch", 2, 1, 1, [2]))
            self.deck.append(Green("Bakery", 3, 1, 1, [2, 3]))
            self.deck.append(Red("Cafe", 4, 2, 1, [3]))
            self.deck.append(Green("Convenience Store", 3, 2, 3, [4]))
            self.deck.append(Blue("Forest", 5, 3, 1, [5]))
            self.deck.append(Green("Cheese Factory", 6, 5, 3, [7], 2))
            self.deck.append(Green("Furniture Factory", 6, 3, 3, [8], 5))
            self.deck.append(Blue("Mine", 5, 6, 5, [9]))
            self.deck.append(Red("Family Restaurant", 4, 3, 2, [9, 10]))
            self.deck.append(Blue("Apple Orchard", 1, 3, 3, [10]))
            self.deck.append(Green("Farmer's Market", 8, 2, 2, [11, 12], 1))
        self.deck.append(TVStation())
        self.deck.append(BusinessCenter())
        self.deck.append(Stadium())
        self.deck.sort()


# The UniqueDeck will replenish the TableDeck so players are only
# ever offered one copy of cards they can't buy twice
class UniqueDeck(Store):
    """Reserve pool of purple and orange cards used to replenish the TableDeck each turn."""

    def __init__(self, players: list):
        self.deck = []
        for _ in range(0, len(players) + 1):
            self.append(TVStation())
            self.append(BusinessCenter())
            self.append(Stadium())
            self.append(UpgradeCard("Train Station"))
            self.append(UpgradeCard("Shopping Mall"))
            self.append(UpgradeCard("Amusement Park"))
            self.append(UpgradeCard("Radio Tower"))
        self.deck.sort()


# ==== Define top-level game functions ====
SeatKind = Literal["human", "hard", "medium", "easy", "surprise"]


@dataclass(frozen=True)
class Seat:
    """One seat chosen during setup: who sits there and, optionally, their name.

    A blank name means automatic: humans become PlayerN, bots pick their own.
    """

    kind: SeatKind
    name: str = ""


_SEAT_MENU: dict[str, SeatKind] = {
    "Human": "human",
    "Hard": "hard",
    "Medium": "medium",
    "Easy": "easy",
    "Surprise Me!": "surprise",
}


def ask_roster(setup: TextInput) -> list[Seat]:
    """Ask who sits at the table (2-4 seats) and return the seats; builds no players.

    Humans are asked their name. If any seat is a bot, one "[y/N]" question offers
    custom bot names; each bot can then be named or left blank for an automatic name.
    """
    seats: list[Seat] = []
    while len(seats) < 4:
        options = list(_SEAT_MENU)
        if len(seats) >= 2:
            options.append("No more players")
        setup.show_info(f"Who sits in seat {len(seats) + 1}?")
        choice = setup.pick_one(options)
        if choice == "No more players":
            break
        kind = _SEAT_MENU[choice]
        name = setup.ask_text("What's the human's name? ") if kind == "human" else ""
        seats.append(Seat(kind, name))
    bot_seats = [i for i, seat in enumerate(seats) if seat.kind != "human"]
    if bot_seats and setup.confirm("Custom names for bot players? [y/N] ", default=False):
        for i in bot_seats:
            name = setup.ask_text(f"Name for seat {i + 1} ({seats[i].kind} bot), blank for automatic: ")
            seats[i] = replace(seats[i], name=name)
    return seats


def setPlayers(
    players: int | None = None,
    bots: int = 0,
    humans: int = 0,
    prompter: HumanInput | None = None,
    roster: list[Seat] | None = None,
) -> list[Player]:
    """Build and return the player list from a roster, explicit counts, or an integer of bots.

    Never asks anything: interactive setup is ask_roster(), run by the launcher.
    prompter is handed to every Human created; it is required whenever a Human is.
    Raises ValueError for a table outside 2-4 players rather than adjusting it.
    """
    # Lazy import — bots.py imports harmonictook (for Bot, Player, etc.) and strategy
    # (for EV functions), so importing at module level would create a circular dependency.
    # By the time setPlayers() is called the module is fully loaded and this resolves cleanly.
    from bots import (  # noqa: PLC0415
        CoverageBot,
        EVBot,
        FromageBot,
        ImpatientBot,
        KinematicBot,
        MarathonBot,
        ThoughtfulBot,
    )

    playerlist = []
    if roster is not None:
        if not 2 <= len(roster) <= 4:
            raise ValueError(f"Need 2-4 players; got {len(roster)} seats")
        for number, seat in enumerate(roster, 1):
            if seat.kind == "human":
                # Human itself rejects a missing prompter (TypeError), so None is passed through.
                playerlist.append(Human(name=seat.name or f"Player{number}", prompter=prompter))  # pyright: ignore[reportArgumentType]
                continue
            if seat.kind == "hard":
                cls = random.choices([FromageBot, ImpatientBot], weights=[50, 50])[0]
            elif seat.kind == "medium":
                cls = random.choice([MarathonBot, EVBot, ThoughtfulBot])
            elif seat.kind == "easy":
                cls = random.choices([CoverageBot, Bot], weights=[75, 25])[0]
            else:  # surprise
                cls = random.choice(
                    [ThoughtfulBot, MarathonBot, ImpatientBot, EVBot, CoverageBot, FromageBot, KinematicBot]
                )
            playerlist.append(cls(name=seat.name))
        return playerlist
    if bots > 0 or humans > 0:
        total = bots + humans
        if not 2 <= total <= 4:
            raise ValueError(f"Need 2-4 players; got {total} ({humans} human, {bots} bot)")
        for i in range(humans):
            # Human itself rejects a missing prompter (TypeError), so None is passed through.
            playerlist.append(Human(name=f"Player{i + 1}", prompter=prompter))  # pyright: ignore[reportArgumentType]
        for i in range(bots):
            playerlist.append(ThoughtfulBot(name=f"Robo{i}"))
        return playerlist
    elif players is None:
        raise ValueError("setPlayers() needs a roster, bot/human counts, or a player count")
    elif isinstance(players, int):
        if not 2 <= players <= 4:
            raise ValueError(f"Need 2-4 players; got {players}")
    else:
        raise ValueError(f"Unexpected type for `players` in call to setPlayers(): {type(players)}")

    if players >= 2 and players <= 4:
        for num in range(players):
            playerlist.append(Bot(name=str("Robo" + str(num))))
    return playerlist


def deck_to_string(deckObject: Store) -> str:  # pragma: no mutate block
    """Return a formatted frequency table for the given Store's cards as a string."""
    f = deckObject.freq()
    rowstring = ""
    for card, quantity in f.items():
        rowstring += f"{str(card) + '|':16}"
        for _ in range(quantity):
            rowstring += "[]"
        rowstring += f"{quantity}\n"
    return rowstring


class Renderer(ABC):
    """Abstract base class for everything that renders a game.

    show_events renders game events; show_state renders a full snapshot of
    current game state (called after each turn or on demand).

    bot_turn_delay is the pause, in seconds, after a bot's roll and after its buy, so a
    person watching can follow along. It defaults to 0 so headless renderers (tournaments,
    tests) run at full speed; renderers a person watches opt in.
    """

    bot_turn_delay: float = 0.0

    @abstractmethod
    def show_events(self, events: list[Event]) -> None:
        """Render a list of game events."""
        ...

    @abstractmethod
    def show_state(self, game: Game) -> None:
        """Render a full snapshot of current game state."""
        ...


T = TypeVar("T")


class HumanInput(ABC):
    """Abstract base class for everything that can ask a human for decisions.

    pick_one and confirm ask a question and wait for the answer; show_info
    presents the context a human needs before the next prompt.
    """

    @abstractmethod
    def pick_one(self, options: list[T], prompt: str = "Your selection: ", formatter: Callable[[T], str] = str) -> T:
        """Present options to the user and return the chosen item.

        formatter(item) is called to produce the display string for each option.
        Returns the original item (not the formatted string).
        """
        ...

    @abstractmethod
    def confirm(self, prompt: str, default: bool | None = None) -> bool:
        """Ask the user a yes/no question; return True for yes, False for no.

        With a default, a blank answer returns it (the "[y/N]" convention);
        without one, the question repeats until the user answers.
        """
        ...

    @abstractmethod
    def show_info(self, content: str) -> None:
        """Present informational text to the user (no response expected)."""
        ...


class TextInput(HumanInput):
    """A HumanInput that can also take a free-text answer, as setup's name questions need."""

    @abstractmethod
    def ask_text(self, prompt: str) -> str:
        """Ask for a line of text; return it stripped of surrounding whitespace (may be empty)."""
        ...


class PlainTextDisplay(Renderer, TextInput):
    """Renders game events to the terminal via print(). No dependencies beyond stdlib."""

    bot_turn_delay = 0.5

    # Event types deliberately not printed; every other EventType must print something.
    SILENT_EVENTS: frozenset[str] = frozenset({"collect"})  # Stadium collects are summarized by bank_status

    def show_events(self, events: list[Event]) -> None:
        for event in events:
            if event.type not in self.SILENT_EVENTS:
                self._render(event)

    def show_state(self, game: Game) -> None:  # pragma: no mutate block
        """Print a one-line summary per player and a market listing."""
        for player in game.players:
            marker = "→" if player is game.get_current_player() else " "
            state = game.get_player_state(player)
            print(
                f"{marker} {state['name']}: {state['bank']} coins, "
                f"{state['landmarks']}/4 landmarks, {state['cards']} cards"
            )
        market = game.get_market_state()
        print("Market: " + ", ".join(f"{name}×{qty}" for name, qty in sorted(market.items())))

    def _render(self, event: Event) -> None:
        t = event.type
        if t == "turn_start":
            print(f"-=-=-= It's {event.player}'s turn =-=-=-")
        elif t == "roll":
            print(f"{event.player} rolled a {event.value}.")
        elif t == "reroll":
            print(f"{event.player} uses the Radio Tower to re-roll!")
        elif t == "card_activates":
            print(f"{event.player}'s {event.card} activates on a {event.value}...")
        elif t == "payout":
            print(f"{event.card} pays out {event.value} to {event.player}.")
        elif t == "payout_skip":
            print(f"{event.player} didn't roll the dice - no payout from {event.card}.")
        elif t == "factory_count":
            cat = Green._category_names.get(event.card_type, str(event.card_type))
            print(f"{event.player} has {event.value} {cat} cards...")
        elif t == "steal":
            print(f"{event.player} collected {event.value} coins from {event.target}.")
        elif t == "steal_activate":
            print(f"{event.player} activates TV Station!")
        elif t == "steal_target":
            print(f"{event.player} targets {event.target}!")
        elif t == "steal_no_target":
            print("No valid targets for TV Station.")
        elif t == "steal_skip":
            print("TV Station doesn't activate (not die roller's turn).")
        elif t == "bc_activate":
            print(f"{event.player} activates Business Center!")
        elif t == "bc_bot_payout":
            print(f"{event.player} gets {event.value} coins (no swap).")
        elif t == "bc_swap":
            print(f"Swapped {event.card} for {event.target}'s {event.target_card}.")
        elif t == "bc_skip":
            print("Business Center doesn't activate (not die roller's turn).")
        elif t == "bank_status":
            print(f"{event.player} now has {event.value} coins.")
        elif t == "deck_state":
            print(event.message, end="")
        elif t == "buy":
            print(
                f"{event.player} bought a {event.card} for {event.value} coins, and now has {event.remaining_bank} coins."
            )
        elif t == "buy_failed":
            print(f"Sorry: a {event.card} costs {event.value} and {event.player} only has {event.remaining_bank}.")
        elif t == "buy_not_found":
            print(f"Sorry: we don't have anything called '{event.card}'.")
        elif t == "pass":
            print(f"{event.player} passes this turn.")
        elif t == "win":
            print(f"{event.player} wins!")
        elif t == "doubles_bonus":
            print(f"{event.player} rolled doubles and gets to go again!")

    def pick_one(self, options: list[T], prompt: str = "Your selection: ", formatter: Callable[[T], str] = str) -> T:
        """Numbered menu via stdin; returns the chosen item."""
        for i, item in enumerate(options, 1):
            print(f"[{i}] {formatter(item)}")
        while True:
            try:
                j = int(input(prompt))
                if 1 <= j <= len(options):
                    return options[j - 1]
                print(f"Please enter a number between 1 and {len(options)}.")
            except ValueError:
                print("Please enter a number.")

    def confirm(self, prompt: str, default: bool | None = None) -> bool:
        """Y/N prompt via stdin; a blank answer returns default when one is given."""
        while True:
            choice = input(prompt).strip().lower()
            if not choice and default is not None:
                return default
            if "y" in choice:
                return True
            if "n" in choice:
                return False
            print("Please enter Y or N.")

    def show_info(self, content: str) -> None:
        """Print informational text to stdout."""
        print(content)

    def ask_text(self, prompt: str) -> str:
        """Read a line of text from stdin."""
        return input(prompt).strip()


class NullDisplay(Renderer):
    """Swallows all events without rendering; used for testing and headless runs."""

    def show_events(self, events: list[Event]) -> None:
        pass

    def show_state(self, game: Game) -> None:
        pass


class RecordingDisplay(Renderer):
    """Accumulates all events from a game run for post-hoc analysis.

    After game.run(), inspect self.events to aggregate card payouts,
    compute acceleration, or build any other per-game metrics.
    """

    def __init__(self) -> None:
        self.events: list[Event] = []

    def show_events(self, events: list[Event]) -> None:
        self.events.extend(events)

    def show_state(self, game: Game) -> None:
        pass


class Game:
    """Encapsulates all state and logic for a single Machi Koro game."""

    def __init__(
        self,
        players=None,
        bots: int = 0,
        humans: int = 0,
        prompter: HumanInput | None = None,
        roster: list[Seat] | None = None,
    ):
        """Set up players, market, and reserve for a new game.

        Players come from a roster (see ask_roster), bot/human counts, or a bot count;
        Game never asks setup questions itself.
        prompter is the HumanInput every Human player asks for decisions; required if any player is Human.
        """
        self.players: list = setPlayers(players, bots=bots, humans=humans, prompter=prompter, roster=roster)
        self.market: TableDeck = TableDeck()
        self.reserve: UniqueDeck = UniqueDeck(self.players)
        self.current_player_index: int = 0
        self.turn_number: int = 0
        self.last_roll: int | None = None
        self.winner: Player | None = None
        self.history: list[GameState] = []

    def get_current_player(self) -> Player:
        """Return the player whose turn it currently is."""
        return self.players[self.current_player_index]

    def get_purchase_options(self) -> list[Card]:
        """Return Card objects affordable by the current player.

        Includes both market establishments and any landmark upgrades the player
        can afford but has not yet built. Distinct by name — duplicates pruned.
        """
        player = self.get_current_player()
        seen: set[str] = set()
        options: list[Card] = []
        for card in self.market.deck:
            if card.cost <= player.bank and card.name not in seen:
                seen.add(card.name)
                options.append(card)
        for upgrade in player.checkRemainingUpgrades():
            if upgrade.cost <= player.bank and upgrade.name not in seen:
                seen.add(upgrade.name)
                options.append(upgrade)
        return options

    def get_player_state(self, player: Player) -> dict:
        """Return a display-friendly dict for one player: name, bank, landmarks count, cards count."""
        landmarks = sum(
            [
                player.hasTrainStation,
                player.hasShoppingMall,
                player.hasAmusementPark,
                player.hasRadioTower,
            ]
        )
        cards = sum(1 for c in player.deck.deck if not isinstance(c, UpgradeCard))
        return {
            "name": player.name,
            "bank": player.bank,
            "landmarks": landmarks,
            "cards": cards,
        }

    def get_market_state(self) -> dict[str, int]:
        """Return available cards in the market as name -> quantity."""
        counts: dict[str, int] = {}
        for card in self.market.deck:
            counts[card.name] = counts.get(card.name, 0) + 1
        return counts

    def reset(self) -> None:
        """Reset all game state for a rematch; preserves player list (same types, same names)."""
        for player in self.players:
            player.reset()
        self.market = TableDeck()
        self.reserve = UniqueDeck(self.players)
        self.current_player_index = 0
        self.turn_number = 0
        self.last_roll = None
        self.winner = None
        self.history = []

    def refresh_market(self) -> None:
        """Sync unique cards between reserve and market based on the current player's holdings."""
        player = self.get_current_player()
        for card in list(self.reserve.deck):
            if (card.name not in player.deck.names()) and (card.name in self.market.names()):
                pass
            elif (card.name not in player.deck.names()) and (card.name not in self.market.names()):
                self.market.append(card)
                self.reserve.remove(card)
            elif (card.name in player.deck.names()) and (card.name in self.market.names()):
                self.market.remove(card)
                self.reserve.append(card)
            elif (card.name in player.deck.names()) and (card.name not in self.market.names()):
                pass

    def next_turn(self, display: Renderer | None = None) -> list[Event]:
        """Execute one full turn for the current player; return list of game events.

        Events are emitted to display immediately as they occur so that
        interactive prompts always have context rendered above them.
        """
        if display is None:
            display = NullDisplay()
        events: list[Event] = []

        def emit(event: Event) -> None:
            events.append(event)
            display.show_events([event])

        player = self.get_current_player()

        # Reset isrollingdice flags; mark the active player
        for person in self.players:
            person.isrollingdice = False
        player.isrollingdice = True

        self.refresh_market()
        display.show_state(self)

        # Pre-turn status: show coins and deck before any prompts fire
        for person in self.players:
            emit(event_bank_status(person.name, person.bank))
        deck_header = f"-=-=-={player.name}'s Deck=-=-=-\n"
        emit(event_deck_state(player.name, deck_header + deck_to_string(player.deck)))

        # Die Rolling Phase
        emit(event_turn_start(player.name))
        dieroll, isDoubles = player.dieroll(self.players)
        self.last_roll = dieroll
        emit(event_roll(player.name, dieroll, isDoubles))

        # Radio Tower re-roll option
        if player.chooseReroll(dieroll, self.players):
            emit(event_reroll(player.name))
            dieroll, isDoubles = player.dieroll(self.players)
            self.last_roll = dieroll
            emit(event_roll(player.name, dieroll, isDoubles))

        # Pause after a bot's roll if the renderer is watched by a person (see Renderer.bot_turn_delay)
        if isinstance(player, Bot) and display.bot_turn_delay:
            time.sleep(display.bot_turn_delay)

        # Card triggers in correct color order: Red → Blue → Green → Purple
        for card_color in [Red, Blue, Green, Stadium, TVStation, BusinessCenter]:
            for person in self.players:
                for card in person.deck.deck:
                    if dieroll in card.hitsOn and isinstance(card, card_color):
                        emit(event_card_activates(person.name, card.name, dieroll))
                        for trigger_event in card.trigger(self.players):
                            emit(trigger_event)

        # Post-trigger bank status: show updated coins before the buy decision
        for person in self.players:
            emit(event_bank_status(person.name, person.bank))
        display.show_state(self)

        action = player.chooseAction(self.market)
        if action == "buy":
            options = self.get_purchase_options()
            cardname = player.chooseCard(options, self)
            if cardname is not None:
                for buy_event in player.buy(cardname, self.market):
                    emit(buy_event)
        elif action == "pass":
            emit(event_pass(player.name))

        # Pause after a bot's buy/pass if the renderer is watched by a person (see Renderer.bot_turn_delay)
        if isinstance(player, Bot) and display.bot_turn_delay:
            time.sleep(display.bot_turn_delay)

        self.history.append(
            GameState(
                turn_number=self.turn_number,
                active_player=player.name,
                roll=self.last_roll,
                players=[PlayerSnapshot(**self.get_player_state(p)) for p in self.players],
                events=events,
            )
        )
        self.turn_number += 1
        display.show_state(self)
        return events

    def _declare_winner(self, player: Player, display: Renderer) -> None:
        """Record the winner and emit the win event."""
        self.winner = player
        display.show_events([event_win(player.name)])

    def run(self, display: Renderer | None = None) -> None:
        """Run the game loop until a player wins."""
        if display is None:
            display = PlainTextDisplay()
        while True:
            for i, turntaker in enumerate(self.players):
                self.current_player_index = i
                # next_turn emits to display in real-time; we only inspect events for doubles
                events = self.next_turn(display)
                roll_events = [e for e in events if e.type == "roll"]
                is_doubles = roll_events[-1].is_doubles if roll_events else False
                if turntaker.isWinner():
                    self._declare_winner(turntaker, display)
                    return
                while is_doubles and turntaker.hasAmusementPark:
                    display.show_events([event_doubles_bonus(turntaker.name)])
                    events = self.next_turn(display)
                    roll_events = [e for e in events if e.type == "roll"]
                    is_doubles = roll_events[-1].is_doubles if roll_events else False
                    if turntaker.isWinner():
                        self._declare_winner(turntaker, display)
                        return


def main():
    # CLI flags control player count only. Bot type selection is done interactively
    # in ask_roster(); adding per-bot-type flags here would duplicate that interface.
    parser = argparse.ArgumentParser(description="The card game Machi Koro")
    parser.add_argument(
        "--bots", type=int, default=0, metavar="N", help="number of bot players (skips interactive setup)"
    )
    parser.add_argument(
        "--humans", type=int, default=0, metavar="N", help="number of human players (skips interactive setup)"
    )
    parser.add_argument(
        "--mode",
        choices=["text", "color", "gui"],
        default="text",
        help="display mode: text (default), color (full-screen Textual TUI), gui (not yet supported)",
    )
    parser.add_argument(
        "--seed", type=int, default=None, metavar="N", help="random seed for reproducible dice and bot choices"
    )
    args = parser.parse_args()
    if args.bots < 0 or args.humans < 0:
        parser.error("--bots and --humans can't be negative")
    if (args.bots or args.humans) and not 2 <= args.bots + args.humans <= 4:
        parser.error(f"need 2-4 players; got {args.bots + args.humans} ({args.humans} human, {args.bots} bot)")

    if args.seed is not None:
        random.seed(args.seed)

    if args.mode == "color":
        try:
            from color_tui import HarmonicTookApp  # noqa: PLC0415
        except ImportError:
            parser.error(
                '--mode color requires the tui extra: pip install "harmonictook[tui]" (or pip install textual rich)'
            )
        # Setup questions are asked in plain text before the app takes over the terminal;
        # New Match quits the app and loops here to ask them again.
        while True:
            roster = None if args.bots or args.humans else ask_roster(PlainTextDisplay())
            app = HarmonicTookApp(
                make_game=lambda prompter, roster=roster: Game(
                    bots=args.bots, humans=args.humans, roster=roster, prompter=prompter
                )
            )
            app.run()
            if not app.new_match_requested:
                break
    elif args.mode == "gui":
        parser.error("--mode gui is not yet implemented")
    else:
        _MENU = ["New Match", "Rematch", "Quit"]
        display = PlainTextDisplay()

        def new_game() -> Game:
            roster = None if args.bots or args.humans else ask_roster(display)
            return Game(bots=args.bots, humans=args.humans, roster=roster, prompter=display)

        game = new_game()
        while True:
            game.run(display=display)
            choice = display.pick_one(_MENU, prompt="Play again? ")
            if choice == "Quit":
                break
            elif choice == "Rematch":
                game.reset()
            else:  # New Match
                game = new_game()


if __name__ == "__main__":
    import sys

    sys.modules["harmonictook"] = sys.modules["__main__"]
    main()
