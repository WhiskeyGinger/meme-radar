"""🎓 Hard rules: linked X account on DexScreener, at most 5,000 trades in the last hour (owner OK 2026-12-25)."""
import datetime as dt, json, os, unittest
os.environ['NO_SLEEP']='1'
import radar as R, gradcard as GC
import test_radar as T

def pair(x=True, buys=900, sells=600, mint='Gpump', liq=25000, m5=200):
    return {'baseToken':{'address':mint},'liquidity':{'usd':liq},'txns':{'h1':{'buys':buys,'sells':sells},'m5':{'buys':m5,'sells':20}},'volume':{'m5':30000},'info':{'socials':[{'type':'twitter','url':'https://x.com/a'}] if x else [{'type':'telegram','url':'https://t.me/a'}]}}
class Rules(unittest.TestCase):
    def setUp(self):
        T.zero_costs(self); self.mem=[]
        os.environ['SKIP_HOLD']='off'; self.addCleanup(os.environ.pop,'SKIP_HOLD',None); R.SKIP_SEEN.clear()
        for k,v in (('GRAD_RULES',True),('GRAD_HOOK','https://members'),('sleep_between',lambda s:None),('member_send',lambda p,mid=None,picture=None: self.mem.append(p) or 'g1')):
            old=getattr(R,k); setattr(R,k,v); self.addCleanup(setattr,R,k,old)
    def go(self, dex):
        s=T.GraduateRugChecks.state(self); sent=[]
        def fetch(url):
            if 'dexscreener' in url:
                if isinstance(dex,Exception): raise dex
                return dex
            if 'pools/multi' in url: return {'data':[T.gpool('GP','Gpump','GRAD',age_m=12)],'included':[T.tok('Gpump','GRAD')]}
            if url.endswith('/report'): return T.grad_report('GP')
            if url.endswith('/trades'): return {'data':[]}
            raise AssertionError(url)
        n=R.check_graduates(s,T.NOW,fetch,lambda h,p: sent.append(p) or True,lambda *a:None,False,False,clock=lambda:T.NOW); return s,n,sent
    def test_good_coin_is_called_without_a_score(self):
        s,n,sent=self.go([pair()]); self.assertEqual((n,len(sent),len(self.mem)),(1,1,1)); t=s['trades'][0]
        self.assertEqual((t['practice'],t['rules']['fails'],t['rules']['trades_h1']),(False,[],1500))
        txt=json.dumps(self.mem[0],ensure_ascii=False); self.assertNotRegex(txt.lower(),r'score'); self.assertIn('linked X account',txt)
    def test_no_trades_cap_and_fifty_buys(self):                            # owner 2026-12-28
        self.assertEqual((R.GRAD_MAX_TRADES,R.SHEET['buys_m5']),(0,50)); self.assertEqual(self.go([pair(buys=9000,sells=6000,m5=61)])[1],1); self.assertEqual(self.go([pair(m5=49)])[1],0)
    def test_failing_coins_are_only_paper_traded(self):
        R.GRAD_MAX_TRADES=5000; self.addCleanup(setattr,R,'GRAD_MAX_TRADES',0)
        for d,why in ((pair(x=False),['no_x']),(pair(buys=4000,sells=1001),['too_busy']),(pair(x=False,buys=9000),['no_x','too_busy'])):
            s,n,sent=self.go([d]); self.assertEqual((n,sent,self.mem),(0,[],[])); t=s['trades'][0]; self.assertEqual((t['practice'],t['rules']['fails']),(True,why)); self.assertFalse(s['grads']['Gpump'].get('done')); self.assertEqual(s['grads']['Gpump']['again'],T.NOW.timestamp()+600)
        self.assertEqual(self.go([pair(buys=4000,sells=1000)])[1],1)       # exactly 5,000 is fine
    def test_fake_crowd_is_only_paper_traded(self):                         # owner 2026-12-28
        f=R.fake_crowd; self.assertTrue(f(17323,3369,207000*.9)); self.assertFalse(f(19700,18281,1648199)); self.assertFalse(f(300,200,5000)); self.assertTrue(f(300,200,4999)); self.assertFalse(f(299,0,10))
        self.assertTrue(f(10,10,1e5,89300,11158)); self.assertFalse(f(10,10,1e5,15000,1000)); self.assertFalse(f(10,10,None,None,None)); self.assertFalse(f(900,600,None))
        d=pair(); d['volume']['h1']=9000; s,n,sent=self.go([d]); self.assertEqual((n,sent,self.mem),(0,[],[])); self.assertEqual((s['trades'][0]['practice'],s['trades'][0]['rules']['fails']),(True,['fake_crowd']))
        d['volume']['h1']=90000; self.assertEqual(self.go([d])[1],1)
        os.environ['CROWD_GATE']='off'; self.addCleanup(os.environ.pop,'CROWD_GATE',None); d['volume']['h1']=9000; self.assertEqual(self.go([d])[1],1)
    def test_no_answer_waits(self):
        nocount=pair(); nocount['txns']={}
        for d in (OSError('down'),[],[pair(mint='Other')],[nocount]):
            s,n,sent=self.go(d); g=s['grads']['Gpump']; self.assertEqual((n,sent,s['trades'],self.mem),(0,[],[],[])); self.assertFalse(g.get('done')); self.assertEqual(g['waiting'],T.NOW.timestamp()+60)
    def test_report_compares_passed_and_blocked(self):
        s={'trades':[]}
        for i,(ret,f,b) in enumerate(((.5,[],'ok'),(-.95,['no_x'],'ok'),(-.3,['no_x','too_busy'],'ok'),(-.99,['no_x'],'skip'))):
            t=R.open_trade(s,{'mint':'M%d'%i,'pool':'P','symbol':'G','price':1.0},T.NOW,strategy='graduate'); t['rules']={'fails':f,'trades_h1':10,'barkeep':b,'v':R.RULES_V}; R._close(t,1+ret,T.NOW,'x')
        t=R.open_trade(s,{'mint':'Old','pool':'P','symbol':'G','price':1.0},T.NOW,strategy='graduate'); t['rules']={'fails':[],'barkeep':'ok'}; R._close(t,9,T.NOW,'x')   # the old rules' results are not mixed in
        r=R.summary(s)['graduate_rules']; self.assertEqual((r['passed']['finished'],r['passed']['wins'],r['blocked']['finished'],r['blocked']['lost_90'],r['too_busy']['finished']),(1,1,2,1,1))
        c=R.ledger_csv(s); self.assertIn('no_x+too_busy',c); self.assertTrue(c.splitlines()[0].endswith('rule_fails,trades_h1'))
    def test_old_calls_lose_their_score_on_the_next_redraw(self):
        v=dict(GC_V,why=R.why_line(87,[('a',True)])); self.assertNotIn('87',json.dumps(GC.call_card(v,GC_V['at']+60)))
class SecondLook(Rules):
    """A safe coin that misses the owner's rules is judged again every 10 minutes, until 4 hours after graduation."""
    def flow(self, steps, quiet=()):
        s=T.GraduateRugChecks.state(self); sent=[]; got=[]; calls=[]
        for mins,d in steps:
            now=T.NOW+dt.timedelta(minutes=mins)
            def fetch(url):
                calls.append((mins,url))
                if 'dexscreener' in url: return [d]
                if 'pools/multi' in url: return {'data':[T.gpool('GP','Gpump','GRAD',age_m=12)],'included':[T.tok('Gpump','GRAD')]}
                if url.endswith('/report'): return T.grad_report('GP')
                if url.endswith('/trades'): return {'data':[]}
                raise AssertionError(url)
            got.append(R.check_graduates(s,now,fetch,lambda h,p: sent.append(p) or True,lambda *a:None,False,mins in quiet,clock=lambda:now))
        return s,got,sent,calls
    def test_posted_when_it_passes_later_and_only_once(self):
        s,got,sent,calls=self.flow([(0,pair(m5=40)),(5,pair()),(10,pair(m5=40)),(21,pair()),(40,pair())])
        self.assertEqual(got,[0,0,0,1,0]); self.assertEqual((len(sent),len(self.mem)),(1,1)); self.assertFalse([c for c in calls if c[0] in (5,40)])
        self.assertEqual([(t['practice'],t['rules']['fails'],bool(t['rules'].get('second_look'))) for t in s['trades']],[(True,['sheet_buys'],False),(False,[],True)]); self.assertEqual(s['grads']['Gpump']['done'],'traded')
    def test_ends_after_four_hours_and_never_opens_a_second_silent_trade(self):
        s,got,sent,calls=self.flow([(0,pair(x=False)),(60,pair(x=False)),(200,pair(x=False)),(240,pair())])
        self.assertEqual((got,sent,len(s['trades']),s['grads']['Gpump']['done']),([0,0,0,0],[],1,'expired'))
    def test_a_watched_coin_survives_the_save(self):
        import tempfile
        s=R.fresh() if hasattr(R,'fresh') else R.load('/nonexistent'); old=(T.NOW-dt.timedelta(hours=3)).isoformat()
        s['grads']={'a':{'born':old,'again':1},'b':{'born':old},'c':{'born':old,'again':1,'done':'expired'}}
        with tempfile.TemporaryDirectory() as d: R.save(s,T.NOW,os.path.join(d,'r.json'))
        self.assertEqual(list(s['grads']),['a'])
    def test_no_second_look_overnight_or_when_switched_off(self):
        s,got,sent,calls=self.flow([(0,pair(x=False)),(30,pair())],quiet=(30,)); self.assertEqual((got,sent),([0,0],[])); self.assertFalse([c for c in calls if c[0]==30])
        old=R.GRAD_WATCH; R.GRAD_WATCH=0; self.addCleanup(setattr,R,'GRAD_WATCH',old)
        s,got,sent,_=self.flow([(0,pair(x=False)),(30,pair())]); self.assertEqual((got,s['grads']['Gpump']['done']),([0,0],'traded'))
class Sheet(Rules):
    def test_limits(self):
        ok={'creator_pct':0,'top10':15,'insider_pct':0,'holders':300}; f=lambda x={},liq=20000,b=200,s=100,v=25000,cap=80000,age=10: R.sheet_fails({**ok,**x},liq,b,s,v,cap,age)
        self.assertEqual(f(),[])
        for x,why in (({'creator_pct':1},'sheet_dev'),({'top10':18.1},'sheet_top10'),({'insider_pct':6},'sheet_insiders'),({'holders':249},'sheet_holders'),({'holders':None},'sheet_holders')): self.assertEqual(f(x),[why])
        self.assertEqual(f(liq=14999),['sheet_liquidity']); self.assertEqual(f(b=49,s=30),['sheet_buys']); self.assertEqual(f(b=None),['sheet_buys','sheet_buy_ratio'])
        for k,why in (({'age':9.9},'sheet_age'),({'age':241},'sheet_age'),({'cap':79999},'sheet_cap'),({'cap':1000001},'sheet_cap'),({'v':24999},'sheet_volume'),({'s':170},'sheet_buy_ratio'),({'age':None},'sheet_age')): self.assertEqual(f(**k),[why])
    def test_too_few_buys_is_only_paper_traded(self):
        s,n,sent=self.go([pair(m5=40)]); self.assertEqual((n,sent),(0,[])); self.assertEqual(s['trades'][0]['rules']['fails'],['sheet_buys'])
        old=R.GRAD_SHEET; R.GRAD_SHEET=False; self.addCleanup(setattr,R,'GRAD_SHEET',old); self.assertEqual(self.go([pair(m5=40)])[1],1)
GC_V={'mint':'Mpump','pool':'P','symbol':'X','price':1e-4,'mcap':1e5,'liq':2e4,'at':1798137645,'born':1798137000,'score':87,'age':6,'held':1.2,'buyers':70,'share':58,'vol':9e4,'checks':[['Mint revoked',True]],'holders':121,'names':['X'],'why':'w'}
if __name__=='__main__': unittest.main()
