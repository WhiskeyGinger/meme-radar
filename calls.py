"""📣 Call check: follow-or-fade evidence on the 📌 pinned wallets (smart_feed.PINNED: Cupsey, kryptokingg, Trey…) (added 2026-12-08).

Two things, posted to the private 📣 call-check channel (DISCORD_CALL_CHECK_WEBHOOK; without it nothing here runs):
  * every SELL by a pinned wallet: how long after its first buy it sold, SOL in / SOL out, profit or loss, a ⚡ quick-flip flag
    when it sold within QUICK_MINUTES, and, when we saw it call the coin on Pump.fun, how long after the call it sold.
  * every new Pump.fun callout by a pinned wallet (checked every CALL_EVERY seconds): which coin, and whether the wallet had
    already bought it before calling (when and how much). A buy before the call followed by a quick sell is the pattern of a
    caller farming followers.
Positions are built only from trades the 🧠 Smart Trades feed sees (smart_feed.tick passes them in), so a sell of coins bought
before tracking started says so instead of guessing a profit. Pump.fun has no official callout API: CALLOUT_URLS are the
site's own (unofficial) endpoints, read defensively; if they stop answering the trade side keeps working and the run log says
'callouts: no data'. The first look at a wallet's callouts only records them (old calls are never posted).
Read-only: nothing here can trade. Research only, not advice.
"""
import datetime as dt, json, os, re, urllib.request

HOOK=os.environ.get('DISCORD_CALL_CHECK_WEBHOOK','').strip()
QUICK_MINUTES=int(os.environ.get('CALL_QUICK_MINUTES','60') or 60)
CALL_EVERY=int(os.environ.get('CALL_EVERY_SECONDS','600') or 600)
KEEP_DAYS=7
CALLOUT_URLS=[u for u in (os.environ.get('CALLOUT_URLS') or
    'https://advanced-api-v2.pump.fun/callout/list/{w}?limit=20&sortBy=createdAt&sortOrder=desc,'
    'https://frontend-api-v3.pump.fun/callouts/user/{w}?limit=20').split(',') if u.strip()]
WHO={'username':'Odds & Ends · Call Check','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/main/brand/smart-money.png'}
GREEN=0x3DDC84; RED=0xFF5A5A; GOLD=0xF5C542
DEX='https://dexscreener.com/solana/%s'; SOLSCAN_TX='https://solscan.io/tx/%s'
MINT=re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')
MINT_KEYS=('mint','coinMint','coin_mint','tokenAddress','token_address','tokenMint','token_mint')
TIME_KEYS=('createdAt','created_at','timestamp','calledAt','called_at','time')

def _iso(v):
    """An ISO time from an ISO string or a unix time in seconds or milliseconds; None if unreadable."""
    try:
        if isinstance(v,(int,float)) or (isinstance(v,str) and v.isdigit()):
            v=float(v); v=v/1000 if v>1e11 else v
            return dt.datetime.fromtimestamp(v,dt.timezone.utc).isoformat()
        return dt.datetime.fromisoformat(str(v).replace('Z','+00:00')).astimezone(dt.timezone.utc).isoformat()
    except (ValueError,TypeError,OverflowError,OSError): return None

def _mins(a, b): return (dt.datetime.fromisoformat(b)-dt.datetime.fromisoformat(a)).total_seconds()/60

def _span(m):
    m=max(0,round(m))
    return '%d min'%m if m<120 else '%.1f h'%(m/60) if m<48*60 else '%.1f days'%(m/1440)

def state(s): return s.setdefault('calls',{'pos':{},'called':{},'at':{}})

# ── trades ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def on_swap(s, w, name, side, mint, sol, at, sym, sig, send):
    """Record one pinned-wallet swap; on a SELL post the call-check card. Returns True when a card was sent."""
    c=state(s); p=c['pos'].setdefault(w,{}).setdefault(mint,{'first':None,'in':0.0,'out':0.0,'last':at})
    p['last']=at
    if side=='BUY':
        if not p['first']: p['first']=at
        p['in']+=sol; return False
    p['out']+=sol
    call=(c['called'].get(w) or {}).get(mint)
    return bool(send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[sell_embed(name,mint,sym,sol,at,p,call)],
                      'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint},
                                                            {'type':2,'style':5,'label':'Transaction','url':SOLSCAN_TX%sig}]}]}))

def sell_embed(name, mint, sym, sol, at, p, call=None):
    sym=(sym or mint[:4]+'…')[:20]; lines=['**%s** sold **%.2f SOL** of $%s.'%(name,sol,sym)]; quick=False
    if p['first']:
        held=_mins(p['first'],at); quick=held<QUICK_MINUTES
        lines.append('🕒 First buy %s before this sell%s'%(_span(held),' · ⚡ **quick flip**' if quick else ''))
        pnl=(p['out']-p['in'])/p['in']*100 if p['in'] else 0
        lines.append('💰 In %.2f SOL · out so far %.2f SOL · **%+.0f%%**'%(p['in'],p['out'],pnl))
    else: lines.append('💰 Bought before tracking started, so the profit is unknown.')
    if call and call.get('at'):
        lines.append('📣 Sold **%s after calling it** on Pump.fun'%_span(_mins(call['at'],at)))
        if call.get('bought_before'): lines.append('⚠️ It bought **before** the call, then sold after it: the follower-farming pattern.')
    return {'title':'🔴 %s sold $%s'%(name,sym),'color':RED if quick or (call or {}).get('bought_before') else GOLD,'url':DEX%mint,
            'description':'\n'.join(lines),'footer':{'text':'Call Check · research only, not advice'},'timestamp':at}

def pump_get(url, opener=urllib.request.urlopen):
    """GET a Pump.fun endpoint the way the site itself asks for it (its API checks the Origin)."""
    req=urllib.request.Request(url,headers={'Accept':'application/json','Origin':'https://pump.fun','Referer':'https://pump.fun/',
                                            'User-Agent':'Mozilla/5.0 (compatible; OddsAndEnds-CallCheck/1.0)'})
    with opener(req,timeout=20) as r: return json.loads(r.read().decode())

# ── callouts ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def find_calls(data):
    """[(mint, iso)] from any callout JSON: every object holding a coin address and a time, however it is nested."""
    out=[]; seen=set()
    def walk(o):
        if isinstance(o,dict):
            m=next((o[k] for k in MINT_KEYS if isinstance(o.get(k),str) and MINT.match(o[k])),None)
            if m is None and isinstance(o.get('coin'),dict):
                m=next((o['coin'][k] for k in MINT_KEYS if isinstance(o['coin'].get(k),str) and MINT.match(o['coin'][k])),None)
            t=next((_iso(o[k]) for k in TIME_KEYS if o.get(k) not in (None,'')),None)
            if m and t and m not in seen: seen.add(m); out.append((m,t)); return
            for v in o.values(): walk(v)
        elif isinstance(o,list):
            for v in o: walk(v)
    walk(data); return out

def callouts(w, fetch, log=print):
    """The wallet's callouts from the first CALLOUT_URLS endpoint that has any; [] when one answered with none; None when none answered."""
    answered=False
    for u in CALLOUT_URLS:
        try: d=fetch(u.strip().format(w=w))
        except Exception as e: log('callouts: %s %s'%(u.split('/')[2],type(e).__name__)); continue
        got=find_calls(d)
        if got: return got
        answered=answered or isinstance(d,(list,dict)) and bool(d)
    return [] if answered else None

def call_embed(name, mint, sym, at, p):
    sym=(sym or mint[:4]+'…')[:20]
    if p and p.get('first') and p['first']<=at:
        before='⚠️ **Yes**: first bought %s before the call (%.2f SOL so far).'%(_span(_mins(p['first'],at)),p['in'])
    elif p and p.get('first'): before='No: it bought %s after the call.'%_span(_mins(at,p['first']))
    else: before='Not that we saw (tracking covers trades since the wallet was pinned).'
    return {'title':'📣 %s called $%s'%(name,sym),'color':GOLD,'url':DEX%mint,
            'description':'**%s** called **$%s** on Pump.fun.\n**Bought before the call?** %s\nIts sells of this coin will show how long after the call it got out.'%(name,sym,before),
            'fields':[{'name':'Coin','value':'`%s`'%mint,'inline':False}],
            'footer':{'text':'Call Check · research only, not advice'},'timestamp':at}

def check_calls(s, now, pinned, fetch, send, symbol_of=lambda m: None, log=print):
    """Look at each pinned wallet's callouts every CALL_EVERY seconds; post new ones. Returns cards sent."""
    c=state(s); sent=0
    if c['at'].get('_') and (now-dt.datetime.fromisoformat(c['at']['_'])).total_seconds()<CALL_EVERY: return 0
    c['at']['_']=now.isoformat()
    for w,name in pinned.items():
        got=callouts(w,fetch,log)
        if got is None: log('callouts: no data for %s'%name); continue
        mine=c['called'].get(w); first=mine is None; mine=c['called'].setdefault(w,{})
        for mint,at in sorted(got,key=lambda x:x[1]):
            if mint in mine: continue
            p=(c['pos'].get(w) or {}).get(mint)
            mine[mint]={'at':at,'bought_before':bool(p and p.get('first') and p['first']<=at)}
            if first: continue                                            # first look: record, never post old calls
            try: sym=symbol_of(mint)
            except Exception: sym=None
            if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[call_embed(name,mint,sym,at,p)],
                     'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint}]}]}): sent+=1
    prune(c,now); return sent

def prune(c, now):
    cut=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    for w in list(c['pos']):
        c['pos'][w]={m:p for m,p in c['pos'][w].items() if (p.get('last') or '')>=cut}
    for w in list(c['called']):
        c['called'][w]={m:v for m,v in c['called'][w].items() if (v.get('at') or '')>=cut}
