#!/usr/bin/env bash
# Installs all 4 harnesses ONCE into the docker volume `b1-tools` (mounted read-only at /opt/tools in every task container).
# Node and Python are self-contained in the volume, so they do not touch the task's own Python environment.
set -euo pipefail
NODE_VERSION=${NODE_VERSION:-22.20.0}
OPENCODE_PKG=${OPENCODE_PKG:-@opencode/cli}   # v2; run.py writes a v2 permissions config (old v1 package: opencode-ai)
export NODE_VERSION OPENCODE_PKG
docker volume create b1-tools >/dev/null
docker run --rm --platform linux/amd64 -v b1-tools:/opt/tools -e NODE_VERSION -e OPENCODE_PKG debian:bookworm-slim bash -euo pipefail -c '
  apt-get update -qq && apt-get install -y -qq curl ca-certificates xz-utils git >/dev/null
  T=/opt/tools; mkdir -p $T/bin
  # Node + npm harnesses
  curl -fsSL https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz | tar -xJ -C $T
  mv $T/node-v$NODE_VERSION-linux-x64 $T/node
  export PATH=$T/node/bin:$T/npm/bin:$T/bin:$PATH
  npm install -g --prefix $T/npm --loglevel=error @anthropic-ai/claude-code "$OPENCODE_PKG"
  # Python harnesses via uv, with their own standalone Python 3.12
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=$T/bin UV_NO_MODIFY_PATH=1 sh >/dev/null
  export UV_PYTHON_INSTALL_DIR=$T/python UV_TOOL_DIR=$T/uv-tools UV_TOOL_BIN_DIR=$T/bin
  uv tool install -q --python 3.12 aider-chat
  uv tool install -q --python 3.12 mini-swe-agent
  # ripgrep on PATH: OpenCode otherwise downloads it on first use, which fails behind the egress proxy
  curl -fsSL https://github.com/BurntSushi/ripgrep/releases/download/14.1.1/ripgrep-14.1.1-x86_64-unknown-linux-musl.tar.gz | tar -xz -C /tmp
  cp /tmp/ripgrep-14.1.1-x86_64-unknown-linux-musl/rg $T/bin/rg
  echo "--- versions"; claude --version; opencode --version; aider --version; rg --version | head -1; mini --help | head -1 || true
'
"$(dirname "$0")/setup_network.sh"
