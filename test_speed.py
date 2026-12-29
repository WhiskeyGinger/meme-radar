import unittest, datetime as dt, tempfile, threading, time, urllib.error
from pathlib import Path
import os
os.environ['NO_SLEEP']='1'
import botsim as B, radar as R
from test_radar import NOW, pool, tok, zero_costs, SAFE
from test_botsim import jup

LAUNCHES={'data':[pool('P%d'%i,'M%d'%i,'FROG',liq=5000) for i in range(6)]+[pool('PX','MX','FROG')],
          'included':[tok('M%d'%i,'FROG') for i in range(6)]+[tok('MX','FROG')]}    # a viral cluster scores high enough to post
def discovery(url):
    if 'new_pools' in url: return LAUNCHES if 'page=1' in url else {'data':[]}
    if 'trending' in url: return {'data':[pool('PX','MX','FROG')],'included':[tok('MX','FROG')]} if url.endswith('base_token') else {'data':[]}
    return None

_HOLD=None
def setUpModule():      # these tests are about everything else: a coin without candles is sent (test_skipgate.py tests the hold)
    global _HOLD; import os; _HOLD=os.environ.get('SKIP_HOLD'); os.environ['SKIP_HOLD']='off'; __import__('radar').SKIP_SEEN.clear(); __import__('radar').GRAD_RULES=False   # test_graduate_rules.py tests the rules
def tearDownModule():
    import os; os.environ.pop('SKIP_HOLD',None); __import__('radar').GRAD_RULES=True

class Pacing(unittest.TestCase):
    def test_pacer_keeps_under_the_limit(self):
        now=[0.0]; slept=[]
        def sleep(x): slept.append(x); now[0]+=x
        p=R.Pacer(3,clock=lambda: now[0],sleep=sleep)
        for _ in range(3): p.wait()
        self.assertEqual(slept,[])                                          # first 3 in a minute: no wait
        now[0]=10; p.wait(); self.assertAlmostEqual(slept[0],50.05)         # 4th waits until the 1st is a minute old
        self.assertAlmostEqual(p.waited,50.05)
    def test_only_geckoterminal_is_paced_and_bot_keeps_its_own_fetcher(self):
        calls=[]; old=(R.GT_PACE,R.get)
        R.GT_PACE=type('P',(),{'wait':lambda self: calls.append(1)})(); R.get=lambda u: u
        try:
            R.paced(R.GT+'trending_pools'); R.paced('https://api.rugcheck.xyz/v1/x')
        finally: R.GT_PACE,R.get=old
        self.assertEqual(calls,[1])
        self.assertIsNone(R._bot(R.paced)); self.assertIsNone(R._bot(R.get))  # live quotes go through botsim's own fetcher (API key)
    def test_pace_drops_on_429_and_climbs_back(self):
        p=R.Pacer(28,clock=lambda:0.0,sleep=lambda x:None,floor=8)
        p.penalize(); self.assertEqual(p.per_min,19)
        for _ in range(5): p.penalize()
        self.assertEqual(p.per_min,8); self.assertEqual(p.low,8)           # never below the floor
        for _ in range(40): p.ok()
        self.assertEqual(p.per_min,9)                                       # +1 after 40 clean answers
        for _ in range(40*30): p.ok()
        self.assertEqual(p.per_min,28)                                      # never above the start
    def test_geckoterminal_429_slows_the_pacer_and_honours_retry_after(self):
        import io
        old=R.GT_PACE; R.GT_PACE=R.Pacer(28,clock=lambda:0.0,sleep=lambda x:None); slept=[]; calls=[0]
        def opener(req,timeout=None):
            calls[0]+=1
            if calls[0]==1: raise urllib.error.HTTPError(req.full_url,429,'slow down',{'Retry-After':'3'},None)
            return io.BytesIO(b'{"ok": 1}')
        try:
            self.assertEqual(R.get(R.GT+'trending_pools',opener=opener,sleep=slept.append),{'ok':1})
            self.assertEqual(slept,[3.0]); self.assertEqual(R.GT_PACE.per_min,19)
            calls[0]=0; R.get('https://api.rugcheck.xyz/v1/x',opener=opener,sleep=slept.append)
            self.assertEqual(R.GT_PACE.per_min,19)                          # other hosts don't touch GeckoTerminal's pace
            self.assertEqual(slept[-1],3.0)
        finally: R.GT_PACE=old
    def test_defaults(self):
        self.assertLessEqual(R.POLL,30); self.assertLess(R.GT_PER_MIN,30)

class SideBySide(unittest.TestCase):
    def test_fetch_all_runs_together_and_keeps_errors(self):
        seen=[]; gate=threading.Barrier(3,timeout=2)
        def f(u):
            gate.wait()                                                     # only passes if 3 lookups are in flight at once
            seen.append(u)
            if u=='bad': raise urllib.error.HTTPError(u,429,'x',None,None)
            return {'u':u}
        got=R.fetch_all(f,['a','b','bad'],workers=3)
        self.assertEqual(got['a'],{'u':'a'}); self.assertIsInstance(got['bad'],urllib.error.HTTPError)
        self.assertEqual(R.fetch_all(lambda u: 1,['x'],workers=3),{'x':1})

class QuoteFirst(unittest.TestCase):
    """2026-12-05: the 🤖 bot is quoted the moment a coin passes its checks, before the Discord post and the paper buy."""
    def setUp(self): zero_costs(self); self.addCleanup(setattr,R,'HOOK',R.HOOK); R.HOOK=''
    def test_buy_quote_comes_before_the_post(self):
        order=[]; q=jup({(B.USDC,'MX'):1000,('MX',B.USDC):0.00095})
        t0=[NOW]; clock=lambda: t0[0]
        def fetch(url):
            if 'quote' in url: order.append('quote'); return q(url)
            if 'new_pools' in url or 'trending' in url: return discovery(url)
            if 'rugcheck' in url: return SAFE
            if url.endswith('/info'): return {'data':{'attributes':{'holders':{'count':1500}}}}
            if 'pools/multi' in url: order.append('paper price'); return {'data':[pool('PX','MX','FROG',px=0.002)],'included':[tok('MX','FROG')]}
            raise AssertionError(url)
        def send(h,p): order.append('post'); t0[0]=NOW+dt.timedelta(seconds=4); return True
        s=R.load(Path(tempfile.mkdtemp(),'s.json'))
        n,_=R.tick(s,NOW,fetch,send,log=lambda *a:None,clock=clock,post=lambda p:'m',edit=lambda m,p:None)
        self.assertEqual(n,1); self.assertEqual(order[:4],['quote','quote','post','paper price'])
        d=s['trades'][0]['dry']
        self.assertEqual((d['at'],d['after_spot_s'],d['lead_s']),(NOW.isoformat(),0.0,4.0))
        self.assertIn('before the Discord post; the paper trade bought 4s later',B.buy_embed(s['trades'][0])['description'])
        row=R.ledger_csv(s).splitlines(); self.assertIn('bot_quote_before_paper_s',row[0])
        self.assertEqual(B.report(s['trades'])['avg_quote_before_paper_s'],4.0)
        self.assertIn('**Speed:**',B.board_embed(s['trades'],NOW)['fields'][0]['value'])
    def test_failed_post_keeps_no_trade(self):
        s=R.load(Path(tempfile.mkdtemp(),'s.json'))
        def fetch(url):
            if 'new_pools' in url or 'trending' in url: return discovery(url)
            if 'rugcheck' in url: return SAFE
            if 'quote' in url: return jup({(B.USDC,'MX'):1000,('MX',B.USDC):0.00095})(url)
            return {'data':[]}
        n,_=R.tick(s,NOW,fetch,lambda h,p: False,log=lambda *a:None,clock=lambda: NOW)
        self.assertEqual((n,s['trades']),(0,[]))
    def test_sell_quote_comes_before_the_sell_post(self):
        P={'mint':'M','pool':'P','symbol':'FROG','price':1.0}; order=[]
        q=jup({(B.USDC,'M'):1.0,('M',B.USDC):0.99})
        def f(url):
            if 'pools/multi' in url: order.append('paper price'); return {'data':[pool('P','M','FROG',px=1.5)],'included':[tok('M','FROG')]}
            order.append('quote'); return q(url)
        s={'trades':[]}; t=R.open_after_post(s,P,NOW,f,lambda: NOW); order.clear()
        later=NOW+dt.timedelta(hours=1); t1=[later]
        def post(p): order.append('post'); t1[0]=later+dt.timedelta(seconds=3); return 'm'
        R.sell_after_post(s,t,1.6,later,f,lambda: t1[0],post,lambda m,p:None)
        self.assertEqual(order,['quote','post','paper price'])
        self.assertEqual((t['dry']['sold_at'],t['dry']['sell_lead_s']),(later.isoformat(),3.0))

class GraduateBudget(unittest.TestCase):
    def test_two_deep_lookups_a_minute(self):
        s={}
        self.assertEqual([R.grad_budget(s,NOW+dt.timedelta(seconds=x)) for x in (0,20,40,61)],[True,True,False,True])

if __name__=='__main__': unittest.main()
