#!/bin/sh
# Kopiert custom_components aus einem geklonten Repo nach /config/custom_components.
# Nutzung auf dem HA-Host:
#   REPO_DIR=/config/git/homeassistant ./sync-custom-components.sh

set -e

REPO_DIR="${REPO_DIR:-/config/git/homeassistant}"
TARGET="${TARGET:-/config/custom_components}"

if [ ! -d "$REPO_DIR/custom_components" ]; then
  echo "Fehler: $REPO_DIR/custom_components nicht gefunden" >&2
  exit 1
fi

mkdir -p "$TARGET"
for dir in "$REPO_DIR"/custom_components/*/; do
  name="$(basename "$dir")"
  echo "Sync $name -> $TARGET/$name"
  rm -rf "$TARGET/$name"
  cp -a "$dir" "$TARGET/$name"
done

echo "Fertig. Bitte Home Assistant neu starten."