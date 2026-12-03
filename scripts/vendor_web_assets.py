"""Copy pinned, licensed MapLibre browser assets into the Python package."""

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "frontend/node_modules/maplibre-gl"
TARGET = ROOT / "src/ipglobe/web/vendor"


def main():
    metadata = json.loads((PACKAGE / "package.json").read_text())
    expected = json.loads((ROOT / "frontend/package.json").read_text())["dependencies"]["maplibre-gl"]
    if metadata["version"] != expected:
        raise SystemExit("The installed MapLibre version differs from the pinned version. Run npm ci.")
    TARGET.mkdir(parents=True, exist_ok=True)
    notices = []
    for package in sorted(PACKAGE.parent.glob("*")) + sorted(PACKAGE.parent.glob("@*/*")):
        if not (package / "package.json").is_file():
            continue
        info = json.loads((package / "package.json").read_text())
        notices.append(
            f"\n{info['name']} {info['version']} — {info.get('license', 'See upstream package')}\n"
        )
        for license_file in sorted(package.glob("*")):
            if license_file.is_file() and license_file.name.lower().startswith(("license", "copying")):
                notices.append(license_file.read_text(errors="replace"))
    (TARGET / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(notices))
    receipts = {}
    for source, name in [
        ("dist/maplibre-gl.mjs", "maplibre-gl.mjs"),
        ("dist/maplibre-gl-worker.mjs", "maplibre-gl-worker.mjs"),
        ("dist/maplibre-gl-shared.mjs", "maplibre-gl-shared.mjs"),
        ("dist/maplibre-gl.css", "maplibre-gl.css"),
        ("LICENSE.txt", "MAPLIBRE-LICENSE.txt"),
    ]:
        shutil.copyfile(PACKAGE / source, TARGET / name)
        receipts[name] = hashlib.sha256((TARGET / name).read_bytes()).hexdigest()
    (TARGET / "manifest.json").write_text(
        json.dumps(
            {
                "name": "maplibre-gl",
                "version": expected,
                "homepage": "https://maplibre.org/",
                "license": metadata["license"],
                "sha256": receipts,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
