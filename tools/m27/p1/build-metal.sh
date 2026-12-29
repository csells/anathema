#!/bin/bash
# Build the probe outside the source tree and run its CPU control on the host.
set -eu
out=${1:?usage: build-metal.sh output-directory}
mkdir -p "$out"
out=$(cd "$out" && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/metal-check.m" && rmdir "$tmp"' EXIT
cp "$(dirname "$0")/metal-check.m" "$tmp/"
cd "$tmp"
build() {
    xcrun clang -target "$1-apple-macos27.0" -O2 -fobjc-arc -Wall -Wextra \
        -Wno-deprecated-declarations -framework Cocoa -framework QuartzCore \
        -framework Metal metal-check.m -o "metal-check-$1"
    codesign -s - -f "metal-check-$1"
    mv "metal-check-$1" "$out/"
}
build x86_64
host=$(uname -m)
if [ "$host" != x86_64 ]; then build "$host"; fi
"$out/metal-check-$host" --self-test
shasum -a 256 "$out/metal-check-x86_64"
