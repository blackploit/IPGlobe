import gzip
import shutil
from pathlib import Path

import pytest

from ipglobe.catalog import SOURCES
from ipglobe.manager import Manager
from ipglobe.models import Artifact
from ipglobe.network import atomic_json, sha256_file
from ipglobe.progress import Reporter
from ipglobe.storage import build_database


@pytest.fixture
def reporter():
    with Reporter(quiet=True) as reporter:
        yield reporter


@pytest.fixture
def snapshot(tmp_path, reporter):
    def build(rows, source="dbip-city"):
        artifact = Artifact("fixture.csv.gz", "https://example.test/data", "gz")
        compressed = tmp_path / (source + ".csv.gz")
        compressed.write_bytes(gzip.compress(rows.encode()))
        database = tmp_path / (source + ".sqlite3")
        database.unlink(missing_ok=True)
        stats = build_database(database, SOURCES[source], [(artifact, compressed, {})], reporter)
        state = {"version": "test", "fingerprint": sha256_file(compressed), "stats": stats}
        return SOURCES[source], Path(database), state

    return build


@pytest.fixture
def installed(tmp_path, snapshot, reporter):
    root = tmp_path / "installed"

    def add(rows, sid="dbip-city"):
        source, path, state = snapshot(rows, sid)
        directory = root / "sources" / sid
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, directory / "snapshot.sqlite3")
        state.update(database="snapshot.sqlite3", schema_version=1, checked_at="2026-12-02T00:00:00Z")
        atomic_json(directory / "state.json", state)
        return source

    add(
        "8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
        "9.0.0.0,9.0.0.255,SA,CL,RM,Santiago,-33.4490,-70.6694\n"
        "2001:4860::,2001:4860:ffff:ffff:ffff:ffff:ffff:ffff,SA,CL,RM,Santiago,-33.4489,-70.6693\n"
    )
    return Manager(root, reporter), add
