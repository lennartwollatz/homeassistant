#!/bin/bash
# Prüft Symlink und Python-Syntax von flight_inbox auf dem HA-Host.
#   sudo bash /home/homeassistant/.homeassistant/git/homeassistant/scripts/verify-flight-inbox-on-ha.sh

set -euo pipefail

HA_CONFIG="${HA_CONFIG:-/home/homeassistant/.homeassistant}"
COMP="$HA_CONFIG/custom_components/flight_inbox"

echo "=== Pfad ==="
readlink -f "$COMP" || ls -la "$COMP"

echo "=== Version ==="
grep '"version"' "$COMP/manifest.json"

echo "=== Syntaxcheck ==="
python3 -m py_compile "$COMP/config_flow.py" "$COMP/__init__.py"
echo "OK"