"""Silent paper test: only safe graduates whose first score is 60-69 (owner OK 2026-12-28)."""
import os, unittest
os.environ['NO_SLEEP']='1'
import radar as R, test_radar as T, test_graduate_rules as G

class Band(unittest.TestCase):
    go=G.Rules.go
    def setUp(self):
        G.Rules.setUp(self); self.score=[65]
        old=R.grad_score; R.grad_score=lambda *a: (self.score[0],{},1.1); self.addCleanup(setattr,R,'grad_score',old)
    def band(self,s): return [t for t in s['trades'] if R.strategy_of(t)=='band']
    def test_60s_get_one_silent_trade_and_the_call_is_untouched(self):
        s,n,sent=self.go([G.pair()]); self.assertEqual((n,len(sent),len(self.mem)),(1,1,1)); b=self.band(s)
        self.assertEqual([(t['practice'],t['score']) for t in b],[(True,65)]); self.assertEqual(len([t for t in s['trades'] if R.strategy_of(t)=='graduate']),1)
    def test_blocked_by_the_rules_still_counts_in_the_test(self):
        s,n,sent=self.go([G.pair(x=False)]); self.assertEqual((n,sent,self.mem,len(self.band(s))),(0,[],[],1))
    def test_other_scores_are_not_bought(self):
        for sc,want in ((59,0),(60,1),(69,1),(70,0),(88,0)): self.score=[sc]; self.assertEqual(len(self.band(self.go([G.pair()])[0])),want,sc)
    def test_first_score_decides_and_only_once(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'G','price':1.0}; v={}; f=lambda u: (_ for _ in ()).throw(OSError())
        old=R.open_practice; R.open_practice=lambda s,p,n,f,c,score_=None,strategy='radar': R.open_trade(s,p,T.NOW,practice=True,score_=score_,strategy=strategy); self.addCleanup(setattr,R,'open_practice',old)
        self.assertIsNone(R.band_practice(s,p,v,T.NOW,f,None,82)); self.assertIsNone(R.band_practice(s,p,v,T.NOW,f,None,65)); self.assertIsNotNone(R.band_practice(s,p,{},T.NOW,f,None,65)); self.assertIsNone(R.band_practice(s,p,{},T.NOW,f,None,65))
    def test_a_broken_test_never_stops_a_call(self):
        old=R.band_practice; R.band_practice=lambda *a: 1/0; self.addCleanup(setattr,R,'band_practice',old); self.assertEqual(self.go([G.pair()])[1],1)
    def test_verdict(self):
        def rep(rets):
            s={'trades':[]}
            for i,x in enumerate(rets): t=R.open_trade(s,{'mint':'M%d'%i,'pool':'P','symbol':'G','price':1.0},T.NOW,practice=True,strategy='band'); R._close(t,1+x,T.NOW,'x')
            return R.band_report(s)
        self.assertEqual(R.band_report({'trades':[]})['verdict'],'early'); self.assertEqual(rep([.3]*99)['verdict'],'early'); self.assertEqual(rep([.3]*100)['verdict'],'passes')
        self.assertEqual(rep([-.1]*97+[9]*3)['verdict'],'fails'); self.assertEqual(rep([.5]*60+[-.2]*40)['verdict'],'fails')
        self.assertIn('score_60s_test',R.summary({'trades':[]}))
if __name__=='__main__': unittest.main()
