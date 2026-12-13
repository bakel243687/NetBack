#!/usr/bin/env bash
# On the Ubuntu test VM, run as your normal user from its VirtualBox console.
set -Eeuo pipefail
dual=0
case "${1:-}" in
  dns-dual) test_case=dns; dual=1 ;;
  baseline|dns|dhcp) test_case=$1 ;;
  *) echo "Usage: bash netback-break.sh baseline|dns|dns-dual|dhcp"; exit 2 ;;
esac
fail() { echo "STOP: $*" >&2; exit 1; }
[[ $EUID != 0 && -z ${SSH_CONNECTION:-}${SSH_TTY:-} ]] || fail "Use a normal user at the VM console."
[[ ! -e /etc/krb5.keytab ]] || fail "This version excludes guests with a system Kerberos keytab."
dev=enp0s3; other=enp0s8
for cmd in nmcli ip getent python3 sudo; do command -v "$cmd" >/dev/null || fail "Missing $cmd"; done
if [[ $test_case == dns ]]; then
  dnsmasq_bin=$(command -v dnsmasq || true)
  [[ -x ${dnsmasq_bin:-/nonexistent} ]] || dnsmasq_bin=/usr/sbin/dnsmasq
  [[ -x $dnsmasq_bin ]] || fail "Install dnsmasq-base inside this VM first."
  command -v resolvectl >/dev/null || fail "This Ubuntu test uses resolvectl to flush cached answers."
fi
active_uuid() { nmcli -t -f DEVICE,UUID connection show --active | awk -F: -v d="$1" '$1==d {print $2}'; }
original=$(active_uuid "$dev")
second=$(active_uuid "$other")
[[ $original =~ ^[a-fA-F0-9-]{36}$ && $second =~ ^[a-fA-F0-9-]{36}$ ]] || fail "Expected your two original active wired profiles."
[[ $(nmcli -g ipv4.method connection show uuid "$original") == auto ]] || fail "Expected DHCP on enp0s3."
out=$(mktemp -d "$HOME/netback-test-${test_case}-XXXXXXXX")
unit=netback-test-dns-${out##*-}
probe=1.1.1.1; port=443
name=a.root-servers.net; expected=198.41.0.4
printf 'Case: %s. TCP target: %s:%s. DNS check: %s -> %s. Evidence: %s\n' "$test_case" "$probe" "$port" "$name" "$expected" "$out"
if (( dual )); then
  echo "Dual Ethernet test. Only enp0s3 DNS will be changed. Use a VM snapshot and the VirtualBox console."
elif [[ $test_case == baseline ]]; then
  echo "Baseline only: temporarily disconnect enp0s8, measure enp0s3 and reconnect enp0s8. Use the VirtualBox console."
else
  echo "This temporarily disconnects enp0s8 and changes networking on enp0s3. Use a VM snapshot and the VirtualBox console."
fi
read -r -p "Type TEST to run: " answer
[[ $answer == TEST ]] || exit 2
if [[ $test_case != baseline ]]; then
  /usr/bin/python3 -I - "$dev" "$original" "$test_case" "$probe" "$port" "$name" "$expected" <<'PYCHECK'
import sys
from netback.setup import settings_path
from netback.collector import load_policy, output, parse_resolvers

device, uuid, case, endpoint, port, name, expected = sys.argv[1:]
try:
    saved = load_policy(settings_path())
except (OSError, ValueError, KeyError, TypeError):
    sys.exit("First save your healthy connection using netback setup or Trust a connection in the GUI.")
if (saved.get("repair_device"), saved["profile"]) != (device, uuid):
    sys.exit("This test uses enp0s3. Select that working connection in NetBack setup first.")
if (saved["endpoint"], saved["port"], saved["hostname"], saved["expected"]) != (endpoint, int(port), name, expected):
    sys.exit("This test uses the Internet check. Select it in NetBack setup to use this lab scenario.")
if case == "dhcp" and not saved.get("allow_dhcp"):
    sys.exit("DHCP reactivation is disabled. Enable it in connection setup to test DHCP repair.")
current = parse_resolvers(output("nmcli", "-g", "IP4.DNS", "device", "show", device))
if saved["resolvers"] != current:
    sys.exit("Current DNS differs from your trusted settings. Diagnose the existing difference before injecting a fault.")
PYCHECK
fi
if (( dual )); then
  /usr/bin/python3 -I - "$dev" "$other" "$out" <<'PYDUAL'
import ipaddress
from pathlib import Path
from netback.nm import NetworkManager
from netback.collector import collect, load_policy
from netback.rules import classify
from netback.setup import settings_path
import sys
e = collect(sys.argv[1], load_policy(settings_path()))
status, reason = classify(e)
if status != "healthy" or sys.argv[2] not in e.peers:
    sys.exit(f"Dual-link baseline refused: {status}. {reason}")
# Keep the original applied DNS overrides separate from DHCP-provided values.
settings, version = NetworkManager(sys.argv[1]).snapshot()
if not version or settings["connection"]["uuid"].unpack() != e.profile:
    sys.exit("Profile changed while recording the baseline.")
ipv4 = settings["ipv4"]
if "dns-data" in ipv4:
    servers = ipv4["dns-data"].unpack()
elif "dns" in ipv4:
    servers = [str(ipaddress.IPv4Address(value.to_bytes(4, sys.byteorder))) for value in ipv4["dns"].unpack()]
else:
    servers = []
ignore = "ignore-auto-dns" in ipv4 and ipv4["ignore-auto-dns"].unpack()
folder = Path(sys.argv[3])
(folder / "original-dns").write_text(",".join(servers))
(folder / "ignore-auto").write_text("yes" if ignore else "no")
PYDUAL
  original_dns=$(cat "$out/original-dns")
  ignore_auto=$(cat "$out/ignore-auto")
  nmcli -g GENERAL.CON-UUID,IP4.ADDRESS,IP4.DNS device show "$other" > "$out/peer-before.txt"
  ip -4 route show dev "$other" >> "$out/peer-before.txt"
fi
sudo -v
if [[ $test_case == dns ]]; then
  # Check both protocols before disconnecting either adapter.
  listeners=$(sudo ss -H -lntup 'sport = :53')
  occupied=$(awk '$5 == "127.0.0.77:53" || $5 == "0.0.0.0:53" || $5 == "*:53"' <<< "$listeners")
  if [[ -n $occupied ]]; then
    echo "$occupied" >&2
    while read -r pid; do
      sudo systemctl status "$pid" --no-pager --lines=0 >&2 || true
    done < <(grep -oE 'pid=[0-9]+' <<< "$occupied" | cut -d= -f2 | sort -u)
    fail "Port 127.0.0.77:53 is occupied. Finish the previous test with its restore.sh. Both adapters are still connected."
  fi
fi
changed=0; detached=0; service=0
cleanup() {
  rc=$?; trap - EXIT INT TERM HUP; set +e
  if (( changed && dual )); then
    bash "$out/restore.sh" || rc=1
    exit "$rc"
  fi
  if (( changed )); then sudo nmcli -w 30 con up uuid "$original" ifname "$dev" || rc=1; fi
  if (( service )); then sudo systemctl stop "$unit.service" || rc=1; fi
  if (( detached )); then sudo nmcli -w 30 con up uuid "$second" ifname "$other" || rc=1; fi
  echo "Cleanup finished. Confirm both original profiles below."
  nmcli -f DEVICE,STATE,CONNECTION device status
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
{
  echo '#!/usr/bin/env bash'
  echo 'set -u'
  echo 'rc=0'
  if (( dual )); then
    printf 'if [[ $(nmcli -g GENERAL.CON-UUID device show %q) == %q ]]; then\n' "$dev" "$original"
    printf '  sudo nmcli -w 30 device modify %q ipv4.dns %q ipv4.ignore-auto-dns %q || rc=1\n' "$dev" "$original_dns" "$ignore_auto"
    echo 'else'
    echo '  echo "Profile changed. Skipping DNS restore." >&2'
    echo '  rc=1'
    echo 'fi'
  else
    printf 'sudo nmcli -w 30 con up uuid %q ifname %q || rc=1\n' "$original" "$dev"
    printf 'sudo nmcli -w 30 con up uuid %q ifname %q || rc=1\n' "$second" "$other"
  fi
  if [[ $test_case == dns ]]; then
    printf 'if systemctl is-active --quiet %q; then sudo systemctl stop %q || rc=1; fi\n' "$unit.service" "$unit.service"
    echo 'sudo resolvectl flush-caches || rc=1'
  fi
  echo 'nmcli device status'
  echo 'exit "$rc"'
} > "$out/restore.sh"
printf 'Manual cleanup: bash %q\n' "$out/restore.sh"
if [[ $test_case == dns ]]; then
  # A local resolver that gives a prompt negative answer avoids confusing a timeout with DNS drift.
  service=1
  sudo systemd-run --quiet --collect --property=RuntimeMaxSec=30min --unit="$unit" \
    "$dnsmasq_bin" --keep-in-foreground --conf-file=/dev/null --port=53 \
    --bind-interfaces --listen-address=127.0.0.77 --no-hosts --no-resolv \
    --local="/$name/" --pid-file=
  sleep 1
  if ! sudo systemctl is-active --quiet "$unit.service"; then
    sudo journalctl -b -u "$unit.service" -n 12 --no-pager >&2 || true
    fail "Could not start $unit.service. Both adapters are still connected."
  fi
  echo "The test DNS service expires in 30 minutes. Run restore.sh to restore both adapters before then."
fi
if (( ! dual )); then
  detached=1
  sudo nmcli -w 15 device disconnect "$other"
fi
ip -j -4 route show default > "$out/routes-baseline.json"
python3 - "$dev" "$probe" "$port" "$name" "$expected" <<'PYBASE' | tee "$out/baseline.txt"
import json, socket, subprocess, sys, time
dev, probe, port, name, expected = sys.argv[1:]
tcp_ok = False
for attempt in range(1, 4):
    try:
        raw = subprocess.check_output(["ip", "-j", "-4", "route", "get", probe], text=True, timeout=3)
        route, = json.loads(raw)
        print(f"Route {attempt}: {route}", flush=True)
        source = route.get("prefsrc")
        if route.get("dev") != dev or not source:
            raise ValueError(f"Expected a route through {dev} with a source address")
        with socket.create_connection((probe, int(port)), timeout=4, source_address=(source, 0)):
            tcp_ok = True
        print(f"TCP passed via {dev} ({source}) to {probe}:{port}")
        break
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"TCP attempt {attempt}/3 to {probe}:{port}: {exc}", flush=True)
        if attempt < 3:
            time.sleep(1)
if not tcp_ok:
    print("Baseline TCP failed on all three attempts. DNS was not tested. No fault injected.")
    sys.exit(1)
healthy = False
for attempt in range(1, 4):
    try:
        r = subprocess.run(["getent", "ahostsv4", name+"."], text=True, capture_output=True, timeout=4)
        answers = sorted({line.split()[0] for line in r.stdout.splitlines() if line.strip()})
        print(f"System lookup {attempt}: exit={r.returncode}, addresses={answers}, expected={expected}")
        healthy = r.returncode == 0 and answers == [expected]
    except subprocess.TimeoutExpired:
        print(f"System lookup {attempt}: timed out after 4 seconds")
    if healthy:
        break
    if attempt < 3:
        time.sleep(1)
if not healthy:
    raw = subprocess.check_output(["nmcli", "-g", "IP4.DNS", "dev", "show", dev], text=True)
    servers = raw.replace("|", " ").split()
    for server in servers:
        print(f"Direct DNS check against {server} for {name}.")
        try:
            result = subprocess.run(["dig", "-4", "-b", route["prefsrc"], "@"+server, name+".",
                                     "A", "+tries=1", "+time=2", "+noall", "+comments", "+answer"],
                                    capture_output=True, text=True, timeout=4)
            print((result.stdout + result.stderr).strip() or f"No output (exit {result.returncode})")
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"Direct check unavailable: {exc}")
    print("Baseline DNS failed. No fault injected.")
    sys.exit(1)
PYBASE
if [[ $test_case == baseline ]]; then
  echo "Baseline passed. Restoring the second interface."
  exit 0
fi
if [[ $test_case == dns ]]; then
  sudo systemctl is-active --quiet "$unit.service" || fail "Test DNS stopped during baseline checks."
  changed=1
  sudo nmcli device modify "$dev" ipv4.ignore-auto-dns yes ipv4.dns 127.0.0.77
  sudo resolvectl flush-caches
  ip -j -4 route show default > "$out/routes-injected.json"
  if (( dual )); then
    netback diagnose --json | tee "$out/injected.json"
    /usr/bin/python3 - "$out/injected.json" <<'PYINJECT'
import json, sys
with open(sys.argv[1]) as stream:
    result = json.load(stream)
if result["diagnosis"] != "dns_drift" or "enp0s8" not in result["evidence"]["peers"]:
    sys.exit("Could not verify the injected link fault. Restoring enp0s3.")
PYINJECT
  else
    lookup_rc=0
    timeout 4 getent ahostsv4 "$name." >/dev/null || lookup_rc=$?
    [[ $lookup_rc == 2 ]] || fail "Expected a prompt negative lookup, got exit $lookup_rc."
  fi
  wanted=dns_drift
else
  gateway=$(ip -4 route show default dev "$dev" | awk '$1=="default" && $2=="via" {print $3}')
  [[ $gateway =~ ^[0-9.]+$ ]] || fail "Expected exactly one default gateway for $dev."
  changed=1
  sudo ip -4 route del default via "$gateway" dev "$dev"
  [[ -z $(ip -4 route show default dev "$dev") ]] || fail "Default route came back before diagnosis."
  wanted=likely_dhcp
fi
# Successful injection deliberately survives normal script exit.
trap - EXIT INT TERM HUP
echo "Fault injected. Expected diagnosis: $wanted."
echo "Run netback diagnose and then netback repair to preview. In the GUI choose Check trusted profile and Preview repair."
printf 'After verification, clean up with: bash %q\n' "$out/restore.sh"
