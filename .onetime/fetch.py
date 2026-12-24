"""One-time, data only: 1-minute candles WITH volume for the coins of the Fib backtest. Posts nothing, trades nothing."""
import json,time,urllib.request,urllib.error
U='https://api.geckoterminal.com/api/v2/networks/solana/pools/%s/ohlcv/minute?aggregate=1&limit=1000&currency=usd&token=%s&before_timestamp=%d'
out={};bad={}
for m,pool,t in json.load(open('.onetime/want.json')):
    for a in range(6):
        try:
            q=urllib.request.Request(U%(pool,m,t+8*3600),headers={'Accept':'application/json','User-Agent':'OddsAndEnds-Research/1.0'})
            r=json.load(urllib.request.urlopen(q,timeout=25))['data']['attributes']['ohlcv_list'];out[m]=[x for x in sorted(r) if x[0]>=t-6*3600]
            bad.pop(m,None);break
        except urllib.error.HTTPError as e:
            bad[m]=e.code
            if e.code!=429:break
            time.sleep(20+15*a)
        except Exception as e: bad[m]=type(e).__name__;time.sleep(5)
    time.sleep(3)
json.dump(out,open('vol.json','w'),separators=(',',':'));print('got',len(out),'bars',sum(map(len,out.values())),'failed',bad)
