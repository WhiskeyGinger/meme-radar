"""Temporary read-only probe (delete after use): find the address Pump.fun's Feed uses. No login, posts nothing."""
import re, urllib.request, urllib.error
H={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36',
   'Accept':'*/*','Origin':'https://pump.fun','Referer':'https://pump.fun/'}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()[:300]
    except Exception as e: return type(e).__name__, b''
paths=set(); hosts=set()
W='69z4qTgQ5DBRTJvnQzx2h8jZhNsv5UgADotEwwKUm2JS'
for page in ['https://pump.fun/','https://pump.fun/feed','https://pump.fun/profile/'+W]:
    st,b=get(page); print('PAGE',page,st,len(b)); html=b.decode('utf8','ignore')
    for js in set(re.findall(r'(/_next/static/[^"\'\s\\]+\.js)',html)):
        s,jb=get('https://pump.fun'+js); t=jb.decode('utf8','ignore')
        hosts.update(re.findall(r'https://[a-z0-9\-]+\.pump\.fun',t))
        for m in re.findall(r'["`\'](/[a-zA-Z0-9_\-/${}.]*(?:feed|post|timeline|repl|callout|social)[a-zA-Z0-9_\-/${}.?=&]*)["`\']',t,re.I): paths.add(m)
print('HOSTS',sorted(hosts))
print('PATHS')
for p in sorted(paths): print('  ',p)
for h in sorted(hosts|{'https://frontend-api-v3.pump.fun','https://advanced-api-v2.pump.fun'}):
    for p in ['/replies/user-replies/%s?limit=5&offset=0','/timeline/%s','/posts/user/%s?limit=5','/feed/user/%s?limit=5',
              '/callout/list/%s?limit=5&sortBy=createdAt&sortOrder=desc','/callouts/user/%s?limit=5','/users/%s',
              '/feed?limit=5','/posts?limit=5','/callout/leaderboard?limit=5']:
        u=h+(p%W if '%s' in p else p); st,b=get(u); print('TRY',st,u,b[:160])
