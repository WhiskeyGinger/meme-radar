import datetime as dt, os, unittest
import shoen as SH, radar as R

NOW=dt.datetime(2026,12,8,21,0,tzinfo=dt.timezone.utc)
MS=lambda d: int(d.timestamp()*1000)

def pair(mint, sym, cap, born, chain='solana', name=None):
    return {'chainId':chain,'baseToken':{'address':mint,'symbol':sym,'name':name or sym},'marketCap':cap,'pairCreatedAt':born}

class Labels(unittest.TestCase):
    def test_twins_groups_by_coin_and_skips_ours_and_other_chains(self):
        pl={'pairs':[pair('ME','FROG',90_000,MS(NOW)),pair('A','$frog',500_000,MS(NOW-dt.timedelta(days=3))),pair('A','FROG',700_000,MS(NOW-dt.timedelta(days=4))),
                     pair('B','FROG',1_000_000,MS(NOW),chain='base'),pair('C','TOAD',9e9,1,name='frog')]}
        tw=SH.twins(pl,'ME','FROG','Froggy Coin')
        self.assertEqual([g['mint'] for g in tw],['A']); self.assertEqual(tw[0]['mcap'],700_000); self.assertEqual(tw[0]['born'],MS(NOW-dt.timedelta(days=4)))
        self.assertEqual({g['mint'] for g in SH.twins(pl,'ME','XYZ','frog')},{'A','C'})  # same full name counts too
        self.assertEqual(SH.twins(pl,'ME','XYZ','fr'),[])                                 # names under 3 letters don't match

    def test_label_rules(self):
        old=MS(NOW-dt.timedelta(days=2)); new=MS(NOW+dt.timedelta(minutes=5)); me=MS(NOW)
        self.assertEqual(SH.label([],90_000,me),'original')
        self.assertEqual(SH.label([{'mcap':200_000,'born':old}],90_000,me),'copycat')        # older and bigger: we're the vamp
        self.assertEqual(SH.label([{'mcap':5_000,'born':old}],90_000,me),'original')         # a dead older twin doesn't count
        self.assertEqual(SH.label([{'mcap':200_000,'born':new}],90_000,me),'original')       # a bigger but younger twin: they copied us
        self.assertEqual(SH.label([{'mcap':40_000,'born':new},{'mcap':30_000,'born':new}],90_000,me),'crowded')

    def test_pinned_holders(self):
        pinned={'W1':'Shoen','W2':'Trey','W3':'Cupsey'}
        self.assertEqual(SH.pinned_holders('M',[['W1',2.0],['X',1]],pinned,{'W2':{'M':{'in':1.5}},'W3':{'M':{'in':0}}}),['Shoen','Trey'])

    def test_check_takes_only_originals_and_unknown_on_failure(self):
        t={'opened':NOW.isoformat(),'strategy':'graduate'}; p={'mint':'ME','symbol':'FROG','name':'Frog','mcap':90_000}
        r=SH.check(t,p,[],NOW,lambda u: {'pairs':[]},{},{},log=lambda *a: None)
        self.assertTrue(r['take']); self.assertEqual(t['shoen']['vamp'],'original')
        def boom(u): raise OSError('down')
        r=SH.check(t,p,[],NOW,boom,{},{},log=lambda *a: None)
        self.assertEqual(r['vamp'],'unknown'); self.assertFalse(r['take'])

    def test_board_compares_and_lists_skips(self):
        def tr(v,pnl,take,st='closed'): return {'strategy':'graduate','opened':NOW.isoformat(),'status':st,'pnl':pnl,'shoen':{'vamp':v,'take':take,'pinned':['Trey'] if take else []}}
        ts=[tr('original',5,True),tr('copycat',-9,False),tr('crowded',-2,False),tr('original',0,True,'open'),
            {'strategy':'graduate','opened':'2026-12-01T00:00:00+00:00','status':'closed','pnl':3}]
        e=SH.board(ts,NOW); txt=str(e)
        self.assertIn('**2** trades',e['fields'][0]['value']); self.assertIn('**4** trades',e['fields'][1]['value'])
        self.assertIn('Copycat: 1 skipped · average -90.0%',txt); self.assertIn('Crowded (PvP): 1 skipped',txt); self.assertIn('📌',txt)

    def test_cards_render_text(self):
        t={'symbol':'FROG<x>','pnl':4.2,'opened':NOW.isoformat(),'closed':NOW.isoformat(),'shoen':{'twins':[{'mint':'A'}],'pinned':['Shoen']}}
        h=SH.buy_card(t,{'mint':'M','symbol':'FROG<x>','mcap':120_000},81)
        for x in ('GRADS + SHOEN','PRACTICE BUY','PINNED: SHOEN','$FROG&lt;x&gt;','81/100','$120K','WHISK'): self.assertIn(x,h)
        h=SH.result_card(t,'🎯 Take profit','2h 5m')
        for x in ('PRACTICE RESULT · TAKE PROFIT','+42.0%','+$4.20','WIN'): self.assertIn(x,h)

class Glue(unittest.TestCase):
    def setUp(self):
        self.old=R.SHOEN_HOOK; R.SHOEN_HOOK='https://d/api/webhooks/1/t'; self.posts=[]; self.edits=[]
        self.oldpc=R.post_card; R.post_card=lambda *a,**k: None
        self.oldpm=R.post_message; R.post_message=lambda h,p: self.posts.append(p) or 'm%d'%len(self.posts)
    def tearDown(self): R.SHOEN_HOOK=self.old; R.post_card=self.oldpc; R.post_message=self.oldpm

    def test_open_posts_originals_in_daytime_only(self):
        s={'trades':[]}; p={'mint':'ME','symbol':'FROG','name':'Frog','mcap':90_000,'pool':'P'}
        v={'born':NOW.isoformat()}; fetch=lambda u: {'pairs':[]}
        t={'strategy':'graduate','opened':NOW.isoformat(),'entry':0.001,'status':'open'}
        R.shoen_open(s,t,p,{'facts':{'wallets':[]}},v,80,fetch,NOW,False,log=lambda *a: None)
        self.assertEqual(len(self.posts),1); self.assertEqual(t['shoen']['msg'],'m1'); self.assertIn('Grads + Shoen',self.posts[0]['username'])
        t2={'strategy':'graduate','opened':NOW.isoformat(),'status':'open'}
        R.shoen_open(s,t2,p,{'facts':{}},v,80,fetch,NOW,True,log=lambda *a: None)        # overnight: labelled, not posted
        self.assertEqual(len(self.posts),1); self.assertTrue(t2['shoen']['take'])
        t3={'strategy':'graduate','opened':NOW.isoformat(),'status':'open'}
        R.shoen_open(s,t3,p,{'facts':{}},v,80,lambda u: {'pairs':[pair('OLD','FROG',900_000,1)]},NOW,False,log=lambda *a: None)
        self.assertEqual(t3['shoen']['vamp'],'copycat'); self.assertEqual(len(self.posts),1)

    def test_sync_posts_result_once_and_keeps_board(self):
        t={'strategy':'graduate','symbol':'FROG','opened':NOW.isoformat(),'closed':(NOW+dt.timedelta(hours=2)).isoformat(),'status':'closed',
           'pnl':5.0,'reason':'take_profit','shoen':{'vamp':'original','take':True,'msg':'m0','pinned':[]}}
        s={'trades':[t]}
        post=lambda p: self.posts.append(p) or 'b%d'%len(self.posts); edit=lambda mid,p: self.edits.append(mid) or True
        self.assertEqual(R.shoen_sync(s,NOW,post,edit),1)
        self.assertIn('SOLD',self.posts[0]['embeds'][0]['title']); self.assertIn('scoreboard',self.posts[1]['embeds'][0]['title'])
        self.assertEqual(s['shoen_board']['id'],'b2')
        self.assertEqual(R.shoen_sync(s,NOW,post,edit),0); self.assertEqual(len(self.posts),2)    # nothing new: no post, no edit
        self.assertEqual(self.edits,[])
        s['trades'].append({'strategy':'graduate','opened':NOW.isoformat(),'status':'closed','pnl':-3,'shoen':{'vamp':'copycat','take':False}})
        R.shoen_sync(s,NOW,post,edit); self.assertEqual(self.edits,['b2'])                       # a skipped coin finished: board edited

    def test_off_without_channel(self):
        R.SHOEN_HOOK=''; self.assertEqual(R.shoen_sync({'trades':[]},NOW),0); self.assertEqual(self.posts,[])

if __name__=='__main__': unittest.main()
