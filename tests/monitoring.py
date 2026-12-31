"""Run the monitoring role in an isolated HOME with simulated Homebrew, launchd and services."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import threading
import unittest

ANSIBLE = Path(__file__).resolve().parents[1] / "ansible"
SCRIPT = ANSIBLE / "roles/monitoring/files/disk-usage.sh"
SERVICES = ["node_exporter", "disk_usage", "mactop", "prometheus", "grafana"]
SYSCTL = """#!/bin/bash
[[ "$*" == '-n kern.hv_vmm_present' ]] || exec /usr/sbin/sysctl "$@"
if [[ -e $HOME/virtual ]]; then echo 1; else echo 0; fi
"""
BREW = """#!/bin/bash
set -eu
case "$1" in
  --prefix) echo "$HOME/brew" ;;
  list) cat "$HOME/packages" ;;
  install) shift 2; echo "$*" >> "$HOME/installs"; printf '%s\\n' "$@" >> "$HOME/packages"
    mkdir -p "$HOME/brew/opt/grafana/bin"; cp "$HOME/bin/grafana" "$HOME/brew/opt/grafana/bin/" ;;
  *) exit 2 ;;
esac
"""
GRAFANA = """#!/bin/bash
set -eu
[[ "$1 $2 $4 $6 $7 $8" == 'cli --homepath --pluginsDir plugins install prometheus' ]]
echo "$9" >> "$HOME/plugins"
mkdir -p "$5/prometheus"
echo "{\\"info\\": {\\"version\\": \\"$9\\"}}" > "$5/prometheus/plugin.json"
"""
LAUNCHCTL = """#!/bin/bash
set -eu
mkdir -p "$HOME/loaded"
case "$1" in
  print)
    if [[ $2 == gui/*/* ]]; then [[ -e $HOME/loaded/${2##*/} ]]; else [[ ! -e $HOME/no-desktop ]]; fi ;;
  bootstrap)
    if [[ -e $HOME/fail-start ]]; then exit 5; fi
    label=$(basename "$3" .plist)
    [[ -f $3 && ! -e $HOME/loaded/$label ]]
    touch "$HOME/loaded/$label"; echo "start ${label##*.}" >> "$HOME/launchd" ;;
  bootout) rm "$HOME/loaded/${2##*/}"; echo "stop ${2##*.}" >> "$HOME/launchd" ;;
  *) exit 2 ;;
esac
"""

# Stores the same JSON shape that `tailscale serve status --json` prints.
TAILSCALE = """#!/bin/bash
set -eu
[[ $1 == serve ]]
state="$HOME/shares.json"
case "$2 $3" in
  'status --json') if [[ -e $state ]]; then cat "$state"; else echo '{}'; fi ;;
  '--bg --https=443')
    echo share >> "$HOME/tailscale"
    printf '{"TCP":{"443":{"HTTPS":true}},"Web":{"mini.example.ts.net:443":{"Handlers":{"/":{"Proxy":"%s"}}}}}' "$4" > "$state" ;;
  '--https=443 off') echo unshare >> "$HOME/tailscale"; rm "$state" ;;
  *) exit 2 ;;
esac
"""


class Healthy(BaseHTTPRequestHandler):
    target = "2"
    metrics = "macmini_disk_usage_bytes"

    def do_GET(self):
        body = json.dumps({"metrics": self.metrics, "data": {"result": [{"value": [0, self.target]}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class DiskUsageScript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "folder with spaces"
        self.metrics = self.root / "prometheus"
        self.metrics.mkdir(parents=True)
        self.output = self.root / "disk_usage.prom"

    def write(self, path, megabytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(megabytes * 1024 * 1024))

    def measure(self):
        return subprocess.run(["/bin/bash", SCRIPT, self.root / "models", self.metrics, self.output],
                              text=True, stderr=subprocess.PIPE)

    def megabytes(self):
        lines = [line for line in self.output.read_text().splitlines() if not line.startswith("#")]
        return {line.split('"')[1]: round(int(line.split()[-1]) / 1024 / 1024) for line in lines}

    def test_finished_models_downloads_and_metrics_are_separate(self):
        self.write(self.root / "models/finished/model.gguf", 3)
        self.write(self.root / "models/.hf-staging/abc/.cache/part.incomplete", 2)
        self.write(self.metrics / "wal/0", 1)
        self.assertEqual(self.measure().returncode, 0)
        self.assertEqual(self.megabytes(), {"models": 3, "model_downloads": 2, "metrics": 1})
        self.assertEqual([path.name for path in self.root.glob("disk_usage*")], ["disk_usage.prom"])

    def test_no_models_yet_counts_as_zero(self):
        self.assertEqual(self.measure().returncode, 0)
        self.assertEqual(self.megabytes(), {"models": 0, "model_downloads": 0, "metrics": 0})

    def test_failed_measurement_is_reported_and_keeps_the_last_result(self):
        self.output.write_text("last result")
        self.metrics.rmdir()
        result = self.measure()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No such file", result.stderr)
        self.assertEqual(self.output.read_text(), "last result")


class MonitoringRole(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "Library/Application Support/macmini-ai-server"
        self.agents = self.home / "Library/LaunchAgents"
        (self.home / "bin").mkdir()
        (self.home / "packages").write_text("git\n")
        for name, script in (("brew", BREW), ("sysctl", SYSCTL), ("launchctl", LAUNCHCTL),
                             ("tailscale", TAILSCALE), ("grafana", GRAFANA)):
            path = self.home / "bin" / name
            path.write_text(script)
            path.chmod(0o700)
        self.handler = type("Handler", (Healthy,), {})
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def apply(self, *flags, expect_success=True, playbook="site.yml", **extra):
        settings = dict(llama_runtime_enabled=False, monitoring_health_retries=2,
                        monitoring_node_exporter_port=self.port,
                        monitoring_mactop_port=self.port,
                        monitoring_prometheus_port=self.port,
                        monitoring_grafana_port=self.port,
                        monitoring_tailscale_cli=str(self.home / "bin/tailscale")) | extra
        result = subprocess.run(
            ["ansible-playbook", "-i", "inventory/localhost.yml", playbook,
             "-e", json.dumps(settings), *flags], cwd=ANSIBLE, text=True, timeout=100,
            env=dict(os.environ, HOME=str(self.home), ANSIBLE_HOME=str(self.home / ".ansible"),
                     ANSIBLE_NOCOLOR="1", PATH=f"{self.home}/bin:{os.environ['PATH']}"),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, expect_success, result.stdout)
        return result.stdout

    def apply_sharing(self, **options):
        """Run only the sharing tasks, which is much faster than the whole role."""
        playbook = self.home / "sharing.yml"
        playbook.write_text(json.dumps([{"hosts": "localhost", "gather_facts": False, "tasks": [
            {"include_role": {"name": str(ANSIBLE / "roles/monitoring"), "tasks_from": "tailscale.yml"}}]}]))
        return self.apply(playbook=str(playbook), **options)

    def launchd_actions(self):
        log = self.home / "launchd"
        actions = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return actions

    def test_preview_changes_nothing(self):
        self.assertIn("Would install node_exporter, mactop, prometheus, grafana", self.apply("--check"))
        self.assertFalse(self.root.exists())
        self.assertFalse(self.agents.exists())
        self.assertFalse((self.home / "installs").exists())

    def test_services_are_installed_once_and_restarted_only_when_needed(self):
        self.apply()
        self.assertEqual((self.home / "installs").read_text(), "node_exporter mactop prometheus grafana\n")
        self.assertEqual(self.launchd_actions(), [f"start {name}" for name in SERVICES])
        for name in SERVICES:
            agent = plistlib.loads((self.agents / f"com.macmini-ai-server.{name}.plist").read_bytes())
            self.assertTrue(agent["RunAtLoad"])
            if name == "disk_usage":
                self.assertEqual(agent["StartInterval"], 300)
                self.assertNotIn("KeepAlive", agent)
                subprocess.run(agent["ProgramArguments"], check=True)
                self.assertTrue((self.root / "monitoring/textfile/disk_usage.prom").exists())
            else:
                self.assertTrue(agent["KeepAlive"])
            if name in ("node_exporter", "prometheus"):
                self.assertIn(f"--web.listen-address=127.0.0.1:{self.port}", agent["ProgramArguments"])
            if name == "mactop":
                self.assertEqual(agent["ProgramArguments"][-2:], ["--prometheus", f"127.0.0.1:{self.port}"])
                self.assertEqual(agent["StandardOutPath"], "/dev/null")
        self.assertEqual(self.tailscale_actions(), ["share"])
        config = self.root / "config/monitoring"
        self.assertIn("http_addr = 127.0.0.1\n", (config / "grafana.ini").read_text())
        self.assertEqual((config / "dashboards/mactop.json").read_bytes(),
                         (ANSIBLE / "roles/monitoring/files/dashboards/mactop.json").read_bytes())
        self.assertEqual(config.stat().st_mode & 0o777, 0o700)

        self.assertIn("changed=0 ", self.apply())
        self.assertEqual(self.launchd_actions(), [])

        # Changing one service's configuration leaves the others running.
        self.apply(monitoring_retention_time="7d")
        self.assertEqual(self.launchd_actions(), ["stop prometheus", "start prometheus"])

    def test_interrupted_restart_is_recovered(self):
        self.apply()
        self.launchd_actions()
        (self.home / "loaded/com.macmini-ai-server.grafana").unlink()
        self.apply()
        self.assertEqual(self.launchd_actions(), ["start grafana"])

    def test_plugin_is_installed_once_and_a_new_version_restarts_grafana(self):
        self.apply(monitoring_prometheus_plugin_version="1.0.0")
        self.apply(monitoring_prometheus_plugin_version="1.0.0")
        self.launchd_actions()
        self.apply(monitoring_prometheus_plugin_version="1.0.1")
        self.assertEqual((self.home / "plugins").read_text(), "1.0.0\n1.0.1\n")
        self.assertEqual(self.launchd_actions(), ["stop grafana", "start grafana"])

    def test_virtual_mac_runs_everything_except_mactop(self):
        (self.home / "virtual").touch()
        self.handler.target = "1"
        self.assertIn("lack the hardware sensors", self.apply())
        self.assertEqual(self.launchd_actions(), ["start node_exporter", "start disk_usage", "start prometheus", "start grafana"])
        self.assertNotIn("mactop", (self.root / "config/monitoring/prometheus.yml").read_text())

    def test_missing_desktop_session_is_reported(self):
        (self.home / "no-desktop").touch()
        self.assertIn("Log in to the Mac desktop", self.apply(expect_success=False))
        self.assertFalse(self.agents.exists())

    def test_one_unreachable_collector_fails_the_deployment(self):
        self.handler.target = "1"
        self.assertIn("Wait until Grafana can read", self.apply(expect_success=False))

    def test_missing_disk_usage_fails_the_deployment(self):
        self.handler.metrics = ""
        self.assertIn("Wait until the service is healthy", self.apply(expect_success=False))

    def tailscale_actions(self):
        log = self.home / "tailscale"
        return log.read_text().splitlines() if log.exists() else []

    def test_grafana_is_shared_once_and_can_be_unshared(self):
        self.apply_sharing()
        self.assertIn(f'"Proxy":"http://127.0.0.1:{self.port}"', (self.home / "shares.json").read_text())
        self.assertIn("changed=0 ", self.apply_sharing())
        self.assertEqual(self.tailscale_actions(), ["share"])
        self.apply_sharing(monitoring_tailscale_enabled=False)
        self.assertEqual(self.tailscale_actions(), ["share", "unshare"])

    def assert_share_is_left_alone(self, **share):
        share = {"TCP": {"443": {"HTTPS": True}}} | share
        (self.home / "shares.json").write_text(json.dumps(share))
        self.assertIn("already used by another service or is public", self.apply_sharing(expect_success=False))
        self.assertEqual(json.loads((self.home / "shares.json").read_text()), share)
        self.assertEqual(self.tailscale_actions(), [])

    def test_another_shared_proxy_is_not_replaced(self):
        self.assert_share_is_left_alone(
            Web={"mini.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}}}})

    def test_shared_files_are_not_replaced(self):
        self.assert_share_is_left_alone(
            Web={"mini.example.ts.net:443": {"Handlers": {"/": {"Path": "/tmp"}}}})

    def test_shared_tcp_port_is_not_replaced(self):
        self.assert_share_is_left_alone(TCP={"443": {"TCPForward": "127.0.0.1:1"}})

    def test_public_share_is_rejected(self):
        self.assert_share_is_left_alone(
            Web={"mini.example.ts.net:443": {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{self.port}"}}}},
            AllowFunnel={"mini.example.ts.net:443": True})

    def test_missing_tailscale_keeps_grafana_local(self):
        self.assertIn("available only on this Mac", self.apply_sharing(monitoring_tailscale_cli="/nonexistent"))


if __name__ == "__main__":
    unittest.main()
