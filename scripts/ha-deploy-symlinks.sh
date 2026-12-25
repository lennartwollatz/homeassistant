#!/bin/bash
# Symlinks: Git-Repo custom_components → HA-Konfiguration.
# Auf dem HA-Host als root (oder mit sudo) ausführen.
#
# Einmalig:
#   sudo mkdir -p /home/homeassistant/.homeassistant/git
#   sudo -u homeassistant bash -c 'cd /home/homeassistant/.homeassistant/git && git clone https://github.com/lennartwollatz/homeassistant.git'
#
# Symlinks anlegen / erneuern:
#   sudo bash /home/homeassistant/.homeassistant/git/homeassistant/scripts/ha-deploy-symlinks.sh
#
# Update nach git push:
#   sudo -u homeassistant bash -c 'cd /home/homeassistant/.homeassistant/git/homeassistant && git pull'
#   sudo systemctl restart homeassistant

set -euo pipefail

HA_CONFIG="${HA_CONFIG:-/home/homeassistant/.homeassistant}"
REPO_DIR="${REPO_DIR:-$HA_CONFIG/git/homeassistant}"
TARGET="${TARGET:-$HA_CONFIG/custom_components}"
HA_USER="${HA_USER:-homeassistant}"

INTEGRATIONS=(denon_avr_extended smarthome_calendar flight_inbox)

if [ ! -d "$REPO_DIR/custom_components" ]; then
  echo "Fehler: $REPO_DIR/custom_components nicht gefunden. Zuerst git clone ausführen." >&2
  exit 1
fi

mkdir -p "$TARGET"

for name in "${INTEGRATIONS[@]}"; do
  src="$REPO_DIR/custom_components/$name"
  dest="$TARGET/$name"
  if [ ! -d "$src" ]; then
    echo "Überspringe $name (nicht im Repo)" >&2
    continue
  fi
  if [ -e "$dest" ] && [ ! -L "$dest" ]; then
    bak="${dest}.bak.$(date +%Y%m%d%H%M%S)"
    echo "Sichere bestehenden Ordner: $dest -> $bak"
    mv "$dest" "$bak"
  elif [ -L "$dest" ]; then
    rm -f "$dest"
  fi
  ln -sfn "$src" "$dest"
  echo "OK: $dest -> $src"
done

chown -hR "$HA_USER:$HA_USER" "$TARGET" 2>/dev/null || true
echo "Fertig. Bei manifest-Änderungen: sudo systemctl restart homeassistant"