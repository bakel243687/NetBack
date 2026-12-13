import argparse
import json
import re
from dataclasses import asdict
from pathlib import Path

from .collector import collect, load_policy
from .repair import repair
from .history import History
from contextlib import nullcontext, closing
import sqlite3
from .rules import Evidence, classify


def main():
    cli = argparse.ArgumentParser(description="NetBack · local IPv4 network recovery")
    commands = cli.add_subparsers(dest="command", required=True)
    for command in ("status", "diagnose", "repair", "trial"):
        sub = commands.add_parser(command)
        sub.add_argument("--json", action="store_true")
        if command == "trial":
            sub.add_argument("action", choices=["dns"])
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--device")
        if command in ("status", "diagnose"):
            source.add_argument("--fixture", type=Path)
        else:
            sub.set_defaults(fixture=None)
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--apply", action="store_true")
            mode.add_argument("--dry-run", action="store_true")
        sub.add_argument("--policy", type=Path, required=command in ("repair", "trial"))
    hist = commands.add_parser("history")
    hist.add_argument("--json", action="store_true")
    choice = hist.add_mutually_exclusive_group()
    choice.add_argument("--last", type=int, default=10)
    choice.add_argument("--clear", action="store_true")
    args = cli.parse_args()
    try:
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
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", args.device):
                cli.error("invalid Linux interface name")
            policy = load_policy(args.policy) if args.policy else None
            if args.command in ("repair", "trial"):
                log = History()
                with closing(log.db), (log.lock(args.device) if args.apply else nullcontext()):
                    result = repair(args.device, policy, args.apply, history=log, trial=args.command == "trial")
                print(json.dumps(result, indent=2) if args.json else result["outcome"] + " — " + result["reason"])
                if "history_error" in result and not args.json:
                    print("History write failed:", result["history_error"])
                if args.apply and result["outcome"] != "repaired":
                    raise SystemExit(1)
                return
            e = collect(args.device, policy)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error) as exc:
        cli.error(str(exc))
    result = {"source": "fixture" if args.fixture else "live", "evidence": asdict(e)}
    if args.command == "diagnose":
        result["diagnosis"], result["reason"] = classify(e)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{e.device} ({result['source']})")
        if args.command == "diagnose":
            print(result["diagnosis"], "—", result["reason"])
        if args.command == "status":
            for key, value in asdict(e).items():
                if key not in ("device", "notes"):
                    print(f"  {key}: {value}")
        for note in e.notes:
            print(note)


if __name__ == "__main__":
    main()
