"""⚡ Live trade alerts for the 🧠 smart-trades feed and 📣 call check (added 2026-12-09, owner's ask: posts within seconds).

Keeps one WebSocket open to Solana's public RPC (wss://api.mainnet-beta.solana.com, free, no key) with a logsSubscribe per
followed wallet (commitment 'confirmed'). When a wallet's transaction confirms, Solana tells us within about a second and
on_trade(wallet) is called; radar.feed_loop then reads just that wallet right away instead of waiting for the next 15-second
look. If the connection drops it reconnects (backing off up to 60 s); the 15-second look keeps running the whole time, so
nothing is missed while it's down. Standard library only (a small WebSocket client below). Read-only: nothing here can trade.
"""
import base64, json, os, socket, ssl, struct, threading, time, urllib.parse

_HK=os.environ.get('HELIUS_API_KEY','').strip()           # optional free Helius key (same one smart_feed uses)
WS_URL=(os.environ.get('SOLANA_WS','').strip() or ('wss://mainnet.helius-rpc.com/?api-key=%s'%_HK if _HK
        else 'wss://api.mainnet-beta.solana.com'))
PING_EVERY=30
RECHECK_EVERY=60          # seconds between checks of the wallet list (a change reconnects with the new list)

class WS:
    """Minimal RFC 6455 client: text frames out (masked), text frames in, ping/pong, close."""
    def __init__(self, url, timeout=20, connect=socket.create_connection):
        u=urllib.parse.urlparse(url); port=u.port or (443 if u.scheme=='wss' else 80)
        raw=connect((u.hostname,port),timeout=timeout)
        self.sock=ssl.create_default_context().wrap_socket(raw,server_hostname=u.hostname) if u.scheme=='wss' else raw
        key=base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
                           'Sec-WebSocket-Version: 13\r\nUser-Agent: SmartTrades/1.0\r\n\r\n'%(u.path or '/',u.hostname,key)).encode())
        head=b''
        while b'\r\n\r\n' not in head:
            c=self.sock.recv(1)
            if not c: raise ConnectionError('handshake closed')
            head+=c
        if b' 101 ' not in head.split(b'\r\n',1)[0]: raise ConnectionError('handshake refused: %r'%head[:60])
        self.buf=b''; self.lock=threading.Lock()

    def _read(self, n):
        while len(self.buf)<n:
            c=self.sock.recv(65536)
            if not c: raise ConnectionError('closed')
            self.buf+=c
        out,self.buf=self.buf[:n],self.buf[n:]; return out

    def _send(self, op, data=b''):
        mask=os.urandom(4); n=len(data)
        head=bytes([0x80|op])+(bytes([0x80|n]) if n<126 else bytes([0x80|126])+struct.pack('>H',n) if n<65536 else bytes([0x80|127])+struct.pack('>Q',n))
        with self.lock: self.sock.sendall(head+mask+bytes(b^mask[i%4] for i,b in enumerate(data)))

    def send(self, text): self._send(0x1,text.encode())
    def ping(self): self._send(0x9)

    def recv(self):
        """The next text message (None on a read timeout, so the caller can ping)."""
        msg=b''
        while True:
            try: b1,b2=self._read(2)
            except socket.timeout: return None
            op=b1&0x0f; n=b2&0x7f
            if n==126: n=struct.unpack('>H',self._read(2))[0]
            elif n==127: n=struct.unpack('>Q',self._read(8))[0]
            mask=self._read(4) if b2&0x80 else None
            data=self._read(n)
            if mask: data=bytes(b^mask[i%4] for i,b in enumerate(data))
            if op==0x8: raise ConnectionError('server closed')
            if op==0x9: self._send(0xA,data); continue
            if op==0xA: continue
            msg+=data
            if b1&0x80: return msg.decode('utf-8','replace')

    def close(self):
        try: self._send(0x8)
        except Exception: pass
        try: self.sock.close()
        except Exception: pass

def subscribe_all(ws, wallets):
    """One logsSubscribe per wallet. Returns {request id: wallet}."""
    ids={}
    for i,w in enumerate(sorted(wallets),1):
        ids[i]=w
        ws.send(json.dumps({'jsonrpc':'2.0','id':i,'method':'logsSubscribe','params':[{'mentions':[w]},{'commitment':'confirmed'}]}))
    return ids

def handle(msg, ids, subs, on_trade):
    """Process one message: a subscription answer fills subs {sub id: wallet}; a notification calls on_trade(wallet)."""
    try: d=json.loads(msg)
    except ValueError: return
    if 'id' in d and 'result' in d and d['id'] in ids: subs[d['result']]=ids[d['id']]; return
    if d.get('method')!='logsNotification': return
    p=d.get('params') or {}; w=subs.get(p.get('subscription'))
    v=((p.get('result') or {}).get('value') or {})
    if w and not v.get('err'): on_trade(w)

def run(get_wallets, on_trade, stop, log=print, url=None, ws_factory=WS, clock=time.monotonic):
    """Stay connected until stop is set. get_wallets() -> set of addresses to follow; on_trade(wallet) on each confirmed one."""
    url=url or WS_URL; wait=2
    while not stop.is_set():
        ws=None
        try:
            ws_now=set(get_wallets() or ())
            if not ws_now: stop.wait(RECHECK_EVERY); continue
            ws=ws_factory(url,timeout=PING_EVERY)
            ids=subscribe_all(ws,ws_now); subs={}; last_ping=last_check=clock()
            log('live: following %d wallets'%len(ws_now)); wait=2
            while not stop.is_set():
                m=ws.recv()
                if m: handle(m,ids,subs,on_trade)
                t=clock()
                if t-last_ping>=PING_EVERY: ws.ping(); last_ping=t
                if t-last_check>=RECHECK_EVERY:
                    last_check=t
                    if set(get_wallets() or ())!=ws_now: log('live: wallet list changed, reconnecting'); break
        except Exception as e:
            log('live: connection lost (%s), retrying in %ds'%(type(e).__name__,wait)); stop.wait(wait); wait=min(wait*2,60)
        finally:
            if ws: ws.close()
