import gzip
from pathlib import Path

import pytest

from ipglobe.catalog import SOURCES
from ipglobe.models import Artifact
from ipglobe.network import sha256_file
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
