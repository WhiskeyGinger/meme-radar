import json, os, unittest, urllib.error
from unittest import mock
import radar as R, cardkit as K

P={'symbol':'FROGGY','price':0.00012,'mcap':250000,'liq':40000,'mint':'Abcpump','pool':'Pool1'}

class Resp:
    status=200
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def read(self): return b'{"id":"1"}'

class Cards(unittest.TestCase):
    def test_card_html(self):
        h=R.meme_card(P,82,'graduate',testing=True)
        self.assertIn('$FROGGY',h); self.assertIn('GRADUATES',h); self.assertIn('TESTING',h); self.assertIn('ODDS',h)

    def test_members_copy_marks_card_testing(self):
        p=dict(R.payload([{'title':'x'}],buy='Abcpump'),_card={'p':P,'sc':80})
        with mock.patch.object(R,'MEMBERS_TESTING',True): q=R.for_members(p)
        self.assertTrue(q['_card']['testing']); self.assertNotIn('testing',p['_card'])

    def test_picture_sent_with_button(self):
        seen=[]
        def opener(req,timeout=0): seen.append(req); return Resp()
        p=dict(R.payload([{'title':'a'},{'title':'b'}],buy='Abcpump'),_card={'p':P,'sc':80})
        with mock.patch.dict(os.environ,{'DISCORD_PICK_IMAGES':'on'}), mock.patch.object(K,'render',lambda *a,**k: __file__):
            self.assertTrue(R.deliver('https://hook',p,opener,lambda s:None))
        self.assertEqual(len(seen),1); self.assertIn('with_components=true',seen[0].full_url)
        self.assertIn(b'attachment://meme.png',seen[0].data); self.assertNotIn(b'_card',seen[0].data.split(b'files[0]')[0])

    def test_render_failure_sends_text(self):
        seen=[]
        def opener(req,timeout=0): seen.append(req); return Resp()
        p=dict(R.payload([{'title':'a'}],buy='Abcpump'),_card={'p':P,'sc':80})
        with mock.patch.dict(os.environ,{'DISCORD_PICK_IMAGES':'on'}), mock.patch.object(K,'render',lambda *a,**k: None):
            self.assertTrue(R.deliver('https://hook',p,opener,lambda s:None))
        body=json.loads(seen[-1].data); self.assertNotIn('_card',body); self.assertNotIn('image',body['embeds'][0])

    def test_off_sends_text(self):
        seen=[]
        def opener(req,timeout=0): seen.append(req); return Resp()
        p=dict(R.payload([{'title':'a'}]),_card={'p':P,'sc':80})
        with mock.patch.dict(os.environ,{'DISCORD_PICK_IMAGES':'off'}):
            self.assertTrue(R.deliver('https://hook',p,opener,lambda s:None))
        self.assertEqual(seen[0].headers.get('Content-type'),'application/json')


class CallCardSending(unittest.TestCase):
    """📣 call-check messages carrying ready-made card HTML (_html / _file)."""
    def msg(self): return dict(R.payload([{'title':'📣 $URANUS'}],buy='Abcpump'),_html='<html>card</html>',_file='call.png')

    def test_deliver_attaches_card(self):
        seen=[]
        class Got(Resp):
            def read(self): return b'{"id":"9","attachments":[{"id":"77"}]}'
        def opener(req,timeout=0): seen.append(req); return Got()
        with mock.patch.dict(os.environ,{'DISCORD_PICK_IMAGES':'on'}), mock.patch.object(K,'render',lambda *a,**k: __file__):
            self.assertTrue(R.deliver('https://hook',self.msg(),opener,lambda s:None))
            self.assertEqual(R.post_call('https://hook',self.msg(),opener),('9','77'))
        self.assertIn(b'attachment://call.png',seen[0].data); self.assertNotIn(b'_html',seen[0].data.split(b'files[0]')[0])

    def test_post_call_falls_back_to_text(self):
        seen=[]
        def opener(req,timeout=0): seen.append(req); return Resp()
        with mock.patch.dict(os.environ,{'DISCORD_PICK_IMAGES':'on'}), mock.patch.object(K,'render',lambda *a,**k: None):
            self.assertEqual(R.post_call('https://hook',self.msg(),opener),'1')
        body=json.loads(seen[-1].data); self.assertNotIn('_html',body); self.assertNotIn('_file',body)

if __name__=='__main__': unittest.main()
