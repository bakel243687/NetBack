import json
import unittest
from unittest.mock import MagicMock, patch

from netback.scan import explain, scan_result


class ScanTests(unittest.TestCase):
    def setUp(self):
        rows = [dict(device=name, state="connected", carrier=True, addresses=["10.0.0.1"],
                     resolvers=["1.1.1.1"], default_routes=[{}]) for name in ("eth0", "eth1")]
        self.enterContext(patch("netback.scan.interfaces", return_value=rows))
        self.enterContext(patch("netback.scan.socket.create_connection"))
        self.lookup = self.enterContext(patch("netback.scan.lookup", return_value="expected"))

    def test_scan_without_setup_or_model(self):
        with patch("netback.scan.explain") as model:
            title, report = scan_result()
        self.assertIn("passed", title)
        self.assertIn("Multiple default routes", report)
        model.assert_not_called()

    def test_offline_model_preserves_dns_failure(self):
        self.lookup.return_value = "failed"
        with patch("netback.scan.HTTPConnection") as conn:
            conn.return_value.request.side_effect = ConnectionRefusedError("unavailable")
            title, report = scan_result(True)
        self.assertIn("name resolution", title)
        self.assertIn("Explanation unavailable", report)
        self.assertIn("failed", report)

    def test_model_receives_counts_and_events(self):
        with patch("netback.scan.HTTPConnection") as conn:
            response = MagicMock(status=200)
            response.read.return_value = b'{"done":true,"response":"Both checks passed."}'
            conn.return_value.getresponse.return_value = response
            _, report = scan_result(True, ["adapter disappeared"])
            body = json.loads(conn.return_value.request.call_args.args[2])
        self.assertIn("Both checks passed.", report)
        self.assertIn("adapter disappeared", body["prompt"])
        self.assertNotIn("eth0", body["prompt"])
        self.assertNotIn("10.0.0.1", body["prompt"])
