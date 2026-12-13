# NetBack
## Alpha 7.4 | Hackathon candidate

Use `netback baseline` on the intended healthy connection to store the current gateway and metric, profile, endpoint and peer identities in a separate per-user reference. Replacing it does not alter repair settings. A competing route remains blocked. When the saved route metric worsens and the endpoint moves to a better-ranked peer, the result is `route_priority_drift`. Missing or mismatched references and ties yield `route_conflict`. A device-bound TCP probe supplies separate evidence. The GUI shows local evidence instead of sending route conflicts to an AI service.

Use `netback diagnose --json` for structured guidance. Run `netback recheck` only when you want NetworkManager to reassess connectivity. It may change route preference under its own policy. NetBack never pins metrics. Check the resulting route and diagnosis. DNS reachability on a displaced interface remains unknown.

## Alpha 7.4 desktop

Startup runs a read-only scan with AI off. This contacts the configured probes. No repair is applied. Overview lists adapters and their lowest-metric default route preference, which can differ from policy routing. Trust is tied to the saved device and profile. Open Settings to change trust, edit repair preferences, open captures or run a DNS trial. History shows up to 100 recent scores across profiles. Preview repair evaluates suppression for the current context. Activity shows session events. The theme resets at launch.

For dns_drift, Smart Scan requests three statuses. NetBack compares them to measurements and writes the summary locally. Unavailable or contradictory responses fall back to measured results. Other diagnoses still use model prose. Model checks can incur charges.


## Dual Ethernet DNS recovery

On a DNS failure the controller tries a version-checked in-place undo while its checkpoint remains armed. It releases the checkpoint only after matching the applied settings, route, peer state and baseline checks. A full checkpoint recovery remains possible on a failed undo or process loss. NetworkManager may then change route priority. Verify both the reported outcome and the endpoint path before starting a second run.

Use `netback diagnose --json` to see the trusted device, path, peer configuration and host lookup. With another wired connection active, direct IPv4 DNS queries test the selected link separately from the host. The trusted interface needs a unique preferred default route and matching paths to the endpoint and approved DNS servers. Ties, conflicting probe domains, unsupported peers and uncertain link DNS prevent repairs. Multi-link mode requires resolvectl with systemd-resolved. DHCP reactivation remains single-link only.

Rollback compares the gateway and selected path. A metric change of exactly 20000 is tolerated only on an automatically configured route with successful path checks and matching peer state. Review the reported before and after values. Run the live tests from the companion QA bundle with `bash dual-test.sh rollback`, then `bash dual-test.sh learning` and `bash dual-test.sh repair`.

## Desktop quick start

Install the downloaded package on an Ubuntu desktop with `sudo apt install ~/Downloads/netback-alpha7.4.deb`. Open **NetBack** from Applications or run `netback gui` as your usual user. The CLI works on a headless guest.

Choose **Scan network** immediately, even with multiple adapters. It lists the active configuration and tests the system-selected IPv4 path to 1.1.1.1:443 and system resolution of a.root-servers.net. An isolated lab can fail these public checks by design. Choose **Check trusted profile** for your configured lab endpoint. In a terminal use `netback scan`.

**Smart Scan** starts off. In the GUI choose **Local · Ollama**, **Online · Gemini** or **Online · OpenAI**, review the model name, and click **Scan network**. Choose **Off** to return to measured results alone. The GUI remembers each model choice for the current window.

| Mode | CLI | Requirements |
|---|---|---|
| Off | `netback scan` | No AI service |
| Local | `netback scan --smart local` | Ollama running on this machine. Download the default local model once with `ollama pull qwen2.5:0.5b`. |
| Gemini | `netback scan --smart gemini` | Enter a Google Gemini API key at the hidden prompt or use `GEMINI_API_KEY`. Default model is `gemini-3.1-flash-lite`. |
| Online | `netback scan --smart online` | Internet access and an OpenAI API key with model access. The default is `gpt-4o-mini`. |

Both interfaces allow changing the model. For example, use `netback scan --smart online --model gpt-4o-mini`. Choose a locally installed model for Ollama or a Chat Completions model for OpenAI. Enter the API key in the masked GUI field or CLI prompt. For unattended OpenAI CLI use, set `OPENAI_API_KEY` in the process environment. NetBack never saves the key to disk. Your API account may incur charges. The online explanation sends adapter and route counts, TCP and name-lookup outcomes, trusted profile diagnosis and probe statuses when configured, and recent GUI event types. Interface names, IP addresses, raw logs and repair history stay out of the request. Service failures leave the measured scan available.

Open **Trust a connection** while the selected wired connection is healthy. Review the trusted DNS servers and connectivity check. Once saved, the GUI and CLI reuse these settings. With two active adapters, inspect their addresses and routes in the interface list. DNS repair can keep a secondary Ethernet connection active when the selected path is unambiguous. DHCP reactivation requires a single connection.

The activity panel records observed changes while the window is open. An adapter disappearing from the system, a present adapter losing carrier, and a connection profile deactivating are separate events. A change between polling intervals may be missed.

| Observed condition | What NetBack can do |
|---|---|
| Active DNS differs from trusted settings and lookups fail | Preview and temporarily restore active DNS after checking the approved resolver |
| DHCP profile has carrier but lacks an IPv4 address or default route | Preview and request one reactivation when DHCP recovery is enabled |
| Missing adapter or carrier | Explain the observed change so you can check the VM adapter or cable |
| DNS timeout or unconfirmed approved resolver | Report the evidence; change DNS only when the repair conditions hold |
| Configured TCP service unreachable, or NetworkManager reports a captive portal | Identify the observation and leave repair to the user |
| Competing connections or default routes | Show the interfaces and explain why a live repair is unavailable |

## Choose what a repair can change

Once a connection is trusted, open **Repair settings** or run `netback settings`. Default restores the ordered DNS addresses and DHCP permission from enrollment. Custom lets you set ordered IPv4 recovery DNS servers or turn DNS restoration off. Choose when one DHCP reactivation is permitted: missing IPv4 address, missing default route, either, or off. These are triggers for reactivating the approved DHCP profile. The DHCP service supplies the address and gateway. Saving preferences does not modify the active network. NetBack checks the proposed primary resolver before enabling DNS recovery. Preview the eligible repair with `netback repair` or **Preview repair**.

## Everyday use

Install the Debian package, then run these commands from any directory as your usual user:

    netback interfaces
    netback setup
    netback diagnose
    netback repair
    netback repair --apply
    netback history

Run setup while the connection is healthy. Choose your Ethernet profile and an Internet or isolated lab check. Confirm the displayed DNS servers only if they are trusted. DHCP repair is a separate opt-in. Setup saves one profile per user; rerunning it replaces the selection only after confirmation. A changed profile UUID requires setup again. Multiple active connections remain unsupported for live diagnosis/repair. Saved settings are used by status, diagnose, repair and trial dns. Explicit --device and --policy options still work. During manual fault injection, run setup before breaking the network. Diagnose and verify the repair before running the fault script's cleanup.

## Project guide • Linux lab edition • 0.1 alpha 7.4

A laptop can show a connected interface while every hostname fails to resolve. NetBack checks whether a known TCP service still responds, compares the active DNS settings with an approved policy, then tries one local repair. For an active DHCP profile with carrier and a missing address or default route, it can request one reactivation instead.

### Start in five minutes
Extract the ZIP on Linux. From the NetBack directory, run these commands with Python 3.11 or newer. Fixture mode works offline and needs no privileges.

    python3 -m netback diagnose --fixture fixtures/dns-drift.json
    python3 -m netback diagnose --fixture fixtures/healthy.json --json
    python3 -m netback diagnose --fixture fixtures/missing-lease.json
    /usr/bin/python3 -m unittest discover -s tests -v

Expect dns_drift, healthy and likely_dhcp respectively. JSON includes a source field. A fixture replays synthetic observations. A live capture measures the selected device.

### What ships
The netback directory contains the CLI, evidence collector, decision rules, NetworkManager adapter, repair controller and SQLite history. The fixtures and tests directories support offline verification. The lab directory contains a policy template, VirtualBox clone script, two DNS launchers and a process-loss test. The packaging directory contains the Debian build recipe; dist contains the experimental installer and checksum.

### Evidence status
The application and package are ready for a disposable guest evaluation. Automated tests and package extraction were exercised in the build environment. Real DNS and DHCP recovery, checkpoint restoration after process loss and a full Debian package lifecycle still require the two-VM acceptance run. Use VERIFY.txt for the recorded results.

<!-- page -->
## 01 / Prepare the isolated lab

Use your VirtualBox host to run two small Debian guests. Keep this lab separate from your Active Directory domain and your daily Kali connection. The gateway supplies DHCP, DNS and the TCP test service. The client is the only machine NetBack repairs. The lab requires no public DNS or Internet access once its packages are installed.

### Prepare a template
In a Debian 12 or 13 template, install prerequisites while the guest has Internet access. Use an administrator for package installation. Copy the extracted NetBack directory into the template, and ensure NetworkManager manages its wired interface. Power off the template. On the host, replace DebianTemplate with its actual VM name.

    sudo apt update
    sudo apt install network-manager iproute2 dnsmasq-base python3-gi
    # On the VirtualBox host, from the extracted project:
    sh lab/create-vms.sh DebianTemplate

The clones are NetBack-Gateway and NetBack-Client. Both should have a single internal-network NIC on NetBackLab. Inspect their settings, boot both, and take clean snapshots. On each guest run ip -br link and nmcli device status. Substitute the observed interface name everywhere this guide uses enp0s3.

### Start the gateway
In the gateway console, create an isolated Ethernet profile, activate it and add the alternate resolver address. Run the first DNS launcher from the project directory. Keep it running.

    sudo nmcli con add type ethernet ifname enp0s3 con-name lab-gateway \
      ipv4.method manual ipv4.addresses 192.168.77.1/24 ipv6.method disabled
    sudo nmcli con up lab-gateway
    sudo ip address add 192.168.77.2/24 dev enp0s3
    sudo sh lab/gateway-dns.sh

In a second gateway console run sudo sh lab/alternate-dns.sh. The first resolver serves canary.lab.test; the alternate returns a negative answer. In a third console start a TCP service backed by an empty directory.

    mkdir -p /tmp/netback-empty
    python3 -m http.server 8080 --bind 192.168.77.1 \
      --directory /tmp/netback-empty

<!-- page -->
## 02 / Approve the client and collect evidence

In the client VM, create the DHCP profile below. Copy its actual UUID into the profile field of your local policy. All commands in the following sections assume you are in the extracted NetBack directory.

    sudo nmcli con add type ethernet ifname enp0s3 con-name netback-client \
      ipv4.method auto ipv6.method disabled
    sudo nmcli con up netback-client
    nmcli -g connection.uuid con show netback-client
    cp lab/policy.toml lab/client.toml

### Policy values
Set repair_device to the client NIC, for example "enp0s3". Keep endpoint and expected at 192.168.77.1, port at 8080, hostname at canary.lab.test and resolvers at ["192.168.77.1"]. Leave allow_dhcp false until the DHCP exercise. Increase revision when reapproving after a material profile or lab change. The directory name alone does not establish network identity.

### Create a short command for this console
Define this shell function and variables in each client terminal where you use them. No package installation is needed. Use the distribution Python so the write path can import GI.

    nb() { /usr/bin/python3 -m netback "$@"; }
    dev=enp0s3
    policy=lab/client.toml
    mkdir -p evidence
    nb status --device "$dev" --policy "$policy"
    nb diagnose --device "$dev" --policy "$policy" --json \
      | tee evidence/healthy.json

Expect healthy with tcp true, dns expected and the correct profile UUID. Confirm the canary is absent from /etc/hosts. If the diagnosis is unsupported, inspect the notes, selected UUID, NetworkManager status and other active connections. If TCP fails, check the gateway console, service port and client route. If only DNS fails, inspect nmcli -g IP4.DNS device show and getent ahostsv4 canary.lab.test.

### Replay your own observation
A saved JSON capture can be replayed offline. Repair commands require a live device and policy. The CLI exits zero for a completed diagnosis even when it detects a fault. Read the diagnosis field in automation.

    nb diagnose --fixture evidence/healthy.json

<!-- page -->
## 03 / Repair DNS and verify rollback

From the client VM console, set the disposable profile to the alternate resolver. Capture the fault before applying anything.

    sudo nmcli con mod netback-client ipv4.ignore-auto-dns yes \
      ipv4.dns 192.168.77.2
    sudo nmcli con up netback-client
    nb diagnose --device "$dev" --policy "$policy" --json \
      | tee evidence/dns-before.json
    nb repair --device "$dev" --policy "$policy" --dry-run
    nb repair --device "$dev" --policy "$policy" --apply --json \
      | tee evidence/dns-repair.json
    nb diagnose --device "$dev" --policy "$policy" --json \
      | tee evidence/dns-after.json

Look for dns_drift, would_repair, repaired and then an independent healthy diagnosis. Confirm the active DNS is .1 and the saved DNS is still .2. Reconnecting this saved profile deliberately recreates the fault. If an earlier canary answer is cached, wait for expiry before counting a capture.

    nmcli -g IP4.DNS dev show "$dev"
    nmcli -g ipv4.dns con show netback-client
    sudo nmcli con up netback-client

### Force unsuccessful verification
Copy client.toml to negative.toml and change the hostname to absent.lab.test. If the approved resolver cannot confirm the expected address, expect resolver_unconfirmed. Preview should return no_safe_action. Check that active and saved DNS still match their pre-test values.

### Healthy-baseline trial
To exercise trial dns, use two lab resolvers that both serve the expected canary. Start with a working active resolver different from the approved one. For the supplied fixture, stop only the alternate DNS process, restart it with the additional argument --address=/canary.lab.test/192.168.77.1 (append it to the dnsmasq command in a temporary copy of the launcher). Confirm healthy and drift true. Then run:

    nb trial dns --device "$dev" --policy "$policy" --dry-run
    nb trial dns --device "$dev" --policy "$policy" --apply

A trial retains the approved active settings only after two healthy verification rounds. Restore the original alternate launcher before continuing the failure exercises.

<!-- page -->
## 04 / Exercise DHCP and local learning

Restore DHCP-provided DNS on the client, set allow_dhcp = true in client.toml, and confirm a healthy baseline. Use the VM console because reactivating a connection can interrupt SSH.

    sudo nmcli con mod netback-client ipv4.ignore-auto-dns no ipv4.dns ""
    sudo nmcli con up netback-client
    nb diagnose --device "$dev" --policy "$policy"
    ip -4 route show default

### Create a missing-route case
On this isolated client only, remove its default route. Leave the Ethernet carrier up and the DHCP server running. Verify likely_dhcp before proceeding. If NetworkManager immediately reinstates the route, record that observation; this run did not reproduce the fault.

    sudo ip -4 route del default dev "$dev"
    nb diagnose --device "$dev" --policy "$policy" --json
    nb repair --device "$dev" --policy "$policy" --dry-run
    nb repair --device "$dev" --policy "$policy" --apply --json
    ip -4 route show default
    nb diagnose --device "$dev" --policy "$policy" --json

Expect one reactivate_dhcp action and two healthy verification rounds. For the failure case, stop the gateway DHCP/DNS launcher, reproduce the missing route and repeat. Capture the outcome. NetworkManager can deactivate the client profile after lease loss. NetBack requires its UUID to remain identifiable for a write. Restart the gateway launcher and reactivate the client profile to recover the lab manually.

### What “learns” means here
Each invocation starts with fresh evidence. NetBack stores the action, profile UUID, outcome, UTC epoch timestamp and elapsed milliseconds in a private per-user SQLite database. A hash identifies the relevant policy, action and observed context. Two consecutive scored failures in that context suppress further attempts. Unknown results have zero weight. A verified success resets the failure sequence. Evidence expires after 30 days; the latest 1,000 attempts are retained. There is one eligible action per supported fault, so learning affects whether to retry it.

    nb history --last 10
    nb history --last 10 --json
    nb history --clear

The unit suite exercises suppression after repeated verified failures. A preflight refusal does not count as a failed repair. Inspect history under XDG_STATE_HOME/netback or ~/.local/state/netback.

<!-- page -->
## 05 / Validate, demonstrate and distribute

### Test process loss independently
On the client, recreate DNS drift with the original positive policy. In a second client console log active DNS once per second. Start the crash harness in the first console. It terminates its own process immediately after the D-Bus reapply returns. Keep NetworkManager and the guest running for more than 90 seconds.

    for i in $(seq 1 110); do date -Is
      nmcli -g IP4.DNS dev show enp0s3; sleep 1
    done | tee evidence/timeout-observer.txt
    # In the other console, from NetBack:
    /usr/bin/python3 -m lab.kill_after_apply --device enp0s3 \
      --policy lab/client.toml

Count a pass only if the observer records .2 → .1 → .2 and an independent comparison confirms the saved settings and baseline. The harness bypasses history to isolate daemon recovery. Revert both snapshots after the exercises.

### Record a reproducible demo
Show one healthy live capture, reproduce DNS drift, preview the repair, then show an independent lookup and active resolver after recovery. Repeat with the negative policy to demonstrate rollback. Include DHCP only after observing recovery. For each attempt retain before/after JSON, action, outcome and elapsed time. Report verified recoveries per attempt and verified rollbacks per forced failure. Identify synthetic replays explicitly. Check competition eligibility and disclose AI assistance when submitting.

### Experimental Debian installer
The CLI runs from source. The bundled package adds the netback command using Debian's system Python. Test it in a fresh disposable Debian guest with dependencies available. Run the installed command outside the extracted source directory. A full installation and upgrade lifecycle still needs guest validation.

    (cd dist && sha256sum -c SHA256SUMS)
    sudo apt install ./dist/netback_0.1.0~alpha7.4_all.deb
    (cd /tmp && netback --help)
    sudo apt remove netback
    # Rebuild from source with dpkg-deb:
    sh packaging/build-deb.sh

### Output and support boundary
no_safe_action covers unsupported or healthy states. would_repair is a preview. repaired means both post-change checks passed. rolled_back means the original state was verified after a failed attempt. rollback_unverified requires inspection. suppressed means retained failures blocked a repeat. An applied command exits 1 unless repaired. Piping into tee in Bash requires set -o pipefail if you need the CLI's failure status. The target is an explicitly approved standalone wired IPv4 lab. Real Wi-Fi repair, managed enterprise systems, background monitoring and Windows are beyond this release.
