# AI homelab

Provision home machines for local AI inference. The first is an M5 Pro Mac mini.
An RTX 3090 Ti PC is [being added](docs/pc-plan.md). GitHub Actions tests and [deploys](docs/deployment.md) the host configuration
and llama.cpp runtime, and serves the models over Tailscale.

## Start with Homebrew

Use a native macOS Terminal as your regular login user. Finish the
[Homebrew](https://brew.sh/) shell setup first. To clone this private
SHA-256 repository on a new Mini, run the following once.

```sh
brew install git gh
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
git clone https://github.com/kunxie/ai-homelab.git macmini-ai-server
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
models, network access and sleep settings alone. It adds LaunchAgents
for [monitoring](docs/monitoring.md) and the [model API](docs/model-server.md), so log in to the desktop first.

Run bootstrap again. Expect `changed=0` in the play recap and
`Host bootstrap verified.` at the end. If interrupted, fix the reported
failure and rerun. To inspect hardware alone, use `./scripts/inventory.sh`.

This repository was named `macmini-ai-server` until 2026-12-31. The Mini keeps that
name for its checkout, services and files, so models and metrics stay in place.

Runtime files live under `~/Library/Application Support/macmini-ai-server/`.
Keep credentials outside Git and machine-specific notes in ignored `local/`.
To retire the setup, review and back up that runtime directory before
removing it. Installed Homebrew tools may be shared with other projects.

## Development

Work on a feature branch, open a pull request and review Bootstrap CI
before merging to main. With Git, gh, Ansible and ShellCheck available,
run the same isolated checks locally.

```sh
shellcheck scripts/*.sh tests/*.sh ansible/roles/*/files/*.sh
python3 -B tests/parallel.py monitoring.py model_server.py tailscale_share.py models.py affected.py pc.py pc_updates.py smoke.sh deploy.sh
```

The tests simulate Homebrew and run real Ansible in a temporary home.
Each test runs in its own process, several at a time. A second CI job runs
bootstrap twice on a disposable hosted Mac. Both jobs must pass within 7 minutes.

Read the [architecture](docs/architecture.md) and [milestones](docs/roadmap.md).
Performance experiments belong in [inference-lab](https://github.com/kunxie/inference-lab).
Application deployments belong in AWS.

## Optional headless operation

After bootstrap, follow the [Ansible power guide](docs/power.md) on the
Mini. This separate playbook requires administrator approval for writes.

## One repository, several machines

| Path in `ansible/` | Purpose |
|---|---|
| `macmini.yml` | The Mini's playbook |
| `inventory/host_vars/macmini.yml` | The Mini's settings and list of models |
| `pc.yml` | The PC's playbook |
| `inventory/host_vars/pc.yml` | The PC's settings and list of models |
| `roles/model_downloads`, `roles/served_models` | Shared: model catalog, downloads and checks |
| `roles/pc_*` | PC only |
| Other `roles/` | Mac mini only |

A merge deploys to a machine only if it changes that machine's files or shared ones.
`scripts/affected.py` holds the rules. Run `./scripts/pc.sh` once in Ubuntu on the PC. From
then on it fetches its updates itself. See the [PC plan](docs/pc-plan.md).

## llama.cpp runtime

The [host configuration](ansible/inventory/host_vars/macmini.yml) enables
the [Homebrew formula](https://formulae.brew.sh/formula/llama.cpp).
Ansible installs it when missing, preserves existing versions and logs
`llama-server --version` during verification. Changing
`llama_runtime_enabled` to false stops managing the package and leaves
the installed binary in place.

## Model API and chat page

`llama-server` offers a chat page and an OpenAI-compatible API for every model.
Tailscale shares it inside the tailnet. See the [guide](docs/model-server.md).

## Monitoring

Grafana and Prometheus chart GPU, power, temperature, CPU, memory, disk and
network use from mactop and node_exporter. Tailscale shares Grafana inside the tailnet. See the [monitoring guide](docs/monitoring.md).
Run `python3 -B tests/monitoring.py` for offline tests. CI also queries every
dashboard panel on a disposable Mac.

## Model downloads

The [catalog](ansible/roles/model_downloads/files/catalog.json) pins eight
GGUF files by repository revision, size and SHA-256. They total 55.03 GB.
Qwen3-ASR transcribes speech and needs its `mmproj` file to process audio.
Each machine downloads only the models in its `model_names` setting. Removing a name
keeps the files, and the server keeps offering that model until its folder is deleted.
Each model has its own folder in `models/`, which llama.cpp serves as one model
named after the folder.
Only versioned releases manage production weights. Ansible installs
[Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/en/guides/cli)
through Homebrew, stops the old synchronous downloader, and removes its
`.part` files. Downloads use a separate staging directory for HF.

Each missing or damaged model is fetched with `hf download` at its pinned
commit. Ansible reserves 10 GiB of free space, starts transfers in the
background, and records job IDs so later deployments can check completion.
Files are published only after size and SHA-256 verification. The deploy
job can finish while model downloads continue. A later deployment checks
their progress and retries failed jobs.
Setting `model_downloads_enabled` to false preserves files and skips this role.

Run `python3 -B tests/models.py` for offline tests with a simulated `hf`.
