import unittest, early_buyers as E
M='MINT'
def bal(i,o,m,n): return {'accountIndex':i,'owner':o,'mint':m,'uiTokenAmount':{'amount':str(int(n*1e6)),'decimals':6}}
def tx(signers,pre,post,tp,tq,slot=1,err=None,fee=5000):
    return {'slot':slot,'blockTime':slot,'transaction':{'message':{'accountKeys':signers+['pool'],'header':{'numRequiredSignatures':len(signers)}}},
            'meta':{'err':err,'fee':fee,'preBalances':pre,'postBalances':post,'preTokenBalances':tp,'postTokenBalances':tq}}
def buy(w,slot=1,sol=1): return tx([w],[int(5e9)],[int((5-sol)*1e9)-5000],[],[bal(1,w,M,10)],slot)
class T(unittest.TestCase):
    def test_buy_with_sol(self): self.assertEqual(E.buys(buy('A'),M),[('A',10.0,1.0,0)])
    def test_airdrop_is_no_buy(self): self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(5e9)-5000-2039280],[],[bal(1,'A',M,10)]),M),[])
    def test_receiver_who_did_not_sign(self): self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(4e9)],[],[bal(1,'B',M,10)]),M),[])
    def test_sale(self): self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(6e9)],[bal(1,'A',M,10)],[bal(1,'A',M,1)]),M),[])
    def test_liquidity_removed_is_no_buy(self): self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(6e9)],[],[bal(1,'A',M,10)]),M),[])
    def test_buy_with_wsol_and_dollars(self):
        self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(5e9)-5000],[bal(1,'A',E.WSOL,2)],[bal(1,'A',E.WSOL,0),bal(2,'A',M,3)]),M),[('A',3.0,2.0,0)])
        u=next(iter(E.DOLLARS)); self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(5e9)-5000],[bal(1,'A',u,50)],[bal(2,'A',M,3)]),M)[0][3],50)
    def test_failed(self): self.assertEqual(E.buys(tx(['A'],[int(5e9)],[int(4e9)],[],[bal(1,'A',M,10)],err={'x':1}),M),[])
    def test_order_pages_and_flags(self):
        P={None:([buy('C',1),buy('B',1)],'x'),'x':([buy('B',2),buy('D',3)],None)}
        r=E.first_buyers(M,lambda m,c:P[c],lambda:True)
        self.assertEqual([(b['w'],b['n'],b['launch_block'],b['creator']) for b in r['buyers']],[('C',1,True,True),('B',2,True,False),('D',3,False,False)]); self.assertEqual(r['end'],'history_end')
        self.assertEqual(E.first_buyers(M,lambda m,c:P[c],lambda:False)['end'],'credits')
    def test_repeats(self):
        c={'X':{'buyers':[{'w':'A','n':1},{'w':'B','n':101}]},'Y':{'buyers':[{'w':'A','n':9},{'w':'B','n':2}]}}
        self.assertEqual(E.repeats(c),[['A',[('X',1),('Y',9)]]])
if __name__=='__main__': unittest.main()
