import unittest, datetime as dt, os, tempfile
from pathlib import Path
os.environ['NO_SLEEP']='1'
import cult as C, radar as R
C.SEEDS=()

NOW=dt.datetime(2026,12,3,16,0,tzinfo=dt.timezone.utc)
DAY=86400
SUPPLY=1e9

def ramp(a, b, n): return [a+(b-a)*i/(n-1) for i in range(n)]

def cult_prices():
    """365 days: pump to 0.05, crash 80%, recover 2.5x, crash 75% again, then a long flat stretch around 0.012 ($12M)."""
    return ramp(0.01,0.05,40)+ramp(0.05,0.01,40)+ramp(0.01,0.025,40)+ramp(0.025,0.006,40)+ramp(0.006,0.012,25)+[0.012]*180

def cg(prices, vol=80000, caps=True):
    start=int(NOW.timestamp())-(len(prices)-1)*DAY
    ts=[(start+i*DAY)*1000 for i in range(len(prices))]
    return {'prices':[[t,p] for t,p in zip(ts,prices)],'market_caps':[[t,p*SUPPLY if caps else 0] for t,p in zip(ts,prices)],
            'total_volumes':[[t,vol] for t in ts]}

def candles(prices, vol=80000):
    start=int(NOW.timestamp())-(len(prices)-1)*DAY
    return {'data':{'attributes':{'ohlcv_list':[[start+i*DAY,p,p,p,p,vol] for i,p in reversed(list(enumerate(prices)))]}}}

def holders(n, top=4.0):
    return [{'owner':'W%d'%i,'address':'A%d'%i,'pct':top if i==0 else 1.5,'insider':False} for i in range(n)]

RUG={'topHolders':[{'owner':'POOLOWNER','address':'X','pct':12.0}]+holders(20),'knownAccounts':{'POOLOWNER':{'name':'Raydium','type':'AMM'}},
     'token':{'supply':1e15},'insiderNetworks':[{'currentHolding':1e13}],
     'risks':[{'name':'LP Unlocked','level':'danger'},{'name':'Low amount of LP providers','level':'warn'}]}
TOK={'mcap':12e6,'liq':4e5,'price':0.012,'symbol':'CULT','name':'Cult','top_pool':'POOL1'}
INFO={'categories':['Meme'],'holders':20000,'top10':35.0,'mint_authority':'no','freeze_authority':'no',
      'twitter_handle':'cult','telegram_handle':'cult','websites':['https://cult.example']}

def hist_rows(growth):
    return [[(NOW-dt.timedelta(days=d)).date().isoformat(),int(20000/(1+growth)) if d>=25 else 20000] for d in (30,25,0)]

class History(unittest.TestCase):
    def test_two_crashes_and_months_low(self):
        a=C.analyze(C.series_cg(cg(cult_prices()),SUPPLY),NOW)
        self.assertEqual(len(a['crashes']),2); self.assertEqual([c[2] for c in a['crashes']],[0.8,0.76])
        self.assertGreaterEqual(a['low_days'],200); self.assertEqual(a['days'],364); self.assertAlmostEqual(a['chg30'],0.0)
        self.assertEqual((a['vol_days'],a['vol_median']),(30,80000))
    def test_bounce_inside_a_crash_is_the_same_crash(self):
        p=ramp(1,0.25,30)+ramp(0.25,0.4,10)+ramp(0.4,0.1,30)       # 1.6x bounce, under the 2x reset
        self.assertEqual(len(C.crashes_in(p,list(range(len(p))))),1)
    def test_missing_market_caps_use_supply(self):
        a=C.analyze(C.series_cg(cg(cult_prices(),caps=False),SUPPLY),NOW); self.assertGreaterEqual(a['low_days'],200)
    def test_geckoterminal_fallback(self):
        s=C.series_gt(candles(cult_prices()[-200:]),SUPPLY); self.assertEqual(len(s),200); self.assertLess(s[0][0],s[-1][0])
    def test_crashes_are_remembered(self):
        s={}
        C.remember_crashes(s,'M',[['2025-01-01','2025-02-01',0.8]])
        C.remember_crashes(s,'M',[['2025-01-10','2025-02-05',0.85],['2025-06-01','2025-07-01',0.72]])   # first overlaps: same crash
        self.assertEqual(s['crashes']['M'],[['2025-01-01','2025-02-05',0.85],['2025-06-01','2025-07-01',0.72]])
    def test_empty(self): self.assertIsNone(C.analyze([],NOW)); self.assertEqual(C.series_cg({},1),[])

class Distribution(unittest.TestCase):
    def test_leaves_out_pools_and_exchanges(self):
        d=C.distribution(RUG); self.assertEqual(d['left_out'],1); self.assertAlmostEqual(d['top10'],4+9*1.5)
        self.assertEqual(d['hhi'],round(16+19*2.25)); self.assertAlmostEqual(d['cluster'],1.0)
        self.assertEqual(C.distribution(RUG,skip={'W0'})['top10'],15.0)
    def test_exchange_wallets(self):
        r=lambda *o: {'topHolders':[{'owner':x} for x in o]}
        self.assertEqual(C.exchange_wallets([r('EX','A'),r('EX','B'),r('EX','A')]),{'EX'})
    def test_bad_network_numbers_ignored_insiders_counted(self):
        rc=dict(RUG,insiderNetworks=[{'currentHolding':5e15}],topHolders=[dict(h,insider=True) if h['owner']=='W1' else h for h in RUG['topHolders']])
        self.assertEqual(C.distribution(rc)['cluster'],1.5)
    def test_no_data(self): self.assertIsNone(C.distribution(None)); self.assertIsNone(C.distribution({'topHolders':[]}))

def judge(tok=TOK, info=INFO, prices=None, rc=RUG, growth=0.08, gdays=30):
    a=C.analyze(C.series_cg(cg(prices or cult_prices()),SUPPLY),NOW)
    return C.judge(tok,info,a,C.distribution(rc),rc,a['crashes'],growth,gdays)

class Judge(unittest.TestCase):
    def test_cult_coin_triggers(self):
        j=judge(); self.assertTrue(j['ok'],[c for c in j['checks'] if not c[1]]); self.assertTrue(j['trigger'],j['trig'])
        self.assertIn(('No RugCheck dangers',True),j['checks']); self.assertTrue(0<j['score']<=100)
    def test_screen_failures(self):
        one_crash=ramp(0.01,0.05,60)+ramp(0.05,0.01,60)+[0.012]*245
        never_low=[p*5 for p in cult_prices()]
        cases=[dict(prices=cult_prices()[-150:]),dict(prices=one_crash),dict(prices=never_low),
               dict(tok=dict(TOK,mcap=2e6)),dict(tok=dict(TOK,mcap=8e7)),dict(tok=dict(TOK,liq=1e5)),
               dict(rc=dict(RUG,topHolders=holders(20,top=25.0))),                                     # one whale: top 10 and HHI
               dict(rc=dict(RUG,insiderNetworks=[{'currentHolding':8e13}])),                           # 8% in linked wallets
               dict(rc=dict(RUG,risks=[{'name':'Freeze Authority still enabled','level':'danger'}])),dict(rc=dict(RUG,rugged=True)),
               dict(rc=None),dict(info=dict(INFO,mint_authority='yes')),dict(info=dict(INFO,holders=3000))]
        for kw in cases: self.assertFalse(judge(**kw)['ok'],kw)
    def test_trigger_needs_entry_range_rising_holders_and_flat_price(self):
        self.assertTrue(judge()['ok'])
        for kw in (dict(tok=dict(TOK,mcap=30e6)),dict(growth=0.02),dict(growth=None,gdays=5),dict(prices=cult_prices()[:-30]+ramp(0.012,0.02,30))):
            j=judge(**kw); self.assertTrue(j['ok'],kw); self.assertFalse(j['trigger'],kw)
        self.assertIn(('Holder trend: 5 of 21 days recorded',False),judge(growth=None,gdays=5)['trig'])
    def test_holder_growth_needs_three_weeks(self):
        h=hist_rows(0.1); self.assertAlmostEqual(C.holder_growth(h,NOW,span=21),0.1,2)
        self.assertIsNone(C.holder_growth([[(NOW-dt.timedelta(days=10)).date().isoformat(),18000],h[-1]],NOW,span=21))

def pools_payload(rows, px=0.012):
    data=[]; inc=[]
    for addr,mint,sym,mc in rows:
        data.append({'id':'solana_'+addr,'type':'pool','attributes':{'address':addr,'name':sym+' / SOL','base_token_price_usd':str(px),'reserve_in_usd':'400000',
                     'market_cap_usd':str(mc),'pool_created_at':'2025-01-01T00:00:00Z','volume_usd':{'h1':'1000'},'transactions':{'h1':{}}},
                     'relationships':{'base_token':{'data':{'id':'solana_'+mint}}}})
        inc.append({'id':'solana_'+mint,'type':'token','attributes':{'symbol':sym}})
    return {'data':data,'included':inc}

class Fake:
    def __init__(self, sol=200.0, price=0.012):
        self.sol=sol; self.price=price; self.calls=[]
    def __call__(self, url):
        self.calls.append(url)
        if 'sort=h24_volume_usd_desc&page=1' in url:
            return pools_payload([('POOL1','MCULT','CULT',12e6),('POOL2','MUTIL','UTIL',12e6),('POOL3','MTINY','TINY',1e5)])
        if '/pools?' in url: return {'data':[]}
        if 'tokens/multi/' in url:
            return {'data':[{'attributes':{'address':m,'symbol':s,'market_cap_usd':'12000000','total_reserve_in_usd':'400000','price_usd':str(self.price)},
                             'relationships':{'top_pools':{'data':[{'id':'solana_'+p}]}}} for m,s,p in (('MCULT','CULT','POOL1'),('MUTIL','UTIL','POOL2'))]}
        if 'tokens/MCULT/info' in url:
            return {'data':{'attributes':{'categories':['Dog','Animal'],'holders':{'count':'20000','distribution_percentage':{'top_10':'35'}},
                                          'mint_authority':'no','freeze_authority':'no','twitter_handle':'cult','coingecko_coin_id':'cult'}}}
        if 'tokens/MUTIL/info' in url: return {'data':{'attributes':{'categories':['DeFi'],'holders':{'count':'90000'}}}}
        if 'coingecko.com/api/v3/coins/cult/' in url: return cg(cult_prices())
        if 'rugcheck' in url: return RUG
        if 'simple/networks' in url: return {'data':{'attributes':{'token_prices':{C.SOL:str(self.sol)}}}}
        if 'pools/multi/' in url: return pools_payload([('POOL1','MCULT','CULT',12e6)],self.price)
        raise AssertionError(url)

def with_holder_trend(s):
    s['holders']['MCULT']=hist_rows(0.1)[:-1]; return s

class Run(unittest.TestCase):
    def setUp(self):
        self.hook=C.HOOK; C.HOOK=''
        self.addCleanup(setattr,C,'HOOK',self.hook)
    def fresh(self): return C.load(Path(tempfile.mkdtemp())/'none.json')
    def test_scan_keeps_meme_coins_only(self):
        s=self.fresh(); rows=C.scan(s,NOW,Fake(),log=lambda *a:None)
        self.assertEqual([r['symbol'] for r in rows],['CULT']); self.assertTrue(rows[0]['ok']); self.assertFalse(rows[0]['trigger'])  # no holder trend yet
        self.assertEqual(s['holders']['MCULT'],[['2026-12-03',20000]]); self.assertEqual(s['universe'],{'MCULT':'CULT'})
        self.assertEqual(len(s['crashes']['MCULT']),2)
    def test_meme_tags(self):
        for tags,meme in ((['Dog','Animal'],True),(['Murad Picks'],True),(['Bonk Flippers'],True),([],False),(['DeFi'],False),
                          (['Liquid Staking Tokens'],False),(['Stablecoins'],False),(['Decentralized Application'],False),(['Cat'],True),(['Pump Fun','Ai Agents'],True),(['Inu'],True)):
            self.assertEqual(C.is_meme({'categories':tags}),meme,tags)
    def test_preview_buys_and_posts_nothing(self):
        s=with_holder_trend(self.fresh()); sent=[]
        rows,new=C.run(s,NOW,Fake(),send=sent.append,log=lambda *a:None,preview=True)
        self.assertTrue(rows[0]['trigger']); self.assertEqual((new,sent,s['trades']),([],[],[]))
    def test_paper_trade_life(self):
        s=with_holder_trend(self.fresh()); sent=[]
        rows,new=C.run(s,NOW,Fake(),send=sent.append,log=lambda *a:None)
        self.assertEqual(len(new),1); t=new[0]
        self.assertEqual((t['entry'],t['sol_entry'],t['status'],t['hold_days']),(0.012,200.0,'open',365))
        e=sent[0]['embeds'][0]; self.assertIn('BUY SIGNAL',e['title']); self.assertIn('Mission & meme appeal',e['description'])
        C.run(s,NOW+dt.timedelta(days=1),Fake(),send=sent.append,log=lambda *a:None)
        self.assertEqual(len(s['trades']),1)                                                  # no second buy while it's held
        C.run(s,NOW+dt.timedelta(days=31),Fake(sol=220,price=0.015),send=sent.append,log=lambda *a:None)
        self.assertIn('30',t['marks']); self.assertTrue(any('30-day check' in p['embeds'][0]['title'] for p in sent))
        C.run(s,NOW+dt.timedelta(days=181),Fake(sol=220,price=0.015),send=sent.append,log=lambda *a:None)
        self.assertEqual(sorted(t['marks']),['180','30','90'])                                # a missed check is still made
        C.run(s,NOW+dt.timedelta(days=365),Fake(sol=300,price=0.024),send=sent.append,log=lambda *a:None)
        self.assertEqual(t['status'],'closed'); self.assertTrue(any('365-day sell' in p['embeds'][0]['title'] for p in sent))
        self.assertAlmostEqual(t['pnl'],round(10/(0.012*1.015)*0.024*0.985-10,2))
        b=C.scoreboard(s); self.assertEqual((b['closed'],b['wins']),(1,1)); self.assertAlmostEqual(b['avg_vs_sol'],C.ret(t)-0.5,4)
    def test_v1_trades_keep_their_90_days(self):
        s=self.fresh(); t={'mint':'MCULT','symbol':'CULT','pool':'POOL1','opened':NOW.isoformat(),'entry':0.01,'units':990,'sol_entry':200,
                           'version':'v1','cost':0.01,'status':'open','last':0.01,'marks':{}}
        s['trades'].append(t)
        C.update_trades(s,NOW+dt.timedelta(days=90),Fake(),200.0,log=lambda *a:None); self.assertEqual(t['status'],'closed')
    def test_board_and_once_a_day(self):
        s=self.fresh()
        rows,_=C.run(s,NOW,Fake(),send=lambda p:None,log=lambda *a:None)
        p=C.board_payload(s,rows,NOW,200.0); f=p['embeds'][0]['fields']
        self.assertIn("Passing Murad's screen today (1)",f[0]['name']); self.assertIn('$CULT',f[0]['value']); self.assertIn('waiting',f[0]['value'])
        self.assertTrue(all(len(x['value'])<=1024 for x in f)); self.assertLessEqual(len(p['embeds'][0]['description']),4096)
        rows[0]['ok']=False; rows[0]['checks'][0]=('Age 90 days',False)
        f=C.board_payload(s,rows,NOW,200.0)['embeds'][0]['fields']; self.assertIn('Closest',f[1]['name']); self.assertIn('Age 90 days',f[1]['value'])
        self.assertTrue(C.ran_today(s,NOW+dt.timedelta(hours=3))); self.assertFalse(C.ran_today(s,NOW+dt.timedelta(hours=15)))
        self.assertEqual((C.summary(s)['passing'],C.summary(s)['buy_trigger']),(['CULT'],[]))

class PaperOnly(unittest.TestCase):
    def test_no_real_trading_code(self):
        src=Path(C.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap','raydium.io/'):
            self.assertNotIn(word,src)

if __name__=='__main__': unittest.main()
