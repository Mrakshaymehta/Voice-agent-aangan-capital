#!/usr/bin/env bash
# Start the Aangan Capital LAP voice agent + dashboard.
set -e
cd "$(dirname "$0")"
echo "Starting server at http://localhost:8000"
echo "Dashboard: http://localhost:8000/dashboard"
echo "Press Ctrl+C to stop."
python3 -m uvicorn app.main:app --reload --port 8000
