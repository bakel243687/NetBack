# NetBack Build Handbook

**Self-healing networking for Linux**  
Project blueprint for Bakel Gideon Tonka · December 2026

## 01 / Product and release decision

NetBack diagnoses a local connectivity failure, makes one permitted repair, checks whether it worked, and rolls back if verification fails. It remembers which repairs worked under comparable conditions on the same connection profile. The point is to **restore connectivity**, not just display a diagnosis.

**First release: a Linux CLI. Package that same CLI as a `.deb` when the repair paths pass integration tests. Skip AppImage and Windows for the hackathon.** A CLI is the interface; a Debian package is an installation format. You do not have to choose between the two.

| Delivery option | Decision | Why |
|---|---|---|
| `netback` CLI | Build first | Works over SSH and in a VM console; easy to test, script and record. |
| `.deb` installing the CLI | Release after testing | Declares system dependencies and gives Debian-family users a standard install and uninstall path. |
| AppImage | Skip for the repair engine | It can bundle app dependencies, but cannot give a portable app permission to change a host’s network or make NetworkManager present on every host. Consider it later for a read-only GUI. |
| Native Windows version | Later, only if needed | Can reuse rules and history design, but needs separate networking, elevation and rollback code. |

### Scope that can ship

- **First users:** Students and home-lab operators running Linux with NetworkManager on devices and networks they control.
- **First target:** One Debian VM using NetworkManager, wired Ethernet and IPv4. Do not assume it is the active manager just because it is installed.
- **Two repair actions:** Restore an explicitly approved DNS policy when it has drifted; reactivate a selected DHCP connection once when link is up but its usable IPv4 configuration is missing.
- **One intentionally useful fallback:** Diagnose and explain why NetBack cannot safely act. Do not repair unmanaged, domain-managed, VPN, ambiguous multi-interface or production systems in v0.1.
- **Kali and Raspberry Pi OS:** Test on each separately after the Debian VM. A successful build or install on Debian is not a compatibility claim for the others.

This project can start with your Kali “connected but DNS broken” case. For the demo, reproduce that failure on a disposable VM, not the connection you need to submit.

<!-- PAGE -->

## 02 / Architecture and tool choices

**Control flow:** Select profile → collect evidence → classify → check permissions → checkpoint → apply one repair → verify → commit or roll back → record outcome.

| Layer | Pick | Responsibility |
|---|---|---|
| CLI and orchestration | Python 3.11+; `argparse`, `dataclasses`, `logging`, `tomllib` | Commands, evidence types, policy and explicit state transitions. |
| Linux observation | `ip -j`, `nmcli`, OS resolver; `dnspython` for controlled direct DNS checks | Link, effective routes, active profile, resolver facts and bounded probes. |
| Linux repair | NetworkManager D-Bus via system PyGObject/libnm bindings | Apply/activate on one managed device; create, roll back or discard that device’s checkpoint. |
| Learning and history | Python `sqlite3` | Local, bounded repair history. Store outcomes, not network secrets or DNS queries. |
| Development and QA | Git, `pytest`, VirtualBox, snapshot of Debian client VM; isolated gateway/DNS fixture | Fast rule tests plus real before/after tests. A mock does not prove network recovery. |
| Release | `pyproject.toml`, `debhelper`, `dh-python` / `pybuild`, `lintian` | Installable package once the support matrix is verified. |

**Build the adapter in two passes.** Start with read-only `ip -j` and `nmcli` calls. Use explicit fields and stable output conventions where available; never parse a full human table. Then wire live writes to NetworkManager D-Bus/libnm. Use timeouts, argument arrays, fixed executables and validated inputs. Neither logs nor learned records can issue commands.

### Module boundaries

```text
src/netback/
  cli.py               status, diagnose, repair, trial, history
  collector.py         link, address, route, DNS and health evidence
  rules.py             pure function: evidence -> diagnosis
  policy.py            scope, allowed actions, approved DNS policy
  executor.py          checkpoint/apply/verify/rollback state machine
  history.py           SQLite events and candidate ranking
  adapters/linux_nm.py NetworkManager checkpoint and repair operations
tests/
  unit/                fixtures, decisions, ranking, failure paths
  integration/         real NetworkManager in disposable lab VM
```

Keep OS-specific operations in the adapter. The rest of the project should run against a fake adapter in unit tests. Use a system Python environment that can see the distro’s GI modules, or explicitly expose system site packages to the development virtual environment. Do not assume a clean pip environment can import libnm.

<!-- PAGE -->

## 03 / Diagnosis and repair policy

Use evidence in layers. A Wi-Fi icon only tells you something about the local link. It doesn’t tell you whether routing or DNS works. Use fixture targets you control and treat a timed-out probe as **unknown** until corroborated.

| Evidence | Classification | v0.1 action |
|---|---|---|
| Link down, Wi-Fi not associated, or device unmanaged | Link or unsupported state | Report only. Do not switch Wi-Fi networks or toggle radios. |
| Link up, selected profile is configured for DHCP, client lacks a usable IPv4 lease or required route | Likely DHCP/configuration failure | One scoped profile reactivation, with console access for early testing. If still broken, stop. |
| Address and route present; controlled IP service reachable; expected DNS lookup fails; DNS config differs from approved policy | Local DNS drift | Restore the approved policy for this exact profile. If no trusted policy exists, report only. |
| Address/route present but even the controlled IP probe fails | Reachability issue or inconclusive | Report only. Local firewall, gateway and upstream failures can look alike. |
| Checks pass or signals conflict; portal, VPN or multiple routes suspected | Healthy or ambiguous | Do not write network settings. |

### What counts as verification

- **IP:** Test the specific IPv4 route and a known TCP endpoint independent of name resolution. ICMP failure alone is not proof of a broken network. In a multi-interface VM, reject ambiguous results or verify the route uses the target interface.
- **DNS:** Query an operator-controlled, expected positive record through the OS resolver, and use a direct query to the configured resolver as a separate signal where useful. Use a fresh lab record or controlled low-TTL canary to reduce the chance that cached success masks the fault. A normal NXDOMAIN for a nonexistent name is not a resolver outage.
- **Success:** The previously failing required checks now pass over two short verification rounds. The active connection still has the expected identity, and every required check that passed before still passes. If a check was required but its result is unknown, do not commit.
- **Outside the lab:** Do not depend on one public hostname or quietly replace a school, VPN, AD or ISP resolver. Use explicitly approved targets and resolvers. The first version never edits global DNS, `/etc/resolv.conf`, routes, firewall rules, or unrelated profiles.

Use a policy file keyed by a locally approved NetworkManager profile UUID. SSID alone is not a trustworthy identity. If the saved profile or context changes materially, require re-approval before applying its saved DNS policy.

<!-- PAGE -->

## 04 / Rollback and learning

### Treat every write as a transaction

1. **Preflight:** Confirm device/profile identity, permission, and support status. Record a current snapshot and required checks. For `trial`, require a healthy baseline before changing anything. For `repair`, the network may already be broken; rollback protects against making it worse.
2. **Guard:** Ask NetworkManager for a checkpoint on the selected device with a nonzero timeout. A 90-second lab timeout is a starting point; reserve time for verification and retest before tuning it. Do not write if no checkpoint is available or another repair is in progress.
3. **Apply one action:** Prefer active-device reapply for supported DNS settings; otherwise use only an explicitly tested scoped path. Reactivation can interrupt SSH. Do initial testing from the VM console and do not imply automatic reconnect from a local-only test.
4. **Resolve:** If verification passes, discard the checkpoint. If it fails, request rollback, inspect the per-device result and recheck configuration and health. Report “rollback unverified” if you cannot confirm it. During an existing outage, “original settings restored” does **not** mean “connectivity restored.”
5. **Test process loss:** Kill the NetBack process after apply, then observe from the VM console whether NetworkManager’s timer restores the tested change. Do not assume the same guarantee if NetworkManager itself restarts, or if the host loses power.

[NetworkManager’s checkpoint API](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/gdbus-org.freedesktop.NetworkManager.html) supplies creation, timeout, rollback and discard operations. [Device Reapply](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/gdbus-org.freedesktop.NetworkManager.Device.html) applies supported changes to the active connection. Do not assume that persistent profile edits behave the same as temporary mutations: prove that both active state and any saved settings are restored before supporting such edits.

### Learn without training a model

- **Context:** Key the history by approved profile UUID, fault class, action ID, and relevant config/policy revision. Never copy a learned recommendation to another profile merely because the Wi-Fi name matches.
- **Update:** Record verified success, no improvement, rollback, or unknown. Unknown observations add no success evidence. Rank only candidates that the *current* diagnosis and policy already permit. If there is just one valid action, history may suppress it; it cannot invent another.
- **Relearn:** After a verified failure, demote that candidate. As a starting policy, require fresh diagnosis after one failure and temporarily suppress an action after two verified failures in the same context. Reset trust when the operator changes the approved policy; expire old evidence after 30 days.
- **Privacy:** Keep records local; restrict file permissions, cap retention, and provide a clear-history command. Store result codes and timings, not passwords, payloads, MAC addresses, or raw URLs. No training pipeline or telemetry is needed to ship.

<!-- PAGE -->

## 05 / CLI and build sequence

The commands below describe the interface to implement. They are not commands for an existing, released NetBack binary.

```text
netback status --device enp0s3
netback diagnose --device enp0s3 --json
netback repair --device enp0s3 --dry-run
netback repair --device enp0s3 --apply
netback trial dns --device enp0s3 --policy lab-ipv4
netback history --last 10
```

Default to read-only. Require explicit opt-in and suitable local authorization for writes; do not give the whole CLI unrestricted root privileges or weaken polkit. A production service can be considered after the manual lifecycle is reliable. Define machine-readable outcomes such as `healthy`, `repaired`, `rolled_back`, `no_safe_action`, and `rollback_unverified`. Include one sentence of evidence with each decision.

### Build in this order

| Stage | Do this | Exit condition |
|---|---|---|
| 1. Lab and observations | Snapshot the guest; build `status` and capture known-good and failing read-only fixtures. | The classifier distinguishes link, DHCP, DNS and inconclusive states. |
| 2. One complete repair | Prototype DNS drift restoration and run preflight, checkpoint, apply and verification. | Good case commits; failed verification and agent termination restore the tested state. |
| 3. Second repair | Add the DHCP profile reactivation action. | A missing-lease case calls a different action; repeated failure stops after one attempt. |
| 4. Learning | Persist events and add ranking, suppression, expiry and policy reset. | An earlier success is reused only in a comparable context; failure changes future behavior. |
| 5. Delivery | Document setup, capture the demo, publish tested claims, then package. | A judge can reproduce the run or watch an accessible walkthrough. |

### Skills to learn, in order

1. **Linux networking:** Interfaces, DHCP lease flow, default routes, DNS resolution and NetworkManager connection profiles. Inspect each failing layer independently; your AD DNS, Kali troubleshooting and VirtualBox work already cover much of this ground.
2. **Python engineering:** Type evidence objects, write pure decision functions, structure CLI output, manage timeouts and model errors explicitly. Get comfortable mocking your adapter in `pytest`.
3. **D-Bus, libnm and polkit:** Distinguish device from connection profile, observe activation state transitions, use scoped authorization and prove checkpoint behavior.
4. **QA and release:** VirtualBox snapshots, reproducible fault fixtures, SQLite migrations, Debian packaging, and safe upgrade/uninstall checks. Learn packaging after the recovery tests pass.

<!-- PAGE -->

## 06 / Testing and judging demo

### Lab topology

Use a snapshot-able Debian client and one small gateway/DHCP/DNS fixture on a VirtualBox internal network. A Linux VM with a lightweight DNS/DHCP service such as dnsmasq is enough for the fixture. Use a fixed lab-only TCP endpoint and a controlled DNS zone such as `lab.test`. Have a console for both VMs. If you use NAT for setup, detach it during judged runs or prove it cannot carry the probes. Avoid bridged mode for the lab DHCP service.

| Case | Pass criterion |
|---|---|
| Healthy baseline | Diagnosis is healthy; no live settings change. |
| Wrong local DNS, reachable IP endpoint | Only the approved profile DNS is restored; the fresh OS lookup returns the expected record. |
| Missing lease, DHCP available again | Scoped reactivation obtains a usable lease and passes route and service checks. |
| DHCP server remains unavailable | Attempt limit is respected; no static-IP guess or repeated reactivation. Report unresolved. |
| Previously successful fix now fails | Verification rejects it, prior config is confirmed restored, and the next comparable attempt reruns diagnosis instead of blindly replaying it. |
| Agent killed mid-change | A separate console confirms NetworkManager times out and restores the tested state. |
| Unsupported profile or conflicting evidence | No repair call. Logs explain why. Neither DNS nor another interface is modified. |

### Competition run

If time is short, demo DNS repair plus case detection and verified rollback. Label DHCP and adaptive ranking as planned if they are not working. Do not count those as delivered features.

1. **Start with the problem.** Show “connected” with a failing lookup while the lab TCP endpoint still responds.
2. **Show recovery, not a simulated badge.** Run NetBack and rerun the same lookup. Use before/after timestamps to show the observed recovery time.
3. **Show the tool can say no.** Repeat with an approved fix that no longer works in the fixture; verify rollback and show the outcome in local history. Add the DHCP case if it passes.
4. **End with the boundary.** This fixes supported device-side faults; it cannot fix an ISP outage or certify a network. State how many scenarios and repeats you actually ran.

Report **verified recoveries / attempts**, **verified rollbacks / forced failures**, **unnecessary writes in healthy and unsupported cases**, and a simple recovery time range. Separate mock tests from live VM evidence. A small, reproducible result is better than a broad claim.

**SafeSpace submission note:** The [official schedule](https://safespace-hacks.devpost.com/details/dates) shows Dec 9, 2026 at 5 p.m. EST (11 p.m. WAT) for submissions. The [rules](https://safespace-hacks.devpost.com/rules) still name Nov 22 as the build cutoff. Confirm late-build eligibility before entering any new build. Use synthetic lab data and disclose AI assistance and pre-existing components accurately. This handbook is a build specification, not proof of a running prototype.

<!-- PAGE -->

## 07 / Packaging and Windows

### Debian package after the CLI is stable

- Package the CLI entry point, man page and license. Declare runtime dependencies such as Python, NetworkManager and the binding packages actually used on the chosen release (for GI/libnm, check `python3-gi` and `gir1.2-nm-1.0`). Keep test-only tooling out of runtime dependencies.
- Ship installation without enabling auto-repair or altering network settings. Make opt-in policy easy to audit. Test fresh install, supported upgrade, uninstall, and unsupported-host behavior on disposable machines.
- Build with `debhelper` and `pybuild`, run `lintian`, publish checksums, and label tested distro versions and architectures. Consider a systemd timer in a later release, with a per-device lock, rate limits, explicit authorization and a documented disable switch.
- If you need a desktop UI later, have it call the same CLI or a narrowly authorized service. Do not embed a privileged repair process in a portable GUI just to distribute one file.

### Windows version: reuse the decisions, rewrite the adapter

Start with a **read-only Windows CLI** for local adapters. PowerShell’s [Get-NetIPConfiguration](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipconfiguration) and [Get-DnsClientServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientserveraddress) expose data to build an equivalent collector. [Set-DnsClientServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/set-dnsclientserveraddress) is a later repair primitive; static values override DHCP-provided DNS, so rollback must restore the original DHCP-versus-static mode as well as any addresses.

Before any Windows write, design and test a separate elevated, deadline-based rollback task or service that survives termination of the CLI. NetworkManager checkpoints do not exist on Windows. Do not touch managed domain or VPN adapters in the first Windows release. Testing Windows support is a separate milestone, not a checkbox on the Linux build.

### Primary references

- [NetworkManager checkpoints and rollback](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/gdbus-org.freedesktop.NetworkManager.html) · [libnm usage with Python](https://networkmanager.pages.freedesktop.org/NetworkManager/libnm/usage.html)
- [NetworkManager DNS modes](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/NetworkManager.conf.html) · [nmcli reference](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli.html)
- [Debian package dependencies](https://www.debian.org/doc/debian-policy/ch-relationships.html) · [Debian pybuild](https://manpages.debian.org/unstable/dh-python/pybuild.1.en.html) · [AppImage documentation](https://docs.appimage.org/introduction/index.html)

**First work session:** Create the isolated VM topology and implement `netback diagnose --json`. Keep one healthy fixture and one deliberately broken DNS fixture. Do not start packaging or writing automatic repairs until the diagnosis reliably distinguishes those two.
