import unittest, datetime as dt
import backtest as B

T0=1_764_000_000 - 1_764_000_000%60                       # a minute boundary
def candles(prices, start=T0):
    """One candle per minute; each price is (open, high, low, close) or a flat number."""
    out=[]
    for i,p in enumerate(prices):
        o,h,l,c=p if isinstance(p,tuple) else (p,p,p,p)
        out.append([start+60*i,o,h,l,c])
    return out
def trade(sym='A', score=75, entry=1.0, at=T0+30, reason='take_profit', pnl=4.0, pool='P', mint='Mpump'):
    iso=dt.datetime.fromtimestamp(at,dt.timezone.utc).isoformat()
    return {'symbol':sym,'mint':mint,'pool':pool,'strategy':'graduate','status':'closed','entry':entry,'entry_at':iso,'opened':iso,
            'tp':0.5,'sl':0.3,'max_hours':24,'score':score,'reason':reason,'pnl':pnl,'cost':0.0,'version':'v2'}

class Backtest(unittest.TestCase):
    def test_simulate_rules(self):
        self.assertEqual(B.simulate(candles([1,1.2,(1.2,1.6,1.2,1.6)]),T0+30,1.0)[:2],('take_profit',1.5))
        self.assertEqual(B.simulate(candles([1,0.9,0.6]),T0+30,1.0)[:2],('stop_loss',0.6))          # gap through the stop: minute's open
        self.assertEqual(B.simulate(candles([1,(1,1.6,0.6,1)]),T0+30,1.0)[0],'stop_loss')            # both in one minute: cautious
        self.assertEqual(B.simulate(candles([1,(1,1,0.5,0.5)]),T0+90,1.0)[0],'time_limit')         # the buy minute itself is skipped
        r=B.simulate(candles([1,1.1,1.2]),T0+30,1.0,hours=1/60*2)
        self.assertEqual(r[:2],('time_limit',1.1))

    def test_price_at_waits_for_a_finished_minute(self):
        c=candles([1,2,3])
        self.assertEqual(B.price_at(c,T0+59),0.0); self.assertEqual(B.price_at(c,T0+60),1); self.assertEqual(B.price_at(c,T0+200),3)

    def test_replay_gap_runup_recheck(self):
        c=candles([0.5]+[0.8]*10+[1.0,1.0,0.9,0.9,1.6])               # graduated at 0.5, 0.8 ten minutes before a 1.0 buy
        t=trade(at=T0+12*60+30)
        r=B.replay(t,c,born=T0)
        self.assertAlmostEqual(r['gap'],2.0); self.assertAlmostEqual(r['runup'],1.25)
        self.assertEqual(r['reason'],'take_profit')
        self.assertAlmostEqual(r['recheck'][2]['move'],-0.1)
        self.assertIsNone(B.replay(t,c,born=T0-600)['gap'])            # first minute missing: no graduation price

    def test_rules_compare_against_the_baseline(self):
        rs=[{'score':95,'reason':'stop_loss','pnl':-3.0,'minutes':3,'gap':3.0,'runup':1.6,'creator_tokens':5,
             'recheck':{1:{'move':-0.2,'reason':'stop_loss','pnl':-3,'minutes':4},2:None,3:None}},
            {'score':70,'reason':'take_profit','pnl':5.0,'minutes':20,'gap':1.2,'runup':1.0,'creator_tokens':0,
             'recheck':{d:{'move':0.01,'reason':'take_profit','pnl':4.5,'minutes':20} for d in (1,2,3)}}]
        by={r['rule']:r for r in B.rules(rs)}
        self.assertEqual(by['Baseline (replay of every trade)']['fast_dumps'],1)
        cap=by['Skip score 90+']; self.assertEqual((cap['trades'],cap['fast_dumps_skipped'],cap['winners_skipped'],cap['pnl']),(1,1,0,5.0))
        rc=by['Recheck after 1 min, skip if down at all']; self.assertEqual((rc['trades'],rc['pnl']),(1,4.5))
        self.assertEqual(by['Skip if 2.0x+ graduation price']['skipped'],1)
        self.assertEqual(by['Skip if up 50%+ in last 10 min']['skipped'],1)
        self.assertEqual(by["Skip serial creators (3+ other coins, today's count)"]['skipped'],1)

    def test_run_end_to_end_offline(self):
        c=candles([0.5]+[1.0]*30+[1.6]*5)
        def fetch(url):
            if 'pools/multi' in url:
                return {'data':[{'attributes':{'address':'P','pool_created_at':dt.datetime.fromtimestamp(T0,dt.timezone.utc).isoformat(),
                                               'base_token_price_usd':'1'},'relationships':{'base_token':{'data':{'id':'solana_Mpump'}}}}]}
            if 'ohlcv' in url: return {'data':{'attributes':{'ohlcv_list':[list(x) for x in reversed(c)]}}}
            if 'rugcheck' in url: return {'creatorTokens':[{},{},{},{}]}
            raise AssertionError(url)
        s={'trades':[trade(at=T0+5*60+10),trade(sym='B',at=T0+6*60+10,reason='stop_loss',pnl=-3),
                     dict(trade(sym='R'),strategy='radar')]}
        res=B.run(s,fetch=fetch,log=lambda *a:None,sleep=lambda x:None)
        self.assertEqual((res['trades'],res['replayed']),(2,2))
        self.assertEqual(res['replay_check']['same_outcome'],1)
        self.assertEqual(res['trades_detail'][0]['creator_tokens'],4)
        self.assertIn('Skip score 90+',B.report_md(res))

if __name__=='__main__': unittest.main()
