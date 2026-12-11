#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UPSTREAM="$ROOT/.upstream/bio-sim"
PIN="7e9c9615e1c900c7ddae1c4645a87078b217abc3"
DEST="$ROOT/build/bio-sim-p5"
PATCH_DIR="$ROOT/tools/bio-sim-patch"

actual="$(git -C "$UPSTREAM" rev-parse HEAD)"
if [[ "$actual" != "$PIN" ]]; then
    echo "bio-sim pin mismatch: expected $PIN, found $actual" >&2
    exit 1
fi

patches=("$PATCH_DIR"/*.patch)
if [[ ! -f "${patches[0]}" ]]; then
    echo "no bio-sim patches found in $PATCH_DIR" >&2
    exit 1
fi

mkdir -p "$ROOT/build"
stage="$(mktemp -d "$ROOT/build/bio-sim-p5.stage.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
git -C "$UPSTREAM" archive --format=tar "$PIN" | tar -xf - -C "$stage"

for patch_file in "${patches[@]}"; do
    patch --batch -p1 -i "$patch_file" -d "$stage"
done

patch_sha="$(sha256sum "${patches[0]}" | cut -d' ' -f1)"
printf 'source=%s\npatch_sha256=%s\n' "$PIN" "$patch_sha" > "$stage/.aegis-p5-build-copy"

if [[ -e "$DEST" ]]; then
    if [[ -L "$DEST" || ! -f "$DEST/.aegis-p5-build-copy" ]]; then
        echo "refusing to replace unowned build directory: $DEST" >&2
        exit 1
    fi
    rm -rf -- "$DEST"
fi
mv "$stage" "$DEST"
trap - EXIT

docker build --tag bio-sim:aegis-p5 "$DEST"
