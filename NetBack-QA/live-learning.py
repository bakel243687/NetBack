"""Opt-in Ubuntu VM test. Force two real OS lookup failures after DNS application."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from netback.collector import collect, load_policy, output
from netback.history import History
from netback.nm import NetworkManager
from netback.repair import repair, same_route
from dataclasses import asdict
from netback.rules import classify
from netback.setup import settings_path


def require(condition, message):
    if not condition:
        raise SystemExit("INCOMPLETE: " + message)


class TracedHistory(History):
    def suppressed(self, key):
        decision = super().suppressed(key)
        print(json.dumps(dict(context_checked=key[:16], suppression=decision)), flush=True)
        return decision


def inspect_preview(device, policy, history):
    samples = []
    def observe(dev, p):
        evidence = collect(dev, p)
        key = history.key(p, "restore_dns", evidence)
        rows = history.db.execute("SELECT context, score, time FROM events ORDER BY rowid DESC LIMIT 5")
        samples.append(dict(diagnosis=classify(evidence)[0], dns=evidence.dns,
            approved=evidence.approved_dns, host=evidence.host_dns, drift=evidence.drift,
            blocked=evidence.blocked, tcp=evidence.tcp, context=key[:16],
            records=[dict(context=r["context"][:16], same_context=r["context"]==key,
                          score=r["score"], time=r["time"]) for r in rows]))
        return evidence
    preview = repair(device, policy, False, history=history, observe=observe)
    print(json.dumps(dict(preview=preview, observations=samples)), flush=True)
    require(preview["outcome"] == "suppressed",
            "Expected suppressed preview. Got " + preview["outcome"] + " / " + preview["reason"])


def traced_run(device, policy, history, adapter, number):
    samples = []
    def observe(dev, p):
        current = collect(dev, p)
        samples.append(current)
        return current
    result = repair(device, policy, True, history=history, adapter=adapter, observe=observe)
    if len(samples) >= 2:
        before, current = samples[:2]
        a, b = asdict(before), asdict(current)
        delta = {k: [a[k], b[k]] for k in a if a[k] != b[k] and k != "notes"}
        print(json.dumps(dict(preflight=number, diagnoses=[classify(before), classify(current)],
            same_route=same_route(before,current), same_profile=before.profile==current.profile,
            same_peers=before.peers==current.peers, same_dns=before.resolvers==current.resolvers,
            changes=delta)), flush=True)
    elif samples:
        print(json.dumps(dict(initial=number, diagnosis=classify(samples[0]))),flush=True)
    return result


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
            history = TracedHistory(Path(root) / "test")
            with closing(history.db), history.lock(device):
                if number == 3:
                    inspect_preview(device, policy, history)
                def adapter(name):
                    if number == 3:
                        raise RuntimeError("Unexpected adapter request on attempt three")
                    return Challenge(name)
                result = traced_run(device, policy, history, adapter, number)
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
