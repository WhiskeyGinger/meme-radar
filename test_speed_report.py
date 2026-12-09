import unittest, datetime as dt
import speed as SPD, calls as CALLS

NOW=dt.datetime(2026,12,9,14,0,tzinfo=dt.timezone.utc)

class Stamp(unittest.TestCase):
    def test_stamp_units(self):
        self.assertEqual(SPD.stamp(3.4),'⏱️ posted 3s after the trade')
        self.assertEqual(SPD.stamp(600),'⏱️ posted 10m after the trade')
        self.assertEqual(SPD.stamp(None),'')
        self.assertEqual(SPD.with_stamp('X',None),'X')
        self.assertTrue(SPD.with_stamp('X',2).endswith(' · X'))
    def test_lag_since(self):
        self.assertAlmostEqual(SPD.lag_since((NOW-dt.timedelta(seconds=5)).isoformat(),NOW.timestamp()),5)
        self.assertEqual(SPD.lag_since('junk',NOW.timestamp()),None)

class Report(unittest.TestCase):
    def test_summary_and_daily_once(self):
        s={}
        for lag,via in [(2,'live'),(3,'live'),(4,'live'),(16,'look'),(40,'look')]: SPD.record(s,'smart',lag,NOW,via)
        SPD.record(s,'call',5,NOW,'live')
        SPD.record(s,'smart',99,NOW-dt.timedelta(days=2),'live')            # older than 24 h: not in the report
        v=SPD.summary(s,NOW)['smart']
        self.assertEqual((v['n'],v['median'],v['worst'],v['live'],v['look']),(5,4,40,3,2))
        sent=[]
        self.assertTrue(SPD.daily(s,NOW,lambda p: sent.append(p) or True))
        self.assertFalse(SPD.daily(s,NOW+dt.timedelta(hours=1),lambda p: sent.append(p) or True))   # once a day
        f=sent[0]['embeds'][0]['fields']
        self.assertIn('**5** posts',f[0]['value']); self.assertIn('60% caught live',f[0]['value'])
        self.assertIn('**1** posts',f[1]['value'])
    def test_not_before_report_hour(self):
        self.assertFalse(SPD.daily({},NOW.replace(hour=5),lambda p: True))
    def test_prune_keeps_a_week(self):
        s={'speed':[{'ch':'smart','lag':1,'via':'live','at':(NOW-dt.timedelta(days=8)).isoformat()},
                    {'ch':'smart','lag':1,'via':'live','at':NOW.isoformat()}]}
        SPD.prune(s,NOW); self.assertEqual(len(s['speed']),1)

class CallCard(unittest.TestCase):
    def test_sell_card_carries_the_stamp_and_is_recorded(self):
        s={}; got=[]
        at=dt.datetime.now(dt.timezone.utc).isoformat()
        CALLS.on_swap(s,'W','Trey','BUY','M',1.0,at,'FROG','sig1',lambda p: True,100)
        CALLS.on_swap(s,'W','Trey','SELL','M',2.0,at,'FROG','sig2',lambda p: got.append(p) or True,100)
        self.assertIn('⏱️ posted',got[0]['embeds'][0]['footer']['text'])
        self.assertEqual(s['speed'][0]['ch'],'call')



class SmartCard(unittest.TestCase):
    def test_smart_card_footer(self):
        import smart_feed as SF
        e=SF.embed('W'*44,'smart','BUY','M'*44,1.0,'sig','FROG',NOW.isoformat(),None,7)
        self.assertTrue(e['footer']['text'].startswith('⏱️ posted 7s after the trade · Smart Trades'))

class LiveLog(unittest.TestCase):
    def test_line_and_batch(self):
        l=SPD.live_line('smart','Trey','BUY','FROG',45,'look')
        self.assertIn('Trey bought $FROG',l); self.assertIn('⚠️ slow',l); self.assertIn('15s look',l)
        self.assertNotIn('slow',SPD.live_line('call','Shoen','SELL','X',3,'live'))
        got=[]
        for i in range(3): SPD._Q.put('line%d'%i)
        SPD._drain(send=got.append,sleep=lambda x: None,once=True)
        self.assertEqual(got[0]['content'],'line0\nline1\nline2')
    def test_no_hook_no_queue(self):
        old=SPD.SEND; SPD.SEND=None
        try: SPD.log_live('x'); self.assertTrue(SPD._Q.empty())
        finally: SPD.SEND=old
if __name__=='__main__': unittest.main()
