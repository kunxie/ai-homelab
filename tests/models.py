"""Run the release playbook in an isolated HOME. CI uses one 1.2 MB public GGUF."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REAL = "--real-hf" in sys.argv
if REAL:
    sys.argv.remove("--real-hf")
FIXTURE = dict(repo="ggml-org/tiny-llamas", filename="stories260K.gguf",
               revision="99dd1a73db5a37100bd4ae633f4cfce6560e1567", size=1185376,
               sha256="047bf46455a544931cff6fef14d7910154c56afbc23ab1c5e56a72e69912c04b")


class ModelRole(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        root = self.home / "Library/Application Support/macmini-ai-server"
        self.models = root / "models"
        self.models.mkdir(parents=True)
        self.play = root / "releases" / ("a" * 64) / "ansible"
        shutil.copytree(Path(__file__).resolve().parents[1] / "ansible", self.play)
        self.model = FIXTURE.copy()
        self.cli = self.home / "hf"
        self.cli.write_text("""#!/bin/bash
set -eu
[[ "$1" == download ]]
if [[ "$2" == --help ]]; then exit 0; fi
[[ "$4" == --revision && "$6" == --local-dir ]]
mkdir -p "$7"
sleep 0.2
printf GGUF > "$7/$3"
""")
        self.cli.chmod(0o700)
        self.model.update(size=4, sha256=hashlib.sha256(b"GGUF").hexdigest())

    def apply(self, expect_success=True, **extra):
        catalog = self.play / "roles/model_downloads/files/catalog.json"
        catalog.write_text(json.dumps([self.model]))
        settings = dict(llama_runtime_enabled=False,
                        model_hf_cli=str(self.cli), **extra)
        result = subprocess.run(
            ["ansible-playbook", "-i", "inventory/localhost.yml", "site.yml",
             "-e", json.dumps(settings)], cwd=self.play, text=True, timeout=200,
            env=dict(os.environ, HOME=str(self.home), ANSIBLE_HOME=str(self.home / ".ansible"),
                     ANSIBLE_NOCOLOR="1"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, expect_success, result.stdout)
        return result.stdout

    def wait_for_download(self, expect_success=True, **extra):
        import time
        for _ in range(50):
            output = self.apply(expect_success, **extra)
            dest = self.models / self.model["filename"]
            if dest.exists() or "Require matching size" in output:
                return output
            time.sleep(0.1)
        self.fail("background hf download did not finish")

    def test_download_and_reuse(self):
        if REAL:
            self.model = FIXTURE.copy()
            self.cli = Path(shutil.which("hf"))
        part = self.models / (self.model["filename"] + ".part")
        part.write_bytes(b"legacy")
        self.assertIn("queued with hf download", self.apply())
        self.assertIn("downloaded", self.wait_for_download())
        data = (self.models / self.model["filename"]).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), self.model["sha256"])
        self.assertFalse(part.exists())
        second = self.apply()
        self.assertIn("reused", second)
        self.assertIn("changed=0 ", second)

    def test_failed_checksum_preserves_previous_file(self):
        dest = self.models / self.model["filename"]
        dest.write_bytes(b"previous")
        self.model["sha256"] = "0" * 64
        self.assertIn("queued with hf download", self.apply())
        self.assertIn("Require matching size", self.wait_for_download(False))
        self.assertEqual(dest.read_bytes(), b"previous")

    def test_disk_reserve(self):
        self.assertIn("Reserve free space", self.apply(False, model_reserve_bytes=10**18))


if __name__ == "__main__":
    unittest.main()
