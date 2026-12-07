"""🧪 Strategy lab: several buy/sell strategies run side by side on the same coins, silently, so the best one can be picked.

Every v2 paper trade (posted and practice, 🐸 radar and 🎓 graduates) opened from LAB_FROM gets one shadow $10 position per sell
strategy below, bought at the trade's own fill price (fees included) and sold by that strategy's rules on the radar's own price
checks. The shadows keep being priced after the real trade is sold, until each one's own rules sell it. A shadow that can't be
priced for an hour past its time limit is closed at the last price seen.

Buy-side ideas are tested on the same shadows: each sell strategy is also scored on only the coins that the 🎓 rug test filters
and the 🛡️ Rug Intel flagged list would have let through, and on daytime vs overnight trades.

Nothing here posts an alert, changes a real or paper trade, or buys anything. Results: the 🧪 field on the 📊 scoreboard and
'strategy_lab' in summary.json.
"""
import datetime as dt

LAB_FROM='2026-12-07T15:00:00+00:00'
STAKE=10.0
RUG=-0.9                                    # a shadow that lost 90%+ counts as a rug
NO_PRICE_GRACE=dt.timedelta(hours=1)

# id: name, take profit, stop loss, hours, trailing stop (fraction below the highest price), half = sell half at take profit
STRATEGIES=[
    {'id':'now','name':'Current: +50% / −30% / 24h','tp':0.5,'sl':0.3,'hours':24},
    {'id':'tp100','name':'Bigger target: +100% / −30% / 24h','tp':1.0,'sl':0.3,'hours':24},
    {'id':'scalp','name':'Quick: +30% / −20% / 24h','tp':0.3,'sl':0.2,'hours':24},
    {'id':'tight','name':'Tight stop: +50% / −15% / 24h','tp':0.5,'sl':0.15,'hours':24},
    {'id':'fast','name':'Fast: +50% / −30% / 1h','tp':0.5,'sl':0.3,'hours':1},
    {'id':'half_trail','name':'Half at +50%, rest trails 30% / 24h','tp':0.5,'sl':0.3,'hours':24,'half':True,'trail':0.3},
    {'id':'trail','name':'Trailing 25% from the high / 24h','tp':None,'sl':0.3,'hours':24,'trail':0.25},
]
BY_ID={x['id']:x for x in STRATEGIES}

def eligible(t, since=None):
    return t.get('version')=='v2' and (t.get('entry_at') or t.get('opened') or '')>=(LAB_FROM if since is None else since)

def start(t, cost, since=None):
    """Open the shadows once the trade has a fill. `cost` = the trade's trading cost per side. `since` = '' for replay.py."""
    if 'lab' in t or not eligible(t,since) or not t.get('fill') or not t.get('entry'): return
    units=STAKE/t['fill']
    t['lab']={'at':t.get('entry_at') or t['opened'],'entry':t['entry'],'cost':cost,
              'pos':{x['id']:{'units':units,'cash':0.0,'high':t['entry'],'half':False} for x in STRATEGIES}}

def is_open(t):
    return any('pnl' not in p for p in ((t.get('lab') or {}).get('pos') or {}).values())

def _close(p, px, cost, now, reason):
    p['cash']+=p['units']*px*(1-cost); p['units']=0
    p['pnl']=round(p['cash']-STAKE,2); p['reason']=reason; p['closed']=now.isoformat(); p['exit']=px

def update(t, px, now):
    """Apply every open shadow's rules at the current price (px None = no price this check)."""
    lab=t.get('lab')
    if not lab: return
    age=now-dt.datetime.fromisoformat(lab['at']); e=lab['entry']; c=lab['cost']
    for sid,p in lab['pos'].items():
        if 'pnl' in p: continue
        x=BY_ID.get(sid)
        if not x: continue
        limit=dt.timedelta(hours=x['hours'])
        if not px:
            if age>=limit+NO_PRICE_GRACE: _close(p,p.get('last') or 0.0,c,now,'no_price')
            continue
        p['last']=px; p['high']=max(p['high'],px); m=px/e
        if m<=1-x['sl'] and not p['half']: _close(p,px,c,now,'stop_loss'); continue
        if x.get('half') and not p['half'] and m>=1+x['tp']:
            sell=p['units']/2; p['cash']+=sell*px*(1-c); p['units']-=sell; p['half']=True; p['high']=px; continue
        if x.get('trail') and (p['half'] or not x.get('half')) and px<=p['high']*(1-x['trail']) and p['high']>e:
            _close(p,px,c,now,'trailing_stop'); continue
        if x.get('tp') and not x.get('half') and m>=1+x['tp']: _close(p,px,c,now,'take_profit'); continue
        if age>=limit: _close(p,px,c,now,'time_limit')

def _night(t):
    """Overnight = 11 PM-7 AM Central (the radar's quiet hours, when trades are practice only)."""
    h=(dt.datetime.fromisoformat(t['lab']['at'])-dt.timedelta(hours=6)).hour
    return h>=23 or h<7

def _filtered(t):
    return bool((t.get('safety') or {}).get('would_block')) or bool((t.get('dry') or {}).get('skipped'))

def _score(rows):
    n=len(rows)
    if not n: return {'finished':0}
    pnl=sum(r['pnl'] for r in rows)
    return {'finished':n,'win_rate':round(sum(1 for r in rows if r['pnl']>0)/n,3),'pnl':round(pnl,2),
            'avg_return':round(pnl/n/STAKE,4),'rugs':sum(1 for r in rows if r['pnl']/STAKE<=RUG)}

def report(trades):
    """Each sell strategy on all finished shadows, and on the buy-side slices (published as summary.json 'strategy_lab')."""
    ts=[t for t in trades if t.get('lab')]
    out={'since':LAB_FROM,'coins':len(ts),'strategies':{}}
    for x in STRATEGIES:
        rows=[(t,t['lab']['pos'][x['id']]) for t in ts if 'pnl' in t['lab']['pos'].get(x['id'],{})]
        out['strategies'][x['id']]={'name':x['name'],'all':_score([p for _,p in rows]),
            'filters_pass':_score([p for t,p in rows if not _filtered(t)]),
            'day':_score([p for t,p in rows if not _night(t)]),'night':_score([p for t,p in rows if _night(t)])}
    return out

def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)

def board_rows(trades, min_finished=1):
    """Lines for the 📊 scoreboard's 🧪 field, best total first; None before any shadow has finished."""
    r=report(trades); ss=[v for v in r['strategies'].values() if v['all']['finished']>=min_finished]
    if not ss: return None
    ss.sort(key=lambda v:v['all']['pnl'],reverse=True)
    rows=['%s **%s** · %s · %d%% wins · %d trades'%('🥇' if i==0 else '•',v['name'],_money(v['all']['pnl']),round(100*v['all']['win_rate']),
                                                   v['all']['finished']) for i,v in enumerate(ss)]
    best=ss[0]; f=best['filters_pass']
    if f['finished']: rows.append('Best one on only coins the rug filters pass: %s on %d trades'%(_money(f['pnl']),f['finished']))
    d,n=best['day'],best['night']
    if d['finished'] and n['finished']: rows.append('Best one by time: day %s (%d) · night %s (%d)'%(_money(d['pnl']),d['finished'],_money(n['pnl']),n['finished']))
    if min(v['all']['finished'] for v in ss)<30: rows.append('_Silent test, same coins for every strategy · wait for 30+ trades each before picking._')
    return '\n'.join(rows)

def _line(label, x):
    if not x['finished']: return '%s: —'%label
    return '%s: **%s** · %d%% wins · avg %+.1f%% · %d rug%s · %d trades'%(label,_money(x['pnl']),round(100*x['win_rate']),100*x['avg_return'],
                                                                     x['rugs'],'' if x['rugs']==1 else 's',x['finished'])

def board_embed(trades, now, title='🧪 Strategy lab · every strategy on the same coins', intro=None):
    """🧪 Strategy lab board: every strategy, all its numbers, best total first (posted once, then edited in place)."""
    r=report(trades); ss=sorted(r['strategies'].values(),key=lambda v:(v['all']['finished']>0,v['all'].get('pnl',0)),reverse=True)
    fields=[]
    for i,v in enumerate(ss):
        medal='🥇 ' if i==0 and v['all']['finished'] else ''
        fields.append({'name':medal+v['name'],'inline':False,'value':'\n'.join([
            _line('All coins',v['all']),_line('Only coins the rug filters pass',v['filters_pass']),
            _line('Daytime (7 AM-11 PM)',v['day']),_line('Overnight',v['night'])])[:1024]})
    small=min((v['all']['finished'] for v in ss),default=0)<30
    return {'title':title,'color':10181046,
            'description':(intro%r['coins'] if intro else 'Each coin the radar buys (posted and practice) is also bought $10 by every strategy below, fees included, '
                          'and sold by that strategy\'s own rules. %d coins since Dec 7.'%r['coins'])+(
                          '\n_Small sample: wait for 30+ trades each before picking a winner._' if small else ''),
            'fields':fields,'footer':{'text':'Silent test · changes no alert or trade · not advice'},'timestamp':now.isoformat()}
