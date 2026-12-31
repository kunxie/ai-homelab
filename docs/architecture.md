# Architecture

## Current boundary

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
read-only repository access. Only the separate deployment job uses a restricted SSH credential.
Deployment is disabled until the repository owner enables it.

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

After the macOS tests pass on a push to main, a Linux runner joins
Tailscale through OIDC and requests deployment of the tested commit.
Pull requests and manual runs skip deployment. See the [runbook](deployment.md).

The Mini accepts one forced SSH command. It fetches main with the separate
read-only Git key, rejects stale requests, stages a release outside the
checkout, runs the unprivileged site playbook and verifies the host before
switching the current symlink. No polling service or release API is required.
A failed check preserves the previous symlink. It cannot reverse changes
Ansible already made. Service readiness and rollback belong to the future
inference deployment. Power management stays manual.

## Host monitoring

mactop, node_exporter, Prometheus and Grafana run as LaunchAgents and listen on
loopback only. Tailscale Serve shares Grafana inside the tailnet.
Configuration lives in `config/monitoring/` and history in
`monitoring/`. See the [guide](monitoring.md).

## Model serving

llama-server runs natively for Metal acceleration, as a LaunchAgent that listens
on loopback only. Its router mode serves each folder in `models/` as one model.
Tailscale Serve shares it on port 443 and Grafana on 8443, so tailnet access
rules decide who can connect. See the [guide](model-server.md).

Next, add request latency, throughput and failures to the existing Prometheus
and Grafana.
Exclude prompts, responses and credentials from logs and metric labels.
