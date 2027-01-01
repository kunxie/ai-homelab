"""Run the release playbook in an isolated HOME. CI uses one 1.2 MB public GGUF."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

FIXTURE = dict(folder="stories260K", repo="ggml-org/tiny-llamas", filename="stories260K.gguf",
               revision="99dd1a73db5a37100bd4ae633f4cfce6560e1567", size=1185376,
               sha256="047bf46455a544931cff6fef14d7910154c56afbc23ab1c5e56a72e69912c04b")


class ModelRole(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        root = self.home / "Library/Application Support/macmini-ai-server"
        self.models = root / "models"
        self.jobs = root / "model-jobs"
        self.calls = self.home / "hf-calls"
        self.models.mkdir(parents=True)
        self.play = root / "releases" / ("a" * 64) / "ansible"
        shutil.copytree(Path(__file__).resolve().parents[1] / "ansible", self.play)
        self.model = FIXTURE.copy()
        self.other_models = []
        self.cli = self.home / "hf"
        self.cli.write_text("""#!/bin/bash
set -eu
[[ "$1" == download ]]
if [[ "$2" == --help ]]; then exit 0; fi
[[ "$4" == --revision && "$6" == --local-dir ]]
mkdir -p "$7"
echo "$3" >> "$HOME/hf-calls"
while [[ -e "$HOME/hold-download" ]]; do sleep 0.1; done
printf GGUF > "$7/$3"
""")
        self.cli.chmod(0o700)
        self.model.update(size=4, sha256=hashlib.sha256(b"GGUF").hexdigest())

    def apply(self, expect_success=True, **extra):
        catalog = self.play / "roles/model_downloads/files/catalog.json"
        catalog.write_text(json.dumps([self.model, *self.other_models]))
        settings = dict(llama_runtime_enabled=False, monitoring_enabled=False,
                        model_server_enabled=False, chat_page_enabled=False,
                        model_hf_cli=str(self.cli), model_names=[FIXTURE["folder"]]) | extra
        result = subprocess.run(
            ["ansible-playbook", "-i", "inventory/macmini.yml", "macmini.yml",
             "-e", json.dumps(settings)], cwd=self.play, text=True, timeout=200,
            env=dict(os.environ, HOME=str(self.home), ANSIBLE_HOME=str(self.home / ".ansible"),
                     # Ansible otherwise polls the login user's home, not the isolated HOME.
                     ANSIBLE_ASYNC_DIR=str(self.home / ".ansible_async"),
                     ANSIBLE_NOCOLOR="1"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, expect_success, result.stdout)
        return result.stdout

    def test_download_is_queued_once_and_verified_file_is_reused(self):
        part = self.models / (self.model["filename"] + ".part")
        part.write_bytes(b"legacy")
        self.apply()
        self.assertEqual(self.models.stat().st_mode & 0o777, 0o700)
        self.assertFalse(part.exists())
        job_file = self.home / "Library/Application Support/macmini-ai-server/model-jobs" / f"{self.model['sha256']}.json"
        self.assertTrue(json.loads(job_file.read_text())["jid"])
        dest = self.destination()
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(b"GGUF")
        second = self.apply()
        self.assertIn("already verified", second)
        self.assertIn("changed=0 ", second)

    def destination(self):
        return self.models / self.model["folder"] / self.model["filename"]

    def wait_for(self, condition, message):
        deadline = time.monotonic() + 30
        while not condition():
            self.assertLess(time.monotonic(), deadline, message)
            time.sleep(0.1)

    def download_count(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def job_finished(self):
        jid = json.loads((self.jobs / f"{self.model['sha256']}.json").read_text())["jid"]
        try:
            return "rc" in json.loads((self.home / ".ansible_async" / jid).read_text())
        except json.JSONDecodeError:
            return False  # Ansible is still writing the result.

    def test_completed_download_is_published_without_downloading_again(self):
        self.apply()
        self.wait_for(self.job_finished, "download did not finish")
        self.assertIn("downloaded and verified", self.apply())
        self.assertEqual(self.destination().read_bytes(), b"GGUF")
        self.assertEqual(self.destination().parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(list(self.jobs.iterdir()), [])
        self.assertIn("already verified", self.apply())
        self.assertEqual(self.download_count(), 1)

    def test_only_the_models_chosen_for_this_machine_are_downloaded(self):
        self.other_models = [dict(self.model, folder="other", filename="other.gguf", sha256="1" * 64)]
        self.assertNotIn("other.gguf is", self.apply())
        self.wait_for(self.job_finished, "download did not finish")
        self.assertEqual(self.calls.read_text().split(), [self.model["filename"]])

    def test_model_missing_from_the_catalog_is_rejected(self):
        self.assertIn("Not in the model catalog: typo.", self.apply(False, model_names=["typo"]))
        self.assertEqual(self.download_count(), 0)

    def test_missing_folder_or_one_outside_the_models_directory_is_rejected(self):
        self.model["folder"] = "../escape"
        self.assertIn("Validate the pinned model catalog", self.apply(False))
        del self.model["folder"]
        self.assertIn("Validate the pinned model catalog", self.apply(False))
        self.assertEqual(self.download_count(), 0)

    def test_running_download_is_kept_and_interrupted_download_is_retried(self):
        hold = self.home / "hold-download"
        hold.touch()
        self.addCleanup(hold.unlink, missing_ok=True)
        self.apply()
        self.wait_for(lambda: self.download_count() == 1, "download did not start")
        self.assertIn("download still running", self.apply())
        self.assertEqual(self.download_count(), 1)

        # A reboot also kills Ansible's wrapper, so no result is ever recorded.
        # Recreate that state by restoring the unfinished record after the kill.
        jid = json.loads((self.jobs / f"{self.model['sha256']}.json").read_text())["jid"]
        record = self.home / ".ansible_async" / jid
        unfinished = record.read_text()
        subprocess.run(["pkill", "-KILL", "-f", str(self.cli)], check=True)
        self.wait_for(self.job_finished, "killed download was not recorded")
        record.write_text(unfinished)
        hold.unlink()
        self.assertIn("queued with hf download", self.apply())
        self.wait_for(self.job_finished, "retry did not finish")
        self.assertIn("downloaded and verified", self.apply())
        self.assertEqual(self.download_count(), 2)

    def test_failed_checksum_preserves_previous_file(self):
        dest = self.destination()
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(b"previous")
        self.model["sha256"] = "0" * 64
        self.assertIn("queued with hf download", self.apply())
        self.assertEqual(dest.read_bytes(), b"previous")

    def test_disk_reserve(self):
        self.assertIn("Reserve free space", self.apply(False, model_reserve_bytes=10**18))


if __name__ == "__main__":
    unittest.main()
