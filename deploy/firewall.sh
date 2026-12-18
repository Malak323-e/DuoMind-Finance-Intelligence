#!/usr/bin/env bash
# OCI Ubuntu IPv4 only. Keep existing SSH, metadata, iSCSI and OUTPUT rules.
set -euo pipefail
if [[ ${1:-} != --apply ]]; then
  echo 'Preview only: INPUT 80,443 accepted. TCP 3000,8000,11434,7860 denied outside loopback.'
  echo 'Check the OCI security lists and restrict SSH to your own IPv4 /32 first.'
  exit 0
fi
[[ $EUID -eq 0 ]] || exit 1
if ip -6 addr show scope global | grep -q inet6; then
  echo 'Unexpected public IPv6 configuration. Stop for review.' >&2
  exit 1
fi
if ! iptables -w -C INPUT ! -i lo -p tcp -m multiport --dports 3000,8000,11434,7860 -j DROP 2>/dev/null; then
  iptables -w -I INPUT 1 ! -i lo -p tcp -m multiport --dports 3000,8000,11434,7860 -j DROP
fi
if ! iptables -w -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null; then
  iptables -w -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
fi
iptables -w -S INPUT
echo 'Check access from a second SSH session before saving rules.'
