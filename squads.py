"""Squads: groups of wallets watched silently, on paper (added 2026-12-26, owner's ask).

A squad is a named group of public Pump.fun wallets. Their buys and sells are recorded and scored, and that is all: nothing is
posted to Discord, and squad trades never reach the smart-trades feed, call check, the copy bot or any scanner's score.
Kept apart from smart_feed.PINNED for that reason (everything pinned there posts and is copied by the copy bot's dry run).

One member is read every SQUAD_EVERY (30) seconds, in turn, so 31 wallets take about 15 minutes per round and add only ~2 RPC
calls a minute plus one per new transaction: the followed wallets keep their speed. Trades are recorded from the moment a
wallet is added; older ones are never counted. Results (squads.md) are published to the radar-data branch with the radar's
hourly hand-off. Only single-coin swaps paid in SOL, USDC or USDT on Solana are counted, from the one wallet shown on the
profile, so a member's other wallets, other chains and coins paired with another coin are not seen. Research only, not advice.
"""
import datetime as dt, os
import smart_feed as SF

EVERY=int(os.environ.get('SQUAD_EVERY_SECONDS','30') or 30)       # one member per this many seconds
ON=os.environ.get('SQUADS','on').lower()!='off'
MAX_READ=25                     # transactions read per member per visit; the rest wait for the next visit
KEEP_OPEN_DAYS=30               # a coin still held after this long leaves the open list (it is not scored)
BUY_HOURS=24                    # window for "coins several members bought"

# Main Solana wallet of each account, read from its public Pump.fun profile on 2026-12-26.
SQUADS={
    'BigTittyCabal':{
        '7XhGVpwYayvWeSiQncH6YKxJ9ApcBNSa4zpY5vWNSTj5':'Riku93',
        '5qNmAbegvHXSYXE5bCCoKAANSzvqfVbCqw4w2Qsfj7fh':'MoEthWhale',
        'AgsHaRFfXzRoPxpbAjMVcYiBemWshP8bT2iaKWpizUxT':'RareAtomFeast',
        '9VThvAJazqHVYyJpQ5WjNFuunVN8aDZaSFbiK7kSXHWZ':'BlueCash88',
        '6xKVpGqHuk1BRoM5iuC7tHbhop5RLH8V9YpYQ7Us8zMf':'Froachy',
        '5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij':'slingoor',
        '8S44tXttRvL35SjFCsvJJJM9j3ZbZbWCCDFYHDZjbnWp':'Rud2404',
        'DQMqCjCiRS8BAkZ2xrJ7QJPqUjoHnRDoPtcXMiEPtSus':'AestheticGoat',
        'GfwhXBxY7bcF8xaEYY3tMcyNLVD8eCrYJFet8h86kBEa':'izzyloses',
        'FRt9zu1bupehCad2zdHRUYg6QvKeTs9CJcBt2xStJKrS':'vMentaal',
        '9HJ7yTmCKBEt8hxvBiFQk7x9bWv4jjh3BMzPEcoXs9zW':'Ac_cum_ulater',
        'H3JEGJg1tMFy1TcKKnoAg8YvjzcnWCHpQCzSKeoSm8zr':'Shitcoinmaxi39',
        'cbV8HaCbmn8fg8AsqUAhexxf5o4Y74QZcyo5Ns3pEXr':'TryHard23',
        '6x4w7SNJSpoHDA3maeArC6dLAEoVRThkg2KvM1jh17x':'Carrot',
        '4BYjXY3RS1wKVo89g9rJQF76TWiwVxZBHRhdzCed563R':'The_Ginger',
        'EYdDGrzAVsu2YsBWk2WBEYcp9niTt5qvB42u9HK2L3Mv':'BgTheHonored',
        '9AuXdoT8drkWXZ6FKhjSes5GzuYhx4MfQD9bNYeUjUcr':'PressingProfits',
        'BH1NrkEwNAY6RLDAPbBrxwoJY8m6ASMCRsboFfvbsJ6C':'OutTheMuudd',
        'AekFAAby667DCcmG3yxpDbr3UHEAUbJdPmaBYRQ3Bzio':'AscendedOni',
        'GSjtBtRx6GVciZywxLvKA8L4DGQXj7Pe2hgmQhrxSwJn':'juandler',
        'HuSJyFDPyKWJsJHYtQYEAkZ9iQvtzimokeSWSc7vVFQj':'RoaringTitty',
        '3LrEa4MAjFEerTujDCigpcySuLh4pmCMqkDUXD9ZqfMg':'itsjustamilly',
        '14nmtvQfrbqSYYqN9cfUSAaixhQDdZrhVJzrLMobj66j':'stringbean5000',
        '3kYukWCDZGs1Qj7REdv77rNVw6XSCXY34DoUhXxfR5zS':'SleepyInwa',
        'Gk2x8gShyyajZF447PR9hZY2bNUpaKLx6NwpgWmBPQvq':'care2muchbear',
        '3PPRDSoTPoSZPotPCspkUdWoVDoPx9jHf4GrTyzqszMN':'sublick',
        '4cqJFXEkSmXAuQbeR1wNYCx5okzMTyJ6pS6haxXQpui7':'HankChinaski',
        'AWiaFdByAaVmTVszvFHqtJpzy4oZLowdVbykdLXc3qjF':'CJSuperUp',
        '4nHt4vaFLw2t9o8Nvp7S6uAn1fKn8Ry6SSYbWM5NQAUc':'powertrip',
        'Exiwik9eS8wwqRTu8EqRJ9gCDbshv4b7pMW6GFYRQ8wF':'stoopa',
        '5dRVhBXDi75sLKHF5LaGH1JHFroJQ9brTXL9LJBD6zk5':'Not_Lemmy',
    },
}

def members(): return [(sq,w,n) for sq,ws in SQUADS.items() for w,n in ws.items()]

def state(s):
    q=s.setdefault('squads',{})
    for k,v in (('last',{}),('since',{}),('tries',{}),('book',{}),('results',{}),('swaps',{}),('buys',[]),('next',0),('at',None)): q.setdefault(k,v)
    return q

def tick(s, now, call=None, price=None, log=print):
    """Read the next member's new transactions if one is due. Returns how many swaps were recorded. Never posts."""
    ms=members()
    if not ON or not ms: return 0
    q=state(s)
    if q['at'] and (now-dt.datetime.fromisoformat(q['at'])).total_seconds()<EVERY: return 0
    q['at']=now.isoformat(); _,w,name=ms[q['next']%len(ms)]; q['next']=(q['next']+1)%len(ms)
    prune(q,now); call=call or SF.rpc; last=q['last'].get(w)
    try: sigs=SF.recent_sigs(w,last,call)
    except Exception as e: log('squad rpc error',name,type(e).__name__); return 0
    if not sigs: return 0
    if last is None:                                                   # first look: start from now, never count old trades
        q['last'][w]=sigs[0]['signature']; q['since'][w]=now.isoformat(); return 0
    new=[]
    for x in sigs:
        if x['signature']==last: break
        new.append(x)
    price=SF.SOL_USD[0] if price is None else price; n=0
    for x in list(reversed(new))[:MAX_READ]:                           # oldest first; the rest are read on the next visit
        sig=x['signature']
        try: tx=call('getTransaction',[sig,{'encoding':'jsonParsed','maxSupportedTransactionVersion':0,'commitment':'confirmed'}])
        except Exception as e:
            if getattr(e,'code',None)==429: break                       # rate limited: carry on from here next visit
            tx=None
        if tx is None:
            t=q['tries'][sig]=q['tries'].get(sig,0)+1
            if t<SF.RETRIES: break
        q['tries'].pop(sig,None); q['last'][w]=sig
        try: sw=SF.swap(tx,w,price)
        except Exception: sw=None
        if not sw: continue
        side,mint,sol,toks=sw; at=dt.datetime.fromtimestamp(x.get('blockTime') or now.timestamp(),dt.timezone.utc).isoformat()
        SF.book(q,w,side,mint,sol,toks,at); q['swaps'][w]=q['swaps'].get(w,0)+1; n+=1
        if side=='BUY': q['buys'].append([at,w,mint])
    return n

def prune(q, now):
    ws={w for _,w,_ in members()}; cut=(now-dt.timedelta(hours=BUY_HOURS)).isoformat(); old=(now-dt.timedelta(days=KEEP_OPEN_DAYS)).isoformat()
    q['buys']=[b for b in q['buys'] if b[0]>=cut and b[1] in ws]
    for k in ('last','since','book','results','swaps'): q[k]={w:v for w,v in q[k].items() if w in ws}
    q['book']={w:{m:p for m,p in b.items() if p['opened']>=old} for w,b in q['book'].items()}

def shared(q, squad):
    """[(mint, [names])] for coins that 2+ members of the squad bought in the last BUY_HOURS, most members first."""
    ws=SQUADS[squad]; c={}
    for _,w,m in q['buys']:
        if w in ws: c.setdefault(m,set()).add(ws[w])
    return sorted(((m,sorted(n)) for m,n in c.items() if len(n)>1),key=lambda x:(-len(x[1]),x[0]))

def page(s, now):
    """squads.md on the radar-data branch: every squad's paper record."""
    q=state(s); prune(q,now); md=['# Squads · watch only','','Recorded on paper. Nothing here posts to Discord or changes a scanner. Updated %s UTC.'%now.strftime('%b %d, %H:%M'),'']
    for sq,ws in SQUADS.items():
        rows=sorted(((SF.results(q,w),n,w) for w,n in ws.items()),key=lambda r:(r[0]['closed']>0,r[0]['pnl']),reverse=True)
        closed=sum(r['closed'] for r,_,_ in rows); wins=sum(r['wins'] for r,_,_ in rows)
        md+=['## %s · %d wallets'%(sq,len(ws)),'','**%d** being read · **%d** swaps seen · **%d** finished trades%s · **%+.2f SOL**'%(
                 sum(1 for w in ws if w in q['last']),sum(q['swaps'].get(w,0) for w in ws),closed,
                 ' · **%.0f%%** won'%(100*wins/closed) if closed else '',sum(r['pnl'] for r,_,_ in rows)),'',
             '| Member | Wallet | Swaps | Finished | Won | Profit (SOL) | Open |','|---|---|---:|---:|---:|---:|---:|']
        md+=['| %s | [`%s`](%s) | %d | %d | %s | %s | %d |'%(n.replace('_','\\_'),SF.short(w),SF.SOLSCAN%w,q['swaps'].get(w,0),r['closed'],
             '%.0f%%'%(100*r['wins']/r['closed']) if r['closed'] else '–','%+.2f'%r['pnl'] if r['closed'] else '–',r['open']) for r,n,w in rows]
        sh=shared(q,sq); md+=['','### Bought by 2 or more members, last %dh'%BUY_HOURS,'']
        md+=['- [`%s`](%s) · %d members: %s'%(m,SF.DEX%m,len(ns),', '.join(x.replace('_','\\_') for x in ns)) for m,ns in sh[:25]] or ['None yet.']
        md+=['']
    return '\n'.join(md+['A trade is finished once the wallet has sold nearly all of a coin it bought while being watched. Members of a squad can push '
                         'the same coin together, so several of them buying is not independent proof. Research only, not advice.',''])
