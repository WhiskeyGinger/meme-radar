"""🕳️ Missed coins: what happens to 🐸 radar coins the safety checks turn down (silent, data only, added 2026-12-07).

Strict safety mode means few alerts. This log answers whether that filter is saving us from rugs or making us miss runners.
When a coin scores high enough to be safety-checked and FAILS, it is recorded once with its price, score and the checks it
failed. Then its price is read every FOLLOW_EVERY minutes (one GeckoTerminal call per up to 30 coins, free) for
WINDOW_HOURS, keeping the price at 1 h, 6 h and 24 h and the highest price seen. When the window ends the coin is:
  🟢 ran        highest price reached RAN_X (2x) the price at the check
  🔴 collapsed  at most COLLAPSE (10%) of the check price left at the end
  ⚪ flat       anything else
summary() groups the outcomes by failed check, so a check that keeps blocking runners and few rugs stands out.
Nothing here posts to Discord, opens trades or changes what the radar alerts on. Records are kept KEEP_DAYS.
"""
import datetime as dt

WINDOW_HOURS=24
MARKS=(1,6,24)            # hours after the check
FOLLOW_EVERY=10           # minutes between price reads
RAN_X=2.0
COLLAPSE=0.10
KEEP_DAYS=30
MAX_OPEN=300              # coins followed at once (oldest dropped first) so a flood of rejects can't slow the scan

def record(s, p, sc, checks, now):
    """Log a coin that failed safety, once. p is the radar candidate (needs mint, pool, symbol, price)."""
    m=s.setdefault('missed',{})
    if p['mint'] in m or not p.get('pool') or not p.get('price'): return False
    m[p['mint']]={'symbol':p['symbol'],'pool':p['pool'],'at':now.isoformat(),'price':p['price'],'score':sc,'liq':p.get('liq'),
                  'failed':sorted(t for t,good in checks if not good),'peak':p['price'],'marks':{},'outcome':None}
    openers=[k for k,v in m.items() if v['outcome'] is None]
    for k in sorted(openers,key=lambda k:m[k]['at'])[:max(0,len(openers)-MAX_OPEN)]: m[k]['outcome']='dropped'
    return True

def _hours(v, now): return (now-dt.datetime.fromisoformat(v['at'])).total_seconds()/3600

def follow(s, now, fetch, pools, gt, inc=''):
    """Read prices for coins still in their window (at most once per FOLLOW_EVERY minutes). Never raises."""
    m=s.get('missed') or {}
    last=s.get('missed_followed')
    if last and (now-dt.datetime.fromisoformat(last)).total_seconds()<FOLLOW_EVERY*60: return 0
    s['missed_followed']=now.isoformat()
    live=[(k,v) for k,v in m.items() if v['outcome'] is None]
    read=0
    for i in range(0,len(live),30):
        chunk=live[i:i+30]
        try: px={q['pool']:q['price'] for q in pools(fetch(gt+'pools/multi/'+','.join(v['pool'] for _,v in chunk)+inc))}
        except Exception: continue
        for k,v in chunk:
            q=px.get(v['pool']); h=_hours(v,now)
            if q:
                read+=1; v['peak']=max(v['peak'],q); v['last']=q
                for mk in MARKS:
                    if h>=mk and str(mk) not in v['marks']: v['marks'][str(mk)]=q
            if h>=WINDOW_HOURS: finish(v)
    for k,v in live:                                                   # coins whose price never comes back still finish
        if v['outcome'] is None and _hours(v,now)>=WINDOW_HOURS+6: finish(v)
    return read

def finish(v):
    if v['peak']>=v['price']*RAN_X: v['outcome']='ran'
    elif v.get('last') is None: v['outcome']='unknown'
    elif v['last']<=v['price']*COLLAPSE: v['outcome']='collapsed'
    else: v['outcome']='flat'

def prune(s, now):
    keep=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    s['missed']={k:v for k,v in (s.get('missed') or {}).items() if v['at']>=keep}

def summary(s):
    """{'total': {...}, 'by_check': {check: {ran, collapsed, flat}}} over finished coins."""
    done=[v for v in (s.get('missed') or {}).values() if v['outcome'] in ('ran','collapsed','flat')]
    def tally(vs):
        t={'ran':0,'collapsed':0,'flat':0}
        for v in vs: t[v['outcome']]+=1
        t['coins']=len(vs); return t
    checks=sorted({c for v in done for c in v['failed']})
    return {'total':tally(done),'following':sum(1 for v in (s.get('missed') or {}).values() if v['outcome'] is None),
            'by_check':{c:tally([v for v in done if c in v['failed']]) for c in checks}}
