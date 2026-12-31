# Mac mini monitoring

node_exporter reads CPU, memory, disk and network figures. Prometheus
collects them every 15 seconds. Grafana charts them. Ansible installs all
three through Homebrew and runs them as LaunchAgents of the login user.

## Open the dashboard

Grafana listens only on the Mini. From another Mac, open a tunnel over
Tailscale and leave it running.

```sh
ssh -N -L 3000:127.0.0.1:3000 macmini-ai-server
```

Then open <http://localhost:3000>. The home page is the Mac mini health
dashboard. Grafana is view-only and has no accounts or passwords. Anyone
who can log in to the Mini can view it.

## Change it

Edit files in `ansible/roles/monitoring/` and merge a pull request. The
dashboard is `templates/dashboards/mac-mini.json.j2`. A deployment restarts
only the services whose configuration changed. Prometheus keeps up to
30 days or 5 GB of history, whichever is reached first.

## Operation

The services need a desktop login. After a reboot they start once the user
logs in, which FileVault also requires. Deployment fails with a message if
nobody is logged in. Homebrew upgrades take effect after a service restarts.

```sh
launchctl print "gui/$(id -u)/com.macmini-ai-server.grafana" | grep state
launchctl kickstart -k "gui/$(id -u)/com.macmini-ai-server.grafana"
tail "$HOME/Library/Application Support/macmini-ai-server/logs/grafana.log"
```

Use `prometheus` or `node_exporter` in place of `grafana` for the others.

## Turn it off

Set `monitoring_enabled` to false in the host variables and merge. This
stops managing the services but leaves them running. To stop them, run this
on the Mini.

```sh
for name in grafana prometheus node_exporter; do
  launchctl bootout "gui/$(id -u)/com.macmini-ai-server.$name"
  rm "$HOME/Library/LaunchAgents/com.macmini-ai-server.$name.plist"
done
```

History stays in the `monitoring` runtime directory until you delete it.
