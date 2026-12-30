# Mac mini AI server

This private repository tracks setup and operation of a Mac mini M5 Pro
running local language models on macOS. The first goal is a repeatable
inference request from the MacBook Air over Tailscale.

## First deployment

- [ ] Record the macOS version, unified memory, free storage, and intended workload.
- [ ] Select a runtime and model that fit the host. Record their versions,
      the model revision, and quantization.
- [ ] Start the server on loopback and verify a local request with a synthetic prompt.
- [ ] Allow private access from the MacBook Air and verify that an unauthorized
      client cannot reach the endpoint.
- [ ] Repeat the request after a restart. Document startup, health checks,
      logs, shutdown, and rollback.

## Repository boundaries

Keep host configuration templates and operating procedures here. Use
[inference-lab](https://github.com/kunxie/inference-lab) for reproducible
experiments and sanitized performance comparisons. Application deployments
belong in AWS.

Store credentials outside Git. Keep machine-specific overrides in `local/`
and downloaded weights in `models/`. Use placeholders in tracked examples.
