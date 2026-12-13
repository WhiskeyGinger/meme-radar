"""Optional private Discord research feed for Whisk3y Ultimate Meme Intelligence.

Reads already-fetched radar observations; no new market requests, orders, wallet keys,
changes to public posts, or historical replay. One message per exact token mint.
"""
import datetime as dt
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
MAX_DAILY = 240
COOLDOWN = 600
MIN_SEND_INTERVAL = 60
MAX_AGE = 180
MAX_SAMPLES = 1000
MAX_PENDING = 40


def address(s):
    if not isinstance(s, str) or not 32 <= len(s) <= 44:
        return False
    n = 0
    for c in s:
        if c not in ALPHABET:
            return False
        n = n * 58 + ALPHABET.index(c)
    return (n.bit_length() + 7) // 8 + len(s) - len(s.lstrip('1')) == 32


def number(x):
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (ValueError, TypeError, OverflowError):
        return None
    return v if math.isfinite(v) and 0 <= v <= 1e12 else None


def valid_hook(value):
    try:
        u = urllib.parse.urlsplit(value)
        return (u.scheme == 'https' and u.netloc == 'discord.com'
                and not u.query and not u.fragment
                and bool(re.fullmatch(r'/api/webhooks/\d+/[A-Za-z0-9_-]+/?', u.path)))
    except ValueError:
        return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Bridge:
    def __init__(self, hook, path=Path('.state/ultimate_bridge.json'),
                 opener=None, clock=time.time, log=print, eager=False):
        if not valid_hook(hook):
            raise ValueError('invalid bridge webhook')
        self.hook, self.path, self.clock, self.log = hook, Path(path), clock, log
        self.opener = opener or urllib.request.build_opener(NoRedirect()).open
        self.samples, self.pending = {}, {}
        self.eager = eager
        self.stats = dict(samples=0, comparisons=0, offered=0, invalid=0, stale=0, deduped=0, queued=0, expired=0, delivered=0)
        self.last_report = float("-inf")
        self.last_attempt = float('-inf')
        self.backoff = 0
        self.disabled = False
        self.sent = {}
        self.day = ''
        self.used = 0
        try:
            state = json.loads(self.path.read_text())
            self.day = str(state.get('day', ''))
            self.used = max(0, int(state.get('used', 0)))
            self.sent = {k: float(v) for k, v in state.get('sent', {}).items()
                         if address(k) and number(v) is not None}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def sample(self, p, observed):
        """Compare rolling five-minute USD volume of the same pool, 1–5 min apart."""
        mint, pool = p.get('mint'), p.get('pool')
        v = number(p.get('bridge_vol5'))
        if not address(mint) or not isinstance(pool, str) or not pool or v is None:
            return None
        self.stats["samples"] += 1
        t = observed.timestamp()
        key = (mint, pool)
        hist = [(a, b) for a, b in self.samples.get(key, [])
                if 0 <= t - a <= 300]
        comparable = [(a, b) for a, b in hist if 60 <= t - a <= 300 and b > 0]
        growth = None
        if comparable:
            a, b = max(comparable, key=lambda x: x[0])
            growth = (v / b - 1) * 100
            if not math.isfinite(growth) or not -100 <= growth <= 1e6:
                growth = None
        if not hist or t > hist[-1][0]:
            hist.append((t, v))
        self.samples[key] = hist[-30:]
        if len(self.samples) > MAX_SAMPLES:
            oldest = min(self.samples, key=lambda k: self.samples[k][-1][0])
            del self.samples[oldest]
        if growth is not None:
            self.stats["comparisons"] += 1
        return growth

    def offer(self, p, score, observed, kind, growth=None):
        """Only callers with an already checked candidate may offer a research observation."""
        self.stats['offered'] += 1
        mint = p.get('mint')
        t = observed.timestamp()
        if not address(mint) or kind not in ('radar', 'graduate'):
            self.stats['invalid'] += 1
            return
        if self.clock() - t > MAX_AGE or t > self.clock() + 60:
            self.stats['stale'] += 1
            return
        if t - self.sent.get(mint, -1e20) < COOLDOWN:
            self.stats['deduped'] += 1
            return
        cap, fdv, liq = (number(p.get(k)) for k in
                         ('bridge_cap', 'bridge_fdv', 'bridge_reserve'))
        # Incomplete observations are still useful context. Do not use recognized
        # filter labels for them: they would overwrite a complete Alpha snapshot.
        complete = ((cap is not None or fdv is not None) and liq is not None
                    and growth is not None and math.isfinite(growth)
                    and -100 <= growth <= 1e6)
        fields = [
            {'name': 'Contract address', 'value': mint},
            {'name': 'Observation type', 'value': kind + ' research candidate'},
            {'name': 'Radar score', 'value': str(score)},
            {'name': 'Observation time UTC', 'value': observed.isoformat()},
        ]
        if cap is not None:
            fields.append({'name': 'Market cap USD' if complete else 'Observed cap (context)',
                           'value': '$%.2f' % cap})
        elif fdv is not None:
            fields.append({'name': 'FDV USD' if complete else 'Observed FDV (context)',
                           'value': '$%.2f' % fdv})
        if liq is not None:
            fields.append({'name': 'Liquidity USD' if complete else 'Observed reserve (context)',
                           'value': '$%.2f' % liq})
        if growth is not None:
            fields.append({'name': 'Volume growth pct' if complete else 'Observed volume change (context)',
                           'value': '%.2f%%' % growth})
        fields.append({'name': 'Data coverage', 'value':
                       'Rolling 5m USD volume compared between readings 1–5 min apart.'
                       if complete else 'Incomplete market snapshot; context only.'})
        symbol = re.sub(r'[^A-Za-z0-9 ._-]', '', str(p.get('symbol', '')))[:32] or 'token'
        payload = {'username': 'Whisk3y · Radar Research',
                   'allowed_mentions': {'parse': []},
                   'embeds': [{'title': 'Meme Radar observation · ' + symbol,
                               'description': 'Paper-research candidate; reported checks are not a safety clearance. No trade recommendation.',
                               'url': 'https://solscan.io/token/' + mint,
                               'fields': fields, 'timestamp': observed.isoformat(),
                               'color': 0xD6A54C}]}
        # Preserve complete snapshots over incomplete ones while still pending.
        prev = self.pending.get(mint)
        if prev and prev[2] and not complete and t-prev[0] <= MAX_AGE:
            return
        self.pending[mint] = (t, payload, complete)
        self.stats["queued"] += 1
        if len(self.pending) > MAX_PENDING:
            del self.pending[min(self.pending, key=lambda m: self.pending[m][0])]
        # Production: send while the checked observation is fresh, before the
        # long-running radar tick performs further market reads and board updates.
        # flush retains all pacing, cooldown, budget and freshness safeguards.
        if self.eager:
            self.flush()

    def _save(self):
        # Private cache only. No webhook or raw wallet/Discord data persisted.
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'day': self.day, 'used': self.used, 'sent': self.sent}))
            tmp.replace(self.path)
        except OSError:
            self.log('ultimate bridge: checkpoint unavailable')

    def flush(self):
        now = self.clock()
        if now - self.last_report >= 300:
            self.last_report = now
            self.log("ultimate bridge: diagnostics " + json.dumps(dict(self.stats, pending=len(self.pending), daily_attempts=self.used, disabled=self.disabled), sort_keys=True))
        if self.disabled:
            return False
        day = dt.datetime.fromtimestamp(now, dt.timezone.utc).date().isoformat()
        self.sent = {m: t for m, t in self.sent.items() if 0 <= now-t < COOLDOWN}
        self.stats["expired"] += sum(1 for val in self.pending.values() if now-val[0] > MAX_AGE)
        self.pending = {m: val for m, val in self.pending.items()
                        if 0 <= now-val[0] <= MAX_AGE and m not in self.sent}
        if self.day != day:
            self.day, self.used = day, 0
        if (not self.pending or self.used >= MAX_DAILY or now < self.backoff
                or now-self.last_attempt < MIN_SEND_INTERVAL):
            return False
        # Prefer complete filter snapshots; oldest first within each class.
        mint = min(self.pending, key=lambda m: (not self.pending[m][2], self.pending[m][0]))
        _, payload, _ = self.pending[mint]
        url = self.hook.rstrip('/') + '?wait=true'
        req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json',
                                              'User-Agent': 'Whisk3yRadarBridge/1.0'},
                                     method='POST')
        self.last_attempt = now
        self.used += 1  # budget counts attempts, not just accepted posts
        self._save()
        try:
            with self.opener(req, timeout=5) as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError('unexpected http status')
            self.sent[mint] = now
            del self.pending[mint]
            self._save()
            self.stats['delivered'] += 1
            self.log('ultimate bridge: token observation delivered')
            return True
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    retry = float(e.headers.get('Retry-After', '60'))
                    if not math.isfinite(retry):
                        retry = 60
                except (TypeError, ValueError, AttributeError):
                    retry = 60
                self.backoff = now + max(60, retry)
            elif e.code in (400, 401, 403, 404):
                self.disabled = True
            self.log('ultimate bridge: HTTP', e.code)
        except Exception:
            self.backoff = now + 60
            self.log('ultimate bridge: delivery failed')
        return False


def from_env(log=print):
    hook = os.environ.get('DISCORD_ULTIMATE_DATA_WEBHOOK', '').strip()
    if not hook:
        return None
    if not valid_hook(hook):
        log('ultimate bridge: invalid webhook configuration')
        return None
    log('ultimate bridge: enabled (immediate paced delivery, aggregate diagnostics)')
    return Bridge(hook, log=log, eager=True)
