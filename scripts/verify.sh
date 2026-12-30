#!/bin/bash
set -euo pipefail
export PATH="$PATH:/opt/homebrew/bin"
git --version
gh --version
ansible-playbook --version

root="$HOME/Library/Application Support/macmini-ai-server"
for dir in "$root" "$root/config" "$root/models" "$root/logs" "$root/releases"; do
  if [[ ! -d $dir || -L $dir || ! -O $dir || ! -w $dir || $(stat -f '%Lp' "$dir") != 700 ]]; then
    echo "Expected a private, writable directory owned by this user: $dir" >&2
    exit 1
  fi
done
echo 'Host bootstrap verified.'
