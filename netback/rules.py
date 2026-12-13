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


def classify(e):
    if not e.supported:
        return "unsupported", "The selected device and profile could not be verified as an isolated wired lab connection."
    if e.link is False:
        return "link_down", "The selected interface reports no carrier."
    if e.link is True and e.dhcp is True and (e.address is False or e.route is False):
        return "likely_dhcp", "The DHCP profile has carrier but lacks a usable IPv4 address or default route."
    if not all((e.link, e.address, e.route, e.tcp)):
        return "inconclusive", "IPv4 connectivity to the configured TCP service has not been established."
    if e.dns == "expected":
        return "healthy", "The lab TCP endpoint responded and the OS lookup returned the expected address."
    if e.dns == "failed" and e.drift is True:
        return "dns_drift", "The TCP service responded, two OS lookups failed, and active DNS differs from approved DNS."
    return "inconclusive", "The DNS observations do not establish a local DNS configuration fault."
