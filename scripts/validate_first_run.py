"""Linux integration check: real download, cold bootstrap and interactive progress.

Uses only DB-IP City to avoid repeating the full nine-source qualification.
The temporary data directory is removed after the child has exited.
"""

import fcntl
import json
import os
import pty
import re
import selectors
import struct
import subprocess
import sys
import tempfile
import termios
import time
from datetime import datetime, timezone
from pathlib import Path

from ipglobe.catalog import SOURCES


def main():
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ipglobe-bootstrap-") as temporary:
        root = Path(temporary)
        (root / "config.json").write_text(
            json.dumps({"sources": {sid: sid == "dbip-city" for sid in SOURCES}})
        )
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 170, 0, 0))
        env = dict(os.environ, TERM="xterm-256color", COLUMNS="170", PYTHONUNBUFFERED="1")
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "ipglobe",
                "--data-dir",
                str(root),
                "near",
                "--lat",
                "-33.4489",
                "--lon",
                "-70.6693",
                "--radius",
                "25km",
                "--limit",
                "3",
                "--format",
                "json",
            ],
            stdout=subprocess.PIPE,
            stderr=slave,
            env=env,
        )
        os.close(slave)
        selector = selectors.DefaultSelector()
        selector.register(master, selectors.EVENT_READ, "stderr")
        selector.register(process.stdout, selectors.EVENT_READ, "stdout")
        chunks = {"stdout": bytearray(), "stderr": bytearray()}
        try:
            while selector.get_map():
                if time.monotonic() - started > 600:
                    raise RuntimeError("First-run verification timed out")
                for key, _ in selector.select(timeout=1):
                    try:
                        data = os.read(key.fd, 65536)
                    except OSError:
                        data = b""
                    if not data:
                        selector.unregister(key.fileobj)
                    else:
                        chunks[key.data].extend(data)
            code = process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            selector.close()
            os.close(master)
            process.stdout.close()
        stderr = chunks["stderr"].decode("utf-8", "replace")
        assert code == 0, stderr[-4000:]
        result = json.loads(chunks["stdout"])
        assert result["results"] and result["sources"][0]["id"] == "dbip-city"
        checks = {
            "first_run_notice": "First-time setup" in stderr,
            "percentage": bool(re.search(r"\d+%", stderr)),
            "elapsed_column": "elapsed" in stderr,
            "remaining_column": "remaining" in stderr,
            "stdout_is_clean_json": True,
            "query_returned_real_observations": True,
        }
        assert all(checks.values()), checks
        state = json.loads((root / "sources/dbip-city/state.json").read_text())
        report = {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "scenario": "Empty data directory; first query with DB-IP City enabled; complete real publisher download and import. Other defaults qualified separately.",
            "checks": checks,
            "dataset_version": state["version"],
            "dataset_records": state["stats"]["records"],
            "download_bytes": state["artifacts"][0]["bytes"],
            "download_sha256": state["artifacts"][0]["sha256"],
            "matched_observations": result["total_observations"],
        }
    report["temporary_data_removed"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
