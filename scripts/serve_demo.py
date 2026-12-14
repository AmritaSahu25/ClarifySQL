"""Run the synthetic demo API privately alongside a single Streamlit server."""
import os
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


def stop(signum: int, frame: object) -> None:
    raise SystemExit(0)


def main() -> None:
    signal.signal(signal.SIGTERM, stop)
    python = [sys.executable, "-B", "-m"]
    address = "0.0.0.0" if os.getenv("RENDER") == "true" else "127.0.0.1"
    port = str(int(os.getenv("PORT", "8501")))
    children: list[subprocess.Popen] = []
    try:
        api = subprocess.Popen(python + [
            "uvicorn", "frontend.demo_api:app", "--host", "127.0.0.1",
            "--port", "8001", "--workers", "1", "--no-access-log",
        ])
        children.append(api)
        client = build_opener(ProxyHandler({}))
        for _ in range(120):
            if api.poll() is not None:
                raise SystemExit("Demo API stopped during startup")
            try:
                with client.open("http://127.0.0.1:8001/demo/tables/empty", timeout=1) as response:
                    if response.status == 200:
                        break
            except URLError:
                pass
            time.sleep(0.25)
        else:
            raise SystemExit("Demo API did not become ready")

        children.append(subprocess.Popen(python + [
            "streamlit", "run", "frontend/streamlit_app.py",
            "--server.address", address, "--server.port", port,
            "--server.headless", "true", "--browser.gatherUsageStats", "false",
            "--server.fileWatcherType", "none", "--client.showErrorDetails", "none",
        ], env={**os.environ, "CLARIFYSQL_DEMO": "1"}))
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise SystemExit("Demo process exited")
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    main()
