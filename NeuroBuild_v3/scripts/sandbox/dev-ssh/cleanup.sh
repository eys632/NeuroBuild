#!/usr/bin/env bash
# Restore only resources created by this development bootstrap.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C DEBIAN_FRONTEND=noninteractive
umask 077
lib=/usr/local/lib/neurobuild-devssh
state=/var/lib/neurobuild-devssh
unit=neurobuild-devssh.service
finish=neurobuild-devssh-finish.service
[[ $EUID == 0 && ( $# == 0 || ( $# == 1 && $1 == --from-finalizer ) ) ]] || exit 1
[[ -d $state && ! -L $state && $(stat -c '%u:%a' "$state") == 0:700 && ! -L $lib ]] || {
    echo 'Missing or unexpected development state. Inspect before removing anything.' >&2; exit 1;
}
# Revoke credentials and privileged entry points before uninstalling packages.
rm -f -- /etc/sudoers.d/neurobuild-devssh "$lib/authorized_keys"
if [[ -f /etc/systemd/system/$unit ]]; then systemctl disable --now "$unit"; fi
if [[ -f /etc/systemd/system/$finish ]]; then
    if [[ $# == 0 ]]; then systemctl disable --now "$finish"; else systemctl disable "$finish"; fi
fi
if [[ -f "$state/user-id" ]] && getent passwd nb-dev >/dev/null; then
    uid=$(cat "$state/user-id")
    [[ $uid =~ ^[1-9][0-9]*$ && $(id -u nb-dev) == "$uid" && $(getent passwd nb-dev | cut -d: -f6) == /home/nb-dev ]] ||
        { echo 'Development user no longer matches its recorded identity.' >&2; exit 1; }
    loginctl terminate-user nb-dev 2>/dev/null || true
    pkill -KILL -u "$uid" || true
    userdel -r nb-dev
fi
if [[ -f "$state/introduced-packages" ]]; then
    purge=()
    while read -r pkg; do
        case "$pkg" in openssh-server|openssh-sftp-server|libwrap0) ;; *) exit 1 ;; esac
        status=$(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null || true)
        if [[ -n $status && $status != not-installed ]]; then purge+=("$pkg"); fi
    done < "$state/introduced-packages"
    if (( ${#purge[@]} )); then dpkg --purge "${purge[@]}"; fi
fi
if [[ -d $state/previous-ssh ]]; then
    shopt -s nullglob
    for saved in "$state"/previous-ssh/*; do
        target=/etc/ssh/${saved##*/}
        if [[ -e $target || -L $target ]]; then
            [[ -f $target && ! -L $target ]] && cmp -s "$saved" "$target" || {
                echo "Existing SSH file changed; preserving backup for manual restore: $target" >&2; exit 1;
            }
        else
            install -d -m 0755 /etc/ssh
            cp -p -- "$saved" "$target"
        fi
    done
fi
if [[ -f "$state/created-masks" ]]; then
    while read -r service; do
        case "$service" in ssh.socket|ssh.service) ;; *) exit 1 ;; esac
        if [[ $(readlink "/etc/systemd/system/$service" || true) == /dev/null ]]; then
            systemctl unmask "$service"
        fi
    done < "$state/created-masks"
fi
rm -f -- "/etc/systemd/system/$unit" "/etc/systemd/system/$finish" /etc/systemd/network/01-neurobuild-devssh.network
systemctl daemon-reload
# If cancelled from the guest console before Hyper-V detaches the NIC, leave
# the link down. Do not alter addresses, links or rules belonging to others.
for address in /sys/class/net/*/address; do
    [[ $(cat "$address") == 00:15:5d:7a:47:02 ]] || continue
    nic=${address%/address}; nic=${nic##*/}
    ip link set dev "$nic" down
    if ip -4 -o address show dev "$nic" | grep -qF '192.168.247.2/30'; then ip address del 192.168.247.2/30 dev "$nic"; fi
done
if nft list table inet nb_devssh >/dev/null 2>&1; then nft delete table inet nb_devssh; fi
if systemctl is-active --quiet systemd-networkd.service; then networkctl reload; fi
[[ $lib == /usr/local/lib/neurobuild-devssh && $state == /var/lib/neurobuild-devssh ]] || exit 1
rm -rf --one-file-system -- "$lib" "$state"
echo 'Removed the development SSH identity, listener, authority and network configuration.'
