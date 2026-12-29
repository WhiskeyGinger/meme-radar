import asyncio, json, os, tempfile, unittest
from collections import Counter
import burner_tracer as B

K = 'KoL1111111111111111111111111111111111111111'      # KOL
H1 = 'Hop1111111111111111111111111111111111111111'      # fresh wallet the KOL funds directly
H2 = 'Hop2222222222222222222222222222222222222222'      # funded by H1
BX = 'BurnX11111111111111111111111111111111111111'      # funded by an exchange right after the KOL sent SOL there
BY = 'BurnY11111111111111111111111111111111111111'      # same exchange, wrong amount: no match
SN = 'Snip111111111111111111111111111111111111111'      # busy sniper (not fresh)
CEX = B.CONFIG['CEX_AND_SWAP_WALLETS']['Binance 2']
M1 = 'Coin111111111111111111111111111111111111pump'
M2 = 'Coin222222222222222222222222222222222222pump'
T0 = 1_800_000_000
SOL = 1_000_000_000

def tx(sig, ts, fee_payer=None, native=(), tokens=(), typ='TRANSFER', source='SYSTEM_PROGRAM', changes=()):
    return {'signature': sig, 'timestamp': ts, 'feePayer': fee_payer, 'type': typ, 'source': source,
            'nativeTransfers': [{'fromUserAccount': a, 'toUserAccount': b, 'amount': int(s * SOL)} for a, b, s in native],
            'tokenTransfers': [{'fromUserAccount': a, 'toUserAccount': b, 'mint': m, 'tokenAmount': amt} for a, b, m, amt in tokens],
            'accountData': [{'account': a, 'nativeBalanceChange': int(c * SOL)} for a, c in changes]}

def buy(sig, ts, who, mint, tokens, sol):
    return tx(sig, ts, who, native=[(who, 'curve', sol)], tokens=[('curve', who, mint, tokens)], typ='SWAP', source='PUMP_FUN', changes=[(who, -sol)])

KOL_TXS = [
    tx('k1', T0, K, native=[(K, H1, 5.0)]),                                   # quiet outflow → H1
    tx('k2', T0 + 600, K, native=[(K, CEX, 10.0)]),                           # to the exchange
    buy('k3', T0 + 3 * 3600, K, M1, 2e6, 3.0),                                 # KOL's own buy of M1 (the "call")
    buy('k4', T0 + 5 * 3600, K, M2, 2e6, 3.0),
]
FRESH = {
    H1: [tx('h1a', T0, K, native=[(K, H1, 5.0)]), buy('h1b', T0 + 1800, H1, M2, 8e6, 1.0),
         tx('h1c', T0 + 3600, H1, native=[(H1, H2, 2.0)])],
    H2: [tx('h2a', T0 + 3600, H1, native=[(H1, H2, 2.0)]), buy('h2b', T0 + 7000, H2, 'Other1111111111111111111111111111111111pump', 1e6, 0.2)],
    BX: [tx('bxa', T0 + 600 + 8 * 60, CEX, native=[(CEX, BX, 9.9)]), buy('bxb', T0 + 3 * 3600 - 600, BX, M1, 1.2e7, 1.5)],
    BY: [tx('bya', T0 + 600 + 8 * 60, CEX, native=[(CEX, BY, 7.0)]), buy('byb', T0 + 3 * 3600 - 500, BY, M1, 1.0e7, 1.2)],
}
MINT_TXS = {
    M1: [buy('m1a', T0 + 3 * 3600 - 600, BX, M1, 1.2e7, 1.5), buy('m1b', T0 + 3 * 3600 - 500, BY, M1, 1.0e7, 1.2),
         buy('m1c', T0 + 3 * 3600 - 400, SN, M1, 2e7, 2.0), buy('m1d', T0 + 3 * 3600 - 30, 'Late111111111111111111111111111111111111111', M1, 2e7, 2.0)],
    M2: [buy('m2a', T0 + 1800, H1, M2, 8e6, 1.0)],
}

class FakeHelius:
    def __init__(self): self.calls = Counter()
    async def history(self, addr, since=0, until=None, max_pages=10):
        self.calls['enhanced'] += 1
        src = KOL_TXS if addr == K else FRESH.get(addr, [])
        return sorted([t for t in src if (t['timestamp'] >= since) and (until is None or t['timestamp'] <= until)], key=lambda t: -t['timestamp'])
    async def sigs(self, addr, limit=1000, before=None):
        self.calls['rpc'] += 1
        if addr in FRESH: return [{'signature': t['signature'], 'blockTime': t['timestamp']} for t in FRESH[addr]]
        if addr == CEX or addr == SN: return [{'signature': 's%d' % i, 'blockTime': T0 - i} for i in range(limit)]
        return []
    async def parse(self, sigs):
        self.calls['enhanced'] += 1
        every = {t['signature']: t for src in list(FRESH.values()) + list(MINT_TXS.values()) + [KOL_TXS] for t in src}
        return [every[s] for s in sigs if s in every]
    async def oldest_sigs(self, mint, pages):
        return [{'signature': t['signature'], 'blockTime': t['timestamp']} for t in sorted(MINT_TXS.get(mint, []), key=lambda t: t['timestamp'])]

def run_fake(tokens=()):
    tr = B.Tracer(FakeHelius(), {'Kol': K}, dict(B.CONFIG, LOOKBACK_DAYS=10_000), log=lambda *a: None)
    tr.since = 0
    return tr, asyncio.run(tr.run(list(tokens)))

class Parsing(unittest.TestCase):
    def test_pasted_table_lines(self):
        text = ('slingoor\t@slingoorio\t5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij\n'
                'West\tNone verified\tJDd3hy3gQn2V982mi1zqhNqUw1GfV2UL6g76STojCJPN\n'
                '@OnlyHandle 6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2\n'
                'D2wBctC1K2mEtA17i8ZfdEubkiksiAH2j8F7ri3ec71V\n'
                'no address on this line\n'
                'slingoor 5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij\n'
                'West CyaE1VxvBrahnPWkqm5VsdCvyS2QmNht2UFrKJHga54o')
        k = B.parse_kols(text)
        self.assertEqual(k['slingoor'], '5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij')
        self.assertEqual(k['West'], 'JDd3hy3gQn2V982mi1zqhNqUw1GfV2UL6g76STojCJPN')
        self.assertEqual(k['OnlyHandle'], '6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2')
        self.assertEqual(k['D2wBct…'], 'D2wBctC1K2mEtA17i8ZfdEubkiksiAH2j8F7ri3ec71V')
        self.assertEqual(k['West_2'], 'CyaE1VxvBrahnPWkqm5VsdCvyS2QmNht2UFrKJHga54o')
        self.assertEqual(len(k), 5)                                   # duplicate address kept once

    def test_added_kols_join_config_without_duplicates(self):
        class A: kol = ['LJC 6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2\nCupsey2 suqh5sHtr8HyJ7q8scBimULPkPpA557prMG47xCHQfK']; kols_file = None; only = False
        k = B.build_kols(A, B.CONFIG)
        self.assertEqual(k['LJC'], '6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2')
        self.assertNotIn('Cupsey2', k)                               # already in CONFIG as Cupsey
        self.assertEqual(len(k), len(B.CONFIG['KOL_WALLETS']) + 1)
        A.only = True
        self.assertEqual(set(B.build_kols(A, B.CONFIG)), {'LJC', 'Cupsey2'})

    def test_many_on_one_line(self):
        k = B.parse_kols('Cooker @CookerFlips 8deJ9xeUvXSJwicYptA9mHsU2rN2pDx37KWzkDkEXhU6 Dior @Dior100x D2wBctC1K2mEtA17i8ZfdEubkiksiAH2j8F7ri3ec71V '
                         'Pain None verified J6TDXvarvpBdPXTaTU8eJbtso1PUCYKGkVtMKUUY8iEa')
        self.assertEqual(list(k), ['Cooker', 'Dior', 'Pain'])

    def test_token_argument(self):
        self.assertEqual(B.parse_tokens(['%s:%d:Kol' % (M1, T0)], {'Kol': K}), [(M1, T0, K)])
        with self.assertRaises(SystemExit): B.parse_tokens(['%s:%d:Nobody' % (M1, T0)], {'Kol': K})

    def test_env_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, '.env'); 
            with open(p, 'w') as f: f.write('# c\nBURNER_TEST_KEY="abc"\n')
            os.environ.pop('BURNER_TEST_KEY', None); B.load_env(p)
            self.assertEqual(os.environ.pop('BURNER_TEST_KEY'), 'abc')

class Rules(unittest.TestCase):
    def test_fee_adjusted_match_window(self):
        c = B.CONFIG
        self.assertTrue(B.amount_time_match(0, 10, 8 * 60, 9.9, c))
        self.assertFalse(B.amount_time_match(0, 10, 2 * 60, 9.9, c))      # too soon
        self.assertFalse(B.amount_time_match(0, 10, 21 * 60, 9.9, c))     # too late
        self.assertFalse(B.amount_time_match(0, 10, 8 * 60, 9.99, c))     # 99.9%: no fee, not a withdrawal of that deposit
        self.assertFalse(B.amount_time_match(0, 10, 8 * 60, 9.7, c))      # 97%: fee too big

    def test_clusters_by_parent_and_timing(self):
        snip = lambda *pairs: [{'mint': m, 'buy_ts': t} for m, t in pairs]
        b = {'a': {'suspected_kol_owner': 'K', 'parent': 'P', 'pre_tweet_tokens_sniped': []},
             'b': {'suspected_kol_owner': 'K', 'parent': 'P', 'pre_tweet_tokens_sniped': []},
             'c': {'suspected_kol_owner': 'K', 'parent': CEX, 'parent_is_exchange': True, 'pre_tweet_tokens_sniped': snip(('m1', 100), ('m2', 500))},
             'd': {'suspected_kol_owner': 'K', 'parent': CEX, 'parent_is_exchange': True, 'pre_tweet_tokens_sniped': snip(('m1', 130), ('m2', 540))},
             'e': {'suspected_kol_owner': 'K', 'parent': CEX, 'parent_is_exchange': True, 'pre_tweet_tokens_sniped': snip(('m1', 100))}}
        ids = B.clusters(b, B.CONFIG)
        self.assertEqual(ids['a'], ids['b']); self.assertEqual(ids['c'], ids['d'])
        self.assertNotEqual(ids['a'], ids['c']); self.assertNotIn(ids['e'], (ids['a'], ids['c']))   # same exchange alone never links

    def test_watchlist_names(self):
        w = B.watchlist([{'burner_address': 'x', 'suspected_kol_owner': 'Cupsey (trading)'}, {'burner_address': 'y', 'suspected_kol_owner': 'Cupsey (trading)'}])
        self.assertEqual(w, [{'address': 'x', 'name': 'Cupseytrading_Burner_1', 'emoji': '🕵️'}, {'address': 'y', 'name': 'Cupseytrading_Burner_2', 'emoji': '🕵️'}])

class EndToEnd(unittest.TestCase):
    def test_all_three_modules_on_fake_chain(self):
        tr, res = run_fake()
        by = {r['burner_address']: r for r in res}
        self.assertIn(H1, by); self.assertIn(H2, by); self.assertIn(BX, by)
        self.assertNotIn(BY, by)                                     # exchange-funded but amount doesn't match, one early buy
        self.assertNotIn(SN, by)                                     # not fresh
        self.assertNotIn('Late111111111111111111111111111111111111111', by)   # under 2 minutes before the call
        self.assertEqual(by[BX]['confidence_score'], 'HIGH')        # module 2 match + one pre-call buy
        m2 = by[BX]['funding_trail'][0]
        self.assertEqual((m2['module'], m2['minutes_after'], m2['fee_pct']), (2, 8.0, 1.0))
        self.assertEqual(by[H1]['confidence_score'], 'CRITICAL')    # funded straight by the KOL and bought M2 before the KOL did
        self.assertEqual(by[H2]['funding_trail'][-1]['hop'], 2)
        self.assertEqual(by[BX]['pre_tweet_tokens_sniped'][0]['minutes_before'], 10.0)
        self.assertEqual(B.watchlist(res)[0]['emoji'], '🕵️')

    def test_explicit_tweet_time(self):
        tr, res = run_fake([(M1, T0 + 3 * 3600 + 3600, K)])          # tweeted an hour after the KOL's buy
        self.assertIn(BX, {r['burner_address'] for r in res})

    def test_summary_markdown(self):
        tr, res = run_fake()
        md = B.summary_md(res, {'Kol': K}, Counter(rpc=3))
        self.assertIn('| HIGH | Kol |', md); self.assertIn('M2 Binance 2', md)

if __name__ == '__main__': unittest.main()
