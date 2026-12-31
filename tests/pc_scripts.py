"""Run the PC's deployment and setup scripts with a real Git repository."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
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


class Deploy(Scripts):
    def setUp(self):
        super().setUp()
        self.add_command("flock", "exit 0")
        self.origin = self.home / "origin"
        self.git("init", "--quiet", "--object-format=sha256", "--initial-branch=main", self.origin, inside=False)
        # Fetch from the local repository instead of GitHub.
        self.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{self.origin}.insteadOf",
                        GIT_CONFIG_VALUE_0="https://github.com/kunxie/ai-homelab.git")

    def git(self, *args, inside=True):
        where = ["-C", self.origin] if inside else []
        return subprocess.run(["git", *where, *args], env=self.env, check=True, text=True,
                              stdout=subprocess.PIPE).stdout.strip()

    def merge(self, version):
        (self.origin / "scripts").mkdir(exist_ok=True)
        script = self.origin / "scripts/pc.sh"
        script.write_text(SETUP.replace("VERSION", version))
        script.chmod(0o755)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", version)
        return self.git("rev-parse", "HEAD")

    def deploy(self, request, **options):
        self.env["SSH_ORIGINAL_COMMAND"] = request
        return self.run_script(ROOT / "scripts/deploy-pc.sh", **options)

    def applied(self):
        log = self.home / "applied-versions"
        return log.read_text().split() if log.exists() else []

    def test_only_the_latest_main_is_deployed(self):
        first = self.merge("one")
        self.assertIn(f"Verified deployment {first}", self.deploy(f"deploy {first}"))
        second = self.merge("two")
        self.assertIn("Rejected stale", self.deploy(f"deploy {first}", status=1))
        self.deploy(f"deploy {second}")
        self.assertEqual(self.applied(), ["one", "two"])

    def test_other_commands_are_rejected(self):
        commit = self.merge("one")
        for request in ("", "true", f"deploy {commit}; id", f"deploy {commit}\nid", "deploy main"):
            self.deploy(request, status=2)
        self.assertEqual(self.applied(), [])

    def test_failed_setup_fails_the_deployment(self):
        commit = self.merge("one")
        (self.home / "fail").touch()
        self.assertNotIn("Verified", self.deploy(f"deploy {commit}", status=1))

    def test_second_deployment_does_not_start(self):
        commit = self.merge("one")
        self.add_command("flock", "exit 1")
        self.assertIn("Another deployment", self.deploy(f"deploy {commit}", status=1))
        self.assertEqual(self.applied(), [])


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
