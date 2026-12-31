# Plan: the RTX 3090 Ti PC as a second AI server

**Status:** the playbook exists but has not run on the PC yet. SSH works as `kuns-pc`. The old vLLM
service is stopped and disabled, and about 539 GB of disk is free.

The Mac mini stays the always-on server. The PC runs heavier models when it is
on. Both are managed from this repository, each with its own settings.

| | Mac mini | PC |
|---|---|---|
| **Hardware** | M5 Pro, 24 GB shared memory | i7-12700K, 32 GB RAM, RTX 3090 Ti with 24 GB |
| **System** | macOS | Ubuntu 24.04 in WSL2 on Windows 11 |
| **Availability** | Always on | On demand |
| **Inference** | `llama-server` with Metal | `llama-server` with CUDA |
| **Services** | LaunchAgents | Docker Desktop and systemd |

<details>
<summary>Diagram</summary>

```mermaid
flowchart LR
  L[Laptop] -->|tailnet HTTPS| M[Mac mini: llama-server, Prometheus, Grafana]
  L -->|tailnet HTTPS| W[PC: Tailscale on Windows]
  W -->|localhost| U[WSL2: llama-server container on the 3090 Ti]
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

- **Runtime:** the official `ghcr.io/ggml-org/llama.cpp:server-cuda` image, pinned
  by digest. The project only checks that these images build, so deployment must
  test each new digest on the PC.
- **Docker:** the Docker Desktop already on Windows, which offers the NVIDIA runtime
  to Ubuntu. It starts after signing in to Windows. Its other containers and images
  are left alone.
- **No silent CPU fallback:** deployment fails unless the container sees the GPU, and a
  model that does not fit on it fails to load.
- **Network:** Tailscale runs only on Windows, as
  [Tailscale recommends](https://tailscale.com/docs/install/windows/wsl2). Tailscale
  Serve shares the port that Docker Desktop publishes on localhost. As on the
  Mini, tailnet access rules replace an API key.
- **Driver:** only the Windows NVIDIA driver. A Linux driver inside WSL2
  [breaks GPU access](https://docs.nvidia.com/cuda/wsl-user-guide/index.html).
- **Storage:** models live in the Ubuntu file system, not on `C:`.
- **vLLM:** a later experiment for many requests at once. It does not run beside
  `llama-server`, because both need most of the GPU memory.

## Monitoring

The PC gets the same coverage as the Mini. Its exporters run on the PC, and the
Mini's Prometheus and Grafana collect and show both machines, so history stays
available while the PC is off.

| Exporter on the PC | Shows |
|---|---|
| [nvidia_gpu_exporter](https://github.com/utkuozdemir/nvidia_gpu_exporter) | GPU load, memory, temperature and power |
| [windows_exporter](https://github.com/prometheus-community/windows_exporter) | CPU, memory, disk and network of the whole PC |
| [node_exporter](https://github.com/prometheus/node_exporter) | The Ubuntu side only |
| `llama-server` | Token speed and requests |

A PC that is off shows as a gap, not as a failed deployment.

## Deployment

The Mini accepts a pushed deployment, but the PC is often off. The proposal is
a pull:

1. After CI passes on `main`, a job moves a `pc-release` branch to that commit if it
   affects the PC.
2. Every few minutes, a systemd timer on the PC fetches the branch with its own read-only deploy key.
3. If the commit is new, the PC runs its playbook and then its checks.

A PC that was off catches up when it starts. It needs no inbound SSH and no
GitHub token. Only the CI job should move `pc-release`.

## One-time setup by hand

Ansible manages Ubuntu. These Windows steps stay manual:

1. Keep the NVIDIA driver updated.
2. In `.wslconfig`, keep 24 GB of memory and 8 GB of swap, and turn off the idle
   shutdown.
3. Install windows_exporter.
4. Start Docker Desktop and Ubuntu at sign-in, and share the port with Tailscale
   Serve.
5. Register the PC's read-only deploy key on GitHub.

## Milestones

1. **Inspect:** done.
2. **Separate the machines:** done. Each has its own playbook, settings and model list.
3. **Serve one model:** `ansible/pc.yml` runs the container with gpt-oss-20b. Apply it
   with `./scripts/pc.sh` in Ubuntu, then check the speed, the chat page and the API.
4. **Add the rest:** verified model downloads, metrics and the pull deployment.
5. **Compare:** run the same models and prompts on both machines.
6. **Retire inference-lab:** point its README here and archive the repository. Its history and vLLM settings stay readable.

## Open questions

- Is the PC still used for games? If so, it needs a simple way to free the GPU.
- Which models belong on the PC? The comparison should decide.
- Should one address cover both servers later?
