import unittest, datetime as dt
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
        self.assertIn('22 min',d); self.assertIn('quick flip',d); self.assertIn('+150%',d)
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
