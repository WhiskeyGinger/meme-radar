import unittest, datetime as dt, urllib.parse
from pathlib import Path
import os
os.environ['NO_SLEEP']='1'
import botsim as B, radar as R
from test_radar import NOW, pool, tok, zero_costs

def jup(rates, fail=()):
    """Fake quote endpoint. rates[(in,out)] = raw units out per raw unit in; pairs in `fail` have no route."""
    calls=[]
    def fetch(url):
        q=dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query)); pair=(q['inputMint'],q['outputMint']); calls.append(pair)
        if pair in fail: raise ValueError('no route')
        return {'outAmount':str(int(int(q['amount'])*rates[pair])),'priceImpactPct':'-0.012'}
    fetch.calls=calls
    return fetch

class BotDryRun(unittest.TestCase):
    T={'mint':'M','symbol':'FROG','pnl':None}
    def test_buy_then_sell(self):
        t=dict(self.T); f=jup({(B.USDC,'M'):1000,('M',B.USDC):0.00095})            # 5% lost on an instant round trip
        d=B.buy(t,NOW,f)
        self.assertEqual((d['tokens'],d['instant_back'],d['buy_impact']),(10_000_000_000,9.5,0.012))
        self.assertAlmostEqual(d['roundtrip_cost'],1-(9.5-2*B.NETWORK_FEE)/10)
        B.sell(t,NOW,jup({('M',B.USDC):0.0013}))                                    # price up 30%
        self.assertEqual((d['usd_out'],d['pnl']),(13.0,round(3-2*B.NETWORK_FEE,2)))
        self.assertIs(B.buy(t,NOW,f),d); self.assertEqual(len(f.calls),2)           # never quoted twice
    def test_failures_are_recorded_not_raised(self):
        t=dict(self.T); B.buy(t,NOW,jup({},fail={(B.USDC,'M')})); self.assertIn('error',t['dry']); B.sell(t,NOW,jup({})); self.assertNotIn('sold_at',t['dry'])
        t=dict(self.T); B.buy(t,NOW,jup({(B.USDC,'M'):1000})); self.assertIn('back_error',t['dry'])
        B.sell(t,NOW,jup({},fail={('M',B.USDC)})); self.assertIn('sell_error',t['dry']); self.assertNotIn('pnl',t['dry'])
        self.assertEqual(B.report([dict(t,pnl=-7.0)])['unsellable'],1)
    def test_practice_trades_are_not_quoted(self):
        t=dict(self.T,practice=True); self.assertIsNone(B.buy(t,NOW,jup({}))); self.assertNotIn('dry',t)
    def test_report_and_board(self):
        a=dict(self.T,pnl=-3.0,dry={'tokens':1,'roundtrip_cost':0.04,'pnl':-3.6,'buy_impact':0.01,'sell_impact':0.02})
        b=dict(self.T,pnl=4.0,dry={'tokens':1,'roundtrip_cost':0.06,'pnl':3.2})
        r=B.report([a,b,dict(self.T,pnl=1.0)])
        self.assertEqual((r['quoted'],r['finished'],r['wins'],r['bot_pnl'],r['paper_pnl_same_trades'],r['bot_minus_paper'],r['avg_roundtrip_cost']),
                         (2,2,1,-0.4,1.0,-1.4,0.05))
        self.assertIn('−$0.40',B.board_rows([a,b])); self.assertIsNone(B.board_rows([dict(self.T)]))
    def test_dry_run_only(self):
        src=Path(B.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','/swap/v1/swap','swap-instructions','wallet_key'):
            self.assertNotIn(word,src)
        self.assertTrue(B.QUOTE_URL.endswith('/quote'))

class RadarHooks(unittest.TestCase):
    """The radar quotes a dry-run buy right after its paper buy and a dry-run sell right after its paper sell."""
    P={'mint':'M','pool':'P','symbol':'FROG','price':1.0}
    def setUp(self): zero_costs(self)
    def fetch(self, px, rate):
        q=jup({(B.USDC,'M'):1/px,('M',B.USDC):rate})          # 6-decimal token: raw units per raw unit
        def f(url):
            if 'pools/multi' in url: return {'data':[pool('P','M','FROG',px=px)],'included':[tok('M','FROG')]}
            return q(url)
        return f
    def test_buy_and_sell_hooks(self):
        s={'trades':[]}; t=R.open_after_post(s,self.P,NOW,self.fetch(1.0,0.99),lambda: NOW)
        self.assertEqual(t['dry']['tokens'],10_000_000)
        R.sell_after_post(s,t,1.6,NOW+dt.timedelta(hours=1),self.fetch(1.5,1.45),lambda: NOW+dt.timedelta(hours=1),lambda p:'m',lambda m,p:None)
        self.assertEqual((t['pnl'],t['dry']['pnl']),(5.0,round(4.5-2*B.NETWORK_FEE,2)))
        self.assertEqual(R.summary(s)['bot_dry_run']['finished'],1)
        self.assertIn('bot_pnl',R.ledger_csv(s).splitlines()[0])
        names=[f['name'] for f in R.board_payload(s,NOW)['embeds'][0]['fields']]; self.assertTrue(any(n.startswith('🤖') for n in names))
    def test_practice_buys_are_not_quoted(self):
        s={'trades':[]}; t=R.open_practice(s,self.P,NOW,self.fetch(1.0,0.99),lambda: NOW); self.assertNotIn('dry',t)

class BotChannel(unittest.TestCase):
    T={'mint':'M','symbol':'FROG','pnl':4.0}
    def test_posts_once_and_board(self):
        t=dict(self.T); B.buy(t,NOW,jup({(B.USDC,'M'):1000,('M',B.USDC):0.00095})); sent=[]
        post=lambda h,p: sent.append(p) or 'id%d'%len(sent)
        self.assertEqual(R.bot_post(t,B.buy_embed,'hook',post),'id1'); self.assertIsNone(R.bot_post(t,B.buy_embed,'hook',post))
        self.assertIn('round-trip cost',sent[0]['embeds'][0]['description']); self.assertEqual(sent[0]['username'],'Odds & Ends · Bot Dry Run')
        B.sell(t,NOW,jup({('M',B.USDC):0.0013})); R.bot_post(t,B.sell_embed,'hook',post)
        self.assertIn('bot vs paper',sent[1]['embeds'][0]['description']); self.assertEqual(len(sent),2)
        self.assertIsNone(R.bot_post(dict(self.T),B.buy_embed,'hook',post))                      # no dry result, nothing posted
        s={'trades':[t]}; ed=[]
        self.assertEqual(R.update_bot_board(s,NOW,'hook',post,lambda h,m,p: ed.append(m) or True),'posted')
        self.assertEqual(R.update_bot_board(s,NOW,'hook',post,lambda h,m,p: ed.append(m) or True),'unchanged')
        self.assertEqual(R.update_bot_board({'trades':[]},NOW,''),'no_webhook')
    def test_failure_embeds(self):
        t=dict(self.T); B.buy(t,NOW,jup({},fail={(B.USDC,'M')})); self.assertIn('no quote',B.buy_embed(t)['title'])
        t=dict(self.T); B.buy(t,NOW,jup({(B.USDC,'M'):1000},fail={('M',B.USDC)})); self.assertIn('No way to sell',B.buy_embed(t)['description'])
        B.sell(t,NOW,jup({},fail={('M',B.USDC)})); self.assertIn("couldn't sell",B.sell_embed(t)['title'])

class FlaggedSkip(unittest.TestCase):
    """2026-12-07: the 🤖 bot skips coins with a 🛡️ Rug Intel flagged wallet among the top holders, and says so."""
    W='9R3m89gXeC6BWc2aN9CFqWDZA5WUJP3umQUerC7gjoFs'
    def test_flagged_holders(self):
        self.assertEqual(R.flagged_holders([[self.W,2.5,False],['OK',9.0,False]],{self.W}),[[self.W,2.5]])
        self.assertEqual(R.flagged_holders(None,{self.W}),[])
    def test_skip_is_listed_tracked_and_kept_out_of_totals(self):
        t=dict(mint='M',symbol='FROG',pnl=-6.0,bot_skip={'reason':'flagged_wallet','wallets':[[self.W,2.5]]})
        B.buy(t,NOW,jup({(B.USDC,'M'):1000,('M',B.USDC):0.00095}))
        e=B.buy_embed(t); self.assertIn('SKIP',e['title']); self.assertIn('flagged',e['title'])
        self.assertIn('Rug Intel flagged list',e['description']); self.assertIn('9R3m…joFs',e['description']); self.assertIn('2.5%',e['description'])
        B.sell(t,NOW,jup({('M',B.USDC):0.0004}))                                   # price fell 60%
        self.assertIn('Skipping saved',B.sell_embed(t)['description'])
        ok=dict(mint='N',symbol='OK',pnl=4.0,dry={'tokens':1,'pnl':3.0})
        r=B.report([t,ok]); self.assertEqual((r['finished'],r['bot_pnl'],r['skipped_flagged'],r['skipped_finished']),(1,3.0,1,1))
        self.assertLess(r['skipped_would_have_pnl'],0)
        self.assertEqual(r['bot_pnl_if_bought_flagged'],round(3.0+t['dry']['pnl'],2))
        v=B.board_embed([t,ok],NOW)['fields'][0]['value']
        self.assertIn('Skipped (🛡️ Rug Intel flagged wallet):** 1',v); self.assertIn('Total profit skipping flagged wallets:** **+$3.00**',v)
        self.assertIn('skipping saved',v)
        self.assertIn('skipped: flagged_wallet',R.ledger_csv({'trades':[dict(t,opened=NOW.isoformat())]}))
    def test_older_trades_count_from_their_safety_record(self):
        old=dict(mint='X',symbol='MRV',pnl=-9.0,safety={'would_block':['heavy_selling','flagged_wallet']},dry={'tokens':1,'pnl':-9.74})
        ok=dict(mint='N',symbol='OK',pnl=4.0,dry={'tokens':1,'pnl':6.18})
        r=B.report([old,ok]); self.assertEqual((r['bot_pnl'],r['bot_pnl_if_bought_flagged'],r['skipped_flagged']),(6.18,-3.56,1))
    def test_after_post_hook_marks_early_quote(self):
        zero_costs(self); s={'trades':[]}; P={'mint':'M','pool':'P','symbol':'FROG','price':1.0}
        q=jup({(B.USDC,'M'):1,('M',B.USDC):0.99})
        f=lambda url: {'data':[pool('P','M','FROG',px=1.0)],'included':[tok('M','FROG')]} if 'pools/multi' in url else q(url)
        quote=R.early_quote(P,f,lambda: NOW)
        t=R.open_after_post(s,P,NOW,f,lambda: NOW,quote=quote,skip=[[self.W,1.0]])
        self.assertEqual(t['dry']['skipped'],'flagged_wallet'); self.assertEqual(t['dry']['flagged'],[[self.W,1.0]])
        t2=R.open_after_post(s,dict(P,mint='M'),NOW,f,lambda: NOW,quote=R.early_quote(P,f,lambda: NOW))
        self.assertNotIn('skipped',t2['dry'])

if __name__=='__main__': unittest.main()
