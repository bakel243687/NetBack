#!/bin/sh
set -eu
exec dnsmasq \
  --keep-in-foreground \
  --conf-file=/dev/null \
  --bind-interfaces \
  --listen-address=192.168.77.1 \
  --except-interface=lo \
  --no-resolv \
  --no-hosts \
  --local=/lab.test/ \
  --address=/canary.lab.test/192.168.77.1 \
  --dhcp-range=192.168.77.50,192.168.77.80,1h \
  --dhcp-option=3,192.168.77.1 \
  --dhcp-option=6,192.168.77.1
