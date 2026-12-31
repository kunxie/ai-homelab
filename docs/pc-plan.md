# Plan: the RTX 3090 Ti PC as a second AI server

**Status:** proposed. Nothing on the PC has changed.

The Mac mini stays the always-on server. The PC runs heavier models when it is
on. Both use the same model catalog, dashboards and repository.

| | Mac mini | PC |
|---|---|---|
| **Hardware** | M5 Pro, 24 GB shared memory | i7-12700K, 32 GB RAM, RTX 3090 Ti with 24 GB |
| **System** | macOS | Ubuntu 24.04 in WSL2 on Windows 11 |
| **Availability** | Always on | On demand |
| **Inference** | `llama-server` with Metal | `llama-server` with CUDA |
| **Services** | LaunchAgents | systemd and Docker |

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

## Decisions

- **Runtime:** the official `ghcr.io/ggml-org/llama.cpp:server-cuda` image, pinned
  by digest. The project only checks that these images build, so deployment must
  test each new digest on the PC.
- **No silent CPU fallback:** deployment fails unless the test model is loaded on
  the GPU.
- **Network:** Tailscale runs only on Windows, as
  [Tailscale recommends](https://tailscale.com/docs/install/windows/wsl2). Tailscale
  Serve shares the WSL2 port, which Windows reaches through localhost. As on the
  Mini, tailnet access rules replace an API key.
- **Driver:** only the Windows NVIDIA driver. A Linux driver inside WSL2
  [breaks GPU access](https://docs.nvidia.com/cuda/wsl-user-guide/index.html).
- **Storage:** models live in the Ubuntu file system, not on `C:`.
- **GPU metrics:** [nvidia_gpu_exporter](https://github.com/utkuozdemir/nvidia_gpu_exporter),
  read by the Mini's Prometheus. The PC being off must not raise an error.
- **vLLM:** a later experiment for many requests at once. It does not run beside
  `llama-server`, because both need most of the GPU memory.

## Deployment

The Mini accepts a pushed deployment, but the PC is often off. The proposal is
a pull:

1. After CI passes on `main`, a job moves a `pc-release` branch to that commit.
2. A systemd timer on the PC fetches the branch with its own read-only deploy key.
3. If the commit is new, the PC runs its playbook and then its checks.

A PC that was off catches up when it starts. It needs no inbound SSH and no
GitHub token. Only the CI job should move `pc-release`.

## One-time setup by hand

Ansible manages Ubuntu. These Windows steps stay manual:

1. Update the NVIDIA driver and confirm that `nvidia-smi` works in Ubuntu.
2. In `.wslconfig`, keep 24 GB of memory and 8 GB of swap, and turn off the idle
   shutdown.
3. Start Ubuntu when Windows starts, and share the port with Tailscale Serve.
4. Register the PC's read-only deploy key on GitHub.

## Milestones

1. **Inspect:** record free disk space, driver version and whether the old vLLM
   service still runs.
2. **Prepare the repository:** give each machine its own inventory and playbook.
   The Mini must still report `changed=0`.
3. **Serve one model:** run the container, then check the GPU, the chat page and
   the API.
4. **Add the rest:** verified model downloads, metrics and the pull deployment.
5. **Compare:** run the same models and prompts on both machines.
6. **Retire inference-lab:** stop its vLLM service, point its README here and archive
   the repository. Its history and vLLM settings stay readable.

## Open questions

- Is the PC still used for games? If so, it needs a simple way to free the GPU.
- Which models belong on the PC? The comparison should decide.
- Should one address cover both servers later?
