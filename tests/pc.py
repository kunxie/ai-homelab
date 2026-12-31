"""Run the PC playbook with a simulated Docker. It does not need the PC or a GPU."""
import json
import os
import subprocess
import unittest

from simulated_mac import ANSIBLE, SimulatedMac

ADDRESS = "https://pc.example.ts.net"
UNAME = """#!/bin/bash
if [[ "$*" == -r && ! -e $HOME/other-system ]]; then echo 6.18.0-microsoft-standard-WSL2; else exec /usr/bin/uname "$@"; fi
"""
# A container is replaced only when its definition changes, as with real Compose.
DOCKER = """#!/bin/bash
set -eu
if [[ $1 == version ]]; then [[ ! -e $HOME/no-docker ]]; exit; fi
[[ "$1 $2" == 'compose --file' && -f $3 ]]
case "$4" in
  pull) echo pull >> "$HOME/docker" ;;
  run) if [[ -e $HOME/no-gpu ]]; then echo 'Available devices:'; else echo 'CUDA0: NVIDIA GeForce RTX 3090 Ti'; fi ;;
  ps) if [[ -e $HOME/container ]]; then cat "$HOME/container"; fi ;;
  up)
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

    def configure(self, *flags, **options):
        settings = dict(model_names=[], model_hf_cli=str(self.home / "bin/hf"),
                        pc_llama_port=self.port, pc_llama_url=ADDRESS) | options
        return self.apply(*flags, playbook="pc.yml", machine="pc", **settings)

    def starts(self):
        log = self.home / "docker"
        return log.read_text().splitlines().count("start") if log.exists() else 0

    def definition(self):
        return (self.data / "config/llama-server/compose.yaml").read_text()

    def test_server_is_private_on_the_gpu_and_started_once(self):
        self.configure()
        definition = self.definition()
        self.assertIn(f'"127.0.0.1:{self.port}:8080"', definition)
        self.assertIn("/models:ro", definition)
        self.assertIn("--n-gpu-layers\n      - all\n      - --fit\n      - \"off\"", definition)
        self.assertIn(f"--cors-origins\n      - \"{ADDRESS}\"", definition)
        self.assertRegex(definition, r"image: \S+@sha256:[0-9a-f]{64}\n")
        self.assertIn("changed=0 ", self.configure())
        self.assertEqual(self.starts(), 1)

    def test_changed_setting_replaces_the_container(self):
        self.configure()
        self.assertNotIn("changed=0 ", self.configure(pc_llama_context_tokens=4096))
        self.assertEqual(self.starts(), 2)

    def test_server_is_not_started_without_the_gpu(self):
        (self.home / "no-gpu").touch()
        self.assertIn("cannot use the NVIDIA GPU", self.configure(expect_success=False))
        self.assertEqual(self.starts(), 0)

    def test_stopped_docker_is_explained(self):
        (self.home / "no-docker").touch()
        self.assertIn("Start Docker Desktop on Windows", self.configure(expect_success=False))

    def test_ready_model_missing_from_the_server_fails(self):
        folder = self.data / "models/chat"
        folder.mkdir(parents=True)
        (folder / "chat.gguf").touch()
        self.assertIn("does not list chat", self.configure(expect_success=False))
        self.handler.served = ["chat"]
        self.assertIn("Serving chat.", self.configure())

    def test_playbook_refuses_to_run_on_another_machine(self):
        (self.home / "other-system").touch()
        self.assertIn("Run this in Ubuntu on the PC", self.configure(expect_success=False))
        self.assertFalse(self.data.exists())

    def test_preview_changes_nothing(self):
        self.configure("--check")
        self.assertFalse(self.data.exists())

    def test_chosen_models_are_in_the_catalog(self):
        """Read the real settings of every machine."""
        catalog = json.loads((ANSIBLE / "roles/model_downloads/files/catalog.json").read_text())
        for machine in ("macmini", "pc"):
            result = subprocess.run(["ansible-inventory", "-i", f"inventory/{machine}.yml", "--host", machine],
                                    cwd=ANSIBLE, check=True, text=True, stdout=subprocess.PIPE,
                                    env=dict(os.environ, ANSIBLE_HOME=str(self.home / ".ansible")))
            names = json.loads(result.stdout)["model_names"]
            self.assertTrue(names)
            self.assertLessEqual(set(names), {model["folder"] for model in catalog}, machine)


if __name__ == "__main__":
    unittest.main()
