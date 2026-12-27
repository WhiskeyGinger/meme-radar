"""🔎 GMGN test: silent, background, never blocks a trade."""
import io, json, os, unittest, urllib.error
os.environ['NO_SLEEP']='1'
import gmgn as G, radar as R
import test_graduate_rules as TG, test_radar as T

def info(bundler='0',rat='0',sniper='0',trap='0'):       # shape of a live /v1/token/info answer, 2026-12-27
    return {'address':'M','stat':{'top_rat_trader_percentage':rat,'top_bundler_trader_percentage':bundler,'top_entrapment_trader_percentage':trap,
            'top_bot_degen_percentage':'0.2556','fresh_wallet_rate':'0.0268','top70_sniper_hold_rate':sniper}}
RISKY=info('0.62','0.41','0.1','0.2')
class Resp:
    def __init__(self,j): self.b=json.dumps(j).encode()
    def __enter__(self): return self
    def __exit__(self,*a): pass
    def read(self): return self.b
class Base(unittest.TestCase):
    def setUp(self): self.set(KEY='k'*20,ON=True); G._STATE.update(until=0.0,last=0.0)
    def set(self,**kw):
        for k,v in kw.items(): self.addCleanup(setattr,G,k,getattr(G,k)); setattr(G,k,v)
class Numbers(Base):
    def test_flags(self):
        n=G.numbers(RISKY); self.assertEqual(G.flags(n),['bundlers','insiders','entrapment'])   # exactly at the limit is not above it
        self.assertEqual((n['snipers'],n['bots']),(0.1,0.2556)); self.assertEqual(G.flags(G.numbers(info())),[])
    def test_missing_stays_unknown(self):
        n=G.numbers(info(None,'','x',45)); self.assertEqual([n[k] for k in G.FLAGS],[None]*4); self.assertEqual(G.flags(n),[])
        for d in ({},{'stat':None},{'stat':[]}): self.assertEqual(G.read('M',ask=lambda m: d),{'state':'empty'})
class Ask(Base):
    def test_request(self):
        seen=[]; d=G.ask('Mint',opener=lambda r,timeout: seen.append(r) or Resp({'code':0,'data':RISKY})); self.assertEqual(d,RISKY)
        self.assertEqual((seen[0].get_method(),seen[0].get_header('X-apikey')),('GET','k'*20)); self.assertNotIn('k'*20,seen[0].full_url)
        self.assertTrue(seen[0].full_url.startswith('https://openapi.gmgn.ai/v1/token/info?chain=sol&address=Mint&timestamp='))
    def refused(self,code,body,headers={}):
        def op(r,timeout): raise urllib.error.HTTPError('u',code,'x',headers,io.BytesIO(json.dumps(body).encode()))
        with self.assertRaises(G.Refused) as c: G.ask('M',opener=op,now=lambda: 1000)
        return c.exception.code,c.exception.wait
    def test_errors(self):
        self.assertEqual(self.refused(429,{'error':'RATE_LIMIT_BANNED','reset_at':1600}),('RATE_LIMIT_BANNED',605))
        self.assertEqual(self.refused(429,[]),('HTTP_429',300)); self.assertEqual(self.refused(401,{'error':'bad key abc'}),('HTTP_401',21600))
        for j in ({'code':1,'data':{}},[],{'code':0,'data':None}):
            with self.assertRaises(G.Refused): G.ask('M',opener=lambda r,timeout: Resp(j))
    def test_pause_after_refusal(self):
        calls=[]
        def no(m): calls.append(m); raise G.Refused('RATE_LIMIT_BANNED',300)
        self.assertEqual(G.read('A',ask=no,clock=lambda: 1000)['state'],'RATE_LIMIT_BANNED')
        self.assertEqual(G.read('B',ask=no,clock=lambda: 1299)['state'],'paused'); self.assertEqual(calls,['A'])
        self.assertEqual(G.read('C',ask=lambda m: RISKY,clock=lambda: 1301)['state'],'ok')
class Attach(Base):
    def test_off_or_no_key_does_nothing(self):
        for kw in ({'KEY':''},{'KEY':'k','ON':False}):
            self.set(**kw); t={'mint':'M'}; G.attach(t,start=lambda f: self.fail('started')); self.assertEqual(t,{'mint':'M'})
    def test_background_and_never_raises(self):
        jobs=[]; t={'mint':'M'}; G.attach(t,lambda *a: None,start=jobs.append); self.assertEqual(t['gmgn'],{'state':'pending'})
        self.set(ask=lambda m: RISKY); jobs[0](); self.assertEqual((t['gmgn']['state'],len(t['gmgn']['flags'])),('ok',3)); json.dumps(t)
        def bad(f): raise RuntimeError('no threads')
        G.attach(t,start=bad); self.assertEqual(t['gmgn'],{'state':'RuntimeError'})
class InGraduates(TG.Rules):
    """Runs every hard-rule test again with GMGN calling each coin risky: calls must come out the same."""
    def setUp(self):
        super().setUp(); G._STATE.update(until=0.0,last=0.0); real=G.attach
        for k,v in (('KEY','k'*20),('ON',True),('ask',lambda m: RISKY),('attach',lambda t,log=print: real(t,log,start=lambda f: f()))):
            self.addCleanup(setattr,G,k,getattr(G,k)); setattr(G,k,v)
    def test_risky_numbers_are_recorded_but_change_nothing(self):
        s,n,sent=self.go([TG.pair()]); t=s['trades'][0]; self.assertEqual((n,len(sent),len(self.mem)),(1,1,1))
        self.assertEqual((t['gmgn']['state'],t['safety']['would_block']),('ok',[])); self.assertNotIn('gmgn',json.dumps(sent+self.mem,default=str).lower())
        s,n,sent=self.go([TG.pair(x=False)]); self.assertEqual((n,s['trades'][0]['practice'],s['trades'][0]['gmgn']['state']),(0,True,'ok'))
class Report(Base):
    def test_summary_and_ledger(self):
        s={'trades':[]}
        for i,(ret,d) in enumerate(((-.95,RISKY),(.5,info('0.5',None)),(.5,info('0.1')),(-.3,None))):
            t=R.open_trade(s,{'mint':'M%d'%i,'pool':'P','symbol':'G','price':1.0},T.NOW,strategy='graduate')
            t['gmgn']=G.read('M',ask=lambda m: d) if d else {'state':'paused'}; R._close(t,1+ret,T.NOW,'take_profit' if ret>0 else 'stop_loss')
        r=R.summary(s)['gmgn_test']; self.assertEqual((r['finished'],r['no_numbers'],r['rugs'],r['winners'],r['ready']),(3,1,1,2,False))
        f=r['flags']; self.assertEqual((f['bundlers']['flagged'],f['bundlers']['rugs_flagged'],f['bundlers']['winners_flagged']),(2,1,1))
        self.assertEqual((f['insiders']['known'],f['insiders']['flagged']),(2,1)); self.assertEqual(r['averages']['bundlers'],{'rugs':.62,'winners':.3})
        c=R.ledger_csv(s); self.assertIn('bundlers+insiders+entrapment',c); self.assertIn('paused',c)
    def test_old_trades(self): self.assertEqual(R.summary({'trades':[]})['gmgn_test']['finished'],0)
class PaperOnly(unittest.TestCase):
    def test_no_trading(self):
        src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'gmgn.py')).read().lower()
        for w in ('private_key','/trade','/swap','sign(','cooking'): self.assertNotIn(w,src)
if __name__=='__main__': unittest.main()
