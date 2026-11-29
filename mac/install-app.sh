#!/bin/bash
# Creates the "Xbox Bridge" app in /Applications, pointing at this folder.
# Run it again if you move the project folder.
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
TMP="$(mktemp -t xboxbridge).applescript"
sed "s|__RUN_SH_PATH__|$DIR/run.sh|" "Xbox Bridge.applescript" > "$TMP"
osacompile -o "/Applications/Xbox Bridge.app" "$TMP"
rm -f "$TMP"
echo "Done! Open \"Xbox Bridge\" from Launchpad or Spotlight."
