"""Opt-in Ubuntu VM test. Force two real OS lookup failures after DNS application."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from netback.collector import collect, load_policy, output
from netback.history import History
from netback.nm import NetworkManager
from netback.repair import repair
from netback.rules import classify
from netback.setup import settings_path


def require(condition, message):
    if not condition:
        raise SystemExit("INCOMPLETE: " + message)


def main():
    device = "enp0s3"
    policy = load_policy(settings_path())
    require(policy.get("repair_device") == device and policy["hostname"] == "a.root-servers.net",
            "Use the Internet test profile on the disposable VM.")
    require(input("Two real DNS writes and rollback tests in the disposable VM. Type TEST: ") == "TEST",
            "cancelled")
    subprocess.run(["sudo", "-v"], check=True)
    saved = output("nmcli", "-g", "ipv4.dns", "con", "show", "uuid", policy["profile"])
    counts = dict(checkpoints=0, writes=0, overrides=0)
    injected = ["127.0.0.77"]

    def check_fault():
        evidence = collect(device, policy)
        require(evidence.resolvers == injected and classify(evidence)[0] == "dns_drift"
                and evidence.approved_dns == "expected" and evidence.dns == "failed",
                "Expected the isolated injector fault and working approved resolver.")
        require(output("nmcli", "-g", "ipv4.dns", "con", "show", "uuid", policy["profile"]) == saved,
                "Saved DNS differs from the original profile.")

    class Challenge(NetworkManager):
        def checkpoint(self):
            counts["checkpoints"] += 1
            return super().checkpoint()

        def apply(self, settings, version, servers):
            counts["writes"] += 1
            super().apply(settings, version, servers)
            observed = collect(device, policy)
            if observed.resolvers != servers or classify(observed)[0] != "healthy":
                raise RuntimeError("Could not confirm healthy recovery DNS before the challenge.")
            # Redirect only this link's system resolver to the running QA DNS server.
            # Normal verification now observes a real failure via getent.
            subprocess.run(["sudo", "-n", "resolvectl", "dns", device, injected[0]], check=True, timeout=8)
            subprocess.run(["sudo", "-n", "resolvectl", "flush-caches"], check=True, timeout=8)
            counts["overrides"] += 1

    with TemporaryDirectory() as root:
        for number in (1, 2, 3):
            check_fault()
            history = History(Path(root) / "test")
            with closing(history.db), history.lock(device):
                if number == 3:
                    preview = repair(device, policy, False, history=history)
                    require(preview["outcome"] == "suppressed", "Preview did not suppress. Stopping here.")
                def adapter(name):
                    if number == 3:
                        raise RuntimeError("Unexpected adapter request on attempt three")
                    return Challenge(name)
                result = repair(device, policy, True, history=history, adapter=adapter)
                scores = [row["score"] for row in history.rows(5)]
            print(json.dumps(dict(attempt=number, result=result, scores=scores, counts=counts)), flush=True)
            total = min(number, 2)
            expected = "rolled_back" if number < 3 else "suppressed"
            require(result["outcome"] == expected and scores == [-1] * total
                    and all(value == total for value in counts.values()), "Unexpected outcome, score or count.")
            check_fault()
    print("PASS: two verified failures, third call suppressed before any adapter operation.")


if __name__ == "__main__":
    try:
        main()
    finally:
        print("Run this injection's restore.sh now, including after any failure.")
