#!/bin/bash
# Double-click to start PhilPlaysBass Player. Close this window to quit.
cd "$(dirname "$0")/.."
if ! python3 -c "import yt_dlp" 2>/dev/null && ! command -v yt-dlp >/dev/null; then
  echo "Installing yt-dlp (one time)..."
  python3 -m pip install --user -U yt-dlp || echo "Could not install yt-dlp automatically."
fi
python3 practice_player.py
