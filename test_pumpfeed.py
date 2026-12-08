import unittest, datetime as dt, urllib.error
import pumpfeed as P
T0=dt.datetime(2026,12,8,12,tzinfo=dt.timezone.utc)
W='KINGwa11et1111111111111111111111111111111'; M='URANUSmint1111111111111111111111111111111'
def reply(i,text,m=None): return {'id':i,'text':text,'timestamp':1765195200000+i*60000,'mint':m,'file_uri':'https://img/%d.png'%i if i==3 else None}

class Feed(unittest.TestCase):
    def test_first_look_records_then_posts_new_oldest_first(self):
        s={}; sent=[]; data={'replies':[reply(1,'gm')]}
        run=lambda now: P.tick(s,now,{W:'kryptokingg'},lambda u: data,lambda p: sent.append(p) or True,symbol_of=lambda m:'URANUS',log=lambda *a:None)
        run(T0); self.assertEqual(sent,[])
        data={'replies':[reply(3,'send it',M),reply(2,'loading'),reply(1,'gm')]}
        run(T0+dt.timedelta(minutes=10))
        self.assertEqual([p['embeds'][0]['description'] for p in sent],['loading','send it'])
        e=sent[1]['embeds'][0]; self.assertIn('URANUS',e['fields'][0]['value']); self.assertEqual(e['image']['url'],'https://img/3.png')
        self.assertIn('kryptokingg',e['author']['name'])
        run(T0+dt.timedelta(minutes=20)); self.assertEqual(len(sent),2)
    def test_waits_and_survives_refusal(self):
        s={}; n=[0]; logs=[]
        def no(u): n[0]+=1; raise urllib.error.HTTPError(u,401,'no',None,None)
        P.tick(s,T0,{W:'k'},no,lambda p: True,log=logs.append); P.tick(s,T0+dt.timedelta(minutes=1),{W:'k'},no,lambda p: True,log=logs.append)
        self.assertEqual(n[0],1); self.assertIn('401 x1',logs[0])
    def test_find_posts_shapes(self):
        got=P.find_posts([{'reply':{'_id':'a','content':'hi','created_at':'2026-12-08T12:00:00Z'}},{'nothing':1}])
        self.assertEqual(got[0]['text'],'hi')

if __name__=='__main__': unittest.main()
