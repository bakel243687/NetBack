#!/bin/sh
# Clone a prepared, powered-off Debian template. Never modify the template.
set -eu
base=${1:?Usage: create-vms.sh DebianTemplate}
for guest in NetBack-Gateway NetBack-Client; do
    if VBoxManage showvminfo "$guest" >/dev/null 2>&1; then
        echo "$guest already exists. Choose a clean lab before cloning." >&2
        exit 1
    fi
done
for guest in NetBack-Gateway NetBack-Client; do
    VBoxManage clonevm "$base" --name "$guest" --register
    VBoxManage modifyvm "$guest" --nic1 intnet --intnet1 NetBackLab --cableconnected1 on
    for n in 2 3 4 5 6 7 8; do
        VBoxManage modifyvm "$guest" "--nic$n" none
    done
done
