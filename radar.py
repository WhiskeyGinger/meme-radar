"""Meme Radar: Solana meme coins with momentum that pass rug-pull safety checks, plus a paper-traded record of every alert.

Data: GeckoTerminal (new and trending pools, price, volume, buyers), RugCheck (mint/freeze authority, liquidity lock,
holder concentration). Every alert is paper-traded with $10: half out at 2x, stop at -50%, closed after 7 days.
High risk, research only. Not advice.
"""
import datetime as dt, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

GT='https://api.geckoterminal.com/api/v2/networks/solana/'
RC='https://api.rugcheck.xyz/v1/tokens/%s/report/summary'
STATE_PATH=Path(os.environ.get('STATE_PATH','.state/radar.json'))
HOOK=os.environ.get('DISCORD_WEBHOOK_URL','').strip()
PING_ROLE_ID=os.environ.get('PING_ROLE_ID','').strip()
ALERT_AT=int(os.environ.get('ALERT_SCORE','70') or 70)
TOP_AT=int(os.environ.get('TOP_SCORE','85') or 85)          # 🔴 TOP SIGNAL: this score or more AND every safety check passed
MIN_LIQ=float(os.environ.get('MIN_LIQUIDITY','40000') or 40000)
MIN_CURVE_MC=float(os.environ.get('MIN_CURVE_MCAP','60000') or 60000)   # Pump.fun curve coins show $0 liquidity
POLL=60; MAX_MINUTES=int(os.environ.get('MAX_MINUTES','345') or 345)
STAKE=10.0; TP=2.0; SL=0.5; MAX_DAYS=7
COST=float(os.environ.get('TRADE_COST','0.015') or 0.015)       # per side: DEX/Pump.fun fee + typical slippage on a small buy
ALLOW_CURVE=os.environ.get('ALLOW_CURVE','off').lower()=='on'   # strict mode (owner's choice): no LP lock -> no alert
PRACTICE_AT=int(os.environ.get('PRACTICE_SCORE','55') or 55)    # near misses (score 55-69, safe) are practice-traded, never posted
QUIET_UTC=tuple(int(h) for h in (os.environ.get('QUIET_HOURS_UTC','5,6,7,8,9,10,11,12') or '').split(',') if h.strip().isdigit())  # 11 PM-7 AM Central: track prices, no alerts
GT_TOKEN=GT+'tokens/%s/info'
UA={'User-Agent':'MemeRadar/1.0','Accept':'application/json'}

# --- data --------------------------------------------------------------------------------------------------------------------
def get(url, opener=urllib.request.urlopen, tries=3, sleep=time.sleep):
    for a in range(tries):
        try:
            with opener(urllib.request.Request(url,headers=UA),timeout=25) as r: return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code==429 and a<tries-1: sleep(6*(a+1)); continue
            raise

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
        tx=(a.get('transactions') or {}).get('h1') or {}; vol=a.get('volume_usd') or {}
        try: born=dt.datetime.fromisoformat((a.get('pool_created_at') or '').replace('Z','+00:00'))
        except ValueError: born=None
        out.append({'pool':a.get('address'),'mint':mint,'symbol':tk.get('symbol') or (a.get('name') or '?').split(' /')[0],
                    'name':tk.get('name') or a.get('name') or '','price':num(a.get('base_token_price_usd')),'liq':num(a.get('reserve_in_usd')),
                    'mcap':num(a.get('market_cap_usd')) or num(a.get('fdv_usd')),'vol_h1':num(vol.get('h1')),'buys':int(num(tx.get('buys'))),
                    'sells':int(num(tx.get('sells'))),'buyers':int(num(tx.get('buyers'))),'born':born,
                    'chg_h1':num((a.get('price_change_percentage') or {}).get('h1'))})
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
    parts['viral']=0 if cluster<4 else (10 if cluster<8 else 20)
    total=sum(parts.values())
    if holder_growth is None: total=(total-parts['holders'])*100/85
    return min(100,round(total)), {k:round(v) for k,v in parts.items()}, age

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
    lines+=['Score **%d**/100 · Risk: %s · 📒 Paper buy $10 at %s'%(sc,risk,price(p['price'])),
            '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s)'%(p['pool'],p['mint']),
            '`%s`'%p['mint']]
    if top: lines.insert(0,'🔴 **TOP SIGNAL** — strongest score and every safety check passed. Still high risk.')
    return {'title':('🔴 TOP SIGNAL · ' if top else '')+'🐸 MEME RADAR · $%s'%p['symbol'][:20],'description':'\n'.join(lines),'color':15548997 if top else 5763719,
            'footer':{'text':'High risk · most meme coins go to zero · paper trade only · not advice'}}

def payload(embeds, ping=True):
    m={'username':'Meme Radar','allowed_mentions':{'parse':[]},'embeds':embeds}
    if ping and PING_ROLE_ID.isdigit(): m['content']='<@&%s>'%PING_ROLE_ID; m['allowed_mentions']={'parse':[],'roles':[PING_ROLE_ID]}
    return m

def deliver(hook, p, opener=urllib.request.urlopen, sleep=time.sleep):
    if not hook: print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:600]); return True
    url=hook+('&' if '?' in hook else '?')+'wait=true'
    for a in range(3):
        try:
            req=urllib.request.Request(url,data=json.dumps(p).encode(),headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'},method='POST')
            with opener(req,timeout=20) as r: return 200<=r.status<300
        except urllib.error.HTTPError as e:
            if e.code==429: sleep(2); continue
            if e.code<500: return False
        except (urllib.error.URLError,TimeoutError): pass
        sleep(2**a)
    return False

# --- paper trades -------------------------------------------------------------------------------------------------------------
def open_trade(s, p, now, practice=False, score_=None):
    """$10 paper buy at the quoted price plus COST (fee + slippage); exits pay COST too (see update_trade)."""
    fill=p['price']*(1+COST)
    s['trades'].append({'mint':p['mint'],'pool':p['pool'],'symbol':p['symbol'],'entry':p['price'],'fill':fill,'opened':now.isoformat(),
                        'units':STAKE/fill if fill else 0,'cash':0.0,'half_out':False,'status':'open','checks':[],'practice':practice,'score':score_})

def update_trade(t, px, now):
    """Apply take-profit / stop / expiry at current price. Returns an event string or None."""
    if t['status']!='open' or not px or not t['entry']: return None
    mult=px/t['entry']; age=now-dt.datetime.fromisoformat(t['opened'])
    out=px*(1-COST)
    if not t['half_out'] and mult>=TP:
        sell=min(t['units'],STAKE/out); t['units']-=sell; t['cash']+=sell*out; t['half_out']=True; ev='took $10 out at 2x'
    else: ev=None
    if mult<=SL or age>=dt.timedelta(days=MAX_DAYS):
        t['cash']+=t['units']*out; t['units']=0; t['status']='closed'; t['closed']=now.isoformat(); t['pnl']=round(t['cash']-STAKE,2)
        ev=('stopped out at −50%' if mult<=SL else 'closed after 7 days')
    t['last']=px; return ev

def value(t): return t['cash']+t['units']*(t.get('last') or t['entry'])*(1-COST)

def record(s, practice=False):
    ts=[t for t in s['trades'] if bool(t.get('practice'))==practice]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    pnl=sum(t['pnl'] for t in closed)+sum(value(t)-STAKE for t in opened)
    wins=sum(1 for t in closed if t['pnl']>0)
    return {'alerts':len(ts),'closed':len(closed),'wins':wins,'pnl':round(pnl,2)}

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
    keep=(now-dt.timedelta(days=30)).isoformat(); s['trades']=[t for t in s['trades'] if t['status']=='open' or t.get('closed','')>=keep]
    s['alerted']={k:v for k,v in s['alerted'].items() if v>=keep}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def sleep_between(sec):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

def tick(s, now, fetch=get, send=deliver, log=print, dry=False):
    inc='?include=base_token'
    new=[]; trend=[]
    for page in (1,2):
        try: new+=pools(fetch(GT+'new_pools'+inc+'&page=%d'%page))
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
    for p in new+trend:
        if p['mint'] in s['alerted'] or not big_enough(p): continue
        if p['born'] and now-p['born']>dt.timedelta(hours=24): continue
        cands.setdefault(p['mint'],p)
    rows=[]; posts=0; lookups=0
    ranked=[]
    for p in cands.values():
        hist=s['holders'].get(p['mint'],[]); ranked.append((score(p,now,trending,cluster(p),0)[0],p))
    ranked.sort(key=lambda x:-x[0])
    quiet=now.hour in QUIET_UTC
    for _,p in ranked:
        hist=s['holders'].get(p['mint'],[])
        growth=None
        if len(hist)>=2:
            (t0,h0),(t1,h1)=hist[0],hist[-1]
            mins=max(1,(dt.datetime.fromisoformat(t1)-dt.datetime.fromisoformat(t0)).total_seconds()/60); growth=(h1-h0)*15/mins
        sc,parts,age=score(p,now,trending,cluster(p),growth)
        rows.append((sc,p['symbol'],parts))
        if sc<min(ALERT_AT,PRACTICE_AT): continue                                       # only safety-check plausible candidates
        cached=s['checked'].get(p['mint'])
        if isinstance(cached,dict) and cached['at']>(now-dt.timedelta(minutes=10)).isoformat(): rep=cached['rep']
        else:
            if lookups>=5: continue
            lookups+=1
            try: rep=fetch(RC%p['mint'])
            except urllib.error.HTTPError as e: log('rugcheck',e.code,p['symbol']); continue
            except Exception as e: log('rugcheck error',p['symbol'],type(e).__name__); continue
            finally: sleep_between(1.5)
            s['checked'][p['mint']]={'at':now.isoformat(),'rep':rep}
        ok,checks,holders=safety(rep,curve=on_curve(p))
        if not holders and lookups<=5:
            try: holders=holder_count(fetch(GT_TOKEN%p['mint']))
            except Exception: holders=0
        if holders: s['holders'].setdefault(p['mint'],[]).append((now.isoformat(),holders)); s['holders'][p['mint']]=s['holders'][p['mint']][-20:]
        if dry: log('CHECKED',p['symbol'],sc,'curve' if on_curve(p) else 'liq %d'%p['liq'],'PASS' if ok else 'FAIL',[t for t,good in checks if not good] or '')
        if not ok: continue
        if sc<ALERT_AT or quiet:                                          # near miss (or overnight): practice trade, never posted
            if sc>=PRACTICE_AT and not any(t['mint']==p['mint'] and t.get('practice') for t in s['trades']):
                open_trade(s,p,now,practice=True,score_=sc)
            continue
        if dry: log('WOULD ALERT',p['symbol'],sc,parts,checks); s['alerted'][p['mint']]=now.isoformat(); continue
        if send(HOOK,payload([alert(p,sc,parts,age,checks,holders,cluster(p))])):
            s['alerted'][p['mint']]=now.isoformat(); open_trade(s,p,now,score_=sc); posts+=1
    # paper trades: refresh prices for open positions (up to 30 pools per call)
    opens=[t for t in s['trades'] if t['status']=='open']
    for i in range(0,len(opens),30):
        chunk=opens[i:i+30]
        try: px={q['pool']:q['price'] for q in pools(fetch(GT+'pools/multi/'+','.join(t['pool'] for t in chunk)+inc))}
        except Exception as e: log('price error',type(e).__name__); continue
        for t in chunk:
            ev=update_trade(t,px.get(t['pool']),now)
            if ev and not dry and not t.get('practice'):
                r=record(s); v=value(t)
                send(HOOK,payload([{'title':'📒 $%s · %s'%(t['symbol'],ev),'color':9807270,
                    'description':'$10 paper buy is now worth **$%.2f** (%+.0f%%)\nRadar record: %d alerts · %d closed · %d wins · %s$%.2f overall'%(
                        v,(v/STAKE-1)*100,r['alerts'],r['closed'],r['wins'],'+' if r['pnl']>=0 else '−',abs(r['pnl']))}],ping=False))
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

def main():
    mode=os.environ.get('MODE','run'); dry=mode=='probe'
    if mode=='diagnose': diagnose(); return
    minutes=int(os.environ.get('PROBE_MINUTES','12')) if dry else MAX_MINUTES
    s=load(); start=time.time(); total=0
    try:
        while True:
            now=dt.datetime.now(dt.timezone.utc); n,top=tick(s,now,dry=dry); total+=n
            if dry: print(now.strftime('%H:%M'),'top:',[(sc,sym,parts) for sc,sym,parts in top[:5]])
            if (time.time()-start)/60>=minutes: break
            save(s,now); time.sleep(POLL)
    finally: save(s,dt.datetime.now(dt.timezone.utc))
    print(json.dumps({'alerts':total,'record':record(s),'practice':record(s,practice=True)}))
if __name__=='__main__': main()
