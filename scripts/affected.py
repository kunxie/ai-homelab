#!/usr/bin/env python3
"""Tell whether the changes between two commits affect a machine.

Usage: affected.py MACHINE LAST_DEPLOYED_COMMIT NEW_COMMIT
Prints true or false. Unknown files, and an empty or unrelated last commit, count
as affecting every machine, so a mistake here deploys too often, never too rarely.
"""
from fnmatch import fnmatch
import subprocess
import sys

MACHINES = {
    "macmini": [
        "ansible/macmini.yml", "ansible/site.yml", "ansible/power.yml",
        "ansible/inventory/macmini.yml", "ansible/inventory/localhost.yml",
        "ansible/inventory/host_vars/macmini.yml",
        *(f"ansible/roles/{role}/*" for role in (
            "bootstrap", "chat_page", "launch_agent", "llama_runtime", "model_server",
            "monitoring", "power_management")),
    ],
    "pc": [
        "ansible/pc.yml", "ansible/inventory/pc.yml",
        "ansible/inventory/host_vars/pc.yml", "ansible/roles/pc_*", "scripts/pc.sh", "scripts/deploy-pc.sh",
    ],
}
NO_MACHINE = ["*.md", "docs/*", "tests/*", ".github/*", ".gitignore", "scripts/affected.py", "scripts/update-chat-page.sh"]


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch(path, pattern) for pattern in patterns)


def affects(machine: str, path: str) -> bool:
    if matches(path, MACHINES[machine]):
        return True
    others = [pattern for name, patterns in MACHINES.items() if name != machine for pattern in patterns]
    return not matches(path, NO_MACHINE + others)


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], text=True, capture_output=True)


def main(machine: str, last: str, new: str) -> bool:
    if machine not in MACHINES:
        sys.exit(f"Unknown machine: {machine}. Expected one of {', '.join(MACHINES)}.")
    if not last or git("merge-base", "--is-ancestor", last, new).returncode != 0:
        return True
    # Without rename detection, a file moved between machines counts for both.
    diff = git("diff", "--name-only", "--no-renames", "-z", last, new)
    if diff.returncode != 0:
        sys.exit(diff.stderr)
    return any(affects(machine, path) for path in diff.stdout.split("\0") if path)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    print(str(main(*sys.argv[1:])).lower())
