#!/usr/bin/env bash
# DELIRIUM HUMAN ZOO — one-paste runner.
# The animals are the visitors, the humans are the exhibits.
# Runs 7 zoo days, one video per day, skips finished days (checkpoint).
set -u
cd "$(dirname "$0")/.."
mkdir -p output

for d in 1 2 3 4 5 6 7; do
  if [ -f "output/day_${d}.mp4" ]; then
    echo "[run] day ${d} already done, skipping"
    continue
  fi
  echo "[run] ================= DAY ${d} ================="
  python3 zoo/director.py --day "${d}" --seed 7 --seconds 90 --visitors 8 --out output \
    || echo "[warn] day ${d} failed, continuing with the rest"
done

if command -v zip >/dev/null 2>&1; then
  (cd output && zip -q -u zoo_videos.zip day_[0-9].mp4 2>/dev/null)
fi

n=$(ls output/day_[0-9].mp4 2>/dev/null | wc -l)
echo "[run] DONE: ${n}/7 day videos in $(cd output && pwd)"
echo "[run] Download output/zoo_videos.zip or individual day_N.mp4 files."
