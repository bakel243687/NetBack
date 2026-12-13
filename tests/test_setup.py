import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from netback.__main__ import main
from netback.collector import load_policy
from netback.rules import Evidence
from netback.setup import interfaces, settings_path, setup

UUID = "a89e947a-9a2a-4e66-a6ad-a7f417cb980b"
ROW = dict(device="enp0s3", type="ethernet", connection="test", profile=UUID, addresses=["10.0.2.15"])


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.primary = self.enterContext(patch("netback.setup.approved_lookup", return_value="expected"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=directory.name, XDG_STATE_HOME=directory.name))
        self.enterContext(redirect_stdout(io.StringIO()))

    def enroll(self, confirm="yes"):
        with patch("netback.setup.interfaces", return_value=[ROW]), patch("netback.setup.output", return_value="1.1.1.1"), patch("builtins.input", side_effect=["1", "yes", confirm]):
            setup()

    def test_failed_primary_keeps_previous_settings(self):
        self.enroll()
        before = settings_path().read_bytes()
        for outcome in ("negative", "unverified", "no_reply", "unexpected"):
            self.primary.return_value = outcome
            with patch("netback.setup.interfaces", return_value=[ROW]), patch(
                "netback.setup.output", return_value="127.0.0.77"
            ), patch("builtins.input", side_effect=["1", "n", "yes"]), self.assertRaisesRegex(
                ValueError, "127.0.0.77"
            ):
                setup()
            self.assertEqual(settings_path().read_bytes(), before)

    def test_existing_settings_retained_on_cancel(self):
        self.enroll()
        before = settings_path().read_bytes()
        self.enroll("no")
        self.assertEqual(before, settings_path().read_bytes())
        self.assertEqual(settings_path().stat().st_mode & 0o777, 0o600)

    def test_setup_preserves_three_resolvers_across_nmcli_formats(self):
        servers = ["1.1.1.1", "10.136.210.190", "10.134.72.210"]
        readings = [" | ".join(servers), "\n".join(servers)]
        with patch("netback.setup.interfaces", return_value=[ROW]), patch(
            "netback.setup.output", side_effect=readings
        ), patch("builtins.input", side_effect=["1", "n", "yes"]):
            setup()
        policy = load_policy(settings_path())
        self.assertEqual(policy["resolvers"], servers)
        self.assertFalse(policy["allow_dhcp"])

    def test_short_diagnose_command(self):
        self.enroll()
        p = load_policy(settings_path())
        self.assertTrue(p["allow_dhcp"])
        with patch.object(sys, "argv", ["netback", "diagnose"]), patch("netback.__main__.collect", return_value=Evidence("enp0s3")) as collect:
            main()
            collect.assert_called_once_with("enp0s3", p)

    def test_short_repair_previews(self):
        self.enroll()
        with patch.object(sys, "argv", ["netback", "repair"]), patch("netback.__main__.repair", return_value={"outcome":"would_repair", "reason":"restore_dns"}) as call:
            main()
            self.assertIs(call.call_args.args[2], False)

    def test_two_devices_need_selection(self):
        rows = [ROW, dict(ROW, device="enp0s8", profile="a89e947a-9a2a-4e66-a6ad-a7f417cb9801")]
        with patch("netback.setup.interfaces", return_value=rows), patch("netback.setup.output", return_value="1.1.1.1"), patch("builtins.input", side_effect=["2", "2", "n", "yes"]):
            setup()
        p = load_policy(settings_path())
        self.assertEqual(p["repair_device"], "enp0s8")
        self.assertEqual(p["port"], 8080)
        self.assertFalse(p["allow_dhcp"])

    def test_inventory_includes_disconnected_link(self):
        def system(name, *args):
            if name == "ip":
                if "addr" in args:
                    return json.dumps([{"ifname":"enp0s3","addr_info":[{"local":"10.0.2.15"}]}])
                if "link" in args:
                    return json.dumps([{"ifname":"enp0s3"},{"ifname":"enp0s8"}])
                return '[{"dev":"enp0s3","gateway":"10.0.2.2","metric":100}]'
            if "--active" in args:
                return UUID + ":802-3-ethernet:enp0s3"
            return {"IP4.DNS":"192.168.77.1","GENERAL.TYPE":"ethernet","GENERAL.STATE":"connected" if args[-1]=="enp0s3" else "disconnected","GENERAL.CONNECTION":"lab: profile" if args[-1]=="enp0s3" else ""}[args[3]]
        with patch("netback.setup.output", side_effect=system):
            rows = interfaces()
        self.assertEqual(rows[0]["connection"], "lab: profile")
        self.assertEqual(rows[0]["default_routes"][0]["metric"], 100)
        self.assertIsNone(rows[1]["profile"])
        self.assertEqual(rows[1]["addresses"], [])

    def test_profile_changed_during_prompt(self):
        with patch("netback.setup.interfaces", side_effect=[[ROW],[]]), patch("netback.setup.output", return_value="1.1.1.1"), patch("builtins.input", side_effect=["1","n","yes"]), self.assertRaises(ValueError):
            setup()
        self.assertFalse(settings_path().exists())
