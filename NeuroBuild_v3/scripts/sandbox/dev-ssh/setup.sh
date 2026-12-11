#!/usr/bin/env bash
# Console bootstrap from the local read-only development DVD.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C DEBIAN_FRONTEND=noninteractive
umask 077
die() { echo "$*" >&2; exit 1; }
[[ $EUID == 0 && ( $# == 0 || ( $# == 1 && $1 == --resume-apt ) ) ]] ||
    die 'Usage inside the Ubuntu VM: sudo bash dev/setup.sh [--resume-apt]'
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(uname -m) == x86_64 ]] || die 'Expected Ubuntu 24.04 amd64.'
media=$(realpath -e "$(dirname -- "$0")/..")
source_dev=$(findmnt -nro SOURCE --target "$media")
[[ $source_dev =~ ^/dev/sr[0-9]+$ && $(findmnt -nro FSTYPE --target "$media") == udf &&
   ,$(findmnt -nro OPTIONS --target "$media"), == *,ro,* && $(blkid -s LABEL -o value "$source_dev") == NB_DEVSSH ]] ||
    die 'Mount the read-only NB_DEVSSH UDF DVD and run its dev/setup.sh.'
(cd "$media" && sha256sum --quiet --check --strict SHA256SUMS)
lib=/usr/local/lib/neurobuild-devssh
state=/var/lib/neurobuild-devssh
unit=neurobuild-devssh.service
finish=neurobuild-devssh-finish.service
sudo_rule=/etc/sudoers.d/neurobuild-devssh
netconfig=/etc/systemd/network/01-neurobuild-devssh.network
if [[ -f "$state/complete" && -f "$lib/media/SHA256SUMS" ]]; then
    cmp --silent "$media/SHA256SUMS" "$lib/media/SHA256SUMS" || die 'Existing installation uses different media.'
    [[ ! -e "$state/armed" ]] || die 'Offline transition is already armed.'
    systemctl start "$unit"
    ssh-keygen -E sha256 -lf "$state/host_ed25519.pub"
    exit 0
fi
if [[ ${1:-} == --resume-apt ]]; then
    # Only the first DVD's known interruption, before dpkg touched any archive.
    # The two repaired scripts have known originals. Match the rest of the
    # manifest, including the client key, before clearing the interrupted stage.
    [[ $(realpath -e "$state") == "$state" && $(stat -c '%u:%a' "$state") == 0:700 &&
       $(realpath -e "$lib") == "$lib" && $(stat -c '%u:%a' "$lib") == 0:755 ]] ||
        die 'Expected the protected installation stage from the first development DVD.'
    unexpected=$(find "$lib" \( -type l -o ! -user root -o -perm /022 \) -print -quit)
    [[ -z $unexpected ]] || die "Unexpected entry in the protected stage: $unexpected"
    (cd "$lib/media" && sha256sum --quiet --check --strict SHA256SUMS)
    old_setup=120a789f24696194347a1545b1f613c8a7d7e69a559aa42a6dd28b0274aab824
    old_check=2192877e063bea44dd4038ab3f3bc307ea5da29054a3cec6248c6c869414529b
    [[ $(sha256sum "$lib/media/dev/setup.sh" | cut -d' ' -f1) == "$old_setup" &&
       $(sha256sum "$lib/media/dev/check-rootfs.sh" | cut -d' ' -f1) == "$old_check" ]] ||
        die 'The interrupted installer is not the identified first DVD.'
    repairs='  dev/(setup|check-rootfs)\.sh$'
    cmp <(grep -Ev "$repairs" "$lib/media/SHA256SUMS") <(grep -Ev "$repairs" "$media/SHA256SUMS") ||
        die 'Recovery media does not match the interrupted installation.'
    expected_state=$'apt-lists\napt-plan\ncreated-masks\nintroduced-packages\nprevious-ssh'
    [[ $(find "$state" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort) == "$expected_state" ]] ||
        die 'The guest has progressed beyond the identified APT failure.'
    for path in "$sudo_rule" "$lib/authorized_keys" "/etc/systemd/system/$unit" "/etc/systemd/system/$finish" /home/nb-dev; do
        [[ ! -e $path && ! -L $path ]] || die "Unexpected development SSH material: $path"
    done
    for account in nb-dev sshd; do
        ! getent passwd "$account" >/dev/null || die "Unexpected existing account: $account"
    done
    ! getent group nb-dev >/dev/null || die 'Unexpected existing nb-dev group.'
    [[ $(sort "$state/introduced-packages") == $'libwrap0\nopenssh-server\nopenssh-sftp-server' &&
       $(sort "$state/created-masks") == $'ssh.service\nssh.socket' ]] || die 'The recorded preparation differs.'
    while read -r pkg; do
        status=$(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null) || [[ $? == 1 ]]
        [[ -z $status || $status == not-installed ]] || die "Package $pkg has already changed ($status)."
    done < "$state/introduced-packages"
    for service in ssh.service ssh.socket; do
        [[ $(readlink "/etc/systemd/system/$service") == /dev/null ]] || die "Expected masked $service"
        ! systemctl is-active --quiet "$service" || die "Unexpected active $service"
    done
    audit=$(dpkg --audit)
    [[ -z $audit ]] || die 'dpkg reports another incomplete package transaction.'
    bash "$media/dev/cleanup.sh"
fi
for path in "$state" "$lib" "$sudo_rule" "$netconfig" "/etc/systemd/system/$unit" "/etc/systemd/system/$finish" /home/nb-dev; do
    [[ ! -e $path && ! -L $path ]] || die "Existing file or incomplete installation; inspect $path before setup."
done
! getent passwd nb-dev >/dev/null && ! getent group nb-dev >/dev/null || die 'nb-dev account/group already exists.'
for cmd in nft ip ssh-keygen visudo systemctl apt-get dpkg dpkg-deb dpkg-query; do command -v "$cmd" >/dev/null || die "Missing required tool $cmd"; done
! nft list table inet nb_devssh >/dev/null 2>&1 || die 'An existing nftables table is using the development name.'
for service in ssh.service ssh.socket; do
    if systemctl is-active --quiet "$service"; then die "Existing active $service requires review."; fi
done
shopt -s nullglob
debfiles=("$media"/debs/*.deb)
[[ ${#debfiles[@]} == 3 ]] || die 'Expected the three pinned OpenSSH/dependency packages.'
(cd "$media/debs" && sha256sum --quiet --strict --check SHA256SUMS)
declare -A wanted=([openssh-server]='1:9.6p1-3ubuntu13.19' [openssh-sftp-server]='1:9.6p1-3ubuntu13.19' [libwrap0]='7.6.q-33')
declare -A seen=()
declare -A missing_debs=()
added=()
for deb in "${debfiles[@]}"; do
    pkg=$(dpkg-deb -f "$deb" Package)
    [[ -n ${wanted[$pkg]+yes} && -z ${seen[$pkg]+yes} ]] || die 'Unexpected or duplicate package.'
    [[ $(dpkg-deb -f "$deb" Version) == "${wanted[$pkg]}" && $(dpkg-deb -f "$deb" Architecture) == amd64 ]] ||
        die "Unexpected version/architecture for $pkg"
    seen[$pkg]=1
    existing=$(dpkg-query -W -f='${db:Status-Status} ${Version}' "$pkg" 2>/dev/null || true)
    case "$existing" in
        ''|'not-installed '*) added+=("$pkg"); missing_debs[$pkg]=$deb ;;
        "installed ${wanted[$pkg]}")
            [[ $pkg != openssh-server ]] || die 'Existing OpenSSH server requires review.'
            ;;
        *) die "Refusing to replace existing $pkg ($existing)" ;;
    esac
done
[[ $(dpkg-query -W -f='${db:Status-Status} ${Version}' openssh-client) == 'installed 1:9.6p1-3ubuntu13.19' ]] ||
    die 'openssh-client version differs from the approved offline server.'
if getent passwd sshd >/dev/null; then die 'Existing sshd system account requires review before package removal.'; fi
# cloud-init may have generated host keys even on a server with no sshd.
# The Ubuntu openssh-server purge script explicitly deletes them.
preserve=()
for key in /etc/ssh/ssh_host_* /etc/ssh/sshd_config* /etc/ssh/sshd_not_to_be_run; do
    [[ -e $key || -L $key ]] || continue
    [[ $key != /etc/ssh/sshd_config.d ]] || continue
    [[ -f $key && ! -L $key && $(stat -c %u "$key") == 0 ]] || die "Unexpected server material: $key"
    preserve+=("$key")
done
[[ $(wc -l < "$media/dev/authorized_key.pub") -le 1 ]] || die 'Expected one SSH key.'
read -r keytype keydata _ < "$media/dev/authorized_key.pub"
[[ $keytype == ssh-ed25519 && $keydata =~ ^[A-Za-z0-9+/]+={0,2}$ ]] || die 'Expected an Ed25519 public key.'
ssh-keygen -lf "$media/dev/authorized_key.pub" -E sha256 > /dev/null

install -d -m 0700 "$state"
install -d -m 0700 "$state/previous-ssh"
if (( ${#preserve[@]} )); then cp -p -- "${preserve[@]}" "$state/previous-ssh/"; fi
install -d -m 0755 "$lib" "$lib/media"
# Root controls all staged trusted code, including future offline BIM inputs.
cp -R --no-preserve=mode,ownership -- "$media"/{dev,debs,guest,wheelhouse,SHA256SUMS} "$lib/media/"
find "$lib/media" -type d -exec chmod 0755 '{}' +
find "$lib/media" -type f -exec chmod 0644 '{}' +
(cd "$lib/media" && sha256sum --quiet --strict --check SHA256SUMS)
for sh in cleanup.sh finish-offline.sh arm-offline.sh network-up.sh check-rootfs.sh; do install -m 0755 "$media/dev/$sh" "$lib/$sh"; done
printf '%s\n' "${added[@]}" > "$state/introduced-packages"
trap 'echo "Setup interrupted. Check the first error; console rollback: sudo /usr/local/lib/neurobuild-devssh/cleanup.sh" >&2' ERR
if systemctl is-active --quiet neurobuild-sandbox.service; then systemctl stop neurobuild-sandbox.service; fi
# Prevent the stock Noble socket activation generator from exposing a wildcard
# listener, including during package maintainer scripts.
for service in ssh.socket ssh.service; do
    previous=$(systemctl is-enabled "$service" 2>/dev/null || true)
    if [[ $previous != masked ]]; then
        [[ ! -e /etc/systemd/system/$service && ! -L /etc/systemd/system/$service ]] || die "Unexpected override for $service"
        systemctl mask "$service"
        printf '%s\n' "$service" >> "$state/created-masks"
    fi
done
install -d -m 0755 /etc/systemd/network
cat > "$netconfig" <<'NETWORK'
[Match]
MACAddress=00:15:5d:7a:47:02
[Network]
DHCP=no
LinkLocalAddressing=no
IPv6AcceptRA=no
Address=192.168.247.2/30
NETWORK
chmod 0644 "$netconfig"
"$lib/network-up.sh"
if systemctl is-active --quiet systemd-networkd.service; then networkctl reload; fi
install -d "$state/apt-lists/partial" "$state/apt-sources.d"
: > "$state/empty.list"
# Simulate against the guest package database and these three verified local
# archives. Real, empty source paths keep APT from consulting configured mirrors.
apt-get -s --no-download --no-install-recommends --no-remove \
    -o "Dir::Etc::sourcelist=$state/empty.list" -o "Dir::Etc::sourceparts=$state/apt-sources.d" \
    -o "Dir::State::lists=$state/apt-lists" -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache= \
    install "${missing_debs[@]}" > "$state/apt-plan"
declare -A planned=()
while read -r action name version _; do
    case "$action" in
        Remv|Purg) die "Offline install would remove $name" ;;
        Inst|Conf)
            pkg=${name%:amd64}
            [[ -n ${missing_debs[$pkg]+yes} &&
               ( $version == "(${wanted[$pkg]}" || $version == "(${wanted[$pkg]})" ) ]] ||
                die "Unexpected APT action: $action $name $version"
            if [[ $action == Inst ]]; then planned[$pkg]=1; fi
            ;;
    esac
done < "$state/apt-plan"
# Noble's APT can pass a relative, epoch-escaped spool filename to dpkg
# when executing --no-download with standalone debs. Install the original
# absolute DVD paths directly, supplying both dependencies before sshd.
archives=()
for pkg in libwrap0 openssh-sftp-server openssh-server; do
    if [[ -n ${missing_debs[$pkg]+yes} ]]; then
        [[ -n ${planned[$pkg]+yes} ]] || die "APT did not plan to install $pkg"
        archives+=("${missing_debs[$pkg]}")
    fi
done
UCF_FORCE_CONFFOLD=1 dpkg --install "${archives[@]}"
for pkg in "${!wanted[@]}"; do
    [[ $(dpkg-query -W -f='${db:Status-Status} ${Version}' "$pkg") == "installed ${wanted[$pkg]}" ]] ||
        die "Package not fully configured at the approved version: $pkg"
done
for service in ssh.socket ssh.service; do
    [[ $(systemctl is-enabled "$service" 2>/dev/null || true) == masked* ]] || die "Stock $service must remain masked"
    ! systemctl is-active --quiet "$service" || die "Unexpected active $service"
done
useradd -m -U -s /bin/bash -c 'NeuroBuild temporary development SSH' nb-dev
id -u nb-dev > "$state/user-id"
[[ $(id -nG nb-dev) == nb-dev ]] || die 'Unexpected supplementary groups for nb-dev.'
ssh-keygen -q -t ed25519 -N '' -f "$state/host_ed25519"
printf 'from="192.168.247.1",restrict %s %s\n' "$keytype" "$keydata" > "$lib/authorized_keys"
chmod 0644 "$lib/authorized_keys"
cat > "$lib/sshd_config" <<CONFIG
AddressFamily inet
ListenAddress 192.168.247.2:22
HostKey $state/host_ed25519
PidFile /run/neurobuild-devssh/sshd.pid
AllowUsers nb-dev@192.168.247.1
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
UsePAM yes
PubkeyAuthentication yes
AuthorizedKeysFile $lib/authorized_keys
StrictModes yes
DisableForwarding yes
PermitTunnel no
PermitTTY no
PermitUserRC no
PermitUserEnvironment no
X11Forwarding no
Subsystem sftp internal-sftp
CONFIG
cat > "$sudo_rule" <<'SUDOERS'
Defaults:nb-dev env_reset, !setenv
nb-dev ALL=(root) NOPASSWD: NOSETENV: /usr/local/lib/neurobuild-devssh/arm-offline.sh ""
nb-dev ALL=(root) NOPASSWD: NOSETENV: /usr/local/lib/neurobuild-devssh/check-rootfs.sh ""
SUDOERS
chmod 0440 "$sudo_rule"
visudo -cf "$sudo_rule"
cat > "/etc/systemd/system/$unit" <<SERVICE
[Unit]
Description=NeuroBuild private development SSH
After=systemd-networkd.service
[Service]
Type=exec
RuntimeDirectory=neurobuild-devssh sshd
RuntimeDirectoryMode=0755
ExecStartPre=$lib/network-up.sh
ExecStartPre=/usr/sbin/sshd -t -f $lib/sshd_config
ExecStart=/usr/sbin/sshd -D -e -f $lib/sshd_config
KillMode=control-group
[Install]
WantedBy=multi-user.target
SERVICE
cat > "/etc/systemd/system/$finish" <<SERVICE
[Unit]
Description=Finish NeuroBuild installation after development NIC removal
ConditionPathExists=$state/armed
[Service]
Type=exec
ExecStart=$lib/finish-offline.sh
[Install]
WantedBy=multi-user.target
SERVICE
chmod 0644 "/etc/systemd/system/$unit" "/etc/systemd/system/$finish"
systemctl daemon-reload
systemctl enable --now "$unit"
systemctl is-active --quiet "$unit"
touch "$state/complete"
trap - ERR
echo 'Development SSH ready. Compare this guest host-key fingerprint with the Windows SSH pin:'
ssh-keygen -E sha256 -lf "$state/host_ed25519.pub"
