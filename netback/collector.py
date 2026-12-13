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
        other = [dev for _, _, dev in active if dev not in ("lo", device)]
        defaults = ip("-4", "route", "show", "default")
        if other or len(defaults) > 1 or any(r.get("dev") != device for r in defaults):
            names = sorted({dev for _, _, dev in active if dev and dev != "lo"})
            e.notes.append("Active connections: " + ", ".join(names) +
                           ". This version needs a single active interface and at most one default route.")
            return e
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
        e.default_gateways = sorted(str(r.get("gateway", "")) + "@" + str(r.get("metric", 0)) for r in defaults)
        e.address = bool(usable)
        e.route = bool(defaults)
        e.supported = True
        e.resolvers = parse_resolvers(nm("IP4.DNS", "device", "show", device))
        if not all((e.link, e.address, e.route)):
            return e
        route, = ip("-4", "route", "get", policy["endpoint"])
        if route.get("dev") != device or route.get("prefsrc") not in usable:
            e.notes.append("The probe route could not be tied to the selected interface.")
            return e
        e.drift = e.resolvers != policy["resolvers"]
        try:
            with socket.create_connection((policy["endpoint"], policy["port"]), timeout=2,
                                          source_address=(route["prefsrc"], 0)):
                e.tcp = True
        except OSError:
            e.tcp = False
        first = lookup(policy)
        e.dns = first
        if first in ("failed", "timeout") and lookup(policy) != first:
            e.dns = "unknown"
        e.approved_dns = "unverified"
        if e.tcp:
            e.approved_dns = approved_lookup(policy, device, route["prefsrc"])
        e.supported = False
        if sorted(active_profiles()) == sorted(active):
            e.supported = True
        else:
            e.notes.append("Profile changed during observation.")
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        e.notes.append(f"Observation incomplete: {exc}")
    return e
