# Chat page

[Open WebUI](https://github.com/open-webui/open-webui) runs on the Mini and offers the models of both
machines. Open <https://kuns-mac-mini.tail86100a.ts.net> from any device on the tailnet.

## How it behaves

- **Models:** each one is tagged **Mac mini** or **PC**. While the PC is off, its model is missing from the
  list and the list takes about 3 seconds longer to load.
- **Speed:** the Mini loads one model at a time, so changing to another Mini model takes a while.
- **Sign-in:** Tailscale tells the page who you are, so there is no password. The first visitor becomes
  the administrator. Later ones wait until the administrator approves them.
- **Chats:** they are stored on the Mini, in `open-webui/data/` of the runtime directory. They are
  **not backed up** yet.

## Access

The page listens only on the Mini, and Tailscale Serve shares it on port 443. Serve removes identity
headers that a visitor sends, so nobody can pretend to be someone else. Programs already running on the
Mini could. An administrator can add tools that run code on the Mini, so approve others as users only.

## Change it

The model servers and the address are in `ansible/inventory/host_vars/macmini.yml`. Other settings are in
`ansible/roles/chat_page/templates/start.sh.j2`. General settings changed on the admin page last only until the next
restart. Personal settings and chats are kept.

To update, change the version in `ansible/roles/chat_page/files/requirements.in`, run
`./scripts/update-chat-page.sh` and open a pull request. Back up `open-webui/data/` first, because an
update can change the database. The new version is installed next to the running one, about 600 MB, and a failed
installation leaves the running one alone.

Logs are in `logs/open_webui.log`. Run `python3 -B tests/chat_page.py` for offline tests. CI also installs the
real program on a disposable Mac.
