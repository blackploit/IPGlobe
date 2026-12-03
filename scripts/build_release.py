"""Build versioned release assets with normalized archives and SHA-256 receipts."""

import argparse
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"build": "1.6.1", "setuptools": "84.2.1", "wheel": "0.48.0"}


def git(*arguments):
    return subprocess.check_output(["git", *arguments], cwd=ROOT, text=True).strip()


def normalize_wheel(path, epoch):
    timestamp = time.gmtime(max(epoch, 315532800))[:6]
    buffer = io.BytesIO()
    with zipfile.ZipFile(path) as original, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(original.namelist()):
            item = zipfile.ZipInfo(name, timestamp)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            item.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(item, original.read(name))
    path.write_bytes(buffer.getvalue())


def normalize_sdist(path, epoch):
    buffer = io.BytesIO()
    with tarfile.open(path, "r:gz") as original:
        with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=epoch) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for item in sorted(original.getmembers(), key=lambda member: member.name):
                    content = original.extractfile(item) if item.isfile() else None
                    item.uid = item.gid = 0
                    item.uname = item.gname = ""
                    item.mtime = epoch
                    item.mode = 0o755 if item.isdir() else 0o644
                    item.pax_headers = {}
                    archive.addfile(item, content)
    path.write_bytes(buffer.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "release")
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    if git("status", "--porcelain"):
        parser.error("Commit release inputs before building; the working tree must be clean.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    namespace = {}
    exec((ROOT / "src/ipglobe/__init__.py").read_text(), namespace)
    if args.tag != "v" + version or namespace["__version__"] != version:
        parser.error("Tag, package metadata and module version must agree.")
    for name, expected in TOOLS.items():
        if importlib.metadata.version(name) != expected:
            parser.error("Install the pinned tools from requirements-build.txt first.")
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        parser.error("Choose an empty output directory; existing assets are never overwritten.")
    epoch = int(git("show", "-s", "--format=%ct", "HEAD"))
    with tempfile.TemporaryDirectory(prefix="ipglobe-release-") as temporary:
        stage = Path(temporary)
        subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(stage)],
            cwd=ROOT,
            env={**os.environ, "SOURCE_DATE_EPOCH": str(epoch), "PYTHONHASHSEED": "0"},
            check=True,
        )
        wheel = stage / f"ipglobe-{version}-py3-none-any.whl"
        sdist = stage / f"ipglobe-{version}.tar.gz"
        normalize_wheel(wheel, epoch)
        normalize_sdist(sdist, epoch)
        shutil.copyfile(
            ROOT / "src/ipglobe/schemas/contract-v1.schema.json", stage / "ipglobe-contract-v1.schema.json"
        )
        receipt = {
            "name": "ipglobe",
            "version": version,
            "tag": args.tag,
            "commit": git("rev-parse", "HEAD"),
            "source_date_epoch": epoch,
            "schema_version": 1,
            "build_tools": TOOLS,
            "python_requires": ">=3.11",
            "ci_python_versions": ["3.11", "3.12", "3.13"],
            "qualified_platform": "Linux",
            "datasets_included": False,
        }
        (stage / "RELEASE.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        sums = "".join(
            f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
            for file in sorted(stage.iterdir())
            if file.is_file()
        )
        (stage / "SHA256SUMS").write_text(sums)
        output.mkdir(parents=True, exist_ok=True)
        for file in stage.iterdir():
            shutil.copyfile(file, output / file.name)
    print(json.dumps({"output": str(output), "version": version, "commit": receipt["commit"]}))


if __name__ == "__main__":
    main()
