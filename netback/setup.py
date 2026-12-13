"""Interactive enrollment and per-user defaults for the CLI."""
import json
import os
import re
import tempfile
from pathlib import Path

from .collector import approved_lookup, output, parse_resolvers, validate_policy


def settings_path():
    base = os.getenv("XDG_CONFIG_HOME")
    folder = Path(base) if base and Path(base).is_absolute() else Path.home() / ".config"
    return folder / "netback" / "settings.toml"


def interfaces():
    devices = json.loads(output("ip", "-j", "-4", "addr", "show"))
    # ip -4 addr may omit devices with no IPv4 address. Link inventory includes them.
    links = json.loads(output("ip", "-j", "link", "show"))
    defaults = json.loads(output("ip", "-j", "-4", "route", "show", "default"))
    active = output("nmcli", "-t", "-f", "UUID,TYPE,DEVICE", "connection", "show", "--active")
    profiles = {}
    for line in active.splitlines():
        uuid, _, device = line.split(":", 2)
        profiles.setdefault(device, []).append(uuid)
    rows = []
    addresses = {row["ifname"]: [a["local"] for a in row.get("addr_info", [])]
                 for row in devices}
    for link in links:
        device = link["ifname"]
        ids = profiles.get(device, [])
        def field(name):
            return output("nmcli", "-e", "no", "-g", name, "device", "show", device)
        try:
            kind, state, connection = field("GENERAL.TYPE"), field("GENERAL.STATE"), field("GENERAL.CONNECTION")
        except ValueError:
            kind, state, connection = link.get("link_type", "unknown"), "unknown", ""
        try:
            servers = parse_resolvers(field("IP4.DNS")) if ids else []
        except ValueError:
            servers = None
        rows.append(dict(resolvers=servers, device=device, type=kind, state=state, connection=connection,
                         carrier="LOWER_UP" in link.get("flags", []),
                         profile=ids[0] if len(ids) == 1 else None,
                         addresses=addresses.get(device, []),
                         default_routes=[r for r in defaults if r.get("dev") == device]))
    return rows


def display(rows):
    for row in rows:
        routes = [f"{r.get('gateway', 'on-link')} (metric {r.get('metric', 0)})" for r in row["default_routes"]]
        print(f"{row['device']}  {row['type']}  {row['state']}  {row['connection'] or '—'}")
        print(f"  IPv4: {', '.join(row['addresses']) or 'none'}   Default route: {', '.join(routes) or 'none'}")


def setup():
    rows = interfaces()
    choices = [r for r in rows if r["type"] == "ethernet" and r["profile"]
               and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", r["device"])]
    if not choices:
        raise ValueError("Connect a NetworkManager Ethernet profile, then run netback setup again.")
    print("Choose the wired connection you trust while its DNS is working.")
    for i, row in enumerate(choices, 1):
        print(f"  {i}. {row['device']} · {row['connection']} · {', '.join(row['addresses']) or 'no IPv4 address'}")
    if len(choices) == 1:
        row = choices[0]
    else:
        selection = input("Connection number: ").strip()
        if not selection.isdigit() or not 1 <= int(selection) <= len(choices):
            raise ValueError("Choose one of the listed numbers.")
        row = choices[int(selection)-1]
    device = row["device"]
    servers = parse_resolvers(output("nmcli", "-g", "IP4.DNS", "device", "show", device))
    if not servers:
        raise ValueError("No active IPv4 DNS servers to remember. Set up while DNS is working.")
    print("1. Internet test (TCP 1.1.1.1:443 and lookup of a.root-servers.net)")
    print("2. NetBack isolated lab (192.168.77.1:8080 and canary.lab.test)")
    mode = input("Test to use [1]: ").strip() or "1"
    endpoint, port, hostname, expected = probe_settings(mode)
    print(f"Remember {device} ({row['connection']}) with IPv4 DNS {', '.join(servers)}.")
    print("Repair previews changes. Applying one requires --apply.")
    dhcp = input("Also allow DHCP reactivation if the address or route is missing? [y/N] ").strip().lower()
    if dhcp not in ("", "n", "no", "y", "yes"):
        raise ValueError("Enter yes or no.")
    p = validate_policy(dict(profile=row["profile"], repair_device=device, endpoint=endpoint,
                             port=port, hostname=hostname, expected=expected, resolvers=servers,
                             allow_dhcp=dhcp in ("y", "yes")))
    if input("Trust these DNS settings and save this selection? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Setup cancelled.")
        return
    save_selection(device, servers, p)
    print(f"Saved {device}. Run netback diagnose from any folder.")
    if len([r for r in rows if r["device"] != "lo" and r["profile"]]) > 1:
        print("Multiple connections are active. DNS repair checks the selected path and other active links. DHCP reactivation requires a single interface.")


def probe_settings(mode):
    if mode == "1":
        endpoint, port, hostname, expected = "1.1.1.1", 443, "a.root-servers.net", "198.41.0.4"
    elif mode == "2":
        endpoint, port, hostname, expected = "192.168.77.1", 8080, "canary.lab.test", "192.168.77.1"
    else:
        raise ValueError("Choose 1 or 2.")
    return endpoint, port, hostname, expected


def save_selection(device, servers, p):
    # Prevent saving a selection that changed while the user was reading the prompts.
    current = [r for r in interfaces() if r["device"] == device and r["profile"] == p["profile"]]
    if not current or servers != parse_resolvers(output("nmcli", "-g", "IP4.DNS", "device", "show", device)):
        raise ValueError("The active connection changed. Run setup again.")
    if approved_lookup(p, device) != "expected":
        raise ValueError(f"Settings were not saved. DNS server {servers[0]} must return "
                         f"{p['expected']} for {p['hostname']} through {device}. "
                         "Restore working DNS and try again.")
    write_settings(p)


def write_settings(p):
    path = settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        try:
            tmp.write("[lab]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in p.items()))
            tmp.flush()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
