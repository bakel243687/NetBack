# NetBack · Linux IPv4 recovery lab

## Desktop quick start

Install the downloaded package on an Ubuntu desktop with `sudo apt install ~/Downloads/netback-alpha6.deb`. Open **NetBack** from Applications or run `netback gui` as your usual user. The CLI works on a headless guest.

Choose **Scan network** immediately, even with multiple adapters. It lists the active configuration and tests the system-selected IPv4 path to 1.1.1.1:443 and system resolution of a.root-servers.net. An isolated lab can fail these public checks by design. Choose **Check trusted profile** for your configured lab endpoint. In a terminal use `netback scan`.

**Smart Scan (local AI)** starts off each time you open the app. Enabling it adds an explanation to the next scan. To use it, install and start Ollama in this Ubuntu guest, then download the model once with `ollama pull qwen2.5:0.5b`. Run the scan again with the checkbox selected, or use `netback scan --smart`. NetBack sends aggregate measurements and recent GUI event categories to 127.0.0.1:11434. The model provides text only. If it is unavailable, the measured results still appear. Download the model while Internet access works.

Open **Trust a connection** while the selected wired connection is healthy. Review the trusted DNS servers and connectivity check. Once saved, the GUI and CLI reuse these settings. With two active adapters, inspect their addresses and routes in the interface list. Use a single approved active wired connection for a repair test.

The activity panel records observed changes while the window is open. An adapter disappearing from the system, a present adapter losing carrier, and a connection profile deactivating are separate events. A change between polling intervals may be missed.

| Observed condition | What NetBack can do |
|---|---|
| Active DNS differs from trusted settings and lookups fail | Preview and temporarily restore active DNS after checking the approved resolver |
| DHCP profile has carrier but lacks an IPv4 address or default route | Preview and request one reactivation when DHCP recovery is enabled |
| Missing adapter or carrier | Explain the observed change so you can check the VM adapter or cable |
| DNS timeout or unconfirmed approved resolver | Report the evidence; change DNS only when the repair conditions hold |
| Configured TCP service unreachable, or NetworkManager reports a captive portal | Identify the observation and leave repair to the user |
| Competing connections or default routes | Show the interfaces and explain why a live repair is unavailable |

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
