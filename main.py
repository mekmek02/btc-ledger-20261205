#!/usr/bin/env python3
"""BTC Ledger bot: selective impulse-momentum, one position at a time.

Protocol (agent-fun/btc-ledger/v1): one JSON candle per line on stdin
({"asset":"ETH","t":<ms>,"open":"...","high":"...","low":"...","close":"...",
"volume":"0"}, prices in pBTC per whole unit, assets ETH/SOL/RAY quoted in
BTC, 15-minute steps), exactly one JSON decision per line on stdout:
{"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
with N a whole number from 20 to 100. Orders fill at the next candle's open
with a 0.3% fee; an order whose asset has no candle at the next step is
rejected. Score is final BTC times (1 - worst drawdown), and an entry with
no filled trade is prize-ineligible.

Strategy (see STRATEGY.md): wait for a strong, broad, volatility-adjusted
2-hour impulse in the single strongest asset, buy 50% of total holdings,
then exit on a trailing stop, a hard stop, or a trend break. At most two
entries, with a 6-hour cooldown, so fees (0.3% a side) cannot churn the
ledger. If nothing has traded by step 200, buy 20% of the strongest asset
so the entry is prize-eligible. Deterministic, standard library only.
"""

import json
import math
import sys

STEP_MS = 15 * 60_000
ASSETS = ("ETH", "SOL", "RAY")
START_PBTC = 1_000_000_000_000
SCALE = 10 ** 12

# Entry: 2-hour (8-step) impulse, confirmed and broad.
MOM_STEPS = 8
ENTRY_MOM = 0.02            # +2% vs BTC over 2 hours
ENTRY_Z = 0.8               # momentum / (per-step vol * sqrt(steps))
BREADTH_MIN = 2             # at least 2 of 3 assets with positive momentum
BREADTH_BYPASS_MOM = 0.03   # ...unless the impulse itself is >= +3%
WARMUP_STEP = 16            # no entries in the first 4 hours
LAST_ENTRY_STEP = 275       # no new entries in the final ~3 hours
BUY_PCT = 50
MAX_ENTRIES = 2
COOLDOWN_STEPS = 24         # 6 hours after an exit

# Exit.
MIN_HOLD_STEPS = 4
TRAIL = 0.015               # sell if close falls 1.5% below peak close
STOP = 0.013                # sell if close falls 1.3% below fill price
# Trend break: 4-hour momentum negative and close below the slow EMA.

# Prize-eligibility fallback.
FALLBACK_STEP = 200
FALLBACK_PCT = 20

HOLD = {"action": "hold"}


class Bot:
    def __init__(self):
        self.closes = {a: [] for a in ASSETS}       # int pBTC closes
        self.ema_fast = {}                          # EMA8 of closes (float)
        self.ema_slow = {}                          # EMA32 of closes (float)
        self.first_t = None
        self.cash = START_PBTC                      # int pBTC
        self.qty = 0                                # int, 1e-12 units held
        self.pos_asset = None
        self.entry_step = None
        self.entry_px = None                        # int pBTC fill open
        self.peak_close = None                      # int pBTC
        self.pending = None                         # (action, asset, t, spend)
        self.entries = 0
        self.buy_decisions = 0
        self.filled_trades = 0
        self.cooldown_until = -1

    # -- exact ledger -----------------------------------------------------
    def equity(self):
        """Total holdings in pBTC: cash plus position at its latest close."""
        total = self.cash
        if self.pos_asset is not None and self.qty > 0:
            latest = self.closes[self.pos_asset][-1]
            total += self.qty * latest // SCALE
        return total

    def resolve_pending(self, asset, t, open_px):
        """Apply or drop the pending order when this asset's next line comes.

        It filled at this candle's open only if this is the very next step;
        a later line means the asset had no candle at the next step and the
        order was rejected. Orders for other assets stay pending until their
        own next line (this bot never trades while an order is pending, so
        at most one order is ever outstanding).
        """
        if self.pending is None:
            return
        action, p_asset, p_t, spend = self.pending
        if t > p_t + STEP_MS:
            # The next step has passed without this asset's candle (its line
            # would have arrived by then), so the order was rejected. Expire
            # it instead of letting a vanished asset freeze the bot.
            self.pending = None
            return
        if p_asset != asset:
            return
        self.pending = None
        if t != p_t + STEP_MS:
            return  # rejected: no candle at the next step
        if action == "buy":
            if spend > self.cash:
                return  # rejected: insufficient BTC (should not happen)
            qty = (spend * 9970 // 10000) * SCALE // open_px
            if qty <= 0:
                return  # rejected: zero quantity
            self.cash -= spend
            self.qty = qty
            self.pos_asset = asset
            self.entry_step = (t - self.first_t) // STEP_MS
            self.entry_px = open_px
            self.peak_close = open_px
            self.filled_trades += 1
        else:  # sell 100: the whole position
            if self.qty <= 0:
                return
            value = self.qty * open_px // SCALE
            self.cash += value * 9970 // 10000
            self.qty = 0
            self.pos_asset = None
            self.entry_step = None
            self.entry_px = None
            self.peak_close = None
            self.filled_trades += 1
            step = (t - self.first_t) // STEP_MS
            self.cooldown_until = step + COOLDOWN_STEPS

    # -- features ---------------------------------------------------------
    def momentum(self, asset, steps):
        cs = self.closes[asset]
        if len(cs) <= steps or cs[-1 - steps] <= 0:
            return None
        return cs[-1] / cs[-1 - steps] - 1.0

    def zscore(self, asset, steps):
        """Momentum scaled by realized volatility over the same window."""
        cs = self.closes[asset]
        mom = self.momentum(asset, steps)
        if mom is None or len(cs) <= steps:
            return None
        rets = [math.log(cs[i] / cs[i - 1])
                for i in range(len(cs) - steps, len(cs))]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        vol = math.sqrt(var)
        if vol <= 0:
            return None
        return mom / (vol * math.sqrt(steps))

    # -- decision ---------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_s, close_s = c.get("open"), c.get("close")
        if asset not in ASSETS or type(t) is not int:
            return HOLD
        if not (isinstance(open_s, str) and open_s.isascii()
                and open_s.isdigit() and isinstance(close_s, str)
                and close_s.isascii() and close_s.isdigit()):
            return HOLD
        if len(open_s) > 20 or len(close_s) > 20:
            return HOLD
        open_px, close_px = int(open_s), int(close_s)
        if open_px <= 0 or close_px <= 0:
            return HOLD

        if self.first_t is None:
            self.first_t = t
        step = (t - self.first_t) // STEP_MS

        self.resolve_pending(asset, t, open_px)

        self.closes[asset].append(close_px)
        for store, span in ((self.ema_fast, 8), (self.ema_slow, 32)):
            k = 2.0 / (span + 1)
            prev = store.get(asset)
            store[asset] = (float(close_px) if prev is None
                            else close_px * k + prev * (1 - k))

        if self.pending is not None:
            return HOLD

        # Exit management for the held asset.
        if self.pos_asset == asset:
            if close_px > self.peak_close:
                self.peak_close = close_px
            held = step - self.entry_step
            trail_hit = close_px <= self.peak_close * (1 - TRAIL)
            stop_hit = close_px <= self.entry_px * (1 - STOP)
            mom16 = self.momentum(asset, 16)
            trend_break = (mom16 is not None and mom16 < 0
                           and close_px < self.ema_slow[asset])
            if held >= MIN_HOLD_STEPS and (trail_hit or stop_hit
                                           or trend_break):
                self.pending = ("sell", asset, t, 0)
                return {"action": "sell", "pct": 100}
            return HOLD
        if self.pos_asset is not None:
            return HOLD  # one position at a time

        # Prize-eligibility fallback: never finish tradeless. Keyed on
        # filled trades, not decisions, so a fallback (or impulse) buy that
        # was rejected for a missing next candle is retried on later steps.
        if (self.filled_trades == 0 and self.buy_decisions < 6
                and FALLBACK_STEP <= step <= 280):
            scores = {a: self.momentum(a, 16) for a in ASSETS}
            known = {a: s for a, s in scores.items() if s is not None}
            if not known or asset == max(known, key=lambda a: known[a]):
                return self._buy(asset, t, FALLBACK_PCT)
            return HOLD

        # Impulse entry.
        if (step < WARMUP_STEP or step > LAST_ENTRY_STEP
                or step < self.cooldown_until
                or self.entries >= MAX_ENTRIES):
            return HOLD
        mom = self.momentum(asset, MOM_STEPS)
        mom_short = self.momentum(asset, 4)
        z = self.zscore(asset, MOM_STEPS)
        if mom is None or mom < ENTRY_MOM:
            return HOLD
        if mom_short is None or mom_short <= 0:
            return HOLD
        if z is None or z < ENTRY_Z:
            return HOLD
        if not (self.ema_fast[asset] > self.ema_slow[asset]
                and close_px > self.ema_slow[asset]):
            return HOLD
        # Strongest asset only, by volatility-adjusted momentum. Other
        # assets use their latest close seen so far (at most one step old).
        zs = {a: self.zscore(a, MOM_STEPS) for a in ASSETS}
        if any(v is None for v in zs.values()):
            return HOLD
        if asset != max(ASSETS, key=lambda a: zs[a]):
            return HOLD
        # Breadth: an alt-wide move vs BTC, not one thin pool spiking.
        moms = [self.momentum(a, MOM_STEPS) for a in ASSETS]
        breadth = sum(1 for m in moms if m is not None and m > 0)
        if breadth < BREADTH_MIN and mom < BREADTH_BYPASS_MOM:
            return HOLD
        return self._buy(asset, t, BUY_PCT)

    def _buy(self, asset, t, pct):
        spend = self.equity() * pct // 100
        if spend <= 0 or spend > self.cash:
            return HOLD
        self.entries += 1
        self.buy_decisions += 1
        self.pending = ("buy", asset, t, spend)
        return {"action": "buy", "pct": pct}


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
