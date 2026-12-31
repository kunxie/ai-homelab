#!/bin/bash
# Run the real playbook with a temporary home and a simulated Homebrew.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Monitoring starts real services. tests/monitoring.py covers it instead.
mkdir "$tmp/repo"
cp -R ansible scripts "$tmp/repo/"
cd "$tmp/repo"
sed -i '' 's/^monitoring_enabled: true$/monitoring_enabled: false/' ansible/inventory/host_vars/localhost.yml
export HOME="$tmp/home" ANSIBLE_HOME="$tmp/ansible" PATH="$tmp/bin:$PATH"
export ANSIBLE_NOCOLOR=1
mkdir -p "$HOME/Library/Application Support" "$tmp/bin"
cat > "$tmp/bin/brew" <<'STUB'
#!/bin/bash
set -eu
case "$*" in
  --prefix) dirname "$(dirname "$0")" ;;
  'list --formula -1') if [[ -f $HOME/packages ]]; then cat "$HOME/packages"; fi ;;
  'install git gh ansible')
    echo install >> "$HOME/actions"
    printf '%s\n' git gh ansible > "$HOME/packages" ;;
  'install --formula llama.cpp')
    echo llama.cpp >> "$HOME/packages"
    printf '#!/bin/bash\n[[ $1 == --version ]]\n' > "$HOME/../bin/llama-server"
    chmod +x "$HOME/../bin/llama-server" ;;
  *) exit 2 ;;
esac
STUB
chmod +x "$tmp/bin/brew"
root="$HOME/Library/Application Support/macmini-ai-server"
ansible-playbook -i ansible/inventory/localhost.yml ansible/site.yml --syntax-check
ansible-playbook -i ansible/inventory/localhost.yml ansible/power.yml --syntax-check
if scripts/bootstrap.sh --unknown; then exit 1; fi
scripts/bootstrap.sh --check
[[ ! -e $HOME/actions && ! -e $root ]]
runtime=(ansible-playbook -i ansible/inventory/localhost.yml ansible/site.yml)
"${runtime[@]}" --check
[[ ! -e $tmp/bin/llama-server ]]
scripts/bootstrap.sh
[[ -x $tmp/bin/llama-server ]]
scripts/bootstrap.sh | tee "$tmp/recap"
grep -Eq 'localhost .*changed=0[[:space:]]' "$tmp/recap"
[[ $(cat "$HOME/actions") == install ]]
echo keep > "$root/config/test"
chmod 755 "$root/config"
if scripts/verify.sh >/dev/null; then exit 1; fi
scripts/bootstrap.sh --check
[[ $(stat -f '%Lp' "$root/config") == 755 ]]
scripts/bootstrap.sh
[[ $(cat "$root/config/test") == keep ]]
[[ $(grep -Fxc llama.cpp "$HOME/packages") == 1 ]]
echo 'Bootstrap tests passed.'
