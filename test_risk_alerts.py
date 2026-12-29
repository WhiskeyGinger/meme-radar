import unittest
import radar as R

def trade(**k):
    t={'symbol':'BONK','mint':'M1','entry':0.0002,'opened':'2026-12-20T20:00:00+00:00','strategy':'graduate','practice':False,
       'signal':{'reason':'stop_loss','price':0.0001,'at':'2026-12-20T21:00:00+00:00'}}
    t.update(k); return t

class RiskAlerts(unittest.TestCase):
    def setUp(self): self.old=R.RISK_HOOK; R.RISK_HOOK='https://discord.test/hook'; self.sent=[]
    def tearDown(self): R.RISK_HOOK=self.old
    def post(self, hook, p): self.sent.append((hook,p)); return '123'

    def test_stop_loss_on_graduate_posts_once(self):
        t=trade()
        self.assertEqual(R.risk_alert(t,self.post),'123'); self.assertTrue(t['risk_posted'])
        self.assertIsNone(R.risk_alert(t,self.post)); self.assertEqual(len(self.sent),1)
        e=self.sent[0][1]['embeds'][0]
        self.assertIn('stop-loss limit',e['title']); self.assertNotIn('SELL',e['description']); self.assertIn('-50.0%',e['description']); self.assertIn('2:00 PM Central',e['description'])
        self.assertEqual(self.sent[0][1]['allowed_mentions'],{'parse':[]})

    def test_skips_other_cases(self):
        for t in (trade(strategy='radar'),trade(practice=True),trade(signal={'reason':'take_profit','price':0.0004,'at':'2026-12-20T21:00:00+00:00'})):
            self.assertIsNone(R.risk_alert(t,self.post))
        R.RISK_HOOK=''; self.assertIsNone(R.risk_alert(trade(),self.post)); self.assertEqual(self.sent,[])

    def test_never_raises(self):
        def boom(h,p): raise OSError('down')
        t=trade(); self.assertIsNone(R.risk_alert(t,boom)); self.assertNotIn('risk_posted',t)

if __name__=='__main__': unittest.main()
