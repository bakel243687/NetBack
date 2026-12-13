"""Disposable VM acceptance case. Run as a module from the checkout."""
import argparse
import os
import signal

from netback.collector import load_policy
from netback.nm import NetworkManager
from netback.repair import repair


class InterruptAfterApply(NetworkManager):
    def apply(self, settings, version, servers):
        super().apply(settings, version, servers)
        print("Reapply returned. Terminating the test process now.", flush=True)
        os.kill(os.getpid(), signal.SIGKILL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--policy", required=True)
    args = parser.parse_args()
    result = repair(args.device, load_policy(args.policy), True, adapter=InterruptAfterApply)
    parser.exit(1, "Crash point was not reached: " + result["reason"] + "\n")
