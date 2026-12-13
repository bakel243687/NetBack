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

## Milestone 2 · Debian acceptance run

Use the guest's /usr/bin/python3 and install python3-gi with the template dependencies before isolating the VM. Work from the client VM console as a locally authorized NetworkManager operator. The complete run still needs to be performed on a real guest. Keep each output as evidence. Continue only after the observed healthy and drift captures match the expected diagnoses. For the following examples the client NIC is enp0s3.

1. Return the client to the deliberately broken DNS profile from the first exercise. Keep it active. In lab/policy.toml set repair_device to the client NIC. Run the dry run below and confirm would_repair. Record active and saved DNS from the two nmcli commands.
2. Run the apply command. Expect repaired followed by a healthy independent diagnosis. The active DNS should be .1 while the saved profile still specifies .2. Reactivating the saved profile deliberately reintroduces the fault for the next case.

        nmcli -g IP4.DNS dev show enp0s3
        nmcli -g ipv4.ignore-auto-dns,ipv4.dns con show netback-client
        /usr/bin/python3 -m netback repair --device enp0s3 --policy lab/policy.toml --dry-run --json
        /usr/bin/python3 -m netback repair --device enp0s3 --policy lab/policy.toml --apply --json
        /usr/bin/python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json
        nmcli -g IP4.DNS dev show enp0s3
        nmcli -g ipv4.ignore-auto-dns,ipv4.dns con show netback-client
        nmcli con up netback-client

3. Force failed verification. Copy lab/policy.toml to lab/negative.toml. Change only hostname to absent.lab.test, which neither fixture resolver serves. Confirm the copied policy produces dns_drift before running repair. A successful rollback exits 1 because recovery failed. Check that active DNS and saved DNS both still show .2 and the TCP service still responds.

        /usr/bin/python3 -m netback diagnose --device enp0s3 --policy lab/negative.toml --json
        /usr/bin/python3 -m netback repair --device enp0s3 --policy lab/negative.toml --apply --json
        nmcli -g IP4.DNS dev show enp0s3
        nmcli -g ipv4.ignore-auto-dns,ipv4.dns con show netback-client

4. Verify daemon-owned timeout after abrupt process loss. On a second client console start the observation loop below first. With active DNS .2, start the crash harness from the first console using the original positive policy. It uses the CLI's transaction code and terminates itself immediately after Reapply returns. Keep the NetworkManager daemon and guest running. Record the transition .2 to .1 and back to .2, check the saved profile separately and repeat the normal diagnosis. Only count this case as passed if the observer sees both transitions and the before/after baseline matches.

        for i in $(seq 1 110); do date -Is; nmcli -g IP4.DNS dev show enp0s3; sleep 1; done | tee timeout-observer.txt

        /usr/bin/python3 -m lab.kill_after_apply --device enp0s3 --policy lab/policy.toml
        # After the observer finishes:
        nmcli -g ipv4.ignore-auto-dns,ipv4.dns con show netback-client
        /usr/bin/python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json

5. Restore the baseline using the cleanup commands in the client setup or revert both VM snapshots. Record unverified or unexpected outcomes verbatim. A rollback to deliberately broken DNS reproduces the prior outage.
