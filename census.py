"""📋 Coin census: a record of EVERY coin the radar sees, not just the ones it checks (silent, data only, added 2026-12-07).

The radar only safety-checks coins that already score well, so on its own it can't tell us what the winners looked like
before anyone noticed them. The census fixes that:
  * every new pool and trending pool the radar pulls is logged once, with its first numbers (price, liquidity, market cap,
    volume, buys/sells/buyers, age, DEX, on the Pump.fun curve or not);
  * coins that are big enough to matter (the radar's own big_enough() test, or trending, or a graduate) are FOLLOWED
    for 24 h through DexScreener's free token endpoint (30 coins a call): price, liquidity, market cap, volume, buys and
    sells, and socials (X / Telegram / website) at 15 min, 30 min, 1 h, 2 h, 4 h, 6 h, 12 h and 24 h, plus the highest
    price seen. At the end each followed coin is 🚀 10x, 🟢 2x, ⚪ flat or 🔴 collapsed (≤10% of its first price left).
Saved to .state/census.json (published on the radar-data branch), apart from radar.json so the other scanners stay fast.
Nothing here posts, trades or changes what the radar alerts on. A few calls per scan at most, so the scan never slows.
"""
import datetime as dt, json, os
from pathlib import Path

PATH=Path(os.environ.get('CENSUS_PATH','.state/census.json'))
DEX='https://api.dexscreener.com/tokens/v1/solana/'
MARKS=(0.25,0.5,1,2,4,6,12,24)    # hours after first seen
WINDOW_HOURS=24
CALLS_PER_TICK=4                  # DexScreener calls per scan (30 coins each); its free limit is far higher
MAX_FOLLOW=2000                   # coins followed at once; the oldest stop first
SEEN_DAYS=3                       # coins only logged (never followed) are kept this long
KEEP_DAYS=14                      # followed coins are kept this long
COLLAPSE=0.10

def load(path=PATH):
    try: c=json.loads(Path(path).read_text())
    except (OSError,ValueError): c={}
    c.setdefault('coins',{}); return c

def save(c, now, path=PATH):
    seen=(now-dt.timedelta(days=SEEN_DAYS)).isoformat(); keep=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    c['coins']={k:v for k,v in c['coins'].items() if v['at']>=(keep if v.get('follow') else seen)}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(c,separators=(',',':'),default=str))

def _r(x, n=8):
    try: return round(float(x),n)
    except (TypeError,ValueError): return None

def see(c, ps, now, follow=lambda p: False, source='new'):
    """Log coins the first time they show up; start following the ones `follow(p)` picks. Returns how many are new."""
    n=0
    for p in ps:
        m=p.get('mint')
        if not m: continue
        v=c['coins'].get(m)
        if v is None:
            born=p.get('born'); born=born.isoformat() if hasattr(born,'isoformat') else born
            v=c['coins'][m]={'at':now.isoformat(),'src':source,'sym':p.get('symbol'),'pool':p.get('pool'),'dex':p.get('dex'),'born':born,
                             'first':{k:_r(p.get(k)) for k in ('price','liq','mcap','vol_h1','buys','sells','buyers','buys15','sells15','buyers15','chg_h1')},
                             'curve':bool((p.get('liq') or 0)<1 and (p.get('mcap') or 0)>0)}
            n+=1
        if not v.get('follow') and follow(p):
            v['follow']=now.isoformat(); v['marks']={}; v['peak']=v['first'].get('price'); v['outcome']=None
    live=[k for k,v in c['coins'].items() if v.get('follow') and v.get('outcome') is None]
    for k in sorted(live,key=lambda k:c['coins'][k]['follow'])[:max(0,len(live)-MAX_FOLLOW)]: c['coins'][k]['outcome']='dropped'
    return n

def snap(pair):
    """The numbers kept from one DexScreener pair."""
    tx=pair.get('txns') or {}; vol=pair.get('volume') or {}; info=pair.get('info') or {}
    soc={s.get('type') for s in info.get('socials') or [] if isinstance(s,dict)}
    return {'price':_r(pair.get('priceUsd')),'liq':_r((pair.get('liquidity') or {}).get('usd'),2),'mcap':_r(pair.get('marketCap'),2),
            'vol_h1':_r(vol.get('h1'),2),'vol_h24':_r(vol.get('h24'),2),'buys_h1':(tx.get('h1') or {}).get('buys'),'sells_h1':(tx.get('h1') or {}).get('sells'),
            'x':'twitter' in soc,'tg':'telegram' in soc,'web':bool(info.get('websites')),'boosts':(pair.get('boosts') or {}).get('active')}

def _hours(iso, now): return (now-dt.datetime.fromisoformat(iso)).total_seconds()/3600

def due(v, now):
    h=_hours(v['follow'],now)
    return h>=WINDOW_HOURS or any(h>=mk and str(mk) not in v['marks'] for mk in MARKS)

def follow(c, now, fetch, log=print, calls=CALLS_PER_TICK):
    """Read the coins that have a mark due (oldest first, 30 per call). Never raises. Returns coins read."""
    todo=[k for k,v in c['coins'].items() if v.get('follow') and v.get('outcome') is None and due(v,now)]
    todo.sort(key=lambda k:c['coins'][k]['follow']); read=0
    for i in range(0,min(len(todo),calls*30),30):
        chunk=todo[i:i+30]
        try: pairs=fetch(DEX+','.join(chunk))
        except Exception as e: log('census error',type(e).__name__); break
        best={}
        for pr in pairs if isinstance(pairs,list) else []:
            m=((pr.get('baseToken') or {}).get('address'))
            liq=((pr.get('liquidity') or {}).get('usd') or 0)
            if m in chunk and liq>=((best.get(m) or {}).get('liquidity') or {}).get('usd',-1): best[m]=pr
        for m in chunk:
            v=c['coins'][m]; h=_hours(v['follow'],now); s=snap(best[m]) if m in best else None
            if s and s['price']:
                read+=1; v['peak']=max(v.get('peak') or 0,s['price']); v['last']=s['price']
                for mk in MARKS:
                    if h>=mk and str(mk) not in v['marks']: v['marks'][str(mk)]=s; break
            elif h<WINDOW_HOURS:
                for mk in MARKS:
                    if h>=mk and str(mk) not in v['marks']: v['marks'][str(mk)]=None; break
            if h>=WINDOW_HOURS: finish(v)
    return read

def finish(v):
    p0=(v.get('first') or {}).get('price'); pk=v.get('peak'); last=v.get('last')
    if not p0 or last is None: v['outcome']='unknown'
    elif pk and pk>=p0*10: v['outcome']='10x'
    elif pk and pk>=p0*2: v['outcome']='2x'
    elif last<=p0*COLLAPSE: v['outcome']='collapsed'
    else: v['outcome']='flat'

def summary(c):
    vs=list(c['coins'].values()); fol=[v for v in vs if v.get('follow')]
    out={'seen':len(vs),'followed':len(fol),'following':sum(1 for v in fol if v.get('outcome') is None)}
    for o in ('10x','2x','flat','collapsed','unknown','dropped'): out[o]=sum(1 for v in fol if v.get('outcome')==o)
    return out
