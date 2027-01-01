# AI homelab

Ansible sets up two home machines for local AI inference, and Tailscale shares their
models and dashboards privately. GitHub Actions tests every change and
[deploys](docs/deployment.md) it after a merge to `main`.

| | Mac mini | PC |
|---|---|---|
| **Hardware** | M5 Pro, 24 GB shared memory | RTX 3090 Ti, 24 GB GPU memory |
| **Inference** | [llama-server](docs/model-server.md) with several models | [vLLM](docs/pc-plan.md) with one model |
| **Status** | **Running**, deployed by merges | **Running**, deployed by merges |

The Mini also runs one [chat page](docs/chat-page.md) for the models of both machines, and one Grafana
that [monitors both](docs/monitoring.md).

| Guide | About |
|---|---|
| [Architecture](docs/architecture.md) | How the parts fit together |
| [Deployment](docs/deployment.md) | What a merge does, and its one-time setup |
| [Chat page](docs/chat-page.md) | Open WebUI for the models of both machines |
| [Model server](docs/model-server.md) | The Mini's model API |
| [Monitoring](docs/monitoring.md) | Dashboards and metrics |
| [PC](docs/pc-plan.md) | The PC's design, setup and open work |
| [Power](docs/power.md) | Keeping the Mini awake |
| [Roadmap](docs/roadmap.md) | What is done and what is next |

## Set up the Mac mini

Use a native macOS Terminal as your regular login user. Finish the
[Homebrew](https://brew.sh/) shell setup first. On a new Mini, clone the
repository once. It uses SHA-256 commit IDs, so use a current Git version.

```sh
brew install git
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
models and sleep settings alone. It adds LaunchAgents
for [monitoring](docs/monitoring.md) and the [model API](docs/model-server.md), so log in to the desktop first.
If Tailscale is installed, it also shares both inside the tailnet.
Models and the chat page are installed only by a [deployment](docs/deployment.md).

Run bootstrap again. Expect `changed=0` in the play recap and
`Host bootstrap verified.` at the end. If interrupted, fix the reported
failure and rerun. To inspect hardware alone, use `./scripts/inventory.sh`.

This repository was named `macmini-ai-server` until 2026-12-31. The Mini keeps that
name for its checkout, services and files, so models and metrics stay in place.

Runtime files live under `~/Library/Application Support/macmini-ai-server/`.
Keep credentials outside Git and machine-specific notes in ignored `local/`.
To retire the setup, review and back up that runtime directory before
removing it. Installed Homebrew tools may be shared with other projects.

To keep the Mini awake without a display, follow the [power guide](docs/power.md).
That separate playbook needs an administrator password.

## Set up the PC

In Ubuntu on WSL2, clone this repository and run `./scripts/pc.sh`. It needs no sudo.
Finish the [Windows steps](docs/pc-plan.md#one-time-setup-by-hand) first.

## Development

Work on a feature branch, open a pull request and review Bootstrap CI
before merging to main. With Git, gh, Ansible and ShellCheck available,
run the same isolated checks locally.

```sh
shellcheck scripts/*.sh tests/*.sh ansible/roles/*/files/*.sh
python3 -B tests/parallel.py monitoring.py model_server.py chat_page.py tailscale_share.py models.py affected.py pc.py pc_scripts.py smoke.sh deploy.sh
```

The tests simulate Homebrew and run real Ansible in a temporary home.
Each test runs in its own process, several at a time. CI runs four jobs at once, and each
must pass within 7 minutes:

| Job | Runs on | Tests |
|---|---|---|
| `simulated` | Ubuntu 24.04 | The Mini's roles and the shared ones, with simulated macOS tools |
| `simulated-pc` | Ubuntu 24.04, like the PC | The PC's roles, setup and deployment |
| `chat-page` | macOS 26 | The Mini's setup and deployment scripts, then the real Open WebUI: installs it, signs in and chats |
| `bootstrap` | macOS 27, like the Mini | Runs the real bootstrap twice and checks every dashboard |

This repository also holds the performance comparisons of both machines. It replaces the
archived [inference-lab](https://github.com/kunxie/inference-lab). Application deployments belong in AWS.

## One repository, several machines

| Path in `ansible/` | Purpose |
|---|---|
| `macmini.yml` | The Mini's playbook |
| `inventory/host_vars/macmini.yml` | The Mini's settings and list of models |
| `pc.yml` | The PC's playbook |
| `inventory/host_vars/pc.yml` | The PC's settings and list of models |
| `roles/model_downloads`, `roles/served_models` | Shared: model catalog, downloads and checks |
| `roles/tailscale_share` | Shared: private sharing over Tailscale |
| `roles/pc_*` | PC only |
| Other `roles/` | Mac mini only |

A merge deploys to a machine only if it changes that machine's files or shared ones.
`scripts/affected.py` holds the rules.

## llama.cpp on the Mini

The [host configuration](ansible/inventory/host_vars/macmini.yml) enables
the [Homebrew formula](https://formulae.brew.sh/formula/llama.cpp).
Ansible installs it when missing, preserves existing versions and logs
`llama-server --version` during verification. Changing
`llama_runtime_enabled` to false stops managing the package and leaves
the installed binary in place.

## Chat page and model API

[Open WebUI](docs/chat-page.md) on the Mini offers the models of both machines in one chat page.
`llama-server` serves the Mini's models through an OpenAI-compatible [API](docs/model-server.md).
Tailscale shares both inside the tailnet.

## Monitoring

Grafana and Prometheus chart GPU, power, temperature, CPU, memory, disk and
network use of the Mini, and the PC's GPU, system and vLLM. Tailscale shares Grafana inside the tailnet. See the [monitoring guide](docs/monitoring.md).
Run `python3 -B tests/monitoring.py` for offline tests. CI also queries every
dashboard panel on a disposable Mac.

## Model downloads

The [catalog](ansible/roles/model_downloads/files/catalog.json) pins every
file by repository revision, size and SHA-256. The Mini uses seven GGUF models, 55.03 GB in
total. The PC uses gpt-oss-20b in the format vLLM needs, 13.79 GB.
Qwen3-ASR transcribes speech and needs its `mmproj` file to process audio.
Each machine downloads only the models in its `model_names` setting. Removing a name
keeps the files, and the server keeps offering that model until its folder is deleted.
Each model has its own folder in `models/`, and `llama-server` names the model after it.
On the Mini, only deployments download models. Ansible installs the
[Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/en/guides/cli), stops the old synchronous downloader, and removes its
`.part` files. Downloads use a separate staging directory for HF.

Each missing or damaged model is fetched with `hf download` at its pinned
commit. Ansible reserves 10 GiB of free space, starts transfers in the
background, and records job IDs so later deployments can check completion.
Files are published only after size and SHA-256 verification. The deploy
job can finish while model downloads continue. A later deployment checks
their progress and retries failed jobs.
Setting `model_downloads_enabled` to false preserves files and skips this role.

Run `python3 -B tests/models.py` for offline tests with a simulated `hf`.
