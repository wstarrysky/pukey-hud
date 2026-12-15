"""Local decision panel owned by the desktop process; no driving or key input."""

import json
import re
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

from pukey import archive, feed, panel_server, strategy_pack
from tools.desk_challenge import SERIES
from tools.desk_engine import _bind


class ChallengeLibrary:
    """Include previous public archives copied before this desktop installation."""

    def __init__(self, root):
        self.series = root / SERIES

    def _catalog(self):
        rows = {}
        roots = [self.series, *sorted(self.series.parent.glob("joined-*"))]
        for path in sorted(p for root in roots if root.is_dir() and not root.is_symlink()
                           for p in root.glob("l5-*/reports/loop.jsonl")):
            if not path.resolve().is_relative_to(path.parents[2].resolve()):
                continue
            for line in path.read_bytes().splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue  # The driver may still be appending the last line.
                if not isinstance(entry, dict) or entry.get("event") != "archive":
                    continue
                uid, n = entry.get("id"), entry.get("round")
                if (not isinstance(uid, str) or not re.fullmatch("[a-f0-9]{32}", uid)
                        or type(n) is not int or n not in range(1, 100)
                        or entry.get("level") != 5 or entry.get("outcome") not in ("win", "draw", "loss")):
                    continue
                replay = path.parents[1] / ("partial" if entry.get("incomplete") else "examples") / f"fair-battle-{n}.jsonl"
                if replay.is_file() and replay.resolve().is_relative_to(path.parents[2].resolve()):
                    rows[uid] = ({"id": uid, "level": 5, "round": n, "outcome": entry["outcome"],
                                  "incomplete": bool(entry.get("incomplete"))}, replay)
        # The settlement feed can reach the panel before export_battle finishes.
        for row in reversed(archive.battles()):
            if row.get("level") == 5:
                rows.pop(row["id"], None)
                rows[row["id"]] = (row, None)
        return rows

    def battles(self):
        rows = [row for row, _ in reversed(self._catalog().values())]
        return [{**row, "label": f"挑战第 {row['round']} 场" + (" · 含人工空窗" if row.get("incomplete") else "")}
                for row in sorted(rows, key=lambda r: r["round"], reverse=True)]

    def resolve(self, uid):
        found = self._catalog().get(uid)
        if not found:
            raise ValueError("找不到这场挑战的公开回放")
        return found[1] or archive.resolve(uid)


@contextmanager
def open_panel(root: Path):
    local = root / ".local"
    with (_bind(archive, ROOT=local / "battles"),
          _bind(feed, PATH=local / "panel.sqlite"),
          _bind(strategy_pack, DB=local / "strategy.sqlite"),
          panel_server.PanelServer(0, library=ChallengeLibrary(root), external_live=True) as server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def serve(root):
    with open_panel(root) as port:
        print(json.dumps({"ok": True, "port": port}), flush=True)
        # The Desk parent owns the pipe. Exiting it closes the local listener.
        sys.stdin.buffer.read(1)
