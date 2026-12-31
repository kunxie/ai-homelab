# Mac mini AI server

Provision an Apple Silicon Mac mini for local inference. The first target
is an M5 Pro. GitHub Actions tests and [deploys](docs/deployment.md) the host configuration
and llama.cpp runtime. Model serving is a separate step.

## Start with Homebrew

Use a native macOS Terminal as your regular login user. Finish the
[Homebrew](https://brew.sh/) shell setup first. To clone this private
SHA-256 repository on a new Mini, run the following once.

```sh
brew install git gh
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
git clone https://github.com/kunxie/macmini-ai-server.git
cd macmini-ai-server
```

If you already have a checkout, start in its root directory.

```sh
./scripts/bootstrap.sh --check
./scripts/bootstrap.sh
./scripts/verify.sh
```

Preview lists missing prerequisites and stops if any are absent. Otherwise
it runs Ansible in check mode. Bootstrap reports the hardware, installs
missing Git, GitHub CLI and Ansible Homebrew formulas, applies the local
playbook and runs verification. It needs no sudo. It leaves existing
models, network access, sleep settings and startup services alone.

Run bootstrap again. Expect `changed=0` in the play recap and
`Host bootstrap verified.` at the end. If interrupted, fix the reported
failure and rerun. To inspect hardware alone, use `./scripts/inventory.sh`.

Runtime files live under `~/Library/Application Support/macmini-ai-server/`.
Keep credentials outside Git and machine-specific notes in ignored `local/`.
To retire the setup, review and back up that runtime directory before
removing it. Installed Homebrew tools may be shared with other projects.

## Development

Work on a feature branch, open a pull request and review Bootstrap CI
before merging to main. With Git, gh, Ansible and ShellCheck available,
run the same isolated checks locally.

```sh
shellcheck scripts/*.sh tests/*.sh
./tests/smoke.sh
```

The tests simulate Homebrew and run real Ansible in a temporary home.
CI also runs bootstrap twice on a disposable hosted Mac.

Read the [architecture](docs/architecture.md) and [milestones](docs/roadmap.md).
Performance experiments belong in [inference-lab](https://github.com/kunxie/inference-lab).
Application deployments belong in AWS.

## Optional headless operation

After bootstrap, follow the [Ansible power guide](docs/power.md) on the
Mini. This separate playbook requires administrator approval for writes.

## llama.cpp runtime

The [host configuration](ansible/inventory/host_vars/localhost.yml) enables
the [Homebrew formula](https://formulae.brew.sh/formula/llama.cpp).
Ansible installs it when missing, preserves existing versions and logs
`llama-server --version` during verification. Changing
`llama_runtime_enabled` to false stops managing the package and leaves
the installed binary in place. This role does not download models, start
a background server or open a network port.

## Model downloads

The [catalog](ansible/roles/model_downloads/files/catalog.json) pins five
text GGUFs by repository revision, size and SHA-256. They total 40.40 GB.
Only the versioned release playbook starts transfers. Bootstrap and PR
checks use no production weights. The Mini downloads from Hugging Face
directly, with one background Ansible job per missing file and a 10 GiB
disk reserve. No model is loaded or exposed by this role.

The deployment log reports byte growth or a verified file for each entry.
A successful start can precede completion. Each job retries up to eight
times within a 24-hour Ansible window. Under the runtime directory,
`models/*.part` holds resumable data and `logs/*.gguf.log` records results.
Only files with matching size and digest are promoted to their final names.
A later deployment rechecks the files and resumes unfinished transfers.
If interrupted, rerun the deployment job for the current main revision.
Disabling `model_downloads_enabled` skips new starts and keeps existing data.
