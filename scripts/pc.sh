#!/bin/bash
# Set up the PC. Run in Ubuntu on WSL2, as your normal user. It needs no sudo.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
uv_version=0.14.0
ansible_version=15.1.0

case "$#:${1:-}" in
  0:) options=() ;;
  1:--check) options=(--check) ;;
  *) echo 'Usage: scripts/pc.sh [--check]' >&2; exit 2 ;;
esac
if [[ $(uname -r) != *[Mm]icrosoft* || $EUID == 0 ]]; then
  echo 'Use Ubuntu on WSL2 as a regular user.' >&2
  exit 1
fi
mkdir -p "$HOME/.local/share/ai-homelab"
exec 9> "$HOME/.local/share/ai-homelab/setup.lock"
if ! flock --nonblock 9; then
  echo 'Another setup is already running.' >&2
  exit 75
fi
if [[ ! -x $HOME/.local/bin/uv ]]; then
  curl -fsSL "https://astral.sh/uv/$uv_version/install.sh" | env UV_NO_MODIFY_PATH=1 sh
fi
if ! command -v ansible-playbook >/dev/null; then
  uv tool install --with-executables-from ansible-core "ansible==$ansible_version"
fi
ansible-playbook -i ansible/inventory/pc.yml ansible/pc.yml ${options[@]+"${options[@]}"} 9>&-
