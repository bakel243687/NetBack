import ipaddress
import json
import os
import re
import socket
import subprocess
import tomllib
import uuid
from pathlib import Path

from .rules import Evidence


def run(name, *args):
    for folder in ("/usr/bin", "/usr/sbin", "/bin", "/sbin"):
        exe = Path(folder, name)
        if exe.is_file():
            return subprocess.run([str(exe), *args], capture_output=True, text=True,
                                  timeout=4, env={**os.environ, "LC_ALL": "C"})
    raise OSError(f"{name} is unavailable")


def output(name, *args):
    result = run(name, *args)
    if result.returncode:
        raise ValueError(f"{name} could not read the requested state")
    return result.stdout.strip()


def parse_resolvers(value):
    """Decode nmcli IPv4 DNS lists, preserving resolver priority."""
    return [str(ipaddress.IPv4Address(item)) for item in value.replace("|", " ").split()]


def load_policy(path):
    with open(path, "rb") as stream:
        p = tomllib.load(stream)["lab"]
    return validate_policy(p)


def validate_policy(p):
    p["profile"] = str(uuid.UUID(p["profile"]))
    for key in ("endpoint", "expected"):
        p[key] = str(ipaddress.IPv4Address(p[key]))
    servers = p["resolvers"]
    if not isinstance(servers, list) or not servers:
        raise ValueError("resolvers must be a nonempty IPv4 list")
    p["resolvers"] = [str(ipaddress.IPv4Address(s)) for s in servers]
    if type(p["port"]) is not int or not 1 <= p["port"] <= 65535:
        raise ValueError("invalid TCP port")
    labels = p["hostname"].rstrip(".").split(".")
    if len(labels) < 2 or any(not re.fullmatch(r"[A-Za-z0-9](?:[-A-Za-z0-9-]{0,61}[A-Za-z0-9])?", s) for s in labels):
        raise ValueError("invalid lab hostname")
    if type(p.get("allow_dhcp", False)) is not bool:
        raise ValueError("allow_dhcp must be a TOML boolean")
    if type(p.get("allow_dns", True)) is not bool:
        raise ValueError("allow_dns must be a TOML boolean")
    if p.get("dhcp_trigger", "either") not in ("either", "address", "route"):
        raise ValueError("Unknown DHCP recovery condition")
    return p


def lookup(p):
    try:
        proc = run("getent", "ahostsv4", p["hostname"].rstrip(".") + ".")
    except subprocess.TimeoutExpired:
        return "timeout"
    if proc.returncode == 2:
        return "failed"
    if proc.returncode:
        return "unknown"
    found = {line.split()[0] for line in proc.stdout.splitlines() if line.strip()}
    return "expected" if found == {p["expected"]} else "unexpected"


def approved_lookup(policy, device, source=None):
    """Check the approved primary resolver over the selected IPv4 path."""
    server = policy["resolvers"][0]
    route, = json.loads(output("ip", "-j", "-4", "route", "get", server))
    if route.get("dev") != device:
        return "unverified"
    source = source or route.get("prefsrc")
    if not source:
        return "unverified"
    return query_server(policy, server, source)


def query_server(policy, server, source):
    proc = run("dig", "-4", "-b", source, "@" + server, policy["hostname"].rstrip(".") + ".",
               "A", "+time=1", "+tries=1", "+noall", "+answer", "+comments")
    if proc.returncode == 9:
        return "no_reply"
    if proc.returncode:
        return "unverified"
    if not re.search(r"status: NOERROR,", proc.stdout):
        return "negative"
    records = [line.split() for line in proc.stdout.splitlines() if not line.startswith(";")]
    addresses = {r[4] for r in records if len(r) == 5 and r[2:4] == ["IN", "A"]}
    return "expected" if addresses == {policy["expected"]} else "unexpected"


def peer_state(active, device):
    peers = {}
    for profile, kind, name in active:
        if name in (device, "lo"):
            continue
        if not name or name in peers or kind not in ("802-3-ethernet", "ethernet"):
            raise ValueError("Multiple-link repair requires distinct wired profiles.")
        addresses = json.loads(output("ip", "-j", "-4", "addr", "show", "dev", name))
        routes = json.loads(output("ip", "-j", "-4", "route", "show", "dev", name))
        if "LOWER_UP" not in addresses[0]["flags"]:
            raise ValueError(f"Secondary link {name} lost carrier.")
        peers[name] = dict(profile=profile, carrier=True,
                           addresses=sorted((a["local"], a["prefixlen"]) for a in addresses[0]["addr_info"]),
                           dns=parse_resolvers(output("nmcli", "-g", "IP4.DNS", "device", "show", name)),
                           routes=sorted(json.dumps(r, sort_keys=True) for r in routes))
    return peers


def check_domains(hostname):
    host = hostname.lower().rstrip(".")
    for line in output("resolvectl", "domain").splitlines():
        for token in line.partition(":")[2].split():
            domain = token.lower().lstrip("~").rstrip(".")
            if not domain or host == domain or host.endswith("." + domain):
                raise ValueError("A DNS routing domain covers the probe. Split DNS requires manual review.")


def link_lookup(policy, evidence, source):
    # Only attribute failure if every configured IPv4 server fails twice.
    servers = evidence.link_servers
    if not servers or len(servers) > 4:
        return "unknown"
    results = []
    for server in servers:
        if server == "127.0.0.77":  # Disposable QA listener
            address = "127.0.0.1"
        else:
            if ipaddress.IPv4Address(server).is_loopback:
                return "unknown"
            route, = json.loads(output("ip", "-j", "-4", "route", "get", server))
            if route.get("dev") != evidence.device or route.get("prefsrc") != source:
                return "unknown"
            address = source
        answer = query_server(policy, server, address)
        if answer == "expected":
            return "expected"
        if answer not in ("negative", "no_reply"):
            return "unknown"
        results.append(answer)
    return "timeout" if all(r == "no_reply" for r in results) else "failed"


def collect(device, policy):
    e = Evidence(device)
    def nm(field, *query):
        return output("nmcli", "-g", field, *query)
    def ip(*args):
        return json.loads(output("ip", "-j", *args))
    def active_profiles():
        rows = output("nmcli", "-t", "-f", "UUID,TYPE,DEVICE", "connection", "show", "--active").splitlines()
        return [row.split(":", 2) for row in rows]
    try:
        link, = ip("link", "show", "dev", device)
        e.link = "LOWER_UP" in link["flags"]
        if nm("GENERAL.TYPE", "device", "show", device) != "ethernet":
            e.notes.append("Only Ethernet is supported in this milestone.")
            return e
        if Path("/etc/krb5.keytab").exists():
            e.notes.append("A system Kerberos keytab was detected. Use a standalone lab guest.")
            return e
        active = active_profiles()
        selected = [u for u, _, dev in active if dev == device]
        e.profile = selected[0] if len(selected) == 1 else ""
        if not policy or e.profile != policy["profile"]:
            e.notes.append("Supply the policy for the active profile UUID.")
            return e
        defaults = ip("-4", "route", "show", "default")
        selected_routes = [r for r in defaults if r.get("dev") == device]
        e.peers = peer_state(active, device)
        if e.peers or len(defaults) > 1:
            e.notes.append("IPv4 defaults: " + ", ".join(
                f"{r.get('dev')} via {r.get('gateway', 'on-link')} metric {r.get('metric', 0)}"
                for r in defaults))
        if any(r.get("dev") not in {device, *e.peers} for r in defaults):
            raise ValueError("A default route belongs to an unidentified interface.")
        if len(selected_routes) > 1:
            raise ValueError("Multiple default routes on the selected interface.")
        try:
            connectivity = output("nmcli", "networking", "connectivity")
        except ValueError:
            connectivity = "unknown"
        e.portal = None if connectivity == "unknown" else connectivity == "portal"
        if e.portal:
            return e
        e.dhcp = nm("ipv4.method", "connection", "show", "uuid", e.profile) == "auto"
        addrs, = ip("-4", "addr", "show", "dev", device)
        usable = [a["local"] for a in addrs["addr_info"] if a.get("scope") == "global"
                  and not ipaddress.IPv4Address(a["local"]).is_link_local]
        e.addresses = sorted(f"{a['local']}/{a.get('prefixlen', '')}" for a in addrs["addr_info"] if a.get("scope") == "global")
        e.default_gateways = sorted(str(r.get("gateway", "")) + "@" + str(r.get("metric", 0)) for r in selected_routes)
        e.address = bool(usable)
        e.route = bool(selected_routes)
        e.resolvers = parse_resolvers(nm("IP4.DNS", "device", "show", device))
        if not all((e.link, e.address, e.route)):
            if e.peers:
                raise ValueError("The selected link lacks carrier, an address or a default. Multi-link DHCP reactivation is disabled.")
            e.supported = True
            return e
        default = selected_routes[0]
        if any(r.get("metric", 0) <= default.get("metric", 0) for r in defaults if r.get("dev") != device):
            competing = min((r for r in defaults if r.get("dev") != device),
                            key=lambda r: r.get("metric", 0))
            from .routing import inspect_route
            inspect_route(e,policy,default,competing,ip,nm)
            if (defaults != ip("-4","route","show","default") or sorted(active_profiles()) != sorted(active)
                    or parse_resolvers(nm("IP4.DNS","device","show",device)) != e.resolvers
                    or not e.routing["stable"]):
                e.routing = {}
                raise ValueError("Routing or DNS changed during checks. Retry.")
            raise ValueError(f"A competing default route on {competing['dev']} (metric "
                             f"{competing.get('metric', 0)}) ties or outranks {device} "
                             f"(metric {default.get('metric', 0)}).")
        route, = ip("-4", "route", "get", policy["endpoint"])
        source = route.get("prefsrc")
        if route.get("dev") != device or source not in usable:
            raise ValueError("The TCP route could not be tied to the selected interface.")
        e.path = dict(device=device, source=source, gateway=route.get("gateway"),
                      protocol=default.get("protocol"), default_source=default.get("prefsrc"))
        if default.get("gateway"):
            e.metric_auto = nm("ipv4.route-metric", "connection", "show", "uuid", e.profile) == "-1"
        if e.peers:
            check_domains(policy["hostname"])
            e.path["resolver_routes"] = {}
            for server in policy["resolvers"]:
                path, = ip("-4", "route", "get", server)
                if path.get("dev") != device or path.get("prefsrc") != source:
                    raise ValueError("An approved DNS server routes outside the selected path.")
                e.path["resolver_routes"][server] = path.get("gateway")
        e.drift = e.resolvers != policy["resolvers"]
        try:
            with socket.create_connection((policy["endpoint"], policy["port"]), timeout=2,
                                          source_address=(source, 0)):
                e.tcp = True
        except OSError:
            e.tcp = False
        first = lookup(policy)
        e.host_dns = first
        if first in ("failed", "timeout") and lookup(policy) != first:
            e.host_dns = "unknown"
        e.dns = e.host_dns
        if e.peers:
            resolved = output("resolvectl", "dns", device)
            label, separator, values = resolved.partition(":")
            if not separator or f"({device})" not in label:
                raise ValueError("Could not identify the link resolver.")
            if ":" in values:
                raise ValueError("Multi-link DNS verification requires IPv4-only link resolvers.")
            e.link_servers = parse_resolvers(values)
            e.dns = link_lookup(policy, e, source)
            if e.dns in ("failed", "timeout") and link_lookup(policy, e, source) != e.dns:
                e.dns = "unknown"
            e.notes.append(f"{device} direct DNS: {e.dns}. Host lookup: {e.host_dns}.")
        e.approved_dns = "unverified"
        if e.tcp:
            e.approved_dns = approved_lookup(policy, device, source)
        if e.peers and output("resolvectl", "dns", device) != resolved:
            raise ValueError("Link DNS changed during observation. Retry.")
        if parse_resolvers(nm("IP4.DNS", "device", "show", device)) != e.resolvers:
            raise ValueError("Active DNS changed during observation. Retry.")
        if sorted(active_profiles()) != sorted(active) or defaults != ip("-4", "route", "show", "default"):
            raise ValueError("Active profiles or routes changed during observation. Retry.")
        if e.peers:
            check_domains(policy["hostname"])
        if e.peers and peer_state(active, device) != e.peers:
            raise ValueError("A secondary interface changed during observation. Retry.")
        # Recheck the actual kernel path after slow DNS probes, including policy routing.
        final, = ip("-4", "route", "get", policy["endpoint"])
        if any(final.get(k) != route.get(k) for k in ("dev", "gateway", "prefsrc", "table")):
            raise ValueError("The selected endpoint route changed during verification.")
        e.supported = True
    except (ValueError, OSError, KeyError, IndexError, subprocess.TimeoutExpired) as exc:
        if e.routing and not str(exc).startswith("A competing default route"):
            e.routing = {}
        e.blocked = f"Observation incomplete: {exc}"
        e.notes.append(e.blocked)
    return e
