#!/bin/bash
# Read-only host summary without serial numbers or network identifiers.
set -euo pipefail

if [[ $(uname -s) != Darwin ]]; then
  echo 'This script requires macOS.' >&2
  exit 1
fi

sw_vers
printf 'Hardware: %s\n' "$(sysctl -n hw.model)"
printf 'Processor: %s (%s)\n' "$(sysctl -n machdep.cpu.brand_string)" "$(uname -m)"
memory=$(sysctl -n hw.memsize)
printf 'Memory: %s GiB\n' "$((memory / 1073741824))"
df -h "$HOME" | awk 'NR == 2 {print "Available on home volume: " $4}'
