#!/bin/sh
set -eu
exec dnsmasq \
  --keep-in-foreground \
  --conf-file=/dev/null \
  --bind-interfaces \
  --listen-address=192.168.77.2 \
  --except-interface=lo \
  --pid-file=/tmp/netback-alt.pid \
  --no-hosts \
  --no-resolv \
  --local=/lab.test/
