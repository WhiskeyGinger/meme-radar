"""🛕 Cult coins: long-term Solana meme coins that pass the "memecoin supercycle" filters, paper-held for 90 days.

The opposite of the radar: no fresh launches. Once a day it looks at the busiest Solana pools on GeckoTerminal, keeps meme
coins, and checks each one against strict on-chain filters (owner, 2026-12-03):
  - Age: at least MIN_AGE_DAYS (180) of daily price history
  - Survived a crash: fell at least MIN_CRASH (70%) from a peak at some point, and the price now is at least MIN_BOUNCE (1.5x)
    its lowest close after that peak (it didn't die)
  - Size: market cap MIN_MCAP-MAX_MCAP ($5M-$500M), liquidity across all its pools at least MIN_LIQ ($500K)
  - Spread-out ownership: top 10 wallets hold at most MAX_TOP10 (50%). GeckoTerminal counts exchange and pool wallets too, which
    is why BONK, WIF and POPCAT all show 40-45%
  - Safe contract: mint and freeze authority revoked, no RugCheck "danger" other than LP warnings
  - Steady trading: median daily volume over 30 days at least MIN_VOL ($100K), and trading on 25+ of those 30 days
  - Community: at least MIN_HOLDERS (10,000) holders; holder growth is recorded daily and counts in the score once known
Social buzz (posts on X) isn't measured: X's data costs money. Holder counts and listed socials stand in for it.

Paper trades (v1): the first time a coin passes, a simulated $10 buy at the current price plus COST per side. It is held
HOLD_DAYS (90) with no stop loss (the thesis is buy and hold), marked at 30 days and sold at 90. SOL's price is stored at
every step, so each trade is compared with simply holding SOL. PAPER ONLY: no wallet, keys or order code, and a test fails if
any is added. High risk, research only. Not advice.
"""
import datetime as dt, json, math, os, re, statistics, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
import radar as R

GT=R.GT
RC=R.RC
SOL='So11111111111111111111111111111111111111112'
CENTRAL=ZoneInfo('America/Chicago')
STATE_PATH=Path(os.environ.get('CULT_STATE_PATH','.state/cult.json'))
HOOK=(os.environ.get('DISCORD_CULT_WEBHOOK','') or os.environ.get('DISCORD_WEBHOOK_URL','')).strip()   # own channel, else the radar's private one
WHO={'username':'Odds & Ends · Cult Coins','avatar_url':R.WHO['avatar_url']}

def env(name, default): return float(os.environ.get(name,'') or default)
MIN_AGE_DAYS=env('CULT_MIN_AGE_DAYS',180)
MIN_CRASH=env('CULT_MIN_CRASH',0.70)
MIN_BOUNCE=env('CULT_MIN_BOUNCE',1.5)
MIN_MCAP=env('CULT_MIN_MCAP',5e6); MAX_MCAP=env('CULT_MAX_MCAP',5e8)
MIN_LIQ=env('CULT_MIN_LIQUIDITY',5e5)
MAX_TOP10=env('CULT_MAX_TOP10',50)
MIN_VOL=env('CULT_MIN_VOLUME',1e5); MIN_VOL_DAYS=25
MIN_HOLDERS=env('CULT_MIN_HOLDERS',1e4)
PAGES=int(env('CULT_PAGES',10))                       # 20 pools per page, busiest first
STAKE=10.0
COST=env('CULT_TRADE_COST',0.01)                      # per side: fee + slippage on a $10 buy in a deep pool
HOLD_DAYS=90; MARK_DAYS=30
MAX_NEW=int(env('CULT_MAX_NEW',10))                   # new paper buys per day
VERSION='v1'
VERSION_TEXT='buy the first time a coin passes every filter, hold 90 days, no stop loss'
PAUSE=2.2                                             # seconds between GeckoTerminal calls (free tier: 30 a minute)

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
            'twitter_handle':a.get('twitter_handle'),'telegram_handle':a.get('telegram_handle'),'websites':a.get('websites') or []}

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

def history(ohlcv, now):
    """Facts from a pool's daily candles (GeckoTerminal ohlcv_list [ts, o, h, l, c, v], any order)."""
    try: rows=sorted(ohlcv['data']['attributes']['ohlcv_list'],key=lambda r:r[0])
    except (KeyError,TypeError): return None
    rows=[r for r in rows if R.num(r[4])>0]
    if not rows: return None
    closes=[R.num(r[4]) for r in rows]
    peak=closes[0]; peak_at=0; worst=0.0; crash_peak=None
    for i,c in enumerate(closes):                    # deepest fall from a running peak (closes: one-day wicks don't count)
        if c>peak: peak=c; peak_at=i
        dd=1-c/peak
        if dd>worst: worst=dd; crash_peak=peak_at
    low=min(closes[crash_peak:]) if crash_peak is not None else closes[-1]
    last30=rows[-30:]; vols=[R.num(r[5]) for r in last30]
    return {'days':(now-dt.datetime.fromtimestamp(rows[0][0],dt.timezone.utc)).days,'ath':max(closes),'crash':round(worst,4),
            'low':low,'bounce':round(closes[-1]/low,3) if low else 0.0,'from_ath':round(closes[-1]/max(closes)-1,4),
            'vol_median':statistics.median(vols) if vols else 0.0,'vol_days':sum(1 for v in vols if v>=1000),'last':closes[-1]}

def holder_growth(hist, now, days=30):
    """Holder growth over about `days` (None until there are 7+ days of history). hist = [[YYYY-MM-DD, count], ...]."""
    if len(hist)<2: return None
    first=dt.date.fromisoformat(hist[0][0]); span=(now.date()-first).days
    if span<7 or not hist[0][1]: return None
    old=next((c for d,c in hist if (now.date()-dt.date.fromisoformat(d)).days<=days),hist[0][1])
    return round(hist[-1][1]/old-1,4) if old else None

# --- the filters --------------------------------------------------------------------------------------------------------------
def judge(tok, info, h, rug, growth=None):
    """(passed, checks [(text, ok)], score 0-100, parts). rug = RugCheck summary report or None (not looked up)."""
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    add(h and h['days']>=MIN_AGE_DAYS,'Age %s'%('%d days'%h['days'] if h else 'unknown'))
    add(h and h['crash']>=MIN_CRASH and h['bounce']>=MIN_BOUNCE,
        'Survived a %s crash, now %sx its low'%('%.0f%%'%(100*h['crash']) if h else '?','%.1f'%h['bounce'] if h else '?'))
    add(MIN_MCAP<=tok['mcap']<=MAX_MCAP,'Market cap %s'%R.usd(tok['mcap']))
    add(tok['liq']>=MIN_LIQ,'Liquidity %s'%R.usd(tok['liq']))
    add(info['top10'] is not None and info['top10']<=MAX_TOP10,'Top 10 hold %s'%('%.0f%%'%info['top10'] if info['top10'] is not None else '?'))
    auth=info['mint_authority']=='no' and info['freeze_authority']=='no'
    add(auth,'Mint & freeze revoked' if auth else 'Mint or freeze NOT revoked')
    if rug is not None:
        danger=[r.get('name') for r in (rug.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp' not in (r.get('name') or '').lower()]
        add(not danger,'Danger: '+', '.join(danger[:2]) if danger else 'No RugCheck dangers')
    add(h and h['vol_median']>=MIN_VOL and h['vol_days']>=MIN_VOL_DAYS,
        'Daily volume %s (%d/30 days)'%(R.usd(h['vol_median']) if h else '?',h['vol_days'] if h else 0))
    add(info['holders']>=MIN_HOLDERS,'%s holders%s'%(f"{info['holders']:,}",'' if growth is None else ' (%+.0f%% in 30 days)'%(100*growth)))
    ok=all(c[1] for c in checks) and rug is not None
    parts={'holders':R.scale(math.log10(max(1,info['holders'])),4,5.5,25),
           'growth':R.scale(growth or 0,0,0.2,20),
           'bounce':R.scale(h['bounce'] if h else 0,MIN_BOUNCE,5,15),
           'volume':R.scale((h['vol_median']/tok['mcap']) if h and tok['mcap'] else 0,0.002,0.05,15),
           'liquidity':R.scale(tok['liq']/tok['mcap'] if tok['mcap'] else 0,0.02,0.1,10),
           'spread':R.scale(MAX_TOP10-(info['top10'] if info['top10'] is not None else MAX_TOP10),0,MAX_TOP10-10,10),
           'socials':min(5,R.socials_of(info)[0]/2)}
    total=sum(parts.values())
    if growth is None: total=(total-parts['growth'])*100/80        # no holder history yet: scale the rest up to 100
    return ok, checks, min(100,round(total)), {k:round(v) for k,v in parts.items()}

def scan(s, now, fetch=R.get, log=print):
    """Score every meme coin among the busiest pools. Returns rows sorted best first:
    {'mint','symbol','name','ok','checks','score','parts','tok','info','hist','growth','pool'}."""
    found=discover(fetch,log=log)
    pre=[m for m,p in found.items() if p['mcap']==0 or MIN_MCAP*0.5<=p['mcap']<=MAX_MCAP*2]
    known=list(SEEDS)+[m for m in s.get('universe',{}) if m not in SEEDS]       # remembered meme coins are re-checked daily
    pre+=[m for m in known if m not in pre]
    log('pools: %d coins, %d to check (%d remembered or seed coins)'%(len(found),len(pre),len(known)))
    toks={}
    for i in range(0,len(pre),30):
        try: toks.update(token_rows(fetch(GT+'tokens/multi/'+','.join(pre[i:i+30])+'?include=top_pools')))
        except Exception as e: log('tokens error',type(e).__name__)
        finally: pause()
    rows=[]; skipped={'not meme':0,'no data':0}
    for m in pre:
        tok=toks.get(m)
        if not tok: skipped['no data']+=1; continue
        if not (MIN_MCAP*0.5<=tok['mcap']<=MAX_MCAP*2): skipped['size']=skipped.get('size',0)+1; continue
        try: info=info_of(fetch(GT+'tokens/%s/info'%m))
        except Exception as e: log('info error',m[:8],type(e).__name__); skipped['no data']+=1; continue
        finally: pause()
        if m not in SEEDS and not is_meme(info): skipped['not meme']+=1; log('not meme',tok['symbol'],info['categories']); continue
        s.setdefault('universe',{})[m]=tok['symbol']
        if info['holders']:
            hs=s.setdefault('holders',{}).setdefault(m,[]); day=now.date().isoformat()
            if hs and hs[-1][0]==day: hs[-1][1]=info['holders']
            else: hs.append([day,info['holders']])
            s['holders'][m]=hs[-120:]
        pool=tok['top_pool'] or (found.get(m) or {}).get('pool')
        if not pool: skipped['no data']+=1; continue
        try: h=history(fetch(GT+'pools/%s/ohlcv/day?aggregate=1&limit=1000&currency=usd&token=%s'%(pool,m)),now)
        except Exception as e: log('history error',tok['symbol'],type(e).__name__); h=None
        finally: pause()
        growth=holder_growth(s.get('holders',{}).get(m,[]),now)
        ok,checks,sc,parts=judge(tok,info,h,None,growth)
        failed=[c for c in checks if not c[1]]
        rug=None
        if not failed:                                               # finalists only: RugCheck for hidden dangers
            try: rug=fetch(RC%m)
            except Exception as e: log('rugcheck',tok['symbol'],getattr(e,'code',type(e).__name__))
            finally: pause(1.5)
            if rug is not None: ok,checks,sc,parts=judge(tok,info,h,rug,growth)
        rows.append({'mint':m,'symbol':tok['symbol'],'name':tok['name'],'ok':ok,'checks':checks,'score':sc,'parts':parts,'tok':tok,
                     'info':{k:info[k] for k in ('holders','top10','categories','twitter_handle','telegram_handle','websites')},
                     'hist':h,'growth':growth,'pool':pool})
    log('meme coins checked: %d · skipped: %s'%(len(rows),skipped))
    rows.sort(key=lambda r:(r['ok'],sum(c[1] for c in r['checks']),r['score']),reverse=True)
    return rows

# --- paper trades (simulated only) ---------------------------------------------------------------------------------------------
def sol_price(fetch):
    try:
        a=((fetch(GT+'simple/networks/solana/token_price/'+SOL).get('data') or {}).get('attributes') or {}).get('token_prices') or {}
        return R.num(a.get(SOL))
    except Exception: return 0.0

def open_trade(s, row, now, sol):
    px=row['tok']['price'] or (row['hist'] or {}).get('last') or 0
    if not px: return None
    fill=px*(1+COST)
    t={'mint':row['mint'],'symbol':row['symbol'],'pool':row['pool'],'opened':now.isoformat(),'entry':px,'fill':fill,'units':STAKE/fill,
       'sol_entry':sol,'score':row['score'],'version':VERSION,'cost':COST,'status':'open','last':px,'low':px,'marks':{}}
    s.setdefault('trades',[]).append(t); return t

def worth(t, px=None):
    px=t.get('exit') if t['status']=='closed' else (px or t['last'])
    return t['units']*px*(1-t['cost'])

def ret(t, px=None): return worth(t,px)/STAKE-1
def sol_ret(t, sol): return (sol/t['sol_entry']-1) if sol and t.get('sol_entry') else None

def update_trades(s, now, fetch, sol, log=print):
    """Refresh prices; mark at 30 days, sell at 90. Returns [(event, trade)] for Discord."""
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
            if age>=MARK_DAYS and '30' not in t['marks']:
                t['marks']['30']={'price':q,'sol':sol,'at':now.isoformat()}; events.append(('mark',t))
            if age>=HOLD_DAYS:
                t.update(status='closed',exit=q,closed=now.isoformat(),sol_exit=sol); t['pnl']=round(worth(t)-STAKE,2); events.append(('sell',t))
    return events

def scoreboard(s, sol=None):
    ts=[t for t in s.get('trades',[]) if t.get('version')==VERSION]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    rets=[ret(t) for t in closed]
    vs=[ret(t)-sol_ret(t,t.get('sol_exit')) for t in closed if sol_ret(t,t.get('sol_exit')) is not None]
    open_rets=[ret(t) for t in opened]
    open_vs=[ret(t)-sol_ret(t,sol) for t in opened if sol_ret(t,sol) is not None]
    avg=lambda xs: round(sum(xs)/len(xs),4) if xs else None
    return {'version':VERSION,'trades':len(ts),'open':len(opened),'closed':len(closed),'wins':sum(1 for r in rets if r>0),
            'avg_return':avg(rets),'avg_vs_sol':avg(vs),'pnl':round(sum(t['pnl'] for t in closed),2),
            'open_avg_return':avg(open_rets),'open_avg_vs_sol':avg(open_vs),'open_pnl':round(sum(worth(t)-STAKE for t in opened),2)}

# --- Discord ------------------------------------------------------------------------------------------------------------------
def coin_line(r):
    h=r['hist'] or {}
    return '**$%s** · score %d · MC %s · %s holders · %d days old · %s from its peak'%(
        r['symbol'][:16],r['score'],R.usd(r['tok']['mcap']),f"{r['info']['holders']:,}",h.get('days',0),R._pct(h.get('from_ath')))

def pick_embed(r, t, now):
    lines=[coin_line(r),' · '.join(('✅ ' if ok else '⚠️ ')+txt for txt,ok in r['checks']),
           'Simulated **$10** buy at %s (plus %.0f%% fees/slippage). Held 90 days, no stop loss; checked at 30 days and compared with '
           'simply holding SOL.'%(R.price(t['entry']),COST*100),
           '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s)'%(r['pool'],r['mint']),'`%s`'%r['mint']]
    return {'title':'🛕 CULT COIN · $%s · paper buy %s'%(r['symbol'][:20],VERSION),'description':'\n'.join(lines),'color':10181046,
            'footer':{'text':'Long-term test · most meme coins still go to zero · paper only · not advice'},'timestamp':now.isoformat()}

def event_embed(kind, t, sol, now):
    r=ret(t); vs=sol_ret(t,sol); held=(now-dt.datetime.fromisoformat(t['opened'])).days
    title=('📍 30-day check' if kind=='mark' else '🏁 90-day sell')+' · $%s'%t['symbol'][:20]
    lines=['Bought at %s · now %s after %d days'%(R.price(t['entry']),R.price(t['last'] if kind=='mark' else t['exit']),held),
           '$10 is worth **$%.2f** (%s after fees)%s'%(worth(t),R._pct(r),'' if vs is None else ' · SOL did %s → %s SOL'%(R._pct(vs),'beat' if r>vs else 'lost to'))]
    return {'title':title,'description':'\n'.join(lines),'color':5763719 if r>0 else 15548997,'footer':{'text':'Paper trade only · not advice'},
            'timestamp':now.isoformat()}

def board_payload(s, rows, now, sol):
    b=scoreboard(s,sol); passed=[r for r in rows if r['ok']]
    near=[r for r in rows if not r['ok']][:5]                                 # rows come sorted: fewest misses first
    def miss(r): return '; '.join(t for t,ok in r['checks'] if not ok) or 'RugCheck lookup failed'
    fields=[{'name':'✅ Passing every filter today (%d)'%len(passed),'value':'\n'.join(coin_line(r) for r in passed[:10]) or '_None today._','inline':False}]
    if near: fields.append({'name':'👀 Closest (what they miss)','value':'\n'.join('$%s · %s'%(r['symbol'][:16],miss(r)) for r in near),'inline':False})
    rows_=['**Paper trades:** %d (%d open · %d finished)'%(b['trades'],b['open'],b['closed'])]
    if b['open']: rows_.append('**Open now:** avg %s · vs SOL %s · %s if sold now'%(R._pct(b['open_avg_return']),R._pct(b['open_avg_vs_sol']),R._money(b['open_pnl'])))
    if b['closed']: rows_.append('**Finished (90 days):** %d wins · avg %s per trade · vs SOL %s · total %s'%(b['wins'],R._pct(b['avg_return']),R._pct(b['avg_vs_sol']),R._money(b['pnl'])))
    rows_.append('_Results take months: the first sells come 90 days after the first buys._')
    fields.append({'name':'📊 Scoreboard · %s'%VERSION,'value':'\n'.join(rows_),'inline':False})
    rules=('Age %d+ days · survived a %d%%+ crash and is %.1fx off its low · MC %s–%s · liquidity %s+ · top 10 ≤ %d%% · mint & freeze revoked · '
           'daily volume %s+ · %s+ holders'%(MIN_AGE_DAYS,MIN_CRASH*100,MIN_BOUNCE,R.usd(MIN_MCAP),R.usd(MAX_MCAP),R.usd(MIN_LIQ),MAX_TOP10,R.usd(MIN_VOL),f'{int(MIN_HOLDERS):,}'))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🛕 Cult coins · daily watchlist','color':10181046,
            'description':'Meme coins old and loyal enough to have survived a crash. **%s.**\n**Filters:** %s'%(VERSION_TEXT.capitalize(),rules),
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
    for k,v in (('holders',{}),('trades',[]),('board',{}),('universe',{})): s.setdefault(k,v)
    return s

def save(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def run(s, now, fetch=R.get, send=None, log=print, preview=False):
    """One daily pass. preview=True prints the list and posts, buys and saves nothing."""
    rows=scan(s,now,fetch,log); sol=sol_price(fetch)
    for r in rows:
        bad=[t for t,ok in r['checks'] if not ok]
        log('%s %-10s score %3d %s'%('PASS' if r['ok'] else 'fail',r['symbol'][:10],r['score'],'' if r['ok'] else '· missed: '+'; '.join(bad)))
    if preview: return rows,[]
    send=send or (lambda p: R.deliver(HOOK,p))
    events=update_trades(s,now,fetch,sol,log)
    for kind,t in events: send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[event_embed(kind,t,sol,now)]})
    held={t['mint'] for t in s['trades'] if t['status']=='open'}; new=[]
    for r in [r for r in rows if r['ok'] and r['mint'] not in held][:MAX_NEW]:
        t=open_trade(s,r,now,sol)
        if t: new.append(t); send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[pick_embed(r,t,now)]})
    s['last_list']=[{'mint':r['mint'],'symbol':r['symbol'],'ok':r['ok'],'score':r['score'],'checks':r['checks']} for r in rows]
    s['last_run']=now.isoformat()
    update_board(s,board_payload(s,rows,now,sol))
    return rows,new

def summary(s):
    """Published as cult-summary.json on the cult-data branch."""
    return {'version':VERSION,'version_text':VERSION_TEXT,'scoreboard':scoreboard(s),'last_run':s.get('last_run'),
            'passing':[r['symbol'] for r in s.get('last_list',[]) if r['ok']],'paper_only':True}

def ran_today(s, now):
    last=s.get('last_run')
    return bool(last) and dt.datetime.fromisoformat(last).astimezone(CENTRAL).date()==now.astimezone(CENTRAL).date()

def diagnose(fetch=R.get):
    """Print what GeckoTerminal returns for a few well-known meme coins and its category lists (posts and saves nothing)."""
    for m in ('DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263','EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm','7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr'):
        try: a=(fetch(GT+'tokens/%s/info'%m).get('data') or {}).get('attributes') or {}; print('INFO',m[:6],sorted(a),a.get('categories'),a.get('gt_category_ids'),a.get('holders'))
        except Exception as e: print('INFO',m[:6],'ERROR',e)
        pause()
    for url in ('https://api.geckoterminal.com/api/v2/categories?page=1','https://api.geckoterminal.com/api/v2/categories?page=2',
                'https://api.geckoterminal.com/api/v2/categories/meme/pools?page=1','https://api.geckoterminal.com/api/v2/categories/solana-meme-coins/pools?page=1',
                GT+'pools?include=base_token&sort=h24_volume_usd_desc&page=6'):
        try:
            d=fetch(url); rows=d.get('data') or []
            print('URL',url[40:],len(rows),[(r.get('id'),(r.get('attributes') or {}).get('name')) for r in rows[:60]])
        except Exception as e: print('URL',url[40:],'ERROR',getattr(e,'code',''),e)
        pause()

def main():
    mode=os.environ.get('MODE','run'); now=dt.datetime.now(dt.timezone.utc); s=load()
    if mode=='diagnose': diagnose(); return
    if mode=='run' and ran_today(s,now) and os.environ.get('FORCE','')!='yes':
        print('Already ran today (Central time); nothing to do.'); return
    rows,new=run(s,now,preview=mode=='preview')
    if mode!='preview': save(s)
    print(json.dumps({'checked':len(rows),'passing':[r['symbol'] for r in rows if r['ok']],'new_paper_buys':[t['symbol'] for t in new],
                      'scoreboard':scoreboard(s)}))

if __name__=='__main__': main()
