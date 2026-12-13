# NetBack manual fault and recovery test

On the Ubuntu test VM, take a snapshot and use the VirtualBox console. The script expects the original active profiles on enp0s3 (DHCP) and enp0s8. It temporarily disconnects enp0s8 so the installed CLI accepts the remaining interface. Run as your normal user. Networking on this VM can stay disrupted until you repair or restore it.

## 1. Inject one fault

Save netback-break.sh in ~/Downloads. For the DNS case, install dnsmasq-base first if needed. Run one case at a time.

    cd ~/Downloads
    bash netback-break.sh dns

The script verifies TCP access to 1.1.1.1:443 and the expected IPv4 answer for a.root-servers.net, saves active DNS and the profile UUID in a test policy, and injects a temporary bad DNS configuration. It checks the negative lookup using getent. It never invokes NetBack. If setup fails it attempts to undo its changes. After successful injection it leaves the fault active.

Copy and run the exact cd command printed at the end. Each run creates a new directory containing policy.toml and restore.sh. The following commands assume that directory is current.

## 2. Diagnose and preview

    set -o pipefail
    netback diagnose --device enp0s3 --policy ./policy.toml --json | tee diagnosis.json
    netback repair --device enp0s3 --policy ./policy.toml --dry-run --json | tee preview.json

For the DNS case expect dns_drift, followed by would_repair. If either differs, keep both JSON files, skip apply and run the cleanup below. If the CLI reports suppressed, retain the history evidence.

## 3. Apply and independently verify

    netback repair --device enp0s3 --policy ./policy.toml --apply --json | tee repair.json

If the outcome is repaired, verify before cleanup. For DNS, flush Ubuntu's resolver cache before the lookup.

    sudo resolvectl flush-caches
    getent ahostsv4 a.root-servers.net.
    nmcli -g IP4.DNS device show enp0s3
    ip -4 route show default dev enp0s3
    netback diagnose --device enp0s3 --policy ./policy.toml --json | tee after.json
    netback history --last 1 --json

Expected: the lookup returns 198.41.0.4, active DNS matches the resolvers in policy.toml and after.json says healthy. A return of rolled_back restores the injected state; use cleanup. For rollback_unverified or no_safe_action, retain the output and use cleanup. A connection recovered by cleanup alone is a failed repair test.

## 4. End the test

    bash ./restore.sh

This reactivates both original saved connection profiles. For DNS it also stops the temporary local DNS responder and flushes the resolver cache. Verify both interfaces show connected. If restoration fails, use your VM snapshot.

## 5. Repeat for a missing route

    cd ~/Downloads
    bash netback-break.sh dhcp

Change to the newly printed directory and repeat sections 2–4. This case removes the default IPv4 route on an active DHCP connection. Expect likely_dhcp, would_repair, then repaired. Before cleanup, confirm that ip -4 route show default dev enp0s3 shows a route again and the final diagnosis is healthy. This demonstrates route recovery through profile reactivation; a missing DHCP lease is a separate test.
