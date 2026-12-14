#!/usr/bin/env bash
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
work=${1:-"$project/work"}
mkdir -p "$project/logs"
cd "$work/immortalwrt"
export LANG=C.UTF-8
export GOPROXY='https://goproxy.cn|https://proxy.golang.org|direct'
export GOSUMDB=sum.golang.org
jobs=${BUILD_JOBS:-$(nproc)}
export RUST_DIST_CACHE="$project/.cache/rust-dist"
export RUST_DIST_CACHE_KEY="$(python3 "$project/scripts/rust-dist-cache.py" identity "$project")"
mkdir -p "$RUST_DIST_CACHE"


# Build the pinned QuickStart source with the ImmortalWrt feed adaptations.
# The release package still supplies the init script and other installed files.
quickstart="$work/addons/quickstart"
quickstart_output="$PWD/files/usr/sbin/quickstart"
mkdir -p "$(dirname "$quickstart_output")"
(
    cd "$quickstart/backend"
    export GOTOOLCHAIN=go1.26.11 GOOS=linux GOARCH=amd64 CGO_ENABLED=0
    revision=$(git rev-parse HEAD)
    epoch=$(git show -s --format=%ct HEAD)
    date_version=$(date -u -d "@$epoch" +.%Y%m%d.%H%M%S)
    go build -trimpath -buildvcs=false -mod=readonly \
        -ldflags "-buildid= -s -w -X main.Version=0.18.0 -X main.BuildVersion=$revision -X main.BuildDate=$date_version" \
        -o "$quickstart_output" ./cmd/backend
) 2>&1 | tee "$project/logs/quickstart.log"
chmod 755 "$quickstart_output"

# Preserve gzip image format and deterministic headers, parallelize deflate only.
if command -v pigz >/dev/null 2>&1; then
    export IMAGE_GZIP="$(command -v pigz)"
    export PIGZ="-p $jobs"
    printf 'image compression smoke test\n' | pigz -9n -c | gzip -dc | cmp - <(printf 'image compression smoke test\n')
fi
/usr/bin/time -a -o "$project/logs/phases.time" -f "download %e" make download -j"$jobs" V=s 2>&1 | tee "$project/logs/download.log"
# A fresh runner has no staging_dir/host tools or target toolchain yet.
# Build them before invoking an individual package target such as bpf-headers.
for stage in tools/install toolchain/install; do
    label=${stage//\//-}
    if ! /usr/bin/time -a -o "$project/logs/phases.time" -f "$stage %e" make -j"$jobs" "$stage" V=s 2>&1 | tee "$project/logs/$label.log"; then
        make -j1 "$stage" V=s 2>&1 | tee "$project/logs/$label-retry.log"
    fi
done
# Compile the kernel before its dependent packages.
if ! /usr/bin/time -a -o "$project/logs/phases.time" -f "kernel %e" make -j"$jobs" target/compile V=s 2>&1 | tee "$project/logs/target-compile.log"; then
    make -j1 target/compile V=s 2>&1 | tee "$project/logs/target-compile-retry.log"
fi
# Keep building independent packages so the same run reports their failures.
if ! /usr/bin/time -a -o "$project/logs/phases.time" -f "packages %e" make -k -j"$jobs" package/compile V=s 2>&1 | tee "$project/logs/package-compile.log"; then
    make -k -j1 package/compile V=s 2>&1 | tee "$project/logs/package-compile-retry.log"
fi
/usr/bin/time -a -o "$project/logs/phases.time" -f "final-world %e" make -j1 V=s 2>&1 | tee "$project/logs/build.log"
make -j1 package/kernel/bpf-headers/compile V=s 2>&1 | tee "$project/logs/bpf-headers.log"
python3 "$project/scripts/verify-output.py" --work "$work" --output "$project/output"
