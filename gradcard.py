"""🎓 Graduates members channel: one neutral calling card per coin with the Fib chart, and one result post (owner 2026-12-24).

Members never read BUY, SELL or SKIP: a card says CALLED, later RESULT. The paper trade behind it (radar.py) is untouched, and every
result is posted, losses too. The call goes out first and the chart is added right after, so a picture never delays a call. Candles come
from GeckoTerminal, which the scanner reads anyway. Coins under 30 minutes old show when the chart starts instead.
"""
import datetime as dt, json, time, urllib.error, urllib.request
import cardkit as K, fibchart as F

MIN_AGE=30*60; MIN_RUN=1.25; NAME='fib.png'; LINE={'type':14}
WHO={'username':'Odds & Ends · Graduates','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/frog.png'}
TESTING='🧪 Testing: these calls are still being tested and have lost money on paper so far. Research only, not advice.'
ENDED={'take_profit':'reached the +%g%% target','stop_loss':'fell to the −%g%% limit','time_limit':'reached the %g hour limit'}

def text(x): return {'type':10,'content':x}
def clean(x, n=20): return ''.join(c for c in str(x or '') if c.isprintable() and c not in '`*_~|<>@[]()#\\')[:n] or '?'
def pct(x): return '%s%.1f%%'%('+' if x>=0 else '−',abs(x)*100)
def money(x): return '%s$%.2f'%('+' if x>=0 else '−',abs(x))

def find_run(bars):
    """The run the levels sit on: (low, top) or None. A fall through 0.786 or a new low ends a run (same rule as the other call cards)."""
    r=failed=None
    for t,o,h,l,c in bars:
        for p in ((o,l,h,c) if c>=o else (o,h,l,c)):
            big=r and r[1]>=r[0]*MIN_RUN
            if r is None or p<r[0]: failed=r if big else failed; r=[p,p]
            elif p>r[1]: r[1]=p
            elif big and p<F.level(r[0],r[1],0.786): failed=r; r=[p,p]
    return r if r and r[1]>=r[0]*MIN_RUN else failed

def candles(data):
    """GeckoTerminal ohlcv answer -> [[start, open, high, low, close]], oldest first, sane rows only."""
    out={}
    for x in ((data or {}).get('data') or {}).get('attributes',{}).get('ohlcv_list') or []:
        try: t,o,h,l,c=int(x[0]),*map(float,x[1:5])
        except (TypeError,ValueError,IndexError): continue
        if 0<l<=min(o,c) and h>=max(o,c): out[t]=[t,o,h,l,c]
    return [out[k] for k in sorted(out)]

def chart(v, bars, now, end=None):
    """Picture path or None. end = (unix time, price) once the call is over."""
    bars=bars[-84:]
    if len(bars)<4: return None
    run=find_run(bars); lo,hi=run or (min(b[3] for b in bars),max(b[2] for b in bars))
    return F.draw(clean(v['symbol']),bars,lo,hi,v['mcap']/v['price'] if v['price'] and v['mcap'] else 0,buy=(v['at'],v['price']),sell=end,names=('CALLED','ENDED'),fib=bool(run),
                  title='GRADUATES',foot='Research only · not a buy signal' if run else 'No clear run yet, so no Fib levels',pill='RESULT' if end else 'TESTING',name=NAME)

def ready(v): return v['born']+MIN_AGE
def chart_part(v, now, picture):
    if picture: return {'type':12,'items':[{'media':{'url':'attachment://'+NAME},'description':'5-minute chart with Fibonacci levels'}]}
    if now<ready(v): return text('**FIB CHART**\nStarts <t:%d:R>, once the coin is 30 minutes old.'%ready(v))
    return text('**FIB CHART**\nThe chart is added here as soon as there is enough price history.')

def links(v): return {'type':1,'components':[{'type':2,'style':5,'label':a,'url':b} for a,b in (('Pump.fun','https://pump.fun/coin/'+v['mint']),
    ('DexScreener','https://dexscreener.com/solana/'+v['pool']),('RugCheck','https://rugcheck.xyz/tokens/'+v['mint']))]}
def frame(color, parts, ping=''):
    inner=[p for p in parts if p is not None]
    top=[text('<@&%s>'%ping)] if ping else []
    return {**WHO,'flags':1<<15,'allowed_mentions':{'parse':[],'roles':[ping]} if ping else {'parse':[]},'components':top+[{'type':17,'accent_color':color,'components':inner}]}

def facts(p, sc, held, age_min, checks, holders, names, born, now, why):
    """What the card shows. Kept with the trade so the same card can be redrawn later."""
    return {'mint':p['mint'],'pool':p['pool'],'symbol':p['symbol'],'price':p['price'],'mcap':p['mcap'],'liq':p['liq'],'at':int(now.timestamp()),'born':int(born),'score':sc,'age':age_min,'held':held,
            'buyers':p['buyers15'],'share':round(100*p['buys15']/max(1,p['buys15']+p['sells15'])),'vol':p['vol15'],'checks':[[t,bool(ok)] for t,ok in checks],'holders':holders,'names':list(names or []),'why':why}

RISER=1.5
def riser(v):
    """Fast-riser note for members (owner 2026-12-24). In the coin census, new coins already up 50 %+ lost half their value more often. A risk note, never a signal."""
    if not v.get('held') or v['held']<RISER: return None
    p=100*(v['held']-1)
    return text('⚠️ **FAST RISER** · already up %s since it left Pump.fun\n-# Coins that already ran this far lost half their value much more often in our own tests. A risk note, not a signal.'%('over 1,000%' if p>=1000 else '%.0f%%'%p))

def call_card(v, now, last=None, picture=None, over=None, ping='', testing=True):
    """over = {'move','reason'} when the call has ended."""
    move=over['move'] if over else (last/v['price']-1 if last and v['price'] else None)
    return frame(0x5865F2 if not over else 0x2EC27E if move>=0 else 0xF23F43,[
        text('-# ODDS & ENDS · GRADUATES\n## 🎓 $%s · %s'%(clean(v['symbol']),'RESULT '+pct(move) if over else 'CALLED')),
        text('Left Pump.fun **%d min** before the call · called <t:%d:R>'%(v['age'],v['at'])),
        chart_part(v,now,picture) if picture or not over else None,LINE,   # an ended call is never redrawn, so it must not promise a chart
        text('**EVIDENCE**\nScore **%d**/100 · last 15 min: %d buyers · %d%% buys · volume %s%s'%(v['score'],v['buyers'],v['share'],F.usd(v['vol']),
             '\nPrice vs graduation: **%s**'%pct(v['held']-1) if v['held'] else '')),
        text('**MARKET**\nMarket cap at call: **%s** · Liquidity: %s%s'%(F.usd(v['mcap']),F.usd(v['liq']),' · %s holders'%f"{v['holders']:,}" if v['holders'] else '')),
        text('**SAFETY**\n'+' · '.join(('✅ ' if ok else '⚠️ ')+t for t,ok in v['checks'])+'\n🔗 '+(', '.join(v['names']) or 'no socials listed')),LINE,
        riser(v) if not over else None,
        text(v['why']),
        text('**PRICE SINCE CALL**\n'+('**%s**'%pct(move) if move is not None else 'Just called')+(' · ended: '+over['reason'] if over else ' · checked <t:%d:R>'%int(now) if move is not None else '')),LINE,
        text('CA: `%s`'%v['mint']),links(v),text('-# '+(TESTING if testing else 'Very high risk. Research only, not advice.'))],ping)

def result_card(v, t, move, reason, score, now, picture=None, testing=True):
    hours=(dt.datetime.fromisoformat(t['closed'])-dt.datetime.fromisoformat(t['opened'])).total_seconds()/3600
    return frame(0x2EC27E if t['pnl']>=0 else 0xF23F43,[
        text('-# ODDS & ENDS · GRADUATES\n## %s $%s · RESULT %s'%('✅' if t['pnl']>=0 else '❌',clean(t['symbol']),pct(move))),
        text('The call %s after %s.'%(reason,'%.0f min'%(hours*60) if hours<1 else '%.1f h'%hours)),
        chart_part(v,now,picture) if picture else None,LINE,
        text('**PAPER TEST**\n%s on a simulated $10, fees included\n%s'%(money(t['pnl']),score)),LINE,
        text('CA: `%s`'%t['mint']),links(v),text('-# Every result is posted, losses too. '+(TESTING if testing else 'Research only, not advice.'))])

def send(hook, payload, mid=None, picture=None, opener=urllib.request.urlopen, sleep=time.sleep):
    """POST -> message id or None; edit -> True / 'missing' / False. A picture Discord refuses is dropped once. An unclear failure is never
    repeated, so no call can appear twice."""
    base,_,q=hook.partition('?'); url=base+('/messages/%s?'%mid if mid else '?wait=true&')+'with_components=true'+('&'+q if q else '')
    body={k:v for k,v in payload.items() if not (mid and k in ('username','avatar_url'))}
    if mid and not picture: body['attachments']=[]
    try: data,ctype=K.multipart(body,[(NAME,picture)]) if picture else (json.dumps(body).encode(),'application/json')
    except OSError: return False if mid else None
    for a in range(3):
        try:
            with opener(urllib.request.Request(url,data=data,headers={'Content-Type':ctype,'User-Agent':'MemeRadar/1.0'},method='PATCH' if mid else 'POST'),timeout=20) as r: raw=r.read()
            return True if mid else json.loads(raw.decode()).get('id')
        except urllib.error.HTTPError as e:
            if e.code==429 and a<2:
                try: wait=float(e.headers.get('Retry-After') or 3)
                except (AttributeError,TypeError,ValueError): wait=3
                sleep(min(wait,30)); continue
            if mid and e.code==404: return 'missing'
            print('graduates card refused',e.code); return False if mid else None
        except Exception as e: print('graduates card error',type(e).__name__); return False if mid else None

def deliver(post, make, picture, mid=None):
    """post(payload, mid, picture). Without the picture when that one was refused outright on an edit; a new post is not tried twice."""
    if picture:
        r=post(make(picture),mid,picture)
        if r or not mid: return r
    return post(make(None),mid,None)

def wait_s(v, now):
    """Seconds until the next redraw: at 30 minutes of age, every 15 minutes for two hours, then hourly."""
    if now<ready(v): return max(60,ready(v)-now)
    return 900 if now-v['at']<7200 else 3600
