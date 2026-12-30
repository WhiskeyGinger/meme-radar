# Meme Radar

Solana meme coins with real momentum that pass rug-pull safety checks, posted to Discord, with every alert
paper-traded so the record is public.

**Paper buy and sell signals (v2, from 2026-11-30).** Every alert comes with a 🟢 BUY card. Right after that post goes
through, the radar fetches the coin's price and uses it as the simulated $10 buy price, so results start when members can
actually see the alert. It then watches the price every scan (20 s from 2026-12-05); when the first rule hits (🎯 +50% take profit, 🛑 −30% stop
loss, or ⏰ 24 hours after the BUY post) it posts 🔴 SELL, fetches the price right after that post, sells at it, and edits the
SELL post with the profit or loss. Each trade records when the coin was spotted, when the BUY posted, the spotted price, the
buy price, the sell-signal price and the sell price, and the scoreboard shows the average price move in both gaps. If a
price can't be read right after a post, the trade uses the next scan's price. Trades priced at the scan (v1,
2026-11-29 to 2026-11-30) finish under their own rules and are counted separately. Change them with the variables `TAKE_PROFIT` (0.5), `STOP_LOSS` (0.3) and
`MAX_HOURS` (24); each trade keeps the rules it was opened with. Trades opened before 2026-11-29 finish under the earlier
rules (half out at 2x, −50%, 7 days) and are counted separately.

**🎓 Graduates members channel (optional).** Set the secret `DISCORD_GRADUATES_WEBHOOK` to a webhook in a members channel. Since 2026-12-24 members get
neutral cards (`gradcard.py`): **CALLED** with a price chart and a Live chart button, then the same card plus one post with the **RESULT**, losses too. No BUY, SELL or SKIP and no
"Buy on Pump.fun" button there (owner's order). The 📊 scoreboard uses the same wording. The private radar channel and the paper trades are unchanged.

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

**🎓 Rug checks (from 2026-12-05).** 14 of the first 75 posted graduates were drained to the pool's floor within minutes
although every check passed. Their RugCheck reports later showed 70–120 linked wallets in groups of 4–12 holding near-equal
amounts. So: (1) a graduate that passed on an older RugCheck report (results were reused for up to 10 minutes) is checked
again right before the BUY, and no fresh report means no BUY that minute; (2) every graduate trade saves the numbers behind its
check (`safety`: linked wallets and group sizes, top 10 share, creator share, holders, recent sells). (3) Four **test filters
are only logged, never applied**: wallet groups (a group of 8+ or 20+ linked wallets), clone balances (6+ top wallets within 3%
of each other), serial creator (3+ other coins, when RugCheck lists them) and heavy selling (sells in the last 2 minutes ≥ 10%
of liquidity, from GeckoTerminal's trades). `summary.json` → `graduate_filters` shows, per filter, how many finished trades it
would have blocked, how many of those were rugs (lost 90%+) and how many hit take profit; `ledger.csv` has a `would_block`
column. Turn a filter on only once it blocks clearly more rugs than winners.

**Paper only.** There is no wallet, key, swap or order code here, and a test fails if any is added.

**🤖 Bot dry run (`botsim.py`, from 2026-12-05).** Measures what a real buy bot would have got on every posted 🟢 BUY /
🔴 SELL (🐸 radar and 🎓 graduates; practice trades are skipped), without a wallet. The moment a coin passes its checks (from
2026-12-05: before the 🟢 BUY post, the way a real bot would buy; until then it was right after the paper buy) it asks
Jupiter's read-only quote API how many tokens $10 of USDC buys right now and what selling them straight back would return
(the real round-trip cost); the moment a sell rule hits, before the 🔴 SELL post, it asks what those same tokens sell for.
Each quote records how long after the coin was spotted it came and how many seconds before the paper trade
(`bot_quote_after_spot_s`, `bot_quote_before_paper_s`, `bot_sell_before_paper_s` in `ledger.csv`), so bot vs paper also
shows what those seconds are worth. The paper trades are unchanged (still priced right after the posts). A $0.01 network/priority fee
per transaction is subtracted (`BOT_NETWORK_FEE`) and quotes use a 3% slippage limit (`BOT_SLIPPAGE_BPS`). A coin with no
sell route at all counts as unsellable. Results: the 🤖 field on the 📊 scoreboard, `bot_dry_run` in `summary.json` (bot P&L
vs paper P&L on the same trades, average round-trip cost, price impact) and the `bot_*` columns in `ledger.csv`. Not
measured: bots trading ahead of a real swap and quotes moving before a transaction lands, so real results would be a bit
worse. `BOT_DRYRUN=off` (repo variable) turns it off. If the free endpoint starts refusing, add a free key from
portal.jup.ag as the secret `JUP_API_KEY`. A real-money bot would be a separate repo, switched on only after this dry run
shows a profit, with a burner wallet, a per-trade cap, a daily cap and a Discord off switch.

**⚡ Speed (from 2026-12-05).** The radar scans every 20 seconds (`POLL_SECONDS`; was 60). GeckoTerminal calls are paced to
stay under its free limit of 30 a minute (`GT_PER_MIN`, 28), so if a scan needs more calls it simply waits instead of being
refused. RugCheck safety lookups run side by side (`RC_WORKERS`, 3; were one at a time, 1.5 s apart), and 🎓 graduate deep
lookups stay at 2 a minute. The end of each run's log prints a `speed:` line with how long pacing waited and how many
rate-limit (429) answers came back. Pacing is adaptive (2026-12-06): each GeckoTerminal 429 cuts the pace by 30% (never
below `GT_MIN_PER_MIN`, 8) and 40 clean answers in a row raise it by 1 again, and a server's `Retry-After` is honoured; the
`speed:` line also shows the seconds spent waiting after 429s and the lowest pace reached. Everything used is free; the repo is public, so Actions minutes are free too.

**⚡ Feed off GeckoTerminal (from 2026-12-09).** The 🧠 smart trades / 📣 call check feed thread read coin tickers and prices
from GeckoTerminal outside the radar's pacing, which used up the free limit: one 6-hour run logged 2,080 rate-limit answers,
each costing the radar's scan a 6–12 s wait, and alerts went out about 70 s (🐸 radar) to 145 s (🎓 graduates) after a coin
was spotted. The feed now reads DexScreener (free, already used by the census), leaving GeckoTerminal to the radar's scan. Watch
the `speed:` line and `bot_quote_after_spot_s` in `ledger.csv` to see the gain.

**🤖 Bot skip rule: 🛡️ flagged wallets (from 2026-12-07).** The dry-run bot does not buy a coin when one of its top holders is on the
🛡️ Rug Intel flagged list (🐸 radar and 🎓 graduates). The 🤖 channel posts a 🟠 *Would SKIP · 🛡️ flagged wallet* card listing each
flagged wallet (Solscan link, % of supply). The coin is still quoted and its sell tracked, so the later card says what skipping
saved or cost. Skipped coins stay out of the bot's totals and are counted on their own. The scoreboards show the total profit
with the skip rule next to the total if the flagged coins had been bought too, and what skipping saved or cost. Older 🎓 trades whose
safety record has the `flagged_wallet` test filter count as skipped too (`skipped_flagged`, `skipped_would_have_pnl`,
`bot_pnl_if_bought_flagged` in `bot_dry_run`; `bot_note` = `skipped: flagged_wallet` in `ledger.csv`). The 🟢 BUY alerts and paper trades are unchanged.

**🧪 Strategy lab (`lab.py`, from 2026-12-07).** A silent test of seven sell strategies on the same coins: every v2 paper trade
(posted and practice, 🐸 radar and 🎓 graduates) is also bought $10 by each strategy at the trade's own fill, fees included, and sold
by that strategy's rules on the radar's price checks. The strategies are: current +50%/−30%/24h, +100%/−30%, +30%/−20%, +50%/−15%,
+50%/−30% within 1 h, half at +50% with the rest on a 30% trailing stop, and a 25% trailing stop. Shadows keep being priced after
the real trade is sold. Each strategy is also scored on only the coins the rug test filters pass, and by daytime vs overnight.
Results: a 🧪 Strategy lab board in the private radar channel (one message, edited in place), a 🧪 field on the 📊 scoreboard and
`strategy_lab` in `summary.json`. It never posts an alert, changes a trade or buys anything. Strategies: `STRATEGIES` in `lab.py`.

**🥃 Whisk3y Meme Scanner (from 2026-12-09).** The lab now runs only the Half-hour rules (+50% / −30% / 30 min) and variants that
change one thing. Two variants change which coins are bought instead of how they're sold: **skip red-hot coins** (no buy when the
score is 90+; in replay of 216 past coins those lost −15% per trade while the rest made +4.5%) and **rug filter** (no buy on 🎓
graduates the clone-balance test filter flags; replay showed no gain yet, so it's tested live). Coins a variant passes on are
counted on the board ("Passed on by its buy rule") and left out of its totals. Every trade also records how far the coin had
already run when spotted (`run_up`: GeckoTerminal's 5-minute and 1-hour price change; `run_up_m5_pct`, `run_up_h1_pct` in
`ledger.csv`), so a "don't chase" buy rule can be tested once there's data.

**🧪 Strategy lab replay (`replay.py`, workflow `replay.yml`, from 2026-12-07).** Runs every lab strategy over the 1-minute
price history (GeckoTerminal candles) of each finished v2 trade from before the live lab started, so the strategies can be compared
on hundreds of past coins right away. Within a minute the price is read open → low → high → close, so stops are checked before
targets. Candles are cached on the `replay-data` branch (fetched once per coin, 15 calls/min). Posts one 🧪 replay board to the
private radar channel, edited in place. Runs daily and on demand.

**Two hard rules for 🎓 calls (from 2026-12-25, owner OK).** Right before a call, one DexScreener answer must show a linked X account
(since 2026-12-28 there is no trades cap; `GRAD_MAX_TRADES` can set one). Coins that fail are paper-traded in silence, never posted;
no answer = the coin waits. `summary.json` → `graduate_rules` compares passed and blocked coins, `ledger.csv` has `rule_fails` and
`trades_h1`. Judge after 50 finished passed calls. Members' cards no longer show the score: higher scores did not do better.
Off switch: `GRAD_RULES=off`.
Since the same day also the owner's filter sheet for graduated coins: developer 0 %, top 10 at most 20 %, insiders at most 5 %, $15K+ liquidity,
250+ holders, 50+ buys in 5 minutes (150 until 2026-12-28), and the scanner sheet's graduated bucket: 10 minutes to 4 hours old, cap $80K to $1M, $25K+ volume and
55 %+ buys in 5 minutes, top 10 at most 18 % (`GRAD_SHEET=off` turns that part off).

**🔎 GMGN test (`gmgn.py`, silent, from 2026-12-27).** Every 🎓 paper trade (posted and practice) also records GMGN's own numbers right after
the buy: bundlers, insiders ("rat traders"), launch snipers, entrapment traders, bots and fresh wallets. It never blocks, posts or changes
a trade. Flags, fixed before any result: bundlers above 30% (GMGN's own limit), insiders above 5%, snipers above 10%, entrapment above
10%. A missing number is "unknown", never "fine". GMGN's rug score and wash-trading flag are not used: they are empty for new coins.
`summary.json` → `gmgn_test` shows per flag how many rugs it would have caught and how many winners it would have cost, `ledger.csv`
has `gmgn_*` columns. Judge once `ready` is true (50 finished trades with numbers). Needs the secret `GMGN_API_KEY` (a normal GMGN API
key without trading; never add a signing key here). Without it nothing happens. To test the key, run the workflow with mode `diagnose`
and a coin's address. Off switch: `GMGN_TEST=off`.

**🧪 Testing label on members' Graduates (from 2026-12-07).** The members channel copy of each 🎓 BUY/SELL and its scoreboard
carry a 🧪 TESTING label saying the signals are still being tested and are down on paper so far. The owner's channel is unchanged.
`MEMBERS_TESTING=off` removes it.

**🤖 Bot dry run channel (optional).** Set the secret `DISCORD_BOT_WEBHOOK` to a webhook in a private channel and the dry run
posts there too: a 🤖 Would BUY card per signal (tokens, price impact, instant round-trip cost), a 🤖 Would SELL card when the
paper trade sells (bot result vs paper result, or "couldn't sell" for a drained pool), and one 📊 scoreboard edited in place.

**🪞 Copy bot (`copybot.py`, dry run, from 2026-12-09).** The free "smart copy-trader": when a followed wallet buys (🧠 Smart
Money, 📌 hand-picked like Cupsey / kryptokingg / Trey / Shoen, 🎓 graduated callers), the ⚡ live feed hands it over within a
second or two and the bot runs its checks side by side, then "buys" $10 with a real Jupiter quote. Posts go to the 🤖
#bot-dry-run channel (`DISCORD_BOT_WEBHOOK`; needs the 🧠 feed on) with its own 📊 Copy bot scoreboard, and `copy_bot` in
`summary.json`. Nothing is ever bought: no wallet, key or signing, and a test fails if any is added.

| Step | Status |
|---|---|
| Free live data: public Solana WebSocket + RPC (`live.py`, `smart_feed.py`) | ✅ |
| Free always-on runner: hourly GitHub Actions radar runs | ✅ |
| Copy buys by 🧠 / 📌 / 🎓 wallets (leader bought ≥ 0.5 SOL, heard about it < 2 min later) | ✅ |
| 🛡️ Skip coins with a Rug Intel flagged wallet in the top holders (RugCheck) | ✅ |
| 🧛 Skip copycat / ⚔️ crowded names (Shoen's vamp check, DexScreener) | ✅ |
| Skip price impact > 5%, coins that can't be sold back, round trip > 15% | ✅ |
| Limits: $10 a trade, 5 open, $30 daily loss stop, one copy per coin per 24 h | ✅ |
| Sells: +50% / −30% / 24 h, or straight away when the copied wallet sells | ✅ |
| 🛑 Kill switch: `/copybot stop` · `start` · `status` in #bot-dry-run (picked up within ~15 s) | ✅ |
| Cards (buy / skip / sell) + 📊 scoreboard with results by wallet and speed | ✅ |
| Run the dry run 1–2 weeks (30+ finished trades) and compare wallets | ⏳ |
| Real buys from a hot wallet | 🔒 needs the owner's OK (separate change) |

Settings (GitHub variables): `COPYBOT=off` turns it off, `COPY_STAKE`, `COPY_MIN_SOL`, `COPY_DAILY_LOSS`. Research only, not advice.

Score (0–100): unique buyers, holder growth, volume vs liquidity, buy pressure, freshness, trending, and a
viral signal (several new coins launched with the same name). Safety gate (RugCheck): mint and freeze revoked,
liquidity locked/burned, top 10 holders ≤ 30%, no "danger" risks, liquidity ≥ $40K.

**🛕 Cult coins v2 (`cult.py`, workflow `cult.yml`, from 2026-12-04): Murad's memecoin-supercycle checklist.** Once a day it checks
Solana's busiest pools, a seed list of older meme coins and every meme coin it has seen before. **Screen:** 180+ days old; 2+
separate crashes of 70%+ (a crash ends when the price doubles off its low; crashes are remembered past CoinGecko's free 365-day
window); 90+ days with market cap under $15M; market cap $3M–$50M; $150K+ liquidity; ownership spread out among real wallets
(RugCheck's top 20, leaving out pools, labelled accounts and any wallet that is a top holder of 3+ coins, i.e. exchanges): top 10 ≤
30%, HHI ≤ 150, linked insider wallets (RugCheck's wallet-network map, the free stand-in for Bubblemaps) ≤ 5%; mint and freeze
revoked; no RugCheck danger besides LP warnings; median daily volume $25K+ on 25+ of the last 30 days; 5,000+ holders. **Buy
trigger:** market cap $5M–$20M, and holders up 5%+ over 30 days while the price is flat or falling (up ≤ 20%). Holder counts are
recorded daily, so the trigger can't fire until 21 days are recorded (late December 2026). **Not measured** (no free data): $1K+
/ $10K+ wallet counts, X engagement and mission/meme appeal; buy alerts link the coin's X and website for your own call. **Paper
trades:** $10 at the trigger (1.5% cost per side), no stop loss, checked at 30/90/180 days, sold after 365, compared with holding
SOL. One 🛕 watchlist message (screen passers with their trigger status, closest misses, scoreboard) is edited daily. Posts to
`DISCORD_CULT_WEBHOOK` if set, otherwise the radar's private channel. Runs 9:47 AM Central with backups at 12:47 and 3:47 PM;
`MODE=preview` prints today's list and changes nothing. Record: `cult-data` branch. Every threshold is a `CULT_*` variable at the top
of `cult.py`.

**📈 Volume Breakout (testing; `breakout.py`, workflow `breakout.yml`, from 2026-12-08).** From a video method: GMGN's 1-hour
Trending list (not the Trenches), buy coins whose volume is surging while the market cap is still low, before the big callers
pile in around $10M. GMGN has no public feed, so it reads GeckoTerminal's Solana Trending pools (1 h). Every 15 minutes: pool
1 h+ old and off the curve ($20K+ liquidity), MC $100K-$8M, $50K+ volume in the last hour and 3x+ its usual hour, price +10% to
+300% in the hour with more buys than sells, still within 25% of the hour's high (5-minute candles), and RugCheck clean (mint
and freeze revoked, top 10 real wallets ≤ 35%, linked insiders ≤ 10%, no dangers besides LP). Paper $10: +50% take, −25% stop,
sold after 6 h. Posts to `DISCORD_BREAKOUT_WEBHOOK`, else the testing lab (`DISCORD_WEBHOOK_URL`); record on `breakout-data`.

**🪖 Mitch's (testing name; `mitch.py`, workflow `mitch.yml`, from 2026-12-04; RETIRED 2026-12-13).** Retired at the owner's ask
after 0 wins in 21 finished trades (−70% per trade, −$147): no new scans or buys, the trades still open settle under their own
rules (one short pass per hourly run), a 🏁 final scoreboard was posted once and the board shows the final record. History stays
on `mitch-data`; `RETIRED=None` in `mitch.py` brings it back. An early "trench" strategy in the style of Mitch
(@idrawline), every 15 minutes. It watches Solana trending and busy Pump.fun/meme coins with market cap $150K–$10M, $25K+ liquidity
and a pool at least 3 hours old (each watched 24 hours after it was last a candidate) and records their holder counts. A coin is a
🟢 BUY when a floor is forming: 30–90% below its peak, no new 24-hour low in the last 4 hours and 1.1x+ off that low; holders up 5%+
in about 4 hours and not falling in the last hour (300+ holders); and it's safe: mint and freeze revoked, creator under 5%, top 10 real
wallets ≤ 30%, linked/insider wallets ≤ 5%, no RugCheck danger besides LP warnings. Mitch's "delusional community" check isn't
measurable; the alert links the socials. Paper trades: $10 at the price right after the BUY posts (cost by liquidity); 🛑 −50% stop
until the money is back; 💰 sell half at 2x (money back); 🌙 the moonbag is sold at 10x or after 14 days; ⏰ no 2x in 7 days → sold.
Prices are checked every 15 minutes. Its own 📊 scoreboard message is edited every run. Posts to `DISCORD_MITCH_WEBHOOK` if set,
otherwise the radar's private channel. Record: `mitch-data` branch. Thresholds are `MITCH_*` variables at the top of `mitch.py`.
If it leaves testing, rename it (`NAME` in `mitch.py`) and its channel.

**🛡️ Rug Intel (`wallets.py`, workflow `wallets.yml`, from 2026-12-05).** Rug crews launch each coin from a fresh creator
wallet, so creator lists catch nothing; what repeats are the helper wallets holding the supply before the dump. The 🎓 Graduates
scanner now saves the top 20 real wallets (pool, exchanges, programs and other RugCheck-labelled accounts left out) of every
graduate it deep-checks, bought or not (`wallet_obs` in radar.json, kept 48 h). Rug Intel runs with each hourly radar start, copies
the snapshots into its own record and, 2+ hours after each check, marks the coin **collapsed** (a radar paper trade on it lost 90%+,
or at most 10% of its price at the check is left) or **survived**. Each wallet's record counts the collapsed vs survived coins it
held (at least 0.3% of supply) at check time. 🚩 **Flagged** = 3+ collapses at a 75%+ collapse rate (bots and market makers that sit
in everything fail the rate test); 🔎 **watch** = 2. A 🚩 card (Solscan and RugCheck buttons) is posted once per newly flagged
wallet, and one 🛡️ watchlist board is edited in place every run. Posts only to `DISCORD_RUGINTEL_WEBHOOK` (no fallback channel).
The record and `flagged.json` go to the `wallets-data` branch; the radar loads `flagged.json` as a fifth log-only Graduates test
filter, `flagged_wallet`. Thresholds: `RUGINTEL_*` variables at the top of `wallets.py`. These are on-chain track records, not
accusations: a flagged wallet can also be a bot, and nothing here tries to identify who is behind a wallet. The list starts empty
and fills as graduates are checked (wallet snapshots only began with this change; nothing is back-filled from after a collapse,
when the dumpers have already left the top holders).

**🧠 Smart Money (`smart.py`, workflow `smart.yml`, from 2026-12-05).** The mirror image of Rug Intel, built on the same
graduate wallet snapshots (`wallet_obs`). Each graduate's price is followed hourly for 24 h: **2x or more** (highest hourly
price) = ran; after 24 h, ≤10% left = collapsed, else flat. A wallet is 🧠 **smart** at 3+ runners with a 40%+ runner rate and at
most 25% collapsed (👀 watch at 2); wallets on Rug Intel's flagged list never count. Posts only to `DISCORD_SMART_WEBHOOK`: a 🧠
card for each new smart wallet, a 💰 card when a freshly checked graduate (≤2 h old) has smart wallets among its top holders, and
one leaderboard edited in place. The record (`record.json`) and the list (`smart.json`) go to the `smart-data` branch. The radar
loads `smart.json` and records `smart_holders` on every graduate trade (ledger column too); `summary.json`'s `smart_signal`
compares finished graduate trades with and without smart holders. **Log only**: it never changes an alert. Thresholds:
`SMART_*` variables at the top of `smart.py`. Starts empty; hourly sampling can miss a spike shorter than an hour.
**v2 (2026-12-08):** smart = **5+** runners, watch = 3+. A 🤖 screen leaves out bots (300+ transactions in 24 h, public Solana
RPC), flippers (gone from the top holders within the hour in 60%+ of checked coins), insiders (RugCheck insider label in half
or more of their coins), twins (same 3+ coins as an earlier wallet: one person) and, with the free `HELIUS_API_KEY` secret,
wallets that lose money after fees on 5+ sold-out coins. Once 30+ finished 🎓 Graduates trades had smart holders and beat the
rest by 10+ points of average return with no more rugs, the channel posts **✅ Smart wallets ready for review** once.

**🏅 Proven creators (`creators.py`, runs in `smart.yml` right after Smart Money, from 2026-12-06).** The opposite of the
serial-creator filter. The 🎓 Graduates deep check now also saves each coin's **creator** and the creator's other coins
(RugCheck `creatorTokens`, in `wallet_obs`). Each creator's other coins are looked up on GeckoTerminal (tokens/multi, one call per
creator, again weekly): worth **$1M+ now** = 🟢 hit, under $20K or gone = ⚫ dead (today's value is a floor on how a coin did). Our own
graduates from that creator are followed 24 h like Smart Money (2x = ran). 🏅 **Proven** = 2+ good coins at a 20%+ hit rate and
under 80% dead; 🚩 **flagged** = 3+ coins, none good, 80%+ dead or collapsed. Posts only to `DISCORD_CREATORS_WEBHOOK` (private test
channel): 🏅 new proven creator, 🔔 a proven creator's coin graduating, one board edited in place. `creators.json` and
`creators-record.json` go to `smart-data`; the radar loads `creators.json` and opens a silent **practice trade** (strategy
`creator`, never posted) on every safe graduate from a proven creator, scored in `summary.json` as `creator_practice_scoreboard`.
Most creators launch from fresh wallets, so the list grows slowly (weeks). Paper only.

**🛡️ /rugcheck (`rugbot/worker.js`, from 2026-12-05).** A Discord slash command on a free Cloudflare Worker: `/rugcheck <address>`
answers in the channel with a 🚩 flagged / 🔎 on-watch card for a listed wallet, a top-holder check for a coin's contract address
(RugCheck's top holders against the list), or ✅ not on the list. It reads `flagged.json` (flagged and watch lists) from the
public `wallets-data` branch; it holds no keys besides the bot token used once by `/register`. Test: `node rugbot/test_worker.mjs`.
Setup: paste `worker.js` into a Cloudflare Worker, set `DISCORD_PUBLIC_KEY`, `DISCORD_APPLICATION_ID` and the secret
`DISCORD_TOKEN`, open `<worker>/register` once, then set the Developer Portal's Interactions Endpoint URL to the Worker's URL.
Deployed as Worker `rug-intel` (https://rug-intel.sphelps693.workers.dev), built by Cloudflare straight from this repo:
Settings → Builds → Git repository `WhiskeyGinger/meme-radar`, branch `main`, path `rugbot`, deploy command `npx wrangler deploy`
(`rugbot/wrangler.toml`). Every merge to `main` redeploys it.

**🥃 X live feed · /xfeed (`rugbot/xfeed.js`, from 2026-12-11).** Admins type `/xfeed add account:<name>` (optional
`only_coins`) in a channel and that X account's new posts are posted there by the Rug Intel bot; `/xfeed remove` and `/xfeed list`
(shows whether X lets each account be read). The Worker's cron (every 2 min) reads FxTwitter's free API
(`api.fxtwitter.com/2/profile/<name>/statuses`), skips replies and reposts, starts each new account from its next post, and keeps
the list in the `XFeedStore` Durable Object. Status for the health board: `GET /xfeed.json`. Replaces the separate
"Whisk3y Live Feed" Worker, whose code was never in a repo.

**📣 #pump-calls relay (`rugbot/worker.js`, from 2026-12-11).** The owner's iPhone Shortcut forwards Pump.fun app notifications
to `POST <worker>/pump` (header `X-Relay-Key`, JSON `{"title": …, "body": …}`) instead of straight to the channel. The Worker
reads the coin out of the notification (`@x called BALLHOG`, `@x updated their POLYBEAR call`, `New popular coin: …`, `Now trending: …`,
`N traders aped into …`) and posts a 🧪 TESTING card to #pump-calls styled like the #graduates testing cards (blue, testing note in the footer), titled
`🧪 TESTING · 📣 CALL · $BALLHOG` (or `✏️ CALL UPDATED`, `🔥 NEW POPULAR COIN`…), with the coin's name in bold in the call line and the
quoted message. Prediction-market calls (`Vikings vs. Patriots at 63%`) show as 🎯 market calls without a `$`. Anything
it can't read still posts, with the notification title as the headline. Secrets on the Worker: `PUMP_RELAY_KEY` (any long random
text, also typed into the Shortcut) and `PUMP_CALLS_WEBHOOK` (the #pump-calls webhook link).

**📌 /follow (`rugbot/worker.js`, from 2026-12-08).** In 🧠 smart-trades or 📣 call-check (the command answers only there):
`/follow add wallet:<address> name:<name>`, `/follow remove wallet:<address or name>`, `/follow list`. The list is kept in the
Worker's `FollowList` Durable Object (declared in `wrangler.toml`, no setup) and served at `<worker>/followed.json`;
`smart_feed.py` reads it every look (`FOLLOW_URL`), so an added wallet is followed by name within a minute (trades from then
on only) and its sells go to call check. `remove` also hides a built-in `PINNED` wallet; `add` brings it back. The Worker's
10-minute cron registers new slash commands with Discord by itself.

**High risk. Most meme coins go to zero. Research and paper trading only, not advice.**

Paper trades include costs (`TRADE_COST`, default 1.5% per side for fees and slippage). Strict safety: coins still on
the Pump.fun curve (no LP lock) are skipped unless `ALLOW_CURVE=on`. Safe coins scoring 55–69 (`PRACTICE_SCORE`), and any
coin found 11 PM–7 AM Central (`QUIET_HOURS_UTC`), are practice-traded and never posted. The watcher runs around the clock so
take-profits and stops are seen overnight. The full record is published to the `radar-data` branch about every 50 minutes during the watch (`PUBLISH_MINUTES`, via
`publish_radar.sh`, so the hourly Rug Intel and Smart Money runs see new coins) and again at the end of every run.

Alerts scoring `TOP_SCORE` (default 85) or more with every safety check passed are marked 🔴 TOP SIGNAL (red card).

Secret: `DISCORD_WEBHOOK_URL`. Variables (optional): `PING_ROLE_ID`, `ALERT_SCORE` (default 70).

**Squads (silent data, 2026-12-26).** `squads.py` watches named groups of public Pump.fun wallets on paper, starting with BigTittyCabal (31 wallets). It records their buys, sells and finished trades, and coins that 2+ members bought in 24 h, in `squads.md` on the radar-data branch. It never posts, and squad trades don't reach smart-trades, call check, the copy bot or any score. One wallet is read every 30 s. `SQUADS=off` turns it off.

**📋 Coin census (silent data, 2026-12-07).** `census.py` logs every coin the radar pulls (new and trending pools) once, with its first numbers, and follows the ones big enough to matter (the radar's `big_enough()` test, trending, or a graduate) for 24 h through DexScreener's free token endpoint: price, liquidity, market cap, volume, buys/sells and socials at 15 min, 30 min, 1 h, 2 h, 4 h, 6 h, 12 h and 24 h, plus the peak, ending 🚀 10x / 🟢 2x / ⚪ flat / 🔴 collapsed. Stored in `.state/census.json` and published as `census.json` on the radar-data branch. At most 4 DexScreener calls per scan; it never posts, trades or changes alerts. `CENSUS=off` turns it off.

## 📊 Chart Filter (testing, paper only)

The owner's Pump.fun-terminal filters (video, 2026-12-09), run as a paper test: **Graduated** tab · Solana · launchpads
Pump.fun, Stonk.fun and Raydium LaunchLab · market cap $10K+ · global fees 4+ SOL · Mayhem Mode hidden · no calls on flat
charts, only coins with real chart movement (real dips that get bought back, 20+ buyers in 15 min). Sells on the lab's
Half-hour rules (+50% / −30% / 30 minutes). Every pick gets a ✅ PROFIT or ❌ LOSS post when it sells, its BUY post is edited
with the result, and one 📊 board (edited in place) lists every pick. A 📌 filters & strategy message is posted once (and
re-posted when `VERSION` changes) for the Discord bot to pin.

`chartfilter.py`, workflow **Chart Filter** (starts with each Meme radar run; 28 passes, 2 minutes apart). Posts to
`DISCORD_CHARTFILTER_WEBHOOK`, otherwise the radar's private testing-lab channel. Global fees need `HELIUS_API_KEY`
(estimate: average fee + priority fee + Jito tip of the pool's last 100 transactions × its 24 h buys and sells). Mayhem Mode
is read from the PumpSwap pool on chain; the layout is checked against the coin's mint before the flag is trusted. Thresholds
are `CF_*` variables. Record: `chartfilter-data` branch.

## Bonded Dip (testing, paper only)

Golden zone test on Pump.fun coins that have already bonded (`bonddip.py`, workflow **Bonded Dip**, every 30 seconds around the
clock, from 2026-12-24). **All buy and sell numbers live in `bonddip_settings.json`**; change `version` with them so results never
mix. The tests refuse settings that make no sense.

* **Chart:** every call card gets a chart with the Fibonacci already placed on the low and high the buy used, plus the buy, stop and
  sale (`fibchart.py`, drawn by the runner's own Chrome from our own price looks; no chart service, no cost). 5-minute candles, refreshed with every
  new candle until the trade is sold.
* **Buy:** bonded 30 min to 6 h ago, ran 2x+ since bonding, fell into the zone (50% to 65% of the run given back) without breaking
  the 78.6% line, bounced 5%+ with more buys than sells and selling fading.
* **Safety (all must pass):** $20K+ liquidity, mint and freeze revoked, no RugCheck danger, top 10 at most 25%, no linked wallet
  group (8+) or clone balances (6+), no Rug Intel wallet, creator holds at most 5% and has no record of dead coins, not a copycat.
* **Sell, whichever comes first:** the old high, 2% under the 78.6% line, or 2 hours. Every buy is also scored with the fixed
  +50% / -30% / 30 min rules. A pool that disappears counts as a total loss.
* **Rejected coins** that made the setup are tracked silently with the same rules, by failed check, to show whether a check helps.

Posts container cards to `DISCORD_BONDEDDIP_WEBHOOK` only (no fallback channel). Prices come from DexScreener; GeckoTerminal is used only
to find new pools. Record: `bonddip-data` branch. Not measured: the creator's own selling, callouts, number of different buyers.

**Replay before launch (2026-12-23):** the same logic over the saved 1-minute candles of 221 past paper-trade coins gave 99 trades, 35%
won, average -7.3% (95% range about -17% to +2%); the fixed sell rules averaged -9.2% on the same buys. The replay had no
order-flow data or new safety checks and only covers coins the radar had already picked. It has not shown an edge.

## 🕵️ Burner tracer (`burner_tracer.py`)

Looks for unlisted "quiet" side wallets of known Solana KOLs on Pump.fun. Research only: it reads public data through Helius,
never trades or posts, and a match is evidence, not proof (check each wallet on Solscan). Three checks run for every KOL:

1. **Direct 2-hop funding**: SOL the KOL sends out (1-50 SOL, outside their trading bursts) to a fresh wallet (under 50 transactions,
   no swaps before the funding) that buys Pump.fun coins within 48 h, one or two hops away.
2. **Exchange / instant-swap match**: the KOL sends 1.5-50 SOL to an exchange or swap service, and a fresh early buyer receives
   97.5-99.8% of that amount from an exchange 3-20 min later.
3. **Pre-call buys**: the first 25 buyers of a coin the KOL called that took 0.5-3% of supply at least 2 min before the tweet (or,
   with no tweet time, before the KOL's own buy), checked against 1 and 2. Wallets funded by the same parent or buying within 60 s
   of each other on 2+ coins share a `linked_cluster_id`.

Confidence: **CRITICAL** (funding trail + a pre-call buy), **HIGH** (a trail on its own, or an exchange match + a pre-call buy),
**MEDIUM** (pre-call buys on 2+ coins, no trail). Money that goes through an exchange can only be matched by timing and amount.

### Set up and run a test scan

1. Get a free API key at <https://dashboard.helius.dev> (sign up → API Keys → copy).
2. Make a file named `.env` next to the script:
   ```
   HELIUS_API_KEY=your-key-here
   ```
3. `pip install aiohttp`, then a small test: `python burner_tracer.py --only --kol "Cooker 8deJ9xeUvXSJwicYptA9mHsU2rN2pDx37KWzkDkEXhU6" --days 2`

### Add several KOLs at once

Paste any lines that hold a Solana address, for example straight from a spreadsheet:

```
python burner_tracer.py --paste          # paste, then Ctrl-D (Ctrl-Z Enter on Windows)
python burner_tracer.py --kols-file kols.txt
```

`Name @handle ADDRESS`, `Name ADDRESS` or a bare address all work, one per line or many on one line. Added KOLs join the
built-in list in `CONFIG` (`--only` scans just the added ones). For a coin the KOL tweeted, add
`--token CONTRACT:UNIX_TIME:Name` (repeatable); without it the tracer uses each KOL's recent buys.

**From the dashboard (2026-12-29):** add wallets in the Burner Tracer tab. `burners.yml` looks at that queue with every hourly radar
start (`burner_queue.py`), scans up to 10 wallets once and never repeats a request after an error. Limits: 600 enhanced Helius calls a
scan (about 60,000 credits) and 3,000 a month. Needs the repo secret `HELIUS_BURNER_API_KEY`; without it a request keeps waiting.
(Not `HELIUS_API_KEY`: that one also switches on extra calls in the radar.) `all_burners.json` on `burners-data` holds
every find so far with its best confidence; `request.json` says how the last request went.

In GitHub: **Actions → 🕵️ Burner tracer → Run workflow**, paste the wallets into **kols**. It uses the repo's `HELIUS_BURNER_API_KEY`
secret and saves the results to the `burners-data` branch (`burners.md` to read, `watchlist_import.json` for GMGN, Axiom or
Telegram trackers, `discovered_burners.json` with the full evidence).

Exchange and swap-service addresses live in `CONFIG['CEX_AND_SWAP_WALLETS']`. Confirm each on Solscan and add FixedFloat,
ChangeNOW, deBridge or Mayan addresses there (they rotate). Any funder with 1,000+ transactions in a day also counts as an exchange.
