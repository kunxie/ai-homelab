"""Run the chat page role from a staged release on a simulated Mac. Nothing is downloaded."""
import json
import plistlib
import shutil
import subprocess
import unittest

from simulated_mac import ANSIBLE, SimulatedMac

ADDRESS = "https://mini.example.ts.net"
# The installed program prints its settings, so a test can read what it would receive.
UV = """#!/bin/bash
set -eu
app=${@: -1}
case "$1" in
  venv) [[ "$2 $3 $4" == '--clear --python 3.12' ]] || exit 2; rm -rf "$app"; mkdir -p "$app/bin" ;;
  pip)
    [[ "$*" == *' --require-hashes '* && ! -e $HOME/fail-install ]] || exit 1
    program="$(dirname "$4")/open-webui"
    printf '#!/bin/bash\\necho "arguments=$*"\\nenv\\n' > "$program"; chmod +x "$program"
    echo install >> "$HOME/installs" ;;
esac
"""


class ChatPage(SimulatedMac):
    def setUp(self):
        super().setUp()
        # Large downloads happen only in a release staged by the deployment receiver.
        self.ansible = self.root / "releases" / ("a" * 64) / "ansible"
        shutil.copytree(ANSIBLE, self.ansible, symlinks=True)
        (self.home / "packages").write_text("uv\n")
        uv = self.home / "brew/bin/uv"
        uv.parent.mkdir(parents=True)
        uv.write_text(UV)
        uv.chmod(0o700)
        self.chat = self.root / "open-webui"
        self.model_port = self.serve_again()
        self.settings = dict(
            monitoring_enabled=False, model_downloads_enabled=False, model_server_port=self.model_port,
            model_server_url=f"{ADDRESS}:8444", chat_page_port=self.port, chat_page_url=ADDRESS,
            chat_page_health_retries=2,
            chat_page_servers=[dict(name="Mac mini", url="http://127.0.0.1:1/v1"), dict(name="PC", url="https://pc/v1")])

    def installs(self):
        log = self.home / "installs"
        return log.read_text().split() if log.exists() else []

    def share_the_model_server_on_443(self):
        """Start from what the Mini shared before it had a chat page."""
        shares = {"TCP": {"443": {"HTTPS": True}}, "Web": {"mini.example.ts.net:443": {
            "Handlers": {"/": {"Proxy": f"http://127.0.0.1:{self.model_port}"}}}}}
        (self.home / "shares.json").write_text(json.dumps(shares))
        return shares

    def shares(self):
        return json.loads((self.home / "shares.json").read_text())

    def test_second_deployment_changes_nothing(self):
        self.apply()
        key = (self.chat / "session-key").read_text()
        self.assertIn("changed=0 ", self.apply())
        self.assertEqual(self.installs(), ["install"])
        self.assertEqual(self.launchd_actions(), ["start open_webui", "start llama_server"])
        self.assertEqual((self.chat / "session-key").read_text(), key)
        self.assertEqual((self.chat / "session-key").stat().st_mode & 0o777, 0o600)
        agent = plistlib.loads((self.agents / "com.macmini-ai-server.open_webui.plist").read_bytes())
        self.assertNotIn(key, str(agent))

    def test_program_receives_its_settings(self):
        self.apply()
        output = subprocess.run([self.chat / "start.sh"], check=True, text=True, stdout=subprocess.PIPE).stdout
        settings = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
        self.assertEqual(settings["arguments"], f"serve --host 127.0.0.1 --port {self.port}")
        self.assertEqual(settings["WEBUI_SECRET_KEY"], (self.chat / "session-key").read_text())
        self.assertEqual(settings["DATA_DIR"], str(self.chat / "data"))
        self.assertEqual(settings["CORS_ALLOW_ORIGIN"], ADDRESS)
        self.assertEqual(settings["WEBUI_SESSION_COOKIE_SECURE"], "true")
        self.assertEqual(settings["OPENAI_API_BASE_URLS"], "http://127.0.0.1:1/v1;https://pc/v1")
        self.assertEqual(settings["OPENAI_API_KEYS"], ";")
        names = {index: server["tags"][0]["name"] for index, server in json.loads(settings["OPENAI_API_CONFIGS"]).items()}
        self.assertEqual(names, {"0": "Mac mini", "1": "PC"})

    def test_chat_page_takes_port_443_from_the_model_server(self):
        self.share_the_model_server_on_443()
        self.apply()
        self.assertEqual(self.tailscale_actions(), ["share 8444", "unshare 443", "share 443"])
        web = {address: site["Handlers"]["/"]["Proxy"] for address, site in self.shares()["Web"].items()}
        self.assertEqual(web, {"mini.example.ts.net:443": f"http://127.0.0.1:{self.port}",
                               "mini.example.ts.net:8444": f"http://127.0.0.1:{self.model_port}"})

    def test_failed_installation_changes_no_address(self):
        shares = self.share_the_model_server_on_443()
        (self.home / "fail-install").touch()
        self.apply(expect_success=False)
        self.assertEqual(self.shares(), shares)
        self.assertEqual(self.launchd_actions(), [])

    def test_failed_update_keeps_the_running_version(self):
        self.apply()
        running = (self.chat / "start.sh").read_text()
        self.launchd_actions()
        packages = self.ansible / "roles/chat_page/files/requirements.txt"
        packages.write_text(packages.read_text() + "# new version\n")
        (self.home / "fail-install").touch()
        self.apply(expect_success=False)
        self.assertEqual((self.chat / "start.sh").read_text(), running)
        self.assertEqual(self.launchd_actions(), [])

        (self.home / "fail-install").unlink()
        self.apply()
        self.assertEqual(self.launchd_actions(), ["stop open_webui", "start open_webui"])
        self.assertEqual(len(list(self.chat.glob("app-*"))), 1)

    def test_checkout_outside_a_release_installs_nothing(self):
        self.ansible = ANSIBLE
        self.apply()
        self.assertFalse(self.chat.exists())


if __name__ == "__main__":
    unittest.main()
