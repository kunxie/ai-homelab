"""Run the monitoring role on a simulated Mac."""
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest

from simulated_mac import ANSIBLE, SimulatedMac

SCRIPT = ANSIBLE / "roles/monitoring/files/disk-usage.sh"
SERVICES = ["node_exporter", "disk_usage", "mactop", "prometheus", "grafana"]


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


class MonitoringRole(SimulatedMac):
    settings = dict(model_server_enabled=False)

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
        self.assertEqual(self.tailscale_actions(), ["share 8443"])
        config = self.root / "config/monitoring"
        self.assertIn("http_addr = 127.0.0.1\n", (config / "grafana.ini").read_text())
        for name in ("mactop.json", "llama-cpp.json", "node-exporter-full.json", "nvidia-gpu.json", "vllm.json"):
            self.assertEqual((config / "dashboards" / name).read_bytes(),
                             (ANSIBLE / "roles/monitoring/files/dashboards" / name).read_bytes())
        self.assertEqual(config.stat().st_mode & 0o777, 0o700)

        self.assertIn("changed=0 ", self.apply())
        self.assertEqual(self.launchd_actions(), [])

        self.assertIn('targets: ["kuns-pc.tail86100a.ts.net:9835"]', (config / "prometheus.yml").read_text())

        # Changing one service's configuration leaves the others running.
        self.apply(monitoring_retention_time="7d", monitoring_pc_host="")
        self.assertNotIn("pc_node", (config / "prometheus.yml").read_text())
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


if __name__ == "__main__":
    unittest.main()
