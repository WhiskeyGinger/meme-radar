import unittest, datetime as dt, os
os.environ.setdefault('NO_SLEEP','1')
import radar as R, smart as S
T0=dt.datetime(2026,12,7,12,tzinfo=dt.timezone.utc)
def at(m): return T0+dt.timedelta(minutes=m)
REP={'topHolders':[{'owner':'W2','pct':5}]}
class Fetch:
    def __init__(s): s.price=1.0; s.rc=0
    def __call__(s,url):
        if 'rugcheck' in url: s.rc+=1; return REP
        return {'data':[{'id':'solana_P1','attributes':{'address':'P1','base_token_price_usd':str(s.price)}}]}

class WalletFollow(unittest.TestCase):
    def setUp(self):
        self.s={'wallet_obs':{'M1':{'symbol':'X','pool':'P1','at':T0.isoformat(),'price':1.0,'wallets':[['W1',3,False],['W2',2,False]]}}}
        self.f=Fetch(); self.orig=R.pools; R.pools=lambda payload:[{'pool':'P1','price':float(payload['data'][0]['attributes']['base_token_price_usd'])}]
    def tearDown(self): R.pools=self.orig
    def run_at(self,m,price): self.f.price=price; R.follow_wallet_coins(self.s,at(m),self.f,log=lambda *a:None)
    def test_samples_every_ten_minutes_only(self):
        self.run_at(0,1.0); self.run_at(5,9.0); self.run_at(10,1.5)
        self.assertEqual([p for _,p in self.s['wallet_follow']['M1']['px']],[1.0,1.5])
    def test_short_spike_is_kept_and_peak_since(self):
        for m,p in ((10,1.2),(20,2.6),(30,1.1)): self.run_at(m,p)
        self.assertEqual(R.peak_since(self.s,'M1',T0.isoformat(),24),2.6)
        self.assertIsNone(R.peak_since(self.s,'M1',at(31).isoformat(),24))
    def test_second_snapshot_once_in_window(self):
        self.run_at(40,1.0); self.assertEqual(self.f.rc,0)
        self.run_at(60,1.0); self.run_at(70,1.0); self.assertEqual(self.f.rc,1)
        self.assertEqual(self.s['wallet_follow']['M1']['wallets_1h'],[['W2',5.0,False]])
    def test_stops_after_window(self):
        self.run_at(0,1.0); self.run_at(26*60,1.0); self.assertEqual(len(self.s['wallet_follow']['M1']['px']),1)
    def test_errors_never_raise(self):
        def boom(u): raise OSError('down')
        R.follow_wallet_coins(self.s,at(60),boom,log=lambda *a:None)

class SmartMerge(unittest.TestCase):
    def radar(self):
        return {'wallet_follow':{'M1':{'at':T0.isoformat(),'pool':'P1','px':[[at(20).isoformat(),2.5],[at(30).isoformat(),1.0]],
                                       'wallets_1h':[['W2',5,False]],'at_1h':at(60).isoformat()}}}
    def coin(self): return {'coins':{'M1':{'symbol':'X','pool':'P1','at':T0.isoformat(),'price':1.0,'peak':1.0,'last':1.0,
                                           'wallets':[['W1',3,False],['W2',2,False]],'outcome':None}}}
    def test_spike_between_hourly_reads_makes_a_runner(self):
        s=self.coin(); S.follow(s,at(90),lambda u:(_ for _ in ()).throw(OSError()),lambda *a:None,self.radar())
        self.assertEqual(s['coins']['M1']['outcome'],'win')
    def test_flippers_recorded_and_tallied(self):
        s=self.coin(); S.merge_radar(s,self.radar()); self.assertEqual(s['coins']['M1']['flippers'],['W1'])
        s['coins']['M1']['outcome']='win'; t=S.tally(s)
        self.assertEqual((t['W1']['flips'],t['W2']['flips'],t['W1']['flip_checked']),(1,0,1))
    def test_no_radar_data_changes_nothing(self):
        s=self.coin(); S.merge_radar(s,{}); self.assertNotIn('flippers',s['coins']['M1']); self.assertEqual(s['coins']['M1']['peak'],1.0)

if __name__=='__main__': unittest.main()
