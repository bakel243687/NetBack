# Test NetBack as an everyday user

Use your Ubuntu VM snapshot and its VirtualBox console. Keep your installed alpha 7 package. Run the script as your usual user. It temporarily disconnects enp0s8 for the test on enp0s3.

1. From any folder run `netback scan` or click **Scan network**. Run `bash ~/Downloads/netback-user-test.sh baseline` to verify enp0s3 independently. If the baseline fails, inspect the output before continuing.
2. While DNS works, run `netback setup` or click **Trust a connection**. Select enp0s3 and the Internet check. Review the displayed DNS servers and confirm only if you trust them. DHCP recovery is optional. An existing matching setup can be reused.
3. Run `bash ~/Downloads/netback-user-test.sh dns`. If using the copy inside the source ZIP, invoke `bash lab/netback-break.sh dns` from the NetBack source directory instead. The helper checks the saved settings and creates the fault independently of NetBack repair.
4. After “Fault injected,” run `netback diagnose`, then `netback repair` for a preview. The GUI equivalents are **Check trusted profile** and **Preview repair**. Look for dns_drift and would_repair before applying.
5. Run `netback repair --apply` or click **Apply repair** exactly once. If repaired, run `sudo resolvectl flush-caches`, then `getent ahostsv4 a.root-servers.net.`. Expect 198.41.0.4. Confirm `netback diagnose` reports healthy. Check `netback history` or the Repair history tab.
6. Run the exact cleanup command printed by the script after verification, or immediately if the diagnosis or repair is unexpected. Cleanup restores both original connections and removes the temporary DNS service.
7. To test the missing default route separately, enable DHCP recovery during setup on the healthy connection, run the helper with `dhcp`, then repeat the preview and apply steps. Verify the restored route with `ip -4 route show default dev enp0s3` before cleanup.

Setup remembers the connection, approved DNS, test targets and DHCP permission for this user. Both interfaces reuse these settings. The optional --policy argument is for an operator who explicitly chooses an alternative configuration.
