"""Check which machines a change is deployed to, using a temporary Git repository."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/affected.py"
ANSIBLE = SCRIPT.parents[1] / "ansible"


class Affected(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q", "--object-format=sha256", "-b", "main")
        self.first = self.change("README.md")

    def git(self, *args):
        identity = ["-c", "user.name=CI", "-c", "user.email=ci@example.invalid"]
        return subprocess.run(["git", *identity, *args], cwd=self.repo, check=True, text=True,
                              env=dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1"),
                              stdout=subprocess.PIPE).stdout.strip()

    def change(self, *paths):
        for path in paths:
            file = self.repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(file.read_text() + "x" if file.exists() else path)
        self.git("add", "-A")
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def machines(self, last, new):
        results = {}
        for machine in ("macmini", "pc"):
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), machine, last, new], cwd=self.repo,
                                    check=True, text=True, stdout=subprocess.PIPE)
            results[machine] = {"true\n": True, "false\n": False}[result.stdout]
        return [machine for machine, affected in results.items() if affected]

    def test_each_change_reaches_only_the_machines_it_affects(self):
        for path, expected in (
                ("ansible/inventory/host_vars/macmini.yml", ["macmini"]),
                ("ansible/roles/monitoring/files/dashboards/mactop.json", ["macmini"]),
                ("ansible/inventory/host_vars/pc.yml", ["pc"]),
                ("ansible/roles/pc_model_server/tasks/main.yml", ["pc"]),
                ("ansible/roles/model_downloads/files/catalog.json", ["macmini", "pc"]),
                ("ansible/roles/brand_new/tasks/main.yml", ["macmini", "pc"]),
                ("ansible/roles/served_models/tasks/main.yml", ["macmini", "pc"]),
                ("scripts/pc.sh", ["pc"]),
                ("scripts/deploy-pc.sh", ["pc"]),
                ("scripts/verify.sh", ["macmini", "pc"]),
                ("docs/monitoring.md", []),
                ("tests/models.py", []),
                (".github/workflows/ci.yml", [])):
            with self.subTest(path):
                last = self.git("rev-parse", "HEAD")
                self.assertEqual(self.machines(last, self.change(path)), expected)

    def test_change_from_a_failed_deployment_is_not_forgotten(self):
        self.change("ansible/macmini.yml")
        self.assertEqual(self.machines(self.first, self.change("docs/roadmap.md")), ["macmini"])

    def test_file_moved_from_one_machine_to_the_other_affects_both(self):
        last = self.change("ansible/roles/monitoring/tasks/gpu.yml")
        (self.repo / "ansible/roles/pc_gpu").mkdir()
        self.git("mv", "ansible/roles/monitoring/tasks/gpu.yml", "ansible/roles/pc_gpu/gpu.yml")
        self.git("commit", "-qm", "move")
        self.assertEqual(self.machines(last, "HEAD"), ["macmini", "pc"])

    def test_first_deployment_or_unrelated_history_affects_every_machine(self):
        self.assertEqual(self.machines("", self.first), ["macmini", "pc"])
        self.git("checkout", "-q", "--orphan", "other")
        self.assertEqual(self.machines(self.first, self.change("docs/roadmap.md")), ["macmini", "pc"])

    def test_unknown_machine_is_an_error(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "laptop", "", self.first], cwd=self.repo,
                                text=True, stderr=subprocess.PIPE)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown machine: laptop", result.stderr)

    def test_every_role_the_mini_runs_is_known_to_affect_it(self):
        """A new Mini role must not be mistaken for one that only the PC uses."""
        last = self.git("rev-parse", "HEAD")
        roles = [f"ansible/roles/{role.name}/tasks/main.yml" for role in (ANSIBLE / "roles").iterdir()
                 if not role.name.startswith("pc_")]
        for path in roles:
            with self.subTest(path):
                last = self.git("rev-parse", "HEAD")
                self.assertIn("macmini", self.machines(last, self.change(path)))


if __name__ == "__main__":
    unittest.main()
