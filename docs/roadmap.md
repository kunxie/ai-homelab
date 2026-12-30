# Delivery milestones

## 1. Reproducible host

- [x] Run local Ansible twice in isolation and require zero changes on rerun.
- [x] Verify permission repair preserves existing files.
- [ ] Pass Bootstrap CI on GitHub with real Homebrew.
- [ ] Repeat on the M5 Pro. Record macOS, memory, free disk and workload.

## 2. Pull-based deployment

- [ ] Publish a signed test release from a passing main commit.
- [ ] Install the launchd poller and demonstrate an update without SSH.
- [ ] Reject an invalid signature and roll back a failed health check.

## 3. Private inference

- [ ] Pin llama.cpp and a model digest, quantization and context size.
- [ ] Verify local inference, restart recovery and memory use under load.
- [ ] Test access from the MacBook Air and denial from another client.

## 4. Operations

- [ ] Chart time to first token, tokens per second, errors and memory use.
- [ ] Record deployment duration and recovery time during a failed rollout.
- [ ] Document shutdown, credential rotation and recovery on a fresh Mini.
