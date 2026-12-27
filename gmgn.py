"""🔎 GMGN test (silent, from 2026-12-27): GMGN's own rug, wash-trading, insider and bundler numbers on every 🎓 Graduates paper trade.

Recorded right after the paper buy, in the background, so a slow answer never delays a call. It never blocks, posts or changes a
trade, and it's kept apart from the test filters in t['safety']['would_block'], because those also decide what the Ultimate bridge
and two strategy-lab variants do. summary.json -> gmgn_test compares flagged and unflagged coins.
One read route of GMGN's official API, with a normal API key. No signing key, no order route. No key or GMGN_TEST=off = does nothing."""
import datetime as dt, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request, uuid

URL='https://openapi.gmgn.ai/v1/token/security'
KEY=(os.environ.get('GMGN_API_KEY') or '').strip()
ON=(os.environ.get('GMGN_TEST') or 'on').lower()!='off'
CHECK_AFTER=50                                                          # judge only after this many finished trades with numbers
RUG=-0.9                                                                # lost 90%+, same as the other test filters
RATES=('rug_ratio','rat_trader_amount_rate','bundler_trader_amount_rate','suspected_insider_hold_rate')
# GMGN's published danger line is 0.3. Fixed before any result was seen: don't tune them on the same trades they are judged on.
FLAGS={'rug_score':('rug_ratio',0.3,'GMGN rug score above 0.3'),
       'wash_trading':('is_wash_trading',None,'GMGN detected wash trading'),
       'insider_volume':('rat_trader_amount_rate',0.3,'Insider (rat trader) volume above 30%'),
       'bundler_volume':('bundler_trader_amount_rate',0.3,'Bundler volume above 30%'),
       'insider_holding':('suspected_insider_hold_rate',0.3,'Suspected insiders hold above 30%')}
_LOCK=threading.Lock(); _STATE={'until':0.0,'last':0.0}

class Refused(Exception):
    def __init__(self, code, wait): super().__init__(code); self.code=code; self.wait=wait

def rate(x):
    """A 0-1 share, or None when GMGN sent nothing usable. Missing is never read as 0."""
    if x is None or isinstance(x,bool) or x=='': return None
    try: v=float(x)
    except (TypeError,ValueError): return None
    return round(v,4) if 0<=v<=1 else None

def yes_no(x):
    if isinstance(x,bool): return x
    return {'true':True,'yes':True,'1':True,'false':False,'no':False,'0':False}.get(str(x).strip().lower())

def numbers(data):
    d=data if isinstance(data,dict) else {}
    n=d.get('sniper_count')
    return {**{k:rate(d.get(k)) for k in RATES},'is_wash_trading':yes_no(d.get('is_wash_trading')),
            'sniper_count':n if isinstance(n,int) and not isinstance(n,bool) else None}

def ask(mint, key=None, opener=urllib.request.urlopen, now=time.time):
    """One request, no retry. Errors carry only a short code, never the key or the URL."""
    q=urllib.parse.urlencode({'chain':'sol','address':mint,'timestamp':int(now()),'client_id':str(uuid.uuid4())})
    req=urllib.request.Request(URL+'?'+q,headers={'X-APIKEY':key or KEY,'Accept':'application/json','User-Agent':'MemeRadar/1.0'})
    try:
        with opener(req,timeout=10) as r: j=json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try: body=json.loads(e.read().decode())
        except Exception: body={}
        if not isinstance(body,dict): body={}
        code=str(body.get('error') or ''); code=code if re.fullmatch(r'[A-Z_]{3,40}',code) else 'HTTP_%d'%e.code
        if e.code==429:                                                 # asking again during a ban makes it longer
            resets=[]
            for x in ((e.headers or {}).get('X-RateLimit-Reset'),body.get('reset_at')):
                try: resets.append(float(x))
                except (TypeError,ValueError): pass
            raise Refused(code,min(3600,max(300,max(resets,default=0)-now()+5)))
        raise Refused(code,6*3600 if e.code in (401,403) else 300)
    except Exception as e: raise Refused(type(e).__name__,60)
    if not isinstance(j,dict) or str(j.get('code'))!='0' or not isinstance(j.get('data'),dict): raise Refused('bad_answer',300)
    return j['data']

def flags(n):
    out=[]
    for name,(field,limit,_) in FLAGS.items():
        v=n.get(field)
        if v is not None and (v is True if limit is None else v>limit): out.append(name)
    return out

def read(mint, bought=None, ask=None, clock=time.time):
    """The record for one trade: {'state':'ok', numbers, 'flags', 'after_buy_s'} or {'state': why there are none}."""
    ask=ask or globals()['ask']
    with _LOCK:                                                         # one at a time, a second apart (free plan: 5 a second)
        if clock()<_STATE['until']: return {'state':'paused'}
        gap=1-(clock()-_STATE['last'])
        if 0<gap<=1 and not os.environ.get('NO_SLEEP'): time.sleep(gap)
        _STATE['last']=clock()
        try: n=numbers(ask(mint))
        except Refused as e: _STATE['until']=clock()+e.wait; return {'state':e.code}
        except Exception as e: return {'state':type(e).__name__}
    if all(n[f] is None for f,_,_ in FLAGS.values()): return {'state':'empty'}
    at=clock()
    return {'state':'ok',**n,'flags':flags(n),'at':dt.datetime.fromtimestamp(at,dt.timezone.utc).isoformat(timespec='seconds'),
            'after_buy_s':round(at-bought,1) if bought else None}

def attach(t, log=print, start=None):
    """Fill t['gmgn'] in the background. The key exists before the thread starts and is only replaced, so saving the state
    while an answer comes in is safe. Never raises."""
    if not (KEY and ON): return
    bought=time.time(); t['gmgn']={'state':'pending'}
    def work():
        try:
            r=read(t['mint'],bought); t['gmgn']=r
            log('gmgn test',t.get('symbol'),r['state'],r.get('flags') or '')
        except Exception as e: t['gmgn']={'state':type(e).__name__}
    try: (start or (lambda f: threading.Thread(target=f,daemon=True).start()))(work)
    except Exception as e: t['gmgn']={'state':type(e).__name__}

def report(trades, stake):
    """Finished Graduates trades: what each GMGN flag would have caught, and what it would have cost in winners. A coin whose
    number is missing counts in neither group."""
    ts=[t for t in trades if t.get('strategy')=='graduate' and t.get('status')=='closed' and t.get('gmgn')]
    ok=[t for t in ts if t['gmgn'].get('state')=='ok']; ret=lambda t: t['pnl']/stake
    avg=lambda l: round(sum(map(ret,l))/len(l),4) if l else None
    rugs=lambda l: sum(1 for t in l if ret(t)<=RUG); wins=lambda l: sum(1 for t in l if t.get('reason')=='take_profit')
    def row(text,known,hit):
        kept=[t for t in known if not hit(t)]; hits=[t for t in known if hit(t)]
        return {'text':text,'known':len(known),'flagged':len(hits),'rugs_flagged':rugs(hits),'winners_flagged':wins(hits),
                'avg_return_flagged':avg(hits),'avg_return_unflagged':avg(kept)}
    out={'finished':len(ok),'no_numbers':len(ts)-len(ok),'rugs':rugs(ok),'winners':wins(ok),'check_after':CHECK_AFTER,
         'ready':len(ok)>=CHECK_AFTER,'log_only':True,'flags':{}}
    for name,(field,_,text) in FLAGS.items():
        out['flags'][name]=row(text,[t for t in ok if t['gmgn'].get(field) is not None],lambda t,name=name: name in t['gmgn']['flags'])
    out['flags']['any']=row('Any GMGN flag',ok,lambda t: bool(t['gmgn']['flags']))
    return out
