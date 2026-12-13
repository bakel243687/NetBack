import unittest
from netback.scan import drift_summary, instruction
from netback.gui import history_line

class Dashboard(unittest.TestCase):
    facts = dict(trusted_profile=dict(diagnosis="dns_drift", dns="failed",
                 approved_dns="expected",dns_scope="direct"),system_name_lookup="expected")

    def test_reversed(self):
        for bad in ['{"active":"expected","approved":"failed","host":"expected"}',
                    "Approved DNS failed. Reset the router.",'{}']:
            text=drift_summary(self.facts,bad)
            self.assertIn("inconsistent",text)
            self.assertIn("Approved resolver answered correctly",text)
            self.assertNotIn("router",text)

    def test_verified(self):
        self.assertIn("JSON", instruction(self.facts))
        self.assertIn("statuses verified",drift_summary(self.facts,
            '{"active":"failed","approved":"expected","host":"expected"}'))

    def test_score(self):
        text=history_line(dict(action="restore_dns",fault="dns_drift",profile="123456789abcdef",
            outcome="repaired",score=1,elapsed_ms=9081,time=0))
        self.assertIn("Score +1",text)
        self.assertNotIn("123456789abcdef",text)
