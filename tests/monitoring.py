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
SERVICES = ["node_exporter", "prometheus", "grafana"]
BREW = """#!/bin/bash
set -eu
case "$1" in
  --prefix) echo "$HOME/brew" ;;
  list) cat "$HOME/packages" ;;
  install) shift 2; echo "$*" >> "$HOME/installs"; printf '%s\\n' "$@" >> "$HOME/packages" ;;
  *) exit 2 ;;
esac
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


class Healthy(BaseHTTPRequestHandler):
    target = "1"

    def do_GET(self):
        body = json.dumps({"data": {"result": [{"value": [0, self.target]}]}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class MonitoringRole(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "Library/Application Support/macmini-ai-server"
        self.agents = self.home / "Library/LaunchAgents"
        (self.home / "bin").mkdir()
        (self.home / "packages").write_text("git\n")
        for name, script in (("brew", BREW), ("launchctl", LAUNCHCTL)):
            path = self.home / "bin" / name
            path.write_text(script)
            path.chmod(0o700)
        self.handler = type("Handler", (Healthy,), {})
        server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def apply(self, *flags, expect_success=True, **extra):
        settings = dict(llama_runtime_enabled=False, monitoring_health_retries=2,
                        monitoring_node_exporter_port=self.port,
                        monitoring_prometheus_port=self.port,
                        monitoring_grafana_port=self.port, **extra)
        result = subprocess.run(
            ["ansible-playbook", "-i", "inventory/localhost.yml", "site.yml",
             "-e", json.dumps(settings), *flags], cwd=ANSIBLE, text=True, timeout=100,
            env=dict(os.environ, HOME=str(self.home), ANSIBLE_HOME=str(self.home / ".ansible"),
                     ANSIBLE_NOCOLOR="1", PATH=f"{self.home}/bin:{os.environ['PATH']}"),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, expect_success, result.stdout)
        return result.stdout

    def launchd_actions(self):
        log = self.home / "launchd"
        actions = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return actions

    def test_preview_changes_nothing(self):
        self.assertIn("Would install node_exporter, prometheus, grafana", self.apply("--check"))
        self.assertFalse(self.root.exists())
        self.assertFalse(self.agents.exists())
        self.assertFalse((self.home / "installs").exists())

    def test_services_are_installed_once_and_restarted_only_when_needed(self):
        self.apply()
        self.assertEqual((self.home / "installs").read_text(), "node_exporter prometheus grafana\n")
        self.assertEqual(self.launchd_actions(), [f"start {name}" for name in SERVICES])
        for name in SERVICES:
            agent = plistlib.loads((self.agents / f"com.macmini-ai-server.{name}.plist").read_bytes())
            self.assertTrue(agent["RunAtLoad"] and agent["KeepAlive"])
            if name != "grafana":
                self.assertIn(f"--web.listen-address=127.0.0.1:{self.port}", agent["ProgramArguments"])
        config = self.root / "config/monitoring"
        self.assertIn("http_addr = 127.0.0.1\n", (config / "grafana.ini").read_text())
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

    def test_missing_desktop_session_is_reported(self):
        (self.home / "no-desktop").touch()
        self.assertIn("Log in to the Mac desktop", self.apply(expect_success=False))
        self.assertFalse(self.agents.exists())

    def test_unreachable_host_metrics_fail_the_deployment(self):
        self.handler.target = "0"
        self.assertIn("Wait until Prometheus is collecting", self.apply(expect_success=False))


if __name__ == "__main__":
    unittest.main()
