# Alpha 7.4 | Hackathon candidate

Use a disposable Ubuntu VirtualBox snapshot and its console. Keep API keys out of captures. The evidence directory includes local network details.

1. Close the previous GUI. Install the new .deb. Run netback diagnose. If a previous test remains active, use only its own restore.sh. With both profiles restored, netback recheck requests a system connectivity reassessment. NetworkManager may change priorities. It can time out. If the path is still wrong, keep the JSON and stop. Do not force a metric for this acceptance run.
2. When the intended path is healthy, run netback baseline once. This replaces only the local reference after checks. Open netback gui. Run bash final-check.sh in the QA directory. Confirm both devices and check the diff for T03. Open History and compare the previous repair and score with netback history --last 1 --json.
3. For the live demo run bash inject.sh dns-dual. Keep the printed cleanup command. Capture netback diagnose --json and scan again. If routes compete, expect route_conflict or route_priority_drift. Record endpoint_device and bound_tcp, preview refusal and peer status. Do not apply. Restore and recheck. This branch does not establish DNS repair.
4. If dns_drift is confirmed, preview and record netback history --last 1 --json. Choose Apply and decline. Check that history and the injected resolver are unchanged. Then approve one eligible DNS repair. Verify healthy diagnosis, history score and both interfaces. AI is optional.
5. Run this injection's restore.sh in all cases before its timer expires. Confirm no test socket remains at 127.0.0.77:53, both profiles are connected and ip route get 1.1.1.1 uses the original path. Keep the VM snapshot until those checks pass.

The two route labels distinguish competition from a verified change relative to a reference. Neither label proves the change was undesirable. No route writes are implemented. Bound TCP tests one endpoint only. DNS reachability on a displaced interface remains unverified. An unavailable probe is not evidence of a broken link. A gateway outage and an upstream outage cannot be distinguished from this probe alone.
