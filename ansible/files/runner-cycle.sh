# ABOUTME: Runs a single-job build VM from a read-only base and fresh registration.
# ABOUTME: Removes guest disks and runner identity before the service starts another cycle.
set -euo pipefail
umask 077
export LC_ALL=C
source /etc/photoframe-runner/runner.env
exec 9>/run/photoframe-runner.lock
flock -n 9 || exit 0

cleanup() {
    local instance="$1" domain="photoframe-${1##*/}" runner_id definitions
    definitions=$(virsh list --all --name)
    if grep -Fxq "$domain" <<<"$definitions"; then
        if [[ "$(virsh domstate "$domain")" != 'shut off' ]]; then
            virsh destroy "$domain"
        fi
        virsh undefine "$domain"
    fi
    if [[ -s "$instance/registration.json" ]]; then
        runner_id=$(jq --exit-status --raw-output '.runner.id' "$instance/registration.json")
        python3 /usr/local/lib/photoframe-runner/github.py --config /etc/photoframe-runner/app.json remove "$runner_id"
    fi
    rm -rf -- "$instance"
}

install -d -o root -g libvirt-qemu -m 0750 "$JOBS_DIRECTORY"
for stale in "$JOBS_DIRECTORY"/job-*; do
    [[ -d "$stale" ]] || continue
    cleanup "$stale"
done
available=$(df -PB1 "$JOBS_DIRECTORY" | awk 'NR == 2 {print $4}')
if (( available < 38654705664 )); then
    echo 'Insufficient free build storage for a fresh guest' >&2
    exit 1
fi
instance=$(mktemp -d "$JOBS_DIRECTORY/job-XXXXXXXX")
chgrp libvirt-qemu "$instance"
chmod 0750 "$instance"
domain="photoframe-${instance##*/}"
trap 'cleanup "$instance"' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
python3 /usr/local/lib/photoframe-runner/github.py --config /etc/photoframe-runner/app.json register "$domain" >"$instance/registration.json"
jq --null-input --slurpfile registration "$instance/registration.json" --rawfile service /etc/photoframe-runner/guest.service \
  --from-file /usr/local/lib/photoframe-runner/runner-guest.jq >"$instance/guest.json"
test -s "$instance/guest.json"
cloud-init devel make-mime -a "$instance/guest.json:cloud-config" >"$instance/user-data"
jq --null-input --arg instance "$domain" '{"instance-id": $instance, "local-hostname": "photoframe-build"}' >"$instance/meta-data"
cloud-localds "$instance/seed.img" "$instance/user-data" "$instance/meta-data"
chgrp libvirt-qemu "$instance/seed.img"
chmod 0640 "$instance/seed.img"
qemu-img create -f qcow2 -F qcow2 -b "$BASE_IMAGE" "$instance/root.qcow2"
chown libvirt-qemu:libvirt-qemu "$instance/root.qcow2"
virt-install --name="$domain" --memory=8192 --vcpus=4 --import \
  --disk="path=$instance/root.qcow2,format=qcow2,bus=virtio" \
  --disk="path=$instance/seed.img,device=cdrom" \
  --network="network=photoframe-build,mac=$GUEST_MAC" \
  --os-variant=ubuntu24.04 --graphics=none --serial=pty --console=pty,target_type=serial --noautoconsole
printf 'Started isolated single-job runner %s\n' "$domain"
started=$SECONDS
while [[ "$(virsh domstate "$domain")" != 'shut off' ]]; do
    if (( SECONDS - started > 3600 )); then
        echo 'Build guest reached its maximum lifetime' >&2
        exit 1
    fi
    sleep 15
done
printf 'Single-job guest %s stopped; removing its registration and disk\n' "$domain"
