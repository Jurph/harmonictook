# TODO for harmonictook

Work items live in [GitHub issues](https://github.com/Jurph/harmonictook/issues). This file holds only what issues are bad at: the design rules to keep, the decisions already made, and a few ideas not yet worth an issue.

## Suggested order

1. #16: Agent play, starting with #17 (observation/legal-action schema) and #18 (`DecisionPort`)
2. #15: File split, but only after its circular-import prerequisite

Independent of that order: #26 (shared test factories), #28 (ruff + type checker in CI), #29 (in-app setup screen for `--mode color`).

## Keep: seams worth preserving

- `Game.next_turn(display)` is a deep module: one call advances a full turn, emits events, updates state/history, and returns the events.
- `Card.trigger(players)` keeps card-specific behavior inside the card.
- `strategy.py` is mostly pure scoring math (EV/PMF/ERUV); `bots.py` turns those scores into player choices through the `choose*` methods.
- Output and input are separate: a `Renderer` (`show_events`, `show_state`) draws the game; a `HumanInput` (`pick_one`, `confirm`, `show_info`) is a human's prompter, required when the `Human` is built. Bots decide through `choose*` and have no input.
- The launcher (`main()` or the TUI app) owns the prompter for prompts that don't belong to a player, such as "Play again?".

## Decisions: do not do

- Do not rewrite the engine.
- Do not split `harmonictook.py` just because it is large (see #15).
- Do not expose low-level rule commands (`roll_dice`, `buy_card`, card resolution) as remote/API methods. External agents choose from legal actions at the decision seam: Game/rules → Player state → `AgentPlayer` → `DecisionPort` → local/chat/API/MCP/scripted adapters.
- Do not make agents read formatted UI strings.
- Do not decompose `next_turn()` into `roll_dice`/`resolve_cards`/`buy_phase` (YAGNI).
- Do not add `check_winner()`; winning is pure `Player` state (`isWinner()`).
- Do not pass `Game` to card triggers; they need only the player list.

## Ideas not yet worth an issue

- Performance benchmarks for a full game and a tournament day.
- Shopping Mall as a payout-modifier system instead of per-card checks. Blocked by the "card triggers do not receive `Game`" decision above; revisit only if that decision changes.

## Testing principles

- Aim for ~100% coverage after each major feature push; CircleCI runs `coverage run -m pytest` on every push.
- Mark tests that start a Textual app (or otherwise take more than a moment) `@pytest.mark.slow`, so `pytest -m "not slow"` stays fast.
- Use TDD before feature pushes, so automated development has guardrails.
- Every test must catch a plausible bug a caller would see: test what callers rely on, not how the code is wired internally, and not other people's code.
- CI fails on `ruff check` or `pyright` errors; keep both clean rather than adding ignores. A `# pyright: ignore[rule]` is only for tests that deliberately pass a wrong type, with the reason on the same line.
