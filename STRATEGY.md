# Strategy

## The problem

288 fifteen-minute steps. Each step sends one candle per asset (ETH, SOL,
RAY, in that order), quoted in BTC in pBTC per whole unit. The bot answers
each line with hold, buy N% of total holdings, or sell N% (N a whole number
from 20 to 100). Orders fill at the next candle's open with a 0.3% fee; an
order whose asset has no candle at the next step is rejected. Positions
left at the end are sold at the latest close with the same fee. The score
is final BTC × (1 − worst drawdown of the equity curve), and an entry with
no filled trade ranks below every entry that traded and takes no prize.

Two consequences drive the design:

1. **Fees punish churn.** A round trip costs 0.6% of the traded amount.
   A naive candle-direction momentum bot trades hundreds of times and
   bleeds most of the ledger to fees. This bot enters at most twice
   (plus a possible small fallback), so worst-case fee drag is bounded.
2. **Drawdown is multiplied into the score.** A position that rides up
   and then gives it all back is punished twice. Exits therefore lock in
   gains with a trailing stop instead of holding to the end on hope.

## Entry: selective impulse momentum

One position at a time, 50% of total holdings, only when all of these hold
for the asset whose line is being answered:

- 2-hour momentum (close vs 8 steps ago) is at least **+2% vs BTC**;
- 1-hour momentum (4 steps) is still positive — the move is not already
  rolling over;
- volatility-adjusted momentum `z = momentum / (σ·√8)`, with σ the
  per-step log-return volatility over the same window, is at least **0.8**,
  so a noisy thin-pool spike does not qualify on raw percent alone;
- trend filter: EMA8 above EMA32 and close above EMA32;
- the asset is the **strongest of the three** by z-score (other assets use
  their latest close seen, at most one step old);
- **breadth**: at least 2 of the 3 assets have positive 2-hour momentum,
  unless this asset's impulse is at least +3% — an alt-wide move against
  BTC, not one pool spiking alone;
- step between 16 and 275 inclusive (no entries in the first 4 hours while
  indicators warm up, none in the last ~3 hours), at most **2 entries**
  total, and at least **24 steps (6 hours) of cooldown** after an exit.

## Exit

Sell 100% of the position (after a minimum hold of 4 steps) on the first
of:

- **trailing stop**: close 1.5% below the highest close since entry;
- **hard stop**: close 1.3% below the fill price (the next candle's open,
  which the bot reads exactly when it arrives);
- **trend break**: 4-hour momentum negative and close below EMA32.

## Prize-eligibility fallback

If no trade has filled by step 200, buy 20% of the asset with the strongest
4-hour momentum. This is keyed on *filled* trades, so a buy rejected for a
missing next candle is retried on later steps (capped at 6 buy decisions).
The fallback position is managed by the same exit rules, and one impulse
entry remains available afterwards. A pending order whose asset disappears
expires once the next step has passed, so a vanished asset cannot freeze
the bot.

## Bookkeeping

The bot mirrors the ledger in exact integers: cash in pBTC, quantity in
10^-12 units, buy spend `floor(E·pct/100)`, quantity
`floor(floor(spend·9970/10000)·10^12/open)`, sell proceeds
`floor(floor(qty·open/10^12)·9970/10000)`, equity `E` marked at latest
closes. Malformed lines are answered hold, keeping the bot in lockstep.
Deterministic, standard library only, no randomness, no network.

## How the parameters were chosen

Parameters were selected on the kit's practice window plus a joint
block-bootstrap of its returns with drift removed, preferring settings that
stayed near the top across both rather than the single best practice score.
On the practice window (local reconstruction, exact integer ledger) the
bot made 4 filled trades and scored ≈ 1.0294 BTC (final ≈ 1.0396 BTC,
worst drawdown ≈ 0.98%). The bootstrap is a warning, not a promise: in
driftless resampled paths momentum entries lose on average to fees and
reversals, which is exactly why entries are capped at two, sized at 50%
rather than 100%, and gated behind a +2% impulse. The final window is
recorded after entries close; no practice result guarantees anything there.
