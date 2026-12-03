import unittest, datetime as dt, os, tempfile
from pathlib import Path
os.environ['NO_SLEEP']='1'
import cult as C, radar as R
C.SEEDS=()

NOW=dt.datetime(2026,12,3,16,0,tzinfo=dt.timezone.utc)
DAY=86400

def candles(closes, vol=300000, start_days_ago=None):
    """Daily candles, newest first like GeckoTerminal. closes oldest -> newest."""
    n=len(closes); start=int(NOW.timestamp())-(start_days_ago if start_days_ago is not None else n-1)*DAY
    rows=[[start+i*DAY,c,c,c,c,vol] for i,c in enumerate(closes)]
    return {'data':{'attributes':{'ohlcv_list':list(reversed(rows))}}}

def survivor(days=400):
    """Rises to 1.0, crashes 80% to 0.2, recovers to 0.5."""
    up=[0.1+0.9*i/99 for i in range(100)]; down=[1-0.8*i/99 for i in range(100)]; back=[0.2+0.3*i/(days-201) for i in range(days-200)]
    return up+down+back

TOK={'mcap':40e6,'liq':1.5e6,'price':0.5,'symbol':'CULT','name':'Cult','top_pool':'POOL1'}
INFO={'categories':['Meme','Solana Ecosystem'],'holders':60000,'top10':18.0,'mint_authority':'no','freeze_authority':'no',
      'twitter_handle':'cult','telegram_handle':'cult','websites':['https://cult.example']}
RUG={'risks':[{'name':'LP Unlocked','level':'danger'},{'name':'Low amount of LP providers','level':'warn'}]}

class History(unittest.TestCase):
    def test_crash_and_bounce(self):
        h=C.history(candles(survivor()),NOW)
        self.assertEqual(h['days'],399); self.assertAlmostEqual(h['crash'],0.8,2); self.assertAlmostEqual(h['bounce'],2.5,1)
        self.assertAlmostEqual(h['from_ath'],-0.5,2); self.assertEqual(h['vol_days'],30); self.assertEqual(h['vol_median'],300000)
    def test_still_falling_has_no_bounce(self):
        h=C.history(candles([1.0]*200+[1-0.9*i/199 for i in range(200)]),NOW)
        self.assertGreater(h['crash'],0.85); self.assertAlmostEqual(h['bounce'],1.0)
    def test_empty(self):
        self.assertIsNone(C.history({},NOW)); self.assertIsNone(C.history(candles([0,0]),NOW))

class Judge(unittest.TestCase):
    def test_survivor_passes(self):
        ok,checks,sc,parts=C.judge(TOK,INFO,C.history(candles(survivor()),NOW),RUG)
        self.assertTrue(ok,[c for c in checks if not c[1]]); self.assertIn(('No RugCheck dangers',True),checks)   # LP warnings ignored
        self.assertTrue(0<sc<=100)
    def test_needs_rugcheck(self):
        self.assertFalse(C.judge(TOK,INFO,C.history(candles(survivor()),NOW),None)[0])
    def test_each_filter_fails(self):
        h=C.history(candles(survivor()),NOW)
        cases=[(TOK,INFO,C.history(candles(survivor(150)),NOW)),                                # too young
               (TOK,INFO,C.history(candles([0.5+0.001*i for i in range(400)]),NOW)),             # never crashed
               (dict(TOK,mcap=2e6),INFO,h),(dict(TOK,mcap=9e8),INFO,h),(dict(TOK,liq=2e5),INFO,h),
               (TOK,dict(INFO,top10=65.0),h),(TOK,dict(INFO,top10=None),h),(TOK,dict(INFO,mint_authority='yes'),h),
               (TOK,dict(INFO,holders=4000),h),(TOK,INFO,C.history(candles(survivor(),vol=20000),NOW))]
        for tok,info,hh in cases: self.assertFalse(C.judge(tok,info,hh,RUG)[0],(tok,info))
        self.assertFalse(C.judge(TOK,INFO,h,{'risks':[{'name':'Freeze Authority still enabled','level':'danger'}]})[0])
    def test_holder_growth_counts_once_known(self):
        h=C.history(candles(survivor()),NOW)
        hist=[[(NOW-dt.timedelta(days=d)).date().isoformat(),c] for d,c in ((30,50000),(10,55000),(0,60000))]
        g=C.holder_growth(hist,NOW); self.assertAlmostEqual(g,0.2)
        self.assertIsNone(C.holder_growth([[(NOW-dt.timedelta(days=3)).date().isoformat(),58000],hist[-1]],NOW))                                       # under 7 days of history
        self.assertEqual(C.judge(TOK,INFO,h,RUG,g)[3]['growth'],20)

def pools_payload(rows, px=0.5):
    data=[]; inc=[]
    for addr,mint,sym,mc in rows:
        data.append({'id':'solana_'+addr,'type':'pool','attributes':{'address':addr,'name':sym+' / SOL','base_token_price_usd':str(px),'reserve_in_usd':'900000',
                     'market_cap_usd':str(mc),'pool_created_at':'2025-01-01T00:00:00Z','volume_usd':{'h1':'1000'},'transactions':{'h1':{}}},
                     'relationships':{'base_token':{'data':{'id':'solana_'+mint}}}})
        inc.append({'id':'solana_'+mint,'type':'token','attributes':{'symbol':sym}})
    return {'data':data,'included':inc}

class Fake:
    def __init__(self, sol=200.0, price=0.5):
        self.sol=sol; self.price=price; self.calls=[]
    def __call__(self, url):
        self.calls.append(url)
        if 'sort=h24_volume_usd_desc&page=1' in url:
            return pools_payload([('POOL1','MCULT','CULT',40e6),('POOL2','MUTIL','UTIL',40e6),('POOL3','MTINY','TINY',1e5)])
        if '/pools?' in url: return {'data':[]}
        if 'tokens/multi/' in url:
            return {'data':[{'attributes':{'address':m,'symbol':s,'market_cap_usd':'40000000','total_reserve_in_usd':'1500000','price_usd':str(self.price)},
                             'relationships':{'top_pools':{'data':[{'id':'solana_'+p}]}}} for m,s,p in (('MCULT','CULT','POOL1'),('MUTIL','UTIL','POOL2'))]}
        if 'tokens/MCULT/info' in url:
            return {'data':{'attributes':{'categories':['Dog','Animal'],'holders':{'count':'60000','distribution_percentage':{'top_10':'18'}},
                                          'mint_authority':'no','freeze_authority':'no','twitter_handle':'cult'}}}
        if 'tokens/MUTIL/info' in url: return {'data':{'attributes':{'categories':['DeFi'],'holders':{'count':'90000'}}}}
        if 'ohlcv/day' in url: return candles(survivor())
        if 'rugcheck' in url: return RUG
        if 'simple/networks' in url: return {'data':{'attributes':{'token_prices':{C.SOL:str(self.sol)}}}}
        if 'pools/multi/' in url: return pools_payload([('POOL1','MCULT','CULT',40e6)],self.price)
        raise AssertionError(url)

class Run(unittest.TestCase):
    def setUp(self):
        self.hook=C.HOOK; C.HOOK=''
        self.addCleanup(setattr,C,'HOOK',self.hook)
    def test_scan_keeps_meme_coins_only(self):
        s={'holders':{},'trades':[]}; rows=C.scan(s,NOW,Fake(),log=lambda *a:None)
        self.assertEqual([r['symbol'] for r in rows],['CULT']); self.assertTrue(rows[0]['ok'])
        self.assertEqual(s['holders']['MCULT'],[['2026-12-03',60000]])
        self.assertEqual(s['universe'],{'MCULT':'CULT'})
    def test_meme_tags(self):
        for tags,meme in ((['Dog','Animal'],True),(['Murad Picks'],True),(['Bonk Flippers'],True),([],False),(['DeFi'],False),
                          (['Liquid Staking Tokens'],False),(['Stablecoins'],False),(['Decentralized Application'],False),(['Cat'],True),(['Pump Fun','Ai Agents'],True),(['Inu'],True)):
            self.assertEqual(C.is_meme({'categories':tags}),meme,tags)
    def test_preview_buys_and_posts_nothing(self):
        s=C.load(Path(tempfile.mkdtemp())/'none.json'); sent=[]
        rows,new=C.run(s,NOW,Fake(),send=sent.append,log=lambda *a:None,preview=True)
        self.assertEqual((len(rows),new,sent,s['trades']),(1,[],[],[]))
    def test_paper_trade_life(self):
        s=C.load(Path(tempfile.mkdtemp())/'none.json'); sent=[]
        rows,new=C.run(s,NOW,Fake(),send=sent.append,log=lambda *a:None)
        self.assertEqual(len(new),1); t=new[0]
        self.assertEqual((t['entry'],t['sol_entry'],t['status']),(0.5,200.0,'open')); self.assertIn('CULT COIN',sent[0]['embeds'][0]['title'])
        C.run(s,NOW+dt.timedelta(days=1),Fake(),send=sent.append,log=lambda *a:None)
        self.assertEqual(len(s['trades']),1)                                                  # no second buy while it's held
        C.run(s,NOW+dt.timedelta(days=31),Fake(sol=220,price=0.6),send=sent.append,log=lambda *a:None)
        self.assertIn('30',t['marks']); self.assertIn('30-day check',sent[-1]['embeds'][0]['title'])
        C.run(s,NOW+dt.timedelta(days=90),Fake(sol=300,price=1.0),send=sent.append,log=lambda *a:None)
        self.assertEqual(t['status'],'closed'); self.assertIn('90-day sell',sent[-2]['embeds'][0]['title'])
        self.assertAlmostEqual(t['pnl'],round(10/0.505*1.0*0.99-10,2))
        b=C.scoreboard(s); self.assertEqual((b['closed'],b['wins']),(1,1)); self.assertAlmostEqual(b['avg_vs_sol'],C.ret(t)-0.5,4)
        self.assertEqual(len([x for x in s['trades'] if x['status']=='open']),1)              # passes again after the sell: new buy
    def test_board_and_once_a_day(self):
        s=C.load(Path(tempfile.mkdtemp())/'none.json')
        rows,_=C.run(s,NOW,Fake(),send=lambda p:None,log=lambda *a:None)
        p=C.board_payload(s,rows,NOW,200.0); f=p['embeds'][0]['fields']
        self.assertIn('Passing every filter today (1)',f[0]['name']); self.assertIn('$CULT',f[0]['value'])
        self.assertTrue(all(len(x['value'])<=1024 for x in f))
        rows[0]['ok']=False; rows[0]['checks'][0]=('Age 90 days',False)
        f=C.board_payload(s,rows,NOW,200.0)['embeds'][0]['fields']; self.assertIn('Closest',f[1]['name']); self.assertIn('Age 90 days',f[1]['value'])
        self.assertTrue(C.ran_today(s,NOW+dt.timedelta(hours=3))); self.assertFalse(C.ran_today(s,NOW+dt.timedelta(hours=15)))
        self.assertEqual(C.summary(s)['passing'],['CULT'])

class PaperOnly(unittest.TestCase):
    def test_no_real_trading_code(self):
        src=Path(C.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap','raydium.io/'):
            self.assertNotIn(word,src)

if __name__=='__main__': unittest.main()
