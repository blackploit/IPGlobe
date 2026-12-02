import gzip
import hashlib
import json

import pytest

from ipglobe import catalog
from ipglobe.cli import main
from ipglobe.manager import Manager
from ipglobe.models import Artifact, Release
from ipglobe.network import sha256_file


def test_failed_update_keeps_last_valid_snapshot(tmp_path, monkeypatch, reporter):
    artifact = Artifact("data.csv.gz", "https://example.test/data", "gz")
    data = tmp_path / "download.gz"
    data.write_bytes(gzip.compress(b"8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33,-70\n"))
    monkeypatch.setattr(catalog, "resolve", lambda _: Release("one", (artifact,)))
    monkeypatch.setattr(
        "ipglobe.manager.Downloader.download", lambda self, _: (data, {"sha256": sha256_file(data)})
    )
    manager = Manager(tmp_path / "data", reporter)
    assert not manager.update(["dbip-city"])
    original = manager.snapshot("dbip-city")
    data.write_bytes(gzip.compress(b"not,a,valid,schema\n"))
    assert manager.update(["dbip-city"])
    current = manager.snapshot("dbip-city")
    assert current[0] == original[0]
    assert current[1]["fingerprint"] == original[1]["fingerprint"]
    assert current[1]["last_error"]


def test_unchanged_content_does_not_rebuild(tmp_path, monkeypatch, reporter):
    artifact = Artifact("data.csv.gz", "https://example.test/data", "gz")
    data = tmp_path / "download.gz"
    data.write_bytes(gzip.compress(b"8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33,-70\n"))
    monkeypatch.setattr(catalog, "resolve", lambda _: Release("one", (artifact,)))
    monkeypatch.setattr(
        "ipglobe.manager.Downloader.download", lambda self, _: (data, {"sha256": sha256_file(data)})
    )
    manager = Manager(tmp_path / "data", reporter)
    assert not manager.update(["dbip-city"])
    monkeypatch.setattr(
        "ipglobe.manager.build_database", lambda *args: pytest.fail("Unchanged content was rebuilt")
    )
    assert not manager.update(["dbip-city"])


def test_bad_input_and_source_listing_never_download(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Manager, "ensure", lambda *args: pytest.fail("Unexpected network bootstrap"))
    assert main(["--data-dir", str(tmp_path), "sources", "list", "--format", "json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) >= 9
    assert main(["--data-dir", str(tmp_path), "near", "--lat", "nan", "--lon", "0"]) == 2
    assert not (tmp_path / "sources").exists()


def test_offline_json_output_has_provenance(tmp_path, snapshot, capsys):
    import shutil

    source, database, state = snapshot("8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33,-70\n")
    source_dir = tmp_path / "installed" / "sources" / source.id
    source_dir.mkdir(parents=True)
    shutil.copy(database, source_dir / "snapshot.sqlite3")
    state.update(database="snapshot.sqlite3", schema_version=1, checked_at="2026-12-02T00:00:00Z")
    (source_dir / "state.json").write_text(json.dumps(state))
    assert (
        main(
            [
                "--data-dir",
                str(tmp_path / "installed"),
                "--offline",
                "near",
                "--lat",
                "-33",
                "--lon",
                "-70",
                "--format",
                "json",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["results"][0]["attribution"]
    assert result["results"][0]["accuracy_radius_km"] is None
    assert result["sources"][0]["snapshot"]
    assert result["unavailable_sources"]


def test_dataset_checksum_checked_after_streaming(tmp_path, reporter):
    from ipglobe.catalog import SOURCES
    from ipglobe.models import IPGlobeError
    from ipglobe.storage import build_database

    data = tmp_path / "bad.gz"
    data.write_bytes(gzip.compress(b"8.0.0.0,8.0.0.255,SA,CL,RM,Santiago,-33,-70\n"))
    artifact = Artifact(
        "bad.gz", "https://example.test/data", "gz", unpacked_sha256=hashlib.sha256(b"other").hexdigest()
    )
    with pytest.raises(IPGlobeError, match="SHA-256"):
        build_database(tmp_path / "bad.sqlite3", SOURCES["dbip-city"], [(artifact, data, {})], reporter)


def test_interactive_progress_never_redirects_json_stdout(monkeypatch, capsys):
    import io

    from rich.console import Console

    from ipglobe.progress import Reporter

    terminal = io.StringIO()
    monkeypatch.setattr(
        "ipglobe.progress.Console", lambda **kwargs: Console(file=terminal, force_terminal=True, width=170)
    )
    with Reporter() as reporter:
        task = reporter.task("Downloading a dataset", total=1024)
        reporter.advance(task, 1024)
        print(json.dumps({"results": [1]}))
    assert json.loads(capsys.readouterr().out) == {"results": [1]}
    assert "Downloading" in terminal.getvalue()
