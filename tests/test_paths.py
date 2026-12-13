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

    def test_checkpoint_11_route_inversion_never_passes(self):
        self.primary["metric"] = 102
        bad = self.observation()
        self.primary["metric"] = 20102
        inverted = self.observation()
        self.assertIn("enp0s8", inverted.blocked)
        self.nm.restore_dns.return_value = True
        self.nm.apply.side_effect = RuntimeError("QA forced")
        result = self.run_repair([bad, bad] + [inverted] * 24)
        self.assertEqual(result["outcome"], "rollback_unverified")
        self.assertIn("20102", result["reason"])
        self.assertIn("20101", result["reason"])
        self.nm.commit.assert_not_called()

    def test_in_place_undo_verifies_before_releasing_checkpoint(self):
        self.primary["metric"] = 102
        bad = self.observation()
        self.nm.restore_dns.return_value = True
        self.nm.apply.side_effect = RuntimeError("QA forced")
        result = self.run_repair([bad, bad, bad])
        self.assertEqual(result["outcome"], "rolled_back")
        self.assertIn("in place", result["reason"])
        self.nm.rollback.assert_not_called()
        self.nm.commit.assert_called_once()

    def test_failed_in_place_undo_uses_checkpoint(self):
        bad = self.observation()
        self.nm.restore_dns.side_effect = RuntimeError("reapply refused")
        self.nm.apply.side_effect = RuntimeError("QA forced")
        result = self.run_repair([bad, bad, bad])
        self.assertEqual(result["outcome"], "rolled_back")
        self.nm.rollback.assert_called_once()
        self.nm.commit.assert_not_called()

    def test_healthy_reference_and_inversion(self):
        from netback.routing import remember
        from netback.rules import guidance
        from pathlib import Path
        self.dns="1.1.1.1"
        self.primary["metric"]=102
        with TemporaryDirectory() as tmp, patch("netback.routing.baseline_path",return_value=Path(tmp)/"ref"), patch("netback.collector.load_policy",return_value=self.policy):
            remember()
            self.primary["metric"]=20102
            self.selected=self.secondary
            observed=self.observation()
            self.assertEqual(classify(observed)[0],"route_priority_drift")
            self.assertIn("+20000",guidance(observed)["likely_cause"])
            self.assertFalse(observed.drift)
            self.assertEqual(self.run_repair([observed])["outcome"],"no_safe_action")
            self.adapter.assert_not_called()
            with self.assertRaises(ValueError):
                remember()
            self.policy["port"]=8443
            self.assertEqual(classify(self.observation())[0],"route_conflict")

    def test_tied_route_does_not_claim_failover(self):
        self.secondary["metric"]=100
        self.selected=self.secondary
        self.assertEqual(classify(self.observation())[0],"route_conflict")

    def test_device_bind_denied(self):
        from netback.routing import bound_tcp
        with patch("netback.routing.socket.socket",side_effect=PermissionError):
            self.assertEqual(bound_tcp("enp0s3","10.0.2.15",self.policy),"unverified")

    def test_bound_probe_never_uses_unbound_fallback(self):
        from netback.routing import bound_tcp
        with patch("netback.routing.socket.socket") as sock:
            s=sock.return_value.__enter__.return_value
            self.assertEqual(bound_tcp("enp0s3","10.0.2.15",self.policy),"reachable")
            self.assertEqual(s.setsockopt.call_args.args[-1],b"enp0s3\0")
            s.bind.assert_called_once_with(("10.0.2.15",0))
            s.connect.assert_called_once_with(("1.1.1.1",443))

    def test_route_evidence_is_local(self):
        from netback.scan import scan_result
        with patch("netback.scan.scan",return_value=("Conflict","Trusted profile eth0",{"trusted_profile":{"diagnosis":"route_conflict"}})),patch("netback.scan.explain_online") as api:
            self.assertIn("AI skipped",scan_result("gemini")[1])
            api.assert_not_called()
