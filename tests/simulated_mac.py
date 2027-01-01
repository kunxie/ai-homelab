"""A temporary HOME with simulated Homebrew, launchd, Tailscale and services."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from socketserver import TCPServer
import subprocess
import tempfile
import threading
import unittest

ANSIBLE = Path(__file__).resolve().parents[1] / "ansible"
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
TAILSCALE = """#!/usr/bin/env python3
import json, os, sys
home = os.environ["HOME"]
path = home + "/shares.json"
state = json.load(open(path)) if os.path.exists(path) else {}
arguments = sys.argv[1:]
if arguments == ["serve", "status", "--json"]:
    print(json.dumps(state))
    sys.exit()
port = next(a for a in arguments if a.startswith("--https=")).split("=")[1]
address = "mini.example.ts.net:" + port
if arguments == ["serve", "--bg", "--https=" + port, arguments[-1]]:
    action = "share " + port
    state.setdefault("TCP", {})[port] = {"HTTPS": True}
    state.setdefault("Web", {})[address] = {"Handlers": {"/": {"Proxy": arguments[-1]}}}
elif arguments == ["serve", "--https=" + port, "off"]:
    action = "unshare " + port
    del state["TCP"][port], state["Web"][address]
else:
    sys.exit(2)
print(action, file=open(home + "/tailscale", "a"))
json.dump(state, open(path, "w"))
"""


class Healthy(BaseHTTPRequestHandler):
    target = "2"
    metrics = "macmini_disk_usage_bytes"
    served = []

    def do_GET(self):
        self.requests[self.path] = self.headers
        data = {"result": [{"value": [0, self.target]}]}
        if self.path.startswith(("/models", "/v1/models")):
            data = [{"id": name} for name in self.served]
        body = json.dumps({"metrics": self.metrics, "data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        """Skip HTTPServer's host name lookup, which can take 35 seconds on GitHub's Macs."""
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class SimulatedMac(unittest.TestCase):
    settings = {}  # Each test class turns off the roles it does not cover.
    ansible = ANSIBLE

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
        self.handler = type("Handler", (Healthy,), {"requests": {}})
        self.port = self.serve_again()

    def serve_again(self):
        """Start another simulated web service and return its port."""
        server = LocalServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def apply(self, *flags, expect_success=True, playbook="macmini.yml", machine="macmini", **extra):
        settings = dict(self.settings, llama_runtime_enabled=False,
                        monitoring_health_retries=2, launch_agent_health_retries=2,
                        monitoring_node_exporter_port=self.port,
                        monitoring_mactop_port=self.port,
                        monitoring_prometheus_port=self.port,
                        monitoring_grafana_port=self.port,
                        tailscale_share_cli=str(self.home / "bin/tailscale")) | extra
        result = subprocess.run(
            ["ansible-playbook", "-i", f"inventory/{machine}.yml", playbook,
             "-e", json.dumps(settings), *flags], cwd=self.ansible, text=True, timeout=100,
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

    def tailscale_actions(self):
        log = self.home / "tailscale"
        return log.read_text().splitlines() if log.exists() else []
