#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:$PATH"
play=(ansible-playbook -i ansible/inventory/localhost.yml ansible/power.yml)
case "${1:---check}" in
  --check) "${play[@]}" --check ;;
  --apply) "${play[@]}" --ask-become-pass ;;
  *) echo 'Usage: scripts/power.sh [--check|--apply]' >&2; exit 2 ;;
esac
