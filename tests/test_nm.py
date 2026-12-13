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
                path, iface, method, signature, args = nm.call.call_args.args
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
