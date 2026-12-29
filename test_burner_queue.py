import json, os, tempfile, unittest, asyncio
import burner_queue as Q, burner_tracer as B
import test_burner_tracer as T

A, C = '8deJ9xeUvXSJwicYptA9mHsU2rN2pDx37KWzkDkEXhU6', 'D2wBctC1K2mEtA17i8ZfdEubkiksiAH2j8F7ri3ec71V'
NOW = 1_800_000_000

class Queue(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        cwd = os.getcwd(); os.chdir(self.dir.name); self.addCleanup(os.chdir, cwd)
        out = os.environ.pop('GITHUB_OUTPUT', None)
        if out is not None: self.addCleanup(os.environ.__setitem__, 'GITHUB_OUTPUT', out)

    def test_only_new_and_valid_requests(self):
        q = {'id': 5, 'kols': 'Cooker %s\nDior %s' % (A, C)}
        self.assertEqual(Q.wanted(q, {}), (5, {'Cooker': A, 'Dior': C}))
        self.assertIsNone(Q.wanted(q, {'id': 5})); self.assertIsNone(Q.wanted(q, {'id': 9}))          # taken, or an older copy
        for bad in (None, [], {}, {'id': '5', 'kols': A}, {'id': True, 'kols': A}, {'id': 6, 'kols': 'rm -rf / $(x)'}, {'id': 6}): self.assertIsNone(Q.wanted(bad, {}))

    def test_a_request_runs_once_even_when_the_scan_crashes(self):
        get = lambda: {'id': 5, 'kols': 'Cooker ' + A}
        self.assertTrue(Q.main(['check', 'pub'], NOW, get)); self.assertTrue(Q.main(['take', 'pub', 'pub'], NOW))
        self.assertEqual(Q.load('pub/request.json', {})['state'], 'running'); self.assertFalse(Q.main(['check', 'pub'], NOW, get))
        self.assertFalse(Q.main(['finish', 'pub', 'out'], NOW)); s = Q.load('out/request.json', {})
        self.assertEqual((s['id'], s['state'], s['month_enhanced']), (5, 'failed', B.CONFIG['MAX_ENHANCED'])); self.assertFalse(os.path.exists('out/all_burners.json'))

    def test_queue_down_is_no_error(self):
        def down(): raise OSError('x')
        self.assertFalse(Q.main(['check', 'pub'], NOW, down))

    def test_without_a_key_the_request_keeps_waiting(self):
        get = lambda: {'id': 5, 'kols': 'Cooker ' + A}; os.environ['HAS_KEY'] = 'false'; self.addCleanup(os.environ.pop, 'HAS_KEY', None)
        Q.main(['check', 'pub'], NOW, get); self.assertFalse(Q.main(['take', 'pub', 'pub'], NOW)); self.assertEqual(Q.load('pub/request.json', {}), {'id': 0, 'state': 'no_key', 'at': NOW})
        self.assertFalse(Q.main(['take', 'pub', 'pub'], NOW + 3600)); self.assertEqual(Q.load('pub/request.json', {})['at'], NOW)      # nothing new to save every hour
        os.environ['HAS_KEY'] = 'true'; self.assertTrue(Q.main(['check', 'pub'], NOW, get)); self.assertTrue(Q.main(['take', 'pub', 'pub'], NOW)); self.assertEqual(Q.load('pub/request.json', {})['id'], 5)

    def test_month_limit(self):
        Q.save('pub/request.json', {'id': 1, 'month': Q.month(NOW), 'month_enhanced': Q.MONTH_ENHANCED})
        Q.save('kols.json', {'id': 2}); self.assertFalse(Q.main(['take', 'pub', 'pub'], NOW)); self.assertEqual(Q.load('pub/request.json', {})['state'], 'limit')
        self.assertTrue(Q.main(['take', 'pub', 'pub'], NOW + 40 * 86400))                              # a new month starts at zero

    def test_refused_by_helius_is_failed_not_empty(self):
        Q.save('pub/request.json', {'id': 5, 'state': 'running', 'month': Q.month(NOW), 'month_enhanced': 10})
        Q.save('out/discovered_burners.json', {'generated_at': NOW, 'burners': [], 'helius_calls': {'enhanced': 4, 'rpc': 2, 'refused': 6}})
        self.assertFalse(Q.main(['finish', 'pub', 'out'], NOW)); self.assertEqual(Q.load('out/request.json', {})['month_enhanced'], 14)

    def test_finds_add_up_and_keep_their_best_confidence(self):
        b = lambda a, c: {'burner_address': a, 'confidence_score': c, 'suspected_kol_owner': 'x'}
        old = {'generated_at': 1, 'kols': {'Cooker': A}, 'burners': [{**b('w1', 'CRITICAL'), 'found_at': 1}, {**b('w2', 'MEDIUM'), 'found_at': 1}]}
        m = Q.merge(old, {'generated_at': 9, 'lookback_days': 7, 'kols': {'Cooker': C}, 'burners': [b('w1', 'MEDIUM'), b('w2', 'HIGH'), b('w3', 'HIGH')]})
        self.assertEqual([(x['burner_address'], x['confidence_score'], x['found_at']) for x in m['burners']], [('w1', 'CRITICAL', 1), ('w2', 'HIGH', 1), ('w3', 'HIGH', 9)])
        self.assertEqual(m['kols'], {'Cooker': C, 'Cooker_2': A})

class BudgetStop(unittest.TestCase):
    def test_running_out_of_budget_keeps_what_was_found(self):
        class Small(T.FakeHelius):
            async def history(self, addr, *a, **k):
                if self.calls['enhanced'] >= 6: raise B.Budget('credit budget used up')
                return await super().history(addr, *a, **k)
            async def parse(self, sigs):
                if self.calls['enhanced'] >= 6: raise B.Budget('credit budget used up')
                return await super().parse(sigs)
        tr = B.Tracer(Small(), {'Kol': T.K}, dict(B.CONFIG, LOOKBACK_DAYS=10_000), log=lambda *a: None); tr.since = 0
        res = asyncio.run(tr.run([])); self.assertTrue(tr.partial); self.assertIn(T.H1, {r['burner_address'] for r in res})

if __name__ == '__main__': unittest.main()
