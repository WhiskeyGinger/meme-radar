import unittest, json, tempfile, datetime as dt
from pathlib import Path
import os
os.environ['NO_SLEEP']='1'
import copybot as C, botsim as B, smart_feed as F, radar as R
from test_smart_feed import tx
F.FOLLOW_URL=''

NOW=dt.datetime(2026,12,9,18,0,tzinfo=dt.timezone.utc)
L='LEADERwallet11111111111111111111111111111'
M='Co1nMint1111111111111111111111111111pump'

def jup(rate_in=1000, rate_back=0.00095, fail=(), impact=0.01):
    """Fake quote(in, out, amount): rate_in tokens per USDC raw unit; rate_back USDC raw per token raw unit."""
    calls=[]
    def q(i, o, amt):
        calls.append((i,o));
        if (i,o) in fail: raise ValueError('no route')
        return (int(amt*rate_in), impact) if i==B.USDC else (int(amt*q.back), impact)
    q.back=rate_back; q.calls=calls
    return q

def search(pairs):
    return lambda url: {'pairs':pairs}

def pair(mint, sym, mc, born):
    return {'chainId':'solana','baseToken':{'address':mint,'symbol':sym},'marketCap':mc,'pairCreatedAt':born}

class CopyBot(unittest.TestCase):
    def setUp(self):
        C.ON=True; C.PAUSED=False; self.posts=[]
    def post(self, p): self.posts.append(p)
    def swap(self, s, side='BUY', sol=2.0, lag=3.0, now=NOW, q=None, holders=lambda m: [], srch=None, w=L):
        return C.on_swap(s,w,'Cupsey',side,M,sol,now.isoformat(),'FROG',lag,now,{L},post=self.post,quote=q or jup(),
                         holders=holders,search=srch or search([pair(M,'FROG',50_000,1)]),log=lambda *a: None)

    def test_buy_then_take_profit(self):
        s={}; q=jup()
        self.assertEqual(self.swap(s,q=q),'bought')
        p=s['copy']['pos'][M]; self.assertEqual(p['tokens'],10_000_000_000); self.assertEqual(p['vamp'],'original')
        self.assertEqual(self.posts[0]['embeds'][0]['title'],'🪞 Would COPY BUY $FROG')
        q.back=0.0016                                                                # price up 60%
        self.assertEqual(C.check(s,NOW+dt.timedelta(minutes=1),post=self.post,quote=q,log=lambda *a: None),[M])
        d=s['copy']['done'][0]; self.assertEqual(d['reason'],'take_profit'); self.assertEqual(d['pnl'],round(16-10-2*C.FEE,2))
        self.assertIn('take profit',self.posts[-1]['embeds'][0]['title'])
        self.assertEqual(self.swap(s,q=q,now=NOW+dt.timedelta(hours=2)),'cooldown')  # same coin again too soon

    def test_leader_sell_closes_and_others_dont(self):
        s={}; q=jup(); self.swap(s,q=q)
        self.assertEqual(C.on_swap(s,'OTHER','x','SELL',M,1,NOW.isoformat(),'FROG',1,NOW,{L},quote=q,log=lambda *a: None),'ignored')
        q.back=0.0009; self.assertEqual(self.swap(s,side='SELL',q=q),'leader_sold'); self.assertEqual(s['copy']['pos'],{})

    def test_stop_loss_time_limit_and_unsellable(self):
        s={}; q=jup(); self.swap(s,q=q); q.back=0.0006
        C.check(s,NOW+dt.timedelta(minutes=1),quote=q,log=lambda *a: None); self.assertEqual(s['copy']['done'][-1]['reason'],'stop_loss')
        s={}; q=jup(); self.swap(s,q=q)
        C.check(s,NOW+dt.timedelta(hours=24,minutes=1),quote=q,log=lambda *a: None); self.assertEqual(s['copy']['done'][-1]['reason'],'time_limit')
        s={}; q=jup(); self.swap(s,q=q); dead=jup(fail={(M,B.USDC)})
        for i in range(10): C.check(s,NOW+dt.timedelta(minutes=1+i),quote=dead,log=lambda *a: None)
        d=s['copy']['done'][-1]; self.assertEqual((d['reason'],d['pnl']),('unsellable',round(-10-2*C.FEE,2)))

    def test_safety_skips(self):
        s={}; self.assertEqual(self.swap(s,holders=lambda m: [['RUGGER',3.1]]),'flagged')
        self.assertIn('Rug Intel',self.posts[-1]['embeds'][0]['description'])
        s={}; self.assertEqual(self.swap(s,srch=search([pair(M,'FROG',50_000,5),pair('OLD','FROG',900_000,1)])),'copycat')
        s={}; self.assertEqual(self.swap(s,srch=search([pair('A','FROG',40_000,9),pair('B','FROG',30_000,9)])),'crowded')
        s={}; self.assertEqual(self.swap(s,q=jup(fail={(B.USDC,M)})),'no_quote')
        s={}; self.assertEqual(self.swap(s,q=jup(fail={(M,B.USDC)})),'unsellable')
        s={}; self.assertEqual(self.swap(s,q=jup(impact=0.09)),'impact')
        s={}; self.assertEqual(self.swap(s,q=jup(rate_back=0.0008)),'roundtrip')
        self.assertEqual(s['copy']['pos'],{})

    def test_lookup_failures_dont_block(self):
        def boom(x): raise OSError('down')
        s={}; self.assertEqual(self.swap(s,holders=boom,srch=boom),'bought')
        p=s['copy']['pos'][M]; self.assertIn('holders_error',p); self.assertIn('vamp_error',p)
        self.assertIn('not checked',self.posts[0]['embeds'][0]['description'])

    def test_limits(self):
        s={}; self.assertEqual(self.swap(s,sol=0.1),'small'); self.assertEqual(self.swap(s,lag=500),'stale')
        self.assertEqual(self.swap(s,w='NOTFOLLOWED'),'ignored'); self.assertEqual(self.posts,[])   # quiet skips aren't posted
        C.PAUSED=True; self.assertEqual(self.swap(s),'paused'); C.PAUSED=False
        c=C.state(s)
        for i in range(C.MAX_OPEN): c['pos']['X%d'%i]={}
        self.assertEqual(self.swap(s),'max_open'); c['pos']={}
        c['done']=[{'pnl':-31.0,'closed':(NOW-dt.timedelta(hours=3)).isoformat()}]
        self.assertEqual(self.swap(s),'daily_loss')
        c['done'][0]['closed']=(NOW-dt.timedelta(hours=25)).isoformat(); self.assertEqual(self.swap(s),'bought')
        self.assertEqual(self.swap(s),'holding')
        C.ON=False; self.assertEqual(self.swap({}),'off')

    def test_report_and_board(self):
        s={}; q=jup(); self.swap(s,q=q); q.back=0.0016; C.check(s,NOW+dt.timedelta(minutes=1),quote=q,log=lambda *a: None)
        self.swap(s,sol=0.1); r=C.report(s)
        self.assertEqual((r['finished'],r['wins'],r['exits']['take_profit'],r['skips']['small'],r['by_leader']['Cupsey']['trades']),(1,1,1,1,1))
        self.assertTrue(r['dry_run_only'])
        b=C.board_embed(s,NOW); v=b['fields'][0]['value']; self.assertLessEqual(len(v),1024)
        self.assertIn('Cupsey',v); self.assertIn('🟢 watching',v)
        C.PAUSED=True; self.assertIn('PAUSED',C.board_embed(s,NOW)['fields'][0]['value'])
        self.assertIn('copy_bot',json.dumps(R.summary({**R.load(Path(tempfile.mkdtemp(),'x.json')),**s})))

    def test_dry_run_only(self):
        src=Path(C.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','/swap/v1/swap','swap-instructions','wallet_key'):
            self.assertNotIn(word,src)

class FeedHook(unittest.TestCase):
    """smart_feed.tick hands every followed swap to on_swap, and /copybot stop in followed.json pauses the bot."""
    def test_on_swap_gets_every_swap(self):
        path=Path(tempfile.mkdtemp(),'smart.json'); path.write_text(json.dumps({'smart':[L],'watch':[]}))
        sigs={L:[{'signature':'a','blockTime':NOW.timestamp()}]}; txs={}
        call=lambda m,p: sigs[p[0]] if m=='getSignaturesForAddress' else txs.get(p[0])
        s={}; got=[]
        run=lambda now: F.tick(s,now,lambda p: True,symbol_of=lambda m: 'FROG',call=call,path=path,log=lambda *a: None,force=True,
                               on_swap=lambda *a: got.append(a))
        run(NOW); sigs[L]=[{'signature':'b','blockTime':NOW.timestamp()}]+sigs[L]; txs['b']=tx(-1.5,M,100,w=L)
        run(NOW+dt.timedelta(minutes=1))
        self.assertEqual(got[0][:5],(L,'smart','BUY',M,1.5))
    def test_pause_flag_from_follow_list(self):
        s={}; F.FOLLOW_URL='https://x/followed.json'
        class Resp:
            def __init__(self, d): self.d=d
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self): return json.dumps(self.d).encode()
        try:
            F.refresh_follow(s,opener=lambda r,timeout=0: Resp({'add':{},'removed':{},'copybot':{'paused':True}}),log=lambda *a: None)
            self.assertTrue(F.copybot_paused(s))
            F.refresh_follow(s,opener=lambda r,timeout=0: (_ for _ in ()).throw(OSError()),log=lambda *a: None)
            self.assertTrue(F.copybot_paused(s))                                     # list unreadable: keep the last switch
            F.refresh_follow(s,opener=lambda r,timeout=0: Resp({'add':{},'removed':{}}),log=lambda *a: None)
            self.assertFalse(F.copybot_paused(s))
        finally: F.FOLLOW_URL=''

if __name__=='__main__': unittest.main()
