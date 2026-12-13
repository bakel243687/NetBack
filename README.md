# NetBack

NetBack diagnoses IPv4 connectivity problems on Linux and offers user-approved DNS and DHCP recovery for trusted NetworkManager profiles.

**Alpha 7.4** · [Ubuntu installer](dist/netback_0.1.0~alpha7.4_all.deb) · [Change history](CHANGELOG.md) · [VM tests](NetBack-QA/TEST-REGISTER.md) · [Architecture](archive/NetBack-Architecture.png)

From the repository root, verify and install the package.

```bash
(cd dist && sha256sum -c netback_0.1.0~alpha7.4_all.deb.sha256) && sudo apt install ./dist/netback_0.1.0~alpha7.4_all.deb
```

## Alpha 7.4 | Hackathon candidate

Use `netback baseline` on the intended healthy connection to store the current gateway and metric, profile, endpoint and peer identities in a separate per-user reference. Replacing it does not alter repair settings. A competing route remains blocked. When the saved route metric worsens and the endpoint moves to a better-ranked peer, the result is `route_priority_drift`. Missing or mismatched references and ties yield `route_conflict`. A device-bound TCP probe supplies separate evidence. The GUI shows local evidence instead of sending route conflicts to an AI service.

Use `netback diagnose --json` for structured guidance. Run `netback recheck` only when you want NetworkManager to reassess connectivity. It may change route preference under its own policy. NetBack never pins metrics. Check the resulting route and diagnosis. DNS reachability on a displaced interface remains unknown.

## Alpha 7.4 desktop

Startup runs a read-only scan with AI off. This contacts the configured probes. No repair is applied. Overview lists adapters and their lowest-metric default route preference, which can differ from policy routing. Trust is tied to the saved device and profile. Open Settings to change trust, edit repair preferences, open captures or run a DNS trial. History shows up to 100 recent scores across profiles. Preview repair evaluates suppression for the current context. Activity shows session events. The theme resets at launch.

For dns_drift, Smart Scan requests three statuses. NetBack compares them to measurements and writes the summary locally. Unavailable or contradictory responses fall back to measured results. Other diagnoses still use model prose. Model checks can incur charges.


To run the automated suite from the repository root, use `/usr/bin/python3 -m unittest discover -s tests -v`. Build the package with `sh packaging/build-deb.sh`. Use a disposable Ubuntu VM for the interactive network tests in NetBack-QA.


## Dual Ethernet DNS recovery

Use `netback diagnose --json` to see the trusted device, path, peer configuration and host lookup. With another wired connection active, direct IPv4 DNS queries test the selected link separately from the host. The trusted interface needs a unique preferred default route and matching paths to the endpoint and approved DNS servers. Ties, conflicting probe domains, unsupported peers and uncertain link DNS prevent repairs. Multi-link mode requires resolvectl with systemd-resolved. DHCP reactivation remains single-link only.

Rollback compares the gateway and selected path. A metric change of exactly 20000 is tolerated only on an automatically configured route with successful path checks and matching peer state. Review the reported before and after values. Run the live tests from the companion QA bundle with `bash dual-test.sh rollback`, then `bash dual-test.sh learning` and `bash dual-test.sh repair`.

## Desktop quick start

Open **NetBack** from Applications or run `netback gui` as your usual user. The CLI works on a headless guest.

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


NetBack gathers link, IPv4 address, route, TCP and OS resolver evidence on one approved NetworkManager Ethernet profile. It offers active DNS restoration and one DHCP profile reactivation per invocation. DNS trials require a healthy baseline. A timed checkpoint protects live changes. SQLite remembers verified outcomes by policy and connection context.

## Start here

Read **NetBack-Project-Guide.md**. The full guide covers setup, the isolated two-VM lab, repair, rollback, history, the hackathon demonstration and remaining validation. The historical DNS-specific acceptance instructions are also in lab/README.md.

    /usr/bin/python3 -m netback diagnose --fixture fixtures/dns-drift.json
    /usr/bin/python3 -m unittest discover -s tests -v

Python 3.11+ suffices for fixtures. Live mode additionally requires Debian NetworkManager, iproute2 and getent; live changes use PyGObject on the system bus. Use the guest console and an account with NetworkManager authorization. Use a local policy copy with the guest's profile UUID. All repair commands default to preview. DNS repair is temporary. The project targets a standalone IPv4 wired lab; Wi-Fi, enterprise/domain profiles, VPNs and Windows are outside this release.

## Distribution and verification

dist/ contains an experimental Debian package and its checksum. packaging/build-deb.sh rebuilds it. There are no installation scripts that change the network. Automated tests exercise diagnosis, D-Bus message encoding, transactional behavior and history. The VM acceptance scenarios and package installation/upgrade/removal on an actual guest remain unverified. VERIFY.txt records checks run for this bundle.

## Alpha 7.4 verification

After one rollback request, NetBack checks activation and compares the applied settings and baseline observations up to 12 times. It stops retrying after 15 seconds, allowing any running probe to finish. Unconfirmed restoration reports the checkpoint and mismatch or observation error. The checkpoint lifetime is 90 seconds from creation.

Use `netback history --last 10 --json` to inspect scores. A committed success scores +1. A supported, same-profile failure with failed or unexpected DNS or a likely DHCP fault scores −1 only after confirmed rollback. Other recorded outcomes score 0. Preflight refusals, previews and suppression add no rows. The last two nonzero scores for the same context must both be −1 to block another repair. The context includes the policy, action, device, DHCP mode, ordered active DNS and address/route availability. Actual IP and gateway values are not part of the key. The per-user history retains up to 1,000 events for up to 30 days. Smart Scan provides explanations only.
