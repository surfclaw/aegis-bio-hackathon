#!/usr/bin/env bash
# P5.13 test model only. Same result as build_seed_sim.sh, but made from the
# existing local image bio-sim:aegis-p5 without pulling a base image (used on
# the development VM when Docker Hub returned 429 for the base image).
# The seeded RTL file replaces rtl/bio_bdma.sv inside a container of that
# image, the simulator is rebuilt there, and the container is committed.
# usage: build_seed_sim_from_image.sh [TAG]   (default bio-sim:aegis-p513-seed)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TAG="${1:-bio-sim:aegis-p513-seed}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
c=$(docker create --entrypoint sh bio-sim:aegis-p5 -c \
  'cd /opt/bio-sim && cp /tmp/bio_bdma.sv rtl/bio_bdma.sv && rm -rf build/* && make build 2>&1 | tail -2 && grep -c 1069741824 rtl/bio_bdma.sv && ls -la build/bio_sim')
docker cp "$c:/opt/bio-sim/rtl/bio_bdma.sv" "$TMP/bio_bdma.sv"
mkdir -p "$TMP/rtl" && mv "$TMP/bio_bdma.sv" "$TMP/rtl/"
patch --batch -p1 -d "$TMP" -i "$ROOT/tools/p5_13/bio-sim-seed/0002-seeded-clk-count.patch"
docker cp "$TMP/rtl/bio_bdma.sv" "$c:/tmp/bio_bdma.sv"
docker start -a "$c"
docker commit --change 'ENTRYPOINT ["/opt/bio-sim/build/bio_sim"]' --change 'CMD ["smoke.json"]' "$c" "$TAG" >/dev/null
docker rm "$c" >/dev/null
docker image inspect "$TAG" --format '{{.Id}}'
