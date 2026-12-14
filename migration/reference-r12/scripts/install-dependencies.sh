#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y build-essential gcc-multilib g++-multilib git subversion \
  binutils pigz bzip2 ccache clang cmake cpio curl file flex gawk gettext \
  libelf-dev libncurses-dev libssl-dev llvm make patch pkgconf python3 \
  python3-pyelftools python3-setuptools rsync swig unzip wget zlib1g-dev \
  zstd dwarves bison libgnutls28-dev libgmp-dev libmpc-dev libmpfr-dev \
  libtool autoconf automake autopoint help2man gperf texinfo time jq \
  libfuse-dev liblzma-dev libzstd-dev ninja-build
# The Actions disk cleanup removes the runner's preinstalled Go toolchain.
# QuickStart is built before ImmortalWrt builds its own Go toolchains.
if [[ -n ${GITHUB_PATH:-} ]]; then
  go_dir="$RUNNER_TEMP/quickstart-go"
  go_archive="go1.26.11.linux-amd64.tar.gz"
  mkdir -p "$go_dir"
  curl --fail --silent --show-error --location --retry 3 \
    "https://go.dev/dl/$go_archive" --output "$go_dir/$go_archive"
  (
    cd "$go_dir"
    printf '%s  %s\n' '9849f4e04ee35303714e34fbc3ac8ab44ea3e448a95aa182f91e3b9b79c710ec' "$go_archive" | sha256sum -c -
    tar -xzf "$go_archive"
    rm -- "$go_archive"
  )
  GOTOOLCHAIN=local "$go_dir/go/bin/go" version
  printf '%s\n' "$go_dir/go/bin" >> "$GITHUB_PATH"
fi

printf 'int x;\n' | clang -target bpf -O2 -g -x c -c - -o /tmp/immortalwrt-bpf-smoke.o
file /tmp/immortalwrt-bpf-smoke.o
