# Delivery milestones

## 1. Reproducible host

- [x] Run local Ansible twice in isolation and require zero changes on rerun.
- [x] Verify permission repair preserves existing files.
- [ ] Pass Bootstrap CI on GitHub with real Homebrew.
- [ ] Repeat on the M5 Pro. Record macOS, memory, free disk and workload.

## 2. Pull-based deployment

- [ ] Publish a signed test release from a passing main commit.
- [ ] Install the launchd poller and demonstrate an update without SSH.
- [ ] Reject an invalid signature and roll back a failed health check.

## 3. Private inference

- [ ] Pin llama.cpp and a model digest, quantization and context size.
- [ ] Verify local inference, restart recovery and memory use under load.
- [ ] Test access from the MacBook Air and denial from another client.

## 4. Operations

- [ ] Chart GPU, power, CPU, memory, disk and network use of the Mini in Grafana.
- [ ] Remove node_exporter once mactop exports free disk space and uptime to Prometheus.
- [ ] Chart time to first token, tokens per second, errors and memory use.
- [ ] Record deployment duration and recovery time during a failed rollout.
- [ ] Document shutdown, credential rotation and recovery on a fresh Mini.

## 5. Second server

- [ ] Add the RTX 3090 Ti PC. See the [plan](pc-plan.md).

## Future first boot on a Mac mini or Mac Studio

Use the administrator Mac as the Ansible controller for initial provisioning.
Keep initial enrollment separate from routine unprivileged CD.

1. Complete macOS account setup and approve Remote Login for the provisioning
   user. Verify the SSH host key. Use MDM for managed fleets where available.
2. Use a dedicated onboarding inventory and disable fact gathering initially.
   Ansible's [raw module](https://docs.ansible.com/ansible/latest/collections/ansible/builtin/raw_module.html)
   can check architecture and prerequisites before target Python is available.
3. Provision Command Line Tools and the signed [Homebrew installer](https://docs.brew.sh/Installation)
   for the chosen user, with explicit administrator authorization. Validate
   the installer signature and skip completed steps on repeat runs.
4. Install Python and Ansible, then use Ansible modules for package and
   service management. Keep host-specific settings in inventory. Check the
   model before applying desktop power settings. The current power role
   only accepts Mac mini hardware.
5. Enroll the new host in CI/CD with its own keys, network policy and
   deployment target. Test a second run for zero changes on both platforms.
