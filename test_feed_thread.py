"""The 🧠 smart trades / 📣 call check feed runs on its own thread, so a slow radar scan can't delay it (2026-12-09)."""
import threading, time, unittest
import radar as R

class FeedThread(unittest.TestCase):
    def test_loop_keeps_looking_while_the_scan_is_busy(self):
        seen=[]; orig=R.feed_once
        R.feed_once=lambda s,now: seen.append(now)
        try:
            stop=threading.Event(); t=threading.Thread(target=R.feed_loop,args=({},stop,0.01),daemon=True); t.start()
            time.sleep(0.2)          # the "radar scan" is busy here; the feed keeps going on its own
            stop.set(); t.join(1)
        finally: R.feed_once=orig
        self.assertGreater(len(seen),3)
        self.assertFalse(t.is_alive())

    def test_an_error_does_not_stop_the_loop(self):
        n=[0]; orig=R.feed_once
        def boom(s,now):
            n[0]+=1; raise RuntimeError('x')
        R.feed_once=boom
        try:
            stop=threading.Event(); t=threading.Thread(target=R.feed_loop,args=({},stop,0.01),daemon=True); t.start()
            time.sleep(0.1); stop.set(); t.join(1)
        finally: R.feed_once=orig
        self.assertGreater(n[0],1)

    def test_symbol_lookup_never_waits_on_rate_limits(self):
        calls=[]; orig=R.get
        def fake(url, tries=3, **k):
            calls.append(tries); raise RuntimeError('429')
        R.get=fake
        try: self.assertIsNone(R.feed_symbol('MintNeverSeenBefore111'))
        finally: R.get=orig; R._SYMBOLS.pop('MintNeverSeenBefore111',None)
        self.assertEqual(calls,[1])

if __name__=='__main__': unittest.main()
