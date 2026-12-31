#!/bin/bash
# Write the disk space used by models and metrics for node_exporter to read.
set -euo pipefail
models=$1 metrics=$2 output=$3

# Files can disappear while du reads a folder, so allow a few attempts.
measure() {
  local result
  for _ in 1 2 3; do
    if result=$(du -k "$@"); then
      echo "$result"
      return
    fi
    sleep 1
  done
  return 1
}

total=0 downloads=0
if [[ -d $models ]]; then
  folders=$(measure -d 1 "$models")
  total=$(tail -n 1 <<< "$folders" | cut -f 1)
  downloads=$(awk -F '\t' '$2 ~ /\/\.hf-staging$/ {size = $1} END {print size + 0}' <<< "$folders")
fi
history=$(measure -s "$metrics" | cut -f 1)

# Rename a finished file, so node_exporter never reads a partial one.
trap 'rm -f "$output.$$"' EXIT
cat > "$output.$$" <<METRICS
# HELP macmini_disk_usage_bytes Disk space used by each part of the AI server.
# TYPE macmini_disk_usage_bytes gauge
macmini_disk_usage_bytes{used_by="models"} $(((total - downloads) * 1024))
macmini_disk_usage_bytes{used_by="model_downloads"} $((downloads * 1024))
macmini_disk_usage_bytes{used_by="metrics"} $((history * 1024))
METRICS
mv "$output.$$" "$output"
