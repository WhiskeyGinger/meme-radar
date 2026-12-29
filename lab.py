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
# lock = (up, floor): once the price has been +up above the entry, sell if it falls back to +floor (profit locked in);
# ladder = [(multiple, share of the original position)] sold step by step; enter = a delayed buy instead of buying at the
# trade's fill: {'dip': 0.3, 'within': 60} waits up to 60 min for a 30% drop, {'confirm': 0.0, 'after': 10} buys after 10 min
# only if the price is still at or above the radar's entry. A delayed buy that never triggers is 'skipped' (not scored).
# Added 2026-12-07 from research on how experienced Pump.fun traders exit (money back at 2x, ladders, trailing the rest,
# wide stops) and enter (buying the post-migration dip, waiting for the coin to prove it holds bids).
STRATEGIES=[
    # 🥃 Whisk3y Meme Scanner (named by the owner Dec 9): the one scanner we keep building. Base = Half-hour.
    # Dec 9: owner kept only Half-hour, the lab's leader (live +$20 / 15 trades; replay +0.7% per trade on 201 coins), and its
    # variants, each changing one thing (a tighter stop, a profit lock: once up X% sell if it falls back to +Y%, a smaller
    # target, a quicker exit). The other strategies were retired the same day (see RETIRED_DEC9).
    {'id':'half_hour','name':'🥃 Whisk3y: +50% / −30% / 30 min','tp':0.5,'sl':0.3,'hours':0.5},
    {'id':'hh_tight','name':'🥃 Whisk3y + tight stop: +50% / −15% / 30 min','tp':0.5,'sl':0.15,'hours':0.5},
    {'id':'hh_lock','name':'🥃 Whisk3y + profit lock: +50% / −30% / 30 min, stop to +5% once up 25%','tp':0.5,'sl':0.3,'hours':0.5,'lock':(0.25,0.05)},
    {'id':'hh_small','name':'🥃 Whisk3y + smaller target: +30% / −15% / 30 min','tp':0.3,'sl':0.15,'hours':0.5},
    {'id':'hh_quick','name':'🥃 Whisk3y + quick exit: +50% / −30% / 15 min','tp':0.5,'sl':0.3,'hours':0.25},
    # Buy-side variants (owner approved Dec 9): same Half-hour sell rules, but only some coins are bought ('buy' rule below).
    # Replay of 216 past coins under Half-hour: score 90+ coins lost −15% per trade (31 coins, −$49) while the rest made +4.5%
    # (185 coins, +$83): the hottest-looking coins have usually already run. The clone-balance rug filter didn't help in replay
    # (57 graduates with safety records: blocked −7.0%, passed −5.5%), so it gets its fair test live before anyone trusts it.
    {'id':'hh_no90','name':'🥃 Whisk3y + skip red-hot coins (score 90+)','tp':0.5,'sl':0.3,'hours':0.5,'buy':{'max_score':90}},
    {'id':'hh_clone','name':'🥃 Whisk3y + rug filter (skip clone-balance graduates)','tp':0.5,'sl':0.3,'hours':0.5,
     'buy':{'block':['clone_balances']}},
    # Added 2026-12-14 (daily check-up): the lab's own score bands. Under Half-hour, score 80+ coins were the worst band both
    # live (105 trades, −12.3% per trade, vs 70–79: 45 trades, +0.4%) and in replay (103 coins, −4.9%, vs under 80: 118
    # coins, +3.9%). Skip-90+ (hh_no90) cut too little: live 80–89 coins still lost. This one buys only coins scoring under 80.
    {'id':'hh_under80','name':'🥃 Whisk3y + skip hot coins (score 80+)','tp':0.5,'sl':0.3,'hours':0.5,'buy':{'max_score':80}},
]
# Replay preview of the new ones on 201 past coins (Dec 9): half_hour +0.7% per trade (+1.8% on filtered coins) stayed best;
# hh_tight −0.2% (+0.8%), hh_quick −0.7%, hh_small −1.5% (+0.8%), hh_lock −2.8%. Not added: a 5-minute confirm version (−5.9%)
# and a +30%/−15% + lock combo (−4.3%). Replay checks each minute's low before its high, which is hardest on tight stops and
# locks, so those get their fair test live.
# Retired 2026-12-08 (clearly hopeless: 50+ finished trades and below −15% per trade). Kept here for the record; their open
# shadows stop ('skipped': 'retired') and they leave the reports.
#   trail       live 34 trades −15.0% · replay 101 trades −34.7% (−32.9% without candle wicks)
#   half_trail  live 34 trades −24.3% · replay 101 trades −21.6% (−18.5%)
#   money_back  live 21 trades −30.1% · replay 101 trades −23.6% (−27.3%)
#   ladder      live 21 trades −37.9% · replay 100 trades −22.6% (−32.8%)
#   dip_buy     live  8 trades  +7.4% · replay  69 trades −56.2% once candle wicks can't trigger the buy (it showed
#               +12,521% while a one-trade wick 1/1000 below the price counted as a fill; a −30% dip is usually a rug)
RETIRED=[
    {'id':'half_trail','name':'Half at +50%, rest trails 30% / 24h','tp':0.5,'sl':0.3,'hours':24,'half':True,'trail':0.3},
    {'id':'trail','name':'Trailing 25% from the high / 24h','tp':None,'sl':0.3,'hours':24,'trail':0.25},
    {'id':'money_back','name':'Money back at 2x, rest trails 30% / 24h','tp':1.0,'sl':0.3,'hours':24,'half':True,'trail':0.3},
    {'id':'ladder','name':'Ladder: ½ at 2x, ¼ at 5x, rest trails 30% / 7 days','tp':None,'sl':0.5,'hours':168,
     'ladder':[(2.0,0.5),(5.0,0.25)],'trail':0.3},
    {'id':'dip_buy','name':'Buy the dip (−30% within 1h), then +50% / −30% / 24h','tp':0.5,'sl':0.3,'hours':24,
     'enter':{'dip':0.3,'within':60}},
]
# Retired 2026-12-09 at the owner's ask, to keep the lab to Half-hour and its variants (live lab since Dec 7, then replay of
# 201 past coins): now −$75 / 62 (−2.9%) · tp100 −$86 / 61 (−5.0%) · scalp −$31 / 63 (−2.7%) · tight −$36 / 62 (−2.9%) ·
# fast −$53 / 64 (replay +0.5%) · wide −$64 / 45 (−6.4%) · confirm +$10 / 22 (−10.7%) · small_win +$13 / 15 (−1.1%).
# The radar's own paper trades still use +50% / −30% / 24h; only their lab shadows stop.
RETIRED_DEC9=[
    {'id':'now','name':'Current: +50% / −30% / 24h','tp':0.5,'sl':0.3,'hours':24},
    {'id':'tp100','name':'Bigger target: +100% / −30% / 24h','tp':1.0,'sl':0.3,'hours':24},
    {'id':'scalp','name':'Quick: +30% / −20% / 24h','tp':0.3,'sl':0.2,'hours':24},
    {'id':'tight','name':'Tight stop: +50% / −15% / 24h','tp':0.5,'sl':0.15,'hours':24},
    {'id':'fast','name':'Fast: +50% / −30% / 1h','tp':0.5,'sl':0.3,'hours':1},
    {'id':'wide','name':'Wide stop: +100% / −50% / 24h','tp':1.0,'sl':0.5,'hours':24},
    {'id':'confirm','name':'Wait 10 min, buy only if still up, then +50% / −30% / 24h','tp':0.5,'sl':0.3,'hours':24,
     'enter':{'confirm':0.0,'after':10}},
    {'id':'small_win','name':'Small win: +20% / −20% / 1h','tp':0.2,'sl':0.2,'hours':1},
]
BY_ID={x['id']:x for x in STRATEGIES}

def eligible(t, since=None):
    return t.get('version')=='v2' and (t.get('entry_at') or t.get('opened') or '')>=(LAB_FROM if since is None else since)

def buys(t, x):
    """False when the strategy's buy rule passes on this coin. 'max_score': only coins scoring under it; 'block': skip coins
    that any of these 🎓 rug test filters flagged (coins without a safety record, i.e. 🐸 radar coins, are bought)."""
    rule=x.get('buy')
    if not rule: return True
    if 'max_score' in rule:
        try:
            if float(t.get('score'))>=rule['max_score']: return False
        except (TypeError, ValueError): pass
    if set(rule.get('block') or [])&set((t.get('safety') or {}).get('would_block') or []): return False
    return True

def _shadow(t, x, units):
    if not buys(t,x): return {'units':0.0,'cash':0.0,'high':t['entry'],'half':False,'skipped':'buy_rule'}
    if x.get('enter'): return {'units':0.0,'cash':0.0,'high':t['entry'],'half':False,'pending':True}
    return {'units':units,'cash':0.0,'high':t['entry'],'half':False}

def start(t, cost, since=None):
    """Open the shadows once the trade has a fill. `cost` = the trade's trading cost per side. `since` = '' for replay.py."""
    if 'lab' in t or not eligible(t,since) or not t.get('fill') or not t.get('entry'): return
    units=STAKE/t['fill']
    t['lab']={'at':t.get('entry_at') or t['opened'],'entry':t['entry'],'cost':cost,
              'pos':{x['id']:_shadow(t,x,units) for x in STRATEGIES}}

def add_new(t):
    """Give a still-open trade's lab the strategies added after it started (they begin at the next price check)."""
    lab=t.get('lab')
    if not lab: return
    for x in STRATEGIES:
        if x['id'] not in lab['pos']:
            lab['pos'][x['id']]=({'units':0.0,'cash':0.0,'high':lab['entry'],'half':False,'pending':True,'late':True} if buys(t,x) else
                                 {'units':0.0,'cash':0.0,'high':lab['entry'],'half':False,'skipped':'buy_rule'})

def is_open(t):
    return any('pnl' not in p and not p.get('skipped') and sid in BY_ID for sid,p in ((t.get('lab') or {}).get('pos') or {}).items())

def _enter(p, x, px, e, c, now, age):
    """Delayed buy. True once bought; False while still waiting; marks 'skipped' when the chance is gone."""
    if p.get('late'):                                  # added to a trade already running: buy now at this price
        p['units']=STAKE/(px*(1+c)); p['entry']=px; p['high']=px; p['at']=now.isoformat(); p.pop('pending',None); return True
    rule=x.get('enter') or {}
    if 'dip' in rule:
        if px<=e*(1-rule['dip']):
            # a resting limit buy at the dip price: it never fills better than its limit. A price far below it is almost always
            # a one-trade wick in the 1-minute candles (replay found buys at 1/1000 of the entry and +12,000% "returns").
            px=max(px,e*(1-rule['dip']))
            p['units']=STAKE/(px*(1+c)); p['entry']=px; p['high']=px; p['at']=now.isoformat(); p.pop('pending',None); return True
        if age>=dt.timedelta(minutes=rule['within']): p['skipped']='no_dip'; p.pop('pending',None)
        return False
    if 'confirm' in rule and age>=dt.timedelta(minutes=rule['after']):
        if px>=e*(1+rule['confirm']):
            p['units']=STAKE/(px*(1+c)); p['entry']=px; p['high']=px; p['at']=now.isoformat(); p.pop('pending',None); return True
        p['skipped']='not_holding'; p.pop('pending',None)
    return False

def _close(p, px, cost, now, reason):
    p['cash']+=p['units']*px*(1-cost); p['units']=0
    p['pnl']=round(p['cash']-STAKE,2); p['reason']=reason; p['closed']=now.isoformat(); p['exit']=px

def update(t, px, now, can_enter=True):
    """Apply every open shadow's rules at the current price (px None = no price this check). can_enter=False: this price may
    sell but never starts a delayed buy (replay.py passes the 1-minute candles' low/high wicks this way)."""
    lab=t.get('lab')
    if not lab: return
    age=now-dt.datetime.fromisoformat(lab['at']); e=lab['entry']; c=lab['cost']
    for sid,p in lab['pos'].items():
        if 'pnl' in p or p.get('skipped'): continue
        x=BY_ID.get(sid)
        if not x: p['skipped']='retired'; p.pop('pending',None); continue
        if p.get('pending'):
            if not px:
                if age>=dt.timedelta(hours=x['hours'])+NO_PRICE_GRACE: p['skipped']='no_price'; p.pop('pending',None)
                continue
            if not can_enter or not _enter(p,x,px,e,c,now,age): continue
            continue                                       # bought this check; its rules apply from the next one
        pe=p.get('entry') or e
        page=now-dt.datetime.fromisoformat(p['at']) if p.get('at') else age
        limit=dt.timedelta(hours=x['hours'])
        if not px:
            if page>=limit+NO_PRICE_GRACE: _close(p,p.get('last') or 0.0,c,now,'no_price')
            continue
        p['last']=px; p['high']=max(p['high'],px); m=px/pe
        if m<=1-x['sl'] and not p['half'] and not p.get('steps'): _close(p,px,c,now,'stop_loss'); continue
        if x.get('ladder'):
            done=p.setdefault('steps',0); start_units=STAKE/(pe*(1+c))
            while done<len(x['ladder']) and m>=x['ladder'][done][0]:
                sell=min(p['units'],start_units*x['ladder'][done][1]); p['cash']+=sell*px*(1-c); p['units']-=sell
                done+=1; p['steps']=done; p['high']=px
            if p['steps'] and px<=p['high']*(1-x['trail']): _close(p,px,c,now,'trailing_stop'); continue
            if p['steps'] and m<=1-x['sl']: _close(p,px,c,now,'stop_loss'); continue
            if page>=limit: _close(p,px,c,now,'time_limit')
            continue
        if x.get('half') and not p['half'] and m>=1+x['tp']:
            sell=p['units']/2; p['cash']+=sell*px*(1-c); p['units']-=sell; p['half']=True; p['high']=px; continue
        if x.get('trail') and (p['half'] or not x.get('half')) and px<=p['high']*(1-x['trail']) and p['high']>pe:
            _close(p,px,c,now,'trailing_stop'); continue
        if x.get('tp') and not x.get('half') and m>=1+x['tp']: _close(p,px,c,now,'take_profit'); continue
        if x.get('lock') and p['high']/pe>=1+x['lock'][0] and m<=1+x['lock'][1]: _close(p,px,c,now,'profit_lock'); continue
        if page>=limit: _close(p,px,c,now,'time_limit')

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

BANDS=[('score 55–69 (near misses)',55,70),('score 70–79',70,80),('score 80+',80,1000)]

def _band(t, lo, hi):
    try: sc=float(t.get('score'))
    except (TypeError, ValueError): return False
    return lo<=sc<hi

def report(trades):
    """Each sell strategy on all finished shadows, and on the buy-side slices (published as summary.json 'strategy_lab')."""
    ts=[t for t in trades if t.get('lab')]
    out={'since':LAB_FROM,'coins':len(ts),'strategies':{}}
    for x in STRATEGIES:
        rows=[(t,t['lab']['pos'][x['id']]) for t in ts if 'pnl' in t['lab']['pos'].get(x['id'],{})]
        out['strategies'][x['id']]={'name':x['name'],'all':_score([p for _,p in rows]),
            'filters_pass':_score([p for t,p in rows if not _filtered(t)]),
            'day':_score([p for t,p in rows if not _night(t)]),'night':_score([p for t,p in rows if _night(t)]),
            'bands':{name:_score([p for t,p in rows if _band(t,lo,hi)]) for name,lo,hi in BANDS},
            'skipped':sum(1 for t in ts if t['lab']['pos'].get(x['id'],{}).get('skipped')),'buy_rule':bool(x.get('buy'))}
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

def board_embed(trades, now, title='🥃 Whisk3y Meme Scanner · strategy lab', intro=None):
    """🧪 Strategy lab board: every strategy, all its numbers, best total first (posted once, then edited in place)."""
    r=report(trades); ss=sorted(r['strategies'].values(),key=lambda v:(v['all']['finished']>0,v['all'].get('pnl',0)),reverse=True)
    fields=[]
    for i,v in enumerate(ss):
        medal='🥇 ' if i==0 and v['all']['finished'] else ''
        bands=[_line(n,b) for n,b in (v.get('bands') or {}).items() if b['finished']]
        fields.append({'name':medal+v['name'],'inline':False,'value':'\n'.join([
            _line('All coins',v['all']),_line('Only coins the rug filters pass',v['filters_pass']),
            _line('Daytime (7 AM-11 PM)',v['day']),_line('Overnight',v['night'])]+bands+(
            ['Passed on by its buy rule: %d coins'%v['skipped'] if v.get('buy_rule') else
             'Never bought: %d (the entry rule didn\'t trigger)'%v['skipped']] if v.get('skipped') else []))[:1024]})
    small=min((v['all']['finished'] for v in ss),default=0)<30
    return {'title':title,'color':10181046,
            'description':(intro%r['coins'] if intro else 'Each coin the radar buys (posted and practice) is also bought $10 by every strategy below, fees included, '
                          'and sold by that strategy\'s own rules. %d coins since Dec 7.'%r['coins'])+(
                          '\n_Small sample: wait for 30+ trades each before picking a winner._' if small else ''),
            'fields':fields,'footer':{'text':'Silent test · changes no alert or trade · not advice'},'timestamp':now.isoformat()}
