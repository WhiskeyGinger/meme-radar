import unittest, datetime as dt, tempfile
from pathlib import Path
import os
os.environ['NO_SLEEP']='1'
import radar as R

NOW=dt.datetime(2026,11,28,18,0,tzinfo=dt.timezone.utc)
def pool(addr,mint,sym,liq=120000,vol=600000,buys=900,sells=400,buyers=700,age_h=2,px=0.001):
    return {'id':'solana_'+addr,'type':'pool','attributes':{'address':addr,'name':sym+' / SOL','base_token_price_usd':str(px),'reserve_in_usd':str(liq),
            'market_cap_usd':'900000','pool_created_at':(NOW-dt.timedelta(hours=age_h)).isoformat(),'volume_usd':{'h1':str(vol)},
            'transactions':{'h1':{'buys':buys,'sells':sells,'buyers':buyers}},'price_change_percentage':{'h1':'40'}},
            'relationships':{'base_token':{'data':{'id':'solana_'+mint,'type':'token'}}}}
def tok(mint,sym): return {'id':'solana_'+mint,'type':'token','attributes':{'symbol':sym,'name':sym.title()}}
SAFE={'risks':[{'name':'Mutable metadata','level':'warn'}],'score':101,'lpLockedPct':100}

class Radar(unittest.TestCase):
    def test_pools_and_safety(self):
        ps=R.pools({'data':[pool('P1','M1','FROG')],'included':[tok('M1','FROG')]})
        self.assertEqual((ps[0]['mint'],ps[0]['symbol'],ps[0]['liq'],ps[0]['buyers']),('M1','FROG',120000.0,700))
        ok,checks,h=R.safety(SAFE); self.assertTrue(ok); self.assertIn(('Top holders spread out',True),checks)
        self.assertFalse(R.safety(dict(SAFE,risks=[{'name':'Mint Authority still enabled','level':'danger'}]))[0])
        self.assertFalse(R.safety(dict(SAFE,risks=[{'name':'Freeze Authority still enabled','level':'danger'}]))[0])
        self.assertFalse(R.safety(dict(SAFE,lpLockedPct=10))[0])
        self.assertFalse(R.safety(dict(SAFE,risks=[{'name':'Top 10 holders high ownership','level':'danger'}]))[0])
        R.ALLOW_CURVE=True
        try: self.assertTrue(R.safety(dict(SAFE,risks=[{'name':'Single holder ownership','level':'danger'}]),curve=True)[0])   # that's the curve account
        finally: R.ALLOW_CURVE=False
    def test_bonding_curve_coins_count(self):
        p=R.pools({'data':[pool('PC','MC','OKO',liq=0)],'included':[tok('MC','OKO')]})[0]
        self.assertTrue(R.on_curve(p)); self.assertTrue(R.big_enough(p))            # MC 900K on the curve
        ok,checks,_=R.safety(dict(SAFE,lpLockedPct=0),curve=True); self.assertFalse(ok)        # strict mode: no LP lock, no alert
        self.assertIn(('On Pump.fun curve (no LP lock)',False),checks)
        R.ALLOW_CURVE=True
        try: self.assertTrue(R.safety(dict(SAFE,lpLockedPct=0),curve=True)[0])
        finally: R.ALLOW_CURVE=False
        self.assertGreater(R.score(p,NOW,set(),1,0)[1]['volume'],0)
    def test_score(self):
        p=R.pools({'data':[pool('P1','M1','FROG')],'included':[tok('M1','FROG')]})[0]
        sc,parts,age=R.score(p,NOW,{'P1'},cluster=8,holder_growth=150)
        self.assertEqual(parts['viral'],20); self.assertEqual(parts['trending'],10); self.assertEqual(parts['fresh'],10); self.assertGreaterEqual(sc,70)
        weak=R.pools({'data':[pool('P2','M2','MEH',vol=20000,buys=100,sells=200,buyers=40,age_h=20)],'included':[tok('M2','MEH')]})[0]
        self.assertLess(R.score(weak,NOW,set(),1,0)[0],30)
    def test_paper_trade(self):
        R.COST=0.0
        self.addCleanup(setattr,R,'COST',0.015)
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'FROG','price':1.0}
        R.open_trade(s,p,NOW); t=s['trades'][0]
        self.assertEqual(R.update_trade(t,2.0,NOW+dt.timedelta(hours=1)),'took $10 out at 2x'); self.assertAlmostEqual(t['units'],5.0)
        self.assertEqual(R.update_trade(t,0.4,NOW+dt.timedelta(hours=5)),'stopped out at −50%')
        self.assertEqual((t['status'],t['pnl']),('closed',2.0))           # $10 back + 5 units * 0.4
        s2={'trades':[]}; R.open_trade(s2,p,NOW); t2=s2['trades'][0]
        self.assertEqual(R.update_trade(t2,1.2,NOW+dt.timedelta(days=7,minutes=1)),'closed after 7 days'); self.assertEqual(t2['pnl'],2.0)
    def test_tick_end_to_end_with_viral_cluster(self):
        d=tempfile.mkdtemp(); R.HOOK=''; sent=[]
        launches={'data':[pool('P%d'%i,'M%d'%i,'GIGACAT',liq=5000) for i in range(6)]+[pool('PX','MX','GIGACAT')],
                  'included':[tok('M%d'%i,'GIGACAT') for i in range(6)]+[tok('MX','GIGACAT')]}
        def fetch(url):
            if 'new_pools' in url: return launches if 'page=1' in url else {'data':[]}
            if 'trending' in url: return {'data':[pool('PX','MX','GIGACAT')],'included':[tok('MX','GIGACAT')]} if url.endswith('base_token') else {'data':[]}
            if 'rugcheck' in url: return SAFE
            if '/tokens/' in url and url.endswith('/info'): return {'data':{'attributes':{'holders':{'count':1500}}}}
            if 'pools/multi' in url: return {'data':[pool('PX','MX','GIGACAT',px=0.002)],'included':[tok('MX','GIGACAT')]}
            raise AssertionError(url)
        s=R.load(Path(d,'s.json'))
        n,top=R.tick(s,NOW,fetch,lambda h,p:sent.append(p) or True,log=lambda *a:None)
        self.assertEqual(n,1); e=sent[0]['embeds'][0]; self.assertTrue(e['title'].endswith('🐸 MEME RADAR · $GIGACAT'))
        self.assertIn('🚨 Viral signal: 7 coins named "GIGACAT"',e['description']); self.assertIn('✅ Mint revoked',e['description'])
        self.assertEqual(len(s['trades']),1)
        n,_=R.tick(s,NOW+dt.timedelta(minutes=1),fetch,lambda h,p:sent.append(p) or True,log=lambda *a:None)
        self.assertEqual(n,0); self.assertIn('took $10 out at 2x',sent[-1]['embeds'][0]['title'])

class Fixes(unittest.TestCase):
    def test_costs_make_paper_trades_realistic(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'X','price':1.0}
        R.open_trade(s,p,NOW); t=s['trades'][0]
        self.assertAlmostEqual(t['units'],10/1.015)
        R.update_trade(t,1.0,NOW+dt.timedelta(days=7,minutes=1)); self.assertLess(t['pnl'],-0.25)   # flat price still loses the costs
    def test_score_without_holder_data_is_not_penalised(self):
        p=R.pools({'data':[pool('P1','M1','FROG')],'included':[tok('M1','FROG')]})[0]
        unknown=R.score(p,NOW,set(),1,None)[0]; zero=R.score(p,NOW,set(),1,0)[0]
        self.assertGreater(unknown,zero)
        self.assertEqual(R.holder_count({'data':{'attributes':{'holders':{'count':'1234'}}}}),1234); self.assertEqual(R.holder_count({}),0)
    def test_equal_scores_do_not_crash(self):
        d=tempfile.mkdtemp(); s=R.load(Path(d,'s.json'))
        two={'data':[pool('P1','M1','TWIN',buyers=10,vol=1000),pool('P2','M2','TWIN',buyers=10,vol=1000)],'included':[tok('M1','TWIN'),tok('M2','TWIN')]}
        fetch=lambda url: two if 'new_pools' in url and 'page=1' in url else {'data':[]}
        R.tick(s,NOW,fetch,lambda h,p:True,log=lambda *a:None)          # used to raise TypeError comparing dicts
    def test_near_miss_and_quiet_hours_are_practice_only(self):
        d=tempfile.mkdtemp(); sent=[]
        data={'data':[pool('PX','MX','FROG')],'included':[tok('MX','FROG')]}
        def fetch(url):
            if 'new_pools' in url: return data if 'page=1' in url else {'data':[]}
            if 'trending' in url: return {'data':[]}
            if 'rugcheck' in url: return SAFE
            if url.endswith('/info'): return {}
            if 'pools/multi' in url: return data
            raise AssertionError(url)
        old=R.ALERT_AT; R.ALERT_AT=101; self.addCleanup(setattr,R,'ALERT_AT',old)
        s=R.load(Path(d,'s.json')); n,_=R.tick(s,NOW,fetch,lambda h,p:sent.append(p) or True,log=lambda *a:None)
        self.assertEqual((n,sent),(0,[])); self.assertTrue(s['trades'][0]['practice'])
        self.assertEqual(R.record(s)['alerts'],0); self.assertEqual(R.record(s,practice=True)['alerts'],1)
        R.ALERT_AT=0; s2=R.load(Path(d,'s2.json'))
        n,_=R.tick(s2,NOW.replace(hour=8),fetch,lambda h,p:sent.append(p) or True,log=lambda *a:None)   # 2 AM Central: quiet
        self.assertEqual((n,sent),(0,[])); self.assertTrue(s2['trades'][0]['practice'])

class TopSignal(unittest.TestCase):
    def test_red_light_only_for_top_score_and_all_checks(self):
        p=R.pools({'data':[pool('P1','M1','FROG')],'included':[tok('M1','FROG')]})[0]
        good=[('Mint revoked',True),('LP locked/burned',True)]
        e=R.alert(p,90,{},2,good,0,1); self.assertTrue(e['title'].startswith('🔴 TOP SIGNAL · 🐸 MEME RADAR')); self.assertEqual(e['color'],15548997)
        self.assertIn('Still high risk',e['description'])
        self.assertFalse(R.alert(p,80,{},2,good,0,1)['title'].startswith('🔴'))
        self.assertFalse(R.alert(p,95,{},2,good+[('Top holders concentrated',False)],0,1)['title'].startswith('🔴'))

if __name__=='__main__': unittest.main()
