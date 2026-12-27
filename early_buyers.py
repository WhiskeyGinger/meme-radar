"""One-time research (owner request 2026-12-27): the first buyers of the 27 Solana coins from the top-100 list, and
wallets that were early in more than one. Reads the chain only (Helius, 10 credits per 100 transactions, hard limit below).
Posts nothing, trades nothing, adds nobody to any list. Run by .github/workflows/early-buyers.yml from its own branch."""
import json, os, sys, time, urllib.error, urllib.request

COINS={
 'TRUMP':'6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN','YZY':'DrZ26cKJDksVRWib3DVVsjo9eeXccc7hKhDJviiYEEZY',
 'PENGU':'2zMMhcVQEXDtdE6vsFS7S7D5oUodfJHE8vd1gnBouauv','BONK':'DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263',
 'USELESS':'Dz9mQ9NzkBcCsuGPFJ3r1bS4wgqKMHBPiVuniW8Mbonk','WIF':'EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm',
 'FARTCOIN':'9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump','BAN':'9PR7nCP9DpcUotnDPVLUBUZKu5WAYkwrCUx9wDnSpump',
 'MELANIA':'FUAfBo2jgks6gB4Z4LfZkqSZgzNucisEHqnNebaRxM1P','NEET':'Ce2gx9KGXJ6C9Mp5b5x1sn9Mg87JwEbrQby4Zqo3pump',
 'BOME':'ukHH6c7mMyiWCf1b9pnWe25TSpkDDt3H5pQZgZ74J82','BIRB':'G7vQWurMkMMm2dU3iZpXYFTHT9Biio4F4gZCrwFpKNwG',
 'MEW':'MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5','MOODENG':'ED5nyyWEzpPPiWimP8vYm7sD7TD3LAt3Q3gRTWHzPJBY',
 'ZEREBRO':'8x5VqbHA8D7NkD52uNuS5nnt3PwA8pLD34ymskeSo2Wn','POPCAT':'7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr',
 'TROLL':'5UUH9RTDiSpq6HKS6bp4NdU9PNJpXRXuiw6ShBTBhgH2','ZCAT':'HcRLc9VDgjLeK154xDawfb1dmVJ98DoSqcwTHGqiDeJR',
 'TDCCP':'Hg8bKz4mvs8KNj9zew1cEF9tDw1x2GViB4RFZjVEmfrD','PNUT':'2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump',
 'GIGA':'63LfDmNb3MQ8mw9MtZ2To9bEA2M71kZUUGq5tiJxcqj9','PIPPIN':'Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump',
 'THEROS':'2UfBjNeDwzZsoUnr3hNKF4vkzAgiGmBNYCAxLq72cPa2','CWIF':'7atgF8KQo4wJrD5ATGX7t1V2zVvykPJbFfNeVf1icFv1',
 'GOAT':'CzLSujWBLFsSjncfkh59rUFqvafWcY5tzedWJSuypump','SI':'DEW9dSN6QpWyNthphCpMmAbZP1Q4cEKR9xQXAri98WDP',
 'FARTBOY':'y1AZt42vceCmStjW4zetK3VoNarC1VxJ5iDjpiupump'}
WSOL='So11111111111111111111111111111111111111112'
DOLLARS={'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v','Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB'}
HEAD=100; KEEP=300                 # "first 100 buyers" is the headline; 300 are kept so followed wallets can be matched wider
MAX_PAGES=60; MAX_CREDITS=15000    # per coin / for the whole run
MIN_SOL=0.01; MIN_USD=1.0          # below this it is a fee, rent or dust, not a buy

class Refused(Exception): pass

def rpc(method, params, key, tries=6):
    body=json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}).encode(); why='?'
    for n in range(tries):
        try:
            q=urllib.request.Request('https://mainnet.helius-rpc.com/?api-key='+key,data=body,headers={'Content-Type':'application/json','User-Agent':'meme-radar'})
            with urllib.request.urlopen(q,timeout=60) as r: j=json.load(r)
        except urllib.error.HTTPError as e:           # never print the address: it holds the key
            try: j=json.loads(e.read())
            except Exception: j={}
            why='http %d %s'%(e.code,str((j.get('error') or {}).get('message') if isinstance(j.get('error'),dict) else j.get('error'))[:160])
            if e.code in (401,403): raise Refused(why.replace(key,'KEY'))
        except Exception as e: why=type(e).__name__
        else:
            if 'result' in j: return j['result']
            why=str(j.get('error'))[:200]
            if '-32601' in why or 'plan' in why.lower(): raise Refused(why.replace(key,'KEY'))
        time.sleep(min(30,2**n))
    raise RuntimeError(why.replace(key,'KEY'))

def buys(t, mint):
    """[(wallet, tokens, sol, usd)] for signers who gained the coin and paid for it. Airdrops, transfers and sales give nothing."""
    m=t.get('meta') or {}; msg=(t.get('transaction') or {}).get('message') or {}
    if m.get('err') is not None: return []
    keys=[k if isinstance(k,str) else k.get('pubkey') for k in msg.get('accountKeys') or []]
    signers=keys[:(msg.get('header') or {}).get('numRequiredSignatures') or 1]; d={}
    for sign,side in ((-1,'preTokenBalances'),(1,'postTokenBalances')):
        for b in m.get(side) or []:
            o=d.setdefault(b.get('owner'),{}); a=b.get('uiTokenAmount') or {}
            o[b['mint']]=o.get(b['mint'],0)+sign*int(a.get('amount') or 0)/10**(a.get('decimals') or 0)
    out=[]
    for i,w in enumerate(signers):
        x=d.get(w) or {}
        if x.get(mint,0)<=0: continue
        try: sol=(m['preBalances'][i]-m['postBalances'][i]-(m.get('fee') or 0)*(i==0))/1e9
        except (KeyError,IndexError): continue
        sol-=x.get(WSOL,0); usd=-sum(x.get(k,0) for k in DOLLARS)
        other=any(v<0 for k,v in x.items() if k not in DOLLARS and k not in (WSOL,mint))
        if sol>=MIN_SOL or usd>=MIN_USD or other: out.append((w,x[mint],round(max(sol,0),4),round(max(usd,0),2)))
    return out

def first_buyers(mint, page, budget, keep=KEEP, max_pages=MAX_PAGES):
    """Oldest transactions first until `keep` different buyers are known. page(cursor) -> (transactions, next cursor)."""
    seen={}; r={'buyers':[],'creator':None,'created':None,'pages':0,'txs':0,'end':'limit'}; cur=None; first=None
    while r['pages']<max_pages:
        if not budget(): r['end']='credits'; break
        txs,cur=page(mint,cur); r['pages']+=1
        for t in txs:
            r['txs']+=1
            if r['creator'] is None:
                k=((t.get('transaction') or {}).get('message') or {}).get('accountKeys') or [None]
                r['creator']=k[0] if isinstance(k[0],(str,type(None))) else k[0].get('pubkey'); r['created']=t.get('blockTime')
            for w,n,sol,usd in buys(t,mint):
                if w in seen: continue
                if first is None: first=t.get('slot')
                seen[w]=1; r['buyers'].append({'n':len(seen),'w':w,'t':t.get('blockTime'),'slot':t.get('slot'),'sol':sol,'usd':usd,'tokens':n,
                                               'launch_block':t.get('slot')==first,'creator':w==r['creator']})
        if len(seen)>=keep: r['end']='full'; break
        if not cur or not txs: r['end']='history_end'; break
    r['buyers']=r['buyers'][:keep]; return r

def repeats(coins, head=HEAD):
    d={}
    for c,r in coins.items():
        for b in r.get('buyers') or []:
            if b['n']<=head: d.setdefault(b['w'],[]).append((c,b['n']))
    return sorted(([w,x] for w,x in d.items() if len(x)>1),key=lambda y:(-len(y[1]),min(n for _,n in y[1])))

def main():
    key=os.environ.get('HELIUS_API_KEY','').strip()
    if not key: sys.exit('HELIUS_API_KEY is missing')
    used=[0]
    def page(mint,cur):
        used[0]+=10; time.sleep(0.6)
        p={'transactionDetails':'full','encoding':'json','maxSupportedTransactionVersion':1,'commitment':'finalized','sortOrder':'asc','limit':100,'filters':{'status':'succeeded'}}
        if cur: p['paginationToken']=cur
        x=rpc('getTransactionsForAddress',[mint,p],key); return x.get('data') or [],x.get('paginationToken')
    out={'at':int(time.time()),'coins':{}}
    for c,m in COINS.items():
        try: r=first_buyers(m,page,lambda:used[0]+10<=MAX_CREDITS)
        except Refused as e: print('Helius refused:',e); sys.exit(1)
        except Exception as e: r={'buyers':[],'end':'error','error':str(e)[:200]}
        r['mint']=m; out['coins'][c]=r
        print('%-9s buyers %3d  transactions %5d  pages %2d  %s %s'%(c,len(r['buyers']),r.get('txs',0),r.get('pages',0),r['end'],r.get('error','')),flush=True)
    out['credits']=used[0]; out['repeats']=repeats(out['coins'])
    print('credits',used[0],'| wallets in 2+ coins:',len(out['repeats']))
    os.makedirs('out',exist_ok=True); json.dump(out,open('out/early-buyers.json','w'))
if __name__=='__main__': main()
