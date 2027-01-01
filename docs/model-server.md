# Model API

This page covers the Mac mini. The [PC](pc-plan.md) runs vLLM at its own address. To chat with the models
of both, use the [chat page](chat-page.md).

`llama-server` serves every model in the Mini's `models/` folder from one address. Only devices on
the tailnet can reach it.

| Use | Address |
|---|---|
| OpenAI-compatible API | `https://kuns-mac-mini.tail86100a.ts.net:8444/v1` |
| llama-server's own chat page | <https://kuns-mac-mini.tail86100a.ts.net:8444> |

There is no API key. If an app insists on one, enter any text. A model's name is
its folder name, and `/v1/models` lists them.

```sh
curl https://kuns-mac-mini.tail86100a.ts.net:8444/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "MiniCPM5-15B-A2.5B-Q4_K_M", "messages": [{"role": "user", "content": "Hello"}]}'
```

## How it behaves

- The first request loads the model, so it takes longer.
- One model is loaded at a time. Asking for another one replaces it.
- After 15 idle minutes the model is unloaded to free memory.
- One request runs at a time and others wait. Each can use 16,384 tokens of context.
- New models appear after the deployment that verifies them.

## Access

The server listens only on the Mini and Tailscale Serve shares it on port 8444.
Tailnet access rules decide who can use it. Add an API key before sharing the
tailnet with anyone else. Browsers on other websites are refused, and visitors
cannot start model downloads.

## Change it

Settings are in `ansible/roles/model_server/defaults/main.yml`. The address and
the on and off switches are in the host variables. Set
`model_server_tailscale_enabled` to false to stop sharing. Logs are in
`logs/llama_server.log` and do not include prompts or answers.

Run `python3 -B tests/model_server.py` for offline tests. CI also chats with a
1.2 MB model through the real server.
