# NetBack alpha 7.2.1 acceptance register

## Recorded results

| Check | Result and evidence |
|---|---|
| DNS repair on Ubuntu 24.04 VM | Live pass. DNS drift → restore_dns → repaired. Two internal checks passed. After cache flush, the OS lookup returned 198.41.0.4 via the isolated test configuration. The active DNS list was 1.1.1.1, 10.136.210.190, 10.134.72.210. |
| DHCP default-route recovery on Ubuntu 24.04 VM | Live pass. The default route was absent before repair. likely_dhcp → reactivate_dhcp → repaired. Before cleanup the route returned via 10.0.2.2, source 10.0.2.15, metric 100; final diagnosis healthy. History epoch 1796971760, elapsed 12,389 ms, same profile as the DNS run. New lease acquisition and persistent DHCP outage remain unverified. |
| DNS repair history | Live pass. Profile 1eef7e45-3b9d-3043-bee3-fc5925c90273, epoch 1796971084, 12,434 ms. This is one successful transaction. Earlier preflight refusals were observed. No success-rate estimate. |
| Dual-interface refusal | Live observed on enp0s3 with enp0s8 active. Diagnosis returned unsupported and repair returned no_safe_action. |
| Automated tests | 42 passed against Python modules extracted from the Debian package. Verbose results in evidence/packaged-tests.txt. No guest network changes in that suite. |
| CLI replay | Five saved fixture results under evidence/. Healthy, link down, probable DHCP issue, DNS drift and inconclusive reachability matched expectations. |

## Changes to track

| Priority | Change | Acceptance test |
|---|---|---|
| High | Allow read-only diagnosis with both NICs connected. Report host-wide DNS and interface-specific observations separately. | On this VM select enp0s3 with enp0s8 active. Show both routes, selected interface and scope of each result without asking for disconnection. |
| High | Support repair with a second adapter active when the tool can prove the affected path. | Inject drift on enp0s3. Bind verification to that interface, confirm its DNS recovery and show enp0s8 addresses, DNS, routes and profile stay intact. Block the write with a specific reason if the path is ambiguous. |
| High | Improve checkpoint feedback. Older runs saw timeout followed by checkpoint overlap. Longer timeout and overlap detection shipped. | Reproduce an occupied device and distinguish it from authorization or bus timeout. Demonstrate rollback and process-loss recovery. |
| Medium | Align the injector with Custom DNS and DHCP preferences. Its baseline equality check can reject a healthy custom configuration. | Start from healthy active DNS different from the approved recovery DNS. Verify baseline and recovery target separately. Reject incompatible fault cases before disconnecting. |
| Medium | Identify stale test DNS services and improve cleanup after interrupted tests. | An occupied 127.0.0.77:53 names the conflicting test unit before the adapter is disconnected. Cleanup restores both profiles and releases that socket. |
| Medium | Improve everyday UI wording and settings inspection. | Preview names the adapter, target DNS, and the exact apply command. Read saved choices in CLI without entering an edit prompt. |

## Live VM queue

Use the VirtualBox console and guest snapshot. Start each case with the previous run cleaned up. Use the exact restore.sh path printed by the injector even if a repair succeeds. Save command output and independent checks before cleanup. Do not clear your daily repair history.

1. **Healthy no-op.** Run the baseline helper. For profile diagnosis isolate enp0s3 by temporarily disconnecting enp0s8. Run netback diagnose and netback repair. Expect healthy and no_safe_action, with the same DNS, addresses and routes before/after. Reconnect netplan-enp0s8.
2. **Missing DHCP default route — completed.** With both adapters back, run bash inject.sh dhcp. After “Fault injected,” capture ip -4 route show default dev enp0s3, netback diagnose and netback repair. Expect likely_dhcp and reactivate_dhcp. Apply once. Before cleanup record the returned route, healthy diagnosis and history. Count this as route recovery only. An immediately restored route means the fault was not reproduced.
3. **Forced rollback.** Start a fresh bash inject.sh dns. Record active DNS, saved DNS (nmcli -g ipv4.dns connection show netplan-enp0s3) and the failing lookup. Run /usr/bin/python3 rollback-check.py rollback. Require observed active recovery DNS, rolled_back, then independent confirmation that active DNS is 127.0.0.77, the saved profile still matches, and the original failure returns after flushing caches. Cleanup. The harness forces an exception after a real write. It exercises rollback plumbing; also test an actual post-change verification failure on the isolated fixture.
4. **Process loss.** Fresh DNS injection. From a second VM terminal log active DNS once per second for 120 seconds, starting before the harness: `for i in $(seq 1 120); do date -Is; nmcli -g IP4.DNS dev show enp0s3; sleep 1; done | tee ~/netback-crash-observer.txt`. In the first terminal run /usr/bin/python3 rollback-check.py crash. The process deliberately terminates itself. Keep NetworkManager running. Require observed faulty → recovery → faulty DNS without cleanup or manual reconnection, and confirm original profile and failing lookup. Cleanup after observation.
5. **Controlled gateway cases.** Use the isolated gateway/client topology in NetBack-Project-Guide.md. Test DHCP lease acquisition and unavailable DHCP separately; verify a single reactivation or justified refusal if the profile has disappeared. For a real verification failure, make the controlled TCP or DNS service unavailable after apply and during verification, then restore service to compare the baseline. Record rollback_unverified honestly if restoration cannot be established. A nonexistent canary at preflight tests refusal only. For DNS trial, use two working resolvers that answer the same canary; run trial dns preview/apply with a healthy, differing active configuration. For learning, require two scored live failures in the same context, then prove suppression without an additional write. The forced-exception harness does not populate this history.
6. **UI and distribution.** Verify CLI and GUI observe the same saved options and repair history. Toggle cable, reconnect, and remove a disposable adapter separately. Check feed events, capture replay and settings cancel/reset. Exercise AI off, installed local model, online with your own key, and unavailable provider. Record measured results separately from model text. On a separate guest/snapshot check fresh package installation, upgrade, launch and removal; test history clearing only in a disposable user account.
