"""Runs inside the guest. No npm lifecycle scripts or network downloads."""
import os
import socket
import subprocess
import time
from pathlib import Path


def wait(process, port):
    for _ in range(2400):
        if process.poll() is not None:
            raise RuntimeError(Path(f"/tmp/server{port}").read_text()[-850:])
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(.1)
    raise TimeoutError(port)


def start(key):
    os.environ.update(NEXT_TELEMETRY_DISABLED="1", UV_THREADPOOL_SIZE="1", RAYON_NUM_THREADS="1",
                      NODE_OPTIONS="--dns-result-order=ipv4first", EXTERNAL_API_URL="http://127.0.0.1:3001",
                      NEXT_PRIVATE_BUILD_WORKER="1", CI="1")
    if key.endswith("stability"):
        port, cmd = 4000, ["node", "server.js"]
    else:
        port, cmd = 3001, ["node", "node_modules/tsx/dist/cli.mjs", "src/server.ts"]
        os.environ.pop("PYTEST_DISABLE_PLUGIN_AUTOLOAD", None)
    api = subprocess.Popen(cmd, cwd="/work/api", stdout=open(f"/tmp/server{port}", "wb"),
                           stderr=subprocess.STDOUT)
    wait(api, port)
    nextjs = ["node","node_modules/next/dist/bin/next"]
    result = subprocess.run(nextjs + ["build"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout[-900:])
    server = subprocess.Popen(nextjs + ["start","-H","127.0.0.1"], stdout=open("/tmp/server3000","wb"),
                              stderr=subprocess.STDOUT)
    wait(server, 3000)
