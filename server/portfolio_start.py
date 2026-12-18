"""One public worker and one private, supervised MCP server."""

import os
import secrets
import signal
import subprocess
import sys
import time

from storage import PUBLIC, parameters

if not PUBLIC:
    sys.exit("Expected portfolio mode")

# Validate configuration before opening any socket. Never pass provider keys to MCP.
for role in ("workspace", "records"):
    parameters(role, os.getenv("ORVIA_" + role.upper() + "_URL", ""))

common = {
    k: os.environ[k]
    for k in (
        "PATH",
        "LANG",
        "ORVIA_MODE",
        "ORVIA_PROJECT",
        "PYTHONDONTWRITEBYTECODE",
        "MALLOC_ARENA_MAX",
        "RENDER",
    )
    if k in os.environ
}
common["ORVIA_INTERNAL"] = secrets.token_urlsafe(48)
records = os.environ.pop("ORVIA_RECORDS_URL", "")
children = []


def stop(*_):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
try:
    children.append(
        subprocess.Popen(
            [sys.executable, "employee.py"],
            env={**common, "ORVIA_RECORDS_URL": records},
        )
    )
    children.append(
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "0.0.0.0",
                "--port",
                os.getenv("PORT", "10000"),
                "--workers",
                "1",
                "--no-access-log",
                "--no-proxy-headers",
                "--limit-concurrency",
                "48",
            ],
            env={**os.environ, **common},
        )
    )
    while all(child.poll() is None for child in children):
        time.sleep(1)
    sys.exit("Service exited")
finally:
    for child in children:
        child.terminate()
    for child in children:
        try:
            child.wait(5)
        except subprocess.TimeoutExpired:
            child.kill()
