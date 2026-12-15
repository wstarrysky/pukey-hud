"""Inventory locked Windows dependency notices without emitting build paths."""
import json
import subprocess
import sys
from pathlib import Path

stage = Path(sys.argv[1])
meta = json.loads(subprocess.check_output([
    "cargo", "metadata", "--locked", "--format-version", "1",
    "--filter-platform", "x86_64-pc-windows-msvc", "--manifest-path", "desktop/Cargo.toml",
]))
with (stage / "THIRD_PARTY.txt").open("w", encoding="utf8") as out:
    out.write("Pukey Desk / Windows build components\n")
    out.write("Python license and notices: PukeyEngine/_internal/LICENSE.txt\n")
    for package in meta["packages"]:
        if not package["source"]:
            continue
        folder = Path(package["manifest_path"]).parent
        out.write(f"\n{'=' * 65}\n{package['name']} {package['version']}   {package['license']}\n")
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.name.upper().startswith(("COPYING", "LICENSE", "NOTICE")):
                out.write(path.read_text(encoding="utf8", errors="replace")+"\n")
