#!/bin/bash
# Build images/<name>.def into <out_dir>/<name>.sif. Runs in this folder, where a def's %files (build_env.sh,
# its locks) are found. Never overwrites an image: a running job may have it mounted, so a new image takes a new name.
#
#   images/build.sh <name> <out_dir>
#
# The builds on GitHub (.github/workflows/images.yml) run it too.
# As root it builds plainly. Otherwise always with --fakeroot --ignore-fakeroot-command: where the user has a subuid
# range that changes nothing, and where there is none (many clusters) it keeps Apptainer from bringing the host's
# fakeroot binaries into the image, which fail on any image older than the host's glibc. The defs' apt_install
# (build_env.sh) makes apt work under the root-only mapping that is left.
#
# By environment:
#   APPTAINER_TMPDIR   where the build unpacks; a dir under /dev/shm is removed afterwards. Not on a parallel
#                      filesystem (BeeGFS, Lustre), where apt fails now and then (EBUSY on renaming a .deb): /dev/shm on
#                      a cluster node (it counts against the job's memory; a two-stage RELION build holds about 40 GB).
#   CRBOOST_BUILD_CA   the CA bundle (PEM) every download in the build is checked against; by default the host's own
#                      (/etc/ssl/certs/ca-certificates.crt, /etc/pki/tls/certs/ca-bundle.crt, ...). A base image has
#                      none until apt installs one, and apt reads its dated snapshot over HTTPS (build_env.sh). On a
#                      network that inspects TLS, the bundle that holds the proxy's CA. Bound into the build at /mnt,
#                      never copied into the image.
#   CRBOOST_APT_MIRROR, CRBOOST_SNAPSHOT_HOST, CRBOOST_NO_SNAPSHOT
#                      where apt reads Ubuntu's packages from (build_env.sh says what each does). Written into
#                      build-overrides.sh beside the CA bundle, the only way into the build. Whether the hosts answer is
#                      checked first (test_mirrors) and said, without refusing: apt_install waits a short outage out.
#
# As a job on a CPU partition (16 CPUs: pytom 4 min, relion and warp 15 min). Where sbatch passes no environment on,
# the variables go inside the job's command:
#   sbatch -p <cpu partition> -c 16 --mem 160G -t 3:00:00 -o <log> --wrap \
#     'APPTAINER_TMPDIR=/dev/shm/build-$SLURM_JOB_ID <checkout>/images/build.sh <name> <out_dir>'
set -euo pipefail

if [ $# -ne 2 ]; then
    echo "usage: $0 <name> <out_dir>   (builds <name>.def from $(dirname "$0"))" >&2
    exit 2
fi
name=${1%.def}
mkdir -p "$2"
out_dir=$(cd "$2" && pwd)
cd "$(dirname "$0")"
def=$PWD/$name.def
if [ ! -f "$def" ]; then
    echo "no $def" >&2
    exit 1
fi
sif=$out_dir/$name.sif
if [ -e "$sif" ]; then
    echo "refusing to overwrite $sif" >&2
    exit 1
fi
if [ "$(uname -m)" != x86_64 ]; then
    echo "the images are x86_64; this host is $(uname -m)" >&2
    exit 1
fi

args=()
if [ "$(id -u)" -ne 0 ]; then
    # Only a hint: Ubuntu 23.10 and later restrict user namespaces per program (AppArmor), and Apptainer's package
    # brings the profile that allows its own, so unshare may be refused where Apptainer is not.
    if ! unshare --user --map-root-user true 2>/dev/null; then
        echo "note: unshare cannot make a user namespace here; if Apptainer cannot either, build as root or on" >&2
        echo "      another machine" >&2
    fi
    args+=(--fakeroot --ignore-fakeroot-command)
fi

ca_dir=""
partial=$sif.partial-$$
cleanup() {
    rm -f "$partial"
    if [ -n "$ca_dir" ]; then rm -rf "$ca_dir"; fi
    case ${APPTAINER_TMPDIR:-} in /dev/shm/*) rm -rf "$APPTAINER_TMPDIR" ;; esac
}
trap cleanup EXIT
ca=${CRBOOST_BUILD_CA:-}
if [ -z "$ca" ]; then
    for f in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt /etc/ssl/ca-bundle.pem \
        /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem; do
        if [ -f "$f" ]; then
            ca=$f
            break
        fi
    done
fi
if [ -z "$ca" ]; then
    echo "no CA bundle found on this host: set CRBOOST_BUILD_CA to one (PEM)" >&2
    exit 1
fi
if ! grep -q 'BEGIN CERTIFICATE' "$ca"; then
    echo "$ca is not a PEM bundle" >&2
    exit 1
fi
# A bind needs its target in the image: /mnt is in every base, empty, and left empty.
ca_dir=$(mktemp -d)
cp "$ca" "$ca_dir/build-ca.pem"
args+=(--bind "$ca_dir:/mnt:ro")
# Where apt reads from, when set: these three variables and nothing else, one NAME=value a line.
for var in CRBOOST_APT_MIRROR CRBOOST_SNAPSHOT_HOST CRBOOST_NO_SNAPSHOT; do
    value=${!var:-}
    if [ -n "$value" ]; then
        if [[ $value == *$'\n'* ]]; then
            echo "$var holds a line break" >&2
            exit 1
        fi
        printf '%s=%s\n' "$var" "$value" >> "$ca_dir/build-overrides.sh"
    fi
done
if [ -n "${CRBOOST_NO_SNAPSHOT:-}" ]; then
    echo "CRBOOST_NO_SNAPSHOT is set: the image gets today's Ubuntu packages instead of the dated snapshot's, is" \
        "marked unpinned (/opt/crboost/UNPINNED, label crboost.unpinned), and cannot be built again the same" >&2
fi
sh -c '. ./build_env.sh && test_mirrors "$1"' test_mirrors "$ca_dir/build-ca.pem" ||
    echo "note: a host above does not answer; apt_install tries again for about 45 minutes" >&2
if [ -n "${APPTAINER_TMPDIR:-}" ]; then
    mkdir -p "$APPTAINER_TMPDIR"
fi

# Built under a temporary name and moved into place, so a failed build leaves no image behind.
echo "building $sif from $def on $(hostname) at $(date), $(apptainer --version), TLS checked against $ca," \
    "${args[*]}${CRBOOST_APT_MIRROR:+, package files from $CRBOOST_APT_MIRROR}" \
    "${CRBOOST_SNAPSHOT_HOST:+, snapshot from $CRBOOST_SNAPSHOT_HOST}${CRBOOST_NO_SNAPSHOT:+, unpinned}"
apptainer build "${args[@]}" "$partial" "$def"
mv "$partial" "$sif"
echo "built $sif at $(date): $(du -h "$sif" | cut -f1), sha256 $(sha256sum "$sif" | cut -d' ' -f1)"
