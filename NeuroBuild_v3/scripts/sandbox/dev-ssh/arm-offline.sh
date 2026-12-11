#!/usr/bin/env bash
# The sole narrowly scoped sudo action available to nb-dev.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
[[ $EUID == 0 && $# == 0 && -d /var/lib/neurobuild-devssh ]] || exit 1
touch /var/lib/neurobuild-devssh/armed
systemctl enable --now neurobuild-devssh-finish.service
echo 'Offline transition armed. Remove the development NIC from Hyper-V.'
