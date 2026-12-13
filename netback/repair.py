"""Run one policy-approved repair or healthy-baseline DNS trial."""
import time

from .collector import collect
from .nm import NetworkManager
from .rules import classify


def same_route(before, current):
    if (before.path != current.path or before.addresses != current.addresses
            or before.metric_auto != current.metric_auto):
        return False
    if before.default_gateways == current.default_gateways:
        return True
    # NetworkManager can penalize an automatic route by 20000 while DNS is down.
    if (not before.metric_auto or not before.supported or not current.supported
            or not before.path or not before.tcp or not current.tcp
            or len(before.default_gateways or []) != 1 or len(current.default_gateways or []) != 1):
        return False
    old_gateway, _, old_metric = before.default_gateways[0].partition("@")
    new_gateway, _, new_metric = current.default_gateways[0].partition("@")
    return bool(old_gateway and old_gateway == new_gateway
                and old_metric.isdecimal() and new_metric.isdecimal()
                and abs(int(old_metric) - int(new_metric)) == 20000)


def restoration_mismatches(original, restored, before, current):
    if current.blocked:
        return [f"{current.blocked} Routes {before.default_gateways} -> {current.default_gateways}"]
    differences = []
    for group in sorted(original.keys() | restored.keys()):
        if group not in original or group not in restored:
            differences.append(group)
            continue
        old, new = original[group], restored[group]
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) != new.get(key):
                differences.append(f"{group}.{key}")
    for field in ("supported", "profile", "link", "address", "route", "tcp", "dhcp",
                  "resolvers", "addresses", "peers", "blocked", "link_servers"):
        if getattr(current, field) != getattr(before, field):
            differences.append(field)
    if not same_route(before, current):
        differences.append(f"route {before.default_gateways} -> {current.default_gateways} "
                           f"({before.path} -> {current.path})")
    if current.dns not in (before.dns, "expected"):
        differences.append("dns")
    return differences


def verify_restoration(nm, original, before, policy, observe, pause, clock):
    # CheckpointRollback can return while the connection is still reactivating.
    deadline = clock() + 15
    for attempt in range(12):
        if attempt:
            pause(1)
        try:
            if not nm.activated():
                detail = "device is still reactivating"
            else:
                restored, _ = nm.snapshot()
                current = observe(before.device, policy)
                differences = restoration_mismatches(original, restored, before, current)
                if not differences:
                    return None, current.default_gateways
                detail = "mismatched fields: " + ", ".join(differences)
        except Exception as error:
            detail = f"observation failed: {error}"
        if clock() >= deadline:
            break
    return detail, None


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
    attempted_dns = False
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
        if (candidate(current) != action or current.resolvers != before.resolvers
                or current.peers != before.peers or not same_route(before, current)):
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
            attempted_dns = True
            nm.apply(original, version, policy["resolvers"])
        for _ in range(2):
            pause(1)
            e = observe(device, policy)
            if e.peers != before.peers:
                raise RuntimeError("Secondary interface state changed during verification.")
            if e.blocked:
                raise RuntimeError(e.blocked)
            if action != "reactivate_dhcp" and e.supported and not same_route(before, e):
                raise RuntimeError(f"Selected path changed: {before.default_gateways} -> {e.default_gateways}.")
            if (classify(e)[0] != "healthy" or e.profile != before.profile or
                    (action != "reactivate_dhcp" and e.resolvers != policy["resolvers"]) or e.dhcp != before.dhcp):
                failure_confirmed = (e.supported and e.profile == before.profile and
                                     (e.dns in ("failed", "unexpected") or classify(e)[0] == "likely_dhcp"))
                raise RuntimeError("Required post-repair checks did not pass.")
        if clock() - guarded_at > 80:
            raise RuntimeError("Verification exceeded the commit deadline.")
        attempted_dns = False
        nm.commit(checkpoint)
        return finish("repaired", "Both verification rounds passed on the approved profile.", 1)
    except Exception as exc:
        if checkpoint is None:
            return result("no_safe_action", f"Preflight or checkpoint failed: {exc}")
        # Full checkpoint rollback may reactivate the device and reorder defaults.
        # Keep the daemon timeout armed until the DNS-only undo is verified.
        fallback = ""
        if attempted_dns and clock() - guarded_at < 55:
            try:
                if nm.restore_dns(original, policy["resolvers"]) is True:
                    detail, gateways = verify_restoration(nm, original, before, policy, observe, pause, clock)
                    if not detail and clock() - guarded_at < 80:
                        nm.commit(checkpoint)
                        return finish("rolled_back", f"{exc} DNS restored in place on {device}. "
                                      f"Verified routes: {before.default_gateways} -> {gateways}.",
                                      -1 if failure_confirmed else 0)
                    fallback = detail or "Verification deadline reached."
            except Exception as error:
                fallback = str(error)
        if fallback:
            exc = f"{exc} In-place recovery incomplete: {fallback}."
        try:
            if not nm.rollback(checkpoint):
                return finish("rollback_unverified", f"{exc} NetworkManager did not confirm rollback "
                              f"for {device} on {checkpoint}.")
            detail, gateways = verify_restoration(nm, original, before, policy, observe, pause, clock)
        except Exception as rollback_error:
            return finish("rollback_unverified", f"{exc} Rollback of {checkpoint} raised: {rollback_error}")
        if detail:
            return finish("rollback_unverified", f"{exc} Could not verify {checkpoint} on {device}: {detail}.")
        return finish("rolled_back", f"{exc} Original settings and baseline checks confirmed on {checkpoint}. "
                      f"Routes before and after: {before.default_gateways} -> {gateways}.",
                      -1 if failure_confirmed else 0)
