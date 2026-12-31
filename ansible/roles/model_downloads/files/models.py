"""Download pinned GGUF files on the deployment host using the macOS curl."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path.home() / "Library/Application Support/macmini-ai-server"
MODELS = ROOT / "models"
RESERVE = 10 * 1024**3


def catalog():
    entries = json.loads(Path(__file__).with_name("catalog.json").read_text())
    result = {}
    for m in entries:
        name = m["filename"]
        if not (re.fullmatch(r"[\w.-]+/[\w.-]+", m["repo"])
                and re.fullmatch(r"[0-9a-f]{40}", m["revision"])
                and re.fullmatch(r"[0-9a-f]{64}", m["sha256"])
                and re.fullmatch(r"[\w.-]+\.gguf", name)
                and name not in result and m["size"] > 0):
            raise ValueError(f"Invalid catalog entry: {name}")
        result[name] = m
    return result


def valid(path, model):
    if not path.is_file() or path.stat().st_size != model["size"]:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest() == model["sha256"]


def size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def plan(models):
    pending = {}
    required = RESERVE
    for name, m in models.items():
        if valid(MODELS / name, m):
            continue
        offset = size(MODELS / (name + ".part"))
        pending[name] = offset if offset < m["size"] else 0
        required += m["size"] - pending[name]
    if pending and shutil.disk_usage(MODELS).free < required:
        raise RuntimeError(f"Need {required} free bytes including 10 GiB reserve")
    return pending


def transfer(m, part):
    url = f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['filename']}"
    return subprocess.run([
        "/usr/bin/curl", "-q", "--proto", "=https", "--fail", "--silent",
        "--location", "--connect-timeout", "30", "--speed-limit", "1024",
        "--speed-time", "120", "--continue-at", "-", "--max-filesize",
        str(m["size"]), "--output", str(part), url
    ], timeout=21600).returncode


def download(m):
    name = m["filename"]
    final = MODELS / name
    part = MODELS / (name + ".part")
    with (MODELS / (name + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return  # An earlier deployment is already downloading this model.
        if valid(final, m):
            return
        with (ROOT / "logs" / (name + ".log")).open("a", buffering=1) as log:
            for attempt in range(8):
                if size(part) < m["size"]:
                    try:
                        code = transfer(m, part)
                    except subprocess.TimeoutExpired:
                        code = 28
                    print(f"{time.ctime()} attempt={attempt+1} curl={code} bytes={size(part)}", file=log)
                    if code in (33, 36):  # Remote refused resume.
                        part.unlink(missing_ok=True)
                if valid(part, m):
                    part.replace(final)
                    print(f"{time.ctime()} verified SHA256 {m['sha256']}", file=log)
                    return
                if size(part) >= m["size"]:
                    print("Size or checksum mismatch; discarding partial", file=log)
                    part.unlink()
                if attempt < 7:
                    time.sleep(min(300, 5 * 2**attempt))
    raise RuntimeError(f"Download failed: {name}")


def wait(models, pending, timeout=180):
    deadline = time.monotonic() + timeout
    for name in models.keys() - pending.keys():
        print(f"Verified {name} ({models[name]['size']} bytes)")
    while pending:
        for name, before in list(pending.items()):
            m = models[name]
            n = size(MODELS / (name + ".part"))
            if before < n < m["size"]:
                print(f"Downloading {name}: {before} -> {n} of {m['size']} bytes")
            elif valid(MODELS / name, m):
                print(f"Verified {name} ({m['size']} bytes)")
            else:
                continue
            del pending[name]
        if pending:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"No verified progress for: {list(pending)}")
            time.sleep(3)


if __name__ == "__main__":
    os.umask(0o077)
    models = catalog()
    if sys.argv[1] == "plan":
        print(json.dumps(plan(models)))
    elif sys.argv[1] == "download":
        download(models[sys.argv[2]])
    elif sys.argv[1] == "wait":
        wait(models, json.loads(sys.argv[2]))
    else:
        raise SystemExit("Expected plan, download or wait")
