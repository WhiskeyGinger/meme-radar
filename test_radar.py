import json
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

def zero_costs(tc):
    """Turn every trading cost off for a test (all three tiers), restoring them afterwards."""
    for k in ('COST','COST_MID','COST_THIN'):
        tc.addCleanup(setattr,R,k,getattr(R,k)); setattr(R,k,0.0)

SAFE={'risks':[{'name':'Mutable metadata','level':'warn'}],'score':101,'lpLockedPct':100}

_HOLD=None
def setUpModule():      # these tests are about everything else: a coin without candles is sent (test_skipgate.py tests the hold)
    global _HOLD; import os; _HOLD=os.environ.get('SKIP_HOLD'); os.environ['SKIP_HOLD']='off'; __import__('radar').SKIP_SEEN.clear(); __import__('radar').GRAD_RULES=False   # test_graduate_rules.py tests the rules
def tearDownModule():
    import os; os.environ.pop('SKIP_HOLD',None); __import__('radar').GRAD_RULES=True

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
        zero_costs(self)
        p={'mint':'M','pool':'P','symbol':'FROG','price':1.0}
        s={'trades':[]}; t=R.open_trade(s,p,NOW)
        self.assertEqual((t['tp'],t['sl'],t['max_hours']),(0.5,0.3,24))
        self.assertIsNone(R.update_trade(t,1.49,NOW+dt.timedelta(hours=1)))
        self.assertEqual(R.update_trade(t,1.5,NOW+dt.timedelta(hours=2)),'take_profit')
        self.assertEqual((t['status'],t['pnl'],t['exit']),('closed',5.0,1.5)); self.assertIsNone(R.update_trade(t,3.0,NOW+dt.timedelta(hours=3)))
        s={'trades':[]}; t=R.open_trade(s,p,NOW)
        self.assertEqual(R.update_trade(t,0.7,NOW+dt.timedelta(hours=1)),'stop_loss'); self.assertEqual(t['pnl'],-3.0)
        s={'trades':[]}; t=R.open_trade(s,p,NOW)
        self.assertIsNone(R.update_trade(t,1.1,NOW+dt.timedelta(hours=23,minutes=59)))
        self.assertEqual(R.update_trade(t,1.1,NOW+dt.timedelta(hours=24)),'time_limit'); self.assertEqual(t['pnl'],1.0)
    def test_earlier_rules_trades_finish_under_their_own_rules(self):
        zero_costs(self)
        s={'trades':[]}; t=R.open_trade(s,{'mint':'M','pool':'P','symbol':'FROG','price':1.0},NOW)
        for k in ('tp','sl','max_hours'): del t[k]                       # a trade opened before 2026-11-29
        self.assertEqual(R.update_trade(t,2.0,NOW+dt.timedelta(hours=1)),'took $10 out at 2x'); self.assertAlmostEqual(t['units'],5.0)
        self.assertIsNone(R.update_trade(t,1.2,NOW+dt.timedelta(days=2)))   # no 24 h limit for old trades
        self.assertEqual(R.update_trade(t,0.4,NOW+dt.timedelta(days=3)),'stopped out at −50%')
        self.assertEqual((t['status'],t['pnl']),('closed',2.0))
    def test_changed_rules_do_not_rewrite_open_trades(self):
        s={'trades':[]}; t=R.open_trade(s,{'mint':'M','pool':'P','symbol':'FROG','price':1.0},NOW)
        old=R.TAKE_PROFIT; R.TAKE_PROFIT=1.0; self.addCleanup(setattr,R,'TAKE_PROFIT',old)
        self.assertEqual(R.update_trade(t,1.6,NOW+dt.timedelta(hours=1)),'take_profit')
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
        s=R.load(Path(d,'s.json')); posted=[]; edits=[]
        clock=lambda: NOW+dt.timedelta(seconds=20)                         # the post goes out 20 s after the scan
        kw=dict(log=lambda *a:None,clock=clock,post=lambda p: posted.append(p) or 'm1',edit=lambda mid,p: edits.append((mid,p)))
        n,top=R.tick(s,NOW,fetch,lambda h,p:sent.append(p) or True,**kw)
        self.assertEqual(n,1); e=sent[0]['embeds'][0]; self.assertTrue(e['title'].endswith('🐸 MEME RADAR · $GIGACAT'))
        self.assertIn('🚨 Viral signal: 7 coins named "GIGACAT"',e['description']); self.assertIn('✅ Mint revoked',e['description'])
        buy=sent[0]['embeds'][1]; self.assertEqual(buy['title'],'🟢 BUY · $GIGACAT · paper trade v2')
        self.assertIn('Spotted at **$0.001**',buy['description']); self.assertIn('price right after this post',buy['description'])
        self.assertIn('+50% take profit · 🛑 −30% stop loss · ⏰ 24 h',buy['description'])
        t=s['trades'][0]                                                   # bought at the price fetched after the post, not the scan price
        self.assertEqual((t['version'],t['spotted_price'],t['entry'],t['spotted_at'],t['posted_at'],t['opened']),
                         ('v2',0.001,0.002,NOW.isoformat(),clock().isoformat(),clock().isoformat()))
        self.assertEqual(t['buy_move'],1.0)
        R.tick(s,NOW+dt.timedelta(minutes=1),fetch,lambda h,p:sent.append(p) or True,**kw)
        self.assertEqual((len(sent),posted),(1,[]))                         # same price as the buy: no sell
        later={'data':[pool('PX','MX','GIGACAT',px=0.0031)],'included':[tok('MX','GIGACAT')]}
        after={'data':[pool('PX','MX','GIGACAT',px=0.0033)],'included':[tok('MX','GIGACAT')]}
        def fetch2(url):
            if 'pools/multi' in url: return after if url.endswith('?include=base_token') and 'PX?' in url and posted else later
            return fetch(url)
        R.tick(s,NOW+dt.timedelta(minutes=2),fetch2,lambda h,p:sent.append(p) or True,**kw)
        sig=posted[0]['embeds'][0]; self.assertEqual(sig['title'],'🔴 SELL · $GIGACAT · 🎯 Take profit')
        self.assertIn('Sell signal at **$0.0031**',sig['description']); self.assertNotIn('content',posted[0])   # no PING_ROLE_ID set in tests
        self.assertEqual(posted[0]['components'][0]['components'][0]['label'],'Sell on Pump.fun')
        self.assertNotIn('content',edits[0][1]); self.assertIn('components',edits[0][1])   # the edit keeps the button, doesn't re-ping
        self.assertEqual((t['status'],t['exit'],t['signal']['price'],t['reason']),('closed',0.0033,0.0031,'take_profit'))  # sold at the after-post price
        self.assertEqual(edits[0][0],'m1'); sell=edits[0][1]['embeds'][0]
        self.assertIn('Spotted at $0.001 · 🟢 BUY posted 20s later · bought at $0.002 (+100.0% since spotted)',sell['description'])
        self.assertIn('sold right after this post at $0.0033',sell['description'])
        self.assertIn('✅ Win:',sell['description']); self.assertIn('v2 Scoreboard: 1 finished · **100%** win rate',sell['description'])
        btn=sent[0]['components'][0]['components'][0]                     # buy alert carries the Pump.fun link button
        self.assertEqual((btn['type'],btn['style'],btn['label'],btn['url']),(2,5,'Buy on Pump.fun','https://pump.fun/coin/MX'))

class Fixes(unittest.TestCase):
    def test_costs_make_paper_trades_realistic(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'X','price':1.0,'liq':200000}
        R.open_trade(s,p,NOW); t=s['trades'][0]
        self.assertAlmostEqual(t['units'],10/1.015); self.assertEqual(t['cost'],0.015)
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

class Scoreboard(unittest.TestCase):
    def trades(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'A','price':1.0}
        for i,exit_ in enumerate((1.6,0.6,1.2,None)):
            t=R.open_trade(s,dict(p,symbol='C%d'%i),NOW); t['version']='v2'
            if exit_: R.update_trade(t,exit_,NOW+dt.timedelta(hours=25 if exit_==1.2 else 1))
        R.open_trade(s,dict(p,symbol='PR'),NOW,practice=True)
        old=R.open_trade(s,dict(p,symbol='OLD'),NOW); [old.pop(k) for k in ('tp','sl','max_hours')]; R.update_trade(old,0.4,NOW+dt.timedelta(hours=1))
        return s
    def test_win_rate_average_return_and_total(self):
        s=self.trades(); b=R.scoreboard(s)
        self.assertEqual((b['trades'],b['closed'],b['open'],b['wins'],b['losses']),(4,3,1,2,1))
        self.assertAlmostEqual(b['win_rate'],2/3,places=3)
        pnls=[t['pnl'] for t in s['trades'][:3]]; self.assertEqual(b['pnl'],round(sum(pnls),2)); self.assertAlmostEqual(b['avg_return'],sum(pnls)/30,places=3)
        self.assertEqual(b['reasons'],{'take_profit':1,'stop_loss':1,'time_limit':1}); self.assertEqual(b['best']['symbol'],'C0')
        self.assertEqual(R.scoreboard(s,current=False)['closed'],1); self.assertEqual(R.scoreboard(s,practice=True)['trades'],1)
        self.assertIsNone(R.scoreboard({'trades':[]})['win_rate'])
        sm=R.summary(s); self.assertTrue(sm['paper_only']); self.assertEqual(sm['scoreboard'],b); self.assertIn('live',sm)
        json_ok=__import__('json').dumps(sm)
    def test_board_message_is_edited_in_place(self):
        s=self.trades(); posted=[]; edits=[]
        post=lambda h,p: posted.append(p) or '123'
        self.assertEqual(R.update_board(s,NOW,'https://hook',post,None),'posted'); self.assertEqual(s['board']['id'],'123')
        e=posted[0]['embeds'][0]; d=e['description']+'\n'+'\n'.join(f['name']+'\n'+f['value'] for f in e['fields'])
        for want in ('**Win rate:** 67%','**Average return per trade:**','**Total P&L:**','**Open now:** 1 trade','Earlier rules','Small sample'):
            self.assertIn(want,d)
        self.assertEqual(R.update_board(s,NOW,'https://hook',post,None),'unchanged')
        R.open_trade(s,{'mint':'N','pool':'Q','symbol':'B','price':1.0},NOW)
        self.assertEqual(R.update_board(s,NOW,'https://hook',post,lambda h,m,p: edits.append(m) or True),'edited'); self.assertEqual(edits,['123'])
        s['board_dirty']=True
        self.assertEqual(R.update_board(s,NOW,'https://hook',post,lambda h,m,p:'missing'),'posted')   # deleted -> new message
        self.assertEqual(R.update_board(s,NOW,'',post,None),'no_webhook')
    def test_ledger_keeps_every_trade(self):
        s=self.trades(); s['trades'][0]['closed']='2026-01-01T00:00:00+00:00'
        d=tempfile.mkdtemp(); s=dict(R.load(Path(d,'none.json')),trades=s['trades']); R.save(s,NOW,Path(d,'s.json')); self.assertEqual(len(R.load(Path(d,'s.json'))['trades']),6)
        rows=R.ledger_csv(s).strip().splitlines(); self.assertEqual(len(rows),7); self.assertTrue(rows[0].startswith('opened,closed,symbol'))
        self.assertIn('take_profit',R.ledger_csv(s))

class PostTimed(unittest.TestCase):
    """v2: buy right after the 🟢 BUY post, sell right after the 🔴 SELL post, 24 h timed from the BUY post."""
    P={'mint':'M','pool':'P','symbol':'FROG','price':1.0}
    def setUp(self):
        zero_costs(self)
    def px(self, *prices):
        it=iter(prices)
        def fetch(url):
            v=next(it)
            if isinstance(v,Exception): raise v
            return {'data':[pool('P','M','FROG',px=v)],'included':[tok('M','FROG')]}
        return fetch
    def test_buy_uses_price_after_post(self):
        s={'trades':[]}; posted=NOW+dt.timedelta(seconds=40)
        t=R.open_after_post(s,self.P,NOW,self.px(1.1),lambda: posted)
        self.assertEqual((t['entry'],t['spotted_price'],t['posted_at'],t['opened'],t['status']),(1.1,1.0,posted.isoformat(),posted.isoformat(),'open'))
        self.assertAlmostEqual(t['units'],10/1.1); self.assertAlmostEqual(t['buy_move'],0.1)
        self.assertIsNone(R.sell_rule(t,1.6,NOW+dt.timedelta(hours=1)))              # +45% from the post price is not +50%
        self.assertEqual(R.sell_rule(t,1.66,NOW+dt.timedelta(hours=1)),'take_profit')
        self.assertEqual(R.sell_rule(t,0.77,NOW+dt.timedelta(hours=1)),'stop_loss')
        self.assertIsNone(R.sell_rule(t,1.1,NOW+dt.timedelta(hours=24)))             # 24 h counts from the post, not the scan
        self.assertEqual(R.sell_rule(t,1.1,posted+dt.timedelta(hours=24)),'time_limit')
    def test_missing_price_waits_for_next_check(self):
        s=R.load(Path(tempfile.mkdtemp(),'s.json')); t=R.open_after_post(s,self.P,NOW,self.px(R.urllib.error.URLError('x')),lambda: NOW)
        self.assertEqual((t['status'],t['entry']),('buying',None)); self.assertEqual(R.value(t),10)
        self.assertEqual(R.scoreboard(s)['open'],1)
        R.tick(s,NOW+dt.timedelta(minutes=1),lambda u: {'data':[pool('P','M','FROG',px=1.2)],'included':[tok('M','FROG')]} if 'pools/multi' in u else {'data':[]},
               lambda h,p:True,log=lambda *a:None,clock=lambda: NOW,post=lambda p:'x',edit=lambda m,p:None)
        self.assertEqual((t['status'],t['entry']),('open',1.2))
    def test_sell_uses_price_after_post_and_failed_post_still_sells(self):
        for mid in ('m9',None):
            s={'trades':[]}; t=R.open_after_post(s,self.P,NOW,self.px(1.0),lambda: NOW); edits=[]
            R.sell_after_post(s,t,0.69,NOW+dt.timedelta(hours=2),self.px(0.6),lambda: NOW+dt.timedelta(hours=2,seconds=5),lambda p: mid,lambda m,p: edits.append(m))
            self.assertEqual((t['status'],t['reason'],t['exit'],t['pnl']),('closed','stop_loss',0.6,-4.0))
            self.assertAlmostEqual(t['sell_move'],0.6/0.69-1,places=4)
            self.assertEqual(edits,['m9'] if mid else []); self.assertEqual(bool(t['signal'].get('post_failed')),mid is None)
    def test_sell_price_missing_waits(self):
        s=R.load(Path(tempfile.mkdtemp(),'s.json')); t=R.open_after_post(s,self.P,NOW,self.px(1.0),lambda: NOW)
        R.sell_after_post(s,t,1.5,NOW+dt.timedelta(hours=1),self.px(R.urllib.error.URLError('x')),lambda: NOW,lambda p:'m',lambda m,p:None)
        self.assertEqual(t['status'],'selling')
        R.tick(s,NOW+dt.timedelta(hours=1,minutes=1),lambda u: {'data':[pool('P','M','FROG',px=1.4)],'included':[tok('M','FROG')]} if 'pools/multi' in u else {'data':[]},
               lambda h,p:True,log=lambda *a:None,clock=lambda: NOW,post=lambda p:'x',edit=lambda m,p:None)
        self.assertEqual((t['status'],t['exit'],t['reason']),('closed',1.4,'take_profit'))
    def test_versions_stay_separate(self):
        s={'trades':[]}
        old=R.open_trade(s,self.P,NOW); R.update_trade(old,1.5,NOW+dt.timedelta(hours=1))          # v1: priced at the scan
        new=R.open_after_post(s,self.P,NOW,self.px(1.0),lambda: NOW)
        self.assertEqual((R.version_of(old),R.version_of(new)),('v1','v2'))
        self.assertEqual((R.scoreboard(s)['trades'],R.scoreboard(s,version='v1')['closed']),(1,1))
        sm=R.summary(s); self.assertEqual((sm['version'],sm['scoreboard']['version'],sm['v1_scoreboard']['trades']),('v2','v2',1))
        e=R.board_payload(s,NOW)['embeds'][0]; self.assertIn('**Version v2:**',e['description'])
        self.assertIn('v1 (bought at the scan price, before the post), kept separate: 1 trades',e['fields'][-1]['value'])
        rows=R.ledger_csv(s).splitlines(); self.assertIn('version,spotted_at,spotted_price,posted_at',rows[0])
        self.assertTrue(rows[2].split(',')[16]=='v2')

class PaperOnly(unittest.TestCase):
    def test_no_real_trading_code(self):
        src=Path(R.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap','raydium.io/'):
            self.assertNotIn(word,src)

GRAD_INFO={'mint_authority':'no','freeze_authority':'no','developer_holding_percentage':'0.0','twitter_handle':'gradx','telegram_handle':None,
           'websites':[],'launchpad_details':{'completed':True,'completed_at':'2026-11-28T17:50:00Z'}}
def grad_report(pool, top=(4,3,2), insider=False):
    hs=[{'owner':pool,'pct':80.0,'insider':False}]+[{'owner':'W%d'%i,'address':'A%d'%i,'pct':x,'insider':insider} for i,x in enumerate(top)]
    return {'topHolders':hs,'graphInsidersDetected':0,'risks':[],'rugged':False,'totalHolders':450,'mintAuthority':None,'freezeAuthority':None}
def gpool(addr,mint,sym,dex='pumpswap',age_m=10,base=None,px=0.0002,liq=25000,b15=300,s15=150,buyers15=180,vol15=40000):
    p=pool(addr,mint,sym,liq=liq,px=px); a=p['attributes']; a['market_cap_usd']=str(round(px*1e9)) if dex=='pumpswap' else a['market_cap_usd']; a['pool_created_at']=((base or NOW)-dt.timedelta(minutes=age_m)).isoformat()
    a['transactions']['m15']={'buys':b15,'sells':s15,'buyers':buyers15}; a['volume_usd']['m15']=str(vol15)
    p['relationships']['dex']={'data':{'id':dex,'type':'dex'}}; return p

class Graduates(unittest.TestCase):
    def test_safety(self):
        ok,checks,h,dev=R.grad_safety(GRAD_INFO,grad_report('POOL'),'POOL')
        self.assertTrue(ok); self.assertIn(('Top 10 hold 9%',True),checks); self.assertEqual(h,450)   # the pool's own 80% is not a holder
        self.assertFalse(R.grad_safety(dict(GRAD_INFO,developer_holding_percentage='12'),grad_report('POOL'),'POOL')[0])
        self.assertFalse(R.grad_safety(GRAD_INFO,grad_report('POOL',top=(20,10,5)),'POOL')[0])
        self.assertFalse(R.grad_safety(GRAD_INFO,grad_report('POOL',insider=True),'POOL')[0])
        self.assertFalse(R.grad_safety(dict(GRAD_INFO,freeze_authority='yes'),grad_report('POOL'),'POOL')[0])
        self.assertFalse(R.grad_safety(dict(GRAD_INFO,launchpad_details={'completed':False}),grad_report('POOL'),'POOL')[0])
        self.assertFalse(R.grad_safety(GRAD_INFO,dict(grad_report('POOL'),rugged=True),'POOL')[0])
        lp=dict(grad_report('POOL'),risks=[{'name':'Large Amount of LP Unlocked','level':'danger'}])
        self.assertTrue(R.grad_safety(GRAD_INFO,lp,'POOL')[0])                 # false flag on PumpSwap pools
        self.assertFalse(R.grad_safety(GRAD_INFO,dict(lp,risks=lp['risks']+[{'name':'Copycat token','level':'danger'}]),'POOL')[0])
    def test_score_rewards_holding_up_after_boost(self):
        p=R.pools({'data':[gpool('GP','Gpump','GRAD')],'included':[tok('Gpump','GRAD')]})[0]
        self.assertEqual((p['dex'],p['buyers15'],p['vol15']),('pumpswap',180,40000.0)); self.assertTrue(R.is_graduate_pool(p))
        up=R.grad_score(p,0.00016,450,20,4)[0]; down=R.grad_score(p,0.00025,450,20,4)[0]
        self.assertGreater(up,down); self.assertEqual(R.grad_score(p,0.00025,450,20,4)[1]['held'],0)
        self.assertGreater(R.grad_score(p,0,450,None,4)[0],0)                     # unknowns are rescaled, not zero
    def test_grad_price_needs_the_first_minute(self):
        born=NOW-dt.timedelta(minutes=10); first=int(born.timestamp())//60*60
        o={'data':{'attributes':{'ohlcv_list':[[first+120,3,3,3,3,1],[first,2,2,2,2,1]]}}}
        self.assertEqual(R.grad_price(o,born),2.0)
        self.assertEqual(R.grad_price({'data':{'attributes':{'ohlcv_list':[[first+600,3,3,3,3,1]]}}},born),0.0)
    def run_flow(self, age_m=10, quiet=False):
        d=tempfile.mkdtemp(); sent=[]; urls=[]
        now=NOW.replace(hour=8) if quiet else NOW                    # 08 UTC = 2 AM Central (quiet hours)
        launch=gpool('CURVE','Gpump','GRAD',dex='pump-fun',age_m=40,liq=0,base=now)
        grad=gpool('GP','Gpump','GRAD',age_m=age_m,base=now)
        born=now-dt.timedelta(minutes=age_m); first=int(born.timestamp())//60*60
        def fetch(url):
            urls.append(url)
            if 'new_pools' in url: return {'data':[launch,grad],'included':[tok('Gpump','GRAD')]} if 'page=1' in url else {'data':[]}
            if 'trending' in url: return {'data':[]}
            if 'pools/multi' in url: return {'data':[grad],'included':[tok('Gpump','GRAD')]}
            if url.endswith('/info'): return {'data':{'attributes':GRAD_INFO}}
            if 'ohlcv' in url: return {'data':{'attributes':{'ohlcv_list':[[first,0.00015,0,0,0,1]]}}}
            if url.endswith('/report'): return grad_report('GP')
            if 'rugcheck' in url: return SAFE
            raise AssertionError(url)
        s=R.load(Path(d,'s.json')); old=R.ALERT_AT; R.ALERT_AT=101; self.addCleanup(setattr,R,'ALERT_AT',old)
        n,_=R.tick(s,now,fetch,lambda h,p:sent.append(p) or True,log=lambda *a:None,clock=lambda: now)
        return s,n,sent,urls
    def test_end_to_end_alert_with_buy(self):
        s,n,sent,urls=self.run_flow()
        self.assertEqual(n,1); e=sent[0]['embeds']; self.assertEqual(e[0]['title'],'🎓 GRADUATE · $GRAD')
        self.assertIn('Left Pump.fun **10m ago** (filled its curve in 30m)',e[0]['description'])
        self.assertIn('Price vs graduation: **+33.3%**',e[0]['description']); self.assertIn('🔗 X',e[0]['description'])
        self.assertEqual(e[1]['title'],'🟢 BUY · $GRAD · 🎓 Graduates · paper trade v3')
        self.assertEqual(sent[0]['components'][0]['components'][0]['url'],'https://pump.fun/coin/Gpump')
        t=s['trades'][0]; self.assertEqual((t['strategy'],t['practice'],t['version'],t['status']),('graduate',False,'v3','open'))
        self.assertEqual(t['entry'],0.0002); self.assertTrue(any(u.endswith('pools/multi/GP?include=base_token') for u in urls))
        self.assertEqual(R.scoreboard(s,strategy='graduate')['trades'],1); self.assertEqual(R.scoreboard(s)['trades'],0)
        self.assertTrue(any(u.endswith('/report') for u in urls))
        self.assertEqual(R.summary(s)['graduate_scoreboard']['trades'],1)
    def test_graduate_over_score_bar_is_practice_not_posted(self):
        old=R.GRAD_MAX; R.GRAD_MAX=1                                  # every score is over the bar
        try: s,n,sent,_=self.run_flow()
        finally: R.GRAD_MAX=old
        self.assertEqual((n,sent),(0,[]))
        t=[t for t in s['trades'] if t['strategy']=='graduate'][0]
        self.assertTrue(t['practice'] and t['over_bar']); self.assertEqual(R.scoreboard(s,strategy='graduate')['trades'],0)
    def test_score_bar_off_posts_as_before(self):
        old=R.GRAD_MAX; R.GRAD_MAX=0
        try: s,n,sent,_=self.run_flow()
        finally: R.GRAD_MAX=old
        self.assertEqual(n,1)
    def test_v2_graduates_stay_in_their_own_record(self):
        s={'trades':[]}
        for v in ('v2','v3'):
            t=R.open_trade(s,{'mint':'M'+v,'pool':'P','symbol':'G','price':1.0},NOW,strategy='graduate'); t['version']=v
        self.assertEqual(R.scoreboard(s,strategy='graduate')['version'],'v3'); self.assertEqual(R.scoreboard(s,strategy='graduate')['trades'],1)
        sm=R.summary(s); self.assertEqual(sm['v2_graduate_scoreboard']['trades'],1); self.assertEqual(sm['graduate_version'],'v3')
        self.assertEqual(sm['scoreboard']['version'],'v2')            # radar alerts stay v2
        self.assertIn('v3',R.POSTED_VERSIONS)
    def test_fake_market_cap_is_never_posted(self):
        self.assertTrue(R.fake_cap({'mcap':245.06e6,'liq':99500}))        # $P27, 2026-12-24
        self.assertFalse(R.fake_cap({'mcap':2000000,'liq':100000})); self.assertTrue(R.fake_cap({'mcap':2000001,'liq':100000}))
        self.assertTrue(R.fake_cap({'mcap':50000,'liq':0})); self.assertFalse(R.fake_cap({'mcap':60000,'liq':17000}))
        old=R.GRAD_MAX_CAP_LIQ; R.GRAD_MAX_CAP_LIQ=0.0001; self.addCleanup(setattr,R,'GRAD_MAX_CAP_LIQ',old)
        s,n,sent,urls=self.run_flow()
        self.assertEqual((n,sent),(0,[])); self.assertFalse(any('/report' in u for u in urls))
    def test_boost_window_is_skipped(self):
        s,n,sent,urls=self.run_flow(age_m=3)
        self.assertEqual((n,sent),(0,[])); self.assertFalse(any('/report' in u for u in urls))
        self.assertIn('Gpump',s['grads'])                              # tracked, judged after minute 6
    def test_overnight_graduates_are_practice(self):
        s,n,sent,_=self.run_flow(quiet=True)
        self.assertEqual((n,sent),(0,[])); self.assertTrue(any(t['practice'] and t['strategy']=='graduate' for t in s['trades']))
    def test_a_skip_is_not_sent_but_still_tested(self):
        R.SKIP_SEEN.clear(); old=R.SK.judge; R.SK.judge=lambda *a: ('skip','no_run'); self.addCleanup(setattr,R.SK,'judge',old); self.addCleanup(R.SKIP_SEEN.clear)
        s,n,sent,_=self.run_flow()
        self.assertEqual((n,sent),(0,[])); self.assertTrue(any(t['practice'] and t['strategy']=='graduate' for t in s['trades']))
    def test_an_unchecked_coin_waits_and_nothing_is_traded_yet(self):
        R.SKIP_SEEN.clear(); old=R.SK.judge; R.SK.judge=lambda *a: ('wait',None); self.addCleanup(setattr,R.SK,'judge',old); self.addCleanup(R.SKIP_SEEN.clear)
        s,n,sent,_=self.run_flow(); g=s['grads']['Gpump']
        self.assertEqual((n,sent,s['trades']),(0,[],[])); self.assertFalse(g.get('done')); self.assertGreater(g['waiting'],NOW.timestamp())
    def test_sell_and_board_show_graduates(self):
        s={'trades':[]}; t=R.open_trade(s,{'mint':'M','pool':'P','symbol':'G','price':1.0},NOW,strategy='graduate')
        R.update_trade(t,0.6,NOW+dt.timedelta(hours=1)); e=R.sell_embed(t,NOW+dt.timedelta(hours=1),s)   # a v1 trade finishing
        self.assertEqual(e['title'],'🔴 SELL · $G · 🎓 Graduates · 🛑 Stop loss'); self.assertIn('🎓 Graduates v1 Scoreboard: 1 finished',e['description'])
        names=[f['name'] for f in R.board_payload(s,NOW)['embeds'][0]['fields']]; self.assertIn('🎓 Graduates (just left Pump.fun) · v3',names)
        self.assertIn('graduate',R.ledger_csv(s))

class GraduateRugChecks(unittest.TestCase):
    """Fresh RugCheck right before a graduate BUY, safety numbers saved on the trade, and log-only rug filters."""
    def setUp(self): zero_costs(self)
    def state(self, deep_age_m=3):
        born=NOW-dt.timedelta(minutes=12); old=NOW-dt.timedelta(minutes=deep_age_m)
        deep=R.grad_deep(GRAD_INFO,grad_report('GP'),'GP',old)
        return {'grads':{'Gpump':{'pool':'GP','born':born.isoformat(),'symbol':'GRAD','info':GRAD_INFO,'gp':0.00015,'deep':deep}},
                'alerted':{},'trades':[],'pumpborn':{'Gpump':int(born.timestamp())-1800}}
    def run_check(self, s, report=None, trades=None):
        urls=[]; sent=[]
        def fetch(url):
            urls.append(url)
            if 'pools/multi' in url: return {'data':[gpool('GP','Gpump','GRAD',age_m=12)],'included':[tok('Gpump','GRAD')]}
            if url.endswith('/report'):
                if isinstance(report,Exception): raise report
                return report or grad_report('GP')
            if url.endswith('/trades'): return trades or {'data':[]}
            raise AssertionError(url)
        old=R.sleep_between; R.sleep_between=lambda sec: None; self.addCleanup(setattr,R,'sleep_between',old)
        n=R.check_graduates(s,NOW,fetch,lambda h,p: sent.append(p) or True,lambda *a: None,False,False,clock=lambda: NOW)
        return n,urls,sent
    def test_rechecks_rugcheck_before_buying(self):
        s=self.state(); n,urls,_=self.run_check(s)
        self.assertEqual(n,1); self.assertEqual(sum(u.endswith('/report') for u in urls),1)     # the 3-minute-old report was not reused
        t=s['trades'][0]; self.assertEqual(t['safety']['checked_at'],NOW.isoformat()); self.assertTrue(t['checks'])
        self.assertEqual((t['safety']['insiders'],t['safety']['top10'],t['safety']['would_block']),(0,9.0,[]))
    def test_linked_wallets_found_on_recheck_stop_the_buy(self):
        s=self.state(); n,_,sent=self.run_check(s,report=dict(grad_report('GP'),graphInsidersDetected=119))
        self.assertEqual((n,sent,s['trades']),(0,[],[])); self.assertFalse(s['grads']['Gpump']['deep']['ok'])
    def test_no_fresh_report_no_buy(self):
        s=self.state(); n,_,sent=self.run_check(s,report=RuntimeError('rugcheck down'))
        self.assertEqual((n,sent,s['trades']),(0,[],[])); self.assertNotEqual(s['grads']['Gpump'].get('done'),'traded')   # retried next minute
    def test_clone_group(self):
        self.assertEqual(R.clone_group([1.0,1.01,1.02,1.025,5,0.05,0.05,0.05]),4)   # dust wallets under 0.1% are ignored
        self.assertEqual(R.clone_group([]),0)
    def test_facts_and_filters(self):
        rep=dict(grad_report('GP',top=(2.0,)*7+(1.0,)),insiderNetworks=[{'size':12,'type':'transfer'},{'size':4,'type':'transfer'}],
                 creatorTokens=[{'mint':'a'},{'mint':'b'},{'mint':'c'}])
        f=R.grad_facts(rep,'GP',0.0)
        self.assertEqual((f['biggest_network'],f['network_wallets'],f['clone_group'],f['creator_tokens'],f['top10']),(12,16,7,3,15.0))
        self.assertEqual(R.would_block(f,0.2),['wallet_groups','clone_balances','serial_creator','heavy_selling'])
        self.assertEqual(R.would_block(R.grad_facts(grad_report('GP'),'GP',0.0),None),[])
    def test_recent_sells_share(self):
        tr=lambda kind,m,usd:{'attributes':{'kind':kind,'volume_in_usd':str(usd),'block_timestamp':(NOW-dt.timedelta(minutes=m)).isoformat().replace('+00:00','Z')}}
        self.assertEqual(R.recent_sells({'data':[tr('sell',1,2000),tr('sell',5,9000),tr('buy',1,7000)]},NOW,25000),0.08)
        self.assertIsNone(R.recent_sells({},NOW,25000))
    def test_heavy_selling_is_logged_not_blocking(self):
        tr={'data':[{'attributes':{'kind':'sell','volume_in_usd':'5000','block_timestamp':NOW.isoformat()}}]}
        s=self.state(); n,_,_=self.run_check(s,trades=tr)
        self.assertEqual(n,1); self.assertEqual(s['trades'][0]['safety']['would_block'],['heavy_selling'])
        self.assertEqual(s['trades'][0]['safety']['sell_share'],0.2)
    def test_filter_report_and_ledger(self):
        s={'trades':[]}
        for i,(ret,blk) in enumerate(((-0.98,['wallet_groups']),(0.5,['wallet_groups']),(0.5,[]),(-0.3,[]))):
            t=R.open_trade(s,{'mint':'M%d'%i,'pool':'P','symbol':'G%d'%i,'price':1.0},NOW,strategy='graduate')
            t['safety']={'would_block':blk,'insiders':0}; R._close(t,1+ret,NOW,'take_profit' if ret>0 else 'stop_loss')
        r=R.summary(s)['graduate_filters']; w=r['filters']['wallet_groups']
        self.assertEqual((r['trades'],r['rugs'],w['blocked'],w['rugs_blocked'],w['winners_blocked']),(4,1,2,1,1))
        self.assertEqual((w['avg_return_blocked'],w['avg_return_kept']),(-0.24,0.1)); self.assertEqual(r['filters']['any']['blocked'],2)
        csv=R.ledger_csv(s); self.assertIn('would_block',csv.splitlines()[0]); self.assertIn(',wallet_groups,',csv); self.assertIn(',none,',csv)

NOT_FOR_MEMBERS=r'\b(BUY|SELL|SKIP|SOLD|HOLD|Buy|Sell|Sold)\b'      # owner 2026-12-24: these stay off everything members see
class GraduatesMembersChannel(unittest.TestCase):
    """Optional DISCORD_GRADUATES_WEBHOOK: 🎓 Graduates alerts, sells and scoreboard are copied to a members channel."""
    def setUp(self):
        zero_costs(self)
        for k,v in (('GRAD_HOOK','https://members'),('GRAD_PING_ROLE_ID','777'),('PING_ROLE_ID','123')):
            old=getattr(R,k); setattr(R,k,v); self.addCleanup(setattr,R,k,old)
        self.mem=[]; old=R.member_send; self.addCleanup(setattr,R,'member_send',old)
        R.member_send=lambda p,mid=None,picture=None: self.mem.append((p,mid,picture)) or (True if mid else 'g%d'%len(self.mem))
    def test_graduate_call_goes_to_members_as_a_neutral_card(self):
        s,n,sent,_=Graduates.run_flow(self)
        self.assertEqual((n,len(sent)),(1,1)); self.assertEqual([m for _,m,_ in self.mem if m is None],[None],'one call, one post'); self.assertTrue(all(m in (None,'g1') for _,m,_ in self.mem)); self.assertEqual(sent[0]['content'],'<@&123>')      # the owner's channel is unchanged
        p,mid,pic=self.mem[0]; txt=json.dumps(p,ensure_ascii=False); self.assertIsNone(mid); self.assertIn('<@&777>',txt); self.assertEqual(p['allowed_mentions'],{'parse':[],'roles':['777']})
        self.assertNotRegex(txt,NOT_FOR_MEMBERS); self.assertEqual(s['trades'][0]['gcall']['id'],'g1'); json.dumps(s['trades'][0]['gcall'])
    def test_members_channel_still_gets_graduate_when_radar_channel_is_gone(self):
        hooks=[]; old=R.HOOK; R.HOOK='https://gone'; self.addCleanup(setattr,R,'HOOK',old)
        s=GraduateRugChecks.state(self)
        def fetch(url):
            if 'pools/multi' in url: return {'data':[gpool('GP','Gpump','GRAD',age_m=12)],'included':[tok('Gpump','GRAD')]}
            if url.endswith('/report'): return grad_report('GP')
            if url.endswith('/trades'): return {'data':[]}
            raise AssertionError(url)
        old_sb=R.sleep_between; R.sleep_between=lambda sec: None; self.addCleanup(setattr,R,'sleep_between',old_sb)
        n=R.check_graduates(s,NOW,fetch,lambda h,p: hooks.append(h) or h!='https://gone',lambda *a: None,False,False,clock=lambda: NOW)
        self.assertEqual((n,hooks,len(self.mem)),(1,['https://gone'],1)); self.assertEqual(len(s['trades']),1)
        self.assertEqual(s['grads']['Gpump']['done'],'traded')        # not retried every scan any more
    def test_both_channels_refused_means_retry(self):
        s=GraduateRugChecks.state(self); R.member_send=lambda *a: None
        def fetch(url):
            if 'pools/multi' in url: return {'data':[gpool('GP','Gpump','GRAD',age_m=12)],'included':[tok('Gpump','GRAD')]}
            if url.endswith('/report'): return grad_report('GP')
            if url.endswith('/trades'): return {'data':[]}
            raise AssertionError(url)
        old_sb=R.sleep_between; R.sleep_between=lambda sec: None; self.addCleanup(setattr,R,'sleep_between',old_sb)
        n=R.check_graduates(s,NOW,fetch,lambda h,p: False,lambda *a: None,False,False,clock=lambda: NOW)
        self.assertEqual((n,s['trades']),(0,[])); self.assertIsNone(s['grads']['Gpump']['done'])
    def test_no_members_role_means_no_ping(self):
        R.GRAD_PING_ROLE_ID=''
        q=R.for_members(R.payload([{'title':'t'}])); self.assertNotIn('content',q); self.assertEqual(q['allowed_mentions'],{'parse':[]})
    def test_radar_alert_is_not_copied(self):
        s={'trades':[]}; t=R.open_after_post(s,PostTimed.P,NOW,PostTimed.px(self,1.0),lambda: NOW); posts=[]; copied=[]
        old=R.post_message; R.post_message=lambda h,p: copied.append(h) or 'g'; self.addCleanup(setattr,R,'post_message',old)
        R.sell_after_post(s,t,1.6,NOW+dt.timedelta(hours=1),PostTimed.px(self,1.6),lambda: NOW,lambda p: posts.append(p) or 'm',lambda m,p:None)
        self.assertEqual((len(posts),copied),(1,[]))
    def grad_trade(self):
        import gradcard as GC
        s={'trades':[]}; p=PostTimed.P; t=R.open_after_post(s,p,NOW,PostTimed.px(self,1.0),lambda: NOW,strategy='graduate')
        full={'mcap':1e5,'liq':2e4,'buyers15':30,'buys15':60,'sells15':20,'vol15':9e3,**p}
        t['gcall']={'id':'g1','next':0,'v':GC.facts(full,80,1.2,12,[('Mint locked',True)],900,['X'],NOW.timestamp()-3600,NOW,'why')}
        return s,t
    def test_result_updates_the_call_card_and_posts_once_losses_too(self):
        for px,icon in ((1.6,'✅'),(0.5,'❌')):
            self.mem.clear(); s,t=self.grad_trade()
            R.sell_after_post(s,t,px,NOW+dt.timedelta(hours=1),PostTimed.px(self,px),lambda: NOW+dt.timedelta(hours=1),lambda p:'m',lambda m,p:None)
            self.assertEqual(t['status'],'closed'); self.assertEqual([m for _,m,_ in self.mem],['g1',None]); self.assertNotIn('gcall',t)
            call,res=(json.dumps(x[0],ensure_ascii=False) for x in self.mem)
            self.assertIn('RESULT',call); self.assertIn(icon,res); self.assertIn('simulated $10',res); self.assertIn('Scoreboard',res)
            for x in (call,res): self.assertNotRegex(x,NOT_FOR_MEMBERS)
            self.assertNotIn('<@&',res)
    def test_trouble_with_the_members_card_never_touches_the_trade(self):
        def boom(*a): raise ValueError('x')
        R.member_send=boom; s,t=self.grad_trade()
        self.assertFalse(R.refresh_member_call(t,1.1,NOW,lambda u: {}))
        R.sell_after_post(s,t,1.6,NOW+dt.timedelta(hours=1),PostTimed.px(self,1.6),lambda: NOW,lambda p:'m',lambda m,p:None)
        self.assertEqual(t['status'],'closed'); self.assertGreater(t['pnl'],0)
    def test_card_is_redrawn_when_due_and_keeps_the_last_good_chart(self):
        import gradcard as GC
        old=GC.chart; self.addCleanup(setattr,GC,'chart',old); GC.chart=lambda *a: '/x.png'
        s,t=self.grad_trade(); f=lambda u: {}
        self.assertTrue(R.refresh_member_call(t,1.1,NOW,f)); self.assertEqual(self.mem[-1][1:],('g1','/x.png')); self.assertFalse(R.refresh_member_call(t,1.1,NOW+dt.timedelta(minutes=14),f))
        GC.chart=lambda *a: None; n=len(self.mem); self.assertFalse(R.refresh_member_call(t,1.1,NOW+dt.timedelta(minutes=15),f)); self.assertEqual(len(self.mem),n)
        R.member_send=lambda *a: 'missing'; GC.chart=lambda *a: '/x.png'; R.refresh_member_call(t,1.1,NOW+dt.timedelta(minutes=31),f); self.assertNotIn('gcall',t)
    def test_members_board_shows_graduates_only_and_edits_on_change(self):
        s={'trades':[]}; R.open_trade(s,{'mint':'A','pool':'PA','symbol':'R','price':1.0},NOW)
        R.open_after_post(s,PostTimed.P,NOW,PostTimed.px(self,1.0),lambda: NOW,strategy='graduate')
        p=R.grad_board_payload(s,NOW); names=[f['name'] for f in p['embeds'][0]['fields']]
        self.assertNotRegex(json.dumps(p,ensure_ascii=False),NOT_FOR_MEMBERS); self.assertEqual(names[0],'🎓 Graduates (just left Pump.fun) · v3'); self.assertFalse(any('Radar' in n for n in names))
        posted=[]; edits=[]
        post=lambda h,p: posted.append(h) or '55'; edit=lambda h,m,p: edits.append(m) or True
        self.assertEqual(R.update_grad_board(s,NOW,'https://members',post,edit),'posted'); self.assertEqual(s['grad_board']['id'],'55')
        self.assertEqual(R.update_grad_board(s,NOW+dt.timedelta(minutes=1),'https://members',post,edit),'unchanged')
        R.open_after_post(s,dict(PostTimed.P,mint='M2'),NOW,PostTimed.px(self,1.0),lambda: NOW,strategy='graduate')   # a new graduate trade changes the board
        self.assertEqual(R.update_grad_board(s,NOW,'https://members',post,edit),'edited'); self.assertEqual(edits,['55'])
        self.assertEqual(R.update_grad_board(s,NOW,'',post,edit),'no_webhook')

class BuyButton(unittest.TestCase):
    class Resp:
        status=200
        def __enter__(self): return self
        def __exit__(self,*a): return False
    def opener(self, fail_components=False, code=400):
        calls=[]
        def op(req,timeout=None):
            import json; calls.append((req.full_url,json.loads(req.data)))
            if fail_components and 'with_components=true' in req.full_url:
                raise R.urllib.error.HTTPError(req.full_url,code,'bad',{},None)
            return self.Resp()
        return op,calls
    def test_button_sent_with_components_flag(self):
        op,calls=self.opener()
        self.assertTrue(R.deliver('https://discord.com/api/webhooks/1/x',R.payload([{'title':'t'}],buy='MINTpump'),opener=op,sleep=lambda s:None))
        self.assertEqual(len(calls),1); self.assertTrue(calls[0][0].endswith('?wait=true&with_components=true'))
        self.assertEqual(calls[0][1]['components'][0]['components'][0]['url'],'https://pump.fun/coin/MINTpump')
    def test_rejected_button_falls_back_to_plain_link(self):
        op,calls=self.opener(fail_components=True); old=R.PING_ROLE_ID; R.PING_ROLE_ID='123'; self.addCleanup(setattr,R,'PING_ROLE_ID',old)
        self.assertTrue(R.deliver('https://discord.com/api/webhooks/1/x?thread_id=9',R.payload([{'title':'t'}],buy='MINTpump'),opener=op,sleep=lambda s:None))
        self.assertEqual(len(calls),2); url,body=calls[1]
        self.assertNotIn('with_components',url); self.assertNotIn('components',body); self.assertIn('thread_id=9',url)
        self.assertEqual(body['content'],'<@&123>\n[Buy on Pump.fun](<https://pump.fun/coin/MINTpump>)')
        self.assertEqual(body['allowed_mentions'],{'parse':[],'roles':['123']}); self.assertEqual(body['embeds'],[{'title':'t'}])
    def test_messages_without_button_unchanged(self):
        op,calls=self.opener(fail_components=True)
        self.assertNotIn('components',R.payload([{'title':'t'}],ping=False))
        self.assertTrue(R.deliver('https://h/x',R.payload([{'title':'t'}],ping=False),opener=op,sleep=lambda s:None))
        self.assertEqual(len(calls),1); self.assertTrue(calls[0][0].endswith('?wait=true'))
        op2,calls2=self.opener()                                          # a 400 on a plain message is still a plain failure
        def bad(req,timeout=None): calls2.append(1); raise R.urllib.error.HTTPError(req.full_url,400,'bad',{},None)
        self.assertFalse(R.deliver('https://h/x',R.payload([{'title':'t'}]),opener=bad,sleep=lambda s:None)); self.assertEqual(len(calls2),1)
    def test_sell_signal_pings_with_sell_button(self):
        old=R.PING_ROLE_ID; R.PING_ROLE_ID='123'; self.addCleanup(setattr,R,'PING_ROLE_ID',old)
        s={'trades':[]}; t=R.open_after_post(s,PostTimed.P,NOW,PostTimed.px(self,1.0),lambda: NOW); posts=[]
        R.sell_after_post(s,t,1.6,NOW+dt.timedelta(hours=1),PostTimed.px(self,1.6),lambda: NOW,lambda p: posts.append(p) or 'm',lambda m,p:None)
        b=posts[0]['components'][0]['components'][0]
        self.assertEqual((posts[0]['content'],b['label'],b['url']),('<@&123>','Sell on Pump.fun','https://pump.fun/coin/'+t['mint']))
        self.assertIn('this is your cue',posts[0]['embeds'][0]['description'])
    def test_post_message_button_flag_and_fallback(self):
        calls=[]
        class Ok:
            status=200
            def read(self): return b'{"id":"55"}'
            def __enter__(self): return self
            def __exit__(self,*a): pass
        def op(req,timeout=None):
            import json; calls.append((req.full_url,json.loads(req.data)))
            if 'with_components=true' in req.full_url: raise R.urllib.error.HTTPError(req.full_url,400,'bad',{},None)
            return Ok()
        self.assertEqual(R.post_message('https://h/x?thread_id=9',R.payload([{'title':'t'}],ping=False,sell='MINTpump'),opener=op),'55')
        self.assertEqual(len(calls),2); self.assertIn('with_components=true',calls[0][0]); self.assertNotIn('components',calls[1][1])
        self.assertEqual(calls[1][1]['content'],'[Sell on Pump.fun](<https://pump.fun/coin/MINTpump>)'); self.assertIn('thread_id=9',calls[1][0])
        def down(req,timeout=None): calls.append(1); raise R.urllib.error.HTTPError(req.full_url,503,'down',{},None)
        calls.clear(); self.assertIsNone(R.post_message('https://h/x',R.payload([{'title':'t'}],sell='M'),opener=down)); self.assertEqual(len(calls),1)
    def test_edit_message_sends_components_flag(self):
        urls=[]
        class Ok:
            status=200
            def __enter__(self): return self
            def __exit__(self,*a): pass
        def op(req,timeout=None): urls.append(req.full_url); return Ok()
        R.edit_message('https://h/x?thread_id=9','7',R.payload([{'title':'t'}],ping=False,sell='M'),opener=op)
        R.edit_message('https://h/x','7',R.payload([{'title':'t'}],ping=False),opener=op)
        self.assertEqual(urls,['https://h/x/messages/7?thread_id=9&with_components=true','https://h/x/messages/7'])
    def test_outage_does_not_double_post(self):                         # 5xx on the button post: give up, no fallback repost
        calls=[]
        def down(req,timeout=None): calls.append(1); raise R.urllib.error.HTTPError(req.full_url,503,'down',{},None)
        self.assertFalse(R.deliver('https://h/x',R.payload([{'title':'t'}],buy='M'),opener=down,sleep=lambda s:None)); self.assertEqual(len(calls),3)

class ProbeFix(unittest.TestCase):
    def test_workflow_defaults_to_run(self):
        y=Path(R.__file__).with_name('.github').joinpath('workflows','radar.yml').read_text()
        self.assertIn('default: run',y); self.assertNotIn('default: probe',y)
    def test_census_published_gzipped(self):                             # plain census.json tripped push protection (2026-12-09)
        y=Path(R.__file__).with_name('.github').joinpath('workflows','radar.yml').read_text()
        sh=Path(R.__file__).with_name('publish_radar.sh').read_text()   # publish steps live here since the hourly hand-off
        self.assertIn('./publish_radar.sh',y); self.assertIn('FETCH_HEAD:census.json.gz | gunzip',y)
        self.assertIn('gzip -c .state/census.json > "$out/census.json.gz"',sh); self.assertNotIn('census.json"',sh.replace('census.json.gz"',''))
        self.assertIn('retrying without the census backup',sh); self.assertIn('calls_csv',sh)
    def test_probe_saves_nothing(self):
        d=tempfile.mkdtemp(); path=Path(d,'radar.json'); path.write_text('{"alerted": {}, "trades": []}')
        saved=[]; orig=(R.save,R.tick,R.load,R.time.sleep,R.update_board)
        try:
            R.save=lambda s,now,path=None: saved.append(1)
            def tick(s,now,dry=False): s['alerted']['M']=now.isoformat(); return 0,[]
            R.tick=tick; R.load=lambda path=None: {'alerted':{},'trades':[]}; R.time.sleep=lambda x:None
            os.environ['MODE']='probe'; os.environ['PROBE_MINUTES']='0'; R.main()
            self.assertEqual(saved,[])
            os.environ['MODE']='run'; R.MAX_MINUTES_ORIG=R.MAX_MINUTES; R.MAX_MINUTES=0
            R.update_board=lambda *a,**k: None
            R.main(); self.assertTrue(saved)
        finally:
            R.save,R.tick,R.load,R.time.sleep,R.update_board=orig; os.environ.pop('MODE',None); os.environ.pop('PROBE_MINUTES',None)
            if hasattr(R,'MAX_MINUTES_ORIG'): R.MAX_MINUTES=R.MAX_MINUTES_ORIG
    def test_release_probe_marks(self):
        s={'alerted':{'PROBED':'2026-12-01T12:00:00+00:00','POSTED':'2026-12-01T13:00:00+00:00','OLD':'2026-11-30T12:00:00+00:00'},
           'trades':[{'mint':'POSTED','practice':False},{'mint':'PROBED','practice':True}]}
        self.assertEqual(R.release_probe_marks(s),['PROBED']); self.assertEqual(set(s['alerted']),{'POSTED','OLD'}); self.assertTrue(s['probe_marks_released'])

class HonestPrices(unittest.TestCase):
    def test_cost_tiers_by_liquidity(self):
        self.assertEqual(R.cost_for({'liq':200000}),0.015); self.assertEqual(R.cost_for({'liq':50000}),0.02)
        self.assertEqual(R.cost_for({'liq':12000}),0.03); self.assertEqual(R.cost_for({'liq':0,'mcap':5000}),0.03)   # still on the Pump.fun curve
    def test_old_trades_keep_their_flat_cost(self):
        t={'entry':1.0,'units':10/1.015,'cash':0.0,'status':'open','last':1.0}                         # opened before per-trade costs
        self.assertAlmostEqual(R.value(t),10/1.015*(1-0.015))
    def test_practice_trade_uses_a_fresh_price(self):
        zero_costs(self); s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'X','price':1.0,'liq':200000}
        t=R.open_practice(s,p,NOW,fetch=lambda u:{'data':[pool('P','M','X',px=1.2)],'included':[tok('M','X')]},clock=lambda:NOW)
        self.assertTrue(t['practice']); self.assertEqual(t['version'],'v2'); self.assertAlmostEqual(t['entry'],1.2)
        self.assertEqual(t['spotted_price'],1.0); self.assertAlmostEqual(t['buy_move'],0.2)
    def test_practice_trade_waits_when_price_unreadable(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'X','price':1.0,'liq':200000}
        def down(u): raise RuntimeError('x')
        t=R.open_practice(s,p,NOW,fetch=down,clock=lambda:NOW); self.assertEqual(t['status'],'buying')
    def test_median_return_reported(self):
        tr=lambda pnl:{'practice':False,'tp':0.5,'strategy':'radar','version':'v2','status':'closed','pnl':pnl,'symbol':'X'}
        sb=R.scoreboard({'trades':[tr(30.0),tr(-3.0),tr(-3.0)]}); self.assertAlmostEqual(sb['median_return'],-0.3); self.assertAlmostEqual(sb['avg_return'],0.8)
        self.assertIn('practice_v2_scoreboard',R.summary({'trades':[]}))

if __name__=='__main__': unittest.main()
