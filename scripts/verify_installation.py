#!/usr/bin/env python3
"""Check installed packages against the accepted distribution inputs."""

import argparse
import json
from pathlib import Path
import plistlib
import subprocess


ROOT = Path(__file__).resolve().parent.parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_app(metadata, appdir):
    app = appdir / "Computer MCP.app"
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    require(info["CFBundleShortVersionString"] == metadata["version"], "Installed app version mismatch")
    require(info["LSMinimumSystemVersion"].split(".")[0] == metadata["minimum_macos"], "Review the app's new platform floor")
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True, timeout=60)
    subprocess.run(["xcrun", "stapler", "validate", str(app)], check=True, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=("computer-mcp",))
    parser.add_argument("--appdir", type=Path, default=Path("/Applications"))
    options = parser.parse_args()
    metadata = json.loads((ROOT / "Metadata" / f"{options.name}.json").read_text())
    verify_app(metadata, options.appdir)
    print(f"Verified {options.name} {metadata['version']} installation")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"installation verification: {error}") from None
