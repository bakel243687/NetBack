import socket
import struct
import unittest
from unittest.mock import Mock
from netback.nm import NetworkManager

try:
    from gi.repository import GLib
except ImportError:
    GLib = None


@unittest.skipIf(GLib is None, "system python3-gi required for wire-format checks")
class WireTests(unittest.TestCase):
    def test_existing_device_checkpoint_blocks_create(self):
        nm = object.__new__(NetworkManager)
        nm.path, nm.device = "/device", "enp0s3"
        nm.call = Mock(side_effect=[GLib.Variant("(v)", (GLib.Variant("ao", ["/cp"]),)),
                                    GLib.Variant("(v)", (GLib.Variant("ao", ["/device"]),))])
        with self.assertRaisesRegex(RuntimeError, "covered by /cp"):
            nm.checkpoint()
        self.assertEqual(nm.call.call_count, 2)

    def test_create_timeout_returns_without_retry(self):
        nm = object.__new__(NetworkManager)
        nm.path = "/device"
        nm.call = Mock(side_effect=[GLib.Variant("(v)", (GLib.Variant("ao", []),)), TimeoutError()])
        with self.assertRaisesRegex(RuntimeError, "CheckpointCreate was not confirmed"):
            nm.checkpoint()
        self.assertEqual(nm.call.call_count, 2)

    def test_get_applied_to_reapply_preserves_types(self):
        v = GLib.Variant
        for modern in (True, False):
            with self.subTest(modern=modern):
                settings = {"connection": {"uuid": v("s", "example")},
                            "ipv4": {"route-data": v("aa{sv}", []), "dns": v("au", [])}}
                if modern:
                    settings["ipv4"]["dns-data"] = v("as", ["192.168.77.2"])
                nm = object.__new__(NetworkManager)
                nm.path = "/device"
                nm.variant = v
                nm.call = Mock(return_value=v("(a{sa{sv}}t)", (settings, 9)))
                original, version = nm.snapshot()
                nm.apply(original, version, ["192.168.77.1"])
                path, iface, method, signature, args = nm.call.call_args_list[1].args
                updated, serial, flags = v(signature, args).unpack()
                self.assertEqual((method, serial, flags), ("Reapply", 9, 0))
                self.assertEqual(updated["ipv4"]["route-data"], [])
                self.assertTrue(updated["ipv4"]["ignore-auto-dns"])
                if modern:
                    self.assertEqual(updated["ipv4"]["dns-data"], ["192.168.77.1"])
                    self.assertNotIn("dns", updated["ipv4"])
                else:
                    self.assertEqual(updated["ipv4"]["dns"], list(struct.unpack("=I", socket.inet_aton("192.168.77.1"))))
                self.assertEqual(original, settings)

    def test_device_activation_state(self):
        nm = object.__new__(NetworkManager)
        nm.path = "/device"
        for state in (70, 100, 110):
            nm.call = Mock(return_value=GLib.Variant("(v)", (GLib.Variant("u", state),)))
            self.assertEqual(nm.activated(), state == 100)

    def test_undo_dns_preserves_routes_and_uses_current_serial(self):
        v = GLib.Variant
        nm = object.__new__(NetworkManager)
        nm.path = "/device"
        nm.activated = Mock(return_value=True)
        nm.variant = v
        original = {"connection": {"uuid": v("s", "lab")},
                    "ipv4": {"dns-data": v("as", ["127.0.0.77"]),
                             "route-metric": v("x", -1), "route-data": v("aa{sv}", [])}}
        active = {"connection": original["connection"],
                  "ipv4": dict(original["ipv4"], **{"dns-data": v("as", ["1.1.1.1"]),
                                                   "ignore-auto-dns": v("b", True)})}
        nm.snapshot = Mock(return_value=(active, 12))
        nm.call = Mock()
        nm.apply(original, 11, ["1.1.1.1"])
        self.assertTrue(nm.restore_dns(original, ["1.1.1.1"]))
        self.assertEqual(nm.call.call_args.args[-1], (original, 12, 0))
        self.assertFalse(nm.restore_dns(original, ["1.1.1.1"]))

    def test_undo_rejects_concurrent_profile_or_route_edits(self):
        v = GLib.Variant
        nm = object.__new__(NetworkManager)
        nm.activated = Mock(return_value=True)
        nm.call = Mock()
        nm.dns_version = 2
        active = {"ipv4": {"dns": v("au", [16843009]), "ignore-auto-dns": v("b", True),
                           "route-metric": v("x", 9)}}
        nm.snapshot = Mock(return_value=(active, 3))
        self.assertFalse(nm.restore_dns(active, ["1.1.1.1"]))
        nm.snapshot.return_value = active, 2
        self.assertFalse(nm.restore_dns({"ipv4": {}}, ["1.1.1.1"]))
        self.assertFalse(nm.restore_dns(active, ["8.8.8.8"]))
        nm.call.assert_not_called()
