"""Exercise the release-only Ansible role with small files and no network."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
FILES = Path("roles/model_downloads/files")
spec = importlib.util.spec_from_file_location("models", REPO / "ansible" / FILES / "models.py")
models = importlib.util.module_from_spec(spec)
spec.loader.exec_module(models)


class Downloads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "Library/Application Support/macmini-ai-server"
        self.folder = self.root / "models"
        self.folder.mkdir(parents=True)
        (self.root / "logs").mkdir()
        paths = patch.multiple(models, ROOT=self.root, MODELS=self.folder)
        paths.start()
        self.addCleanup(paths.stop)
        self.items = models.catalog()
        for name, model in self.items.items():
            model.update(size=len(name), sha256=hashlib.sha256(name.encode()).hexdigest())

    def test_release(self):
        # Run the same playbook, async jobs and status checks as production.
        play = self.root / "releases" / ("a" * 64) / "ansible"
        shutil.copytree(REPO / "ansible", play)
        files = play / FILES
        (files / "catalog.json").write_text(json.dumps(list(self.items.values())))
        script = files / "models.py"
        original = script.read_text()
        start = original.index("def transfer(")
        end = original.index("def download(")
        script.write_text(original[:start] + """
def transfer(m, part):
    part.write_bytes(m['filename'].encode())
    return 0

""" + original[end:])
        for run in range(2):
            result = subprocess.run(
                ["ansible-playbook", "-i", "inventory/localhost.yml", "site.yml",
                 "-e", "llama_runtime_enabled=false"], cwd=play,
                env=dict(os.environ, HOME=str(self.home), ANSIBLE_HOME=str(self.home / ".ansible"),
                         ANSIBLE_NOCOLOR="1"), stdout=subprocess.PIPE, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(models.plan(self.items), {}, result.stdout)
            if run:
                self.assertIn("changed=0 ", result.stdout)

    def test_resume_bad_digest_and_retry(self):
        name, item = next(iter(self.items.items()))
        part = self.folder / (name + ".part")
        part.write_bytes(b"bad")
        self.assertEqual(models.plan({name: item}), {name: 3})
        def fake_transfer(m, path):
            with path.open("ab") as stream:
                stream.write(name.encode()[models.size(path):])
            return 0
        with patch.object(models, "transfer", side_effect=fake_transfer) as transfer, patch("time.sleep"):
            models.download(item)
            models.download(item)
            self.assertEqual(transfer.call_count, 2)
        self.assertEqual((self.folder / name).read_bytes(), name.encode())
        self.assertFalse(part.exists())

    def test_partial_must_grow(self):
        name = next(iter(self.items))
        partial = self.folder / (name + ".part")
        partial.write_bytes(b"x")
        batch = {name: self.items[name]}
        with self.assertRaises(RuntimeError):
            models.wait(batch, {name: 1}, timeout=0)
        partial.write_bytes(b"xy")
        models.wait(batch, {name: 1}, timeout=0)

    def test_insufficient_space_and_stalled_transfer(self):
        with patch.object(models.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(RuntimeError):
                models.plan(self.items)
        with self.assertRaises(RuntimeError):
            models.wait(self.items, models.plan(self.items), timeout=0)


if __name__ == "__main__":
    unittest.main()
