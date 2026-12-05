# 🎓 Graduates backtest · 2026-12-05T19:30+00:00

Replayed **126** of 128 finished graduate trades on minute candles (2 had no candles).
Replay check: same outcome as the real trade on 115 of 126; real P&L +$76.19 vs replay +$129.73.
Compare each rule with the baseline line, not with the real P&L. Small samples: treat differences of a few trades as noise.

## Rules

| Rule | Trades | Win rate | P&L | Fast dumps (≤15m) | Skipped | Winners skipped | Fast dumps skipped |
|---|---|---|---|---|---|---|---|
| Baseline (replay of every trade) | 126 | 58% | +$129.73 | 46 | 0 | 0 | 0 |
| Skip score 85+ | 95 | 62% | +$132.83 | 30 | 31 | 14 | 16 |
| Skip score 90+ | 110 | 60% | +$135.99 | 38 | 16 | 7 | 8 |
| Skip score 95+ | 116 | 60% | +$132.49 | 41 | 10 | 4 | 5 |
| Recheck after 1 min, skip if down at all | 64 | 59% | +$74.23 | 24 | 62 | 28 | 28 |
| Recheck after 1 min, skip if down more than 5% | 94 | 60% | +$108.92 | 33 | 32 | 10 | 19 |
| Recheck after 1 min, skip if down more than 10% | 105 | 59% | +$117.94 | 38 | 21 | 5 | 13 |
| Recheck after 2 min, skip if down at all | 76 | 54% | +$44.00 | 30 | 50 | 19 | 26 |
| Recheck after 2 min, skip if down more than 5% | 103 | 56% | +$78.55 | 37 | 23 | 3 | 18 |
| Recheck after 2 min, skip if down more than 10% | 107 | 56% | +$74.05 | 39 | 19 | 2 | 15 |
| Recheck after 3 min, skip if down at all | 83 | 57% | +$76.35 | 27 | 43 | 13 | 28 |
| Recheck after 3 min, skip if down more than 5% | 96 | 57% | +$87.36 | 31 | 30 | 5 | 24 |
| Recheck after 3 min, skip if down more than 10% | 103 | 55% | +$72.34 | 35 | 23 | 2 | 21 |
| Skip if 1.5x+ graduation price | 54 | 57% | +$54.44 | 20 | 72 | 42 | 26 |
| Skip if 2.0x+ graduation price | 91 | 62% | +$120.23 | 30 | 35 | 17 | 16 |
| Skip if 3.0x+ graduation price | 110 | 58% | +$108.77 | 41 | 16 | 9 | 5 |
| Skip if up 30%+ in last 10 min | 104 | 57% | +$98.00 | 39 | 22 | 14 | 7 |
| Skip if up 50%+ in last 10 min | 114 | 57% | +$109.57 | 43 | 12 | 8 | 3 |
| Skip if up 100%+ in last 10 min | 119 | 58% | +$122.68 | 43 | 7 | 4 | 3 |
| Skip serial creators (3+ other coins, today's count) | 120 | 60% | +$141.95 | 42 | 6 | 1 | 4 |

## By score

| Rule | Trades | Win rate | P&L | Fast dumps (≤15m) | Skipped | Winners skipped | Fast dumps skipped |
|---|---|---|---|---|---|---|---|
| Score 0-69 | 36 | 67% | +$65.46 | 8 | 0 | 0 | 0 |
| Score 70-79 | 42 | 62% | +$56.14 | 14 | 0 | 0 | 0 |
| Score 80-89 | 32 | 50% | +$14.39 | 16 | 0 | 0 | 0 |
| Score 90-100 | 16 | 44% | −$6.26 | 8 | 0 | 0 | 0 |

## By price vs graduation

| Rule | Trades | Win rate | P&L | Fast dumps (≤15m) | Skipped | Winners skipped | Fast dumps skipped |
|---|---|---|---|---|---|---|---|
| 0.0x-1.0x graduation price | 2 | 0% | −$6.62 | 1 | 0 | 0 | 0 |
| 1.0x-1.5x graduation price | 52 | 60% | +$61.06 | 19 | 0 | 0 | 0 |
| 1.5x-2.0x graduation price | 37 | 68% | +$65.79 | 10 | 0 | 0 | 0 |
| 2.0x-3.0x graduation price | 19 | 42% | −$11.46 | 11 | 0 | 0 | 0 |
| 3.0x-up graduation price | 16 | 56% | +$20.96 | 5 | 0 | 0 | 0 |

## By run-up before the buy

| Rule | Trades | Win rate | P&L | Fast dumps (≤15m) | Skipped | Winners skipped | Fast dumps skipped |
|---|---|---|---|---|---|---|---|
| -100% to +0% in last 10 min | 9 | 33% | −$4.05 | 5 | 0 | 0 | 0 |
| +0% to +15% in last 10 min | 10 | 70% | +$20.22 | 3 | 0 | 0 | 0 |
| +15% to +30% in last 10 min | 7 | 71% | +$14.26 | 2 | 0 | 0 | 0 |
| +30% to +50% in last 10 min | 10 | 60% | +$11.57 | 4 | 0 | 0 | 0 |
| +50% to up in last 10 min | 12 | 67% | +$20.16 | 3 | 0 | 0 | 0 |

## By creator history

| Rule | Trades | Win rate | P&L | Fast dumps (≤15m) | Skipped | Winners skipped | Fast dumps skipped |
|---|---|---|---|---|---|---|---|
| Creator: 1-2 other coins | 4 | 75% | +$9.26 | 1 | 0 | 0 | 0 |
| Creator: 3+ other coins | 6 | 17% | −$12.22 | 4 | 0 | 0 | 0 |
