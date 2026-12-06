#!/bin/bash
# disk_guard.sh [min_gb]: exit 1 with a message when free space on $HOME is below min_gb (default 20).
# Run before any cargo build, test or worker dispatch. A full disk kills the Hermes gateway (SIGTERM, 2026-12-05).
min=${1:-20}
free=$(df -g "$HOME" | awk 'NR==2 {print $4}')
if [ "$free" -lt "$min" ]; then
  echo "DISK LOW: ${free} GB free, need ${min} GB. Run cleanup_merged.sh, then retry." >&2
  exit 1
fi
echo "disk ok: ${free} GB free"
