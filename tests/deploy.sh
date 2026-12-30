#!/bin/bash
# Exercise the actual forced command against a disposable local Git remote.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" ANSIBLE_HOME="$tmp/ansible" GIT_CONFIG_NOSYSTEM=1
root="$HOME/Library/Application Support/macmini-ai-server"
src="$tmp/source"
mkdir -p "$root/releases"
git init -q --object-format=sha256 -b main "$src"
cp -R scripts ansible "$src/"
# Keep the release switch tests independent of real Homebrew.
printf 'llama_runtime_enabled: false\n' > "$src/ansible/inventory/host_vars/localhost.yml"
commit() {
  git -C "$src" add .
  git -C "$src" -c user.name=CI -c user.email=ci@example.invalid commit -qm test
  git -C "$src" rev-parse HEAD
}
deploy() {
  SSH_ORIGINAL_COMMAND="deploy $1" scripts/deploy.sh
}
first=$(commit)
git clone -q "$src" "$HOME/macmini-ai-server"
if deploy "$first; id"; then exit 1; fi
deploy "$first"
deploy "$first"
[[ $(readlink "$root/current") == "releases/$first" ]]
printf '#!/bin/bash\nexit 1\n' > "$src/scripts/verify.sh"
bad=$(commit)
if deploy "$first"; then exit 1; fi
if deploy "$bad"; then exit 1; fi
[[ $(readlink "$root/current") == "releases/$first" ]]
cp scripts/verify.sh "$src/scripts/"
next=$(commit)
deploy "$next"
[[ $(readlink "$root/current") == "releases/$next" ]]
echo 'Deployment tests passed.'
