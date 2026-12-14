import unittest, datetime as dt, os, tempfile
from pathlib import Path
os.environ['NO_SLEEP']='1'
import mitch as M, radar as R

NOW=dt.datetime(2026,12,4,16,0,tzinfo=dt.timezone.utc)
MINT='Trench111111111111111111111111111111111pump'

def hourly(closes):
    """Hourly candles (newest first). closes oldest -> newest; low = close."""
    start=int(NOW.timestamp())-(len(closes)-1)*3600
    return {'data':{'attributes':{'ohlcv_list':[[start+i*3600,c,c,c,c,1000] for i,c in reversed(list(enumerate(closes)))]}}}

def floor_closes():
    """Pumps to 1.0, dumps to 0.4 (−60%), floor at 0.4 for hours, now 0.5."""
    return [0.3+0.7*i/9 for i in range(10)]+[1-0.6*i/9 for i in range(10)]+[0.42,0.4,0.41,0.43,0.44,0.45,0.46,0.47,0.48,0.5]

def hist(counts_hours):
    return [[(NOW-dt.timedelta(hours=h)).isoformat(),c] for h,c in counts_hours]

RUG={'topHolders':[{'owner':'POOL','address':'P','pct':20}]+[{'owner':'W%d'%i,'address':'A%d'%i,'pct':2.0} for i in range(20)],
     'knownAccounts':{'POOL':{'type':'AMM'}},'token':{'supply':1e15},'insiderNetworks':[],'risks':[{'name':'LP Unlocked','level':'danger'}]}
TOK={'mcap':2e6,'liq':8e4,'price':0.5,'symbol':'TRENCH','name':'Trench','top_pool':'POOLT'}
INFO={'holders':1200,'mint_authority':'no','freeze_authority':'no','dev':0.5,'twitter_handle':'trench','telegram_handle':None,'websites':[],'categories':[]}

class Checks(unittest.TestCase):
    def test_floor(self):
        f=M.floor(hourly(floor_closes())); self.assertAlmostEqual(f['dip'],0.5); self.assertAlmostEqual(f['bounce'],1.25); self.assertFalse(f['new_low'])
        f=M.floor(hourly(floor_closes()[:-3]+[0.39,0.38,0.37])); self.assertTrue(f['new_low'])
        self.assertIsNone(M.floor(hourly([1,2,3]))); self.assertIsNone(M.floor({}))
    def test_growth(self):
        h=hist([(5,1000),(4,1050),(1,1180),(0,1200)])
        self.assertAlmostEqual(M.growth(h,NOW,4),round(1200/1050-1,4)); self.assertAlmostEqual(M.growth(h,NOW,1),round(1200/1180-1,4))
        self.assertIsNone(M.growth(hist([(2,1000),(0,1200)]),NOW,4))
    def test_passes(self):
        ok,checks=M.judge(TOK,INFO,M.floor(hourly(floor_closes())),0.1,0.01,RUG); self.assertTrue(ok,[c for c in checks if not c[1]])
    def test_failures(self):
        fl=M.floor(hourly(floor_closes()))
        for kw in (dict(fl=M.floor(hourly(floor_closes()[:-3]+[0.39,0.38,0.37]))),dict(fl=M.floor(hourly([0.5+0.01*i for i in range(30)]))),
                   dict(g4=0.02),dict(g1=-0.01),dict(g4=None),dict(info=dict(INFO,holders=100)),dict(info=dict(INFO,dev=12.0)),
                   dict(info=dict(INFO,freeze_authority='yes')),dict(rc=dict(RUG,topHolders=RUG['topHolders'][:1]+[{'owner':'B','pct':40}])),
                   dict(rc=dict(RUG,insiderNetworks=[{'currentHolding':1e14}])),dict(rc=dict(RUG,rugged=True)),dict(rc=None)):
            a=dict(tok=TOK,info=INFO,fl=fl,g4=0.1,g1=0.01,rc=RUG); a.update(kw)
            self.assertFalse(M.judge(**a)[0],kw)
    def test_coin_types(self):
        self.assertTrue(M.is_trench_coin(MINT,{'categories':[]})); self.assertTrue(M.is_trench_coin('X',{'categories':['Dog']}))
        self.assertFalse(M.is_trench_coin('X',{'categories':['DeFi']}))

class Exits(unittest.TestCase):
    def trade(self):
        s={'trades':[]}; return M.open_trade(s,{'mint':MINT,'symbol':'T','pool':'P','tok':dict(TOK,liq=1e6)},1.0,NOW)
    def test_money_back_then_moonbag(self):
        t=self.trade()
        self.assertEqual(M.step(t,2.1,NOW+dt.timedelta(hours=5)),'principal'); self.assertTrue(t['principal_out'])
        self.assertAlmostEqual(t['cash'],(10/1.015)/2*2.1*0.985)
        self.assertIsNone(M.step(t,0.3,NOW+dt.timedelta(days=3)))                       # no stop once the money is back
        self.assertEqual(M.step(t,11,NOW+dt.timedelta(days=5)),'moon'); self.assertEqual(t['status'],'closed')
        self.assertAlmostEqual(M.ret(t),((10/1.015)/2*2.1*0.985+(10/1.015)/2*11*0.985)/10-1)
    def test_moonbag_time_limit(self):
        t=self.trade(); M.step(t,2.0,NOW); self.assertEqual(M.step(t,1.5,NOW+dt.timedelta(days=14)),'moon_time')
    def test_stop_and_time(self):
        t=self.trade(); self.assertEqual(M.step(t,0.5,NOW),'stop'); self.assertLess(M.ret(t),-0.5)
        t=self.trade(); self.assertEqual(M.step(t,1.3,NOW+dt.timedelta(days=7)),'time')
    def test_straight_to_10x(self):
        t=self.trade(); self.assertEqual(M.step(t,12,NOW),'moon'); self.assertEqual(t['left'],0)

def pools_payload(rows):
    data=[]; inc=[]
    for addr,mint,sym,mc,px in rows:
        data.append({'id':'solana_'+addr,'type':'pool','attributes':{'address':addr,'name':sym+' / SOL','base_token_price_usd':str(px),'reserve_in_usd':'80000',
                     'market_cap_usd':str(mc),'pool_created_at':'2026-12-01T00:00:00Z','volume_usd':{'h1':'1000'},'transactions':{'h1':{}}},
                     'relationships':{'base_token':{'data':{'id':'solana_'+mint}}}})
        inc.append({'id':'solana_'+mint,'type':'token','attributes':{'symbol':sym}})
    return {'data':data,'included':inc}

class Fake:
    def __init__(self, price=0.5): self.price=price; self.calls=[]
    def __call__(self, url):
        self.calls.append(url)
        if 'trending_pools' in url and 'duration=1h' in url:
            return pools_payload([('POOLT',MINT,'TRENCH',2e6,self.price),('POOLBIG','BIGpump','BIG',5e8,1),('POOLD','DEFI','DEFI',2e6,1)])
        if 'trending_pools' in url or '/pools?' in url: return {'data':[]}
        if 'tokens/multi/' in url:
            return {'data':[{'attributes':{'address':m,'symbol':sy,'market_cap_usd':'2000000','total_reserve_in_usd':'80000','price_usd':str(self.price)},
                             'relationships':{'top_pools':{'data':[{'id':'solana_'+p}]}}} for m,sy,p in ((MINT,'TRENCH','POOLT'),('DEFI','DEFI','POOLD'))]}
        if 'tokens/%s/info'%MINT in url:
            return {'data':{'attributes':{'holders':{'count':'1200'},'mint_authority':'no','freeze_authority':'no','developer_holding_percentage':'0.5','categories':[]}}}
        if 'tokens/DEFI/info' in url: return {'data':{'attributes':{'holders':{'count':'5000'},'categories':['DeFi']}}}
        if 'ohlcv/hour' in url: return hourly(floor_closes())
        if 'rugcheck' in url: return RUG
        if 'pools/multi/' in url: return pools_payload([('POOLT',MINT,'TRENCH',2e6,self.price)])
        raise AssertionError(url)

class Run(unittest.TestCase):
    # The scan and buy rules, tested as they ran before the test was retired on 2026-12-13.
    def setUp(self):
        self.hook=M.HOOK; M.HOOK=''; self.addCleanup(setattr,M,'HOOK',self.hook)
        self.retired=M.RETIRED; M.RETIRED=None; self.addCleanup(setattr,M,'RETIRED',self.retired)
    def state(self):
        s=M.load(Path(tempfile.mkdtemp())/'none.json')
        s['watch'][MINT]={'symbol':'TRENCH','pool':'POOLT','seen':NOW.isoformat(),'holders':hist([(5,1000),(4,1050),(1,1190)])}
        return s
    def test_first_sighting_only_watches(self):
        s=M.load(Path(tempfile.mkdtemp())/'none.json'); sent=[]
        rows,new=M.run(s,NOW,Fake(),send=lambda p: sent.append(p) or True,log=lambda *a:None)
        self.assertEqual((new,sent),([],[])); self.assertEqual(list(s['watch']),[MINT])          # big coin and DeFi coin dropped
        self.assertEqual(s['watch'][MINT]['holders'][-1][1],1200)
    def test_buy_then_money_back(self):
        s=self.state(); sent=[]
        rows,new=M.run(s,NOW,Fake(),send=lambda p: sent.append(p) or True,log=lambda *a:None)
        self.assertEqual(len(new),1); self.assertIn("MITCH'S",sent[0]['embeds'][0]['title']); self.assertEqual(sent[0]['components'][0]['components'][0]['label'],'Buy on Pump.fun')
        self.assertIn('Delusional community',sent[0]['embeds'][0]['description'])
        M.run(s,NOW+dt.timedelta(minutes=15),Fake(),send=lambda p: sent.append(p) or True,log=lambda *a:None)
        self.assertEqual(len(s['trades']),1)                                                    # one trade per coin
        M.run(s,NOW+dt.timedelta(hours=2),Fake(price=1.1),send=lambda p: sent.append(p) or True,log=lambda *a:None)
        self.assertTrue(s['trades'][0]['principal_out']); self.assertIn('Money back',sent[-1]['embeds'][0]['title'])
        self.assertEqual(M.scoreboard(s)['money_back'],1)
    def test_preview_changes_nothing(self):
        s=self.state(); sent=[]
        rows,new=M.run(s,NOW,Fake(),send=sent.append,log=lambda *a:None,preview=True)
        self.assertTrue(rows[0]['ok']); self.assertEqual((new,sent,s['trades']),([],[],[]))
    def test_failed_post_means_no_trade(self):
        s=self.state(); M.run(s,NOW,Fake(),send=lambda p: False,log=lambda *a:None); self.assertEqual(s['trades'],[])
    def test_token_lookup_failure_falls_back_to_pool_rows(self):
        class Broken(Fake):
            def __call__(self, url):
                if 'tokens/multi/' in url: raise OSError('down')
                return super().__call__(url)
        s=M.load(Path(tempfile.mkdtemp())/'none.json'); M.run(s,NOW,Broken(),send=lambda p:True,log=lambda *a:None)
        self.assertEqual(s['watch'][MINT]['holders'][-1][1],1200)
    def test_watch_expires(self):
        s=self.state(); s['watch'][MINT]['seen']=(NOW-dt.timedelta(hours=30)).isoformat()
        self.assertEqual(M.refresh_watch(s,{},NOW),[])
    def test_board(self):
        s=self.state(); rows,_=M.run(s,NOW,Fake(),send=lambda p:True,log=lambda *a:None)
        p=M.board_payload(s,rows,NOW); self.assertIn("Mitch's",p['username']); self.assertTrue(all(len(f['value'])<=1024 for f in p['embeds'][0]['fields']))

class Retired(unittest.TestCase):
    def setUp(self):
        self.hook=M.HOOK; M.HOOK=''; self.addCleanup(setattr,M,'HOOK',self.hook)
    def test_is_retired(self):
        self.assertTrue(M.RETIRED); self.assertEqual(M.summary(M.load(Path(tempfile.mkdtemp())/'none.json'))['retired'],M.RETIRED)
    def test_no_scan_no_buys_open_trades_settle_one_final_post(self):
        s=Run.state(None); sent=[]; send=lambda p: sent.append(p) or True
        row={'mint':MINT,'symbol':'TRENCH','pool':'POOLT','tok':TOK}; M.open_trade(s,row,0.5,NOW)
        f=Fake(price=1.1); rows,new=M.run(s,NOW+dt.timedelta(hours=1),f,send=send,log=lambda *a:None)
        self.assertEqual((rows,new),([],[])); self.assertEqual(len(s['trades']),1)
        self.assertFalse([u for u in f.calls if 'pools/multi/' not in u])                   # only the open trade's price, no scan
        self.assertTrue(s['trades'][0]['principal_out'])                                     # open trades still follow their rules
        titles=[p['embeds'][0]['title'] for p in sent]
        self.assertTrue(any('Money back' in t for t in titles)); self.assertEqual(sum('final scoreboard' in t for t in titles),1)
        M.run(s,NOW+dt.timedelta(hours=2),Fake(price=1.1),send=send,log=lambda *a:None)
        self.assertEqual(sum('final scoreboard' in p['embeds'][0]['title'] for p in sent),1)    # posted once
        p=M.board_payload(s,[],NOW); self.assertIn('Retired',p['embeds'][0]['description'])
        self.assertTrue(all(len(f['value'])<=1024 for f in p['embeds'][0]['fields']))

class PaperOnly(unittest.TestCase):
    def test_no_real_trading_code(self):
        src=Path(M.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap','raydium.io/'):
            self.assertNotIn(word,src)

if __name__=='__main__': unittest.main()
