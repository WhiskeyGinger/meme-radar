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
  * 🏆 a caller scoreboard (one message, edited in place every BOARD_EVERY seconds): per pinned wallet over the last
    KEEP_DAYS days, how its calls did 1 hour and 24 hours after we saw them, how often it bought before calling, how many
    quick flips, and how fast it sold after calling. Call prices are taken when we first see the call (within CALL_EVERY).
  * 🤖 auto-pinned callers: once a day the top AUTO_TOP callers on Pump.fun's caller leaderboard (LEADERBOARD_URLS, unofficial,
    read defensively) are followed by username, on top of the owner's hand-picked PINNED wallets; callers who drop off the
    leaderboard stop being followed. If the leaderboard can't be read, the last list is kept (log: 'leaderboard: no data').
  * 🎓 graduation: a caller followed for GRAD_DAYS+ with GRAD_CALLS+ scored calls whose calls are up on average 24 h later,
    with GRAD_UP_RATE+ of them up, positive realized profit and at most GRAD_FARM_RATE bought-before-then-sold, graduates:
    an 🤖 auto caller starts posting in 🧠 smart-trades (and stays followed even off the leaderboard), and every caller who
    meets the bar gets one 🎓 "ready for Smart Money" card. Adding a caller to the public 🧠 Smart Money list needs the owner's
    OK. A graduate that falls below the bar again drops back (⬇️ card).
  * 📊 call follow-ups (added 2026-12-08, owner's ask "see if they make good calls"): every new call's own card is edited
    in place at 1 h, 6 h and 24 h with how the coin has done since we saw the call and its best point so far (price checked
    every PEAK_EVERY seconds for the first 24 h). At 24 h one verdict card posts: ✅ good call (up GOOD_PCT%+), ❌ bad call
    (down BAD_PCT%+) or ➖ flat. If the coin can't be priced by 27 h it is logged as ❔ (it may have stopped trading).
  * 📒 call record: every judged call is kept for good in c['log'] (last LOG_MAX), shown per caller on the scoreboard
    (all-time ✅/❌ and hit rate) and published as calls.csv on the radar-data branch (calls_csv).
  * 🖼️ picture cards (2026-12-11, owner's ask): each new call and each 24h verdict posts on the Odds & Ends card (cardkit),
    the coin's ticker as the headline and its full name under it; titles read '$TICKER (Coin Name)'. The call card stays on
    the message when its 📊 lines are edited. No card (no Chrome, DISCORD_PICK_IMAGES off) = the same message as text.
Read-only: nothing here can trade. Research only, not advice.
"""
import datetime as dt, json, os, re, time, urllib.request
import speed as SPD

HOOK=os.environ.get('DISCORD_CALL_CHECK_WEBHOOK','').strip()
QUICK_MINUTES=int(os.environ.get('CALL_QUICK_MINUTES','60') or 60)
CALL_EVERY=int(os.environ.get('CALL_EVERY_SECONDS','600') or 600)
KEEP_DAYS=30
POS_DAYS=7
BOARD_EVERY=int(os.environ.get('CALL_BOARD_EVERY_SECONDS','3600') or 3600)
CALLOUT_URLS=[u for u in (os.environ.get('CALLOUT_URLS') or
    'https://advanced-api-v2.pump.fun/callout/list/{w}?limit=20&sortBy=createdAt&sortOrder=desc,'
    'https://frontend-api-v3.pump.fun/callouts/user/{w}?limit=20').split(',') if u.strip()]
AUTO_TOP=int(os.environ.get('CALL_AUTO_TOP','10') or 10)
AUTO_EVERY=int(os.environ.get('CALL_AUTO_EVERY_SECONDS','86400') or 86400)
LEADERBOARD_URLS=[u for u in (os.environ.get('LEADERBOARD_URLS') or
    'https://advanced-api-v2.pump.fun/callout/leaderboard?limit=50,'
    'https://advanced-api-v2.pump.fun/callouts/leaderboard').split(',') if u.strip()]
ADDR_KEYS=('address','wallet','walletAddress','wallet_address','userAddress','user_address','owner','publicKey','userId','user_id')
NAME_KEYS=('username','userName','name','handle','displayName')
GRAD_DAYS=int(os.environ.get('CALL_GRAD_DAYS','14') or 14)
GRAD_CALLS=int(os.environ.get('CALL_GRAD_CALLS','10') or 10)
GRAD_UP_RATE=float(os.environ.get('CALL_GRAD_UP_RATE','0.55') or 0.55)
GRAD_FARM_RATE=float(os.environ.get('CALL_GRAD_FARM_RATE','0.1') or 0.1)
PEAK_EVERY=int(os.environ.get('CALL_PEAK_EVERY_SECONDS','1800') or 1800)
CHECKS=(('px1h',60,'1h'),('px6h',360,'6h'),('px24h',1440,'24h'))
GOOD_PCT=float(os.environ.get('CALL_GOOD_PCT','20') or 20)
BAD_PCT=float(os.environ.get('CALL_BAD_PCT','20') or 20)
LOG_MAX=5000
RECORD_URL='https://github.com/WhiskeyGinger/meme-radar/blob/radar-data/calls.csv'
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

def state(s):
    c=s.setdefault('calls',{'pos':{},'called':{},'at':{}})
    c.setdefault('sells',{}); c.setdefault('board',{}); c.setdefault('since',{}); c.setdefault('grad',{}); c.setdefault('ready',{}); c.setdefault('log',[]); return c

# ── trades ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def on_swap(s, w, name, side, mint, sol, at, sym, sig, send, tokens=None):
    """Record one pinned-wallet swap; on a SELL post the call-check card. Returns True when a card was sent.
    Profit uses the average cost of the coins bought while tracked: realized = SOL received - tokens sold x average cost."""
    c=state(s); p=c['pos'].setdefault(w,{}).setdefault(mint,{'first':None,'in':0.0,'out':0.0,'last':at})
    p.setdefault('tin',0.0); p.setdefault('tout',0.0); p.setdefault('profit',0.0); p['last']=at
    if side=='BUY':
        if not p['first']: p['first']=at
        p['in']+=sol; p['tin']+=tokens or 0; return False
    p['out']+=sol
    profit=None
    if p['first'] and p['in']:
        if tokens and p['tin']:
            sold=min(tokens,max(p['tin']-p['tout'],0)); cost=p['in']/p['tin']*sold
            profit=sol-cost if sold>=tokens*0.999 else None                # sold more than we saw it buy: can't price the rest
            p['tout']+=tokens
        elif not tokens: profit=p['out']-p['in'] if p['out']>=p['in'] else None
    if profit is not None: p['profit']+=profit
    call=(c['called'].get(w) or {}).get(mint)
    held=_mins(p['first'],at) if p['first'] else None
    c['sells'].setdefault(w,[]).append({'at':at,'mint':mint,'held':held,'quick':held is not None and held<QUICK_MINUTES,'profit':profit,
        'after_call':_mins(call['at'],at) if call and call.get('at') else None,'farm':bool(call and call.get('bought_before'))})
    lag=SPD.lag_since(at,time.time())                                       # ⏱️ seconds since the sell confirmed
    ok=bool(send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[sell_embed(name,mint,sym,sol,at,p,call,profit,lag)],
                      'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint},
                                                            {'type':2,'style':5,'label':'Transaction','url':SOLSCAN_TX%sig}]}]}))
    if ok: SPD.record(s,'call',lag,dt.datetime.now(dt.timezone.utc),who=name,side='SELL',sym=sym or mint[:4]+'…')
    return ok

def sell_embed(name, mint, sym, sol, at, p, call=None, profit=None, lag=None):
    sym=(sym or mint[:4]+'…')[:20]; lines=['**%s** sold **%.2f SOL** of $%s.'%(name,sol,sym)]; quick=False
    if p['first']:
        held=_mins(p['first'],at); quick=held<QUICK_MINUTES
        lines.append('🕒 First buy %s before this sell%s'%(_span(held),' · ⚡ **quick flip**' if quick else ''))
        pnl=(p['out']-p['in'])/p['in']*100 if p['in'] else 0
        if profit is not None:
            lines.append('💰 **%+.2f SOL profit on this sell** · this coin so far: %+.2f SOL (bought %.2f, sold %.2f)'%(profit,p['profit'],p['in'],p['out']))
        else: lines.append('💰 In %.2f SOL · out so far %.2f SOL · **%+.0f%%**'%(p['in'],p['out'],pnl))
    else: lines.append('💰 Bought before tracking started, so the profit is unknown.')
    if call and call.get('at'):
        lines.append('📣 Sold **%s after calling it** on Pump.fun'%_span(_mins(call['at'],at)))
        if call.get('bought_before'): lines.append('⚠️ It bought **before** the call, then sold after it: the follower-farming pattern.')
    return {'title':'🔴 %s sold $%s'%(name,sym),'color':RED if quick or (call or {}).get('bought_before') else GOLD,'url':DEX%mint,
            'description':'\n'.join(lines),'footer':{'text':SPD.with_stamp('Call Check · research only, not advice',lag)},'timestamp':at}

def find_callers(data):
    """[(address, username)] in leaderboard order from any JSON: every object with a wallet address and a name."""
    out=[]; seen=set()
    def walk(o):
        if isinstance(o,dict):
            for src in (o,o.get('user') if isinstance(o.get('user'),dict) else None):
                if not src: continue
                a=next((src[k] for k in ADDR_KEYS if isinstance(src.get(k),str) and MINT.match(src[k])),None)
                n=next((src[k] for k in NAME_KEYS if isinstance(src.get(k),str) and src[k].strip()),None)
                if a and n:
                    if a not in seen: seen.add(a); out.append((a,n.strip()[:32]))
                    return
            for v in o.values(): walk(v)
        elif isinstance(o,list):
            for v in o: walk(v)
    walk(data); return out

def refresh_auto(s, now, fetch, keep=(), log=print):
    """Once every AUTO_EVERY seconds, set s['calls']['auto'] = {address: username} for the leaderboard's top AUTO_TOP
    callers (hand-picked wallets in keep are left out, they are followed anyway). Returns the current auto list."""
    c=state(s); auto=c.setdefault('auto',{})
    if c['at'].get('auto') and (now-dt.datetime.fromisoformat(c['at']['auto'])).total_seconds()<AUTO_EVERY: return auto
    c['at']['auto']=now.isoformat()
    for u in LEADERBOARD_URLS:
        try: got=find_callers(fetch(u.strip()))
        except Exception as e: log('leaderboard: %s %s'%(u.split('/')[2],type(e).__name__)); continue
        got=[(a,n) for a,n in got if a not in keep][:AUTO_TOP]
        if got:
            new={a:n for a,n in got}
            log('leaderboard: following %d callers (%s)'%(len(new),', '.join(new.values())))
            c['auto']=new; return new
    log('leaderboard: no data, keeping the last list (%d callers)'%len(auto)); return auto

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

def before_text(p, at):
    if p and p.get('first') and p['first']<=at:
        before='⚠️ **Yes**: first bought %s before the call (%.2f SOL so far).'%(_span(_mins(p['first'],at)),p['in'])
    elif p and p.get('first'): before='No: it bought %s after the call.'%_span(_mins(at,p['first']))
    else: before='Not that we saw (tracking covers trades since the wallet was pinned).'
    return before

def coin_label(mint, sym, cname=None):
    """'$WIF (dogwifhat)': the ticker, plus the coin's full name when it says something the ticker doesn't."""
    sym=(sym or mint[:4]+'…')[:20]; cname=(cname or '').strip()[:40]
    return '$%s (%s)'%(sym,cname) if cname and cname.lower().lstrip('$')!=sym.lower() else '$'+sym

def call_embed(name, mint, sym, at, p, before=None, v=None, cname=None):
    coin=coin_label(mint,sym,cname or (v or {}).get('cname')); before=before or before_text(p,at)
    e={'title':'📣 %s · called by %s'%(coin,name),'color':GOLD,'url':DEX%mint,
            'description':'**%s** called **%s** on Pump.fun.\n**Bought before the call?** %s\nIts sells of this coin will show how long after the call it got out.'%(name,coin,before),
            'fields':[{'name':'Coin','value':'**%s**\n`%s`'%(coin,mint),'inline':False}],
            'footer':{'text':'Call Check · research only, not advice'},'timestamp':at}
    if v and v.get('px0'): e['fields'].append({'name':'📊 Since the call','value':progress(v),'inline':False})
    return e

# ── picture cards (Odds & Ends house style, cardkit) ──────────────────────────────────────────────────────────────────
# Every new call and every 24h verdict posts on the themed card, with the coin's ticker as the headline and its full name
# right under it, so the coin is the first thing you read. If the card can't be drawn the message goes out as text.
CALL_PNG='call.png'; VERDICT_PNG='verdict.png'

def plain(s):
    """Text safe to draw on a card: emoji and symbol characters (the runner may lack the font) are dropped."""
    keep=lambda o: not (0x2190<=o<=0x2BFF or 0x1F000<=o<=0x1FAFF or 0xFE00<=o<=0xFE0F or o in (0x200D,0x20E3))
    return ' '.join(''.join(ch for ch in str(s or '') if keep(ord(ch))).split())

def _usd(x):
    if not x: return '—'
    if x>=1: return '$%.2f'%x
    d=2
    while x*10**d<100 and d<14: d+=1
    return '$%.*f'%(d,x)

def _card_coin(mint, sym, cname):
    """(headline, full-name line) for a card: '$WIF' over 'dogwifhat'."""
    sym=plain(sym)[:20] or mint[:4]+'…'; cname=plain(cname)[:44]
    return '$'+sym, (cname if cname and cname.lower().lstrip('$')!=sym.lower() else '')

def call_card(name, mint, sym, cname, v):
    import cardkit as K
    head,full=_card_coin(mint,sym,cname); who=plain(name)[:18] or '?'
    b=v.get('bought_before'); seen=bool((v.get('btxt') or '').startswith('No'))
    tiles=[('CALLER',who,''),('BOUGHT FIRST?','YES' if b else 'NO' if seen else 'NOT SEEN','down' if b else ''),('PRICE AT CALL',_usd(v.get('px0')),'')]
    line=(full+' · ' if full else '')+'called by '+who+' on Pump.fun'
    return K.standard('PUMP CALLS','NEW CALL · '+mint[:6]+'…'+mint[-4:],head,line,tiles,pill='NEW CALL',
                      foot_left='Tracked from when we saw the call',foot_right='Research only · not advice')

VERDICT_PILL={'good':'GOOD CALL','bad':'BAD CALL','flat':'FLAT CALL','unknown':'NO PRICE'}

def verdict_html(name, mint, v, rec=None):
    import cardkit as K
    head,full=_card_coin(mint,v.get('sym'),v.get('cname')); who=plain(name)[:18] or '?'
    r24=_ret(v,'px24h'); best=(v['peak']/v['px0']-1)*100 if v.get('peak') and v.get('px0') and v['peak']>v['px0'] else None
    scored=rec and rec['good']+rec['flat']+rec['bad']
    tiles=[('AFTER 24H',_pct(r24),'up' if (r24 or 0)>0 else 'down' if (r24 or 0)<0 else ''),('BEST POINT',_pct(best),'up' if best else ''),
           ('CALLER HIT RATE','%d%%'%round(rec['good']/scored*100) if scored else '—','')]
    line=(full+' · ' if full else '')+'called by '+who
    return K.standard('PUMP CALLS','24H VERDICT · '+mint[:6]+'…'+mint[-4:],head,line,tiles,pill=VERDICT_PILL[v['verdict']],
                      foot_left='Good = up %d%%+ · bad = down %d%%+'%(GOOD_PCT,BAD_PCT),foot_right='Research only · not advice')

def with_html(msg, html, fname):
    """The message with its card attached for the sender (radar.deliver / post_call); dropped if the card can't be drawn."""
    return {**msg,'_html':html,'_file':fname} if html else msg

def keep_card(p, att, fname=CALL_PNG):
    """An edit payload that keeps the card already on the message (by attachment id)."""
    if not att: return p
    es=[dict(e) for e in p.get('embeds') or []]
    if es: es[0]['image']={'url':'attachment://'+fname}
    return {**p,'embeds':es,'attachments':[{'id':att}]}

def _safe(f, *a):
    try: return f(*a)
    except Exception: return None

def progress(v):
    """The 📊 lines on a call card: price change at each checkpoint reached, best point so far, and the verdict once in."""
    parts=['%s **%s**'%(lab,_pct(_ret(v,k))) for k,_,lab in CHECKS if v.get(k)]
    out=[' · '.join(parts) if parts else 'First check 1 hour after the call.']
    if v.get('peak') and v['peak']>v['px0']: out.append('Best point so far: **%s**'%_pct((v['peak']/v['px0']-1)*100))
    if v.get('verdict'): out.append(VERDICT[v['verdict']][0])
    return '\n'.join(out)

VERDICT={'good':('✅ **Good call**',GREEN),'bad':('❌ **Bad call**',RED),'flat':('➖ **Flat call**',GOLD),'unknown':('❔ **No price** (the coin may have stopped trading)',GOLD)}

def judge(v):
    r=_ret(v,'px24h')
    if r is None: return 'unknown'
    return 'good' if r>=GOOD_PCT else 'bad' if r<=-BAD_PCT else 'flat'

def follow_up(c, now, price_of, send, edit=None, log=print, names=None):
    """📊 Re-price each new call: every PEAK_EVERY seconds (best point), at 1h / 6h / 24h (its card is edited), then the 24h
    verdict card and a 📒 log row. Returns verdict cards sent."""
    sent=0; nowi=now.isoformat()
    for w,calls in c['called'].items():
        for m,v in calls.items():
            if v.get('old') or not v.get('px0') or v.get('verdict'): continue
            if names and not v.get('name'): v['name']=names.get(w)
            if v.get('px24h'):                                                # priced at 24h before follow-ups existed: judge it now
                v['verdict']=judge(v); log_call(c,w,m,v,nowi); continue
            age=_mins(v.get('seen') or v['at'],nowi)
            due=[(k,lab) for k,mins,lab in CHECKS if v.get(k) is None and age>=mins]
            if not due and v.get('chk') and _mins(v['chk'],nowi)*60<PEAK_EVERY: continue
            try: px=float(price_of(m))
            except Exception: px=None
            v['chk']=nowi
            if px and px>0:
                v['peak']=max(v.get('peak') or v['px0'],px)
                for k,_ in due: v[k]=px
            if px and px>0 and due or age>=1440+180:
                if v.get('px24h') or age>=1440+180:
                    v['verdict']=judge(v); log_call(c,w,m,v,nowi); sent+=verdict_card(c,w,m,v,send)
                if v.get('mid') and edit:
                    try: edit(v['mid'],keep_card({**WHO,'allowed_mentions':{'parse':[]},'embeds':[call_embed(v.get('name') or '?',m,v.get('sym'),v['at'],None,v.get('btxt'),v)],
                                        'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%m}]}]},v.get('att')))
                    except Exception as e: log('call card edit: %s'%type(e).__name__)
    return sent

def verdict_card(c, w, m, v, send):
    name=v.get('name') or '?'; coin=coin_label(m,v.get('sym'),v.get('cname')); head,color=VERDICT[v['verdict']]
    lines=['%s by **%s** on **%s**.'%(head,name,coin)]
    if v['verdict']!='unknown':
        lines.append('24 hours after the call: **%s**%s'%(_pct(_ret(v,'px24h')),' · 1h %s · 6h %s'%(_pct(_ret(v,'px1h')),_pct(_ret(v,'px6h')))))
    if v.get('peak') and v['peak']>v['px0']: lines.append('Best point in that time: **%s**'%_pct((v['peak']/v['px0']-1)*100))
    rec=record(c,w)
    lines.append('📒 %s all-time: %s'%(name,record_line(rec)) if rec['n']>1 else '📒 First judged call for %s.'%name)
    msg={**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'%s · %s · called by %s'%(head.replace('**',''),coin,name),'color':color,'url':DEX%m,
                     'description':'\n'.join(lines),'footer':{'text':'Call Check · ✅ up %d%%+ · ❌ down %d%%+ after 24h · research only, not advice'%(GOOD_PCT,BAD_PCT)}}],
                     'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%m}]}]}
    return 1 if send(with_html(msg,_safe(verdict_html,name,m,v,rec),VERDICT_PNG)) else 0

def log_call(c, w, m, v, nowi):
    c['log'].append({'w':w,'name':v.get('name'),'mint':m,'sym':v.get('sym'),'at':v['at'],'judged':nowi,'verdict':v['verdict'],
                     'r1':_ret(v,'px1h'),'r6':_ret(v,'px6h'),'r24':_ret(v,'px24h'),
                     'peak':(v['peak']/v['px0']-1)*100 if v.get('peak') and v.get('px0') else None,'before':bool(v.get('bought_before'))})
    del c['log'][:-LOG_MAX]

def record(c, w):
    rows=[r for r in c.get('log') or [] if r['w']==w]
    best=max((r for r in rows if r.get('r24') is not None),key=lambda r:r['r24'],default=None)
    n={k:sum(1 for r in rows if r['verdict']==k) for k in VERDICT}
    return {'n':len(rows),**n,'best':best}

def record_line(rec):
    """'✅ 7 · ➖ 1 · ❌ 4 · hit rate 58%' over every judged call."""
    n=rec; scored=n['good']+n['flat']+n['bad']
    out='✅ %d · ➖ %d · ❌ %d'%(n['good'],n['flat'],n['bad'])
    if scored: out+=' · hit rate **%d%%**'%round(n['good']/scored*100)
    if n['unknown']: out+=' · ❔ %d'%n['unknown']
    return out

def calls_csv(s):
    """📒 Every judged call, one row each (published as calls.csv on the radar-data branch)."""
    import csv, io
    out=io.StringIO(); wr=csv.writer(out)
    wr.writerow(['called_at','caller','wallet','coin','mint','verdict','after_1h_pct','after_6h_pct','after_24h_pct','best_pct','bought_before_call'])
    f=lambda x: '' if x is None else '%.1f'%x
    for r in (s.get('calls') or {}).get('log') or []:
        wr.writerow([r['at'],r.get('name') or '',r['w'],r.get('sym') or '',r['mint'],r['verdict'],f(r.get('r1')),f(r.get('r6')),f(r.get('r24')),f(r.get('peak')),'yes' if r.get('before') else 'no'])
    return out.getvalue()

def check_calls(s, now, pinned, fetch, send, symbol_of=lambda m: None, log=print, price_of=None, post=None, edit=None, name_of=lambda m: None):
    """Look at each pinned wallet's callouts every CALL_EVERY seconds; post new ones. Returns cards sent."""
    c=state(s); sent=0
    if c['at'].get('_') and (now-dt.datetime.fromisoformat(c['at']['_'])).total_seconds()<CALL_EVERY: return 0
    c['at']['_']=now.isoformat()
    for w,name in pinned.items():
        got=callouts(w,fetch,log)
        if got is None: log('callouts: no data for %s'%name); continue
        c['since'].setdefault(w,now.isoformat())
        mine=c['called'].get(w); first=mine is None; mine=c['called'].setdefault(w,{})
        for mint,at in sorted(got,key=lambda x:x[1]):
            if mint in mine: continue
            p=(c['pos'].get(w) or {}).get(mint)
            mine[mint]={'at':at,'bought_before':bool(p and p.get('first') and p['first']<=at)}
            if first: mine[mint]['old']=True; continue                    # first look: record, never post or score old calls
            v=mine[mint]; v['seen']=now.isoformat(); v['name']=name
            if price_of:
                try: v['px0']=float(price_of(mint)); v['peak']=v['px0']
                except Exception: pass
            try: sym=symbol_of(mint)
            except Exception: sym=None
            try: cname=name_of(mint)
            except Exception: cname=None
            v['sym']=sym; v['btxt']=before_text(p,at)
            if cname: v['cname']=cname
            msg={**WHO,'allowed_mentions':{'parse':[]},'embeds':[call_embed(name,mint,sym,at,p,v['btxt'],v)],
                 'components':[{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint}]}]}
            msg=with_html(msg,_safe(call_card,name,mint,sym,cname,v),CALL_PNG)
            if post:                                                          # keep the message id so its 📊 lines can be edited in
                try: mid=post(msg)
                except Exception: mid=None
                if isinstance(mid,(tuple,list)): mid,v['att']=mid[0],mid[1]   # posted with its card: keep it on later edits
                if mid: v['mid']=mid; sent+=1
            elif send(msg): sent+=1
    if price_of: sent+=follow_up(c,now,price_of,send,edit,log,names=pinned)
    prune(c,now)
    sent+=graduate(c,now,pinned,send)
    if post and edit: update_board(c,now,pinned,post,edit)
    return sent

def meets_bar(c, w, now):
    """(True/False, why) for the 🎓 graduation bar."""
    since=c['since'].get(w)
    if not since or _mins(since,now.isoformat())<GRAD_DAYS*1440: return False,'followed under %d days'%GRAD_DAYS
    st=stats(c,w)
    if st['n24']<GRAD_CALLS: return False,'%d of %d scored calls'%(st['n24'],GRAD_CALLS)
    if not st['r24'] or st['r24']<=0: return False,'calls not up on average after 24h'
    if st['up24']/st['n24']<GRAD_UP_RATE: return False,'only %d/%d calls up after 24h'%(st['up24'],st['n24'])
    if not st['priced'] or st['profit']<=0: return False,'no realized profit'
    if st['farm']>GRAD_FARM_RATE*st['calls']: return False,'bought before calling and sold after %d times'%st['farm']
    return True,'%d calls, 24h %s (%d/%d up), realized %+.2f SOL'%(st['calls'],_pct(st['r24']),st['up24'],st['n24'],st['profit'])

def graduate(c, now, pinned, send, hand_picked=None):
    """Promote / demote 🤖 auto callers and post 🎓 ready cards. c['grad'] = {wallet: name} of graduated auto callers."""
    sent=0; hand=set(hand_picked if hand_picked is not None else pinned_hand())
    for w,name in list(pinned.items())+[(w,n) for w,n in c['grad'].items() if w not in pinned]:
        ok,why=meets_bar(c,w,now)
        if ok and w not in c['ready']:
            c['ready'][w]={'at':now.isoformat(),'name':name}
            promo='' if w in hand else '\nIts trades now post in 🧠 smart-trades too.'
            if w not in hand: c['grad'][w]=name
            if send(card('🎓 %s is ready for Smart Money'%name,GREEN,'**%s** cleared the bar: %s.%s\nTo add it to the public 🧠 Smart Money list, '
                         'tell Claude "approve %s".'%(name,why,promo,name))): sent+=1
        elif not ok and w in c['ready'] and not why.startswith('followed'):
            c['ready'].pop(w,None); was=c['grad'].pop(w,None)
            if send(card('⬇️ %s dropped below the bar'%name,RED,'**%s**: %s.%s'%(name,why,'\nIt no longer posts in 🧠 smart-trades.' if was else ''))): sent+=1
    return sent

def pinned_hand():
    try:
        import smart_feed; return set(smart_feed.PINNED)
    except Exception: return set()

def card(title, color, text):
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':title,'color':color,'description':text,
            'footer':{'text':'Call Check · research only, not advice'}}]}

def fill_prices(c, now, price_of):
    """Price each scored call again 1 hour and 24 hours after it was made."""
    for w,calls in c['called'].items():
        for m,v in calls.items():
            if v.get('old') or not v.get('px0'): continue
            age=_mins(v['at'],now.isoformat())
            for key,mins in (('px1h',60),('px24h',1440)):
                if v.get(key) is None and age>=mins:
                    try: v[key]=price_of(m)
                    except Exception: pass

def _ret(v, key): return (v[key]/v['px0']-1)*100 if v.get(key) and v.get('px0') else None

def stats(c, w):
    calls=[v for v in (c['called'].get(w) or {}).values() if not v.get('old')]
    r1=[x for x in (_ret(v,'px1h') for v in calls) if x is not None]; r24=[x for x in (_ret(v,'px24h') for v in calls) if x is not None]
    sells=c['sells'].get(w) or []; after=sorted(x['after_call'] for x in sells if x.get('after_call') is not None)
    return {'calls':len(calls),'r1':sum(r1)/len(r1) if r1 else None,'r24':sum(r24)/len(r24) if r24 else None,
            'up24':sum(1 for x in r24 if x>0),'n24':len(r24),'before':sum(1 for v in calls if v.get('bought_before')),
            'sells':len(sells),'profit':sum(x['profit'] for x in sells if x.get('profit') is not None),
            'priced':sum(1 for x in sells if x.get('profit') is not None),'wins':sum(1 for x in sells if (x.get('profit') or 0)>0),'quick':sum(1 for x in sells if x.get('quick')),'farm':sum(1 for x in sells if x.get('farm')),
            'after':after[len(after)//2] if after else None}

def _pct(x): return '—' if x is None else '%+.0f%%'%x

def board_payload(c, now, pinned):
    rows=sorted(((w,name,stats(c,w)) for w,name in pinned.items()),key=lambda r:(r[2]['r24'] is None,-(r[2]['r24'] or 0),-r[2]['calls']))
    lines=[]
    for i,(w,name,st) in enumerate(rows,1):
        lines.append('**%d. %s** · %d calls · 1h %s · 24h %s%s'%(i,name,st['calls'],_pct(st['r1']),_pct(st['r24']),
                     ' (%d/%d up)'%(st['up24'],st['n24']) if st['n24'] else ''))
        if st['priced']: lines.append('   💰 realized **%+.2f SOL** on %d sells (%d in profit)'%(st['profit'],st['priced'],st['wins']))
        rec=record(c,w)
        if rec['n']: lines.append('   📒 all-time %d judged: %s%s'%(rec['n'],record_line(rec),' · best $%s %s'%(rec['best'].get('sym') or '?',_pct(rec['best']['r24'])) if rec['best'] else ''))
        lines.append('   bought before calling %d/%d · sells %d · ⚡ quick flips %d · ⚠️ bought-before-then-sold %d%s'%(
                     st['before'],st['calls'],st['sells'],st['quick'],st['farm'],
                     ' · median sell %s after a call'%_span(st['after']) if st['after'] is not None else ''))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🏆 Caller scoreboard · last %d days'%KEEP_DAYS,'color':GOLD,
            'description':'\n'.join(lines)[:4000] or 'No callers pinned yet.',
            'fields':[{'name':'How to read it','value':'1h / 24h = average price change of their calls, measured from when we first saw '
                       'each call. Ranked by 24h. Buying before calling and selling fast after it is how callers farm followers. '
                       '💰 = their own profit in SOL on sells of coins we saw them buy. 📒 = every call judged 24h later (✅ up %d%%+, ❌ down %d%%+, ➖ in between), '
                       'kept for good: [full call record](%s). Calls and buys from before a caller was pinned are not counted.'%(GOOD_PCT,BAD_PCT,RECORD_URL),'inline':False}],
            'footer':{'text':'Call Check · updated hourly · research only, not advice'},'timestamp':now.isoformat()}]}

def update_board(c, now, pinned, post, edit):
    b=c['board']
    if b.get('at') and (now-dt.datetime.fromisoformat(b['at'])).total_seconds()<BOARD_EVERY: return 'waiting'
    b['at']=now.isoformat(); p=board_payload(c,now,pinned)
    if b.get('id'):
        r=edit(b['id'],p)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(p)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

def prune(c, now):
    cut=(now-dt.timedelta(days=KEEP_DAYS)).isoformat(); pcut=(now-dt.timedelta(days=POS_DAYS)).isoformat()
    for w in list(c['pos']):
        c['pos'][w]={m:p for m,p in c['pos'][w].items() if (p.get('last') or '')>=pcut}
    for w in list(c.get('sells') or {}):
        c['sells'][w]=[x for x in c['sells'][w] if x['at']>=cut]
    for w in list(c['called']):
        c['called'][w]={m:v for m,v in c['called'][w].items() if (v.get('at') or '')>=cut}
