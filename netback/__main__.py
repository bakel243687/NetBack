import argparse
import json
import re
from dataclasses import asdict
from pathlib import Path

from .collector import collect, load_policy
from .repair import repair
from .rules import Evidence, classify


def main():
    cli = argparse.ArgumentParser(description="NetBack lab diagnostics and scoped DNS repair")
    cli.add_argument("command", choices=["status", "diagnose", "repair"])
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--device")
    source.add_argument("--fixture", type=Path, help="Replay a saved observation or a synthetic fixture")
    cli.add_argument("--policy", type=Path)
    cli.add_argument("--json", action="store_true")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = cli.parse_args()
    if args.command != "repair" and (args.apply or args.dry_run):
        cli.error("repair mode flags require the repair command")
    if args.command == "repair" and (args.fixture or not args.policy):
        cli.error("repair requires a live device and a lab policy")
    try:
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
            if args.command == "repair":
                result = repair(args.device, policy, args.apply)
                print(json.dumps(result, indent=2) if args.json else result["outcome"] + " — " + result["reason"])
                if args.apply and result["outcome"] != "repaired":
                    raise SystemExit(1)
                return
            e = collect(args.device, policy)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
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
