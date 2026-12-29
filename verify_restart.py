"""Offline acceptance check using fresh server processes and a disposable SQLite file."""

import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import requests


@contextmanager
def server(db):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
            "--no-access-log",
        ],
        cwd=Path(__file__).parent,
        env={**os.environ, "QUIZ_MODE": "offline", "QUIZ_DB": str(db)},
    )
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("test server exited")
            try:
                if requests.get(url + "/health/ready", timeout=1).ok:
                    break
            except requests.ConnectionError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("test server failed to become ready")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def main():
    with tempfile.TemporaryDirectory() as root:
        db = Path(root) / "test.sqlite3"
        with server(db) as initial:
            q = requests.post(
                initial + "/quiz/generate-by-topic", json={"topic": "Python 字典"}, timeout=5
            )
            q.raise_for_status()
            payload = {"quiz_id": q.json()["quiz_id"], "user_answer": "键值对"}
        with server(db) as left, server(db) as right:

            def submit(i):
                url = (left, right)[i % 2] + "/quiz/answer"
                for _ in range(10):
                    response = requests.post(url, json=payload, timeout=10)
                    if response.status_code == 409 and response.json()["code"] == "busy":
                        time.sleep(0.05)
                        continue
                    response.raise_for_status()
                    return response
                raise RuntimeError("still busy after retries")

            with ThreadPoolExecutor(max_workers=10) as pool:
                submissions = list(pool.map(submit, range(20)))
            replays = sum(r.headers["X-Quiz-Replayed"] == "true" for r in submissions)
            assert replays == 19
            assert all(r.json() == submissions[0].json() for r in submissions)
        with sqlite3.connect(db) as connection:
            count = connection.execute("SELECT count(*) FROM attempts").fetchone()[0]
        connection.close()
        assert count == 1
        print(
            f"restart=ok processes_after_restart=2 submissions=20 replays={replays} attempts={count}"
        )


if __name__ == "__main__":
    main()
