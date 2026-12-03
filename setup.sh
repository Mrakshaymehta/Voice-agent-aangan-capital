#!/usr/bin/env bash
# Install Python dependencies for the Aangan Capital LAP voice agent.
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
echo "Setup complete."
