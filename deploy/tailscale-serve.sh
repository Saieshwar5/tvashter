#!/usr/bin/env bash
# Zero-port-forwarding private HTTPS tunnel for Tvashter over Tailscale.
# Lets remote AI Org agents on your tailnet reach https://<machine>.ts.net/mcp
# without opening any public firewall ports.
set -euo pipefail

PORT="${TVASHTER_PORT:-7860}"

if ! command -v tailscale >/dev/null 2>&1; then
  echo "Error: tailscale CLI not found. Install from https://tailscale.com/download/linux" >&2
  exit 1
fi

echo "Publishing local Tvashter daemon (127.0.0.1:${PORT}) over private Tailscale HTTPS..."
tailscale serve --bg "http://127.0.0.1:${PORT}"
tailscale serve status
echo "Remote AI Org MCP endpoint is now live at your Tailscale HTTPS hostname + /mcp"
