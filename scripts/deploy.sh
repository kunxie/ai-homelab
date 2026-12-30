#!/bin/bash
# Install a reviewed copy outside the checkout as an SSH forced command.
set -euo pipefail
umask 077
export PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin
export GIT_TERMINAL_PROMPT=0
root="$HOME/Library/Application Support/macmini-ai-server"
repo="$HOME/macmini-ai-server"

# Accept exactly one SHA-256 commit ID. Never evaluate client input.
if [[ ! ${SSH_ORIGINAL_COMMAND:-} =~ ^deploy\ ([0-9a-f]{64})$ ]]; then
  echo 'Expected deploy followed by one SHA-256 commit ID.' >&2
  exit 2
fi
sha=${BASH_REMATCH[1]}
cd "$root"
mkdir .deploy-lock || { echo 'Deployment locked.' >&2; exit 1; }
stage=''
cleanup() {
  if [[ -n $stage ]]; then rm -rf "$stage"; fi
  rm -f .deploy-lock/next
  rmdir .deploy-lock
}
trap cleanup EXIT
git -C "$repo" fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
if [[ $(git -C "$repo" rev-parse refs/remotes/origin/main) != "$sha" ]]; then
  echo 'Rejected stale or unmerged commit.' >&2
  exit 1
fi

# Keep the active version intact until all checks pass.
target="releases/$sha"
if [[ ! -d $target ]]; then
  stage=$(mktemp -d "$root/releases/.stage.XXXXXXXX")
  git -C "$repo" archive "$sha" | tar -xf - -C "$stage"
  mv "$stage" "$target"
  stage=''
fi
(
  cd "$target"
  ansible-playbook -i ansible/inventory/localhost.yml ansible/site.yml
  ./scripts/verify.sh
)
if [[ $(readlink current || true) != "$target" ]]; then
  ln -s "$target" .deploy-lock/next
  # macOS -h replaces the link itself even when it points to a directory.
  mv -fh .deploy-lock/next current
fi
echo "Verified deployment $sha"
