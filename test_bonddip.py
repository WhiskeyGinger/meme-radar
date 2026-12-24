import copy, datetime as dt, json, os, unittest
from pathlib import Path
os.environ['NO_SLEEP']='1'
import bonddip as D, fibchart as F
REAL_DRAW=F.draw; F.draw=lambda *a,**k: None             # no browser in the unit tests

T0=dt.datetime(2026,12,24,12,0,tzinfo=dt.timezone.utc)
MINT='Ab11111111111111111111111111111111111111pump'; POOL='POOL1'
def at(m): return T0+dt.timedelta(minutes=m)
def coin(**k): return {'pool':POOL,'born':T0.isoformat(),'symbol':'DIP','name':'Dip Coin','seen':T0.isoformat(),**k}
def q(px, buys=30, sells=10, liq=40000): return {'price':px,'liq':liq,'mcap':px*1e6,'buys5':buys,'sells5':sells,'vol5':5000}
def report(**k): return {'topHolders':[{'owner':'w%d'%i,'address':'a%d'%i,'pct':1.5-i*0.13} for i in range(8)],'totalHolders':900,'risks':[],'creator':'CR',**k}

class World:
    """Fake internet: one coin whose price the test sets."""
    def __init__(self, rep=None, twins=()): self.px=1.0; self.buys=30; self.sells=10; self.liq=40000; self.rep=report() if rep is None else rep; self.twins=twins; self.posts=[]; self.pics=[]; self.alive=True
    def fetch(self, url):
        if 'new_pools' in url: return {'data':[]}
        if 'rugcheck' in url:
            if self.rep=='down': raise OSError()
            return self.rep
        if 'search' in url: return {'pairs':list(self.twins)}
        other={'baseToken':{'address':'X'},'pairAddress':'Y','priceUsd':'1'}
        if not self.alive: return [other]
        return [other,{'baseToken':{'address':MINT},'pairAddress':'WRONG','priceUsd':'99'},
                {'baseToken':{'address':MINT},'pairAddress':POOL,'priceUsd':str(self.px),'liquidity':{'usd':self.liq},'marketCap':self.px*1e6,'txns':{'m5':{'buys':self.buys,'sells':self.sells}},'volume':{'m5':5000}}]
    def post(self, p, mid=None, pic=None): self.posts.append((mid,p)); self.pics.append(pic); return True if mid else 'm%d'%len(self.posts)

def play(w, prices, s=None, start=31, post=True, every=0.5):
    s=s or D.load('/nonexistent')
    if MINT not in s['coins'] and not s['trades']: s['coins'][MINT]=coin()
    for i,p in enumerate(prices):
        px,b,sl=p if isinstance(p,tuple) else (p,30,10); w.px,w.buys,w.sells=px,b,sl
        D.tick(s,at(start+i*every),w.fetch,w.post if post else None,log=lambda *a:None)
    return s
SETUP=[1.0,1.5,2.0,(1.6,20,40),(1.42,20,40),(1.5,30,20)]          # 1 -> 2, dips to 58% given back, bounces 5.6% with buyers back

class Settings(unittest.TestCase):
    def test_file_is_valid_and_is_the_golden_zone(self):
        c=D.load_settings(); self.assertEqual((c['buy']['zone_top'],c['buy']['zone_bottom'],c['sell']['stop_level']),(0.5,0.65,0.786))
    def test_nonsense_is_refused(self):
        for sec,k,v in (('buy','zone_top',0.7),('sell','stop_level',0.6),('sell','target_level',0.6),('buy','min_run',1.0),('sell','max_minutes',0)):
            c=copy.deepcopy(D.CFG); c[sec][k]=v
            with self.assertRaises(ValueError,msg=k): D.check_settings(c)

class Zone(unittest.TestCase):
    def test_levels(self):
        self.assertAlmostEqual(D.level(10,100,0.618),44.38); self.assertAlmostEqual(D.level(10,100,0.65),41.5)
    def test_buys_the_bounce_from_the_zone(self):
        s=play(World(),SETUP); self.assertEqual(len(s['trades']),1); t=s['trades'][0]; self.assertEqual(t['failed'],[])
        self.assertAlmostEqual(t['target'],2.0); self.assertAlmostEqual(t['stop'],(2-0.786)*0.98)
    def test_touching_the_zone_is_not_enough(self): self.assertEqual(play(World(),SETUP[:-1])['trades'],[])
    def test_no_buy_without_a_double(self): self.assertEqual(play(World(),[1,1.5,(1.7,20,40),(1.3,20,40),(1.38,30,10)])['trades'],[])
    def test_no_buy_after_breaking_786(self): self.assertEqual(play(World(),[1,2,(1.4,20,40),(1.15,20,40),(1.4,30,10),(1.5,30,10)])['trades'],[])
    def test_new_high_after_a_break_allows_a_new_dip(self):
        s=play(World(),[1,2,(1.1,20,40),2.5,(1.75,20,40),(1.65,20,40),(1.75,30,20)]); self.assertEqual(len(s['trades']),1); self.assertAlmostEqual(s['trades'][0]['hi'],2.5)
    def test_no_buy_when_sellers_lead_or_selling_grows(self):
        self.assertEqual(play(World(),SETUP[:-1]+[(1.5,20,30)])['trades'],[]); self.assertEqual(play(World(),SETUP[:-1]+[(1.5,60,50)])['trades'],[])
    def test_too_young(self): self.assertEqual(play(World(),SETUP,start=5)['trades'],[])
    def test_bounced_too_far(self): self.assertEqual(play(World(),SETUP[:-1]+[(1.7,30,20)])['trades'],[])

class Safety(unittest.TestCase):
    def rejected(self, w):
        s=play(w,SETUP); self.assertEqual(len(s['trades']),1); self.assertEqual(w.posts,[],'a rejected coin must never be posted'); return s['trades'][0]['failed']
    def test_each_check(self):
        big=report(topHolders=[{'owner':'w%d'%i,'address':'a%d'%i,'pct':5-i*0.4} for i in range(10)])
        self.assertEqual(self.rejected(World(big)),['top10'])
        self.assertEqual(self.rejected(World(report(mintAuthority='X'))),['authority'])
        self.assertEqual(self.rejected(World(report(rugged=True))),['danger'])
        self.assertEqual(self.rejected(World(report(insiderNetworks=[{'size':9}]))),['bundled'])
        self.assertEqual(self.rejected(World(report(topHolders=[{'owner':'CR','address':'a','pct':8}]))),['creator'])
        w=World(); w.liq=9000; self.assertEqual(self.rejected(w),['liquidity'])
        old={'chainId':'solana','baseToken':{'address':'OLD','symbol':'DIP','name':'x'},'marketCap':9e6,'pairCreatedAt':1000}
        self.assertEqual(self.rejected(World(twins=[old])),['copycat'])
    def test_flagged_wallet(self):
        D.R.FLAGGED={'w3'}
        try: self.assertEqual(self.rejected(World()),['flagged_wallet'])
        finally: D.R.FLAGGED=set()
    def test_no_report_no_buy(self): self.assertEqual(play(World('down'),SETUP)['trades'],[])
    def test_lp_unlocked_is_ignored(self):
        self.assertEqual(play(World(report(risks=[{'name':'Large Amount of LP Unlocked','level':'danger'}])),SETUP)['trades'][0]['failed'],[])

class Sells(unittest.TestCase):
    def after(self, prices, every=0.5):
        w=World(); s=play(w,SETUP); play(w,prices,s,start=35,every=every); return s['trades'][0],w,s
    def test_target_is_the_old_high(self):
        t,w,_=self.after([1.9,2.05]); z=t['legs']['zone']; self.assertEqual(z['why'],'target'); self.assertGreater(D.result(t),0.25)
        self.assertAlmostEqual(D.result(t),2.05/1.5*0.98/1.02-1,places=6)               # 2% cost each side at $40K liquidity
        self.assertIn('PROFIT',json.dumps(w.posts[-2][1])); self.assertEqual(w.posts[-1][0],t['msg'])   # sell card, then the buy card is updated
    def test_stop_under_786(self):
        t,_,_=self.after([1.2]); self.assertEqual(t['legs']['zone']['status'],'open'); t,_,_=self.after([1.18]); self.assertEqual(t['legs']['zone']['why'],'stop'); self.assertLess(D.result(t),0)
    def test_time_limit(self):
        t,_,_=self.after([1.5]*5,every=30); self.assertEqual(t['legs']['zone']['why'],'time'); self.assertEqual(t['legs']['fixed']['why'],'time')
    def test_two_sells_are_kept_apart(self):
        t,_,_=self.after([2.01]); self.assertEqual(t['legs']['zone']['status'],'closed'); self.assertEqual((t['legs']['fixed']['status'],t['status']),('open','open'))
    def test_dead_pool_is_a_total_loss(self):
        w=World(); s=play(w,SETUP); w.alive=False; D.tick(s,at(60),w.fetch,w.post,log=lambda *a:None); t=s['trades'][0]
        self.assertEqual((t['status'],t['legs']['zone']['why'],D.result(t)),('closed','dead',-1.0))
    def test_price_outage_is_not_a_dead_pool(self):
        w=World(); s=play(w,SETUP); D.tick(s,at(60),lambda u: (_ for _ in ()).throw(OSError()),w.post,log=lambda *a:None); self.assertEqual(s['trades'][0]['status'],'open')
    def test_never_bought_twice(self):
        _,_,s=self.after([2.05,(1.4,20,40),(1.5,30,20)]); self.assertEqual(len(s['trades']),1)

class Cards(unittest.TestCase):
    def test_every_message_is_a_container_within_limits(self):
        w=World(); s=play(w,SETUP); play(w,[2.05],s,start=36)
        for p in [x[1] for x in w.posts]+[D.board_card(s,at(40)),D.rules_card()]:
            self.assertEqual(p['flags'],32768); self.assertNotIn('embeds',p); self.assertNotIn('content',p); self.assertEqual(p['components'][-1]['type'],17)
            n=[0,0]
            def walk(x):
                for c in x: n[0]+=1; n[1]+=len(c.get('content','')); walk(c.get('components',[]))
            walk(p['components']); self.assertLessEqual(n[0],40); self.assertLessEqual(n[1],4000)
    def test_buy_card_shows_the_plan(self):
        w=World(); s=play(w,SETUP); x=json.dumps(w.posts[0][1],ensure_ascii=False)
        for k in ('Evidence','Market','Safety','Why','Price since call','Sell target','Stop',MINT,'https://pump.fun/coin/'): self.assertIn(k,x)
    def test_symbol_cannot_ping_or_format(self): self.assertEqual(D.clean('@everyone **x**'),'everyone x')
    def test_board_splits_rejected_from_bought(self):
        w=World(report(mintAuthority='X')); s=play(w,SETUP); play(w,[1.1],s,start=36); r=D.report(s)
        self.assertEqual((r['golden_zone']['picks'],r['rejected']['finished'],r['rejected_by_check']['authority']['finished']),(0,1,1))
    def test_works_without_a_channel(self): self.assertEqual(len(play(World(),SETUP,post=False)['trades']),1)

class Chart(unittest.TestCase):
    def tearDown(self): F.draw=lambda *a,**k: None
    def test_bars(self):
        b=[]
        for t,p in ((0,1),(30,3),(60,0.5),(299,2),(300,4)): F.add_bar(b,t,p)
        self.assertEqual(b,[[0,1,3,0.5,2],[300,2,4,2,4]])
    def test_fib_uses_the_same_points_as_the_buy(self):
        got=[]; F.draw=lambda *a,**k: got.append((a,k))
        s=play(World(),SETUP); t=s['trades'][0]; a,k=got[0]
        self.assertEqual((a[2],a[3]),(t['lo'],t['hi'])); self.assertEqual(k['buy'][1],t['entry']); self.assertEqual(k['stop'],t['stop']); self.assertIsNone(k['sell'])
        self.assertEqual((min(b[3] for b in a[1]),max(b[2] for b in a[1])),(t['lo'],t['hi']))
    def test_anchor_is_the_low_the_run_started_from(self):
        self.assertEqual(F.anchors([[0,5,5,4,4],[1,4,4,1,2],[2,2,9,2,8],[3,8,8,3,4]],1,9),(1,2))
    def test_call_goes_out_first_then_the_chart_is_added(self):
        F.draw=lambda *a,**k: '/x.png'; w=World(); play(w,SETUP)
        self.assertEqual(w.pics,[None,'/x.png']); self.assertNotIn('attachment://',json.dumps(w.posts[0][1])); self.assertIn('attachment://fib.png',json.dumps(w.posts[1][1])); self.assertEqual(w.posts[1][0],'m1')
    def test_sale_shows_on_both_cards_and_candles_are_dropped(self):
        F.draw=lambda *a,**k: '/x.png'; w=World(); s=play(w,SETUP); play(w,[2.05],s,start=36)
        self.assertEqual(w.pics[-2:],['/x.png']*2); self.assertNotIn('bars',s['trades'][0]); self.assertNotIn('bars',s['coins'][MINT])
    def test_open_call_is_refreshed_once_per_candle(self):
        F.draw=lambda *a,**k: '/x.png'; w=World(); s=play(w,SETUP); n=len(w.posts); play(w,[1.5]*19,s,start=35.5)     # candles start at 35 and 40
        self.assertEqual(len(w.posts)-n,2); self.assertTrue(all(m=='m1' for m,_ in w.posts[n:])); self.assertEqual(w.posts[-1][1]['allowed_mentions']['users'],[])
    def test_no_picture_still_posts(self):
        w=World(); play(w,SETUP); self.assertEqual(len(w.posts),2); self.assertNotIn('attachment://',json.dumps(w.posts))
    def test_refused_picture_falls_back(self):
        seen=[]
        def post(p,mid=None,pic=None): seen.append(pic); return not pic
        self.assertTrue(D.post_with_chart(post,lambda ch:{},'/x.png','m1')); self.assertEqual(seen,['/x.png',None])
    def test_rejected_coins_keep_no_candles(self): self.assertNotIn('bars',play(World(report(mintAuthority='X')),SETUP)['trades'][0])
    def test_drawing_never_raises(self): self.assertIsNone(REAL_DRAW('X',[[0]]*9,1,2,1))
    def test_labels_do_not_overlap(self):
        y=F.spread([10,12,14,470,475],31,14,470); self.assertTrue(all(b-a>=31 for a,b in zip(y,y[1:]))); self.assertLessEqual(y[-1],470)
    def test_symbol_is_escaped(self): self.assertNotIn('<b>$<script>',F.page('<script>',[[i*120,1,2,1,2] for i in range(5)],1,2,1e6))
    def test_send_picture(self):
        import tempfile
        f=tempfile.NamedTemporaryFile(suffix='.png'); f.write(b'PNGDATA'); f.flush(); got=[]
        class A:
            def __enter__(s): return s
            def __exit__(s,*a): return False
            def read(s): return b'{"id":"9"}'
        D.send('https://h/x',{'username':'u','components':[]},'5',f.name,opener=lambda r,timeout: got.append(r) or A())
        self.assertEqual(got[0].method,'PATCH'); self.assertIn(b'PNGDATA',got[0].data); self.assertIn(b'"filename": "fib.png"',got[0].data); self.assertNotIn(b'username',got[0].data)

class PaperOnly(unittest.TestCase):
    def test_no_order_code(self):
        src=Path(D.__file__).read_text().lower()
        for k in ('private_key','keypair','sendtransaction','swap/v','sign('): self.assertNotIn(k,src)

if __name__=='__main__': unittest.main()
