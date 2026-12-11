#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
[[ $EUID == 0 && $# == 0 && -f /var/lib/neurobuild-devssh/armed ]] || exit 1
lib=/usr/local/lib/neurobuild-devssh
while [[ $(find /sys/class/net -mindepth 1 -maxdepth 1 -printf '%f\n') != lo ]]; do sleep 2; done
systemctl stop neurobuild-devssh.service
# The staged media is copied from the approved DVD and controlled by root.
cd "$lib/media"
sha256sum --quiet --check --strict SHA256SUMS
recovery=$(mktemp -d /var/lib/neurobuild-offline.XXXXXXXX)
cp -a -- guest wheelhouse "$recovery/"
awk '$2 ~ /^(guest|wheelhouse)\// {print}' SHA256SUMS > "$recovery/SHA256SUMS"
cd "$recovery"
sha256sum --quiet --strict --check SHA256SUMS
exec >> /var/log/neurobuild-offline-install.log 2>&1
echo "Approved offline inputs retained for console recovery at $recovery"
"$lib/cleanup.sh" --from-finalizer
[[ $(find /sys/class/net -mindepth 1 -maxdepth 1 -printf '%f\n') == lo ]]
! getent passwd nb-dev >/dev/null || exit 1
[[ ! -e /etc/sudoers.d/neurobuild-devssh && ! -e /etc/systemd/system/neurobuild-devssh.service && ! -e $lib ]]
for service in ssh.socket ssh.service neurobuild-devssh.service; do
    if systemctl is-active --quiet "$service"; then echo "Unexpected active $service" >&2; exit 1; fi
done
if [[ ! -e /etc/systemd/system/neurobuild-sandbox.service ]]; then
    bash guest/install.sh "$recovery/wheelhouse"
else
    cmp --silent guest/neurobuild-sandbox.service /etc/systemd/system/neurobuild-sandbox.service
    cmp --silent guest/broker.py /opt/neurobuild-sandbox/broker.py
    cmp --silent guest/verify_ifc.py /opt/neurobuild-sandbox/rootfs/opt/verify_ifc.py
    systemctl start neurobuild-sandbox.service
fi
systemctl is-active --quiet neurobuild-sandbox.service
echo 'Offline BIM service active; verify Hyper-V transport and confinement from Windows.'
cd /
[[ $recovery == /var/lib/neurobuild-offline.* && ! -L $recovery ]] || exit 1
rm -rf --one-file-system -- "$recovery"
