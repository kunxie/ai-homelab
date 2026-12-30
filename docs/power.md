# Keep a Mac mini awake

Run from the repository root on the Mini, including over SSH. Save the
current settings for rollback before the first apply.

```sh
mkdir -p local
pmset -g custom > "local/power-$(date +%Y%m%d-%H%M%S).txt"
./scripts/power.sh --check
./scripts/power.sh --apply
./scripts/power.sh --check
```

Enter the Mini administrator password at the BECOME prompt in Terminal.
The final check should report changed=0. A preview counts the pending
pmset command as one changed task even when it changes multiple values.

## How the playbook works

- The inventory points at localhost, which is the computer running Ansible.
- The playbook in `ansible/power.yml` declares the desired AC settings.
  Zero disables idle system sleep. One enables restart after power loss
  and wake on an Ethernet magic packet. The display timer stays independent.
- The role in `ansible/roles/power_management/tasks/main.yml` checks the
  Mac model and AC profile. It expects English macOS command output.
- `register` saves command output. `changed_when: false` keeps read-only
  tasks out of the change count. `when` skips settings already correct.
- Only the pmset write uses `become: true`. Afterward, Ansible reads the
  saved values again and asserts that each matches the policy.

For rollback, set the three values in a local copy of the playbook to
the previously saved values and preview before applying. Keep the copy
beside the original so Ansible can find the role.

Leave power and networking connected. Test SSH again after unplugging
the display and allowing the Mini to sit idle. Automatic restart powers
the computer back on. FileVault unlock and Tailscale login can still
require local intervention after a reboot.
