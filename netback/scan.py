"""Read-only host assessment, independent of trusted repair profiles."""
import json
import os
import socket
import re
from .collector import collect, load_policy
from .setup import settings_path
from .rules import classify
import subprocess
from http.client import HTTPConnection, HTTPException, HTTPSConnection

from .collector import lookup
from .setup import interfaces

MODEL = "qwen2.5:0.5b"


GEMINI_MODEL = "gemini-3.1-flash-lite"
ONLINE_MODEL = "gpt-4o-mini"
INSTRUCTION = ("Explain the supplied IPv4 network measurements to a beginner in three short sentences. "
                      "Identify what passed, what failed or is unknown, and one manual check if needed. "
                      "Multiple routes alone are normal. Do not infer a past event or cause without evidence. "
                      "Report trusted_profile separately from system_name_lookup. If dns_drift, explicitly mention the failed trusted DNS even when system lookup passed. Never guess which adapter answered or invent hostnames. Do not give commands or claim to have changed settings.")


def instruction(facts):
    if facts.get("trusted_profile", {}).get("diagnosis") == "dns_drift":
        return ("Return only one JSON object with exactly three keys: active, approved, host. "
                "Copy their status values verbatim from trusted_profile.dns, "
                "trusted_profile.approved_dns and system_name_lookup respectively. "
                "The active resolver and the approved resolver are different.")
    return INSTRUCTION


def drift_summary(facts, answer):
    profile = facts["trusted_profile"]
    expected = dict(active=profile["dns"], approved=profile["approved_dns"],
                    host=facts["system_name_lookup"])
    try:
        matched = json.loads(answer) == expected
    except ValueError:
        matched = False
    if matched:
        note = "Model statuses verified against NetBack measurements."
    elif answer.startswith("Explanation unavailable") and "HTTP " in answer:
        code = re.search(r"HTTP ([0-9]{3})", answer)
        note = "Model unavailable" + (" (HTTP " + code[1] + ")" if code else "") + ". Showing measurements."
    else:
        note = "Model response unavailable or inconsistent. Showing measurements."
    status = {"expected":"answered correctly", "failed":"failed", "timeout":"timed out",
              "unexpected":"gave an unexpected answer"}
    scope = "Active DNS on the trusted adapter" if profile["dns_scope"] == "direct" else "Trusted profile lookup"
    lines = [note, "", "NetBack verified DNS drift."]
    for name, key in [(scope, "active"), ("Approved resolver", "approved"), ("System lookup", "host")]:
        lines.append(name + " " + status.get(expected[key], "could not be verified") + ".")
    return "\n".join(lines + ["", "Preview a repair to check eligibility."])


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
    saved = settings_path()
    try:
        if saved.is_file():
            policy = load_policy(saved)
            device = policy.get("repair_device")
            if not isinstance(device, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", device):
                raise ValueError("Missing or invalid trusted device")
            evidence = collect(device, policy)
            diagnosis, reason = classify(evidence)
            facts["trusted_profile"] = dict(diagnosis=diagnosis, tcp=evidence.tcp,
                dns=evidence.dns, dns_scope="direct" if evidence.peers else "system",
                approved_dns=evidence.approved_dns, drift=evidence.drift,
                host_lookup=evidence.host_dns)
            lines.append(f"Trusted profile {device}: {diagnosis}. {reason}")
            if evidence.routing:
                from .rules import describe_issue
                lines.append(describe_issue(evidence))
                facts["trusted_profile"]["bound_tcp"] = evidence.routing["bound_tcp"]
            if evidence.routing:
                title = "Route priority changed" if diagnosis=="route_priority_drift" else "Competing default routes"
            elif diagnosis != "healthy":
                title = f"Host checks passed. Trusted profile: {diagnosis}" if tcp == "reachable" and dns == "expected" else f"{title}. Trusted profile: {diagnosis}"
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        facts["trusted_profile"] = {"diagnosis": "unavailable"}
        lines.append("Trusted profile unavailable. Only host checks are shown.")
        title += " (host only)"
    return title, "\n".join(lines), facts


def explain(facts, model=MODEL):
    """Only aggregate measurements are passed to the fixed loopback endpoint."""
    client = HTTPConnection("127.0.0.1", 11434, timeout=45)
    try:
        body = json.dumps({
            "model": model, "stream": False, "options": {"num_predict": 150, "temperature": 0},
            "system": instruction(facts),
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
        return f"Explanation unavailable ({exc}). Smart Scan needs Ollama running locally with {model} installed."
    finally:
        client.close()


def explain_online(facts, model, key, *, gemini=False):
    provider = "Google Gemini" if gemini else "OpenAI"
    env = "GEMINI_API_KEY" if gemini else "OPENAI_API_KEY"
    host = "generativelanguage.googleapis.com" if gemini else "api.openai.com"
    path = "/v1beta/openai/chat/completions" if gemini else "/v1/chat/completions"
    key = (key or os.environ.get(env, "")).strip()
    if not key:
        return "Explanation unavailable. Supply a Gemini API key for this session." if gemini else "Explanation unavailable. Supply an OpenAI API key for this session."
    if not key.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in key):
        return "Explanation unavailable. Check the API key for spaces or invalid characters."
    client = HTTPSConnection(host, timeout=30)
    try:
        body = {"model": model, "store": False, "max_completion_tokens": 360,
                "messages": [{"role": "system", "content": instruction(facts)},
                             {"role": "user", "content": json.dumps(facts)}]}
        if gemini:
            del body["store"]
            del body["max_completion_tokens"]
            body["max_tokens"] = 1024
        client.request("POST", path, json.dumps(body),
                       {"Content-Type": "application/json", "Authorization": "Bearer " + key})
        response = client.getresponse()
        if response.status != 200:
            hints = {400: "Check your API key and model name.", 401: "Check your API key.", 403: "Check model access.",
                     404: "Check the model name.", 429: "Check API quota or retry later."}
            return f"Explanation unavailable ({provider} HTTP {response.status}). " + hints.get(
                response.status, "Check API availability and model compatibility.")
        doc = json.loads(response.read(65537))
        answer = doc["choices"][0]["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty response")
        return answer.strip()[:3000]
    except (OSError, HTTPException, ValueError, TypeError, KeyError, IndexError):
        return f"Explanation unavailable. Check Internet connectivity and the selected {provider} model."
    finally:
        client.close()


def scan_result(smart=False, recent_changes=(), *, model=None, api_key=None):
    title, report, facts = scan()
    if smart in (True, "local", "online", "gemini"):
        facts["recent_observed_changes"] = list(recent_changes)
        if facts.get("trusted_profile",{}).get("diagnosis") in ("route_conflict","route_priority_drift"):
            return title, report + "\n\nSmart Scan · Local route evidence (AI skipped)\n" + report.split("Trusted profile ")[-1]
        if smart == "gemini":
            label = "Google Gemini online"
            answer = explain_online(facts, model or GEMINI_MODEL, api_key, gemini=True)
        elif smart == "online":
            label = "OpenAI online"
            answer = explain_online(facts, model or ONLINE_MODEL, api_key)
        else:
            label = "local Ollama"
            answer = explain(facts, model or MODEL)
        if facts.get("trusted_profile", {}).get("diagnosis") == "dns_drift":
            answer = drift_summary(facts, answer)
            report += "\nTrusted DNS drift confirmed. A host lookup alone cannot verify this connection."
        report += f"\n\nSmart Scan · {label}\n{answer}"
    return title, report
