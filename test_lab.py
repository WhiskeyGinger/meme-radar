import unittest, datetime as dt, os
from unittest import mock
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

DIP={'id':'dip','name':'dip','tp':0.5,'sl':0.3,'hours':24,'enter':{'dip':0.3,'within':60}}
def with_dip(f):
    def w(self):
        S=L.STRATEGIES+[DIP]
        with mock.patch.object(L,'STRATEGIES',S), mock.patch.object(L,'BY_ID',{x['id']:x for x in S}): f(self)
    return w


# The rule tests below exercise every exit/entry mechanic, including those of strategies retired from the live lab on Dec 9,
# so they run with the retired ones put back. LiveConfig checks the real list.
_ALL=None
def setUpModule():
    global _ALL
    S=L.STRATEGIES+L.RETIRED_DEC9
    _ALL=[mock.patch.object(L,'STRATEGIES',S),mock.patch.object(L,'BY_ID',{x['id']:x for x in S})]
    for m in _ALL: m.start()
def tearDownModule():
    for m in _ALL: m.stop()

class NewStrategies(unittest.TestCase):
    def test_wide_half_hour_and_small_win(self):
        r=run(trade(),[(0.1,1.25),(0.2,2.0),(0.3,1.0)])
        self.assertEqual(r['wide'],(10.0,'take_profit')); self.assertEqual(r['small_win'],(2.5,'take_profit'))
        self.assertEqual(r['half_hour'],(10.0,'take_profit'))
        r=run(trade(),[(0.2,1.1),(0.6,1.15)])
        self.assertEqual(r['half_hour'],(1.5,'time_limit')); self.assertEqual(r['small_win'],(None,None))
    def test_half_hour_family(self):
        r=run(trade(),[(0.05,1.3),(0.1,1.04)])                                    # up 30%, falls back: the lock sells at +4%
        self.assertEqual(r['hh_lock'][1],'profit_lock'); self.assertEqual(r['hh_small'][1],'take_profit')
        r=run(trade(),[(0.05,0.84)])
        self.assertEqual(r['hh_tight'][1],'stop_loss'); self.assertEqual(r['half_hour'],(None,None))
        r=run(trade(),[(0.1,1.1),(0.3,1.12)])
        self.assertEqual(r['hh_quick'][1],'time_limit'); self.assertEqual(r['half_hour'],(None,None))
    @with_dip
    def test_dip_buy(self):
        r=run(trade(),[(0.2,0.65),(0.4,1.1)])                              # dropped 35% within the hour: limit buy fills at 0.70
        self.assertEqual(r['dip'],(round(10/0.7*1.1-10,2),'take_profit'))
        t=trade(); run(t,[(0.5,0.9),(1.2,0.95)])
        self.assertEqual(t['lab']['pos']['dip'].get('skipped'),'no_dip')
    @with_dip
    def test_wicks_never_start_a_delayed_buy(self):
        t=trade(); L.start(t,0); L.update(t,0.001,at(0.1),can_enter=False); L.update(t,1.0,at(0.11))
        self.assertTrue(t['lab']['pos']['dip'].get('pending'))            # the one-trade wick to 0.001 was not a fill
        L.update(t,0.001,at(0.2)); self.assertEqual(t['lab']['pos']['dip']['entry'],0.7)   # a real price that low fills at the limit
    def test_retired_shadows_stop(self):
        t=trade(); L.start(t,0); t['lab']['pos']['ladder']={'units':10.0,'cash':0.0,'high':1.0,'half':False}
        for k in list(t['lab']['pos']):
            if k!='ladder': t['lab']['pos'][k]['pnl']=0.0
        self.assertFalse(L.is_open(t))
        L.update(t,1.1,at(0.1)); self.assertEqual(t['lab']['pos']['ladder']['skipped'],'retired')
        self.assertNotIn('ladder',L.report([t])['strategies'])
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
        self.assertEqual(r['wide'],(12.0,'take_profit')); self.assertEqual(r['fast'],(6.0,'take_profit'))
    def test_time_limits_and_no_price(self):
        r=run(trade(),[(0.5,1.1),(1.0,1.2),(24.9,None)])
        self.assertEqual(r['fast'],(2.0,'time_limit'))
        self.assertEqual(r['now'],(None,None))   # 24.9h without a price: still within the grace hour
        t=trade(); run(t,[(0.5,1.1),(24.5,None)]); self.assertTrue(L.is_open(t))
        L.update(t,None,at(25.1)); self.assertEqual(t['lab']['pos']['now']['reason'],'no_price')
        self.assertTrue(L.is_open(t))                                     # 'confirm' bought 30 min in: its grace hour runs later
        L.update(t,None,at(25.6)); self.assertFalse(L.is_open(t))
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
        self.assertEqual(t['lab']['pos']['tp100']['reason'],'take_profit'); self.assertEqual(t['pnl'],6.0)  # the trade itself untouched
        self.assertIn('strategy_lab',R.summary(s))
        names=[f['name'] for f in R.board_payload(s,at(1))['embeds'][0]['fields']]; self.assertTrue(any(n.startswith('🧪') for n in names))
        sent=[]; post=lambda h,p: sent.append(p) or 'id1'; edit=lambda h,m,p: sent.append(p) or True
        self.assertEqual(R.update_lab_board(s,at(1),'hook',post,edit),'posted'); self.assertEqual(R.update_lab_board(s,at(1),'hook',post,edit),'unchanged')
        e=sent[0]['embeds'][0]; self.assertIn('Whisk3y Meme Scanner',e['title']); self.assertEqual(len(e['fields']),len(L.STRATEGIES))
        self.assertTrue(e['fields'][0]['name'].startswith('🥇')); self.assertIn('Overnight',e['fields'][0]['value'])
        self.assertEqual(R.update_lab_board({'trades':[]},at(1),'hook',post,edit),'empty')
        # 🥃 moving to the Whisk3y Meme Scanner channel deletes the old board and posts a new one there
        gone=[]; old_hook,R.HOOK=R.HOOK,'https://discord.com/api/webhooks/1/old'
        try:
            s2={'trades':s['trades'],'lab_board':{'id':'OLD','sig':'x'}}
            self.assertEqual(R.update_lab_board(s2,at(1),'https://discord.com/api/webhooks/2/new',post,edit,delete=lambda h,m: gone.append((h,m)) or True),'posted')
            self.assertEqual(gone,[('https://discord.com/api/webhooks/1/old','OLD')]); self.assertEqual(s2['lab_board']['hook'],'2')
        finally: R.HOOK=old_hook

if __name__=='__main__': unittest.main()


class BuyRules(unittest.TestCase):
    def test_red_hot_coins_are_passed_on(self):
        t=trade(score=93); r=run(t,[(0.1,1.6)])
        self.assertEqual(t['lab']['pos']['hh_no90'].get('skipped'),'buy_rule'); self.assertEqual(r['half_hour'][1],'take_profit')
        t=trade(score=89); r=run(t,[(0.1,1.6)]); self.assertEqual(r['hh_no90'][1],'take_profit')
        t=trade(); r=run(t,[(0.1,1.6)]); self.assertEqual(r['hh_no90'][1],'take_profit')      # no score recorded: bought
    def test_under80_passes_on_hot_coins(self):
        t=trade(score=85); run(t,[(0.1,1.6)]); self.assertEqual(t['lab']['pos']['hh_under80'].get('skipped'),'buy_rule')
        t=trade(score=80); run(t,[(0.1,1.6)]); self.assertEqual(t['lab']['pos']['hh_under80'].get('skipped'),'buy_rule')
        t=trade(score=79); r=run(t,[(0.1,1.6)]); self.assertEqual(r['hh_under80'][1],'take_profit')
    def test_clone_filter_only_skips_flagged_graduates(self):
        t=trade(safety={'would_block':['clone_balances','heavy_selling']}); run(t,[(0.1,1.6)])
        self.assertEqual(t['lab']['pos']['hh_clone'].get('skipped'),'buy_rule')
        t=trade(safety={'would_block':['heavy_selling']}); r=run(t,[(0.1,1.6)]); self.assertEqual(r['hh_clone'][1],'take_profit')
        t=trade(); r=run(t,[(0.1,1.6)]); self.assertEqual(r['hh_clone'][1],'take_profit')    # 🐸 radar coin: no safety record
    def test_skips_are_counted_not_scored(self):
        ts=[trade(score=95),trade(score=60)]
        for t in ts: run(t,[(0.1,1.6)])
        v=L.report(ts)['strategies']['hh_no90']; self.assertEqual(v['all']['finished'],1); self.assertEqual(v['skipped'],1)
        e=L.board_embed(ts,at(1)); f=next(x for x in e['fields'] if 'red-hot' in x['name'])
        self.assertIn('Passed on by its buy rule: 1',f['value'])
    def test_rule_applies_to_strategies_added_mid_trade(self):
        t=trade(score=95); L.start(t,0); del t['lab']['pos']['hh_no90']; L.add_new(t)
        self.assertEqual(t['lab']['pos']['hh_no90'].get('skipped'),'buy_rule')

class LiveConfig(unittest.TestCase):
    def test_only_half_hour_family(self):
        tearDownModule()
        try: self.assertEqual([x['id'] for x in L.STRATEGIES],['half_hour','hh_tight','hh_lock','hh_small','hh_quick','hh_no90','hh_clone','hh_under80'])
        finally: setUpModule()


class RunUpData(unittest.TestCase):
    def test_trades_record_how_far_the_coin_already_ran(self):
        p=R.pools({'data':[pool('P1','M1','FROG')],'included':[tok('M1','FROG')]})[0]
        self.assertEqual((p['chg_h1'],p['chg_m5']),(40.0,0.0))
        s={'trades':[]}; t=R.open_trade(s,p,T0); self.assertEqual(t['run_up'],{'m5':0.0,'h1':40.0})
        head,row=R.ledger_csv(s).splitlines()[:2]
        cols=head.split(','); vals=row.split(','); self.assertEqual(vals[cols.index('run_up_h1_pct')],'40.0')
