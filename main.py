#!/usr/bin/env python3
"""Free Solana Hourly Bars Sprint II: rotation bot.

72 hourly bars, seven symbols, 25% cap per name,
and a prize only for beating buy-and-hold. Raw
momentum over three days mostly ranks noise, so
this edition ranks trend per unit of chop: blended
6h/18h return divided by the mean absolute hourly
move. A name climbing steadily outranks one that
spiked and thrashed, which is the name whose next
bar is least likely to hand the gain back. Hold
the top four at 23.5% each (headroom under the
cap), rebalance every 8 bars so slippage and pool
impact stay small, and if every score is negative
park in the steadiest names instead of riding the
whole complex down. Deterministic: no clock, no
randomness, ties broken by symbol name.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# Revision: chop divisor softened so a quiet climber
# is not ranked below a loud one on noise alone.
HISTORY = {}
REBALANCE_EVERY = 8
HOLD = 4
TARGET_BPS = 2350
STEADY = ("JITOSOL", "SOL", "WETH")


def score(closes):
    """Trend per unit of chop; None until enough bars."""
    if len(closes) < 7:
        return None
    fast = closes[-1] / closes[-7] - 1.0
    slow = closes[-1] / closes[-19] - 1.0 if len(closes) > 18 else fast
    trend = 0.6 * fast + 0.4 * slow
    moves = [abs(closes[i] / closes[i - 1] - 1.0)
             for i in range(max(1, len(closes) - 18), len(closes))]
    chop = sum(moves) / len(moves) if moves else 0.0
    return trend / (chop + 0.002)


def pick(state):
    scored = []
    for symbol in sorted(state.symbols):
        value = score(HISTORY.get(symbol, []))
        if value is not None:
            scored.append((value, symbol))
    if not scored:
        return [s for s in STEADY if s in state.symbols][:HOLD]
    scored.sort(reverse=True)
    if scored[0][0] < 0:
        return [s for s in STEADY if s in state.symbols]
    return [symbol for _, symbol in scored[:HOLD]]


def on_batch(state, batch):
    for bar in batch.get("bars", []):
        HISTORY.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    if seq % REBALANCE_EVERY != 0:
        return []
    wanted = pick(state)
    orders = []
    for symbol, holding in sorted(state.positions.items()):
        if symbol not in wanted and holding.qty > 0:
            orders.append({"side": "sell", "symbol": symbol,
                           "qty": holding.qty, "max_slippage_bps": 300})
    target = state.equity * TARGET_BPS // 10000
    cash = state.cash
    for symbol in wanted:
        held = state.positions.get(symbol)
        held_value = state.value(symbol, held.qty) if held else 0
        room = min(target - held_value, state.weight_room(symbol), cash)
        if room > 2_000_000:
            orders.append({"side": "buy", "symbol": symbol,
                           "notional_quote_units": room,
                           "max_slippage_bps": 300})
            cash -= room
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
