"""⏸️ The three strategies the owner paused on 2026-12-26: no new buys, open trades still sell, everything else goes on."""
import unittest, os, datetime as dt
from pathlib import Path
os.environ['NO_SLEEP']='1'
import radar as R, breakout as B, copybot as C
import test_radar as TR, test_breakout as TB, test_copybot as TC

def setUpModule(): TR.setUpModule()
def tearDownModule(): getattr(TR,'tearDownModule',lambda: None)()
QUIET=lambda *a: None

class MainBuySignals(unittest.TestCase):
    def setUp(self): self.addCleanup(setattr,R,'RADAR_BUYS',R.RADAR_BUYS)
    def look(self, s, px=0.001, at=TR.NOW, posted=None):
        sent=[]; coin={'data':[TR.pool('PX','MX','GIGACAT',px=px)],'included':[TR.tok('MX','GIGACAT')]}
        def fetch(url):
            if 'new_pools' in url: return {'data':[TR.pool('P%d'%i,'M%d'%i,'GIGACAT',liq=5000) for i in range(6)]+coin['data'],
                                           'included':[TR.tok('M%d'%i,'GIGACAT') for i in range(6)]+coin['included']} if 'page=1' in url else {'data':[]}
            if 'trending' in url: return coin if url.endswith('base_token') else {'data':[]}
            if 'rugcheck' in url: return TR.SAFE
            if '/info' in url: return {'data':{'attributes':{'holders':{'count':1500}}}}
            if 'pools/multi' in url: return coin
            raise AssertionError(url)
        n,_=R.tick(s,at,fetch,lambda h,p: sent.append(p) or True,log=QUIET,clock=lambda: at,
                   post=lambda p: (posted if posted is not None else []).append(p) or 'm1',edit=lambda mid,p: True)
        return n,sent
    def test_no_new_buys_and_resume(self):
        s=R.load(Path('/nonexistent.json')); R.RADAR_BUYS=False
        self.assertEqual(self.look(s),(0,[])); self.assertEqual(s['trades'],[]); self.assertNotIn('MX',s['alerted'])
        R.RADAR_BUYS=True; n,sent=self.look(s)
        self.assertEqual((n,len(s['trades'])),(1,1)); self.assertIn('MEME RADAR',sent[0]['embeds'][0]['title'])
    def test_open_trade_still_sells(self):
        s=R.load(Path('/nonexistent.json')); R.RADAR_BUYS=True; self.look(s); R.RADAR_BUYS=False; posted=[]
        self.look(s,px=0.0031,at=TR.NOW+dt.timedelta(minutes=2),posted=posted)
        self.assertEqual((s['trades'][0]['status'],s['trades'][0]['reason']),('closed','take_profit')); self.assertIn('SELL',posted[0]['embeds'][0]['title'])
    def test_graduates_go_on(self):
        case=next(c for c in vars(TR).values() if isinstance(c,type) and 'test_end_to_end_alert_with_buy' in vars(c))('test_end_to_end_alert_with_buy')
        R.RADAR_BUYS=False; out=unittest.TestResult(); case.run(out); self.assertTrue(out.wasSuccessful(),out.failures+out.errors)
    def test_board_says_so(self):
        s=R.load(Path('/nonexistent.json')); text=lambda: str(R.board_payload(s,TR.NOW))
        R.RADAR_BUYS=True; self.assertNotIn('paused',text()); R.RADAR_BUYS=False; self.assertIn('BUY signals are paused',text())

class VolumeBreakout(unittest.TestCase):
    def setUp(self): self.addCleanup(setattr,B,'PAUSED',B.PAUSED)
    def test_only_sells(self):
        B.PAUSED=True; s=B.load(Path('/nonexistent.json')); sent=[]
        t=B.open_trade(s,{'mint':TB.MINT,'symbol':'FONE','p':TB.pool()},0.001,TB.NOW)
        def fetch(url):
            if 'pools/multi' in url: return {'data':[{'attributes':{'address':'POOLB','base_token_price_usd':'0.0016'},
                                             'relationships':{'base_token':{'data':{'id':'solana_'+TB.MINT}}}}],'included':[]}
            raise AssertionError('scanned while paused: '+url)
        rows,new=B.run(s,TB.NOW+dt.timedelta(minutes=5),fetch=fetch,send=lambda p: sent.append(p) or True,log=QUIET)
        self.assertEqual((rows,new,t['status'],len(sent)),([],[],'closed',1)); self.assertTrue(B.summary(s)['paused'])
        self.assertIn('Paused: no new buys',str(B.board_payload(s,[],TB.NOW)))

class CopyBot(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr,C,'HOLD',C.HOLD); self.case=TC.CopyBot(); self.case.setUp()
    def test_no_buys_no_cards_but_sells(self):
        C.HOLD=True; s={}
        self.assertEqual(self.case.swap(s),'on_hold'); self.assertEqual((self.case.posts,C.state(s)['pos']),([],{}))
        C.HOLD=False; self.assertEqual(self.case.swap(s),'bought'); C.HOLD=True
        self.assertEqual(self.case.swap(s,side='SELL'),'leader_sold'); self.assertIn('ON HOLD',str(C.board_embed(s,TC.NOW))); self.assertTrue(C.report(s)['paused'])

class Workflows(unittest.TestCase):
    def test_paused_unless_the_variable_says_on(self):
        for f,names in (('radar',('RADAR_BUYS','COPY_BUYS')),('breakout',('BREAKOUT_BUYS',))):
            y=Path('.github/workflows/%s.yml'%f).read_text()
            for n in names: self.assertIn("%s: ${{ vars.%s || 'off' }}"%(n,n),y)

if __name__=='__main__': unittest.main()
