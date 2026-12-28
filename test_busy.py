"""Silent paper test: the owner's graduate rules without the 5,000 trades cap and with 50 buys in 5 minutes (2026-12-28)."""
import os, unittest
os.environ['NO_SLEEP']='1'
import radar as R, test_radar as T, test_graduate_rules as G

BUSY=lambda **k: G.pair(buys=6000,sells=2000,**k)
class Busy(unittest.TestCase):
    go=G.Rules.go; flow=G.SecondLook.flow
    def setUp(self): G.Rules.setUp(self)
    def busy(self,s): return [t for t in s['trades'] if R.strategy_of(t)=='busy']
    def test_busy_coin_is_only_a_silent_trade(self):
        s,n,sent=self.go([BUSY()]); self.assertEqual((n,sent,self.mem),(0,[],[])); b=self.busy(s)
        self.assertEqual([(t['practice'],t['rules']['fails']) for t in b],[(True,['too_busy'])]); self.assertFalse(s['grads']['Gpump'].get('done'))
        self.assertEqual(len([t for t in s['trades'] if R.strategy_of(t)=='graduate']),1)
    def test_which_coins_count(self):
        for d,want in ((G.pair(),1),(G.pair(m5=80),1),(BUSY(m5=80),1),(G.pair(m5=49),0),(BUSY(x=False),0)): self.assertEqual(len(self.busy(self.go([d])[0])),want)
    def test_a_normal_call_is_untouched(self):
        s,n,sent=self.go([G.pair()]); self.assertEqual((n,len(sent),len(self.mem)),(1,1,1))
    def test_later_look_counts_once(self):
        s,got,sent,_=self.flow([(0,BUSY(x=False)),(11,BUSY()),(22,BUSY())]); self.assertEqual((got,sent,len(self.busy(s))),([0,0,0],[],1))
    def test_barkeeps_skip_night_and_switch(self):
        self.assertFalse(R.busy_passes({'fails':[],'barkeep':'skip'})); self.assertFalse(R.busy_passes({'fails':[],'off':True}))
        s,*_=self.flow([(0,BUSY())],quiet=(0,)); self.assertEqual(self.busy(s),[])
        R.BUSY_TEST=False; self.addCleanup(setattr,R,'BUSY_TEST',True); self.assertEqual(self.busy(self.go([BUSY()])[0]),[])
    def test_a_broken_test_never_stops_a_call(self):
        old=R.busy_practice; R.busy_practice=lambda *a: 1/0; self.addCleanup(setattr,R,'busy_practice',old); self.assertEqual(self.go([G.pair()])[1],1)
    def test_report(self):
        s,*_=self.go([BUSY()]); r=R.summary(s); self.assertEqual((r['busy_coins_test']['open'],r['busy_coins_test']['verdict'],r['score_60s_test']['open']),(1,'early',0))
if __name__=='__main__': unittest.main()
