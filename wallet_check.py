"""One-off: realized SOL profit per wallet over the last DAYS days, from public Solana RPC. Read-only.
Per token: SOL spent buying vs SOL received selling (fees included). Closed = sold >= 90% of what was bought."""
import json, os, sys, time, urllib.request, urllib.error
RPC=os.environ.get('RPC','https://api.mainnet-beta.solana.com'); DAYS=int(os.environ.get('DAYS','7')); MAXTX=int(os.environ.get('MAXTX','300'))
WSOL='So11111111111111111111111111111111111111112'
STABLE={'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v','Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB'}
WALLETS=json.loads(open('wallets.json').read())
if os.environ.get('ONLY'): WALLETS=[x for x in WALLETS if x[0]==os.environ['ONLY']]
def rpc(m,p):
    for a in range(8):
        try:
            req=urllib.request.Request(RPC,data=json.dumps({'jsonrpc':'2.0','id':1,'method':m,'params':p}).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=30) as r: j=json.loads(r.read())
            if 'error' in j:
                if j['error'].get('code') in (429,-32429): time.sleep(2*(a+1)); continue
                return None
            return j['result']
        except urllib.error.HTTPError as e:
            time.sleep(2*(a+1) if e.code==429 else 1)
        except Exception: time.sleep(1)
    return None
def check(name, w):
    cut=time.time()-DAYS*86400; sigs=[]; before=None
    while len(sigs)<MAXTX:
        p={'limit':min(1000,MAXTX-len(sigs))}
        if before: p['before']=before
        r=rpc('getSignaturesForAddress',[w,p]) or []
        if not r: break
        for s in r:
            if (s.get('blockTime') or 0)<cut: break
            if not s.get('err'): sigs.append(s['signature'])
        else:
            before=r[-1]['signature']; continue
        break
    pos={}; n=0
    for sg in sigs:
        t=rpc('getTransaction',[sg,{'encoding':'jsonParsed','maxSupportedTransactionVersion':0}]); time.sleep(0.15)
        if not t or not t.get('meta'): continue
        keys=[k['pubkey'] if isinstance(k,dict) else k for k in t['transaction']['message']['accountKeys']]
        if w not in keys: continue
        i=keys.index(w); m=t['meta']; sol=(m['postBalances'][i]-m['preBalances'][i])/1e9
        tok={}
        for side,sign in (('preTokenBalances',-1),('postTokenBalances',1)):
            for b in m.get(side) or []:
                if b.get('owner')!=w: continue
                amt=float(b['uiTokenAmount'].get('uiAmount') or 0); tok[b['mint']]=tok.get(b['mint'],0)+sign*amt
        if WSOL in tok: sol+=tok.pop(WSOL)
        ch={k:v for k,v in tok.items() if abs(v)>1e-9 and k not in STABLE}
        if len(ch)!=1 or abs(sol)<0.001: continue
        mint,d=next(iter(ch.items())); p=pos.setdefault(mint,{'spent':0,'got':0,'bought':0,'sold':0}); n+=1
        if d>0 and sol<0: p['spent']+=-sol; p['bought']+=d
        elif d<0 and sol>0: p['got']+=sol; p['sold']+=-d
    closed={k:v for k,v in pos.items() if v['bought']>0 and v['sold']>=0.9*v['bought']}
    openp={k:v for k,v in pos.items() if v['bought']>0 and k not in closed}
    pnl=sum(v['got']-v['spent'] for v in closed.values()); wins=sum(v['got']>v['spent'] for v in closed.values())
    spent=sum(v['spent'] for v in closed.values())
    return {'name':name,'wallet':w,'txs':len(sigs),'swaps':n,'tokens':len(pos),'closed':len(closed),'wins':wins,
            'win_rate':round(wins/len(closed),3) if closed else None,'realized_sol':round(pnl,2),'roi':round(pnl/spent,3) if spent else None,
            'open':len(openp),'open_spent_sol':round(sum(v['spent']-v['got'] for v in openp.values()),2),'hit_cap':len(sigs)>=MAXTX}
out=[]
for name,w in WALLETS:
    r=check(name,w); out.append(r); print('RESULT',json.dumps(r),flush=True)
print('ALL',json.dumps(out))
