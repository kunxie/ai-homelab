# Plan: the RTX 3090 Ti PC as a second AI server

**Status:** the server, monitoring and updates are written but have not run on the PC yet. SSH works as `kuns-pc`. The old vLLM
service is stopped and disabled, and about 539 GB of disk is free.

The Mac mini stays the always-on server with several models. The PC runs one strong
model as a fast API for many requests at once, when it is on. Both are managed from this repository, each with its own settings.

| | Mac mini | PC |
|---|---|---|
| **Hardware** | M5 Pro, 24 GB shared memory | i7-12700K, 32 GB RAM, RTX 3090 Ti with 24 GB |
| **System** | macOS | Ubuntu 24.04 in WSL2 on Windows 11 |
| **Availability** | Always on | On demand |
| **Inference** | `llama-server` with Metal | vLLM with CUDA, or `llama-server` |
| **Services** | LaunchAgents | Docker Desktop and systemd |

<details>
<summary>Diagram</summary>

```mermaid
flowchart LR
  L[Laptop] -->|tailnet HTTPS| M[Mac mini: llama-server, Prometheus, Grafana]
  L -->|tailnet HTTPS| W[PC: Tailscale on Windows]
  W -->|localhost| U[WSL2: vLLM container on the 3090 Ti]
  M -->|scrape metrics| W
```

</details>

## One repository, two machines

Each machine has its own playbook, settings and list of models. They share only
the code that is the same on both.

| Part | Owner |
|---|---|
| Playbook, model list, context size, ports | Each machine |
| LaunchAgents, Homebrew, mactop, Prometheus, Grafana | Mac mini |
| CUDA container, systemd, NVIDIA metrics | PC |
| Model catalog with sources and checksums, download and verification | Shared |

A merge to `main` deploys only to the machines it affects:

| Change | Mac mini | PC |
|---|---|---|
| Mac mini files | Deployed | Untouched |
| PC files | Untouched | Deployed |
| Shared files | Deployed | Deployed |
| Docs only | Untouched | Untouched |

CI compares each machine with the commit it last deployed, not with the previous
merge. A failed deployment is then retried by the next merge instead of being
skipped. Unknown paths count as shared.

## Decisions

- **Engine:** vLLM, the usual choice for serving many requests on NVIDIA GPUs. It serves
  one model and has no chat page.
- **Second engine:** set `pc_engine: llama_server` in `host_vars/pc.yml` to compare both on the
  same GPU. Add a GGUF model to `model_names` for it. Only one engine runs, because each
  needs most of the GPU memory.
- **Images:** the official images of both projects, pinned by digest.
- **Games:** vLLM holds its GPU memory while it runs. `docker stop ai-homelab-vllm-1` in
  Ubuntu frees it, and `docker start ai-homelab-vllm-1` brings it back.
- **Docker:** the Docker Desktop already on Windows, which offers the NVIDIA runtime
  to Ubuntu. It starts after signing in to Windows. Its other containers and images
  are left alone.
- **No silent CPU fallback:** vLLM's CUDA image needs a GPU to start. For `llama-server`,
  deployment checks the GPU first, and a model that does not fit fails to load.
- **Network:** Tailscale runs only on Windows, as
  [Tailscale recommends](https://tailscale.com/docs/install/windows/wsl2). Tailscale
  Serve shares the port that Docker Desktop publishes on localhost. As on the
  Mini, tailnet access rules replace an API key.
- **Driver:** only the Windows NVIDIA driver. A Linux driver inside WSL2
  [breaks GPU access](https://docs.nvidia.com/cuda/wsl-user-guide/index.html).
- **Storage:** models live in the Ubuntu file system, not on `C:`.

## Monitoring

Exporters run on the PC. The Mini's Prometheus and Grafana collect and show both
machines, so history stays available while the PC is off.

| Exporter on the PC | Shows |
|---|---|
| [nvidia_gpu_exporter](https://github.com/utkuozdemir/nvidia_gpu_exporter) | GPU load, memory, temperature and power |
| [node_exporter](https://github.com/prometheus/node_exporter) | CPU, memory, disk and network that Ubuntu sees |
| vLLM or `llama-server` | Token speed and requests |

A PC that is off shows as a gap, not as a failed deployment. Ubuntu sees only its own
24 GB of memory. [windows_exporter](https://github.com/prometheus-community/windows_exporter)
can add the Windows side later, but must be installed by hand.

**Later:** OpenTelemetry traces from vLLM and an API in front of it, to show where each
request spends its time. Traces must never contain prompts or answers.

## Deployment

The Mini accepts a pushed deployment, but the PC is often off, so it pulls:

1. After CI passes on `main`, a job moves the `pc-release` branch to that commit if it
   affects the PC.
2. Every 15 minutes, a systemd timer on the PC fetches that branch.
3. If the commit is new, the PC runs its playbook, which includes the checks. A failed
   update is tried again. When a model finishes downloading, the playbook runs once
   more to verify and serve it.

A PC that was off catches up when it starts. The repository is public, so the PC needs
no key. **Whoever can move `pc-release` can run code on the PC**, so only the CI job should.

```sh
systemctl --user list-timers ai-homelab-update.timer
journalctl --user -u ai-homelab-update -n 50
```

## One-time setup by hand

Ansible manages Ubuntu. These Windows steps stay manual:

1. Keep the NVIDIA driver updated.
2. In `.wslconfig`, keep 24 GB of memory and 8 GB of swap, and turn off the idle
   shutdown.
3. Start Docker Desktop and Ubuntu at sign-in.
4. Remove the old vLLM share once, from Ubuntu:
   `~/.local/bin/tailscale serve --https=443 off`. Ansible does not replace it by itself.

## Milestones

1. **Inspect:** done.
2. **Separate the machines:** done. Each has its own playbook, settings and model list.
3. **Serve one model:** `ansible/pc.yml` runs vLLM with gpt-oss-20b. Apply it with
   `./scripts/pc.sh` in Ubuntu, and again when the model has downloaded. Then check the
   speed and the API.
4. **Monitoring and updates:** written. They start with the first `./scripts/pc.sh`.
5. **Compare:** measure vLLM and `llama-server` on the PC with 1, 4 and 16 requests at
   once, then gpt-oss-20b on both machines.
6. **Retire inference-lab:** point its README here and archive the repository. Its history and vLLM settings stay readable.

## Open questions

- Which models belong on the PC? The comparison should decide.
- Should one address cover both servers later?
