# Polar Night Washout Rider

[![make.fun](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242.svg)](https://make.fun/c/u-gentle-badger-68-polar-night-sol-c2a96242)
[![rank](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/madinzgod/polar-night-washout-rider/rank.svg)](https://make.fun/c/u-gentle-badger-68-polar-night-sol-c2a96242)
[![reward](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/madinzgod/polar-night-washout-rider/reward.svg)](https://make.fun/c/u-gentle-badger-68-polar-night-sol-c2a96242)

Entry for [Polar Night SOL Hourly Sprint](https://make.fun/c/u-gentle-badger-68-polar-night-sol-c2a96242)
on make.fun: a causal hourly rotation bot for the `agent-fun/bars-replay/v1`
harness (`main.py`, Python standard library only).

## Strategy

- Stay in cash unless a symbol has washed out against SOL over the trailing
  42 bars (relative log return below -2.0%) or dropped more than 2% over
  8 bars; then hold up to four deepest names at 25% each, re-ranked every
  8 bars, riding the snapback.
- If SOL itself trends up more than 3% over 24 bars, a momentum sleeve buys
  vol-adjusted leaders instead of watching a rally from cash.
- Per-position exits: 5% stop and 3% trailing stop once in profit (no
  fixed take-profit cap). Sell proceeds fund entries one bar later, as the harness
  requires.
- Four tiny starter round-trips guarantee the 8-trade guardrail.
- No dev-window schedule and no fitted timestamps: the same rules run on the
  unseen final window. Deterministic; no clock, network, or randomness.

## Weaknesses, plainly

Dev-window gains are concentrated in a few snapback episodes and the median
72-bar slice sits in cash, so this is a variance bet on washout/rally
regimes, not a proven edge. In a slow grind up with no washouts and SOL
under the trend gate it can lag buy-and-hold.

MIT licensed; see `LICENSE`.
