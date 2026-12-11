#!/usr/bin/env bash
# IHP SG13G2 RTL-to-GDS for aegis_gate with OpenROAD-flow-scripts in Docker.
# Usage: tools/p5_9/asic.sh <work_dir> [make targets...]   (default: finish)
set -u
cd "$(dirname "$0")/../.."
IMG=${ORFS_IMAGE:-mirror.gcr.io/openroad/orfs@sha256:f9aecc32b6c4557b4744998ac249704057c9962327a0437b569736573cb001a3}
WORK=$(mkdir -p "${1:?work dir}" && cd "$1" && pwd); shift
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e AEGIS_ROOT=/aegis \
  -v "$PWD":/aegis:ro -v "$WORK":/work "$IMG" bash -lc \
  "cd /OpenROAD-flow-scripts && source ./env.sh >/dev/null && cd flow && make DESIGN_CONFIG=/aegis/asic/p5_9/config.mk WORK_HOME=/work ${*:-finish}"
