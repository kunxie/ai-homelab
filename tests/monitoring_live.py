"""Check the running monitoring services after bootstrap. Reads only."""
import json
import subprocess
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

GRAFANA = "http://127.0.0.1:3000"
PORTS = {3000: "grafana", 9090: "prometheus", 9100: "node_exporter", 9101: "mactop"}

VIRTUAL = subprocess.run(["sysctl", "-n", "kern.hv_vmm_present"], check=True, text=True,
                         stdout=subprocess.PIPE).stdout.strip() == "1"
if VIRTUAL:
    del PORTS[9101]  # mactop cannot run without hardware sensors.


def get(path):
    with urlopen(GRAFANA + path, timeout=10) as response:
        return json.load(response)


class LiveMonitoring(unittest.TestCase):
    def test_every_panel_returns_data(self):
        panels = get("/api/dashboards/uid/mac-mini")["dashboard"]["panels"]
        self.assertTrue(panels)
        waiting = {f"{panel['title']}: {target['legendFormat']}": target["expr"]
                   for panel in panels for target in panel["targets"]}
        # Rates need several scrapes, 15 seconds apart.
        deadline = time.monotonic() + 90
        while waiting:
            for name, expr in list(waiting.items()):
                query = urlencode({"query": expr.replace("$__rate_interval", "1m")})
                reply = get(f"/api/datasources/proxy/uid/prometheus/api/v1/query?{query}")
                if reply["data"]["result"]:
                    self.assertEqual(len(reply["data"]["result"]), 1, name)
                    print(name, reply["data"]["result"][0]["value"][1])
                    del waiting[name]
            self.assertLess(time.monotonic(), deadline, f"no data: {list(waiting)}")
            time.sleep(3)

    def test_mactop_dashboard_is_the_home_page(self):
        self.assertEqual(get("/api/dashboards/home"), {"redirectUri": "/d/mactop-apple-silicon-v5"})
        self.assertTrue(get("/api/dashboards/uid/mactop-apple-silicon-v5")["dashboard"]["panels"])

    def test_pc_is_collected_and_has_dashboards(self):
        targets = get("/api/datasources/proxy/uid/prometheus/api/v1/targets")["data"]["activeTargets"]
        self.assertLessEqual({"pc_node", "pc_gpu", "vllm"}, {target["labels"]["job"] for target in targets})
        for uid in ("rYdddlPWk", "vlvPlrgnk", "b281712d-8bff-41ef-9f3f-71ad43c05e9b"):
            self.assertTrue(get(f"/api/dashboards/uid/{uid}")["dashboard"]["panels"])

    @unittest.skipIf(VIRTUAL, "mactop cannot run without hardware sensors")
    def test_mactop_reports_sensors(self):
        for expr in ("mactop_cpu_usage_percent", 'mactop_memory_gb{type="used"}', "mactop_soc_temp_celsius > 0",
                     'mactop_power_watts{component="total"} > 0', "mactop_gpu_freq_mhz"):
            reply = get(f"/api/datasources/proxy/uid/prometheus/api/v1/query?{urlencode({'query': expr})}")
            self.assertEqual(len(reply["data"]["result"]), 1, expr)

    def test_prometheus_keeps_three_years_up_to_50_gb(self):
        flags = get("/api/datasources/proxy/uid/prometheus/api/v1/status/flags")["data"]
        self.assertEqual(flags["storage.tsdb.retention.time"], "3y")
        self.assertEqual(flags["storage.tsdb.retention.size"], "50GiB")

    def test_services_listen_on_loopback_only(self):
        for port, name in PORTS.items():
            output = subprocess.run(
                ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fn"],
                check=True, text=True, stdout=subprocess.PIPE).stdout
            addresses = {line[1:] for line in output.splitlines() if line.startswith("n")}
            self.assertEqual(addresses, {f"127.0.0.1:{port}"}, name)

    def test_visitors_are_view_only(self):
        with self.assertRaises(HTTPError) as error:
            get("/api/admin/settings")
        self.assertIn(error.exception.code, (401, 403))


if __name__ == "__main__":
    unittest.main()
