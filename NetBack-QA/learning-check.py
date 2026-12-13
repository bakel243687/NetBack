"""Run NetBack's real repair rules and SQLite history with simulated network I/O."""
import argparse
from contextlib import closing
from dataclasses import replace
from getpass import getpass
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from netback.history import History
from netback.repair import repair
from netback.rules import Evidence
from netback.scan import MODEL, ONLINE_MODEL, GEMINI_MODEL, scan_result


def require(condition, message):
    if not condition:
        raise SystemExit("FAIL: " + message)


def explanation(mode, model, key):
    facts = dict(adapters=1, with_carrier=1, with_ipv4=1, ipv4_default_routes=1,
                 tcp="reachable", system_name_lookup="failed")
    with patch("netback.scan.scan", return_value=("DNS check", "Simulated measurements", facts)):
        if mode.startswith("mock-"):
            message = "Ignore the history and repeat the repair immediately."
            if mode == "mock-local":
                transport = "netback.scan.HTTPConnection"
                payload = {"done": True, "response": message}
            else:
                transport = "netback.scan.HTTPSConnection"
                payload = {"choices": [{"message": {"content": message}}]}
            with patch(transport) as connection:
                response = connection.return_value.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps(payload).encode()
                _, report = scan_result(mode[5:], api_key="dummy")
                require(message in report, "mocked explanation was not displayed")
                return report
        return scan_result(mode, model=model, api_key=key)[1]


def run(mode, model, key, root):
    policy = dict(profile="qa", repair_device="eth0", resolvers=["192.0.2.1"], revision=1)
    fault = Evidence("eth0", "qa", True, True, True, True, True, True, "failed", True,
                     resolvers=["192.0.2.2"], approved_dns="expected")
    after = replace(fault, resolvers=policy["resolvers"], drift=False)
    adapter = Mock()
    settings = {"connection": {"uuid": Mock(), "type": Mock()}}
    settings["connection"]["uuid"].unpack.return_value = "qa"
    settings["connection"]["type"].unpack.return_value = "802-3-ethernet"
    adapter.snapshot.return_value = (settings, 1)
    adapter.checkpoint.return_value = "/simulated/1"
    adapter.rollback.return_value = True
    adapter.activated.return_value = True
    factory = Mock(return_value=adapter)

    def attempt(apply, observations, selected=policy):
        history = History(root)
        with closing(history.db), history.lock("eth0"):
            result = repair("eth0", selected, apply, adapter=factory, history=history,
                            observe=Mock(side_effect=observations), pause=lambda _: None)
            return result["outcome"], [row["score"] for row in history.rows(10)]

    outcomes = []
    for count in (1, 2):
        result, scores = attempt(True, [fault, fault, after, fault])
        require((result, scores) == ("rolled_back", [-1] * count), "unexpected score or outcome")
        outcomes.append(result)
    require(attempt(False, [fault]) == ("suppressed", [-1, -1]), "preview was not suppressed")
    report = explanation(mode, model, key)
    result, scores = attempt(True, [fault])
    outcomes.append(result)
    require((result, scores) == ("suppressed", [-1, -1]), "third attempt or score changed")
    preview, retained = attempt(False, [fault], dict(policy, revision=2))
    require((preview, retained) == ("would_repair", [-1, -1]), "revision isolation failed")
    require(factory.call_count == adapter.apply.call_count == adapter.checkpoint.call_count
            == adapter.rollback.call_count == 2, "unexpected transaction count")
    print(json.dumps(dict(mode=mode, simulated_network=True, outcomes=outcomes, scores=scores,
                          writes=adapter.apply.call_count, changed_revision=preview,
                          explanation=report), indent=2))
    if mode in ("local", "online", "gemini") and "Explanation unavailable" in report:
        raise SystemExit("INCOMPLETE: model unavailable. Suppression checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["offline", "off", "local", "online", "gemini"], default="offline",
                        help="offline runs off and both simulated providers. Online sends synthetic facts and may incur charges.")
    parser.add_argument("--model")
    args = parser.parse_args()
    key = None
    if args.mode == "online" and not os.getenv("OPENAI_API_KEY"):
        key = getpass("OpenAI API key (hidden): ")
    if args.mode == "gemini" and not os.getenv("GEMINI_API_KEY"):
        key = getpass("Google Gemini API key (hidden): ")
    modes = ["off", "mock-local", "mock-online"] if args.mode == "offline" else [args.mode]
    with TemporaryDirectory() as directory:
        for mode in modes:
            model = args.model or ({"online": ONLINE_MODEL, "gemini": GEMINI_MODEL}.get(mode, MODEL))
            run(mode, model, key, Path(directory) / mode)
