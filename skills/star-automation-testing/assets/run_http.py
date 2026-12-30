"""Run a reviewed single-process HTTP application in the foreground, then shut it down."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from star_test.runner import run_suite

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "source"


def main():
    config = json.loads((ROOT / "launch.json").read_text(encoding="utf-8-sig"))
    cwd = (SOURCE / config.get("cwd", ".")).resolve()
    if not cwd.is_relative_to(SOURCE.resolve()):
        raise ValueError("Invalid working directory")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    base = "http://127.0.0.1:" + port
    args = [
        part.replace("{port}", port).replace("{python}", sys.executable) for part in config["argv"]
    ]
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "PATHEXT", "LANG", "LC_ALL"}
    }
    env.update(HOST="127.0.0.1", PORT=port, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    logs = ROOT / "reports"
    logs.mkdir(exist_ok=True)
    with (logs / "app.log").open("wb") as log:
        app = subprocess.Popen(
            args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
        try:
            for attempt in range(120):
                if app.poll() is not None:
                    raise RuntimeError("Server exited, see reports/app.log")
                try:
                    with socket.create_connection(("127.0.0.1", int(port)), timeout=0.4):
                        break
                except OSError:
                    time.sleep(0.25)
            else:
                raise TimeoutError("Local application did not start")

            def verify():
                if app.poll() is not None:
                    raise RuntimeError("Application exited during suite")
                return {"server_alive": True}

            result = run_suite(
                sys.argv[1:], root=ROOT, env=dict(os.environ, STAR_BASE=base), verify=verify
            )
            return result["exit_code"]
        finally:
            if app.poll() is None:
                app.terminate()
                try:
                    app.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()


if __name__ == "__main__":
    sys.exit(main())
