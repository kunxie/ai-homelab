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
read-only repository access. It has no credentials for the Mini.
A successful build currently stops at verification.

## Planned deployment

1. After CI passes on main, package the reviewed configuration and scripts
   as an immutable release identified by commit. Sign the manifest and
   include artifact checksums. Keep model weights out of Git and releases.
2. A user-level launchd agent on the Mini periodically checks for approved
   releases using read-only credentials from Keychain. Pin the verification
   key locally. Reject untrusted releases before executing any included code.
3. Serialize updates, stage a fresh release, validate configuration and
   record the previous active version. Switch the active release atomically.
   Restart only affected services. A single host may briefly interrupt requests.
4. Require readiness and a bounded inference request. On failure restore
   the previous release and repeat the checks. Record the result and suppress
   retries of the failed version until an operator intervenes. A first deploy
   with no working predecessor must leave the service stopped on failure.

A user agent depends on login. Test restart behavior after logout and reboot
before assuming unattended availability. Keep OS changes and privileged
provisioning outside the automatic deployment path.

## Planned serving path

Run llama-server natively for Metal acceleration. Bind inference to loopback.
Use Caddy and Tailscale to restrict remote access to approved clients.
Verify both allowed and denied requests before enabling routine use.
Collect request latency, throughput and failures with Prometheus and Grafana.
Exclude prompts, responses and credentials from logs and metric labels.
