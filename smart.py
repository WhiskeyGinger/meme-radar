"""🧠 Smart Money: wallets that keep turning up early in Solana meme coins that run. The mirror image of 🛡️ Rug Intel.

Same data as Rug Intel: the 🎓 Graduates scanner (radar.py) saves the top real wallets of every graduate it deep-checks, at the
moment it checks it (wallet_obs in radar.json on the radar-data branch, kept 48 hours). Holding a coin at that point means a wallet
got in right after graduation, before most buyers.

  1. Every hour this copies new snapshots into its own record and then follows each coin's price for WINDOW_HOURS (24) through
     GeckoTerminal, keeping the highest price it sees (hourly samples, so a spike shorter than an hour can be missed).
  2. A coin is a 🟢 RUNNER as soon as its price reaches WIN_X (2x) the price at the check. After 24 hours without that it is
     🔴 COLLAPSED (at most COLLAPSE (10%) of the price left) or ⚪ FLAT. Coins whose price can't be read are left out.
  3. Each wallet's record = runners / collapsed / flat coins it held at check time. A wallet is 🧠 SMART at MIN_WINS (3)+ runners
     with a runner rate of MIN_RATE (40%)+ and a collapse rate of at most MAX_RUG_RATE (25%); 👀 WATCHED at 2 runners with those
     rates. Wallets on Rug Intel's flagged list are never smart (pump-and-dump crews also hold runners for a while).

Posts (own channel only, DISCORD_SMART_WEBHOOK; nothing is posted without it):
  - 🧠 a card when a wallet becomes smart (at most MAX_ALERTS per run);
  - 💰 a card when a newly checked graduate has smart wallets among its top holders (at most MAX_ALERTS per run);
  - one 🧠 board message, edited in place every run: coverage, the smart leaderboard and the watchlist.
The lists are published to the smart-data branch (smart.json); the radar reads it and logs, on every graduate trade, how many
smart wallets held the coin (a log-only test signal: it never changes an alert until the numbers show it helps).

On-chain track records only; nothing here tries to find out who is behind a wallet. Research only, not advice.
"""
import datetime as dt, json, os
from pathlib import Path
import radar as R

STATE_PATH=Path(os.environ.get('SMART_STATE_PATH','.state/smart-record.json'))
RADAR_PATH=Path(os.environ.get('RADAR_JSON','.state/radar-in.json'))
FLAGGED_PATH=Path(os.environ.get('FLAGGED_PATH','.state/flagged_wallets.json'))
HOOK=os.environ.get('DISCORD_SMART_WEBHOOK','').strip()                # own channel only: no fallback to any other channel
NAME='Smart Money'
WHO={'username':'Odds & Ends · %s'%NAME,
     'avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/main/brand/smart-money.png'}
GREEN=0x3DDC84; GOLD=0xF2C230

def env(name, default): return float(os.environ.get(name,'') or default)
WINDOW_HOURS=env('SMART_WINDOW_HOURS',24); GIVE_UP_HOURS=env('SMART_GIVE_UP_HOURS',30)
WIN_X=env('SMART_WIN_X',2.0); COLLAPSE=env('SMART_COLLAPSE',0.10)
MIN_WINS=int(env('SMART_MIN_WINS',5)); WATCH_WINS=int(env('SMART_WATCH_WINS',3)); MIN_RATE=env('SMART_MIN_RATE',0.40); MAX_RUG_RATE=env('SMART_MAX_RUG_RATE',0.25)
MIN_PCT=env('SMART_MIN_PCT',0.3)                       # a wallet must hold at least this % of supply at the check to count
MAX_ALERTS=3; BOARD_ROWS=12; WATCH_ROWS=6; KEEP_DAYS=60
# 🤖 v2 screen (2026-12-08): bots, flippers, insiders, twins and losing wallets never count, however many runners they held.
BOT_TX_DAY=int(env('SMART_BOT_TX_DAY',300))          # 300+ transactions in the last 24 h = a bot
FLIP_RATE=env('SMART_FLIP_RATE',0.6); FLIP_MIN=3     # gone from the top holders ~1 h after the check in 60%+ of 3+ checked coins
INSIDER_RATE=env('SMART_INSIDER_RATE',0.5)           # labelled insider by RugCheck in half or more of its coins (at least 2)
TWIN_MIN=3                                           # same 3+ coins as an earlier wallet, nothing else = the same person
PNL_MIN_CLOSED=5                                     # with HELIUS_API_KEY: 5+ sold-out coins and a loss after fees = loser
SCREEN_HOURS=24; SCREEN_MAX=25                       # re-check a wallet once a day; at most 25 lookups per run
RPC=os.environ.get('SOLANA_RPC','https://api.mainnet-beta.solana.com'); HELIUS_KEY=os.environ.get('HELIUS_API_KEY','').strip()
REASONS={'bot':'🤖 bot (trades around the clock)','flipper':'⚡ flipper (sells within the hour)','insider':'🕵️ insider (launch-team wallet)',
         'twin':'👯 twin of another wallet','loser':'📉 loses money after fees'}
READY_TRADES=int(env('SMART_READY_TRADES',30)); READY_EDGE=env('SMART_READY_EDGE',0.10)
SUMMARY_PATH=Path(os.environ.get('RADAR_SUMMARY','.state/radar-summary.json'))

SOLSCAN='https://solscan.io/account/%s'; RUGCHECK='https://rugcheck.xyz/tokens/%s'; POOL='https://www.geckoterminal.com/solana/pools/%s'

def short(a): return a[:4]+'…'+a[-4:]
def hours_since(iso, now): return (now-dt.datetime.fromisoformat(iso)).total_seconds()/3600
def ago(iso, now):
    m=int((now-dt.datetime.fromisoformat(iso)).total_seconds()//60)
    return '%dm ago'%m if m<60 else ('%dh ago'%(m//60) if m<2880 else '%dd ago'%(m//1440))

# --- record --------------------------------------------------------------------------------------------------------------------
def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('coins',{}),('smart',{}),('alerted',{}),('board',{}),('screen',{})): s.setdefault(k,v)
    return s

def save(s, now, path=STATE_PATH):
    keep=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    s['coins']={k:v for k,v in s['coins'].items() if v['at']>=keep}
    s['alerted']={k:v for k,v in s['alerted'].items() if v>=keep}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def load_json(path):
    try: return json.loads(Path(path).read_text())
    except (OSError,ValueError): return {}

def load_flagged(path=FLAGGED_PATH):
    try: return set(load_json(path).get('flagged') or [])
    except AttributeError: return set()

def ingest(s, radar):
    """Copy new graduate wallet snapshots from the radar. Returns the mints that are new this run."""
    new=[]
    for m,o in (radar.get('wallet_obs') or {}).items():
        if m in s['coins'] or not o.get('price') or not o.get('pool'): continue
        s['coins'][m]={'symbol':o.get('symbol') or '?','pool':o['pool'],'at':o['at'],'price':o['price'],'peak':o['price'],'last':o['price'],
                       'passed':bool(o.get('ok')),'wallets':[w for w in o.get('wallets') or [] if R.num(w[1])>=MIN_PCT],'outcome':None}
        new.append(m)
    return new

def merge_radar(s, radar):
    """Fold in the radar's 10-minute price samples (a spike between our hourly reads still counts) and its second wallet
    snapshot about an hour after the check: wallets gone from the top holders by then are recorded as 'flippers'. Data only:
    flippers don't change tiers yet."""
    wf=(radar or {}).get('wallet_follow') or {}
    for m,c in s['coins'].items():
        if m not in wf: continue
        if not c.get('outcome'):
            pk=R.peak_since(radar,m,c['at'],WINDOW_HOURS)
            if pk: c['peak']=max(c.get('peak') or 0,pk)
        v=wf[m]
        if 'flippers' not in c and v.get('wallets_1h') is not None and v.get('at_1h','')>c['at']:
            still={w[0] for w in v['wallets_1h']}
            c['flippers']=[w[0] for w in c.get('wallets') or [] if w[0] not in still]

def follow(s, now, fetch=R.get, log=print, radar=None):
    """Update the peak price of every coin still in its window and decide the ones that ran or whose window ended."""
    merge_radar(s,radar)
    live=[(m,c) for m,c in s['coins'].items() if not c.get('outcome')]
    done=[]
    for i in range(0,len(live),30):
        chunk=live[i:i+30]
        try: px={q['pool']:q['price'] for q in R.pools(fetch(R.GT+'pools/multi/'+','.join(c['pool'] for _,c in chunk)+'?include=base_token'))}
        except Exception as e: log('price error',type(e).__name__); px={}
        finally: R.sleep_between(2)
        for m,c in chunk:
            p=px.get(c['pool']); age=hours_since(c['at'],now)
            if p:
                c['last']=p; c['seen']=now.isoformat()
                if age<=WINDOW_HOURS+1: c['peak']=max(c.get('peak') or 0,p)
            if c['peak']>=c['price']*WIN_X:
                c.update(outcome='win',decided=now.isoformat()); done.append(m)
            elif age>=WINDOW_HOURS and p:
                c.update(outcome='rug' if p<=c['price']*COLLAPSE else 'flat',decided=now.isoformat()); done.append(m)
            elif age>=GIVE_UP_HOURS:
                c.update(outcome='unknown',decided=now.isoformat())
    return done

def tally(s):
    """wallet -> {wins, rugs, flat, coins:[(at, symbol, mint, outcome, pct, best_x)]}, over decided coins only."""
    w={}
    for m,c in s['coins'].items():
        if c.get('outcome') not in ('win','rug','flat'): continue
        for a,pct,*_ in c.get('wallets') or []:
            e=w.setdefault(a,{'wins':0,'rugs':0,'flat':0,'coins':[],'flips':0,'flip_checked':0,'insider':0})
            e['insider']+=bool(_[0]) if _ else 0
            e[{'win':'wins','rug':'rugs','flat':'flat'}[c['outcome']]]+=1
            if 'flippers' in c: e['flip_checked']+=1; e['flips']+=a in c['flippers']
            e['coins'].append((c['at'],c['symbol'],m,c['outcome'],R.num(pct),round(c['peak']/c['price'],2)))
    for e in w.values():
        e['coins'].sort(reverse=True); n=e['wins']+e['rugs']+e['flat']
        e['n']=n; e['rate']=e['wins']/n if n else 0; e['rug_rate']=e['rugs']/n if n else 0; e['last']=e['coins'][0][0]
    return w

def tier(e, flagged=frozenset(), addr=None):
    if addr in flagged or e.get('screened') or e['rate']<MIN_RATE or e['rug_rate']>MAX_RUG_RATE: return None
    return 'smart' if e['wins']>=MIN_WINS else ('watch' if e['wins']>=WATCH_WINS else None)

# --- 🤖 v2 screen ---------------------------------------------------------------------------------------------------------------
def _rpc(method, params, opener=None):
    import urllib.request
    opener=opener or urllib.request.urlopen
    req=urllib.request.Request(RPC,data=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(),
                               headers={'Content-Type':'application/json','User-Agent':'SmartMoney/2.0'})
    with opener(req,timeout=30) as r: return json.loads(r.read()).get('result')

def tx_per_day(addr, now, rpc=_rpc):
    """Transactions in the last 24 h (counted up to 1,000), or None if the RPC can't be read."""
    try: sigs=rpc('getSignaturesForAddress',[addr,{'limit':1000}]) or []
    except Exception: return None
    cut=(now-dt.timedelta(hours=24)).timestamp()
    return sum(1 for x in sigs if (x.get('blockTime') or 0)>=cut)

def helius_pnl(addr, get=None, pages=3):
    """(closed coins, realized SOL after fees) from Helius's parsed swaps, or None without HELIUS_API_KEY / on error.
    Per coin: SOL paid to buy vs SOL received selling; a coin counts once 90%+ of what was bought is sold."""
    if not HELIUS_KEY: return None
    get=get or R.get; pos={}; before=''
    try:
        for _ in range(pages):
            txs=get('https://api.helius.xyz/v0/addresses/%s/transactions?api-key=%s&type=SWAP&limit=100%s'%(addr,HELIUS_KEY,before))
            if not txs: break
            for t in txs:
                sol=sum(a.get('nativeBalanceChange',0) for a in t.get('accountData') or [] if a.get('account')==addr)/1e9; tok={}
                for a in t.get('accountData') or []:
                    for b in a.get('tokenBalanceChanges') or []:
                        if b.get('userAccount')!=addr: continue
                        r=b.get('rawTokenAmount') or {}; amt=int(r.get('tokenAmount') or 0)/10**int(r.get('decimals') or 0)
                        tok[b['mint']]=tok.get(b['mint'],0)+amt
                sol+=tok.pop('So11111111111111111111111111111111111111112',0)
                ch={k:v for k,v in tok.items() if abs(v)>1e-12}
                if len(ch)!=1 or abs(sol)<0.001: continue
                m,d=next(iter(ch.items())); p=pos.setdefault(m,[0.0,0.0,0.0,0.0])   # spent, got, bought, sold
                if d>0 and sol<0: p[0]+=-sol; p[2]+=d
                elif d<0 and sol>0: p[1]+=sol; p[3]+=-d
            before='&before='+txs[-1]['signature']
    except Exception: return None
    closed=[p for p in pos.values() if p[2]>0 and p[3]>=0.9*p[2]]
    return len(closed),round(sum(p[1]-p[0] for p in closed),3)

def screen(s, w, now, rpc=_rpc, pnl=helius_pnl, log=print, lookup=True):
    """Mark wallets that must never count as smart (e['screened'] = reason). Free checks from our own record (flipper, insider,
    twin) run on every wallet; the RPC checks (bot, loser) run only on wallets with WATCH_WINS+ runners, cached SCREEN_HOURS."""
    seen={}
    for a,e in sorted(w.items(),key=lambda x:(x[1]['coins'][-1][0] if x[1]['coins'] else '',x[0])):   # oldest first keeps the original
        if e.get('flip_checked',0)>=FLIP_MIN and e.get('flips',0)>=FLIP_RATE*e['flip_checked']: e['screened']='flipper'; continue
        if e.get('insider',0)>=2 and e['insider']>=INSIDER_RATE*e['n']: e['screened']='insider'; continue
        key=tuple(sorted(m for _,_,m,_,_,_ in e['coins']))
        if len(key)>=TWIN_MIN:
            if key in seen: e['screened']='twin'; e['twin_of']=seen[key]; continue
            seen[key]=a
    lookups=0
    for a,e in w.items():
        if e.get('screened') or e['wins']<WATCH_WINS: continue
        c=s['screen'].get(a)
        if not c or hours_since(c['at'],now)>=SCREEN_HOURS:
            if not lookup or lookups>=SCREEN_MAX:
                if not c: continue
            else:
                lookups+=1; c={'at':now.isoformat(),'tx24':tx_per_day(a,now,rpc),'pnl':pnl(a)}; s['screen'][a]=c
        if c.get('tx24') is not None and c['tx24']>=BOT_TX_DAY: e['screened']='bot'
        elif c.get('pnl') and c['pnl'][0]>=PNL_MIN_CLOSED and c['pnl'][1]<0: e['screened']='loser'
        e['verified']=bool(c.get('pnl'))
    keep=(now-dt.timedelta(days=7)).isoformat(); s['screen']={k:v for k,v in s['screen'].items() if v['at']>=keep}
    return {r:sum(1 for e in w.values() if e.get('screened')==r) for r in REASONS}

def ready_check(s, summary, now):
    """✅ once, when graduates with smart holders have READY_TRADES+ finished trades and beat the rest by READY_EDGE in average
    return with no more rugs per trade. Returns the embed to post, or None."""
    sig=(summary or {}).get('smart_signal') or {}; a=sig.get('with_smart') or {}; b=sig.get('without') or {}
    if s.get('ready_posted') or (a.get('trades') or 0)<READY_TRADES or not b.get('trades'): return None
    ra,rb=a.get('avg_return'),b.get('avg_return')
    if ra is None or rb is None or ra-rb<READY_EDGE or a['rugs']/a['trades']>b['rugs']/b['trades']: return None
    s['ready_posted']=now.isoformat()
    return {'title':'✅ Smart wallets ready for review','color':GREEN,
            'description':'🎓 Graduates holding smart wallets: **%d trades, avg %+.0f%%**. Without: **%d trades, avg %+.0f%%**.\n'
                          'That clears the bar (%d+ trades, %d+ points better, no more rugs). Claude will review the data and propose '
                          'a score boost in a PR; nothing changes for members until you OK it.'%(a['trades'],100*ra,b['trades'],100*rb,READY_TRADES,round(100*READY_EDGE)),
            'footer':{'text':FOOTER},'timestamp':now.isoformat()}

def ranked(w, which, flagged=frozenset()):
    return sorted(((a,e) for a,e in w.items() if tier(e,flagged,a)==which),key=lambda x:(-x[1]['wins'],-x[1]['rate'],x[1]['rugs'],x[0]))

def coverage(s, now):
    cs=[c for c in s['coins'].values() if c.get('outcome') in ('win','rug','flat')]
    wins=sum(1 for c in cs if c['outcome']=='win'); rugs=sum(1 for c in cs if c['outcome']=='rug')
    return {'coins':len(s['coins']),'decided':len(cs),'runners':wins,'collapsed':rugs,'flat':len(cs)-wins-rugs,
            'runner_rate':round(wins/len(cs),4) if cs else None,'following':sum(1 for c in s['coins'].values() if not c.get('outcome'))}

# --- Discord -------------------------------------------------------------------------------------------------------------------
FOOTER='Smart Money · on-chain track records · research only · not advice'

def record_text(e):
    return '**%d** ran %gx+ · **%d** collapsed · **%d** flat · **%d%%** runner rate'%(e['wins'],WIN_X,e['rugs'],e['flat'],round(100*e['rate']))

def wallet_embed(addr, e, now):
    icon={'win':'🟢','rug':'🔴','flat':'⚪'}
    rows=['%s **$%s** · held %.1f%% · best %.1fx · checked %s'%(icon[o],sym[:14],pct,bx,ago(at,now)) for at,sym,m,o,pct,bx in e['coins'][:8]]
    if len(e['coins'])>8: rows.append('…and %d more'%(len(e['coins'])-8))
    return {'title':'🧠 New smart wallet','color':GREEN,'url':SOLSCAN%addr,
            'description':'`%s`\nWas a top holder, right after graduation, of **%d coins that went on to %gx or more**.'%(addr,e['wins'],WIN_X),
            'fields':[{'name':'Track record','value':record_text(e),'inline':False},
                      {'name':'Coins it held at check time','value':'\n'.join(rows)[:1024],'inline':False},
                      {'name':'What this means','value':'A repeat early holder of runners. It can still lose, and past runs don\'t promise the next one. '
                       'When it shows up in a new coin, you\'ll see a 💰 card here.','inline':False}],
            'footer':{'text':FOOTER},'timestamp':now.isoformat()}

def coin_embed(m, c, hits, w, now):
    lines=['[`%s`](%s) · held %.1f%% · %d runners of %d'%(short(a),SOLSCAN%a,pct,w[a]['wins'],w[a]['n']) for a,pct,tr in hits]
    return {'title':'💰 Smart money in $%s'%c['symbol'][:20],'color':GOLD,'url':POOL%c['pool'],
            'description':'**%d smart wallet%s** %s among the top holders when our 🎓 Graduates scanner checked this coin.'%(
                len(hits),'' if len(hits)==1 else 's','was' if len(hits)==1 else 'were'),
            'fields':[{'name':'Smart holders','value':'\n'.join(lines)[:1024],'inline':False},
                      {'name':'Safety check','value':'✅ passed the radar\'s rug checks' if c.get('passed') else '⚠️ did **not** pass the radar\'s rug checks','inline':True},
                      {'name':'Price at check','value':'$%.8g'%c['price'],'inline':True}],
            'footer':{'text':FOOTER+' · not a buy signal on its own'},'timestamp':now.isoformat()}

def coin_buttons(m, c):
    return [{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':POOL%c['pool']},
                                    {'type':2,'style':5,'label':'RugCheck','url':RUGCHECK%m}]}]

def row(i, addr, e, now):
    return '`%2d` [`%s`](%s) · %d/%d ran (%d%%) · last %s'%(i,short(addr),SOLSCAN%addr,e['wins'],e['n'],round(100*e['rate']),ago(e['last'],now))

LIST_URL='https://github.com/WhiskeyGinger/meme-radar/blob/smart-data/smart.md'      # full list, rewritten every run

def list_button(n):
    return [{'type':1,'components':[{'type':2,'style':5,'label':'📋 See all %d wallets'%n,'url':LIST_URL}]}]

def with_list(rows, n):
    """Add the 📋 full-list button to a message's first button row (or a new row), so every post can open the list."""
    rows=[dict(r,components=list(r['components'])) for r in rows or []]
    btn=list_button(n)[0]['components'][0]
    if rows and len(rows[0]['components'])<5: rows[0]['components'].append(btn)
    else: rows.append({'type':1,'components':[btn]})
    return rows

def list_md(w, flagged, now):
    """Every smart and watched wallet as a page (smart.md on the smart-data branch, opened by the board's button)."""
    sm=ranked(w,'smart',flagged); wa=ranked(w,'watch',flagged)
    def table(rows):
        out=['| # | Wallet | Ran %gx+ | Collapsed | Runner rate | Quick sells | Last seen | Runners |'%WIN_X,'|---:|---|---:|---:|---:|---:|---|---|']
        for i,(a,e) in enumerate(rows):
            runs=', '.join('$%s (%.1fx)'%(sym.replace('|','')[:14],bx) for _,sym,_,o,_,bx in e['coins'] if o=='win')
            flips='%d of %d'%(e.get('flips',0),e['flip_checked']) if e.get('flip_checked') else '–'
            out.append('| %d | [`%s`](%s) | %d of %d | %d | %d%% | %s | %s | %s |'%(i+1,short(a),SOLSCAN%a,e['wins'],e['n'],e['rugs'],round(100*e['rate']),flips,ago(e['last'],now),runs[:200] or '–'))
        return out
    md=['# 🧠 Smart Money · all wallets','','Wallets that keep holding Solana meme coins early, before they run. Tap a wallet to open it on Solscan. '
        'Updated %s UTC (every hour).'%now.strftime('%b %d, %H:%M'),'',
        '**%d smart** (%d+ coins that ran %gx at a %d%%+ runner rate, ≤%d%% collapsed) · **%d on watch** (%d+ runners)'%(len(sm),MIN_WINS,WIN_X,round(100*MIN_RATE),round(100*MAX_RUG_RATE),len(wa),WATCH_WINS),'',
        '## 🧠 Smart · %d'%len(sm),'']+(table(sm) if sm else ['None yet.'])+['','## 👀 On watch · %d'%len(wa),'']+(table(wa) if wa else ['None yet.'])+\
       ['','*Quick sells = times the wallet was gone from the top holders about an hour after our check (a flipper sign).*',
        '*Research only · not advice. Bots, flippers, insiders, twins, wallets that lose money after fees and the 🛡️ Rug Intel flagged list are left out.*','']
    return '\n'.join(md)

def board_payload(s, w, flagged, now):
    cov=coverage(s,now); sm=ranked(w,'smart',flagged); wa=ranked(w,'watch',flagged)
    cov_lines=['**%d** graduates tracked · **%d** decided · **%d** still being followed'%(cov['coins'],cov['decided'],cov['following']),
               '**%d** ran %gx+ · **%d** collapsed · **%d** flat%s'%(cov['runners'],WIN_X,cov['collapsed'],cov['flat'],
               ' · base runner rate **%d%%**'%round(100*cov['runner_rate']) if cov['runner_rate'] is not None else '')]
    dr=s.get('dropped') or {}
    if any(dr.values()): cov_lines.append('🧹 Left out: '+' · '.join('%d %s'%(v,REASONS[k].split(' (')[0]) for k,v in dr.items() if v))
    fields=[{'name':'📡 Coverage','value':'\n'.join(cov_lines),'inline':False}]
    if sm:
        lines=[row(i+1,a,e,now) for i,(a,e) in enumerate(sm[:BOARD_ROWS])]
        if len(sm)>BOARD_ROWS: lines.append('…and %d more in smart.json'%(len(sm)-BOARD_ROWS))
        fields.append({'name':'🧠 Smart wallets · %d'%len(sm),'value':'\n'.join(lines)[:1024],'inline':False})
    else:
        fields.append({'name':'🧠 Smart wallets · 0','value':'None yet. A wallet becomes smart after %d+ coins that ran %gx, with a %d%%+ runner rate. '
                       'The record builds from every graduate the radar checks.'%(MIN_WINS,WIN_X,round(100*MIN_RATE)),'inline':False})
    if wa: fields.append({'name':'👀 On watch · %d'%len(wa),'value':'\n'.join(row(i+1,a,e,now) for i,(a,e) in enumerate(wa[:WATCH_ROWS]))[:1024],'inline':False})
    fields.append({'name':'📘 Method','value':'Top wallets of each new Pump.fun graduate are recorded **when our scanner checks it**. '
                   'The price is then followed for %dh: %gx or more = ran, ≤%d%% left = collapsed, else flat. '
                   'Smart = %d+ runners at a %d%%+ runner rate and ≤%d%% collapsed; watch = %d. Bots, flippers, insiders, twins, losing wallets '
                   'and Rug Intel\'s flagged wallets never count.'%(
                   WINDOW_HOURS,WIN_X,round(100*COLLAPSE),MIN_WINS,round(100*MIN_RATE),round(100*MAX_RUG_RATE),WATCH_WINS),'inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🧠 Smart Money · Wallet Leaderboard','color':GREEN,
            'description':'Wallets that keep getting into Solana meme coins early, right before they run.',
            'fields':fields,'footer':{'text':FOOTER+' · updated hourly'},'timestamp':now.isoformat()}],
            'components':list_button(len(ranked(w,'smart',flagged))+len(ranked(w,'watch',flagged)))}

def update_board(s, p, post=None, edit=None):
    if not HOOK: print('[no webhook] board:',json.dumps(p,ensure_ascii=False)[:400]); return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s['board']
    if b.get('id'):
        r=edit(b['id'],p)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(p)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

def export(s, w, flagged, now):
    """What the radar reads (smart.json on the smart-data branch)."""
    sm=ranked(w,'smart',flagged); wa=ranked(w,'watch',flagged)
    det=lambda e,t: {'tier':t,'wins':e['wins'],'rugs':e['rugs'],'flat':e['flat'],'rate':round(e['rate'],4),'last':e['last'],
                     'coins':[sym for _,sym,_,o,_,_ in e['coins'] if o=='win'][:10]}
    return {'updated':now.isoformat(),'rule':'%d+ coins that ran %gx at a %d%%+ runner rate, ≤%d%% collapsed'%(MIN_WINS,WIN_X,round(100*MIN_RATE),round(100*MAX_RUG_RATE)),
            'smart':[a for a,_ in sm],'watch':[a for a,_ in wa],
            'detail':{**{a:det(e,'watch') for a,e in wa},**{a:det(e,'smart') for a,e in sm}},'coverage':coverage(s,now)}

# --- run ----------------------------------------------------------------------------------------------------------------------
def run(s, radar, now, flagged=frozenset(), fetch=R.get, send=None, post=None, edit=None, log=print, rpc=_rpc, pnl=helius_pnl, summary=None):
    send=send or (lambda p: R.deliver(HOOK,p) if HOOK else print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:400]) or True)
    new=ingest(s,radar); done=follow(s,now,fetch,log,radar)
    w=tally(s); dropped=screen(s,w,now,rpc=rpc,pnl=pnl,log=log); sm=ranked(w,'smart',flagged); smart=dict(sm); n=len(sm)+len(ranked(w,'watch',flagged))
    for a in [a for a in s['smart'] if a not in smart]: s['smart'].pop(a)          # a wallet that lost its place can earn a new card
    new_smart=[]
    for a,e in sm:                                                    # 🧠 wallets that just became smart
        if a in s['smart']: s['smart'][a].update(wins=e['wins'],n=e['n']); continue
        if len(new_smart)>=MAX_ALERTS: break                          # the rest are announced next run
        if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[wallet_embed(a,e,now)],
                 'components':with_list([{'type':1,'components':[{'type':2,'style':5,'label':'Wallet on Solscan','url':SOLSCAN%a}]}],n)}):
            s['smart'][a]={'at':now.isoformat(),'wins':e['wins'],'n':e['n']}; new_smart.append(a)
    coin_alerts=[]
    for m in sorted(new,key=lambda m: s['coins'][m]['at']):           # 💰 smart wallets in a coin the radar just checked
        c=s['coins'][m]
        if m in s['alerted'] or c.get('outcome') or hours_since(c['at'],now)>2: continue   # already ran / old snapshot: not news
        hits=[(a,R.num(pct),tr) for a,pct,*tr in c['wallets'] if a in smart]
        if not hits or len(coin_alerts)>=MAX_ALERTS: continue
        if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[coin_embed(m,c,hits,w,now)],'components':with_list(coin_buttons(m,c),n)}):
            s['alerted'][m]=now.isoformat(); coin_alerts.append(c['symbol'])
    rd=ready_check(s,summary,now)
    if rd and not send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[rd]}): s.pop('ready_posted',None)
    s['last_run']=now.isoformat(); s['dropped']=dropped
    board=update_board(s,board_payload(s,w,flagged,now),post,edit)
    return {'new_coins':len(new),'decided':len(done),'smart':len(sm),'watch':len(ranked(w,'watch',flagged)),
            'new_smart':[short(a) for a in new_smart],'dropped':dropped,'ready':bool(rd),'coin_alerts':coin_alerts,'board':board,'coverage':coverage(s,now)}

def main():
    now=dt.datetime.now(dt.timezone.utc); s=load(); flagged=load_flagged()
    out=run(s,load_json(RADAR_PATH),now,flagged,summary=load_json(SUMMARY_PATH))
    save(s,now)
    Path('out').mkdir(exist_ok=True)
    w=tally(s); screen(s,w,now,lookup=False)          # re-apply the screen from the cache, no new lookups
    Path('out/smart.json').write_text(json.dumps(export(s,w,flagged,now),indent=1))
    Path('out/smart.md').write_text(list_md(w,flagged,now))
    print(json.dumps(out),flush=True)

if __name__=='__main__': main()
