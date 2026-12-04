#!/usr/bin/env bash
# Installs all 4 harnesses ONCE into the docker volume `b1-tools` (mounted read-only at /opt/tools in every task container).
# The install itself is install_tools.sh, run as root in a debian container. Then the egress network is set up.
set -euo pipefail
cd "$(dirname "$0")"
NODE_VERSION=${NODE_VERSION:-22.20.0}
OPENCODE_PKG=${OPENCODE_PKG:-@opencode/cli@2.4.3}
export NODE_VERSION OPENCODE_PKG
docker volume create b1-tools >/dev/null
docker run --rm --platform linux/amd64 -v b1-tools:/opt/tools -v "$PWD/install_tools.sh:/install_tools.sh:ro" \
  -e NODE_VERSION -e OPENCODE_PKG -e B1_HARNESSES="${B1_HARNESSES:-claude opencode aider mini}" debian:bookworm-slim bash /install_tools.sh
./setup_network.sh
