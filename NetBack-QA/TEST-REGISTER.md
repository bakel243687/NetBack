# NetBack 7.4 · Ubuntu VM acceptance
## Alpha 7.4 | Hackathon candidate

Use `netback baseline` on the intended healthy connection to store the current gateway and metric, profile, endpoint and peer identities in a separate per-user reference. Replacing it does not alter repair settings. A competing route remains blocked. When the saved route metric worsens and the endpoint moves to a better-ranked peer, the result is `route_priority_drift`. Missing or mismatched references and ties yield `route_conflict`. A device-bound TCP probe supplies separate evidence. The GUI shows local evidence instead of sending route conflicts to an AI service.

Use `netback diagnose --json` for structured guidance. Run `netback recheck` only when you want NetworkManager to reassess connectivity. It may change route preference under its own policy. NetBack never pins metrics. Check the resulting route and diagnosis. DNS reachability on a displaced interface remains unknown.

## Alpha 7.4 desktop

Startup runs a read-only scan with AI off. This contacts the configured probes. No repair is applied. Overview lists adapters and their lowest-metric default route preference, which can differ from policy routing. Trust is tied to the saved device and profile. Open Settings to change trust, edit repair preferences, open captures or run a DNS trial. History shows up to 100 recent scores across profiles. Preview repair evaluates suppression for the current context. Activity shows session events. The theme resets at launch.

For dns_drift, Smart Scan requests three statuses. NetBack compares them to measurements and writes the summary locally. Unavailable or contradictory responses fall back to measured results. Other diagnoses still use model prose. Model checks can incur charges.


Start with both saved profiles active and the previous injection cleaned up. Use the console of a disposable Ubuntu guest with systemd-resolved and dnsmasq-base. Verify `dpkg-query -W netback` shows `0.1.0~alpha7.4`. Use the QA directory as the normal user. The Internet test profile must trust the currently working DNS on enp0s3.

## Priority checks on 7.4

Checkpoint 11 on 7.2.3 changed the route to 1.1.1.1 from enp0s3 to enp0s8. Test the in-place rollback first. Look for DNS restored in place, rolled_back, the original gateway and source on enp0s3, matching peer state, and healthy after cleanup. The runner records path samples during the harness and cleanup plus a final route comparison. Capture path-changes.txt if present. If the original link no longer wins, stop and inspect the actual routing table. A checkpoint fallback may reactivate the device.

## Live queue

1. Run `netback diagnose --json`. Check that enp0s8 appears in peers and the result is healthy. A refusal names the condition to inspect. Keep both interfaces connected for these cases.
2. Run `bash dual-test.sh rollback`. Type TEST at both prompts. Expect observed recovery DNS then rolled_back, the original 127.0.0.77 and dns_drift. Compare the recorded routes. A confirmed rollback accepts an automatic 20000 metric adjustment only when the selected path and peer checks still pass.
3. Run `bash dual-test.sh learning`. Expect two verified rollbacks with scores −1, −1 and a suppressed third attempt. The QA override targets only the selected link using resolvectl. The third attempt is guarded against a real write. History uses a temporary directory.
4. Run `bash dual-test.sh repair`. Confirm the preview before typing APPLY. Expect repaired and healthy with two successful verification rounds. This case uses the installed CLI and normal user history.
5. For a GUI test, run `bash inject.sh dns-dual`, then Check trusted profile, Preview repair and Apply repair. Record the results and use the printed restore.sh manually. Also use this manual mode to test process loss with the observer described below.

The three dual-test.sh runs create separate evidence directories and invoke their own restore.sh on exit after successful injection. Keep the printed manual cleanup path in case the VM or runner is interrupted. The 30-minute expiry only stops the local listener. Check both profiles, the original DNS and absence of the 127.0.0.77:53 listener after cleanup. If a case fails, keep its output for diagnosis. The peer sampling compares profile, IPv4 addresses, DNS and routes at intervals. Confirm continuous service separately with a known reachable internal endpoint during recording. Sampling can miss short interruptions.

Legacy `bash inject.sh dns`, `dhcp` and `baseline` exercise the isolated path and temporarily disconnect enp0s8. For a single-link comparison run the old dns injection, then rollback-check.py rollback or live-learning.py, then the exact restore.sh. Never count simulations as VM passes.

## Previous 7.2.2 observations

Checkpoint 7 restored DNS but reported a default_gateways mismatch. The measured metric was 20100 after rollback and 100 after cleanup. The immediate pre-repair value was not recorded. Checkpoint 8 gave the same mismatch on the first live learning attempt and score 0. Repeat both cases on this build.

### Isolated learning checks

Run `/usr/bin/python3 learning-check.py` without sudo. This uses simulated adapters and observations, actual NetBack logic and a fresh private SQLite database reopened between attempts. Off and both mocked model transports should show two rollbacks, scores [-1, -1], a suppressed third attempt, two DNS writes and a fresh preview for a changed policy revision. Mock responses deliberately recommend a retry. They cannot authorize one.

Run `/usr/bin/python3 learning-check.py --mode local` with Ollama and qwen2.5:0.5b installed. For a real online response, `/usr/bin/python3 learning-check.py --mode online` sends a synthetic scan to OpenAI with your API key and may incur API charges. Use --model NAME to override either default. An unavailable provider is incomplete. Review each explanation for reachable TCP, failed name lookup, and no invented cause or claimed repair. These probes measure response quality and decision isolation. The model sees aggregate measurements without scores or repair history.

## Alpha 7.2.1 VM evidence

Forced rollback restored 127.0.0.77, blank saved DNS, failed lookup and dns_drift. The application returned rollback_unverified. The journal shows activation completing about 285 ms after the rollback acknowledgement. The exact mismatch was not recorded. Checkpoint 6 rolled back automatically about 90 seconds after creation during the process-loss test. The observer saw 127.0.0.77 again at 23:17:01 WAT and diagnosis confirmed drift. The final saved-profile recheck and cleanup were not included in the transcript. A previous test unit occupied 127.0.0.77:53.

## Alpha 7.2.1 historical register

## Recorded results

| Check | Result and evidence |
|---|---|
| DNS repair on Ubuntu 24.04 VM | Live pass. DNS drift → restore_dns → repaired. Two internal checks passed. After cache flush, the OS lookup returned 198.41.0.4 via the isolated test configuration. The active DNS list was 1.1.1.1, 10.136.210.190, 10.134.72.210. |
| DHCP default-route recovery on Ubuntu 24.04 VM | Live pass. The default route was absent before repair. likely_dhcp → reactivate_dhcp → repaired. Before cleanup the route returned via 10.0.2.2, source 10.0.2.15, metric 100; final diagnosis healthy. History epoch 1796971760, elapsed 12,389 ms, same profile as the DNS run. New lease acquisition and persistent DHCP outage remain unverified. |
| DNS repair history | Live pass. Profile 1eef7e45-3b9d-3043-bee3-fc5925c90273, epoch 1796971084, 12,434 ms. This is one successful transaction. Earlier preflight refusals were observed. No success-rate estimate. |
| Dual-interface refusal | Live observed on enp0s3 with enp0s8 active. Diagnosis returned unsupported and repair returned no_safe_action. |
| Automated tests | 42 passed against Python modules extracted from the Debian package. Current evidence files refer to 7.4. No guest network changes in that suite. |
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

## Google Gemini
On a healthy connection, run `netback scan --smart gemini`. Enter the Google key only at the hidden Gemini prompt. Check the answer against measured TCP and host DNS. For an optional separate comparison run `/usr/bin/python3 learning-check.py --mode gemini`. This uses real model inference with simulated network actions. Each request may incur charges. Never include credentials in evidence.
