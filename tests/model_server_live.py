"""Check the running llama-server with a tiny model. CI puts that model in place first."""
import json
from pathlib import Path
import re
import subprocess
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SERVER = "http://127.0.0.1:9931"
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
