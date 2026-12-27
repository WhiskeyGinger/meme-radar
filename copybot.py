"""🪞 Copy bot (dry run): the free "smart copy-trader" (added 2026-12-09, owner's ask: "create the free bot").

When a wallet we follow buys a coin (🧠 Smart Money list, 📌 hand-picked like Cupsey / kryptokingg / Trey / Shoen, and 🎓 callers
that graduated in call check), the ⚡ live feed (live.py → smart_feed.tick) hands the swap to on_swap() within a second or two.
The bot then runs its checks and, if they all pass, "buys" $STAKE with a real Jupiter quote (botsim.quote: read-only, no wallet):

  Limits        🛑 paused with /copybot stop · leader bought < MIN_LEADER_SOL · we heard about it > MAX_LAG_S late · already
                holding it · bought this coin in the last COOLDOWN_H · MAX_OPEN positions open · DAILY_LOSS lost in 24 h
  Safety        🛡️ a Rug Intel flagged wallet in the top holders (RugCheck) · 🧛 copycat / ⚔️ crowded name (Shoen's vamp check,
                DexScreener) · buy price impact > MAX_IMPACT · can't be sold back, or selling straight back loses > MAX_ROUNDTRIP

The three lookups (buy quote, RugCheck holders, DexScreener name search) run side by side so a check costs ~1 s, not ~3 s.
Every position is re-quoted every CHECK_EVERY seconds and sold at +TAKE_PROFIT / −STOP_LOSS / MAX_HOURS, or straight away
when the wallet we copied sells (👋 leader sold). Cards and a scoreboard go to the private #bot-dry-run channel.

DRY RUN ONLY: quotes are price questions. There is no wallet, no key, no signing and no transaction here, and a test fails if
any is added. Turning on real buys is a separate change that needs the owner's OK. Research only, not advice.
"""
import datetime as dt, os, time
from concurrent.futures import ThreadPoolExecutor
import botsim as B, shoen as SH

ON=os.environ.get('COPYBOT','on').lower()!='off'                    # GitHub variable COPYBOT=off turns it off for the next run
HOLD=os.environ.get('COPY_BUYS','on').strip().lower()=='off'         # ⏸️ owner 2026-12-26: no new copy buys and no skip cards; open ones still sell. Stronger than /copybot start
STAKE=float(os.environ.get('COPY_STAKE','10') or 10)               # $ per copy trade (USDC quote)
MIN_LEADER_SOL=float(os.environ.get('COPY_MIN_SOL','0.5') or 0.5)  # leader buys smaller than this are noise / test buys
MAX_LAG_S=120                                                      # a leader buy we only heard about 2+ minutes later is stale
MAX_OPEN=5
DAILY_LOSS=float(os.environ.get('COPY_DAILY_LOSS','30') or 30)     # $ lost on closed copy trades in 24 h that stops new buys
COOLDOWN_H=24
MAX_IMPACT=0.05
MAX_ROUNDTRIP=0.15
TAKE_PROFIT=0.50; STOP_LOSS=0.30; MAX_HOURS=24
CHECK_EVERY=30
FEE=B.NETWORK_FEE
UNIT=B.USDC_UNIT
WHO={'username':'Odds & Ends · Copy Bot (dry run)'}
GREEN=0x3DDC84; RED=0xFF5A5A; AMBER=0xF2C230; GREY=0x99AAB5
DEX='https://dexscreener.com/solana/%s'; SOLSCAN='https://solscan.io/account/%s'
PAUSED=False                                                       # set from /copybot (rugbot worker → followed.json), see smart_feed

REASONS={'on_hold':'⏸️ on hold','paused':'🛑 Paused with /copybot stop','small':'leader buy too small','stale':'heard about it too late','holding':'already holding it',
         'cooldown':'bought it in the last %dh'%COOLDOWN_H,'max_open':'%d positions already open'%MAX_OPEN,'daily_loss':'daily loss limit hit',
         'flagged':'🛡️ Rug Intel flagged wallet in the top holders','copycat':'🧛 copycat of an older coin with the same name',
         'crowded':'⚔️ crowded name (several coins fighting over it)','no_quote':'no price quote','impact':'price impact too high',
         'unsellable':'can\'t be sold back','roundtrip':'selling straight back loses too much'}
POSTED_SKIPS={'paused','flagged','copycat','crowded','no_quote','impact','unsellable','roundtrip','max_open','daily_loss'}   # the rest: counted, not posted

def state(s):
    c=s.setdefault('copy',{}); c.setdefault('pos',{}); c.setdefault('done',[]); c.setdefault('skips',{}); c.setdefault('last',{})
    return c

def _iso(x): return x.isoformat() if hasattr(x,'isoformat') else x
def _t(x): return dt.datetime.fromisoformat(x) if isinstance(x,str) else x
def _short(a): return a[:4]+'…'+a[-4:] if a and len(a)>10 else (a or '?')
def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)
def _pct(x): return '—' if x is None else '%+.1f%%'%(100*x)

def lost_24h(c, now):
    return -sum(min(0.0,d['pnl']) for d in c['done'] if d.get('pnl') is not None and (now-_t(d['closed'])).total_seconds()<86400)

def limit_reason(c, w, mint, sol, lag, now, leaders):
    """The first limit that stops this copy, or None. Cheap checks only: no network."""
    if w not in leaders: return 'not_leader'
    if HOLD: return 'on_hold'
    if PAUSED: return 'paused'
    if sol<MIN_LEADER_SOL: return 'small'
    if lag is not None and lag>MAX_LAG_S: return 'stale'
    if mint in c['pos']: return 'holding'
    last=c['last'].get(mint)
    if last and (now-_t(last)).total_seconds()<COOLDOWN_H*3600: return 'cooldown'
    if len(c['pos'])>=MAX_OPEN: return 'max_open'
    if lost_24h(c,now)>=DAILY_LOSS: return 'daily_loss'
    return None

def vamp_of(payload, mint, symbol):
    """'original' / 'copycat' / 'crowded' from a DexScreener search payload (our own pairs give our market cap and launch time)."""
    mc=0.0; born=None
    for pr in (payload or {}).get('pairs') or []:
        if pr.get('chainId')=='solana' and (pr.get('baseToken') or {}).get('address')==mint:
            mc=max(mc,SH.num(pr.get('marketCap')) or SH.num(pr.get('fdv')))
            if pr.get('pairCreatedAt') and (born is None or pr['pairCreatedAt']<born): born=int(pr['pairCreatedAt'])
    return SH.label(SH.twins(payload,mint,symbol,None),mc,born)

def checks(mint, symbol, quote=None, holders=None, search=None):
    """Run the safety checks side by side. Returns (skip reason or None, facts). holders(mint) -> flagged [[addr, pct]];
    search(url) -> DexScreener payload. Never raises: a failed holder or name lookup doesn't block (logged in facts)."""
    q=quote or B.quote; f={}
    with ThreadPoolExecutor(3) as ex:
        buy=ex.submit(q,B.USDC,mint,STAKE*UNIT)
        fl=ex.submit(holders,mint) if holders else None
        sr=ex.submit(search,SH.search_url(symbol)) if search and symbol else None
        try: f['tokens'],f['buy_impact']=buy.result()
        except Exception as e: f['error']=B._err(e)
        if fl:
            try: f['flagged']=fl.result() or []
            except Exception as e: f['holders_error']=type(e).__name__
        if sr:
            try: f['vamp']=vamp_of(sr.result(),mint,symbol)
            except Exception as e: f['vamp_error']=type(e).__name__
    if 'error' in f: return 'no_quote',f
    if f.get('flagged'): return 'flagged',f
    if f.get('vamp') in ('copycat','crowded'): return f['vamp'],f
    if f['buy_impact']>MAX_IMPACT: return 'impact',f
    try: back,_=q(mint,B.USDC,f['tokens'])
    except Exception as e: f['back_error']=B._err(e); return 'unsellable',f
    f['instant_back']=round(back/UNIT,4); f['roundtrip_cost']=round(1-(back/UNIT-2*FEE)/STAKE,4)
    if f['roundtrip_cost']>MAX_ROUNDTRIP: return 'roundtrip',f
    return None,f

def on_swap(s, w, name, side, mint, sol, at, symbol, lag, now, leaders, post=None, quote=None, holders=None, search=None, clock=None, log=print):
    """A followed wallet's swap. BUY: maybe open a copy position; SELL: close ours if that wallet led it. Returns what it did."""
    if not ON: return 'off'
    c=state(s)
    if side=='SELL':
        p=c['pos'].get(mint)
        if p and p['leader']==w: return close(s,mint,'leader_sold',now,post,quote,log)
        return 'ignored'
    why=limit_reason(c,w,mint,sol,lag,now,leaders)
    if why=='not_leader': return 'ignored'
    rec={'mint':mint,'symbol':(symbol or _short(mint))[:20],'leader':w,'leader_name':name,'leader_sol':round(sol,3),'leader_at':at,'lag_s':None if lag is None else round(lag,1)}
    if not why:
        t0=(clock or time.monotonic)()
        why,facts=checks(mint,symbol,quote,holders,search); rec.update(facts)
        rec['check_s']=round((clock or time.monotonic)()-t0,2)
    c['skips'][why or 'bought']=c['skips'].get(why or 'bought',0)+1
    if why:
        if why in POSTED_SKIPS and post: post({**WHO,'allowed_mentions':{'parse':[]},'embeds':[skip_embed(rec,why,now)]})
        log('copy bot: skip %s (%s) after %s %s'%(rec['symbol'],why,name,_short(w)))
        return why
    rec.update(opened=now.isoformat(),stake=STAKE,checked=now.isoformat(),value=None,peak=None)
    c['pos'][mint]=rec; c['last'][mint]=now.isoformat()
    if post: post({**WHO,'allowed_mentions':{'parse':[]},'embeds':[buy_embed(rec)],'components':buttons(mint)})
    log('copy bot: would BUY %s after %s %s'%(rec['symbol'],name,_short(w)))
    return 'bought'

def value(p, quote=None):
    """$ the position's tokens sell for right now (raises when no route)."""
    out,_=(quote or B.quote)(p['mint'],B.USDC,p['tokens']); return out/UNIT

def exit_rule(p, v, now):
    r=v/p['stake']-1
    if r>=TAKE_PROFIT: return 'take_profit'
    if r<=-STOP_LOSS: return 'stop_loss'
    if (now-_t(p['opened'])).total_seconds()>=MAX_HOURS*3600: return 'time_limit'
    return None

def check(s, now, post=None, quote=None, log=print):
    """Re-quote open positions (every CHECK_EVERY s) and sell any that hit a rule. Returns the mints closed."""
    if not ON: return []
    c=state(s); out=[]
    for mint,p in list(c['pos'].items()):
        if (now-_t(p['checked'])).total_seconds()<CHECK_EVERY: continue
        p['checked']=now.isoformat()
        try: v=value(p,quote)
        except Exception as e:
            p['misses']=p.get('misses',0)+1
            if p['misses']>=10: close(s,mint,'unsellable',now,post,quote,log); out.append(mint)   # ~5 min with no buyer at any price
            continue
        p['misses']=0; p['value']=round(v,4); p['peak']=max(p.get('peak') or v,v)
        why=exit_rule(p,v,now)
        if why: close(s,mint,why,now,post,quote,log,v=v); out.append(mint)
    return out

def close(s, mint, why, now, post=None, quote=None, log=print, v=None):
    c=state(s); p=c['pos'].pop(mint,None)
    if not p: return 'none'
    if v is None and why!='unsellable':
        try: v=value(p,quote)
        except Exception as e: why='unsellable'; p['sell_error']=B._err(e)
    p.update(closed=now.isoformat(),reason=why,usd_out=None if v is None else round(v,4))
    p['pnl']=round((v or 0)-p['stake']-2*FEE,2)
    c['done'].append(p); c['done']=c['done'][-500:]
    if post: post({**WHO,'allowed_mentions':{'parse':[]},'embeds':[sell_embed(p)],'components':buttons(mint)})
    log('copy bot: would SELL %s (%s) %s'%(p['symbol'],why,_money(p['pnl'])))
    return why

# --- reporting -------------------------------------------------------------------------------------------------------------
def report(s):
    c=state(s); d=c['done']; pnl=sum(x['pnl'] for x in d)
    lags=[x['lag_s'] for x in d+list(c['pos'].values()) if x.get('lag_s') is not None]
    by={}
    for x in d: b=by.setdefault(x['leader_name'],{'trades':0,'wins':0,'pnl':0.0}); b['trades']+=1; b['wins']+=x['pnl']>0; b['pnl']=round(b['pnl']+x['pnl'],2)
    return {'open':len(c['pos']),'finished':len(d),'wins':sum(1 for x in d if x['pnl']>0),'pnl':round(pnl,2),
            'avg_return':round(pnl/len(d)/STAKE,4) if d else None,'unsellable':sum(1 for x in d if x['reason']=='unsellable'),
            'exits':{k:sum(1 for x in d if x['reason']==k) for k in ('take_profit','stop_loss','time_limit','leader_sold','unsellable')},
            'avg_lag_s':round(sum(lags)/len(lags),1) if lags else None,'skips':dict(c['skips']),'by_leader':by,
            'paused':PAUSED or HOLD,'stake':STAKE,'rules':{'take_profit':TAKE_PROFIT,'stop_loss':STOP_LOSS,'max_hours':MAX_HOURS,'max_open':MAX_OPEN,
            'daily_loss':DAILY_LOSS,'min_leader_sol':MIN_LEADER_SOL},'dry_run_only':True}

def buttons(mint):
    return [{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint},
                                    {'type':2,'style':5,'label':'Buy on Pump.fun','url':'https://pump.fun/coin/%s'%mint}]}]

def _lead(r): return '**%s** [`%s`](%s) bought **%.2f SOL**'%(r['leader_name'],_short(r['leader']),SOLSCAN%r['leader'],r['leader_sol'])

def buy_embed(r):
    lines=[_lead(r),'$%.2f → **%s** tokens (price impact %s)'%(r['stake'],f"{r['tokens']:,}",_pct(r.get('buy_impact'))),
           'Selling straight back: **$%.2f** (%.1f%% round-trip cost)'%(r['instant_back'],100*r['roundtrip_cost'])]
    ok=['🛡️ no flagged holders' if 'flagged' in r else '🛡️ holders not checked','✅ original name' if r.get('vamp')=='original' else '❔ name not checked']
    lines.append(' · '.join(ok))
    if r.get('lag_s') is not None: lines.append('⚡ Copied %.0fs after their trade'%(r['lag_s']+(r.get('check_s') or 0)))
    lines.append('Sells at %+d%% / −%d%% / %dh, or when %s sells.'%(100*TAKE_PROFIT,100*STOP_LOSS,MAX_HOURS,r['leader_name']))
    return {'title':'🪞 Would COPY BUY $%s'%r['symbol'],'color':GREEN,'url':DEX%r['mint'],'description':'\n'.join(lines),
            'footer':{'text':'Copy bot · dry run · real quotes · nothing was bought'},'timestamp':r['opened']}

def skip_embed(r, why, now):
    d=[_lead(r),'**Not copied:** %s'%REASONS.get(why,why)]
    for a,pct in (r.get('flagged') or [])[:3]: d.append('🚩 [`%s`](%s) holds %.1f%%'%(_short(a),SOLSCAN%a,pct or 0))
    if why=='impact': d.append('Price impact %s (limit %d%%)'%(_pct(r.get('buy_impact')),100*MAX_IMPACT))
    if why=='roundtrip': d.append('Round trip would cost %.1f%% (limit %d%%)'%(100*r['roundtrip_cost'],100*MAX_ROUNDTRIP))
    return {'title':'🪞 Skipped $%s'%r['symbol'],'color':AMBER if why!='paused' else GREY,'url':DEX%r['mint'],'description':'\n'.join(d),
            'footer':{'text':'Copy bot · dry run · nothing was bought'},'timestamp':now.isoformat()}

EXIT={'take_profit':'🎯 take profit','stop_loss':'🛑 stop loss','time_limit':'⏰ %dh limit'%MAX_HOURS,'leader_sold':'👋 leader sold','unsellable':'☠️ no buyer at any price'}

def sell_embed(p):
    win=p['pnl']>0
    out='no buyer at any price: likely worth $0' if p['usd_out'] is None else 'tokens sell for **$%.2f**'%p['usd_out']
    return {'title':'🪞 Would SELL $%s · %s'%(p['symbol'],EXIT.get(p['reason'],p['reason'])),'color':GREEN if win else RED,'url':DEX%p['mint'],
            'description':'%s → %s **%s** after fees\nCopied from **%s**'%(out,'✅' if win else '❌',_money(p['pnl']),p['leader_name']),
            'footer':{'text':'Copy bot · dry run · nothing was sold'},'timestamp':p['closed']}

def board_embed(s, now):
    r=report(s); c=state(s)
    rows=['**Status:** %s'%('⏸️ ON HOLD: no new copies, open ones still sell' if HOLD else '🛑 PAUSED (/copybot start to resume)' if PAUSED else '🟢 watching %s'%('your followed wallets')),
          '**Finished:** %d (%d wins) · **total %s** · avg %s per trade'%(r['finished'],r['wins'],_money(r['pnl']),_pct(r['avg_return'])),
          '**Open:** %d of %d'%(r['open'],MAX_OPEN)+''.join('\n• $%s via %s · %s'%(p['symbol'],p['leader_name'],'—' if p.get('value') is None else _pct(p['value']/p['stake']-1)) for p in c['pos'].values()),
          '**Exits:** '+' · '.join('%s %d'%(EXIT[k].split(' ')[0],v) for k,v in r['exits'].items() if v) if r['finished'] else '**Exits:** none yet']
    if r['by_leader']: rows.append('**By wallet:** '+' · '.join('%s %s (%d)'%(n,_money(b['pnl']),b['trades']) for n,b in sorted(r['by_leader'].items(),key=lambda kv:-kv[1]['pnl'])[:6]))
    sk={k:v for k,v in r['skips'].items() if k!='bought'}
    if sk: rows.append('**Skipped:** '+' · '.join('%s %d'%(k,v) for k,v in sorted(sk.items(),key=lambda kv:-kv[1])[:6]))
    if r['avg_lag_s'] is not None: rows.append('**Speed:** heard about leader trades avg %.0fs after they confirmed'%r['avg_lag_s'])
    if r['finished']<30: rows.append('_Small sample: wait for 30+ finished trades before trusting this._')
    return {'title':'📊 Copy bot scoreboard (dry run)','color':0x5865F2,
            'description':'Copies buys by your followed wallets with $%.0f quotes, after the safety checks. No wallet: nothing is ever bought.'%STAKE,
            'fields':[{'name':'Results','value':'\n'.join(rows)[:1024],'inline':False}],'footer':{'text':'Copy bot · updates itself · not advice'},'timestamp':now.isoformat()}
