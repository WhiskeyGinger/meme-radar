import unittest, radar as R
class PublishDue(unittest.TestCase):
    def test_off_without_command(self):
        R.PUBLISH_CMD=''; self.assertFalse(R.publish_due(0, 10_000))
    def test_hourly_when_on(self):
        R.PUBLISH_CMD='true'
        self.assertFalse(R.publish_due(0, 49*60, every=50))
        self.assertTrue(R.publish_due(0, 50*60, every=50))
    def tearDown(self): R.PUBLISH_CMD=''
if __name__=='__main__': unittest.main()
