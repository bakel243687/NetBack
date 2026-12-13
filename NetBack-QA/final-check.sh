#!/bin/bash
set -eu
umask 077
out=$(mktemp -d "$HOME/netback-final-XXXXXXXX")
echo "Private evidence: $out"
snapshot(){
  nmcli -t -f DEVICE,STATE,CONNECTION device status
  ip -4 route show default
  for dev in enp0s3 enp0s8; do
    nmcli -g GENERAL.CON-UUID,IP4.ADDRESS,IP4.DNS device show "$dev"
  done
}
dpkg-query -W netback
snapshot > "$out/before"
netback interfaces | tee "$out/interfaces"
netback diagnose --json > "$out/report.json"
python3 - "$out/report.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
print(r["diagnosis"],r["reason"])
for name,text in r["guidance"].items():
    print(name,text)
PY
read -rp "In Overview select Off, run Scan network and wait for completion. Press Enter here when done. "
snapshot > "$out/after"
diff -u "$out/before" "$out/after" || { echo "Network state changed. Review differences."; exit 1; }
echo "Sampled profiles, addresses, routes and DNS match. Check both adapters in the GUI."
