"""Run each test in its own process, several at a time. Pass test files or scripts."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

TESTS = Path(__file__).resolve().parent


def commands(path):
    """Yield (name, command) for every test in a file."""
    if path.suffix == ".sh":
        yield path.name, [str(path)]
        return
    pending = list(unittest.defaultTestLoader.loadTestsFromName(path.stem))
    while pending:
        item = pending.pop()
        if isinstance(item, unittest.TestSuite):
            pending.extend(item)
        else:
            yield item.id(), [sys.executable, "-B", "-m", "unittest", item.id()]


def run(job):
    name, command = job
    started = time.monotonic()
    result = subprocess.run(command, cwd=TESTS, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    seconds = time.monotonic() - started
    print(f"{'ok  ' if result.returncode == 0 else 'FAIL'} {seconds:4.0f}s {name}", flush=True)
    return name, result


def main(files):
    sys.path.insert(0, str(TESTS))
    jobs = [job for file in files for job in commands(TESTS / file)]
    if not jobs:
        sys.exit("No tests found.")
    # Ansible spends part of its time waiting, so run one more test than there are cores.
    with ThreadPoolExecutor(max_workers=(os.cpu_count() or 1) + 1) as pool:
        results = list(pool.map(run, jobs))
    failed = [(name, result) for name, result in results if result.returncode != 0]
    for name, result in failed:
        print(f"\n===== {name} =====\n{result.stdout}")
    print(f"{len(results) - len(failed)} of {len(results)} passed.")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main(sys.argv[1:])
