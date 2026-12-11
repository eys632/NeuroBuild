#!/usr/bin/env bash
# Run only the reviewed package/rootfs diagnostic from the trusted guest stage.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
[[ $EUID == 0 && $# == 0 ]] || exit 1
media=/usr/local/lib/neurobuild-devssh/media
cd "$media"
sha256sum --quiet --check --strict SHA256SUMS
# The fixed unit name prevents concurrent runs. The private /opt and /tmp
# disappear when the unit exits, including after an OOM or a hard timeout.
exec /usr/bin/systemd-run --unit=neurobuild-devssh-rootfs-check --collect --quiet --wait --pipe \
    --property=PrivateNetwork=yes --property=PrivateTmp=yes --property=PrivateDevices=yes \
    --property=ProtectSystem=strict --property=ProtectHome=yes --property=NoNewPrivileges=yes \
    --property='TemporaryFileSystem=/opt:rw,nosuid,nodev,size=2G,mode=0755' \
    --property=MemoryMax=3G --property=MemorySwapMax=0 --property=TasksMax=128 \
    --property=RuntimeMaxSec=300 --property=TimeoutStopSec=5 \
    /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/nonexistent LC_ALL=C \
    /usr/bin/bash "$media/guest/install.sh" --check-rootfs "$media/wheelhouse" </dev/null
