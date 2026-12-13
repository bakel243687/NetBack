"""Summarize differences between two successful interface inventories."""
def changes(previous, current):
    before = {r["device"]: r for r in previous}
    after = {r["device"]: r for r in current}
    events = []
    for dev in sorted(before.keys() - after.keys()):
        events.append(f"{dev} disappeared from the system interface list.")
    for dev in sorted(after.keys() - before.keys()):
        events.append(f"{dev} appeared in the system interface list.")
    for dev in sorted(before.keys() & after.keys()):
        old, new = before[dev], after[dev]
        if old["carrier"] != new["carrier"]:
            events.append(f"{dev}: link signal " + ("restored." if new["carrier"] else "lost."))
        if old["profile"] != new["profile"]:
            msg = f"connected to {new['connection']}." if new["profile"] else "connection deactivated; adapter still present."
            events.append(f"{dev}: {msg}")
        elif old["state"] != new["state"]:
            events.append(f"{dev}: {new['state']}.")
        if old.get("resolvers") is not None and new.get("resolvers") is not None and old["resolvers"] != new["resolvers"]:
            events.append(f"{dev}: active DNS servers now " + (", ".join(new["resolvers"]) or "empty") + ".")
        if set(old["addresses"]) != set(new["addresses"]):
            events.append(f"{dev}: IPv4 addresses now " + (", ".join(new["addresses"]) or "empty") + ".")
        def routes(row):
            return sorted((r.get("gateway","on-link"), r.get("metric",0)) for r in row["default_routes"])
        if routes(old) != routes(new):
            events.append(f"{dev}: default route " + ("changed to " + ", ".join(f"{g} (metric {m})" for g,m in routes(new)) if routes(new) else "removed") + ".")
    return events
