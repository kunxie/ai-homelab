"""Check the running llama-server with a tiny model. CI puts that model in place first."""
import json
from pathlib import Path
import re
import subprocess
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SERVER = "http://127.0.0.1:9931"
GRAFANA = "http://127.0.0.1:3000"
MODEL = "stories260K"
HOST_VARS = Path(__file__).resolve().parents[1] / "ansible/inventory/host_vars/localhost.yml"
ADDRESS = re.search(r"^model_server_url: (\S+)$", HOST_VARS.read_text(), re.MULTILINE).group(1)


def send(path, body=None, origin=ADDRESS):
    """Send a request the way Tailscale forwards one from a browser."""
    headers = {"Host": ADDRESS.removeprefix("https://"), "Origin": origin,
               "Content-Type": "application/json", "Accept-Encoding": "gzip"}
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(SERVER + path, data=data, headers=headers), timeout=90) as response:
        return response.headers, response.read()


def models():
    return [model["id"] for model in json.loads(send("/models?reload=1")[1])["data"]]


class LiveModelServer(unittest.TestCase):
    chat = {"model": MODEL, "max_tokens": 8, "messages": [{"role": "user", "content": "Once upon a time"}]}

    def test_new_model_answers_a_chat(self):
        self.assertIn(MODEL, models())
        reply = json.loads(send("/v1/chat/completions", self.chat)[1])
        self.assertTrue(reply["choices"][0]["message"]["content"])

    def grafana(self, path):
        with urlopen(GRAFANA + path, timeout=10) as response:
            return json.load(response)

    def test_every_llama_cpp_panel_returns_data(self):
        panels = self.grafana("/api/dashboards/uid/llamacpp-monitoring")["dashboard"]["panels"]
        waiting = {f"{panel['type']} {panel['title']}: {target['legendFormat']}": target["expr"]
                   for panel in panels for target in panel.get("targets", [])}
        self.assertTrue(waiting)
        # A dashboard copied from elsewhere can name a data source that does not exist here.
        self.assertEqual({source["uid"] for panel in panels for source in
                          [panel.get("datasource")] + [target.get("datasource") for target in panel.get("targets", [])]
                          if source}, {"prometheus"})
        deadline = time.monotonic() + 90
        while waiting:
            # Rates need tokens written between two scrapes, 5 seconds apart.
            send("/v1/chat/completions", self.chat)
            for name, expr in list(waiting.items()):
                for variable, value in (("$__rate_interval", "1m"), ("$instance", ".*"), ("$model", ".*")):
                    expr = expr.replace(variable, value)
                query = urlencode({"query": expr})
                results = self.grafana(f"/api/datasources/proxy/uid/prometheus/api/v1/query?{query}")["data"]["result"]
                if results and results[0]["value"][1] != "NaN":
                    self.assertEqual([result["metric"]["model"] for result in results], [MODEL], name)
                    print(name, results[0]["value"][1])
                    del waiting[name]
            self.assertLess(time.monotonic(), deadline, f"no data: {list(waiting)}")
            time.sleep(2)

    def test_measuring_does_not_load_a_model(self):
        send("/v1/chat/completions", self.chat)
        send("/models/unload", {"model": MODEL})
        time.sleep(12)  # At least two scrapes.
        status = {model["id"]: model["status"]["value"] for model in json.loads(send("/models")[1])["data"]}
        self.assertEqual(status[MODEL], "unloaded")

    def test_chat_page_opens(self):
        self.assertIn("text/html", send("/")[0]["Content-Type"])

    def test_other_websites_are_refused(self):
        with self.assertRaises(HTTPError) as error:
            send("/v1/chat/completions", self.chat, origin="https://example.com")
        self.assertEqual(error.exception.code, 403)

    def test_visitors_cannot_download_models(self):
        with self.assertRaises(HTTPError) as error:
            send("/models", {"model": "ggml-org/tiny-llamas"})
        self.assertEqual(error.exception.code, 400)
        self.assertNotIn("ggml-org/tiny-llamas", models())

    def test_server_listens_on_loopback_only(self):
        output = subprocess.run(["lsof", "-nP", "-iTCP:9931", "-sTCP:LISTEN", "-Fn"],
                                check=True, text=True, stdout=subprocess.PIPE).stdout
        self.assertEqual({line[1:] for line in output.splitlines() if line.startswith("n")}, {"127.0.0.1:9931"})


if __name__ == "__main__":
    unittest.main()
