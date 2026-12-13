"""Read-only host assessment, independent of trusted repair profiles."""
import json
import socket
import subprocess
from http.client import HTTPConnection, HTTPException

from .collector import lookup
from .setup import interfaces

MODEL = "qwen2.5:0.5b"


def scan():
    rows = [row for row in interfaces() if row["device"] != "lo"]
    routes = sum(len(row["default_routes"]) for row in rows)
    facts = {
        "adapters": len(rows),
        "with_carrier": sum(row["carrier"] for row in rows),
        "with_ipv4": sum(bool(row["addresses"]) for row in rows),
        "ipv4_default_routes": routes,
    }
    lines = []
    for row in rows:
        dns = row["resolvers"]
        lines.append(f"{row['device']} · {row['state']} · "
                     f"IPv4: {', '.join(row['addresses']) or 'none'} · "
                     f"DNS: {', '.join(dns) if dns else ('unknown' if dns is None else 'none listed')}")
    if routes > 1:
        lines.append("Multiple default routes are present. These probes use the path chosen by the operating system.")
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=3):
            tcp = "reachable"
    except OSError:
        tcp = "unreachable"
    try:
        dns = lookup({"hostname": "a.root-servers.net", "expected": "198.41.0.4"})
    except (OSError, subprocess.TimeoutExpired):
        dns = "unknown"
    facts.update(tcp=tcp, system_name_lookup=dns)
    lines.extend([f"TCP to 1.1.1.1:443: {tcp}.", f"System lookup for a.root-servers.net: {dns}."])
    if tcp == "reachable" and dns == "expected":
        title = "Internet checks passed"
    elif not rows:
        title = "No network adapter visible"
    elif tcp == "unreachable" and not facts["with_carrier"]:
        title = "No adapter reports a link signal"
    elif tcp == "unreachable" and not facts["with_ipv4"]:
        title = "No IPv4 address listed"
    elif not routes and tcp == "unreachable":
        title = "No IPv4 default route listed"
    elif tcp == "reachable":
        title = "TCP works, but name resolution needs checking"
    elif dns == "expected":
        title = "Name lookup works, but the TCP endpoint is unreachable"
    else:
        title = "Internet checks could not confirm connectivity"
    return title, "\n".join(lines), facts


def explain(facts):
    """Only aggregate measurements are passed to the fixed loopback endpoint."""
    client = HTTPConnection("127.0.0.1", 11434, timeout=45)
    try:
        body = json.dumps({
            "model": MODEL, "stream": False, "options": {"num_predict": 150, "temperature": 0},
            "system": "Explain the supplied IPv4 network measurements to a beginner in three short sentences. "
                      "Identify what passed, what failed or is unknown, and one manual check if needed. "
                      "Multiple routes alone are normal. Do not infer a past event or cause without evidence. "
                      "Do not give commands or claim to have changed settings.",
            "prompt": json.dumps(facts),
        })
        client.request("POST", "/api/generate", body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"Ollama returned HTTP {response.status}.")
        doc = json.loads(response.read(65537))
        answer = doc.get("response") if isinstance(doc, dict) and doc.get("done") is True else None
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("The model returned no completed explanation.")
        return answer.strip()[:3000]
    except (HTTPException, OSError, ValueError) as exc:
        return f"Explanation unavailable ({exc}). Smart Scan needs Ollama running locally with {MODEL} installed."
    finally:
        client.close()


def scan_result(smart=False, recent_changes=()):
    title, report, facts = scan()
    if smart:
        facts["recent_observed_changes"] = list(recent_changes)
        report += "\n\nSmart Scan · local AI\n" + explain(facts)
    return title, report
