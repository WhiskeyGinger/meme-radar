import unittest, datetime as dt, tempfile
from pathlib import Path
import radar as R, smart as S
from test_wallets import gt

NOW=dt.datetime(2026,12,5,18,0,tzinfo=dt.timezone.utc)
def iso(h): return (NOW-dt.timedelta(hours=h)).isoformat()
def obs(sym, pool, h, wallets, price=1.0): return {'symbol':sym,'pool':pool,'at':iso(h),'price':price,'liq':20000,'ok':True,'wallets':wallets}

class SmartMoney(unittest.TestCase):
    def setUp(self):
        old=R.sleep_between; R.sleep_between=lambda s: None; self.addCleanup(setattr,R,'sleep_between',old)
        old=S.HOOK; S.HOOK='https://discord.test/hook'; self.addCleanup(setattr,S,'HOOK',old)
        for k,v in (('MIN_WINS',3),('WATCH_WINS',2)): old=getattr(S,k); setattr(S,k,v); self.addCleanup(setattr,S,k,old)   # v1 thresholds keep these tests small
    def state(self): return S.load(Path(tempfile.mkdtemp(),'s.json'))
    def go(self, s, radar, prices, now=NOW, flagged=frozenset()):
        sent=[]
        out=S.run(s,radar,now,flagged,fetch=lambda u: gt(prices),send=lambda p: sent.append(p) or True,
                  post=lambda p: 'MID',edit=lambda mid,p: True,log=lambda *a: None,
                  rpc=lambda *a: [],pnl=lambda a: None,summary=getattr(self,'summary',None))
        return out,sent

    def test_runner_decided_as_soon_as_it_doubles(self):
        s=self.state()
        self.go(s,{'wallet_obs':{'M1':obs('A','P1',2,[['W',1.0,False]])}},{'P1':2.5})
        self.assertEqual(s['coins']['M1']['outcome'],'win')

    def test_window_end_collapsed_or_flat(self):
        s=self.state()
        o={'M1':obs('A','P1',25,[['W',1.0,False]]),'M2':obs('B','P2',25,[['W',1.0,False]]),'M3':obs('C','P3',3,[['W',1.0,False]])}
        self.go(s,{'wallet_obs':o},{'P1':0.05,'P2':1.3,'P3':1.2})
        self.assertEqual([s['coins'][m]['outcome'] for m in ('M1','M2','M3')],['rug','flat',None])

    def test_peak_kept_between_runs(self):
        s=self.state(); r={'wallet_obs':{'M1':obs('A','P1',2,[['W',1.0,False]])}}
        self.go(s,r,{'P1':1.8}); self.go(s,r,{'P1':1.1},NOW+dt.timedelta(hours=1))
        self.assertEqual(s['coins']['M1']['peak'],1.8); self.assertIsNone(s['coins']['M1']['outcome'])

    def test_smart_wallet_card_then_coin_alert_once(self):
        s=self.state()
        o={'M%d'%i:obs('RUN%d'%i,'P%d'%i,5,[['SMART',2.0,False],['BOT',1.0,False]]) for i in range(3)}
        o.update({'MF%d'%i:obs('MEH%d'%i,'PF%d'%i,30,[['BOT',1.0,False]]) for i in range(10)})
        prices={**{'P%d'%i:3.0 for i in range(3)},**{'PF%d'%i:0.9 for i in range(10)}}
        out,sent=self.go(s,{'wallet_obs':o},prices)
        self.assertEqual(out['smart'],1); self.assertEqual(len(sent),1)
        self.assertEqual(sent[0]['embeds'][0]['title'],'🧠 New smart wallet')
        o['MNEW']=obs('NEXT','PN',0.5,[['SMART',1.5,False]])
        out,sent=self.go(s,{'wallet_obs':o},{**prices,'PN':1.0},NOW+dt.timedelta(minutes=30))
        self.assertEqual(out['coin_alerts'],['NEXT']); self.assertIn('Smart money in $NEXT',sent[0]['embeds'][0]['title'])
        out,sent=self.go(s,{'wallet_obs':o},{**prices,'PN':1.0},NOW+dt.timedelta(hours=1))
        self.assertEqual(sent,[])                                    # no repeat card, no repeat coin alert

    def test_bots_and_rug_crews_are_not_smart(self):
        s=self.state()
        o={'M%d'%i:obs('RUN%d'%i,'P%d'%i,5,[['BOT',1.0,False],['CREW',1.0,False]]) for i in range(3)}
        o.update({'F%d'%i:obs('F%d'%i,'Q%d'%i,30,[['BOT',1.0,False]]) for i in range(10)})
        out,_=self.go(s,{'wallet_obs':o},{**{'P%d'%i:3.0 for i in range(3)},**{'Q%d'%i:0.9 for i in range(10)}},flagged={'CREW'})
        self.assertEqual(out['smart'],0)                             # BOT: 3 of 13 ran (23%); CREW: on Rug Intel's list

    def test_no_webhook_posts_nothing(self):
        S.HOOK=''
        self.assertEqual(S.update_board(self.state(),{}),'no_webhook')

    def test_export_and_radar_signal(self):
        s=self.state()
        o={'M%d'%i:obs('RUN%d'%i,'P%d'%i,5,[['SMART',2.0,False]]) for i in range(3)}
        self.go(s,{'wallet_obs':o},{'P%d'%i:3.0 for i in range(3)})
        ex=S.export(s,S.tally(s),set(),NOW)
        self.assertEqual(ex['smart'],['SMART'])
        self.assertEqual(R.smart_holders({'wallets':[['SMART',1,False],['X',1,False]]},set(ex['smart'])),1)


def rec(coins, flips=0, checked=0, insider=0):
    """A tally() entry from [(mint, outcome)]."""
    cs=[(iso(i+1),m,m,o,1.0,2.0) for i,(m,o) in enumerate(coins)]; n=len(cs); wins=sum(o=='win' for _,o in coins); rugs=sum(o=='rug' for _,o in coins)
    return {'wins':wins,'rugs':rugs,'flat':n-wins-rugs,'coins':cs,'flips':flips,'flip_checked':checked,'insider':insider,'n':n,
            'rate':wins/n,'rug_rate':rugs/n,'last':cs[0][0]}

class Screen(unittest.TestCase):
    def setUp(self): self.s=S.load(Path(tempfile.mkdtemp(),'s.json'))
    def test_v2_needs_five_runners(self):
        self.assertEqual(S.tier(rec([('A','win')]*4+[('B','flat')])),'watch')          # 4 runners: watch, not smart
        self.assertEqual(S.tier(rec([('A%d'%i,'win') for i in range(5)])),'smart')
        self.assertEqual(S.tier(rec([('A%d'%i,'win') for i in range(3)])),'watch')
    def test_free_checks(self):
        five=[('A%d'%i,'win') for i in range(5)]
        w={'FLIP':rec(five,flips=3,checked=4),'INS':rec(five,insider=3),'ORIG':rec(five),'GOOD':rec(five[:4]+[('Z','win')])}
        w['TWIN']=rec(five); w['TWIN']['coins']=[(iso(0),*c[1:]) for c in w['TWIN']['coins']]       # same coins, seen later
        out=S.screen(self.s,w,NOW,rpc=lambda *a: [],pnl=lambda a: None)
        self.assertEqual(w['FLIP']['screened'],'flipper'); self.assertEqual(w['INS']['screened'],'insider')
        self.assertEqual(w['TWIN']['screened'],'twin'); self.assertEqual(w['TWIN']['twin_of'],'ORIG')
        self.assertNotIn('screened',w['ORIG']); self.assertNotIn('screened',w['GOOD']); self.assertEqual(out['twin'],1)
    def test_bot_and_loser_checks_cached(self):
        five=[('A%d'%i,'win') for i in range(5)]; calls=[]
        w={'BOT':rec(five),'LOSER':rec([('B%d'%i,'win') for i in range(5)]),'OK':rec([('C%d'%i,'win') for i in range(5)])}
        sigs={'BOT':[{'blockTime':NOW.timestamp()-60}]*400,'LOSER':[],'OK':[{'blockTime':NOW.timestamp()-60}]*20}
        def rpc(m,p): calls.append(p[0]); return sigs[p[0]]
        pnl=lambda a: {'LOSER':(8,-3.2),'OK':(6,1.5)}.get(a)
        S.screen(self.s,w,NOW,rpc=rpc,pnl=pnl)
        self.assertEqual(w['BOT']['screened'],'bot'); self.assertEqual(w['LOSER']['screened'],'loser'); self.assertNotIn('screened',w['OK'])
        self.assertTrue(w['OK']['verified'])
        w2={k:rec([(c[1],c[3]) for c in v['coins']]) for k,v in w.items()}; S.screen(self.s,w2,NOW+dt.timedelta(hours=1),rpc=rpc,pnl=pnl)
        self.assertEqual(len(calls),3); self.assertEqual(w2['BOT']['screened'],'bot')        # cached: no new lookups
    def test_helius_pnl(self):
        W='WAL'; old=S.HELIUS_KEY; S.HELIUS_KEY='k'; self.addCleanup(setattr,S,'HELIUS_KEY',old)
        def tx(sig,sol,mint,amt): return {'signature':sig,'accountData':[{'account':W,'nativeBalanceChange':int(sol*1e9),
            'tokenBalanceChanges':[{'userAccount':W,'mint':mint,'rawTokenAmount':{'tokenAmount':str(int(amt*1e6)),'decimals':6}}]}]}
        pages=[[tx('a',-1.0,'M',100),tx('b',1.5,'M',-100),tx('c',-2.0,'N',50),tx('d',0.5,'N',-50)],[]]
        self.assertEqual(S.helius_pnl(W,get=lambda u: pages.pop(0)),(2,-1.0))
        S.HELIUS_KEY=''; self.assertIsNone(S.helius_pnl(W,get=lambda u: 1/0))
    def test_ready_check_once(self):
        sm={'smart_signal':{'with_smart':{'trades':30,'take_profits':15,'rugs':2,'avg_return':0.05},'without':{'trades':100,'take_profits':30,'rugs':12,'avg_return':-0.10}}}
        self.assertIn('ready for review',S.ready_check(self.s,sm,NOW)['title']); self.assertIsNone(S.ready_check(self.s,sm,NOW))
        s2=S.load(Path(tempfile.mkdtemp(),'s.json')); few={'smart_signal':{'with_smart':dict(sm['smart_signal']['with_smart'],trades=5),'without':sm['smart_signal']['without']}}
        self.assertIsNone(S.ready_check(s2,few,NOW))
        worse={'smart_signal':{'with_smart':dict(sm['smart_signal']['with_smart'],avg_return=-0.05),'without':sm['smart_signal']['without']}}
        self.assertIsNone(S.ready_check(s2,worse,NOW))

if __name__=='__main__': unittest.main()
