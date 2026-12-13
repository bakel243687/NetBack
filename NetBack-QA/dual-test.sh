#!/usr/bin/env bash
# Run at the VirtualBox console as the regular desktop user.
set -Eeuo pipefail
cd "$(dirname "$0")"
case "${1:-}" in
  rollback|learning|repair) scenario=$1 ;;
  *) echo "Usage: bash dual-test.sh rollback|learning|repair"; exit 2 ;;
esac
[[ $(dpkg-query -W -f='${Version}' netback) == 0.1.0~alpha7.4 ]] || {
  echo "Install NetBack alpha 7.4 first."; exit 1;
}
run_log=$(mktemp "$HOME/netback-dual-XXXXXXXX")
peer_state() {
  nmcli -g GENERAL.CON-UUID,IP4.ADDRESS,IP4.DNS device show enp0s8
  ip -4 route show dev enp0s8
}
route_key() {
  ip -4 -j route get 1.1.1.1 | /usr/bin/python3 -c '
import json, sys
route, = json.load(sys.stdin)
print(route["dev"], route.get("gateway", "-"), route["prefsrc"])
sys.exit(route["dev"] != "enp0s3")'
}
route_key > "$run_log.path" || { echo "Check the route to 1.1.1.1 before testing."; exit 1; }
finish() {
  rc=$?
  trap - EXIT INT TERM HUP
  set +e
  ip -4 route show default > "$folder/routes-before-cleanup.txt"
  ip -4 route get 1.1.1.1 | tee "$folder/path-before-cleanup.txt"
  resolvectl dns enp0s3 | tee "$folder/dns-before-cleanup.txt"
  echo "Restoring this run via $folder/restore.sh"
  bash "$folder/restore.sh" || rc=1
  netback diagnose --json > "$folder/cleanup.json" || rc=1
  /usr/bin/python3 - "$folder/cleanup.json" <<'PYCLEAN' || rc=1
import json, sys
with open(sys.argv[1]) as stream:
    result = json.load(stream)
print("After cleanup:", result["diagnosis"], result["reason"])
if result["diagnosis"] != "healthy":
    sys.exit(1)
PYCLEAN
  if [[ -s "$folder/cleanup.json" ]] && ! grep -q '"diagnosis": "healthy"' "$folder/cleanup.json"; then
    echo "First cleanup check failed. Saving a second observation without changing the result."
    sleep 5
    netback diagnose --json | tee "$folder/cleanup-later.json"
  fi
  if [[ -n ${observer:-} ]]; then
    kill "$observer" 2>/dev/null
    wait "$observer" 2>/dev/null
  fi
  route_key > "$folder/path-cleanup.txt" || rc=1
  diff -u "$run_log.path" "$folder/path-cleanup.txt" || rc=1
  if [[ -s $folder/path-changes.txt ]]; then
    echo "Observed an endpoint path change. See $folder/path-changes.txt"
    rc=1
  fi
  peer_state > "$folder/peer-cleanup.txt" || rc=1
  diff -u "$folder/peer-before.txt" "$folder/peer-cleanup.txt" || rc=1
  if [[ -s $folder/peer-changes.txt ]]; then
    echo "Secondary adapter changes observed. Review peer-changes.txt."
    rc=1
  fi
  ip -4 route show default
  nmcli -g IP4.DNS device show enp0s3
  if (( rc == 0 )); then echo "PASS: $scenario and sampled secondary settings"; else echo "INCOMPLETE: review $folder"; fi
  exit "$rc"
}
echo "Testing $scenario on enp0s3. Keep this console open. Evidence log: $run_log"
bash inject.sh dns-dual | tee "$run_log"
folder=$(sed -n 's/^Manual cleanup: bash //p' "$run_log")
folder=${folder%/restore.sh}
[[ $folder == "$HOME"/netback-test-dns-???????? && -f "$folder/restore.sh" ]] || {
  echo "Check the printed cleanup path."; exit 1;
}
trap finish EXIT
trap 'exit 130' INT TERM HUP
(
  while true; do
    if ! route_key > "$folder/path-sample.txt" || ! cmp -s "$run_log.path" "$folder/path-sample.txt"; then
      date -Is >> "$folder/path-changes.txt"
      cat "$folder/path-sample.txt" >> "$folder/path-changes.txt"
    fi
    if ! peer_state > "$folder/peer-sample.txt" || ! cmp -s "$folder/peer-before.txt" "$folder/peer-sample.txt"; then
      date -Is
      cat "$folder/peer-sample.txt"
    fi
    sleep 0.25
  done
) > "$folder/peer-changes.txt" &
observer=$!
nmcli -g ipv4.dns connection show netplan-enp0s3 > "$folder/saved-before.txt"
case "$scenario" in
  rollback) /usr/bin/python3 rollback-check.py rollback 2>&1 | tee "$folder/result.txt" ;;
  learning) /usr/bin/python3 live-learning.py 2>&1 | tee "$folder/result.txt" ;;
  repair)
    netback repair
    read -r -p "Type APPLY to run one live repair: " confirm
    [[ $confirm == APPLY ]] || exit 2
    netback repair --apply --json | tee "$folder/result.txt"
    ;;
esac
sudo resolvectl flush-caches
netback diagnose --json | tee "$folder/final.json"
nmcli -g ipv4.dns connection show netplan-enp0s3 > "$folder/saved-after.txt"
diff -u "$folder/saved-before.txt" "$folder/saved-after.txt"
peer_state > "$folder/peer-after.txt"
diff -u "$folder/peer-before.txt" "$folder/peer-after.txt"
/usr/bin/python3 - "$folder/final.json" "$scenario" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    result = json.load(stream)
expected = "healthy" if sys.argv[2] == "repair" else "dns_drift"
e = result["evidence"]
if result["diagnosis"] != expected or "enp0s8" not in e["peers"]:
    sys.exit("Unexpected diagnosis or missing secondary adapter.")
if expected == "dns_drift" and e["resolvers"] != ["127.0.0.77"]:
    sys.exit("Injected resolver was not restored.")
PY
