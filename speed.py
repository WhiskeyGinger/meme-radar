"""⏱️ Speed: how fast 🧠 smart-trades and 📣 call-check post a trade after it confirms on Solana (added 2026-12-09, owner's ask).

Every card those two channels post carries a "⏱️ posted Ns after the trade" line (time from the transaction's on-chain
blockTime to the moment we send it). Each delay is also kept for 7 days in s['speed'], and once a day a private ⏱️ Speed
report goes to the private ⏱️ speed-check channel (DISCORD_SPEED_WEBHOOK; the testing lab, DISCORD_WEBHOOK_URL, until it's set): typical (median) and slowest-10% delay per channel, the
single slowest post, and how many trades the ⚡ live connection caught versus the 15-second backup look.
Live log (owner's ask, 2026-12-09): every timed post also gets one line in ⏱️ speed-check as it happens (who, coin, delay,
⚡ live or 15s look, ⚠️ when slower than SLOW seconds). Lines go out from a background thread, a few gathered per message,
so the log never slows the trade cards down.
Read-only timing; nothing here changes what gets posted.
"""
import datetime as dt, os, queue, threading, time

HOOK=os.environ.get('DISCORD_SPEED_WEBHOOK','').strip()     # ⏱️ speed-check channel (private); else the testing lab
WHO={'username':'Odds & Ends · Speed','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/frog.png'}

KEEP_DAYS=7; MAX_ROWS=3000; REPORT_HOUR_UTC=13          # 13:00 UTC = 7 AM Central, before the 8 AM briefing
NAMES={'smart':'🧠 smart-trades','call':'📣 call-check'}
VIA={'live':'⚡ live','look':'15s look'}
CURRENT_VIA=None                                         # set by smart_feed.tick for the look in progress ('live' | 'look')

def lag_since(at_iso, now_ts):
    """Seconds from an ISO trade time to now_ts (never negative); None if the time can't be read."""
    try: return max(0.0, now_ts-dt.datetime.fromisoformat(at_iso).timestamp())
    except (TypeError, ValueError): return None

def stamp(lag):
    if lag is None: return ''
    if lag<90: return '⏱️ posted %ds after the trade'%round(lag)
    if lag<5400: return '⏱️ posted %dm after the trade'%round(lag/60)
    return '⏱️ posted %.1fh after the trade'%(lag/3600)

def with_stamp(footer_text, lag):
    st=stamp(lag)
    return '%s · %s'%(st, footer_text) if st else footer_text

SLOW=30; BATCH_WAIT=2.0; MAX_LINES=15
_Q=queue.Queue(); _worker=None; SEND=None                   # SEND(payload) -> bool; radar.py sets it when the webhook exists

def live_line(ch, who, side, sym, lag, via):
    icon='🧠' if ch=='smart' else '📣'
    v=VIA.get(via,'?'); warn=' ⚠️ slow' if lag is not None and lag>SLOW else ''
    return '%s %s %s %s $%s · **%s**%s · %s'%(icon,'🟢' if side=='BUY' else '🔴',who,'bought' if side=='BUY' else 'sold',
                                         (sym or '?')[:20],_fmt(lag),warn,v)

def _drain(send=None, sleep=time.sleep, once=False):
    while True:
        first=_Q.get(); lines=[first]; sleep(BATCH_WAIT)
        while len(lines)<MAX_LINES:
            try: lines.append(_Q.get_nowait())
            except queue.Empty: break
        try: (send or SEND)({**WHO,'allowed_mentions':{'parse':[]},'content':'\n'.join(lines)})
        except Exception as e: print('speed log error',type(e).__name__)
        if once: return

def log_live(line):
    """Queue one line for ⏱️ speed-check (no-op without SEND)."""
    global _worker
    if not SEND: return
    _Q.put(line)
    if _worker is None or not _worker.is_alive():
        _worker=threading.Thread(target=_drain,daemon=True); _worker.start()

def record(s, ch, lag, now, via=None, who=None, side=None, sym=None):
    if lag is None: return
    if who: log_live(live_line(ch,who,side,sym,lag,via or CURRENT_VIA))
    rows=s.setdefault('speed',[])
    rows.append({'ch':ch,'lag':round(lag,1),'via':via or CURRENT_VIA,'at':now.isoformat()})
    if len(rows)>MAX_ROWS: del rows[:len(rows)-MAX_ROWS]

def prune(s, now):
    cut=now-dt.timedelta(days=KEEP_DAYS)
    s['speed']=[r for r in s.get('speed') or [] if dt.datetime.fromisoformat(r['at'])>=cut]

def _pct(xs, q):
    xs=sorted(xs)
    if not xs: return None
    k=(len(xs)-1)*q; lo=int(k); hi=min(lo+1,len(xs)-1)
    return xs[lo]+(xs[hi]-xs[lo])*(k-lo)

def _fmt(x):
    if x is None: return '—'
    return '%ds'%round(x) if x<90 else '%dm'%round(x/60) if x<5400 else '%.1fh'%(x/3600)

def summary(s, now, hours=24):
    """{channel: {n, median, p90, worst, live, look}} for the last `hours`."""
    cut=now-dt.timedelta(hours=hours); out={}
    for r in s.get('speed') or []:
        if dt.datetime.fromisoformat(r['at'])<cut: continue
        o=out.setdefault(r['ch'],{'lags':[],'live':0,'look':0})
        o['lags'].append(r['lag'])
        if r.get('via') in ('live','look'): o[r['via']]+=1
    return {ch:{'n':len(o['lags']),'median':_pct(o['lags'],.5),'p90':_pct(o['lags'],.9),'worst':max(o['lags']),
                'live':o['live'],'look':o['look']} for ch,o in out.items()}

def report_payload(s, now, who=None):
    sm=summary(s,now); fields=[]
    for ch in ('smart','call'):
        v=sm.get(ch)
        if not v: fields.append({'name':NAMES[ch],'value':'No posts in the last 24 hours.','inline':False}); continue
        caught=v['live']+v['look']
        live='%d%% caught live (%d of %d)'%(round(100*v['live']/caught),v['live'],caught) if caught else 'live/backup split not known'
        fields.append({'name':NAMES[ch],'inline':False,'value':'**%d** posts · typical **%s** · slowest 10%% **%s+** · worst **%s**\n%s'%(
            v['n'],_fmt(v['median']),_fmt(v['p90']),_fmt(v['worst']),live)})
    p={'embeds':[{'title':'⏱️ Speed report · last 24 hours','color':0x3B82F6,
                  'description':'How long after a trade confirms on Solana each card reached Discord.',
                  'fields':fields,'footer':{'text':'Speed · measured from the on-chain block time · private'},'timestamp':now.isoformat()}],
       'allowed_mentions':{'parse':[]}}
    if who: p.update(who)
    return p

def daily(s, now, send, who=None):
    """Post the report once a day at REPORT_HOUR_UTC or later. Returns True when it was sent."""
    day=now.date().isoformat()
    if now.hour<REPORT_HOUR_UTC or s.get('speed_report')==day: return False
    prune(s,now)
    if send(report_payload(s,now,who)): s['speed_report']=day; return True
    return False
