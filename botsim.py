"""Bot dry run: what a real buy bot would have paid and got back on every posted 🟢 BUY / 🔴 SELL signal.

The moment a coin passes its checks (2026-12-05: before the 🟢 BUY post, as a real bot would buy; until then it was right
after the post and the paper buy) this asks Jupiter's public QUOTE endpoint how many
tokens $10 of USDC would buy right now, and how much USDC selling those tokens straight back would return (the instant
round-trip cost: fees + price impact). When the trade is sold (right after the 🔴 SELL post) it asks how much USDC those same
tokens would sell for: from 2026-12-05 the moment the sell rule hits, before the 🔴 SELL post. Each quote records how many
seconds earlier it was than the paper trade ('lead_s', 'sell_lead_s') and how long after the coin was spotted ('after_spot_s'). A small network/priority fee per transaction is subtracted.

DRY RUN ONLY. Quotes are read-only price questions: there is no wallet, no key, no signing and no transaction here, and a
test fails if any is added. What a quote cannot show: bots trading ahead of a real swap (MEV) and a quote moving before a
transaction lands, so real results would be somewhat worse than this.
"""
import datetime as dt, json, os, urllib.parse, urllib.request

API_KEY=os.environ.get('JUP_API_KEY','').strip()                   # optional free key from portal.jup.ag (a data key, not a wallet key)
QUOTE_URL=os.environ.get('JUP_QUOTE_URL','').strip() or ('https://api.jup.ag/swap/v1/quote' if API_KEY else 'https://lite-api.jup.ag/swap/v1/quote')
USDC='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
USDC_UNIT=1_000_000                                                  # USDC has 6 decimals
SLIPPAGE_BPS=int(os.environ.get('BOT_SLIPPAGE_BPS','300') or 300)    # the slippage limit a real bot would set (3%)
NETWORK_FEE=float(os.environ.get('BOT_NETWORK_FEE','0.01') or 0.01)  # $ per transaction: Solana fee + priority fee
STAKE=10.0
ON=os.environ.get('BOT_DRYRUN','on').lower()!='off'
UA={'User-Agent':'MemeRadar/1.0','Accept':'application/json'}

def _get(url):
    h=dict(UA,**({'x-api-key':API_KEY} if API_KEY else {}))
    with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=10) as r: return json.loads(r.read().decode())

def quote(input_mint, output_mint, amount, fetch=None):
    """(amount out in raw units, price impact as a fraction) for selling `amount` raw units of input_mint."""
    q=(fetch or _get)(QUOTE_URL+'?'+urllib.parse.urlencode({'inputMint':input_mint,'outputMint':output_mint,'amount':int(amount),
                                                  'slippageBps':SLIPPAGE_BPS,'restrictIntermediateTokens':'true'}))
    out=int(q['outAmount'])
    if out<=0: raise ValueError('no route')
    return out, abs(float(q.get('priceImpactPct') or 0))

def _err(e): return (type(e).__name__+': '+str(e))[:120]

def buy(t, now, fetch=None):
    """Quote the $10 buy (and its instant sell-back) for a trade that was just bought on paper. Never raises."""
    if not ON or t.get('practice'): return t.get('dry')
    if 'dry' not in t:
        d=t['dry']={'at':now.isoformat(),'usd_in':STAKE}
        try:
            d['tokens'],d['buy_impact']=quote(USDC,t['mint'],STAKE*USDC_UNIT,fetch)
            back,_=quote(t['mint'],USDC,d['tokens'],fetch)
            d['instant_back']=round(back/USDC_UNIT,4); d['roundtrip_cost']=round(1-(back/USDC_UNIT-2*NETWORK_FEE)/STAKE,4)
        except Exception as e:
            d['back_error' if 'tokens' in d else 'error']=_err(e)
    return mark_skip(t)

# --- 🛡️ skip rule (2026-12-07): the bot doesn't buy a coin with a Rug Intel flagged wallet among its top holders -----------------
# radar.py puts t['bot_skip']={'reason':'flagged_wallet','wallets':[[address, % of supply], ...]} on the trade. The coin is still
# quoted and its sell still tracked, so the channel shows what skipping saved or cost; skipped trades stay out of the bot's totals.
def flagged(t):
    """True for a trade the bot skips (or, before 2026-12-07, would have skipped: its 🎓 safety record shows a flagged wallet)."""
    return bool((t.get('dry') or {}).get('skipped')) or 'flagged_wallet' in ((t.get('safety') or {}).get('would_block') or [])

def mark_skip(t):
    """Copy the trade's skip reason onto its dry-run result (once). Returns the dry-run result."""
    d=t.get('dry'); sk=t.get('bot_skip')
    if d is not None and sk and 'skipped' not in d: d['skipped']=sk.get('reason') or 'flagged_wallet'; d['flagged']=sk.get('wallets') or []
    return d

def sell(t, now, fetch=None):
    """Quote selling the tokens the dry-run buy got, at the moment the paper trade is sold. Never raises."""
    d=t.get('dry')
    if not d or not d.get('tokens') or 'usd_out' in d or 'sell_error' in d: return d
    d['sold_at']=now.isoformat()
    try:
        out,d['sell_impact']=quote(t['mint'],USDC,d['tokens'],fetch)
        d['usd_out']=round(out/USDC_UNIT,4); d['pnl']=round(d['usd_out']-STAKE-2*NETWORK_FEE,2)
    except Exception as e:
        d['sell_error']=_err(e)                                     # no route at all usually means the pool was drained
    return d

def _avg(xs):
    xs=[x for x in xs if x is not None]; return round(sum(xs)/len(xs),4) if xs else None

def report(trades):
    """Bot dry run vs paper on the same trades (published in summary.json as 'bot_dry_run'). Skipped coins are counted apart."""
    every=[t for t in trades if t.get('dry')]
    ts=[t for t in every if not flagged(t)]
    sk=[t for t in every if flagged(t)]; sk_done=[t for t in sk if 'pnl' in t['dry']]
    done=[t for t in ts if 'pnl' in t['dry'] and t.get('pnl') is not None]
    dead=[t for t in ts if 'sell_error' in t['dry']]
    bot=sum(t['dry']['pnl'] for t in done); paper=sum(t['pnl'] for t in done)
    return {'quoted':sum(1 for t in ts if t['dry'].get('tokens')),'buy_quote_failed':sum(1 for t in ts if 'error' in t['dry']),
            'finished':len(done),'wins':sum(1 for t in done if t['dry']['pnl']>0),
            'bot_pnl':round(bot,2),'paper_pnl_same_trades':round(paper,2),'bot_minus_paper':round(bot-paper,2),
            'avg_bot_return':round(bot/len(done)/STAKE,4) if done else None,
            'avg_roundtrip_cost':_avg(t['dry'].get('roundtrip_cost') for t in ts),
            'avg_buy_impact':_avg(t['dry'].get('buy_impact') for t in ts),'avg_sell_impact':_avg(t['dry'].get('sell_impact') for t in done),
            'avg_quote_after_spot_s':_avg(t['dry'].get('after_spot_s') for t in ts),
            'avg_quote_before_paper_s':_avg(t['dry'].get('lead_s') for t in ts),
            'unsellable':len(dead),'slippage_limit_bps':SLIPPAGE_BPS,'network_fee_per_tx':NETWORK_FEE,
            'skipped_flagged':len(sk),'skipped_finished':len(sk_done)+sum(1 for t in sk if 'sell_error' in t['dry']),
            'skipped_would_have_pnl':round(sum(t['dry']['pnl'] for t in sk_done)-sum(STAKE+2*NETWORK_FEE for t in sk if 'sell_error' in t['dry']),2),
            'bot_pnl_if_bought_flagged':round(bot+sum(t['dry']['pnl'] for t in sk_done)-sum(STAKE+2*NETWORK_FEE for t in sk if 'sell_error' in t['dry']),2),
            'dry_run_only':True}

def board_rows(trades):
    """Lines for the 📊 scoreboard's 🤖 field, or None before any quote."""
    r=report(trades)
    if not r['quoted'] and not r['skipped_flagged']: return None
    rows=['**Finished:** %d · bot result **%s** vs paper %s on the same trades'%(r['finished'],_money(r['bot_pnl']),_money(r['paper_pnl_same_trades']))]
    if r['avg_roundtrip_cost'] is not None: rows.append('**Real cost to buy and sell instantly:** avg %.1f%% of $10'%(100*r['avg_roundtrip_cost']))
    if r['unsellable']: rows.append('**Couldn\'t be sold at all:** %d'%r['unsellable'])
    if r['skipped_flagged']: rows.append(_skip_row(r))
    rows.append('_Quotes only: no wallet, nothing is bought._')
    return '\n'.join(rows)

def _skip_row(r):
    row='**Skipped (🛡️ Rug Intel flagged wallet):** %d'%r['skipped_flagged']
    if r['skipped_finished']:
        saved=-r['skipped_would_have_pnl']
        row+=('\n**Total profit skipping flagged wallets:** **%s** · if we\'d bought them too: %s → skipping %s **%s**'%(
              _money(r['bot_pnl']),_money(r['bot_pnl_if_bought_flagged']),'saved' if saved>=0 else 'cost','$%.2f'%abs(saved)))
    return row

def _short(a): return a[:4]+'…'+a[-4:] if len(a)>10 else a

def _flagged_lines(d, most=5):
    ws=d.get('flagged') or []
    out=['🚩 [`%s`](https://solscan.io/account/%s) holds %.1f%% of supply'%(_short(w[0]),w[0],w[1] or 0) for w in ws[:most]]
    if len(ws)>most: out.append('…and %d more flagged wallet%s'%(len(ws)-most,'' if len(ws)-most==1 else 's'))
    return out

def _secs(x): return '%.0fs'%x if abs(x)<90 else '%.1f min'%(x/60)

def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)

# --- 🤖 channel posts (radar.py sends them when DISCORD_BOT_WEBHOOK is set) ----------------------------------------------------
def _pct(x): return '—' if x is None else '%+.1f%%'%(100*x)

def buy_embed(t):
    d=t['dry']; sym='$'+t['symbol'][:20]
    if d.get('skipped'):
        lines=['**Not bought:** %d top holder%s on the 🛡️ Rug Intel flagged list (wallets that keep turning up in coins that collapse).'%(
                   len(d.get('flagged') or []),' is' if len(d.get('flagged') or [])==1 else 's are')]+_flagged_lines(d)
        if d.get('tokens'): lines.append('Still tracking it: $10 would have bought **%s** tokens, so the SELL post shows what skipping saved or cost.'%f"{d['tokens']:,}")
        return {'title':'🤖 Would SKIP %s · 🛡️ flagged wallet'%sym,'color':15105570,'description':'\n'.join(lines),
                'footer':{'text':'Dry run · skipped · nothing was bought'},'timestamp':d['at']}
    if 'error' in d:
        return {'title':'🤖 Would BUY %s · no quote'%sym,'color':9807270,'description':'The bot couldn\'t get a price for this coin (%s), so it would have skipped it.'%d['error'],
                'footer':{'text':'Dry run · nothing was bought'},'timestamp':d['at']}
    lines=['$10.00 → **%s** tokens (price impact %s)'%(f"{d['tokens']:,}",_pct(d.get('buy_impact')))]
    if 'instant_back' in d: lines.append('Selling straight back would return **$%.2f**: a **%.1f%%** round-trip cost before the price moves at all'%(d['instant_back'],100*d['roundtrip_cost']))
    else: lines.append('⚠️ No way to sell it back right now (%s)'%d.get('back_error',''))
    if d.get('after_spot_s') is not None:
        lines.append('⚡ Quoted %s after the coin was spotted, before the Discord post%s.'%(_secs(d['after_spot_s']),
                     '' if d.get('lead_s') is None else '; the paper trade bought %s later'%_secs(d['lead_s'])))
    else: lines.append('Paper trade bought at the same moment for comparison.')
    return {'title':'🤖 Would BUY %s'%sym,'color':5763719,'description':'\n'.join(lines),'footer':{'text':'Dry run · real quotes · nothing was bought'},'timestamp':d['at']}

def sell_embed(t):
    d=t['dry']; sym='$'+t['symbol'][:20]
    if d.get('skipped'):
        if 'sell_error' in d: line='✅ Skipping saved the whole **$10**: no buyer at any price (%s).'%d['sell_error']
        elif d['pnl']<=0: line='✅ Skipping saved **%s**: the $10 would have come back as $%.2f.'%(_money(-d['pnl']),d['usd_out'])
        else: line='❌ Skipping missed **%s**: the $10 would have come back as $%.2f.'%(_money(d['pnl']),d['usd_out'])
        return {'title':'🤖 Skipped %s · how it went'%sym,'color':5763719 if 'sell_error' in d or d['pnl']<=0 else 15548997,
                'description':line+'\nReason skipped: 🛡️ Rug Intel flagged wallet · paper result: %s'%_money(t['pnl'] or 0),
                'footer':{'text':'Dry run · skipped · nothing was bought or sold'},'timestamp':d['sold_at']}
    if 'sell_error' in d:
        return {'title':'🤖 Would SELL %s · couldn\'t sell'%sym,'color':15548997,
                'description':'No buyer at any price (%s): a real bot would be stuck holding it, likely worth $0.\nPaper result: %s'%(d['sell_error'],_money(t['pnl'] or 0)),
                'footer':{'text':'Dry run · nothing was sold'},'timestamp':d['sold_at']}
    win=d['pnl']>0
    lines=['Tokens would sell for **$%.2f** → %s **%s** after network fees'%(d['usd_out'],'✅' if win else '❌',_money(d['pnl'])),
           'Paper result on the same trade: %s · bot vs paper: %s'%(_money(t['pnl'] or 0),_money(d['pnl']-(t['pnl'] or 0)))]
    return {'title':'🤖 Would SELL %s'%sym,'color':5763719 if win else 15548997,'description':'\n'.join(lines),
            'footer':{'text':'Dry run · real quotes · nothing was sold'},'timestamp':d['sold_at']}

def board_embed(trades, now):
    r=report(trades)
    rows=['**Signals quoted:** %d · finished %d (%d wins)'%(r['quoted'],r['finished'],r['wins']),
          '**Bot total:** %s · **paper total, same trades:** %s'%(_money(r['bot_pnl']),_money(r['paper_pnl_same_trades'])),
          '**Average return per trade:** %s'%_pct(r['avg_bot_return']),
          '**Real cost to buy and sell instantly:** %s'%('—' if r['avg_roundtrip_cost'] is None else '%.1f%%'%(100*r['avg_roundtrip_cost'])),
          '**Couldn\'t be sold at all:** %d · **no buy quote:** %d'%(r['unsellable'],r['buy_quote_failed'])]
    if r['skipped_flagged']: rows.append(_skip_row(r))
    if r['avg_quote_after_spot_s'] is not None: rows.append('**Speed:** quoted avg %s after a coin was spotted'%_secs(r['avg_quote_after_spot_s']))
    if r['finished']<30: rows.append('_Small sample: wait for 30+ finished trades before trusting this._')
    return {'title':'📊 Bot dry run scoreboard','color':15844367,'description':'What a real buy bot would have got on every Meme Radar BUY/SELL signal, '
            'using live quotes. No wallet: nothing is ever bought.','fields':[{'name':'Results','value':'\n'.join(rows),'inline':False}],
            'footer':{'text':'Dry run · updates itself · not advice'},'timestamp':now.isoformat()}
