import unittest, datetime as dt
import wallets as W, smart as S
NOW=dt.datetime(2026,12,7,12,tzinfo=dt.timezone.utc); T=(NOW-dt.timedelta(hours=3)).isoformat()
def rug_e(n): return {'rugs':n,'ok':0,'rate':1.0,'last':T,'coins':[(T,'JESUS',str(i),'rug',2.0) for i in range(n-1)]+[(T,'WARREN','w','rug',2.0)]}
def smart_e(): return {'wins':3,'rugs':0,'flat':1,'n':4,'rate':0.75,'rug_rate':0,'last':T,'flips':1,'flip_checked':2,
                       'coins':[(T,'MOON','m%d'%i,'win',1.0,3.2) for i in range(3)]+[(T,'MEH','x','flat',1.0,1.1)]}

class Lists(unittest.TestCase):
    def setUp(self):
        for k,v in (('MIN_WINS',3),('WATCH_WINS',2)): old=getattr(S,k); setattr(S,k,v); self.addCleanup(setattr,S,k,old)   # v1 thresholds
    def test_rug_list_has_every_wallet_and_counts_repeats(self):
        w={'A'*44:rug_e(5),'B'*44:{**rug_e(2),'rate':1.0}}
        md=W.list_md(w,NOW)
        self.assertIn('**1 flagged**',md); self.assertIn('**1 on watch**',md); self.assertIn('$JESUS ×4, $WARREN',md)
        self.assertIn('https://solscan.io/account/'+'A'*44,md); self.assertIn('https://solscan.io/account/'+'B'*44,md)
    def test_rug_board_has_see_all_button(self):
        b=W.list_button(177)[0]['components'][0]
        self.assertEqual((b['style'],b['label']),(5,'📋 See all 177 wallets')); self.assertTrue(b['url'].endswith('wallets-data/flagged.md'))
    def test_smart_list(self):
        md=S.list_md({'C'*44:smart_e()},frozenset(),NOW)
        self.assertIn('**1 smart**',md); self.assertIn('3 of 4',md); self.assertIn('1 of 2',md); self.assertIn('$MOON (3.2x)',md)
    def test_smart_list_leaves_out_flagged(self):
        self.assertIn('**0 smart**',S.list_md({'C'*44:smart_e()},frozenset({'C'*44}),NOW))
    def test_with_list_adds_to_existing_row(self):
        rows=S.with_list(S.coin_buttons('M',{'pool':'P'}),4)
        self.assertEqual(len(rows),1); self.assertEqual(rows[0]['components'][-1]['url'],S.LIST_URL)
        self.assertEqual(len(S.coin_buttons('M',{'pool':'P'})[0]['components']),2)      # original left untouched
    def test_smart_button(self): self.assertTrue(S.list_button(3)[0]['components'][0]['url'].endswith('smart-data/smart.md'))
    def test_pipes_in_names_cant_break_the_table(self):
        e=rug_e(3); e['coins'][0]=(T,'A|B','z','rug',1.0); self.assertNotIn('A|B',W.list_md({'D'*44:e},NOW))

if __name__=='__main__': unittest.main()
