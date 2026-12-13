import subprocess
import unittest
from dataclasses import replace
from unittest.mock import patch
from netback.activity import changes
from netback.collector import approved_lookup, lookup
from netback.rules import Evidence, classify


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(device="enp0s3", profile="abc", state="connected", carrier=True,
                        connection="lab", addresses=["10.0.2.15"], resolvers=["1.1.1.1"],
                        default_routes=[dict(gateway="10.0.2.2",metric=100)])
        self.e = Evidence("enp0s3","abc",True,True,True,True,True,True,"failed",True)

    def test_removed_and_added(self):
        self.assertIn("disappeared",changes([self.row],[])[0])
        self.assertIn("appeared",changes([],[self.row])[0])

    def test_disconnect_route_dns_and_carrier(self):
        other = dict(self.row, profile=None, carrier=False, default_routes=[], addresses=[], resolvers=[])
        msgs = " ".join(changes([self.row],[other]))
        for fragment in ("adapter still present", "signal lost", "default route removed", "DNS servers now empty", "addresses now empty"):
            self.assertIn(fragment,msgs)
        self.assertNotIn("disappeared",msgs)
        self.assertEqual(changes([self.row],[self.row]),[])

    def test_common_faults(self):
        for args, outcome in [
            (dict(approved_dns="expected"),"dns_drift"),
            (dict(dns="timeout",approved_dns="expected"),"dns_drift"),
            (dict(dns="timeout",drift=False,approved_dns="expected"),"dns_timeout"),
            (dict(approved_dns="no_reply"),"resolver_unconfirmed"),
            (dict(tcp=False,dns="expected"),"endpoint_unreachable"),
            (dict(portal=True),"portal_detected"),
            (dict(link=False,supported=False),"link_down")]:
            with self.subTest(args=args):
                self.assertEqual(classify(replace(self.e,**args))[0], outcome)

    def test_direct_dns_and_route_check(self):
        p = dict(resolvers=["1.1.1.1"],hostname="canary.lab.test",expected="192.168.77.1")
        for status, text, expected in [
            (0,";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 42\ncanary.lab.test. 0 IN A 192.168.77.1", "expected"),
            (0,";; status: NXDOMAIN,", "negative"), (9,"", "no_reply"), (2,"","unverified")]:
            with patch("netback.collector.output",return_value='[{"dev":"eth0"}]'), patch(
                    "netback.collector.run",return_value=subprocess.CompletedProcess([],status,text)) as run:
                self.assertEqual(approved_lookup(p,"eth0","10.0.2.15"),expected)
                self.assertIn("@1.1.1.1", run.call_args.args)
        with patch("netback.collector.output",return_value='[{"dev":"eth1"}]'), patch("netback.collector.run") as run:
            self.assertEqual(approved_lookup(p,"eth0","10.0.2.15"),"unverified")
            run.assert_not_called()

    def test_os_timeout(self):
        with patch("netback.collector.run",side_effect=subprocess.TimeoutExpired("getent",4)):
            self.assertEqual(lookup(dict(hostname="canary.lab.test")),"timeout")
