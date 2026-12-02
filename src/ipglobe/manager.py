"""Source lifecycle: discover, download, validate, stage, atomically activate."""

import hashlib
import json
import os
import shutil
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import catalog
from .models import IPGlobeError
from .network import Downloader, atomic_json, read_state
from .storage import SCHEMA_VERSION, build_database


def default_data_dir():
    if os.environ.get("IPGLOBE_DATA_DIR"):
        return Path(os.environ["IPGLOBE_DATA_DIR"]).expanduser()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "IPGlobe"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "ipglobe"


@contextmanager
def data_lock(directory, reporter):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            stream.write(b"0")
            stream.flush()
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise IPGlobeError("Another IPGlobe process is updating this data directory.") from exc
        else:
            import fcntl

            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                reporter.message("Waiting for the other IPGlobe data operation to finish…")
                fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


class Manager:
    def __init__(self, directory, reporter):
        self.directory = Path(directory).expanduser().resolve()
        self.reporter = reporter

    def enabled(self, source):
        return not source.blocked_reason and read_state(self.directory / "config.json").get(
            "sources", {}
        ).get(source.id, True)

    def configure(self, sid, enabled):
        source = self.source(sid)
        if enabled and source.blocked_reason:
            raise IPGlobeError(source.blocked_reason)
        with data_lock(self.directory, self.reporter):
            config = read_state(self.directory / "config.json")
            config.setdefault("sources", {})[sid] = enabled
            atomic_json(self.directory / "config.json", config)

    @staticmethod
    def source(sid):
        try:
            return catalog.SOURCES[sid]
        except KeyError as exc:
            raise IPGlobeError(f"Unknown source: {sid}. Run 'ipglobe sources list'.") from exc

    def state(self, sid):
        return read_state(self.directory / "sources" / sid / "state.json")

    def snapshot(self, sid):
        state = self.state(sid)
        path = self.directory / "sources" / sid / state.get("database", "missing")
        if state.get("database") and path.is_file() and state.get("schema_version") == SCHEMA_VERSION:
            return path, state
        return None

    def status(self):
        rows = []
        for source in catalog.SOURCES.values():
            state = self.state(source.id)
            available = self.snapshot(source.id) is not None
            rows.append(
                {
                    "id": source.id,
                    "name": source.name,
                    "kind": source.kind,
                    "license": source.license,
                    "enabled": self.enabled(source),
                    "status": "blocked"
                    if source.blocked_reason
                    else "disabled"
                    if not self.enabled(source)
                    else "ready"
                    if available
                    else "missing",
                    "reason": source.blocked_reason,
                    "version": state.get("version"),
                    "records": state.get("stats", {}).get("records", 0),
                    "locations": state.get("stats", {}).get("locations", 0),
                    "last_checked": state.get("checked_at"),
                    "last_error": state.get("last_error"),
                    "upstream": source.upstream,
                    "homepage": source.homepage,
                    "attribution": source.attribution,
                }
            )
        return rows

    def update(self, selected=None, due_only=False, force=False):
        sources = (
            [self.source(sid) for sid in selected]
            if selected
            else [s for s in catalog.SOURCES.values() if self.enabled(s)]
        )
        failures = {}
        with data_lock(self.directory, self.reporter):
            if shutil.disk_usage(self.directory).free < 1024**3:
                raise IPGlobeError(
                    "At least 1 GiB of free space is required to start; full setup needs several GiB."
                )
            for source in sources:
                if source.blocked_reason:
                    failures[source.id] = source.blocked_reason
                    continue
                state = self.state(source.id)
                last = (
                    state.get("last_attempt", 0)
                    if state.get("last_error")
                    else state.get("checked_timestamp", 0)
                )
                wait = 600 if state.get("last_error") else source.refresh_hours * 3600
                if (
                    due_only
                    and (self.snapshot(source.id) or state.get("last_error"))
                    and time.time() - last < wait
                ):
                    continue
                directory = self.directory / "sources" / source.id
                directory.mkdir(parents=True, exist_ok=True)
                try:
                    self._update_one(source, directory, state, force)
                except (IPGlobeError, OSError, ValueError, KeyError, StopIteration, sqlite3.Error) as exc:
                    state.update(last_error=str(exc), last_attempt=time.time())
                    atomic_json(directory / "state.json", state)
                    failures[source.id] = str(exc)
                    self.reporter.message(f"Unavailable: {source.id}: {exc}. Other sources will continue.")
        return failures

    def _update_one(self, source, directory, old, force):
        self.reporter.message(f"Checking {source.name}…")
        release = catalog.resolve(source)
        downloader = Downloader(directory / "cache", self.reporter)
        # At most two transfers per source; importing remains memory bounded.
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(downloader.download, release.artifacts))
        downloads = [
            (artifact, path, receipt) for artifact, (path, receipt) in zip(release.artifacts, outcomes)
        ]
        signature = {
            "source": source.id,
            "schema": SCHEMA_VERSION,
            "hashes": [r["sha256"] for _, _, r in downloads],
        }
        fingerprint = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
        timestamp = datetime.now(timezone.utc).isoformat()
        state = dict(old)
        unchanged = fingerprint == old.get("fingerprint") and self.snapshot(source.id)
        if unchanged and not force:
            self.reporter.message(f"Up to date: {source.name}")
        else:
            building = directory / "snapshot.building.sqlite3"
            building.unlink(missing_ok=True)
            try:
                stats = build_database(building, source, downloads, self.reporter)
                with building.open("rb") as stream:
                    os.fsync(stream.fileno())
                name = f"snapshot-{fingerprint[:20]}.sqlite3"
                os.replace(building, directory / name)
            except BaseException:
                building.unlink(missing_ok=True)
                raise
            state.update(
                database=name,
                fingerprint=fingerprint,
                stats=stats,
                imported_at=timestamp,
                previous_database=old.get("database")
                if old.get("database") != name
                else old.get("previous_database"),
            )
            self.reporter.message(f"Ready: {source.name} — {stats['records']:,} records")
        state.update(
            version=release.version,
            schema_version=SCHEMA_VERSION,
            checked_at=timestamp,
            checked_timestamp=time.time(),
            last_error=None,
            last_attempt=time.time(),
            license=source.license,
            attribution=source.attribution,
            upstream=source.upstream,
            release_metadata=release.metadata,
            artifacts=[{**receipt, "name": artifact.name} for artifact, _, receipt in downloads],
        )
        # A crash before this replace leaves the previous snapshot selected.
        atomic_json(directory / "state.json", state)
        keep = {state.get("database"), state.get("previous_database")}
        for path in directory.glob("snapshot-*.sqlite3"):
            if path.name not in keep:
                path.unlink(missing_ok=True)
        keep_cache = {path.name for _, path, _ in downloads}
        keep_cache |= {name + ".json" for name in list(keep_cache)}
        for path in (directory / "cache").iterdir():
            if path.name not in keep_cache:
                path.unlink(missing_ok=True)

    def ensure(self, offline=False):
        if offline:
            return
        if not any(self.snapshot(s.id) for s in catalog.SOURCES.values() if self.enabled(s)):
            self.reporter.message(
                "IPGlobe — First-time setup\nPreparing the latest available account-free open datasets.\nDownloads and indexes require several GiB; setup can be resumed.\nData directory: "
                + str(self.directory)
            )
        self.update(due_only=True)

    def snapshots(self, kind=None, selected=None):
        result = []
        for source in catalog.SOURCES.values():
            if (
                not self.enabled(source)
                or (kind and source.kind not in kind)
                or (selected and source.id not in selected)
            ):
                continue
            available = self.snapshot(source.id)
            if available:
                path, state = available
                result.append((source, path, state))
        return result
