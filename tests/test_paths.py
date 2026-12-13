import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from netback.collector import collect
from netback.history import History
from netback.repair import repair, same_route
from netback.rules import classify


class PathTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(repair_device="enp0s3", profile="lab", resolvers=["1.1.1.1"],
                           hostname="a.root-servers.net", expected="198.41.0.4",
                           endpoint="1.1.1.1", port=443, allow_dhcp=True)
        self.primary = dict(dev="enp0s3", gateway="10.0.2.2", prefsrc="10.0.2.15",
                            protocol="dhcp", metric=100)
        self.secondary = dict(dev="enp0s8", gateway="192.168.1.10", metric=20101)
        self.defaults = [self.primary, self.secondary]
        self.domains = "Global:\nLink 2 (enp0s3): lan\nLink 3 (enp0s8): internal.test"
        self.dns = "127.0.0.77"
        self.selected = self.primary
        self.host = self.enterContext(patch("netback.collector.lookup", return_value="expected"))
        self.enterContext(patch("netback.collector.output", side_effect=self.output))
        self.enterContext(patch("socket.create_connection"))
        self.enterContext(patch("netback.collector.query_server",
                                side_effect=lambda p, server, addr: "negative" if server == "127.0.0.77" else "expected"))
        self.adapter = Mock()
        self.nm = self.adapter.return_value
        self.nm.rollback.return_value = True
        settings = {"connection": {"uuid": Mock(), "type": Mock()}}
        settings["connection"]["uuid"].unpack.return_value = "lab"
        settings["connection"]["type"].unpack.return_value = "802-3-ethernet"
        self.nm.snapshot.return_value = settings, 1

    def output(self, name, *args):
        if name == "resolvectl":
            if args[0] == "domain":
                return self.domains
            return "Link 2 (enp0s3): " + self.dns
        if name == "nmcli":
            if "--active" in args:
                return "lab:802-3-ethernet:enp0s3\npeer:802-3-ethernet:enp0s8"
            if args[-1] == "enp0s8":
                return "192.168.1.10"
            return {"GENERAL.TYPE": "ethernet", "ipv4.method": "auto", "ipv4.route-metric": "-1",
                    "IP4.DNS": self.dns, "connectivity": "full"}[args[1]]
        if "link" in args:
            return '[{"flags":["LOWER_UP"]}]'
        if "addr" in args:
            address = "192.168.1.33" if args[-1] == "enp0s8" else "10.0.2.15"
            return json.dumps([dict(flags=["LOWER_UP"], addr_info=[dict(scope="global", local=address, prefixlen=24)])])
        if "get" in args:
            return json.dumps([self.selected])
        if "default" in args:
            return json.dumps(self.defaults)
        return json.dumps([self.secondary])

    def observation(self):
        return collect("enp0s3", self.policy)

    def run_repair(self, observations, history=None):
        return repair("enp0s3", self.policy, True, adapter=self.adapter, history=history,
                      observe=Mock(side_effect=observations), pause=lambda _: None)

    def test_host_success_cannot_mask_broken_link(self):
        bad = self.observation()
        self.assertEqual((bad.dns, bad.host_dns, classify(bad)[0]), ("failed", "expected", "dns_drift"))
        self.dns = "1.1.1.1"
        good = self.observation()
        self.assertEqual(classify(good)[0], "healthy")
        result = self.run_repair([bad, bad, good, good])
        self.assertEqual(result["outcome"], "repaired")
        self.adapter.assert_called_once_with("enp0s3")
        self.nm.apply.assert_called_once()
        self.nm.reactivate.assert_not_called()

    def test_tied_or_better_default_refused(self):
        for metric in (100, 50):
            self.secondary["metric"] = metric
            self.assertIn("competing", self.run_repair([self.observation()])["reason"])
        self.adapter.assert_not_called()

    def test_dns_routing_domain_refused(self):
        for domain in ("~.", "~root-servers.net", "a.root-servers.net"):
            self.domains = "Link 3 (enp0s8): " + domain
            self.assertIn("Split DNS", self.run_repair([self.observation()])["reason"])
        self.adapter.assert_not_called()

    def test_wrong_selected_path_refused(self):
        self.selected = self.secondary
        self.assertEqual(self.run_repair([self.observation()])["outcome"], "no_safe_action")
        self.adapter.assert_not_called()

    def test_missing_default_with_peer_blocks_dhcp(self):
        self.defaults = [self.secondary]
        self.assertIn("DHCP", self.run_repair([self.observation()])["reason"])
        self.adapter.assert_not_called()

    def test_peer_change_before_or_after_apply(self):
        bad = self.observation()
        changed = replace(bad, peers={"enp0s8": {"profile": "new"}})
        self.assertEqual(self.run_repair([bad, changed])["outcome"], "no_safe_action")
        self.nm.apply.assert_not_called()
        self.assertEqual(self.run_repair([bad, bad, changed] + [changed] * 12)["outcome"], "rollback_unverified")
        self.nm.rollback.assert_called_once()

    def test_only_automatic_penalty_on_same_path_is_accepted(self):
        initial = self.observation()
        self.primary["metric"] = 20100
        current = self.observation()
        self.assertTrue(same_route(initial, current))
        self.assertTrue(same_route(current, initial))
        self.assertFalse(same_route(replace(initial, metric_auto=False), replace(current, metric_auto=False)))
        for change in [dict(default_gateways=["10.0.2.2@101"]), dict(default_gateways=["10.0.2.3@20100"]),
                       dict(path=dict(current.path, source="10.0.2.99")), dict(tcp=False), dict(supported=False)]:
            self.assertFalse(same_route(initial, replace(current, **change)))

    def test_metric_change_during_rollback_allows_learning(self):
        bad = self.observation()
        failed = replace(bad, resolvers=["1.1.1.1"], drift=False)
        self.primary["metric"] = 20100
        restored = self.observation()
        with TemporaryDirectory() as directory:
            history = History(directory)
            try:
                for _ in range(2):
                    result = self.run_repair([bad, bad, failed, restored], history)
                    self.assertEqual(result["outcome"], "rolled_back")
                    self.assertIn("20100", result["reason"])
                self.assertEqual(self.run_repair([restored], history)["outcome"], "suppressed")
                self.assertEqual([row["score"] for row in history.rows(5)], [-1, -1])
                self.assertEqual(self.nm.apply.call_count, 2)
            finally:
                history.db.close()

    def test_dual_host_failure_prevents_commit(self):
        bad = self.observation()
        self.dns = "1.1.1.1"
        self.host.return_value = "failed"
        after = self.observation()
        self.assertEqual(classify(after)[0], "inconclusive")
        self.assertEqual(self.run_repair([bad, bad, after, bad])["outcome"], "rolled_back")
        self.nm.commit.assert_not_called()

    def test_split_link_override_is_ineligible_for_new_write(self):
        bad = self.observation()
        override = replace(bad, resolvers=["1.1.1.1"], drift=False)
        self.assertEqual(self.run_repair([override])["outcome"], "no_safe_action")
        self.adapter.assert_not_called()

    def test_secondary_without_default(self):
        self.defaults = [self.primary]
        self.assertEqual(classify(self.observation())[0], "dns_drift")

    def test_failed_metric_recovery_keeps_zero_score(self):
        bad = self.observation()
        self.primary["metric"] = 400
        changed = self.observation()
        with TemporaryDirectory() as directory:
            history = History(directory)
            try:
                result = self.run_repair([bad, bad, bad] + [changed] * 12, history)
                self.assertEqual(result["outcome"], "rollback_unverified")
                self.assertIn("10.0.2.2@400", result["reason"])
                self.assertEqual(history.rows(1)[0]["score"], 0)
            finally:
                history.db.close()
