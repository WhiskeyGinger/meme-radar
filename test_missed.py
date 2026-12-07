import unittest, datetime as dt, missed as MS
T0=dt.datetime(2026,12,7,12,tzinfo=dt.timezone.utc)
P={'mint':'M1','pool':'P1','symbol':'FROG','price':1.0,'liq':5000}
CHECKS=[('LP locked',False),('Mint off',True),('Top10 < 30%',False)]
def pools(payload): return payload
class Fetch:
    def __init__(s): s.price=1.0; s.calls=0
    def __call__(s,url): s.calls+=1; return [{'pool':'P1','price':s.price}]

class Missed(unittest.TestCase):
    def setUp(self): self.s={}; MS.record(self.s,P,70,CHECKS,T0); self.f=Fetch()
    def at(self,h,price):
        self.f.price=price; return MS.follow(self.s,T0+dt.timedelta(hours=h),self.f,pools,'gt/')
    def test_recorded_once_with_failed_checks(self):
        self.assertFalse(MS.record(self.s,P,80,CHECKS,T0))
        self.assertEqual(self.s['missed']['M1']['failed'],['LP locked','Top10 < 30%'])
    def test_runner(self):
        self.at(1,1.5); self.at(3,2.4); self.at(6,1.2); self.at(24,0.8)
        v=self.s['missed']['M1']; self.assertEqual(v['outcome'],'ran'); self.assertEqual(v['marks'],{'1':1.5,'6':1.2,'24':0.8}); self.assertEqual(v['peak'],2.4)
    def test_collapsed_and_flat(self):
        self.at(24,0.05); self.assertEqual(self.s['missed']['M1']['outcome'],'collapsed')
        s={}; MS.record(s,P,70,CHECKS,T0); self.f.price=0.9; MS.follow(s,T0+dt.timedelta(hours=25),self.f,pools,'gt/'); self.assertEqual(s['missed']['M1']['outcome'],'flat')
    def test_follow_is_rate_limited(self):
        self.at(1,1.1); self.at(1.05,1.1); self.assertEqual(self.f.calls,1)
    def test_price_error_never_raises(self):
        def boom(u): raise OSError('down')
        self.assertEqual(MS.follow(self.s,T0+dt.timedelta(hours=1),boom,pools,'gt/'),0)
    def test_no_price_ever_finishes_unknown(self):
        def none(u): return []
        MS.follow(self.s,T0+dt.timedelta(hours=31),none,pools,'gt/'); self.assertEqual(self.s['missed']['M1']['outcome'],'unknown')
    def test_summary_by_check(self):
        self.at(24,3.0); out=MS.summary(self.s)
        self.assertEqual(out['total']['ran'],1); self.assertEqual(out['by_check']['LP locked']['ran'],1)
    def test_prune(self):
        MS.prune(self.s,T0+dt.timedelta(days=31)); self.assertEqual(self.s['missed'],{})
    def test_cap(self):
        s={}
        for i in range(MS.MAX_OPEN+5): MS.record(s,dict(P,mint='M%d'%i,pool='P%d'%i),70,CHECKS,T0+dt.timedelta(seconds=i))
        self.assertEqual(sum(v['outcome'] is None for v in s['missed'].values()),MS.MAX_OPEN)

if __name__=='__main__': unittest.main()
