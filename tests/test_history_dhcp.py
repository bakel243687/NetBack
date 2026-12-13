from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from netback.history import History
from netback.repair import repair
from netback.rules import Evidence


class Tests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.history = History(Path(directory.name) / "netback")
        self.addCleanup(self.history.db.close)
        self.policy = dict(profile="abc", repair_device="eth0", allow_dhcp=True, resolvers=["192.168.77.1"])
        self.good = Evidence("eth0", "abc", True, True, True, True, True, True, "expected",
                             False, resolvers=["192.168.77.1"])
        self.missing = replace(self.good, route=False, tcp=None, dns="unknown", drift=None)
        self.drift = replace(self.good, dns="failed", drift=True, resolvers=["192.168.77.2"])
        self.nm = Mock()
        def prop(v):
            o = Mock()
            o.unpack.return_value = v
            return o
        self.nm.snapshot.return_value = ({"connection": {"uuid": prop("abc"), "type": prop("802-3-ethernet")},
                                          "ipv4": {"method": prop("auto")}}, 7)
        self.nm.rollback.return_value = True

    def execute(self, observations, **kwargs):
        return repair("eth0", self.policy, True, adapter=lambda _: self.nm,
                      observe=Mock(side_effect=observations), history=self.history, pause=lambda _: None,
                      **kwargs)["outcome"]

    def test_dhcp_reactivate_once(self):
        self.assertEqual(self.execute([self.missing, self.missing, self.missing, self.good,
                                       self.good, self.good]), "repaired")
        self.nm.reactivate.assert_called_once_with("abc")
        self.nm.apply.assert_not_called()
        self.assertEqual(self.history.rows(1)[0]["action"], "reactivate_dhcp")

    def test_dhcp_persistent_fault(self):
        self.assertEqual(self.execute([self.missing] * 16), "rolled_back")
        self.nm.reactivate.assert_called_once()

    def test_dhcp_opt_in(self):
        self.policy["allow_dhcp"] = False
        self.assertEqual(self.execute([self.missing]), "no_safe_action")
        self.nm.checkpoint.assert_not_called()

    def test_trial_requires_healthy_and_drift(self):
        self.assertEqual(self.execute([self.drift], trial=True), "no_safe_action")
        start = replace(self.drift, dns="expected")
        self.assertEqual(self.execute([start, start, self.good, self.good], trial=True), "repaired")

    def test_suppression_and_reapproval(self):
        for _ in range(2):
            self.assertEqual(self.execute([self.drift] * 4), "rolled_back")
        self.assertEqual(self.execute([self.drift]), "suppressed")
        self.policy["revision"] = 2
        self.assertEqual(self.execute([self.drift, self.drift, self.good, self.good]), "repaired")

    def test_lock_clear_retention(self):
        with self.history.lock("eth0"), self.assertRaises(ValueError), self.history.lock("eth0"):
            pass
        for i in range(1002):
            self.history.record("k", "profile", "dns_drift", "restore_dns", "rollback_unverified", 0, i)
        self.assertEqual(len(self.history.rows(1200)), 1000)
        self.assertFalse(self.history.suppressed("k"))
        self.history.db.execute("UPDATE events SET time=0")
        self.history.db.commit()
        reopened = History(self.history.root)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.rows(1), [])
        self.history.record("k", "profile", "f", "a", "repaired", 1, 2)
        self.history.clear()
        self.assertEqual(self.history.rows(1), [])

    def test_unverified_and_forced_exceptions_have_zero_weight(self):
        self.nm.apply.side_effect = RuntimeError("forced")
        self.assertEqual(self.execute([self.drift] * 3), "rolled_back")
        self.nm.apply.side_effect = None
        self.nm.rollback.return_value = False
        self.assertEqual(self.execute([self.drift] * 3), "rollback_unverified")
        self.assertEqual([r["score"] for r in self.history.rows(2)], [0, 0])

    def test_success_breaks_streak_and_neutral_is_skipped(self):
        for score in [-1, 1, -1, 0]:
            self.history.record("k", "p", "f", "a", "sample", score, 5)
        self.assertFalse(self.history.suppressed("k"))
        self.history.record("k", "p", "f", "a", "rolled_back", -1, 5)
        self.assertTrue(self.history.suppressed("k"))
        self.assertFalse(self.history.suppressed("other"))
        with self.history.db:
            self.history.db.execute("UPDATE events SET time=0 WHERE rowid < 5")
        self.assertFalse(self.history.suppressed("k"))

    def test_dhcp_suppression_without_third_reactivation(self):
        for _ in range(2):
            self.assertEqual(self.execute([self.missing] * 16), "rolled_back")
        self.assertEqual(self.execute([self.missing]), "suppressed")
        self.assertEqual(self.nm.reactivate.call_count, 2)
        self.assertEqual(self.nm.checkpoint.call_count, 2)
        self.assertEqual(len(self.history.rows(5)), 2)

    def test_context_boundaries(self):
        key = self.history.key(self.policy, "restore_dns", self.drift)
        for field in ("device", "dhcp", "resolvers", "route", "address"):
            other = replace(self.drift, **{field: None})
            self.assertNotEqual(key, self.history.key(self.policy, "restore_dns", other))
        self.assertNotEqual(key, self.history.key(self.policy, "trial_dns", self.drift))
        other = replace(self.drift, addresses=["192.0.2.8/24"], default_gateways=["192.0.2.1@5"])
        self.assertEqual(key, self.history.key(self.policy, "restore_dns", other))
