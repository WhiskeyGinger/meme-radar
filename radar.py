"""Meme Radar: Solana meme coins with momentum that pass rug-pull safety checks, plus a paper-traded record of every alert.

Data: GeckoTerminal (new and trending pools, price, volume, buyers), RugCheck (mint/freeze authority, liquidity lock,
holder concentration). Every alert is paper-traded with $10: a 🟢 BUY post at the alert price, then a 🔴 SELL post at
+50% (take profit), -30% (stop loss) or after 24 hours, whichever comes first. PAPER ONLY: this file has no wallet, no keys
and no swap or order code, and must never get any. High risk, research only. Not advice.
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
STAKE=10.0
# Sell rules (owner, 2026-11-29). Each trade stores the rules it was opened with, so changing these later never rewrites old trades.
TAKE_PROFIT=float(os.environ.get('TAKE_PROFIT','0.5') or 0.5)   # sell at +50%
STOP_LOSS=float(os.environ.get('STOP_LOSS','0.3') or 0.3)       # sell at -30%
MAX_HOURS=float(os.environ.get('MAX_HOURS','24') or 24)         # sell after 24 hours
TP=2.0; SL=0.5; MAX_DAYS=7                                      # earlier rules, kept only for trades opened before 2026-11-29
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
    lines+=['Score **%d**/100 · Risk: %s'%(sc,risk),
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
# Simulated only. Nothing here (or anywhere in this repo) can buy or sell a real coin.
REASONS={'take_profit':'🎯 Take profit','stop_loss':'🛑 Stop loss','time_limit':'⏰ Time limit',
         'stopped out at −50%':'🛑 Stop loss (earlier rules)','closed after 7 days':'⏰ 7-day limit (earlier rules)'}

def rules_text(tp=None, sl=None, hours=None):
    tp=TAKE_PROFIT if tp is None else tp; sl=STOP_LOSS if sl is None else sl; hours=MAX_HOURS if hours is None else hours
    return '🎯 +%g%% take profit · 🛑 −%g%% stop loss · ⏰ %g h limit'%(tp*100,sl*100,hours)

def open_trade(s, p, now, practice=False, score_=None):
    """$10 paper buy at the quoted price plus COST (fee + slippage); exits pay COST too (see update_trade)."""
    fill=p['price']*(1+COST)
    s['trades'].append({'mint':p['mint'],'pool':p['pool'],'symbol':p['symbol'],'entry':p['price'],'fill':fill,'opened':now.isoformat(),
                        'units':STAKE/fill if fill else 0,'cash':0.0,'half_out':False,'status':'open','checks':[],'practice':practice,'score':score_,
                        'tp':TAKE_PROFIT,'sl':STOP_LOSS,'max_hours':MAX_HOURS})
    s['board_dirty']=True
    return s['trades'][-1]

def _close(t, px, now, reason):
    out=px*(1-COST)
    t['cash']+=t['units']*out; t['units']=0; t['status']='closed'; t['closed']=now.isoformat(); t['pnl']=round(t['cash']-STAKE,2)
    t['exit']=px; t['reason']=reason; t['last']=px
    return reason

def update_trade(t, px, now):
    """Apply the trade's sell rules at the current price. Returns the sell reason (or an earlier-rules event) or None."""
    if t['status']!='open' or not px or not t['entry']: return None
    mult=px/t['entry']; age=now-dt.datetime.fromisoformat(t['opened'])
    if 'tp' in t:                                                    # current rules: sell everything at the first rule hit
        if mult>=1+t['tp']: return _close(t,px,now,'take_profit')
        if mult<=1-t['sl']: return _close(t,px,now,'stop_loss')
        if age>=dt.timedelta(hours=t['max_hours']): return _close(t,px,now,'time_limit')
        t['last']=px; return None
    out=px*(1-COST)                                                  # earlier rules (trades opened before 2026-11-29)
    if not t['half_out'] and mult>=TP:
        sell=min(t['units'],STAKE/out); t['units']-=sell; t['cash']+=sell*out; t['half_out']=True; ev='took $10 out at 2x'
    else: ev=None
    if mult<=SL or age>=dt.timedelta(days=MAX_DAYS):
        ev=_close(t,px,now,'stopped out at −50%' if mult<=SL else 'closed after 7 days')
    t['last']=px; return ev

def value(t): return t['cash']+t['units']*(t.get('last') or t['entry'])*(1-COST)

def record(s, practice=False):
    ts=[t for t in s['trades'] if bool(t.get('practice'))==practice]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    pnl=sum(t['pnl'] for t in closed)+sum(value(t)-STAKE for t in opened)
    wins=sum(1 for t in closed if t['pnl']>0)
    return {'alerts':len(ts),'closed':len(closed),'wins':wins,'pnl':round(pnl,2)}

def scoreboard(s, practice=False, current=True):
    """Win rate, average return per trade and total P&L over finished trades. current=True: only trades opened under the
    present sell rules (each trade stores its rules); current=False: only trades from the earlier rules."""
    ts=[t for t in s['trades'] if bool(t.get('practice'))==practice and ('tp' in t)==current]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']
    wins=sum(1 for t in closed if t['pnl']>0); pnl=sum(t['pnl'] for t in closed)
    rets=[t['pnl']/STAKE for t in closed]
    best=max(closed,key=lambda t:t['pnl'],default=None); worst=min(closed,key=lambda t:t['pnl'],default=None)
    reasons={}
    for t in closed: reasons[t.get('reason','')]=reasons.get(t.get('reason',''),0)+1
    return {'trades':len(ts),'closed':len(closed),'open':len(opened),'wins':wins,'losses':len(closed)-wins,
            'win_rate':round(wins/len(closed),4) if closed else None,'avg_return':round(sum(rets)/len(rets),4) if rets else None,
            'pnl':round(pnl,2),'open_pnl':round(sum(value(t)-STAKE for t in opened),2),'reasons':reasons,
            'best':{'symbol':best['symbol'],'pnl':best['pnl']} if best else None,'worst':{'symbol':worst['symbol'],'pnl':worst['pnl']} if worst else None}

def summary(s):
    """What the radar-data branch publishes in summary.json (read by Kalshi Formula 6's 🏆 leaderboard)."""
    return {'live':record(s),'practice':record(s,practice=True),'scoreboard':scoreboard(s),'earlier_rules':scoreboard(s,current=False),
            'practice_scoreboard':scoreboard(s,practice=True),'rules':{'take_profit':TAKE_PROFIT,'stop_loss':STOP_LOSS,'max_hours':MAX_HOURS,
            'stake':STAKE,'cost_per_side':COST,'text':rules_text()},'paper_only':True}

LEDGER_COLS=('opened','closed','symbol','mint','practice','score','entry','exit','status','reason','pnl','return_pct','tp','sl','max_hours')
def ledger_csv(s):
    """Every paper trade, one row each (published as ledger.csv on the radar-data branch)."""
    import csv, io
    f=io.StringIO(); w=csv.writer(f); w.writerow(LEDGER_COLS)
    for t in sorted(s['trades'],key=lambda t:t['opened']):
        row=dict(t,practice=bool(t.get('practice')),return_pct=round(100*t['pnl']/STAKE,2) if t.get('pnl') is not None else '')
        w.writerow([row.get(c,'') if row.get(c) is not None else '' for c in LEDGER_COLS])
    return f.getvalue()

def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)
def _pct(x): return '—' if x is None else '%+.1f%%'%(x*100)
def _held(td):
    m=int(td.total_seconds()//60); return '%dm'%m if m<60 else '%dh %02dm'%(m//60,m%60)

def score_line(s):
    b=scoreboard(s)
    if not b['closed']: return 'Scoreboard: no finished trades yet · %d open'%b['open']
    return 'Scoreboard: %d finished · **%.0f%%** win rate · avg **%s** per trade · total **%s**'%(b['closed'],100*b['win_rate'],_pct(b['avg_return']),_money(b['pnl']))

def buy_embed(p, now):
    fill=p['price']*(1+COST)
    return {'title':'🟢 BUY · $%s · paper trade'%p['symbol'][:20],'color':5763719,
            'description':'Simulated **$10** buy at **%s** (%s after %.1f%% fees/slippage).\nSell rules, whichever comes first: %s\n'
                          '_Paper only: no real coins are bought._'%(price(p['price']),price(fill),COST*100,rules_text()),'timestamp':now.isoformat()}

def sell_embed(t, now, s):
    win=t['pnl']>0; label=REASONS.get(t.get('reason'),t.get('reason') or 'Sold')
    move=(t['exit']/t['entry']-1) if t.get('exit') and t['entry'] else 0
    lines=['Bought $10 at %s · sold at %s (price %s) after %s'%(price(t['entry']),price(t.get('exit') or 0),_pct(move),_held(now-dt.datetime.fromisoformat(t['opened']))),
           '%s **%s** (%s on $10, after fees)'%('✅ Win:' if win else '❌ Loss:',_money(t['pnl']),_pct(t['pnl']/STAKE)),
           score_line(s)]
    return {'title':'🔴 SELL · $%s · %s'%(t['symbol'][:20],label),'color':5763719 if win else 15548997,'description':'\n'.join(lines),
            'footer':{'text':'Paper trade only · not advice'},'timestamp':now.isoformat()}

def board_payload(s, now):
    b=scoreboard(s); old=scoreboard(s,current=False)
    rows=['**Rules:** $10 per alert · %s'%rules_text(),
          '**Finished trades:** %d (%d wins · %d losses)'%(b['closed'],b['wins'],b['losses']),
          '**Win rate:** %s'%('—' if b['win_rate'] is None else '%.0f%%'%(100*b['win_rate'])),
          '**Average return per trade:** %s'%_pct(b['avg_return']),
          '**Total P&L:** %s'%_money(b['pnl'])]
    if b['open']: rows.append('**Open now:** %d trade%s (%s if sold now)'%(b['open'],'' if b['open']==1 else 's',_money(b['open_pnl'])))
    if b['best']: rows.append('Best: $%s %s · Worst: $%s %s'%(b['best']['symbol'],_money(b['best']['pnl']),b['worst']['symbol'],_money(b['worst']['pnl'])))
    if old['trades']: rows.append('_Earlier rules (half out at 2x, −50%%, 7 days): %d trades, %s finished P&L._'%(old['trades'],_money(old['pnl'])))
    if b['closed']<30: rows.append('_Small sample: give it a few weeks before reading much into this._')
    return {'username':'Meme Radar','allowed_mentions':{'parse':[]},'embeds':[{'title':'📊 Meme Radar paper scoreboard','color':15844367,
            'description':'\n'.join(rows),'timestamp':now.isoformat(),'footer':{'text':'Paper trades only · high risk · not advice · updates itself'}}]}

def _split(hook):
    base,_,q=hook.partition('?'); return base,q

def post_message(hook, p, opener=urllib.request.urlopen):
    """POST and return the new message id (None on failure)."""
    base,q=_split(hook); url=base+'?wait=true'+('&'+q if q else '')
    try:
        req=urllib.request.Request(url,data=json.dumps(p).encode(),headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'},method='POST')
        with opener(req,timeout=20) as r: return json.loads(r.read().decode()).get('id')
    except Exception: return None

def edit_message(hook, mid, p, opener=urllib.request.urlopen):
    """PATCH an earlier webhook message. True, False (try later) or 'missing' (deleted: post a new one)."""
    base,q=_split(hook); url=base+'/messages/'+mid+('?'+q if q else '')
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
    keep=(now-dt.timedelta(days=30)).isoformat()                 # trades are the paper ledger: never pruned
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
        if send(HOOK,payload([alert(p,sc,parts,age,checks,holders,cluster(p)),buy_embed(p,now)])):
            s['alerted'][p['mint']]=now.isoformat(); open_trade(s,p,now,score_=sc); posts+=1
    # paper trades: refresh prices for open positions (up to 30 pools per call)
    opens=[t for t in s['trades'] if t['status']=='open']
    for i in range(0,len(opens),30):
        chunk=opens[i:i+30]
        try: px={q['pool']:q['price'] for q in pools(fetch(GT+'pools/multi/'+','.join(t['pool'] for t in chunk)+inc))}
        except Exception as e: log('price error',type(e).__name__); continue
        for t in chunk:
            ev=update_trade(t,px.get(t['pool']),now)
            if not ev: continue
            s['board_dirty']=True
            if dry or t.get('practice'): continue
            if t['status']=='closed': send(HOOK,payload([sell_embed(t,now,s)],ping=False))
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

def main():
    mode=os.environ.get('MODE','run'); dry=mode=='probe'
    if mode=='diagnose': diagnose(); return
    minutes=int(os.environ.get('PROBE_MINUTES','12')) if dry else MAX_MINUTES
    s=load(); start=time.time(); total=0; first=True
    try:
        while True:
            now=dt.datetime.now(dt.timezone.utc)
            n,top=tick(s,now,dry=dry); total+=n
            if not dry: update_board(s,now,force=first)                # refresh once per run, then whenever a trade opens or closes
            first=False
            if dry: print(now.strftime('%H:%M'),'top:',[(sc,sym,parts) for sc,sym,parts in top[:5]])
            if (time.time()-start)/60>=minutes: break
            save(s,now); time.sleep(POLL)
    finally: save(s,dt.datetime.now(dt.timezone.utc))
    print(json.dumps({'alerts':total,'record':record(s),'practice':record(s,practice=True),'scoreboard':scoreboard(s)}))
if __name__=='__main__': main()
