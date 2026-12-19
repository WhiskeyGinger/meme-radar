"""🧪 Strategy lab replay: runs every lab sell strategy (lab.py) over the minute-by-minute price history of past paper trades.

The live lab only tests coins bought from 2026-12-07. This replays every finished v2 trade before that (posted and practice,
🐸 radar and 🎓 graduates) from GeckoTerminal's free 1-minute candles, so the strategies can be compared on hundreds of past
coins straight away. Within each minute the price is taken as open → low → high → close: the stop is checked before the target,
the cautious order, so no strategy gets credit for a lucky minute.

Candles are cached (replay-data branch, candles.json) so each coin is fetched once; a coin with no candles at all counts as
unpriceable and is left out. Posts one 🧪 replay board to the private radar channel (DISCORD_WEBHOOK_URL), edited in place on
reruns. Changes no alert, trade or member post. Run by .github/workflows/replay.yml.
"""
import datetime as dt, json, os, sys, time, urllib.request
from pathlib import Path
import lab as L

GT='https://api.geckoterminal.com/api/v2/networks/solana/pools/%s/ohlcv/minute?aggregate=1&limit=1000&currency=usd&before_timestamp=%d'
UA={'User-Agent':'MemeRadar/1.0','Accept':'application/json'}
STATE=Path(os.environ.get('REPLAY_DIR','.replay'))
HOOK=os.environ.get('DISCORD_WEBHOOK_URL','').strip()
PER_MIN=int(os.environ.get('REPLAY_CALLS_PER_MIN','15') or 15)      # GeckoTerminal's free limit is 30/min: stay well under it
MAX_CALLS=int(os.environ.get('REPLAY_MAX_CALLS','600') or 600)
COST=0.015
HOURS=25            # 24h of candles + 1: strategies that hold longer (the ladder) are closed at the window's last price
WHO={'username':'Odds & Ends · Meme Radar','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/frog.png'}

def ts(iso): return int(dt.datetime.fromisoformat(iso).timestamp())

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=20) as r: return json.loads(r.read().decode())

def candles_for(t, fetch, pause):
    """1-minute candles [[ts,o,h,l,c], ...] (oldest first) from the trade's entry to HOURS later. None if none could be read."""
    start=ts(t['entry_at']); end=start+HOURS*3600; out={}; before=end
    while before>start:
        try: rows=((fetch(GT%(t['pool'],before)).get('data') or {}).get('attributes') or {}).get('ohlcv_list') or []
        except Exception as e:
            if getattr(e,'code',None)==404: break                        # pool gone from GeckoTerminal
            raise
        finally: pause()
        rows=[r for r in rows if start<=int(r[0])<end]
        for r in rows: out[int(r[0])]=[int(r[0])]+[float(x) for x in r[1:5]]
        if len(rows)<900: break                                         # no older candles inside the window
        before=min(int(r[0]) for r in rows)
    return [out[k] for k in sorted(out)] or None

def replay(t, cs, cost=COST):
    """Run every strategy over the candles. Returns the shadow trade (with t['lab']) or None."""
    sh={'version':'v2','entry':t['entry'],'fill':t['fill'],'entry_at':t['entry_at'],'opened':t['opened'],
        'safety':t.get('safety'),'dry':t.get('dry'),'mint':t['mint'],'symbol':t.get('symbol'),'score':t.get('score'),
        'strategy':t.get('strategy')}
    L.start(sh,t.get('cost',cost),since='')
    if 'lab' not in sh: return None
    first=ts(t['entry_at'])
    for c in cs:
        if c[0]<=first: continue                                        # the trade's own minute: price before the buy is unknown
        at=dt.datetime.fromtimestamp(c[0]+30,dt.timezone.utc)
        for i,px in enumerate((c[1],c[3],c[2],c[4])): L.update(sh,px,at,can_enter=i in (0,3))   # a delayed buy needs a real open/close
    end=dt.datetime.fromisoformat(t['entry_at'])+dt.timedelta(hours=HOURS+1)
    L.update(sh,None,end)                                               # anything still open closes at its last price
    return sh

def wanted(t, now):
    return (t.get('version')=='v2' and t.get('entry') and t.get('fill') and t.get('entry_at') and t.get('pool')
            and t['entry_at']<L.LAB_FROM and dt.datetime.fromisoformat(t['entry_at'])<now-dt.timedelta(hours=HOURS))

def post_board(embed, state, opener=urllib.request.urlopen):
    """Post the replay board once, then edit it in place."""
    if not HOOK: print('no DISCORD_WEBHOOK_URL: board not posted'); return
    body=json.dumps({**WHO,'allowed_mentions':{'parse':[]},'embeds':[embed]}).encode()
    base,_,q=HOOK.partition('?'); h={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'}
    if state.get('board_id'):
        try:
            with opener(urllib.request.Request(base+'/messages/'+state['board_id']+('?'+q if q else ''),data=body,headers=h,method='PATCH'),timeout=20): return
        except urllib.error.HTTPError as e:
            if e.code!=404: print('board edit failed',e.code); return
    try:
        with opener(urllib.request.Request(base+'?wait=true'+('&'+q if q else ''),data=body,headers=h,method='POST'),timeout=20) as r:
            state['board_id']=json.loads(r.read().decode())['id']
    except urllib.error.HTTPError as e:                                 # webhook gone or refused: keep the results, publish them anyway
        print('board post failed',e.code,'(webhook deleted or refused?)')

def main(radar_path, now=None, fetch=get, pause=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    pause=pause or (lambda: time.sleep(60/PER_MIN))
    STATE.mkdir(exist_ok=True); cpath=STATE/'candles.json'; spath=STATE/'state.json'
    cache=json.loads(cpath.read_text()) if cpath.exists() else {}
    state=json.loads(spath.read_text()) if spath.exists() else {}
    trades=[t for t in json.loads(Path(radar_path).read_text()).get('trades',[]) if wanted(t,now)]
    calls=0
    for t in trades:
        key=t['mint']+'@'+t['entry_at']
        if key in cache or calls>=MAX_CALLS: continue
        n=[0]
        def counted():
            n[0]+=1; pause()
        try: cache[key]=candles_for(t,fetch,counted)
        except Exception as e: print('candles',t.get('symbol'),getattr(e,'code',type(e).__name__)); time.sleep(5) if not os.environ.get('NO_SLEEP') else None
        calls+=n[0]
        cpath.write_text(json.dumps(cache))
    shadows=[sh for t in trades for sh in [replay(t,cache.get(t['mint']+'@'+t['entry_at']) or [])] if sh and cache.get(t['mint']+'@'+t['entry_at'])]
    missing=sum(1 for t in trades if (t['mint']+'@'+t['entry_at']) not in cache)
    rep=L.report(shadows); rep.update(replayed=len(shadows),unpriceable=sum(1 for t in trades if cache.get(t['mint']+'@'+t['entry_at'],1) is None),
                                     still_to_fetch=missing,updated=now.isoformat())
    (STATE/'replay.json').write_text(json.dumps(rep,indent=1))
    intro=('Every finished paper trade before Dec 7 (posted and practice) replayed minute by minute under each strategy, fees '
           'included, stops checked before targets. %d coins.'+(' %d still to fetch.'%missing if missing else ''))
    if shadows: post_board(L.board_embed(shadows,now,title='🧪 Strategy lab · replay of past trades',intro=intro),state)
    spath.write_text(json.dumps(state))
    print('replayed',len(shadows),'of',len(trades),'· calls',calls,'· still to fetch',missing)
    return rep

if __name__=='__main__': main(sys.argv[1] if len(sys.argv)>1 else '.state/radar.json')
