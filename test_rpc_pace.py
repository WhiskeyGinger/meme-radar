"""⏱️ Speed fix (2026-12-10): paced RPC calls, 429 back-off, one read per busy wallet per few seconds, no double posts."""
import datetime as dt, queue, threading, time, unittest, urllib.error
import radar as R, smart_feed as F
from test_smart_feed import Feed, NOW, W, tx

class PaceTest(unittest.TestCase):
    def test_calls_are_spaced_and_a_429_pauses_everyone(self):
        t=[0.0]; slept=[]
        def sleep(d): slept.append(round(d,2)); t[0]+=d
        p=F.Pace(0.25,clock=lambda: t[0],sleep=sleep)
        p.wait(); p.wait(); p.wait()
        self.assertEqual(slept,[0.25,0.25])
        p.backoff(); p.wait(); self.assertEqual(slept[-1],2.0)             # 429 without Retry-After: 2 s
        p.backoff(); p.wait(); self.assertEqual(slept[-1],4.0)             # again: doubles
        p.ok(); p.backoff('1'); p.wait(); self.assertEqual(slept[-1],1.0)  # Retry-After wins
        self.assertEqual(p.limited,3)

    def test_rpc_429_triggers_backoff(self):
        orig=F.PACE; F.PACE=F.Pace(0,sleep=lambda d: None)
        def opener(req,timeout=20): raise urllib.error.HTTPError('u',429,'Too Many Requests',None,None)
        try:
            with self.assertRaises(urllib.error.HTTPError): F.rpc('getSlot',[],opener=opener)
            self.assertEqual(F.PACE.limited,1)
        finally: F.PACE=orig

class FeedDupes(Feed):
    def test_rate_limit_does_not_use_up_retries_and_nothing_posts_twice(self):
        s={}; self.sigs[W]=[{'signature':'old','blockTime':NOW.timestamp()-600}]; self.run_(s,NOW)
        self.sigs[W]=[{'signature':'t1','blockTime':NOW.timestamp()}]+self.sigs[W]
        base=self.call; limited=[True]
        def call(m,p):
            if m=='getTransaction' and limited[0]: raise urllib.error.HTTPError('u',429,'x',None,None)
            return base(m,p)
        self.call=call; self.txs={'t1':tx(-1.0,'M1',500)}
        for i in range(F.RETRIES+2): self.assertEqual(self.run_(s,NOW+dt.timedelta(minutes=2+2*i)),[])
        self.assertEqual(s['feed'].get('tries') or {},{})                    # 429s were not counted against t1
        limited[0]=False
        self.assertEqual(len(self.run_(s,NOW+dt.timedelta(minutes=30))),1)
        s['feed']['last'][W]='old'                                          # even if the bookmark slips back...
        self.assertEqual(self.run_(s,NOW+dt.timedelta(minutes=32)),[])      # ...t1 is never posted again

class LiveGap(unittest.TestCase):
    def test_busy_wallet_is_read_once_per_gap(self):
        reads=[]; orig=R.feed_once
        R.feed_once=lambda s,now,only=None: reads.append(only) if only else None
        woke=queue.Queue(); stop=threading.Event()
        try:
            t=threading.Thread(target=R.feed_loop,args=({},stop),kwargs={'every':60,'woke':woke,'gap':0.6},daemon=True); t.start()
            for _ in range(20): woke.put('busy'); time.sleep(0.05)              # 20 alerts in 1 s from one wallet
            woke.put('quiet')
            time.sleep(1.2); stop.set(); t.join(2)
        finally: R.feed_once=orig
        busy=[o for o in reads if 'busy' in o]; quiet=[o for o in reads if 'quiet' in o]
        self.assertLessEqual(len(busy),3); self.assertGreaterEqual(len(busy),2)
        self.assertEqual(len(quiet),1)

if __name__=='__main__': unittest.main()
