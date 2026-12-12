import io, json, os, unittest, urllib.error
import radar as R

T={'symbol':'BONK<x>','mint':'M1','entry':0.0001,'opened':'2026-12-08T10:00:00','strategy':'graduate',
   'signal':{'reason':'take_profit','price':0.00018,'at':'2026-12-08T12:30:00'}}

class SellCard(unittest.TestCase):
    def test_content(self):
        h=R.sell_card(T)
        for x in ('GRADUATES','PAPER SELL','SELL SIGNAL · TAKE PROFIT','$BONK&lt;x&gt;','+80.0%','2h','WHISK'):
            self.assertIn(x,h)
        self.assertNotIn('🎯',h); self.assertIn('TESTING',R.sell_card(T,True))

    def test_edit_keeps_card(self):
        p=R.with_sell_card({'embeds':[{'title':'x'}]},'99')
        self.assertEqual(p['attachments'],[{'id':'99'}]); self.assertEqual(p['embeds'][0]['image']['url'],'attachment://sell.png')
        self.assertEqual(R.with_sell_card({'embeds':[]},None),{'embeds':[]})

class PostCard(unittest.TestCase):
    def setUp(self): self.old=os.environ.get('DISCORD_PICK_IMAGES'); os.environ['DISCORD_PICK_IMAGES']='on'; self.reqs=[]
    def tearDown(self):
        if self.old is None: os.environ.pop('DISCORD_PICK_IMAGES',None)
        else: os.environ['DISCORD_PICK_IMAGES']=self.old
    def fake(self, page, name):
        import tempfile, pathlib
        p=pathlib.Path(tempfile.mkdtemp(),name); p.write_bytes(b'\x89PNG'+b'0'*2000); return str(p)
    def opener(self, code=None):
        test=self
        class Resp(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s,*a): return False
        def op(req,timeout):
            test.reqs.append(req)
            if code: raise urllib.error.HTTPError(req.full_url,code,'x',{},None)
            return Resp(json.dumps({'id':'111','attachments':[{'id':'222'}]}).encode())
        return op

    def test_posts_multipart_and_returns_ids(self):
        got=R.post_card('https://d/api/webhooks/1/t',{'embeds':[{'title':'SELL'}]},'<html>',opener=self.opener(),render=self.fake)
        self.assertEqual(got,('111','222')); q=self.reqs[0]
        self.assertTrue(q.headers['Content-type'].startswith('multipart/form-data')); self.assertIn(b'attachment://sell.png',q.data)
        self.assertIn('wait=true',q.full_url)

    def test_posted_without_attachment_is_not_posted_again(self):
        import io
        class Resp(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s,*a): return False
        op=lambda req,timeout: Resp(json.dumps({'id':'111','attachments':[]}).encode())
        got=R.post_card('https://d/api/webhooks/1/t',{'embeds':[{'title':'SELL'}]},'<html>',opener=op,render=self.fake)
        self.assertEqual(got,('111',None))                                 # truthy: the caller won't send a plain copy
        self.assertEqual(R.with_sell_card({'embeds':[{}]},None),{'embeds':[{}]})

    def test_failures_return_none(self):
        self.assertIsNone(R.post_card('https://d/api/webhooks/1/t',{'embeds':[{}]},'<html>',opener=self.opener(400),render=self.fake))
        self.assertIsNone(R.post_card('https://d/api/webhooks/1/t',{'embeds':[{}]},'<html>',opener=self.opener(),render=lambda p,n:None))
        os.environ['DISCORD_PICK_IMAGES']='off'
        self.assertIsNone(R.post_card('https://d/api/webhooks/1/t',{'embeds':[{}]},'<html>',opener=self.opener(),render=self.fake))
        self.assertEqual(self.reqs[1:],[])

if __name__=='__main__': unittest.main()
