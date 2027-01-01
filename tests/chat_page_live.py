"""Install the real Open WebUI with the role and use it. Only for a disposable Mac, such as in CI."""
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from simulated_mac import ANSIBLE, LocalServer

CHAT = "http://127.0.0.1:8080"
ADDRESS = "https://mini.example.ts.net"
MODEL_SERVER = ("127.0.0.1", 9931)


class ModelServer(BaseHTTPRequestHandler):
    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({"object": "list", "data": [{"id": "tiny", "object": "model"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.reply({"id": "1", "object": "chat.completion", "model": "tiny", "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hello from tiny"}}]})

    def log_message(self, *args):
        pass


def install():
    settings = dict(chat_page_url=ADDRESS, chat_page_tailscale_enabled=False, chat_page_servers=[
        dict(name="On", url="http://{}:{}/v1".format(*MODEL_SERVER)),
        # Nothing answers at this address, as with a PC that is off.
        dict(name="Off", url="http://192.0.2.1/v1")])
    with tempfile.NamedTemporaryFile("w", suffix=".yml") as playbook:
        json.dump([{"hosts": "macmini", "gather_facts": False, "roles": [str(ANSIBLE / "roles/bootstrap"),
                                                                       str(ANSIBLE / "roles/chat_page")]}], playbook)
        playbook.flush()
        return subprocess.run(["ansible-playbook", "-i", "inventory/macmini.yml", playbook.name, "-e", json.dumps(settings)],
                              cwd=ANSIBLE, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env=dict(os.environ, ANSIBLE_ROLES_PATH=str(ANSIBLE / "roles")))


def send(path, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    request = Request(CHAT + path, data=data, headers={"Content-Type": "application/json", "Origin": ADDRESS} | headers)
    with urlopen(request, timeout=60) as response:
        return response.headers, response.read()


def sign_in(email):
    """Open the page the way Tailscale forwards a visit. Return the user and the session cookies."""
    headers, user = send("/api/v1/auths/signin", {"email": "", "password": ""},
                         Tailscale_User_Login=email, Tailscale_User_Name="Visitor")
    return json.loads(user), headers.get_all("Set-Cookie")


class LiveChatPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = LocalServer(MODEL_SERVER, ModelServer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        if "CHAT_PAGE_RUNNING" not in os.environ:
            result = install()
            print(result.stdout[-1500:])
            assert result.returncode == 0
        cls.assert_first_claim_is_refused(cls())
        cls.owner, cls.cookies = sign_in("owner@example.com")
        cls.session = {"Cookie": "; ".join(cookie.split(";")[0] for cookie in cls.cookies)}

    def assert_refused(self, code, path, body=None, **headers):
        with self.assertRaises(HTTPError) as error:
            send(path, body, **headers)
        self.assertEqual(error.exception.code, code)

    def assert_first_claim_is_refused(self):
        """Before anyone has signed in, a visitor without an identity cannot take the administrator account."""
        self.assert_refused(403, "/api/v1/auths/signup", dict(name="x", email="x@example.com", password="Password-123"))

    def test_first_visitor_is_the_administrator_and_others_wait(self):
        self.assertEqual(self.owner["role"], "admin")
        self.assertEqual(sign_in("guest@example.com")[0]["role"], "pending")
        self.assertEqual(sign_in("owner@example.com")[0]["role"], "admin")

    def test_session_cookie_is_protected(self):
        session = next(cookie for cookie in self.cookies if cookie.startswith("token="))
        for protection in ("HttpOnly", "Secure", "SameSite=lax"):
            self.assertIn(protection.lower(), session.lower())

    def test_visitor_without_a_tailscale_identity_cannot_sign_in(self):
        self.assert_refused(400, "/api/v1/auths/signin", {"email": "owner@example.com", "password": "x"})
        with self.assertRaises(HTTPError) as error:
            send("/api/models")
        self.assertIn(error.exception.code, (401, 403))

    def test_models_stay_available_while_another_machine_is_off(self):
        models = json.loads(send("/api/models", **self.session)[1])["data"]
        tiny = next(model for model in models if model["id"] == "tiny")
        self.assertIn("On", [tag["name"] for tag in tiny["tags"]])

    def test_model_answers_a_chat(self):
        reply = json.loads(send("/api/chat/completions", {
            "model": "tiny", "stream": False, "messages": [{"role": "user", "content": "Hello"}]}, **self.session)[1])
        self.assertEqual(reply["choices"][0]["message"]["content"], "Hello from tiny")

    def test_page_opens(self):
        self.assertIn(b"Open WebUI", send("/")[1])

    def test_only_our_address_may_read_answers(self):
        self.assertEqual(send("/api/config")[0]["Access-Control-Allow-Origin"], ADDRESS)
        self.assertIsNone(send("/api/config", Origin="https://example.com")[0]["Access-Control-Allow-Origin"])

    def test_page_listens_on_loopback_only(self):
        output = subprocess.run(["lsof", "-nP", "-iTCP:8080", "-sTCP:LISTEN", "-Fn"],
                                check=True, text=True, stdout=subprocess.PIPE).stdout
        self.assertEqual({line[1:] for line in output.splitlines() if line.startswith("n")}, {"127.0.0.1:8080"})

    @unittest.skipIf("CHAT_PAGE_RUNNING" in os.environ, "needs the installed service")
    def test_second_run_changes_nothing(self):
        result = install()
        self.assertIn("changed=0 ", result.stdout)


if __name__ == "__main__":
    unittest.main()
