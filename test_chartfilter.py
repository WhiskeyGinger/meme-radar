import base64, datetime as dt, os, unittest
os.environ['NO_SLEEP']='1'
import chartfilter as F

NOW=dt.datetime(2026,12,10,12,0,tzinfo=dt.timezone.utc)
MINT='So11111111111111111111111111111111111111112'.replace('So1','Ab1')

def candles(closes):
    """1-minute candles [t, o, h, l, c] from a list of closes."""
    out=[]; prev=closes[0]
    for i,c in enumerate(closes):
        o=prev; out.append([1000+60*i,o,max(o,c)*1.01,min(o,c)*0.99,c]); prev=c
    return {'data':{'attributes':{'ohlcv_list':list(reversed(out))}}}

REAL=[1,1.1,1.2,1.15,1.3,1.4,1.2,1.1,1.05,1.15,1.25,1.3,1.22,1.35,1.45]      # runs, dips ~25%, gets bought back
STAIRS=[1+0.05*i for i in range(15)]                                             # straight up, no red candles
FLAT=[1.0]*15

class Chart(unittest.TestCase):
    def test_real_chart_passes(self):
        c=F.chart(candles(REAL)); self.assertTrue(all(ok for _,ok in F.chart_checks(c,30)),F.chart_checks(c,30))
    def test_staircase_fails(self):
        c=F.chart(candles(STAIRS)); bad=[t for t,ok in F.chart_checks(c,30) if not ok]
        self.assertTrue(any('red' in t for t in bad)); self.assertTrue(any('dip' in t for t in bad))
    def test_flat_fails_on_movement(self):
        c=F.chart({'data':{'attributes':{'ohlcv_list':[[1000+60*i,1,1,1,1] for i in range(15)]}}})
        self.assertFalse(dict((t.split(' ',1)[1],ok) for t,ok in F.chart_checks(c,30))['of candles move'])
    def test_few_buyers_fails(self):
        c=F.chart(candles(REAL)); self.assertFalse(F.chart_checks(c,5)[-1][1])
    def test_unreadable(self):
        self.assertIsNone(F.chart({})); self.assertFalse(F.chart_checks(None,30)[0][1])

class Mayhem(unittest.TestCase):
    def acct(self, mint, flag, n=300):
        b=bytearray(n); raw=F.b58dec(mint); b[43:75]=raw
        if n>F.MAYHEM_AT: b[F.MAYHEM_AT]=flag
        return lambda m,params: {'value':{'data':[base64.b64encode(bytes(b)).decode(),'base64']}}
    def test_flag(self):
        p={'dex':'pumpswap','pool':'P','mint':MINT}
        self.assertTrue(F.mayhem(p,self.acct(MINT,1))); self.assertFalse(F.mayhem(p,self.acct(MINT,0)))
    def test_old_pool_without_flag(self):
        self.assertFalse(F.mayhem({'dex':'pumpswap','pool':'P','mint':MINT},self.acct(MINT,1,n=243)))
    def test_wrong_layout_is_unknown(self):
        other='So11111111111111111111111111111111111111112'
        self.assertIsNone(F.mayhem({'dex':'pumpswap','pool':'P','mint':MINT},self.acct(other,1)))
    def test_raydium_never_mayhem(self):
        self.assertFalse(F.mayhem({'dex':'raydium-cp','pool':'P','mint':MINT},None))

class Fees(unittest.TestCase):
    def test_estimate(self):
        F.HELIUS_KEY='k'
        txs=[{'fee':5000+995000,'nativeTransfers':[{'toUserAccount':next(iter(F.JITO_TIPS)),'amount':1000000}]}]*100   # 0.002 SOL each
        pools={'data':[{'attributes':{'transactions':{'h24':{'buys':1500,'sells':1000}}}},{'attributes':{'transactions':{'h24':{'buys':300,'sells':200}}}}]}
        self.assertEqual(F.fees_sol({'pool':'P','mint':MINT},lambda u:pools,lambda u:txs),6.0)
    def test_no_key(self):
        F.HELIUS_KEY=''; self.assertIsNone(F.fees_sol({'pool':'P','mint':MINT},None,None))

class SinglePool(unittest.TestCase):
    def test_single_pool_answer_is_read(self):
        one={'data':{'attributes':{'address':'POOL','base_token_price_usd':'1'},'relationships':{'base_token':{'data':{'id':'solana_'+MINT}},'dex':{'data':{'id':'pumpswap'}}}},'included':[]}
        rows=F.R.pools(F.one_pool(one)); self.assertEqual((rows[0]['pool'],rows[0]['mint'],rows[0]['dex']),('POOL',MINT,'pumpswap'))

class Trades(unittest.TestCase):
    def r(self): return {'p':{'mint':MINT,'symbol':'CF','pool':'P','dex':'pumpswap','liq':30000,'mcap':80000,'price':1.0},'checks':[('x',True)]}
    def test_take_profit_is_profit(self):
        s=F.load('/nonexistent'); t=F.open_trade(s,self.r(),1.0,NOW)
        self.assertEqual(F.step(t,1.6,NOW+dt.timedelta(minutes=4)),'take'); self.assertEqual(F.verdict(t)[0],'✅ PROFIT')
        b=F.scoreboard(s); self.assertEqual((b['wins'],b['losses']),(1,0))
    def test_stop_is_loss(self):
        s=F.load('/nonexistent'); t=F.open_trade(s,self.r(),1.0,NOW)
        self.assertEqual(F.step(t,0.65,NOW+dt.timedelta(minutes=4)),'stop'); self.assertEqual(F.verdict(t)[0],'❌ LOSS')
    def test_half_hour_limit(self):
        s=F.load('/nonexistent'); t=F.open_trade(s,self.r(),1.0,NOW)
        self.assertIsNone(F.step(t,1.1,NOW+dt.timedelta(minutes=29))); self.assertEqual(F.step(t,1.1,NOW+dt.timedelta(minutes=30)),'time')

class Discord(unittest.TestCase):
    def test_rules_message_lists_every_filter(self):
        txt=str(F.rules_payload(NOW))
        for k in ('Graduated','Stonk.fun','LaunchLab','$10K','4+ SOL','Mayhem','real chart','+50%','−30%','30 minutes'): self.assertIn(k,txt)
    def test_board_shows_profit_or_loss_per_pick(self):
        s=F.load('/nonexistent'); r=Trades().r()
        a=F.open_trade(s,r,1.0,NOW); F.step(a,1.6,NOW)
        b=F.open_trade(s,dict(r,p=dict(r['p'],symbol='LOS')),1.0,NOW); F.step(b,0.6,NOW)
        txt=str(F.board_payload(s,[],NOW)); self.assertIn('✅ PROFIT',txt); self.assertIn('❌ LOSS',txt); self.assertIn('Every pick',txt)
    def test_keep_posts_then_edits(self):
        F.HOOK='h'; s={}; calls=[]
        post=lambda p: calls.append('post') or '1'; edit=lambda mid,p: calls.append('edit') or True
        self.assertEqual(F.keep(s,'rules',{},post,edit),'posted'); self.assertEqual(F.keep(s,'rules',{},post,edit),'edited')

if __name__=='__main__': unittest.main()
