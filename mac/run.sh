#!/bin/bash
# Runs the controller bridge on the Mac (creates the Python environment on first run)
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Setting up the environment (first run only)..."
  python3 -m venv .venv && .venv/bin/pip install -q pyusb || exit 1
fi
if [ ! -e /opt/homebrew/lib/libusb-1.0.dylib ] && [ ! -e /usr/local/lib/libusb-1.0.dylib ]; then
  echo "Installing libusb..."; brew install libusb || exit 1
fi
exec .venv/bin/python bridge.py "$@"
