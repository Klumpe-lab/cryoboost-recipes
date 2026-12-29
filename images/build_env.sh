# shellcheck shell=bash
# What every image's build needs, whatever host builds it. Every def puts this file at
# /opt/crboost/build_env.sh through %files and sources it first thing in each stage's %post:
#
#   %files
#       build_env.sh /opt/crboost/build_env.sh
#       licenses.py /opt/crboost/licenses.py
#   %post
#       set -e
#       . /opt/crboost/build_env.sh
#
# It stays in the image, so `apptainer exec <image> cat /opt/crboost/build_env.sh` shows what built it. POSIX sh:
# Apptainer runs %post with /bin/sh.

export DEBIAN_FRONTEND=noninteractive
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME

# The CA bundle images/build.sh binds here: the host's own, or a site's (CRBOOST_BUILD_CA) when its network
# inspects TLS. Every downloader checks against it; no image keeps it, and no check is ever turned off. A base image
# has no bundle of its own until apt installs one.
BUILD_CA=/mnt/build-ca.pem
if [ -f "$BUILD_CA" ]; then
    export SSL_CERT_FILE="$BUILD_CA" CURL_CA_BUNDLE="$BUILD_CA" REQUESTS_CA_BUNDLE="$BUILD_CA" PIP_CERT="$BUILD_CA" \
        CONDA_SSL_VERIFY="$BUILD_CA" GIT_SSL_CAINFO="$BUILD_CA"
    echo "build_env: TLS checked against the CA bundle the build was lent"
fi

# Where apt reads from, when a site sets it (below): CRBOOST_APT_MIRROR, CRBOOST_SNAPSHOT_HOST, CRBOOST_NO_SNAPSHOT.
# Apptainer passes no environment into a build, so build.sh writes the ones set into the folder it binds at /mnt, one
# NAME=value a line (an `export ` before it is allowed). Only those three names are read; nothing in the file runs.
if [ -f /mnt/build-overrides.sh ]; then
    while IFS='=' read -r key value; do
        key=${key#export }
        case $key in
            CRBOOST_APT_MIRROR | CRBOOST_SNAPSHOT_HOST | CRBOOST_NO_SNAPSHOT)
                export "$key=$value"
                echo "build_env: $key=$value, from build-overrides.sh"
                ;;
        esac
    done < /mnt/build-overrides.sh
fi

# Ubuntu's archive as it was at this moment (snapshot.ubuntu.com): every image gets the apt packages of this date,
# whenever it is built. Moved on purpose, like a lock, never by a rebuild. A source without snapshots (NVIDIA's
# repository in the CUDA build stage, from which nothing is installed) is read as it is.
APT_SNAPSHOT=20261125T180000Z
# Only the indexes have to come from the snapshot. They are signed and name every package file by its sha256, so a
# file is the same whichever server sends it: apt takes each from Ubuntu's archive, and from the snapshot only once the
# archive has dropped that version. snapshot.ubuntu.com is one service with spells of answering 503 to most requests
# and of serving a few kB/s; the archive is mirrored worldwide.
#
# A site may change where each comes from:
#   CRBOOST_APT_MIRROR=<url>     the package files from another copy of Ubuntu's archive, such as a country mirror
#                                (https://launchpad.net/ubuntu/+archivemirrors). apt checks each file against the
#                                signed index, so the image gets the same bytes, and plain http:// is safe: most
#                                country mirrors serve nothing else.
#   CRBOOST_SNAPSHOT_HOST=<host> the dated indexes from another host that serves Ubuntu's snapshots.
#   CRBOOST_NO_SNAPSHOT=1        no date: indexes and files from CRBOOST_APT_MIRROR as they are that day. The image gets
#                                that day's Ubuntu and cannot be built again the same; it says so (mark_unpinned).
#                                Only for when the snapshot cannot be reached and waiting the outage out (apt_install
#                                tries for about 45 minutes) is not an option.
APT_FILES=${CRBOOST_APT_MIRROR:-https://archive.ubuntu.com/ubuntu}
APT_NO_SNAPSHOT=${CRBOOST_NO_SNAPSHOT:-}

# apt_install <package>...: apt-get install under any fakeroot, from the archive of APT_SNAPSHOT. A host without a
# subuid range for the user builds with --fakeroot --ignore-fakeroot-command, where only root is mapped: apt cannot
# drop to its _apt user (setgroups 65534 fails) and package scripts cannot chown to system users (EINVAL). apt stays
# root and chown/chgrp ignore that while packages install; both are put back afterwards. Harmless under real root or a
# full subuid range.
apt_install() {
    if [ ! -f "$BUILD_CA" ] && [ ! -f /etc/ssl/certs/ca-certificates.crt ]; then
        echo "apt_install: no CA bundle to reach snapshot.ubuntu.com with: build through images/build.sh," >&2
        echo "             which lends the build the host's (or CRBOOST_BUILD_CA)" >&2
        return 1
    fi
    conf=/etc/apt/apt.conf.d/99-crboost-build
    echo 'APT::Sandbox::User "root";' > "$conf"
    # The image's Ubuntu sources (suites, components, key) read through a mirror list: the indexes from the snapshot,
    # each package file from APT_FILES first and from the snapshot when APT_FILES no longer has it. Put back after.
    snap="https://snapshot.ubuntu.com/ubuntu/$APT_SNAPSHOT"
    if [ -n "${CRBOOST_SNAPSHOT_HOST:-}" ]; then
        snap="https://$CRBOOST_SNAPSHOT_HOST/ubuntu/$APT_SNAPSHOT"
    fi
    if [ -z "$APT_NO_SNAPSHOT" ]; then
        printf '%s\tpriority:1\ttype:index\n%s\tpriority:1\ttype:deb\n%s\tpriority:2\ttype:deb\n' \
            "$snap" "$APT_FILES" "$snap" > /etc/apt/crboost-mirrors.txt
    else
        # No date: the indexes and the files from APT_FILES as they are today.
        echo "apt_install: CRBOOST_NO_SNAPSHOT is set: today's packages from $APT_FILES, not $APT_SNAPSHOT's" >&2
        printf '%s\tpriority:1\ttype:index\n%s\tpriority:1\ttype:deb\n' "$APT_FILES" "$APT_FILES" \
            > /etc/apt/crboost-mirrors.txt
        mark_unpinned
    fi
    cp /etc/apt/sources.list.d/ubuntu.sources /etc/apt/ubuntu.sources.crboost
    sed -i -E 's|^URIs: .*|URIs: mirror+file:/etc/apt/crboost-mirrors.txt|' /etc/apt/sources.list.d/ubuntu.sources
    # apt retries nothing itself: its retries (2.8, with or without their delay) can loop forever after a failure,
    # printing "Tried to start delayed item ..., but failed". _apt_retry tries the whole fetch again instead.
    echo 'Acquire::Retries "0";' >> "$conf"
    if [ -f "$BUILD_CA" ]; then
        echo "Acquire::https::CaInfo \"$BUILD_CA\";" >> "$conf"
    fi
    for c in chown chgrp; do
        dpkg-divert --local --rename --add /usr/bin/$c
        printf '#!/bin/sh\n/usr/bin/%s.distrib "$@" 2>/dev/null || true\n' $c > /usr/bin/$c
        chmod +x /usr/bin/$c
    done
    _apt_retry _apt_fetch "$@"
    apt-get install -y --no-install-recommends "$@"
    apt-get clean
    rm -rf /var/lib/apt/lists/*
    for c in chown chgrp; do
        rm /usr/bin/$c
        dpkg-divert --local --rename --remove /usr/bin/$c
    done
    rm "$conf" /etc/apt/crboost-mirrors.txt
    mv /etc/apt/ubuntu.sources.crboost /etc/apt/sources.list.d/ubuntu.sources
    test -z "$(dpkg --audit)"
}

# mark_unpinned: an image built with CRBOOST_NO_SNAPSHOT says so, in /opt/crboost/UNPINNED and in the label
# crboost.unpinned, which `apptainer inspect --labels` reads without starting the image.
mark_unpinned() {
    when=$(date -u +%Y-%m-%dT%H:%MZ)
    printf 'Ubuntu packages from %s as they were on %s, not from the snapshot of %s. A rebuild gets other packages.\n' \
        "$APT_FILES" "$when" "$APT_SNAPSHOT" > /opt/crboost/UNPINNED
    labels=${APPTAINER_LABELS:-${SINGULARITY_LABELS:-}}
    if [ -n "$labels" ]; then
        echo "crboost.unpinned $when from $APT_FILES" >> "$labels"
    fi
}

# test_mirrors [ca]: whether the dated indexes and the package files answer, checked against the CA bundle `ca` (by
# default the one a build is lent). build.sh runs it before a build; by hand, with the variables the build will get:
#   CRBOOST_APT_MIRROR=http://de.archive.ubuntu.com/ubuntu sh -c '. images/build_env.sh; test_mirrors'
# It says what answers and returns 1 when something does not; apt_install waits a short outage out by itself.
test_mirrors() {
    ca=${1:-$BUILD_CA}
    status=0
    if [ -n "$APT_NO_SNAPSHOT" ]; then
        echo "test_mirrors: CRBOOST_NO_SNAPSHOT is set: no dated indexes; the image will not be pinned to $APT_SNAPSHOT"
        urls="$APT_FILES/dists/noble/InRelease"
    else
        urls="https://${CRBOOST_SNAPSHOT_HOST:-snapshot.ubuntu.com}/ubuntu/$APT_SNAPSHOT/dists/noble/InRelease"
        urls="$urls $APT_FILES/dists/noble/InRelease"
    fi
    # A host name stands for several servers, and one of them may not answer: each check is tried three times.
    for url in $urls; do
        if [ -f "$ca" ]; then
            code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 --retry 2 --cacert "$ca" "$url" || true)
        else
            code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 --retry 2 "$url" || true)
        fi
        case $code in
            200) echo "test_mirrors: $url answers" ;;
            000 | "") echo "test_mirrors: $url does not answer"; status=1 ;;
            *) echo "test_mirrors: $url answers HTTP $code"; status=1 ;;
        esac
    done
    return "$status"
}

# _apt_fetch <package>...: the archive's indexes and the packages' files into apt's cache, failing if any download
# failed (apt-get update alone only warns when an index is missing, and the install then finds no package).
_apt_fetch() {
    apt-get update --error-on=any && apt-get install -y --no-install-recommends --download-only "$@"
}

# _apt_retry <command>: the command again after 1, 2, 4, 8 and then every 10 minutes, about 45 minutes in all, while
# it fails. snapshot.ubuntu.com has spells of answering 503 or 502 to most requests, and of serving a few kB/s. What a
# try downloaded stays in apt's cache, so each try goes on where the last one stopped.
_apt_retry() {
    for wait in 60 120 240 480 600 600 600 0; do
        if "$@"; then
            return 0
        fi
        if [ "$wait" -eq 0 ]; then
            return 1
        fi
        echo "apt_install: '$*' failed; again in $wait s" >&2
        sleep "$wait"
    done
}

# fetch <url> <sha256> <file>: a download kept only if its sha256 is the one given. Needs curl (apt_install it).
fetch() {
    curl -fsSL --retry 5 -o "$3" "$1"
    echo "$2  $3" | sha256sum -c -
}

# install_miniforge: Miniforge 26.9.4-1 at /opt/miniforge3, conda-forge only; environments come from explicit locks.
install_miniforge() {
    fetch https://github.com/conda-forge/miniforge/releases/download/26.9.4-1/Miniforge3-26.9.4-1-Linux-x86_64.sh \
        571b410272cc434f28bc6c5c49ca8ffd4a4d1bcba9f57f1b6baccdb46446cfcc /tmp/miniforge.sh
    bash /tmp/miniforge.sh -b -p /opt/miniforge3
    rm /tmp/miniforge.sh
    export PATH="/opt/miniforge3/bin:$PATH"
}

# install_uv: uv 0.13.7 at /usr/local/bin/uv, for an image whose environment is pip packages only. The Pythons it
# installs go to /opt/python; the def removes uv once the environment is made.
install_uv() {
    fetch https://github.com/astral-sh/uv/releases/download/0.13.7/uv-x86_64-unknown-linux-gnu.tar.gz \
        c5221ff41b7892bfc223543883600125f6a47fe845093e0f5bdff4f359196d83 /tmp/uv.tar.gz
    # As root tar restores the archive's owner, which a root-only fakeroot cannot map.
    tar --no-same-owner -xzf /tmp/uv.tar.gz -C /tmp
    mv /tmp/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv
    rm -rf /tmp/uv.tar.gz /tmp/uv-x86_64-unknown-linux-gnu
    export UV_NO_CONFIG=1 UV_NO_CACHE=1 UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed
}

# --- Licences --------------------------------------------------------------------------------------------------------
# /opt/licenses holds the licence texts of everything in an image and says where each one's source is: licenses.py
# (beside this file in every stage, through %files) gathers what apt, conda and pip installed, record_part what the def
# builds or downloads itself. A def cleans conda with conda_clean and ends its final stage with licenses_finish.

# record_part <folder> <licence> <source> <commit or version> <text>...: a part the def builds or downloads itself, or a
# GPL program whose source commit it names: the texts, and a SOURCE file naming the source, in /opt/licenses/<folder>/.
record_part() {
    d=/opt/licenses/$1
    mkdir -p "$d"
    printf 'licence: %s\nsource: %s\nrevision: %s\n' "$2" "$3" "$4" > "$d/SOURCE"
    shift 4
    if [ $# -eq 0 ]; then
        echo "record_part: no licence text for $d" >&2
        return 1
    fi
    cp "$@" "$d/"
}

# conda_clean: `conda clean --all`, after licenses.py keeps every conda package's licence texts (the clean deletes the
# package folders they are in).
conda_clean() {
    /opt/miniforge3/bin/python /opt/crboost/licenses.py conda /opt/miniforge3
    conda clean --all -y
}

# licenses_finish <python>...: the last step of a final stage. The pip packages of each environment given, the apt
# packages, then /opt/licenses/packages.tsv and README.md; and the check that the image holds no CUDA developer tool.
licenses_finish() {
    for p in "$@"; do "$p" /opt/crboost/licenses.py pip; done
    if [ -z "$APT_NO_SNAPSHOT" ]; then
        "$1" /opt/crboost/licenses.py apt "$APT_SNAPSHOT"
    else
        "$1" /opt/crboost/licenses.py apt unpinned
        mark_unpinned
    fi
    "$1" /opt/crboost/licenses.py finish
    no_cuda_toolkit
}

# no_cuda_toolkit: NVIDIA's CUDA licence keeps its compiler, profilers and debugger for internal use, so an image holds
# none of them. The one exception is the ptxas that Triton carries inside its own package, which
# torch.compile needs.
no_cuda_toolkit() {
    found=$(find / -xdev \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f \( -name nvcc -o \
        -name ptxas -o -name nvlink -o -name fatbinary -o -name 'cudafe++' -o -name cuobjdump -o -name nvdisasm -o \
        -name cuda-gdb -o -name ncu -o -name nsys -o -name 'nsight*' \) -print \
        | grep -v '/triton/backends/nvidia/bin/' || true)
    if [ -n "$found" ]; then
        echo "CUDA developer tools in the image, which NVIDIA's licence keeps for internal use:" >&2
        echo "$found" >&2
        return 1
    fi
}

# record_python <version>: the CPython that install_uv's uv installed, python-build-standalone's build. It carries
# OpenSSL 3 (Apache-2.0) and other libraries built in, each under its own licence, which its release lists.
record_python() {
    d=/opt/python/cpython-$1-linux-x86_64-gnu
    record_part python PSF-2.0 "https://github.com/astral-sh/python-build-standalone/releases/tag/$(cat "$d/BUILD")" \
        "$1" "$d/lib/python${1%.*}/LICENSE.txt" /usr/share/common-licenses/Apache-2.0
}

# ldd_complete <file>...: every ELF given loads every library it needs from the image as it is.
ldd_complete() {
    missing=$(for f in "$@"; do
        if [ -f "$f" ] && head -c 4 "$f" | grep -q ELF; then ldd "$f" 2>/dev/null | grep 'not found' | sed "s|^|$f: |"; fi
    done)
    if [ -n "$missing" ]; then
        echo "$missing"
        return 1
    fi
}
