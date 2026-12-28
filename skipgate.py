"""A coin Barkeep rates SKIP is not sent (owner 2026-12-24). Same rule as skip-gate.mjs in whisk3y-ultimate-meme, read from 5-minute candles:
SKIP = liquidity under $8K. The two run rules (failed run, no run that doubled) stop no call since 2026-12-25 (owner's yes); the sheets decide. The scanner's own RugCheck comes before this.
No verdict yet (fewer than 2 candles, old candles, any error): the coin waits for one. Off switch: SKIP_GATE=off.
"""
import os
BAR,MIN_RUN,TOP,BOTTOM,ABOVE,BOUNCE,STOP,BUFFER,MAX_BARS,MIN_LIQ,MIN_AGE,MIN_BARS=300,2,.5,.65,.05,.05,.786,.02,24,8000,0,2   # no 30-minute wait any more (owner 2026-12-28)
def enabled(): return os.environ.get('SKIP_GATE','on').lower()!='off'
def level(lo,hi,x): return hi-x*(hi-lo)

def walk(bars, now):
    """Each candle is judged only from what was known when it closed. Returns the current run, an open setup, the last one, a broken run."""
    lo=hi=dip=trade=last=broke=None
    def see(p):
        nonlocal lo,hi,dip,broke
        if lo is None or p<lo: lo=hi=p; dip=None; return
        if p>hi: hi=p; dip=None; return
        if hi<lo*MIN_RUN: return
        if p<level(lo,hi,STOP): broke=True; lo=hi=p; dip=None; return
        if p<=level(lo,hi,TOP): dip=p if dip is None else min(dip,p)
    for i,(t,o,h,l,c) in enumerate(bars):
        closed=t+BAR<=now
        if trade and (l<=trade['stop'] or h>=trade['target'] or (closed and i-trade['i']>=MAX_BARS)): last=i; trade=None
        for p in ((o,l,h,c) if c>=o else (o,h,l,c)): see(p)
        if not closed or trade or dip is None or last==i: continue
        back=(hi-c)/(hi-lo)
        if TOP-ABOVE<=back<=BOTTOM and c>=dip*(1+BOUNCE) and c>o: trade={'i':i,'target':hi,'stop':level(lo,hi,STOP)*(1-BUFFER)}
    return lo,hi,trade,last,broke

def reason(bars, now, born=None, liq=None):
    """bars: [[start, open, high, low, close]] oldest first, seconds. The reason not to send it, or None."""
    bars=bars[-144:]
    if len(bars)<MIN_BARS or now-bars[-1][0]>25*60 or now<(born or bars[0][0])+MIN_AGE: return None
    if liq is not None and liq<MIN_LIQ: return 'thin'
    lo,hi,trade,last,broke=walk(bars,now)
    if trade or (last is not None and len(bars)-1-last<=2) or hi>=lo*MIN_RUN: return None
    return 'run_failed' if broke else 'no_run'

def judge(read, now, born=None, liq=None):
    """('skip', why) = do not send, ('ok', None) = send, ('wait', None) = no verdict yet, so it waits (owner 2026-12-24). read() gives the
    candles. Never raises: no answer is not a yes. SKIP_HOLD=off sends unchecked coins again."""
    wait=('ok' if os.environ.get('SKIP_HOLD','on').lower()=='off' else 'wait',None)
    if not enabled(): return 'ok',None
    if born and now<born+MIN_AGE: return wait
    try: bars=read()[-144:]
    except Exception: return wait
    if len(bars)<MIN_BARS or now-bars[-1][0]>25*60 or now<(born or bars[0][0])+MIN_AGE: return wait
    why=reason(bars,now,born,liq)
    return ('skip',why) if why=='thin' else ('ok',None)
