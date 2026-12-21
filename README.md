**Harmonic Took** is a multiplayer city building game that might remind you of other multiplayer city building card games you might have played. But it's not that game! It's just barely multiplayer, featuring hot-seat and robot players. 

# What?
`h a r m o n i c t o o k`   
`r o m a n t i c h o o k`   
`m o c h a r o o k t i n`   
`t o m o c k a r h i n o`   
`t h m o r o n i c o a k`   
`m o o n c r o a k i t h`   
`t h i n k o r a c o o n`    
`m o c h a i n k r o o t`   
`t i c k m o o n h o r a`   
`n o t m a c h i k o r o`  

# Does it work? 
[![CircleCI Badge](https://circleci.com/gh/Jurph/harmonictook.svg?style=shield&circletoken=865dd863ff6582b56c01424e84fdeedfbc0e0d8e)](https://app.circleci.com/pipelines/github/Jurph/harmonictook)
[![codecov](https://codecov.io/gh/Jurph/harmonictook/branch/main/graph/badge.svg)](https://codecov.io/gh/Jurph/harmonictook)

# Latest: v1.0.1 Released 

The game runs in native python (3.8 and newer) with no installation required for plain monochrome text mode. Type `harmonictook.py` to run the game in a terminal window. You can also run `tournament.py` to test new bot strategies against each other in a Swiss tournament (use `--days N` for a longer event and `--seed N` for a reproducible one) to really find out which bot strategy is best. The game also includes a more colorful terminal version available with `harmonictook.py --mode color` that requires a few imports first (see **Installation** below). 

![Screenshot of v1.0.1 gameplay](docs/gameplay.PNG)
*Screenshot of v1.0.1 gameplay* 

## Installation

The core game requires only the Python standard library. Clone the repo and run:

```sh
python harmonictook.py
```

To install it as a package instead, with `harmonictook` and `harmonictook-tournament` commands, I recommend using a virtual environment to avoid cluttering up your core Python install. You can do this with `conda`, `venv`, or (my preference) [`uv`](https://docs.astral.sh/uv/). Instructions for `uv` are below. Optional extras add the color terminal (and in the future, GUI) dependencies and the test tooling:

| Extra  | Installs                | Needed for                  |
|--------|-------------------------|-----------------------------|
| (none) | nothing beyond stdlib   | plain-text game, tournaments |
| `tui`  | `textual`, `rich`       | `--mode color`              |
| `dev`  | `pytest`, `coverage`, `codecov` | running the test suite |

```sh
uv venv                              # create .venv/
uv pip install -e .                  # core game only
uv pip install -e ".[tui]"           # core + color terminal
uv pip install -e ".[tui,dev]"       # everything, including test tooling
```

Then activate the venv and run as normal:

```sh
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

harmonictook                       # plain-text mode (no extra deps)
harmonictook --mode color          # full-screen Textual TUI (needs [tui])
harmonictook-tournament --help     # bot tournament options
```

`python harmonictook.py` and `python tournament.py` still work from the repo root without installing. The tests use pytest (in the `dev` extra; the TUI tests also need `tui`):

```sh
pytest -m "not slow"       # fast tests, about a second
pytest                     # everything, including the Textual app tests
ruff check .               # lint (rules listed in pyproject.toml)
ruff format .              # format; CI runs ruff format --check .
pyright                    # type-check; run with the venv activated so it finds textual
coverage run -m pytest     # what CI runs, after ruff and pyright
coverage report
```

pytest captures each test's printed output and shows it only when that test fails.

Currently there is no GUI, so `--mode gui` is stubbed out in the code, but unsupported. 

# Current features 

## Base Game 

All of the cards work correctly, including the logic from the Business Center (card-swapping), extra turns for doubles, and re-rolling dice with the Radio Tower. Support for 2, 3, or 4 players. Hot-seat multi-player for any of the humans, and any or all players can also be bots. The human running the program gets to decide who sits where at the table, so you can handicap yourself or the hardest opponents by moving them earlier or later in the turn order. 

## Pretty Good Computer Opponents! 

**Lots of personalities.** Opponents now feature seven personas who play the game differently: 

  - **Random** chooses entirely randomly, unless it has enough to buy a landmark (EASY/TRIVIAL)
  - **Thoughtful** follows a hard-coded list of priorities (EASY)
  - **Coverage** seeks to minimize the number of dice rolls that don't generate any income (MEDIUM)
  - **EVie** tries to maximize expected value in the short run (MEDIUM)
  - **Marathon** tries to predict the turn you'll win, and paces itself to win one turn sooner (MEDIUM)
  - **Fromage** attempts to rapidly assemble the Ranch+Cheese engine (HARD)
  - **Impatient** attempts to find the fastest path to victory (HARD)

Harmonictook has a lot of luck involved. Even the hardest bots can be beaten with decent strategy and hot dice! 

**An arena where you can grow your own bots.** These bots were built by analyzing the results of `tournament.py`, which pits computer opponents against one another in a multi-day Swiss-style tournament. In the default, a field of bots divisible by 12 square off in random pairs, then seeded pairs, then triples, then staggered/striped 4-player tables. A metric called Estimated Rounds Until Victory (ERUV) is calculated at the game's conclusion, which looks at how many monuments a player still needed to buy, their costs, the player's coins, and the expected coins-per-turn the player's cards were generating; pairwise wins & losses are assessed on ERUV scores, and then Glicko scores (a player-strength metric similar to Elo) are calculated. The `--records` and `--stats` command-line options allow per-game JSONL summaries and statistics, respectively. 

If you want to write your own bots, the `Player()` class is subclassed into `Human()` and `Bot()`. Because `Bot()` is already a working class, any methods you don't implement on e.g. `class CustomBot(Bot)` will be inherited from the parent class. There are lots of methods in `bots.py` and `strategy.py` to help your bot calculate its next move. 

## Future features

- Display
  - Add a no-foolin' GUI with mouse & keyboard interaction 
  - Add assets, maybe hand-drawn? 

- Gameplay 
  - Consider limited-market variant where only 8 or 10 unique cards are available (until a pile is depleted)
  - Cheat codes (?!) 
  - Persistent local high scores and Elo/Glicko ratings  
  - Allow humans to compete in different Tournaments (2-player bracket vs. Easy, 4-player Swiss vs. Medium, etc.)
  - Provide an API through which LLM agents can compete 
  - Network multiplayer 

# The Rules

**harmonictook** is a city-building dice game for 2–4 players. Each player
manages a small city, rolling dice each turn to collect income from
establishments, then spending that income to build new establishments
or construct landmark buildings. The first player to complete all four
of their landmark buildings wins immediately. 

---

## Components (per player)

- A starting hand of two establishments: one Wheat Field and one Bakery
- Four landmark buildings (unconstructed at game start): Train Station,
  Shopping Mall, Amusement Park, Radio Tower
- A coin supply (tracked numerically; each player starts with 3 coins)

## Shared components

- The market starts with 6 of each red, green, blue, and purple card type  
- Each player may buy only one of each Landmark (orange); these are not taken from a shared market 
- All players buy from the same market 
  
---

## Turn Structure

Each turn has three phases, in order:

### 1. Roll

The active player rolls one die (or may choose to roll two dice if they own  the Train Station). The total is compared against every establishment in every player's city. Three of the Landmarks also change how the **Roll** phase works: 

- **Train Station:** If the active player owns the Train Station, they may  choose to roll either one or two dice for their Roll phase, unlocking the possibility of rolling numbers larger than 6. 
- **Amusement Park:** If the active player owns the Amusement Park, they get another turn after rolling doubles.
- **Radio Tower:** If the active player owns the Radio Tower, they may choose to re-roll once after seeing the result.

### 2. Resolve Establishments

Cards activate in a fixed color order: Red → Blue → Green → Purple.
Within each color, cards are resolved player by player.

| Color  | Activates on…       | Pays…                                            |
|--------|---------------------|--------------------------------------------------|
| Red    | Any roll            | Active player → card owner (a "toll")            |
| Blue   | Any player's roll   | Bank → card owner                                |
| Green  | Active player's roll only | Bank → active player (some multiply by card count) |
| Purple | Active player's roll only | Special effects (see below)                |


**Purple (major establishment) effects:**

- **Stadium** — Collects 2 coins from every other player.
- **TV Station** — Steals 5 coins from one chosen player.
- **Business Center** — Swaps one establishment card with another
  player.  

Each player may own at most one copy of each purple establishment.

**Shopping Mall:** A player who has built the Shopping Mall
landmark receives +1 coin from their own Cafés, Family Restaurants, and
Convenience Stores. 

### 3. Build

The active player may purchase one establishment from the market, or
construct one of their own landmarks, paying the listed cost from their
bank. They may also pass and buy nothing.

A player can never spend more coins than they have or be 'taxed' by other
players once they are at 0 coins. Banks never go negative.

---

## Establishment Reference

### Blue — pays on any roll

| Name           | Rolls | Payout |
|----------------|-------|--------|
| Wheat Field    | 1     | 1      |
| Ranch          | 2     | 1      |
| Forest         | 5     | 1      |
| Mine           | 9     | 5      |
| Apple Orchard  | 10    | 3      |

### Green — pays active player only

| Name                      | Rolls  | Payout                                      |
|---------------------------|--------|---------------------------------------------|
| Bakery                    | 2–3    | 1                                           |
| Convenience Store         | 4      | 3 (+1 with Shopping Mall)                   |
| Cheese Factory            | 7      | 3 × number of Ranch cards you own           |
| Furniture Factory         | 8      | 3 × number of Gear (Forest/Mine) cards      |
| Farmer's Market           | 11–12  | 2 × number of Grain (Wheat/Orchard) cards   |

### Red — pays card owner from active player

| Name              | Rolls  | Payout                        |
|-------------------|--------|-------------------------------|
| Café              | 3      | 1 (+1 with Shopping Mall)     |
| Family Restaurant | 9–10   | 2 (+1 with Shopping Mall)     |

### Purple — active player only, special effects

| Name              | Roll | Effect                                   |
|-------------------|------|------------------------------------------|
| Stadium           | 6    | Take 2 coins from each other player      |
| TV Station        | 6    | Take 5 coins from one chosen player      |
| Business Center   | 6    | Swap one establishment with another player |

---

## Landmarks

Landmarks are built once per player, and confer permanent abilities. 
They are not purchased from the market — they are always available to 
their owner at the listed cost. While their costs escalate in proportion 
to the power they grant, there is no requirement to build them in order: 
only to get all four before your opponents can do the same. 

| Name           | Cost | Ability                                              |
|----------------|------|------------------------------------------------------|
| Train Station  | 4    | Roll 1 or 2 dice on your turn                        |
| Shopping Mall  | 10   | +1 coin from Cafés, Family Restaurants, Convenience Stores |
| Amusement Park | 16   | Rolling doubles gives you an extra turn              |
| Radio Tower    | 22   | Once per turn, re-roll your dice                     |

The player's landmark status is shown as a series of four circles, either empty or filled, in their player status area. These are arranged from lowest to highest cost, so a display showing `● ○ ● ○` indicates that the player has purchased the Train Station and Amusement Park. 

---

## Win Condition

The first player to construct all four of their landmark buildings wins
immediately.

--- 

## Example Turn: 

> *Alice owns two Wheat Fields, a Ranch, and two Bakeries, and currently has 2 coins. Her competitors also own two Wheat Fields and a Bakery. One opponent, Bob, owns a Café. She rolls a 3. The Café activates first, so Alice gives Bob 1 coin. There are no blue cards that activate on a 3. Green cards activate next: Alice's Bakeries both activate on a 3, each paying her 1 coin from the bank. There are no purple cards that activate on a 3. Alice now has 3 coins, and can buy any property costing 3 or less. She eyes the Convenience Store and the Forest. Remembering that later in the game players roll 2d6 instead of 1d6, she opts for the Forest, since rolling a 5 with two dice is slightly more common than rolling a 4 with two dice.*   