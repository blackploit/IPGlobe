import gzip
import hashlib
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ipglobe.models import Artifact, IPGlobeError
from ipglobe.network import Downloader, atomic_json


@pytest.fixture
def endpoint(monkeypatch):
    state = {"body": gzip.compress(b"realistic payload\n" * 10000), "requests": [], "bad_range": False}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state["requests"].append(dict(self.headers))
            if self.headers.get("If-None-Match") == '"release-one"':
                self.send_response(304)
                self.end_headers()
                return
            offset = int(self.headers.get("Range", "bytes=0-").split("=")[1].split("-")[0])
            body = state["body"][offset:]
            self.send_response(206 if offset else 200)
            self.send_header("ETag", '"release-one"')
            self.send_header("Content-Length", str(len(body)))
            if offset:
                self.send_header(
                    "Content-Range",
                    f"bytes {0 if state['bad_range'] else offset}-{len(state['body']) - 1}/{len(state['body'])}",
                )
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Production only accepts HTTPS. This fixture substitutes a loopback transport.
    monkeypatch.setattr(
        "ipglobe.network.request",
        lambda url, **kwargs: urllib.request.Request(f"http://127.0.0.1:{server.server_port}/data", **kwargs),
    )
    original_open = urllib.request.urlopen

    def open_loopback(*args, **kwargs):
        response = original_open(*args, **kwargs)
        response.url = "https://fixture.test/data"
        return response

    monkeypatch.setattr("ipglobe.network.urllib.request.urlopen", open_loopback)
    yield state
    server.shutdown()
    server.server_close()
    thread.join()


def test_conditional_update_and_cache_tampering(tmp_path, endpoint, reporter):
    artifact = Artifact("data.gz", "https://fixture.test/data", "gz")
    downloader = Downloader(tmp_path, reporter)
    path, receipt = downloader.download(artifact)
    assert receipt["sha256"] == hashlib.sha256(endpoint["body"]).hexdigest()
    downloader.download(artifact)
    assert endpoint["requests"][-1]["If-None-Match"] == '"release-one"'
    path.write_bytes(b"tampered")
    downloader.download(artifact)
    assert "If-None-Match" not in endpoint["requests"][-1]
    assert path.read_bytes() == endpoint["body"]


def test_resume_requires_matching_range(tmp_path, endpoint, reporter):
    artifact = Artifact("data.gz", "https://fixture.test/data", "gz")
    key = hashlib.sha256(artifact.url.encode()).hexdigest()[:20]
    partial = tmp_path / f"{key}-data.gz.part"
    partial.write_bytes(endpoint["body"][:30])
    atomic_json(partial.with_suffix(".part.json"), {"url": artifact.url, "etag": '"release-one"'})
    path, _ = Downloader(tmp_path, reporter).download(artifact)
    assert endpoint["requests"][-1]["Range"] == "bytes=30-"
    assert path.read_bytes() == endpoint["body"]


def test_bad_resume_is_never_concatenated(tmp_path, endpoint, reporter):
    artifact = Artifact("data.gz", "https://fixture.test/data", "gz")
    key = hashlib.sha256(artifact.url.encode()).hexdigest()[:20]
    partial = tmp_path / f"{key}-data.gz.part"
    partial.write_bytes(endpoint["body"][:30])
    atomic_json(partial.with_suffix(".part.json"), {"url": artifact.url, "etag": '"release-one"'})
    endpoint["bad_range"] = True
    with pytest.raises(IPGlobeError, match="resume"):
        Downloader(tmp_path, reporter).download(artifact)


@pytest.mark.parametrize(
    "payload", [b"version https://git-lfs.github.com/spec/v1\n", b"<html>not a database</html>"]
)
def test_pointer_and_wrong_file_format_rejected(tmp_path, endpoint, reporter, payload):
    endpoint["body"] = payload
    with pytest.raises(IPGlobeError):
        Downloader(tmp_path, reporter).download(Artifact("data.gz", "https://fixture.test/data", "gz"))
