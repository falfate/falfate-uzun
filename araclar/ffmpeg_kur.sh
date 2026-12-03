#!/usr/bin/env bash
# Statik FFmpeg (johnvansickle.com, GPL) — apt aynası bazen 10 dk sürüyor. Önbellek: ~/.cache/ffmpeg-static
set -euo pipefail
D="$HOME/.cache/ffmpeg-static"
if [ ! -x "$D/ffmpeg" ]; then
  mkdir -p "$D"
  curl -sSfL --retry 3 --connect-timeout 20 https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz -o /tmp/ff.tar.xz
  tar -xJf /tmp/ff.tar.xz -C /tmp
  cp /tmp/ffmpeg-*-amd64-static/ffmpeg /tmp/ffmpeg-*-amd64-static/ffprobe "$D/"
fi
echo "$D" >> "$GITHUB_PATH"
"$D/ffmpeg" -version | head -1
