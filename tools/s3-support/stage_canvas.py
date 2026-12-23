"""Prepare the pinned Canvas sources without editing the submodule."""

import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "firmware" / "clockfaces" / "cw-cf-0x07"
PATCHES = ("canvas-thin-fixed.patch", "canvas-voice-theme.patch", "canvas-mini-time.patch", "canvas-solar.patch")


def stage(destination, patches):
    if destination.exists():
        raise ValueError(f"Destination already exists: {destination}")
    if not (SOURCE / "Clockface.cpp").is_file():
        raise ValueError("Initialize the pinned Canvas submodule first.")
    pinned = subprocess.check_output(
        ("git", "-C", str(ROOT), "rev-parse", "HEAD:firmware/clockfaces/cw-cf-0x07"), text=True).strip()
    actual = subprocess.check_output(("git", "-C", str(SOURCE), "rev-parse", "HEAD"), text=True).strip()
    if actual != pinned or subprocess.check_output(
            ("git", "-C", str(SOURCE), "status", "--porcelain"), text=True).strip():
        raise ValueError("Canvas submodule must match the pinned, clean source.")
    with TemporaryDirectory(prefix="clockwise-canvas-") as temp:
        work = Path(temp) / "canvas"
        shutil.copytree(SOURCE, work, ignore=shutil.ignore_patterns(".git"))
        for patch in patches:
            subprocess.run(("git", "apply", "--whitespace=nowarn", str(HERE / patch)), cwd=work, check=True)
        shutil.copytree(work, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--legacy", action="store_true", help="Stop before the Mini Time factory additions.")
    args = parser.parse_args()
    stage(args.destination.resolve(), PATCHES[:2] if args.legacy else PATCHES)
