"""Run the built UI against temporary SQLite and the real FastAPI auth handlers."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
os.environ.update(ROOTSCOPE_ENV="development", DEV_EMAIL="1", ROOTSCOPE_TEST_DATABASE_URL="",
                  ROOTSCOPE_DB_PASSWORD="unused", ROOTSCOPE_JWT_SECRET=os.urandom(32).hex(),
                  LANGSMITH_TRACING="false", ROOTSCOPE_LANGSMITH_EXPORT="0")
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from test_day6_support import isolated_backend


def main():
    dist = root / "frontend" / "dist"
    with tempfile.TemporaryDirectory() as tmp, isolated_backend(Path(tmp)) as env, socket.socket() as sock:
        app = FastAPI()
        app.mount("/api", env.app)
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @app.get("/{path:path}")
        def index(path: str):
            return FileResponse(dist / "index.html")

        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.1)
            if not server.started:
                raise RuntimeError("Test server failed to start")
            subprocess.run(["node", "tests/auth-smoke.mjs", str(sock.getsockname()[1])],
                           cwd=root / "frontend", check=True, timeout=90)
        finally:
            server.should_exit = True
            thread.join(10)


if __name__ == "__main__":
    main()
