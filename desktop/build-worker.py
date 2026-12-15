"""Create a redistributable onedir engine from the project root, with public fixtures only."""
import json
import sys
from pathlib import Path

import PyInstaller.__main__

root = Path(__file__).resolve().parents[1]
work = root / ".artifacts/desktop"
stage = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else work / "stage"
if stage.parent != work:
    raise ValueError("Staging directory must be a child of .artifacts/desktop")
fixtures = work / "fixtures"
fixtures.mkdir(parents=True, exist_ok=True)
for number, indices in {6: [140], 7: [14, 18, 22], 8: [24, 70, 130]}.items():
    filename = f"fair-battle-{number}.jsonl"
    rows = (root / "examples" / filename).read_bytes().splitlines()
    with (fixtures / filename).open("w", encoding="utf8") as out:
        for i in range(1, max(indices) + 1):
            if i in indices:
                row = json.loads(rows[i-1])
                assert row["before"]["mode"] == "fair" and "cheat" not in row["before"]
                row = {k: row[k] for k in ("before", "drinks", "budget", "paid")}
                out.write(json.dumps(row, ensure_ascii=False))
            out.write("\n")
PyInstaller.__main__.run([
    "--noconfirm", "--onedir", "--console", "--noupx", "--name", "PukeyEngine",
    "--exclude-module", "PySide6", "--exclude-module", "windows_capture",
    "--distpath", str(stage), "--workpath", str(work/"pyi"),
    "--specpath", str(work), "--paths", str(root),
    "--add-data", f"{fixtures}:examples",
    "--add-data", f"{root/'examples/combo.json'}:examples",
    "--add-data", f"{root/'examples/setups.json'}:examples",
    "--add-data", f"{root/'pukey/panel'}:pukey/panel",
    "--add-data", f"{Path(sys.base_prefix)/'LICENSE.txt'}:.",
    "--icon", str(root/"desktop/assets/pukey.ico"), str(root/"tools/desk_engine.py")
])
