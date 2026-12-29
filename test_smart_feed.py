import unittest, json, tempfile, datetime as dt
from pathlib import Path
import smart_feed as F
F.FOLLOW_URL=''                 # tests never call the live /follow list

NOW=dt.datetime(2026,12,8,9,0,tzinfo=dt.timezone.utc)
W='SMARTwallet1111111111111111111111111111111'

def tx(sol, mint, amt, w=W):
    """A parsed swap: wallet's SOL changes by sol, its balance of mint by amt."""
    pre,post=(0.0,amt) if amt>0 else (-amt,0.0)
    return {'meta':{'err':None,'preBalances':[10_000_000_000],'postBalances':[int(10_000_000_000+sol*1e9)],
                    'preTokenBalances':[{'owner':w,'mint':mint,'uiTokenAmount':{'uiAmount':pre}}],
                    'postTokenBalances':[{'owner':w,'mint':mint,'uiTokenAmount':{'uiAmount':post}}]},
            'transaction':{'message':{'accountKeys':[{'pubkey':w}]}}}

class Feed(unittest.TestCase):
    def setUp(self):
        self.path=Path(tempfile.mkdtemp(),'smart.json')
        self.path.write_text(json.dumps({'smart':[W],'watch':['WATCH'],'detail':{W:{'wins':6,'rugs':1,'flat':2}}}))
        self.sigs={W:[],'WATCH':[]}; self.txs={}
    def call(self, m, p):
        return self.sigs[p[0]] if m=='getSignaturesForAddress' else self.txs.get(p[0])
    def run_(self, s, now):
        sent=[]; F.tick(s,now,lambda p: sent.append(p) or True,symbol_of=lambda m: 'FROG',call=self.call,path=self.path,log=lambda *a: None,force=True)
        return sent

    def test_pinned_wallet_followed_by_name(self):
        ws=F.wallets(self.path); P=next(iter(F.PINNED))
        self.assertEqual(ws[P],'pinned'); self.assertEqual(ws[W],'smart')
        e=F.embed(P,'pinned','BUY','M',1.0,'sig','FROG',NOW.isoformat())
        self.assertIn(F.PINNED[P],e['title']); self.assertIn(F.PINNED[P],e['description'])
        self.assertEqual(F.wallets(Path('/nonexistent.json')),{a:'pinned' for a in F.PINNED})
    def test_swap_parsing(self):
        self.assertEqual(F.swap(tx(-1.5,'M',1000),W)[:3],('BUY','M',1.5))
        self.assertEqual(F.swap(tx(2.0,'M',-1000),W)[:3],('SELL','M',2.0))
        self.assertIsNone(F.swap(tx(-0.01,'M',5),W))                     # dust
        self.assertIsNone(F.swap(tx(-1.0,'M',5,w='OTHER'),W))             # not this wallet's tokens

    def test_follow_list_adds_and_removes(self):
        import io
        P=next(iter(F.PINNED)); U='USERwallet111111111111111111111111111111111'
        body=json.dumps({'add':{U:{'name':'Bigdog','by':'owner'}},'removed':{P:{'by':'owner'}}}).encode()
        old=F.FOLLOW_URL; F.FOLLOW_URL='https://x/followed.json'
        try:
            s={}; F.refresh_follow(s,opener=lambda req,timeout=0: io.BytesIO(body),log=lambda *a: None)
            ws=F.wallets(self.path)
            self.assertEqual(ws[U],'pinned'); self.assertNotIn(P,ws); self.assertEqual(F.pinned()[U],'Bigdog')
            self.assertIn('📌 Bigdog',F.embed(U,'pinned','BUY','M',1.0,'sig','FROG',NOW.isoformat())['title'])
            def boom(req,timeout=0): raise OSError('down')
            F.USER={}; F.refresh_follow(s,opener=boom,log=lambda *a: None)       # can't read it: keep the last list
            self.assertEqual(F.USER,{U:'Bigdog'}); self.assertIn(P,F.REMOVED)
        finally:
            F.FOLLOW_URL=old; F.USER={}; F.REMOVED=set()
    def test_activity_tally_and_skip_reasons(self):
        s={}; self.sigs[W]=[{'signature':'old','blockTime':NOW.timestamp()-600}]; self.run_(s,NOW)
        self.sigs[W]=[{'signature':'s3','blockTime':NOW.timestamp()},{'signature':'s2','blockTime':NOW.timestamp()},
                      {'signature':'s1','blockTime':NOW.timestamp()}]+self.sigs[W]
        self.txs={'s1':tx(-1.0,'M',100),'s2':tx(-0.01,'M',5),'s3':tx(0.0,'M',0)}
        lines=[]; F.tick(s,NOW+dt.timedelta(minutes=61),lambda p: True,symbol_of=lambda m: 'X',call=self.call,path=self.path,log=lambda *a: lines.append(' '.join(map(str,a))),force=True)
        a=s['feed']['activity'][W]
        self.assertEqual((a['tx'],a['swaps']),(3,1)); self.assertEqual(a['skip'],{'dust':1,'no-coin':1})
        self.assertTrue(a['last_at'].startswith('2026-12-08T09:00'))
        self.assertTrue(any('feed activity' in l and '1 swaps' in l for l in lines))
        self.assertEqual(F.why_not(None,W),'failed')

    def test_unreadable_transaction_is_retried_not_lost(self):
        s={}; self.sigs[W]=[{'signature':'old','blockTime':NOW.timestamp()-600}]
        self.run_(s,NOW)
        self.sigs[W]=[{'signature':'t2','blockTime':NOW.timestamp()},{'signature':'t1','blockTime':NOW.timestamp()},self.sigs[W][0]]
        self.txs={'t1':tx(-1.0,'M1',500)}                                   # t2 not readable yet (RPC answers null)
        sent=self.run_(s,NOW+dt.timedelta(minutes=2))
        self.assertEqual(len(sent),1); self.assertEqual(s['feed']['last'][W],'t1')
        self.txs['t2']=tx(2.0,'M1',-500)
        sent=self.run_(s,NOW+dt.timedelta(minutes=4))
        self.assertEqual(len(sent),1); self.assertIn('SELL',sent[0]['embeds'][0]['title']); self.assertEqual(s['feed']['last'][W],'t2')
        self.sigs[W].insert(0,{'signature':'t3','blockTime':NOW.timestamp()})   # never readable: dropped after RETRIES looks
        for i in range(F.RETRIES): self.run_(s,NOW+dt.timedelta(minutes=6+2*i))
        self.assertEqual(s['feed']['last'][W],'t3'); self.assertEqual(s['feed']['tries'],{})
        self.assertIn('5hAgYC8TJCcEZV7LTXAzkTrm7YL29YXyQQJPCNrG84zM',F.PINNED)
        self.assertEqual(F.PINNED['86PFZUBFNXNb9gVRuvB7iB4btDLVgDCGCLw6dkaMaCTc'],'®️ creator')
        self.assertEqual(sorted(n for n in F.PINNED.values() if n.startswith('kryptokingg')),['kryptokingg','kryptokingg #2','kryptokingg #3','kryptokingg #4'])
        for a,n in (('6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2','LJC'),('CyaE1VxvBrahnPWkqm5VsdCvyS2QmNht2UFrKJHga54o','Cented'),
                    ('J6TDXvarvpBdPXTaTU8eJbtso1PUCYKGkVtMKUUY8iEa','Pain')): self.assertEqual(F.PINNED[a],n)
        self.assertEqual(len(F.PINNED),17); self.assertNotIn('JDd3hy3gQn2V982mi1zqhNqUw1GfV2UL6g76STojCJPN',F.PINNED); self.assertTrue(all(32<=len(a)<=44 for a in F.PINNED))

    def test_first_look_posts_nothing_then_new_trades_in_order(self):
        s={}; self.sigs[W]=[{'signature':'old','blockTime':NOW.timestamp()-600}]
        self.assertEqual(self.run_(s,NOW),[])
        self.sigs[W]=[{'signature':'s2','blockTime':NOW.timestamp()},{'signature':'s1','blockTime':NOW.timestamp()-30}]+self.sigs[W]
        self.txs={'s1':tx(-1.0,'M',100),'s2':tx(1.8,'M',-100)}
        sent=self.run_(s,NOW+dt.timedelta(minutes=2))
        self.assertEqual([p['embeds'][0]['title'] for p in sent],['🟢 BUY · $FROG','🔴 SELL · $FROG'])
        self.assertIn('6 runners of 9',json.dumps(sent[0])); self.assertIn('🧠 Smart',sent[0]['embeds'][0]['description'])
        self.assertEqual(self.run_(s,NOW+dt.timedelta(minutes=4)),[])     # nothing new: nothing posted

    def test_waits_between_looks_and_drops_removed_wallets(self):
        s={}; self.sigs[W]=[{'signature':'a'}]; self.run_(s,NOW)
        self.sigs[W]=[{'signature':'b'},{'signature':'a'}]; self.txs={'b':tx(-1.0,'M',10)}
        self.assertEqual(self.run_(s,NOW+dt.timedelta(seconds=10)),[])      # too soon
        self.path.write_text(json.dumps({'smart':[],'watch':[]})); self.run_(s,NOW+dt.timedelta(minutes=5))
        self.assertEqual(s['feed']['last'],{})

    def test_off_without_webhook(self):
        s={}; self.assertEqual(F.tick(s,NOW,lambda p: True,call=lambda *a: 1/0,path=self.path),0); self.assertNotIn('feed',s)

    def test_usdc_paid_trades_count(self):
        # chairman, Dec 20: Pump.fun app, $500 USDC in, coin out, a relayer pays the fee (SOL moves +0.00075)
        buy=stable_tx(0.00075,-500.0,'M',37_000_000); sell=stable_tx(0.0,610.0,'M',-37_000_000)
        self.assertEqual(F.swap(buy,W,60.0)[:2],('BUY','M')); self.assertAlmostEqual(F.swap(buy,W,60.0)[2],500/60,places=3)
        self.assertEqual(F.swap(sell,W,60.0)[:2],('SELL','M')); self.assertEqual(F.paid_with(buy,W),'USDC')
        self.assertIsNone(F.swap(buy,W,0.0)); self.assertEqual(F.why_not(buy,W,0.0),'no-price')   # no price: never guessed
        self.assertIsNone(F.paid_with(tx(-1.0,'M',100),W))
        e=F.embed(W,'smart','BUY','M',8.33,'sig','FROG',NOW.isoformat(),paid='USDC')
        self.assertIn('paid in USDC',e['description'])

    def test_spam_flood_does_not_hide_trades(self):
        # Cupsey, Dec 20: dozens of failed spam transactions a second in front of his real trades
        s={}; self.sigs[W]=[{'signature':'old','blockTime':NOW.timestamp()-600}]; self.run_(s,NOW)
        spam=[{'signature':'spam%d'%i,'err':{'x':1},'blockTime':NOW.timestamp()} for i in range(250)]
        allsigs=spam[:120]+[{'signature':'trade','blockTime':NOW.timestamp()}]+spam[120:]+[{'signature':'old','blockTime':NOW.timestamp()-600}]
        def call(m,p):
            if m!='getSignaturesForAddress': return self.txs.get(p[0])
            before=p[1].get('before'); i=next(j for j,x in enumerate(allsigs) if x['signature']==before)+1 if before else 0
            return allsigs[i:i+p[1]['limit']] if p[0]==W else []
        self.txs={'trade':tx(-2.0,'M',1000)}
        sent=[]; F.tick(s,NOW+dt.timedelta(minutes=1),lambda p: sent.append(p) or True,symbol_of=lambda m: 'FROG',call=call,path=self.path,log=lambda *a: None,force=True)
        self.assertEqual(len(sent),1); self.assertEqual(s['feed']['last'][W],'trade')
        s2={}; F.tick(s2,NOW,lambda p: True,call=call,path=self.path,log=lambda *a: None,force=True)     # first look past spam
        self.assertEqual(s2['feed']['last'][W],'trade')

    def test_results_book_and_board(self):
        f={}; P=next(iter(F.PINNED))
        F.book(f,P,'BUY','A',2.0,1000,'t1'); F.book(f,P,'SELL','A',1.0,500,'t2')
        self.assertEqual(F.results(f,P),{'closed':0,'wins':0,'pnl':0,'open':1})
        F.book(f,P,'SELL','A',2.5,500,'t3')                                    # sold out: +1.5 SOL win
        F.book(f,P,'BUY','B',1.0,100,'t4'); F.book(f,P,'SELL','B',0.4,100,'t5')  # −0.6 SOL loss
        F.book(f,P,'SELL','C',3.0,100,'t6')                                    # sold a coin bought before we watched: ignored
        x=F.results(f,P); self.assertEqual((x['closed'],x['wins'],x['open']),(2,1,0)); self.assertAlmostEqual(x['pnl'],0.9)
        e=F.results_embed({'feed':f},NOW)
        self.assertIn('**%s** · 2 trades · 1 wins (50%%) · +0.90 SOL'%F.PINNED[P],e['description'])

class ResultsBoard(unittest.TestCase):
    def test_posted_once_then_edited_only_on_change(self):
        import radar as R
        s={}; P=next(iter(F.PINNED)); posts=[]; edits=[]
        post=lambda h,p: posts.append(p) or 'm1'; edit=lambda h,m,p: edits.append((m,p)) or True
        self.assertEqual(R.update_results_board(s,NOW,hook='h',post=post,edit=edit),'posted')
        self.assertEqual(R.update_results_board(s,NOW,hook='h',post=post,edit=edit),'unchanged')
        F.book(s['feed'],P,'BUY','A',1.0,10,'t'); F.book(s['feed'],P,'SELL','A',2.0,10,'t2')
        self.assertEqual(R.update_results_board(s,NOW,hook='h',post=post,edit=edit),'edited')
        self.assertEqual((len(posts),edits[0][0]),(1,'m1'))
        self.assertEqual(R.update_results_board(s,NOW,hook='',post=post,edit=edit),'no_webhook')

def stable_tx(sol, usd, mint, amt, w=W, stable='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'):
    t=tx(sol,mint,amt,w)
    t['meta']['preTokenBalances'].append({'owner':w,'mint':stable,'uiTokenAmount':{'uiAmount':1000.0}})
    t['meta']['postTokenBalances'].append({'owner':w,'mint':stable,'uiTokenAmount':{'uiAmount':1000.0+usd}})
    return t

F.SOL_USD[:]=[60.0,1e18]        # tests never read the live SOL price

if __name__=='__main__': unittest.main()
