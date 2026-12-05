import unittest, datetime as dt, tempfile, json
from pathlib import Path
import radar as R, wallets as W

NOW=dt.datetime(2026,12,5,18,0,tzinfo=dt.timezone.utc)
def iso(h): return (NOW-dt.timedelta(hours=h)).isoformat()
def obs(sym, pool, h, wallets, price=1.0): return {'symbol':sym,'pool':pool,'at':iso(h),'price':price,'liq':20000,'ok':True,'wallets':wallets}
def gt(prices): return {'data':[{'id':'solana_'+p,'type':'pool','attributes':{'address':p,'base_token_price_usd':str(x),'reserve_in_usd':'20000',
        'fdv_usd':'50000','volume_usd':{'h24':'1'},'transactions':{'h24':{'buys':1,'sells':1,'buyers':1}},'pool_created_at':iso(5)},
        'relationships':{'base_token':{'data':{'id':'solana_M'+p}},'dex':{'data':{'id':'pumpswap'}}}} for p,x in prices.items()],
        'included':[{'id':'solana_M'+p,'type':'token','attributes':{'symbol':'X','name':'X'}} for p in prices]}

class RugIntel(unittest.TestCase):
    def setUp(self):
        old=R.sleep_between; R.sleep_between=lambda s: None; self.addCleanup(setattr,R,'sleep_between',old)
    def radar(self):
        bad=[['BAD1',2.0,False],['BOT',1.0,False]]
        o={'M%d'%i:obs('RUG%d'%i,'P%d'%i,3,bad) for i in range(3)}
        o.update({'MOK':obs('GOOD','POK',3,[['BOT',1.0,False],['FAN',0.5,False]]),'MNEW':obs('NEW','PNEW',1,bad),
                  'MT':obs('TRADED','PT',3,[['BAD1',2.0,False],['DUST',0.1,False]])})
        trades=[{'mint':'MT','status':'closed','pnl':-9.8}]
        return {'wallet_obs':o,'trades':trades}
    def test_end_to_end_flags_repeat_wallets_once(self):
        s=W.load(Path(tempfile.mkdtemp(),'w.json')); sent=[]; boards=[]
        old=W.HOOK; W.HOOK='https://discord.test/hook'; self.addCleanup(setattr,W,'HOOK',old)
        prices={'P0':0.05,'P1':0.02,'P2':0.09,'POK':1.4}
        out=W.run(s,self.radar(),NOW,fetch=lambda u: gt(prices),send=lambda p: sent.append(p) or True,
                  post=lambda p: boards.append(p) or 'MID',edit=lambda mid,p: True,log=lambda *a: None)
        self.assertEqual((out['new_coins'],out['decided'],out['flagged']),(6,5,2))
        self.assertEqual(s['coins']['MT']['how'],'paper trade'); self.assertEqual(s['coins']['MT']['outcome'],'rug')
        self.assertIsNone(s['coins']['MNEW']['outcome'])                        # checked 1h ago: not decided yet
        w=W.tally(s); self.assertEqual((w['BAD1']['rugs'],w['BAD1']['ok']),(4,0)); self.assertEqual(W.tier(w['BOT']),'flagged')
        self.assertNotIn('DUST',w)                                               # under MIN_PCT at the check
        self.assertNotIn('FAN',[a for a,_ in W.ranked(w,'flagged')])
        self.assertEqual(len(sent),2); e=sent[0]['embeds'][0]
        self.assertEqual(e['title'],'🚩 Wallet flagged'); self.assertIn('`BAD1`',e['description']); self.assertIn('4** collapsed',e['fields'][0]['value'])
        self.assertEqual(sent[0]['components'][0]['components'][0]['url'],'https://solscan.io/account/BAD1')
        self.assertEqual(sent[0]['username'],'Odds & Ends · Rug Intel'); self.assertEqual(sent[0]['allowed_mentions'],{'parse':[]})
        b=boards[0]['embeds'][0]; self.assertEqual(b['title'],'🛡️ Rug Intel · Wallet Watchlist')
        self.assertIn('🚩 Flagged wallets · 2',[f['name'] for f in b['fields']]); self.assertEqual(s['board']['id'],'MID')
        again=W.run(s,self.radar(),NOW,fetch=lambda u: gt(prices),send=lambda p: sent.append(p) or True,post=lambda p: 'X',edit=lambda mid,p: True,log=lambda *a: None)
        self.assertEqual((again['alerts'],again['board'],len(sent)),([],'edited',2))   # each wallet is announced once
    def test_bot_in_everything_is_not_flagged(self):
        s=W.load(Path(tempfile.mkdtemp(),'w.json'))
        for i in range(10): s['coins']['M%d'%i]={'symbol':'C','pool':'P','at':iso(5),'price':1,'wallets':[['BOT',1.0]],'outcome':'rug' if i<3 else 'ok'}
        e=W.tally(s)['BOT']; self.assertEqual((e['rugs'],e['ok']),(3,7)); self.assertIsNone(W.tier(e))
    def test_unreadable_prices_give_up_after_a_day(self):
        s=W.load(Path(tempfile.mkdtemp(),'w.json')); W.ingest(s,{'wallet_obs':{'M':obs('X','P',30,[['A',1.0]])}})
        W.resolve(s,{},NOW,fetch=lambda u: {'data':[]},log=lambda *a: None)
        self.assertEqual(s['coins']['M']['outcome'],'unknown'); self.assertEqual(W.tally(s),{})
    def test_decided_coins_are_not_overwritten(self):
        s=W.load(Path(tempfile.mkdtemp(),'w.json')); s['coins']['M']={'symbol':'X','pool':'P','at':iso(5),'price':1,'wallets':[['A',1.0]],'outcome':'rug'}
        self.assertEqual(W.ingest(s,{'wallet_obs':{'M':obs('X','P',1,[['B',1.0]])}}),0); self.assertEqual(s['coins']['M']['wallets'],[['A',1.0]])
    def test_export_and_board_when_empty(self):
        s=W.load(Path(tempfile.mkdtemp(),'w.json')); x=W.flagged_export(s,{},NOW)
        self.assertEqual(x['flagged'],[]); self.assertIn('3+ collapsed',x['rule'])
        s['coins']={'M%d'%i:{'symbol':'C%d'%i,'pool':'P','at':iso(3),'price':1,'wallets':[['F',1.0]]+([['W',1.0]] if i<2 else []),'outcome':'rug'} for i in range(3)}
        x=W.flagged_export(s,W.tally(s),NOW)
        self.assertEqual((x['flagged'],x['watch'],x['detail']['F']['tier'],x['detail']['W']['tier'],x['detail']['F']['rugs']),(['F'],['W'],'flagged','watch',3))
        f=W.board_payload(s,{},NOW)['embeds'][0]['fields']; self.assertTrue(f[1]['value'].startswith('None yet'))
        self.assertTrue(all(len(x['value'])<=1024 for x in f))
    def test_no_webhook_posts_nothing(self):
        self.assertEqual(W.HOOK,''); self.assertEqual(W.update_board({'board':{}},{'embeds':[]}),'no_webhook')
    def test_no_trading_code(self):
        src=Path(W.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','jup.ag','jupiter','/swap'):
            self.assertNotIn(word,src)

class RadarSide(unittest.TestCase):
    def test_top_wallets_skip_pool_and_labelled_accounts(self):
        rep={'topHolders':[{'owner':'POOL','pct':80},{'owner':'CEX','pct':5},{'owner':'A','pct':2.5,'insider':True},{'owner':'B','pct':1}],
             'knownAccounts':{'CEX':{'name':'Exchange','type':'CEX'}}}
        self.assertEqual(R.top_wallets(rep,'POOL'),[['A',2.5,True],['B',1.0,False]])
    def test_flagged_wallet_filter_is_log_only_tag(self):
        f=R.grad_facts({'topHolders':[{'owner':'BAD1','pct':2}]},'POOL',0.0)
        old=R.FLAGGED; self.addCleanup(setattr,R,'FLAGGED',old)
        R.FLAGGED=set(); self.assertNotIn('flagged_wallet',R.would_block(f))
        R.FLAGGED={'BAD1'}; self.assertIn('flagged_wallet',R.would_block(f))
    def test_load_flagged(self):
        p=Path(tempfile.mkdtemp(),'f.json'); p.write_text(json.dumps({'flagged':['A','B']}))
        self.assertEqual(R.load_flagged(p),{'A','B'}); self.assertEqual(R.load_flagged(Path('/nonexistent')),set())
    def test_observations_saved_and_pruned(self):
        s={'alerted':{},'launches':[],'holders':{},'trades':[],'checked':{}}
        cache={'ok':True,'facts':{'wallets':[['A',1.0,False]]}}
        R.observe_wallets(s,'M',{'symbol':'X','pool':'P','price':1.0,'liq':1},cache,NOW-dt.timedelta(hours=50))
        R.observe_wallets(s,'N',{'symbol':'Y','pool':'Q','price':1.0,'liq':1},cache,NOW)
        R.save(s,NOW,Path(tempfile.mkdtemp(),'r.json')); self.assertEqual(list(s['wallet_obs']),['N'])

if __name__=='__main__': unittest.main()
