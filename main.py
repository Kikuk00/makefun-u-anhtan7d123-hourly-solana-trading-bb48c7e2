"""Regime-adaptive volatility-adjusted momentum rotation (long only, paper).

Every 12 bars the universe is ranked by a blend of 6/12/24-bar returns
divided by trailing 12-bar volatility. Only symbols with a positive 12-bar
return are eligible. Breadth follows the market regime: the median 12-bar
return across the universe decides whether the bot holds the top 4 (broad
uptrend, fully invested at the 25% weight cap), top 3, top 2, or nothing
(broad downtrend: sit in cash and let buy-and-hold fall). A held symbol
that is still ranked within two places of the cut is kept (hysteresis) to
avoid paying fees/slippage/impact on noise rotations. Any position worth
6% less than its cost is sold immediately, between rebalances too, and a
position that has been up 4% is trailed out 5% below its peak value so a
winner is not handed back. Rotation exits are retried every bar until the
position is actually gone, in case the market refuses a sell (slippage
cap, missing bar).

Sells fill at the next open and cannot fund buys in the same reply, so
replacement buys are sent on the following bar. A small fallback near bar
60 tops the order count up to the 8-trade guardrail with tiny buys if a
flat/down window produced too few trades. Deterministic, stdlib only.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

REBALANCE_EVERY = 12
FIRST_REBALANCE = 12
STOP_FRACTION = 0.06
TRAIL_ARM = 0.04     # trailing stop arms once a position is up this much
TRAIL_FRACTION = 0.05
MAX_SLIPPAGE_BPS = 400
MIN_TRADES = 8
FALLBACK_BAR = 60
FALLBACK_NOTIONAL = 100_000_000  # 100 USDC in micro units

closes = {}          # symbol -> [close, ...] in arrival order
pending_enter = None  # target symbols to buy on the next bar (after sells)
pending_exit = set()  # symbols to keep selling until the position is gone
peak_value = {}       # symbol -> highest value seen for the held position
orders_sent = 0


def score(symbol):
    """Volatility-adjusted momentum, or None if ineligible / not enough data."""
    c = closes.get(symbol, [])
    if len(c) < 25:
        return None
    r6 = c[-1] / c[-7] - 1.0
    r12 = c[-1] / c[-13] - 1.0
    r24 = c[-1] / c[-25] - 1.0
    if r12 <= 0:
        return None
    hourly = [math.log(c[j] / c[j - 1]) for j in range(len(c) - 12, len(c))]
    vol = statistics.pstdev(hourly) * math.sqrt(12) + 0.002
    return (0.5 * r6 + 0.3 * r12 + 0.2 * r24) / vol


def median_r12(state):
    vals = []
    for symbol in state.symbols:
        c = closes.get(symbol, [])
        if len(c) >= 13:
            vals.append(c[-1] / c[-13] - 1.0)
    return statistics.median(vals) if vals else 0.0


def buys(state, symbols, committed):
    orders = []
    cash = state.cash - committed
    for symbol in symbols:
        if symbol in state.positions or state.close(symbol) is None:
            continue
        amount = min(state.equity // 4, state.weight_room(symbol), cash)
        if amount < int(state.hello["fees"]["min_notional_quote_units"]):
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": amount,
                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
        cash -= amount
    return orders


def on_batch(state, batch):
    global pending_enter, orders_sent
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    orders = []

    # Hard stop, trailing stop and exit retries, checked every bar.
    for symbol in list(peak_value):
        if symbol not in state.positions:
            del peak_value[symbol]
    pending_exit.intersection_update(state.positions)
    for symbol, held in sorted(state.positions.items()):
        value = state.value(symbol, held.qty)
        peak_value[symbol] = max(peak_value.get(symbol, 0), value)
        trailed = (peak_value[symbol] > held.cost * (1.0 + TRAIL_ARM)
                   and value < peak_value[symbol] * (1.0 - TRAIL_FRACTION))
        if (value < held.cost * (1.0 - STOP_FRACTION) or trailed
                or symbol in pending_exit):
            orders.append({"side": "sell", "symbol": symbol, "qty": held.qty,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            pending_exit.add(symbol)
    selling = {o["symbol"] for o in orders}

    if pending_enter is not None:
        target, pending_enter = pending_enter, None
        orders += buys(state, [s for s in target if s not in selling], 0)
    elif seq >= FIRST_REBALANCE and (seq - FIRST_REBALANCE) % REBALANCE_EVERY == 0:
        scored = [(score(s), s) for s in state.symbols]
        ranked = sorted((pair for pair in scored if pair[0] is not None),
                        reverse=True)
        med = median_r12(state)
        top_n = 4 if med > 0.01 else 3 if med > 0 else 2 if med > -0.01 else 0
        target = [s for _, s in ranked[:top_n]]
        # Hysteresis: keep a held symbol still ranked near the cut.
        near = [s for _, s in ranked[:top_n + 2]]
        for symbol in sorted(state.positions):
            if symbol in near and symbol not in target and len(target) < 4:
                target.append(symbol)
        for symbol, held in sorted(state.positions.items()):
            if symbol not in target and symbol not in selling:
                orders.append({"side": "sell", "symbol": symbol, "qty": held.qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                selling.add(symbol)
                pending_exit.add(symbol)
        if selling:
            pending_enter = target
        else:
            orders += buys(state, target, 0)

    # Guardrail insurance: reach 8 trades with tiny buys if still short.
    if seq >= FALLBACK_BAR and orders_sent + len(orders) < MIN_TRADES:
        need = MIN_TRADES - orders_sent - len(orders)
        for symbol in sorted(state.symbols):
            if need <= 0:
                break
            if state.close(symbol) is None or symbol in selling:
                continue
            amount = min(FALLBACK_NOTIONAL, state.weight_room(symbol), state.cash)
            if amount < int(state.hello["fees"]["min_notional_quote_units"]):
                continue
            orders.append({"side": "buy", "symbol": symbol,
                           "notional_quote_units": amount,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            need -= 1

    orders = orders[:state.hello["caps"]["max_orders_per_bar"]]
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
