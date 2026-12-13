"""Repair preferences shared by the desktop and command line."""
from .collector import approved_lookup, load_policy, parse_resolvers, validate_policy
from .setup import interfaces, settings_path, write_settings

DHCP = {"off": "Disabled", "either": "Missing address or default route",
        "address": "Missing IPv4 address", "route": "Missing default route"}


def current_settings():
    if not settings_path().is_file():
        raise ValueError("First trust a connection in the GUI or run netback setup.")
    return load_policy(settings_path())


def dhcp_choice(p):
    return p.get("dhcp_trigger", "either") if p.get("allow_dhcp") else "off"


def describe(p):
    dns = ", ".join(p["resolvers"]) if p.get("allow_dns", True) else "Disabled"
    return f"{p['repair_device']} · DNS restoration: {dns}\nDHCP reactivation: {DHCP[dhcp_choice(p)]}"


def proposed(saved, mode, dns, trigger):
    p = dict(saved)
    baseline = saved.get("enrolled_resolvers", saved["resolvers"])
    if mode == "default":
        p["resolvers"] = list(baseline)
        p["allow_dns"] = True
        trigger = "either" if saved.get("enrolled_dhcp", saved.get("allow_dhcp", False)) else "off"
    elif mode == "custom" and trigger in DHCP:
        p["allow_dns"] = dns.strip().lower() != "off"
        if p["allow_dns"]:
            p["resolvers"] = parse_resolvers(dns.replace(",", " "))
    else:
        raise ValueError("Choose default or custom and a listed DHCP option.")
    p.update(repair_mode=mode, enrolled_resolvers=list(baseline),
             enrolled_dhcp=saved.get("enrolled_dhcp", saved.get("allow_dhcp", False)),
             allow_dhcp=trigger != "off", dhcp_trigger=trigger if trigger != "off" else "either")
    return validate_policy(p)


def save_preferences(original, p):
    device = p["repair_device"]
    if not any(r["device"] == device and r["profile"] == p["profile"] for r in interfaces()):
        raise ValueError("Reconnect your trusted profile before editing its repair settings.")
    if p["allow_dns"] and approved_lookup(p, device) != "expected":
        raise ValueError(f"Could not verify primary DNS {p['resolvers'][0]} on {device}. Settings were not saved.")
    if current_settings() != original:
        raise ValueError("Connection settings changed. Reopen repair settings and try again.")
    write_settings(p)


def edit_cli():
    saved = current_settings()
    print(describe(saved))
    mode = input("Use default (enrollment choices) or custom settings? [default] ").strip().lower() or "default"
    dns = ", ".join(saved["resolvers"]) if saved.get("allow_dns", True) else "off"
    trigger = dhcp_choice(saved)
    if mode == "custom":
        dns = input(f"Recovery DNS servers in order, or off [{dns}]: ").strip() or dns
        trigger = input(f"DHCP recovery: off, address, route or either [{trigger}]: ").strip().lower() or trigger
    p = proposed(saved, mode, dns, trigger)
    print(describe(p))
    if input("Save for future repairs? [y/N] ").strip().lower() in ("y", "yes"):
        save_preferences(saved, p)
        print("Saved. Run netback repair to preview an eligible change.")
