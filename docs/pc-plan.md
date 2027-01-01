# The RTX 3090 Ti PC as a second AI server

**Status on 2026-12-31:** vLLM serves gpt-oss-20b at `https://kuns-pc.tail86100a.ts.net/v1` inside the tailnet. The
Mini's Grafana shows the PC, and merges deploy to it.

The Mac mini stays the always-on server with several models. The PC runs one strong
model as a fast API for many requests at once. Both are managed from this repository, each with its own settings.

| | Mac mini | PC |
|---|---|---|
| **Hardware** | M5 Pro, 24 GB shared memory | i7-12700K, 32 GB RAM, RTX 3090 Ti with 24 GB |
| **System** | macOS | Ubuntu 24.04 in WSL2 on Windows 11 |
| **Availability** | Always on | On most of the time |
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
  to Ubuntu. It must be started by hand after signing in. Its other containers and images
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

While the PC is off, its charts show a gap. Ubuntu sees only its own
24 GB of memory. [windows_exporter](https://github.com/prometheus-community/windows_exporter)
can add the Windows side later, but must be installed by hand.

**Later:** OpenTelemetry traces from vLLM and an API in front of it, to show where each
request spends its time. Traces must never contain prompts or answers.

## First speed check

One quick run over Tailscale on 2026-12-31, with short prompts and 400-token answers. It is a
rough check, not a benchmark.

| Requests at once | Total tokens per second | Slowest first token |
|---|---|---|
| 1 | 164 | 0.32 s |
| 4 | 441 | 0.28 s |
| 16 | 1,306 | 0.34 s |

vLLM and Windows together use 22.5 GB of GPU memory. About six requests fit at once if each
uses its full 32,768 tokens of context.

## Deployment

The PC gets pushed deployments, like the Mini, in its own `deploy-pc` job. See
[deployment](deployment.md). If the PC is off, only that job fails, and the next merge tries
again. You can also rerun the job when the PC is back.

A model that finishes downloading is verified and served by the next deployment. Rerun the
job, or run `./scripts/pc.sh` in Ubuntu, to do it right away.

## One-time setup by hand

Ansible manages Ubuntu. These Windows steps stay manual:

1. Keep the NVIDIA driver updated.
2. In `.wslconfig`, keep 24 GB of memory and 8 GB of swap, and turn off the idle
   shutdown.
3. Start Docker Desktop by hand after Windows restarts. It is kept out of the Windows startup
   programs. Until it runs, vLLM is off and deployments to the PC fail with a message.
4. Remove old Tailscale shares of port 443. `tailscale serve --https=443 off` cannot remove one that
   was made before the PC was renamed. `tailscale serve reset` removes every share, so share SSH
   again right after it: `tailscale serve --bg --tcp=22 tcp://localhost:22`.
5. Allow deployments as described in [deployment](deployment.md).

## Milestones

1. **Inspect:** done.
2. **Separate the machines:** done. Each has its own playbook, settings and model list.
3. **Serve one model:** done. `ansible/pc.yml` runs vLLM with gpt-oss-20b.
4. **Monitoring:** done.
5. **Deployment:** turned on. See [deployment](deployment.md#add-the-pc).
6. **Compare:** measure vLLM and `llama-server` on the PC with 1, 4 and 16 requests at
   once, then gpt-oss-20b on both machines.
7. **Retire inference-lab:** done. The [archived repository](https://github.com/kunxie/inference-lab) keeps its history and vLLM settings.

## Open questions

- Which models belong on the PC? The comparison should decide.
- Should one address cover both servers later?
