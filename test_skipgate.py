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
        self.assertEqual(S.reason(bars(run),NOW,NOW-600,7999),'thin','no 30-minute wait since 2026-12-28'); self.assertIsNone(S.reason(bars([1]),NOW,old)); self.assertIsNone(S.reason([],NOW))
    def test_judge(self):
        def bad(): raise OSError
        run=lambda: bars([1,1.5,2.2,3,2.9,2.8,2.7]); old=NOW-9999
        self.assertEqual(S.judge(run,NOW,old,20000),('ok',None)); self.assertEqual(S.judge(lambda: bars([1]*7),NOW,old),('ok',None)); self.assertEqual(S.judge(lambda: bars([1,2,3,2,1.2,1.2,1.2]),NOW,old),('ok',None)); self.assertEqual(S.judge(lambda: bars([1]*7),NOW,old,7999),('skip','thin'))
        for read,born in ((bad,old),(lambda: bars([1]),old)): self.assertEqual(S.judge(read,NOW,born),('wait',None))
        self.assertEqual(S.judge(lambda: bars([1,1.1]),NOW,NOW-600,20000),('ok',None))
        os.environ['SKIP_HOLD']='off'; self.addCleanup(os.environ.pop,'SKIP_HOLD'); self.assertEqual(S.judge(bad,NOW,old),('ok',None))
        os.environ['SKIP_GATE']='off'; self.addCleanup(os.environ.pop,'SKIP_GATE'); self.assertEqual(S.judge(lambda: bars([1]*7),NOW,old),('ok',None))
if __name__=='__main__': unittest.main()
