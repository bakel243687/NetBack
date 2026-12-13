# NetBack · Linux IPv4 recovery lab

NetBack gathers link, IPv4 address, route, TCP and OS resolver evidence on one approved NetworkManager Ethernet profile. It offers active DNS restoration and one DHCP profile reactivation per invocation. DNS trials require a healthy baseline. A timed checkpoint protects live changes. SQLite remembers verified outcomes by policy and connection context.

## Start here

Read **NetBack-Project-Guide.pdf** or its editable Markdown counterpart. The full guide covers setup, the isolated two-VM lab, repair, rollback, history, the hackathon demonstration and remaining validation. The historical DNS-specific acceptance instructions are also in lab/README.md.

    /usr/bin/python3 -m netback diagnose --fixture fixtures/dns-drift.json
    /usr/bin/python3 -m unittest discover -s tests -v

Python 3.11+ suffices for fixtures. Live mode additionally requires Debian NetworkManager, iproute2 and getent; live changes use PyGObject on the system bus. Use the guest console and an account with NetworkManager authorization. Use a local policy copy with the guest's profile UUID. All repair commands default to preview. DNS repair is temporary. The project targets a standalone IPv4 wired lab; Wi-Fi, enterprise/domain profiles, VPNs and Windows are outside this release.

## Distribution and verification

dist/ contains an experimental Debian package and its checksum. packaging/build-deb.sh rebuilds it. There are no installation scripts that change the network. Automated tests exercise diagnosis, D-Bus message encoding, transactional behavior and history. The VM acceptance scenarios and package installation/upgrade/removal on an actual guest remain unverified. VERIFY.txt records checks run for this bundle.
