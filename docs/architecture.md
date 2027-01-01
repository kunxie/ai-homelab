# Architecture

## Overview

One repository manages two machines. Each has its own playbook, settings and models, and they
share only the code that is the same on both. This page describes the Mac mini. The
[PC plan](pc-plan.md) describes the PC, which runs vLLM in Docker instead.

## Host setup

The bootstrap runs locally on native arm64 macOS. Homebrew installs the
tools needed to run Ansible. The inventory explicitly targets localhost
with a local connection and the playbook's Python interpreter. No SSH
server, remote runner or administrator account is required.

The bootstrap role creates a per-user tree in Library/Application Support.
The root and each directory use mode 0700. Keep configuration in `config/`,
weights in `models/`, service logs in `logs/` and deployment bundles in
`releases/`. Keeping these outside Git lets a checkout move without moving
weights or losing host state. The role manages permissions and preserves
file contents. Installed tool versions are reported, not pinned.

GitHub-hosted macOS CI checks pull requests and pushes to main with
read-only repository access. Only the separate deployment jobs use restricted SSH credentials, one for each machine.
A repository variable turns deployment on or off for each machine.

## Read-only Git access

On the Mini, run `./scripts/deploy-key.sh prepare` in the checkout.
Register its public output under GitHub repository Settings → Deploy keys.
Leave write access disabled. Run `./scripts/deploy-key.sh connect` to
verify access, switch this checkout to SSH and fetch. Neither command
changes the checked-out revision. Use a separate key for each host.

The unencrypted private key lives under ~/.ssh with mode 0600 for unattended
fetches. Revoke it in GitHub when retiring a host or if it may be exposed.
The pinned GitHub host key must be verified against GitHub's published
fingerprints before accepting any rotation.

## Push-based deployment

After the tests pass on a push to main, a Linux runner joins
Tailscale through OIDC and requests deployment of the tested commit to each machine it affects.
Pull requests and manual runs skip deployment. See the [runbook](deployment.md).

The Mini accepts one forced SSH command. It fetches main with the separate
read-only Git key, rejects stale requests, stages a release outside the
checkout, runs the unprivileged site playbook and verifies the host before
switching the current symlink. No polling service or release API is required.
A failed check preserves the previous symlink. It cannot reverse changes
Ansible already made. To roll back, merge a revert. Power management stays manual.

## Host monitoring

mactop, node_exporter, Prometheus and Grafana run as LaunchAgents and listen on
loopback only. Tailscale Serve shares Grafana inside the tailnet.
Prometheus also collects the PC's metrics over the tailnet, so one Grafana shows both machines.
Configuration lives in `config/monitoring/` and history in
`monitoring/`. See the [guide](monitoring.md).

## Model serving

llama-server runs natively for Metal acceleration, as a LaunchAgent that listens
on loopback only. Its router mode serves each folder in `models/` as one model.
Open WebUI offers these models and the PC's in one [chat page](chat-page.md).
Tailscale Serve shares the chat page on port 443, llama-server on 8444 and Grafana on 8443, so tailnet access
rules decide who can connect. See the [guide](model-server.md).

Prometheus and Grafana chart the speed, tokens and requests of each model.
Exclude prompts, responses and credentials from logs and metric labels.
