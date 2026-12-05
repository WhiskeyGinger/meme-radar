"""🎓 Graduates backtest: replays every finished graduate paper trade on GeckoTerminal minute candles and asks what would
have happened under stricter buy rules. Read-only: it posts nothing, never touches the ledger and never trades.

What it can test honestly (prices don't change after the fact):
  - score cap        skip coins scoring at or above a cap (the hottest coins may be buying the top)
  - recheck          wait 1-3 minutes after the signal, skip if the price fell, otherwise buy at the later price
  - graduation gap   skip coins already far above their graduation price
  - run-up           skip coins that ran up a lot in the 10 minutes before the buy
  - serial creator   creator launched 3+ other coins (today's RugCheck count; can only be higher than at buy time)
What it can't: linked wallets, clone balances and heavy selling, because today's RugCheck report shows a coin after its crash
and GeckoTerminal only keeps a pool's latest trades. Those keep collecting live in radar.py's log-only filters.

Every rule is compared with the same replay of the unfiltered trades (the baseline), so candle-replay error cancels out.
Usage: python backtest.py STATE.json OUT_DIR
"""
import datetime as dt, json, os, sys, time
from pathlib import Path
import radar as R

TAKE_PROFIT=0.5; STOP_LOSS=0.3; MAX_HOURS=24.0
SCORE_CAPS=(85,90,95)
RECHECKS=[(d,x) for d in (1,2,3) for x in (0.0,0.05,0.10)]      # wait d minutes, skip if price fell more than x
GAP_CAPS=(1.5,2.0,3.0)                                           # skip if entry ≥ this × graduation price
RUNUP_CAPS=(1.3,1.5,2.0)                                         # skip if entry ≥ this × price 10 minutes earlier
FAST=15                                                          # a stop loss within 15 minutes counts as a fast dump
PAUSE=float(os.environ.get('BT_PAUSE','2.2'))                    # GeckoTerminal free tier: about 30 calls a minute

def ts(x): return dt.datetime.fromisoformat(x).timestamp()

# --- candles ------------------------------------------------------------------------------------------------------------------
def parse_ohlcv(payload):
    """[[t, open, high, low, close], ...] oldest first from a GeckoTerminal ohlcv response."""
    try: rows=payload['data']['attributes']['ohlcv_list']
    except (KeyError,TypeError): return []
    return sorted([int(r[0]),R.num(r[1]),R.num(r[2]),R.num(r[3]),R.num(r[4])] for r in rows or [])

def fetch_candles(fetch, pool, start, end, pause=PAUSE, sleep=time.sleep):
    """Minute candles covering start..end (unix seconds), newest page first, at most 3 pages of 1000."""
    out={}; before=int(end)+60
    for _ in range(3):
        rows=parse_ohlcv(fetch(R.GT+'pools/%s/ohlcv/minute?aggregate=1&limit=1000&before_timestamp=%d&currency=usd'%(pool,before)))
        sleep(pause)
        for r in rows: out[r[0]]=r
        if not rows or rows[0][0]<=start or len(rows)<1000: break
        before=rows[0][0]
    return sorted(out.values())

def price_at(candles, t):
    """Close of the last minute that finished by time t (pools with no trades in a minute have no candle: last close holds)."""
    px=0.0
    for c in candles:
        if c[0]+60>t: break
        px=c[4]
    return px

def simulate(candles, entry_t, entry, tp=TAKE_PROFIT, sl=STOP_LOSS, hours=MAX_HOURS):
    """Sell rules on minute candles from the first full minute after the buy. Stop loss is checked before take profit inside a
    minute (the cautious reading) and a gap through a level exits at the minute's open. Returns (reason, exit, minutes held)."""
    if not entry: return None
    first=(int(entry_t)//60+1)*60; stop=entry_t+hours*3600; lo=entry*(1-sl); hi=entry*(1+tp); last=entry
    for t,o,h,l,c in candles:
        if t<first: continue
        if t+60>stop: break                                       # minute ends after the time limit
        if l<=lo: return 'stop_loss',min(o,lo),(t+60-entry_t)/60
        if h>=hi: return 'take_profit',max(o,hi),(t+60-entry_t)/60
        last=c
    return 'time_limit',last,hours*60

def pnl(entry, exit_, cost):
    return round(R.STAKE*(exit_*(1-cost))/(entry*(1+cost))-R.STAKE,2) if entry and exit_ else 0.0

# --- one trade ----------------------------------------------------------------------------------------------------------------
def entry_time(t): return ts(t.get('entry_at') or t['opened'])

def grad_gap(candles, born, entry):
    """entry ÷ graduation price (the pool's first-minute open), None if the first minute isn't in the candles."""
    if not candles or not born or candles[0][0]>born+120 or not candles[0][1]: return None
    return entry/candles[0][1]

def replay(t, candles, born=None):
    """Everything the rules need for one trade, from its candles."""
    et=entry_time(t); e=t['entry']; c=t.get('cost',R.COST)
    sim=simulate(candles,et,e,t.get('tp',TAKE_PROFIT),t.get('sl',STOP_LOSS),t.get('max_hours',MAX_HOURS))
    ten=price_at(candles,et-600)
    out={'symbol':t['symbol'],'mint':t['mint'],'pool':t['pool'],'practice':bool(t.get('practice')),'score':t.get('score'),
         'actual_reason':t.get('reason'),'actual_pnl':t.get('pnl'),'cost':c,'entry':e,'entry_t':et,
         'gap':grad_gap(candles,born,e),'runup':(e/ten) if ten else None,'recheck':{}}
    if sim: out.update(reason=sim[0],pnl=pnl(e,sim[1],c),minutes=round(sim[2],1))
    else: out.update(reason=None,pnl=0.0,minutes=None)
    for d in (1,2,3):
        px=price_at(candles,et+d*60)
        if not px: out['recheck'][d]=None; continue
        s2=simulate(candles,et+d*60,px,t.get('tp',TAKE_PROFIT),t.get('sl',STOP_LOSS),t.get('max_hours',MAX_HOURS))
        out['recheck'][d]={'move':px/e-1,'reason':s2[0],'pnl':pnl(px,s2[1],c),'minutes':round(s2[2]+d,1)}
    return out

# --- rules --------------------------------------------------------------------------------------------------------------------
def tally(rows, label, skipped=()):
    """Scoreboard for one rule. rows = trades bought (each with reason, pnl, minutes); skipped = replays the rule passed on."""
    n=len(rows); w=sum(1 for r in rows if r['reason']=='take_profit')
    return {'rule':label,'trades':n,'skipped':len(skipped),'wins':w,'win_rate':round(w/n,3) if n else None,
            'pnl':round(sum(r['pnl'] for r in rows),2),'avg_return':round(sum(r['pnl'] for r in rows)/n/R.STAKE,4) if n else None,
            'fast_dumps':sum(1 for r in rows if r['reason']=='stop_loss' and (r['minutes'] or 0)<=FAST),
            'winners_skipped':sum(1 for r in skipped if r['reason']=='take_profit'),
            'fast_dumps_skipped':sum(1 for r in skipped if r['reason']=='stop_loss' and (r['minutes'] or 0)<=FAST)}

def split(rs, skip):
    return [r for r in rs if not skip(r)],[r for r in rs if skip(r)]

def rules(rs):
    """Every rule's scoreboard on the same replayed trades."""
    out=[tally(rs,'Baseline (replay of every trade)')]
    for cap in SCORE_CAPS:
        kept,sk=split(rs,lambda r,cap=cap:(r['score'] or 0)>=cap)
        out.append(tally(kept,'Skip score %d+'%cap,sk))
    for d,x in RECHECKS:
        bought=[]; skipped=[]
        for r in rs:
            k=r['recheck'].get(d)
            if k is None or k['move']<-x: skipped.append(r)
            else: bought.append(dict(k))
        out.append(tally(bought,'Recheck after %d min, skip if down %s'%(d,'at all' if not x else 'more than %d%%'%(x*100)),skipped))
    for g in GAP_CAPS:
        kept,sk=split(rs,lambda r,g=g:r['gap'] is not None and r['gap']>=g)
        out.append(tally(kept,'Skip if %.1fx+ graduation price'%g,sk))
    for u in RUNUP_CAPS:
        kept,sk=split(rs,lambda r,u=u:r['runup'] is not None and r['runup']>=u)
        out.append(tally(kept,'Skip if up %d%%+ in last 10 min'%round((u-1)*100),sk))
    if any(r.get('creator_tokens') is not None for r in rs):
        kept,sk=split(rs,lambda r:(r.get('creator_tokens') or 0)>=R.FILTER_CREATOR_COINS)
        out.append(tally(kept,'Skip serial creators (%d+ other coins, today\'s count)'%R.FILTER_CREATOR_COINS,sk))
    return out

def buckets(rs, key, edges, fmt):
    """Win rate and P&L by ranges of one number (score, graduation gap, run-up)."""
    out=[]
    for lo,hi in zip(edges,edges[1:]):
        xs=[r for r in rs if r.get(key) is not None and lo<=r[key]<hi]
        if xs: out.append(dict(tally(xs,fmt(lo,hi)),range=[lo,hi]))
    return out

# --- run ----------------------------------------------------------------------------------------------------------------------
def graduate_trades(s):
    return [t for t in s.get('trades',[]) if R.strategy_of(t)=='graduate' and t['status']=='closed' and t.get('entry') and 'tp' in t]

def creator_tokens(report):
    ct=report.get('creatorTokens')
    if isinstance(ct,dict): ct=ct.get('tokens') or ct.get('items')
    return len(ct) if isinstance(ct,list) else None

def run(s, fetch=R.get, log=print, sleep=time.sleep, cache=None, rugcheck=True):
    cache=cache if cache is not None else {}
    ts_=graduate_trades(s); log('graduate trades to replay:',len(ts_))
    born={}
    need=sorted({t['pool'] for t in ts_})
    for i in range(0,len(need),30):
        try:
            for p in R.pools(fetch(R.GT+'pools/multi/'+','.join(need[i:i+30])+'?include=base_token')):
                if p['born']: born[p['pool']]=p['born'].timestamp()
        except Exception as e: log('pool info error',type(e).__name__)
        sleep(PAUSE)
    win={}                                                       # one candle window per pool, covering all its trades
    for t in ts_:
        et=entry_time(t); a,b=win.get(t['pool'],(et,et))
        win[t['pool']]=(min(a,et-900,born.get(t['pool'],et)),max(b,et+t.get('max_hours',MAX_HOURS)*3600))
    for key,(start,end) in win.items():
        if cache.get(key) and cache[key][0][0]<=start+120 and cache[key][-1][0]>=min(end,time.time())-3600: continue   # earlier run's copy
        try: cache[key]=fetch_candles(fetch,key,start,end,sleep=sleep)
        except Exception as e: log('candles error',key,getattr(e,'code',type(e).__name__)); cache[key]=[]
    rs=[]; missing=[]
    for t in ts_:
        if not cache.get(t['pool']): missing.append(t['symbol']); continue
        rs.append(replay(t,cache[t['pool']],born.get(t['pool'])))
    if rugcheck:
        seen={}
        for r in rs:
            if r['mint'] not in seen:
                try: seen[r['mint']]=creator_tokens(fetch(R.RC_FULL%r['mint']))
                except Exception as e: log('rugcheck error',r['symbol'],getattr(e,'code',type(e).__name__)); seen[r['mint']]=None
                sleep(1.5)
            r['creator_tokens']=seen[r['mint']]
    rs=[r for r in rs if r['reason']]
    agree=sum(1 for r in rs if r['reason']==r['actual_reason'])
    return {'made':dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'),'trades':len(ts_),'replayed':len(rs),'no_candles':missing,
            'replay_check':{'same_outcome':agree,'of':len(rs),'actual_pnl':round(sum(r['actual_pnl'] or 0 for r in rs),2),
                            'replay_pnl':round(sum(r['pnl'] for r in rs),2)},
            'rules':rules(rs),
            'by_score':buckets(rs,'score',[0,70,80,90,101],lambda a,b:'Score %d-%d'%(a,min(b,100)-1 if b<101 else 100)),
            'by_gap':buckets(rs,'gap',[0,1,1.5,2,3,1e9],lambda a,b:'%.1fx-%s graduation price'%(a,'%.1fx'%b if b<1e9 else 'up')),
            'by_runup':buckets(rs,'runup',[0,1,1.15,1.3,1.5,1e9],lambda a,b:'%+d%% to %s in last 10 min'%(round((a-1)*100),'%+d%%'%round((b-1)*100) if b<1e9 else 'up')),
            'by_creator':buckets(rs,'creator_tokens',[0,1,3,1e9],lambda a,b:{0:'Creator: no other coins',1:'Creator: 1-2 other coins'}.get(a,'Creator: 3+ other coins')),
            'trades_detail':rs}

def _money(x): return R._money(x)
def report_md(res):
    """Readable summary (backtest.md)."""
    rc=res['replay_check']
    L=['# 🎓 Graduates backtest · %s'%res['made'],'',
       'Replayed **%d** of %d finished graduate trades on minute candles (%d had no candles).'%(res['replayed'],res['trades'],len(res['no_candles'])),
       'Replay check: same outcome as the real trade on %d of %d; real P&L %s vs replay %s.'%(rc['same_outcome'],rc['of'],_money(rc['actual_pnl']),_money(rc['replay_pnl'])),
       'Compare each rule with the baseline line, not with the real P&L. Small samples: treat differences of a few trades as noise.','']
    def table(title, rows):
        L.extend(['## '+title,'','| Rule | Trades | Win rate | P&L | Fast dumps (≤%dm) | Skipped | Winners skipped | Fast dumps skipped |'%FAST,'|---|---|---|---|---|---|---|---|'])
        for r in rows:
            L.append('| %s | %d | %s | %s | %d | %d | %d | %d |'%(r['rule'],r['trades'],'—' if r['win_rate'] is None else '%d%%'%round(r['win_rate']*100),
                     _money(r['pnl']),r['fast_dumps'],r['skipped'],r['winners_skipped'],r['fast_dumps_skipped']))
        L.append('')
    table('Rules',res['rules'])
    for k,title in (('by_score','By score'),('by_gap','By price vs graduation'),('by_runup','By run-up before the buy'),('by_creator','By creator history')):
        if res[k]: table(title,res[k])
    return '\n'.join(L)

def main():
    state=Path(sys.argv[1] if len(sys.argv)>1 else '.state/radar.json'); out=Path(sys.argv[2] if len(sys.argv)>2 else 'out')
    out.mkdir(parents=True,exist_ok=True); cp=out/'candles.json'
    cache=json.loads(cp.read_text()) if cp.exists() else {}
    res=run(json.loads(state.read_text()),cache=cache)
    cp.write_text(json.dumps(cache))
    (out/'backtest.json').write_text(json.dumps(res,indent=1))
    (out/'backtest.md').write_text(report_md(res))
    print(report_md(res))
if __name__=='__main__': main()
