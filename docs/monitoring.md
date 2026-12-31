# Monitoring

The Mini's Prometheus and Grafana collect and show both machines. The PC runs only
[exporters](pc-plan.md#monitoring). The rest of this page covers the Mini.

[mactop](https://github.com/metaspartan/mactop) reads GPU, power, temperature,
CPU and memory figures from Apple Silicon. node_exporter adds free disk space
and uptime. Prometheus collects both every 15 seconds and Grafana charts them.
mactop needs real hardware sensors, so it is skipped on virtual Macs such as CI.
Ansible installs all four through Homebrew and runs them as LaunchAgents of the
login user.

## Open the dashboard

From a device on the tailnet, open <https://kuns-mac-mini.tail86100a.ts.net:8443>.
The home page is the mactop dashboard. Open Dashboards, then Mac mini health,
for free disk space, uptime and network use. Its **Disk used by** panel separates
models, unfinished model downloads and metrics from everything else. A small
scheduled script measures those folders every 5 minutes. **llama.cpp
Monitoring** shows speed, tokens, requests and cache reuse for each model. Only the
loaded model reports numbers, and its first answer after loading may be missed.

Three more dashboards show the [PC](pc-plan.md): **vLLM**, **Nvidia GPU Metrics** and **Node
Exporter Full**. In the last one, choose the job `pc_node`. They show gaps while the PC is off, and
**vLLM** stays empty until vLLM first runs. `monitoring_pc_host` sets its address.

Grafana listens only on the Mini. Ansible uses
[Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) to
share it inside the tailnet, never on the public internet. Grafana is view-only
and has no accounts or passwords, so tailnet access rules decide who can see it.
Any device allowed to reach the Mini on TCP 8443 can view the charts.

Set `monitoring_tailscale_enabled` to false in the host variables and merge to
stop sharing. Deployment stops without changing anything if port 8443 already
shares another service. Without Tailscale installed, Grafana stays local.

## Change it

Edit files in `ansible/roles/monitoring/` and merge a pull request. The
health dashboard is `templates/dashboards/mac-mini.json.j2`. The mactop one is an
unchanged copy of [dashboard 26047](https://grafana.com/grafana/dashboards/26047),
revision 1. The llama.cpp one is a copy of the
[xsrv dashboard](https://github.com/nodiscc/xsrv/blob/3436679d5eb254cdb568997b260a8504c8c162fd/roles/monitoring/grafana/files/var_lib_grafana_dashboards_llamacpp.json)
(GPL-3.0) that reads our Prometheus and names the model in each legend. The PC's are
[vLLM's own](https://github.com/vllm-project/vllm/blob/v0.36.0/examples/observability/prometheus_grafana/grafana.json)
(Apache-2.0) with its saved example choices removed, and unchanged copies of
[14574](https://grafana.com/grafana/dashboards/14574) revision 21 and
[1860](https://grafana.com/grafana/dashboards/1860) revision 46. mactop's Total Power gauge treats 92 W as full scale. A deployment restarts
only the services whose configuration changed. Prometheus keeps up to
3 years or 50 GB of history, whichever is reached first.

Grafana downloads nothing by itself. Ansible installs its Prometheus plugin at
the version pinned in `monitoring_prometheus_plugin_version`.

## Operation

The services need a desktop login. After a reboot they start once the user
logs in, which FileVault also requires. Deployment fails with a message if
nobody is logged in. Homebrew upgrades take effect after a service restarts.

```sh
launchctl print "gui/$(id -u)/com.macmini-ai-server.grafana" | grep state
launchctl kickstart -k "gui/$(id -u)/com.macmini-ai-server.grafana"
tail "$HOME/Library/Application Support/macmini-ai-server/logs/grafana.log"
```

Use `prometheus`, `mactop` or `node_exporter` in place of `grafana` for the others.

## Turn it off

First stop sharing as described above. Then set `monitoring_enabled` to
false in the host variables and merge. This
stops managing the services but leaves them running. To stop them, run this
on the Mini.

```sh
for name in grafana prometheus mactop node_exporter; do
  launchctl bootout "gui/$(id -u)/com.macmini-ai-server.$name"
  rm "$HOME/Library/LaunchAgents/com.macmini-ai-server.$name.plist"
done
```

History stays in the `monitoring` runtime directory until you delete it.
