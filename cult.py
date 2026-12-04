"""🛕 Cult coins v2: Murad Mahmudov's "memecoin supercycle" checklist as a daily scanner, with simulated buy-and-hold trades.

Murad's idea: a meme coin's value is mostly its social premium (a loyal community that markets the coin for free), so he
skips fresh launches and only buys coins that have proven they have a cult. This scanner runs his checklist once a day on
Solana's busiest pools, a seed list of older meme coins and every meme coin it has seen before (owner, 2026-12-03).

THE SCREEN (all must pass)
  - Age: at least MIN_AGE_DAYS (180) of price history
  - Multiple crashes: at least MIN_CRASHES (2) separate falls of CRASH (70%)+ from a peak. A crash ends when the price gets back
    to RESET (2x) its low; a new crash is counted from the next peak. Crashes are remembered, so ones older than the 365 days
    of history CoinGecko gives free stay counted
  - Months at a low value: at least MIN_LOW_DAYS (90) days with market cap under LOW_MCAP ($15M), so ordinary buyers could
    build positions
  - Size: market cap WATCH_MIN-WATCH_MAX ($3M-$50M), liquidity at least MIN_LIQ ($150K)
  - Spread-out ownership (RugCheck's top 20 wallets, leaving out pools, exchanges and other labelled accounts, plus any wallet
    that is a top holder of 3+ of the coins checked that day, which is how exchange wallets look): top 10 hold at most
    MAX_TOP10 (30%), HHI concentration score at most MAX_HHI (150; 10,000 = one wallet owns everything), linked insider wallets
    (RugCheck's wallet-network map, the free stand-in for Bubblemaps) hold at most MAX_CLUSTER (5%)
  - Safe contract: mint and freeze revoked, no RugCheck danger other than LP warnings
  - Community still alive: median daily volume at least MIN_VOL ($25K) on 25+ of the last 30 days, MIN_HOLDERS (5,000)+ holders

THE BUY TRIGGER (after the screen)
  - Market cap in Murad's entry range BUY_MIN-BUY_MAX ($5M-$20M)
  - Rising floor: holders up MIN_GROWTH (5%)+ over 30 days (needs GROWTH_SPAN (21)+ days of the daily holder counts this
    scanner records) while the price is flat or falling: up no more than MAX_RISE_30D (20%) in 30 days

NOT MEASURED (no free data): the number of wallets holding $1K+ and $10K+ (total holder growth stands in for it), daily
engagement on X, and whether the meme has mainstream appeal and a "delusional" mission. Buy alerts show the coin's X and
website and leave the mission call to the reader.

Paper trades (v2): a simulated $10 buy when the trigger first hits, plus COST per side; no stop loss and no swing trading
("stop trading"); checked at 30, 90 and 180 days, sold after HOLD_DAYS (365). SOL's price is stored at every step, so each trade
is compared with simply holding SOL. v1 trades (if any) finish under their own 90-day rule. PAPER ONLY: no wallet, keys or order
code, and a test fails if any is added. High risk, research only. Not advice.
"""
import datetime as dt, json, math, os, re, statistics, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
import radar as R

GT=R.GT
RC=R.RC_FULL                                           # full report: top holders, labelled accounts, insider wallet networks
CG='https://api.coingecko.com/api/v3/coins/%s/market_chart?vs_currency=usd&days=365&interval=daily'
SOL='So11111111111111111111111111111111111111112'
CENTRAL=ZoneInfo('America/Chicago')
STATE_PATH=Path(os.environ.get('CULT_STATE_PATH','.state/cult.json'))
HOOK=(os.environ.get('DISCORD_CULT_WEBHOOK','') or os.environ.get('DISCORD_WEBHOOK_URL','')).strip()   # own channel, else the radar's private one
WHO={'username':'Odds & Ends · Cult Coins','avatar_url':R.WHO['avatar_url']}

def env(name, default): return float(os.environ.get(name,'') or default)
MIN_AGE_DAYS=env('CULT_MIN_AGE_DAYS',180)
MIN_CRASHES=int(env('CULT_MIN_CRASHES',2)); CRASH=env('CULT_CRASH',0.70); RESET=env('CULT_RESET',2.0)
LOW_MCAP=env('CULT_LOW_MCAP',15e6); MIN_LOW_DAYS=env('CULT_MIN_LOW_DAYS',90)
WATCH_MIN=env('CULT_WATCH_MIN',3e6); WATCH_MAX=env('CULT_WATCH_MAX',5e7)
BUY_MIN=env('CULT_BUY_MIN',5e6); BUY_MAX=env('CULT_BUY_MAX',2e7)
MIN_LIQ=env('CULT_MIN_LIQUIDITY',1.5e5)
MAX_TOP10=env('CULT_MAX_TOP10',30); MAX_HHI=env('CULT_MAX_HHI',150); MAX_CLUSTER=env('CULT_MAX_CLUSTER',5)
EXCHANGE_COINS=3                                      # a wallet among the top holders of this many coins counts as an exchange
MIN_VOL=env('CULT_MIN_VOLUME',2.5e4); MIN_VOL_DAYS=25
MIN_HOLDERS=env('CULT_MIN_HOLDERS',5000)
MIN_GROWTH=env('CULT_MIN_GROWTH',0.05); GROWTH_SPAN=int(env('CULT_GROWTH_SPAN',21)); MAX_RISE_30D=env('CULT_MAX_RISE_30D',0.20)
PAGES=int(env('CULT_PAGES',10))                       # 20 pools per page, busiest first
STAKE=10.0
COST=env('CULT_TRADE_COST',0.015)                     # per side: fee + slippage on a $10 buy in a small pool
HOLD_DAYS=int(env('CULT_HOLD_DAYS',365)); MARKS=(30,90,180)
MAX_NEW=int(env('CULT_MAX_NEW',5))                    # new paper buys per day
VERSION='v2'
VERSION_TEXT="Murad's checklist: buy when a screened coin's holders climb while its price is flat, hold a year, no stop loss"
PAUSE=2.2                                             # seconds between GeckoTerminal calls (free tier: 30 a minute)
CG_PAUSE=6.5                                          # CoinGecko's free API allows only a few calls a minute

def pause(sec=PAUSE):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

# --- data --------------------------------------------------------------------------------------------------------------------
def discover(fetch, pages=PAGES, log=print):
    """Base tokens of Solana's busiest pools, by 24 h volume, then by trade count. {mint: pool row (from radar.pools)}."""
    found={}
    for sort in ('h24_volume_usd_desc','h24_tx_count_desc'):
        for page in range(1,pages+1):
            try: rows=R.pools(fetch(GT+'pools?include=base_token&sort=%s&page=%d'%(sort,page)))
            except Exception as e: log('pools error',sort,page,type(e).__name__); rows=[]
            finally: pause()
            for p in rows:
                if p['mint'] not in found or p['liq']>found[p['mint']]['liq']: found[p['mint']]=p
            if not rows: break
    return found

def token_rows(payload):
    """GeckoTerminal tokens/multi -> {mint: {'mcap','liq','price','symbol','name','top_pool'}}."""
    out={}
    for t in payload.get('data',[]):
        a=t.get('attributes',{}); top=(((t.get('relationships') or {}).get('top_pools') or {}).get('data') or [])
        out[a.get('address')]={'mcap':R.num(a.get('market_cap_usd')) or R.num(a.get('fdv_usd')),'liq':R.num(a.get('total_reserve_in_usd')),
                               'price':R.num(a.get('price_usd')),'symbol':a.get('symbol') or '?','name':a.get('name') or '',
                               'top_pool':(top[0].get('id') or '').split('_',1)[-1] if top else None}
    return out

def info_of(payload):
    """GeckoTerminal token info: categories, holders (count, top 10 share), authorities and socials."""
    a=((payload or {}).get('data') or {}).get('attributes') or {}
    h=a.get('holders') or {}; dist=h.get('distribution_percentage') or {}
    return {'categories':[c for c in (a.get('categories') or []) if isinstance(c,str)],'holders':int(R.num(h.get('count'))),
            'top10':R.num(dist.get('top_10')) if dist.get('top_10') is not None else None,
            'mint_authority':a.get('mint_authority'),'freeze_authority':a.get('freeze_authority'),
            'twitter_handle':a.get('twitter_handle'),'telegram_handle':a.get('telegram_handle'),'websites':a.get('websites') or [],
            'coingecko_id':a.get('coingecko_coin_id')}

# GeckoTerminal tags coins by theme ('Dog', 'Cat', 'Murad Picks'...), never plainly 'meme'. A coin counts as a meme coin when a tag
# contains one of these words; coins with no tags or only other tags (DeFi, stablecoins, staking...) are skipped.
MEME_WORDS=('meme','dog','cat','frog','animal','murad','pepe','wojak','chill','bonk','celebrit','politic','culture','pump.fun','pumpfun',
            'character','monkey','ape','parody','troll','anime','mascot','with something','bear','bull','duck','hippo','penguin',
            'inu','pump fun','urban dictionary','ai agent','nmurad','terminal of truths')
NOT_MEME=('stable','staking','lst','wrapped','bridged','defi','exchange','lending','oracle','infrastructure','layer','tokenized','rwa','yield','dex')

def is_meme(info):
    tags=' | '.join(c.lower() for c in info['categories'])
    has=lambda words: any(re.search(r'(^|[^a-z])'+re.escape(w),tags) for w in words)     # word starts: 'cat' is not in 'application'
    return has(MEME_WORDS) and not has(NOT_MEME)

# Well-known older Solana meme coins, checked every day besides the busiest pools, whatever their tags (a wrong or dead address is
# simply skipped). BOME (tagged 'Archives') is the reason seeds skip the tag check.
SEEDS=('DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263','EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm','7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr',
       'MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5','63LfDmNb3MQ8mw9MtZ2To9bEA2M71kZUUGq5tiJxcqj9','J3NKxxXZcnNiMjKw9hYb2K4LUxgwB6t1FtPtQVsv3KFr',
       '5mbK36SZ7J19An8jFochhQS4of8g6BwUjbeCSxBSoWdp','6ogzHhzdrQr9Pgv6hZ2MNze7UrzBMAFyBBWUYp1Fhitx','Df6yfrKC8kZE3KNkrHERKzAetSxbrWeniQfyJY4Jpump',
       '9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump','2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump','CzLSujWBLFsSjncfkh59rUFqvafWcY5tzedWJSuypump',
       'ED5nyyWEzpPPiWimP8vYm7sD7TD3LAt3Q3gRTWHzPJBY','ukHH6c7mMyiWCf1b9pnWe25TSpkDDt3H5pQZgZ74J82','7BgBvyjrZX1YKz4oh9mjb8ZScatkkwb8DzFx7LoiVkM3',
       'HhJpBhRRn4g56VsyLuT8DL5Bv31HkXqsrahTTUCZeZg4','5z3EqYQo9HiCEs3R84RCDMu2n7anpDMxRhdK8PSWmrRC','WENWENvqqNya429ubCdR81ZmD69brwQaaBYY6p3LCpk',
       '3S8qX1MsMqRbiwKg2cQyx7nis1oHMgaCuc9c4VfvVdPN','3B5wuUrMEi5yATD7on46hKfej3pfmd7t1RKgrsN3pump','8Ki8DpuWNxu9VsS3kQbarsCWMcFGWkzzA8pUPto9zBd5',
       '8x5VqbHA8D7NkD52uNuS5nnt3PwA8pLD34ymskeSo2Wn','HeLp6NuQkmYB4pYWo2zYs22mESHXPQYzXbB8n4V98jwC','25hAyBQfoDhfWx9ay6rarbgvWGwDdNqcHsXS3jQ3mTDJ')

def series_cg(payload, supply):
    """CoinGecko market_chart -> [(ts, price, mcap, volume)] oldest first. Missing market caps come from price x supply."""
    try: prices=payload['prices']
    except (KeyError,TypeError): return []
    caps={int(t//1000):R.num(v) for t,v in payload.get('market_caps') or []}; vols={int(t//1000):R.num(v) for t,v in payload.get('total_volumes') or []}
    out=[]
    for t,p in prices:
        ts=int(t//1000); p=R.num(p)
        if p>0: out.append((ts,p,caps.get(ts) or p*supply,vols.get(ts,0.0)))
    return sorted(out)

def series_gt(ohlcv, supply):
    """GeckoTerminal daily candles (about 7 months free) -> [(ts, close, close x supply, volume)] oldest first."""
    try: rows=ohlcv['data']['attributes']['ohlcv_list']
    except (KeyError,TypeError): return []
    return sorted((int(r[0]),R.num(r[4]),R.num(r[4])*supply,R.num(r[5])) for r in rows if R.num(r[4])>0)

def crashes_in(closes, dates):
    """Separate falls of CRASH+ from a running peak. One ends when the price reaches RESET x its low; the last may be ongoing.
    Returns [[peak date, low date, depth]]."""
    out=[]; peak=closes[0]; pi=0; low=None; li=0
    for i,c in enumerate(closes):
        if low is None:
            if c>peak: peak=c; pi=i
            elif c<=peak*(1-CRASH): low=c; li=i
        else:
            if c<low: low=c; li=i
            elif c>=low*RESET: out.append([dates[pi],dates[li],round(1-low/peak,3)]); peak=c; pi=i; low=None
    if low is not None: out.append([dates[pi],dates[li],round(1-low/peak,3)])
    return out

def analyze(series, now):
    """Facts from a daily series [(ts, price, mcap, volume)]."""
    if not series: return None
    closes=[r[1] for r in series]; dates=[dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date().isoformat() for r in series]
    last30=series[-30:]; vols=[r[3] for r in last30]
    back=closes[-31] if len(closes)>30 else closes[0]
    return {'days':(now-dt.datetime.fromtimestamp(series[0][0],dt.timezone.utc)).days,'crashes':crashes_in(closes,dates),
            'low_days':sum(1 for r in series if 0<r[2]<LOW_MCAP),'ath':max(closes),'from_ath':round(closes[-1]/max(closes)-1,4),
            'chg30':round(closes[-1]/back-1,4) if back else 0.0,'vol_median':statistics.median(vols) if vols else 0.0,
            'vol_days':sum(1 for v in vols if v>=1000),'last':closes[-1]}

def remember_crashes(s, mint, found):
    """Merge today's crashes into the stored list (overlapping ones are the same crash). Returns the full list."""
    log=s.setdefault('crashes',{}).setdefault(mint,[])
    for peak,low,depth in found:
        same=[c for c in log if not (low<c[0] or peak>c[1])]
        if same: c=same[0]; c[0]=min(c[0],peak); c[1]=max(c[1],low) if depth>=c[2] else c[1]; c[2]=max(c[2],depth)
        else: log.append([peak,low,depth])
    log.sort(); return log

def holder_growth(hist, now, days=30, span=7):
    """Holder growth over about `days` (None until `span`+ days are recorded). hist = [[YYYY-MM-DD, count], ...]."""
    if len(hist)<2: return None
    first=dt.date.fromisoformat(hist[0][0])
    if (now.date()-first).days<span or not hist[0][1]: return None
    old=next((c for d,c in hist if (now.date()-dt.date.fromisoformat(d)).days<=days),hist[0][1])
    return round(hist[-1][1]/old-1,4) if old else None

def exchange_wallets(reports, n=EXCHANGE_COINS):
    """Owners among the top 20 holders of n+ different coins: exchange and custody wallets, not believers."""
    seen={}
    for rc in reports:
        for o in {h.get('owner') for h in (rc or {}).get('topHolders') or [] if h.get('owner')}: seen[o]=seen.get(o,0)+1
    return {o for o,k in seen.items() if k>=n}

def distribution(rc, skip=()):
    """Ownership from a RugCheck full report, leaving out pools, exchanges and labelled accounts. None without data."""
    tops=(rc or {}).get('topHolders') or []
    if not tops: return None
    known=set((rc.get('knownAccounts') or {}).keys())|set(skip)
    real=[h for h in tops if h.get('owner') not in known and h.get('address') not in known]
    pcts=[R.num(h.get('pct')) for h in real]
    supply=R.num((rc.get('token') or {}).get('supply'))
    nets=[100*R.num(n.get('currentHolding'))/supply for n in rc.get('insiderNetworks') or [] if supply]
    nets=[p for p in nets if 0<=p<=100]                 # RugCheck's numbers are sometimes off; impossible shares are ignored
    flagged=sum(R.num(h.get('pct')) for h in real if h.get('insider'))
    return {'top10':round(sum(pcts[:10]),1),'hhi':round(sum(p*p for p in pcts[:20])),'cluster':round(max(flagged,sum(nets)),1),
            'left_out':len(tops)-len(real)}

# --- the checklist ------------------------------------------------------------------------------------------------------------
def judge(tok, info, a, dist, rc, crashes, growth=None, growth_days=0):
    """Returns {'ok' (screen passed), 'checks', 'trigger' (buy), 'trig' (trigger checks), 'score' 0-100, 'parts'}."""
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    deep=[c for c in crashes if c[2]>=CRASH]
    add(a and a['days']>=MIN_AGE_DAYS,'Age %s'%('%d days'%a['days'] if a else 'unknown'))
    add(len(deep)>=MIN_CRASHES,'%d crash%s of %d%%+%s'%(len(deep),'' if len(deep)==1 else 'es',CRASH*100,
        ' (%s)'%', '.join('−%.0f%%'%(100*c[2]) for c in deep[-3:]) if deep else ''))
    add(a and a['low_days']>=MIN_LOW_DAYS,'%s days under %s'%(a['low_days'] if a else '?',R.usd(LOW_MCAP)))
    add(WATCH_MIN<=tok['mcap']<=WATCH_MAX,'Market cap %s'%R.usd(tok['mcap']))
    add(tok['liq']>=MIN_LIQ,'Liquidity %s'%R.usd(tok['liq']))
    if dist:
        add(dist['top10']<=MAX_TOP10,'Top 10 real wallets %.0f%%'%dist['top10'])
        add(dist['hhi']<=MAX_HHI,'HHI %d'%dist['hhi'])
        add(dist['cluster']<=MAX_CLUSTER,'Linked wallets %.1f%%'%dist['cluster'])
    else: add(False,'Holder map unavailable')
    auth=info['mint_authority']=='no' and info['freeze_authority']=='no' and not (rc or {}).get('mintAuthority') and not (rc or {}).get('freezeAuthority')
    add(auth,'Mint & freeze revoked' if auth else 'Mint or freeze NOT revoked')
    if rc:
        danger=[r.get('name') for r in (rc.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp' not in (r.get('name') or '').lower()]
        if rc.get('rugged'): danger.insert(0,'flagged as rugged')
        add(not danger,'Danger: '+', '.join(danger[:2]) if danger else 'No RugCheck dangers')
    else: add(False,'RugCheck unavailable')
    add(a and a['vol_median']>=MIN_VOL and a['vol_days']>=MIN_VOL_DAYS,'Daily volume %s (%d/30 days)'%(R.usd(a['vol_median']) if a else '?',a['vol_days'] if a else 0))
    add(info['holders']>=MIN_HOLDERS,'%s holders'%f"{info['holders']:,}")
    ok=all(c[1] for c in checks)
    trig=[('Market cap in the %s–%s entry range'%(R.usd(BUY_MIN),R.usd(BUY_MAX)),BUY_MIN<=tok['mcap']<=BUY_MAX)]
    if growth is None: trig.append(('Holder trend: %d of %d days recorded'%(growth_days,GROWTH_SPAN),False))
    else: trig.append(('Holders %+.1f%% in 30 days'%(100*growth),growth>=MIN_GROWTH))
    trig.append(('Price %s in 30 days'%R._pct(a['chg30'] if a else None),bool(a) and a['chg30']<=MAX_RISE_30D))
    parts={'crashes':15*min(3,len(deep))/3,'low':R.scale(a['low_days'] if a else 0,30,180,15),
           'holders':R.scale(math.log10(max(1,info['holders'])),3.5,5,20),'growth':R.scale(growth or 0,0,0.15,20),
           'spread':R.scale(MAX_HHI-(dist['hhi'] if dist else MAX_HHI),0,MAX_HHI,10),
           'volume':R.scale((a['vol_median']/tok['mcap']) if a and tok['mcap'] else 0,0.002,0.03,10),'socials':R.socials_of(info)[0]}
    total=sum(parts.values())
    if growth is None: total=(total-parts['growth'])*100/80        # no holder trend yet: scale the rest up to 100
    return {'ok':ok,'checks':checks,'trigger':ok and all(t[1] for t in trig),'trig':trig,'score':min(100,round(total)),
            'parts':{k:round(v) for k,v in parts.items()}}

def scan(s, now, fetch=R.get, log=print):
    """Run the checklist on every meme coin found. Rows sorted best first:
    {'mint','symbol','name','ok','trigger','checks','trig','score','parts','tok','info','hist','dist','crashes','growth','pool'}."""
    found=discover(fetch,log=log)
    pre=[m for m,p in found.items() if p['mcap']==0 or WATCH_MIN*0.5<=p['mcap']<=WATCH_MAX*2]
    known=list(SEEDS)+[m for m in s.get('universe',{}) if m not in SEEDS]       # remembered meme coins are re-checked daily
    pre+=[m for m in known if m not in pre]
    log('pools: %d coins, %d to check (%d remembered or seed coins)'%(len(found),len(pre),len(known)))
    toks={}
    for i in range(0,len(pre),30):
        try: toks.update(token_rows(fetch(GT+'tokens/multi/'+','.join(pre[i:i+30])+'?include=top_pools')))
        except Exception as e: log('tokens error',type(e).__name__)
        finally: pause()
    got=[]; skipped={'not meme':0,'no data':0,'size':0}
    for m in pre:
        tok=toks.get(m)
        if not tok: skipped['no data']+=1; continue
        try: info=info_of(fetch(GT+'tokens/%s/info'%m))
        except Exception as e: log('info error',m[:8],type(e).__name__); skipped['no data']+=1; continue
        finally: pause()
        if m not in SEEDS and not is_meme(info): skipped['not meme']+=1; continue
        s.setdefault('universe',{})[m]=tok['symbol']
        if info['holders']:                                          # daily holder count, for the rising-floor trigger
            hs=s.setdefault('holders',{}).setdefault(m,[]); day=now.date().isoformat()
            if hs and hs[-1][0]==day: hs[-1][1]=info['holders']
            else: hs.append([day,info['holders']])
            s['holders'][m]=hs[-400:]
        if not (WATCH_MIN*0.5<=tok['mcap']<=WATCH_MAX*2): skipped['size']+=1; continue
        supply=tok['mcap']/tok['price'] if tok['price'] else 0
        series=[]
        if info.get('coingecko_id'):
            try: series=series_cg(fetch(CG%info['coingecko_id']),supply)
            except Exception as e: log('coingecko',tok['symbol'],getattr(e,'code',type(e).__name__))
            finally: pause(CG_PAUSE)
        pool=tok['top_pool'] or (found.get(m) or {}).get('pool')
        if len(series)<30 and pool:                                  # not on CoinGecko: GeckoTerminal's ~7 months
            try: series=series_gt(fetch(GT+'pools/%s/ohlcv/day?aggregate=1&limit=1000&currency=usd&token=%s'%(pool,m)),supply)
            except Exception as e: log('history error',tok['symbol'],type(e).__name__)
            finally: pause()
        try: rc=fetch(RC%m)
        except Exception as e: log('rugcheck',tok['symbol'],getattr(e,'code',type(e).__name__)); rc=None
        finally: pause(1.5)
        a=analyze(series,now)
        got.append((m,tok,info,a,rc,pool,remember_crashes(s,m,a['crashes']) if a else list(s.get('crashes',{}).get(m,[]))))
    skip=exchange_wallets([g[4] for g in got])
    if skip: log('wallets treated as exchanges (top holders of %d+ coins): %d'%(EXCHANGE_COINS,len(skip)))
    rows=[]
    for m,tok,info,a,rc,pool,crashes in got:
        hs=s.get('holders',{}).get(m,[]); gdays=(now.date()-dt.date.fromisoformat(hs[0][0])).days if hs else 0
        growth=holder_growth(hs,now,span=GROWTH_SPAN)
        dist=distribution(rc,skip)
        j=judge(tok,info,a,dist,rc,crashes,growth,gdays)
        rows.append({'mint':m,'symbol':tok['symbol'],'name':tok['name'],**j,'tok':tok,'pool':pool,'dist':dist,'crashes':crashes,'growth':growth,'hist':a,
                     'info':{k:info[k] for k in ('holders','top10','categories','twitter_handle','telegram_handle','websites')}})
    log('meme coins checked: %d · skipped: %s'%(len(rows),skipped))
    rows.sort(key=lambda r:(r['trigger'],r['ok'],sum(c[1] for c in r['checks']),r['score']),reverse=True)
    return rows

# --- paper trades (simulated only) ---------------------------------------------------------------------------------------------
def sol_price(fetch):
    try:
        a=((fetch(GT+'simple/networks/solana/token_price/'+SOL).get('data') or {}).get('attributes') or {}).get('token_prices') or {}
        return R.num(a.get(SOL))
    except Exception: return 0.0

def open_trade(s, row, now, sol):
    px=row['tok']['price'] or (row['hist'] or {}).get('last') or 0
    if not px or not row['pool']: return None
    fill=px*(1+COST)
    t={'mint':row['mint'],'symbol':row['symbol'],'pool':row['pool'],'opened':now.isoformat(),'entry':px,'fill':fill,'units':STAKE/fill,
       'sol_entry':sol,'score':row['score'],'mcap':row['tok']['mcap'],'version':VERSION,'cost':COST,'hold_days':HOLD_DAYS,
       'status':'open','last':px,'low':px,'marks':{}}
    s.setdefault('trades',[]).append(t); return t

def worth(t, px=None):
    px=t.get('exit') if t['status']=='closed' else (px or t['last'])
    return t['units']*px*(1-t['cost'])

def ret(t, px=None): return worth(t,px)/STAKE-1
def sol_ret(t, sol): return (sol/t['sol_entry']-1) if sol and t.get('sol_entry') else None
def hold_of(t): return t.get('hold_days',90)                      # v1 trades: 90 days

def update_trades(s, now, fetch, sol, log=print):
    """Refresh prices; check at 30/90/180 days, sell when the hold ends. Returns [(event, trade, days)] for Discord."""
    opens=[t for t in s.get('trades',[]) if t['status']=='open']; events=[]
    for i in range(0,len(opens),30):
        chunk=opens[i:i+30]
        try: px={q['pool']:q['price'] for q in R.pools(fetch(GT+'pools/multi/'+','.join(t['pool'] for t in chunk)+'?include=base_token'))}
        except Exception as e: log('price error',type(e).__name__); continue
        finally: pause()
        for t in chunk:
            q=px.get(t['pool'])
            if not q: continue
            t['last']=q; t['low']=min(t.get('low') or q,q)
            age=(now-dt.datetime.fromisoformat(t['opened'])).days
            if age>=hold_of(t):
                t.update(status='closed',exit=q,closed=now.isoformat(),sol_exit=sol); t['pnl']=round(worth(t)-STAKE,2); events.append(('sell',t,hold_of(t)))
                continue
            for d in MARKS:
                if d<hold_of(t) and age>=d and str(d) not in t['marks']:
                    t['marks'][str(d)]={'price':q,'sol':sol,'at':now.isoformat()}; events.append(('mark',t,d))
    return events

def scoreboard(s, sol=None, version=VERSION):
    ts=[t for t in s.get('trades',[]) if t.get('version')==version]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    rets=[ret(t) for t in closed]
    vs=[ret(t)-sol_ret(t,t.get('sol_exit')) for t in closed if sol_ret(t,t.get('sol_exit')) is not None]
    open_rets=[ret(t) for t in opened]
    open_vs=[ret(t)-sol_ret(t,sol) for t in opened if sol_ret(t,sol) is not None]
    avg=lambda xs: round(sum(xs)/len(xs),4) if xs else None
    return {'version':version,'trades':len(ts),'open':len(opened),'closed':len(closed),'wins':sum(1 for r in rets if r>0),
            'avg_return':avg(rets),'avg_vs_sol':avg(vs),'pnl':round(sum(t['pnl'] for t in closed),2),
            'open_avg_return':avg(open_rets),'open_avg_vs_sol':avg(open_vs),'open_pnl':round(sum(worth(t)-STAKE for t in opened),2)}

# --- Discord ------------------------------------------------------------------------------------------------------------------
def cut(text, n=1024): return text if len(text)<=n else text[:n-1]+'…'

def coin_line(r):
    h=r['hist'] or {}
    return '**$%s** · score %d · MC %s · %s holders · %d crashes survived · %s from peak'%(
        r['symbol'][:16],r['score'],R.usd(r['tok']['mcap']),f"{r['info']['holders']:,}",sum(1 for c in r['crashes'] if c[2]>=CRASH),R._pct(h.get('from_ath')))

def mission_line(r):
    i=r['info']; links=[]
    if i.get('twitter_handle'): links.append('[X @%s](https://x.com/%s)'%(i['twitter_handle'],i['twitter_handle']))
    if i.get('websites'): links.append('[website](%s)'%i['websites'][0])
    return '🧠 **Mission & meme appeal: your call** (not measurable). Is it simple, emotional and big-dreaming? %s'%(' · '.join(links) or 'No socials listed.')

def pick_embed(r, t, now):
    lines=[coin_line(r),
           '**Screen:** '+' · '.join('✅ '+txt for txt,ok in r['checks']),
           '**Trigger:** '+' · '.join(('🎯 ' if ok else '⚠️ ')+txt for txt,ok in r['trig']),
           mission_line(r),
           'Simulated **$10** buy at %s (plus %.1f%% fees/slippage). Buy and hold: no stop loss, checked at 30/90/180 days, sold after %d '
           'days and compared with simply holding SOL.'%(R.price(t['entry']),COST*100,hold_of(t)),
           '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s) · [Bubblemaps](https://v2.bubblemaps.io/map?address=%s&chain=solana)'%(r['pool'],r['mint'],r['mint']),
           '`%s`'%r['mint']]
    return {'title':'🛕 CULT COIN BUY SIGNAL · $%s · paper %s'%(r['symbol'][:20],VERSION),'description':cut('\n'.join(lines),4000),'color':10181046,
            'footer':{'text':'Long-term test of Murad\'s method · most meme coins still go to zero · paper only · not advice'},'timestamp':now.isoformat()}

def event_embed(kind, t, d, sol, now):
    r=ret(t); vs=sol_ret(t,sol); held=(now-dt.datetime.fromisoformat(t['opened'])).days
    title=('📍 %d-day check'%d if kind=='mark' else '🏁 %d-day sell'%d)+' · $%s'%t['symbol'][:20]
    lines=['Bought at %s · now %s after %d days'%(R.price(t['entry']),R.price(t['last'] if kind=='mark' else t['exit']),held),
           '$10 is worth **$%.2f** (%s after fees)%s'%(worth(t),R._pct(r),'' if vs is None else ' · SOL did %s → %s SOL'%(R._pct(vs),'beat' if r>vs else 'lost to'))]
    return {'title':title,'description':'\n'.join(lines),'color':5763719 if r>0 else 15548997,'footer':{'text':'Paper trade only · not advice'},
            'timestamp':now.isoformat()}

def board_payload(s, rows, now, sol):
    b=scoreboard(s,sol); passed=[r for r in rows if r['ok']]
    near=[r for r in rows if not r['ok']][:6]                                 # rows come sorted: fewest misses first
    def miss(r): return '; '.join(t for t,ok in r['checks'] if not ok)
    def wait(r): return '🎯 **BUY TRIGGER**' if r['trigger'] else '⏳ waiting: '+'; '.join(t for t,ok in r['trig'] if not ok)
    fields=[{'name':"✅ Passing Murad's screen today (%d)"%len(passed),'value':cut('\n'.join(coin_line(r)+'\n　'+wait(r) for r in passed[:8]) or '_None today._'),'inline':False}]
    if near: fields.append({'name':'👀 Closest (what they miss)','value':cut('\n'.join('$%s · %s'%(r['symbol'][:16],miss(r)) for r in near)),'inline':False})
    rows_=['**Paper trades:** %d (%d open · %d finished)'%(b['trades'],b['open'],b['closed'])]
    if b['open']: rows_.append('**Open now:** avg %s · vs SOL %s · %s if sold now'%(R._pct(b['open_avg_return']),R._pct(b['open_avg_vs_sol']),R._money(b['open_pnl'])))
    if b['closed']: rows_.append('**Finished:** %d wins · avg %s per trade · vs SOL %s · total %s'%(b['wins'],R._pct(b['avg_return']),R._pct(b['avg_vs_sol']),R._money(b['pnl'])))
    rows_.append('_Buy and hold for %d days: results take a long time._'%HOLD_DAYS)
    fields.append({'name':'📊 Scoreboard · %s'%VERSION,'value':cut('\n'.join(rows_)),'inline':False})
    screen=('%d+ days old · %d+ crashes of %d%%+ · %d+ days under %s · MC %s–%s · liquidity %s+ · top 10 real wallets ≤ %d%% · HHI ≤ %d · '
            'linked wallets ≤ %d%% · mint & freeze revoked · volume %s+/day · %s+ holders'%(MIN_AGE_DAYS,MIN_CRASHES,CRASH*100,MIN_LOW_DAYS,R.usd(LOW_MCAP),
            R.usd(WATCH_MIN),R.usd(WATCH_MAX),R.usd(MIN_LIQ),MAX_TOP10,MAX_HHI,MAX_CLUSTER,R.usd(MIN_VOL),f'{int(MIN_HOLDERS):,}'))
    trigger='MC %s–%s · holders +%d%%+ in 30 days while price is flat or falling (≤ +%d%%)'%(R.usd(BUY_MIN),R.usd(BUY_MAX),MIN_GROWTH*100,MAX_RISE_30D*100)
    desc=('Murad\'s memecoin-supercycle checklist: skip new launches, find coins whose community survived the crashes. **%s.**\n'
          '**Screen:** %s\n**Buy trigger:** %s\n_Not measured (no free data): $1K+/$10K+ wallet counts and X engagement (holder growth stands in), '
          'and the mission/meme appeal, which is your call._'%(VERSION_TEXT,screen,trigger))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🛕 Cult coins · daily watchlist','color':10181046,'description':cut(desc,4000),
            'fields':fields,'timestamp':now.isoformat(),'footer':{'text':'Paper only · high risk · not advice · updates daily'}}]}

def update_board(s, payload, post=None, edit=None):
    if not HOOK: print('[no webhook] board:',json.dumps(payload,ensure_ascii=False)[:800]); return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s.setdefault('board',{})
    if b.get('id'):
        r=edit(b['id'],payload)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(payload)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

# --- run ----------------------------------------------------------------------------------------------------------------------
def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('holders',{}),('trades',[]),('board',{}),('universe',{}),('crashes',{})): s.setdefault(k,v)
    return s

def save(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def run(s, now, fetch=R.get, send=None, log=print, preview=False):
    """One daily pass. preview=True prints the list and posts, buys and saves nothing."""
    rows=scan(s,now,fetch,log); sol=sol_price(fetch)
    for r in rows:
        tag='BUY ' if r['trigger'] else 'PASS' if r['ok'] else 'fail'
        bad=[t for t,ok in r['checks'] if not ok] if not r['ok'] else [t for t,ok in r['trig'] if not ok]
        log('%s %-10s score %3d %s'%(tag,r['symbol'][:10],r['score'],('· missing: '+'; '.join(bad)) if bad else ''),
            '| dist',r['dist'],'| crashes',r['crashes'])
    if preview: return rows,[]
    send=send or (lambda p: R.deliver(HOOK,p))
    for kind,t,d in update_trades(s,now,fetch,sol,log): send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[event_embed(kind,t,d,sol,now)]})
    held={t['mint'] for t in s['trades'] if t['status']=='open'}; new=[]
    for r in [r for r in rows if r['trigger'] and r['mint'] not in held][:MAX_NEW]:
        t=open_trade(s,r,now,sol)
        if t: new.append(t); send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[pick_embed(r,t,now)]})
    s['last_list']=[{'mint':r['mint'],'symbol':r['symbol'],'ok':r['ok'],'trigger':r['trigger'],'score':r['score'],'checks':r['checks'],'trig':r['trig']} for r in rows]
    s['last_run']=now.isoformat()
    update_board(s,board_payload(s,rows,now,sol))
    return rows,new

def summary(s):
    """Published as summary.json on the cult-data branch."""
    return {'version':VERSION,'version_text':VERSION_TEXT,'scoreboard':scoreboard(s),'last_run':s.get('last_run'),
            'passing':[r['symbol'] for r in s.get('last_list',[]) if r['ok']],
            'buy_trigger':[r['symbol'] for r in s.get('last_list',[]) if r.get('trigger')],'paper_only':True}

def ran_today(s, now):
    last=s.get('last_run')
    return bool(last) and dt.datetime.fromisoformat(last).astimezone(CENTRAL).date()==now.astimezone(CENTRAL).date()

def main():
    mode=os.environ.get('MODE','run'); now=dt.datetime.now(dt.timezone.utc); s=load()
    if mode=='run' and ran_today(s,now) and os.environ.get('FORCE','')!='yes':
        print('Already ran today (Central time); nothing to do.'); return
    rows,new=run(s,now,preview=mode=='preview')
    if mode!='preview': save(s)
    print(json.dumps({'checked':len(rows),'passing':[r['symbol'] for r in rows if r['ok']],'buy_trigger':[r['symbol'] for r in rows if r['trigger']],
                      'new_paper_buys':[t['symbol'] for t in new],'scoreboard':scoreboard(s)}))

if __name__=='__main__': main()
