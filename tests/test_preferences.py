import unittest
from dataclasses import replace
from unittest.mock import Mock, patch
from netback.preferences import proposed, save_preferences
from netback.repair import repair
from netback.rules import Evidence


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(profile="a89e947a-9a2a-4e66-a6ad-a7f417cb980b", repair_device="eth0",
                      resolvers=["192.168.77.1"], endpoint="192.168.77.1", port=80,
                      hostname="canary.lab.test", expected="192.168.77.1", allow_dhcp=False)

    def test_custom_and_reset_legacy(self):
        p = proposed(self.p, "custom", "10.0.0.1, 10.0.0.2", "route")
        self.assertEqual(p["resolvers"], ["10.0.0.1", "10.0.0.2"])
        self.assertEqual(p["dhcp_trigger"], "route")
        default = proposed(p, "default", "", "off")
        self.assertEqual(default["resolvers"], self.p["resolvers"])
        self.assertFalse(default["allow_dhcp"])

    def test_dhcp_conditions_and_dns_disabled(self):
        p = proposed(self.p, "custom", "off", "route")
        e = Evidence("eth0", p["profile"], True, True, True, True, False)
        for ev, outcome in [(e,"would_repair"), (replace(e,address=False,route=True),"no_safe_action"),
                            (replace(e,route=True,tcp=True,dns="failed",drift=True),"no_safe_action")]:
            self.assertEqual(repair("eth0",p,observe=lambda *_:ev)["outcome"], outcome)
        healthy = replace(e,route=True,tcp=True,dns="expected",drift=True)
        self.assertEqual(repair("eth0",p,trial=True,observe=lambda *_:healthy)["outcome"],"no_safe_action")

    def test_failed_dns_verification_keeps_settings(self):
        p = proposed(self.p, "custom", "127.0.0.77", "off")
        with patch("netback.preferences.interfaces",return_value=[dict(device="eth0",profile=p["profile"])]), patch(
                "netback.preferences.approved_lookup",return_value="negative"), patch("netback.preferences.write_settings") as write:
            with self.assertRaisesRegex(ValueError, "verify primary DNS"):
                save_preferences(self.p,p)
            write.assert_not_called()
