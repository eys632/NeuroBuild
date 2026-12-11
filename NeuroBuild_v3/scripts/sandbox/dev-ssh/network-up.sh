#!/usr/bin/env bash
# Configure only the fixed development NIC. No gateway or DNS is installed.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
[[ $EUID == 0 && $# == 0 ]] || exit 1
mapfile -t interfaces < <(find /sys/class/net -mindepth 1 -maxdepth 1 ! -name lo -printf '%f\n')
[[ ${#interfaces[@]} == 1 ]] || { echo 'Expected precisely one development NIC' >&2; exit 1; }
nic=${interfaces[0]}
[[ $nic =~ ^[A-Za-z0-9_.-]+$ && $(cat "/sys/class/net/$nic/address") == 00:15:5d:7a:47:02 ]] ||
    { echo 'Development NIC MAC does not match' >&2; exit 1; }
[[ $(cat /proc/sys/net/ipv4/ip_forward) == 0 && $(cat /proc/sys/net/ipv6/conf/all/forwarding) == 0 ]] ||
    { echo 'Guest forwarding must already be disabled' >&2; exit 1; }
[[ -z $(ip -4 route show table all default) && -z $(ip -6 route show table all default) ]] ||
    { echo 'Unexpected guest default route' >&2; exit 1; }
# Replace our rules atomically. Keep every pre-existing table/policy intact.
{
    if nft list table inet nb_devssh >/dev/null 2>&1; then echo 'delete table inet nb_devssh'; fi
    cat <<EOF
table inet nb_devssh {
 chain incoming {
  type filter hook input priority -10; policy accept;
  iifname "$nic" ip saddr 192.168.247.1 ip daddr 192.168.247.2 tcp dport 22 ct state { new, established } counter accept
  iifname "$nic" counter drop
 }
 chain outgoing {
  type filter hook output priority -10; policy accept;
  oifname "$nic" ip saddr 192.168.247.2 ip daddr 192.168.247.1 tcp sport 22 ct state established counter accept
  oifname "$nic" counter drop
 }
 chain transit {
  type filter hook forward priority -10; policy accept;
  iifname "$nic" counter drop
  oifname "$nic" counter drop
 }
}
EOF
} | nft -f -
printf '1\n' > "/proc/sys/net/ipv6/conf/$nic/disable_ipv6"
if ip -4 -o address show dev "$nic" | awk '{print $4}' | grep -vxF '192.168.247.2/30' | grep -q .; then
    echo 'Unexpected IPv4 address on the development NIC' >&2; exit 1
fi
ip link set dev "$nic" up
ip address replace 192.168.247.2/30 dev "$nic"
