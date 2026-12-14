"""🪖 Mitch's (testing name): an early "trench" strategy in the style of Mitch (@idrawline), paper-traded.

Mitch buys small Solana meme coins (under $10M) only once a real floor is forming: the coin has already dipped, it has stopped
making new lows, and its holder count keeps climbing anyway, with no bundled insiders at the top. He starts small, takes his
money back on an early 2x-5x and lets a free "moonbag" ride (owner, 2026-12-04).

Every 15 minutes it:
  1. Finds candidates: Solana's trending pools (1 h and 6 h) and busiest pools by trade count, plus every coin it is already
     watching (each is watched WATCH_HOURS (24) after it was last a candidate). Kept: market cap MIN_MCAP-MAX_MCAP ($150K-$10M),
     liquidity MIN_LIQ ($25K)+, pool at least MIN_AGE_H (3) hours old, Pump.fun/meme coins only.
  2. Records each watched coin's holder count, building its own holder history.
  3. Floor check, from hourly candles: the price is DIP (30%)+ below its peak (but not more than MAX_DIP (90%)), no new 24-hour
     low in the last 4 hours, and at least BOUNCE (1.1x) its 24-hour low.
  4. Holder check: holders up HOLDERS_4H (5%)+ in about 4 hours and not falling over the last hour; MIN_HOLDERS (300)+.
  5. Safety (RugCheck full report + GeckoTerminal): mint and freeze revoked, creator holds under 5%, top 10 real wallets (pools
     and labelled accounts left out) at most MAX_TOP10 (30%), linked/insider wallets at most MAX_CLUSTER (5%), no RugCheck
     danger other than LP warnings (PumpSwap burns graduates' LP).
  Pass all -> 🟢 BUY post with a "Buy on Pump.fun" link button.

NOT MEASURED: Mitch's "delusional community" check (relentless meme-making on X and Telegram while the chart drops). The
alert links the coin's socials so you can look yourself.

Paper trades: $10 at the price right after the BUY posts, plus a per-side cost by liquidity (radar.cost_for). Exits, checked
every run: 🛑 −STOP (50%) before the principal is out; 💰 at TAKE_X (2x) sell half (the $10 back: a free moonbag); 🌙 the
moonbag is sold at MOON_X (10x) or after MOON_DAYS (14) days; ⏰ a trade that never reaches 2x is sold after MAX_DAYS (7)
days. Prices are checked every 15 minutes, so exits fill at the price seen then. PAPER ONLY: no wallet, keys or order code,
and a test fails if any is added. High risk, research only. Not advice.
"""
import datetime as dt, json, os, time
from pathlib import Path
import radar as R, cult as C

GT=R.GT
STATE_PATH=Path(os.environ.get('MITCH_STATE_PATH','.state/mitch.json'))
HOOK=(os.environ.get('DISCORD_MITCH_WEBHOOK','') or os.environ.get('DISCORD_WEBHOOK_URL','')).strip()   # own channel, else the radar's private one
NAME="Mitch's"                                        # testing name: rename this and the channel if it leaves testing
WHO={'username':"Odds & Ends · %s"%NAME,'avatar_url':R.WHO['avatar_url']}

def env(name, default): return float(os.environ.get(name,'') or default)
MIN_MCAP=env('MITCH_MIN_MCAP',1.5e5); MAX_MCAP=env('MITCH_MAX_MCAP',1e7)
MIN_LIQ=env('MITCH_MIN_LIQUIDITY',2.5e4); MIN_AGE_H=env('MITCH_MIN_AGE_HOURS',3)
WATCH_HOURS=env('MITCH_WATCH_HOURS',24); MAX_WATCH=int(env('MITCH_MAX_WATCH',60))
DIP=env('MITCH_DIP',0.30); MAX_DIP=env('MITCH_MAX_DIP',0.90); BOUNCE=env('MITCH_BOUNCE',1.10)
HOLDERS_4H=env('MITCH_HOLDERS_4H',0.05); MIN_HOLDERS=env('MITCH_MIN_HOLDERS',300)
MAX_TOP10=env('MITCH_MAX_TOP10',30); MAX_CLUSTER=env('MITCH_MAX_CLUSTER',5); MAX_DEV=5
STAKE=10.0
STOP=env('MITCH_STOP',0.50); TAKE_X=env('MITCH_TAKE_X',2.0); MOON_X=env('MITCH_MOON_X',10.0)
MAX_DAYS=env('MITCH_MAX_DAYS',7); MOON_DAYS=env('MITCH_MOON_DAYS',14)
MAX_OPEN=int(env('MITCH_MAX_OPEN',10))
VERSION='v1'
VERSION_TEXT='buy a forming floor; sell half at 2x (money back), moonbag rides to 10x or 14 days; −50% stop before that'
PAUSE=2.2
# Retired 2026-12-13 at the owner's ask (0 wins in 21 finished trades, −70% per trade, −$147). No new scans or buys; the
# trades still open settle under their own rules, the record stays on mitch-data, and one 🏁 final scoreboard is posted.
# Set RETIRED=None to bring it back.
RETIRED='2026-12-13'

def pause(sec=PAUSE):
    if not os.environ.get('NO_SLEEP'): time.sleep(sec)

def ago_h(iso, now): return (now-dt.datetime.fromisoformat(iso)).total_seconds()/3600

# --- finding and watching ------------------------------------------------------------------------------------------------------
SOURCES=('trending_pools?include=base_token&duration=1h','trending_pools?include=base_token&duration=6h',
         'pools?include=base_token&sort=h24_tx_count_desc&page=1','pools?include=base_token&sort=h24_tx_count_desc&page=2',
         'pools?include=base_token&sort=h24_tx_count_desc&page=3')

def fits(p, now):
    age=(now-p['born']).total_seconds()/3600 if p.get('born') else 0
    return MIN_MCAP<=p['mcap']<=MAX_MCAP and p['liq']>=MIN_LIQ and age>=MIN_AGE_H

def discover(fetch, now, log=print):
    found={}
    for src in SOURCES:
        try: rows=R.pools(fetch(GT+src))
        except Exception as e: log('pools error',src[:30],type(e).__name__); rows=[]
        finally: pause()
        for p in rows:
            if fits(p,now) and (p['mint'] not in found or p['liq']>found[p['mint']]['liq']): found[p['mint']]=p
    return found

def refresh_watch(s, found, now):
    """Add today's candidates to the watch list; drop coins not a candidate for WATCH_HOURS. Returns watched mints."""
    w=s.setdefault('watch',{})
    for m,p in found.items():
        e=w.setdefault(m,{'symbol':p['symbol'],'pool':p['pool'],'holders':[]}); e['seen']=now.isoformat(); e['pool']=p['pool']
    for m in [m for m,e in w.items() if ago_h(e['seen'],now)>WATCH_HOURS]: del w[m]
    if len(w)>MAX_WATCH:                                              # keep the most recently seen
        for m,_ in sorted(w.items(),key=lambda kv:kv[1]['seen'])[:len(w)-MAX_WATCH]: del w[m]
    return list(w)

def record_holders(e, count, now):
    e['holders'].append([now.isoformat(),count]); e['holders']=e['holders'][-60:]

def growth(hist, now, hours):
    """Holder growth over about `hours` (None until there is a count at least 0.9 x `hours` old)."""
    old=[c for t,c in hist if ago_h(t,now)>=hours*0.9]
    if not old or not old[-1] or not hist: return None
    return round(hist[-1][1]/old[-1]-1,4)

def floor(ohlcv):
    """From hourly candles: dip from the peak, bounce off the 24 h low, and whether that low was made in the last 4 hours."""
    try: rows=sorted(ohlcv['data']['attributes']['ohlcv_list'],key=lambda r:r[0])
    except (KeyError,TypeError): return None
    rows=[r for r in rows if R.num(r[4])>0]
    if len(rows)<8: return None
    closes=[R.num(r[4]) for r in rows]; lows=[R.num(r[3]) or R.num(r[4]) for r in rows]
    day=lows[-24:]; low=min(day); last=closes[-1]
    return {'dip':round(1-last/max(closes),3),'bounce':round(last/low,3) if low else 0.0,'new_low':min(day[-4:])<=low,'last':last}

def is_trench_coin(mint, info):
    return mint.endswith('pump') or mint.endswith('bonk') or C.is_meme(info)

# --- the checklist ------------------------------------------------------------------------------------------------------------
def judge(tok, info, fl, g4, g1, rc):
    """(passed, checks). rc None = RugCheck not looked up (the coin failed the earlier checks)."""
    checks=[]
    def add(ok, text): checks.append((text,bool(ok)))
    add(fl and DIP<=fl['dip']<=MAX_DIP,'Dipped %s from its peak'%('%.0f%%'%(100*fl['dip']) if fl else '?'))
    add(fl and not fl['new_low'] and fl['bounce']>=BOUNCE,'Floor holding: %s off the 24h low%s'%(
        '%.2fx'%fl['bounce'] if fl else '?',', new low in last 4h' if fl and fl['new_low'] else ''))
    add(g4 is not None and g4>=HOLDERS_4H and g1 is not None and g1>=0,
        'Holders %s in 4h, %s in 1h'%('?' if g4 is None else '%+.1f%%'%(100*g4),'?' if g1 is None else '%+.1f%%'%(100*g1)))
    add(info['holders']>=MIN_HOLDERS,'%s holders'%f"{info['holders']:,}")
    if rc is None: return False, checks
    auth=info['mint_authority']=='no' and info['freeze_authority']=='no' and not rc.get('mintAuthority') and not rc.get('freezeAuthority')
    add(auth,'Mint & freeze revoked' if auth else 'Mint or freeze NOT revoked')
    add(info.get('dev',0)<MAX_DEV,'Creator holds %s'%('%.1f%%'%info['dev'] if info.get('dev') else 'nothing'))
    d=C.distribution(rc)
    add(d and d['top10']<=MAX_TOP10,'Top 10 real wallets %s'%('%.0f%%'%d['top10'] if d else '?'))
    add(d and d['cluster']<=MAX_CLUSTER,'No bundled insiders (%s linked)'%('%.1f%%'%d['cluster'] if d else '?'))
    danger=[r.get('name') for r in (rc.get('risks') or []) if (r.get('level') or '').lower()=='danger' and 'lp' not in (r.get('name') or '').lower()]
    if rc.get('rugged'): danger.insert(0,'flagged as rugged')
    add(not danger,'Danger: '+', '.join(danger[:2]) if danger else 'No RugCheck dangers')
    return all(c[1] for c in checks), checks

def info_of(payload):
    i=C.info_of(payload); a=((payload or {}).get('data') or {}).get('attributes') or {}
    i['dev']=R.num(a.get('developer_holding_percentage')); return i

def scan(s, now, fetch=R.get, log=print):
    """Rows for every watched coin that got as far as the floor check: {'mint','symbol','ok','checks','tok','info','pool','fl'}."""
    found=discover(fetch,now,log); watched=refresh_watch(s,found,now)
    toks={m:{'mcap':p['mcap'],'liq':p['liq'],'price':p['price'],'symbol':p['symbol'],'name':p['name'],'top_pool':p['pool']} for m,p in found.items()}
    for i in range(0,len(watched),30):                     # fresher numbers; if this call fails, today's pool rows still count
        try: toks.update({m:t for m,t in C.token_rows(fetch(GT+'tokens/multi/'+','.join(watched[i:i+30])+'?include=top_pools')).items() if t['price']})
        except Exception as e: log('tokens error',getattr(e,'code',type(e).__name__))
        finally: pause()
    held={t['mint'] for t in s.get('trades',[])}
    rows=[]
    for m in watched:
        e=s['watch'][m]; tok=toks.get(m)
        if not tok: continue
        try: info=info_of(fetch(GT+'tokens/%s/info'%m))
        except Exception as ex: log('info error',m[:8],type(ex).__name__); continue
        finally: pause()
        if not is_trench_coin(m,info): del s['watch'][m]; continue
        if info['holders']: record_holders(e,info['holders'],now)
        if m in held or not (MIN_MCAP<=tok['mcap']<=MAX_MCAP): continue            # one trade per coin, ever
        g4=growth(e['holders'],now,4); g1=growth(e['holders'],now,1)
        if g4 is None or g4<HOLDERS_4H: continue                                    # cheap check first: no candles, no RugCheck
        pool=tok['top_pool'] or e['pool']
        try: fl=floor(fetch(GT+'pools/%s/ohlcv/hour?aggregate=1&limit=48&currency=usd&token=%s'%(pool,m)))
        except Exception as ex: log('candles error',tok['symbol'],type(ex).__name__); fl=None
        finally: pause()
        ok,checks=judge(tok,info,fl,g4,g1,None)
        rc=None
        if all(c[1] for c in checks):
            try: rc=fetch(R.RC_FULL%m)
            except Exception as ex: log('rugcheck',tok['symbol'],getattr(ex,'code',type(ex).__name__))
            finally: pause(1.5)
            if rc: ok,checks=judge(tok,info,fl,g4,g1,rc)
        rows.append({'mint':m,'symbol':tok['symbol'],'name':tok['name'],'ok':ok,'checks':checks,'tok':tok,'pool':pool,'fl':fl,
                     'info':{k:info[k] for k in ('holders','twitter_handle','telegram_handle','websites')}})
    log('watching %d coins (%d new candidates) · %d reached the floor check'%(len(s.get('watch',{})),len(found),len(rows)))
    return sorted(rows,key=lambda r:(r['ok'],sum(c[1] for c in r['checks'])),reverse=True)

# --- paper trades (simulated only) ---------------------------------------------------------------------------------------------
def price_of(fetch, pools):
    out={}
    for i in range(0,len(pools),30):
        try: out.update({q['pool']:q['price'] for q in R.pools(fetch(GT+'pools/multi/'+','.join(pools[i:i+30])+'?include=base_token'))})
        except Exception: pass
        finally: pause()
    return out

def open_trade(s, row, px, now):
    cost=R.cost_for(row['tok']); fill=px*(1+cost)
    t={'mint':row['mint'],'symbol':row['symbol'],'pool':row['pool'],'opened':now.isoformat(),'entry':px,'fill':fill,'units':STAKE/fill,
       'left':STAKE/fill,'cash':0.0,'cost':cost,'version':VERSION,'status':'open','last':px,'high':px,'events':[],
       'rules':{'stop':STOP,'take':TAKE_X,'moon':MOON_X,'days':MAX_DAYS,'moon_days':MOON_DAYS}}
    s.setdefault('trades',[]).append(t); return t

def value(t, px=None):
    return t['cash']+t['left']*(px if px is not None else t['last'])*(1-t['cost'])

def ret(t, px=None): return value(t,px)/STAKE-1

def _sell(t, units, px, now, what):
    t['cash']+=units*px*(1-t['cost']); t['left']-=units; t['events'].append([what,now.isoformat(),px])

def step(t, px, now):
    """Apply the exit rules at price px. Returns the event name or None."""
    r=t['rules']; t['last']=px; t['high']=max(t['high'],px); days=ago_h(t['opened'],now)/24; x=px/t['entry']
    if not t.get('principal_out'):
        if x<=1-r['stop']: _sell(t,t['left'],px,now,'stop'); t['status']='closed'; return 'stop'
        if x>=r['take']:
            _sell(t,t['left']/2,px,now,'principal'); t['principal_out']=True
            if x>=r['moon']: _sell(t,t['left'],px,now,'moon'); t['status']='closed'; return 'moon'
            return 'principal'
        if days>=r['days']: _sell(t,t['left'],px,now,'time'); t['status']='closed'; return 'time'
        return None
    if x>=r['moon']: _sell(t,t['left'],px,now,'moon'); t['status']='closed'; return 'moon'
    if days>=r['moon_days']: _sell(t,t['left'],px,now,'moon_time'); t['status']='closed'; return 'moon_time'
    return None

def scoreboard(s, version=VERSION):
    ts=[t for t in s.get('trades',[]) if t.get('version')==version]
    closed=[t for t in ts if t['status']=='closed']; opened=[t for t in ts if t['status']=='open']; rets=[ret(t) for t in closed]
    return {'version':version,'trades':len(ts),'open':len(opened),'closed':len(closed),'wins':sum(1 for x in rets if x>0),
            'win_rate':round(sum(1 for x in rets if x>0)/len(rets),3) if rets else None,'avg_return':round(sum(rets)/len(rets),4) if rets else None,
            'money_back':sum(1 for t in ts if t.get('principal_out')),'pnl':round(sum(value(t)-STAKE for t in closed),2),
            'open_pnl':round(sum(value(t)-STAKE for t in opened),2),'best':max(rets) if rets else None}

# --- Discord ------------------------------------------------------------------------------------------------------------------
def socials(i):
    links=[]
    if i.get('twitter_handle'): links.append('[X](https://x.com/%s)'%i['twitter_handle'])
    if i.get('telegram_handle'): links.append('[Telegram](https://t.me/%s)'%i['telegram_handle'])
    if i.get('websites'): links.append('[website](%s)'%i['websites'][0])
    return ' · '.join(links) or 'none listed'

def buy_embed(r, t, now):
    lines=['MC %s · liquidity %s · %s holders'%(R.usd(r['tok']['mcap']),R.usd(r['tok']['liq']),f"{r['info']['holders']:,}"),
           ' · '.join('✅ '+txt for txt,ok in r['checks']),
           '🧠 **Delusional community? Your call** (not measurable): are they still making memes while the chart is down? Socials: %s'%socials(r['info']),
           'Simulated **$10** buy at %s (+%.1f%% cost). Rules: 🛑 −%d%% stop · 💰 sell half at %gx (money back) · 🌙 moonbag to %gx or %g days · ⏰ no 2x in %g days → sold'%(
               R.price(t['entry']),t['cost']*100,STOP*100,TAKE_X,MOON_X,MOON_DAYS,MAX_DAYS),
           '[DexScreener](https://dexscreener.com/solana/%s) · [RugCheck](https://rugcheck.xyz/tokens/%s)'%(r['pool'],r['mint']),'`%s`'%r['mint']]
    return {'title':'🟢 %s · $%s · paper buy'%(NAME.upper(),r['symbol'][:20]),'description':C.cut('\n'.join(lines),4000),'color':5763719,
            'footer':{'text':'Testing · tiny-cap coins rug often · paper only · not advice'},'timestamp':now.isoformat()}

EVENT={'principal':'💰 Money back: sold half at %gx'%TAKE_X,'moon':'🌙 Moonbag sold at %gx'%MOON_X,'moon_time':'🌙 Moonbag sold (%g days)'%MOON_DAYS,
       'stop':'🛑 Stopped out at −%d%%'%(STOP*100),'time':'⏰ No 2x in %g days: sold'%MAX_DAYS}

def event_embed(kind, t, now):
    r=ret(t); px=t['last']
    lines=['Bought at %s · now %s (%.2fx)'%(R.price(t['entry']),R.price(px),px/t['entry']),
           ('$10 → **$%.2f** (%s)'%(value(t),R._pct(r)))+('' if t['status']=='closed' else ' · $%.2f banked, moonbag riding free'%t['cash'])]
    return {'title':'%s · $%s'%(EVENT[kind],t['symbol'][:20]),'description':'\n'.join(lines),'color':5763719 if r>0 else 15548997,
            'footer':{'text':'Paper trade only · not advice'},'timestamp':now.isoformat()}

def board_payload(s, rows, now):
    if RETIRED: return final_payload(s,now)
    b=scoreboard(s); opened=[t for t in s.get('trades',[]) if t['status']=='open']
    lines=['**Trades:** %d (%d open · %d finished) · 💰 money back on %d'%(b['trades'],b['open'],b['closed'],b['money_back'])]
    if b['closed']: lines.append('**Finished:** %s win rate · avg %s per trade · total %s · best %s'%(
        '%.0f%%'%(100*b['win_rate']),R._pct(b['avg_return']),R._money(b['pnl']),R._pct(b['best'])))
    if opened: lines.append('**Open:** '+' · '.join('$%s %.2fx'%(t['symbol'][:10],t['last']/t['entry']) for t in opened[:8])+' · %s if sold now'%R._money(b['open_pnl']))
    near=[r for r in rows if not r['ok']][:5]
    fields=[{'name':'📊 Scoreboard · %s'%VERSION,'value':C.cut('\n'.join(lines)),'inline':False}]
    if near: fields.append({'name':'👀 Closest right now','value':C.cut('\n'.join('$%s · missing: %s'%(r['symbol'][:12],'; '.join(t for t,ok in r['checks'] if not ok)) for r in near)),'inline':False})
    desc=('Early-trench test in the style of Mitch (@idrawline): coins under %s that dipped %d%%+, stopped making new lows and kept gaining holders '
          '(+%d%% in 4h), with no bundled insiders. **%s.** Watching %d coins.'%(R.usd(MAX_MCAP),DIP*100,HOLDERS_4H*100,VERSION_TEXT.capitalize(),len(s.get('watch',{}))))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🪖 %s · scoreboard'%NAME,'color':5763719,'description':desc,
            'fields':fields,'timestamp':now.isoformat(),'footer':{'text':'Testing · paper only · high risk · not advice · updates every 15 min'}}]}

def final_payload(s, now):
    """The retired test's scoreboard: the final record, plus any trades still open (they settle under their own rules)."""
    b=scoreboard(s); opened=[t for t in s.get('trades',[]) if t['status']=='open']
    lines=['**Trades:** %d (%d finished · %d still open) · 💰 money back on %d'%(b['trades'],b['closed'],b['open'],b['money_back'])]
    if b['closed']: lines.append('**Finished:** %d wins · %s win rate · avg %s per trade · total %s'%(
        b['wins'],'%.0f%%'%(100*b['win_rate']),R._pct(b['avg_return']),R._money(b['pnl'])))
    if opened: lines.append('**Still open:** '+' · '.join('$%s %.2fx'%(t['symbol'][:10],t['last']/t['entry']) for t in opened[:8])+
                            ' · %s if sold now · they close under their own rules, no new buys'%R._money(b['open_pnl']))
    desc=('**Retired %s.** This early-trench test (in the style of Mitch, @idrawline) lost money on almost every trade, so it makes '
          'no new buys. Rules it used: %s.'%(RETIRED,VERSION_TEXT))
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🏁 %s · final scoreboard'%NAME,'color':15548997,'description':desc,
            'fields':[{'name':'📊 Final record · %s'%VERSION,'value':C.cut('\n'.join(lines)),'inline':False}],'timestamp':now.isoformat(),
            'footer':{'text':'Retired test · paper only · not advice'}}]}

def update_board(s, payload, post=None, edit=None):
    if not HOOK: return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s.setdefault('board',{})
    if b.get('id'):
        r=edit(b['id'],payload)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(payload)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

# --- run ----------------------------------------------------------------------------------------------------------------------
def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('watch',{}),('trades',[]),('board',{})): s.setdefault(k,v)
    return s

def save(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def run(s, now, fetch=R.get, send=None, log=print, preview=False, clock=None):
    """One pass: exits on open trades, then the scan and new buys. preview=True posts, buys and saves nothing."""
    clock=clock or (lambda: now)
    send=send or (lambda p: R.deliver(HOOK,p))
    if not preview:
        opens=[t for t in s['trades'] if t['status']=='open']
        px=price_of(fetch,[t['pool'] for t in opens]) if opens else {}
        for t in opens:
            if px.get(t['pool']):
                ev=step(t,px[t['pool']],now)
                if ev: send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[event_embed(ev,t,now)],'components':R.buy_button(t['mint'],R.SELL_LABEL)})
    if RETIRED:                                                                    # no scan, no new buys
        if not preview:
            if not s.get('final_posted') and send(final_payload(s,now)): s['final_posted']=now.isoformat()
            s['last_run']=now.isoformat(); update_board(s,board_payload(s,[],now))
        log('retired %s: no scan or new buys · %d trades still open'%(RETIRED,sum(1 for t in s['trades'] if t['status']=='open')))
        return [],[]
    rows=scan(s,now,fetch,log)
    for r in rows: log('%s %-10s %s'%('BUY ' if r['ok'] else 'fail',r['symbol'][:10],'; '.join(t for t,ok in r['checks'] if not ok)))
    if preview: return rows,[]
    new=[]
    for r in [r for r in rows if r['ok']]:
        if sum(1 for t in s['trades'] if t['status']=='open')>=MAX_OPEN: break
        msg={**WHO,'allowed_mentions':{'parse':[]},'embeds':[],'components':R.buy_button(r['mint'])}
        px0=r['tok']['price'] or (r['fl'] or {}).get('last')
        if not px0: continue
        t=open_trade(s,r,px0,now); msg['embeds']=[buy_embed(r,t,now)]
        if not send(msg): s['trades'].remove(t); continue
        after=price_of(fetch,[r['pool']]).get(r['pool'])                       # results start when members can see the post
        if after:
            t['entry']=after; t['fill']=after*(1+t['cost']); t['units']=t['left']=STAKE/t['fill']; t['last']=t['high']=after
        t['opened']=clock().isoformat(); new.append(t)
    s['last_run']=now.isoformat()
    update_board(s,board_payload(s,rows,now))
    return rows,new

def summary(s):
    return {'name':NAME,'version':VERSION,'version_text':VERSION_TEXT,'scoreboard':scoreboard(s),'last_run':s.get('last_run'),'paper_only':True,
            'retired':RETIRED}

EVERY_MIN=15

def main():
    """PASSES scans, EVERY_MIN minutes apart (one hourly start covers the hour); the record is saved after each."""
    mode=os.environ.get('MODE','run'); passes=1 if RETIRED else int(os.environ.get('PASSES','1') or 1); s=load()
    clock=lambda: dt.datetime.now(dt.timezone.utc); start=clock()
    for i in range(passes):
        if i: time.sleep(max(0,(start+dt.timedelta(minutes=EVERY_MIN*i)-clock()).total_seconds()))
        rows,new=run(s,clock(),preview=mode=='preview',clock=clock)
        if mode!='preview': save(s)
        print(json.dumps({'pass':i+1,'watching':len(s['watch']),'checked':len(rows),'new_paper_buys':[t['symbol'] for t in new],'scoreboard':scoreboard(s)}),flush=True)

if __name__=='__main__': main()
