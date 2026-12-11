import unittest, datetime as dt
from unittest import mock
import calls as C

T0=dt.datetime(2026,12,8,12,tzinfo=dt.timezone.utc)
def at(m): return (T0+dt.timedelta(minutes=m)).isoformat()
W='KINGwallet11111111111111111111111111111111'; M='URANUSmint1111111111111111111111111111111'

class Trades(unittest.TestCase):
    def setUp(self): self.s={}; self.sent=[]
    def swap(self, side, sol, m):
        return C.on_swap(self.s,W,'kryptokingg',side,M,sol,at(m),'URANUS','sig',lambda p: self.sent.append(p) or True)
    def test_buy_posts_nothing_sell_posts_card(self):
        self.assertFalse(self.swap('BUY',1.0,0)); self.assertEqual(self.sent,[])
        self.assertTrue(self.swap('SELL',2.5,22))
        d=self.sent[0]['embeds'][0]['description']
        self.assertIn('22 min',d); self.assertIn('quick flip',d); self.assertIn('+1.50 SOL profit',d)
    def test_partial_sells_use_average_cost(self):
        s=self.s; send=lambda p: self.sent.append(p) or True
        C.on_swap(s,W,'k','BUY',M,1.0,at(0),'U','a',send,tokens=1000)
        C.on_swap(s,W,'k','BUY',M,1.0,at(1),'U','b',send,tokens=1000)        # avg cost 0.001 SOL per token
        C.on_swap(s,W,'k','SELL',M,1.5,at(10),'U','c',send,tokens=1000)      # cost 1.0 -> +0.5
        C.on_swap(s,W,'k','SELL',M,0.4,at(20),'U','d',send,tokens=1000)      # cost 1.0 -> -0.6
        sells=s['calls']['sells'][W]
        self.assertAlmostEqual(sells[0]['profit'],0.5); self.assertAlmostEqual(sells[1]['profit'],-0.6)
        st=C.stats(s['calls'],W); self.assertAlmostEqual(st['profit'],-0.1); self.assertEqual((st['priced'],st['wins']),(2,1))
        self.assertIn('realized **-0.10 SOL** on 2 sells (1 in profit)',C.board_payload(s['calls'],T0,{W:'k'})['embeds'][0]['description'])
    def test_sell_without_tracked_buy_says_unknown(self):
        self.swap('SELL',1.0,5); self.assertIn('profit is unknown',self.sent[0]['embeds'][0]['description'])
    def test_slow_sell_is_not_quick(self):
        self.swap('BUY',1.0,0); self.swap('SELL',0.5,300)
        self.assertNotIn('quick flip',self.sent[0]['embeds'][0]['description'])

class Callouts(unittest.TestCase):
    def test_find_calls_nested_and_times(self):
        d={'data':{'items':[{'coin':{'mint':M},'createdAt':1765195200000},{'tokenAddress':'x'},{'mint':M,'createdAt':'2026-12-08T12:00:00Z'}]}}
        got=C.find_calls(d); self.assertEqual(len(got),1); self.assertEqual(got[0][0],M); self.assertTrue(got[0][1].startswith('2025-12-08'))
    def test_first_look_records_then_posts_new_with_bought_before(self):
        s={}; sent=[]; calls=[[]]
        fetch=lambda u: {'items':[{'mint':m,'createdAt':t} for m,t in calls[0]]}
        send=lambda p: sent.append(p) or True
        calls[0]=[('Kmint2222222222222222222222222222222222',at(-60))]
        C.check_calls(s,T0,{W:'kryptokingg'},fetch,send,log=lambda *a:None); self.assertEqual(sent,[])
        C.on_swap(s,W,'kryptokingg','BUY',M,0.8,at(5),'URANUS','sig',send)
        calls[0].append((M,at(11)))
        C.check_calls(s,T0+dt.timedelta(minutes=20),{W:'kryptokingg'},fetch,send,log=lambda *a:None)
        self.assertEqual(len(sent),1); self.assertIn('**Yes**',sent[0]['embeds'][0]['description'])
        C.on_swap(s,W,'kryptokingg','SELL',M,2.0,at(30),'URANUS','sig',send)
        d=sent[1]['embeds'][0]['description']; self.assertIn('after calling it',d); self.assertIn('follower-farming',d)
    def test_empty_answer_counts_as_first_look(self):
        s={}; sent=[]; data=[{'items':[]}]
        C.check_calls(s,T0,{W:'k'},lambda u: data[0],lambda p: sent.append(p) or True,log=lambda *a:None)
        data[0]={'items':[{'mint':M,'createdAt':at(15)}]}
        C.check_calls(s,T0+dt.timedelta(minutes=20),{W:'k'},lambda u: data[0],lambda p: sent.append(p) or True,log=lambda *a:None)
        self.assertEqual(len(sent),1)
    def test_waits_between_looks_and_survives_errors(self):
        s={}; n=[0]
        def boom(u): n[0]+=1; raise OSError('down')
        C.check_calls(s,T0,{W:'k'},boom,lambda p: True,log=lambda *a:None); k=n[0]
        C.check_calls(s,T0+dt.timedelta(minutes=1),{W:'k'},boom,lambda p: True,log=lambda *a:None)
        self.assertEqual(n[0],k)

if __name__=='__main__': unittest.main()

class Scoreboard(unittest.TestCase):
    def test_prices_returns_and_board(self):
        s={}; sent=[]; data=[{'items':[]}]; px={'p':1.0}; boards=[]
        send=lambda p: sent.append(p) or True
        kw=dict(log=lambda *a:None,price_of=lambda m: px['p'],post=lambda p: boards.append(p) or 'MID',edit=lambda mid,p: boards.append(p) or True)
        C.check_calls(s,T0,{W:'kryptokingg'},lambda u: data[0],send,**kw)
        C.on_swap(s,W,'kryptokingg','BUY',M,1.0,at(5),'URANUS','sig',send)
        data[0]={'items':[{'mint':M,'createdAt':at(8)}]}
        C.check_calls(s,T0+dt.timedelta(minutes=10),{W:'kryptokingg'},lambda u: data[0],send,**kw)
        C.on_swap(s,W,'kryptokingg','SELL',M,2.0,at(20),'URANUS','sig',send)
        px['p']=1.5; C.check_calls(s,T0+dt.timedelta(minutes=80),{W:'kryptokingg'},lambda u: data[0],send,**kw)
        px['p']=0.5; C.check_calls(s,T0+dt.timedelta(hours=25),{W:'kryptokingg'},lambda u: data[0],send,**kw)
        st=C.stats(s['calls'],W)
        self.assertEqual(st['calls'],1); self.assertAlmostEqual(st['r1'],50); self.assertAlmostEqual(st['r24'],-50)
        self.assertEqual((st['before'],st['quick'],st['farm']),(1,1,1)); self.assertAlmostEqual(st['after'],12)
        d=boards[-1]['embeds'][0]['description']
        self.assertIn('1. kryptokingg',d); self.assertIn('24h -50%',d); self.assertIn('bought before calling 1/1',d)
        self.assertEqual(s['calls']['board']['id'],'MID')
    def test_board_edits_hourly_only(self):
        c=C.state({}); calls=[]
        post=lambda p: calls.append('post') or 'ID'; edit=lambda mid,p: calls.append('edit') or True
        C.update_board(c,T0,{W:'k'},post,edit); C.update_board(c,T0+dt.timedelta(minutes=10),{W:'k'},post,edit)
        C.update_board(c,T0+dt.timedelta(minutes=61),{W:'k'},post,edit)
        self.assertEqual(calls,['post','edit'])

class AutoCallers(unittest.TestCase):
    def test_leaderboard_top_n_and_keep_last(self):
        A=lambda i: 'Ca'+'2'*30+'ABCDEFGHJKMNPQRSTUVWXYZ'[i]
        board={'data':[{'rank':i,'user':{'username':'c%d'%i,'address':A(i)}} for i in range(1,15)]}
        s={}; n=C.AUTO_TOP
        auto=C.refresh_auto(s,T0,lambda u: board,keep={A(2)},log=lambda *a:None)
        self.assertEqual(len(auto),n); self.assertNotIn(A(2),auto); self.assertEqual(auto[A(1)],'c1')
        self.assertEqual(C.refresh_auto(s,T0+dt.timedelta(hours=1),lambda u: {},log=lambda *a:None),auto)   # waits a day
        def boom(u): raise OSError('down')
        self.assertEqual(C.refresh_auto(s,T0+dt.timedelta(days=2),boom,log=lambda *a:None),auto)          # keeps last list

class FeedAuto(unittest.TestCase):
    def test_auto_caller_feeds_call_check_not_smart_trades(self):
        import json, tempfile, smart_feed as F
        from pathlib import Path
        path=Path(tempfile.mkdtemp(),'s.json'); path.write_text(json.dumps({'smart':[],'watch':[]}))
        AW='AutoCaLLer1111111111111111111111111111111'.replace('L','k')
        F.AUTO={AW:'slingoor'}
        try:
            sigs=[[{'signature':'s0'}]]; tx=lambda: {'meta':{'err':None,'preBalances':[10_000_000_000],'postBalances':[9_000_000_000],
                 'preTokenBalances':[],'postTokenBalances':[{'owner':AW,'mint':M,'uiTokenAmount':{'uiAmount':500}}]},
                 'transaction':{'message':{'accountKeys':[{'pubkey':AW}]}}}
            def call(m,p):
                if m=='getSignaturesForAddress': return sigs[0] if p[0]==AW else []
                return tx()
            s={}; sent=[]; got=[]
            F.tick(s,T0,lambda p: sent.append(p) or True,call=call,path=path,log=lambda *a:None,force=True,on_pinned=lambda *a: got.append(a))
            sigs[0]=[{'signature':'s1'},{'signature':'s0'}]
            F.tick(s,T0+dt.timedelta(minutes=5),lambda p: sent.append(p) or True,call=call,path=path,log=lambda *a:None,force=True,on_pinned=lambda *a: got.append(a))
            self.assertEqual(sent,[]); self.assertEqual(len(got),1); self.assertEqual(got[0][1],'slingoor'); self.assertEqual(got[0][2],'BUY')
        finally: F.AUTO={}

class Graduation(unittest.TestCase):
    def fill(self, c, w, up, n=10, farm=0, profit=1.0):
        c['since'][w]=(T0-dt.timedelta(days=20)).isoformat()
        c['called'][w]={'M%d'%i:{'at':at(-i),'px0':1.0,'px1h':1.0,'px24h':2.0 if i<up else 0.9} for i in range(n)}
        c['sells'][w]=[{'at':at(-1),'mint':'M0','held':30,'quick':True,'profit':profit,'after_call':10,'farm':i<farm} for i in range(n)]
    def test_auto_caller_graduates_then_drops(self):
        c=C.state({}); sent=[]; send=lambda p: sent.append(p) or True
        self.fill(c,W,up=7)
        C.graduate(c,T0,{W:'slingoor'},send,hand_picked=set())
        self.assertEqual(c['grad'],{W:'slingoor'}); self.assertIn('ready for Smart Money',sent[0]['embeds'][0]['title'])
        C.graduate(c,T0,{W:'slingoor'},send,hand_picked=set()); self.assertEqual(len(sent),1)        # one card only
        self.fill(c,W,up=3)
        C.graduate(c,T0,{},send,hand_picked=set())                                                    # off the leaderboard: still judged
        self.assertEqual(c['grad'],{}); self.assertIn('dropped below',sent[1]['embeds'][0]['title'])
    def test_hand_picked_gets_card_but_no_promotion(self):
        c=C.state({}); sent=[]
        self.fill(c,W,up=8); C.graduate(c,T0,{W:'Trey'},lambda p: sent.append(p) or True,hand_picked={W})
        self.assertEqual(c['grad'],{}); self.assertEqual(len(sent),1)
    def test_bar(self):
        c=C.state({})
        self.fill(c,W,up=4); self.assertFalse(C.meets_bar(c,W,T0)[0])
        self.fill(c,W,up=8,farm=3); self.assertIn('bought before',C.meets_bar(c,W,T0)[1])
        self.fill(c,W,up=8,profit=-1); self.assertIn('profit',C.meets_bar(c,W,T0)[1])
        self.fill(c,W,up=8,n=5); self.assertIn('scored calls',C.meets_bar(c,W,T0)[1])
        self.fill(c,W,up=8); c['since'][W]=T0.isoformat(); self.assertIn('days',C.meets_bar(c,W,T0)[1])

class FollowUps(unittest.TestCase):
    """📊 call follow-ups: card edited at 1h / 6h / 24h, one verdict card at 24h, every judged call kept in the 📒 log."""
    def run_calls(self, prices, steps):
        s={}; sent=[]; posts=[]; edits=[]; data=[{'items':[]}]; px={'p':prices[0]}
        kw=dict(log=lambda *a:None,price_of=lambda m: px['p'] if px['p'] is not None else (_ for _ in ()).throw(OSError()),
                post=lambda p: posts.append(p) or 'CARD%d'%len(posts),edit=lambda mid,p: edits.append((mid,p)) or True)
        send=lambda p: sent.append(p) or True
        C.check_calls(s,T0,{W:'kryptokingg'},lambda u: data[0],send,**kw)
        data[0]={'items':[{'mint':M,'createdAt':at(8)}]}
        C.check_calls(s,T0+dt.timedelta(minutes=10),{W:'kryptokingg'},lambda u: data[0],send,symbol_of=lambda m:'URANUS',**kw)
        for mins,p in zip(steps,prices[1:]):
            px['p']=p; C.check_calls(s,T0+dt.timedelta(minutes=mins),{W:'kryptokingg'},lambda u: data[0],send,**kw)
        return s,sent,posts,edits

    def test_card_updates_then_good_verdict_and_record(self):
        s,sent,posts,edits=self.run_calls([1.0,3.0,1.8,1.5],[75,375,1455])
        self.assertIn('📣 $URANUS · called by kryptokingg',posts[1]['embeds'][0]['title'])               # posts[0] is the scoreboard
        v=s['calls']['called'][W][M]; self.assertEqual(v['mid'],'CARD2'); self.assertEqual(v['verdict'],'good')
        cards=[p for mid,p in edits if mid=='CARD2']; self.assertEqual(len(cards),3)            # 1h, 6h, 24h
        last=cards[-1]['embeds'][0]['fields'][-1]['value']
        self.assertIn('1h **+200%**',last); self.assertIn('24h **+50%**',last); self.assertIn('Best point so far: **+200%**',last); self.assertIn('Good call',last)
        vc=[p for p in sent if 'Good call' in p['embeds'][0]['title']]; self.assertEqual(len(vc),1)
        self.assertIn('First judged call',vc[0]['embeds'][0]['description'])
        log=s['calls']['log']; self.assertEqual(len(log),1); self.assertAlmostEqual(log[0]['r24'],50); self.assertAlmostEqual(log[0]['peak'],200)
        csv=C.calls_csv(s); self.assertIn('kryptokingg',csv); self.assertIn(',good,200.0,80.0,50.0,200.0,no',csv)
        d=C.board_payload(s['calls'],T0+dt.timedelta(days=1),{W:'kryptokingg'})['embeds'][0]['description']
        self.assertIn('📒 all-time 1 judged: ✅ 1 · ➖ 0 · ❌ 0 · hit rate **100%**',d); self.assertIn('best $URANUS +50%',d)

    def test_bad_call_and_no_more_checks_after_verdict(self):
        s,sent,posts,edits=self.run_calls([1.0,0.9,0.6,0.3,5.0],[75,375,1455,1500])
        v=s['calls']['called'][W][M]; self.assertEqual(v['verdict'],'bad'); self.assertAlmostEqual(_r(v),-70)
        self.assertEqual(len([p for p in sent if 'Bad call' in p['embeds'][0]['title']]),1); self.assertEqual(len(s['calls']['log']),1)

    def test_flat_and_unpriceable(self):
        s,*_=self.run_calls([1.0,1.0,1.0,1.1],[75,375,1455]); self.assertEqual(s['calls']['called'][W][M]['verdict'],'flat')
        s,sent,*_=self.run_calls([1.0,1.2,None,None],[75,1455,1650])
        self.assertEqual(s['calls']['called'][W][M]['verdict'],'unknown'); self.assertIn('No price',sent[-1]['embeds'][0]['title'])

    def test_old_scored_call_judged_without_refetch(self):
        c=C.state({}); c['called'][W]={M:{'at':at(-1500),'px0':1.0,'px1h':1.1,'px24h':0.5}}
        C.follow_up(c,T0,lambda m: 1/0,lambda p: True,names={W:'Trey'})
        self.assertEqual(c['log'][0]['verdict'],'bad'); self.assertEqual(c['log'][0]['name'],'Trey')

class CallCards(unittest.TestCase):
    """📣 New calls and 24h verdicts go out on the Odds & Ends card, the coin's ticker and full name up front."""
    def test_coin_label(self):
        self.assertEqual(C.coin_label(M,'WIF','dogwifhat'),'$WIF (dogwifhat)')
        self.assertEqual(C.coin_label(M,'WIF','wif'),'$WIF'); self.assertEqual(C.coin_label(M,None,None),'$'+M[:4]+'…')

    def test_new_call_posts_card_with_name_and_keeps_it_on_edits(self):
        s={}; posts=[]; edits=[]; data=[{'items':[]}]
        kw=dict(log=lambda *a:None,price_of=lambda m: 0.0000123,symbol_of=lambda m:'URANUS',name_of=lambda m:'Uranus 🚀 Coin',
                post=lambda p: posts.append(p) or ('MID%d'%len(posts),'ATT%d'%len(posts)),edit=lambda mid,p: edits.append((mid,p)) or True)
        C.check_calls(s,T0,{W:'kryptokingg'},lambda u: data[0],lambda p: True,**kw)
        data[0]={'items':[{'mint':M,'createdAt':at(8)}]}
        C.check_calls(s,T0+dt.timedelta(minutes=10),{W:'kryptokingg'},lambda u: data[0],lambda p: True,**kw)
        call=[p for p in posts if '_html' in p][0]
        self.assertEqual(call['_file'],'call.png'); self.assertIn('$URANUS (Uranus 🚀 Coin)',call['embeds'][0]['title'])
        h=call['_html']; self.assertIn('$URANUS',h); self.assertIn('Uranus Coin',h); self.assertNotIn('🚀',h)
        self.assertIn('PUMP CALLS',h); self.assertIn('kryptokingg',h); self.assertIn('$0.0000123',h)
        v=s['calls']['called'][W][M]; self.assertEqual(v['att'],'ATT%d'%(posts.index(call)+1)); self.assertEqual(v['cname'],'Uranus 🚀 Coin')
        C.check_calls(s,T0+dt.timedelta(minutes=80),{W:'kryptokingg'},lambda u: data[0],lambda p: True,**kw)
        e=[p for mid,p in edits if mid==v['mid']][-1]
        self.assertEqual(e['attachments'],[{'id':v['att']}]); self.assertEqual(e['embeds'][0]['image']['url'],'attachment://call.png')

    def test_verdict_card(self):
        c=C.state({}); c['called'][W]={M:{'at':at(-1500),'px0':1.0,'px1h':1.1,'px6h':1.2,'peak':2.0,'sym':'URANUS','cname':'Uranus','name':'Trey'}}
        sent=[]; C.follow_up(c,T0,lambda m: 1.5,lambda p: sent.append(p) or True)
        h=sent[0]['_html']; self.assertEqual(sent[0]['_file'],'verdict.png')
        for x in ('$URANUS','GOOD CALL','+50%','+100%','100%','called by Trey'): self.assertIn(x,h)
        self.assertNotIn('>Uranus ·',h)                                       # name same as ticker: not repeated

    def test_card_failure_still_posts_text(self):
        with mock.patch.object(C,'call_card',lambda *a: 1/0):
            s={}; posts=[]; data=[{'items':[]}]
            kw=dict(log=lambda *a:None,post=lambda p: posts.append(p) or 'X')
            C.check_calls(s,T0,{W:'k'},lambda u: data[0],lambda p: True,**kw)
            data[0]={'items':[{'mint':M,'createdAt':at(8)}]}
            C.check_calls(s,T0+dt.timedelta(minutes=10),{W:'k'},lambda u: data[0],lambda p: True,**kw)
        self.assertTrue(any('called by k' in p['embeds'][0]['title'] and '_html' not in p for p in posts))

def _r(v): return C._ret(v,'px24h')
