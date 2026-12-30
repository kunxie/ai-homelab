#!/bin/bash
# Run in the Mini's checkout, never on a developer checkout.
set -euo pipefail
umask 077
repo=kunxie/macmini-ai-server
url="git@github.com:$repo.git"
key="$HOME/.ssh/macmini-ai-server-deploy"
hosts="$key.known_hosts"
ssh_cmd='ssh -F /dev/null -i ~/.ssh/macmini-ai-server-deploy -o IdentityAgent=none -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=~/.ssh/macmini-ai-server-deploy.known_hosts -o GlobalKnownHostsFile=/dev/null'
case "$(git remote get-url origin)" in
  "https://github.com/$repo.git"|"$url") ;;
  *) echo 'Unexpected origin. Run inside the server checkout.' >&2; exit 1 ;;
esac
case "${1:-}" in
  prepare)
    mkdir -p "$HOME/.ssh"
    if [[ ! -e $key && ! -e $key.pub ]]; then
      ssh-keygen -q -t ed25519 -N '' -C macmini-ai-server-deploy -f "$key"
    fi
    [[ -f $key && -f $key.pub ]] || { echo 'Incomplete key pair.' >&2; exit 1; }
    # https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
    printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$hosts"
    cat "$key.pub"
    ;;
  connect)
    current=$(git config --local --get core.sshCommand || true)
    if [[ -n $current && $current != "$ssh_cmd" ]]; then
      echo 'Refusing to replace an existing SSH command.' >&2
      exit 1
    fi
    git -c core.sshCommand="$ssh_cmd" ls-remote --exit-code "$url" refs/heads/main
    git config --local core.sshCommand "$ssh_cmd"
    git remote set-url origin "$url"
    git fetch origin
    ;;
  *) echo 'Usage: scripts/deploy-key.sh prepare|connect' >&2; exit 2 ;;
esac
