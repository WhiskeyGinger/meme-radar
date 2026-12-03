# Meme Radar

Solana meme coins with real momentum that pass rug-pull safety checks, posted to Discord, with every alert
paper-traded so the record is public.

**Paper buy and sell signals (v2, from 2026-11-30).** Every alert comes with a 🟢 BUY card. Right after that post goes
through, the radar fetches the coin's price and uses it as the simulated $10 buy price, so results start when members can
actually see the alert. It then watches the price every minute; when the first rule hits (🎯 +50% take profit, 🛑 −30% stop
loss, or ⏰ 24 hours after the BUY post) it posts 🔴 SELL, fetches the price right after that post, sells at it, and edits the
SELL post with the profit or loss. Each trade records when the coin was spotted, when the BUY posted, the spotted price, the
buy price, the sell-signal price and the sell price, and the scoreboard shows the average price move in both gaps. If a
price can't be read right after a post, the trade uses the next minute's price. Trades priced at the scan (v1,
2026-11-29 to 2026-11-30) finish under their own rules and are counted separately. Change them with the variables `TAKE_PROFIT` (0.5), `STOP_LOSS` (0.3) and
`MAX_HOURS` (24); each trade keeps the rules it was opened with. Trades opened before 2026-11-29 finish under the earlier
rules (half out at 2x, −50%, 7 days) and are counted separately.

**🎓 Graduates members channel (optional).** Set the secret `DISCORD_GRADUATES_WEBHOOK` to a webhook in a members channel and every posted 🎓 Graduates alert is copied there: the same 🟢 BUY card, the 🔴 SELL signal (edited with the paper result) and its own 📊 Graduates-only scoreboard, edited in place. 🐸 Radar alerts stay in the main channel only. The members channel pings `GRAD_PING_ROLE_ID` (repo variable) or nobody if it is unset. Paper trades are unchanged and still counted once.

**Buy on Pump.fun button.** Every buy alert (🐸 radar and 🎓 graduates) has a "Buy on Pump.fun" link button that opens
`https://pump.fun/coin/<contract address>`. It's only a link; the radar itself never buys. If Discord refuses the button, the
alert is posted with a plain link instead.

**Sell alerts.** Every 🔴 SELL signal pings `PING_ROLE_ID` like a buy alert does and carries a "Sell on Pump.fun" link button
to the same coin page, so anyone who bought from the 🟢 BUY alert gets a nudge the moment a sell rule hits and can sell in one
tap. The button stays when the post is edited with the paper result; the edit doesn't ping again. Again, only a link: you make
the trade yourself.

**Scoreboard.** One 📊 message in the channel, edited in place: win rate, average return per trade and total P&L for the
current version (v2), plus open trades and the price moves between spotting/posting and signal/selling; v1 is a separate note. The ledger (every trade, never pruned) is published to the `radar-data` branch as
`radar.json`, `ledger.csv` and `summary.json`; Kalshi Formula 6's 🏆 leaderboard reads `summary.json`.

**🎓 Graduates.** A second scanner for coins that just left Pump.fun (moved to a PumpSwap pool, LP burned). It waits out
the first 6 minutes, when Pump.fun's BOOST mode auto-buys, then judges each graduate until 45 minutes after it left. Safety:
graduated, mint and freeze revoked, creator holds under 5%, top 10 holders (not counting the pool) at most 30%, no insider
wallets, no RugCheck danger (RugCheck's "LP Unlocked" is ignored for these pools because PumpSwap burns the LP). Score 0–100:
price held at or above the graduation price (25), buyers in the last 15 min (20), buy pressure (15), volume vs liquidity (10),
holders (10), how fast it filled the curve (10), socials (10). Alerts at `GRAD_SCORE` (60), liquidity at least
`GRAD_MIN_LIQUIDITY` ($10K), with a 🟢 BUY / 🔴 SELL on the same rules and its own scoreboard section. `GRADUATES=off` turns it off.

**Paper only.** There is no wallet, key, swap or order code here, and a test fails if any is added.

Score (0–100): unique buyers, holder growth, volume vs liquidity, buy pressure, freshness, trending, and a
viral signal (several new coins launched with the same name). Safety gate (RugCheck): mint and freeze revoked,
liquidity locked/burned, top 10 holders ≤ 30%, no "danger" risks, liquidity ≥ $40K.

**🛕 Cult coins (`cult.py`, workflow `cult.yml`, from 2026-12-03).** The opposite of the radar: a once-a-day, long-term test of the
"memecoin supercycle" idea. It checks Solana's busiest pools plus a seed list of well-known older meme coins (and every meme coin it
has seen before) against strict filters: 180+ days of price history; fell 70%+ from a peak and is now 1.5x+ off the low after it
(survived, didn't die); market cap $5M–$500M; $500K+ liquidity across all pools; top 10 wallets ≤ 50% (GeckoTerminal counts exchange
and pool wallets, so BONK/WIF/POPCAT show 40–45%); mint and freeze revoked; no RugCheck danger besides LP warnings; median daily volume
$100K+ on 25+ of the last 30 days; 10,000+ holders. Holder counts are stored daily and holder growth counts in the score once there
are 7+ days. Social buzz on X isn't measured (paid data). The first time a coin passes, it gets a $10 paper buy (1% cost per side),
held 90 days with no stop loss, checked at 30 days, sold at 90, and compared with simply holding SOL over the same days. One
🛕 watchlist message (passing coins, the closest misses, scoreboard) is edited daily. It posts to `DISCORD_CULT_WEBHOOK` if set,
otherwise to the radar's private channel. Runs 9:47 AM Central with backups at 12:47 and 3:47 PM (only one run a day does anything);
`MODE=preview` prints today's list and changes nothing. The record goes to the `cult-data` branch. Every threshold is at
the top of `cult.py`.

**High risk. Most meme coins go to zero. Research and paper trading only, not advice.**

Paper trades include costs (`TRADE_COST`, default 1.5% per side for fees and slippage). Strict safety: coins still on
the Pump.fun curve (no LP lock) are skipped unless `ALLOW_CURVE=on`. Safe coins scoring 55–69 (`PRACTICE_SCORE`), and any
coin found 11 PM–7 AM Central (`QUIET_HOURS_UTC`), are practice-traded and never posted. The watcher runs around the clock so
take-profits and stops are seen overnight. The full record is published to the `radar-data` branch after every run.

Alerts scoring `TOP_SCORE` (default 85) or more with every safety check passed are marked 🔴 TOP SIGNAL (red card).

Secret: `DISCORD_WEBHOOK_URL`. Variables (optional): `PING_ROLE_ID`, `ALERT_SCORE` (default 70).
