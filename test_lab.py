import unittest, datetime as dt, os
os.environ['NO_SLEEP']='1'
import lab as L, radar as R
from test_radar import pool, tok, zero_costs

T0=dt.datetime(2026,12,8,18,0,tzinfo=dt.timezone.utc)                # noon Central: daytime
def trade(**k):
    t={'version':'v2','opened':T0.isoformat(),'entry_at':T0.isoformat(),'entry':1.0,'fill':1.0,'status':'open','pool':'P','mint':'M','symbol':'FROG'}
    t.update(k); return t
def at(h): return T0+dt.timedelta(hours=h)
def run(t, prices, cost=0.0):
    L.start(t,cost)
    for h,px in prices: L.update(t,px,at(h))
    return {k:(p.get('pnl'),p.get('reason')) for k,p in t['lab']['pos'].items()}

class NewStrategies(unittest.TestCase):
    def test_money_back_ladder_and_wide(self):
        r=run(trade(),[(0.1,2.0),(0.2,5.5),(0.3,3.5)])
        self.assertEqual(r['money_back'],(round(10+5*3.5-10,2),'trailing_stop'))   # half at 2x ($10 back), rest at 3.5 after the 30% trail from 5.5
        self.assertEqual(r['ladder'],(round(5*2.0+2.5*5.5+2.5*3.5-10,2),'trailing_stop'))
        self.assertEqual(r['wide'],(10.0,'take_profit'))
    def test_dip_buy(self):
        r=run(trade(),[(0.2,0.65),(0.4,1.0)])                              # dropped 35% within the hour: bought at 0.65
        self.assertEqual(r['dip_buy'],(round(10/0.65*1.0-10,2),'take_profit'))
        t=trade(); run(t,[(0.5,0.9),(1.2,0.95)])
        self.assertEqual(t['lab']['pos']['dip_buy'].get('skipped'),'no_dip')
    def test_confirm(self):
        t=trade(); run(t,[(0.1,1.1),(0.2,1.05),(0.3,1.6)])                 # still up after 10 minutes: bought at 1.05
        self.assertEqual(t['lab']['pos']['confirm']['entry'],1.05)
        t=trade(); run(t,[(0.2,0.9)])
        self.assertEqual(t['lab']['pos']['confirm'].get('skipped'),'not_holding')
    def test_score_bands_and_late_strategies(self):
        a=trade(score=62); run(a,[(0.1,1.6)]); b=trade(score=85,mint='N'); run(b,[(0.1,0.5)])
        bands=L.report([a,b])['strategies']['now']['bands']
        self.assertEqual((bands['score 55–69 (near misses)']['finished'],bands['score 80+']['finished']),(1,1))
        t=trade(); L.start(t,0); del t['lab']['pos']['wide']; L.add_new(t); L.update(t,1.2,at(0.1))
        self.assertEqual(t['lab']['pos']['wide']['entry'],1.2)

class Lab(unittest.TestCase):
    def test_only_new_v2_trades(self):
        t=trade(entry_at='2026-12-01T00:00:00+00:00',opened='2026-12-01T00:00:00+00:00'); L.start(t,0); self.assertNotIn('lab',t)
        t=trade(version='v1'); L.start(t,0); self.assertNotIn('lab',t)
        t=trade(fill=None); L.start(t,0); self.assertNotIn('lab',t)
    def test_rug_hits_every_stop(self):
        r=run(trade(),[(0.1,0.05)])
        self.assertTrue(all(v==(-9.5,'stop_loss') for k,v in r.items() if not L.BY_ID[k].get('enter')))
    def test_runner(self):
        r=run(trade(),[(0.1,1.35),(0.2,1.6),(0.3,2.2),(0.5,3.0),(0.7,2.05),(30,2.0)])
        self.assertEqual(r['now'],(6.0,'take_profit')); self.assertEqual(r['scalp'],(3.5,'take_profit'))
        self.assertEqual(r['tp100'],(12.0,'take_profit'))
        self.assertEqual(r['trail'],(10.5,'trailing_stop'))             # high 3.0, sold at 2.05 (past the 25% trail)
        self.assertEqual(r['half_trail'],(8.25,'trailing_stop'))         # half sold at 1.6 ($8), the rest at 2.05 ($10.25)
    def test_time_limits_and_no_price(self):
        r=run(trade(),[(0.5,1.1),(1.0,1.2),(24.9,None)])
        self.assertEqual(r['fast'],(2.0,'time_limit'))
        self.assertEqual(r['now'],(None,None))   # 24.9h without a price: still within the grace hour
        t=trade(); run(t,[(0.5,1.1),(24.5,None)]); self.assertTrue(L.is_open(t))
        L.update(t,None,at(25.1)); self.assertEqual(t['lab']['pos']['now']['reason'],'no_price')
        self.assertTrue(L.is_open(t))                                     # the 7-day ladder is still open
        L.update(t,None,at(169.1)); self.assertFalse(L.is_open(t))
    def test_costs(self):
        r=run(trade(fill=1.03),[(0.1,1.6)],cost=0.03)
        self.assertEqual(r['now'][0],round(10/1.03*1.6*0.97-10,2))
    def test_report_and_board(self):
        a=trade(); run(a,[(0.1,1.6)]); b=trade(mint='N',safety={'would_block':['flagged_wallet']}); run(b,[(0.1,0.5)])
        n=trade(mint='Z',entry_at=at(12).isoformat()); run(n,[(12.1,0.5)])  # midnight Central: overnight
        rp=L.report([a,b,n,{'mint':'old'}]); x=rp['strategies']['now']
        self.assertEqual((rp['coins'],x['all']['finished'],x['filters_pass']['finished'],x['day']['finished'],x['night']['finished']),(3,3,2,2,1))
        self.assertEqual(x['all']['pnl'],round(6.0-5.0-5.0,2))
        rows=L.board_rows([a,b,n]); self.assertIn('🥇',rows); self.assertIn('rug filters pass',rows); self.assertIn('night',rows)
        self.assertIsNone(L.board_rows([trade()]))

class RadarHook(unittest.TestCase):
    def setUp(self): zero_costs(self)
    def test_shadows_outlive_the_trade_and_reach_the_board(self):
        t=trade(posted_at=T0.isoformat(),practice=True,status='open',units=10.0,cash=0.0,half_out=False,tp=0.5,sl=0.3,max_hours=24,checks=[])
        s={'trades':[t],'alerted':{},'checked':{},'holders':{}}
        px={'v':1.6}
        def fetch(url):
            if 'pools/multi' in url: return {'data':[pool('P','M','FROG',px=px['v'])],'included':[tok('M','FROG')]}
            return {'data':[]}
        R.update_trade(t,1.6,at(0.1)); self.assertEqual(t['status'],'closed')   # the paper trade sells at +50%
        L.start(t,0.0); self.assertTrue(L.is_open(t))
        for h,v in ((0.2,2.2),(0.3,3.0),(0.4,2.1)):
            px['v']=v; opens=[x for x in s['trades'] if x['status'] in ('open','buying','selling') or L.is_open(x)]
            self.assertEqual(opens,[t])
            q=v; L.update(t,q,at(h))
        self.assertEqual(t['lab']['pos']['trail']['reason'],'trailing_stop'); self.assertEqual(t['pnl'],6.0)  # the trade itself untouched
        self.assertIn('strategy_lab',R.summary(s))
        names=[f['name'] for f in R.board_payload(s,at(1))['embeds'][0]['fields']]; self.assertTrue(any(n.startswith('🧪') for n in names))
        sent=[]; post=lambda h,p: sent.append(p) or 'id1'; edit=lambda h,m,p: sent.append(p) or True
        self.assertEqual(R.update_lab_board(s,at(1),'hook',post,edit),'posted'); self.assertEqual(R.update_lab_board(s,at(1),'hook',post,edit),'unchanged')
        e=sent[0]['embeds'][0]; self.assertIn('Strategy lab',e['title']); self.assertEqual(len(e['fields']),len(L.STRATEGIES))
        self.assertTrue(e['fields'][0]['name'].startswith('🥇')); self.assertIn('Overnight',e['fields'][0]['value'])
        self.assertEqual(R.update_lab_board({'trades':[]},at(1),'hook',post,edit),'empty')

if __name__=='__main__': unittest.main()
