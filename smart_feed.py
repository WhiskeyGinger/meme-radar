"""🧠 Smart trades feed: every buy and sell by the wallets on the 🧠 Smart Money list, posted as they happen (added 2026-12-08).

Runs on its own thread next to the radar (radar.feed_loop, since 2026-12-09; it used to wait for each radar scan, which held posts back
for minutes), so it is live for as long as the radar runs (~6 h per run,
restarted hourly). Every FEED_EVERY seconds it asks the public Solana RPC for each listed wallet's newest transactions
(getSignaturesForAddress), reads the new ones (getTransaction) and posts each swap: which wallet, BUY or SELL, which coin,
how much SOL. Smart and on-watch wallets both count (on-watch ones are labelled). A wallet's history before it joined the list
is never posted: the first look only records where to start. Private channel only (DISCORD_SMART_TRADES_WEBHOOK); without it
nothing is fetched or posted. Read-only: nothing here can trade. Research only, not advice.
"""
import datetime as dt, json, os, threading, time, urllib.error, urllib.request
import speed as SPD
from pathlib import Path

HOOK=os.environ.get('DISCORD_SMART_TRADES_WEBHOOK','').strip()
HELIUS_KEY=os.environ.get('HELIUS_API_KEY','').strip()           # optional free Helius key: its own rate limit, not the shared public one
RPC=(os.environ.get('SOLANA_RPC','').strip() or ('https://mainnet.helius-rpc.com/?api-key=%s'%HELIUS_KEY if HELIUS_KEY
     else 'https://api.mainnet-beta.solana.com'))
# ⏱️ Speed fix (2026-12-10): the public RPC was answering ~2 requests a second with 429 "too many requests" (44,000 in one
# 6-hour run), mostly from live alerts of one very busy wallet re-reading its backlog every half second. Every wallet's
# trades then waited for a quiet moment, 5-25 minutes. Now every call is paced and a 429 pauses all calls briefly.
RPC_GAP=float(os.environ.get('RPC_GAP_SECONDS','') or (0.1 if HELIUS_KEY else 0.25))   # seconds between RPC calls
LIST_PATH=Path(os.environ.get('SMART_PATH','.state/smart_wallets.json'))
FEED_EVERY=int(os.environ.get('FEED_EVERY_SECONDS','15') or 15)   # was 60; runs on its own thread now (radar.feed_loop)
MAX_NEW=8                       # transactions read per wallet per look (a burst beyond that is summarised, not posted one by one)
RETRIES=5                       # looks a transaction the RPC can't return yet is retried before it is dropped
POSTED_KEEP=500                 # signatures remembered so a transaction is never posted twice
MIN_SOL=0.05                    # swaps smaller than this are dust, not posted
WSOL='So11111111111111111111111111111111111111112'
STABLE={'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v','Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB'}
WHO={'username':'Odds & Ends · Smart Trades','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/main/brand/smart-money.png'}
GREEN=0x3DDC84; RED=0xFF5A5A
SOLSCAN_TX='https://solscan.io/tx/%s'; SOLSCAN='https://solscan.io/account/%s'; DEX='https://dexscreener.com/solana/%s'

def short(a): return a[:4]+'…'+a[-4:]

class Pace:
    """Thread-safe pacing for RPC calls: at most one call every `gap` seconds; a 429 pauses every call (2 s, doubling to 30 s)."""
    def __init__(self, gap, clock=time.monotonic, sleep=time.sleep):
        self.gap=gap; self.clock=clock; self.sleep=sleep; self.lock=threading.Lock(); self.next=0.0; self.pause=2.0; self.limited=0
    def wait(self):
        with self.lock:
            now=self.clock(); at=max(now,self.next); self.next=at+self.gap
        if at>now: self.sleep(at-now)
    def backoff(self, retry_after=None):
        with self.lock:
            try: d=float(retry_after)
            except (TypeError, ValueError): d=self.pause
            self.limited+=1; self.next=max(self.next,self.clock()+min(max(d,0.5),30)); self.pause=min(self.pause*2,30)
    def ok(self):
        self.pause=2.0

PACE=Pace(RPC_GAP)

def rpc(method, params, opener=urllib.request.urlopen):
    PACE.wait()
    try: return _rpc_once(method, params, opener)
    except urllib.error.HTTPError as e:
        if e.code==429: PACE.backoff(e.headers.get('Retry-After') if e.headers else None)
        raise

def _rpc_once(method, params, opener):
    req=urllib.request.Request(RPC,data=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(),
                               headers={'Content-Type':'application/json','User-Agent':'SmartTrades/1.0'})
    with opener(req,timeout=20) as r: out=json.loads(r.read()).get('result')
    PACE.ok(); return out

# 📌 Pinned wallets: hand-picked by the owner and followed by name, on top of the wallets that earn a spot on the list.
# They don't count toward the Smart Money stats. Cupsey: well-known Solana memecoin trader (@Cupseyy); address from a
# copy-trading site's blog, not yet confirmed. Bubblemaps (Nov 2026) alleges side wallets sell into his followers' buys.
PINNED={
    '2fg5QD1eD7rzNNCsvnhmXFm5hqNgwTTG8p7kQ6f3rx6f':'Cupsey',
    '69z4qTgQ5DBRTJvnQzx2h8jZhNsv5UgADotEwwKUm2JS':'kryptokingg',   # Pump.fun profile @kryptokingg, address copied from it by the owner
    '831yhv67QpKqLBJjbmw2xoDUeeFHGUx8RnuRj9imeoEs':'Trey',          # owner's pick to keep an eye on
    '5hAgYC8TJCcEZV7LTXAzkTrm7YL29YXyQQJPCNrG84zM':'Shoen',         # owner's pick (added 2026-12-08)
    '86PFZUBFNXNb9gVRuvB7iB4btDLVgDCGCLw6dkaMaCTc':'®️ creator',     # owner's pick: launched ®️ (Edwhka1D…pump), added 2026-12-09
}

USER={}                         # 📌 wallets added in Discord with /follow add (rugbot/worker.js), refreshed every look
REMOVED=set()                   # wallets hidden with /follow remove (built-in PINNED ones included)
FOLLOW_URL=os.environ.get('FOLLOW_URL','https://rug-intel.sphelps693.workers.dev/followed.json').strip()

def refresh_follow(s, opener=urllib.request.urlopen, log=print):
    """Load the /follow list into USER / REMOVED. If it can't be read, the last list (saved in s['feed']['follow']) is kept."""
    global USER, REMOVED
    f=s.setdefault('feed',{'last':{},'at':None}); got=None
    if FOLLOW_URL:
        try:
            req=urllib.request.Request(FOLLOW_URL,headers={'User-Agent':'SmartTrades/1.0','Accept':'application/json'})
            with opener(req,timeout=10) as r: got=json.loads(r.read())
            if not isinstance(got,dict): got=None
        except Exception as e: log('follow list: %s, keeping the last one'%type(e).__name__)
    if got is not None: f['follow']={'add':{a:str((r or {}).get('name') or short(a))[:32] for a,r in (got.get('add') or {}).items()},
                                     'removed':sorted((got.get('removed') or {}).keys()),
                                     'copybot_paused':bool((got.get('copybot') or {}).get('paused'))}   # 🪞 /copybot stop|start
    fl=f.get('follow') or {}; USER=dict(fl.get('add') or {}); REMOVED=set(fl.get('removed') or [])
    return USER

AUTO={}                         # 🤖 auto-pinned callers from Pump.fun's leaderboard (calls.refresh_auto fills it each run)
GRAD={}                         # 🎓 auto callers that cleared the call-check bar: they post in smart-trades and stay followed

def copybot_paused(s):
    """🪞 True after /copybot stop (until /copybot start). Kept from the last list that could be read."""
    return bool(((s.get('feed') or {}).get('follow') or {}).get('copybot_paused'))

def hand():
    """📌 Hand-picked wallets: built-in PINNED plus the ones added with /follow, minus the ones removed with /follow."""
    return {a:n for a,n in {**PINNED,**USER}.items() if a not in REMOVED or a in USER}

def pinned():
    """Hand-picked wallets plus the auto-pinned callers; a hand-picked name always wins."""
    return {**AUTO,**GRAD,**hand()}

def wallets(path=LIST_PATH):
    """{address: 'smart' | 'watch' | 'pinned'} from smart.json (the Smart Money list after its bot/insider screen) plus PINNED."""
    out={a:'pinned' for a in pinned()}
    try: d=json.loads(Path(path).read_text())
    except (OSError,ValueError): return out
    out.update({a:'watch' for a in d.get('watch') or []}); out.update({a:'smart' for a in d.get('smart') or []})
    return out

def who(w, tier):
    pn=pinned()
    if w in pn: return ('📌 **%s**' if w in hand() else '🎓 **%s**' if w in GRAD else '🤖 **%s**')%pn[w]
    return '🧠 Smart' if tier=='smart' else '👀 On-watch'

def why_not(tx, w):
    """Why a transaction of wallet w is not posted as a swap (for the activity log): failed, other-wallet, no-coin, multi-coin,
    dust, or other (SOL and coin moved the same way: a transfer, airdrop or claim)."""
    try:
        if not tx or not tx.get('meta') or tx['meta'].get('err'): return 'failed'
        keys=[k['pubkey'] if isinstance(k,dict) else k for k in tx['transaction']['message']['accountKeys']]
        if w not in keys: return 'other-wallet'
        i=keys.index(w); m=tx['meta']; sol=(m['postBalances'][i]-m['preBalances'][i])/1e9; tok={}
        for side,sign in (('preTokenBalances',-1),('postTokenBalances',1)):
            for b in m.get(side) or []:
                if b.get('owner')==w: tok[b['mint']]=tok.get(b['mint'],0)+sign*float(b['uiTokenAmount'].get('uiAmount') or 0)
        sol+=tok.pop(WSOL,0); ch={k:v for k,v in tok.items() if abs(v)>1e-12 and k not in STABLE}
        if not ch: return 'no-coin'
        if len(ch)>1: return 'multi-coin'
        if abs(sol)<MIN_SOL: return 'dust'
        return 'other'
    except Exception: return 'unreadable'

def activity_log(f, now, log=print, every=3600):
    """Once an hour, one log line per followed wallet: transactions seen, swaps posted, why the rest were skipped, last active."""
    a=f.get('activity') or {}
    if not a or (f.get('activity_logged') and (now-dt.datetime.fromisoformat(f['activity_logged'])).total_seconds()<every): return
    f['activity_logged']=now.isoformat(); pn=pinned()
    for w,r in a.items():
        skip=', '.join('%s %d'%(k,v) for k,v in sorted((r.get('skip') or {}).items()))
        log('feed activity: %s %s · %d new tx · %d swaps%s · last active %s'%(pn.get(w,'listed'),short(w),r.get('tx',0),r.get('swaps',0),
            ' · skipped: '+skip if skip else '',(r.get('last_at') or 'unknown')[:16]))

def swap(tx, w):
    """(side, mint, sol, tokens) when this transaction is one swap of a coin against SOL by wallet w, else None."""
    if not tx or not tx.get('meta') or tx['meta'].get('err'): return None
    keys=[k['pubkey'] if isinstance(k,dict) else k for k in tx['transaction']['message']['accountKeys']]
    if w not in keys: return None
    i=keys.index(w); m=tx['meta']; sol=(m['postBalances'][i]-m['preBalances'][i])/1e9; tok={}
    for side,sign in (('preTokenBalances',-1),('postTokenBalances',1)):
        for b in m.get(side) or []:
            if b.get('owner')!=w: continue
            tok[b['mint']]=tok.get(b['mint'],0)+sign*float(b['uiTokenAmount'].get('uiAmount') or 0)
    sol+=tok.pop(WSOL,0)
    ch={k:v for k,v in tok.items() if abs(v)>1e-12 and k not in STABLE}
    if len(ch)!=1 or abs(sol)<MIN_SOL: return None
    mint,d=next(iter(ch.items()))
    if d>0 and sol<0: return ('BUY',mint,-sol,d)
    if d<0 and sol>0: return ('SELL',mint,sol,-d)
    return None

def embed(w, tier, side, mint, sol, sig, symbol, at, detail=None, lag=None):
    buy=side=='BUY'; e=(detail or {}).get(w) or {}
    rec='%d runners of %d coins'%(e.get('wins',0),e.get('wins',0)+e.get('rugs',0)+e.get('flat',0)) if e else ''
    pn=pinned()
    return {'title':'%s%s %s · $%s'%(('📌 %s · ' if w in hand() else '🎓 %s · ' if w in GRAD else '🤖 %s · ')%pn[w] if w in pn else '','🟢' if buy else '🔴',side,(symbol or short(mint))[:20]),'color':GREEN if buy else RED,'url':DEX%mint,
            'description':'%s wallet [`%s`](%s) %s **%.2f SOL** of $%s.'%(who(w,tier),short(w),SOLSCAN%w,
                          'bought' if buy else 'sold',sol,(symbol or short(mint))[:20]),
            'fields':[f for f in ([{'name':'Wallet record','value':rec,'inline':True}] if rec else [])]+[{'name':'Coin','value':'`%s`'%mint,'inline':False}],
            'footer':{'text':SPD.with_stamp('Smart Trades · copy at your own risk · research only, not advice',lag)},'timestamp':at}

def buttons(mint, sig):
    return [{'type':1,'components':[{'type':2,'style':5,'label':'Chart','url':DEX%mint},
                                    {'type':2,'style':5,'label':'Transaction','url':SOLSCAN_TX%sig}]}]

def tick(s, now, send, symbol_of=lambda m: None, call=rpc, path=LIST_PATH, log=print, force=False, on_pinned=None, only=None, on_swap=None):
    """One look at every listed wallet (on_pinned(w, name, side, mint, sol, at, symbol, sig, tokens) also gets 📌 pinned wallets' swaps;
    on_swap(w, tier, side, mint, sol, at, symbol, sig, lag) gets every swap, for the 🪞 copy bot). s['feed'] = {'last': {wallet: newest signature seen}, 'at': last look}. Returns posts sent."""
    if not HOOK and not force: return 0
    f=s.setdefault('feed',{'last':{},'at':None})
    if only is None:                                                       # a full look at every wallet, every FEED_EVERY seconds
        if f.get('at') and (now-dt.datetime.fromisoformat(f['at'])).total_seconds()<FEED_EVERY: return 0
        f['at']=now.isoformat(); refresh_follow(s,log=log)
    SPD.CURRENT_VIA='live' if only is not None else 'look'
    ws=wallets(path); sent=0                                                # only={wallets}: ⚡ live.py saw them trade, look now
    listed={a for a,tier in ws.items() if tier!='pinned'}
    try: detail=json.loads(Path(path).read_text()).get('detail') or {}
    except (OSError,ValueError): detail={}
    if only is None:
        f['last']={a:v for a,v in f['last'].items() if a in ws}             # wallets that left the list stop being followed
        f['activity']={a:v for a,v in (f.get('activity') or {}).items() if a in ws}
    for w,tier in ws.items():
        if only is not None and w not in only: continue
        try: sigs=[x for x in (call('getSignaturesForAddress',[w,{'limit':MAX_NEW*3,'commitment':'confirmed'}]) or []) if not x.get('err')]
        except Exception as e: log('feed rpc error',type(e).__name__); continue
        act=f.setdefault('activity',{}).setdefault(w,{'tx':0,'swaps':0,'skip':{},'last_at':None})
        if not sigs: continue
        if sigs[0].get('blockTime'): act['last_at']=dt.datetime.fromtimestamp(sigs[0]['blockTime'],dt.timezone.utc).isoformat()
        last=f['last'].get(w)
        if last is None: f['last'][w]=sigs[0]['signature']; continue         # first look: start from now, never post old trades
        new=[]
        for x in sigs:
            if x['signature']==last: break
            new.append(x)
        todo=list(reversed(new[:MAX_NEW]))                                   # oldest first
        if len(new)>MAX_NEW: f['last'][w]=new[MAX_NEW]['signature']          # a burst: skip what's beyond the oldest MAX_NEW
        tries=f.setdefault('tries',{})
        for x in todo:
            # A transaction the RPC can't return yet (rate limit, or too fresh: it answers null) is retried on the next look
            # instead of being skipped for good (Dec 8: a 📌 pinned trade never posted). After RETRIES looks it is dropped.
            try: tx=call('getTransaction',[x['signature'],{'encoding':'jsonParsed','maxSupportedTransactionVersion':0,'commitment':'confirmed'}])
            except Exception as e:
                if getattr(e,'code',None)==429: break                       # rate limited: try again next look, retries untouched
                tx=None
            if tx is None:
                n=tries[x['signature']]=tries.get(x['signature'],0)+1
                if n<RETRIES: log('feed: %s transaction not readable yet, retrying next look'%short(w)); break
                tries.pop(x['signature'],None); f['last'][w]=x['signature']; continue
            tries.pop(x['signature'],None); f['last'][w]=x['signature']; act['tx']+=1
            done=f.setdefault('posted',[])
            if x['signature'] in done: continue                                  # never post the same transaction twice
            done.append(x['signature']); del done[:-POSTED_KEEP]
            sw=swap(tx,w)
            if not sw:
                k=why_not(tx,w); act['skip'][k]=act['skip'].get(k,0)+1; continue
            act['swaps']+=1
            side,mint,sol,toks=sw; at=dt.datetime.fromtimestamp(x.get('blockTime') or now.timestamp(),dt.timezone.utc).isoformat()
            try: sym=symbol_of(mint)
            except Exception: sym=None
            quiet=w in AUTO and w not in hand() and w not in GRAD and w not in listed                # 🤖 auto-pinned callers only feed 📣 call check
            lag=max(0.0,time.time()-x['blockTime']) if x.get('blockTime') else None     # ⏱️ seconds since the trade confirmed
            if not quiet and send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[embed(w,tier,side,mint,sol,x['signature'],sym,at,detail,lag)],'components':buttons(mint,x['signature'])}):
                sent+=1; SPD.record(s,'smart',lag,now,who=pinned().get(w) or short(w),side=side,sym=sym or short(mint))
            if x.get('blockTime'): log('feed timing: %s %s posted %.0fs after the trade (%s)'%(short(w),side,time.time()-x['blockTime'],'live' if only is not None else '15s look'))
            if on_swap:                                                        # 🪞 copy bot (copybot.py): every followed swap
                try: on_swap(w,tier,side,mint,sol,at,sym,x['signature'],lag)
                except Exception as e: log('copy bot error',type(e).__name__)
            if on_pinned and w in pinned():                                    # 📣 call check (calls.py): pinned wallets' trades
                try: on_pinned(w,pinned()[w],side,mint,sol,at,sym,x['signature'],toks)
                except Exception as e: log('call check error',type(e).__name__)
        if len(new)>MAX_NEW: log('feed: %s made %d transactions since the last look; posted the oldest %d'%(short(w),len(new),MAX_NEW))
    if only is None: activity_log(f,now,log)
    return sent
