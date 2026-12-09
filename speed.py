"""⏱️ Speed: how fast 🧠 smart-trades and 📣 call-check post a trade after it confirms on Solana (added 2026-12-09, owner's ask).

Every card those two channels post carries a "⏱️ posted Ns after the trade" line (time from the transaction's on-chain
blockTime to the moment we send it). Each delay is also kept for 7 days in s['speed'], and once a day a private ⏱️ Speed
report goes to the private ⏱️ speed-check channel (DISCORD_SPEED_WEBHOOK; the testing lab, DISCORD_WEBHOOK_URL, until it's set): typical (median) and slowest-10% delay per channel, the
single slowest post, and how many trades the ⚡ live connection caught versus the 15-second backup look.
Read-only timing; nothing here changes what gets posted.
"""
import datetime as dt, os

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

def record(s, ch, lag, now, via=None):
    if lag is None: return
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
