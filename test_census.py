import unittest, datetime as dt, tempfile, os, json
import census as C
T0=dt.datetime(2026,12,7,12,tzinfo=dt.timezone.utc)
def at(h): return T0+dt.timedelta(hours=h)
def coin(m, price=1.0, liq=5000): return {'mint':m,'pool':'P'+m,'symbol':m,'price':price,'liq':liq,'mcap':50000,'born':T0,'dex':'pumpswap'}
def pair(m, price, liq=5000):
    return {'baseToken':{'address':m},'priceUsd':str(price),'liquidity':{'usd':liq},'marketCap':price*1e6,'volume':{'h1':100,'h24':900},
            'txns':{'h1':{'buys':10,'sells':4}},'info':{'socials':[{'type':'twitter','url':'x'}],'websites':[{'url':'w'}]}}
class Dex:
    def __init__(s): s.px={}; s.calls=[]
    def __call__(s,url): s.calls.append(url); ms=url.rsplit('/',1)[1].split(','); return [pair(m,s.px[m]) for m in ms if m in s.px]

class Census(unittest.TestCase):
    def setUp(self): self.c={'coins':{}}; self.d=Dex()
    def test_every_coin_logged_once_only_big_ones_followed(self):
        n=C.see(self.c,[coin('A'),coin('B',liq=10)],T0,follow=lambda p:p['liq']>=1000)
        self.assertEqual(n,2); self.assertEqual(C.see(self.c,[coin('A')],at(1)),0)
        self.assertTrue(self.c['coins']['A']['follow']); self.assertNotIn('follow',self.c['coins']['B'])
    def test_marks_peak_and_outcome(self):
        C.see(self.c,[coin('A')],T0,follow=lambda p:True)
        for h,p in ((0.25,1.5),(0.5,3.0),(1,2.2),(2,1.2),(4,1.0),(6,1.0),(12,0.9),(24.1,0.8)):
            self.d.px['A']=p; C.follow(self.c,at(h),self.d,log=lambda *a:None)
        v=self.c['coins']['A']; self.assertEqual(v['peak'],3.0); self.assertEqual(v['outcome'],'2x')
        self.assertEqual(v['marks']['1']['price'],2.2); self.assertTrue(v['marks']['1']['x'])
    def test_tenx_and_collapse(self):
        C.see(self.c,[coin('A'),coin('B')],T0,follow=lambda p:True)
        self.d.px={'A':12.0,'B':0.05}; C.follow(self.c,at(24.5),self.d,log=lambda *a:None)
        self.assertEqual((self.c['coins']['A']['outcome'],self.c['coins']['B']['outcome']),('10x','collapsed'))
    def test_nothing_due_means_no_call(self):
        C.see(self.c,[coin('A')],T0,follow=lambda p:True); C.follow(self.c,at(0.1),self.d,log=lambda *a:None); self.assertEqual(self.d.calls,[])
    def test_call_cap_and_batching(self):
        C.see(self.c,[coin('M%d'%i) for i in range(200)],T0,follow=lambda p:True)
        C.follow(self.c,at(0.3),self.d,log=lambda *a:None,calls=2); self.assertEqual(len(self.d.calls),2)
        self.assertTrue(all(len(u.rsplit('/',1)[1].split(','))<=30 for u in self.d.calls))
    def test_error_never_raises(self):
        C.see(self.c,[coin('A')],T0,follow=lambda p:True)
        def boom(u): raise OSError('x')
        self.assertEqual(C.follow(self.c,at(1),boom,log=lambda *a:None),0)
    def test_save_prunes_and_roundtrips(self):
        C.see(self.c,[coin('A'),coin('B')],T0,follow=lambda p:p['mint']=='A')
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,'c.json'); C.save(self.c,at(24*5),p); self.assertEqual(set(C.load(p)['coins']),{'A'})
            C.save(self.c,at(24*15),p); self.assertEqual(C.load(p)['coins'],{})
    def test_summary(self):
        C.see(self.c,[coin('A')],T0,follow=lambda p:True); self.d.px['A']=2.5; C.follow(self.c,at(25),self.d,log=lambda *a:None)
        s=C.summary(self.c); self.assertEqual((s['seen'],s['followed'],s['2x']),(1,1,1))

class RadarHook(unittest.TestCase):
    def test_tests_and_fakes_never_touch_the_census(self):
        import radar as R
        R.census_tick([],[],T0,lambda u:{},print,False); self.assertIsNone(R._CENSUS)

if __name__=='__main__': unittest.main()
