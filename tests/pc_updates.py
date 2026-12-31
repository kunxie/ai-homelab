"""Run the PC's update and setup scripts with a real Git repository."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UPDATE = ROOT / "ansible/roles/pc_updates/files/update.sh"
SETUP = """#!/bin/bash
[[ ! -e $HOME/fail ]] || exit 1
echo VERSION >> "$HOME/applied-versions"
"""


class Scripts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "bin").mkdir()
        self.env = dict(os.environ, HOME=str(self.home), PATH=f"{self.home}/bin:{os.environ['PATH']}",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.com",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.com")

    def run_script(self, *command, status=0):
        result = subprocess.run(["bash", *map(str, command)], env=self.env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode, status, result.stdout)
        return result.stdout

    def add_command(self, name, script):
        path = self.home / "bin" / name
        path.write_text(f"#!/bin/bash\n{script}\n")
        path.chmod(0o700)


class Update(Scripts):
    def setUp(self):
        super().setUp()
        self.root = self.home / "data"
        (self.root / "model-jobs").mkdir(parents=True)
        self.origin = self.home / "origin"
        self.git("init", "--quiet", "--initial-branch=pc-release", self.origin, inside=False)
        self.add_command("pgrep", "exit 1")

    def git(self, *args, inside=True):
        where = ["-C", self.origin] if inside else []
        subprocess.run(["git", *where, *args], env=self.env, check=True)

    def release(self, version):
        (self.origin / "scripts").mkdir(exist_ok=True)
        script = self.origin / "scripts/pc.sh"
        script.write_text(SETUP.replace("VERSION", version))
        script.chmod(0o755)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", version)

    def update(self, **options):
        return self.run_script(UPDATE, self.root, self.origin, "pc-release", **options)

    def applied(self):
        log = self.home / "applied-versions"
        return log.read_text().split() if log.exists() else []

    def test_each_release_is_applied_once(self):
        self.release("one")
        self.update()
        self.assertEqual(self.update(), "")
        self.release("two")
        self.update()
        self.assertEqual(self.applied(), ["one", "two"])

    def test_failed_update_is_tried_again(self):
        self.release("one")
        (self.home / "fail").touch()
        self.update(status=1)
        (self.home / "fail").unlink()
        self.update()
        self.assertEqual(self.applied(), ["one"])

    def test_release_is_applied_again_when_its_downloads_finish(self):
        self.release("one")
        self.update()
        (self.root / "model-jobs/model.json").touch()
        self.add_command("pgrep", "exit 0")
        self.update()
        self.assertEqual(self.applied(), ["one"])
        self.add_command("pgrep", "exit 1")
        self.update()
        self.assertEqual(self.applied(), ["one", "one"])

    def test_missing_branch_is_an_error(self):
        self.update(status=128)


class Setup(Scripts):
    def setUp(self):
        super().setUp()
        self.add_command("uname", "echo 6.18.0-microsoft-standard-WSL2")
        self.add_command("flock", "exit 0")
        self.add_command("ansible-playbook", 'echo "$*" > "$HOME/playbook"')
        (self.home / ".local/bin").mkdir(parents=True)
        (self.home / ".local/bin/uv").symlink_to("/usr/bin/true")

    def test_playbook_runs_with_the_pc_settings(self):
        self.run_script(ROOT / "scripts/pc.sh", "--check")
        self.assertEqual((self.home / "playbook").read_text(),
                         "-i ansible/inventory/pc.yml ansible/pc.yml --check\n")

    def test_second_setup_does_not_start(self):
        self.add_command("flock", "exit 1")
        self.assertIn("already running", self.run_script(ROOT / "scripts/pc.sh", status=75))
        self.assertFalse((self.home / "playbook").exists())

    def test_another_system_is_rejected(self):
        self.add_command("uname", "echo 27.0.0")
        self.assertIn("Use Ubuntu on WSL2", self.run_script(ROOT / "scripts/pc.sh", status=1))


if __name__ == "__main__":
    unittest.main()
