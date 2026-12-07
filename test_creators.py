import unittest, datetime as dt, tempfile, json
from pathlib import Path
import os
os.environ['NO_SLEEP']='1'
import radar as R, creators as C
from test_wallets import gt

NOW=dt.datetime(2026,12,6,18,0,tzinfo=dt.timezone.utc)
def iso(h): return (NOW-dt.timedelta(hours=h)).isoformat()
def obs(sym, pool, h, creator, others=(), price=1.0, ok=True):
    return {'symbol':sym,'pool':pool,'at':iso(h),'price':price,'liq':20000,'ok':ok,'wallets':[],'creator':creator,'creator_coins':[list(o) for o in others]}

def fetch(prices, caps):
    """Pools (for following) and tokens/multi (for history) from one fake GeckoTerminal."""
    def f(url):
        if 'tokens/multi/' in url:
            mints=url.split('tokens/multi/')[1].split(',')
            return {'data':[{'attributes':{'address':m,'market_cap_usd':caps[m]}} for m in mints if m in caps]}
        return gt(prices)
    return f

class ProvenCreators(unittest.TestCase):
    def setUp(self):
        old=R.sleep_between; R.sleep_between=lambda s: None; self.addCleanup(setattr,R,'sleep_between',old)
        old=C.HOOK; C.HOOK='https://discord.test/hook'; self.addCleanup(setattr,C,'HOOK',old)
    def state(self): return C.load(Path(tempfile.mkdtemp(),'s.json'))
    def go(self, s, radar, prices, caps, now=NOW):
        sent=[]
        out=C.run(s,radar,now,fetch=fetch(prices,caps),send=lambda p: sent.append(p) or True,post=lambda p:'MID',edit=lambda m,p:True,log=lambda *a:None)
        return out,sent

    def test_history_makes_a_creator_proven_and_alerts_once(self):
        s=self.state()
        r={'wallet_obs':{'NEW':obs('FROG','P1',1,'DEV',[('OLD1',None),('OLD2',None),('OLD3',None),('OLD4',None)])}}
        out,sent=self.go(s,r,{'P1':1.1},{'OLD1':3_000_000,'OLD2':1_500_000,'OLD3':5_000,'OLD4':90_000})
        e=C.tally(s)['DEV']
        self.assertEqual((e['coins'],e['hits'],e['dead'],e['good']),(4,2,1,2)); self.assertEqual(C.tier(e),'proven')
        titles=[p['embeds'][0]['title'] for p in sent]
        self.assertEqual(titles,['🏅 New proven creator',"🔔 Proven creator's coin: $FROG"])
        self.assertIn('practice trade was opened',sent[1]['embeds'][0]['fields'][1]['value'])
        _,again=self.go(s,r,{'P1':1.1},{},NOW+dt.timedelta(hours=1))
        self.assertEqual(again,[])                                       # no repeat cards; history not re-looked up for a week
        self.assertEqual(C.export(s,C.tally(s),NOW)['proven'],['DEV'])

    def test_every_post_and_the_board_have_the_list_button(self):
        s=self.state(); boards=[]
        r={'wallet_obs':{'NEW':obs('FROG','P1',1,'DEV',[('OLD1',None),('OLD2',None),('OLD3',None)])}}
        sent=[]
        C.run(s,r,NOW,fetch=fetch({'P1':1.1},{'OLD1':3_000_000,'OLD2':1_500_000,'OLD3':5_000}),send=lambda p: sent.append(p) or True,
              post=lambda p: boards.append(p) or 'MID',edit=lambda m,p:True,log=lambda *a:None)
        for p in sent+boards:
            urls=[b.get('url') for row in p['components'] for b in row['components']]
            self.assertIn(C.LIST_URL,urls)
            self.assertTrue(all(len(row['components'])<=5 for row in p['components']))
        self.assertIn('📋 See all 1 creators',[b['label'] for row in boards[0]['components'] for b in row['components']])
        md=C.list_md(C.tally(s),NOW)
        self.assertIn('## 🏅 Proven · 1',md); self.assertIn('solscan.io/account/DEV',md); self.assertIn('## 🚩 Flagged · 0',md)

    def test_serial_dud_creator_is_flagged_not_proven(self):
        s=self.state()
        r={'wallet_obs':{'NEW':obs('DUD','P1',1,'RUGGER',[('A',None),('B',None),('C',None)])}}
        self.go(s,r,{'P1':1.0},{'A':100,'B':2_000})                     # C not on GeckoTerminal: dead
        self.assertEqual(C.tier(C.tally(s)['RUGGER']),'flagged')

    def test_our_own_runners_count(self):
        s=self.state()
        o={'M%d'%i:obs('R%d'%i,'P%d'%i,3,'GOOD') for i in range(2)}
        self.go(s,{'wallet_obs':o},{'P0':2.5,'P1':3.0},{})
        e=C.tally(s)['GOOD']; self.assertEqual((e['runs'],e['good'],C.tier(e)),(2,2,'proven'))

    def test_coins_without_a_creator_are_ignored(self):
        s=self.state()
        self.go(s,{'wallet_obs':{'X':dict(obs('A','P1',1,None))}},{'P1':1.0},{})
        self.assertEqual(s['coins'],{})

class RadarSide(unittest.TestCase):
    def test_creator_and_coins_saved_from_rugcheck(self):
        f=R.grad_facts({'creator':'DEV','creatorTokens':[{'mint':'a','marketCap':1234.5},{'mint':'b'},'c']},'POOL')
        self.assertEqual((f['creator'],f['creator_coins'],f['creator_tokens']),('DEV',[['a',1234.5],['b',None],['c',None]],3))
        s={}; R.observe_wallets(s,'M',{'symbol':'X','pool':'P','price':1.0,'liq':1},{'ok':True,'facts':f},NOW)
        self.assertEqual((s['wallet_obs']['M']['creator'],len(s['wallet_obs']['M']['creator_coins'])),('DEV',3))

    def test_practice_trade_only_for_safe_coins_from_proven_creators(self):
        s={'trades':[]}; p={'mint':'M','pool':'P','symbol':'X','price':1.0,'liq':50000}
        px=lambda u: {'data':[{'id':'solana_P','type':'pool','attributes':{'address':'P','base_token_price_usd':'1.0','reserve_in_usd':'50000'},
                               'relationships':{'base_token':{'data':{'id':'solana_M'}}}}],'included':[{'id':'solana_M','type':'token','attributes':{'symbol':'X'}}]}
        cache={'ok':True,'facts':{'creator':'DEV'}}
        self.assertIsNone(R.proven_practice(s,p,cache,NOW,px,lambda: NOW,80,proven=set()))
        self.assertIsNone(R.proven_practice(s,p,{'ok':False,'facts':{'creator':'DEV'}},NOW,px,lambda: NOW,80,proven={'DEV'}))
        t=R.proven_practice(s,p,cache,NOW,px,lambda: NOW,80,proven={'DEV'})
        self.assertEqual((t['strategy'],t['practice'],t['creator']),('creator',True,'DEV'))
        self.assertIsNone(R.proven_practice(s,p,cache,NOW,px,lambda: NOW,80,proven={'DEV'}))   # once per coin
        self.assertEqual(R.summary(dict(s,alerted={},launches=[],holders={},checked={}))['creator_practice_scoreboard']['trades'],1)

    def test_paper_only(self):
        src=Path(C.__file__).read_text().lower()
        for word in ('private_key','privatekey','secret_key','keypair','sendtransaction','signtransaction','/swap/v1/swap'): self.assertNotIn(word,src)

if __name__=='__main__': unittest.main()
