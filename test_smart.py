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
    def state(self): return S.load(Path(tempfile.mkdtemp(),'s.json'))
    def go(self, s, radar, prices, now=NOW, flagged=frozenset()):
        sent=[]
        out=S.run(s,radar,now,flagged,fetch=lambda u: gt(prices),send=lambda p: sent.append(p) or True,
                  post=lambda p: 'MID',edit=lambda mid,p: True,log=lambda *a: None)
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

if __name__=='__main__': unittest.main()
