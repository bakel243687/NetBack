import argparse
import getpass
import os
import json
import re
from dataclasses import asdict
from pathlib import Path

from .collector import collect, load_policy
from .repair import repair
from .history import History
from contextlib import nullcontext, closing
import sqlite3
import sys
import subprocess
from .setup import display, interfaces, settings_path, setup
from .rules import Evidence, classify


def main():
    cli = argparse.ArgumentParser(description="NetBack · local IPv4 network recovery")
    commands = cli.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="check system IPv4 connectivity and DNS without setup")
    scan.add_argument("--smart", nargs="?", const="local", choices=["off", "local", "online", "gemini"], default="off",
                      help="explain locally with Ollama or send aggregate findings to OpenAI (online) or Google (gemini)")
    scan.add_argument("--model", help="override the Ollama, Gemini or OpenAI model for this scan")
    commands.add_parser("gui", help="open the desktop app")
    commands.add_parser("settings", help="edit or restore default DNS and DHCP repair choices")
    commands.add_parser("setup", help="remember a trusted wired connection")
    commands.add_parser("baseline",help="save a verified healthy endpoint route for comparison")
    commands.add_parser("recheck",help="ask NetworkManager to reassess connectivity, then diagnose")
    listing = commands.add_parser("interfaces", help="list interfaces, addresses, and default routes")
    listing.add_argument("--json", action="store_true")
    for command in ("status", "diagnose", "repair", "trial"):
        sub = commands.add_parser(command)
        sub.add_argument("--json", action="store_true")
        if command == "trial":
            sub.add_argument("action", choices=["dns"])
        source = sub.add_mutually_exclusive_group()
        source.add_argument("--device")
        if command in ("status", "diagnose"):
            source.add_argument("--fixture", type=Path)
        else:
            sub.set_defaults(fixture=None)
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--apply", action="store_true")
            mode.add_argument("--dry-run", action="store_true")
        sub.add_argument("--policy", type=Path, help="use a policy file for this invocation")
    hist = commands.add_parser("history")
    hist.add_argument("--json", action="store_true")
    choice = hist.add_mutually_exclusive_group()
    choice.add_argument("--last", type=int, default=10)
    choice.add_argument("--clear", action="store_true")
    if len(sys.argv) == 1:
        print("NetBack · network diagnostics and recovery")
        print("Start with netback scan to assess connectivity and DNS.")
        print("Use netback interfaces to see your connections, or netback --help for all commands.")
        return
    args = cli.parse_args()
    try:
        if args.command == "baseline":
            from .routing import remember
            print(remember())
            return
        if args.command == "recheck":
            from .collector import output
            try:
                print("NetworkManager connectivity:",output("nmcli","networking","connectivity","check"))
            except (OSError,ValueError,subprocess.TimeoutExpired):
                print("Recheck unavailable or timed out. Reading current state.")
            args = cli.parse_args(["diagnose"])
        if args.command == "scan":
            from .scan import scan_result
            if args.model and args.smart == "off":
                cli.error("--model requires --smart local, --smart gemini or --smart online")
            key = None
            if args.smart == "online" and not os.getenv("OPENAI_API_KEY") and sys.stdin.isatty():
                key = getpass.getpass("OpenAI API key (hidden, session only): ")
            if args.smart == "gemini" and not os.getenv("GEMINI_API_KEY") and sys.stdin.isatty():
                key = getpass.getpass("Google Gemini API key (hidden, session only): ")
            print(*scan_result(args.smart, model=args.model, api_key=key), sep="\n")
            return
        if args.command == "gui":
            from .gui import main as open_desktop
            open_desktop()
            return
        if args.command == "settings":
            from .preferences import edit_cli
            edit_cli()
            return
        if args.command == "setup":
            setup()
            return
        if args.command == "interfaces":
            rows = interfaces()
            if args.json:
                print(json.dumps(rows, indent=2))
            else:
                display(rows)
            return
        if args.command == "history":
            if not 1 <= args.last <= 1000:
                cli.error("--last must be between 1 and 1000")
            log = History()
            with closing(log.db):
                if args.clear:
                    log.clear()
                rows = log.rows(args.last)
            if args.json:
                print(json.dumps(rows, indent=2))
            elif rows:
                for row in rows:
                    print(row["time"], row["profile"], row["action"], row["outcome"], str(row["elapsed_ms"]) + "ms")
            else:
                print("No retained repair events.")
            return
        if args.fixture:
            if args.policy:
                cli.error("a replay uses only its fixture")
            document = json.loads(args.fixture.read_text())
            e = Evidence(**document.get("evidence", document))
            if any(type(getattr(e, k)) not in (bool, type(None)) for k in
                   ("link", "dhcp", "address", "route", "tcp", "drift")) or type(e.supported) is not bool:
                raise ValueError("fixture flags must be boolean or null")
        else:
            saved = settings_path()
            policy = load_policy(args.policy) if args.policy else (load_policy(saved) if saved.is_file() else None)
            if not args.device and policy:
                args.device = policy.get("repair_device")
            if not args.device or (args.command in ("repair", "trial") and not policy):
                cli.error("Run netback setup once, or supply --device and --policy.")
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", args.device):
                cli.error("invalid Linux interface name")
            if args.command in ("repair", "trial"):
                log = History()
                with closing(log.db), (log.lock(args.device) if args.apply else nullcontext()):
                    result = repair(args.device, policy, args.apply, history=log, trial=args.command == "trial")
                print(json.dumps(result, indent=2) if args.json else result["outcome"] + " — " + result["reason"])
                if not args.json and result["outcome"] == "would_repair":
                    if result["reason"] in ("restore_dns", "trial_dns"):
                        print("Active DNS would be set to", ", ".join(policy["resolvers"]))
                    print("To apply, repeat this command with --apply in place of --dry-run.")
                if "history_error" in result and not args.json:
                    print("History write failed:", result["history_error"])
                if args.apply and result["outcome"] != "repaired":
                    raise SystemExit(1)
                return
            e = collect(args.device, policy)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error, EOFError, subprocess.TimeoutExpired) as exc:
        cli.error(str(exc))
    result = {"source": "fixture" if args.fixture else "live", "evidence": asdict(e)}
    if args.command == "diagnose":
        result["diagnosis"], result["reason"] = classify(e)
        from .rules import guidance
        result["guidance"] = guidance(e)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{e.device} ({result['source']})")
        if args.command == "diagnose":
            print(result["diagnosis"], "—", result["reason"])
            if e.routing:
                print(*result["guidance"]["evidence"],sep="\n")
            if result["diagnosis"] != "healthy":
                for field in ("likely_cause","recommended_action","recovery"):
                    print(result["guidance"][field])
        if args.command == "status":
            for key, value in asdict(e).items():
                if key not in ("device", "notes"):
                    print(f"  {key}: {value}")
        for note in e.notes:
            print(note)


if __name__ == "__main__":
    main()
