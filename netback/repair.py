"""One temporary IPv4 DNS repair per invocation."""
import time

from .collector import collect
from .nm import NetworkManager
from .rules import classify


def repair(device, policy, apply=False, *, adapter=NetworkManager, observe=collect, pause=time.sleep,
           clock=time.monotonic):
    def result(outcome, reason):
        return {"source": "live", "device": device, "outcome": outcome, "reason": reason}

    def is_drift(e):
        return e.profile == policy["profile"] and classify(e)[0] == "dns_drift"

    before = observe(device, policy)
    diagnosis, reason = classify(before)
    if not is_drift(before):
        return result("no_safe_action", f"{diagnosis}: {reason}")
    if policy.get("repair_device") != device:
        return result("no_safe_action", "The policy has no DNS repair approval for this interface.")
    if not apply:
        return result("would_repair", "Restore approved IPv4 DNS on the active connection.")
    checkpoint = None
    try:
        nm = adapter(device)
        original, version = nm.snapshot()
        identity = original["connection"]
        if (identity["uuid"].unpack() != policy["profile"] or not version
                or identity["type"].unpack() != "802-3-ethernet"):
            return result("no_safe_action", "The active settings do not match the approved wired profile.")
        guarded_at = clock()
        checkpoint = nm.checkpoint()
        if not checkpoint or checkpoint == "/":
            return result("no_safe_action", "NetworkManager did not return a checkpoint.")
        current = observe(device, policy)
        if not is_drift(current) or current.resolvers != before.resolvers:
            nm.commit(checkpoint)
            return result("no_safe_action", "DNS evidence changed before reapply.")
        if clock() - guarded_at > 55:
            nm.commit(checkpoint)
            return result("no_safe_action", "Insufficient checkpoint time remains.")
        nm.apply(original, version, policy["resolvers"])
        for _ in range(2):
            pause(1)
            e = observe(device, policy)
            if (classify(e)[0] != "healthy" or e.profile != before.profile or
                    e.resolvers != policy["resolvers"] or e.dhcp != before.dhcp):
                raise RuntimeError("Required post-repair checks did not pass.")
        if clock() - guarded_at > 80:
            raise RuntimeError("Verification exceeded the commit deadline.")
        nm.commit(checkpoint)
        return result("repaired", "Both verification rounds passed on the approved profile.")
    except Exception as exc:
        if checkpoint is None:
            return result("no_safe_action", f"Preflight or checkpoint failed: {exc}")
        try:
            ok = nm.rollback(checkpoint)
            restored, _ = nm.snapshot()
            e = observe(device, policy)
            health = all(getattr(e, k) == getattr(before, k) for k in
                         ("supported", "profile", "link", "address", "route", "tcp", "dhcp", "resolvers"))
            if ok and original == restored and health and e.dns in ("failed", "expected"):
                return result("rolled_back", f"{exc} Original settings and baseline checks confirmed.")
        except Exception as rollback_error:
            return result("rollback_unverified", f"{exc} Restoration could not be confirmed: {rollback_error}")
        return result("rollback_unverified", f"{exc} Prior settings or baseline checks could not be confirmed.")
