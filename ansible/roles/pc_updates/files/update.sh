#!/bin/bash
# Apply the newest commit released for the PC. A systemd timer runs this.
set -euo pipefail
root=$1 url=$2 branch=$3
repo=$root/repo

[[ -d $repo ]] || git clone --quiet --no-checkout --single-branch --branch "$branch" "$url" "$repo"
git -C "$repo" fetch --quiet origin "$branch"
new=$(git -C "$repo" rev-parse FETCH_HEAD)
applied=''
if [[ -f $root/applied ]]; then applied=$(<"$root/applied"); fi

if [[ $new == "$applied" ]]; then
  # A finished download needs one more run to be verified and served.
  if [[ -z $(find "$root/model-jobs" -name '*.json' 2>/dev/null) ]]; then exit 0; fi
  if pgrep -f "$root/models/.hf-staging/" >/dev/null; then exit 0; fi
fi

echo "Applying $new"
git -C "$repo" checkout --quiet --force --detach "$new"
"$repo/scripts/pc.sh"
# Written only after success, so a failed update is tried again.
echo "$new" > "$root/applied"
