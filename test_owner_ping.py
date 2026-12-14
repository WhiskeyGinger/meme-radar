import unittest
import radar as R


class OwnerPingTest(unittest.TestCase):
    def test_private_channels_ping_owner_once(self):
        p = R.owner_ping('h1', {'content': 'BUY', 'allowed_mentions': {'parse': ['roles']}}, owner='7', private={'h1'})
        self.assertEqual(p['content'], '<@7> BUY')
        self.assertEqual(p['allowed_mentions'], {'parse': ['roles'], 'users': ['7']})
        self.assertEqual(R.owner_ping('h1', p, owner='7', private={'h1'})['content'], '<@7> BUY')
        self.assertEqual(R.owner_ping('h1', {'embeds': []}, owner='7', private={'h1'})['content'], '<@7>')

    def test_members_channels_and_switch_untouched(self):
        body = {'content': 'x', 'allowed_mentions': {'parse': []}}
        self.assertIs(R.owner_ping('members', body, owner='7', private={'h1'}), body)
        self.assertIs(R.owner_ping('h1', body, owner='', private={'h1'}), body)
        self.assertIs(R.owner_ping('', body, owner='7', private={'h1'}), body)


if __name__ == '__main__':
    unittest.main()
