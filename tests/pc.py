"""Run the PC playbook with a simulated Docker. It does not need the PC or a GPU."""
import json
import os
import subprocess
import unittest

from simulated_mac import ANSIBLE, SimulatedMac

ADDRESS = "https://pc.example.ts.net"
CATALOG = json.loads((ANSIBLE / "roles/model_downloads/files/catalog.json").read_text())
UNAME = """#!/bin/bash
if [[ "$*" == -r && ! -e $HOME/other-system ]]; then echo 6.18.0-microsoft-standard-WSL2; else exec /usr/bin/uname "$@"; fi
"""
# A container is replaced only when its definition changes, as with real Compose.
DOCKER = """#!/bin/bash
set -eu
case "$1" in
  version) [[ ! -e $HOME/no-docker ]]; exit ;;
  image) grep -qxF "$3" "$HOME/images" 2>/dev/null; exit ;;
  pull) echo "$3" >> "$HOME/images"; echo pull >> "$HOME/docker"; exit ;;
esac
[[ "$1 $2" == 'compose --file' && -f $3 ]]
case "$4" in
  run) if [[ -e $HOME/no-gpu ]]; then echo 'Available devices:'; else echo 'CUDA0: NVIDIA GeForce RTX 3090 Ti'; fi ;;
  ps) if [[ -e $HOME/container ]]; then cat "$HOME/container"; fi ;;
  logs) echo 'CUDA out of memory' ;;
  up)
    [[ " $* " == *' --remove-orphans '* ]]
    if [[ -e $HOME/fail-start ]]; then exit 1; fi
    id=$(cksum < "$3")
    if [[ ! -e $HOME/container || $(cat "$HOME/container") != "$id" ]]; then
      echo "$id" > "$HOME/container"; echo start >> "$HOME/docker"
    fi ;;
  *) exit 2 ;;
esac
"""


class PC(SimulatedMac):
    def setUp(self):
        super().setUp()
        for name, script in (("uname", UNAME), ("docker", DOCKER), ("hf", "#!/bin/bash\n")):
            path = self.home / "bin" / name
            path.write_text(script)
            path.chmod(0o700)
        self.data = self.home / ".local/share/ai-homelab"
        self.handler.served = ["gpt-oss-20b"]

    def configure(self, *flags, **options):
        """Run only the server role. The real checksums would reject simulated model files."""
        settings = dict(model_hf_cli=str(self.home / "bin/hf"), pc_server_port=self.port,
                        pc_server_url=ADDRESS) | options
        return self.apply(*flags, playbook="pc.yml", machine="pc", **settings)

    def serve(self, *flags, **options):
        return self.configure("--start-at-task", "Require a known engine and, for vLLM, a chosen model",
                              *flags, **options)

    def add_vllm_model(self, skip=""):
        folder = self.data / "models/gpt-oss-20b"
        folder.mkdir(parents=True, exist_ok=True)
        for model in CATALOG:
            if model["folder"] == "gpt-oss-20b" and model["filename"] != skip:
                (folder / model["filename"]).touch()

    def docker_actions(self):
        log = self.home / "docker"
        return log.read_text().splitlines() if log.exists() else []

    def definition(self):
        return (self.data / "config/model-server/compose.yaml").read_text()

    def test_vllm_is_private_and_started_once(self):
        self.add_vllm_model()
        self.assertIn("Serving gpt-oss-20b.", self.serve())
        definition = self.definition()
        self.assertIn(f'"127.0.0.1:{self.port}:8080"', definition)
        self.assertIn("/models:ro", definition)
        self.assertIn("image: vllm/vllm-openai@sha256:", definition)
        self.assertIn('- "/models/gpt-oss-20b"\n', definition)
        self.assertIn('VLLM_NO_USAGE_STATS: "1"', definition)
        self.assertNotIn("allowed-origins", definition)
        self.assertIn("changed=0 ", self.serve())
        self.assertEqual(self.docker_actions(), ["pull", "start"])

    def test_vllm_waits_for_every_model_file(self):
        self.add_vllm_model(skip="tokenizer.json")
        self.assertIn("still downloading", self.serve())
        self.assertEqual(self.docker_actions(), ["pull"])
        self.add_vllm_model()
        self.serve()
        self.assertEqual(self.docker_actions(), ["pull", "start"])

    def test_failed_start_shows_the_server_log(self):
        self.add_vllm_model()
        (self.home / "fail-start").touch()
        self.assertIn("CUDA out of memory", self.serve(expect_success=False))

    def test_model_missing_from_vllm_fails(self):
        self.add_vllm_model()
        self.handler.served = []
        self.assertIn("vLLM does not list gpt-oss-20b", self.serve(expect_success=False))

    def test_engines_can_be_switched(self):
        self.add_vllm_model()
        self.serve()
        self.assertIn("Serving no models yet.", self.serve(pc_engine="llama_server"))
        definition = self.definition()
        self.assertNotIn("vllm", definition)
        self.assertIn(f"127.0.0.1:{self.port}:8080", definition)
        self.assertIn('--n-gpu-layers\n      - all\n      - --fit\n      - "off"', definition)
        self.assertIn(f'--cors-origins\n      - "{ADDRESS}"', definition)
        self.assertEqual(self.docker_actions(), ["pull", "start", "pull", "start"])

    def test_llama_server_is_not_started_without_the_gpu(self):
        (self.home / "no-gpu").touch()
        self.assertIn("cannot use the NVIDIA GPU", self.serve(expect_success=False, pc_engine="llama_server"))
        self.assertNotIn("start", self.docker_actions())

    def test_llama_server_must_list_every_ready_model(self):
        folder = self.data / "models/chat"
        folder.mkdir(parents=True)
        (folder / "chat.gguf").touch()
        self.assertIn("does not list chat", self.serve(expect_success=False, pc_engine="llama_server"))

    def test_wrong_engine_or_model_is_rejected(self):
        for options in (dict(pc_engine="typo"), dict(pc_vllm_model="typo")):
            self.assertIn("Set pc_engine to", self.serve(expect_success=False, **options))
        self.assertEqual(self.docker_actions(), [])

    def test_stopped_docker_is_explained(self):
        (self.home / "no-docker").touch()
        self.assertIn("Start Docker Desktop on Windows", self.serve(expect_success=False))

    def test_playbook_refuses_to_run_on_another_machine(self):
        (self.home / "other-system").touch()
        self.assertIn("Run this in Ubuntu on the PC", self.configure(expect_success=False))
        self.assertFalse(self.data.exists())

    def test_preview_changes_nothing(self):
        self.configure("--check")
        self.assertFalse(self.data.exists())

    def test_whole_playbook_works_without_models(self):
        self.assertIn("Serving no models yet.", self.configure(model_names=[], pc_engine="llama_server"))

    def test_chosen_models_are_in_the_catalog(self):
        """Read the real settings of every machine."""
        for machine in ("macmini", "pc"):
            result = subprocess.run(["ansible-inventory", "-i", f"inventory/{machine}.yml", "--host", machine],
                                    cwd=ANSIBLE, check=True, text=True, stdout=subprocess.PIPE,
                                    env=dict(os.environ, ANSIBLE_HOME=str(self.home / ".ansible")))
            names = json.loads(result.stdout)["model_names"]
            self.assertTrue(names)
            self.assertLessEqual(set(names), {model["folder"] for model in CATALOG}, machine)


if __name__ == "__main__":
    unittest.main()
