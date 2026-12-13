"""Run one policy-approved repair or healthy-baseline DNS trial."""
import time

from .collector import collect
from .nm import NetworkManager
from .rules import classify


def repair(device, policy, apply=False, *, adapter=NetworkManager, observe=collect, pause=time.sleep,
           clock=time.monotonic, history=None, trial=False):
    def result(outcome, reason):
        return {"source": "live", "device": device, "outcome": outcome, "reason": reason}

    def candidate(e):
        if e.profile != policy["profile"]:
            return None
        fault = classify(e)[0]
        if trial:
            return "trial_dns" if policy.get("allow_dns", True) and fault == "healthy" and e.drift is True else None
        if fault == "dns_drift" and policy.get("allow_dns", True):
            return "restore_dns"
        if fault == "likely_dhcp" and policy.get("allow_dhcp") is True:
            trigger = policy.get("dhcp_trigger", "either")
            if trigger == "either" or (trigger == "route" and e.route is False) or (trigger == "address" and e.address is False):
                return "reactivate_dhcp"
        return None

    before = observe(device, policy)
    diagnosis, reason = classify(before)
    action = candidate(before)
    if not action:
        return result("no_safe_action", f"{diagnosis}: {reason}")
    if policy.get("repair_device") != device:
        return result("no_safe_action", "The policy has no repair approval for this interface.")
    key = history.key(policy, action, before) if history else None
    if history and history.suppressed(key):
        return result("suppressed", "Two verified failures in this context within the retention window.")
    if not apply:
        return result("would_repair", action)
    started = clock()
    failure_confirmed = False

    def finish(outcome, reason, score=0):
        response = result(outcome, reason)
        response["action"] = action
        if history:
            try:
                history.record(key, before.profile, diagnosis, action, outcome, score,
                               int(1000 * (clock() - started)))
            except Exception as exc:
                response["history_error"] = str(exc)
        return response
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
        if candidate(current) != action or (current.resolvers, current.addresses, current.default_gateways) != (
                before.resolvers, before.addresses, before.default_gateways):
            nm.commit(checkpoint)
            return result("no_safe_action", "Profile evidence changed during preflight.")
        if clock() - guarded_at > 55:
            nm.commit(checkpoint)
            return result("no_safe_action", "Insufficient checkpoint time remains.")
        if action == "reactivate_dhcp":
            latest, current_version = nm.snapshot()
            if current_version != version or latest != original or original["ipv4"]["method"].unpack() != "auto":
                raise RuntimeError("Applied DHCP settings changed during preflight.")
            nm.reactivate(policy["profile"])
            # Activation returns before DHCP completes. Poll without reissuing the action.
            for _ in range(12):
                pause(1)
                lease = observe(device, policy)
                if lease.supported and lease.profile == before.profile and lease.address and lease.route:
                    break
                if clock() - guarded_at >= 55:
                    break
        else:
            nm.apply(original, version, policy["resolvers"])
        for _ in range(2):
            pause(1)
            e = observe(device, policy)
            if (classify(e)[0] != "healthy" or e.profile != before.profile or
                    (action != "reactivate_dhcp" and e.resolvers != policy["resolvers"]) or e.dhcp != before.dhcp):
                failure_confirmed = (e.supported and e.profile == before.profile and
                                     (e.dns in ("failed", "unexpected") or classify(e)[0] == "likely_dhcp"))
                raise RuntimeError("Required post-repair checks did not pass.")
        if clock() - guarded_at > 80:
            raise RuntimeError("Verification exceeded the commit deadline.")
        nm.commit(checkpoint)
        return finish("repaired", "Both verification rounds passed on the approved profile.", 1)
    except Exception as exc:
        if checkpoint is None:
            return result("no_safe_action", f"Preflight or checkpoint failed: {exc}")
        try:
            ok = nm.rollback(checkpoint)
            restored, _ = nm.snapshot()
            e = observe(device, policy)
            health = all(getattr(e, k) == getattr(before, k) for k in
                         ("supported", "profile", "link", "address", "route", "tcp", "dhcp", "resolvers",
                          "addresses", "default_gateways"))
            if ok and original == restored and health and (e.dns == before.dns or e.dns == "expected"):
                return finish("rolled_back", f"{exc} Original settings and baseline checks confirmed.",
                              -1 if failure_confirmed else 0)
        except Exception as rollback_error:
            return finish("rollback_unverified", f"{exc} Restoration could not be confirmed: {rollback_error}")
        return finish("rollback_unverified", f"{exc} Prior settings or baseline checks could not be confirmed.")
