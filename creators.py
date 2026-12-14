"""🏅 Proven creators: wallets that launch Solana meme coins which keep doing well. The opposite of the serial-creator filter.

Rug crews launch every coin from a fresh wallet, so most creators have no history. The ones worth knowing launch again and
again from the same wallet (Pump.fun pays creators a share of trading fees, which rewards building a name). Data, all free:
  * the 🎓 Graduates scanner (radar.py) saves every deep-checked graduate's creator and the creator's other coins from
    RugCheck's creatorTokens (wallet_obs in radar.json on the radar-data branch);
  * HISTORY: each creator's other coins are looked up on GeckoTerminal (one call per up to 30 coins, again after
    RECHECK_DAYS): a coin worth HIT_MCAP ($1M)+ now is a 🟢 hit, one under DEAD_MCAP ($20K) or gone is ⚫ dead. Today's
    value is a floor on how well a coin did (a coin that peaked and faded counts as less than it was);
  * OURS: every graduate we checked is followed for 24 h the same way 🧠 Smart Money does (2x = ran, ≤10% left = collapsed).
A creator is 🏅 PROVEN at MIN_HITS (2)+ good coins (hits + our runners) with a hit rate of MIN_RATE (20%)+ and fewer than
MAX_DEAD_RATE (80%) dead, and 🚩 FLAGGED at 3+ coins with no good one and 80%+ dead or collapsed.

Posts (own private channel, DISCORD_CREATORS_WEBHOOK; nothing is posted without it): 🏅 a card when a creator becomes
proven, 🔔 a card when a proven creator's coin graduates (as the radar checks it), and one board edited in place.
creators.json (smart-data branch) lists them; the radar reads it and opens a silent practice trade (strategy 'creator')
on safe graduates from proven creators, so the idea is paper-tested before it changes any alert.
On-chain track records only; nothing here tries to find out who is behind a wallet. Research only, not advice.
"""
import datetime as dt, json, os
from pathlib import Path
import radar as R, smart as S

STATE_PATH=Path(os.environ.get('CREATORS_STATE_PATH','.state/creators-record.json'))
HOOK=os.environ.get('DISCORD_CREATORS_WEBHOOK','').strip()            # own channel only: no fallback
NAME='Proven Creators'
WHO={'username':'Odds & Ends · %s'%NAME,'avatar_url':S.WHO['avatar_url']}
GOLD=0xF2C230; BLUE=0x3B82F6

HIT_MCAP=float(os.environ.get('CREATORS_HIT_MCAP','') or 1_000_000)
DEAD_MCAP=float(os.environ.get('CREATORS_DEAD_MCAP','') or 20_000)
MIN_HITS=2; MIN_RATE=0.20; MAX_DEAD_RATE=0.80; FLAG_MIN=3
RECHECK_DAYS=7; LOOKUPS=20                     # creators whose history is (re)looked up per run, one GeckoTerminal call each
MAX_ALERTS=3; BOARD_ROWS=12; KEEP_DAYS=90
SOLSCAN=S.SOLSCAN; POOL=S.POOL; RUGCHECK=S.RUGCHECK

def short(a): return S.short(a)
def usd(x): return R.usd(x) if x else '$0'

def load(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('coins',{}),('creators',{}),('proven',{}),('alerted',{}),('board',{})): s.setdefault(k,v)
    return s

def save(s, now, path=STATE_PATH):
    keep=(now-dt.timedelta(days=KEEP_DAYS)).isoformat()
    s['coins']={k:v for k,v in s['coins'].items() if v['at']>=keep}
    s['alerted']={k:v for k,v in s['alerted'].items() if v>=keep}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,default=str))

def ingest(s, radar):
    """Graduates the radar checked that name a creator. Returns the mints new this run."""
    new=[]
    for m,o in (radar.get('wallet_obs') or {}).items():
        cr=o.get('creator')
        if not cr or m in s['coins'] or not o.get('price') or not o.get('pool'): continue
        s['coins'][m]={'symbol':o.get('symbol') or '?','pool':o['pool'],'at':o['at'],'price':o['price'],'peak':o['price'],'last':o['price'],
                       'passed':bool(o.get('ok')),'creator':cr,'outcome':None}
        c=s['creators'].setdefault(cr,{'seen':o['at'],'others':{}})
        for mint,mc in o.get('creator_coins') or []:
            if mint!=m: c['others'].setdefault(mint,mc)
        new.append(m)
    return new

def lookup_history(s, now, fetch=R.get, log=print, limit=LOOKUPS):
    """Today's market cap of each creator's other coins (GeckoTerminal tokens/multi, 30 per call). Returns creators looked up."""
    due=[]
    for cr,c in s['creators'].items():
        if not c['others']: continue
        last=c.get('history_at')
        if last and (now-dt.datetime.fromisoformat(last)).days<RECHECK_DAYS: continue
        due.append(cr)
    due.sort(key=lambda cr:(s['creators'][cr].get('history_at') or '',cr))
    done=[]
    for cr in due[:limit]:
        c=s['creators'][cr]; mints=list(c['others'])[:30]
        try: rows=fetch(R.GT+'tokens/multi/'+','.join(mints)).get('data') or []
        except Exception as e: log('creator history error',type(e).__name__); continue
        finally: R.sleep_between(2)
        caps={}
        for d in rows:
            a=d.get('attributes') or {}
            caps[a.get('address')]=R.num(a.get('market_cap_usd')) or R.num(a.get('fdv_usd'))
        for m in mints:
            v=caps.get(m)
            if v is None: v=R.num(c['others'].get(m)) or 0.0            # not on GeckoTerminal: RugCheck's figure, else dead
            c['others'][m]=round(v,2)
        c['history_at']=now.isoformat(); done.append(cr)
    return done

def follow(s, now, fetch=R.get, log=print, radar=None):
    return S.follow(s,now,fetch,log,radar)                                   # same 24 h rule as 🧠 Smart Money: 2x ran, ≤10% collapsed

def tally(s):
    """creator -> record over their other coins (history) and the graduates we followed (ours)."""
    out={}
    ours={}
    for m,c in s['coins'].items():
        if c.get('outcome') in ('win','rug','flat'): ours.setdefault(c['creator'],[]).append((m,c))
    for cr,c in s['creators'].items():
        hist=c['others'] if c.get('history_at') else {}
        hits=sum(1 for v in hist.values() if v and v>=HIT_MCAP); dead=sum(1 for v in hist.values() if not v or v<DEAD_MCAP)
        own=ours.get(cr,[]); runs=sum(1 for _,x in own if x['outcome']=='win'); rugs=sum(1 for _,x in own if x['outcome']=='rug')
        n=len(hist)+len(own)
        if not n: continue
        good=hits+runs; bad=dead+rugs
        out[cr]={'coins':n,'hits':hits,'dead':dead,'runs':runs,'rugs':rugs,'good':good,'bad':bad,
                 'rate':good/n,'bad_rate':bad/n,'best':max(hist.values(),default=0) or 0,
                 'ours':[(x['at'],x['symbol'],m,x['outcome'],round(x['peak']/x['price'],2)) for m,x in sorted(own,key=lambda o:o[1]['at'],reverse=True)],
                 'seen':c['seen']}
    return out

def tier(e):
    if e['good']>=MIN_HITS and e['rate']>=MIN_RATE and e['bad_rate']<MAX_DEAD_RATE: return 'proven'
    if e['coins']>=FLAG_MIN and e['good']==0 and e['bad_rate']>=MAX_DEAD_RATE: return 'flagged'
    return None

def ranked(t, which):
    return sorted(((cr,e) for cr,e in t.items() if tier(e)==which),key=lambda x:(-x[1]['good'],-x[1]['rate'],-x[1]['best'],x[0]))

def record_text(e):
    bits=['**%d** of %d coins did well'%(e['good'],e['coins'])]
    if e['hits']: bits.append('%d worth %s+ now'%(e['hits'],usd(HIT_MCAP)))
    if e['runs']: bits.append('%d ran 2x after we saw it'%e['runs'])
    if e['best']: bits.append('best %s'%usd(e['best']))
    bits.append('**%d%%** dead or collapsed'%round(100*e['bad_rate']))
    return ' · '.join(bits)

def creator_embed(cr, e, now):
    return {'title':'🏅 New proven creator','color':GOLD,'url':SOLSCAN%cr,
            'description':'`%s`\nLaunches coins that keep doing well, from the same wallet.'%cr,
            'fields':[{'name':'Track record','value':record_text(e),'inline':False},
                      {'name':'What this means','value':'Past coins don\'t promise the next one, and a coin that peaked and faded counts '
                       'for less here than it was. When this creator\'s next coin graduates, you\'ll see a 🔔 card here.','inline':False}],
            'footer':{'text':'Proven Creators · on-chain track record · research only · not advice'},'timestamp':now.isoformat()}

def coin_embed(m, c, e, now):
    return {'title':'🔔 Proven creator\'s coin: $%s'%c['symbol'][:20],'color':BLUE,'url':POOL%c['pool'],
            'description':'Just graduated from Pump.fun. Its creator [`%s`](%s) is on the 🏅 proven list.'%(short(c['creator']),SOLSCAN%c['creator']),
            'fields':[{'name':'Creator\'s record','value':record_text(e),'inline':False},
                      {'name':'Safety check','value':'✅ passed the radar\'s rug checks: a $10 practice trade was opened' if c.get('passed')
                       else '⚠️ did **not** pass the radar\'s rug checks: no practice trade','inline':False},
                      {'name':'Price at check','value':'$%.8g'%c['price'],'inline':True}],
            'footer':{'text':'Proven Creators · practice test · not a buy signal · not advice'},'timestamp':now.isoformat()}

def board_payload(s, t, now, radar=None):
    pr=ranked(t,'proven'); fl=ranked(t,'flagged')
    looked=sum(1 for c in s['creators'].values() if c.get('history_at'))
    fields=[{'name':'📡 Coverage','value':'**%d** creators seen · **%d** with a history checked · **%d** graduates followed (%d decided)'%(
        len(s['creators']),looked,len(s['coins']),sum(1 for c in s['coins'].values() if c.get('outcome'))),'inline':False}]
    if pr:
        rows=['`%2d` [`%s`](%s) · %d/%d good · best %s · %d%% dead'%(i+1,short(cr),SOLSCAN%cr,e['good'],e['coins'],usd(e['best']),round(100*e['bad_rate']))
              for i,(cr,e) in enumerate(pr[:BOARD_ROWS])]
        fields.append({'name':'🏅 Proven creators · %d'%len(pr),'value':'\n'.join(rows)[:1024],'inline':False})
    else:
        fields.append({'name':'🏅 Proven creators · 0','value':'None yet. Most creators launch from fresh wallets, so this list grows slowly: '
                       'give it 2–4 weeks.','inline':False})
    fields.append({'name':'🚩 Flagged creators · %d'%len(fl),'value':'3+ coins, none did well, %d%%+ dead or collapsed.'%round(100*MAX_DEAD_RATE),'inline':False})
    pt=[x for x in (radar or {}).get('trades') or [] if R.strategy_of(x)=='creator']
    if pt:
        b=R.scoreboard({'trades':pt},practice=True,strategy='creator')
        fields.append({'name':'🧪 Practice trades','value':'%d trades · %d–%d · avg %s per trade'%(b['trades'],b['wins'],b['losses'],
                       '—' if b['avg_return'] is None else '%+.1f%%'%(100*b['avg_return'])),'inline':False})
    fields.append({'name':'📘 Method','value':'Proven = %d+ coins that did well (worth %s+ now, or ran 2x within 24 h of graduating) at a %d%%+ hit rate, '
                   'under %d%% dead. History comes from RugCheck\'s list of the creator\'s coins; today\'s value is a floor on how they did.'%(
                   MIN_HITS,usd(HIT_MCAP),round(100*MIN_RATE),round(100*MAX_DEAD_RATE)),'inline':False})
    return {**WHO,'allowed_mentions':{'parse':[]},'embeds':[{'title':'🏅 Proven Creators · Leaderboard','color':GOLD,
            'description':'Meme coin creators whose coins keep doing well. Practice test: nothing here is a pick.',
            'fields':fields,'footer':{'text':'Proven Creators · research only · not advice · updated hourly'},'timestamp':now.isoformat()}],
            'components':with_list([],len(pr)+len(fl))}

LIST_URL='https://github.com/WhiskeyGinger/meme-radar/blob/smart-data/creators.md'   # full list, rewritten every run

def list_button(n):
    return {'type':2,'style':5,'label':'📋 See all %d creators'%n,'url':LIST_URL}

def with_list(rows, n):
    """Add the 📋 full-list button to a message's first button row (or a new row), so every post can open the list."""
    rows=[dict(r,components=list(r['components'])) for r in rows or []]
    if rows and len(rows[0]['components'])<5: rows[0]['components'].append(list_button(n))
    else: rows.append({'type':1,'components':[list_button(n)]})
    return rows

def list_md(t, now):
    """Every proven and flagged creator as a page (creators.md on the smart-data branch, opened by the 📋 button)."""
    pr=ranked(t,'proven'); fl=ranked(t,'flagged')
    def table(rows):
        out=['| # | Creator | Did well | Worth %s+ now | Ran 2x after we saw it | Best | Dead or collapsed |'%usd(HIT_MCAP),'|---:|---|---:|---:|---:|---:|---:|']
        for i,(cr,e) in enumerate(rows):
            out.append('| %d | [`%s`](%s) | %d of %d | %d | %d | %s | %d%% |'%(i+1,short(cr),SOLSCAN%cr,e['good'],e['coins'],e['hits'],e['runs'],
                       usd(e['best']) if e['best'] else '–',round(100*e['bad_rate'])))
        return out
    md=['# 🏅 Proven Creators · all creators','','Meme coin creators whose coins keep doing well (proven), and creators whose coins keep dying (flagged). '
        'Tap a creator to open it on Solscan. Updated %s UTC (every hour).'%now.strftime('%b %d, %H:%M'),'',
        '**%d proven** (%d+ coins that did well at a %d%%+ hit rate, under %d%% dead) · **%d flagged** (%d+ coins, none did well, %d%%+ dead)'%(
        len(pr),MIN_HITS,round(100*MIN_RATE),round(100*MAX_DEAD_RATE),len(fl),FLAG_MIN,round(100*MAX_DEAD_RATE)),'',
        '## 🏅 Proven · %d'%len(pr),'']+(table(pr) if pr else ['None yet.'])+['','## 🚩 Flagged · %d'%len(fl),'']+(table(fl) if fl else ['None yet.'])+\
       ['','*Research only · not advice. A creator\'s past coins don\'t promise anything about the next one.*','']
    return '\n'.join(md)

def update_board(s, p, post=None, edit=None):
    if not HOOK: print('[no webhook] creators board:',json.dumps(p,ensure_ascii=False)[:300]); return 'no_webhook'
    post=post or (lambda p: R.post_message(HOOK,p)); edit=edit or (lambda mid,p: R.edit_message(HOOK,mid,p))
    b=s['board']
    if b.get('id'):
        r=edit(b['id'],p)
        if r is True: return 'edited'
        if r!='missing': return 'edit_failed'
    mid=post(p)
    if mid: b['id']=mid; return 'posted'
    return 'post_failed'

def export(s, t, now):
    pr=ranked(t,'proven'); fl=ranked(t,'flagged')
    det=lambda e: {k:e[k] for k in ('coins','good','hits','runs','dead','rugs','best')}|{'rate':round(e['rate'],4)}
    return {'updated':now.isoformat(),'rule':'%d+ good coins at a %d%%+ hit rate, under %d%% dead'%(MIN_HITS,round(100*MIN_RATE),round(100*MAX_DEAD_RATE)),
            'proven':[cr for cr,_ in pr],'flagged':[cr for cr,_ in fl],'detail':{cr:det(e) for cr,e in pr+fl},
            'coverage':{'creators':len(s['creators']),'history_checked':sum(1 for c in s['creators'].values() if c.get('history_at')),'coins':len(s['coins'])}}

def run(s, radar, now, fetch=R.get, send=None, post=None, edit=None, log=print):
    send=send or (lambda p: R.deliver(HOOK,p) if HOOK else print('[no webhook] would post:',json.dumps(p,ensure_ascii=False)[:300]) or True)
    new=ingest(s,radar); looked=lookup_history(s,now,fetch,log); done=follow(s,now,fetch,log,radar)
    t=tally(s); pr=ranked(t,'proven'); proven=dict(pr); new_proven=[]; n=len(pr)+len(ranked(t,'flagged'))
    for cr,e in pr:
        if cr in s['proven']: s['proven'][cr].update(good=e['good'],coins=e['coins']); continue
        if len(new_proven)>=MAX_ALERTS: break
        if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[creator_embed(cr,e,now)],
                 'components':with_list([{'type':1,'components':[{'type':2,'style':5,'label':'Creator on Solscan','url':SOLSCAN%cr}]}],n)}):
            s['proven'][cr]={'at':now.isoformat(),'good':e['good'],'coins':e['coins']}; new_proven.append(cr)
    coin_alerts=[]
    for m in sorted(new,key=lambda m: s['coins'][m]['at']):
        c=s['coins'][m]
        if c['creator'] not in proven or m in s['alerted'] or S.hours_since(c['at'],now)>2 or len(coin_alerts)>=MAX_ALERTS: continue
        if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[coin_embed(m,c,proven[c['creator']],now)],'components':with_list(S.coin_buttons(m,c),n)}):
            s['alerted'][m]=now.isoformat(); coin_alerts.append(c['symbol'])
    s['last_run']=now.isoformat()
    board=update_board(s,board_payload(s,t,now,radar),post,edit)
    return {'new_coins':len(new),'histories':len(looked),'decided':len(done),'proven':len(pr),'flagged':len(ranked(t,'flagged')),
            'new_proven':[short(c) for c in new_proven],'coin_alerts':coin_alerts,'board':board}

def main():
    now=dt.datetime.now(dt.timezone.utc); s=load()
    out=run(s,S.load_json(S.RADAR_PATH),now)
    save(s,now)
    Path('out').mkdir(exist_ok=True)
    Path('out/creators.json').write_text(json.dumps(export(s,tally(s),now),indent=1))
    Path('out/creators.md').write_text(list_md(tally(s),now))
    Path('out/creators-record.json').write_text(json.dumps(s,default=str))
    print(json.dumps(out),flush=True)

if __name__=='__main__': main()
