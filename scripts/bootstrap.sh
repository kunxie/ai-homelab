#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

case "$#:${1:-}" in
  0:) preview=false ;;
  1:--check) preview=true ;;
  *) echo 'Usage: scripts/bootstrap.sh [--check]' >&2; exit 2 ;;
esac

if [[ $(uname -s) != Darwin || $(uname -m) != arm64 || $EUID == 0 ]]; then
  echo 'Use a native Apple Silicon macOS terminal as a regular user.' >&2
  exit 1
fi
if ! command -v brew >/dev/null; then
  export PATH="/opt/homebrew/bin:$PATH"
fi
if ! command -v brew >/dev/null; then
  echo 'Install Homebrew first (https://brew.sh/).' >&2
  exit 1
fi
prefix=$(brew --prefix)
export PATH="$prefix/bin:$PATH"
scripts/inventory.sh

installed=$(brew list --formula -1)
missing=()
for package in git gh ansible; do
  if ! grep -Fxq "$package" <<< "$installed"; then
    missing+=("$package")
  fi
done
if (( ${#missing[@]} )); then
  echo "Missing Homebrew packages: ${missing[*]}"
  if "$preview"; then
    echo 'Preview stops before Ansible until prerequisites are installed.'
    exit 0
  fi
  brew install "${missing[@]}"
fi

playbook=(ansible-playbook -i ansible/inventory/macmini.yml ansible/macmini.yml)
if "$preview"; then
  "${playbook[@]}" --check
else
  "${playbook[@]}"
  scripts/verify.sh
fi
