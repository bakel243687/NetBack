#!/usr/bin/env bash
# On the Ubuntu test VM, run as your normal user from its VirtualBox console.
set -Eeuo pipefail
case "${1:-}" in
  dns|dhcp) test_case=$1 ;;
  *) echo "Usage: bash netback-fault-test.sh dns|dhcp"; exit 2 ;;
esac
fail() { echo "STOP: $*" >&2; exit 1; }
[[ $EUID != 0 && -z ${SSH_CONNECTION:-}${SSH_TTY:-} ]] || fail "Use a normal user at the VM console."
[[ ! -e /etc/krb5.keytab ]] || fail "This version excludes guests with a system Kerberos keytab."
dev=enp0s3; other=enp0s8
for cmd in nmcli netback ip getent python3 sudo; do command -v "$cmd" >/dev/null || fail "Missing $cmd"; done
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
probe=${PROBE_IP:-1.1.1.1}; port=${PROBE_PORT:-443}
name=${CANARY_NAME:-a.root-servers.net}; expected=${CANARY_IP:-198.41.0.4}
printf 'Case: %s. TCP target: %s:%s. DNS check: %s -> %s. Evidence: %s\n' "$test_case" "$probe" "$port" "$name" "$expected" "$out"
echo "This temporarily disconnects enp0s8 and changes networking on enp0s3. Use a VM snapshot and the VirtualBox console."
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
detached=1
sudo nmcli -w 15 device disconnect "$other"
python3 - "$dev" "$original" "$probe" "$port" "$name" "$expected" "$policy" "$test_case" <<'PY'
import ipaddress, json, pathlib, subprocess, sys
dev, uuid, probe, port, name, expected, path, case = sys.argv[1:]
ips=subprocess.check_output(["nmcli","-g","IP4.DNS","dev","show",dev],text=True).splitlines()
if not ips: raise SystemExit("No baseline IPv4 resolvers")
settings=dict(profile=uuid,repair_device=dev,endpoint=str(ipaddress.IPv4Address(probe)),
              port=int(port),hostname=name,expected=str(ipaddress.IPv4Address(expected)),
              resolvers=[str(ipaddress.IPv4Address(s)) for s in ips],allow_dhcp=case=="dhcp")
pathlib.Path(path).write_text("[lab]\n"+"".join(f"{k} = {json.dumps(v)}\n" for k,v in settings.items()))
PY
capture() {
  local file=$1
  shift
  netback "$@" --device "$dev" --policy "$policy" --json | tee "$out/$file.json"
}
expect() {
  python3 - "$out/$1.json" "$2" "$3" <<'PY'
import json,sys
v=json.load(open(sys.argv[1])).get(sys.argv[2])
if v!=sys.argv[3]: raise SystemExit(f"Expected {sys.argv[3]}, observed {v}. See the captured JSON.")
PY
}
capture before diagnose
expect before diagnosis healthy
getent ahostsv4 "$name." | tee "$out/lookup-before.txt"
if [[ $test_case == dns ]]; then
  # A local resolver that gives a prompt negative answer avoids confusing a timeout with DNS drift.
  service=1
  sudo systemd-run --quiet --unit="$unit" --property=RuntimeMaxSec=240 \
    "$dnsmasq_bin" --keep-in-foreground --conf-file=/dev/null --port=53 \
    --bind-interfaces --listen-address=127.0.0.77 --no-hosts --no-resolv \
    --local="/$name/" --pid-file=
  sleep 1
  sudo systemctl is-active --quiet "$unit.service" || fail "Local test DNS service did not start."
  changed=1
  sudo nmcli device modify "$dev" ipv4.ignore-auto-dns yes ipv4.dns 127.0.0.77
  sudo resolvectl flush-caches
  wanted=dns_drift
else
  gateway=$(ip -4 route show default dev "$dev" | awk '$1=="default" && $2=="via" {print $3}')
  [[ $gateway =~ ^[0-9.]+$ ]] || fail "Expected exactly one default gateway for $dev."
  changed=1
  sudo ip -4 route del default via "$gateway" dev "$dev"
  wanted=likely_dhcp
fi
capture fault diagnose
expect fault diagnosis "$wanted"
capture preview repair --dry-run
expect preview outcome would_repair
capture repair repair --apply
expect repair outcome repaired
if [[ $test_case == dns ]]; then sudo resolvectl flush-caches; fi
capture after diagnose
expect after diagnosis healthy
getent ahostsv4 "$name." | tee "$out/lookup-after.txt"
ip -4 route show default dev "$dev" | tee "$out/default-after.txt"
netback history --last 1 --json | tee "$out/history-after.json"
echo "PASS: $test_case was detected and repaired before cleanup. Evidence: $out"
