#!/usr/bin/env bash
# On the Ubuntu test VM, run as your normal user from its VirtualBox console.
set -Eeuo pipefail
case "${1:-}" in
  baseline|dns|dhcp) test_case=$1 ;;
  *) echo "Usage: bash netback-break.sh baseline|dns|dhcp"; exit 2 ;;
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
policy=$out/policy.toml
unit=netback-test-dns-$$
probe=1.1.1.1; port=443
name=a.root-servers.net; expected=198.41.0.4
printf 'Case: %s. TCP target: %s:%s. DNS check: %s -> %s. Evidence: %s\n' "$test_case" "$probe" "$port" "$name" "$expected" "$out"
if [[ $test_case == baseline ]]; then
  echo "Baseline only: temporarily disconnect enp0s8, measure enp0s3 and reconnect enp0s8. Use the VirtualBox console."
else
  echo "This temporarily disconnects enp0s8 and changes networking on enp0s3. Use a VM snapshot and the VirtualBox console."
fi
read -r -p "Type TEST to run: " answer
[[ $answer == TEST ]] || exit 2
sudo -v
changed=0; detached=0; service=0
cleanup() {
  rc=$?; trap - EXIT INT TERM HUP; set +e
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
  printf 'sudo nmcli -w 30 con up uuid %q ifname %q || rc=1\n' "$original" "$dev"
  printf 'sudo nmcli -w 30 con up uuid %q ifname %q || rc=1\n' "$second" "$other"
  if [[ $test_case == dns ]]; then
    printf 'if systemctl is-active --quiet %q; then sudo systemctl stop %q || rc=1; fi\n' "$unit.service" "$unit.service"
    echo 'sudo resolvectl flush-caches || rc=1'
  fi
  echo 'nmcli device status'
  echo 'exit "$rc"'
} > "$out/restore.sh"
printf 'Manual cleanup: bash %q\n' "$out/restore.sh"
detached=1
sudo nmcli -w 15 device disconnect "$other"
python3 - "$dev" "$original" "$probe" "$port" "$name" "$expected" "$policy" "$test_case" <<'PY'
import ipaddress, json, pathlib, subprocess, sys
dev, uuid, probe, port, name, expected, path, case = sys.argv[1:]
dns_output = subprocess.check_output(["nmcli", "-g", "IP4.DNS", "dev", "show", dev], text=True)
ips = dns_output.replace("|", " ").split()
if not ips: raise SystemExit("No baseline IPv4 resolvers")
settings=dict(profile=uuid,repair_device=dev,endpoint=str(ipaddress.IPv4Address(probe)),
              port=int(port),hostname=name,expected=str(ipaddress.IPv4Address(expected)),
              resolvers=[str(ipaddress.IPv4Address(s)) for s in ips],allow_dhcp=case=="dhcp")
pathlib.Path(path).write_text("[lab]\n"+"".join(f"{k} = {json.dumps(v)}\n" for k,v in settings.items()))
PY
python3 - "$dev" "$probe" "$port" "$name" "$expected" "$policy" <<'PYBASE' | tee "$out/baseline.txt"
import json, socket, subprocess, sys, time, tomllib
dev, probe, port, name, expected, policy = sys.argv[1:]
route, = json.loads(subprocess.check_output(["ip","-j","-4","route","get",probe]))
if route.get("dev") != dev or not route.get("prefsrc"):
    raise SystemExit("TCP probe does not route via the test interface")
with socket.create_connection((probe,int(port)), timeout=3, source_address=(route["prefsrc"],0)):
    pass
print(f"TCP passed via {dev} ({route['prefsrc']}) to {probe}:{port}")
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
    with open(policy, "rb") as stream:
        servers = tomllib.load(stream)["lab"]["resolvers"]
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
  # A local resolver that gives a prompt negative answer avoids confusing a timeout with DNS drift.
  service=1
  sudo systemd-run --quiet --unit="$unit" \
    "$dnsmasq_bin" --keep-in-foreground --conf-file=/dev/null --port=53 \
    --bind-interfaces --listen-address=127.0.0.77 --no-hosts --no-resolv \
    --local="/$name/" --pid-file=
  sleep 1
  sudo systemctl is-active --quiet "$unit.service" || fail "Local test DNS service did not start."
  changed=1
  sudo nmcli device modify "$dev" ipv4.ignore-auto-dns yes ipv4.dns 127.0.0.77
  sudo resolvectl flush-caches
  lookup_rc=0
  timeout 4 getent ahostsv4 "$name." >/dev/null || lookup_rc=$?
  [[ $lookup_rc == 2 ]] || fail "Expected a prompt negative lookup, got exit $lookup_rc."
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
echo "Fault injected. Expected diagnosis: $wanted. Run the following in this terminal:"
printf 'cd %q\n' "$out"
echo 'netback diagnose --device enp0s3 --policy ./policy.toml --json'
