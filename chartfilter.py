"""📊 Chart Filter (testing): the owner's Pump.fun-terminal filters from a video (2026-12-09), run as a paper test in its own channel.

The filters, as given:
  • Trade the Graduated tab · Solana · launchpads Pump.fun, Stonk.fun and Raydium LaunchLab
  • Market cap $10K+
  • Global fees paid 4+ SOL (fake, bot-made charts pay almost no fees)
  • Mayhem Mode coins hidden (Pump.fun's AI agent trades those for their first 24 hours)
  • No callouts on flat charts with no real dip or movement; buy coins with real chart movement

How each one is measured (free data only):
  1. Graduated: a new pool (GeckoTerminal new_pools) on PumpSwap or Raydium whose token's launchpad_details say the bonding
     curve completed. Stonk.fun launches through Raydium LaunchLab, so its graduates land on Raydium with LaunchLab's.
     Judged MIN_AGE (10) to MAX_AGE (45) minutes after graduation, so there is a chart to read.
  2. Market cap at least MIN_MCAP ($10K).
  3. Global fees ≈: Helius's parsed copies of the pool's last 100 transactions give the average network + priority fee and
     Jito tip per transaction; times every buy and sell in the coin's pools (bonding curve included) over 24 h. At least
     MIN_FEES_SOL (4). Needs HELIUS_API_KEY; without it the check can't pass.
  4. Mayhem: PumpSwap pools carry an is_mayhem_mode flag on chain (public RPC). Raydium coins can't be Mayhem coins.
  5. Real chart (1-minute candles since graduation, at least MIN_CANDLES):
       - most candles move (MOVING share of candles with a 1%+ range),
       - not a staircase: RED_MIN-RED_MAX of the candles are red,
       - a real dip: at least DIP (15%) off a high, then won back at least half of it,
       - at least MIN_BUYERS (20) different buyers in the last 15 minutes.
  6. Rug basics (RugCheck): mint and freeze revoked, no RugCheck danger other than the LP warnings graduates always get.
  Pass all -> 🟢 paper BUY post.

Sell rules: the lab's Half-hour strategy (💰 +50% · 🛑 −30% · ⏰ 30 minutes), checked every 2 minutes. Every pick shows
✅ PROFIT or ❌ LOSS when it is sold, the BUY post is edited with the result, and the 📒 board lists every pick.
PAPER ONLY: no wallet, keys or order code. High risk, research only. Not advice.
"""
import base64, datetime as dt, json, os, time, urllib.request
from pathlib import Path
import radar as R, cult as C, mitch as M

GT=R.GT
STATE_PATH=Path(os.environ.get('CHARTFILTER_STATE_PATH','.state/chartfilter.json'))
HOOK=(os.environ.get('DISCORD_CHARTFILTER_WEBHOOK','') or os.environ.get('DISCORD_WEBHOOK_URL','')).strip()  # own channel, else the 🧪 lab
HELIUS_KEY=os.environ.get('HELIUS_API_KEY','').strip()
RPC=os.environ.get('SOLANA_RPC','https://api.mainnet-beta.solana.com')
NAME='Chart Filter'
WHO={'username':'Odds & Ends · %s'%NAME,'avatar_url':R.WHO['avatar_url']}

def env(name, default): return float(os.environ.get(name,'') or default)
MIN_AGE=env('CF_MIN_AGE_MIN',10); MAX_AGE=env('CF_MAX_AGE_MIN',45)
MIN_MCAP=env('CF_MIN_MCAP',1e4); MIN_FEES_SOL=env('CF_MIN_FEES_SOL',4)
MIN_CANDLES=int(env('CF_MIN_CANDLES',10)); MOVING=env('CF_MOVING',0.7); RED_MIN=env('CF_RED_MIN',0.25); RED_MAX=env('CF_RED_MAX',0.7)
DIP=env('CF_DIP',0.15); MIN_BUYERS=int(env('CF_MIN_BUYERS',20))
STAKE=10.0; TAKE=env('CF_TAKE',0.5); STOP=env('CF_STOP',0.3); MAX_MIN=env('CF_MAX_MINUTES',30)
MAX_OPEN=int(env('CF_MAX_OPEN',10)); LOOKUPS=int(env('CF_LOOKUPS',4))     # deep lookups per pass (GeckoTerminal allows 30 calls a minute)
GRAD_DEXES={'pumpswap','raydium','raydium-cp','raydium-cpmm'}
VERSION='v1'
VERSION_TEXT='graduates with real charts, 4+ SOL fees, no Mayhem; sell at +50%, −30% or after 30 minutes'
JITO_TIPS={'96gYZGLnJYVFmbjzopPSU6QiEV5fGqZNyN9nmNhvrZU5','HFqU5x63VTqvQss8hp11i4wVV8bD44PvwucfZ2bU7gRe','Cw8CFyM9FkoMi7K7Crf6HNQqf4uEMzpKw6QNghXLvLkY',
           'ADaUMid9yfUytqMBgopwjb2DTLSokTSzL1zt6iGPaS49','DfXygSm4jCyNCybVYYK6DwvWqjKee8pbDmJGcLWNDXjh','ADuUkR4vqLUMWXxW9gh6D6L8pMSawimctcNZ5pGwDcEt',
           'DttWaMuVvTiduZRnguLF7jNxTgiMBZ1hyAumKUiL2KRL','3AVi9Tg9Uo68tJfuvoKvqKNWKkC5wPdSSdeBnizKZ6jT'}

FILTERS=[('🎓 Tab','Graduated (finished the bonding curve)'),('⛓️ Chain','Solana'),
         ('🚀 Launchpads','Pump.fun · Stonk.fun · Raydium LaunchLab'),('💰 Market cap','$10K or more'),
         ('⛽ Global fees','4+ SOL paid (cuts fake, bot-made charts)'),('🙈 Mayhem Mode','Hidden'),
         ('📉 Flat charts','Skipped: no real dip or movement = no call'),('📈 Buy','Coins with real chart movement: real dips that get bought back, many buyers')]

def pause(sec=M.PAUSE):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

def launchpad(p):
    if p.get('dex')=='pumpswap': return 'Pump.fun'
    return 'LaunchLab (Bonk)' if (p.get('mint') or '').endswith('bonk') else 'LaunchLab / Stonk.fun'

# --- discovery ----------------------------------------------------------------------------------------------------------------
def discover(s, now, fetch, log=print, pages=3):
    """Remember new PumpSwap / Raydium pools (possible graduates) so each can be judged once it is MIN_AGE old."""
    seen=s.setdefault('seen',{}); dexes={}
    for page in range(1,pages+1):
        try: rows=R.pools(fetch(GT+'new_pools?include=base_token,dex&page=%d'%page))
        except Exception as e: log('new_pools error',type(e).__name__); rows=[]
        finally: pause()
        for p in rows:
            dexes[p['dex']]=dexes.get(p['dex'],0)+1
            if p['dex'] not in GRAD_DEXES or not p.get('born') or p['mint'] in seen: continue
            if (now-p['born']).total_seconds()/60>MAX_AGE: continue
            seen[p['mint']]={'pool':p['pool'],'born':p['born'].isoformat(),'dex':p['dex'],'symbol':p['symbol']}
    cut=(now-dt.timedelta(hours=6)).isoformat()                                  # forget old ones, keep the file small
    for m in [m for m,v in seen.items() if v['born']<cut]: del seen[m]
    return dexes

def due(s, now):
    return [(m,v) for m,v in s.get('seen',{}).items() if not v.get('done')
            and MIN_AGE<=(now-dt.datetime.fromisoformat(v['born'])).total_seconds()/60<=MAX_AGE]

# --- the checks ---------------------------------------------------------------------------------------------------------------
def chart(ohlcv):
    """Facts about the 1-minute candles (oldest first): candles, moving share, red share, biggest dip and how much came back."""
    try: rows=sorted(ohlcv['data']['attributes']['ohlcv_list'],key=lambda r:r[0])
    except (KeyError,TypeError): return None
    rows=[[R.num(x) for x in r[:5]] for r in rows if R.num(r[1])>0]
    if not rows: return None
    moving=sum(1 for r in rows if r[3]>0 and r[2]/r[3]-1>=0.01)
    red=sum(1 for r in rows if r[4]<r[1])
    hi=0.0; dip=0.0; dip_low=None; dip_hi=None; back=0.0
    for r in rows:                                                   # deepest fall from a running high, then the best bounce after it
        if r[2]>hi: hi=r[2]
        d=1-r[3]/hi if hi else 0
        if d>dip: dip=d; dip_low=r[3]; dip_hi=hi; back=0.0
        elif dip_low: back=max(back,(r[2]-dip_low)/(dip_hi-dip_low) if dip_hi>dip_low else 0)
    return {'candles':len(rows),'moving':round(moving/len(rows),2),'red':round(red/len(rows),2),'dip':round(dip,3),'back':round(min(back,9),2)}

def chart_checks(c, buyers15):
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    if not c: add(False,'Chart unreadable'); return checks
    add(c['candles']>=MIN_CANDLES,'%d one-minute candles'%c['candles'])
    add(c['moving']>=MOVING,'%.0f%% of candles move'%(100*c['moving']))
    add(RED_MIN<=c['red']<=RED_MAX,'%.0f%% red candles (%s)'%(100*c['red'],'not a staircase' if c['red']>=RED_MIN else 'staircase: almost no red'))
    add(c['dip']>=DIP and c['back']>=0.5,'Real dip: −%.0f%%, %.0f%% bought back'%(100*c['dip'],100*min(c['back'],1)))
    add(buyers15>=MIN_BUYERS,'%d buyers in 15 min'%buyers15)
    return checks

B58='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def b58(b):
    n=int.from_bytes(b,'big'); out=''
    while n: n,r=divmod(n,58); out=B58[r]+out
    return '1'*(len(b)-len(b.lstrip(b'\0')))+out

def b58dec(s):
    n=0
    for ch in s: n=n*58+B58.index(ch)
    raw=n.to_bytes((n.bit_length()+7)//8,'big') if n else b''
    return b'\0'*(len(s)-len(s.lstrip('1')))+raw

def _rpc(method, params):
    body=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode()
    req=urllib.request.Request(RPC,data=body,headers={'Content-Type':'application/json','User-Agent':'MemeRadar/1.0'})
    with urllib.request.urlopen(req,timeout=20) as r: return json.loads(r.read().decode()).get('result')

MAYHEM_AT=243   # PumpSwap Pool: 8 discriminator, bump u8, index u16, 6 pubkeys, lp_supply u64, coin_creator, then is_mayhem_mode
def mayhem(p, rpc=_rpc):
    """True / False for a PumpSwap pool, None when unreadable. The pool's base mint (bytes 43-75) must be the coin's mint,
    which proves the layout before the flag is trusted. Raydium coins: False (Mayhem is Pump.fun only)."""
    if p.get('dex')!='pumpswap': return False
    try:
        r=rpc('getAccountInfo',[p['pool'],{'encoding':'base64'}]); data=base64.b64decode(((r or {}).get('value') or {}).get('data',[''])[0])
    except Exception: return None
    if len(data)<75 or b58(data[43:75])!=p['mint']: return None
    return len(data)>MAYHEM_AT and data[MAYHEM_AT]==1

def fees_sol(p, fetch, get=None):
    """≈ Global fees in SOL: average (network + priority fee + Jito tip) of the pool's last 100 transactions times every buy and sell
    in the coin's pools over 24 h. None without HELIUS_API_KEY or on error."""
    if not HELIUS_KEY: return None
    get=get or R.get
    try:
        txs=get('https://api.helius.xyz/v0/addresses/%s/transactions?api-key=%s&limit=100'%(p['pool'],HELIUS_KEY)) or []
        per=[(t.get('fee') or 0)+sum(n.get('amount',0) for n in t.get('nativeTransfers') or [] if n.get('toUserAccount') in JITO_TIPS) for t in txs]
        if not per: return None
        total=tx_count(fetch(GT+'tokens/%s/pools'%p['mint']))
    except Exception: return None
    finally: pause()
    return round(sum(per)/len(per)/1e9*max(total,len(per)),2)

def tx_count(payload):
    """Every buy and sell over 24 h across the coin's pools (bonding curve and graduated pool)."""
    n=0
    for a in (payload or {}).get('data',[]):
        h=((a.get('attributes') or {}).get('transactions') or {}).get('h24') or {}
        n+=int(R.num(h.get('buys'))+R.num(h.get('sells')))
    return n

def rug_checks(rc):
    checks=[]
    auth=not rc.get('mintAuthority') and not rc.get('freezeAuthority')
    checks.append(('Mint & freeze revoked' if auth else 'Mint or freeze NOT revoked',auth))
    danger=[r.get('name') for r in (rc.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp' not in (r.get('name') or '').lower()]
    if rc.get('rugged'): danger.insert(0,'flagged as rugged')
    checks.append(('Danger: '+', '.join(danger[:2]) if danger else 'No RugCheck dangers',not danger))
    return checks

def one_pool(payload):
    """GeckoTerminal's single-pool answer has data as one object, not a list; R.pools reads lists."""
    if isinstance((payload or {}).get('data'),dict): payload=dict(payload,data=[payload['data']])
    return payload or {}

def judge(m, v, now, fetch, log=print, rpc=_rpc, helius=None):
    """One graduate through every filter. Returns {'ok','checks','p'} or None when it can't be judged yet."""
    try: live=R.pools(one_pool(fetch(GT+'pools/%s?include=base_token,dex'%v['pool'])))
    except Exception as e: log('pool error',v['symbol'],type(e).__name__); return None
    finally: pause()
    if not live: return None
    p=live[0]; p['dex']=p['dex'] or v['dex']; checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    try: info=((fetch(R.GT_TOKEN%m).get('data') or {}).get('attributes') or {})
    except Exception as e: log('token info',v['symbol'],type(e).__name__); return None
    finally: pause()
    lp=info.get('launchpad_details') or {}
    if not lp.get('completed'): v['done']='not_graduate'; return {'ok':False,'checks':[('Not a launchpad graduate',False)],'p':p,'final':True}
    add(True,'🎓 Graduated · %s'%launchpad(p))
    add(p['mcap']>=MIN_MCAP,'MC %s'%R.usd(p['mcap']))
    mh=mayhem(p,rpc)
    add(mh is False,'Mayhem Mode: %s'%('no' if mh is False else 'ON (hidden)' if mh else "couldn't read"))
    if not all(c[1] for c in checks): return {'ok':False,'checks':checks,'p':p,'final':mh is True}
    try: c=chart(fetch(GT+'pools/%s/ohlcv/minute?aggregate=1&limit=60&currency=usd&token=%s'%(p['pool'],m)))
    except Exception as e: log('candles',v['symbol'],type(e).__name__); return None
    finally: pause()
    checks+=chart_checks(c,p['buyers15'])
    if not all(c_[1] for c_ in checks): return {'ok':False,'checks':checks,'p':p,'chart':c}
    f=fees_sol(p,fetch,helius)
    add(f is not None and f>=MIN_FEES_SOL,'Global fees ≈ %s'%('%.1f SOL'%f if f is not None else '? (no Helius data)'))
    if not checks[-1][1]: return {'ok':False,'checks':checks,'p':p,'chart':c,'fees':f}
    try: rc=fetch(R.RC_FULL%m)
    except Exception as e: log('rugcheck',v['symbol'],getattr(e,'code',type(e).__name__)); rc=None
    finally: pause(1.5)
    if not rc: add(False,'RugCheck report unavailable'); return {'ok':False,'checks':checks,'p':p,'chart':c,'fees':f}
    checks+=rug_checks(rc)
    return {'ok':all(x[1] for x in checks),'checks':checks,'p':p,'chart':c,'fees':f}

# --- paper trades (simulated only) ---------------------------------------------------------------------------------------------
value=M.value; ret=M.ret

def open_trade(s, r, px, now):
    p=r['p']; cost=R.cost_for(p); fill=px*(1+cost)
    t={'mint':p['mint'],'symbol':p['symbol'],'pool':p['pool'],'dex':p['dex'],'opened':now.isoformat(),'entry':px,'fill':fill,
       'units':STAKE/fill,'left':STAKE/fill,'cash':0.0,'cost':cost,'version':VERSION,'status':'open','last':px,'high':px,'events':[],
       'mcap':p['mcap'],'fees':r.get('fees'),'chart':r.get('chart'),'rules':{'take':TAKE,'stop':STOP,'minutes':MAX_MIN}}
    s.setdefault('trades',[]).append(t); return t

def step(t, px, now):
    """Apply the Half-hour exit rules at price px. Returns 'take', 'stop', 'time' or None."""
    r=t['rules']; t['last']=px; t['high']=max(t['high'],px); x=px/t['entry']
    kind='take' if x>=1+r['take'] else 'stop' if x<=1-r['stop'] else 'time' if M.ago_h(t['opened'],now)*60>=r['minutes'] else None
    if kind: M._sell(t,t['left'],px,now,kind); t['status']='closed'; t['closed']=now.isoformat()
    return kind

def scoreboard(s, version=VERSION):
    ts=[t for t in s.get('trades',[]) if t.get('version')==version]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']; rets=[ret(t) for t in closed]
    return {'version':version,'trades':len(ts),'open':len(opened),'closed':len(closed),'wins':sum(1 for x in rets if x>0),
            'losses':sum(1 for x in rets if x<=0),
            'win_rate':round(sum(1 for x in rets if x>0)/len(rets),3) if rets else None,'avg_return':round(sum(rets)/len(rets),4) if rets else None,
            'pnl':round(sum(value(t)-STAKE for t in closed),2),'open_pnl':round(sum(value(t)-STAKE for t in opened),2),
            'best':max(rets) if rets else None,'worst':min(rets) if rets else None}

# --- Discord ------------------------------------------------------------------------------------------------------------------
def trade_link(mint, dex): return R.PUMP_COIN%mint if dex=='pumpswap' else 'https://jup.ag/swap/SOL-%s'%mint
def button(mint, dex, label=None):
    return [{'type':1,'components':[{'type':2,'style':5,'label':label or ('Buy on Pump.fun' if dex=='pumpswap' else 'Buy on Jupiter'),
                                     'url':trade_link(mint,dex)}]}]

def rules_payload(now):
    """The 📌 message to pin at the top of the channel: the filters and the strategy."""
    fields=[{'name':'📌 Filters','value':'\n'.join('%s **%s:** %s'%(e.split(' ')[0],e.split(' ',1)[1],t) for e,t in FILTERS),'inline':False},
            {'name':'🧭 Strategy (paper)','value':'\n'.join([
                '**Buy:** a simulated **$10** the moment a coin passes every filter, %d-%d minutes after it graduates.'%(MIN_AGE,MAX_AGE),
                '**Sell (Half-hour rules):** 💰 take profit at **+%d%%** · 🛑 stop loss at **−%d%%** · ⏰ sell after **%d minutes**, whichever comes first.'%(TAKE*100,STOP*100,MAX_MIN),
                '**Result:** every pick gets a ✅ PROFIT or ❌ LOSS post when it sells, and its BUY post is updated with the result.']),'inline':False},
            {'name':'🔎 How the bot checks them','value':'\n'.join([
                '⛽ Fees: avg network + priority fee + Jito tip of the pool\'s last 100 transactions × all its buys and sells (estimate).',
                '🙈 Mayhem: read from the coin\'s PumpSwap pool on chain.',
                '📈 Real chart, 1-minute candles: %d+ candles, %d%%+ of them moving, %d-%d%% red (no staircase), a dip of %d%%+ that gets at least half bought back, %d+ buyers in 15 min.'%(
                    MIN_CANDLES,MOVING*100,RED_MIN*100,RED_MAX*100,DIP*100,MIN_BUYERS),
                '🛡️ Also: mint & freeze revoked, no RugCheck dangers.']),'inline':False}]
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'📊 %s · filters & strategy'%NAME,'color':15844367,
            'description':'Paper test of the Pump.fun filters from the video. **%s.** Version **%s**.'%(VERSION_TEXT.capitalize(),VERSION),
            'fields':fields,'footer':{'text':'📌 Pinned · testing · paper only · not advice'},'timestamp':now.isoformat()}]}

def buy_embed(r, t, now):
    p=r['p']
    lines=['%s · MC %s · liquidity %s'%(launchpad(p),R.usd(p['mcap']),R.usd(p['liq'])),
           '\n'.join('✅ '+txt for txt,ok in r['checks']),
           'Simulated **$10** buy at %s (+%.1f%% cost). Sells: 💰 +%d%% · 🛑 −%d%% · ⏰ %d min'%(R.price(t['entry']),t['cost']*100,TAKE*100,STOP*100,MAX_MIN),
           '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s) · [GMGN](https://gmgn.ai/sol/token/%s)'%(p['pool'],t['mint'],t['mint']),
           '`%s`'%t['mint']]
    return {'title':'🟢 CHART FILTER · $%s · paper buy'%t['symbol'][:20],'description':C.cut('\n'.join(lines),4000),'color':5763719,
            'footer':{'text':'Testing · paper only · not advice'},'timestamp':now.isoformat()}

EVENT={'take':'💰 Take profit +%d%%'%(TAKE*100),'stop':'🛑 Stop loss −%d%%'%(STOP*100),'time':'⏰ Sold after %d minutes'%MAX_MIN}

def verdict(t):
    r=ret(t); return ('✅ PROFIT' if r>0 else '❌ LOSS'),r

def sell_embed(kind, t, now):
    v,r=verdict(t)
    return {'title':'%s · $%s · %s'%(v,t['symbol'][:20],R._money(value(t)-STAKE)),'color':5763719 if r>0 else 15548997,
            'description':'%s\nBought at %s · sold at %s\n$10 → **$%.2f** (%s)'%(EVENT[kind],R.price(t['entry']),R.price(t['last']),value(t),R._pct(r)),
            'footer':{'text':'Paper trade only · not advice'},'timestamp':now.isoformat()}

def result_line(t):
    if t['status']=='open': return '⏳ Open: %s now (%s)'%(R._money(value(t)-STAKE),R._pct(ret(t)))
    v,r=verdict(t); return '%s: $10 → $%.2f (%s, %s)'%(v,value(t),R._pct(r),R._money(value(t)-STAKE))

def board_payload(s, near, now):
    b=scoreboard(s); ts=[t for t in s.get('trades',[]) if t.get('version')==VERSION]
    lines=['**Picks:** %d (%d open · %d sold)'%(b['trades'],b['open'],b['closed'])]
    if b['closed']: lines.append('**Sold:** ✅ %d profit · ❌ %d loss · **%s win rate** · avg %s · total **%s** · best %s · worst %s'%(
        b['wins'],b['losses'],'%.0f%%'%(100*b['win_rate']),R._pct(b['avg_return']),R._money(b['pnl']),R._pct(b['best']),R._pct(b['worst'])))
    if b['open']: lines.append('**Open:** %s if sold now'%R._money(b['open_pnl']))
    fields=[{'name':'📊 Scoreboard · %s'%VERSION,'value':C.cut('\n'.join(lines)),'inline':False}]
    if ts: fields.append({'name':'📒 Every pick (newest first)','value':C.cut('\n'.join('$%s · %s'%(t['symbol'][:12],result_line(t)) for t in reversed(ts[-15:]))),'inline':False})
    if near: fields.append({'name':'👀 Closest right now','value':C.cut('\n'.join('$%s · missing: %s'%(r['p']['symbol'][:12],'; '.join(x for x,ok in r['checks'] if not ok)) for r in near[:5])),'inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'📊 %s · scoreboard'%NAME,'color':5763719,
            'description':'Did the picks make money? ✅ = sold for a profit, ❌ = sold at a loss. Filters and rules are pinned above.',
            'fields':fields,'timestamp':now.isoformat(),'footer':{'text':'Testing · paper only · high risk · not advice · updates every 2 min'}}]}

def keep(s, key, payload, post=None, edit=None):
    """Post a message once and edit it in place after that (the 📌 rules and the 📊 board)."""
    if not HOOK: return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s.setdefault(key,{})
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
    for k,v in (('trades',[]),('seen',{}),('board',{}),('rules',{})): s.setdefault(k,v)
    return s

def save(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def run(s, now, fetch=R.get, post=None, edit=None, log=print, preview=False, clock=None, rpc=_rpc, helius=None):
    """One pass: sells on open picks, new graduates, filters, new paper buys, board. preview=True posts, buys and saves nothing."""
    clock=clock or (lambda: now)
    post=post or (lambda p: R.post_message(HOOK,p) if HOOK else print('[no webhook]',json.dumps(p)[:300]) or 'x')
    edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    if not preview:
        if s['rules'].get('version')!=VERSION or not s['rules'].get('id'):
            if keep(s,'rules',rules_payload(now),post,edit) in ('posted','edited'): s['rules']['version']=VERSION
        opens=[t for t in s['trades'] if t['status']=='open']
        px=M.price_of(fetch,[t['pool'] for t in opens]) if opens else {}
        for t in opens:
            if not px.get(t['pool']): continue
            ev=step(t,px[t['pool']],now)
            if ev:
                post({**WHO,'allowed_mentions':{'parse':[]},'embeds':[sell_embed(ev,t,now)],'components':button(t['mint'],t.get('dex'),'Sell on Pump.fun' if t.get('dex')=='pumpswap' else 'Sell on Jupiter')})
                if t.get('msg') and t.get('buy_embed'):                       # the BUY post shows its result too
                    e=dict(t['buy_embed']); e['description']=C.cut(e['description']+'\n**Result: %s**'%result_line(t),4000)
                    e['color']=5763719 if ret(t)>0 else 15548997
                    edit(t['msg'],{**WHO,'allowed_mentions':{'parse':[]},'embeds':[e],'components':button(t['mint'],t.get('dex'))})
    dexes=discover(s,now,fetch,log)
    if preview: log('new pools by dex:',dexes)
    rows=[]; looked=0
    for m,v in sorted(due(s,now),key=lambda x:x[1]['born'],reverse=True):
        if m in {t['mint'] for t in s['trades']}: v['done']='traded'; continue
        if looked>=LOOKUPS: break
        looked+=1; r=judge(m,v,now,fetch,log,rpc,helius)
        if not r: continue
        rows.append(r); log('%s %-10s %s'%('BUY ' if r['ok'] else 'fail',r['p']['symbol'][:10],'; '.join(x for x,ok in r['checks'] if not ok)))
        if r.get('final'): v['done']=v.get('done') or 'skipped'
        if not r['ok'] or preview: continue
        if sum(1 for t in s['trades'] if t['status']=='open')>=MAX_OPEN or not r['p']['price']: continue
        v['done']='traded'; t=open_trade(s,r,r['p']['price'],now); e=buy_embed(r,t,now)
        mid=post({**WHO,'allowed_mentions':{'parse':[]},'embeds':[e],'components':button(t['mint'],t['dex'])})
        if not mid: s['trades'].remove(t); v['done']=None; continue
        t['msg']=mid if isinstance(mid,str) else None; t['buy_embed']=e
        after=M.price_of(fetch,[t['pool']]).get(t['pool'])                     # results start when the post is visible
        if after: t['entry']=after; t['fill']=after*(1+t['cost']); t['units']=t['left']=STAKE/t['fill']; t['last']=t['high']=after
        t['opened']=clock().isoformat()
    s['last_run']=now.isoformat()
    if not preview:
        near=sorted([r for r in rows if not r['ok']],key=lambda r:sum(ok for _,ok in r['checks']),reverse=True)
        keep(s,'board',board_payload(s,near,now),post,edit)
    return rows

def summary(s):
    return {'name':NAME,'version':VERSION,'version_text':VERSION_TEXT,'filters':FILTERS,'scoreboard':scoreboard(s),
            'last_run':s.get('last_run'),'paper_only':True}

EVERY_MIN=2

def main():
    mode=os.environ.get('MODE','run'); passes=int(os.environ.get('PASSES','1') or 1); s=load()
    clock=lambda: dt.datetime.now(dt.timezone.utc); start=clock()
    for i in range(passes):
        if i: time.sleep(max(0,(start+dt.timedelta(minutes=EVERY_MIN*i)-clock()).total_seconds()))
        rows=run(s,clock(),preview=mode=='preview',clock=clock)
        if mode!='preview': save(s)
        print(json.dumps({'pass':i+1,'judged':len(rows),'passed':[r['p']['symbol'] for r in rows if r['ok']],'scoreboard':scoreboard(s)}),flush=True)

if __name__=='__main__': main()
