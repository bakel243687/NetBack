# NetBack · Linux connectivity diagnostics

This first milestone answers a practical question. When the OS lookup fails, does the client still reach a known IPv4 service, and did the selected profile's DNS change? NetBack reports the evidence and a diagnosis. Status, diagnosis and repair dry runs only observe the client. Requires Python 3.11+. Live mode additionally requires Linux, NetworkManager, nmcli, iproute2 and getent.

## Try it from the extracted NetBack directory

    python3 -m netback diagnose --fixture fixtures/dns-drift.json
    python3 -m netback diagnose --fixture fixtures/healthy.json --json
    /usr/bin/python3 -m unittest discover -s tests -v

Fixtures contain synthetic observations. Use status in place of diagnose to inspect individual fields. The JSON source field distinguishes fixture runs from live collection. A completed diagnosis exits zero even for an outage. Argument errors exit two. If installed locally in a virtual environment with pip install ., the equivalent command is netback.

## Collect live evidence

Use the VM console and the isolated setup in lab/README.md. Copy lab/policy.toml and replace its UUID and targets with your approved lab values. Use the actual interface name.

    python3 -m netback status --device enp0s3 --policy lab/policy.toml
    python3 -m netback diagnose --device enp0s3 --policy lab/policy.toml --json

The collector checks active profile identity, Ethernet type, carrier, other active connections, default route, usable IPv4 address and the route to the endpoint. It binds the TCP probe to the selected source address. It compares NetworkManager's active IPv4 DNS list with the approved list and uses the OS name service for the canary. Two completed lookup failures plus drift and successful TCP are needed for a DNS drift diagnosis. Timeout, wrong canary answer and failed TCP remain inconclusive. Healthy means the configured checks pass. Missing carrier or lease can also cause NetworkManager to deactivate the profile entirely, in which case NetBack reports unsupported because it cannot establish identity. This milestone does not detect every VPN, unmanaged route, managed device or cached answer. Run live diagnosis on the isolated lab profile.

## Milestone 2 · Active DNS repair

After capturing healthy and failing states on the isolated Debian lab, opt in for that specific NIC by setting repair_device under [lab]. Use the distribution Python with python3-gi installed. Use a local console account authorized by NetworkManager.

    /usr/bin/python3 -m netback repair --device enp0s3 --policy lab/policy.toml --dry-run
    /usr/bin/python3 -m netback repair --device enp0s3 --policy lab/policy.toml --apply --json

The repair command defaults to a dry run. Explicit apply creates a 90-second checkpoint on the selected device, checks drift again and sends a version-guarded active IPv4 DNS update. NetBack asks NetworkManager to commit only after two rounds confirm the approved resolvers, active profile, TCP endpoint and OS lookup. Failed verification triggers rollback and comparison of applied settings, active resolver list and baseline observations. An apply invocation exits 1 unless NetBack reports repaired. Authorization errors appear in the outcome.

This is a temporary repair. Reactivating the saved profile can reintroduce its previous DNS. See lab/README.md for the positive run, forced-failure run and kill-after-apply test. Run these before relying on the adapter or making recovery claims. DHCP reactivation, history and packaging remain future milestones.
