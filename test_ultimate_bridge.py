import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import urllib.error

import radar
import ultimate_bridge as U

MINT='So11111111111111111111111111111111111111112'
MINT2='11111111111111111111111111111111'
HOOK='https://discord.com/api/webhooks/123456789012345678/test_only'
NOW=dt.datetime(2026,12,12,12,tzinfo=dt.timezone.utc)


class Response:
    status=200
    def __enter__(self): return self
    def __exit__(self,*args): return False


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'state.json'
        self.now=NOW.timestamp()
        self.posts=[]
        self.b=U.Bridge(HOOK,self.path,self.opener,clock=lambda:self.now,log=lambda *a:None)
        self.p={'mint':MINT,'pool':'P1','symbol':'TEST','bridge_cap':10000,
                'bridge_reserve':5000,'bridge_vol5':1000}

    def opener(self,request,timeout):
        self.posts.append(json.loads(request.data))
        self.assertEqual(timeout,5)
        self.assertEqual(request.full_url,HOOK+'?wait=true')
        return Response()

    def test_time_window_and_same_pool(self):
        self.assertIsNone(self.b.sample(self.p,NOW))
        new=dict(self.p,bridge_vol5=1500)
        self.assertIsNone(self.b.sample(new,NOW+dt.timedelta(seconds=30)))
        self.assertAlmostEqual(self.b.sample(new,NOW+dt.timedelta(seconds=61)),50)
        self.assertIsNone(self.b.sample(dict(new,pool='P2'),NOW+dt.timedelta(seconds=61)))
        self.assertIsNone(self.b.sample(new,NOW+dt.timedelta(minutes=10)))

    def test_complete_payload_and_dedup(self):
        self.b.offer(self.p,72,NOW,'radar',25.1)
        self.assertTrue(self.b.flush())
        payload=self.posts[0]
        self.assertEqual(payload['allowed_mentions'],{'parse':[]})
        fields={r['name']:r['value'] for r in payload['embeds'][0]['fields']}
        self.assertEqual(fields['Contract address'],MINT)
        self.assertEqual(fields['Market cap USD'],'$10000.00')
        self.assertEqual(fields['Liquidity USD'],'$5000.00')
        self.assertEqual(fields['Volume growth pct'],'25.10%')
        self.now+=61
        self.b.offer(self.p,72,NOW+dt.timedelta(seconds=61),'radar',30)
        self.assertFalse(self.b.flush())
        self.assertEqual(len(self.posts),1)
        self.assertNotIn(HOOK,self.path.read_text())

    def test_eager_delivery_retains_freshness_and_pacing(self):
        self.b.eager = True
        self.b.offer(self.p,72,NOW,'radar',25.1)
        self.assertEqual(len(self.posts),1)
        self.assertEqual(self.b.stats['delivered'],1)
        self.b.offer(dict(self.p,mint=MINT2),72,NOW,'radar',30)
        self.assertEqual(len(self.posts),1)
        self.now += 61
        self.assertTrue(self.b.flush())
        self.assertEqual(len(self.posts),2)
        self.now += 181
        self.b.offer(self.p,72,NOW,'radar',25.1)
        self.assertGreaterEqual(self.b.stats['stale'],1)
        self.assertEqual(len(self.posts),2)

    def test_incomplete_context_and_fdv(self):
        self.b.offer(dict(self.p,bridge_cap=None,bridge_fdv=20000),65,NOW,'graduate',None)
        self.assertTrue(self.b.flush())
        fields={r['name']:r['value'] for r in self.posts[0]['embeds'][0]['fields']}
        self.assertNotIn('FDV USD',fields)
        self.assertEqual(fields['Observed FDV (context)'],'$20000.00')
        self.assertIn('Incomplete',fields['Data coverage'])

    def test_reject_invalid_mint_or_stale(self):
        self.b.offer(dict(self.p,mint='not a mint'),70,NOW,'radar',30)
        self.b.offer(self.p,70,NOW-dt.timedelta(minutes=5),'radar',30)
        self.assertFalse(self.b.flush())

    def test_daily_attempt_budget_and_pacing(self):
        self.b.used=U.MAX_DAILY
        self.b.day=NOW.date().isoformat()
        self.b.offer(self.p,70,NOW,'radar',30)
        self.assertFalse(self.b.flush())
        self.b.used=0
        self.assertTrue(self.b.flush())
        self.b.offer(dict(self.p,mint=MINT2),70,NOW,'radar',30)
        self.assertFalse(self.b.flush())
        self.now+=61
        self.assertTrue(self.b.flush())

    def test_429_backoff(self):
        def throttled(*a,**kw):
            raise urllib.error.HTTPError(HOOK,429,'throttle',{'Retry-After':'90'},None)
        self.b.opener=throttled
        self.b.offer(self.p,70,NOW,'radar',30)
        self.assertFalse(self.b.flush())
        self.assertEqual(self.b.backoff,self.now+90)
        self.b.opener=self.opener
        self.now+=61
        self.assertFalse(self.b.flush())
        self.now+=30
        self.assertTrue(self.b.flush())

    def test_disabled_no_secret_and_bad_hook(self):
        self.assertFalse(U.valid_hook('https://discord.com.evil.example/api/webhooks/1/token'))
        self.assertFalse(U.valid_hook('https://discord.com/api/webhooks/1/token?x=2'))
        with patch.dict(os.environ,{'DISCORD_ULTIMATE_DATA_WEBHOOK':''}):
            self.assertIsNone(U.from_env())

    def test_pool_values_keep_missing_distinct_from_zero(self):
        p={'attributes':{'address':'P1','volume_usd':{'m5':'1000'},
                         'fdv_usd':'1234','reserve_in_usd':'0'},
           'relationships':{'base_token':{'data':{'id':'solana_'+MINT2}}}}
        r=radar.pools({'data':[p]})[0]
        self.assertIsNone(r['bridge_cap'])
        self.assertEqual(r['bridge_fdv'],1234)
        self.assertEqual(r['bridge_reserve'],0)
        self.assertEqual(r['bridge_vol5'],1000)
