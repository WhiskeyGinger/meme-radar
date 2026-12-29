import unittest, datetime as dt, json, os, tempfile
from unittest import mock
from pathlib import Path
os.environ['NO_SLEEP']='1'
import replay as P, lab as L, radar as R

E=dt.datetime(2026,12,2,18,0,tzinfo=dt.timezone.utc)
def tr(mint='M', **k):
    t={'version':'v2','mint':mint,'pool':'P'+mint,'symbol':mint,'entry':1.0,'fill':1.0,'cost':0.0,'entry_at':E.isoformat(),'opened':E.isoformat(),
       'status':'closed','pnl':6.0}
    t.update(k); return t
def gt(path):
    """Fake GeckoTerminal: path = [(minutes after entry, price)], newest first like the real API, 1000 per page."""
    calls=[]
    def fetch(url):
        before=int(url.split('before_timestamp=')[1]); calls.append(before)
        rows=[[int(E.timestamp())+60*m,px,px,px,px,1] for m,px in path if int(E.timestamp())+60*m<before]
        return {'data':{'attributes':{'ohlcv_list':sorted(rows,reverse=True)[:1000]}}}
    fetch.calls=calls
    return fetch


# The rule tests below exercise every exit/entry mechanic, including those of strategies retired from the live lab on Dec 9,
# so they run with the retired ones put back. LiveConfig checks the real list.
_ALL=None
def setUpModule():
    global _ALL
    S=L.STRATEGIES+L.RETIRED_DEC9
    _ALL=[mock.patch.object(L,'STRATEGIES',S),mock.patch.object(L,'BY_ID',{x['id']:x for x in S})]
    for m in _ALL: m.start()
def tearDownModule():
    for m in _ALL: m.stop()

class Replay(unittest.TestCase):
    def test_candles_page_back_through_the_window(self):
        f=gt([(m,1.0) for m in range(0,1600)])
        cs=P.candles_for(tr(),f,lambda: None)
        self.assertEqual(len(cs),60*P.HOURS); self.assertEqual(len(f.calls),2)   # 25 h window, 2 pages; self.assertTrue(cs[0][0]<cs[-1][0])
    def test_cautious_order_in_a_minute(self):
        cs=[[int(E.timestamp())+60,1.0,1.6,0.6,1.0]]                    # one minute that hit both +60% and −40%
        sh=P.replay(tr(),cs); self.assertEqual(sh['lab']['pos']['now']['reason'],'stop_loss')
    def test_entry_minute_skipped_and_left_open_closes(self):
        cs=[[int(E.timestamp()),2.0,2.0,2.0,2.0],[int(E.timestamp())+120,1.1,1.1,1.1,1.1]]
        sh=P.replay(tr(),cs); p=sh['lab']['pos']['now']
        self.assertEqual((p['reason'],p['pnl']),('no_price',1.0))
    def test_main_caches_reports_and_skips_new_or_unfinished(self):
        d=tempfile.mkdtemp(); P.STATE=Path(d)
        trades=[tr('A'),tr('B',entry_at='2026-12-07T16:00:00+00:00'),tr('C',version='v1'),tr('D',pool=None)]
        rp=Path(d)/'radar.json'; rp.write_text(json.dumps({'trades':trades}))
        f=gt([(5,1.6)]); P.HOOK=''
        r=P.main(rp,now=dt.datetime(2026,12,8,tzinfo=dt.timezone.utc),fetch=f,pause=lambda: None)
        self.assertEqual((r['replayed'],r['strategies']['now']['all']['pnl'],r['still_to_fetch']),(1,6.0,0))
        n=len(f.calls); P.main(rp,now=dt.datetime(2026,12,8,tzinfo=dt.timezone.utc),fetch=f,pause=lambda: None)
        self.assertEqual(len(f.calls),n)                                 # cached: no second fetch
        self.assertTrue((Path(d)/'replay.json').exists())
    def test_board(self):
        sh=P.replay(tr(),[[int(E.timestamp())+60,1.6,1.6,1.6,1.6]])
        e=L.board_embed([sh],E,title='🧪 Strategy lab · replay of past trades',intro='Replayed %d coins.')
        self.assertEqual(e['description'].split('\n')[0],'Replayed 1 coins.'); self.assertEqual(e['title'],'🧪 Strategy lab · replay of past trades')

class TestingLabel(unittest.TestCase):
    def test_members_copy_is_labelled_owner_copy_is_not(self):
        msg=R.payload([{'title':'🟢 BUY $FROG','footer':{'text':'Paper trade'}}],buy='M')
        m=R.for_members(msg)['embeds'][0]
        self.assertTrue(m['title'].startswith('🧪 TESTING · 🟢 BUY')); self.assertIn('still being tested',m['footer']['text'])
        self.assertEqual(msg['embeds'][0]['title'],'🟢 BUY $FROG')
        self.assertEqual(R.testing_label(m),m)                           # never labelled twice
        self.assertIn('Testing:',R.grad_board_payload({'trades':[]},E)['embeds'][0]['description'])
        self.addCleanup(setattr,R,'MEMBERS_TESTING',True); R.MEMBERS_TESTING=False
        self.assertEqual(R.for_members(msg)['embeds'][0]['title'],'🟢 BUY $FROG')

if __name__=='__main__': unittest.main()


class BoardPostRefused(unittest.TestCase):
    def test_deleted_webhook_does_not_crash_the_run(self):
        import urllib.error
        def opener(req, timeout=None): raise urllib.error.HTTPError(req.full_url, 404, 'Not Found', {}, None)
        state = {'board_id': '123'}
        with mock.patch.object(P, 'HOOK', 'https://discord.com/api/webhooks/1/x'):
            P.post_board({'title': 't'}, state, opener=opener)    # edit 404 → post 404 → logged, no exception
        self.assertEqual(state['board_id'], '123')
