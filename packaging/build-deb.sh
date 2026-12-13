#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/DEBIAN" "$stage/usr/lib/python3/dist-packages/netback" "$stage/usr/bin" "$stage/usr/share/doc/netback"
chmod 755 "$stage"
mkdir -p "$stage/usr/share/man/man1"
mkdir -p "$stage/usr/share/applications"
cp packaging/netback.desktop "$stage/usr/share/applications/"
gzip -n -c packaging/netback.1 > "$stage/usr/share/man/man1/netback.1.gz"
cp NetBack-Project-Guide.md "$stage/usr/share/doc/netback/"
cp netback/*.py "$stage/usr/lib/python3/dist-packages/netback/"
cp README.md lab/policy.toml "$stage/usr/share/doc/netback/"
cat > "$stage/DEBIAN/control" <<'EOF'
Package: netback
Version: 0.1.0~alpha7.2.1
Architecture: all
Section: net
Priority: optional
Maintainer: NetBack Project <maintainer@example.invalid>
Depends: python3 (>= 3.11), python3-gi, python3-tk, bind9-dnsutils, gir1.2-glib-2.0, network-manager, iproute2, libc-bin
Description: Local diagnostics and checkpointed IPv4 recovery for a Debian lab
 Experimental command line utility for policy-approved lab profiles.
EOF
cat > "$stage/usr/bin/netback" <<'EOF'
#!/usr/bin/python3
from netback.__main__ import main
main()
EOF
chmod 755 "$stage/DEBIAN" "$stage/usr/bin/netback"
mkdir -p dist
dpkg-deb --root-owner-group --build "$stage" dist/netback_0.1.0~alpha7.2.1_all.deb
