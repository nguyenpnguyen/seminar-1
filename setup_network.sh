#!/usr/bin/env bash
# Creates the isolated network for agent runs. Task containers join `b1-internal`, which has no route to the
# internet. Their only way out is the `b1-proxy` container, which allows HTTPS to the hosts in proxy/filter:
# openrouter.ai (the model API) and models.opencode.ai (OpenCode's model catalog). Everything else, including
# GitHub and PyPI, is refused, so an agent cannot download the upstream fix.
# Safe to re-run: it rebuilds the proxy image and restarts the proxy.
set -euo pipefail
cd "$(dirname "$0")"
docker network inspect b1-internal >/dev/null 2>&1 || docker network create --internal b1-internal >/dev/null
docker build -q -t b1-proxy proxy >/dev/null
docker rm -f b1-proxy >/dev/null 2>&1 || true
docker run -d --name b1-proxy --restart unless-stopped b1-proxy >/dev/null
docker network connect b1-internal b1-proxy
echo "b1-proxy is running; allowed hosts:"; sed 's/^/  /' proxy/filter
