# Roadmap

## 1. Mac mini

- [x] Set up the Mini with Ansible, and require zero changes on a second run.
- [x] Pass CI with real Homebrew on a hosted Mac.
- [x] Deploy after each merge to `main` over Tailscale, and reject outdated commits.
- [x] Pin each model by revision, size and SHA-256.
- [x] Serve the models with `llama-server` inside the tailnet.
- [x] Offer the models of both machines in one chat page.
- [ ] Back up the chats.
- [ ] Measure memory use under load, and check recovery after a restart.
- [ ] Confirm that a device without access is refused.

## 2. Monitoring

- [x] Chart GPU, power, CPU, memory, disk and network use of the Mini.
- [x] Chart tokens, speed and requests of each model.
- [x] Show the PC in the Mini's Grafana.
- [ ] Remove node_exporter from the Mini once mactop exports free disk space and uptime.

## 3. PC

The [PC plan](pc-plan.md) has the details.

- [x] Give each machine its own playbook, settings and models.
- [x] Serve gpt-oss-20b with vLLM.
- [x] Deploy to the PC after each merge to `main`.

## 4. Later

- [ ] Compare the speed of both engines and both machines with 1, 4 and 16 requests at once.
- [ ] Add an API in front of the models with OpenTelemetry traces, without prompts or answers.
- [ ] Serve a model on Kubernetes with a GPU.
- [ ] Fine-tune a small model.
- [ ] Shorten CI.
- [ ] Document key rotation and recovery on a fresh Mini.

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
