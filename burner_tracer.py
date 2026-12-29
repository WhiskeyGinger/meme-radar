"""🕵️ Burner tracer: finds unlisted "quiet" side wallets (burners) of known Solana KOLs on Pump.fun (added 2026-12-29, owner's ask).

Research only. Reads public on-chain data through Helius; never signs, trades or posts anything. A match is evidence, not proof:
check every wallet on Solscan before you trust it.

Three modules
  1. Direct 2-hop tracer: SOL the KOL sends out (1-50 SOL, outside their trading bursts) → hop-1 wallets → hop-2 wallets within 24 h.
     A hop wallet is flagged when it is fresh (< 50 transactions ever), had no swaps before it was funded, and buys Pump.fun coins
     (>= 0.05 SOL) within 48 h of the funding.
  2. CEX / instant-swap matcher: the KOL's outflows of 1.5-50 SOL to an exchange or swap service (or to a one-time deposit address
     that sweeps into one within 30 min) are logged. A fresh early buyer (from module 3) funded by an exchange/swap wallet matches
     when its SOL arrived 3-20 min after a logged outflow and the amount is 97.5-99.8% of it (fees).
  3. Pre-call accumulation: for a coin the KOL called (contract + tweet time) or, automatically, each coin the KOL bought recently
     (the KOL's own first buy stands in for the tweet), the first 25 buyers before that moment that took 0.5-3% of supply at least
     2 min early are checked against modules 1 and 2. Burners funded by the same parent, or buying within 60 s of each other on 2+
     coins, share a linked_cluster_id so other scanners can treat them as one trader.

Adding several KOLs at once
  python burner_tracer.py --paste             # paste lines, then Ctrl-D (Ctrl-Z Enter on Windows)
  python burner_tracer.py --kols-file kols.txt
  python burner_tracer.py --kol "LJC 6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2" --kol "Dior D2wBct..."
  Any line holding a Solana address works: "Cooker\t@CookerFlips\t8deJ9x...", "Cooker 8deJ9x...", or just the address.
  The first word is the name (the @handle if there is no name). Added KOLs join CONFIG's list; --only uses just the added ones.
  In GitHub: Actions → "🕵️ Burner tracer" → Run workflow → paste the lines in "kols". Results land on the burners-data branch.

Outputs: discovered_burners.json (full evidence) and watchlist_import.json ([{"address","name","emoji"}] for wallet trackers).
"""
import argparse, asyncio, json, os, re, sys, time
from collections import Counter, defaultdict

# ───────────────────────────── CONFIG ─────────────────────────────
CONFIG = {
    'KOL_WALLETS': {
        'Cupsey':   'suqh5sHtr8HyJ7q8scBimULPkPpA557prMG47xCHQfK',
        'Cented':   'CyaE1VxvBrahnPWkqm5VsdCvyS2QmNht2UFrKJHga54o',
        'Gake':     'DNfuF1L62WWyW3pNakVkyGGFzVVhj4Yr52jSmdTyeBHm',
        'slingoor': '5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij',
        'Cooker':   '8deJ9xeUvXSJwicYptA9mHsU2rN2pDx37KWzkDkEXhU6',
        'Decu':     '4vw54BmAogeRV3vPKWyFet5yf8DTLcREzdSzx4rw9Ud9',
    },
    # Exchange hot wallets and instant-swap services. A wallet funded by one of these has an "obfuscated" trail (module 2).
    # These are the commonly published labels; they were NOT re-checked when this file was written, so confirm each on Solscan
    # (the account page shows the label, e.g. "Binance 2") and add more the same way: 'Name': 'address'.
    # FixedFloat, ChangeNOW and deBridge/Mayan rotate addresses: open a known swap on Solscan, copy the address that sent the SOL,
    # and add it here. Besides this list, any funder with more than BUSY_TXS transactions in a day counts as exchange-like.
    'CEX_AND_SWAP_WALLETS': {
        'Binance 2':   '5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9',
        'Binance 1':   '9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM',
        'Coinbase 1':  'H8sMJSCQxfKiFTCfDR3DUMLPwcRbM61LGFJ8N4dK3WjS',
        'Coinbase 2':  '2AQdpHJ2JpcEgPiATUXjQxA8QmafFegfQwSLWSprPicm',
        'Coinbase 4':  'GJRs4FwHtemZ5ZE9x3FNvJ8TMwitKTh21yxdRPqn7npE',
        'Bybit':       'AC5RDfQFmDS1deWZos921JfqscXdByf8BKHs5ACWjtW2',
        'OKX':         '5VCwKtCXgCJ6kit5FybXjvriW3xELsFDhYrPSqtJNmcD',
        # 'FixedFloat':  '<address from Solscan>',
        # 'ChangeNOW':   '<address from Solscan>',
        # 'deBridge':    '<address from Solscan>',
        # 'Mayan':       '<address from Solscan>',
    },
    'LOOKBACK_DAYS': 7,
    # Module 1
    'M1_MIN_SOL': 1.0, 'M1_MAX_SOL': 50.0,
    'QUIET_MINUTES': 10,            # an outflow within this many minutes of one of the KOL's swaps is trading, not funding
    'HOP2_WINDOW_H': 24, 'HOP2_MIN_SOL': 0.5,
    'FRESH_MAX_TXS': 50,            # "fresh" = fewer than this many transactions ever
    'BUY_WINDOW_H': 48, 'MIN_BUY_SOL': 0.05,
    # Module 2
    'M2_MIN_SOL': 1.5, 'M2_MAX_SOL': 50.0,
    'SWEEP_MINUTES': 30,            # a one-time deposit address must forward into an exchange within this
    'MATCH_MIN_MINUTES': 3, 'MATCH_MAX_MINUTES': 20,
    'MATCH_MIN_RATIO': 0.975, 'MATCH_MAX_RATIO': 0.998,
    'BUSY_TXS': 1000,               # a funder with 1000+ transactions in its newest page of history is exchange-like
    # Module 3
    'FIRST_BUYERS': 25,
    'SUPPLY': 1_000_000_000, 'MIN_SUPPLY_PCT': 0.5, 'MAX_SUPPLY_PCT': 3.0,
    'MIN_LEAD_MINUTES': 2,          # bought at least this long before the tweet (or the KOL's own buy)
    'AUTO_COINS_PER_KOL': 6,        # coins taken from each KOL's recent buys when no --token is given
    'MINT_SIG_PAGES': 10,           # 10 x 1000 signatures back to a coin's first trade; busier coins are skipped
    'CLUSTER_SECONDS': 60,
    'SNIPER_KOLS': 3,               # early on coins of this many different KOLs with no funding link = sniper bot, dropped
    # Helius limits (free plan: ~10 RPC calls/s, ~2 enhanced-API calls/s)
    'RPC_PER_SEC': 8, 'ENHANCED_PER_SEC': 2, 'MAX_CALLS': 4000, 'MAX_RETRIES': 6,
    # Enhanced calls cost about 100 credits each, plain RPC calls 1; the free plan has 1M a month and the radar lives on the same key.
    'MAX_ENHANCED': 600,            # per scan (about 60,000 credits); env BURNER_MAX_ENHANCED
    'FUNDING_SHARE': 0.6,           # modules 1 and 2 may use this part, so module 3 always gets its turn
}
WSOL = 'So11111111111111111111111111111111111111112'
STABLES = {'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v', 'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB'}
PUMP_SOURCES = {'PUMP_FUN', 'PUMP_AMM', 'PUMP_SWAP'}
ADDR = re.compile(r'\b[1-9A-HJ-NP-Za-km-z]{32,44}\b')
LAMPORTS = 1e9

# ───────────────────────────── input ─────────────────────────────
def load_env(path='.env'):
    """KEY=value lines from .env into os.environ (existing variables win). python-dotenv is not needed."""
    try:
        with open(path, encoding='utf-8') as f: lines = f.read().splitlines()
    except OSError: return
    for ln in lines:
        ln = ln.strip()
        if not ln or ln.startswith('#') or '=' not in ln: continue
        k, v = ln.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def parse_kols(text):
    """{name: address} from pasted text. Works line by line ("Cooker @CookerFlips 8deJ…") and also when many are pasted on one
    line (GitHub's input box flattens line breaks): each address takes its name from the words just before it on the same line,
    after the previous address. An @handle is used when there is no plain name; no words at all → the address's first 6 letters.
    Same name twice gets a number; the same address twice is kept once."""
    out, seen, prev = {}, set(), 0
    for m in ADDR.finditer(text or ''):
        addr, seg = m.group(0), text[prev:m.start()].split('\n')[-1]; prev = m.end()
        if addr in seen: continue
        words = [w for w in re.split(r'[\s,;|]+', seg) if w and w.lower() not in ('none', 'verified', '-', '—')]
        plain = [w for w in words if not w.startswith('@')]
        name = (plain[0] if plain else (words[0].lstrip('@') if words else addr[:6] + '…'))[:32]
        base, n = name, 2
        while name in out: name = '%s_%d' % (base, n); n += 1
        out[name] = addr; seen.add(addr)
    return out

def parse_tokens(items, kols):
    """--token CA:UNIX_TS:KOL (KOL = name or address) → [(mint, ts, kol_address)]."""
    out = []
    for it in items or []:
        parts = [p.strip() for p in re.split(r'[:,]+', it.strip()) if p.strip()]
        if len(parts) < 3: raise SystemExit('--token needs CA:UNIX_TS:KOL, got %r' % it)
        mint, ts, who = parts[0], int(float(parts[1])), parts[2]
        addr = kols.get(who) or (who if who in kols.values() else None)
        if not addr: raise SystemExit('--token: unknown KOL %r (add it with --kol first)' % who)
        out.append((mint, ts, addr))
    return out

# ───────────────────────────── Helius client ─────────────────────────────
class Limiter:
    def __init__(self, per_sec): self.gap, self.next, self.lock = 1.0 / per_sec, 0.0, asyncio.Lock()
    async def wait(self):
        async with self.lock:
            now = time.monotonic(); t = max(now, self.next); self.next = t + self.gap
        if t > now: await asyncio.sleep(t - now)

class Budget(RuntimeError): pass

class Helius:
    def __init__(self, key, cfg, session):
        self.key, self.cfg, self.s = key, cfg, session
        self.rpc_url = 'https://mainnet.helius-rpc.com/?api-key=' + key
        self.api = 'https://api.helius.xyz/v0'
        self.rl, self.el = Limiter(cfg['RPC_PER_SEC']), Limiter(cfg['ENHANCED_PER_SEC'])
        self.calls = Counter(); self.enhanced_limit = cfg['MAX_ENHANCED']

    async def _go(self, method, url, body, lim, kind):
        if sum(self.calls.values()) >= self.cfg['MAX_CALLS']: raise Budget('call budget used up (MAX_CALLS)')
        if kind == 'enhanced' and self.calls['enhanced'] >= self.enhanced_limit: raise Budget('credit budget used up (MAX_ENHANCED)')
        delay = 1.0
        for attempt in range(self.cfg['MAX_RETRIES']):
            await lim.wait()
            try:
                async with self.s.request(method, url, json=body) as r:
                    self.calls[kind] += 1
                    if r.status == 429 or r.status >= 500:
                        ra = r.headers.get('Retry-After')
                        await asyncio.sleep(float(ra) if ra and ra.replace('.', '', 1).isdigit() else delay); delay = min(delay * 2, 30); continue
                    if r.status >= 400: self.calls['refused'] += 1; return None
                    return await r.json(content_type=None)
            except (asyncio.TimeoutError, OSError) as e:
                await asyncio.sleep(delay); delay = min(delay * 2, 30)
        return None

    async def rpc(self, method, params):
        out = await self._go('POST', self.rpc_url, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}, self.rl, 'rpc')
        return (out or {}).get('result')

    async def history(self, addr, since=0, until=None, max_pages=10):
        """Parsed transactions of addr, newest first, back to `since` (unix s)."""
        out, before = [], None
        for _ in range(max_pages):
            u = '%s/addresses/%s/transactions?api-key=%s&limit=100' % (self.api, addr, self.key)
            if before: u += '&before=' + before
            page = await self._go('GET', u, None, self.el, 'enhanced')
            if not isinstance(page, list) or not page: break
            out += [t for t in page if (until is None or (t.get('timestamp') or 0) <= until)]
            before = page[-1]['signature']
            if len(page) < 100 or (page[-1].get('timestamp') or 0) < since: break
        return [t for t in out if (t.get('timestamp') or 0) >= since]

    async def parse(self, sigs):
        out = []
        for i in range(0, len(sigs), 100):
            got = await self._go('POST', '%s/transactions?api-key=%s' % (self.api, self.key), {'transactions': sigs[i:i + 100]}, self.el, 'enhanced')
            if isinstance(got, list): out += [t for t in got if t]
        return out

    async def sigs(self, addr, limit=1000, before=None):
        opt = {'limit': limit}
        if before: opt['before'] = before
        return await self.rpc('getSignaturesForAddress', [addr, opt]) or []

    async def oldest_sigs(self, addr, pages):
        """Successful signatures oldest first, or None when addr has more than pages x 1000."""
        allsig, before = [], None
        for _ in range(pages):
            page = await self.sigs(addr, 1000, before)
            allsig += page
            if len(page) < 1000: return [x for x in reversed(allsig) if not x.get('err')]
            before = page[-1]['signature']
        return None

# ───────────────────────────── transaction helpers (pure) ─────────────────────────────
def sol_out(tx, frm, to=None):
    """[(to, sol)] plain SOL sent by frm in tx (to a given wallet only, if set)."""
    return [(n.get('toUserAccount'), (n.get('amount') or 0) / LAMPORTS) for n in tx.get('nativeTransfers') or []
            if n.get('fromUserAccount') == frm and n.get('toUserAccount') and n.get('toUserAccount') != frm
            and (to is None or n.get('toUserAccount') == to)]

def sol_in(tx, to):
    return [(n.get('fromUserAccount'), (n.get('amount') or 0) / LAMPORTS) for n in tx.get('nativeTransfers') or []
            if n.get('toUserAccount') == to and n.get('fromUserAccount') and n.get('fromUserAccount') != to]

def tokens_in(tx, wallet):
    """{mint: amount} of non-SOL, non-stable tokens wallet received in tx."""
    got = Counter()
    for t in tx.get('tokenTransfers') or []:
        if t.get('toUserAccount') == wallet and t.get('mint') not in STABLES and t.get('mint') != WSOL and (t.get('tokenAmount') or 0) > 0:
            got[t['mint']] += float(t['tokenAmount'])
    return got

def sol_spent(tx, wallet):
    for a in tx.get('accountData') or []:
        if a.get('account') == wallet: return max(0.0, -(a.get('nativeBalanceChange') or 0) / LAMPORTS)
    return sum(s for _, s in sol_out(tx, wallet))

def is_swap(tx, wallet):
    return tx.get('type') == 'SWAP' or bool(tokens_in(tx, wallet)) or any(
        t.get('fromUserAccount') == wallet and t.get('mint') not in (WSOL,) for t in tx.get('tokenTransfers') or [])

def pump_buys(tx, wallet, min_sol):
    """[(mint, tokens, sol)] Pump.fun coin buys by wallet in tx worth at least min_sol."""
    got = tokens_in(tx, wallet)
    if not got: return []
    pumpish = (tx.get('source') or '') in PUMP_SOURCES
    spent = sol_spent(tx, wallet)
    return [(m, a, spent) for m, a in got.items() if (pumpish or m.endswith('pump')) and spent >= min_sol]

def first_funding(txs, wallet, min_sol=0.05):
    """(funder, sol, ts) of the first incoming SOL transfer >= min_sol, from txs (any order)."""
    for tx in sorted(txs, key=lambda t: t.get('timestamp') or 0):
        for frm, sol in sol_in(tx, wallet):
            if sol >= min_sol: return frm, sol, tx.get('timestamp')
    return None, 0.0, None

def amount_time_match(out_ts, out_sol, in_ts, in_sol, cfg):
    """Module 2 rule: SOL arrived 3-20 min after the KOL's outflow and is 97.5-99.8% of it."""
    if out_ts is None or in_ts is None or not out_sol: return False
    mins = (in_ts - out_ts) / 60.0
    ratio = in_sol / out_sol
    return cfg['MATCH_MIN_MINUTES'] <= mins <= cfg['MATCH_MAX_MINUTES'] and cfg['MATCH_MIN_RATIO'] <= ratio <= cfg['MATCH_MAX_RATIO']

def quiet(ts, swap_times, minutes):
    return all(abs(ts - s) > minutes * 60 for s in swap_times)

class UnionFind:
    def __init__(self): self.p = {}
    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x: self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def union(self, a, b): self.p[self.find(a)] = self.find(b)

def clusters(burners, cfg):
    """{address: 'C1'...}: same parent funder (not an exchange), or buys within CLUSTER_SECONDS on 2+ shared coins."""
    uf = UnionFind(); by_parent = defaultdict(list)
    for a, b in burners.items():
        uf.find(a)
        if b.get('parent') and not b.get('parent_is_exchange'): by_parent[b['parent']].append(a)
    for group in by_parent.values():
        for x in group[1:]: uf.union(group[0], x)
    addrs = list(burners)
    for i, a in enumerate(addrs):
        ta = {s['mint']: s['buy_ts'] for s in burners[a].get('pre_tweet_tokens_sniped', [])}
        for b in addrs[i + 1:]:
            close = sum(1 for s in burners[b].get('pre_tweet_tokens_sniped', [])
                        if s['mint'] in ta and abs(ta[s['mint']] - s['buy_ts']) <= cfg['CLUSTER_SECONDS'])
            if close >= 2: uf.union(a, b)
    roots, out = {}, {}
    for a in sorted(addrs, key=lambda x: (burners[x]['suspected_kol_owner'], x)):
        r = uf.find(a); roots.setdefault(r, 'C%d' % (len(roots) + 1)); out[a] = roots[r]
    return out

def confidence(b):
    direct = any(step.get('module') == 1 for step in b['funding_trail'])
    cex = any(step.get('module') == 2 for step in b['funding_trail'])
    snipes = len(b['pre_tweet_tokens_sniped'])
    hop1 = any(step.get('module') == 1 and step.get('hop') == 1 for step in b['funding_trail'])
    if (direct and snipes >= 1) or (cex and snipes >= 2): return 'CRITICAL'
    if (direct and hop1) or (cex and snipes >= 1) or (direct and b.get('fresh_buyer')) or (snipes >= 2 and b.get('shared_cluster')): return 'HIGH'
    return 'MEDIUM'

# ───────────────────────────── the tracer ─────────────────────────────
class Tracer:
    def __init__(self, h, kols, cfg, log=print):
        self.h, self.kols, self.cfg, self.log = h, kols, cfg, log
        self.cex = {a: n for n, a in cfg['CEX_AND_SWAP_WALLETS'].items() if ADDR.fullmatch(a or '')}
        self.name_of = {a: n for n, a in kols.items()}
        self.since = int(time.time()) - cfg['LOOKBACK_DAYS'] * 86400
        self.kol_txs, self.fresh_cache, self.busy_cache = {}, {}, {}
        self.burners = {}                       # address -> record
        self.partial = False                    # True = the budget ran out before everything was read
        self.outflows = defaultdict(list)       # kol -> [(ts, sol, via, to)] module 2 log
        self.hops = defaultdict(set)            # kol -> hop-1 / hop-2 addresses (module 1, flagged or not)
        self.early = defaultdict(set)           # early buyer -> KOLs whose coins they bought early

    async def kol_history(self, kol):
        if kol not in self.kol_txs: self.kol_txs[kol] = await self.h.history(kol, self.since, max_pages=15)
        return self.kol_txs[kol]

    async def fresh(self, addr):
        """All parsed transactions of addr if it has fewer than FRESH_MAX_TXS, else None."""
        if addr in self.fresh_cache: return self.fresh_cache[addr]
        sigs = await self.h.sigs(addr, self.cfg['FRESH_MAX_TXS'])
        res = None
        if len(sigs) < self.cfg['FRESH_MAX_TXS']:
            res = await self.h.parse([s['signature'] for s in sigs if not s.get('err')])
        self.fresh_cache[addr] = res; return res

    async def exchange_like(self, addr):
        if addr in self.cex: return True
        if addr in self.busy_cache: return self.busy_cache[addr]
        sigs = await self.h.sigs(addr, 1000)
        busy = len(sigs) >= 1000 and (sigs[0].get('blockTime') or 0) - (sigs[-1].get('blockTime') or 0) < 86400
        self.busy_cache[addr] = busy; return busy

    def record(self, addr, kol):
        return self.burners.setdefault(addr, {'burner_address': addr, 'suspected_kol_owner': self.name_of[kol], 'kol_address': kol,
                                              'funding_trail': [], 'pre_tweet_tokens_sniped': [], 'parent': None})

    def burner_test(self, txs, addr, funded_ts):
        """Module 1 criteria on a fresh wallet's full history: no swaps before funding, Pump.fun buys >= MIN_BUY_SOL within 48 h."""
        prior = [t for t in txs if (t.get('timestamp') or 0) < funded_ts and is_swap(t, addr)]
        if prior: return []
        end = funded_ts + self.cfg['BUY_WINDOW_H'] * 3600
        return [b for t in txs if funded_ts <= (t.get('timestamp') or 0) <= end for b in pump_buys(t, addr, self.cfg['MIN_BUY_SOL'])]

    # Module 1 ────────────────
    async def module1(self, kol):
        c = self.cfg; txs = await self.kol_history(kol)
        swaps = [t['timestamp'] for t in txs if is_swap(t, kol) and t.get('timestamp')]
        sent = []
        for t in txs:
            if is_swap(t, kol) or not quiet(t.get('timestamp') or 0, swaps, c['QUIET_MINUTES']): continue
            for to, sol in sol_out(t, kol):
                if c['M1_MIN_SOL'] <= sol <= c['M1_MAX_SOL'] and to not in self.cex and to not in self.name_of: sent.append((to, sol, t['timestamp'], t['signature']))
        self.log('  M1 %s: %d quiet outflows of %g-%g SOL' % (self.name_of[kol], len(sent), c['M1_MIN_SOL'], c['M1_MAX_SOL']))
        for hop1, sol, ts, sig in sent:
            self.hops[kol].add(hop1)
            await self._check_hop(kol, hop1, ts, [{'module': 1, 'hop': 1, 'from': kol, 'to': hop1, 'sol': round(sol, 3), 'ts': ts, 'sig': sig}])
            h1 = await self.fresh(hop1)
            hist = h1 if h1 is not None else await self.h.history(hop1, ts, ts + c['HOP2_WINDOW_H'] * 3600, max_pages=2)
            for t in hist:
                t_ts = t.get('timestamp') or 0
                if not (ts <= t_ts <= ts + c['HOP2_WINDOW_H'] * 3600): continue
                for hop2, sol2 in sol_out(t, hop1):
                    if sol2 < c['HOP2_MIN_SOL'] or hop2 in self.cex or hop2 == kol: continue
                    self.hops[kol].add(hop2)
                    await self._check_hop(kol, hop2, t_ts, [{'module': 1, 'hop': 1, 'from': kol, 'to': hop1, 'sol': round(sol, 3), 'ts': ts, 'sig': sig},
                                                           {'module': 1, 'hop': 2, 'from': hop1, 'to': hop2, 'sol': round(sol2, 3), 'ts': t_ts, 'sig': t.get('signature')}])

    async def _check_hop(self, kol, addr, funded_ts, trail):
        txs = await self.fresh(addr)
        if txs is None: return
        buys = self.burner_test(txs, addr, funded_ts)
        if not buys: return
        b = self.record(addr, kol); b['fresh_buyer'] = True
        b['parent'] = b['parent'] or trail[-1]['from']
        b['funding_trail'] += [s for s in trail if s not in b['funding_trail']]
        seen = b.setdefault('pump_buys_after_funding', [])
        for m, _, s in buys:
            if len(seen) < 10 and m not in [x['mint'] for x in seen]: seen.append({'mint': m, 'sol': round(s, 3)})

    # Module 2 (log) ────────────────
    async def module2_log(self, kol):
        c = self.cfg; txs = await self.kol_history(kol)
        unknown = []
        for t in txs:
            for to, sol in sol_out(t, kol):
                if not (c['M2_MIN_SOL'] <= sol <= c['M2_MAX_SOL']): continue
                if to in self.cex: self.outflows[kol].append((t['timestamp'], sol, self.cex[to], to))
                elif to not in self.name_of: unknown.append((t['timestamp'], sol, to))
        for ts, sol, dep in unknown[:40]:                         # one-time deposit address that sweeps into an exchange
            for t in await self.h.history(dep, ts, ts + c['SWEEP_MINUTES'] * 60, max_pages=1):
                hit = [(to, s) for to, s in sol_out(t, dep) if to in self.cex and (t.get('timestamp') or 0) - ts <= c['SWEEP_MINUTES'] * 60]
                if hit: self.outflows[kol].append((ts, sol, self.cex[hit[0][0]] + ' (via deposit %s…)' % dep[:6], dep)); break
        self.log('  M2 %s: %d outflows to exchanges/swap services logged' % (self.name_of[kol], len(self.outflows[kol])))

    # Module 3 ────────────────
    async def kol_targets(self, kol):
        """The KOL's most recent coins with the time of their first buy (stands in for the tweet)."""
        first = {}
        for t in sorted(await self.kol_history(kol), key=lambda x: x.get('timestamp') or 0):
            for m in tokens_in(t, kol): first.setdefault(m, t.get('timestamp'))
        return [(m, first[m], kol) for m in sorted(first, key=lambda m: -first[m])[:self.cfg['AUTO_COINS_PER_KOL']]]

    async def first_buyers(self, mint, before_ts):
        sigs = await self.h.oldest_sigs(mint, self.cfg['MINT_SIG_PAGES'])
        if sigs is None: return None
        sigs = [s for s in sigs if (s.get('blockTime') or 0) <= before_ts][:200]
        buyers, seen = [], set()
        for t in sorted(await self.h.parse([s['signature'] for s in sigs]), key=lambda x: x.get('timestamp') or 0):
            fp = t.get('feePayer'); amt = tokens_in(t, fp).get(mint, 0) if fp else 0
            if amt and fp not in seen:
                seen.add(fp); buyers.append((fp, t.get('timestamp'), amt, t.get('signature')))
            if len(buyers) >= self.cfg['FIRST_BUYERS']: break
        return buyers

    async def module3(self, mint, ref_ts, kol, source):
        c = self.cfg
        buyers = await self.first_buyers(mint, ref_ts)
        if buyers is None: self.log('  M3 %s… too busy to reach its first trade, skipped' % mint[:6]); return
        lo, hi = c['SUPPLY'] * c['MIN_SUPPLY_PCT'] / 100, c['SUPPLY'] * c['MAX_SUPPLY_PCT'] / 100
        keep = [b for b in buyers if b[0] != kol and b[0] not in self.name_of and lo <= b[2] <= hi and ref_ts - b[1] >= c['MIN_LEAD_MINUTES'] * 60]
        self.log('  M3 %s… (%s, %s): %d first buyers, %d took 0.5-3%% at least %d min early' % (mint[:6], self.name_of[kol], source, len(buyers), len(keep), c['MIN_LEAD_MINUTES']))
        for w, ts, amt, sig in keep:
            self.early[w].add(kol)
            snipe = {'mint': mint, 'buy_ts': ts, 'minutes_before': round((ref_ts - ts) / 60, 1), 'supply_pct': round(amt / c['SUPPLY'] * 100, 2),
                     'reference': source, 'sig': sig}
            trail = await self._link(w, kol)
            b = self.burners.get(w) if w in self.burners and self.burners[w]['kol_address'] == kol else None
            if trail or b:
                b = b or self.record(w, kol)
                b['funding_trail'] += [s for s in trail if s not in b['funding_trail']]
            else:
                b = self.record(w, kol); b['unlinked'] = True
            if snipe['mint'] not in [s['mint'] for s in b['pre_tweet_tokens_sniped']]: b['pre_tweet_tokens_sniped'].append(snipe)

    async def _link(self, w, kol):
        """Cross-reference an early buyer with modules 1 and 2. Returns the funding trail ([] if none)."""
        if w in self.hops[kol]: return [{'module': 1, 'note': 'received SOL from the KOL within 2 hops (module 1)'}]
        txs = await self.fresh(w)
        if txs is None: return []                                  # not fresh: a busy trader, not a burner
        funder, sol, ts = first_funding(txs, w, self.cfg['MIN_BUY_SOL'])
        if not funder: return []
        rec = self.burners.get(w)
        if rec is None or rec['kol_address'] == kol:
            r = self.record(w, kol); r['parent'] = funder
        if funder == kol or funder in self.hops[kol]:
            return [{'module': 1, 'hop': 1 if funder == kol else 2, 'from': funder, 'to': w, 'sol': round(sol, 3), 'ts': ts}]
        if await self.exchange_like(funder):
            self.burners[w]['parent_is_exchange'] = True
            for o_ts, o_sol, via, to in self.outflows[kol]:
                if amount_time_match(o_ts, o_sol, ts, sol, self.cfg):
                    return [{'module': 2, 'kol_sent': round(o_sol, 3), 'kol_sent_ts': o_ts, 'via': via, 'exchange_out': funder,
                             'burner_got': round(sol, 3), 'burner_got_ts': ts, 'minutes_after': round((ts - o_ts) / 60, 1),
                             'fee_pct': round((1 - sol / o_sol) * 100, 2)}]
            return []
        f2 = await self.fresh(funder)                              # two hops: funder's own funder
        if f2 is not None:
            p, s2, t2 = first_funding(f2, funder, self.cfg['MIN_BUY_SOL'])
            if p == kol: return [{'module': 1, 'hop': 2, 'from': kol, 'to': funder, 'sol': round(s2, 3), 'ts': t2},
                                 {'module': 1, 'hop': 2, 'from': funder, 'to': w, 'sol': round(sol, 3), 'ts': ts}]
        return []

    async def run(self, tokens):
        # The budget running out ends a part, never the scan: what was found until then is kept.
        cap = self.cfg['MAX_ENHANCED']; self.h.enhanced_limit = int(cap * self.cfg['FUNDING_SHARE'])
        for kol, name in self.name_of.items():
            self.log('%s (%s…)' % (name, kol[:6]))
            try: await self.module1(kol); await self.module2_log(kol)
            except Budget as e: self.partial = True; self.log('stopped early: %s' % e); break
        self.h.enhanced_limit = cap
        targets = [(m, ts, k, 'tweet') for m, ts, k in tokens]
        if not tokens:
            per = []
            for kol in self.name_of:
                try: per.append([(m, ts, k, "KOL's own first buy") for m, ts, k in await self.kol_targets(kol)])
                except Budget as e: self.partial = True; self.log('stopped early: %s' % e); break
            targets = [x[i] for i in range(self.cfg['AUTO_COINS_PER_KOL']) for x in per if i < len(x)]   # one coin of each KOL in turn
        for mint, ref_ts, kol, source in targets:
            try: await self.module3(mint, ref_ts, kol, source)
            except Budget as e: self.partial = True; self.log('stopped early: %s' % e); break
        return self.finish()

    def finish(self):
        c = self.cfg
        out = {}
        for a, b in self.burners.items():
            snipers = len(self.early.get(a, ())) >= c['SNIPER_KOLS']
            if not b['funding_trail'] and (snipers or len(b['pre_tweet_tokens_sniped']) < 2): continue   # one early buy alone is noise
            if snipers and not b['funding_trail']: continue
            out[a] = b
        ids = clusters(out, c)
        sizes = Counter(ids.values())
        res = []
        for a, b in out.items():
            b['linked_cluster_id'] = ids[a]; b['shared_cluster'] = sizes[ids[a]] > 1
            b['confidence_score'] = confidence(b)
            res.append({k: b.get(k) for k in ('burner_address', 'suspected_kol_owner', 'linked_cluster_id', 'confidence_score',
                                               'funding_trail', 'pre_tweet_tokens_sniped')} |
                       {'kol_address': b['kol_address'], 'parent_funder': b.get('parent'),
                        'pump_buys_after_funding': b.get('pump_buys_after_funding', []),
                        'solscan': 'https://solscan.io/account/' + a})
        order = {'CRITICAL': 0, 'HIGH': 1, 'MEDIUM': 2}
        res.sort(key=lambda r: (order[r['confidence_score']], r['suspected_kol_owner'], r['linked_cluster_id']))
        return res

def watchlist(burners):
    n, out = Counter(), []
    for b in burners:
        k = re.sub(r'[^A-Za-z0-9_]', '', b['suspected_kol_owner']) or 'KOL'
        n[k] += 1
        out.append({'address': b['burner_address'], 'name': '%s_Burner_%d' % (k, n[k]), 'emoji': '🕵️'})
    return out

def summary_md(burners, kols, calls):
    md = ['# 🕵️ Burner tracer', '', 'KOLs: ' + ', '.join(kols) + ' · Helius calls: %s' % dict(calls), '']
    if not burners: return '\n'.join(md + ['No burners found that pass the rules.'])
    md += ['| Confidence | KOL | Wallet | Cluster | Coins bought early | How it links |', '|---|---|---|---|---|---|']
    for b in burners:
        how = '; '.join('M%d hop %s %s SOL' % (s['module'], s.get('hop', ''), s.get('sol', '')) if s.get('module') == 1 and 'sol' in s
                        else s.get('note') or ('M2 %s → %s SOL after %s min' % (s.get('via'), s.get('burner_got'), s.get('minutes_after')))
                        for s in b['funding_trail']) or 'early buys only (no funding link)'
        md.append('| %s | %s | [%s…%s](%s) | %s | %d | %s |' % (b['confidence_score'], b['suspected_kol_owner'], b['burner_address'][:4],
                  b['burner_address'][-4:], b['solscan'], b['linked_cluster_id'], len(b['pre_tweet_tokens_sniped']), how))
    return '\n'.join(md)

# ───────────────────────────── main ─────────────────────────────
def build_kols(args, cfg, stdin_text=None):
    added = {}
    for v in args.kol or []: added.update({k: a for k, a in parse_kols(v).items() if a not in added.values()})
    if args.kols_file:
        with open(args.kols_file, encoding='utf-8') as f: added.update({k: a for k, a in parse_kols(f.read()).items() if a not in added.values()})
    if stdin_text: added.update({k: a for k, a in parse_kols(stdin_text).items() if a not in added.values()})
    env = os.environ.get('BURNER_KOLS', '')
    if env: added.update({k: a for k, a in parse_kols(env).items() if a not in added.values()})
    kols = {} if args.only else dict(cfg['KOL_WALLETS'])
    for name, addr in added.items():
        if addr in kols.values(): continue
        while name in kols: name += '_'
        kols[name] = addr
    return kols

async def amain(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--kol', action='append', help='"Name ADDRESS" (repeat, or put several lines in one value)')
    ap.add_argument('--kols-file', help='text file, one KOL per line (any line holding an address)')
    ap.add_argument('--paste', action='store_true', help='read KOL lines from stdin')
    ap.add_argument('--only', action='store_true', help="use only the KOLs given here, not CONFIG's list")
    ap.add_argument('--token', action='append', help='CA:UNIX_TS:KOL, a coin the KOL tweeted and when (repeatable)')
    ap.add_argument('--days', type=float, help='lookback in days (default %d)' % CONFIG['LOOKBACK_DAYS'])
    ap.add_argument('--out', default='.', help='folder for the two JSON files')
    args = ap.parse_args(argv)
    load_env()
    key = os.environ.get('HELIUS_API_KEY', '').strip()
    if not key: raise SystemExit('HELIUS_API_KEY is missing: put it in .env (see README) or the environment.')
    cfg = dict(CONFIG)
    days = args.days or float(os.environ.get('BURNER_DAYS', '') or 0)
    if days: cfg['LOOKBACK_DAYS'] = days
    if os.environ.get('BURNER_MAX_ENHANCED', '').isdigit(): cfg['MAX_ENHANCED'] = int(os.environ['BURNER_MAX_ENHANCED'])
    stdin_text = sys.stdin.read() if args.paste else None
    kols = build_kols(args, cfg, stdin_text)
    if not kols: raise SystemExit('No KOL wallets to scan.')
    tokens = parse_tokens((args.token or []) + os.environ.get('BURNER_TOKENS', '').split(), kols)
    print('Scanning %d KOLs over %g days: %s' % (len(kols), cfg['LOOKBACK_DAYS'], ', '.join(kols)), flush=True)
    import aiohttp
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45), headers={'User-Agent': 'burner-tracer/1'}) as s:
        h = Helius(key, cfg, s)
        tr = Tracer(h, kols, cfg, log=lambda *a: print(*a, flush=True))
        burners = await tr.run(tokens)
    os.makedirs(args.out, exist_ok=True)
    meta = {'generated_at': int(time.time()), 'lookback_days': cfg['LOOKBACK_DAYS'], 'kols': kols, 'helius_calls': dict(h.calls), 'partial': tr.partial,
            'note': 'Research only. A match is evidence, not proof: check each wallet on Solscan.'}
    with open(os.path.join(args.out, 'discovered_burners.json'), 'w', encoding='utf-8') as f: json.dump({**meta, 'burners': burners}, f, indent=2, ensure_ascii=False)
    with open(os.path.join(args.out, 'watchlist_import.json'), 'w', encoding='utf-8') as f: json.dump(watchlist(burners), f, indent=2, ensure_ascii=False)
    md = summary_md(burners, kols, h.calls)
    with open(os.path.join(args.out, 'burners.md'), 'w', encoding='utf-8') as f: f.write(md + '\n')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f: f.write(md + '\n')
    print(md)
    print('BURNERS_JSON ' + json.dumps({'found': len(burners), 'by_confidence': dict(Counter(b['confidence_score'] for b in burners)), 'calls': dict(h.calls)}))
    return burners

if __name__ == '__main__': asyncio.run(amain())
