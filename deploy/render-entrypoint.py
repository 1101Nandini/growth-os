"""Run the assessor-facing proxy, operator console, API, and Arq on one Render service."""

import json
import os
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def main() -> int:
    required = (
        "DATABASE_URL", "REDIS_URL", "GEMINI_API_KEY", "REVIEWER_PASSWORD",
        "OPERATOR_API_KEY", "MAGIC_LINK_SECRET",
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Configure these Render environment variables: {', '.join(missing)}")

    env = os.environ.copy()
    password = env.pop("REVIEWER_PASSWORD")
    if len(password) < 16 or len(password.encode()) > 72:
        raise SystemExit("The reviewer password must have at least 16 characters and at most 72 bytes.")
    hashed = subprocess.check_output(
        ["caddy", "hash-password", "--plaintext", password], env=env, text=True
    ).strip()
    subprocess.run(["alembic", "upgrade", "head"], env=env, check=True)

    children = []
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        api = subprocess.Popen(
            ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"], env=env
        )
        children.append(api)
        deadline = time.monotonic() + 30
        while not stopping and api.poll() is None and time.monotonic() < deadline:
            try:
                with urlopen("http://127.0.0.1:8000/api/v1/health", timeout=2) as response:
                    health = json.load(response)
                if health["status"] == "ok" and health["checkpointer"]:
                    break
            except (URLError, TimeoutError):
                pass
            time.sleep(0.5)
        else:
            if stopping:
                return 0
            raise SystemExit("FastAPI did not initialize its database, queue, and checkpointer.")
        children.append(subprocess.Popen(
            ["arq", "app.workers.arq_worker.WorkerSettings"], env=env
        ))
        children.append(subprocess.Popen(
            ["node", "server.js"], cwd="/app/frontend", env={
                **env, "HOSTNAME": "127.0.0.1", "PORT": "3000", "NODE_ENV": "production",
                "ENABLE_DEMO_OPERATOR": "true", "API_INTERNAL_URL": "http://127.0.0.1:8000",
            }
        ))
        children.append(subprocess.Popen(
            ["caddy", "run", "--config", "/app/render.Caddyfile", "--adapter", "caddyfile"],
            env={**env, "PORT": env.get("PORT", "10000"), "REVIEWER_PASSWORD_HASH": hashed},
        ))
        while not stopping:
            if any(child.poll() is not None for child in children):
                return 1
            time.sleep(0.25)
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        deadline = time.monotonic() + 10
        for child in children:
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    sys.exit(main())
