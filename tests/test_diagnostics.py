import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from netback.collector import collect, load_policy
from netback.rules import Evidence, classify

ROOT = Path(__file__).resolve().parents[1]


class Diagnostics(unittest.TestCase):
    def test_cli_replay(self):
        cases = {"healthy": "healthy", "dns-drift": "dns_drift", "missing-lease": "likely_dhcp",
                 "link-down": "link_down", "unreachable": "inconclusive"}
        for case, expected in cases.items():
            with self.subTest(case=case):
                out = subprocess.check_output([sys.executable, "-m", "netback", "diagnose", "--json",
                                               "--fixture", f"fixtures/{case}.json"], cwd=ROOT)
                result = json.loads(out)
                self.assertEqual((result["source"], result["diagnosis"]), ("fixture", expected))

    def test_conflicting_signals(self):
        e = Evidence(**json.loads((ROOT / "fixtures/dns-drift.json").read_text()))
        for change in ({"dns": "unexpected"}, {"tcp": None}, {"drift": False}, {"dns": "unknown"}):
            self.assertEqual(classify(replace(e, **change))[0], "inconclusive")
        self.assertEqual(classify(replace(e, supported=False))[0], "unsupported")

    def test_collector_end_to_end_with_fake_system(self):
        p = load_policy(ROOT / "lab/policy.toml")
        def output(name, *args):
            if name == "ip":
                if "link" in args:
                    return '[{"flags":["UP","LOWER_UP"]}]'
                if "addr" in args:
                    return '[{"addr_info":[{"scope":"global","local":"192.168.77.50"}]}]'
                return '[{"dev":"eth0","prefsrc":"192.168.77.50"}]'
            if args == ("networking", "connectivity"):
                return "full"
            return {"GENERAL.TYPE": "ethernet", "GENERAL.CON-UUID": p["profile"],
                    "ipv4.method": "auto", "-f": p["profile"] + ":ethernet:eth0",
                    "IP4.DNS": "192.168.77.2"}[args[1]]
        with patch("netback.collector.output", side_effect=output), patch("socket.create_connection"), patch("netback.collector.approved_lookup", return_value="expected"), \
             patch("netback.collector.lookup", side_effect=["failed", "failed", "failed", "expected"]):
            self.assertEqual(classify(collect("eth0", p))[0], "dns_drift")
            self.assertEqual(classify(collect("eth0", p))[0], "inconclusive")
            self.assertEqual(classify(collect("eth0", dict(p, profile="other")))[0], "unsupported")
