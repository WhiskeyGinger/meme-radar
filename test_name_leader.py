import os, unittest
os.environ['NO_SLEEP']='1'
import radar as R
class Leader(unittest.TestCase):
    def test_only_the_busiest_of_a_name_counts(self):
        a,b,c={'mint':'A','symbol':'Frog','vol_h1':10},{'mint':'B','symbol':'$FROG','vol_h1':20},{'mint':'C','symbol':'CAT','vol_h1':1}
        self.assertEqual([R.name_leader(p,[a,b,c]) for p in (a,b,c)],[False,True,True]); self.assertTrue(R.name_leader(a,[a,a]))
if __name__=='__main__': unittest.main()
