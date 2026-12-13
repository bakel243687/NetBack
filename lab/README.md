# Two-machine VirtualBox fixture

Use a powered-off Debian template with one wired adapter, NetworkManager, iproute2, dnsmasq-base, libc-bin and Python 3.11+ installed. Copy NetBack into the guest before cloning. Install dnsmasq-base without a system DNS service listening on port 53. From the host run:

    sh lab/create-vms.sh DebianTemplate

Both new guests have a single VirtualBox internal-network adapter on NetBackLab. Start them from VirtualBox's console. Take a clean snapshot of each. Replace enp0s3 throughout with the actual NIC from ip -br link. Run setup commands as an administrator in the disposable guests.

## Gateway guest

    nmcli con add type ethernet ifname enp0s3 con-name lab-gateway ipv4.method manual ipv4.addresses 192.168.77.1/24 ipv6.method disabled
    nmcli con up lab-gateway
    ip address add 192.168.77.2/24 dev enp0s3
    dnsmasq --keep-in-foreground --conf-file=/dev/null --bind-interfaces --listen-address=192.168.77.1 --except-interface=lo --no-resolv --no-hosts --local=/lab.test/ --address=/canary.lab.test/192.168.77.1 --dhcp-range=192.168.77.50,192.168.77.80,1h --dhcp-option=3,192.168.77.1 --dhcp-option=6,192.168.77.1

In another gateway console start the alternate resolver. Its empty local zone intentionally returns a negative answer quickly. Then use a third console for the fixture TCP service, serving only an empty directory.

    dnsmasq --keep-in-foreground --conf-file=/dev/null --bind-interfaces --listen-address=192.168.77.2 --except-interface=lo --pid-file=/tmp/netback-alt.pid --no-hosts --no-resolv --local=/lab.test/

    mkdir -p /tmp/netback-empty
    python3 -m http.server 8080 --bind 192.168.77.1 --directory /tmp/netback-empty

## Client guest

    nmcli con add type ethernet ifname enp0s3 con-name netback-client ipv4.method auto ipv6.method disabled
    nmcli con up netback-client
    nmcli -g connection.uuid con show netback-client

Set profile in lab/policy.toml to that UUID. Confirm the canary is absent from /etc/hosts and the guest uses NetworkManager-provided DNS. From the project directory collect a healthy capture, point only the disposable client profile at the alternate resolver, and collect again:

    python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json > healthy-live.json
    nmcli con mod netback-client ipv4.ignore-auto-dns yes ipv4.dns 192.168.77.2
    nmcli con up netback-client
    python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json > drift-live.json

Inspect both captures. Expect healthy, then dns_drift with tcp=true. If the OS caches the healthy record, wait for expiry or flush the lab resolver cache before collecting again. To restore the baseline:

    nmcli con mod netback-client ipv4.ignore-auto-dns no ipv4.dns ""
    nmcli con up netback-client
    python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json

Retain all three JSON captures. Restore the clean snapshots to remove the lab configuration. The scripts and instructions were prepared for VirtualBox; this build has not been exercised on these guests.
