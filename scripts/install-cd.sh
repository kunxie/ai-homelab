#!/bin/bash
# Run from a reviewed checkout on the admin Mac after configuring OIDC.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
repo=kunxie/macmini-ai-server
host=${1:?Usage: scripts/install-cd.sh SSH_ALIAS}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes)
if gh secret list -R "$repo" --json name --jq '.[].name' > "$tmp/names"; then
  if grep -qx MINI_DEPLOY_KEY "$tmp/names"; then
    echo 'Existing deployment secret. Remove the old key and secret before rotating.' >&2
    exit 1
  fi
else
  exit 1
fi
ssh-keygen -q -t ed25519 -N '' -C macmini-cd -f "$tmp/key"
# Trust the existing administrator SSH connection for initial host key distribution.
ssh "${ssh_opts[@]}" "$host" 'head -n 1 /etc/ssh/ssh_host_ed25519_key.pub' > "$tmp/host.pub"
ssh-keygen -lf "$tmp/host.pub"
user=$(ssh "${ssh_opts[@]}" "$host" whoami)
name=$(ssh -G "$host" | awk '$1=="hostname" {print $2}')
gh variable set MINI_HOST_KEY -R "$repo" < "$tmp/host.pub"
gh variable set MINI_HOST -R "$repo" --body "$name"
gh variable set MINI_USER -R "$repo" --body "$user"
ssh "${ssh_opts[@]}" "$host" 'set -eu
  umask 077
  mkdir -p "$HOME/.ssh"
  file="$HOME/.ssh/authorized_keys"
  if grep -q " macmini-cd$" "$file"; then echo "Key already installed" >&2; exit 1; fi
  cat > "$HOME/.ssh/macmini-deploy.new"
  chmod 700 "$HOME/.ssh/macmini-deploy.new"
  mv "$HOME/.ssh/macmini-deploy.new" "$HOME/.ssh/macmini-deploy"
' < scripts/deploy.sh
# The remote login shell expands HOME when sshd runs this forced command.
# shellcheck disable=SC2016
printf 'restrict,command="%s" %s\n' '$HOME/.ssh/macmini-deploy' "$(cat "$tmp/key.pub")" |
  ssh "${ssh_opts[@]}" "$host" 'printf "\n" >> ~/.ssh/authorized_keys && cat >> ~/.ssh/authorized_keys'
# Only the fixed command should run. An ordinary shell would return success.
status=0
ssh -T "${ssh_opts[@]}" -F /dev/null -i "$tmp/key" -o IdentityAgent=none -o IdentitiesOnly=yes \
  -o UserKnownHostsFile="$HOME/.ssh/known_hosts" "$user@$name" true || status=$?
[[ $status == 2 ]] || { echo 'Forced command verification failed.' >&2; exit 1; }
gh secret set MINI_DEPLOY_KEY -R "$repo" < "$tmp/key"
echo 'Restricted key installed. Deployment enablement is separate.'
