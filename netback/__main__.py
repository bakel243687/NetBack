import argparse
import json
import re
from dataclasses import asdict
from pathlib import Path

from .collector import collect, load_policy
from .rules import Evidence, classify


def main():
    cli = argparse.ArgumentParser(description="NetBack read-only lab diagnostics")
    cli.add_argument("command", choices=["status", "diagnose"])
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--device")
    source.add_argument("--fixture", type=Path, help="Replay a saved observation or a synthetic fixture")
    cli.add_argument("--policy", type=Path)
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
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
            e = collect(args.device, load_policy(args.policy) if args.policy else None)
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
