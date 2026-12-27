import copy, datetime as dt, unittest
from unittest import mock
import radar as R, smart_feed as SF, squads as SQ
NOW=dt.datetime(2026,12,27,2,tzinfo=dt.timezone.utc)
ALPHA='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
A,B='WalletA','WalletB'
def b58len(a):
    n=0
    for c in a: n=n*58+ALPHA.index(c)
    return len(a)-len(a.lstrip('1'))+(n.bit_length()+7)//8
def tx(w,sol,mint,d):
    pre,post=(0,d) if d>0 else (-d,0)
    bal=lambda v:[{'owner':w,'mint':mint,'uiTokenAmount':{'uiAmount':v}}]
    return {'transaction':{'message':{'accountKeys':[w]}},'meta':{'err':None,'preBalances':[int(100e9)],'postBalances':[int((100+sol)*1e9)],
            'preTokenBalances':bal(pre),'postTokenBalances':bal(post)}}
class Chain:
    """Newest-first signatures per wallet and their transactions; `bad` ones answer null."""
    def __init__(s): s.sigs={A:['a0'],B:['b0']}; s.tx={}; s.bad=set()
    def add(s,w,sig,t): s.sigs[w].insert(0,sig); s.tx[sig]=t
    def __call__(s,method,p):
        if method=='getSignaturesForAddress': return [{'signature':x,'err':None,'blockTime':int(NOW.timestamp())} for x in s.sigs[p[0]]]
        return None if p[0] in s.bad else s.tx[p[0]]

class List(unittest.TestCase):
    def test_bigtittycabal_has_21_valid_unique_wallets(self):
        ws=SQ.SQUADS['BigTittyCabal']; self.assertEqual((len(ws),len(set(ws.values()))),(21,21))
        for a in ws: self.assertEqual(b58len(a),32,a)
    def test_squad_wallets_stay_out_of_the_posting_and_copying_lists(self):
        ws=set(SQ.SQUADS['BigTittyCabal'])
        self.assertFalse(ws&set(SF.hand())); self.assertFalse(ws&set(SF.wallets('/none'))); self.assertFalse(ws&R.copy_leaders())

class Watch(unittest.TestCase):
    def setUp(self):
        p=mock.patch.object(SQ,'SQUADS',{'Test':{A:'Al_pha',B:'Beta'}}); p.start(); self.addCleanup(p.stop)
        self.s={}; self.c=Chain(); self.t=NOW
    def look(self,n=1):
        got=0
        for _ in range(n): got+=SQ.tick(self.s,self.t,self.c,150,lambda *a:None); self.t+=dt.timedelta(seconds=SQ.EVERY)
        return got
    def test_first_look_counts_nothing_old(self):
        self.c.add(A,'a1',tx(A,-1,'M',10)); self.assertEqual(self.look(2),0); self.assertEqual(self.s['squads']['last'],{A:'a1',B:'b0'})
    def test_one_member_at_a_time_and_not_before_due(self):
        self.look(); self.assertEqual(list(self.s['squads']['last']),[A])
        self.t-=dt.timedelta(seconds=SQ.EVERY-1); self.assertEqual(SQ.tick(self.s,self.t,self.c,150),0); self.assertEqual(list(self.s['squads']['last']),[A])
    def test_buy_then_sell_is_a_finished_trade(self):
        self.look(2); self.c.add(A,'a1',tx(A,-1,'M',10)); self.c.add(A,'a2',tx(A,1.5,'M',-10)); self.assertEqual(self.look(2),2)
        r=SF.results(self.s['squads'],A); self.assertEqual((r['closed'],r['wins'],round(r['pnl'],2)),(1,1,0.5))
        self.assertEqual(self.look(2),0)                                 # never counted twice
    def test_a_backlog_is_finished_next_visit(self):
        self.look(2)
        for i in range(SQ.MAX_READ+3): self.c.add(A,'x%d'%i,tx(A,-1,'M%d'%i,10))
        self.assertEqual(self.look(2),SQ.MAX_READ); self.assertEqual(self.look(2),3)
    def test_unreadable_is_retried_then_dropped(self):
        self.look(2); self.c.add(A,'a1',tx(A,-1,'M',10)); self.c.bad.add('a1'); self.c.add(A,'a2',tx(A,-1,'N',10))
        self.assertEqual(self.look(2),0); self.assertEqual(self.s['squads']['last'][A],'a0')
        self.assertEqual(self.look(2*(SF.RETRIES-1)),1); self.assertEqual(self.s['squads']['last'][A],'a2')
    def test_page_shows_shared_coins(self):
        self.look(2); self.assertIn('None yet.',SQ.page(self.s,self.t))
        self.c.add(A,'a1',tx(A,-1,'M',10)); self.c.add(B,'b1',tx(B,-1,'M',10)); self.look(2)
        md=SQ.page(self.s,self.t); self.assertIn('2 members: Al\\_pha, Beta',md); self.assertIn('**2** swaps seen',md)
        self.assertIn('None yet.',SQ.page(copy.deepcopy(self.s),self.t+dt.timedelta(hours=25)))
    def test_rpc_error_never_raises(self):
        def boom(*a): raise OSError('down')
        self.assertEqual(SQ.tick({},NOW,boom,150,lambda *a:None),0)
    def test_radar_look_records_without_posting(self):
        with mock.patch.object(R.SF,'tick'), mock.patch.object(R.CB,'ON',False), mock.patch.object(R.CALLS,'HOOK',''), mock.patch.object(R.PF,'HOOK',''), \
             mock.patch.object(SF,'rpc',self.c), mock.patch.object(R,'deliver') as d:
            R.feed_once(self.s,self.t); self.assertIn(A,self.s['squads']['last']); d.assert_not_called()
            R.feed_once(self.s,self.t+dt.timedelta(minutes=1),only={B}); self.assertNotIn(B,self.s['squads']['last'])   # live alerts skip squads
if __name__=='__main__': unittest.main()
