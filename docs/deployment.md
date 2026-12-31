# Push-based deployment

A merge deploys only to the machines it affects: the `deploy` job updates the Mini and
`deploy-pc` the PC. CI compares each machine with the last commit its job deployed. Changes to docs and tests are not deployed. To
see the decision, open the summary of the run on `main`.

| Machine | Deployment |
|---|---|
| Mac mini | **On** |
| PC | **Off** until its [setup](#add-the-pc) is finished |

Only enable this workflow in a trusted repository. A commit on main can
execute code as the login user of both machines. Restrict who can update main and
review workflow and playbook changes. The receiver validates the current
main revision. CI approval is enforced by the workflow, not by the receiver.

## One-time setup

1. Complete the host bootstrap and read-only Git setup. The Mini needs its
   checkout at `~/macmini-ai-server` and working SSH over Tailscale.
2. Create a dedicated `tag:homelab-cd` owned by tailnet admins. Allow it
   to reach only the Mini and the PC on TCP 22. Tailscale grants are additive. Review
   wildcard grants and test denial to other hosts and ports before enabling.
3. Create a Tailscale federated identity for GitHub Actions with issuer
   `https://token.actions.githubusercontent.com`, write access to auth keys
   and only this tag. Require the main branch subject. For this repository
   the immutable subject is
   `repo:kunxie@7483345/ai-homelab@1518688389:ref:refs/heads/main`.
   Also require the custom claim `workflow_ref` with the value
   `kunxie/ai-homelab/.github/workflows/ci.yml@refs/heads/main`.
   Confirm the subject prefix with
   `gh api repos/kunxie/ai-homelab/actions/oidc/customization/sub`
   if moving or renaming the repository. Deployment fails with
   status 403 until both the subject and `workflow_ref` match. Save the client ID and audience as repository
   variables `TS_CLIENT_ID` and `TS_AUDIENCE`.
4. From a reviewed checkout on the admin Mac, run
   `./scripts/install-cd.sh macmini macmini-ai-server`. It requires a trusted SSH
   alias with a known host key and authenticated GitHub CLI. It pins the
   server host key, installs a restricted command, tests shell denial,
   and stores a new dedicated private key as `MINI_DEPLOY_KEY`. The key
   used for personal login stays separate. The receiver is installed outside
   the checkout. Update its copy manually after reviewing receiver changes.
5. Set the repository variable `MINI_CD_ENABLED` to `true` only after the
   above steps. Merge a reviewed change and check the deploy job log for
   the commit ID. Inspect the Mini with
   `readlink "$HOME/Library/Application Support/macmini-ai-server/current"`.

## Add the PC

The PC uses the same Tailscale identity and tag, with its own key and receiver.

1. Run `./scripts/pc.sh` once in Ubuntu, so that long first downloads do not run in CI.
2. Check that the tailnet policy lets `tag:homelab-cd` reach `kuns-pc` on TCP 22.
3. From a reviewed checkout on the admin Mac, run `./scripts/install-cd.sh pc kuns-pc`. It
   stores a new key as `PC_DEPLOY_KEY`.
4. Set the repository variable `PC_CD_ENABLED` to `true`.

The receiver keeps its own checkout in `~/.local/share/ai-homelab/repo`. To disable
deployments to the PC, set `PC_CD_ENABLED` to `false`.

## Failure and recovery

Rerun the failed job for the current main commit after transient failures.
A newer main commit supersedes earlier requests. If the host lost power
during deployment, confirm no deployment process is running before clearing
a stale `.deploy-lock` in the Mini's runtime directory. The PC's lock clears itself. Use a reviewed revert on
main to deploy older code. Inspect host changes separately after failures.

To disable CD, set `MINI_CD_ENABLED` or `PC_CD_ENABLED` to `false`. Cancel in-flight jobs.
For revocation or interrupted installation, remove only the `macmini-cd` or `pc-cd`
entry in that machine's authorized_keys, delete its `MINI_DEPLOY_KEY` or `PC_DEPLOY_KEY`
secret and revoke the Tailscale trust credential if retiring the pipeline.
