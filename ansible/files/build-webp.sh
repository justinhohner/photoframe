# ABOUTME: Builds the pinned Debian WebP packages with native ARMv6 CPU dispatch.
# ABOUTME: Runs without root and preserves compiler/test logs for review before installation.
set -euo pipefail
if (( $# != 1 )); then
    echo 'Usage: build-webp.sh SOURCE_DIRECTORY' >&2
    exit 2
fi
if (( EUID == 0 )); then
    echo 'Native WebP builds must run without root privileges' >&2
    exit 2
fi
if [[ "$(uname -m)" != armv6l ]]; then
    echo 'An ARMv6 native build host is required' >&2
    exit 2
fi
cd -- "$1"
version=$(dpkg-parsechangelog --show-field Version)
if [[ "$version" == 1.5.0-0.1 ]]; then
    changelog=$(mktemp)
    cat >"$changelog" <<'CHANGELOG'
libwebp (1.5.0-0.1+photoframe1) trixie; urgency=medium

  * Enable runtime NEON CPU detection in the ARMv6 build.

 -- Photoframe local build <photoframe-build@localhost>  Sat, 05 Dec 2026 00:00:00 +0000

CHANGELOG
    cat debian/changelog >>"$changelog"
    cat "$changelog" >debian/changelog
    rm "$changelog"
elif [[ "$version" != 1.5.0-0.1+photoframe1 ]]; then
    echo 'Unapproved WebP source version' >&2
    exit 2
fi
export DEB_CPPFLAGS_MAINT_APPEND=-DWEBP_HAVE_NEON_RTCD=1
export DEB_CFLAGS_MAINT_APPEND='-march=armv6 -mfpu=vfp -mfloat-abi=hard'
export DEB_CXXFLAGS_MAINT_APPEND="$DEB_CFLAGS_MAINT_APPEND"
export DEB_BUILD_OPTIONS=parallel=1
export LC_ALL=C.UTF-8
log=$(realpath ../build.log)
if ! nice -n 10 dpkg-buildpackage --build=binary --no-sign --jobs=1 >"$log" 2>&1; then
    printf 'WebP build failed; inspect %s\n' "$log" >&2
    exit 1
fi
touch ../.packages-built
printf 'WebP packages built; review %s before installation\n' "$log"
