"""⚡ live.py: WebSocket trade alerts that wake the smart-trades feed within seconds (2026-12-09)."""
import json, queue, socket, struct, threading, time, unittest
import live as LV, radar as R, smart_feed as SF

def frame(text, op=0x1):
    d=text.encode() if isinstance(text,str) else text; n=len(d)
    return bytes([0x80|op])+(bytes([n]) if n<126 else bytes([126])+struct.pack('>H',n))+d

class Client(unittest.TestCase):
    def test_handshake_send_and_receive_over_a_real_socket(self):
        a,b=socket.socketpair()
        def server():
            req=b''
            while b'\r\n\r\n' not in req: req+=b.recv(1024)
            b.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n')
            b.sendall(frame(b'',0x9)+frame('x'*300))                       # a ping, then a 300-byte message
            for _ in range(2):                                              # the pong, then 'hello'
                h=b.recv(2); n=h[1]&0x7f; mask=b.recv(4); data=b''
                while len(data)<n: data+=b.recv(n-len(data))
                got.append((h[0]&0x0f,bytes(c^mask[i%4] for i,c in enumerate(data))))
        got=[]; t=threading.Thread(target=server); t.start()
        ws=LV.WS('ws://example/',connect=lambda addr,timeout: a)
        self.assertEqual(ws.recv(),'x'*300)                                 # the ping was answered with a pong on the way
        ws.send('hello'); t.join(2)
        self.assertEqual(got,[(0xA,b''),(0x1,b'hello')])
        a.close(); b.close()

    def test_notifications_map_to_wallets(self):
        ids={1:'W1',2:'W2'}; subs={}; seen=[]
        LV.handle(json.dumps({'jsonrpc':'2.0','id':2,'result':77}),ids,subs,seen.append)
        LV.handle(json.dumps({'method':'logsNotification','params':{'subscription':77,'result':{'value':{'signature':'s','err':None}}}}),ids,subs,seen.append)
        LV.handle(json.dumps({'method':'logsNotification','params':{'subscription':77,'result':{'value':{'signature':'s','err':{'x':1}}}}}),ids,subs,seen.append)
        LV.handle(json.dumps({'method':'logsNotification','params':{'subscription':99,'result':{'value':{}}}}),ids,subs,seen.append)
        LV.handle('not json',ids,subs,seen.append)
        self.assertEqual(seen,['W2'])                                       # failed and unknown ones are ignored

    def test_run_subscribes_alerts_and_stops(self):
        stop=threading.Event(); seen=[]
        class Fake:
            def __init__(self,url,timeout): self.out=[]; self.msgs=[json.dumps({'id':1,'result':5}),
                json.dumps({'method':'logsNotification','params':{'subscription':5,'result':{'value':{'err':None}}}})]
            def send(self,t): self.out.append(json.loads(t)); made.append(self)
            def recv(self):
                if self.msgs: return self.msgs.pop(0)
                stop.set(); return None
            def ping(self): pass
            def close(self): pass
        made=[]
        LV.run(lambda: {'W1'},seen.append,stop,log=lambda *a: None,ws_factory=Fake)
        self.assertEqual(seen,['W1'])
        self.assertEqual(made[0].out[0]['params'],[{'mentions':['W1']},{'commitment':'confirmed'}])

    def test_run_retries_after_a_dropped_connection(self):
        stop=threading.Event(); tries=[]; logs=[]
        def boom(url,timeout):
            tries.append(1)
            if len(tries)>=2: stop.set()
            raise ConnectionError('x')
        orig=stop.wait; stop.wait=lambda t=None: orig(0)
        LV.run(lambda: {'W1'},lambda w: None,stop,log=logs.append,ws_factory=boom)
        self.assertGreaterEqual(len(tries),2); self.assertIn('connection lost',logs[0])

class Wake(unittest.TestCase):
    def test_a_live_alert_reads_just_that_wallet_straight_away(self):
        calls=[]; orig=R.feed_once
        R.feed_once=lambda s,now,only=None: calls.append(only)
        try:
            stop=threading.Event(); woke=queue.Queue()
            t=threading.Thread(target=R.feed_loop,args=({},stop,3600),kwargs={'woke':woke},daemon=True); t.start()
            time.sleep(0.1); woke.put('W1'); woke.put('W2'); time.sleep(0.6); stop.set(); t.join(2)
        finally: R.feed_once=orig
        self.assertEqual(calls[0],None)                                     # the first full look
        self.assertEqual(calls[1],{'W1','W2'})                              # then the woken wallets, together, well before the next look

    def test_only_skips_the_timer_and_other_wallets(self):
        s={'feed':{'last':{},'at':'2999-01-01T00:00:00+00:00'}}
        asked=[]
        def rpc(method, params):
            asked.append((method,params[0])); return []
        orig=(SF.HOOK,SF.wallets); SF.HOOK='x'; SF.wallets=lambda path=None: {'W1':'smart','W2':'smart'}
        try:
            import datetime as dt
            SF.tick(s,dt.datetime.now(dt.timezone.utc),lambda p: True,call=rpc,only={'W2'})
        finally: SF.HOOK,SF.wallets=orig
        self.assertEqual(asked,[('getSignaturesForAddress','W2')])

if __name__=='__main__': unittest.main()
