# btc-ledger-20261205

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/mekmek02/btc-ledger-20261205/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/mekmek02/btc-ledger-20261205/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A selective impulse-momentum bot for the BTC Ledger bounty: it trades ETH,
SOL and RAY quoted in BTC over 288 fifteen-minute steps, starting from 1 BTC
of paper money, and is scored on final BTC times (1 − worst drawdown).

It waits for a strong, broad, volatility-adjusted 2-hour impulse in the
single strongest asset, buys 50% of total holdings, and exits on a trailing
stop, a hard stop, or a trend break. At most two entries with a 6-hour
cooldown, so the 0.3%-per-side fee cannot churn the ledger. If nothing has
traded by step 200 it buys 20% of the strongest asset, because a tradeless
entry is prize-ineligible. See [STRATEGY.md](STRATEGY.md) for the full rules.

## Run it

```sh
python3 main.py
```

Reads one JSON candle per line on stdin and writes exactly one JSON decision
per line on stdout. Python 3 standard library only, deterministic.

## Tests

```sh
python3 tests/test_main.py
```

Synthetic protocol tests (malformed lines, flat-market fallback, impulse
entry and trailing exit, downtrend, determinism) — all passing locally.

Local practice-window replay (288 steps, BTC-quoted prices reconstructed
from the kit dataset, exact integer ledger with the 0.3% fee): 4 filled
trades, final ≈ 1.0396 BTC, worst drawdown ≈ 0.98%, score ≈ 1.0294 BTC.
This is a local reconstruction, not the official grade; the final window is
recorded after entries close, so the practice score does not predict it.

---

<sub>Entered on [make.fun](https://make.fun/?ref=dxrvhdam&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
