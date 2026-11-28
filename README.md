# Meme Radar

Solana meme coins with real momentum that pass rug-pull safety checks, posted to Discord, with every alert
paper-traded ($10: half out at 2x, stop at −50%, closed after 7 days) so the record is public.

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
