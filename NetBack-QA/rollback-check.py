"""Controlled checkpoint tests on the disposable Ubuntu VM, using the installed NetBack."""
import argparse
from contextlib import closing
import json
import os
import signal

from netback.collector import collect, load_policy
from netback.history import History
from netback.nm import NetworkManager
from netback.repair import repair
from netback.rules import classify
from netback.setup import settings_path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("case", choices=["rollback", "crash"])
args = parser.parse_args()
p = load_policy(settings_path())
device = p["repair_device"]
before = collect(device, p)
if device != "enp0s3" or before.resolvers != ["127.0.0.77"] or classify(before)[0] != "dns_drift":
    parser.exit(2, "Requires the injected DNS fault on enp0s3. No test change made.\n")
if input(f"{args.case} on {device} in the disposable VM. Type TEST: ") != "TEST":
    parser.exit(2, "Cancelled.\n")

class TestAdapter(NetworkManager):
    def apply(self, settings, version, servers):
        super().apply(settings, version, servers)
        observed = collect(device, p)
        if observed.resolvers != servers:
            raise ValueError("Could not observe the requested DNS change")
        print("Observed active recovery DNS:", observed.resolvers, flush=True)
        if args.case == "crash":
            os.kill(os.getpid(), signal.SIGKILL)
        raise RuntimeError("QA forced a failure after observing the live change")

history = History()
with closing(history.db), history.lock(device):
    # Keep synthetic failure injection out of daily repair history.
    result = repair(device, p, True, adapter=TestAdapter)
print(json.dumps(result, indent=2))
if result["outcome"] != "rolled_back" or "QA forced" not in result["reason"]:
    parser.exit(1, "Rollback test incomplete. Inspect and clean up.\n")
