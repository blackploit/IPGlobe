"""Verify release assets and smoke-test the wheel in an isolated installation."""

import argparse
import hashlib
import json
import subprocess
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    args = parser.parse_args()
    assets = args.assets.resolve()
    for line in (assets / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split("  ", 1)
        assert Path(name).name == name, name
        assert hashlib.sha256((assets / name).read_bytes()).hexdigest() == expected, name
    receipt = json.loads((assets / "RELEASE.json").read_text())
    version = receipt["version"]
    wheel = assets / f"ipglobe-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel) as package:
        assert "ipglobe/web/app.js" in package.namelist()
        assert "ipglobe/web/vendor/maplibre-gl.mjs" in package.namelist()
        assert (
            package.read("ipglobe/schemas/contract-v1.schema.json")
            == (assets / "ipglobe-contract-v1.schema.json").read_bytes()
        )
        assert not any(name.endswith((".sqlite3", ".part")) for name in package.namelist())
    with tarfile.open(assets / f"ipglobe-{version}.tar.gz") as package:
        for name in (
            "CHANGELOG.md",
            "docs/images/ipglobe-map.png",
            "docs/images/ipglobe-cli.png",
            "scripts/build_release.py",
        ):
            assert f"ipglobe-{version}/{name}" in package.getnames(), name
    with tempfile.TemporaryDirectory(prefix="ipglobe-wheel-smoke-") as temporary:
        root = Path(temporary)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / "bin/python"
        subprocess.run([str(python), "-m", "pip", "install", str(wheel), "httpx", "jsonschema"], check=True)
        installed = subprocess.check_output([str(python), "-m", "ipglobe", "--version"], text=True).strip()
        assert installed.endswith(version), installed
        listing = subprocess.check_output(
            [
                str(python),
                "-m",
                "ipglobe",
                "--data-dir",
                str(root / "data"),
                "--offline",
                "sources",
                "list",
                "--format",
                "json",
            ],
            text=True,
        )
        assert len(json.loads(listing)) == 10
        script = r"""
import json
from pathlib import Path
import ipglobe
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from ipglobe.contract import load_schema
from ipglobe.manager import Manager
from ipglobe.progress import Reporter
from ipglobe.server import create_app
assert '.venv/' not in ipglobe.__file__, ipglobe.__file__
schema = load_schema()
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=FormatChecker())
with Reporter(quiet=True) as reporter:
    app = create_app(Manager(Path('data'), reporter), offline=True)
    with TestClient(app) as client:
        validator.validate(client.get('/api/status').json())
        invalid = client.get('/api/search', params={'lat': 100, 'lon': 0})
        assert invalid.status_code == 422
        validator.validate(invalid.json())
        assert client.get('/api/schema').json() == schema
        assert client.get('/').status_code == 200
        assert client.get('/app.js').status_code == 200
        assert client.get('/vendor/maplibre-gl.mjs').status_code == 200
        assert client.get('/api/openapi.json').json()['info']['version'] == ipglobe.__version__
print(json.dumps({'installed_package': ipglobe.__file__, 'version': ipglobe.__version__, 'checks': 12}))
"""
        subprocess.run([str(python), "-c", script], cwd=root, check=True)
    print(
        json.dumps(
            {
                "version": version,
                "checksums": "passed",
                "isolated_wheel": "passed",
                "source_archive": "passed",
            }
        )
    )


if __name__ == "__main__":
    main()
