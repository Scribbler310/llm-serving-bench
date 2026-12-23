"""Runs a command on a copy of a folder in a throwaway container.

The folder is mounted read-only and copied inside, so nothing the command does reaches the disk.
No network, no capabilities, an unprivileged user, and limits on memory, processes and time.
"""

import subprocess
import uuid
from pathlib import Path

IMAGE = "agentbench-sandbox:1"
COPY_AND_RUN = 'cp -r /work /tmp/w && cd /tmp/w && ln -s /js/node_modules node_modules && exec "$@"'
MAX_OUTPUT = 200_000


class SandboxError(RuntimeError):
    """The container itself failed; says nothing about the code in it."""


def build_image():
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(Path(__file__).parent)], check=True)


def run(folder, command, timeout):
    """(exit code, output). Exit code 124 means it ran out of time."""
    name = f"agentbench-{uuid.uuid4().hex[:12]}"
    args = [
        "docker", "run", "--rm", "--name", name, "--network", "none", "--memory", "1g", "--memory-swap", "1g",
        "--cpus", "2", "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
        "--tmpfs", "/tmp:exec,size=256m,mode=1777", "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "--mount", f"type=bind,source={Path(folder).resolve()},target=/work,readonly",
        IMAGE, "timeout", "-k", "2", str(timeout), "sh", "-c", COPY_AND_RUN, "sh", *command,
    ]  # fmt: skip
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout + 30)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        return 124, "out of time"
    out = (p.stdout[-MAX_OUTPUT:] + p.stderr[-MAX_OUTPUT:]).decode("utf-8", "replace")
    if p.returncode == 125:
        raise SandboxError(out[-500:])
    return p.returncode, out
