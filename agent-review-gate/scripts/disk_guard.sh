#!/bin/bash
# disk_guard.sh [min_gb] [path]: exit 1 when free space on path (default $HOME) is below min_gb (default 20).
# Portable: df -Pk (POSIX, 1K blocks) works on macOS and Linux. A value that is not a number fails the check.
# Run before any cargo build, test or worker dispatch. A full disk kills the Hermes gateway (SIGTERM, 2026-12-05).
min=${1:-20}
path=${2:-$HOME}
kib=$(df -Pk "$path" 2>/dev/null | awk 'NR==2 {print $4}')
case "$kib" in
  '' | *[!0-9]*)
    echo "DISK UNKNOWN: cannot read free space on $path (df -Pk gave no number)" >&2
    exit 1
    ;;
esac
free=$((kib / 1048576))
if [ "$free" -lt "$min" ]; then
  echo "DISK LOW: ${free} GB free, need ${min} GB. Run cleanup_merged.sh, then retry." >&2
  exit 1
fi
echo "disk ok: ${free} GB free"
