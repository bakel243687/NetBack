from dataclasses import replace
import unittest
from unittest.mock import Mock

from netback.repair import repair
from netback.rules import Evidence


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(profile="lab", repair_device="eth0", resolvers=["192.168.77.1"])
        self.bad = Evidence("eth0", "lab", True, True, True, True, True, True,
                            "failed", True, resolvers=["192.168.77.2"])
        self.good = replace(self.bad, dns="expected", drift=False, resolvers=self.p["resolvers"])
        self.nm = Mock()
        self.factory = Mock(return_value=self.nm)
        uuid, kind = Mock(), Mock()
        uuid.unpack.return_value = "lab"
        kind.unpack.return_value = "802-3-ethernet"
        self.settings = {"connection": {"uuid": uuid, "type": kind}}
        self.nm.snapshot.return_value = (self.settings, 7)
        self.nm.checkpoint.return_value = "/checkpoint/1"
        self.nm.rollback.return_value = True

    def execute(self, *observations, apply=True):
        return repair("eth0", self.p, apply, adapter=self.factory,
                      observe=Mock(side_effect=observations), pause=lambda _: None)["outcome"]

    def test_commit_after_two_successes(self):
        self.assertEqual(self.execute(self.bad, self.bad, self.good, self.good), "repaired")
        self.nm.apply.assert_called_once_with(self.settings, 7, self.p["resolvers"])
        self.nm.commit.assert_called_once()
        self.nm.rollback.assert_not_called()

    def test_second_round_failure_restores_snapshot(self):
        self.assertEqual(self.execute(self.bad, self.bad, self.good, self.bad, self.bad), "rolled_back")
        self.nm.rollback.assert_called_once()
        self.nm.commit.assert_not_called()

    def test_rollback_device_error(self):
        self.nm.rollback.return_value = False
        self.assertEqual(self.execute(self.bad, self.bad, self.bad, self.bad), "rollback_unverified")

    def test_restore_wrong_dns(self):
        wrong = replace(self.bad, resolvers=["192.168.77.3"])
        self.assertEqual(self.execute(self.bad, self.bad, self.bad, wrong), "rollback_unverified")

    def test_checkpoint_failure(self):
        self.nm.checkpoint.side_effect = PermissionError("denied")
        self.assertEqual(self.execute(self.bad), "no_safe_action")
        self.nm.apply.assert_not_called()

    def test_dry_run_healthy_and_unapproved(self):
        self.assertEqual(self.execute(self.bad, apply=False), "would_repair")
        self.assertEqual(self.execute(self.good), "no_safe_action")
        del self.p["repair_device"]
        self.assertEqual(self.execute(self.bad), "no_safe_action")
        self.factory.assert_not_called()

    def test_changed_evidence_skips_write(self):
        self.assertEqual(self.execute(self.bad, self.good), "no_safe_action")
        self.nm.apply.assert_not_called()

    def test_reapply_rejection(self):
        self.nm.apply.side_effect = RuntimeError("version mismatch")
        self.assertEqual(self.execute(self.bad, self.bad, self.bad), "rolled_back")
        self.nm.commit.assert_not_called()

    def test_waits_for_activation_and_retries_partial_snapshot(self):
        self.nm.activated.side_effect = [False, True, True, True]
        self.nm.snapshot.side_effect = [(self.settings, 7), RuntimeError("not ready"),
                                        ({}, 8), (self.settings, 9)]
        self.assertEqual(self.execute(*([self.bad] * 5)), "rolled_back")
        self.nm.rollback.assert_called_once()
        self.nm.apply.assert_called_once()
        self.assertEqual(self.nm.activated.call_count, 4)

    def test_reports_exact_mismatches_without_accepting_new_dns(self):
        self.nm.snapshot.side_effect = [(self.settings, 7)] + [({}, 8)] * 12
        observed = Mock(side_effect=[self.bad] * 3 + [self.good] * 12)
        result = repair("eth0", self.p, True, adapter=self.factory, observe=observed,
                        pause=lambda _: None)
        self.assertEqual(result["outcome"], "rollback_unverified")
        self.assertIn("connection, resolvers", result["reason"])
        self.nm.rollback.assert_called_once()
        self.assertEqual(self.nm.activated.call_count, 12)

    def test_stuck_device_has_bounded_retries(self):
        self.nm.activated.return_value = False
        self.assertEqual(self.execute(self.bad, self.bad, self.bad), "rollback_unverified")
        self.assertEqual(self.nm.activated.call_count, 12)
        self.nm.snapshot.assert_called_once()
