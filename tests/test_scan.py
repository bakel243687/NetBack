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

    def test_gemini_uses_only_google_key_and_aggregate_measurements(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY":"google-token","OPENAI_API_KEY":"openai-token"}), patch("netback.scan.HTTPSConnection") as api:
            response = api.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"content":"Checks passed."}}]}'
            _, report = scan_result("gemini")
            method, path, body, headers = api.return_value.request.call_args.args
            api.assert_called_once_with("generativelanguage.googleapis.com", timeout=30)
            self.assertEqual((method,path), ("POST","/v1beta/openai/chat/completions"))
            self.assertEqual(headers["Authorization"],"Bearer google-token")
            self.assertEqual(json.loads(body)["model"],"gemini-3.1-flash-lite")
            for secret in ("eth0","10.0.0.1","google-token","openai-token"):
                self.assertNotIn(secret,body)
            self.assertIn("Checks passed.",report)
            self.assertNotIn("google-token",report)

    def test_no_cross_provider_fallback(self):
        with patch("netback.scan.HTTPSConnection") as api:
            for mode, env in [("gemini","OPENAI_API_KEY"),("online","GEMINI_API_KEY")]:
                with patch.dict("os.environ",{env:"other-token"},clear=True):
                    self.assertIn("Explanation unavailable",scan_result(mode)[1])
            api.assert_not_called()

    def test_gemini_quota_error_preserves_observations(self):
        with patch("netback.scan.HTTPSConnection") as api:
            api.return_value.getresponse.return_value.status = 429
            title, report = scan_result("gemini",api_key="private-token")
            self.assertIn("passed",title)
            self.assertIn("Google Gemini HTTP 429",report)
            self.assertNotIn("private-token",report)

    def test_masked_drift(self):
        from netback.rules import Evidence
        e = Evidence("enp0s3", supported=True, link=True, address=True, route=True,
            tcp=True, dns="failed", drift=True, approved_dns="expected", host_dns="expected",
            peers={"enp0s8": {}}, link_servers=["127.0.0.77"], resolvers=["127.0.0.77"])
        with patch("netback.scan.settings_path"), patch("netback.scan.load_policy",return_value={"repair_device":"enp0s3"}), patch("netback.scan.collect",return_value=e), patch("netback.scan.HTTPSConnection") as api:
            api.return_value.getresponse.return_value.status=429
            title, report=scan_result("gemini",api_key="dummy")
            body=api.return_value.request.call_args.args[2]
            self.assertIn("dns_drift",title)
            self.assertIn("dns_drift",body)
            self.assertNotIn("enp0s3",body)
            self.assertNotIn("127.0.0.77",body)
            self.assertIn("failed twice",report)
            self.assertIn("429",report)

    def test_unreadable_policy(self):
        with patch("netback.scan.settings_path"), patch("netback.scan.load_policy",side_effect=ValueError):
            title,report=scan_result()
            self.assertIn("host only",title)
            self.assertIn("unavailable",report)
