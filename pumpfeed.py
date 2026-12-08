"""📰 Pump feed: the posts (comments and replies) that the followed callers make on Pump.fun (added 2026-12-08).

Every FEED_EVERY seconds it reads each followed caller's posts (the 📌 hand-picked, 🎓 graduated and 🤖 auto callers in
smart_feed.pinned()) from Pump.fun's own (unofficial) endpoint, POSTS_URL, and posts the new ones to the private
#📰┃pump-feed channel (DISCORD_PUMP_FEED_WEBHOOK; without it nothing here runs): who posted, what they wrote, the coin it
was on (chart link) and any picture. The first look at a caller only records where to start, so old posts are never posted.
The reply JSON is read defensively (any object with text and an id or time); if Pump.fun refuses (it may want a login for
this), the run log says 'pump feed: <status>' and nothing else breaks. No Pump.fun login is used or stored.
Read-only. Research only, not advice.
"""
import datetime as dt, json, os, re, urllib.error

HOOK=os.environ.get('DISCORD_PUMP_FEED_WEBHOOK','').strip()
FEED_EVERY=int(os.environ.get('PUMP_FEED_EVERY_SECONDS','300') or 300)
POSTS_URL=os.environ.get('PUMP_POSTS_URL') or 'https://frontend-api-v3.pump.fun/replies/user-replies/{w}?limit=20&offset=0'
MAX_PER_LOOK=5                                  # new posts per caller per look (a burst beyond that is counted, not posted)
WHO={'username':'Odds & Ends · Pump Feed','avatar_url':'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/main/brand/smart-money.png'}
BLUE=0x5B8DEF
PUMP='https://pump.fun/coin/%s'; PROFILE='https://pump.fun/profile/%s'
MINT=re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')
TEXT_KEYS=('text','content','message','body')
ID_KEYS=('id','reply_id','replyId','_id','signature')
TIME_KEYS=('timestamp','created_at','createdAt','time')
IMG_KEYS=('file_uri','image_uri','imageUri','image','file')

def _iso(v):
    try:
        if isinstance(v,(int,float)) or (isinstance(v,str) and v.isdigit()):
            v=float(v); v=v/1000 if v>1e11 else v
            return dt.datetime.fromtimestamp(v,dt.timezone.utc).isoformat()
        return dt.datetime.fromisoformat(str(v).replace('Z','+00:00')).astimezone(dt.timezone.utc).isoformat()
    except (ValueError,TypeError,OverflowError,OSError): return None

def find_posts(data):
    """[{'id','text','at','mint','img'}] newest first, from any reply JSON."""
    out=[]; seen=set()
    def walk(o):
        if isinstance(o,dict):
            text=next((o[k] for k in TEXT_KEYS if isinstance(o.get(k),str) and o[k].strip()),None)
            at=next((_iso(o[k]) for k in TIME_KEYS if o.get(k) not in (None,'')),None)
            pid=next((str(o[k]) for k in ID_KEYS if o.get(k) not in (None,'')),None)
            if text is not None and (pid or at):
                key=pid or '%s|%s'%(at,text[:40])
                if key not in seen:
                    seen.add(key)
                    mint=o.get('mint') if isinstance(o.get('mint'),str) and MINT.match(o['mint']) else None
                    img=next((o[k] for k in IMG_KEYS if isinstance(o.get(k),str) and o[k].startswith('http')),None)
                    out.append({'id':key,'text':text.strip(),'at':at,'mint':mint,'img':img})
                return
            for v in o.values(): walk(v)
        elif isinstance(o,list):
            for v in o: walk(v)
    walk(data)
    return sorted(out,key=lambda p: p['at'] or '',reverse=True)

def embed(name, w, p, symbol=None, tag='📌'):
    e={'author':{'name':'%s %s'%(tag,name),'url':PROFILE%w},'description':p['text'][:1800],'color':BLUE,
       'footer':{'text':'Pump Feed · posted on Pump.fun · research only, not advice'}}
    if p['at']: e['timestamp']=p['at']
    if p['mint']: e['fields']=[{'name':'On coin','value':'[$%s](%s) · `%s`'%((symbol or p['mint'][:4]+'…')[:20],PUMP%p['mint'],p['mint']),'inline':False}]
    if p['img']: e['image']={'url':p['img']}
    return e

def tick(s, now, followed, fetch, send, symbol_of=lambda m: None, tag_of=lambda w: '📌', log=print):
    """One look at every followed caller's posts. s['pumpfeed'] = {'seen': {wallet: [post ids]}, 'at': last look}."""
    f=s.setdefault('pumpfeed',{'seen':{},'at':None}); sent=0
    if f.get('at') and (now-dt.datetime.fromisoformat(f['at'])).total_seconds()<FEED_EVERY: return 0
    f['at']=now.isoformat(); errors={}
    f['seen']={w:v for w,v in f['seen'].items() if w in followed}                   # callers no longer followed are dropped
    for w,name in followed.items():
        try: posts=find_posts(fetch(POSTS_URL.format(w=w)))
        except urllib.error.HTTPError as e: errors[e.code]=errors.get(e.code,0)+1; continue
        except Exception as e: errors[type(e).__name__]=errors.get(type(e).__name__,0)+1; continue
        seen=f['seen'].get(w)
        if seen is None: f['seen'][w]=[p['id'] for p in posts][:50]; continue          # first look: record, never post old posts
        new=[p for p in posts if p['id'] not in seen]
        for p in reversed(new[:MAX_PER_LOOK]):                                         # oldest first
            sym=None
            if p['mint']:
                try: sym=symbol_of(p['mint'])
                except Exception: sym=None
            if send({**WHO,'allowed_mentions':{'parse':[]},'embeds':[embed(name,w,p,sym,tag_of(w))]}): sent+=1
        if len(new)>MAX_PER_LOOK: log('pump feed: %s made %d posts since the last look; posted %d'%(name,len(new),MAX_PER_LOOK))
        f['seen'][w]=([p['id'] for p in new]+seen)[:50]
    if errors: log('pump feed: %s'%', '.join('%s x%d'%(k,v) for k,v in errors.items()))
    return sent
