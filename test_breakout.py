import unittest, datetime as dt, os
from pathlib import Path
os.environ['NO_SLEEP']='1'
import breakout as B, radar as R

NOW=dt.datetime(2026,12,9,3,0,tzinfo=dt.timezone.utc)
MINT='Break111111111111111111111111111111111pump'

def pool(**kw):
    p={'pool':'POOLB','mint':MINT,'symbol':'FONE','name':'Fone','price':0.001,'liq':6e4,'mcap':1.2e6,'vol_h1':2e5,'vol24':6e5,
       'buys':900,'sells':600,'buyers':500,'born':NOW-dt.timedelta(hours=5),'chg_h1':45.0,'dex':'pumpswap'}
    p.update(kw); return p

def candles(closes, highs=None):
    start=int(NOW.timestamp())-(len(closes)-1)*300; highs=highs or closes
    return {'data':{'attributes':{'ohlcv_list':[[start+i*300,c,highs[i],c,c,100] for i,c in enumerate(closes)]}}}

RC={'topHolders':[{'owner':'POOL','address':'P','pct':25}]+[{'owner':'W%d'%i,'address':'A%d'%i,'pct':2.0} for i in range(20)],
    'knownAccounts':{'POOL':{'type':'AMM'}},'token':{'supply':1e15},'insiderNetworks':[],'risks':[{'name':'LP Unlocked','level':'danger'}]}

class Checks(unittest.TestCase):
    def test_market_passes(self):
        ok,checks=B.market(pool(),NOW); self.assertTrue(ok,[c for c in checks if not c[1]]); self.assertEqual(B.surge(pool()),8.0)
    def test_market_failures(self):
        for kw in (dict(born=NOW-dt.timedelta(minutes=20)),dict(liq=5e3),dict(mcap=9e6),dict(mcap=5e4),dict(vol_h1=3e4),
                   dict(vol24=4e6),dict(vol24=0),dict(chg_h1=5),dict(chg_h1=500),dict(buys=100)):
            self.assertFalse(B.market(pool(**kw),NOW)[0],kw)
    def test_pullback(self):
        self.assertEqual(B.pulled_back(candles([1,1.2,1.5,1.4])),round(1-1.4/1.5,3))
        self.assertIsNone(B.pulled_back({}))
    def test_red_flags(self):
        self.assertTrue(B.red_flags(RC)[0])
        self.assertFalse(B.red_flags(dict(RC,mintAuthority='X'))[0])
        self.assertFalse(B.red_flags(dict(RC,risks=[{'name':'Copycat token','level':'danger'}]))[0])
        self.assertFalse(B.red_flags(dict(RC,topHolders=[{'owner':'W','address':'A','pct':50}]))[0])

    def test_exits(self):
        s={}; r={'mint':MINT,'symbol':'FONE','p':pool()}
        t=B.open_trade(s,r,1.0,NOW); self.assertIsNone(B.step(t,1.2,NOW+dt.timedelta(hours=1)))
        self.assertEqual(B.step(t,1.6,NOW+dt.timedelta(hours=2)),'take'); self.assertGreater(B.ret(t),0.4)
        t=B.open_trade(s,dict(r,mint='X'),1.0,NOW); self.assertEqual(B.step(t,0.7,NOW),'stop')
        t=B.open_trade(s,dict(r,mint='Y'),1.0,NOW); self.assertEqual(B.step(t,1.1,NOW+dt.timedelta(hours=6)),'time')
        b=B.scoreboard(s); self.assertEqual((b['closed'],b['wins']),(3,2))

    def test_one_off_bad_quote_is_ignored_and_left_out(self):
        s={}; r={'mint':MINT,'symbol':'FONE','p':pool()}
        t=B.open_trade(s,r,0.0001,NOW)
        self.assertFalse(B.plausible(t,2.94))                          # Dec 9: $0.0001 -> $2.94 in one check
        self.assertTrue(B.plausible(t,0.00011)); self.assertNotIn('suspect',t)
        self.assertIsNone(B.step(t,0.00011,NOW))
        u=B.open_trade(s,dict(r,mint='U'),0.0001,NOW)
        self.assertFalse(B.plausible(u,0.003)); self.assertTrue(B.plausible(u,0.0032))   # a repeated jump is real
        self.assertEqual(B.step(u,0.0032,NOW),'take'); self.assertFalse(B.bad_price(u))
        old=B.open_trade(s,dict(r,mint='O'),0.0001,NOW); B.step(old,2.94,NOW)            # sold before this fix
        self.assertTrue(B.bad_price(old))
        b=B.scoreboard(s)
        self.assertEqual((b['trades'],b['bad_prices'],b['closed']),(2,1,1))
        self.assertLess(b['pnl'],1000)

class Run(unittest.TestCase):
    def fetch_for(self, p_attrs):
        def fetch(url):
            if 'trending_pools' in url:
                return {'data':[{'attributes':p_attrs,'relationships':{'base_token':{'data':{'id':'solana_'+MINT}}}}],
                        'included':[{'id':'solana_'+MINT,'type':'token','attributes':{'symbol':'FONE','name':'Fone'}}]} if 'page=1' in url else {'data':[]}
            if 'ohlcv' in url: return candles([0.0008,0.0009,0.0011,0.001],[0.0008,0.0009,0.00115,0.001])
            if 'rugcheck' in url: return RC
            if 'pools/multi' in url: return {'data':[{'attributes':dict(p_attrs,base_token_price_usd='0.00105'),
                                                      'relationships':{'base_token':{'data':{'id':'solana_'+MINT}}}}],'included':[]}
            raise AssertionError(url)
        return fetch
    def test_run_buys_once_and_posts(self):
        a={'address':'POOLB','base_token_price_usd':'0.001','reserve_in_usd':'60000','market_cap_usd':'1200000',
           'volume_usd':{'h1':'200000','h24':'600000'},'transactions':{'h1':{'buys':900,'sells':600}},
           'price_change_percentage':{'h1':'45'},'pool_created_at':(NOW-dt.timedelta(hours=5)).isoformat()}
        s=B.load(Path('/nonexistent.json')); sent=[]
        rows,new=B.run(s,NOW,fetch=self.fetch_for(a),send=lambda p: sent.append(p) or True,log=lambda *x: None)
        self.assertEqual([t['symbol'] for t in new],['FONE']); self.assertEqual(new[0]['entry'],0.00105)
        self.assertIn('VOLUME BREAKOUT',sent[0]['embeds'][0]['title'])
        rows,new=B.run(s,NOW+dt.timedelta(minutes=15),fetch=self.fetch_for(a),send=lambda p: True,log=lambda *x: None)
        self.assertEqual(new,[])                                                     # one trade per coin
        self.assertTrue(B.summary(s)['paper_only'])
    def test_preview_buys_nothing(self):
        s=B.load(Path('/nonexistent.json'))
        a={'address':'POOLB','base_token_price_usd':'0.001','reserve_in_usd':'60000','market_cap_usd':'1200000',
           'volume_usd':{'h1':'200000','h24':'600000'},'transactions':{'h1':{'buys':900,'sells':600}},
           'price_change_percentage':{'h1':'45'},'pool_created_at':(NOW-dt.timedelta(hours=5)).isoformat()}
        rows,new=B.run(s,NOW,fetch=self.fetch_for(a),send=lambda p: self.fail('posted'),log=lambda *x: None,preview=True)
        self.assertTrue(rows[0]['ok']); self.assertEqual(new,[]); self.assertEqual(s['trades'],[])

    def test_paper_only(self):
        src=Path(B.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap','raydium.io/'):
            self.assertNotIn(word,src)

if __name__=='__main__': unittest.main()
