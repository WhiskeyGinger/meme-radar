"""Bonded Dip (testing, paper only): buys the golden zone pullback on Pump.fun coins that have already bonded.

BUY  (settings: bonddip_settings.json -> "buy")
  1. Bonded: a PumpSwap pool of a Pump.fun coin, 30 minutes to 6 hours old.
  2. A real run: the price at least doubled (min_run) from the low to the high seen since bonding.
  3. The dip: it fell back into the golden zone, 50% to 65% of that run given back, without breaking the 78.6% line.
  4. The bounce: 5%+ up off the dip's low, more buys than sells in the last 5 minutes, and selling fading.
SAFETY  every check must pass (RugCheck, our own Rug Intel / creator lists, DexScreener).
SELL (settings -> "sell")  all of it, whichever comes first: the old high (target_level 0), just under the 78.6% line
  (stop_level minus stop_buffer), or after 2 hours.

Two things are recorded next to every trade so the rules can be judged:
  * the same buy sold by the fixed Half-hour rules (+50% / -30% / 30 min), settings -> "compare_sell";
  * coins that made the setup but failed safety: tracked silently with the same buy and sell, by failed check, to show whether a
    filter avoids losers or throws away winners.

Data: GeckoTerminal new pools (finding coins only, 3 calls a minute) and DexScreener (all prices, every 30 s, 30 coins a call).
Chart Filter reads single pools from GeckoTerminal and is refused nearly every time; nothing here depends on that. The high and
low are those of our own 30-second samples, so a spike between two looks is missed.
Every call gets a chart with the Fibonacci levels placed on the same low and high the buy used (fibchart.py), added a moment after
the post so it never delays a call, and redrawn with every new 5-minute candle until the trade is sold. If drawing fails, the card simply has no picture.
PAPER ONLY: no wallet, keys or order code. High risk, research only. Not advice.
"""
import datetime as dt, json, os, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
import radar as R, mitch as M, shoen as SH, cardkit as K, fibchart as F

NAME='Bonded Dip'
HERE=Path(__file__).resolve().parent
STATE_PATH=Path(os.environ.get('BONDDIP_STATE_PATH','.state/bonddip.json'))
HOOK=os.environ.get('DISCORD_BONDEDDIP_WEBHOOK','').strip()      # its own private channel; no fallback: without it nothing is posted
OWNER=R.OWNER_ID
WHO={'username':'Odds & Ends · %s'%NAME,'avatar_url':R.WHO['avatar_url']}
DEX_URL='https://api.dexscreener.com/tokens/v1/solana/'
POLL=30; DISCOVER_EVERY=60; PAGES=3
GREEN,RED,BLUE,GREY=5763719,15548997,3447003,9807270
KEEP_CLOSED=2000

def load_settings(path=None):
    """The settings file, checked: a typo must stop the run, not quietly trade nonsense."""
    c=json.loads(Path(path or HERE/'bonddip_settings.json').read_text()); check_settings(c); return c

def check_settings(c):
    b,s,x=c['buy'],c['sell'],c['compare_sell']
    def need(ok, why):
        if not ok: raise ValueError('bonddip_settings.json: '+why)
    need(c.get('version'),'version is missing')
    need(0<b['zone_top']<b['zone_bottom']<1,'zone_top must be smaller than zone_bottom, both between 0 and 1')
    need(b['zone_bottom']<s['stop_level']<1,'stop_level must be below the buy zone (a bigger number than zone_bottom, under 1)')
    need(-3<=s['target_level']<b['zone_top']-b['max_above_zone'],'target_level must be above the buy zone (0 = old high, negative = above it)')
    need(b['min_run']>1 and 0<=b['bounce']<1 and 0<=b['max_above_zone']<b['zone_top'],'min_run, bounce or max_above_zone is out of range')
    need(0<b['sell_fade']<=1 and 0<=s['stop_buffer']<0.5,'sell_fade or stop_buffer is out of range')
    need(s['max_minutes']>0 and x['max_minutes']>0 and x['take']>0 and 0<x['stop']<1,'a sell time, take or stop is out of range')
    need(0<=b['min_age_minutes']<b['max_age_hours']*60,'min_age_minutes must be less than max_age_hours')
    need(c['limits']['stake']>0 and c['limits']['max_open']>=1,'limits are out of range')

CFG=load_settings()

def level(lo, hi, x):
    """Price at a pullback level: 0 = the high, 1 = the start of the run."""
    return hi-x*(hi-lo)

def mins(iso, now): return (now-dt.datetime.fromisoformat(iso)).total_seconds()/60

# --- finding and pricing ------------------------------------------------------------------------------------------------------
def discover(s, now, fetch, log=print):
    n=0; bad=0
    for page in range(1,PAGES+1):
        try: rows=R.pools(fetch(R.GT+'new_pools?include=base_token,dex&page=%d'%page))
        except Exception as e: bad+=1; log('new_pools error',getattr(e,'code',type(e).__name__)); continue
        for p in rows:
            if not R.is_graduate_pool(p) or not p.get('born') or p['mint'] in s['coins']: continue
            if (now-p['born']).total_seconds()>45*60: continue                # joined too late: its run was not seen
            s['coins'][p['mint']]={'pool':p['pool'],'born':p['born'].isoformat(),'symbol':p['symbol'],'name':p['name'],'seen':now.isoformat()}; n+=1
    s['health']['found']=s['health'].get('found',0)+n; s['health']['find_errors']=s['health'].get('find_errors',0)+bad
    return n

def quotes(mints, fetch, pools, log=print, answered=None):
    """{mint: quote} from DexScreener for the coin's own PumpSwap pool (pools = {mint: pool address}).
    answered (a set) collects the mints DexScreener did answer for, so a dead pool can be told from an outage."""
    out={}; mints=list(mints)
    for i in range(0,len(mints),30):
        try: rows=fetch(DEX_URL+','.join(mints[i:i+30]))
        except Exception as e: log('price error',getattr(e,'code',type(e).__name__)); continue
        if answered is not None: answered.update(mints[i:i+30])
        for x in rows or []:
            m=((x or {}).get('baseToken') or {}).get('address')
            if m not in pools or x.get('pairAddress')!=pools[m]: continue
            px=R.num(x.get('priceUsd')); t=(x.get('txns') or {}).get('m5') or {}
            if px<=0: continue
            out[m]={'price':px,'liq':R.num((x.get('liquidity') or {}).get('usd')),'mcap':R.num(x.get('marketCap')) or R.num(x.get('fdv')),
                    'buys5':int(R.num(t.get('buys'))),'sells5':int(R.num(t.get('sells'))),'vol5':R.num((x.get('volume') or {}).get('m5'))}
    return out

# --- the golden zone ----------------------------------------------------------------------------------------------------------
def swing(c, px, cfg=None):
    """Update the run (lo -> hi) and the dip (dip = lowest price inside the zone, None = no dip yet) with a new price."""
    b,s=(cfg or CFG)['buy'],(cfg or CFG)['sell']
    if not c.get('hi'): c.update(lo=px,hi=px,dip=None,broken=False,peak_sells=0,first=px); return
    if px>c['hi']: c.update(hi=px,dip=None,broken=False,peak_sells=0); return         # a new high: a new dip can form
    if px<c['lo']: c.update(lo=px,hi=px,dip=None,broken=False,peak_sells=0); return    # the whole run is gone: start over
    if c['hi']<c['lo']*b['min_run']: return
    if px<level(c['lo'],c['hi'],s['stop_level']): c.update(broken=True,dip=None); return   # through the 78.6% line: no buy until a new high
    if not c['broken'] and px<=level(c['lo'],c['hi'],b['zone_top']): c['dip']=min(c.get('dip') or px,px)

def signal(c, q, now, cfg=None):
    """[(text, ok)] for the buy rules, from the coin's swing and its latest quote."""
    cfg=cfg or CFG; b=cfg['buy']; px=q['price']; lo,hi=c['lo'],c['hi']; run=hi/lo if lo else 0; age=mins(c['born'],now)
    out=[('Bonded %s ago'%span(age),b['min_age_minutes']<=age<=b['max_age_hours']*60),
         ('Ran %.1fx after bonding'%run,run>=b['min_run'])]
    if run<b['min_run']: return out
    back=(hi-px)/(hi-lo); dip=c.get('dip')
    out.append(('Dipped into the golden zone (gave back %.0f%% of the run)'%(100*(hi-dip)/(hi-lo)) if dip else 'No dip into the golden zone',bool(dip) and not c.get('broken')))
    if not dip: return out
    out.append(('Price still at the zone (%.0f%% given back)'%(100*back),b['zone_top']-b['max_above_zone']<=back<=b['zone_bottom']))
    out.append(('Bounced %.0f%% off the dip'%(100*(px/dip-1)),px>=dip*(1+b['bounce'])))
    out.append(('Buyers lead: %d buys, %d sells in 5 min'%(q['buys5'],q['sells5']),q['buys5']>q['sells5']))
    out.append(('Selling is fading',c.get('peak_sells',0)>0 and q['sells5']<=c['peak_sells']*b['sell_fade']))
    return out

def span(m): return '%dm'%m if m<60 else '%dh %02dm'%(m//60,m%60)

# --- safety -------------------------------------------------------------------------------------------------------------------
def safety(c, m, q, now, fetch, cfg=None, flagged=None, bad_creators=None, proven=None, smart=None):
    """(checks, notes) or None when RugCheck can't be read (no report, no buy). checks = [(key, text, ok)]: all must be ok."""
    k=(cfg or CFG)['safety']; flagged=R.FLAGGED if flagged is None else flagged; smart=R.SMART if smart is None else smart
    proven=R.PROVEN if proven is None else proven; bad_creators=BAD_CREATORS if bad_creators is None else bad_creators
    try: rep=fetch(R.RC_FULL%m)
    except Exception: rep=None
    if not isinstance(rep,dict) or not rep.get('topHolders'): return None
    f=R.grad_facts(rep,c['pool']); out=[]
    def add(key, text, ok): out.append((key,text,bool(ok)))
    add('liquidity','Liquidity %s'%R.usd(q['liq']),q['liq']>=k['min_liquidity'])
    auth=not rep.get('mintAuthority') and not rep.get('freezeAuthority'); add('authority','Mint and freeze revoked' if auth else 'Mint or freeze NOT revoked',auth)
    danger=[r.get('name') for r in rep.get('risks') or [] if (r.get('level') or '').lower()=='danger' and 'lp unlocked' not in (r.get('name') or '').lower()]
    if rep.get('rugged'): danger.insert(0,'flagged as rugged')
    add('danger','RugCheck danger: '+', '.join(str(x) for x in danger[:2]) if danger else 'No RugCheck dangers',not danger)
    add('top10','Top 10 hold %.0f%%'%f['top10'],f['top10']<=k['max_top10_pct'])
    linked=max(f['biggest_network'],f['clone_group'] if f['clone_group']>=k['max_clone_group'] else 0)
    add('bundled','Linked wallets: biggest group %d'%linked if linked else 'No linked wallet groups',f['biggest_network']<k['max_linked_group'] and f['clone_group']<k['max_clone_group'])
    hit=[w for w in f['wallets'] if w[0] in flagged]; add('flagged_wallet','%d Rug Intel flagged wallet%s in the top holders'%(len(hit),'' if len(hit)==1 else 's') if hit else 'No Rug Intel flagged wallets',not hit)
    cr=f.get('creator'); held=next((w[1] for w in f['wallets'] if cr and w[0]==cr),0.0)
    add('creator','Creator has a record of dead coins' if cr in bad_creators else 'Creator holds %.1f%%'%held,cr not in bad_creators and held<=k['max_creator_pct'])
    try:
        tw=SH.twins(fetch(SH.search_url(c['symbol'])),m,c['symbol'],c.get('name')); lab=SH.label(tw,q['mcap'],int(dt.datetime.fromisoformat(c['born']).timestamp()*1000))
    except Exception: lab='unknown'
    add('copycat',{'original':'Not a copycat','copycat':'Copycat of an older coin','crowded':'Several coins share this name'}.get(lab,'Copycat check unavailable'),lab=='original')
    notes={'holders':f['holders'],'holders_at_dip':c.get('holders0') or None,'smart':sum(1 for w in f['wallets'] if w[0] in smart),'proven_creator':cr in proven,'creator':cr}
    return out,notes

def load_bad_creators(path=R.CREATORS_PATH):
    try: return set(json.loads(Path(path).read_text()).get('flagged') or [])
    except (OSError,ValueError,AttributeError): return set()
BAD_CREATORS=load_bad_creators()

# --- paper trades (simulated only) --------------------------------------------------------------------------------------------
def leg(stake, fill): return {'units':stake/fill,'status':'open','cash':0.0,'why':None}

def open_trade(s, m, c, q, now, why, checks, notes, failed=(), cfg=None):
    """A paper buy at q's price. failed = the safety checks it missed: such a trade is only tracked, never posted."""
    cfg=cfg or CFG; stake=cfg['limits']['stake']; px=q['price']; cost=R.cost_for(q); lo,hi=c['lo'],c['hi']
    t={'mint':m,'symbol':c['symbol'],'pool':c['pool'],'born':c['born'],'opened':now.isoformat(),'version':cfg['version'],'stake':stake,'entry':px,'cost':cost,
       'last':px,'high':px,'status':'open','lo':lo,'hi':hi,'dip':c.get('dip'),'target':level(lo,hi,cfg['sell']['target_level']),
       'stop':level(lo,hi,cfg['sell']['stop_level'])*(1-cfg['sell']['stop_buffer']),'sell':dict(cfg['sell']),'compare':dict(cfg['compare_sell']),
       'mcap':q['mcap'],'liq':q['liq'],'why':why,'checks':checks,'notes':notes,'failed':list(failed)}
    if not failed: t['bars']=[list(b) for b in c.get('bars') or []]
    price_in(t,px); s['trades'].append(t); return t

def price_in(t, px):
    t['entry']=t['last']=t['high']=px; fill=px*(1+t['cost']); t['legs']={'zone':leg(t['stake'],fill),'fixed':leg(t['stake'],fill)}

def _close(t, name, px, now, why):
    g=t['legs'][name]; g.update(cash=g['units']*px*(1-t['cost']),units=0.0,status='closed',why=why,at=now.isoformat(),px=px)

def step(t, px, now):
    """Apply both sets of sell rules at price px. Returns the golden zone rule that fired ('target','stop','time') or None."""
    t['last']=px; t['high']=max(t['high'],px); age=mins(t['opened'],now); ev=None; z,f=t['legs']['zone'],t['legs']['fixed']; x=px/t['entry']
    if z['status']=='open':
        ev='target' if px>=t['target'] else 'stop' if px<=t['stop'] else 'time' if age>=t['sell']['max_minutes'] else None
        if ev: _close(t,'zone',px,now,ev)
    if f['status']=='open':
        w='target' if x>=1+t['compare']['take'] else 'stop' if x<=1-t['compare']['stop'] else 'time' if age>=t['compare']['max_minutes'] else None
        if w: _close(t,'fixed',px,now,w)
    if z['status']==f['status']=='closed': t['status']='closed'
    return ev

def result(t, name='zone'):
    """Return on the stake for one set of sell rules (open: as if sold now)."""
    g=t['legs'][name]; return (g['cash']+g['units']*t['last']*(1-t['cost']))/t['stake']-1

def gone(t, now):
    """No price for 20 minutes: the pool is dead. Count it as a total loss, not as an open trade forever."""
    return mins(t.get('priced') or t['opened'],now)>=20

def stats(ts, name='zone'):
    done=[t for t in ts if t['legs'][name]['status']=='closed']; r=[result(t,name) for t in done]
    return {'picks':len(ts),'finished':len(done),'open':len(ts)-len(done),'wins':sum(1 for x in r if x>0),'win_rate':sum(1 for x in r if x>0)/len(r) if r else None,
            'avg_return':sum(r)/len(r) if r else None,'pnl':round(sum(x*t['stake'] for x,t in zip(r,done)),2),
            'targets':sum(1 for t in done if t['legs'][name]['why']=='target'),'stops':sum(1 for t in done if t['legs'][name]['why'] in ('stop','dead')),
            'times':sum(1 for t in done if t['legs'][name]['why']=='time')}

def report(s, cfg=None):
    v=(cfg or CFG)['version']; ts=[t for t in s['trades'] if t['version']==v]; real=[t for t in ts if not t['failed']]; no=[t for t in ts if t['failed']]
    keys=sorted({k for t in no for k in t['failed']})
    return {'version':v,'golden_zone':stats(real),'fixed_rules':stats(real,'fixed'),'rejected':stats(no),
            'rejected_by_check':{k:stats([t for t in no if k in t['failed']]) for k in keys}}

# --- Discord: container cards (components v2) ---------------------------------------------------------------------------------
def text(x): return {'type':10,'content':x[:1900]}
LINE={'type':14,'divider':True,'spacing':1}
def link(label, url): return {'type':2,'style':5,'label':label,'url':url}
CHART='fib.png'
def card(color, parts, buttons=None, ping=False, chart=False):
    inner=[]
    for p in parts:
        if inner: inner.append(LINE)
        inner.append(text(p))
        if chart and len(inner)==1: inner.append({'type':12,'items':[{'media':{'url':'attachment://'+CHART},'description':'Price chart with the Fibonacci golden zone'}]})
    if buttons: inner+=[LINE,{'type':1,'components':buttons}]
    top=[text('<@%s>'%OWNER)] if ping and OWNER else []
    return {**WHO,'flags':32768,'allowed_mentions':{'parse':[],'users':[OWNER] if top else []},'components':top+[{'type':17,'accent_color':color,'components':inner}]}

def clean(x): return ''.join(ch for ch in str(x or '?') if ch not in '*_`~|<>@[]()#\n')[:20] or '?'
def links(t):
    return [link('Pump.fun',R.PUMP_COIN%t['mint']),link('Chart','https://dexscreener.com/solana/%s'%t['pool']),link('RugCheck','https://rugcheck.xyz/tokens/%s'%t['mint'])]
def pct(x): return R._pct(x)
def money(t, name='zone'): return R._money(result(t,name)*t['stake'])
WHY={'target':'Hit the target','stop':'Hit the stop','time':'Time ran out','dead':'Pool went dead, counted as a total loss'}

def draw_chart(t):
    """Path of the chart for a trade: its candles, the Fib from the run's low to its top, the buy, the stop and the sale."""
    z=t['legs']['zone']; at=lambda iso: dt.datetime.fromisoformat(iso).timestamp(); done=z['status']=='closed'
    return F.draw(clean(t['symbol']),t.get('bars') or [],t['lo'],t['hi'],t['mcap']/t['entry'] if t['entry'] else 0,buy=(at(t['opened']),t['entry']),
                  sell=(at(z['at']),z['px']) if done and z['px']>0 else None,stop=t['stop'],pill='SOLD %s'%pct(result(t)) if done else 'PAPER BUY',name=CHART)

def post_with_chart(post, make, path, mid=None):
    """Post or edit make(chart=True) with the picture; without it when there is none or Discord refuses it."""
    if path:
        r=post(make(True),mid,path)
        if r: return r
    return post(make(False),mid)

def buy_card(t, ping=True, chart=False):
    z=t['legs']['zone']; done=z['status']=='closed'; win=done and result(t)>0; mc=lambda px: R.usd(t['mcap']*px/t['entry']) if t['entry'] else '?'
    head='## %s · $%s'%(('SOLD · PROFIT' if win else 'SOLD · LOSS') if done else 'PAPER BUY · GOLDEN ZONE',clean(t['symbol']))
    n=t['notes']; extra=['%s holders'%f"{n['holders']:,}"] if n.get('holders') else []
    if n.get('holders') and n.get('holders_at_dip'): extra.append('%+d holders since the dip began'%(n['holders']-n['holders_at_dip']))
    if n.get('smart'): extra.append('%d Smart Money wallet%s in'%(n['smart'],'' if n['smart']==1 else 's'))
    if n.get('proven_creator'): extra.append('proven creator')
    parts=[head+('\n**%s** · %s · %s'%(pct(result(t)),money(t),WHY[z['why']]) if done else '\nSimulated $%g. Nothing was really bought.'%t['stake']),
           '**Evidence**\n'+'\n'.join('✅ '+x for x,_ in t['why']),
           '**Market**\nMC %s · liquidity %s%s'%(R.usd(t['mcap']),R.usd(t['liq']),' · '+' · '.join(extra) if extra else ''),
           '**Plan**\nBuy: MC %s\nSell target: MC **%s** (%s)\nStop: MC **%s** (%s)\nTime limit: %d minutes'%(R.usd(t['mcap']),mc(t['target']),pct(t['target']/t['entry']-1),mc(t['stop']),pct(t['stop']/t['entry']-1),t['sell']['max_minutes']),
           '**Safety**\n'+'\n'.join('✅ '+x for _,x,_ok in t['checks']),
           '**Why**\nIt doubled after bonding, gave back about half, held, and buyers came back. Many dips like this keep falling, so this is only a test.',
           '**Price since call:** %s · best %s\n`%s`'%(pct(t['last']/t['entry']-1),pct(t['high']/t['entry']-1),t['mint'])]
    return card((GREEN if win else RED) if done else BLUE,parts,links(t),ping=ping,chart=chart)

def sell_card(t, chart=False):
    z=t['legs']['zone']; r=result(t); held=(dt.datetime.fromisoformat(z['at'])-dt.datetime.fromisoformat(t['opened'])).total_seconds()/60
    return card(GREEN if r>0 else RED,['## %s · $%s\n**%s** · %s on $%g'%('PROFIT' if r>0 else 'LOSS',clean(t['symbol']),pct(r),money(t),t['stake']),
        '**Why it sold**\n%s after %s\nCosts are included.'%(WHY[z['why']],span(held)),'`%s`'%t['mint']],links(t),ping=True,chart=chart)

def stat_line(b):
    if not b['finished']: return 'No finished trades yet%s.'%(' (%d open)'%b['open'] if b['open'] else '')
    return '%d finished · **%.0f%% won** · average **%s** · total **%s**\n%d hit target · %d stopped · %d timed out%s'%(b['finished'],100*b['win_rate'],pct(b['avg_return']),R._money(b['pnl']),b['targets'],b['stops'],b['times'],' · %d open'%b['open'] if b['open'] else '')

CHECK_NAMES={'liquidity':'Low liquidity','authority':'Mint or freeze not revoked','danger':'RugCheck danger','top10':'Top 10 hold too much','bundled':'Linked wallets',
             'flagged_wallet':'Rug Intel flagged wallet','creator':'Creator','copycat':'Copycat'}
def board_card(s, now, cfg=None):
    cfg=cfg or CFG; r=report(s,cfg); n=r['golden_zone']['finished']; h=s['health']
    recent=[t for t in s['trades'] if t['version']==cfg['version'] and not t['failed']][-8:]
    parts=['## Bonded Dip · scoreboard\nPaper only · settings %s · updated <t:%d:R>'%(cfg['version'],now.timestamp()),
           '**Golden zone buy + golden zone sell**\n'+stat_line(r['golden_zone']),
           '**Same buys, fixed sell** (+%d%% / −%d%% / %d min)\n'%(100*cfg['compare_sell']['take'],100*cfg['compare_sell']['stop'],cfg['compare_sell']['max_minutes'])+stat_line(r['fixed_rules']),
           '**Coins the safety checks rejected** (tracked, not bought)\n'+stat_line(r['rejected'])+
             ''.join('\n%s: %d · average %s'%(CHECK_NAMES.get(k,k),b['finished'],pct(b['avg_return'])) for k,b in r['rejected_by_check'].items() if b['finished'])]
    if recent: parts.append('**Latest picks**\n'+'\n'.join('$%s · %s%s'%(clean(t['symbol'])[:12],pct(result(t)),'' if t['legs']['zone']['status']=='closed' else ' (open)') for t in reversed(recent)))
    parts.append('%s\nWatching %d bonded coins · %d found so far · last price check: %d of %d priced'%('**Too early to judge: %d of 100 finished trades.**'%n if n<100 else '**100+ finished trades: ready to review.**',
                 sum(1 for c in s['coins'].values() if not c.get('done')),h.get('found',0),h.get('priced',0),h.get('asked',0)))
    return card(GREY,parts)

def rules_card(cfg=None):
    cfg=cfg or CFG; b,x,k=cfg['buy'],cfg['sell'],cfg['safety']; p=lambda v:'%g%%'%round(100*v,1)
    goal='the old high' if x['target_level']==0 else 'the %s line'%p(x['target_level']) if x['target_level']>0 else '%s above the old high'%p(-x['target_level'])
    return card(BLUE,['## Bonded Dip · buy and sell settings\nPaper test of the golden zone on bonded Pump.fun coins. Settings %s.'%cfg['version'],
        '**Buy**\n• Bonded %d minutes to %g hours ago\n• Ran at least %gx after bonding\n• Fell back into the golden zone: %s to %s of the run given back\n• Bounced %s+ off the dip, more buys than sells, selling fading'%(b['min_age_minutes'],b['max_age_hours'],b['min_run'],p(b['zone_top']),p(b['zone_bottom']),p(b['bounce'])),
        '**Sell everything at whichever comes first**\n• Target: %s\n• Stop: %s under the %s line\n• Time: %d minutes'%(goal,p(x['stop_buffer']),p(x['stop_level']),x['max_minutes']),
        '**Never buy when**\n• Liquidity is under %s\n• Top 10 wallets hold more than %g%%\n• Wallets are linked, or one is on the Rug Intel list\n• The creator holds more than %g%% or has a record of dead coins\n• It is a copycat, or RugCheck shows a danger'%(R.usd(k['min_liquidity']),k['max_top10_pct'],k['max_creator_pct']),
        'Testing · paper only · not advice'])

def send(hook, payload, mid=None, picture=None, opener=urllib.request.urlopen):
    """Post (returns the message id) or edit (True / 'missing' / False), with a picture file or none. Components v2 needs with_components=true."""
    base,_,q=hook.partition('?'); q='with_components=true'+('&'+q if q else '')
    url=base+('/messages/%s?'%mid if mid else '?wait=true&')+q
    body={k:v for k,v in payload.items() if not (mid and k in ('username','avatar_url'))}
    if mid and not picture: body['attachments']=[]                            # an edit without a picture also removes the old one
    try: data,ctype=K.multipart(body,[(CHART,picture)]) if picture else (json.dumps(body).encode(),'application/json')
    except OSError: return False if mid else None
    for a in range(3):
        try:
            req=urllib.request.Request(url,data=data,headers={'Content-Type':ctype,'User-Agent':'MemeRadar/1.0'},method='PATCH' if mid else 'POST')
            with opener(req,timeout=20) as r: raw=r.read()
            return True if mid else json.loads(raw.decode()).get('id')
        except urllib.error.HTTPError as e:
            if e.code==429 and a<2: time.sleep(R.retry_after(e,3)); continue
            if mid and e.code==404: return 'missing'
            print('discord refused',e.code,e.read()[:300] if hasattr(e,'read') else ''); return False if mid else None
        except Exception as e: print('discord error',type(e).__name__); return False if mid else None

def keep(s, key, payload, post):
    """Post once, then edit in place."""
    b=s.setdefault(key,{})
    if b.get('id'):
        r=post(payload,b['id'])
        if r!='missing': return r is True
    b['id']=post(payload); return bool(b['id'])

# --- run ----------------------------------------------------------------------------------------------------------------------
def load(path=None):
    try: s=json.loads(Path(path or STATE_PATH).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('coins',{}),('trades',[]),('health',{}),('board',{}),('rules',{})): s.setdefault(k,v)
    return s

def save(s, path=None):
    p=Path(path or STATE_PATH); p.parent.mkdir(parents=True,exist_ok=True); tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(s,default=str)); tmp.replace(p)

def prune(s, now, cfg=None):
    top=(cfg or CFG)['buy']['max_age_hours']*60
    for c in s['coins'].values():
        if c.get('done'): c.pop('bars',None)
    for m,c in list(s['coins'].items()):
        age=mins(c['born'],now)
        if age>top+60: del s['coins'][m]
        elif not c.get('done') and (age>top or (age>20 and mins(c.get('priced') or c['seen'],now)>20) or (c.get('hi') and age>30 and c.get('liq',1e9)<3000)): c['done']='expired'
    closed=[t for t in s['trades'] if t['status']=='closed']
    if len(closed)>KEEP_CLOSED:
        old={id(t) for t in closed[:len(closed)-KEEP_CLOSED]}; s['trades']=[t for t in s['trades'] if id(t) not in old]

def tick(s, now, fetch, post=None, log=print, find=True, cfg=None, clock=None):
    """One look: find coins, price them, sell, then judge new setups. post(payload[, message id]) -> id / True, or None = no channel."""
    cfg=cfg or CFG; clock=clock or (lambda: now)
    if find: discover(s,now,fetch,log)
    live={m:c for m,c in s['coins'].items() if not c.get('done')}; opened=[t for t in s['trades'] if t['status']=='open']
    pools={**{t['mint']:t['pool'] for t in opened},**{m:c['pool'] for m,c in live.items()}}
    seen=set(); q=quotes(pools,fetch,pools,log,seen); s['health'].update(priced=len(q),asked=len(pools),at=now.isoformat())
    for t in opened:
        px=(q.get(t['mint']) or {}).get('price'); was=t['legs']['zone']['status']
        if px:
            t['priced']=now.isoformat()
            if was=='open' and 'bars' in t: F.add_bar(t['bars'],now.timestamp(),px)
            step(t,px,now)
        elif t['mint'] in seen and gone(t,now):                        # DexScreener answered, and this coin has no pool left
            for n in ('zone','fixed'):
                if t['legs'][n]['status']=='open': _close(t,n,0.0,now,'dead')
            t['last']=0.0; t['status']='closed'
        if was=='open' and t['legs']['zone']['status']=='closed' and not t['failed'] and post:
            pic=draw_chart(t); post_with_chart(post,lambda ch: sell_card(t,ch),pic)
            if t.get('msg'): post_with_chart(post,lambda ch: buy_card(t,False,ch),pic,t['msg'])
        elif px and post and not t['failed'] and t['legs']['zone']['status']=='open' and t.get('msg') and t.get('bars') and t.get('drawn')!=t['bars'][-1][0]:
            t['drawn']=t['bars'][-1][0]; pic=draw_chart(t)                     # a new 5-minute candle: refresh the chart and the price since call
            if pic: post(buy_card(t,ping=False,chart=True),t['msg'],pic)       # no fallback: a failed refresh leaves the old chart up
        if t['legs']['zone']['status']=='closed': t.pop('bars',None)          # drawn for the last time: keep the record small
    fired=[]
    for m,c in live.items():
        x=q.get(m)
        if not x: continue
        c['priced']=now.isoformat(); c['liq']=x['liq']; swing(c,x['price'],cfg); F.add_bar(c.setdefault('bars',[]),now.timestamp(),x['price'])
        if c.get('dip') and 'holders0' not in c:                              # first dip: note the holder count, to see if it grows
            try: c['holders0']=int(R.num(fetch(R.RC_FULL%m).get('totalHolders')))
            except Exception: c['holders0']=0
        rules=signal(c,x,now,cfg)
        c['peak_sells']=max(c.get('peak_sells',0),x['sells5'])
        if len(rules)<7 or not all(ok for _,ok in rules): continue
        if c.get('checked') and mins(c['checked'],now)<3: continue            # RugCheck was unreadable a moment ago
        c['checked']=now.isoformat(); got=safety(c,m,x,now,fetch,cfg)
        if not got: log('no RugCheck report',c['symbol']); continue
        checks,notes=got; failed=[k for k,_,ok in checks if not ok]
        if not failed and sum(1 for t in s['trades'] if t['status']=='open' and not t['failed'])>=cfg['limits']['max_open']: log('max open, skipped',c['symbol']); continue
        c['done']='rejected' if failed else 'bought'
        t=open_trade(s,m,c,x,now,rules,checks,notes,failed,cfg); fired.append(t)
        log('REJECTED (tracked)' if failed else 'PAPER BUY',c['symbol'],','.join(failed))
        if failed or not post: continue
        t['msg']=post(buy_card(t)) or None
        after=quotes([m],fetch,{m:c['pool']},log).get(m)              # results start when the post is visible
        if after: price_in(t,after['price']); t['mcap']=after['mcap'] or t['mcap']
        t['opened']=clock().isoformat(); t['drawn']=t['bars'][-1][0] if t.get('bars') else None
        if t['msg']: post_with_chart(post,lambda ch: buy_card(t,False,ch),draw_chart(t),t['msg'])
    prune(s,now,cfg)
    return fired

def summary(s): return {'name':NAME,'paper_only':True,'settings':CFG,'results':report(s),'health':s['health']}

def fetch_live(url):
    """GeckoTerminal gets one try: waiting out its rate limit would hold up the sells. The next minute looks again."""
    return R.get(url,tries=1 if url.startswith(R.GT) else 2)

def main():
    mode=os.environ.get('MODE','run'); limit=float(os.environ.get('MAX_MINUTES','1') or 1); s=load()
    clock=lambda: dt.datetime.now(dt.timezone.utc); start=clock(); post=None
    if mode!='preview' and HOOK: post=lambda p,mid=None,pic=None: send(HOOK,p,mid,pic)
    elif mode!='preview': print('DISCORD_BONDEDDIP_WEBHOOK is not set: recording only, nothing is posted')
    if post and s['rules'].get('version')!=CFG['version'] and keep(s,'rules',rules_card(),post): s['rules']['version']=CFG['version']
    found=board=None; i=0
    while True:
        now=clock(); find=not found or (now-found).total_seconds()>=DISCOVER_EVERY
        try: tick(s,now,fetch_live,post,find=find,clock=clock)
        except Exception as e: print('tick error',type(e).__name__,e)      # one bad answer must not end the hour
        if find: found=now
        if post and (not board or (now-board).total_seconds()>=300): keep(s,'board',board_card(s,clock()),post); board=now
        if mode!='preview': save(s)
        i+=1
        if i%20==1: print(json.dumps({'pass':i,'watching':sum(1 for c in s['coins'].values() if not c.get('done')),'ran':sum(1 for c in s['coins'].values() if c.get('hi') and c['hi']>=c['lo']*CFG['buy']['min_run']),'health':s['health'],'results':report(s)['golden_zone']}),flush=True)
        if (clock()-start).total_seconds()>=60*limit: break
        time.sleep(max(1,POLL-(clock()-now).total_seconds()))
    print(json.dumps(summary(s)['results']))

if __name__=='__main__': main()
