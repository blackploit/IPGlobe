"""Bounded, resumable HTTPS downloads with durable receipts."""

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .models import IPGlobeError

USER_AGENT = f"IPGlobe/{__version__} (+https://github.com/blackploit/IPGlobe)"
MAX_DOWNLOAD = 2 * 1024**3


def request(url, **kwargs):
    if not url.startswith("https://"):
        raise IPGlobeError("Sources must use HTTPS.")
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    headers.update(kwargs.pop("headers", {}))
    return urllib.request.Request(url, headers=headers, **kwargs)


def read_metadata(url, limit=2_000_000):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request(url), timeout=30) as response:
                if not response.url.startswith("https://"):
                    raise IPGlobeError("Refusing an insecure download redirect.")
                body = response.read(limit + 1)
            if len(body) > limit:
                raise IPGlobeError("Source metadata exceeds the size limit.")
            return body.decode("utf-8-sig")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code != 429:
                raise IPGlobeError(f"Metadata request failed: {exc}") from exc
            if attempt == 2:
                raise IPGlobeError(f"Metadata request failed: {exc}") from exc
            time.sleep(2**attempt)


def read_json(url):
    try:
        return json.loads(read_metadata(url))
    except (ValueError, KeyError) as exc:
        raise IPGlobeError(f"Invalid metadata from {url}") from exc


def read_state(path):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as exc:
        raise IPGlobeError(f"Cannot read {path}: {exc}") from exc


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Downloader:
    def __init__(self, directory, reporter):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.reporter = reporter

    def download(self, artifact):
        key = hashlib.sha256(artifact.url.encode()).hexdigest()[:20]
        target = self.directory / f"{key}-{artifact.name}"
        partial = target.with_suffix(target.suffix + ".part")
        receipt_path = target.with_suffix(target.suffix + ".json")
        partial_meta = partial.with_suffix(partial.suffix + ".json")
        old = read_state(receipt_path)
        # A locally edited cache must never be trusted on HTTP 304.
        cached = target.exists() and old.get("sha256") == sha256_file(target)
        for attempt in range(3):
            task = None
            try:
                headers = {}
                resume = read_state(partial_meta)
                offset = partial.stat().st_size if partial.exists() else 0
                validator = resume.get("etag") or resume.get("last_modified")
                if offset and validator and resume.get("url") == artifact.url:
                    headers.update({"Range": f"bytes={offset}-", "If-Range": validator})
                else:
                    offset = 0
                    if cached:
                        if old.get("etag"):
                            headers["If-None-Match"] = old["etag"]
                        elif old.get("last_modified"):
                            headers["If-Modified-Since"] = old["last_modified"]
                with urllib.request.urlopen(request(artifact.url, headers=headers), timeout=60) as response:
                    if not response.url.startswith("https://"):
                        raise IPGlobeError("Refusing an insecure download redirect.")
                    if response.status == 206:
                        content_range = response.headers.get("Content-Range", "")
                        if not offset or not content_range.startswith(f"bytes {offset}-"):
                            raise IPGlobeError("Invalid resume response; refusing to concatenate data.")
                    else:
                        offset = 0
                    length = response.headers.get("Content-Length")
                    total = int(length) + offset if length else artifact.size
                    if total and total > MAX_DOWNLOAD:
                        raise IPGlobeError("Download exceeds the 2 GiB compressed-file limit.")
                    if "text/html" in response.headers.get("Content-Type", "").lower():
                        raise IPGlobeError("The source returned HTML instead of a dataset.")
                    etag = response.headers.get("ETag")
                    atomic_json(
                        partial_meta,
                        {
                            "url": artifact.url,
                            "etag": etag if etag and not etag.startswith("W/") else None,
                            "last_modified": response.headers.get("Last-Modified"),
                        },
                    )
                    task = self.reporter.task(f"Downloading {artifact.name}", total, offset)
                    transferred = offset
                    with partial.open("ab" if offset else "wb") as output:
                        while chunk := response.read(512 * 1024):
                            transferred += len(chunk)
                            if transferred > MAX_DOWNLOAD:
                                raise IPGlobeError("Download exceeds the size limit.")
                            output.write(chunk)
                            self.reporter.advance(task, len(chunk))
                        output.flush()
                        os.fsync(output.fileno())
                    if total is not None and transferred != total:
                        raise OSError(f"Incomplete download: {transferred} of {total} bytes")
                    receipt = {
                        "url": artifact.url,
                        "bytes": transferred,
                        "etag": etag,
                        "last_modified": response.headers.get("Last-Modified"),
                        "sha256": sha256_file(partial),
                    }
                self._validate(partial, artifact, receipt)
                os.replace(partial, target)
                atomic_json(receipt_path, receipt)
                partial_meta.unlink(missing_ok=True)
                return target, receipt
            except urllib.error.HTTPError as exc:
                if exc.code == 304 and cached:
                    self._validate(target, artifact, old)
                    self.reporter.message(f"Unchanged: {artifact.name}")
                    return target, old
                if exc.code == 416:
                    partial.unlink(missing_ok=True)
                    partial_meta.unlink(missing_ok=True)
                elif exc.code < 500 and exc.code != 429:
                    raise IPGlobeError(f"Download failed: {artifact.name}: HTTP {exc.code}") from exc
                if attempt == 2:
                    raise IPGlobeError(f"Download failed: {artifact.name}: {exc}") from exc
                self.reporter.message(f"Retrying {artifact.name} after HTTP {exc.code}")
                time.sleep(
                    min(
                        int(exc.headers.get("Retry-After", "0"))
                        if exc.headers.get("Retry-After", "").isdigit()
                        else 0,
                        30,
                    )
                    or 2**attempt
                )
            except (OSError, http.client.HTTPException) as exc:
                if attempt == 2:
                    raise IPGlobeError(f"Download failed: {artifact.name}: {exc}") from exc
                self.reporter.message(f"Retrying {artifact.name}: {exc}")
                time.sleep(2**attempt)
            finally:
                if task is not None:
                    self.reporter.finish(task)
        raise IPGlobeError(f"Unable to download {artifact.name}")

    @staticmethod
    def _validate(path, artifact, receipt):
        if artifact.sha256 and artifact.sha256 != receipt["sha256"]:
            path.unlink(missing_ok=True)
            raise IPGlobeError(f"SHA-256 mismatch for {artifact.name}")
        with path.open("rb") as stream:
            prefix = stream.read(256)
        if not prefix or prefix.startswith(b"version https://git-lfs.github.com"):
            raise IPGlobeError(f"{artifact.name} is empty or a Git LFS pointer, not a dataset.")
        if artifact.format == "gz" and not prefix.startswith(b"\x1f\x8b"):
            raise IPGlobeError(f"{artifact.name} is not a gzip file.")
        if artifact.format == "zip" and not prefix.startswith(b"PK\x03\x04"):
            raise IPGlobeError(f"{artifact.name} is not a ZIP file.")
