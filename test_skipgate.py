import json, subprocess, shutil, unittest, random, os
from pathlib import Path
import skipgate as S
NOW=1798149600
def bars(ps): return [[NOW-(len(ps)-i)*300+300,p,p*1.01,p*.99,p] for i,p in enumerate(ps)]
class Gate(unittest.TestCase):
    def test_reasons(self):
        old=NOW-9999; run=[1,1.5,2.2,3,2.9,2.8,2.7]
        self.assertEqual(S.reason(bars([1,1.1,1.2,1.1,1.2]),NOW,old),'no_run'); self.assertEqual(S.reason(bars([1,2,3,2,1.2,1.2,1.2]),NOW,old),'run_failed')
        self.assertIsNone(S.reason(bars(run),NOW,old,20000)); self.assertEqual(S.reason(bars(run),NOW,old,7999),'thin')
        self.assertIsNone(S.reason(bars([1]*7),NOW,NOW-1200),'under 30 minutes: no verdict'); self.assertIsNone(S.reason(bars([1]*3),NOW,old)); self.assertIsNone(S.reason([],NOW))
    def test_trouble_never_stops_a_call(self):
        def bad(): raise OSError
        self.assertIsNone(S.check(bad,NOW,NOW-9999)); self.assertEqual(S.check(lambda: bars([1]*7),NOW,NOW-9999),'no_run')
        os.environ['SKIP_GATE']='off'; self.addCleanup(os.environ.pop,'SKIP_GATE'); self.assertIsNone(S.check(lambda: bars([1]*7),NOW,NOW-9999))
if __name__=='__main__': unittest.main()
