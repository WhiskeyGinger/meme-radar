import unittest

import radar as R


class Why(unittest.TestCase):
    def test_graduate_alert_explains_itself(self):
        p = {'symbol': 'FROG', 'mint': 'M', 'pool': 'P', 'liq': 50000, 'mcap': 90000, 'buyers15': 40, 'buys15': 60, 'sells15': 20, 'vol15': 30000}
        e = R.grad_alert(p, 78, 1.1, 12, 30, [('Mint revoked', True), ('Liquidity locked', True), ('Few insiders', False)], 900, [])
        self.assertIn('💡 **Why:** buyers kept coming after it left Pump.fun (score 78/100) and it passed 2 of 3 safety checks.', e['description'])
        self.assertLess(len(e['description']), 4096)


if __name__ == '__main__':
    unittest.main()
