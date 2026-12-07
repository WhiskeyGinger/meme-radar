"""🛡️ Rug Intel: wallets that keep turning up in Solana meme coins that collapse.

Rug crews launch every coin from a fresh creator wallet, so creator lists catch nothing. What repeats are the helper wallets
that hold the supply when a coin is checked and are gone when it is drained. This scanner finds them from the radar's own data:

  1. The 🎓 Graduates scanner (radar.py) saves the top WALLETS_KEPT real wallets of every graduate it deep-checks, from
     RugCheck at that moment (pool, exchanges, programs and other labelled accounts left out). Bought or not, every checked
     graduate counts. radar.json on the radar-data branch carries these snapshots (wallet_obs) for 48 hours.
  2. Every hour this copies new snapshots into its own record and, OUTCOME_HOURS (2) or more after a coin was checked, decides
     how it ended: a radar paper trade on the coin decides it if there is one (lost RUG_LOSS (90%)+ = collapsed); otherwise
     GeckoTerminal's current price against the price at the check (at most COLLAPSE (10%) of it left = collapsed, else survived).
     Coins whose price can't be read within GIVE_UP_HOURS (24) are left out.
  3. Each wallet's record = collapsed coins vs survived coins it held at check time. A wallet is 🚩 FLAGGED at MIN_RUGS (3)+
     collapses with a collapse rate of MIN_RATE (75%)+, and 🔎 WATCHED at 2 collapses with that rate. Wallets that sit in lots of
     coins of both kinds (bots, market makers) fail the rate test.

Posts (own channel only, DISCORD_RUGINTEL_WEBHOOK; nothing is posted without it):
  - 🚩 a card for each newly flagged wallet (at most MAX_ALERTS per run), with Solscan and RugCheck buttons;
  - one 🛡️ board message, edited in place every run: coverage, the flagged leaderboard and the watchlist.
The flagged list is published to the wallets-data branch (flagged.json); the radar reads it as a log-only test filter.

These are on-chain addresses with a track record, not accusations: a flagged wallet held a lot of coins that collapsed, which
fits a rug crew but can also fit a bot. Nothing here tries to find out who is behind a wallet. Research only, not advice.
"""
import datetime as dt, json, os
from pathlib import Path
import radar as R

STATE_PATH=Path(os.environ.get('RUGINTEL_STATE_PATH','.state/wallets.json'))
RADAR_PATH=Path(os.environ.get('RADAR_JSON','.state/radar-in.json'))
HOOK=os.environ.get('DISCORD_RUGINTEL_WEBHOOK','').strip()            # own channel only: no fallback to any other channel
NAME='Rug Intel'
WHO={'username':'Odds & Ends · %s'%NAME,
     'avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/main/brand/rug-intel.png'}
RED=0xE03C3C; AMBER=0xF2C230; SLATE=0x2B2D31

def env(name, default): return float(os.environ.get(name,'') or default)
OUTCOME_HOURS=env('RUGINTEL_OUTCOME_HOURS',2); GIVE_UP_HOURS=env('RUGINTEL_GIVE_UP_HOURS',24)
COLLAPSE=env('RUGINTEL_COLLAPSE',0.10); RUG_LOSS=env('RUGINTEL_RUG_LOSS',0.90)
MIN_RUGS=int(env('RUGINTEL_MIN_RUGS',3)); WATCH_RUGS=2; MIN_RATE=env('RUGINTEL_MIN_RATE',0.75)
MIN_PCT=env('RUGINTEL_MIN_PCT',0.3)                    # a wallet must hold at least this % of supply at the check to count
MAX_ALERTS=3; BOARD_ROWS=12; WATCH_ROWS=6; KEEP_DAYS=60

SOLSCAN='https://solscan.io/account/%s'; RUGCHECK='https://rugcheck.xyz/tokens/%s'

def short(a): return a[:4]+'…'+a[-4:]
def ago(iso, now):
    m=int((now-dt.datetime.fromisoformat(iso)).total_seconds()//60)
    return '%dm ago'%m if m<60 else ('%dh ago'%(m//60) if m<2880 else '%dd ago'%(m//1440))

# --- record --------------------------------------------------------------------------------------------------------------------
def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('coins',{}),('flagged',{}),('board',{})): s.setdefault(k,v)
    return s

def save(s, now, path=STATE_PATH):
    keep=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    s['coins']={k:v for k,v in s['coins'].items() if v['at']>=keep}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def load_radar(path=RADAR_PATH):
    try: return json.loads(Path(path).read_text())
    except (OSError,ValueError): return {}

def ingest(s, radar):
    """Copy new graduate wallet snapshots from the radar. A coin already decided is never changed; an undecided one takes the
    radar's latest snapshot (the one nearest a buy). Returns how many coins are new."""
    new=0
    for m,o in (radar.get('wallet_obs') or {}).items():
        c=s['coins'].get(m)
        if c and c.get('outcome'): continue
        if not c: new+=1
        s['coins'][m]={'symbol':o.get('symbol') or '?','pool':o.get('pool'),'at':o['at'],'price':o.get('price') or 0,
                       'passed':bool(o.get('ok')),'wallets':[w for w in o.get('wallets') or [] if R.num(w[1])>=MIN_PCT],'outcome':None}
    return new

def trade_results(radar):
    """mint -> return of the radar's finished paper trade on it (worst one if several)."""
    out={}
    for t in radar.get('trades') or []:
        if t.get('status')=='closed' and t.get('pnl') is not None:
            r=t['pnl']/R.STAKE; out[t['mint']]=min(r,out.get(t['mint'],r))
    return out

def resolve(s, radar, now, fetch=R.get, log=print):
    """Decide how each coin checked OUTCOME_HOURS+ ago ended. Returns the mints decided this run."""
    due=[(m,c) for m,c in s['coins'].items() if not c.get('outcome')
         and now-dt.datetime.fromisoformat(c['at'])>=dt.timedelta(hours=OUTCOME_HOURS)]
    done=[]; trades=trade_results(radar); ask=[]
    for m,c in due:
        if m in trades:
            r=trades[m]; c.update(outcome='rug' if r<=-RUG_LOSS else 'ok',how='paper trade',ret=round(r,4),decided=now.isoformat()); done.append(m)
        elif c.get('pool') and c.get('price'): ask.append((m,c))
    for i in range(0,len(ask),30):
        chunk=ask[i:i+30]
        try: px={q['pool']:q['price'] for q in R.pools(fetch(R.GT+'pools/multi/'+','.join(c['pool'] for _,c in chunk)+'?include=base_token'))}
        except Exception as e: log('price error',type(e).__name__); px={}
        finally: R.sleep_between(2)
        for m,c in chunk:
            p=px.get(c['pool'])
            if p:
                r=p/c['price']-1; c.update(outcome='rug' if p<=c['price']*COLLAPSE else 'ok',how='price',ret=round(r,4),decided=now.isoformat()); done.append(m)
    for m,c in due:                                                   # never readable: leave it out of every record
        if not c.get('outcome') and now-dt.datetime.fromisoformat(c['at'])>=dt.timedelta(hours=GIVE_UP_HOURS):
            c.update(outcome='unknown',decided=now.isoformat())
    return done

def tally(s):
    """wallet -> {rugs, ok, coins:[(at, symbol, mint, outcome, pct)]}, over decided coins only."""
    w={}
    for m,c in s['coins'].items():
        if c.get('outcome') not in ('rug','ok'): continue
        for a,pct,*_ in c.get('wallets') or []:
            e=w.setdefault(a,{'rugs':0,'ok':0,'coins':[]})
            e['rugs' if c['outcome']=='rug' else 'ok']+=1; e['coins'].append((c['at'],c['symbol'],m,c['outcome'],R.num(pct)))
    for e in w.values():
        e['coins'].sort(reverse=True); n=e['rugs']+e['ok']; e['rate']=e['rugs']/n if n else 0; e['last']=e['coins'][0][0]
    return w

def tier(e):
    if e['rate']<MIN_RATE: return None
    return 'flagged' if e['rugs']>=MIN_RUGS else ('watch' if e['rugs']>=WATCH_RUGS else None)

def ranked(w, which):
    return sorted(((a,e) for a,e in w.items() if tier(e)==which),key=lambda x:(-x[1]['rugs'],-x[1]['rate'],x[1]['ok'],x[0]))

def coverage(s, now):
    cs=[c for c in s['coins'].values() if c.get('outcome') in ('rug','ok')]
    day=(now-dt.timedelta(hours=24)).isoformat()
    rugs=sum(1 for c in cs if c['outcome']=='rug')
    return {'coins':len(s['coins']),'decided':len(cs),'rugs':rugs,'survived':len(cs)-rugs,'rug_rate':round(rugs/len(cs),4) if cs else None,
            'pending':sum(1 for c in s['coins'].values() if not c.get('outcome')),
            'rugs_24h':sum(1 for c in cs if c['outcome']=='rug' and c['at']>=day),'decided_24h':sum(1 for c in cs if c['at']>=day)}

# --- Discord -------------------------------------------------------------------------------------------------------------------
FOOTER='Rug Intel · on-chain track records, not accusations · research only · not advice'

def record_text(e): return '**%d** collapsed · **%d** survived · **%d%%** collapse rate'%(e['rugs'],e['ok'],round(100*e['rate']))

def buttons(addr, mint=None):
    b=[{'type':2,'style':5,'label':'Wallet on Solscan','url':SOLSCAN%addr}]
    if mint: b.append({'type':2,'style':5,'label':'Latest coin on RugCheck','url':RUGCHECK%mint})
    return [{'type':1,'components':b}]

def flag_embed(addr, e, now):
    rows=['%s **$%s** · held %.1f%% · checked %s'%('🔴' if o=='rug' else '🟢',sym[:14],pct,ago(at,now)) for at,sym,m,o,pct in e['coins'][:8]]
    more=len(e['coins'])-8
    if more>0: rows.append('…and %d more'%more)
    return {'title':'🚩 Wallet flagged','color':RED,'url':SOLSCAN%addr,
            'description':'`%s`\nHeld a large share of **%d coins that collapsed** when our scanner checked them.'%(addr,e['rugs']),
            'fields':[{'name':'Track record','value':record_text(e),'inline':False},
                      {'name':'Coins it held at check time','value':'\n'.join(rows)[:1024],'inline':False},
                      {'name':'What this means','value':'Collapsed = drained to 10% or less of its price (or a 90%+ paper loss). '
                       'A repeat pattern fits a rug crew\'s helper wallet, but can also be a bot. Treat a coin it holds with extra caution.','inline':False}],
            'footer':{'text':FOOTER},'timestamp':now.isoformat()}

def row(i, addr, e, now):
    return '`%2d` [`%s`](%s) · %d/%d collapsed (%d%%) · last %s'%(i,short(addr),SOLSCAN%addr,e['rugs'],e['rugs']+e['ok'],round(100*e['rate']),ago(e['last'],now))

def board_payload(s, w, now):
    cov=coverage(s,now); fl=ranked(w,'flagged'); wa=ranked(w,'watch')
    cov_lines=['**%d** graduates tracked · **%d** decided · **%d** pending'%(cov['coins'],cov['decided'],cov['pending']),
               '**%d** collapsed · **%d** survived%s'%(cov['rugs'],cov['survived'],' · base collapse rate **%d%%**'%round(100*cov['rug_rate']) if cov['rug_rate'] is not None else ''),
               'Last 24h: **%d** collapsed of **%d** decided'%(cov['rugs_24h'],cov['decided_24h'])]
    fields=[{'name':'📡 Coverage','value':'\n'.join(cov_lines),'inline':False}]
    if fl:
        lines=[row(i+1,a,e,now) for i,(a,e) in enumerate(fl[:BOARD_ROWS])]
        if len(fl)>BOARD_ROWS: lines.append('…and %d more · tap **📋 See all** below'%(len(fl)-BOARD_ROWS))
        fields.append({'name':'🚩 Flagged wallets · %d'%len(fl),'value':'\n'.join(lines)[:1024],'inline':False})
    else:
        fields.append({'name':'🚩 Flagged wallets · 0','value':'None yet. A wallet is flagged after %d+ collapsed coins with a %d%%+ collapse rate. '
                       'The record builds from every graduate the radar checks.'%(MIN_RUGS,round(100*MIN_RATE)),'inline':False})
    if wa: fields.append({'name':'🔎 On watch · %d'%len(wa),'value':'\n'.join(row(i+1,a,e,now) for i,(a,e) in enumerate(wa[:WATCH_ROWS]))[:1024],'inline':False})
    fields.append({'name':'📘 Method','value':'Top wallets of each new Pump.fun graduate are recorded from RugCheck **when our scanner checks it**, '
                   'before any dump. 2h later the coin is marked collapsed (≤%d%% of its price left, or a 90%%+ paper loss) or survived. '
                   'Flagged = %d+ collapses at a %d%%+ rate; watch = 2. Pools, exchanges and programs are excluded.'%(round(100*COLLAPSE),MIN_RUGS,round(100*MIN_RATE)),'inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🛡️ Rug Intel · Wallet Watchlist','color':AMBER,
            'description':'Wallets that keep showing up in Solana meme coins that collapse. Check a coin\'s top holders against this list before you buy.',
            'fields':fields,'footer':{'text':FOOTER+' · updated hourly'},'timestamp':now.isoformat()}],
            'components':list_button(len(fl)+len(wa))}

def update_board(s, p, post=None, edit=None):
    if not HOOK: print('[no webhook] board:',json.dumps(p,ensure_ascii=False)[:400]); return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s['board']
    if b.get('id'):
        r=edit(b['id'],p)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(p)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

LIST_URL='https://github.com/WhiskeyGinger/meme-radar/blob/wallets-data/flagged.md'   # full list, rewritten every run

def list_button(n):
    return [{'type':1,'components':[{'type':2,'style':5,'label':'📋 See all %d wallets'%n,'url':LIST_URL}]}]

def names(syms):
    """'$JESUS ×7, $WARREN ×4' – repeats counted, most first."""
    c={}
    for x in syms: x=(x or '?').replace('|','')[:14]; c[x]=c.get(x,0)+1
    return ', '.join('$%s%s'%(k,' ×%d'%n if n>1 else '') for k,n in sorted(c.items(),key=lambda kv:-kv[1]))

def list_md(w, now):
    """Every flagged and watched wallet as a page (flagged.md on the wallets-data branch, opened by the board's button)."""
    fl=ranked(w,'flagged'); wa=ranked(w,'watch')
    def table(rows):
        out=['| # | Wallet | Collapsed | Rate | Last seen | Coins that collapsed |','|---:|---|---:|---:|---|---|']
        for i,(a,e) in enumerate(rows):
            coins=names(sym for _,sym,_,o,_ in e['coins'] if o=='rug')
            out.append('| %d | [`%s`](%s) | %d of %d | %d%% | %s | %s |'%(i+1,short(a),SOLSCAN%a,e['rugs'],e['rugs']+e['ok'],round(100*e['rate']),ago(e['last'],now),coins[:200] or '–'))
        return out
    md=['# 🛡️ Rug Intel · all wallets','',"Wallets that keep showing up in Solana meme coins that collapse. Tap a wallet to open it on Solscan. "
        'Updated %s UTC (every hour).'%now.strftime('%b %d, %H:%M'),'',
        '**%d flagged** (%d+ collapsed coins at a %d%%+ collapse rate) · **%d on watch** (2 collapses)'%(len(fl),MIN_RUGS,round(100*MIN_RATE),len(wa)),'',
        '## 🚩 Flagged · %d'%len(fl),'']+(table(fl) if fl else ['None yet.'])+['','## 🔎 On watch · %d'%len(wa),'']+(table(wa) if wa else ['None yet.'])+\
       ['','*Research only · not advice. A repeat pattern fits a rug crew\'s helper wallet, but can also be a bot.*','']
    return '\n'.join(md)

def flagged_export(s, w, now):
    """What the radar reads (flagged.json on the wallets-data branch)."""
    fl=ranked(w,'flagged'); wa=ranked(w,'watch')
    det=lambda e,t: {'tier':t,'rugs':e['rugs'],'ok':e['ok'],'rate':round(e['rate'],4),'last':e['last'],
                     'coins':[sym for _,sym,_,o,_ in e['coins'] if o=='rug'][:10]}
    return {'updated':now.isoformat(),'rule':'%d+ collapsed coins at a %d%%+ collapse rate'%(MIN_RUGS,round(100*MIN_RATE)),
            'flagged':[a for a,_ in fl],'watch':[a for a,_ in wa],                 # the /rugcheck bot reads both lists
            'detail':{**{a:det(e,'watch') for a,e in wa},**{a:det(e,'flagged') for a,e in fl}},'coverage':coverage(s,now)}

# --- run ----------------------------------------------------------------------------------------------------------------------
def run(s, radar, now, fetch=R.get, send=None, post=None, edit=None, log=print):
    send=send or (lambda p: R.deliver(HOOK,p) if HOOK else print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:400]) or True)
    new=ingest(s,radar); done=resolve(s,radar,now,fetch,log)
    w=tally(s); alerts=[]; n=len(ranked(w,'flagged'))+len(ranked(w,'watch'))
    for a,e in ranked(w,'flagged'):
        if a in s['flagged']: s['flagged'][a].update(rugs=e['rugs'],ok=e['ok']); continue
        if len(alerts)>=MAX_ALERTS: break                             # the rest are announced next run
        if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[flag_embed(a,e,now)],'components':buttons(a,e['coins'][0][2])+list_button(n)}):
            s['flagged'][a]={'at':now.isoformat(),'rugs':e['rugs'],'ok':e['ok']}; alerts.append(a)
    s['last_run']=now.isoformat()
    board=update_board(s,board_payload(s,w,now),post,edit)
    return {'new_coins':new,'decided':len(done),'flagged':len(ranked(w,'flagged')),'watch':len(ranked(w,'watch')),
            'alerts':[short(a) for a in alerts],'board':board,'coverage':coverage(s,now)}

def main():
    now=dt.datetime.now(dt.timezone.utc); s=load()
    out=run(s,load_radar(),now)
    save(s,now)
    Path('out').mkdir(exist_ok=True)
    Path('out/flagged.json').write_text(json.dumps(flagged_export(s,tally(s),now),indent=1))
    Path('out/flagged.md').write_text(list_md(tally(s),now))
    print(json.dumps(out),flush=True)

if __name__=='__main__': main()
