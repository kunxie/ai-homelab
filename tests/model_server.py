"""Run the model server role on a simulated Mac."""
import json
import plistlib
import unittest

from simulated_mac import SimulatedMac

ADDRESS = "https://mini.example.ts.net"


class ModelServerRole(SimulatedMac):
    settings = dict(monitoring_enabled=False, model_server_url=ADDRESS)

    def setUp(self):
        super().setUp()
        self.settings = dict(self.settings, model_server_port=self.port)
        self.handler.served = ["chat", "audio"]

    def add_model(self, name, *files):
        folder = self.root / "models" / name
        folder.mkdir(parents=True)
        for file in files:
            (folder / file).touch()

    def test_server_is_private_and_started_once(self):
        self.apply()
        agent = plistlib.loads((self.agents / "com.macmini-ai-server.llama_server.plist").read_bytes())
        self.assertTrue(agent["RunAtLoad"] and agent["KeepAlive"])
        command = agent["ProgramArguments"]
        options = dict(zip(command, command[1:]))
        self.assertEqual(options["--host"], "127.0.0.1")
        self.assertEqual(options["--cors-origins"], ADDRESS)
        self.assertEqual(options["--models-max"], "1")
        self.assertIn("HF_ENDPOINT=http://127.0.0.1:1/", command)
        self.assertEqual(self.tailscale_actions(), ["share 8444"])
        self.assertIn("changed=0 ", self.apply())
        self.assertEqual(self.launchd_actions(), ["start llama_server"])

    def test_ready_models_are_listed_through_the_public_address(self):
        self.add_model("chat", "chat.gguf")
        self.add_model("audio", "audio.gguf", "mmproj-audio.gguf")
        self.add_model("half", "mmproj-half.gguf")
        self.add_model(".hf-staging/abc", "unverified.gguf")
        self.assertIn("Serving audio, chat.", self.apply())
        targets = json.loads((self.root / "config/llama-models.json").read_text())
        self.assertEqual([target["labels"] for target in targets], [
            {"model": name, "__param_model": name} for name in ("audio", "chat")])
        request = self.handler.requests["/models?reload=1"]
        self.assertEqual(request["Host"], "mini.example.ts.net")
        self.assertEqual(request["Origin"], ADDRESS)

    def test_model_missing_from_the_server_fails_the_deployment(self):
        self.add_model("forgotten", "forgotten.gguf")
        self.assertIn("does not list forgotten", self.apply(expect_success=False))
        self.assertEqual(self.tailscale_actions(), [])

    def test_grafana_moves_off_the_port_of_the_model_server(self):
        grafana = f"http://127.0.0.1:{self.port}"
        (self.home / "shares.json").write_text(json.dumps(
            {"TCP": {"8444": {"HTTPS": True}},
             "Web": {"mini.example.ts.net:8444": {"Handlers": {"/": {"Proxy": grafana}}}}}))
        # Both services need their own address here, as they have on the Mini.
        server_port = self.serve_again()
        self.apply(monitoring_enabled=True, model_server_port=server_port)
        self.assertEqual(self.tailscale_actions(), ["share 8443", "unshare 8444", "share 8444"])
        web = json.loads((self.home / "shares.json").read_text())["Web"]
        self.assertEqual({address: site["Handlers"]["/"]["Proxy"] for address, site in web.items()}, {
            "mini.example.ts.net:8444": f"http://127.0.0.1:{server_port}",
            "mini.example.ts.net:8443": grafana})


if __name__ == "__main__":
    unittest.main()
