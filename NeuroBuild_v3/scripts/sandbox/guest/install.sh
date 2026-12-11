#!/usr/bin/env bash
# Install the guest service from a reviewed, read-only offline provisioning DVD.
set -euo pipefail
umask 022

die() { printf '%s\n' "$*" >&2; exit 1; }
[[ ${EUID} -eq 0 && $(uname -m) == x86_64 ]] || die "Run as root on the x86-64 Ubuntu guest."
check_only=0
if [[ ${1:-} == --check-rootfs ]]; then check_only=1; shift; fi
[[ $# -eq 1 ]] || die "Usage: sudo bash guest/install.sh [--check-rootfs] /path/to/wheelhouse"
. /etc/os-release
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 24.04 ]] || die "Ubuntu Server 24.04 is required."
if (( check_only )); then
    # Observe the probe's real kernel network namespace rather than a sysfs
    # mount that might have been inherited from outside that namespace.
    [[ $(readlink /proc/self/ns/net) != "$(readlink /proc/1/ns/net)" &&
       $(ip -o link show | awk -F': ' '{print $2}') == lo &&
       $(findmnt -n --mountpoint /opt -o FSTYPE) == tmpfs ]] ||
        die "Run the rootfs diagnostic in its private network namespace and temporary /opt mount."
else
    [[ $(find /sys/class/net -mindepth 1 -maxdepth 1 -printf '%f\n') == lo ]] ||
        die "The guest must have no network adapters."
fi
[[ -f /sys/fs/cgroup/cgroup.controllers && -x /usr/bin/python3.12 ]] ||
    die "Ubuntu Python 3.12 and cgroup v2 are required."

sources=$(realpath -e "$(dirname -- "$0")")
wheelhouse=$(realpath -e "$1")
destination=/opt/neurobuild-sandbox
canary_dir=/var/lib/neurobuild-sandbox
service=neurobuild-sandbox.service
service_path=/etc/systemd/system/$service

for item in broker.py verify_ifc.py "$service"; do
    [[ -f "$sources/$item" && ! -L "$sources/$item" ]] || die "Missing guest installer file: $item"
done
if (( ! check_only )); then
    [[ ! -e "$destination" && ! -L "$destination" && ! -e "$service_path" && ! -L "$service_path" ]] ||
        die "The sandbox is already staged or installed. Inspect $destination and $service_path before reinstalling."
    [[ ! -e "$canary_dir" && ! -L "$canary_dir" ]] ||
        die "Unexpected prior sandbox state: $canary_dir"
fi
[[ -f "$wheelhouse/SHA256SUMS" && ! -L "$wheelhouse/SHA256SUMS" ]] || die "The pinned wheel manifest is missing."

declare -A checked=()
while read -r digest filename; do
    filename=${filename#\*}
    [[ $digest =~ ^[a-fA-F0-9]{64}$ && $filename =~ ^([a-zA-Z0-9._+-]+\.whl|requirements\.txt)$ ]] ||
        die "Invalid wheel manifest entry."
    [[ -z ${checked[$filename]+entry} && -f "$wheelhouse/$filename" && ! -L "$wheelhouse/$filename" ]] ||
        die "Duplicate, missing or linked wheelhouse entry: $filename"
    printf '%s  %s\n' "$digest" "$wheelhouse/$filename" | sha256sum --status --check --strict ||
        die "Wheelhouse checksum failed for $filename"
    checked[$filename]=1
done < "$wheelhouse/SHA256SUMS"
[[ -n ${checked[requirements.txt]+entry} ]] || die "Locked requirements.txt is missing."
shopt -s nullglob
wheels=("$wheelhouse"/*.whl)
pip=("$wheelhouse"/pip-*.whl)
[[ ${#pip[@]} -eq 1 && ${#wheels[@]} -gt 1 ]] || die "Provide one pinned pip wheel and the IFC dependency wheels."
for path in "${wheels[@]}"; do
    name=${path##*/}
    [[ -n ${checked[$name]+entry} ]] || die "Wheel is missing from the manifest: $name"
done

stage=$(mktemp -d /opt/.neurobuild-sandbox-stage.XXXXXXXX)
published=0
unit_written=0
canary_created=0
start_requested=0
cleanup() {
    local status=$?
    if (( status != 0 && published )); then
        # An initial install owns these paths. Move the runtime back to staging
        # only after a started broker and its transient units have been stopped.
        if (( unit_written )); then
            if (( start_requested )) && ! systemctl disable --now "$service"; then
                printf 'Could not stop %s during rollback. Left the guest installation for inspection.\n' "$service" >&2
                return
            fi
            rm -f -- "$service_path"
            systemctl daemon-reload
        fi
        if (( canary_created )); then
            rm -f -- "$canary_dir/isolation.canary"
            rmdir -- "$canary_dir"
        fi
        mv -T -- "$destination" "$stage"
    fi
    if [[ $stage == /opt/.neurobuild-sandbox-stage.* && -d "$stage" && ! -L "$stage" ]]; then
        rm -rf -- "$stage"
    fi
}
trap cleanup EXIT
root=$stage/rootfs
install -d -m 0755 "$root"/{dev,etc,job,proc,sys,tmp,usr/bin,usr/lib,opt/packages,work}
install -m 0755 /usr/bin/python3.12 "$root/usr/bin/python3.12"
cp -a /usr/lib/python3.12 "$root/usr/lib/"
install -m 0644 "$sources/verify_ifc.py" "$root/opt/verify_ifc.py"
install -m 0644 "$sources/broker.py" "$stage/broker.py"
install -m 0644 "$sources/$service" "$stage/$service"

PIP_CONFIG_FILE=/dev/null PYTHONNOUSERSITE=1 PYTHONPATH="${pip[0]}" \
    /usr/bin/python3.12 -B -P -S -m pip --disable-pip-version-check --no-cache-dir install \
    --no-index --only-binary=:all: --find-links "$wheelhouse" --require-hashes \
    --target "$root/opt/packages" -r "$wheelhouse/requirements.txt"

# Preserve the dynamic linker paths and the system libraries used by Python and
# its pinned wheels. Do not bind the guest's full /usr or /etc into job units.
copy_dependencies() {
    local binary=$1 listing dependency lookup_dir=
    case "$binary" in
        # auditwheel extensions locate their private libraries via DT_RPATH.
        # Inspecting libgeos_c on its own loses the importing extension's RPATH.
        "$root/opt/packages/"*.libs/*) lookup_dir=${binary%/*} ;;
    esac
    listing=$(LD_LIBRARY_PATH="$lookup_dir" ldd "$binary") || die "Could not resolve library requirements: $binary"
    if [[ $listing == *"not found"* ]]; then
        printf '%s\n' "$listing" >&2
        die "A runtime library is missing: $binary"
    fi
    while read -r dependency; do
        case "$dependency" in
            "$root/"*) ;;
            /lib/*|/lib64/*|/usr/lib/*) install -D -m 0755 "$dependency" "$root$dependency" ;;
            *) die "Unexpected dynamic dependency: $dependency" ;;
        esac
    done < <(awk '$2 == "=>" && $3 ~ /^\// {print $3} $1 ~ /^\// {print $1}' <<< "$listing")
}
copy_dependencies /usr/bin/python3.12
while IFS= read -r -d '' binary; do
    copy_dependencies "$binary"
done < <(find "$root/usr/lib/python3.12" "$root/opt/packages" -type f \
    \( -name '*.so' -o -name '*.so.*' \) -print0)

printf 'root:x:0:0:root:/root:/usr/sbin/nologin\n' > "$root/etc/passwd"
printf 'root:x:0:\n' > "$root/etc/group"
printf 'passwd: files\ngroup: files\nhosts: files\n' > "$root/etc/nsswitch.conf"
install_sandbox_accounts() {
  local account record name password_field uid gid description account_home shell
  for account in nb-sandbox-job nb-sandbox-check; do
    if ! getent passwd "$account" >/dev/null; then
        useradd --system --user-group --no-create-home --home-dir /nonexistent \
            --shell /usr/sbin/nologin "$account"
    fi
    record=$(getent passwd "$account")
    IFS=: read -r name password_field uid gid description account_home shell <<< "$record"
    [[ $uid -gt 0 && $uid -lt 1000 && $gid -gt 0 && $shell == /usr/sbin/nologin && $name == "$account" ]] ||
        die "An existing account conflicts with the sandbox: $account"
    [[ $(id -nG "$account") == "$account" ]] || die "Sandbox account has extra groups: $account"
    printf '%s:x:%s:%s::/nonexistent:/usr/sbin/nologin\n' "$name" "$uid" "$gid" >> "$root/etc/passwd"
    printf '%s:x:%s:\n' "$name" "$gid" >> "$root/etc/group"
  done
}
if (( check_only )); then
    # Numeric nobody; do not create or reuse a guest login for this check.
    probe_identity='+65534:+65534'
else
    install_sandbox_accounts
    probe_identity='nb-sandbox-check:nb-sandbox-check'
fi

# Only root can change the prepared root tree. Permit directory traversal after
# chroot so the two unprivileged service accounts can import the runtime.
chown -R root:root "$stage"
find "$stage" -type d -exec chmod 0755 '{}' +
find "$stage" -type f -exec chmod go-w,a-s '{}' +
# Exercise the installed Python and the pinned wheels without the guest's /usr,
# wheel-staging paths or external input. This uses the same import path as jobs.
env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/nonexistent LANG=C PYTHONUTF8=1 \
    PYTHONPATH=/opt/packages OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    chroot --userspec="$probe_identity" --groups='' "$root" \
    /usr/bin/python3.12 -B -P -s - <<'PY'
import os

import numpy as np
from shapely.geometry import Point
import ifcopenshell
import ifcopenshell.api.geometry
import ifcopenshell.geom
import ifcopenshell.validate

assert os.geteuid() != 0
assert Point(0, 0).buffer(1).area > 3
assert np.linalg.norm([3, 4]) == 5
model = ifcopenshell.file(schema="IFC4")
assert model.create_entity("IfcCartesianPoint", (1.0, 2.0)).Coordinates == (1.0, 2.0)
import shapely
print("Isolated Python, Shapely/GEOS, NumPy and IfcOpenShell runtime check passed.")
print(f"uid={os.geteuid()} shapely={shapely.__version__} GEOS={shapely.geos_version_string} "
      f"numpy={np.__version__} ifcopenshell={ifcopenshell.version}")
PY
if (( check_only )); then exit 0; fi
mv -T -- "$stage" "$destination"
published=1
unit_written=1
install -m 0644 "$destination/$service" "$service_path"
install -d -m 0700 "$canary_dir"
canary_created=1
(umask 077; printf 'NeuroBuild synthetic guest data outside the worker namespace.\n' > "$canary_dir/isolation.canary")
systemctl daemon-reload
start_requested=1
systemctl enable --now "$service"
printf 'Guest broker service installed. Check it from the host before submitting jobs.\n'
