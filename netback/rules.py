"""Classify one observation. Missing evidence must stay inconclusive."""
from dataclasses import dataclass, field


@dataclass
class Evidence:
    device: str
    profile: str = ""
    supported: bool = False
    link: bool | None = None
    dhcp: bool | None = None
    address: bool | None = None
    route: bool | None = None
    tcp: bool | None = None
    dns: str = "unknown"
    drift: bool | None = None
    notes: list[str] = field(default_factory=list)
    resolvers: list[str] | None = None
    addresses: list[str] | None = None
    default_gateways: list[str] | None = None
    approved_dns: str | None = None
    portal: bool | None = None
    host_dns: str | None = None
    link_servers: list[str] | None = None
    peers: dict = field(default_factory=dict)
    path: dict = field(default_factory=dict)
    metric_auto: bool | None = None
    blocked: str = ""
    routing: dict = field(default_factory=dict)

    def __post_init__(self):
        r = self.routing
        if not isinstance(r, dict) or (r and (
                not {"peer","peer_metric","metric","baseline","endpoint_device","bound_tcp","stable"} <= r.keys()
                or any(type(r[k]) is not int for k in ("metric","peer_metric"))
                or (r["baseline"] is not None and type(r["baseline"]) is not int)
                or type(r["stable"]) is not bool)):
            raise ValueError("Invalid routing evidence")


def classify(e):
    if e.link is False:
        return "link_down", "The selected interface reports no carrier."
    if e.portal is True:
        return "portal_detected", "NetworkManager reports a captive portal. Complete the network sign-in and diagnose again."
    if e.routing and e.routing.get("stable"):
        r = e.routing
        if (r["baseline"] is not None and r["metric"] > r["peer_metric"]
                and r["metric"] > r["baseline"] and r["endpoint_device"] == r["peer"]):
            return "route_priority_drift", e.blocked
        return "route_conflict", e.blocked
    if e.route is False and e.address and (e.peers or e.dhcp is False):
        return "route_missing", e.blocked or "The selected connection has no IPv4 default route."
    if e.blocked:
        return "unsupported", e.blocked
    if not e.supported:
        return "unsupported", "The selected device and profile could not be verified as a trusted wired connection."
    if e.link is True and e.dhcp is True and (e.address is False or e.route is False):
        return "likely_dhcp", "The DHCP profile has carrier but lacks a usable IPv4 address or default route."
    if e.tcp is False and e.dns == "expected":
        return "endpoint_unreachable", "Name lookup works. The configured TCP service did not accept a connection."
    if not all((e.link, e.address, e.route, e.tcp)):
        return "inconclusive", "IPv4 connectivity to the configured TCP service has not been established."
    if e.approved_dns == "no_reply" and e.dns == "timeout" and e.drift is False:
        return "dns_unreachable", "The configured lookup timed out and the approved resolver did not reply."
    if e.approved_dns in ("no_reply", "negative", "unexpected", "unverified"):
        return "resolver_unconfirmed", "The approved primary DNS server could not confirm the expected answer. Check its route and service."
    if e.peers:
        if e.link_servers != e.resolvers:
            return "inconclusive", "The link resolver and NetworkManager DNS lists differ. Check overrides."
        if e.dns == "expected" and e.host_dns == "expected":
            return "healthy", "The selected DNS server, TCP endpoint and host lookup all passed."
        if e.drift and e.dns in ("failed", "timeout") and e.approved_dns == "expected":
            return "dns_drift", "The selected link's DNS failed twice. The approved resolver answered on this path."
        return "inconclusive", "The selected link and host observations cannot confirm a safe repair."
    if e.dns == "expected":
        return "healthy", "The lab TCP endpoint responded and the OS lookup returned the expected address."
    if e.dns == "timeout" and e.drift is True and e.approved_dns == "expected":
        return "dns_drift", "Two system lookups timed out. The approved resolver answered and the active DNS settings differ."
    if e.dns == "timeout":
        return "dns_timeout", "The system name lookup timed out twice. The evidence does not justify replacing DNS."
    if e.dns == "failed" and e.drift is True:
        return "dns_drift", "The TCP service responded, two OS lookups failed, and active DNS differs from approved DNS."
    return "inconclusive", "The DNS observations do not establish a local DNS configuration fault."


def guidance(e):
    code, reason = classify(e)
    cause = "The measurements do not isolate a cause."
    action = "Check the trusted profile and repeat the measurements."
    eligibility = "Blocked until the checks establish a safe action."
    evidence = list(e.notes)
    if e.routing:
        r = e.routing
        evidence = [f"{e.device} metric {r['metric']}, {r['peer']} metric {r['peer_metric']}.",
                    f"Endpoint path: {r['endpoint_device'] or 'unknown'}. TCP bound to {e.device}: {r['bound_tcp']}.",
                    "DNS list differs from approval." if e.drift else "DNS list matches approval. Resolver reachability unverified."]
        if r["baseline"] is not None:
            evidence.append(f"Saved healthy metric: {r['baseline']}.")
        if code=="route_priority_drift":
            cause = "The endpoint moved away from the saved healthy path. Failover may be intentional."
            if e.metric_auto and r["metric"]-r["baseline"]==20000:
                cause += " The +20000 change is consistent with a connectivity penalty, but its trigger is unconfirmed."
        elif code=="route_conflict":
            cause = "The default routes compete. A change from a healthy path is unconfirmed."
        action = "Check whether failover was intended. Run netback recheck to request a connectivity reassessment."
        eligibility = "No automatic DNS, DHCP or route changes while paths compete."
    elif code=="healthy":
        cause, action, eligibility = "No fault observed.", "No action needed.", "No repair needed."
    elif code in ("dns_drift","likely_dhcp"):
        cause = reason
        action = "Preview repair to check profile permissions and recent failures."
        eligibility = "Requires an eligible preview and explicit approval."
    elif code=="link_down":
        action = "Check the cable or virtual adapter and reconnect it."
    elif code=="portal_detected":
        action = "Complete network sign-in and scan again."
    elif code in ("dns_timeout","resolver_unconfirmed","dns_unreachable"):
        action = "Check resolver reachability and DNS routing before changing servers."
    elif code=="route_missing":
        action = "Check the IPv4 gateway and DHCP lease on the selected connection."
    elif code=="endpoint_unreachable":
        action = "Check the configured service and its route. DNS answered."
    if not evidence:
        evidence = [reason]
    return dict(problem=code,evidence=evidence,likely_cause=cause,
                recommended_action=action,recovery=eligibility)


def describe_issue(e):
    g = guidance(e)
    return "\n".join([*g["evidence"],g["likely_cause"],g["recommended_action"],g["recovery"]])
