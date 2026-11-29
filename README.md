# Meme Radar

Solana meme coins with real momentum that pass rug-pull safety checks, posted to Discord, with every alert
paper-traded so the record is public.

**Paper buy and sell signals.** Every alert comes with a 🟢 BUY card: a simulated $10 buy at the current price. The radar
then watches the price every minute and posts 🔴 SELL with the profit or loss when the first rule hits: 🎯 +50% take
profit, 🛑 −30% stop loss, or ⏰ 24 hours. Change them with the variables `TAKE_PROFIT` (0.5), `STOP_LOSS` (0.3) and
`MAX_HOURS` (24); each trade keeps the rules it was opened with. Trades opened before 2026-11-29 finish under the earlier
rules (half out at 2x, −50%, 7 days) and are counted separately.

**Scoreboard.** One 📊 message in the channel, edited in place: win rate, average return per trade and total P&L for the
current rules, plus open trades. The ledger (every trade, never pruned) is published to the `radar-data` branch as
`radar.json`, `ledger.csv` and `summary.json`; Kalshi Formula 6's 🏆 leaderboard reads `summary.json`.

**Paper only.** There is no wallet, key, swap or order code here, and a test fails if any is added.

Score (0–100): unique buyers, holder growth, volume vs liquidity, buy pressure, freshness, trending, and a
viral signal (several new coins launched with the same name). Safety gate (RugCheck): mint and freeze revoked,
liquidity locked/burned, top 10 holders ≤ 30%, no "danger" risks, liquidity ≥ $40K.

**High risk. Most meme coins go to zero. Research and paper trading only, not advice.**

Paper trades include costs (`TRADE_COST`, default 1.5% per side for fees and slippage). Strict safety: coins still on
the Pump.fun curve (no LP lock) are skipped unless `ALLOW_CURVE=on`. Safe coins scoring 55–69 (`PRACTICE_SCORE`), and any
coin found 11 PM–7 AM Central (`QUIET_HOURS_UTC`), are practice-traded and never posted. The watcher runs around the clock so
take-profits and stops are seen overnight. The full record is published to the `radar-data` branch after every run.

Alerts scoring `TOP_SCORE` (default 85) or more with every safety check passed are marked 🔴 TOP SIGNAL (red card).

Secret: `DISCORD_WEBHOOK_URL`. Variables (optional): `PING_ROLE_ID`, `ALERT_SCORE` (default 70).
