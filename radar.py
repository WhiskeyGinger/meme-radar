"""Meme Radar: Solana meme coins with momentum that pass rug-pull safety checks, plus a paper-traded record of every alert.

Data: GeckoTerminal (new and trending pools, price, volume, buyers), RugCheck (mint/freeze authority, liquidity lock,
holder concentration). Every alert is paper-traded with $10 (v2, 2026-11-30): bought at the price fetched right after the
🟢 BUY post succeeds, then sold at the price fetched right after the 🔴 SELL post, which goes out at +50% (take profit),
-30% (stop loss) or 24 hours after the BUY post, whichever comes first. PAPER ONLY: this file has no wallet, no keys
and no swap or order code, and must never get any. High risk, research only. Not advice.
"""
import collections, datetime as dt, json, os, queue, re, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import census as CEN                                             # 📋 silent record of every coin the radar sees
import missed as MS                                              # 🕳️ silent log of coins the safety checks turned down
import lab as L                                                   # 🧪 strategy lab: silent side-by-side sell strategies, see lab.py
import botsim as B                                               # bot dry run: read-only quotes, see botsim.py
import gradcard as GC
import skipgate as SK
import smart_feed as SF                                         # 🧠 smart trades feed: listed wallets' buys/sells, see smart_feed.py
import pumpfeed as PF                                          # 📰 pump feed: followed callers' Pump.fun posts, see pumpfeed.py
import calls as CALLS                                           # 📣 call check: pinned wallets' sells and Pump.fun callouts, see calls.py
import live as LIVE                                              # ⚡ live trade alerts (WebSocket), see live.py
import shoen as SH                                              # 🥃 Grads + Shoen: Graduates + Shoen's copycat rules (practice), see shoen.py
import ultimate_bridge as UB
import speed as SPD                                             # ⏱️ speed: delay from trade to Discord post, see speed.py
import squads as SQ                                              # squads: groups of wallets watched silently on paper, see squads.py
import copybot as CB                                            # 🪞 copy bot (dry run): copies followed wallets' buys, see copybot.py

GT='https://api.geckoterminal.com/api/v2/networks/solana/'
RC='https://api.rugcheck.xyz/v1/tokens/%s/report/summary'
STATE_PATH=Path(os.environ.get('STATE_PATH','.state/radar.json'))
HOOK=os.environ.get('DISCORD_WEBHOOK_URL','').strip()
PING_ROLE_ID=os.environ.get('PING_ROLE_ID','').strip()
GRAD_HOOK=os.environ.get('DISCORD_GRADUATES_WEBHOOK','').strip()   # optional members channel: 🎓 Graduates only, neutral cards (gradcard.py): no BUY or SELL
RISK_HOOK=os.environ.get('DISCORD_RISK_ALERTS_WEBHOOK','').strip()   # optional members #risk-alerts: a 🎓 graduate alert that hit its stop loss
GRAD_PING_ROLE_ID=os.environ.get('GRAD_PING_ROLE_ID','').strip()
SHOEN_HOOK=os.environ.get('DISCORD_SHOEN_WEBHOOK','').strip()      # optional private 🧪 test-lab channel: 🥃 Grads + Shoen (shoen.py)
BOT_HOOK=os.environ.get('DISCORD_BOT_WEBHOOK','').strip()            # optional private 🤖 bot dry run channel (botsim.py)   # role pinged in that channel (none if unset)
# 🔔 Owner pings (2026-12-07): every new post in the owner's private 🧪 TEST LAB channels (the radar's own channel and the 🤖
# bot dry run) @mentions the owner, so the server can sit on "Only @mentions". Edits never ping; members' channels
# (🎓 graduates etc.) never do. OWNER_PINGS=off turns it off; OWNER_DISCORD_ID overrides the id.
OWNER_ID='' if os.environ.get('OWNER_PINGS','').strip().lower()=='off' else (os.environ.get('OWNER_DISCORD_ID','').strip() or '1575909164377575586')

def owner_ping(hook, p, owner=None, private=None):
    """p with '<@owner>' at the start of its text when hook is one of the owner's private channels; else p unchanged."""
    owner=OWNER_ID if owner is None else owner
    private={h for h in (HOOK,BOT_HOOK) if h} if private is None else private
    if not owner or not hook or hook not in private or hook==GRAD_HOOK: return p
    p=dict(p); tag='<@%s>'%owner; text=p.get('content') or ''
    if tag not in text: p['content']=(tag+' '+text).rstrip()[:2000]
    am=dict(p.get('allowed_mentions') or {}); users=list(am.get('users') or [])
    if owner not in users: users.append(owner)
    am['parse']=[x for x in am.get('parse') or [] if x!='users']; am['users']=users; p['allowed_mentions']=am
    return p
ALERT_AT=int(os.environ.get('ALERT_SCORE','70') or 70)
TOP_AT=int(os.environ.get('TOP_SCORE','85') or 85)          # 🔴 TOP SIGNAL: this score or more AND every safety check passed
MIN_LIQ=float(os.environ.get('MIN_LIQUIDITY','40000') or 40000)
MIN_CURVE_MC=float(os.environ.get('MIN_CURVE_MCAP','60000') or 60000)   # Pump.fun curve coins show $0 liquidity
# Speed (2026-12-05): scan every POLL seconds (was 60), paced to GeckoTerminal's free limit (30 calls/min) by paced().
POLL=int(os.environ.get('POLL_SECONDS','20') or 20); MAX_MINUTES=int(os.environ.get('MAX_MINUTES','345') or 345)
PUBLISH_CMD=os.environ.get('PUBLISH_CMD','')                     # hand radar-data to Rug Intel / Smart Money mid-watch (they start hourly)
PUBLISH_MINUTES=int(os.environ.get('PUBLISH_MINUTES','50') or 50)

def publish_due(last, now_ts, every=None):
    """True when it's time to hand the saved state to radar-data again."""
    return bool(PUBLISH_CMD) and now_ts-last>=60*(every or PUBLISH_MINUTES)

def publish():
    import subprocess
    try: subprocess.run(PUBLISH_CMD,shell=True,timeout=120)
    except Exception as e: print('publish error',type(e).__name__)
STAKE=10.0
# Sell rules (owner, 2026-11-29). Each trade stores the rules it was opened with, so changing these later never rewrites old trades.
TAKE_PROFIT=float(os.environ.get('TAKE_PROFIT','0.5') or 0.5)   # sell at +50%
STOP_LOSS=float(os.environ.get('STOP_LOSS','0.3') or 0.3)       # sell at -30%
MAX_HOURS=float(os.environ.get('MAX_HOURS','24') or 24)         # sell after 24 hours
# Paper-trade versions (owner, 2026-11-30). v2: the buy price is the price right after the 🟢 BUY post succeeds and the sell
# price is the price right after the 🔴 SELL post; the 24 h clock starts at the BUY post. v1 (2026-11-29 to 2026-11-30) bought at
# the scan price and sold at the price that hit the rule. Each trade stores its version, so the two are never mixed.
VERSION='v2'
VERSION_TEXT='bought right after the 🟢 BUY post, sold right after the 🔴 SELL post'
V1_TEXT='bought at the scan price, before the post'
TP=2.0; SL=0.5; MAX_DAYS=7                                      # earlier rules, kept only for trades opened before 2026-11-29
COST=float(os.environ.get('TRADE_COST','0.015') or 0.015)       # per side: DEX/Pump.fun fee + typical slippage on a small buy (busy pools)
# Thin markets cost more per side even on $10: the price moves while the order lands and bots front-run small buys.
# Trades opened from 2026-12-02 store their own rate ('cost'); older trades keep the flat COST they were opened with.
COST_THIN=float(os.environ.get('TRADE_COST_THIN','0.03') or 0.03)        # liquidity under $25K, or still on the Pump.fun curve
COST_MID=float(os.environ.get('TRADE_COST_MID','0.02') or 0.02)          # liquidity $25K–$100K
def cost_for(p):
    """Per-side trading cost for a coin, from its pool liquidity."""
    liq=p.get('liq') or 0
    if liq<25000: return COST_THIN
    if liq<100000: return COST_MID
    return COST
def rate(t): return t.get('cost',COST)
ALLOW_CURVE=os.environ.get('ALLOW_CURVE','off').lower()=='on'   # strict mode (owner's choice): no LP lock -> no alert
PRACTICE_AT=int(os.environ.get('PRACTICE_SCORE','55') or 55)    # near misses (score 55-69, safe) are practice-traded, never posted
QUIET_UTC=tuple(int(h) for h in (os.environ.get('QUIET_HOURS_UTC','5,6,7,8,9,10,11,12') or '').split(',') if h.strip().isdigit())  # 11 PM-7 AM Central: track prices, no alerts
GT_TOKEN=GT+'tokens/%s/info'
UA={'User-Agent':'MemeRadar/1.0','Accept':'application/json'}

# --- data --------------------------------------------------------------------------------------------------------------------
# House style (Dec 2026): every Odds & Ends scanner posts under its own name and cast avatar.
WHO={'username':'Odds & Ends · Meme Radar','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/frog.png'}

def get(url, opener=urllib.request.urlopen, tries=3, sleep=time.sleep):
    for a in range(tries):
        try:
            with opener(urllib.request.Request(url,headers=UA),timeout=25) as r: return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code==429:
                host=url.split('/')[2] if url.count('/')>=2 else url
                RATE_LIMITED[host]=RATE_LIMITED.get(host,0)+1
                if host=='api.geckoterminal.com': getattr(GT_PACE,'penalize',lambda:None)()   # slow every later GeckoTerminal call, not just this one
                if a<tries-1:
                    w=retry_after(e,6*(a+1)); RETRY_WAITED[0]+=w; sleep(w); continue
            raise

def retry_after(e, default):
    """Seconds the server asked us to wait (Retry-After), 1-60, else `default`."""
    try: return min(60.0,max(1.0,float((e.headers or {}).get('Retry-After'))))
    except (TypeError,ValueError,AttributeError): return float(default)

RATE_LIMITED={}                                                 # 429 answers per host this run (printed at the end of the run)
GT_PER_MIN=int(os.environ.get('GT_PER_MIN','28') or 28)          # GeckoTerminal's free API allows 30 calls a minute; keep 2 spare
RC_WORKERS=int(os.environ.get('RC_WORKERS','3') or 3)            # RugCheck safety lookups run side by side (was one by one, 1.5 s apart)

RETRY_WAITED=[0.0]                                               # seconds slept after 429s this run (printed at the end)
GT_MIN_PER_MIN=int(os.environ.get('GT_MIN_PER_MIN','8') or 8)    # adaptive pacing never drops below this

class Pacer:
    """Waits just long enough that no more than `per_min` calls start in any 60 seconds. Thread-safe.
    Adaptive (2026-12-06): GeckoTerminal answered ~2,150 calls a run with 429 (rate-limited) while we stayed under 28 a
    minute, so its real limit for GitHub's shared runners is lower. Each 429 cuts the pace by 30% (not below `floor`);
    every 40 answers in a row without one raise it by 1 again, up to the starting pace."""
    def __init__(self, per_min, clock=time.monotonic, sleep=time.sleep, floor=None):
        self.per_min=per_min; self.clock=clock; self.sleep=sleep; self.calls=collections.deque(); self.lock=threading.Lock(); self.waited=0.0
        self.top=per_min; self.floor=min(per_min,GT_MIN_PER_MIN if floor is None else floor); self.low=per_min; self.streak=0
    def penalize(self):
        with self.lock:
            self.per_min=max(self.floor,int(self.per_min*0.7)); self.low=min(self.low,self.per_min); self.streak=0
    def ok(self):
        with self.lock:
            self.streak+=1
            if self.streak>=40 and self.per_min<self.top: self.per_min+=1; self.streak=0
    def wait(self):
        with self.lock:
            while True:
                now=self.clock()
                while self.calls and now-self.calls[0]>=60: self.calls.popleft()
                if len(self.calls)<self.per_min: self.calls.append(now); return
                gap=60-(now-self.calls[0])+0.05; self.waited+=gap; self.sleep(gap)

GT_PACE=Pacer(GT_PER_MIN)
def paced(url):
    """get() for the live loop: GeckoTerminal calls are spread out so the faster scan stays under the free limit."""
    if not url.startswith('https://api.geckoterminal.com/'): return get(url)
    GT_PACE.wait(); r=get(url)
    getattr(GT_PACE,'ok',lambda:None)()
    return r
paced.live=True

def fetch_all(fetch, urls, workers=None):
    """{url: response or the exception it raised}, fetched side by side."""
    workers=RC_WORKERS if workers is None else workers
    def one(u):
        try: return fetch(u)
        except Exception as e: return e
    if len(urls)<=1 or workers<=1: return {u:one(u) for u in urls}
    with ThreadPoolExecutor(min(workers,len(urls))) as ex: return dict(zip(urls,ex.map(one,urls)))

def num(x):
    try: return float(x)
    except (TypeError,ValueError): return 0.0

def pools(payload):
    """Pools from a GeckoTerminal list response, with the base token's mint, symbol and name."""
    toks={t['id']:t.get('attributes',{}) for t in payload.get('included',[]) if t.get('type')=='token'}
    out=[]
    for p in payload.get('data',[]):
        a=p.get('attributes',{}); base=((p.get('relationships') or {}).get('base_token') or {}).get('data') or {}
        mint=(base.get('id') or '').split('_',1)[-1]; tk=toks.get(base.get('id'),{})
        txs=a.get('transactions') or {}; tx=txs.get('h1') or {}; vol=a.get('volume_usd') or {}; t15=txs.get('m15') or {}
        dex=(((p.get('relationships') or {}).get('dex') or {}).get('data') or {}).get('id') or ''
        try: born=dt.datetime.fromisoformat((a.get('pool_created_at') or '').replace('Z','+00:00'))
        except ValueError: born=None
        out.append({'pool':a.get('address'),'mint':mint,'symbol':tk.get('symbol') or (a.get('name') or '?').split(' /')[0],
                    'name':tk.get('name') or a.get('name') or '','price':num(a.get('base_token_price_usd')),'liq':num(a.get('reserve_in_usd')),
                    'mcap':num(a.get('market_cap_usd')) or num(a.get('fdv_usd')),'vol_h1':num(vol.get('h1')),'buys':int(num(tx.get('buys'))),
                    'sells':int(num(tx.get('sells'))),'buyers':int(num(tx.get('buyers'))),'born':born,
                    'chg_h1':num((a.get('price_change_percentage') or {}).get('h1')),'dex':dex,
                    'bridge_cap':UB.number(a.get('market_cap_usd')), 'bridge_fdv':UB.number(a.get('fdv_usd')),
                    'bridge_reserve':UB.number(a.get('reserve_in_usd')), 'bridge_vol5':UB.number(vol.get('m5')),
                    'chg_m5':num((a.get('price_change_percentage') or {}).get('m5')),
                    'buys15':int(num(t15.get('buys'))),'sells15':int(num(t15.get('sells'))),'buyers15':int(num(t15.get('buyers'))),'vol15':num(vol.get('m15'))})
    return [p for p in out if p['mint'] and p['mint']!='So11111111111111111111111111111111111111112']

def on_curve(p): return p['liq']<1 and p['mcap']>0

def big_enough(p): return p['liq']>=MIN_LIQ or (on_curve(p) and p['mcap']>=MIN_CURVE_MC)

def norm_name(p): return re.sub(r'[^a-z0-9]','',(p['symbol'] or '').lower())

def holder_count(info):
    """Holder count from a GeckoTerminal token-info response (0 when not reported)."""
    try: return int(num((((info or {}).get('data') or {}).get('attributes') or {}).get('holders',{}).get('count')))
    except AttributeError: return 0

# --- safety -------------------------------------------------------------------------------------------------------------------
def safety(report, curve=False):
    """(passed, checks, holders) from RugCheck's summary: risks list plus LP lock share."""
    risks=report.get('risks') or []; names=[(r.get('name') or '').lower() for r in risks]
    def has(word): return any(word in n for n in names)
    checks=[]; ok=True
    mint_ok=not has('mint authority'); freeze_ok=not has('freeze authority')
    checks+=[('Mint revoked' if mint_ok else 'Mint NOT revoked',mint_ok),('Freeze revoked' if freeze_ok else 'Freeze NOT revoked',freeze_ok)]
    ok=mint_ok and freeze_ok
    if curve:
        checks.append(('On Pump.fun curve (no LP lock)',ALLOW_CURVE)); ok=ok and ALLOW_CURVE
    else:
        locked=num(report.get('lpLockedPct')); lp_ok=locked>=90
        checks.append(('LP %s'%('locked/burned' if lp_ok else '%d%% locked'%locked),lp_ok)); ok=ok and lp_ok
    conc=has('top 10 holders') or (has('single holder') and not curve)
    checks.append(('Top holders %s'%('concentrated' if conc else 'spread out'),not conc)); ok=ok and not conc
    danger=[r.get('name') for r in risks if (r.get('level') or '').lower()=='danger' and not (curve and 'single holder' in (r.get('name') or '').lower())]
    if danger: ok=False; checks.append(('Danger: '+', '.join(danger[:2]),False))
    return ok, checks, int(num(report.get('totalHolders')))

# --- scoring ------------------------------------------------------------------------------------------------------------------
def scale(x, lo, hi, pts):
    if x<=lo: return 0.0
    return pts*min(1.0,(x-lo)/(hi-lo))

def name_leader(p, others):
    """Of the coins with the same name, only the one with the most volume counts (owner 2026-12-28)."""
    n=norm_name(p); return not n or not any(q['mint']!=p['mint'] and norm_name(q)==n and q['vol_h1']>p['vol_h1'] for q in others)

def score(p, now, trending, cluster, holder_growth):
    """0-100. holder_growth=None means no holder data yet: the other parts are scaled up to 100 instead of losing 15 points."""
    parts={}
    parts['buyers']=scale(p['buyers'],50,1200,25)
    parts['holders']=scale(holder_growth or 0,10,300,15)
    base=p['liq'] if p['liq']>=1 else p['mcap']
    parts['volume']=scale(p['vol_h1']/base if base else 0,0.5,5,15)
    tot=p['buys']+p['sells']; parts['pressure']=scale(p['buys']/tot if tot else 0,0.5,0.7,15)
    age=(now-p['born']).total_seconds()/3600 if p['born'] else 99
    parts['fresh']=10 if age<=6 else max(0.0,10*(24-age)/18)
    parts['trending']=10 if p['pool'] in trending else 0
    parts['viral']=0                                                    # no points for copycats (owner 2026-12-28); name_leader() keeps the busiest one
    total=sum(parts.values())
    if holder_growth is None: total=(total-parts['holders'])*100/85
    return min(100,round(total)), {k:round(v) for k,v in parts.items()}, age

# --- 🎓 graduates: coins that just left Pump.fun -----------------------------------------------------------------------------
# A Pump.fun coin "graduates" when its bonding curve fills: it moves to a PumpSwap pool and the pool's liquidity is burned.
# Since July 2026 Pump.fun's BOOST mode auto-buys for the first 5 minutes after graduation, so nothing from that window is read as
# demand: a graduate is judged from BOOST_WAIT minutes on, until GRAD_WINDOW minutes after it graduated, then dropped.
GRAD_ON=os.environ.get('GRADUATES','on').lower()!='off'
GRAD_AT=int(os.environ.get('GRAD_SCORE','60') or 60)              # alert at this score or more (0-100)
GRAD_MIN_LIQ=float(os.environ.get('GRAD_MIN_LIQUIDITY','10000') or 10000)
GRAD_MAX_CAP_LIQ=20        # owner 2026-12-24: a fresh graduate is normally worth 3-6x its liquidity; above 20x the market cap isn't real ($P27: $245M on $99.5K)
BOOST_WAIT=6; GRAD_WINDOW=45; GRAD_HOLD=30; GRAD_LOOKUPS=2                       # minutes, minutes, deep lookups per minute
# A safe coin that only misses the owner's rules is looked at again: his sheet allows 10 minutes to 4 hours after graduation and a cap from $80K, which few
# coins have at the first look (2026-12-28: 0 of 11 passed in 3 days, each judged once). The rules stay the same. Off switch: GRAD_WATCH=0.
GRAD_WATCH=int(os.environ.get('GRAD_WATCH','240') or 0); GRAD_AGAIN=10; GRAD_WATCHED=12      # minutes, minutes between looks, coins per scan
GRAD_DEX='pumpswap'
RC_FULL='https://api.rugcheck.xyz/v1/tokens/%s/report'            # the summary endpoint returns 400 for brand-new coins

def is_graduate_pool(p): return p.get('dex')==GRAD_DEX and (p.get('mint') or '').endswith('pump')

def grad_price(ohlcv, born):
    """Price at graduation: the open of the pool's first minute (GeckoTerminal ohlcv_list, newest first)."""
    try: rows=ohlcv['data']['attributes']['ohlcv_list']
    except (KeyError,TypeError): return 0.0
    if not rows: return 0.0
    first=min(rows,key=lambda r:r[0])
    return num(first[1]) if born and first[0]<=born.timestamp()+120 else 0.0      # we have the first minute, not a later one

def grad_safety(info, report, pool):
    """(passed, checks, holders, dev_pct). info = GeckoTerminal token info attributes, report = RugCheck full report."""
    checks=[('LP burned by PumpSwap',True)]; ok=True
    lp=info.get('launchpad_details') or {}
    done=bool(lp.get('completed')); checks.append(('Graduated from Pump.fun' if done else 'Not a Pump.fun graduate',done)); ok=ok and done
    mint_ok=info.get('mint_authority')=='no' and not report.get('mintAuthority'); freeze_ok=info.get('freeze_authority')=='no' and not report.get('freezeAuthority')
    checks+=[('Mint revoked' if mint_ok else 'Mint NOT revoked',mint_ok),('Freeze revoked' if freeze_ok else 'Freeze NOT revoked',freeze_ok)]; ok=ok and mint_ok and freeze_ok
    dev=num(info.get('developer_holding_percentage'))
    dev_ok=dev<5; checks.append(('Creator holds %s'%('%.1f%%'%dev if dev else 'nothing'),dev_ok)); ok=ok and dev_ok
    holders=[h for h in (report.get('topHolders') or []) if h.get('owner')!=pool and h.get('address')!=pool]
    top10=sum(num(h.get('pct')) for h in holders[:10]); conc_ok=top10<=30
    checks.append(('Top 10 hold %.0f%%'%top10,conc_ok)); ok=ok and conc_ok
    insiders=sum(num(h.get('pct')) for h in holders if h.get('insider'))
    ins_ok=not report.get('graphInsidersDetected') and insiders<5
    checks.append(('No insider wallets' if ins_ok else 'Insider wallets found',ins_ok)); ok=ok and ins_ok
    # PumpSwap burns a graduate's LP tokens at migration (Pump.fun docs), but RugCheck still reports "LP Unlocked" for these pools,
    # so that one warning is ignored for graduates. Every other danger still fails the coin.
    danger=[r.get('name') for r in (report.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp unlocked' not in (r.get('name') or '').lower()]
    if report.get('rugged'): danger.insert(0,'flagged as rugged')
    if danger: ok=False; checks.append(('Danger: '+', '.join(danger[:2]),False))
    return ok, checks, int(num(report.get('totalHolders'))), dev

# --- 🎓 rug filters on test (log only) ----------------------------------------------------------------------------------------
# 14 of the first 75 posted graduates were drained to the pool's floor within minutes although every check above passed. Their
# RugCheck reports later showed 70-120 linked wallets in groups of 4-12 holding near-equal amounts (one creator spreading the
# supply over fresh wallets). These filters are only recorded on each graduate trade (t['safety']['would_block']) and summed
# in summary.json's graduate_filters, so we can see which would have blocked rugs and which would have blocked winners before
# any of them is switched on. They never stop an alert.
FILTER_NETWORK=8; FILTER_INSIDERS=20; FILTER_CLONES=6; FILTER_CREATOR_COINS=3; FILTER_SELL_MIN=2; FILTER_SELL_SHARE=0.10
FILTERS={'wallet_groups':'Linked wallet group of %d+ or %d+ linked wallets'%(FILTER_NETWORK,FILTER_INSIDERS),
         'clone_balances':'%d+ top wallets holding near-identical amounts'%FILTER_CLONES,
         'serial_creator':'Creator launched %d+ other coins'%FILTER_CREATOR_COINS,
         'heavy_selling':'Sells in the last %d min ≥ %d%% of liquidity'%(FILTER_SELL_MIN,FILTER_SELL_SHARE*100),
         'flagged_wallet':'A top holder is on the 🛡️ Rug Intel flagged list'}
RUG=-0.9                                                                # a trade that lost 90%+ counts as a rug

def clone_group(pcts, tol=0.03, floor=0.1):
    """Size of the biggest set of wallets whose balances sit within tol (3%) of each other (wallets under floor% are ignored)."""
    xs=sorted(x for x in pcts if x>=floor); best=0; j=0
    for i in range(len(xs)):
        while xs[i]>xs[j]*(1+tol): j+=1
        best=max(best,i-j+1)
    return best

def grad_facts(report, pool, dev=None):
    """The numbers behind the graduate safety check, saved on every graduate trade."""
    hs=[h for h in (report.get('topHolders') or []) if h.get('owner')!=pool and h.get('address')!=pool]
    nets=[int(num(n.get('size'))) for n in (report.get('insiderNetworks') or []) if isinstance(n,dict)]
    ct=report.get('creatorTokens')
    if isinstance(ct,dict): ct=ct.get('tokens') or ct.get('items')
    return {'wallets':top_wallets(report,pool),'insiders':int(num(report.get('graphInsidersDetected'))),'networks':sorted(nets,reverse=True)[:10],
            'biggest_network':max(nets,default=0),'network_wallets':sum(nets),
            'top10':round(sum(num(h.get('pct')) for h in hs[:10]),2),'insider_pct':round(sum(num(h.get('pct')) for h in hs if h.get('insider')),2),
            'clone_group':clone_group([num(h.get('pct')) for h in hs]),'creator_pct':dev,
            'creator_tokens':len(ct) if isinstance(ct,list) else None,'holders':int(num(report.get('totalHolders'))),
            'creator':str(report.get('creator') or '') or None,'creator_coins':creator_coins(ct)}

def creator_coins(ct, limit=30):
    """The creator's other coins from RugCheck's creatorTokens: [[mint, market cap or None], ...] (🏅 creators.py)."""
    out=[]
    for t in ct if isinstance(ct,list) else []:
        m=t.get('mint') if isinstance(t,dict) else (t if isinstance(t,str) else None)
        if not m: continue
        mc=num(t.get('marketCap') if isinstance(t,dict) else None)
        out.append([m,round(mc,2) if mc else None])
        if len(out)>=limit: break
    return out

def recent_sells(payload, now, liq, minutes=FILTER_SELL_MIN):
    """Share of the pool's liquidity sold in the last few minutes (GeckoTerminal pool trades). None if unreadable."""
    try: rows=payload['data']
    except (KeyError,TypeError): return None
    since=now-dt.timedelta(minutes=minutes); sold=0.0
    for r in rows or []:
        a=r.get('attributes') or {}
        try: at=dt.datetime.fromisoformat(str(a.get('block_timestamp')).replace('Z','+00:00'))
        except ValueError: continue
        if (a.get('kind') or '').lower()=='sell' and at>=since: sold+=num(a.get('volume_in_usd'))
    return round(sold/liq,4) if liq else None

# 🛡️ Rug Intel (wallets.py) publishes the wallets it has flagged; the workflow copies them here before the run (log only).
FLAGGED_PATH=Path(os.environ.get('FLAGGED_PATH','.state/flagged_wallets.json'))
def load_flagged(path=FLAGGED_PATH):
    try: return set(json.loads(Path(path).read_text()).get('flagged') or [])
    except (OSError,ValueError,AttributeError): return set()
FLAGGED=load_flagged()

# 🧠 Smart Money (smart.py) publishes wallets that keep holding graduates early before they run; the workflow copies them
# here before the run. Log only: each graduate trade records how many smart wallets were top holders (safety['smart_holders'])
# and summary.json's smart_signal compares trades with and without them. It never changes an alert.
SMART_PATH=Path(os.environ.get('SMART_PATH','.state/smart_wallets.json'))
def load_smart(path=SMART_PATH):
    try: return set(json.loads(Path(path).read_text()).get('smart') or [])
    except (OSError,ValueError,AttributeError): return set()
SMART=load_smart()
# 🏅 Proven creators (creators.py) publishes creators whose coins keep doing well (creators.json on smart-data); the workflow
# copies it here. A graduate from a proven creator that passes the safety check gets a silent practice trade (strategy
# 'creator', never posted) so the idea is tested before it changes any alert.
CREATORS_PATH=Path(os.environ.get('CREATORS_PATH','.state/creators.json'))
def load_creators(path=CREATORS_PATH):
    try: return set(json.loads(Path(path).read_text()).get('proven') or [])
    except (OSError,ValueError,AttributeError): return set()
PROVEN=load_creators()

def proven_practice(s, p, cache, now, fetch, clock, sc, proven=None):
    """Practice trade (strategy 'creator') for a safe graduate whose creator is proven. Once per coin. Returns the trade or None."""
    proven=PROVEN if proven is None else proven
    cr=(cache.get('facts') or {}).get('creator')
    if not cr or cr not in proven or not cache.get('ok'): return None
    if any(t['mint']==p['mint'] and strategy_of(t)=='creator' for t in s['trades']): return None
    t=open_practice(s,p,now,fetch,clock,score_=sc,strategy='creator'); t['creator']=cr
    return t

# 🎯 Score 60-69 test (owner OK 2026-12-28). Finished graduate trades: 60-69 made +11% each (60 trades), every higher band lost, but a few big winners made most
# of it. So: a silent paper trade for each safe graduate whose FIRST score of 60+ is 60-69, day and night, before Barkeep's check and the owner's rules,
# because the old trades were bought that way too. Never posted. Judged on new trades only. Off switch: BAND_TEST=off.
BAND_TEST=os.environ.get('BAND_TEST','on').lower()!='off'
BAND=(60,70); BAND_NEEDS=100
def band_practice(s, p, v, now, fetch, clock, sc):
    if not BAND_TEST or 'first_score' in v: return None
    v['first_score']=sc
    if not BAND[0]<=sc<BAND[1] or any(t['mint']==p['mint'] and strategy_of(t)=='band' for t in s['trades']): return None
    return open_practice(s,p,now,fetch,clock,score_=sc,strategy='band')

def band_report(s):
    """The verdict needs BAND_NEEDS finished trades, a profit in the older AND the newer half, and still a profit without the 3 best."""
    ts=sorted((t for t in s['trades'] if strategy_of(t)=='band'),key=lambda t:t['opened']); x=[t['pnl']/STAKE for t in ts if t['status']=='closed']; h=len(x)//2
    out={'needs':BAND_NEEDS,'finished':len(x),'open':len(ts)-len(x),'since':ts[0]['opened'] if ts else None,'wins':sum(1 for v in x if v>0),'lost_80':sum(1 for v in x if v<=RUG),
         'pnl':round(sum(x)*STAKE,2),'avg_return':_avg(x),'older_half':_avg(x[:h]),'newer_half':_avg(x[h:]),'without_best_3':_avg(sorted(x)[:-3])}
    good=[out[k] is not None and out[k]>0 for k in ('avg_return','older_half','newer_half','without_best_3')]
    out['verdict']='early' if len(x)<BAND_NEEDS else 'passes' if all(good) else 'fails'; return out

def smart_holders(facts, smart=None):
    smart=SMART if smart is None else smart
    return sum(1 for w in facts.get('wallets') or [] if w[0] in smart)

def smart_report(s):
    """Finished graduate trades (posted and practice) with 1+ smart holders vs none: count, take profits, rugs, average return."""
    ts=[t for t in s['trades'] if strategy_of(t)=='graduate' and t['status']=='closed' and t.get('safety') and 'smart_holders' in t['safety']]
    ret=lambda t: t['pnl']/STAKE
    def grp(g): return {'trades':len(g),'take_profits':sum(1 for t in g if t.get('reason')=='take_profit'),'rugs':sum(1 for t in g if ret(t)<=RUG),
                        'avg_return':_avg(ret(t) for t in g)}
    return {'with_smart':grp([t for t in ts if t['safety']['smart_holders']]),'without':grp([t for t in ts if not t['safety']['smart_holders']])}

WALLET_OBS_HOURS=48
WALLETS_KEPT=20                                                         # top real wallets saved per graduate check
def top_wallets(report, pool):
    """[[owner, pct, insider], ...] for the biggest real wallets: the pool and RugCheck-labelled accounts (exchanges, programs,
    lockers) are left out. Saved at check time, so 🛡️ Rug Intel sees who held a coin before it collapsed, not after."""
    known=set((report.get('knownAccounts') or {}).keys()) if isinstance(report.get('knownAccounts'),dict) else set()
    out=[]
    for h in report.get('topHolders') or []:
        o=h.get('owner') or h.get('address')
        if not o or o==pool or h.get('address')==pool or o in known or h.get('address') in known: continue
        out.append([o,round(num(h.get('pct')),3),bool(h.get('insider'))])
        if len(out)>=WALLETS_KEPT: break
    return out

def would_block(facts, sell_share=None):
    """Which test filters would have stopped this graduate (log only)."""
    out=[]
    if facts['biggest_network']>=FILTER_NETWORK or max(facts['insiders'],facts['network_wallets'])>=FILTER_INSIDERS: out.append('wallet_groups')
    if facts['clone_group']>=FILTER_CLONES: out.append('clone_balances')
    if (facts.get('creator_tokens') or 0)>=FILTER_CREATOR_COINS: out.append('serial_creator')
    if sell_share is not None and sell_share>=FILTER_SELL_SHARE: out.append('heavy_selling')
    if FLAGGED and any(w[0] in FLAGGED for w in facts.get('wallets') or []): out.append('flagged_wallet')
    return out

def filter_report(s):
    """For each test filter: how many finished graduate trades (posted and practice) it would have blocked, how many of those
    were rugs and how many hit take profit, and the average return of blocked vs kept trades."""
    ts=[t for t in s['trades'] if strategy_of(t)=='graduate' and t['status']=='closed' and t.get('safety')]
    ret=lambda t: t['pnl']/STAKE; rug=lambda t: ret(t)<=RUG
    out={'trades':len(ts),'rugs':sum(1 for t in ts if rug(t)),'filters':{}}
    for name in list(FILTERS)+['any']:
        hit=[t for t in ts if (t['safety'].get('would_block') if name=='any' else name in t['safety'].get('would_block',[]))]
        kept=[t for t in ts if t not in hit]
        out['filters'][name]={'text':FILTERS.get(name,'Any test filter'),'blocked':len(hit),'rugs_blocked':sum(1 for t in hit if rug(t)),
                              'winners_blocked':sum(1 for t in hit if t.get('reason')=='take_profit'),
                              'avg_return_blocked':_avg(ret(t) for t in hit),'avg_return_kept':_avg(ret(t) for t in kept)}
    return out

def observe_wallets(s, mint, p, cache, now):
    """Latest top-wallet snapshot of every graduate given a deep check (bought or not), for 🛡️ Rug Intel. Kept WALLET_OBS_HOURS."""
    f=cache['facts']
    s.setdefault('wallet_obs',{})[mint]={'symbol':p['symbol'],'pool':p['pool'],'at':now.isoformat(),'price':p['price'],'liq':p['liq'],
                                         'ok':cache['ok'],'wallets':f['wallets'],'creator':f.get('creator'),'creator_coins':f.get('creator_coins') or []}

WF_EVERY=10            # minutes between price samples of checked graduates (🧠 Smart Money / 🏅 creators read them)
WF_HOURS=25            # how long each coin is sampled
WF_RECHECK=(50,120)    # minutes after the first check when the second wallet snapshot is taken
WF_RECHECKS=3          # RugCheck re-lookups per pass, so the radar's own checks keep their budget

def follow_wallet_coins(s, now, fetch, log=print):
    """Silent data for the wallet scanners (2026-12-07). For every graduate in wallet_obs:
      * price every WF_EVERY minutes for WF_HOURS (wallet_follow[mint]['px'] = [[iso, price], ...]) so a spike shorter than an
        hour still counts as a runner (their own scans read prices only once an hour);
      * a second top-wallet snapshot WF_RECHECK minutes after the first check ('wallets_1h'), so wallets that sold right away
        (flippers) can be told apart from wallets that kept holding.
    Kept apart from wallet_obs because observe_wallets replaces that entry on every re-check. Never raises; posts nothing."""
    last=s.get('wf_at')
    if last and (now-dt.datetime.fromisoformat(last)).total_seconds()<WF_EVERY*60: return
    s['wf_at']=now.isoformat(); wf=s.setdefault('wallet_follow',{})
    for m,o in (s.get('wallet_obs') or {}).items():
        if m not in wf and o.get('pool') and o.get('price'): wf[m]={'at':o['at'],'pool':o['pool'],'px':[]}
    age=lambda v:(now-dt.datetime.fromisoformat(v['at'])).total_seconds()/60
    live=[(m,v) for m,v in wf.items() if age(v)<=WF_HOURS*60]
    for i in range(0,len(live),30):
        chunk=live[i:i+30]
        try: px={q['pool']:q['price'] for q in pools(fetch(GT+'pools/multi/'+','.join(v['pool'] for _,v in chunk)+'?include=base_token'))}
        except Exception as e: log('wallet follow price error',type(e).__name__); continue
        for m,v in chunk:
            if px.get(v['pool']): v['px'].append([now.isoformat(),px[v['pool']]])
    due=[(m,v) for m,v in wf.items() if 'wallets_1h' not in v and WF_RECHECK[0]<=age(v)<=WF_RECHECK[1]]
    for m,v in sorted(due,key=lambda x:x[1]['at'])[:WF_RECHECKS]:
        try: v['wallets_1h']=top_wallets(fetch(RC_FULL%m),v['pool']); v['at_1h']=now.isoformat()
        except Exception as e: log('wallet recheck',m[:6],getattr(e,'code',type(e).__name__))
        finally: sleep_between(1.5)

def peak_since(radar, mint, since, hours):
    """Highest 10-minute sample of a coin from `since` to `since`+hours (None if there are none)."""
    t0=dt.datetime.fromisoformat(since); t1=(t0+dt.timedelta(hours=hours)).isoformat()
    xs=[p for t,p in ((radar.get('wallet_follow') or {}).get(mint) or {}).get('px') or [] if since<=t<=t1 and p]
    return max(xs) if xs else None

def grad_deep(info, report, pool, now):
    """The cached result of a graduate's deep lookup: safety verdict, the numbers behind it, socials."""
    ok,checks,holders,dev=grad_safety(info,report,pool); pts,names=socials_of(info)
    return {'at':now.isoformat(),'ok':ok,'checks':checks,'holders':holders,'socials':pts,'names':names,'facts':grad_facts(report,pool,dev)}

def grad_score(p, gp, holders, speed_min, socials):
    """0-100 after the BOOST window. gp = graduation price (0 = unknown), speed_min = minutes from launch to graduation (None = unknown)."""
    parts={}
    held=p['price']/gp if gp else None
    parts['held']=0 if held is None or held<1 else 15+scale(held,1,1.5,10)
    parts['buyers']=scale(p['buyers15'],20,300,20)
    tot=p['buys15']+p['sells15']; parts['pressure']=scale(p['buys15']/tot if tot else 0,0.5,0.7,15)
    parts['volume']=scale(p['vol15']/p['liq'] if p['liq'] else 0,0.2,2,10)
    parts['holders']=scale(holders,100,800,10)
    parts['speed']=0 if speed_min is None else (10 if speed_min<=30 else max(0.0,10*(360-speed_min)/330))
    parts['socials']=min(10,socials)
    total=sum(parts.values()); room=100
    if held is None: room-=25
    if speed_min is None: room-=10
    return min(100,round(total*100/room)), {k:round(v) for k,v in parts.items()}, held

def socials_of(info):
    pts=(4 if info.get('twitter_handle') else 0)+(3 if info.get('telegram_handle') else 0)+(3 if info.get('websites') else 0)
    names=[n for n,k in (('X','twitter_handle'),('Telegram','telegram_handle'),('website','websites')) if info.get(k)]
    return pts, names

# Hard rules for a 🎓 call (owner OK 2026-12-25), read from ONE DexScreener answer right before the call: the coin must have an X account on
# DexScreener, and at most GRAD_MAX_TRADES buys + sells in the last hour. Tested on that source: X already listed before the call = 5% lost 90%+
# (18 calls), none listed = 40% (25 calls). GeckoTerminal's twitter_handle is NOT the same thing (it often names an X that DexScreener doesn't
# list), so it doesn't count. A coin that fails is still paper-traded in silence, so the rules can be checked. Off switch: GRAD_RULES=off.
GRAD_RULES=os.environ.get('GRAD_RULES','on').lower()!='off'
# The owner's change of 2026-12-28: no trades cap (0 = off; it was 5,000 and almost never passed together with $25K+ volume in 5 minutes), 50 buys instead of 150.
GRAD_MAX_TRADES=int(os.environ.get('GRAD_MAX_TRADES','0') or 0)
RULES_V=3                                                               # raise it with every change of the rules: results of different rules never mix
# The owner's filter sheet, "Post-Migration" column (2026-12-25, "exactly the way it was pasted"). Free parts only: bundle, sniper, funding and
# wallet-age checks need the chain reader in whisk3y-ultimate-meme (chain-trace.mjs). An unknown number fails. Off switch: GRAD_SHEET=off.
GRAD_SHEET=os.environ.get('GRAD_SHEET','on').lower()!='off'
# Scanner sheet, bucket C (owner, same day): 10 minutes to 4 hours after graduation, cap $80K to $1M, $25K+ volume and 55 %+ buys in 5 minutes, top 10
# at most 18 % (stricter than the first sheet's 20). DexScreener has no buy volume, so the 55 % is of the number of trades. The LP burn is checked before.
SHEET={'dev':0.1,'top10':18,'insiders':5,'liq':15000,'holders':250,'buys_m5':50,'age':(10,240),'cap':(80000,1000000),'vol_m5':25000,'buy_ratio':0.55}
def sheet_fails(facts, liq, buys_m5, sells_m5=None, vol_m5=None, cap=None, age_min=None):
    n=lambda k: facts.get(k) if isinstance(facts.get(k),(int,float)) else None
    over=lambda v,m: v is None or v>m
    under=lambda v,m: v is None or v<m
    out=lambda v,b: v is None or not b[0]<=v<=b[1]
    ratio=buys_m5/(buys_m5+sells_m5) if buys_m5 is not None and sells_m5 is not None and buys_m5+sells_m5>0 else None
    return [k for k,bad in (('sheet_dev',over(n('creator_pct'),SHEET['dev'])),('sheet_top10',over(n('top10'),SHEET['top10'])),('sheet_insiders',over(n('insider_pct'),SHEET['insiders'])),
                            ('sheet_liquidity',under(liq,SHEET['liq'])),('sheet_holders',under(n('holders'),SHEET['holders'])),('sheet_buys',under(buys_m5,SHEET['buys_m5'])),('sheet_age',out(age_min,SHEET['age'])),('sheet_cap',out(cap,SHEET['cap'])),
                            ('sheet_volume',under(vol_m5,SHEET['vol_m5'])),('sheet_buy_ratio',under(ratio,SHEET['buy_ratio']))) if bad]
# Fake crowd (owner 2026-12-28, "Yes"): hundreds of tiny trades make a coin look popular. Same limits as fake-crowd.mjs in whisk3y-ultimate-meme, where the
# measurement is written down (census: 33.5 % of these coins lost 80 %+ by the next look, 10.1 % of the others). DexScreener has no buy volume, so it is
# the average of buys and sells. A missing number blocks nothing here. Off switch: CROWD_GATE=off.
CROWD={'avg':10,'buys':300,'cap_per_holder':15,'holders':1000}
def fake_crowd(buys, sells, vol_h1, cap=None, holders=None):
    if os.environ.get('CROWD_GATE','on').lower()=='off': return False
    ok=lambda v: isinstance(v,(int,float)) and not isinstance(v,bool)
    tiny=ok(buys) and ok(sells) and ok(vol_h1) and buys>=CROWD['buys'] and vol_h1/(buys+sells)<CROWD['avg']
    return bool(tiny or (ok(cap) and cap>0 and ok(holders) and holders>=CROWD['holders'] and cap/holders<CROWD['cap_per_holder']))
def grad_rules(mint, fetch, facts=None, liq=None, cap=None, age_min=None):
    """{'fails': [...], 'x': bool, 'trades_h1': n}, or None when DexScreener gave no answer (the coin waits)."""
    pr=dex_pair(mint,None if fetch is get or getattr(fetch,'live',False) else fetch)
    if not pr: return None
    h=(pr.get('txns') or {}).get('h1') or {}
    if h.get('buys') is None or h.get('sells') is None: return None
    x=any(isinstance(q,dict) and q.get('type')=='twitter' and q.get('url') for q in (pr.get('info') or {}).get('socials') or [])
    n=int(num(h['buys'])+num(h['sells']))
    t5=(pr.get('txns') or {}).get('m5') or {}; v5=(pr.get('volume') or {}).get('m5')
    return {'fails':([] if x else ['no_x'])+(['too_busy'] if 0<GRAD_MAX_TRADES<n else [])+(['fake_crowd'] if fake_crowd(num(h['buys']),num(h['sells']),(pr.get('volume') or {}).get('h1'),cap,(facts or {}).get('holders')) else [])+(sheet_fails(facts,liq,t5.get('buys'),t5.get('sells'),v5,cap,age_min) if GRAD_SHEET and facts is not None else []),'x':x,'trades_h1':n,'v':RULES_V}

def rules_report(s):
    """Do the rules work? Finished graduate trades since they started: coins that passed vs coins they kept from members."""
    ts=[t for t in s['trades'] if strategy_of(t)=='graduate' and t['status']=='closed' and t.get('rules') and t['rules'].get('barkeep')!='skip' and t['rules'].get('v',1)==RULES_V]
    def r(l): return {'finished':len(l),'wins':sum(1 for t in l if t['pnl']>0),'lost_90':sum(1 for t in l if t['pnl']/STAKE<=RUG),'avg_return':_avg(t['pnl']/STAKE for t in l)}
    has=lambda k:[t for t in ts if k in t['rules']['fails']]
    return {'passed':r([t for t in ts if not t['rules']['fails']]),'blocked':r([t for t in ts if t['rules']['fails']]),'no_x':r(has('no_x')),'too_busy':r(has('too_busy')),'max_trades_h1':GRAD_MAX_TRADES or None,'rules_version':RULES_V,'check_after':50}

def why_members(checks, x=True):
    """The members' 💡 Why line: no score, because higher scores did not do better in the paper test (owner 2026-12-25)."""
    ok=sum(1 for _,good in checks if good)
    return ('💡 **Why:** buyers kept coming after it left Pump.fun, %sand it passed %d of %d safety checks. '
            'Most new coins still crash fast, so this is a $10 paper test with a stop loss, never advice.')%('it has a linked X account ' if x else '',ok,len(checks))

def why_line(sc, checks):
    """💡 Why: one plain-English line for beginners on graduate alerts (2026-12-07). Wording only."""
    ok=sum(1 for _,good in checks if good)
    return ('💡 **Why:** buyers kept coming after it left Pump.fun (score %d/100) and it passed %d of %d safety checks. '
            'Most new coins still crash fast, so this is a $10 paper test with a stop loss, never advice.')%(sc,ok,len(checks))

def grad_alert(p, sc, held, age_min, speed_min, checks, holders, names):
    lines=['Left Pump.fun **%dm ago**%s · Liquidity %s · MC %s'%(age_min,' (filled its curve in %s)'%_held(dt.timedelta(minutes=speed_min)) if speed_min is not None else '',usd(p['liq']),usd(p['mcap'])),
           'Last 15m: %d buyers · %d%% buys · volume %s'%(p['buyers15'],round(100*p['buys15']/max(1,p['buys15']+p['sells15'])),usd(p['vol15'])),
           ('Price vs graduation: **%s** — held up after the 5-min auto-buy'%_pct(held-1)) if held else 'Price at graduation: not available',
           ' · '.join(('✅ ' if ok else '⚠️ ')+t for t,ok in checks)]
    if holders: lines.append('👥 %s holders'%f'{holders:,}')
    lines.append('🔗 '+(', '.join(names) if names else 'no socials listed'))
    lines+=['Score **%d**/100'%sc,why_line(sc,checks),
            '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s)'%(p['pool'],p['mint']),'`%s`'%p['mint']]
    return {'title':'🎓 GRADUATE · $%s'%p['symbol'][:20],'description':'\n'.join(lines),'color':3447003,
            'footer':{'text':'Just left Pump.fun · very high risk · paper trade only · not advice'}}

def track_graduates(s, new, now):
    """Remember launches (for curve speed) and freshly graduated pools from the new-pools lists."""
    born=s.setdefault('pumpborn',{}); g=s.setdefault('grads',{})
    for p in new:
        if not p['born'] or not p['mint'].endswith('pump'): continue
        if p['dex']=='pump-fun': born.setdefault(p['mint'],int(p['born'].timestamp()))
        elif is_graduate_pool(p) and p['mint'] not in g and now-p['born']<=dt.timedelta(minutes=GRAD_WINDOW):
            g[p['mint']]={'pool':p['pool'],'born':p['born'].isoformat(),'symbol':p['symbol']}

def grad_budget(s, now):
    """Deep graduate lookups stay at GRAD_LOOKUPS per minute now that scans run every POLL seconds (they were per scan when a
    scan was once a minute). Takes one from the budget and returns True, or False when this minute's are used."""
    cut=(now-dt.timedelta(seconds=60)).isoformat()
    used=s['grad_lookup_times']=[x for x in s.get('grad_lookup_times',[]) if x>cut]
    if len(used)>=GRAD_LOOKUPS: return False
    used.append(now.isoformat()); return True

def fake_cap(p): return not p['liq']>0 or p['mcap']>GRAD_MAX_CAP_LIQ*p['liq']

def check_graduates(s, now, fetch, send, log, dry, quiet, clock=None, bridge=None):
    """Judge tracked graduates once their BOOST window is over. Returns alerts posted."""
    clock=clock or (lambda: now)
    g=s.get('grads') or {}; posts=0
    window=lambda v: dt.timedelta(minutes=GRAD_WATCH if v.get('again') else GRAD_WINDOW+(GRAD_HOLD if v.get('waiting') else 0))   # a coin that waits for Barkeep's check gets more time
    due=[(m,v) for m,v in g.items() if not v.get('done') and m not in s['alerted'] and now.timestamp()>=max(v.get('waiting') or 0,v.get('again') or 0)
         and dt.timedelta(minutes=BOOST_WAIT)<=now-dt.datetime.fromisoformat(v['born'])<=window(v)]
    for m,v in g.items():
        if not v.get('done') and now-dt.datetime.fromisoformat(v['born'])>window(v): v['done']='expired'
    again=[x for x in due if x[1].get('again')]; due=[x for x in due if not x[1].get('again')][:30]      # new coins first
    if not quiet: due+=sorted(again,key=lambda x:x[1]['again'])[:min(GRAD_WATCHED,30-len(due))]             # nothing is posted overnight, so no second looks
    if not due: return 0
    for _,v in due:
        if v.get('again'): v['again']=now.timestamp()+GRAD_AGAIN*60
    inc='?include=base_token,dex'
    try: live={q['mint']:q for q in pools(fetch(GT+'pools/multi/'+','.join(v['pool'] for _,v in due)+inc))}
    except Exception as e: log('graduates error',type(e).__name__); return 0
    if dry: log('GRADS DUE',[(v['symbol'],int((now-dt.datetime.fromisoformat(v['born'])).total_seconds()//60),round(live[m]['liq']) if m in live else None,
                              live[m]['buyers15'] if m in live else None) for m,v in due])
    for m,v in due:
        if m in live and live[m]['liq']>=GRAD_MIN_LIQ and fake_cap(live[m]): log('graduate skipped, market cap not real',v['symbol'],round(live[m]['mcap']),round(live[m]['liq']))
    ranked=sorted(((live[m]['buyers15'],m,v) for m,v in due if m in live and live[m]['liq']>=GRAD_MIN_LIQ and not fake_cap(live[m]) and live[m]['buyers15']>=20),reverse=True)
    lookups=0
    for _,m,v in ranked:
        p=live[m]; b=dt.datetime.fromisoformat(v['born'])
        bridge_growth=bridge.sample(p,now) if bridge and not dry else None
        cache=v.get('deep')
        if not cache or cache['at']<(now-dt.timedelta(minutes=10)).isoformat():
            if lookups>=GRAD_LOOKUPS or not grad_budget(s,now): continue
            lookups+=1
            try:                                                       # each piece is kept, so an outage only retries what's missing
                if 'info' not in v:
                    a_=((fetch(GT_TOKEN%m).get('data') or {}).get('attributes') or {})
                    v['info']={k:a_.get(k) for k in ('mint_authority','freeze_authority','developer_holding_percentage','launchpad_details',
                                                      'twitter_handle','telegram_handle','websites')}
                    if not (v['info'].get('launchpad_details') or {}).get('completed'): v['done']='not_graduate'; continue
                if 'gp' not in v: v['gp']=grad_price(fetch(GT+'pools/%s/ohlcv/minute?aggregate=1&limit=60'%p['pool']),b)
                rep=fetch(RC_FULL%m)
            except Exception as e: log('graduate lookup',p['symbol'],getattr(e,'code',type(e).__name__)); continue
            finally: sleep_between(1.5)
            cache=v['deep']=grad_deep(v['info'],rep,p['pool'],now); observe_wallets(s,m,p,cache,now)
        launched=s.get('pumpborn',{}).get(m); speed=(b.timestamp()-launched)/60 if launched else None
        sc,parts,held=grad_score(p,v.get('gp') or 0,cache['holders'],speed,cache['socials'])
        v['last']={'at':now.isoformat(),'score':sc}
        if proven_practice(s,p,cache,now,fetch,clock,sc): log('proven creator practice trade',p['symbol'])
        if dry: log('GRADUATE',p['symbol'],sc,parts,'PASS' if cache['ok'] else 'FAIL',[t for t,good in cache['checks'] if not good] or '')
        if not cache['ok'] or sc<GRAD_AT: continue
        if cache['at']!=now.isoformat():                            # passed on an older RugCheck report: check again right before buying,
            try: rep=fetch(RC_FULL%m)                                # because rugs drain in minutes and linked wallets show up late
            except Exception as e: log('graduate recheck',p['symbol'],getattr(e,'code',type(e).__name__)); continue   # no fresh check, no buy
            finally: sleep_between(1.5)
            cache=v['deep']=grad_deep(v['info'],rep,p['pool'],now); observe_wallets(s,m,p,cache,now)
            if not cache['ok']: log('graduate failed recheck',p['symbol'],[t for t,good in cache['checks'] if not good]); continue
        if not dry:
            try:
                if band_practice(s,p,v,now,fetch,clock,sc): log('score 60-69 test: silent paper trade',p['symbol'],sc)
            except Exception as e: log('score 60-69 test error',type(e).__name__)      # a test never holds up a call
        try: share=recent_sells(fetch(GT+'pools/%s/trades'%p['pool']),now,p['liq'])
        except Exception: share=None
        safety=dict(cache['facts'],checked_at=cache['at'],sell_share=share,would_block=would_block(cache['facts'],share),
                    smart_holders=smart_holders(cache['facts']))
        if safety['would_block']: log('graduate test filters would block',p['symbol'],safety['would_block'])
        if bridge and not dry and not safety['would_block'] and not v.get('waiting') and not v.get('again'):
            bridge.offer(p,sc,now,'graduate',bridge_growth)
        say='ok' if quiet or dry else barkeep(p,now,fetch,launched or b.timestamp(),log)
        if say=='wait': v['waiting']=max(now.timestamp()+240,(launched or b.timestamp())+SK.MIN_AGE); continue   # judged again with fresh numbers
        rules=grad_rules(m,fetch,cache['facts'],p['liq'],p['mcap'],(now-b).total_seconds()/60) if GRAD_RULES else {'fails':[],'off':True}
        if rules is None: v['waiting']=now.timestamp()+60; log('graduate waits, no DexScreener answer',p['symbol']); continue   # no answer is not a yes
        rules['barkeep']=say
        if rules['fails']: log('not sent, graduate rules:',p['symbol'],rules)
        if v.get('again') and (rules['fails'] or say=='skip'): continue   # still not there; its silent paper trade was opened at the first look
        if rules['fails'] and GRAD_WATCH and not quiet and not dry and say!='skip': v['again']=now.timestamp()+GRAD_AGAIN*60
        else: v['done']='traded'
        if quiet or say=='skip' or rules['fails']:                   # overnight, Barkeep's SKIP or a hard rule: practice trade, not posted
            t=open_practice(s,p,now,fetch,clock,score_=sc,strategy='graduate'); t.update(checks=cache['checks'],safety=safety,rules=rules)
            shoen_open(s,t,p,cache,v,sc,fetch,now,True,log); continue
        if dry: log('WOULD ALERT GRADUATE',p['symbol'],sc); s['alerted'][m]=now.isoformat(); continue
        age=int((now-b).total_seconds()//60)
        msg=payload([grad_alert(p,sc,held,age,speed,cache['checks'],cache['holders'],cache['names']),buy_embed(p,now,'graduate')],buy=p['mint'])
        msg['_card']={'p':p,'sc':sc,'strategy':'graduate'}
        quote=early_quote(p,fetch,clock)                                # 🤖 quoted before the post, like a real bot would buy
        own=send(HOOK,msg)
        call=GC.facts(p,sc,held,age,cache['checks'],cache['holders'],(['X'] if rules.get('x') and 'X' not in cache['names'] else [])+cache['names'],launched or b.timestamp(),now,why_members(cache['checks'],rules.get('x'))) if GRAD_HOOK else None
        mem=member_send(GC.call_card(call,clock().timestamp(),ping=GRAD_PING_ROLE_ID if GRAD_PING_ROLE_ID.isdigit() else '',testing=MEMBERS_TESTING)) if call else False   # members: neutral card, the chart follows
        if own or mem:                                                  # 2026-12-20: either channel is enough (the radar's own channel
            if not own: log('graduate posted to members channel only (radar channel refused it)',p['symbol'])   # vanished Dec 19 and 🎓 went silent)
            s['alerted'][m]=now.isoformat(); v['done']='traded'; t=open_after_post(s,p,now,fetch,clock,score_=sc,strategy='graduate',quote=quote,
                                                                     skip=flagged_holders(cache['facts'].get('wallets'))); posts+=1
            t.update(checks=cache['checks'],safety=safety,rules=dict(rules,second_look=True) if v.get('again') else rules); shoen_open(s,t,p,cache,v,sc,fetch,now,False,log)
            if mem: t['gcall']={'id':mem,'v':call,'next':0}
        else: v['done']=None
    return posts

# --- 🥃 Grads + Shoen (practice, shoen.py) -------------------------------------------------------------------------------------
SHOEN_WHO={'username':'Odds & Ends · Grads + Shoen','avatar_url':WHO['avatar_url']}

def shoen_open(s, t, p, cache, v, sc, fetch, now, quiet, log=print):
    """Label a just-opened graduate trade with Shoen's copycat check; post a 🟢 practice BUY to the test-lab channel when it's
    an original (daytime only, like Graduates). Never raises and never changes the Graduates trade."""
    try:
        launched=s.get('pumpborn',{}).get(p['mint'])
        born=dt.datetime.fromtimestamp(launched,dt.timezone.utc) if launched else dt.datetime.fromisoformat(v['born'])
        dex=get if (fetch is get or getattr(fetch,'live',False)) else fetch      # plain fetcher: DexScreener isn't GeckoTerminal-paced
        rec=SH.check(t,p,(cache.get('facts') or {}).get('wallets'),born,dex,SF.PINNED,CALLS.state(s)['pos'],log)
        s['shoen_dirty']=True
        if not rec['take'] or quiet or not SHOEN_HOOK: return rec
        m=payload([SH.buy_embed(t,p,'bought at %s'%price(t['entry']) if t.get('entry') else 'price right after the post',rules_text())]); m.update(SHOEN_WHO)
        got=post_card(SHOEN_HOOK,m,SH.buy_card(t,p,sc),'shoen.png')
        mid=got[0] if got else post_message(SHOEN_HOOK,m)
        if mid: rec['msg']=mid if isinstance(mid,str) else True
        return rec
    except Exception as e: log('shoen error',type(e).__name__); return None

def shoen_sync(s, now, post=None, edit=None):
    """Post each finished 🥃 trade's result (once) and keep the scoreboard message up to date. Never raises."""
    if not SHOEN_HOOK: return 0
    post=post or (lambda p: post_message(SHOEN_HOOK,p)); edit=edit or (lambda mid,p: edit_message(SHOEN_HOOK,mid,p)); sent=0
    try:
        for t in s['trades']:
            sh=t.get('shoen')
            if not (SH.eligible(t) and sh.get('take') and sh.get('msg') and t['status']=='closed' and not sh.get('result')): continue
            why=REASONS.get(t.get('reason'),t.get('reason') or 'Sold')
            held=_held(dt.datetime.fromisoformat(t['closed'])-dt.datetime.fromisoformat(t['opened']))
            m=payload([SH.result_embed(t,why)],ping=False); m.update(SHOEN_WHO)
            got=post_card(SHOEN_HOOK,m,SH.result_card(t,why,held),'shoen.png')
            if got or post(m): sh['result']=now.isoformat(); sent+=1; s['shoen_dirty']=True
        el=[t for t in s['trades'] if SH.eligible(t)]; sig='%d/%d'%(len(el),sum(1 for t in el if t['status']=='closed'))
        b=s.setdefault('shoen_board',{})
        if s.get('shoen_dirty') or not b.get('id') or b.get('sig')!=sig:     # new trade, a finish, or no board yet
            b['sig']=sig; p={**SHOEN_WHO,'allowed_mentions':{'parse':[]},'embeds':[SH.board(s['trades'],now)]}
            r=edit(b['id'],p) if b.get('id') else 'missing'
            if r=='missing':
                mid=post(p)
                if isinstance(mid,str): b['id']=mid; r=True
            if r is True: s['shoen_dirty']=False
    except Exception as e: print('shoen sync error',type(e).__name__)
    return sent

# --- messages -----------------------------------------------------------------------------------------------------------------
def usd(x):
    return '$%.1fM'%(x/1e6) if x>=1e6 else '$%dK'%round(x/1e3) if x>=1e3 else '$%.0f'%x
def price(x): return ('$%.8f'%x).rstrip('0') if x<0.01 else '$%.4f'%x

def alert(p, sc, parts, age, checks, holders, cluster):
    top=sc>=TOP_AT and all(ok for _,ok in checks)
    risk='🟢 Lower' if top else '🟡 Medium'
    lines=['Age %s · %s · MC %s'%('%dm'%(age*60) if age<1 else '%.0fh'%age,'On Pump.fun curve' if on_curve(p) else 'Liquidity '+usd(p['liq']),usd(p['mcap'])),
           '1h volume %s · %d buyers · %d%% buys'%(usd(p['vol_h1']),p['buyers'],round(100*p['buys']/max(1,p['buys']+p['sells']))),
           ' · '.join(('✅ ' if ok else '⚠️ ')+t for t,ok in checks)]
    if holders: lines.append('👥 %s holders'%f'{holders:,}')
    if cluster>=4: lines.append('🚨 Viral signal: %d coins named "%s" launched recently'%(cluster,p['symbol']))
    lines+=['Score **%d**/100 · Risk: %s'%(sc,risk),
            '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s)'%(p['pool'],p['mint']),
            '`%s`'%p['mint']]
    if top: lines.insert(0,'🔴 **TOP SIGNAL** — strongest score and every safety check passed. Still high risk.')
    return {'title':('🔴 TOP SIGNAL · ' if top else '')+'🐸 MEME RADAR · $%s'%p['symbol'][:20],'description':'\n'.join(lines),'color':15548997 if top else 5763719,
            'footer':{'text':'High risk · most meme coins go to zero · paper trade only · not advice'}}

PUMP_COIN='https://pump.fun/coin/%s'
BUY_LABEL='Buy on Pump.fun'
SELL_LABEL='Sell on Pump.fun'

def buy_button(mint, label=BUY_LABEL):
    """Discord action row with one link-style button (style 5) to the coin's Pump.fun page. A link only: nothing is bought
    or sold here."""
    return [{'type':1,'components':[{'type':2,'style':5,'label':label,'url':PUMP_COIN%mint}]}]

def payload(embeds, ping=True, buy=None, sell=None):
    """buy / sell = the coin's mint: adds the 'Buy on Pump.fun' (buy alerts) or 'Sell on Pump.fun' (sell alerts) link button."""
    m={**WHO,'allowed_mentions':{'parse':[]},'embeds':embeds}
    if ping and PING_ROLE_ID.isdigit(): m['content']='<@&%s>'%PING_ROLE_ID; m['allowed_mentions']={'parse':[],'roles':[PING_ROLE_ID]}
    if buy: m['components']=buy_button(buy)
    elif sell: m['components']=buy_button(sell,SELL_LABEL)
    return m

def without_button(p):
    """Fallback when Discord rejects the button: same message, button swapped for a plain link (<> stops a link preview)."""
    q=dict(p); rows=q.pop('components',[])
    links=['[%s](<%s>)'%(b['label'],b['url']) for r in rows for b in r.get('components',[]) if b.get('url')]
    if links: q['content']='\n'.join(([q['content']] if q.get('content') else [])+links)
    return q

# 🧪 2026-12-07: members' Graduates signals are labelled as testing until the strategy lab finds rules that make money
# (MEMBERS_TESTING=off removes the label). Only the members channel copy changes; the owner's channel and trades don't.
MEMBERS_TESTING=os.environ.get('MEMBERS_TESTING','on').lower()!='off'
TESTING_NOTE='🧪 Testing: these signals are still being tested and have lost money on paper so far. Not advice.'
def testing_label(e):
    e=dict(e); t=e.get('title') or ''
    if t and not t.startswith('🧪'): e['title']=('🧪 TESTING · '+t)[:256]
    f=(e.get('footer') or {}).get('text') or ''
    if TESTING_NOTE not in f: e['footer']={**(e.get('footer') or {}),'text':(TESTING_NOTE+(' · '+f if f else ''))[:2048]}
    return e

SKIP_SEEN={}
def barkeep(p, now, fetch, launched, log):
    """'ok' = send it, 'skip' = Barkeep would say SKIP (paper-traded in silence, like overnight), 'wait' = he has no verdict yet."""
    seen,ts=SKIP_SEEN.get(p['mint']),now.timestamp()
    if seen and 0<=ts-seen[0]<240: return seen[1]                    # asked a moment ago: no new candle yet
    state,why=SK.judge(lambda: GC.candles(fetch(GT+'pools/%s/ohlcv/minute?aggregate=5&limit=144&currency=usd&token=%s'%(p['pool'],p['mint']))),ts,launched,p['liq'] or None)
    if len(SKIP_SEEN)>500: SKIP_SEEN.clear()
    if state!='ok': SKIP_SEEN[p['mint']]=(ts,state); log('not sent, Barkeep says '+(why or 'wait'),p['symbol'])
    return state
def member_send(p, mid=None, picture=None): return GC.send(GRAD_HOOK,p,mid,picture)

def member_bars(t, fetch):
    try: return GC.candles(fetch(GT+'pools/%s/ohlcv/minute?aggregate=5&limit=84&currency=usd&token=%s'%(t['pool'],t['mint'])))
    except Exception as e: print('graduates chart error',getattr(e,'code',type(e).__name__)); return []

def refresh_member_call(t, px, now, fetch):
    """Redraw a members call card when it is due. Never raises and never touches the trade."""
    g=t.get('gcall')
    if not g or not px or now.timestamp()<g['next']: return False
    try:
        ts=now.timestamp(); v=g['v']; pic=GC.chart(v,member_bars(t,fetch),ts) if ts>=GC.ready(v) else None
        g['next']=ts+GC.wait_s(v,ts)
        if not pic and g.get('drawn'): return False                         # keep the last good chart rather than remove it
        r=GC.deliver(member_send,lambda q: GC.call_card(v,ts,px,q,testing=MEMBERS_TESTING),pic,g['id'])
        if r=='missing': t.pop('gcall')
        elif r is True and pic: g['drawn']=True
        return r is True
    except Exception as e: print('graduates card error',type(e).__name__); return False

def member_result(s, t, at, fetch):
    """The finished call for members: the call card shows its result and one result post follows. Losses too. Never raises."""
    if not GRAD_HOOK or strategy_of(t)!='graduate': return None
    try:
        g=t.pop('gcall',None) or {}; ts=at.timestamp(); limit={'take_profit':t['tp']*100,'stop_loss':t['sl']*100,'time_limit':t['max_hours']}.get(t['reason'])
        reason=GC.ENDED[t['reason']]%limit if t['reason'] in GC.ENDED else 'ended'
        v=g.get('v') or {'mint':t['mint'],'pool':t['pool'],'symbol':t['symbol'],'price':t['entry'],'mcap':0,'at':int(dt.datetime.fromisoformat(t['opened']).timestamp()),'born':0}
        move=t['exit']/t['entry']-1; pic=GC.chart(v,member_bars(t,fetch),ts,(ts,t['exit'])) if fetch and v['mcap'] and ts>=GC.ready(v) else None
        if g: GC.deliver(member_send,lambda q: GC.call_card(v,ts,None,q,{'move':t['exit']/v['price']-1,'reason':reason},testing=MEMBERS_TESTING),pic,g['id'])
        return GC.deliver(member_send,lambda q: GC.result_card(v,t,move,reason,score_line(s,'graduate',version_of(t)),ts,q,MEMBERS_TESTING),pic)
    except Exception as e: print('graduates result error',type(e).__name__); return None

def for_members(p):
    """(Old embeds only; new member posts are gradcard.py.) The same message for the 🎓 Graduates members channel: the owner's role ping is swapped for GRAD_PING_ROLE_ID (or dropped)."""
    q={k:v for k,v in p.items() if k!='content'}; q['allowed_mentions']={'parse':[]}
    if MEMBERS_TESTING: q['embeds']=[testing_label(e) for e in q.get('embeds') or []]
    if MEMBERS_TESTING and q.get('_card'): q['_card']=dict(q['_card'],testing=True)
    if p.get('content') and GRAD_PING_ROLE_ID.isdigit(): q['content']='<@&%s>'%GRAD_PING_ROLE_ID; q['allowed_mentions']={'parse':[],'roles':[GRAD_PING_ROLE_ID]}
    return q

def _post(url, p, opener, sleep):
    """True (posted), False (gave up) or 'rejected' (Discord refused the message itself: 4xx other than 429)."""
    for a in range(3):
        try:
            req=urllib.request.Request(url,data=json.dumps(p).encode(),headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'},method='POST')
            with opener(req,timeout=20) as r: return 200<=r.status<300
        except urllib.error.HTTPError as e:
            if e.code==429: sleep(2); continue
            if e.code<500: return 'rejected'
        except (urllib.error.URLError,TimeoutError): pass
        sleep(2**a)
    return False

def with_picture(hook, p, opener, sleep, render=None):
    """Send p with its Odds & Ends picture card (p['_card'] = meme_card arguments). True when Discord took it, else False
    (no Chrome, render failed, upload refused): the caller then sends the normal message. Never raises."""
    import cardkit as K
    try:
        c=p['_card']; path=(render or K.render)(meme_card(c['p'],c['sc'],c.get('strategy','radar'),c.get('testing',False)),'meme.png')
        if not path: return False
        q={k:v for k,v in p.items() if k!='_card'}; es=[dict(e) for e in q.get('embeds') or []]
        if not es: return False
        es[0]['image']={'url':'attachment://meme.png'}; q['embeds']=es
        if q.get('components') and K.post_files(hook+('&' if '?' in hook else '?')+'with_components=true',q,[('meme.png',path)],opener,sleep,3,'MemeRadar/1.0'): return True
        return bool(K.post_files(hook,without_button(q) if q.get('components') else q,[('meme.png',path)],opener,sleep,3,'MemeRadar/1.0'))
    except Exception: return False

def deliver(hook, p, opener=urllib.request.urlopen, sleep=time.sleep):
    card=p.get('_card'); p={k:v for k,v in p.items() if k!='_card'}
    p=owner_ping(hook,p)
    if not hook: print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:600]); return True
    if card:
        import cardkit as K
        if K.enabled() and with_picture(hook,dict(p,_card=card),opener,sleep): return True
    url=hook+('&' if '?' in hook else '?')+'wait=true'
    if p.get('components'):                                          # webhooks only send components with with_components=true
        r=_post(url+'&with_components=true',p,opener,sleep)
        if r!='rejected': return r
        p=without_button(p)                                          # button refused: post again with a plain link instead
    return _post(url,p,opener,sleep) is True

# --- paper trades -------------------------------------------------------------------------------------------------------------
# Simulated only. Nothing here (or anywhere in this repo) can buy or sell a real coin.
REASONS={'take_profit':'🎯 Take profit','stop_loss':'🛑 Stop loss','time_limit':'⏰ Time limit',
         'stopped out at −50%':'🛑 Stop loss (earlier rules)','closed after 7 days':'⏰ 7-day limit (earlier rules)'}

def rules_text(tp=None, sl=None, hours=None):
    tp=TAKE_PROFIT if tp is None else tp; sl=STOP_LOSS if sl is None else sl; hours=MAX_HOURS if hours is None else hours
    return '🎯 +%g%% take profit · 🛑 −%g%% stop loss · ⏰ %g h limit'%(tp*100,sl*100,hours)

STRATEGIES={'radar':'🐸 Radar','graduate':'🎓 Graduates'}
def strategy_of(t): return t.get('strategy') or 'radar'

def open_trade(s, p, now, practice=False, score_=None, strategy='radar'):
    """$10 paper buy at the quoted price plus the coin's trading cost (fee + slippage); exits pay it too."""
    c=cost_for(p); fill=p['price']*(1+c)
    s['trades'].append({'mint':p['mint'],'pool':p['pool'],'symbol':p['symbol'],'entry':p['price'],'fill':fill,'opened':now.isoformat(),
                        'units':STAKE/fill if fill else 0,'cash':0.0,'half_out':False,'status':'open','checks':[],'practice':practice,'score':score_,
                        'tp':TAKE_PROFIT,'sl':STOP_LOSS,'max_hours':MAX_HOURS,'strategy':strategy,'cost':c,
                        # 🧪 data only (Dec 9): how far the coin had already run when spotted, to test a "don't chase" buy rule later
                        'run_up':{'m5':p.get('chg_m5'),'h1':p.get('chg_h1')}})
    s['board_dirty']=True
    return s['trades'][-1]

def version_of(t):
    """v2 = priced at the Discord posts, v1 = priced at the scan (current sell rules), earlier = trades before 2026-11-29."""
    return t.get('version') or ('v1' if 'tp' in t else 'earlier')

def price_now(fetch, pool):
    """The pool's current price from GeckoTerminal (0.0 if it can't be read)."""
    try: return next((q['price'] for q in pools(fetch(GT+'pools/multi/'+pool+'?include=base_token')) if q['pool']==pool),0.0)
    except Exception: return 0.0

def _secs(a, b):
    """Seconds from ISO time a to ISO time b, to 0.1 s."""
    return round((dt.datetime.fromisoformat(b)-dt.datetime.fromisoformat(a)).total_seconds(),1)

def _fill(t, px, at):
    t['entry']=px; t['fill']=px*(1+rate(t)); t['units']=STAKE/t['fill']; t['entry_at']=at.isoformat(); t['last']=px; t['status']='open'
    d=t.get('dry')
    if d and d.get('at') and 'lead_s' not in d: d['lead_s']=_secs(d['at'],t['entry_at'])   # how much earlier the bot was quoted
    t['buy_move']=round(px/t['spotted_price']-1,4) if t.get('spotted_price') else None

def open_practice(s, p, spotted, fetch, clock, score_=None, strategy='radar'):
    """v2 practice buy (never posted): priced at a price fetched now, not the scan's earlier price, like a posted alert."""
    t=open_trade(s,p,clock(),practice=True,score_=score_,strategy=strategy)
    t.update(version=VERSION,spotted_at=spotted.isoformat(),spotted_price=p['price'],entry=None,fill=None,units=0)
    px=price_now(fetch,p['pool'])
    if px: _fill(t,px,clock())
    else: t['status']='buying'
    return t

def early_quote(p, fetch, clock):
    """🤖 dry-run buy quote taken the moment a coin passes its checks, before the Discord post (2026-12-05: a real bot would
    buy here, not after the post and a second price lookup). None when the dry run is off or the quote can't be taken."""
    try: return B.buy({'mint':p['mint']},clock(),_bot(fetch))
    except Exception: return None

def flagged_holders(wallets, flagged=None):
    """[[address, % of supply], ...] for top wallets on the 🛡️ Rug Intel flagged list: the 🤖 dry-run bot skips these coins."""
    flagged=FLAGGED if flagged is None else flagged
    return [[w[0],w[1]] for w in wallets or [] if w[0] in flagged]

def open_after_post(s, p, spotted, fetch, clock, score_=None, strategy='radar', quote=None, skip=None):
    """v2 paper buy, called right after the 🟢 BUY post succeeded: priced at the coin's price fetched now, clock starts now.
    If the price can't be read, the trade waits ('buying') and is filled at the next price check. `quote` = the 🤖 dry-run
    quote already taken before the post (early_quote); without one the bot is quoted right after the paper buy, as before."""
    posted=clock()
    t=open_trade(s,p,posted,score_=score_,strategy=strategy)
    t.update(version=VERSION,spotted_at=spotted.isoformat(),spotted_price=p['price'],posted_at=posted.isoformat(),entry=None,fill=None,units=0)
    if skip: t['bot_skip']={'reason':'flagged_wallet','wallets':skip}     # 🤖 skip = flagged_holders(...): the bot wouldn't buy
    if quote:
        t['dry']=quote; B.mark_skip(t)
        if quote.get('at'): quote['after_spot_s']=_secs(spotted.isoformat(),quote['at'])
    px=price_now(fetch,p['pool'])
    if px: _fill(t,px,clock()); B.buy(t,clock(),_bot(fetch)); bot_post(t,B.buy_embed)
    else: t['status']='buying'
    return t

def sell_rule(t, px, now):
    """Which current sell rule the price hits (take_profit, stop_loss, time_limit) or None. Doesn't sell."""
    if t['status']!='open' or not px or not t.get('entry') or 'tp' not in t: return None
    mult=px/t['entry']
    if mult>=1+t['tp']: return 'take_profit'
    if mult<=1-t['sl']: return 'stop_loss'
    if now-dt.datetime.fromisoformat(t['opened'])>=dt.timedelta(hours=t['max_hours']): return 'time_limit'
    return None

def finish_sell(t, px, at):
    """v2: close at the price fetched right after the 🔴 SELL post."""
    _close(t,px,at,t['signal']['reason'])
    t['sell_move']=round(px/t['signal']['price']-1,4) if t['signal'].get('price') else None
    return t

def _close(t, px, now, reason):
    out=px*(1-rate(t))
    t['cash']+=t['units']*out; t['units']=0; t['status']='closed'; t['closed']=now.isoformat(); t['pnl']=round(t['cash']-STAKE,2)
    t['exit']=px; t['reason']=reason; t['last']=px
    return reason

def update_trade(t, px, now):
    """Apply the trade's sell rules at the current price. Returns the sell reason (or an earlier-rules event) or None."""
    if t['status']!='open' or not px or not t['entry']: return None
    mult=px/t['entry']; age=now-dt.datetime.fromisoformat(t['opened'])
    if 'tp' in t:                                                    # current rules: sell everything at the first rule hit
        r=sell_rule(t,px,now)
        if r: return _close(t,px,now,r)
        t['last']=px; return None
    out=px*(1-rate(t))                                               # earlier rules (trades opened before 2026-11-29)
    if not t['half_out'] and mult>=TP:
        sell=min(t['units'],STAKE/out); t['units']-=sell; t['cash']+=sell*out; t['half_out']=True; ev='took $10 out at 2x'
    else: ev=None
    if mult<=SL or age>=dt.timedelta(days=MAX_DAYS):
        ev=_close(t,px,now,'stopped out at −50%' if mult<=SL else 'closed after 7 days')
    t['last']=px; return ev

def value(t):
    if t['status']=='buying': return STAKE                          # v2 buy waiting for its after-post price
    return t['cash']+t['units']*(t.get('last') or t.get('entry') or 0)*(1-rate(t))

def record(s, practice=False):
    ts=[t for t in s['trades'] if bool(t.get('practice'))==practice]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    pnl=sum(t['pnl'] for t in closed)+sum(value(t)-STAKE for t in opened)
    wins=sum(1 for t in closed if t['pnl']>0)
    return {'alerts':len(ts),'closed':len(closed),'wins':wins,'pnl':round(pnl,2)}

def _avg(xs):
    xs=[x for x in xs if x is not None]; return round(sum(xs)/len(xs),4) if xs else None

def scoreboard(s, practice=False, current=True, strategy='radar', version=None):
    """Win rate, average return per trade and total P&L over finished trades. current=True: only trades opened under the
    present sell rules (each trade stores its rules); current=False: only trades from the earlier rules.
    Posted trades are split by version (default: the current VERSION; 'v1' = priced at the scan). Practice trades are never
    posted, so they aren't split unless a version is asked for."""
    if version is None and current and not practice: version=VERSION
    ts=[t for t in s['trades'] if bool(t.get('practice'))==practice and ('tp' in t)==current and strategy_of(t)==strategy
        and (version is None or version_of(t)==version)]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    wins=sum(1 for t in closed if t['pnl']>0); pnl=sum(t['pnl'] for t in closed)
    rets=[t['pnl']/STAKE for t in closed]
    best=max(closed,key=lambda t:t['pnl'],default=None); worst=min(closed,key=lambda t:t['pnl'],default=None)
    reasons={}
    for t in closed: reasons[t.get('reason','')]=reasons.get(t.get('reason',''),0)+1
    pending=sum(1 for t in ts if t['status'] in ('buying','selling'))
    return {'version':version,'trades':len(ts),'closed':len(closed),'open':len(opened)+pending,'wins':wins,'losses':len(closed)-wins,
            'avg_buy_move':_avg(t.get('buy_move') for t in ts),'avg_sell_move':_avg(t.get('sell_move') for t in closed),
            'win_rate':round(wins/len(closed),4) if closed else None,'avg_return':round(sum(rets)/len(rets),4) if rets else None,
            'median_return':round(sorted(rets)[len(rets)//2] if len(rets)%2 else sum(sorted(rets)[len(rets)//2-1:len(rets)//2+1])/2,4) if rets else None,
            'pnl':round(pnl,2),'open_pnl':round(sum(value(t)-STAKE for t in opened),2),'reasons':reasons,
            'best':{'symbol':best['symbol'],'pnl':best['pnl']} if best else None,'worst':{'symbol':worst['symbol'],'pnl':worst['pnl']} if worst else None}

def summary(s):
    """What the radar-data branch publishes in summary.json (read by Kalshi Formula 6's 🏆 leaderboard)."""
    return {'version':VERSION,'version_text':VERSION_TEXT,'live':record(s),'practice':record(s,practice=True),'scoreboard':scoreboard(s),
            'v1_scoreboard':scoreboard(s,version='v1'),'v1_graduate_scoreboard':scoreboard(s,strategy='graduate',version='v1'),
            'earlier_rules':scoreboard(s,current=False),
            'practice_scoreboard':scoreboard(s,practice=True),'graduate_scoreboard':scoreboard(s,strategy='graduate'),
            'graduate_practice_scoreboard':scoreboard(s,practice=True,strategy='graduate'),
            'practice_v2_scoreboard':scoreboard(s,practice=True,version='v2'),'graduate_practice_v2_scoreboard':scoreboard(s,practice=True,strategy='graduate',version='v2'),
            'creator_practice_scoreboard':scoreboard(s,practice=True,strategy='creator'),'score_60s_test':band_report(s),
            'graduate_filters':filter_report(s),'graduate_rules':rules_report(s),'smart_signal':smart_report(s),'bot_dry_run':B.report(s['trades']),'copy_bot':CB.report(s),'strategy_lab':L.report(s['trades']),'rules':{'take_profit':TAKE_PROFIT,'stop_loss':STOP_LOSS,'max_hours':MAX_HOURS,
            'stake':STAKE,'cost_per_side':COST,'cost_per_side_mid':COST_MID,'cost_per_side_thin':COST_THIN,'text':rules_text()},'paper_only':True}

LEDGER_COLS=('opened','closed','symbol','mint','strategy','practice','score','entry','exit','status','reason','pnl','return_pct','tp','sl','max_hours',
             'version','spotted_at','spotted_price','posted_at','entry_at','buy_move_pct','signal_at','signal_price','sell_posted_at','sell_move_pct',
             'would_block','insiders','biggest_network','top10','clone_group','creator_tokens','sell_share','smart_holders',
             'bot_roundtrip_cost_pct','bot_pnl','bot_note','bot_quote_after_spot_s','bot_quote_before_paper_s','bot_sell_before_paper_s',
             'run_up_m5_pct','run_up_h1_pct','rule_fails','trades_h1')
def ledger_csv(s):
    """Every paper trade, one row each (published as ledger.csv on the radar-data branch)."""
    import csv, io
    f=io.StringIO(); w=csv.writer(f); w.writerow(LEDGER_COLS)
    for t in sorted(s['trades'],key=lambda t:t['opened']):
        sig=t.get('signal') or {}; sf=t.get('safety'); pct=lambda x: round(100*x,2) if x is not None else ''
        row=dict(t,strategy=strategy_of(t),practice=bool(t.get('practice')),return_pct=round(100*t['pnl']/STAKE,2) if t.get('pnl') is not None else '',
                 version=version_of(t),buy_move_pct=pct(t.get('buy_move')),sell_move_pct=pct(t.get('sell_move')),
                 signal_at=sig.get('at'),signal_price=sig.get('price'),sell_posted_at=sig.get('posted_at'),
                 **({k:sf.get(k) for k in ('insiders','biggest_network','top10','clone_group','creator_tokens','sell_share','smart_holders')} if sf else {}),
                 would_block=('+'.join(sf.get('would_block') or []) or 'none') if sf else None,
                 bot_roundtrip_cost_pct=pct((t.get('dry') or {}).get('roundtrip_cost')),bot_pnl=(t.get('dry') or {}).get('pnl'),
                 bot_note=next((v for k,v in (t.get('dry') or {}).items() if k.endswith('error')),None) or
                          ('skipped: '+t['dry']['skipped'] if (t.get('dry') or {}).get('skipped') else None),
                 rule_fails=('+'.join(t['rules']['fails']) or 'none') if t.get('rules') else None,trades_h1=(t.get('rules') or {}).get('trades_h1'),
                 run_up_m5_pct=(t.get('run_up') or {}).get('m5'),run_up_h1_pct=(t.get('run_up') or {}).get('h1'),
                 bot_quote_after_spot_s=(t.get('dry') or {}).get('after_spot_s'),bot_quote_before_paper_s=(t.get('dry') or {}).get('lead_s'),
                 bot_sell_before_paper_s=(t.get('dry') or {}).get('sell_lead_s'))
        w.writerow([row.get(c,'') if row.get(c) is not None else '' for c in LEDGER_COLS])
    return f.getvalue()

def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)
def _pct(x): return '—' if x is None else '%+.1f%%'%(x*100)
def _held(td):
    m=int(td.total_seconds()//60); return '%dm'%m if m<60 else '%dh %02dm'%(m//60,m%60)
def _gap(a, b):
    sec=int((dt.datetime.fromisoformat(b)-dt.datetime.fromisoformat(a)).total_seconds())
    return '%ds'%sec if sec<60 else _held(dt.timedelta(seconds=sec))

def score_line(s, strategy='radar', version=None):
    b=scoreboard(s,strategy=strategy,version=version); pre=('' if strategy=='radar' else STRATEGIES[strategy]+' ')+(b['version']+' ' if b['version'] else '')
    if not b['closed']: return pre+'Scoreboard: no finished trades yet · %d open'%b['open']
    return pre+'Scoreboard: %d finished · **%.0f%%** win rate · avg **%s** per trade · total **%s**'%(b['closed'],100*b['win_rate'],_pct(b['avg_return']),_money(b['pnl']))

def buy_embed(p, now, strategy='radar'):
    return {'title':'🟢 BUY · $%s · %spaper trade %s'%(p['symbol'][:20],'' if strategy=='radar' else STRATEGIES[strategy]+' · ',VERSION),'color':5763719,
            'description':'Spotted at **%s**. Simulated **$10** buy at the price right after this post (plus %.1f%% fees/slippage); '
                          'the 🔴 SELL post shows it.\nSell rules, whichever comes first, timed from this post: %s\n'
                          '_Paper only: no real coins are bought._'%(price(p["price"]),cost_for(p)*100,rules_text()),'timestamp':now.isoformat()}

def meme_card(p, sc, strategy='radar', testing=False):
    """Odds & Ends picture card for a BUY alert (cardkit). Plain text only: no emoji (the runner may lack the font)."""
    import cardkit as K
    grad=strategy=='graduate'
    tag='MEME RADAR' if not grad else 'GRADUATES'
    pill='TESTING' if testing else 'PAPER BUY'
    ctx=('JUST LEFT PUMP.FUN' if grad else 'SOLANA MEME COIN')+' · PAPER TRADE '+VERSION
    tiles=[('SCORE','%d/100'%sc,'up' if sc>=TOP_AT else ''),('MARKET CAP',usd(p.get('mcap') or 0),''),('LIQUIDITY',usd(p.get('liq') or 0),'')]
    return K.standard(tag,ctx,'$'+str(p['symbol'])[:20],'Spotted at %s · simulated $10 buy right after this post'%price(p['price']),tiles,
                      pill=pill,foot_left='Very high risk · most go to zero',foot_right='Paper only · not advice')

def sell_card(t, testing=False):
    """Odds & Ends picture card for a v2 🔴 SELL signal (cardkit): the coin, why it's selling and the move since the buy.
    Drawn before the sale, so it shows the signal; the embed under it is edited with the final result. No emoji."""
    import cardkit as K
    sig=t['signal']; grad=strategy_of(t)=='graduate'
    reason=REASONS.get(sig.get('reason'),sig.get('reason') or 'Sell signal')
    reason=''.join(ch for ch in reason if ord(ch)<0x2000).strip()             # drop the emoji: the runner may lack the font
    move=sig['price']/t['entry']-1 if t.get('entry') else None
    held=_held(dt.datetime.fromisoformat(sig['at'])-dt.datetime.fromisoformat(t['opened'])) if t.get('opened') else '—'
    tiles=[('SINCE BUY',_pct(move),'up' if (move or 0)>0 else 'down' if (move or 0)<0 else ''),('BOUGHT AT',price(t['entry']),''),('HELD',held,'')]
    return K.standard('GRADUATES' if grad else 'MEME RADAR',('SELL SIGNAL · '+reason).upper(),'$'+str(t['symbol'])[:20],
                      'Signal at %s · selling the $10 paper trade right after this post'%price(sig['price']),tiles,
                      pill='TESTING' if testing else 'PAPER SELL',foot_left='Very high risk · most go to zero',foot_right='Paper only · not advice')

def post_card(hook, p, card_html, name='sell.png', opener=urllib.request.urlopen, render=None):
    """POST p with its picture card attached. (message id, attachment id) when Discord took it, else None: the caller
    then posts the plain message. If Discord posted the message but lists no attachment, (message id, None): the message is
    already in the channel, so the caller must not post it a second time (2026-12-09: 🎓 SELL posts appeared twice). Never raises."""
    import cardkit as K
    try:
        if not hook or not K.enabled(): return None
        path=(render or K.render)(card_html,name)
        if not path: return None
        q=dict(p); es=[dict(e) for e in q.get('embeds') or []]
        if not es: return None
        es[0]['image']={'url':'attachment://'+name}; q['embeds']=es
        base,qs=_split(hook); url=base+'?wait=true'+('&'+qs if qs else '')
        for body,u in ((q,url+'&with_components=true'),(without_button(q),url)) if q.get('components') else ((q,url),):
            data,ctype=K.multipart(body,[(name,path)])
            req=urllib.request.Request(u,data=data,headers={'Content-Type':ctype,'User-Agent':'MemeRadar/1.0'},method='POST')
            try:
                with opener(req,timeout=60) as r: m=json.loads(r.read().decode())
                att=(m.get('attachments') or [{}])[0].get('id')
                return (m.get('id'),att) if m.get('id') else None
            except urllib.error.HTTPError as e:
                if e.code==429 or e.code>=500: return None
        return None
    except Exception: return None

def with_sell_card(p, att, name='sell.png'):
    """An edit payload that keeps the SELL card: the attachment is kept by id and shown in the first embed."""
    if not att: return p
    q=dict(p); es=[dict(e) for e in q.get('embeds') or []]
    if es: es[0]['image']={'url':'attachment://'+name}
    q['embeds']=es; q['attachments']=[{'id':att}]
    return q

def sell_embed(t, now, s):
    win=t['pnl']>0; label=REASONS.get(t.get('reason'),t.get('reason') or 'Sold')
    move=(t['exit']/t['entry']-1) if t.get('exit') and t['entry'] else 0
    lines=['Bought $10 at %s · sold at %s (price %s) after %s'%(price(t['entry']),price(t.get('exit') or 0),_pct(move),_held(now-dt.datetime.fromisoformat(t['opened']))),
           '%s **%s** (%s on $10, after fees)'%('✅ Win:' if win else '❌ Loss:',_money(t['pnl']),_pct(t['pnl']/STAKE)),
           score_line(s,strategy_of(t),version_of(t) if 'tp' in t else None)]
    if version_of(t)=='v2':
        sig=t['signal']
        lines[0:1]=['Spotted at %s · 🟢 BUY posted %s later · bought at %s (%s since spotted)'%(price(t['spotted_price']),_gap(t['spotted_at'],t['posted_at']),
                        price(t['entry']),_pct(t.get('buy_move'))),
                    'Sell signal at %s · sold right after this post at %s (%s since the signal) · held %s'%(price(sig['price']),price(t['exit']),
                        _pct(t.get('sell_move')),_held(now-dt.datetime.fromisoformat(t['opened'])))]
    if strategy_of(t)!='radar': label=STRATEGIES[strategy_of(t)]+' · '+label
    return {'title':'🔴 SELL · $%s · %s'%(t['symbol'][:20],label),'color':5763719 if win else 15548997,'description':'\n'.join(lines),
            'footer':{'text':'Paper trade only · not advice'},'timestamp':now.isoformat()}

def signal_embed(t):
    """v2 🔴 SELL post, sent before the sale: the paper sale uses the price right after it (the post is then edited with the result)."""
    label=REASONS.get(t['signal']['reason'],t['signal']['reason']); sig=t['signal']
    if strategy_of(t)!='radar': label=STRATEGIES[strategy_of(t)]+' · '+label
    return {'title':'🔴 SELL · $%s · %s'%(t['symbol'][:20],label),'color':9807270,
            'description':'Sell signal at **%s** (%s since the buy at %s). Selling the $10 paper trade at the price right after this post…\n'
                           'If you bought this coin from the 🟢 BUY alert, this is your cue: the button opens it on Pump.fun so you can sell.'%(
                price(sig['price']),_pct(sig['price']/t['entry']-1),price(t['entry'])),
            'footer':{'text':'Paper trade only · not advice'},'timestamp':sig['at']}

def _board_rows(b):
    rows=['**Finished trades:** %d (%d wins · %d losses)'%(b['closed'],b['wins'],b['losses']),
          '**Win rate:** %s'%('—' if b['win_rate'] is None else '%.0f%%'%(100*b['win_rate'])),
          '**Average return per trade:** %s'%_pct(b['avg_return']),
          '**Total P&L:** %s'%_money(b['pnl'])]
    if b['open']: rows.append('**Open now:** %d trade%s (%s if sold now)'%(b['open'],'' if b['open']==1 else 's',_money(b['open_pnl'])))
    if b.get('avg_buy_move') is not None or b.get('avg_sell_move') is not None:
        rows.append('**Price move:** spotted → BUY post avg %s · sell signal → SELL post avg %s'%(_pct(b.get('avg_buy_move')),_pct(b.get('avg_sell_move'))))
    if b['best']: rows.append('Best: $%s %s · Worst: $%s %s'%(b['best']['symbol'],_money(b['best']['pnl']),b['worst']['symbol'],_money(b['worst']['pnl'])))
    return '\n'.join(rows)

def board_payload(s, now):
    b=scoreboard(s); g=scoreboard(s,strategy='graduate'); old=scoreboard(s,current=False)
    fields=[{'name':'🐸 Radar alerts · %s'%VERSION,'value':_board_rows(b),'inline':False}]
    if GRAD_ON or g['trades']: fields.append({'name':'🎓 Graduates (just left Pump.fun) · %s'%VERSION,'value':_board_rows(g),'inline':False})
    bot=B.board_rows(s['trades'])
    if bot: fields.append({'name':'🤖 Bot dry run (what a real buy bot would have got)','value':bot,'inline':False})
    lab=L.board_rows(s['trades'])
    if lab: fields.append({'name':'🧪 Strategy lab (silent test: every strategy on the same coins)','value':lab[:1024],'inline':False})
    notes=[]
    v1=[scoreboard(s,version='v1'),scoreboard(s,strategy='graduate',version='v1')]
    if sum(x['trades'] for x in v1):
        notes.append('v1 (%s), kept separate: %d trades, %s finished P&L.'%(V1_TEXT,sum(x['trades'] for x in v1),_money(sum(x['pnl'] for x in v1))))
    if old['trades']: notes.append('Earlier rules (half out at 2x, −50%%, 7 days): %d trades, %s finished P&L.'%(old['trades'],_money(old['pnl'])))
    if b['closed']+g['closed']<30: notes.append('Small sample: give it a few weeks before reading much into this.')
    if notes: fields.append({'name':'Notes','value':'\n'.join('_%s_'%n for n in notes),'inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'📊 Meme Radar paper scoreboard','color':15844367,
            'description':'**Version %s:** %s.\n**Rules:** $10 per alert · %s (timed from the BUY post)'%(VERSION,VERSION_TEXT,rules_text()),'fields':fields,'timestamp':now.isoformat(),
            'footer':{'text':'Paper trades only · high risk · not advice · updates itself'}}]}

def _split(hook):
    base,_,q=hook.partition('?'); return base,q

def post_message(hook, p, opener=urllib.request.urlopen):
    """POST and return the new message id (None on failure). A message with a button is sent with with_components=true;
    if Discord refuses the button (4xx other than 429), it is posted again with a plain link instead."""
    p=owner_ping(hook,p); base,q=_split(hook); url=base+'?wait=true'+('&'+q if q else '')
    def send(u, body):
        req=urllib.request.Request(u,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'},method='POST')
        with opener(req,timeout=20) as r: return json.loads(r.read().decode()).get('id')
    if p.get('components'):
        try: return send(url+'&with_components=true',p)
        except urllib.error.HTTPError as e:
            if e.code==429 or e.code>=500: return None
            p=without_button(p)
        except Exception: return None
    try: return send(url,p)
    except Exception: return None

def edit_message(hook, mid, p, opener=urllib.request.urlopen):
    """PATCH an earlier webhook message. True, False (try later) or 'missing' (deleted: post a new one)."""
    base,q=_split(hook); q='&'.join(x for x in (q,'with_components=true' if p.get('components') else '') if x)
    url=base+'/messages/'+mid+('?'+q if q else '')
    try:
        req=urllib.request.Request(url,data=json.dumps(p).encode(),headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'},method='PATCH')
        with opener(req,timeout=20) as r: return 200<=r.status<300
    except urllib.error.HTTPError as e: return 'missing' if e.code==404 else False
    except Exception: return False

def update_board(s, now, hook=None, post=post_message, edit=edit_message, force=False):
    """Keep one scoreboard message up to date (edited in place). Returns what it did."""
    hook=HOOK if hook is None else hook
    if not hook: return 'no_webhook'
    if not (force or s.get('board_dirty')): return 'unchanged'
    p=board_payload(s,now); b=s.setdefault('board',{})
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: s['board_dirty']=False; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; s['board_dirty']=False; return 'posted'
    return 'post_failed'

def grad_board_payload(s, now):
    """Scoreboard for the 🎓 Graduates members channel: Graduates only, current version, honest small-sample note."""
    g=scoreboard(s,strategy='graduate')
    rows=_board_rows(g).replace('if sold now','at the current price').replace('spotted → BUY post avg','seen → call posted avg').replace('sell signal → SELL post avg','limit reached → counted avg')
    fields=[{'name':'🎓 Graduates (just left Pump.fun) · %s'%VERSION,'value':rows,'inline':False}]
    if g['closed']<30: fields.append({'name':'Notes','value':'_Small sample: give it a few weeks before reading much into this._','inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'📊 🎓 Graduates paper scoreboard','color':15844367,
            'description':('🧪 **Testing:** these calls are still being tested and are down on paper so far. Not advice.\n' if MEMBERS_TESTING else '')+'Every call here is followed with a simulated **$10**, counted from the price right after the post until a limit is reached, fees included.\n'
                          '**Limits:** +%g%% target · −%g%% floor · %g hours'%(TAKE_PROFIT*100,STOP_LOSS*100,MAX_HOURS),'fields':fields,'timestamp':now.isoformat(),
            'footer':{'text':'Paper trades only · most meme coins go to zero · not advice · updates itself'}}]}

def update_grad_board(s, now, hook=None, post=post_message, edit=edit_message):
    """Keep the members channel's Graduates scoreboard up to date; edits only when its numbers change."""
    hook=GRAD_HOOK if hook is None else hook
    if not hook: return 'no_webhook'
    p=grad_board_payload(s,now); sig=json.dumps([p['embeds'][0]['description'],p['embeds'][0]['fields']],sort_keys=True,ensure_ascii=False); b=s.setdefault('grad_board',{})
    if b.get('id') and b.get('sig')==sig: return 'unchanged'
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: b['sig']=sig; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; b['sig']=sig; return 'posted'
    return 'post_failed'

# --- loop ---------------------------------------------------------------------------------------------------------------------
def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('alerted',{}),('launches',[]),('holders',{}),('trades',[]),('checked',{})): s.setdefault(k,v)
    return s

def save(s, now, path=STATE_PATH):
    cut=(now-dt.timedelta(hours=2)).isoformat()
    s['launches']=[l for l in s['launches'] if l['at']>=cut]
    s['holders']={k:v for k,v in s['holders'].items() if v[-1][0]>=cut}
    s['checked']={k:v for k,v in s['checked'].items() if isinstance(v,dict) and v['at']>=cut}
    s['grads']={k:v for k,v in (s.get('grads') or {}).items() if v['born']>=cut or v.get('again') and not v.get('done')}   # coins on their second looks end by themselves after GRAD_WATCH
    obs=(now-dt.timedelta(hours=WALLET_OBS_HOURS)).isoformat()      # 🛡️ Rug Intel copies these into its own record every hour
    s['wallet_obs']={k:v for k,v in (s.get('wallet_obs') or {}).items() if v['at']>=obs}
    s['wallet_follow']={k:v for k,v in (s.get('wallet_follow') or {}).items() if v['at']>=obs}
    old=int((now-dt.timedelta(hours=6)).timestamp()); s['pumpborn']={k:v for k,v in (s.get('pumpborn') or {}).items() if v>=old}
    MS.prune(s,now)
    if path==STATE_PATH: save_census(now)
    keep=(now-dt.timedelta(days=30)).isoformat()                 # trades are the paper ledger: never pruned
    s['alerted']={k:v for k,v in s['alerted'].items() if v>=keep}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def sleep_between(sec):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

def sell_after_post(s, t, px, now, fetch, clock, post, edit):
    """v2 sell: post 🔴 SELL first, then sell at the price fetched right after the post and edit the post with the result.
    If the post fails the trade is still sold the same way (post_failed is recorded). If the price can't be read the
    trade waits ('selling') and is sold at the next price check."""
    t['signal']={'reason':sell_rule(t,px,now),'price':px,'at':now.isoformat()}
    if fetch:                                                          # 🤖 a real bot sells the moment the rule hits, before the post
        try: B.sell(t,clock(),_bot(fetch))
        except Exception: pass
    msg=payload([signal_embed(t)],sell=t['mint'])                     # pings the role, like a BUY: it's the cue to sell
    got=post_card(HOOK,msg,sell_card(t)) if post is _post_id else None   # 🖼️ picture card (tests pass their own post)
    if got: mid,t['signal']['card']=got
    else: mid=post(msg)
    if GRAD_HOOK: risk_alert(t)                                       # ⚠️ #risk-alerts (stop loss on a members call)
    t['signal']['posted_at']=clock().isoformat()
    if mid: t['signal']['msg']=mid if isinstance(mid,str) else None
    else: t['signal']['post_failed']=True
    t['status']='selling'; s['board_dirty']=True
    after=price_now(fetch,t['pool'])
    if after: complete_sell(s,t,after,clock(),edit,fetch)

RISK_WHO={'username':'Odds & Ends · Risk Alerts','avatar_url':WHO['avatar_url']}

def risk_embed(t):
    """⚠️ #risk-alerts card: the 🎓 graduate call members saw is invalidated (its stop loss hit). Neutral words like gradcard.py
    (no BUY or SELL); links the coin and names the original call (symbol, time and price) so members can find it in #graduates."""
    sig=t['signal']; opened=dt.datetime.fromisoformat(t['opened'])
    when=opened.astimezone(dt.timezone(dt.timedelta(hours=-6))).strftime('%b %d, %I:%M %p').replace(' 0',' ')+' Central'
    return {'title':'⚠️ Invalidated · $%s · stop-loss limit'%t['symbol'][:20],'color':15548997,'url':'https://dexscreener.com/solana/%s'%t['mint'],
            'description':'The 🎓 Graduates call on **$%s** (called %s at %s) fell to its stop-loss limit: now **%s** (%s).\n'
                          'The call no longer holds. Its result is in #graduates.'%(
                t['symbol'][:20],when,price(t['entry']),price(sig['price']),_pct(sig['price']/t['entry']-1)),
            'footer':{'text':'Research only · not advice'},'timestamp':sig['at']}

def risk_alert(t, post=None):
    """Post one ⚠️ #risk-alerts card when a live 🎓 graduate trade (the alert members saw) sells at its stop loss. Once per
    trade, never raises; nothing without DISCORD_RISK_ALERTS_WEBHOOK. Changes no trade or sell rule."""
    if (not RISK_HOOK or strategy_of(t)!='graduate' or t.get('practice') or t.get('risk_posted')
            or (t.get('signal') or {}).get('reason')!='stop_loss'): return None
    try: mid=(post or post_message)(RISK_HOOK,{**RISK_WHO,'allowed_mentions':{'parse':[]},'embeds':[risk_embed(t)]})
    except Exception: mid=None
    if mid: t['risk_posted']=True
    return mid

BOT_WHO={'username':'Odds & Ends · Bot Dry Run','avatar_url':WHO['avatar_url']}

def bot_post(t, embed, hook=None, post=None):
    """Post a trade's 🤖 dry-run result to the bot channel (once per buy / sell). Never raises."""
    hook=BOT_HOOK if hook is None else hook; d=t.get('dry')
    if not hook or not d: return None
    key='posted_sell' if embed is B.sell_embed else 'posted_buy'
    if d.get(key): return None
    try: mid=(post or post_message)(hook,{**BOT_WHO,'allowed_mentions':{'parse':[]},'embeds':[embed(t)]})
    except Exception: mid=None
    if mid: d[key]=True
    return mid

def update_bot_board(s, now, hook=None, post=post_message, edit=edit_message):
    """Keep the 🤖 channel's scoreboard up to date; edits only when its numbers change."""
    hook=BOT_HOOK if hook is None else hook
    if not hook: return 'no_webhook'
    p={**BOT_WHO,'allowed_mentions':{'parse':[]},'embeds':[B.board_embed(s['trades'],now)]}
    sig=json.dumps(p['embeds'][0]['fields'],sort_keys=True,ensure_ascii=False); b=s.setdefault('bot_board',{})
    if b.get('id') and b.get('sig')==sig: return 'unchanged'
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: b['sig']=sig; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; b['sig']=sig; return 'posted'
    return 'post_failed'

# 🥃 Whisk3y Meme Scanner (Dec 9): the lab board has its own private channel (#🥃┃whisk3y-meme-scanner) when this secret is set;
# without it the board stays in the private radar channel. When it moves, the old board message is deleted.
WHISK3Y_HOOK=os.environ.get('DISCORD_WHISK3Y_SCANNER_WEBHOOK','').strip()
WHISK3Y_WHO={'username':'Odds & Ends · Whisk3y Meme Scanner','avatar_url':WHO['avatar_url']}

def delete_message(hook, mid, opener=urllib.request.urlopen):
    """DELETE an earlier webhook message. True when gone (deleted now or already)."""
    base,q=_split(hook)
    try:
        req=urllib.request.Request(base+'/messages/'+mid+('?'+q if q else ''),headers={'User-Agent':'MemeRadar/1.0'},method='DELETE')
        with opener(req,timeout=20) as r: return 200<=r.status<300
    except urllib.error.HTTPError as e: return e.code==404
    except Exception: return False

def _hook_key(hook): return hook.split('/webhooks/')[-1].split('/')[0] if hook else ''

def update_lab_board(s, now, hook=None, post=post_message, edit=edit_message, delete=delete_message):
    """Keep the 🥃 Whisk3y Meme Scanner board (its own channel, else the private radar channel) up to date; edits only
    when its numbers change."""
    hook=(WHISK3Y_HOOK or HOOK) if hook is None else hook
    if not hook or not any(t.get('lab') for t in s['trades']): return 'no_webhook' if not hook else 'empty'
    b=s.setdefault('lab_board',{})
    if b.get('id') and b.get('hook',_hook_key(HOOK))!=_hook_key(hook):          # moved to a new channel: remove the old board
        old=HOOK if b.get('hook',_hook_key(HOOK))==_hook_key(HOOK) else None
        if old:
            try: delete(old,b['id'])
            except Exception: pass
        b.clear()
    b['hook']=_hook_key(hook)
    p={**(WHISK3Y_WHO if hook==WHISK3Y_HOOK else WHO),'allowed_mentions':{'parse':[]},'embeds':[L.board_embed(s['trades'],now)]}
    sig=json.dumps(p['embeds'][0]['fields'],sort_keys=True,ensure_ascii=False)
    if b.get('id') and b.get('sig')==sig: return 'unchanged'
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: b['sig']=sig; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; b['sig']=sig; return 'posted'
    return 'post_failed'

def _bot(fetch):
    """The bot dry run uses its own fetcher for quotes (it may need a header); tests pass a fake."""
    return None if fetch is get or getattr(fetch,'live',False) else fetch

def complete_sell(s, t, px, at, edit, fetch=None):
    finish_sell(t,px,at); s['board_dirty']=True
    if fetch and B.sell(t,at,_bot(fetch)) and t['dry'].get('sold_at'):
        d=t['dry']
        if 'sell_lead_s' not in d: d['sell_lead_s']=_secs(d['sold_at'],at.isoformat())
        bot_post(t,B.sell_embed)
    mid=t['signal'].get('msg')
    if mid:                                                            # no content key: the ping isn't sent again
        p=payload([sell_embed(t,at,s)],ping=False,sell=t['mint'])
        if edit(mid,with_sell_card(p,t['signal'].get('card'))) is False and t['signal'].get('card'): edit(mid,p)   # card refused: result still lands
    gmid=t['signal'].get('gmsg')
    if gmid and GRAD_HOOK:
        edit_message(GRAD_HOOK,gmid,{**for_members(payload([{'title':'🎓 $%s · RESULT %s'%(t['symbol'][:20],_pct(t['exit']/t['entry']-1)),'color':9807270}],ping=False)),'components':[],'attachments':[]})   # cue posted by the version before gradcard
    member_result(s,t,at,fetch)

def _post_id(p):
    if not HOOK: print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:600]); return True
    return post_message(HOOK,p)

_CENSUS=None
def census_tick(new, trend, now, fetch, log, dry, grads=frozenset()):
    """📋 Log every coin seen and follow the ones worth following (census.py). Live runs only (tests and probes skip it);
    DexScreener is read with the plain fetcher so GeckoTerminal's pacing budget isn't touched. Never raises."""
    global _CENSUS
    if dry or os.environ.get('CENSUS','on')=='off' or _bot(fetch) is not None: return
    try:
        if _CENSUS is None: _CENSUS=CEN.load()
        trending={p['mint'] for p in trend}
        worth=lambda p: big_enough(p) or p['mint'] in trending or p['mint'] in grads
        CEN.see(_CENSUS,new,now,worth,'new'); CEN.see(_CENSUS,trend,now,worth,'trending')
        CEN.follow(_CENSUS,now,get,log)
    except Exception as e: log('census error',type(e).__name__)

def save_census(now):
    if _CENSUS is not None:
        try: CEN.save(_CENSUS,now)
        except Exception as e: print('census save error',type(e).__name__)

def tick(s, now, fetch=None, send=deliver, log=print, dry=False, clock=None, post=None, edit=None, bridge=None):
    """clock() = the time right now (posts happen after the scan's `now`); post(payload) -> message id; edit(id, payload)."""
    fetch=fetch or paced                                               # live: GeckoTerminal calls paced to its free limit
    clock=clock or (lambda: dt.datetime.now(dt.timezone.utc))
    post=post or _post_id; edit=edit or (lambda mid,p: edit_message(HOOK,mid,p))
    inc='?include=base_token'
    new=[]; trend=[]
    for page in (1,2):
        try: new+=pools(fetch(GT+'new_pools'+inc+(',dex' if GRAD_ON else '')+'&page=%d'%page))
        except Exception as e: log('new_pools error',type(e).__name__)
    for d in ('&duration=5m','&duration=1h',''):
        try: trend+=pools(fetch(GT+'trending_pools'+inc+d))
        except Exception as e: log('trending error',type(e).__name__)
    seen={l['mint'] for l in s['launches']}
    for p in new:
        if p['mint'] not in seen: s['launches'].append({'mint':p['mint'],'name':norm_name(p),'at':now.isoformat()}); seen.add(p['mint'])
    def cluster(p):
        n=norm_name(p); recent=(now-dt.timedelta(minutes=30)).isoformat()
        return len({l['mint'] for l in s['launches'] if l['name']==n and n and l['at']>=recent})
    trending={p['pool'] for p in trend}; cands={}
    if GRAD_ON: track_graduates(s,new,now)
    census_tick(new,trend,now,fetch,log,dry,set(s.get('grads') or {}))
    for p in new+trend:
        if p['mint'] in s['alerted'] or not big_enough(p): continue
        if p['born'] and now-p['born']>dt.timedelta(hours=24): continue
        if not name_leader(p,new+trend): continue
        cands.setdefault(p['mint'],p)
    rows=[]; posts=0; lookups=0
    ranked=[]
    for p in cands.values():
        hist=s['holders'].get(p['mint'],[]); ranked.append((score(p,now,trending,cluster(p),0)[0],p))
    ranked.sort(key=lambda x:-x[0])
    quiet=now.hour in QUIET_UTC
    scored=[]; bridge_growth={}
    for _,p in ranked:
        if bridge and not dry: bridge_growth[p['mint']]=bridge.sample(p,now)
        hist=s['holders'].get(p['mint'],[])
        growth=None
        if len(hist)>=2:
            (t0,h0),(t1,h1)=hist[0],hist[-1]
            mins=max(1,(dt.datetime.fromisoformat(t1)-dt.datetime.fromisoformat(t0)).total_seconds()/60); growth=(h1-h0)*15/mins
        sc,parts,age=score(p,now,trending,cluster(p),growth)
        rows.append((sc,p['symbol'],parts)); scored.append((p,sc,parts,age))
    def fresh(m):
        c=s['checked'].get(m); return isinstance(c,dict) and c['at']>(now-dt.timedelta(minutes=10)).isoformat()
    need=[p['mint'] for p,sc,_,_ in scored if sc>=min(ALERT_AT,PRACTICE_AT) and not fresh(p['mint'])][:5]
    got=fetch_all(fetch,[RC%m for m in need])                          # up to 5 safety lookups side by side (was one by one)
    for p,sc,parts,age in scored:
        if sc<min(ALERT_AT,PRACTICE_AT): continue                                       # only safety-check plausible candidates
        if fresh(p['mint']): rep=s['checked'][p['mint']]['rep']
        elif p['mint'] in need:
            rep=got[RC%p['mint']]
            if isinstance(rep,urllib.error.HTTPError): log('rugcheck',rep.code,p['symbol']); continue
            if isinstance(rep,Exception): log('rugcheck error',p['symbol'],type(rep).__name__); continue
            s['checked'][p['mint']]={'at':now.isoformat(),'rep':rep}
        else: continue
        ok,checks,holders=safety(rep,curve=on_curve(p))
        if not holders:
            try: holders=holder_count(fetch(GT_TOKEN%p['mint']))
            except Exception: holders=0
        if holders: s['holders'].setdefault(p['mint'],[]).append((now.isoformat(),holders)); s['holders'][p['mint']]=s['holders'][p['mint']][-20:]
        if dry: log('CHECKED',p['symbol'],sc,'curve' if on_curve(p) else 'liq %d'%p['liq'],'PASS' if ok else 'FAIL',[t for t,good in checks if not good] or '')
        if not ok:
            if not dry: MS.record(s,p,sc,checks,now)                   # 🕳️ data only: never posted or traded
            continue
        if bridge and not dry:
            bridge.offer(p,sc,now,'radar',bridge_growth.get(p['mint']))
        say='ok' if sc<ALERT_AT or quiet or dry else barkeep(p,now,fetch,p['born'].timestamp() if p.get('born') else None,log)
        if say=='wait': continue                                          # no verdict yet: asked again while it stays a candidate
        if sc<ALERT_AT or quiet or say=='skip':                           # near miss, overnight or Barkeep's SKIP: practice trade, never posted
            if sc>=PRACTICE_AT and not any(t['mint']==p['mint'] and t.get('practice') for t in s['trades']):
                open_practice(s,p,now,fetch,clock,score_=sc)
            continue
        if dry: log('WOULD ALERT',p['symbol'],sc,parts,checks); s['alerted'][p['mint']]=now.isoformat(); continue
        quote=early_quote(p,fetch,clock)                                # 🤖 quoted before the post, like a real bot would buy
        if send(HOOK,dict(payload([alert(p,sc,parts,age,checks,holders,cluster(p)),buy_embed(p,now)],buy=p['mint']),_card={'p':p,'sc':sc})):
            s['alerted'][p['mint']]=now.isoformat(); open_after_post(s,p,now,fetch,clock,score_=sc,quote=quote,
                                                                         skip=flagged_holders(top_wallets(rep,p['pool']))); posts+=1
    if GRAD_ON:
        if bridge and not dry: posts+=check_graduates(s,now,fetch,send,log,dry,quiet,clock,bridge=bridge)
        else: posts+=check_graduates(s,now,fetch,send,log,dry,quiet,clock)
    if not dry:
        try: follow_wallet_coins(s,now,fetch,log)
        except Exception as e: log('wallet follow error',type(e).__name__)
    if not dry:
        try: MS.follow(s,now,fetch,pools,GT,inc)
        except Exception as e: log('missed follow error',type(e).__name__)
    # paper trades: refresh prices for open positions (up to 30 pools per call)
    opens=[t for t in s['trades'] if t['status'] in ('open','buying','selling') or L.is_open(t)]   # 🧪 shadows outlive their trade
    for i in range(0,len(opens),30):
        chunk=opens[i:i+30]
        try: px={q['pool']:q['price'] for q in pools(fetch(GT+'pools/multi/'+','.join(t['pool'] for t in chunk)+inc))}
        except Exception as e: log('price error',type(e).__name__); continue
        for t in chunk:
            q=px.get(t['pool'])
            if t['status']!='buying': L.start(t,rate(t)); L.update(t,q,now)   # 🧪 never changes the trade itself
            if t['status']=='closed': continue
            if t['status']=='buying':                                   # v2 buy whose after-post price couldn't be read
                if q: _fill(t,q,now); B.buy(t,now,_bot(fetch)); bot_post(t,B.buy_embed); s['board_dirty']=True
                continue
            if t['status']=='selling':                                  # v2 sell whose after-post price couldn't be read
                if q: complete_sell(s,t,q,now,edit,fetch)
                continue
            if version_of(t)=='v2' and not t.get('practice') and not dry:
                if sell_rule(t,q,now): sell_after_post(s,t,q,now,fetch,clock,post,edit)
                elif q: t['last']=q; refresh_member_call(t,q,now,fetch)
                continue
            ev=update_trade(t,q,now)
            if not ev: continue
            s['board_dirty']=True
            if dry or t.get('practice'): continue
            if t['status']=='closed': send(HOOK,payload([sell_embed(t,now,s)],sell=t['mint']))
            else:                                                      # earlier rules: half out at 2x
                v=value(t)
                send(HOOK,payload([{'title':'📒 $%s · %s'%(t['symbol'],ev),'color':9807270,
                    'description':'$10 paper buy is now worth **$%.2f** (%+.0f%%)\n%s'%(v,(v/STAKE-1)*100,score_line(s))}],ping=False))
    return posts, sorted(rows,key=lambda r:(r[0],r[1]),reverse=True)[:8]

def diagnose():
    now=dt.datetime.now(dt.timezone.utc); inc='?include=base_token'
    mint=os.environ.get('TEST_MINT','')
    for url in ([RC%mint, RC%mint+'/summary', 'https://api.rugcheck.xyz/v1/tokens/%s/report/summary'%mint] if mint else []):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=25) as r: print('RC',r.status,url[-40:],r.read()[:300])
        except urllib.error.HTTPError as e: print('RC',e.code,url[-40:],e.read()[:300])
        except Exception as e: print('RC ERR',url[-40:],type(e).__name__,e)
    if mint: return
    for label,url in (('trending 5m',GT+'trending_pools'+inc+'&duration=5m'),('trending 1h',GT+'trending_pools'+inc+'&duration=1h'),('trending default',GT+'trending_pools'+inc),('new p1',GT+'new_pools'+inc+'&page=1')):
        try: ps=pools(get(url))
        except Exception as e: print(label,'ERROR',e); continue
        print('==',label,len(ps))
        for p in ps[:20]:
            age=(now-p['born']).total_seconds()/3600 if p['born'] else -1
            print('  %-12s age %6.1fh liq %9.0f mc %10.0f vol1h %9.0f buyers %5d buys %5d sells %5d chg1h %6.1f'%(p['symbol'][:12],age,p['liq'],p['mcap'],p['vol_h1'],p['buyers'],p['buys'],p['sells'],p['chg_h1']))
        time.sleep(2.5)

PROBE_FIX_FROM='2026-12-01T10:00:00+00:00'   # probe runs from here until the fix marked coins alerted without posting them

def release_probe_marks(s, since=PROBE_FIX_FROM):
    """One-time repair: forget 'alerted' marks made by probe runs (no live trade was ever opened for the coin), so those
    coins can still be alerted. A real alert always opens a live (non-practice) trade right after the post."""
    posted={t['mint'] for t in s.get('trades',[]) if not t.get('practice')}
    gone=[m for m,at in s['alerted'].items() if at>=since and m not in posted]
    for m in gone: del s['alerted'][m]
    s['probe_marks_released']=True
    return gone

_SYMBOLS={}
# Speed (Dec 9): the feed thread used to read tickers and prices from GeckoTerminal outside the radar's pacing. With many
# smart-wallet trades that used up GeckoTerminal's free 30/min, so the radar's own calls got 429s and slept 6-12 s per retry
# (one 6-hour run logged 2,080), and alerts went out ~1-2.5 min after a coin was spotted. The feed now reads DexScreener
# (free, a much higher limit, already used by the census); GeckoTerminal is kept for the radar's scan.
DEX_TOKENS='https://api.dexscreener.com/tokens/v1/solana/%s'

def dex_pair(mint, fetch=None):
    """The coin's most liquid DexScreener pair (dict) or None. One try: a slow answer must not hold up a feed post."""
    try: pairs=(fetch or (lambda u: get(u,tries=1)))(DEX_TOKENS%mint)
    except Exception: return None
    pairs=[x for x in pairs or [] if isinstance(x,dict) and ((x.get('baseToken') or {}).get('address')==mint)]
    return max(pairs,key=lambda x:num((x.get('liquidity') or {}).get('usd')),default=None)

def feed_price(mint):
    """The coin's USD price now for the 📣 call-check scoreboard: DexScreener, then GeckoTerminal (paced) if DexScreener has
    none. Raises when it can't be read."""
    px=num((dex_pair(mint) or {}).get('priceUsd'))
    if px>0: return px
    return float(paced(GT+'tokens/%s'%mint)['data']['attributes']['price_usd'])

def feed_symbol(mint):
    """The coin's ticker for the smart trades feed (DexScreener, cached; None if it can't be read). Never uses GeckoTerminal."""
    if mint not in _SYMBOLS:
        _SYMBOLS[mint]=((dex_pair(mint) or {}).get('baseToken') or {}).get('symbol')
    return _SYMBOLS[mint]

FEED_LOCK=threading.Lock()                                       # the feed thread and save() never touch the state at the same time

# --- 🪞 copy bot (copybot.py): followed wallets' buys → safety checks → dry-run copy position, posted in #bot-dry-run -------------
COPY_WHO={**CB.WHO,'avatar_url':WHO['avatar_url']}
def copy_post(p):
    if BOT_HOOK: deliver(BOT_HOOK,{**p,'avatar_url':WHO['avatar_url']})

def copy_holders(mint):
    """🛡️ Rug Intel flagged wallets among the coin's top holders right now (RugCheck full report; raises if it can't be read)."""
    return flagged_holders(top_wallets(get(RC_FULL%mint,tries=1),None))

def copy_search(url): return get(url,tries=1)                    # 🧛 DexScreener name search for Shoen's vamp check

def copy_leaders():
    """Wallets the copy bot copies: 🧠 Smart Money (not on-watch), 📌 hand-picked and 🎓 graduated callers (not 🤖 auto ones)."""
    return {a for a,t in SF.wallets().items() if t=='smart'}|set(SF.hand())|set(SF.GRAD)

def copy_swap(s):
    """on_swap for smart_feed.tick (None when the copy bot is off)."""
    if not CB.ON: return None
    def f(w, tier, side, mint, sol, at, sym, sig, lag):
        CB.PAUSED=SF.copybot_paused(s)
        name=SF.pinned().get(w) or ('🧠 '+SF.short(w))
        CB.on_swap(s,w,name,side,mint,sol,at,sym,lag,dt.datetime.now(dt.timezone.utc),copy_leaders(),post=copy_post,holders=copy_holders,search=copy_search)
    return f

def update_copy_board(s, now, hook=None, post=post_message, edit=edit_message):
    """Keep the 🪞 copy bot scoreboard in #bot-dry-run up to date; edits only when its numbers change."""
    hook=BOT_HOOK if hook is None else hook
    if not hook or not CB.ON: return 'no_webhook'
    CB.PAUSED=SF.copybot_paused(s)
    p={**COPY_WHO,'allowed_mentions':{'parse':[]},'embeds':[CB.board_embed(s,now)]}
    sig=json.dumps(p['embeds'][0]['fields'],sort_keys=True,ensure_ascii=False); b=CB.state(s).setdefault('board',{})
    if b.get('id') and b.get('sig')==sig: return 'unchanged'
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: b['sig']=sig; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; b['sig']=sig; return 'posted'
    return 'post_failed'

def update_results_board(s, now, hook=None, post=post_message, edit=edit_message):
    """📌 Followed wallets · results in 🧠 smart-trades: one message, edited in place only when a wallet's numbers change."""
    hook=SF.HOOK if hook is None else hook
    if not hook: return 'no_webhook'
    e=SF.results_embed(s,now); p={**SF.WHO,'allowed_mentions':{'parse':[]},'embeds':[e]}
    sig=e['description']; b=s.setdefault('feed',{}).setdefault('results_board',{})
    if b.get('id') and b.get('sig')==sig: return 'unchanged'
    if b.get('id'):
        r=edit(hook,b['id'],p)
        if r is True: b['sig']=sig; return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(hook,p)
    if mid: b['id']=mid; b['sig']=sig; return 'posted'
    return 'post_failed'

def feed_once(s, now, only=None):
    """only={wallets}: ⚡ a live alert said they just traded; read just those (their trades and 📣 sell cards) and return.
    🧠 smart trades, 📰 pump feed and 📣 call check: one look. Runs on its own thread (feed_loop), not after the radar scan,
    so a slow scan (GeckoTerminal waits) can't hold trades and calls back. Touches only s['feed'], s['calls'] and s['squads']."""
    if CALLS.HOOK:                                              # 🤖 top Pump.fun callers, refreshed daily
        try: SF.AUTO=CALLS.refresh_auto(s,now,CALLS.pump_get,keep=set(SF.PINNED)); SF.GRAD=dict(CALLS.state(s)['grad'])
        except Exception as e: print('leaderboard error',type(e).__name__)
    call_send=(lambda p: deliver(CALLS.HOOK,p)) if CALLS.HOOK else None
    if only is not None:
        pinned=(lambda w,n,side,m,sol,at,sym,sig,toks=None: CALLS.on_swap(s,w,n,side,m,sol,at,sym,sig,call_send,toks)) if call_send else None
        try: SF.tick(s,now,lambda p: deliver(SF.HOOK,p),symbol_of=feed_symbol,on_pinned=pinned,only=only,on_swap=copy_swap(s))
        except Exception as e: print('live feed error',type(e).__name__)
        return
    pinned=(lambda w,n,side,m,sol,at,sym,sig,toks=None: CALLS.on_swap(s,w,n,side,m,sol,at,sym,sig,call_send,toks)) if call_send else None
    try: SF.tick(s,now,lambda p: deliver(SF.HOOK,p),symbol_of=feed_symbol,on_pinned=pinned,on_swap=copy_swap(s))
    except Exception as e: print('smart feed error',type(e).__name__)
    if CB.ON:                                                   # 🪞 copy bot: re-quote open copies, sell on +50% / −30% / 24h
        try: CB.check(s,now,post=copy_post)
        except Exception as e: print('copy bot check error',type(e).__name__)
    if PF.HOOK:                                                 # 📰 followed callers' Pump.fun posts (private)
        try: PF.tick(s,now,SF.pinned(),CALLS.pump_get,lambda p: deliver(PF.HOOK,p),symbol_of=feed_symbol,
                     tag_of=lambda w: '📌' if w in SF.PINNED else '🎓' if w in SF.GRAD else '🤖')
        except Exception as e: print('pump feed error',type(e).__name__)
    if call_send:
        try: CALLS.check_calls(s,now,SF.pinned(),CALLS.pump_get,call_send,symbol_of=feed_symbol,price_of=feed_price,
                          post=lambda p: post_message(CALLS.HOOK,p),edit=lambda mid,p: edit_message(CALLS.HOOK,mid,p))
        except Exception as e: print('call check error',type(e).__name__)
    try: SQ.tick(s,now)                                          # squads: paper record only, never posts
    except Exception as e: print('squad error',type(e).__name__)

LIVE_GAP=float(os.environ.get('LIVE_GAP_SECONDS','3') or 3)   # a wallet is re-read on live alerts at most this often

def feed_loop(s, stop, every=None, woke=None, clock=time.monotonic, gap=None):
    """A full look every `every` seconds (default FEED_EVERY) until `stop` is set, independent of the radar's scan. Between
    looks, wallets put on `woke` (a queue.Queue fed by ⚡ live.py) are read straight away, within a second or two.
    A wallet is read at most once every `gap` seconds (LIVE_GAP): extra alerts in between are folded into one read, so one
    very busy wallet (dozens of transactions a minute) can't flood the RPC and hold up everyone else's trades (2026-12-10)."""
    every=SF.FEED_EVERY if every is None else every
    gap=LIVE_GAP if gap is None else gap
    woke=woke if woke is not None else queue.Queue()
    nxt=0.0; last={}; due={}
    def want(w):
        t=max(clock(),last.get(w,float('-inf'))+gap)
        if w not in due or t<due[w]: due[w]=t
    while not stop.is_set():
        if clock()>=nxt:
            with FEED_LOCK:
                try: feed_once(s,dt.datetime.now(dt.timezone.utc))
                except Exception as e: print('feed loop error',type(e).__name__)
            nxt=clock()+every
        soon=min([nxt]+list(due.values()))
        try:
            want(woke.get(timeout=max(0.01,min(1.0,soon-clock()))))
            time.sleep(0.3)                                        # let a burst of alerts gather, then read them together
        except queue.Empty: pass
        while True:
            try: want(woke.get_nowait())
            except queue.Empty: break
        now_=clock(); only={w for w,t in due.items() if t<=now_}
        if not only: continue
        for w in only: due.pop(w,None); last[w]=now_
        with FEED_LOCK:
            try: feed_once(s,dt.datetime.now(dt.timezone.utc),only=only)
            except Exception as e: print('feed loop error',type(e).__name__)

def main():
    mode=os.environ.get('MODE','run'); dry=mode=='probe'
    if mode=='diagnose': diagnose(); return
    minutes=int(os.environ.get('PROBE_MINUTES','12')) if dry else MAX_MINUTES
    s=load(); start=time.time(); total=0; first=True; last_pub=start
    stop=threading.Event(); feeder=None
    if not dry and SPD.HOOK: SPD.SEND=lambda p: deliver(SPD.HOOK,p)    # ⏱️ live timing lines in speed-check
    if not dry and SF.HOOK:                                           # 🧠/📣 feed on its own fast loop (see feed_loop)
        woke=queue.Queue()
        feeder=threading.Thread(target=feed_loop,args=(s,stop),kwargs={'woke':woke},daemon=True); feeder.start()
        if os.environ.get('LIVE','on').lower()!='off':                  # ⚡ live alerts; LIVE=off falls back to the 15 s look only
            threading.Thread(target=LIVE.run,args=(lambda: set(SF.wallets()),woke.put,stop),daemon=True).start()
    if not dry and not s.get('probe_marks_released'): print('released probe marks:',len(release_probe_marks(s)))
    bridge=UB.from_env() if not dry else None
    keep=(lambda s_,t_: None) if dry else save    # probe = look only: never writes state (no alerted marks, no trades)
    try:
        while True:
            now=dt.datetime.now(dt.timezone.utc)
            n,top=tick(s,now,dry=dry,bridge=bridge) if bridge else tick(s,now,dry=dry); total+=n
            if not dry: update_board(s,now,force=first)                # refresh once per run, then whenever a trade opens or closes
            if not dry and GRAD_HOOK: update_grad_board(s,now)
            if not dry and BOT_HOOK: update_bot_board(s,now)
            if not dry and BOT_HOOK and SF.HOOK:                          # 🪞 copy bot scoreboard (#bot-dry-run)
                with FEED_LOCK:
                    try: update_copy_board(s,now)
                    except Exception as e: print('copy board error',type(e).__name__)
            if not dry and SF.HOOK:                                       # 📌 followed wallets' results (🧠 smart-trades)
                with FEED_LOCK:
                    try: update_results_board(s,now)
                    except Exception as e: print('results board error',type(e).__name__)
            if not dry: update_lab_board(s,now)                            # 🧪 private radar channel only
            if not dry: shoen_sync(s,now)                                  # 🥃 Grads + Shoen practice channel (test lab)
            if not dry and SF.HOOK:                                       # ⏱️ daily speed report (⏱️ speed-check; testing lab until it exists)
                with FEED_LOCK:
                    try: SPD.daily(s,now,lambda p: deliver(SPD.HOOK or HOOK,p),who=SPD.WHO)
                    except Exception as e: print('speed report error',type(e).__name__)
            if bridge:
                try: bridge.flush()
                except Exception: print('ultimate bridge: unexpected delivery error')
            first=False
            if dry: print(now.strftime('%H:%M'),'top:',[(sc,sym,parts) for sc,sym,parts in top[:5]])
            if (time.time()-start)/60>=minutes: break
            with FEED_LOCK: keep(s,now)
            if not dry and publish_due(last_pub,time.time()): publish(); last_pub=time.time()   # file is saved; publish reads only the file
            time.sleep(POLL)
    finally:
        stop.set()
        if feeder: feeder.join(timeout=90)
        with FEED_LOCK: keep(s,dt.datetime.now(dt.timezone.utc))
    print('speed: scan every %ds · GeckoTerminal pacing waited %.0fs · rate-limited (429) answers: %s · waited after 429s %.0fs · GeckoTerminal pace %d/min (lowest %d) · Solana RPC 429s: %d'
          %(POLL,GT_PACE.waited,RATE_LIMITED or 'none',RETRY_WAITED[0],GT_PACE.per_min,GT_PACE.low,SF.PACE.limited))
    print(json.dumps({'alerts':total,'record':record(s),'practice':record(s,practice=True),'scoreboard':scoreboard(s),'missed':MS.summary(s),'census':CEN.summary(_CENSUS) if _CENSUS else None}))
if __name__=='__main__': main()
