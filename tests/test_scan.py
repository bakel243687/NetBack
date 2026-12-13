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

    def test_online_sends_only_aggregate_facts_to_openai(self):
        with patch("netback.scan.HTTPSConnection") as api, patch("netback.scan.HTTPConnection") as local:
            response = api.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"content":"TCP passed."}}]}'
            _, report = scan_result("online", model="chosen", api_key="test-key")
            method, path, payload, headers = api.return_value.request.call_args.args
            local.assert_not_called()
        api.assert_called_once_with("api.openai.com", timeout=30)
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(payload)["model"], "chosen")
        self.assertNotIn("eth0", payload)
        self.assertNotIn("10.0.0.1", payload)
        self.assertIn("TCP passed.", report)
        self.assertNotIn("test-key", report)

    def test_missing_key_and_off_never_contact_online_api(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}), patch("netback.scan.HTTPSConnection") as api:
            _, report = scan_result("online")
            self.assertIn("Supply an OpenAI API key", report)
            _, report = scan_result("off")
            self.assertNotIn("Smart Scan", report)
            api.assert_not_called()

    def test_online_failure_retains_results(self):
        with patch("netback.scan.HTTPSConnection") as api, patch("netback.scan.HTTPConnection") as local:
            api.return_value.getresponse.return_value.status = 401
            title, report = scan_result("online", api_key="test-key")
            self.assertIn("passed", title)
            self.assertIn("Check your API key", report)
            local.assert_not_called()
