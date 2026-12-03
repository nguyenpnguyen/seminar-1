#!/usr/bin/env bash
# One-time setup on a Kaggle (Ubuntu, root, no docker) machine. Safe to re-run.
# Installs proot, crane, the harnesses in /opt/tools, the egress allowlist proxy (127.0.0.1:8888) and the grader venv.
set -euo pipefail
cd "$(dirname "$0")/.."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq proot tinyproxy git curl xz-utils ca-certificates >/dev/null

CRANE_VERSION=v0.20.2
command -v crane >/dev/null || curl -fsSL "https://github.com/google/go-containerregistry/releases/download/$CRANE_VERSION/go-containerregistry_Linux_x86_64.tar.gz" \
  | tar -xz -C /usr/local/bin crane

B1_HARNESSES=${B1_HARNESSES:-claude mini} bash install_tools.sh

# Egress proxy: same config and allowlist as the docker setup, but listening on localhost only (no systemd here).
mkdir -p /etc/tinyproxy /var/log/tinyproxy /var/run/tinyproxy
cp proxy/filter /etc/tinyproxy/filter
# FilterExtended is the older spelling of `FilterType ere`; Ubuntu's tinyproxy 1.11.0 only knows that one.
sed -e 's/^Listen .*/Listen 127.0.0.1/' -e 's/^FilterType ere/FilterExtended Yes/' proxy/tinyproxy.conf > /etc/tinyproxy/b1.conf
pkill -x tinyproxy || true; sleep 1
setsid nohup tinyproxy -d -c /etc/tinyproxy/b1.conf > /var/log/tinyproxy/b1.log 2>&1 < /dev/null &
sleep 1

# Official SWE-bench-Live grader in its own venv
[ -x /opt/grader/bin/python ] || { /opt/tools/bin/uv venv -q --python 3.12 /opt/grader &&
  /opt/tools/bin/uv pip install -q -p /opt/grader "git+https://github.com/microsoft/SWE-bench-Live@python-only"; }

echo "--- self-check"
export PATH=/opt/tools/node/bin:/opt/tools/npm/bin:/opt/tools/bin:$PATH
proot --version | head -1; crane version; tinyproxy -v
for t in claude mini; do case " ${B1_HARNESSES:-claude mini} " in *" $t "*) command -v $t || echo "MISSING $t";; esac; done
/opt/grader/bin/python -c "import swebench.harness.run_evaluation; print('grader ok')"
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 -x http://127.0.0.1:8888 "$1" || true; }
echo "proxy openrouter.ai: $(code https://openrouter.ai/api/v1/models) (want 200)"
echo "proxy github.com:    $(code https://github.com) (want 000/403, blocked)"
