#!/usr/bin/env bash
# Installs the harnesses into /opt/tools. Run as root on a Debian/Ubuntu host (setup_tools.sh runs it in a debian
# container, kaggle/setup.sh runs it directly). Harnesses: env B1_HARNESSES (default "claude opencode aider mini").
# Node and Python are self-contained under /opt/tools, so they do not touch the task's own Python environment.
set -euo pipefail
NODE_VERSION=${NODE_VERSION:-22.20.0}
OPENCODE_PKG=${OPENCODE_PKG:-@opencode/cli}   # v2; run.py writes a v2 permissions config (old v1 package: opencode-ai)
H=" ${B1_HARNESSES:-claude opencode aider mini} "
has() { [[ "$H" == *" $1 "* ]]; }
apt-get update -qq && apt-get install -y -qq curl ca-certificates xz-utils git >/dev/null
T=/opt/tools; mkdir -p $T/bin
# Node + npm harnesses
if has claude || has opencode; then
  [ -x $T/node/bin/node ] || { curl -fsSL https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz | tar -xJ -C $T
    rm -rf $T/node; mv $T/node-v$NODE_VERSION-linux-x64 $T/node; }
  export PATH=$T/node/bin:$T/npm/bin:$T/bin:$PATH
  pkgs=(); has claude && pkgs+=(@anthropic-ai/claude-code); has opencode && pkgs+=("$OPENCODE_PKG")
  npm install -g --prefix $T/npm --loglevel=error "${pkgs[@]}"
fi
export PATH=$T/node/bin:$T/npm/bin:$T/bin:$PATH
# Python harnesses via uv, with their own standalone Python 3.12
[ -x $T/bin/uv ] || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=$T/bin UV_NO_MODIFY_PATH=1 sh >/dev/null
export UV_PYTHON_INSTALL_DIR=$T/python UV_TOOL_DIR=$T/uv-tools UV_TOOL_BIN_DIR=$T/bin
has aider && uv tool install -q --python 3.12 aider-chat
has mini && uv tool install -q --python 3.12 mini-swe-agent
# ripgrep on PATH: OpenCode otherwise downloads it on first use, which fails behind the egress proxy
if [ ! -x $T/bin/rg ]; then
  curl -fsSL https://github.com/BurntSushi/ripgrep/releases/download/14.1.1/ripgrep-14.1.1-x86_64-unknown-linux-musl.tar.gz | tar -xz -C /tmp
  cp /tmp/ripgrep-14.1.1-x86_64-unknown-linux-musl/rg $T/bin/rg
fi
echo "--- versions"; rg --version | head -1
has claude && claude --version; has opencode && opencode --version; has aider && aider --version; has mini && { mini --help | head -1 || true; }
exit 0
