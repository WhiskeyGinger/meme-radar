"""📈 Volume Breakout (testing): catch Solana coins whose volume is surging on the 1-hour Trending list while the market cap is
still low, before the big callers pile in around $10M (owner's video notes, 2026-12-08). Paper-traded.

The video's method: GMGN.ai → Trending (not the Trenches) → all filters reset → Solana → 1-hour time frame → pick coins with
clear volume and price movement right now → check the chart and basic red flags → buy early on the volume signal, because at
~$10M+ the big KOLs buy with size, take a 20-30% move and leave late buyers behind.

GMGN has no public feed a bot may read, so the same list comes from GeckoTerminal's Solana Trending pools, 1-hour time frame
(also ranked by recent volume and price action). Every 15 minutes:
  1. Trending 1h, pages 1-2. No Trenches: the pool is at least MIN_AGE_H (1) hour old and off the Pump.fun curve
     (liquidity MIN_LIQ ($20K)+).
  2. Early: market cap MIN_MCAP-MAX_MCAP ($100K-$8M), so there is room before ~$10M.
  3. Volume breakout: last-hour volume VOL_H1 ($50K)+ and at least SURGE (3)x the coin's average hourly volume over 24 h.
  4. Price moving up: +MIN_CHG (10%) to +MAX_CHG (300%) in the hour (not already a blow-off), more buys than sells.
  5. Chart check (5-minute candles): price still within PULLBACK (25%) of the hour's high (not already dumping).
  6. Red flags (RugCheck): mint and freeze revoked, top 10 real wallets at most MAX_TOP10 (35%), linked insiders at most
     MAX_CLUSTER (10%), no RugCheck danger other than LP warnings.
  Pass all -> 🟢 paper BUY post with a "Buy on Pump.fun" button.

NOT MEASURED: GMGN's Hot Searches (what people are searching) has no public feed.

Paper trades: $10 at the price right after the post, plus a per-side cost by liquidity (radar.cost_for). Exits, checked every
15 minutes: 💰 +TAKE (50%), 🛑 −STOP (25%), ⏰ after MAX_HOURS (6) hours. One trade per coin, at most MAX_OPEN (10) open.
PAPER ONLY: no wallet, keys or order code. High risk, research only. Not advice.
"""
import datetime as dt, json, os, time
from pathlib import Path
import radar as R, cult as C, mitch as M

GT=R.GT
STATE_PATH=Path(os.environ.get('BREAKOUT_STATE_PATH','.state/breakout.json'))
HOOK=(os.environ.get('DISCORD_BREAKOUT_WEBHOOK','') or os.environ.get('DISCORD_WEBHOOK_URL','')).strip()  # own channel, else the 🧪 testing lab
NAME='Volume Breakout'
WHO={'username':'Odds & Ends · %s'%NAME,'avatar_url':R.WHO['avatar_url']}

def env(name, default): return float(os.environ.get(name,'') or default)
MIN_AGE_H=env('BREAKOUT_MIN_AGE_HOURS',1); MIN_LIQ=env('BREAKOUT_MIN_LIQUIDITY',2e4)
MIN_MCAP=env('BREAKOUT_MIN_MCAP',1e5); MAX_MCAP=env('BREAKOUT_MAX_MCAP',8e6)
VOL_H1=env('BREAKOUT_VOL_H1',5e4); SURGE=env('BREAKOUT_SURGE',3.0)
MIN_CHG=env('BREAKOUT_MIN_CHG',10); MAX_CHG=env('BREAKOUT_MAX_CHG',300); PULLBACK=env('BREAKOUT_PULLBACK',0.25)
MAX_TOP10=env('BREAKOUT_MAX_TOP10',35); MAX_CLUSTER=env('BREAKOUT_MAX_CLUSTER',10)
STAKE=10.0; TAKE=env('BREAKOUT_TAKE',0.5); STOP=env('BREAKOUT_STOP',0.25); MAX_HOURS=env('BREAKOUT_MAX_HOURS',6)
MAX_OPEN=int(env('BREAKOUT_MAX_OPEN',10))
VERSION='v1'
VERSION_TEXT='buy a 1h volume breakout under $8M; sell at +50%, −25% stop or after 6 hours'
SOURCES=('trending_pools?include=base_token&duration=1h&page=1','trending_pools?include=base_token&duration=1h&page=2')

def pause(sec=M.PAUSE):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

def rows_of(payload):
    """radar.pools rows plus the 24-hour volume (for the surge check)."""
    vol24={(p.get('attributes') or {}).get('address'):R.num(((p.get('attributes') or {}).get('volume_usd') or {}).get('h24'))
           for p in (payload or {}).get('data',[])}
    out=R.pools(payload)
    for p in out: p['vol24']=vol24.get(p['pool'],0.0)
    return out

def discover(fetch, log=print):
    found={}
    for src in SOURCES:
        try: rows=rows_of(fetch(GT+src))
        except Exception as e: log('trending error',type(e).__name__); rows=[]
        finally: pause()
        for p in rows:
            if p['mint'] not in found or p['liq']>found[p['mint']]['liq']: found[p['mint']]=p
    return list(found.values())

def surge(p):
    """Last-hour volume over the average hour of the last 24 h (None without 24 h volume)."""
    return round(p['vol_h1']/(p['vol24']/24),2) if p.get('vol24') else None

def market(p, now):
    """(passed, checks) for the trending-list checks (no extra calls)."""
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    age=(now-p['born']).total_seconds()/3600 if p.get('born') else 0
    add(age>=MIN_AGE_H and p['liq']>=MIN_LIQ,'Out of the trenches: %s old, %s liquidity'%(
        ('%.0f h'%age if age>=1 else '%d min'%(age*60)),R.usd(p['liq'])))
    add(MIN_MCAP<=p['mcap']<=MAX_MCAP,'Early: MC %s'%R.usd(p['mcap']))
    x=surge(p)
    add(p['vol_h1']>=VOL_H1 and x is not None and x>=SURGE,'Volume breakout: %s last hour (%s the usual hour)'%(
        R.usd(p['vol_h1']),'%.1fx'%x if x is not None else '?x'))
    add(MIN_CHG<=p['chg_h1']<=MAX_CHG,'Price %+.0f%% in 1h'%p['chg_h1'])
    add(p['buys']>p['sells'],'%d buys vs %d sells'%(p['buys'],p['sells']))
    return all(c[1] for c in checks), checks

def pulled_back(ohlcv):
    """How far the last 5-minute close is below the last hour's high (None when unreadable)."""
    try: rows=sorted(ohlcv['data']['attributes']['ohlcv_list'],key=lambda r:r[0])[-12:]
    except (KeyError,TypeError): return None
    highs=[R.num(r[2]) for r in rows if R.num(r[2])>0]
    if not highs or not R.num(rows[-1][4]): return None
    return round(1-R.num(rows[-1][4])/max(highs),3)

def red_flags(rc):
    """(passed, checks) from RugCheck's full report."""
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    auth=not rc.get('mintAuthority') and not rc.get('freezeAuthority')
    add(auth,'Mint & freeze revoked' if auth else 'Mint or freeze NOT revoked')
    d=C.distribution(rc)
    add(d and d['top10']<=MAX_TOP10,'Top 10 real wallets %s'%('%.0f%%'%d['top10'] if d else '?'))
    add(d and d['cluster']<=MAX_CLUSTER,'Linked insiders %s'%('%.1f%%'%d['cluster'] if d else '?'))
    danger=[r.get('name') for r in (rc.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp' not in (r.get('name') or '').lower()]
    if rc.get('rugged'): danger.insert(0,'flagged as rugged')
    add(not danger,'Danger: '+', '.join(danger[:2]) if danger else 'No RugCheck dangers')
    return all(c[1] for c in checks), checks

def scan(s, now, fetch=R.get, log=print):
    """Rows for every trending coin: {'mint','symbol','ok','checks','p'}; the costlier checks run only for coins still passing."""
    held={t['mint'] for t in s.get('trades',[])}; rows=[]
    for p in discover(fetch,log):
        if p['mint'] in held: continue                                               # one trade per coin, ever
        ok,checks=market(p,now)
        if ok:
            try: pb=pulled_back(fetch(GT+'pools/%s/ohlcv/minute?aggregate=5&limit=12&currency=usd&token=%s'%(p['pool'],p['mint'])))
            except Exception as e: log('candles error',p['symbol'],type(e).__name__); pb=None
            finally: pause()
            checks.append(('Chart: %s below the hour\'s high'%('%.0f%%'%(100*pb) if pb is not None else '?'),pb is not None and pb<=PULLBACK))
            ok=checks[-1][1]
        if ok:
            try: rc=fetch(R.RC_FULL%p['mint'])
            except Exception as e: log('rugcheck',p['symbol'],getattr(e,'code',type(e).__name__)); rc=None
            finally: pause(1.5)
            if rc: ok2,more=red_flags(rc); checks+=more; ok=ok2
            else: checks.append(('RugCheck report unavailable',False)); ok=False
        rows.append({'mint':p['mint'],'symbol':p['symbol'],'name':p['name'],'ok':ok,'checks':checks,'p':p})
    log('trending 1h: %d coins · %d passed'%(len(rows),sum(r['ok'] for r in rows)))
    return sorted(rows,key=lambda r:(r['ok'],sum(c[1] for c in r['checks'])),reverse=True)

# --- paper trades (simulated only) ---------------------------------------------------------------------------------------------
def open_trade(s, row, px, now):
    cost=R.cost_for(row['p']); fill=px*(1+cost)
    t={'mint':row['mint'],'symbol':row['symbol'],'pool':row['p']['pool'],'opened':now.isoformat(),'entry':px,'fill':fill,
       'units':STAKE/fill,'left':STAKE/fill,'cash':0.0,'cost':cost,'version':VERSION,'status':'open','last':px,'high':px,'events':[],
       'mcap':row['p']['mcap'],'rules':{'take':TAKE,'stop':STOP,'hours':MAX_HOURS}}
    s.setdefault('trades',[]).append(t); return t

value=M.value; ret=M.ret

SPIKE=20   # a quote 20x+ the one seen 15 minutes earlier is treated as a bad quote until the next check repeats it

def plausible(t, px):
    """False for a one-off bad quote (Dec 9-25: 40 trades "sold" at 7,000x-27,000x the buy price, e.g. $0.0001 -> $2.94,
    which made the record read +$1.15M). A real jump is used once the next check sees about the same price."""
    if px<=SPIKE*t['last']: t.pop('suspect',None); return True
    first=t.get('suspect'); t['suspect']=px
    if first and 0.5<=px/first<=2: t['confirmed']=True; return True
    return False

def bad_price(t):
    """A closed trade sold at SPIKE x+ its buy price on a quote nobody confirmed: left out of the record."""
    return t['status']=='closed' and not t.get('confirmed') and any(e[2]>SPIKE*t['entry'] for e in t.get('events',[]))

def step(t, px, now):
    """Apply the exit rules at price px. Returns 'take', 'stop', 'time' or None."""
    r=t['rules']; t['last']=px; t['high']=max(t['high'],px); x=px/t['entry']
    kind='take' if x>=1+r['take'] else 'stop' if x<=1-r['stop'] else 'time' if M.ago_h(t['opened'],now)>=r['hours'] else None
    if kind: M._sell(t,t['left'],px,now,kind); t['status']='closed'
    return kind

def scoreboard(s, version=VERSION):
    ts=[t for t in s.get('trades',[]) if t.get('version')==version]; bad=[t for t in ts if bad_price(t)]
    ts=[t for t in ts if t not in bad]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']; rets=[ret(t) for t in closed]
    return {'version':version,'trades':len(ts),'bad_prices':len(bad),'open':len(opened),'closed':len(closed),'wins':sum(1 for x in rets if x>0),
            'win_rate':round(sum(1 for x in rets if x>0)/len(rets),3) if rets else None,'avg_return':round(sum(rets)/len(rets),4) if rets else None,
            'pnl':round(sum(value(t)-STAKE for t in closed),2),'open_pnl':round(sum(value(t)-STAKE for t in opened),2),
            'best':max(rets) if rets else None}

# --- Discord ------------------------------------------------------------------------------------------------------------------
def buy_embed(r, t, now):
    p=r['p']
    lines=['MC %s · liquidity %s · %s volume last hour'%(R.usd(p['mcap']),R.usd(p['liq']),R.usd(p['vol_h1'])),
           ' · '.join('✅ '+txt for txt,ok in r['checks']),
           'Simulated **$10** buy at %s (+%.1f%% cost). Rules: 💰 +%d%% · 🛑 −%d%% · ⏰ sold after %g h'%(
               R.price(t['entry']),t['cost']*100,TAKE*100,STOP*100,MAX_HOURS),
           '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s) · [GMGN](https://gmgn.ai/sol/token/%s)'%(
               p['pool'],r['mint'],r['mint']),'`%s`'%r['mint']]
    return {'title':'🟢 VOLUME BREAKOUT · $%s · paper buy'%r['symbol'][:20],'description':C.cut('\n'.join(lines),4000),'color':5763719,
            'footer':{'text':'Testing · paper only · not advice'},'timestamp':now.isoformat()}

EVENT={'take':'💰 Sold at +%d%%'%(TAKE*100),'stop':'🛑 Stopped out at −%d%%'%(STOP*100),'time':'⏰ Sold after %g hours'%MAX_HOURS}

def event_embed(kind, t, now):
    r=ret(t)
    return {'title':'%s · $%s'%(EVENT[kind],t['symbol'][:20]),'color':5763719 if r>0 else 15548997,
            'description':'Bought at %s · sold at %s\n$10 → **$%.2f** (%s)'%(R.price(t['entry']),R.price(t['last']),value(t),R._pct(r)),
            'footer':{'text':'Paper trade only · not advice'},'timestamp':now.isoformat()}

def board_payload(s, rows, now):
    b=scoreboard(s); opened=[t for t in s.get('trades',[]) if t['status']=='open']
    lines=['**Trades:** %d (%d open · %d finished)'%(b['trades'],b['open'],b['closed'])]
    if b['closed']: lines.append('**Finished:** %s win rate · avg %s per trade · total %s · best %s'%(
        '%.0f%%'%(100*b['win_rate']),R._pct(b['avg_return']),R._money(b['pnl']),R._pct(b['best'])))
    if b.get('bad_prices'): lines.append('-# %d trade%s left out: sold on a bad price quote (%dx+ the buy price in 15 minutes).'%(
        b['bad_prices'],'' if b['bad_prices']==1 else 's',SPIKE))
    if opened: lines.append('**Open:** '+' · '.join('$%s %.2fx'%(t['symbol'][:10],t['last']/t['entry']) for t in opened[:8])+' · %s if sold now'%R._money(b['open_pnl']))
    near=[r for r in rows if not r['ok']][:5]
    fields=[{'name':'📊 Scoreboard · %s'%VERSION,'value':C.cut('\n'.join(lines)),'inline':False}]
    if near: fields.append({'name':'👀 Closest right now','value':C.cut('\n'.join('$%s · missing: %s'%(r['symbol'][:12],'; '.join(t for t,ok in r['checks'] if not ok)) for r in near)),'inline':False})
    desc=('Video method: the 1-hour **Trending** list (not the Trenches), coins whose volume is surging (%gx their usual hour, %s+) and price '
          'is rising, caught under %s before the big callers pile in around $10M. **%s.**'%(SURGE,R.usd(VOL_H1),R.usd(MAX_MCAP),VERSION_TEXT.capitalize()))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'📈 %s · scoreboard'%NAME,'color':5763719,'description':desc,
            'fields':fields,'timestamp':now.isoformat(),'footer':{'text':'Testing · paper only · high risk · not advice · updates every 15 min'}}]}

def update_board(s, payload, post=None, edit=None):
    if not HOOK: return 'no_webhook'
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
    for k,v in (('trades',[]),('board',{})): s.setdefault(k,v)
    return s

def save(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def run(s, now, fetch=R.get, send=None, log=print, preview=False, clock=None):
    """One pass: exits on open trades, then the scan and new paper buys. preview=True posts, buys and saves nothing."""
    clock=clock or (lambda: now); send=send or (lambda p: R.deliver(HOOK,p))
    if not preview:
        opens=[t for t in s['trades'] if t['status']=='open']
        px=M.price_of(fetch,[t['pool'] for t in opens]) if opens else {}
        for t in opens:
            if px.get(t['pool']) and plausible(t,px[t['pool']]):
                ev=step(t,px[t['pool']],now)
                if ev: send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[event_embed(ev,t,now)],'components':R.buy_button(t['mint'],R.SELL_LABEL)})
    rows=scan(s,now,fetch,log)
    for r in rows[:15]: log('%s %-10s %s'%('BUY ' if r['ok'] else 'fail',r['symbol'][:10],'; '.join(t for t,ok in r['checks'] if not ok)))
    if preview: return rows,[]
    new=[]
    for r in [r for r in rows if r['ok']]:
        if sum(1 for t in s['trades'] if t['status']=='open')>=MAX_OPEN: break
        if not r['p']['price']: continue
        t=open_trade(s,r,r['p']['price'],now)
        msg={**WHO,'allowed_mentions':{'parse':[]},'embeds':[buy_embed(r,t,now)],'components':R.buy_button(r['mint'])}
        if not send(msg): s['trades'].remove(t); continue
        after=M.price_of(fetch,[t['pool']]).get(t['pool'])                     # results start when the post is visible
        if after: t['entry']=after; t['fill']=after*(1+t['cost']); t['units']=t['left']=STAKE/t['fill']; t['last']=t['high']=after
        t['opened']=clock().isoformat(); new.append(t)
    s['last_run']=now.isoformat()
    update_board(s,board_payload(s,rows,now))
    return rows,new

def summary(s):
    return {'name':NAME,'version':VERSION,'version_text':VERSION_TEXT,'scoreboard':scoreboard(s),'last_run':s.get('last_run'),'paper_only':True}

EVERY_MIN=15

def main():
    mode=os.environ.get('MODE','run'); passes=int(os.environ.get('PASSES','1') or 1); s=load()
    clock=lambda: dt.datetime.now(dt.timezone.utc); start=clock()
    for i in range(passes):
        if i: time.sleep(max(0,(start+dt.timedelta(minutes=EVERY_MIN*i)-clock()).total_seconds()))
        rows,new=run(s,clock(),preview=mode=='preview',clock=clock)
        if mode!='preview': save(s)
        print(json.dumps({'pass':i+1,'checked':len(rows),'new_paper_buys':[t['symbol'] for t in new],'scoreboard':scoreboard(s)}),flush=True)

if __name__=='__main__': main()
