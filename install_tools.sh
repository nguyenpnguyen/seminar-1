#!/usr/bin/env bash
# Installs the harnesses into /opt/tools. Run as root on a Debian/Ubuntu host (setup_tools.sh runs it in a debian
# container, kaggle/setup.sh runs it directly). Harnesses: env B1_HARNESSES (default "claude opencode aider mini").
# Node and Python are self-contained under /opt/tools, so they do not touch the task's own Python environment.
set -euo pipefail
NODE_VERSION=${NODE_VERSION:-22.20.0}
CLAUDE_VERSION=${CLAUDE_VERSION:-2.1.333}      # preregistered versions
MINI_VERSION=${MINI_VERSION:-2.4.6}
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
  pkgs=(); has claude && pkgs+=("@anthropic-ai/claude-code@$CLAUDE_VERSION"); has opencode && pkgs+=("$OPENCODE_PKG")
  npm install -g --prefix $T/npm --loglevel=error "${pkgs[@]}"
fi
export PATH=$T/node/bin:$T/npm/bin:$T/bin:$PATH
# Python harnesses via uv, with their own standalone Python 3.12
[ -x $T/bin/uv ] || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=$T/bin UV_NO_MODIFY_PATH=1 sh >/dev/null
# only-managed: a host Python (e.g. Kaggle 3.12) would put a shebang outside /opt/tools into the tool venv
export UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_INSTALL_DIR=$T/python UV_TOOL_DIR=$T/uv-tools UV_TOOL_BIN_DIR=$T/bin
has aider && uv tool install -q --python 3.12 aider-chat
has mini && uv tool install -q --python 3.12 "mini-swe-agent==$MINI_VERSION"
# ripgrep on PATH: OpenCode otherwise downloads it on first use, which fails behind the egress proxy
if [ ! -x $T/bin/rg ]; then
  curl -fsSL https://github.com/BurntSushi/ripgrep/releases/download/14.1.1/ripgrep-14.1.1-x86_64-unknown-linux-musl.tar.gz | tar -xz -C /tmp
  cp /tmp/ripgrep-14.1.1-x86_64-unknown-linux-musl/rg $T/bin/rg
fi
echo "--- versions"; rg --version | head -1
# Every requested harness must be on PATH and its script interpreter must live under /opt/tools (it must exist in the task rootfs).
fail=0
check() {  # harness binary
  has "$1" || return 0
  local name=$2 bin f sb interp rest
  bin=$(command -v "$name") || { echo "MISSING: $name"; fail=1; return; }
  f=$(readlink -f "$bin")
  if [ "$(head -c 2 "$f")" = '#!' ]; then  # script: its interpreter must be inside /opt/tools
    read -r interp rest < <(head -1 "$f" | cut -c3-)
    [[ "$interp" == */env ]] && interp=$(command -v "${rest%% *}" || true)
    [[ "$(readlink -f "$interp" 2>/dev/null)" == $T/* || "$interp" == $T/* ]] || { echo "BAD SHEBANG: $name -> '$interp'"; fail=1; return; }
  fi
  echo "ok: $name ($bin)"
}
check claude claude; check opencode opencode; check aider aider; check mini mini
has claude && claude --version; has opencode && opencode --version; has aider && aider --version; has mini && { mini --help | head -1 || true; }
[ "$fail" = 0 ]
