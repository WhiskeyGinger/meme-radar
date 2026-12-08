"""🥃 Grads + Shoen: the 🎓 Graduates strategy combined with Shoen's "avoid the vamps" rules (added 2026-12-08, practice only).

Shoen (pinned trader, smart_feed.PINNED; YouTube "How I Find Which Memecoins To Buy") says to skip copycat coins: when a coin
pumps, others launch with the same name or ticker to catch confused buyers ("vamps"), and coins fighting over one name ("PvPs")
split the money. So every 🎓 Graduates paper trade (posted and overnight) is checked the moment it opens:

1. Copycat check: DexScreener's free search for Solana coins with the same ticker or name (another mint).
   - copycat: an OLDER coin with the same name has at least our market cap (and at least MIN_TWIN): we're likely the vamp.
   - crowded: 2+ other coins with the same name are at least a quarter of our size: a PvP, nobody has clearly won.
   - original: neither. unknown: the search failed (no data, no buy: Shoen checks before he buys).
2. Pinned-trader signal: a 📌 hand-picked wallet (Shoen, Trey, Cupsey…) is among the top holders, or the 🧠 smart trades feed saw
   one buy it. Recorded as a label, not a rule (too few trades to know yet).

Grads + Shoen "buys" only originals. Its trade IS the Graduates trade (same fill, same sell, same fees), so the two records
compare like for like: the only difference is which coins each one takes. Posts go only to the private 🧪 test-lab channel
(DISCORD_SHOEN_WEBHOOK); without it the labels are still saved and scored. Nothing here changes a Graduates trade or alert.
Research only, not advice.
"""
import datetime as dt, re, urllib.parse

FROM = '2026-12-08T20:00:00+00:00'           # graduate trades opened from here on are checked
SEARCH = 'https://api.dexscreener.com/latest/dex/search?q=%s'
MIN_TWIN = 20_000                            # twins smaller than this (dead or dust coins) don't count
CROWD_SHARE = 0.25                           # a rival at least this share of our market cap counts toward "crowded"
CROWD_MIN = 2
NAME = '🥃 Grads + Shoen'
TAG = 'GRADS + SHOEN'
LABELS = {'original': '✅ Original', 'copycat': '🧛 Copycat', 'crowded': '⚔️ Crowded (PvP)', 'unknown': '❔ Not checked'}


def norm(x):
    return re.sub(r'[^a-z0-9]', '', str(x or '').lower())


def num(x):
    try: return float(x or 0)
    except (TypeError, ValueError): return 0.0


def search_url(symbol):
    return SEARCH % urllib.parse.quote(str(symbol or '').lstrip('$')[:30])


def twins(payload, mint, symbol, name):
    """Other Solana coins with our ticker or name: [{'mint','symbol','mcap','born' (ms)}], one per coin (its biggest pool)."""
    sy, nm = norm(symbol), norm(name)
    out = {}
    for pr in (payload or {}).get('pairs') or []:
        if pr.get('chainId') != 'solana': continue
        b = pr.get('baseToken') or {}
        m = b.get('address')
        if not m or m == mint: continue
        if not ((sy and norm(b.get('symbol')) == sy) or (nm and len(nm) >= 3 and norm(b.get('name')) == nm)): continue
        g = out.setdefault(m, {'mint': m, 'symbol': b.get('symbol'), 'mcap': 0.0, 'born': None})
        g['mcap'] = max(g['mcap'], num(pr.get('marketCap')) or num(pr.get('fdv')))
        born = pr.get('pairCreatedAt')
        if born and (g['born'] is None or born < g['born']): g['born'] = int(born)
    return sorted(out.values(), key=lambda g: -g['mcap'])


def label(tw, mcap, born_ms):
    """original / copycat / crowded for our coin (market cap mcap, launched at born_ms) given its twins."""
    floor = max(num(mcap), MIN_TWIN)
    if any(t['born'] and born_ms and t['born'] < born_ms and t['mcap'] >= floor for t in tw): return 'copycat'
    if sum(1 for t in tw if t['mcap'] >= max(num(mcap) * CROWD_SHARE, MIN_TWIN)) >= CROWD_MIN: return 'crowded'
    return 'original'


def pinned_holders(mint, wallets, pinned, positions):
    """Names of 📌 pinned wallets holding the coin (top holders) or seen buying it (call-check positions)."""
    held = {w[0] for w in wallets or [] if w}
    out = []
    for w, n in pinned.items():
        p = ((positions or {}).get(w) or {}).get(mint) or {}
        if w in held or p.get('in'): out.append(n)
    return sorted(set(out))


def check(t, p, wallets, born, fetch, pinned, positions, log=print):
    """Label one graduate trade (t['shoen']) and return the record. born = the coin's launch time (datetime). Never raises."""
    rec = {'at': t.get('opened'), 'vamp': 'unknown', 'twins': [], 'pinned': [], 'take': False}
    try: rec['pinned'] = pinned_holders(p['mint'], wallets, pinned, positions)
    except Exception: pass
    try:
        tw = twins(fetch(search_url(p.get('symbol'))), p['mint'], p.get('symbol'), p.get('name'))
        rec['twins'] = [{k: g[k] for k in ('mint', 'symbol', 'mcap', 'born')} for g in tw[:5]]
        rec['vamp'] = label(tw, p.get('mcap'), int(born.timestamp() * 1000) if born else None)
    except Exception as e:
        log('shoen copycat check failed', p.get('symbol'), type(e).__name__)
    rec['take'] = rec['vamp'] == 'original'
    t['shoen'] = rec
    return rec


def eligible(t):
    return (t.get('strategy') == 'graduate' and (t.get('opened') or '') >= FROM) and isinstance(t.get('shoen'), dict)


def stats(ts, stake=10.0):
    closed = [t for t in ts if t.get('status') == 'closed']
    rets = [t['pnl'] / stake for t in closed]
    wins = sum(1 for t in closed if t['pnl'] > 0)
    return {'trades': len(ts), 'closed': len(closed), 'open': len(ts) - len(closed), 'wins': wins,
            'win_rate': wins / len(closed) if closed else None, 'avg_return': sum(rets) / len(rets) if rets else None,
            'pnl': round(sum(t['pnl'] for t in closed), 2)}


def _pct(x): return '—' if x is None else '%+.1f%%' % (x * 100)
def _money(x): return ('+' if x >= 0 else '−') + '$%.2f' % abs(x)
def _usd(x):
    x = num(x)
    return '$%.1fM' % (x / 1e6) if x >= 1e6 else '$%.0fK' % (x / 1e3) if x >= 1e3 else '$%.0f' % x


def _row(b):
    if not b['trades']: return '_No trades yet._'
    return ('**%d** trades · %d finished (%d wins)\nWin rate **%s** · average **%s** per trade · P&L **%s**'
            % (b['trades'], b['closed'], b['wins'], '—' if b['win_rate'] is None else '%.0f%%' % (100 * b['win_rate']),
               _pct(b['avg_return']), _money(b['pnl'])) + ('\n%d still open' % b['open'] if b['open'] else ''))


def board(trades, now):
    """The scoreboard embed for the channel: Grads + Shoen vs all Graduates on the same coins and dates, plus each label."""
    ts = [t for t in trades if eligible(t)]
    taken = [t for t in ts if t['shoen'].get('take')]
    fields = [{'name': '%s (originals only)' % NAME, 'value': _row(stats(taken)), 'inline': False},
              {'name': '🎓 All Graduates, same dates', 'value': _row(stats(ts)), 'inline': False}]
    rows = []
    for k in ('copycat', 'crowded', 'unknown'):
        g = [t for t in ts if t['shoen'].get('vamp') == k]
        if g:
            b = stats(g)
            rows.append('%s: %d skipped · average %s' % (LABELS[k], len(g), _pct(b['avg_return'])))
    if rows: fields.append({'name': 'What Shoen\'s rules skipped', 'value': '\n'.join(rows), 'inline': False})
    pn = [t for t in ts if t['shoen'].get('pinned')]
    if pn:
        b = stats(pn)
        fields.append({'name': '📌 A pinned trader was in it', 'value': '%d trades · average %s per trade (label only, not a rule yet)'
                       % (len(pn), _pct(b['avg_return'])), 'inline': False})
    if sum(1 for t in taken if t.get('status') == 'closed') < 30:
        fields.append({'name': 'Notes', 'value': '_Small sample: give it a few weeks. Same fills and sells as Graduates, so the only '
                       'difference is which coins it takes._', 'inline': False})
    return {'title': '📊 %s · practice scoreboard' % NAME, 'color': 0xE0962B, 'fields': fields,
            'footer': {'text': 'Paper only · practice test · not advice'}, 'timestamp': now.isoformat()}


def buy_embed(t, p, price_text, rules_text):
    sh = t['shoen']
    tw = sh.get('twins') or []
    lines = ['Graduate that passed the 🎓 rules **and** Shoen\'s copycat check: %s.' % (
                 'no other coin uses this name' if not tw else '%d other coin%s use%s this name, all younger or smaller'
                 % (len(tw), '' if len(tw) == 1 else 's', 's' if len(tw) == 1 else '')),
             'Simulated **$10** buy, same fill as the 🎓 Graduates trade (%s). %s' % (price_text, rules_text)]
    if sh.get('pinned'): lines.append('📌 Pinned trader in it: **%s**' % ', '.join(sh['pinned']))
    lines.append('[DexScreener](https://dexscreener.com/solana/%s) · `%s`' % (p.get('pool') or p['mint'], p['mint']))
    lines.append('_Practice test only: paper trade, nothing bought._')
    return {'title': '🟢 BUY · $%s · %s' % (str(p.get('symbol'))[:20], NAME), 'color': 0x3DDC84, 'description': '\n'.join(lines),
            'timestamp': t.get('opened')}


def buy_card(t, p, sc):
    import cardkit as K
    sh = t['shoen']; tw = sh.get('twins') or []
    ctx = 'JUST LEFT PUMP.FUN · ORIGINAL' + (' · PINNED: %s' % ', '.join(sh['pinned']).upper() if sh.get('pinned') else '')
    tiles = [('SCORE', '%d/100' % sc, 'up'), ('MARKET CAP', _usd(p.get('mcap')), ''), ('NAME TWINS', str(len(tw)) if tw else 'NONE', '')]
    return K.standard(TAG, ctx, '$' + str(p.get('symbol'))[:20], 'Passed the Graduates rules and Shoen\'s copycat check', tiles,
                      pill='PRACTICE BUY', foot_left='Very high risk · paper only · practice test')


def result_embed(t, reason_text):
    win = t['pnl'] > 0
    return {'title': '%s SOLD · $%s · %s' % ('✅' if win else '❌', str(t['symbol'])[:20], reason_text), 'color': 0x3DDC84 if win else 0xFF5A5A,
            'description': '%s **%s** on the $10 practice trade (%s), after fees. Same sale as the 🎓 Graduates trade.'
                           % ('Win:' if win else 'Loss:', _money(t['pnl']), _pct(t['pnl'] / 10.0)),
            'footer': {'text': 'Practice test · paper only · not advice'}, 'timestamp': t.get('closed')}


def result_card(t, reason_text, held_text):
    import cardkit as K
    r = t['pnl'] / 10.0
    reason = ''.join(ch for ch in reason_text if ord(ch) < 0x2000).strip()
    tiles = [('RETURN', _pct(r), 'up' if r > 0 else 'down' if r < 0 else ''), ('P&L ON $10', _money(t['pnl']), ''), ('HELD', held_text, '')]
    return K.standard(TAG, 'PRACTICE RESULT · ' + reason.upper(), '$' + str(t['symbol'])[:20],
                      'Same sale as the Graduates trade', tiles, pill='WIN' if r > 0 else 'LOSS',
                      foot_left='Very high risk · paper only · practice test')
