"""Bot dry run: what a real buy bot would have paid and got back on every posted 🟢 BUY / 🔴 SELL signal.

At the moment each paper trade is bought (right after the 🟢 BUY post) this asks Jupiter's public QUOTE endpoint how many
tokens $10 of USDC would buy right now, and how much USDC selling those tokens straight back would return (the instant
round-trip cost: fees + price impact). When the trade is sold (right after the 🔴 SELL post) it asks how much USDC those same
tokens would sell for. A small network/priority fee per transaction is subtracted.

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
    if not ON or t.get('practice') or 'dry' in t: return t.get('dry')
    d=t['dry']={'at':now.isoformat(),'usd_in':STAKE}
    try:
        d['tokens'],d['buy_impact']=quote(USDC,t['mint'],STAKE*USDC_UNIT,fetch)
    except Exception as e:
        d['error']=_err(e); return d
    try:
        back,_=quote(t['mint'],USDC,d['tokens'],fetch)
        d['instant_back']=round(back/USDC_UNIT,4); d['roundtrip_cost']=round(1-(back/USDC_UNIT-2*NETWORK_FEE)/STAKE,4)
    except Exception as e:
        d['back_error']=_err(e)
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
    """Bot dry run vs paper on the same trades (published in summary.json as 'bot_dry_run')."""
    ts=[t for t in trades if t.get('dry')]
    done=[t for t in ts if 'pnl' in t['dry'] and t.get('pnl') is not None]
    dead=[t for t in ts if 'sell_error' in t['dry']]
    bot=sum(t['dry']['pnl'] for t in done); paper=sum(t['pnl'] for t in done)
    return {'quoted':sum(1 for t in ts if t['dry'].get('tokens')),'buy_quote_failed':sum(1 for t in ts if 'error' in t['dry']),
            'finished':len(done),'wins':sum(1 for t in done if t['dry']['pnl']>0),
            'bot_pnl':round(bot,2),'paper_pnl_same_trades':round(paper,2),'bot_minus_paper':round(bot-paper,2),
            'avg_bot_return':round(bot/len(done)/STAKE,4) if done else None,
            'avg_roundtrip_cost':_avg(t['dry'].get('roundtrip_cost') for t in ts),
            'avg_buy_impact':_avg(t['dry'].get('buy_impact') for t in ts),'avg_sell_impact':_avg(t['dry'].get('sell_impact') for t in done),
            'unsellable':len(dead),'slippage_limit_bps':SLIPPAGE_BPS,'network_fee_per_tx':NETWORK_FEE,'dry_run_only':True}

def board_rows(trades):
    """Lines for the 📊 scoreboard's 🤖 field, or None before any quote."""
    r=report(trades)
    if not r['quoted']: return None
    rows=['**Finished:** %d · bot result **%s** vs paper %s on the same trades'%(r['finished'],_money(r['bot_pnl']),_money(r['paper_pnl_same_trades']))]
    if r['avg_roundtrip_cost'] is not None: rows.append('**Real cost to buy and sell instantly:** avg %.1f%% of $10'%(100*r['avg_roundtrip_cost']))
    if r['unsellable']: rows.append('**Couldn\'t be sold at all:** %d'%r['unsellable'])
    rows.append('_Quotes only: no wallet, nothing is bought._')
    return '\n'.join(rows)

def _money(x): return ('+' if x>=0 else '−')+'$%.2f'%abs(x)
