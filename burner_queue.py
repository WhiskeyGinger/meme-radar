"""Burner tracer queue: lets the owner add wallets on his private dashboard (Burner Tracer tab) without any GitHub key there.

The dashboard only offers the last request as JSON: {"id": 1767030000000, "kols": "Cooker 8deJ…\nDior D2wB…"}. burners.yml looks at it with
every hourly radar start. A request is scanned once, whatever happens: it is marked as taken before the scan, so an error never repeats it
and never burns credits again.

  python burner_queue.py check  <old dir>            → go=true|false in GITHUB_OUTPUT, kols.txt when true
  python burner_queue.py take   <old dir> <out dir>  → request.json: running (or: limit, when this month's share of credits is gone)
  python burner_queue.py finish <old dir> <out dir>  → request.json: done / failed, all_burners.json = every find so far, best first
<old dir> = the burners-data branch as it is now.
"""
import json, os, sys, time, urllib.request
import burner_tracer as B

URL = os.environ.get('BURNER_QUEUE_URL', 'https://whisk3y-live-feed.sphelps693.workers.dev/cc/burner-queue.json')
MAX_WALLETS = 10
MONTH_ENHANCED = 3000            # about 300,000 of the 1M free Helius credits a month; the chain checks on the same key need the rest
RANK = {'CRITICAL': 0, 'HIGH': 1, 'MEDIUM': 2}

def load(path, default):
    try:
        with open(path, encoding='utf-8') as f: v = json.load(f)
        return v if isinstance(v, type(default)) else default
    except (OSError, ValueError): return default

def save(path, v):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f: json.dump(v, f, indent=1, ensure_ascii=False)

def fetch(url=URL):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'burner-queue/1'}), timeout=20) as r:
        return json.loads(r.read(20000).decode())

def wanted(q, status):
    """(id, {name: address}) of a request that was never taken, else None. Everything in it is checked again here."""
    if not isinstance(q, dict) or not isinstance(q.get('id'), int) or isinstance(q.get('id'), bool) or q['id'] <= int(status.get('id') or 0): return None
    kols = dict(list(B.parse_kols(str(q.get('kols') or '')).items())[:MAX_WALLETS])
    return (q['id'], kols) if kols else None

def month(now): return time.strftime('%Y-%m', time.gmtime(now))

def used(status, now): return int(status.get('month_enhanced') or 0) if status.get('month') == month(now) else 0

def merge(old, new):
    """All finds so far. A wallet keeps its best confidence: the money trail does not disappear because a later scan looks at other days."""
    by = {b['burner_address']: b for b in old.get('burners', []) if isinstance(b, dict) and b.get('burner_address')}
    for b in new.get('burners', []):
        o = by.get(b['burner_address'])
        keep = o if o and RANK.get(o.get('confidence_score'), 9) < RANK.get(b['confidence_score'], 9) else b
        by[b['burner_address']] = {**keep, 'found_at': (o or {}).get('found_at') or new['generated_at'], 'seen_at': new['generated_at']}
    kols, have = {}, set()
    for n, a in list((new.get('kols') or {}).items()) + list((old.get('kols') or {}).items()):
        if a in have: continue
        have.add(a); m, i = n, 2
        while m in kols: m = '%s_%d' % (n, i); i += 1
        kols[m] = a
    burners = sorted(by.values(), key=lambda b: (RANK.get(b.get('confidence_score'), 9), -(b.get('seen_at') or 0)))
    return {**{k: new[k] for k in ('generated_at', 'lookback_days', 'note') if k in new}, 'partial': bool(new.get('partial')), 'kols': kols, 'burners': burners}

def main(argv, now=None, get=fetch):
    now = int(now or time.time()); cmd, old = argv[0], argv[1]
    status = load(os.path.join(old, 'request.json'), {})
    if cmd == 'check':
        try: w = wanted(get(), status)
        except Exception as e: print('Queue not readable now (%s), next hour again.' % type(e).__name__); w = None
        go = bool(w)
        if go:
            save('kols.json', {'id': w[0]})
            with open('kols.txt', 'w', encoding='utf-8') as f: f.write('\n'.join('%s %s' % x for x in w[1].items()) + '\n')
        print('New request: %d wallet(s)' % len(w[1]) if go else 'Nothing new to scan.')
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write('go=%s\n' % str(go).lower())
        return go
    out = argv[2]; path = os.path.join(out, 'request.json'); n = used(status, now)
    if cmd == 'take':
        if os.environ.get('HAS_KEY') == 'false':                      # not taken: scanned by itself in the hour after the key is saved
            if status.get('state') != 'no_key': save(path, {**status, 'id': status.get('id') or 0, 'state': 'no_key', 'at': now})
            print('No key: save the repo secret HELIUS_BURNER_API_KEY.')
            return False
        rid = load('kols.json', {}).get('id') or status.get('id') or 0
        ok = n < MONTH_ENHANCED
        save(path, {'id': rid, 'state': 'running' if ok else 'limit', 'at': now, 'month': month(now), 'month_enhanced': n})
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write('go=%s\nmax=%d\n' % (str(ok).lower(), max(1, min(B.CONFIG['MAX_ENHANCED'], MONTH_ENHANCED - n))))
        return ok
    if cmd == 'finish':
        new = load(os.path.join(out, 'discovered_burners.json'), {}); calls = new.get('helius_calls') or {}
        e, bad = int(calls.get('enhanced') or 0), int(calls.get('refused') or 0)
        ok = bool(new.get('generated_at')) and e > 0 and bad * 2 < e + int(calls.get('rpc') or 0)      # Helius refusing us is a failed scan, not "nothing found"
        # A crash leaves no count: book the whole allowance, so the month never goes over.
        save(path, {**status, 'state': 'done' if ok else 'failed', 'at': now, 'month': month(now), 'month_enhanced': n + (e if new else B.CONFIG['MAX_ENHANCED'])})
        if ok: save(os.path.join(out, 'all_burners.json'), merge(load(os.path.join(old, 'all_burners.json'), {}), new))
        return ok
    raise SystemExit('check, take or finish')

if __name__ == '__main__': main(sys.argv[1:])
