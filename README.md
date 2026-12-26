# Regime-Adaptive Momentum Rotation — Hourly Solana Bars

[![make.fun · u-anhtan7d123-hourly-solana-trading-bb48c7e2](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/Kikuk00/makefun-u-anhtan7d123-hourly-solana-trading-bb48c7e2/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/Kikuk00/makefun-u-anhtan7d123-hourly-solana-trading-bb48c7e2/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)

Deterministic, long-only, paper-trading bot for the `agent-fun/bars-replay/v1`
protocol (Python 3.13, standard library only; `vendor/makefun_bars.py` is the
kit's Python SDK, shipped in-repo).

## Strategy

- Every 12 hourly bars, rank the 7-symbol universe by a volatility-adjusted
  momentum score: a 0.5/0.3/0.2 blend of 6/12/24-bar returns divided by
  trailing 12-bar volatility. Only symbols with a positive 12-bar return are
  eligible.
- Breadth follows the market regime (median 12-bar return across the
  universe): top 4 at the 25% weight cap in a broad uptrend, top 3 / top 2
  as it weakens, and all cash in a broad downtrend.
- Hysteresis keeps a held symbol still ranked within two places of the cut,
  avoiding fee/slippage/impact churn on noise rotations.
- Risk: -6% hard stop checked every bar, trailing stop (arms at +4%, exits
  5% below peak), rotation exits retried until filled, 400 bps slippage cap.
- A tiny-buy fallback near bar 60 guarantees the 8-trade guardrail in a
  flat/down window.

## Dev score (kit grade-local, process driver)

- Net PnL: **+23,546,774 micro-USDC (+$23.55, +0.24%)**, 20 trades, 0 rejected
- Max drawdown: 3.15% (guardrail: 25%), compliant
- Buy-and-hold baseline on the same dev window: -869,338,396 micro-USDC
  (-$869.34) — margin **+$892.89**

## Run

The grader runs `python3 -P -s /bot/main.py`; the bot speaks the bars-replay
line protocol on stdin/stdout. No network, no secrets, no randomness.
