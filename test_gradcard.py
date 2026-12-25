import io, json, tempfile, unittest, urllib.error
import gradcard as G, fibchart as F
def mk(c): return [[i*300,c[max(0,i-1)],max(c[max(0,i-1)],x),min(c[max(0,i-1)],x),x] for i,x in enumerate(c)]
P={'mint':'Mpump','pool':'PO','symbol':'A`<@1>','price':1.5,'mcap':1.5e6,'liq':2e4,'buyers15':30,'buys15':60,'sells15':20,'vol15':9e3}
import datetime as dt
NOW=dt.datetime(2026,12,24,12,tzinfo=dt.timezone.utc); T=NOW.timestamp()
def v(age=60): return G.facts(P,80,1.2,12,[('Mint locked',True),('LP',False)],900,[],T-age*60,NOW,'why')
def err(code): return urllib.error.HTTPError('u',code,'x',{},None)
class Resp(io.BytesIO):
    def __enter__(s): return s
    def __exit__(s,*a): return False
class T_(unittest.TestCase):
    def test_run(self):
        self.assertEqual(G.find_run(mk([1,1.4,2,1.7])),[1,2]); self.assertEqual(G.find_run(mk([1,2,1.1,1,1.5,2.6,2.3])),[1,2.6])
        self.assertEqual(G.find_run(mk([1,2,1.1,1.12])),[1,2]); self.assertIsNone(G.find_run(mk([1,1.1,1.05])))
    def test_candles(self):
        d={'data':{'attributes':{'ohlcv_list':[[600,1,2,1,2,5],[300,1,1,1,1,5],[900,1,0,1,1,5],None,['x']]}}}
        self.assertEqual([b[0] for b in G.candles(d)],[300,600]); self.assertEqual(G.candles(None),[]); self.assertEqual(G.candles({}),[])
    def test_chart_page_has_neutral_marks(self):
        got=[]; old=F.draw; F.draw=lambda *a,name=None,**k: got.append(F.page(*a,**k)) or '/x.png'
        try:
            for c in ([1,1.4,2,1.7,1.5],[1,1.05,1.02,1.04,1.05]): self.assertEqual(G.chart(dict(v(),at=1200),mk(c),2000,(1800,1.6)),'/x.png')
        finally: F.draw=old
        for h in got: self.assertIn('CALLED',h); self.assertIn('ENDED',h); self.assertNotRegex(h,r'\b(BUY|SELL|SOLD|SKIP)\b')
        self.assertIn('0.618',got[0]); self.assertNotIn('0.618',got[1]); self.assertIsNone(G.chart(v(),mk([1,2,3]),T))
    def test_young_coin_shows_start_time(self):
        s=json.dumps(G.call_card(v(10),T)); self.assertIn('Starts <t:%d:R>'%(T+1200),s); self.assertEqual(G.wait_s(v(10),T),1200)
        self.assertEqual((G.wait_s(v(),T),G.wait_s(v(),T+7200)),(900,3600))
    def test_ended_call_does_not_promise_a_chart(self):
        over={'move':0.7,'reason':'reached the +50% target'}
        for x in (v(10),v(60)):   # ended before and after the coin was 30 minutes old
            s=json.dumps(G.call_card(x,T,None,None,over)); self.assertIn('RESULT',s); self.assertNotIn('FIB CHART',s); self.assertIn('FIB CHART',json.dumps(G.call_card(x,T)))
        self.assertIn('attachment://fib.png',json.dumps(G.call_card(v(),T,None,'/x.png',over)))
    def test_card_is_a_container_with_every_part(self):
        p=G.call_card(v(),T,1.8,'/x.png'); s=json.dumps(p,ensure_ascii=False); self.assertEqual(p['flags'],1<<15); self.assertNotIn('embeds',p); self.assertEqual(p['components'][0]['type'],17)
        for k in ('CALLED','EVIDENCE','MARKET','SAFETY','PRICE SINCE CALL','+20.0%','attachment://fib.png','CA: `Mpump`','DexScreener','Testing'): self.assertIn(k,s)
        self.assertNotIn('<@1>',s); self.assertLessEqual(len(p['components'][0]['components']),30)
    def test_send_never_posts_twice(self):
        f=tempfile.NamedTemporaryFile(suffix='.png'); f.write(b'PNG'); f.flush(); n=[]
        def op(e):
            def o(req,timeout): n.append(req); raise e
            return o
        for e in (err(500),err(400),TimeoutError()):
            n.clear(); self.assertIsNone(G.send('https://h/1/t',{'a':1},None,f.name,op(e),lambda s:None)); self.assertEqual(len(n),1)
        self.assertEqual(G.send('https://h/1/t',{},'5',None,op(err(404))),'missing')
        ok=lambda req,timeout: n.append(req) or Resp(b'{"id":"9"}'); self.assertEqual(G.send('https://h/1/t?thread_id=3',{'a':1},opener=ok),'9'); self.assertIn('wait=true&with_components=true&thread_id=3',n[-1].full_url)
    def test_refused_picture_on_an_edit_falls_back(self):
        log=[]; post=lambda p,mid,pic: log.append(pic) or not pic
        self.assertTrue(G.deliver(post,lambda q:{},'/x','5')); self.assertEqual(log,['/x',None])
        log.clear(); G.deliver(lambda p,m,pic: log.append(pic),lambda q:{},'/x'); self.assertEqual(log,['/x'])
class FastRiser(unittest.TestCase):
    V={'mint':'M'*40+'pump','pool':'P'*43,'symbol':'X','price':1e-4,'mcap':1e5,'liq':2e4,'at':1798137645,'born':1798137000,'score':87,'age':6,'held':2.844,'buyers':700,'share':58,'vol':9e4,'checks':[['Mint revoked',True]],'holders':1210,'names':['X'],'why':'why'}
    def test_note_only_on_open_calls_that_ran(self):
        import json
        j=lambda **k: json.dumps(G.call_card({**self.V,**k.pop('v',{})},1798137645,**k),ensure_ascii=False)
        self.assertIn('already up 184% since it left Pump.fun',j()); self.assertIn('already up 50%',j(v={'held':1.5}))
        for held in (1.49,0,None): self.assertNotIn('FAST RISER',j(v={'held':held}))
        self.assertIn('over 1,000%',j(v={'held':40})); self.assertNotIn('FAST RISER',j(over={'move':-.6,'reason':'fell'}))
        self.assertNotRegex(j(),r'\\b(BUY|SELL)\\b')

if __name__=='__main__': unittest.main()
