#!/bin/bash
# The PC's side of a deployment. scripts/install-cd.sh installs a reviewed copy
# outside the checkout as an SSH forced command.
set -euo pipefail
umask 077
export GIT_TERMINAL_PROMPT=0
root=$HOME/.local/share/ai-homelab
repo=$root/repo
url=https://github.com/kunxie/ai-homelab.git

# Accept exactly one SHA-256 commit ID. Never evaluate client input.
if [[ ! ${SSH_ORIGINAL_COMMAND:-} =~ ^deploy\ ([0-9a-f]{64})$ ]]; then
  echo 'Expected deploy followed by one SHA-256 commit ID.' >&2
  exit 2
fi
sha=${BASH_REMATCH[1]}
mkdir -p "$root"
exec 8> "$root/deploy.lock"
if ! flock --nonblock 8; then
  echo 'Another deployment is running.' >&2
  exit 1
fi
[[ -d $repo ]] || git clone --quiet --no-checkout "$url" "$repo"
git -C "$repo" fetch --quiet --no-tags origin main
if [[ $(git -C "$repo" rev-parse FETCH_HEAD) != "$sha" ]]; then
  echo 'Rejected stale or unmerged commit.' >&2
  exit 1
fi
git -C "$repo" checkout --quiet --force --detach "$sha"
# The playbook checks every service it starts. Background downloads must not keep the lock.
"$repo/scripts/pc.sh" 8>&-
echo "Verified deployment $sha"
