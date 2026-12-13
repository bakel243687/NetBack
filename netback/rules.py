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


def classify(e):
    if e.link is False:
        return "link_down", "The selected interface reports no carrier."
    if e.portal is True:
        return "portal_detected", "NetworkManager reports a captive portal. Complete the network sign-in and diagnose again."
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
