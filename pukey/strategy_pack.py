"""Data-only strategy packs. Switching writes one local transaction, never game state."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .combo import policy_fields

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / ".local" / "strategy.sqlite"
MAX_BYTES = 128 * 1024


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("策略制品存在重复字段")
    return obj


def _decode(raw):
    pack = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(pack, dict) or set(pack) != {"schema", "id", "params", "evidence"}:
        raise ValueError("制品仅接受 schema、id、params、evidence 四个字段")
    if type(pack["schema"]) is not int or pack["schema"] != 1:
        raise ValueError("仅支持 schema 1")
    name = pack["id"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", name):
        raise ValueError("策略 id 应为 1 至 64 位字母、数字或连字符，首位不能为连字符")
    if name.lower() == "baseline":
        raise ValueError("baseline 保留给内置策略")
    params = pack["params"]
    if not isinstance(params, dict) or not params or policy_fields(params) != params:
        raise ValueError("策略参数为空或含有未支持的字段")
    if params.get("rescue_calm") is False:
        raise ValueError("实战策略不能关闭冷静救急保护")
    if not isinstance(pack["evidence"], dict) or not pack["evidence"]:
        raise ValueError("需要非空 evidence 对象记录验证依据")
    return pack


def _digest(payload):
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def _encode(pack):
    return json.dumps(
        pack, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _load(path):
    if str(path).startswith(("\\\\", "//")) or "://" in str(path):
        raise ValueError("仅支持本地 JSON 文件")
    source = Path(path).resolve(strict=True)
    if (
        source.anchor.startswith(("\\\\", "//"))
        or source.suffix.lower() != ".json"
        or not source.is_file()
    ):
        raise ValueError("仅支持本地 JSON 文件")
    with source.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("策略制品不能超过 128 KiB")
    pack = _decode(raw.decode("utf-8-sig"))
    return pack, _encode(pack)


def _checks(params):
    """Recompute offline calibration puzzles and last-life counterfactuals."""
    from .analysis import report

    rows = {}
    for battle in (6, 7, 8):
        path = ROOT / "examples" / f"fair-battle-{battle}.jsonl"
        rows[battle] = path.read_text(encoding="utf8").splitlines()

    results = {}
    for battle, index, changes, expected in (
        (7, 14, {}, "mulligan"),
        (7, 18, {}, "mulligan"),
        (6, 140, {}, "pick"),
        (6, 140, {"player": 18, "lives": 1}, "use"),
        (7, 22, {"lives": 1}, "pause"),
        (8, 24, {}, "pick"),
        (8, 70, {}, "protect"),
        (8, 130, {}, "pick"),
    ):
        name = f"{battle}/{index}" + ("-last-life" if changes else "")
        if len(rows[battle]) < index:
            raise ValueError(f"缺少离线校验帧 {name}")
        r = json.loads(rows[battle][index - 1])
        s = {**r["before"], **params, **changes}
        frame = report(s, r["drinks"], r["budget"], paid=r.get("paid", False))
        action = frame["decision"] or {}
        valid = action.get("action") == expected
        if expected == "use":
            valid &= action.get("card") == "冷静" and frame["options"][0]["loss"] == 0
        if expected == "pick":
            valid &= frame["options"][0]["cap_after"] == s["player_max"]
        if expected == "protect":
            # Preserve the permanent cap. A verified delayed shield is also
            # safe when it leads to the same drink and no current bust risk.
            top = frame["options"][0]
            valid = (action.get("action") == "pick" or (
                action.get("action") == "use" and action.get("card") == "兴奋剂"
                and len(top["sequence"]) == 2 and top["sequence"][1].startswith("选")
            )) and top["cap_after"] == s["player_max"] and top["loss"] + top["draw"] == 0
        if not valid:
            raise ValueError(
                f"策略未通过离线校验 {name}，预期 {expected}，得到 {action.get('title')}"
            )
        results[name] = action["title"]
    return results


def verify(path):
    pack, payload = _load(path)
    return {**pack, "sha256": _digest(payload), "checks": _checks(pack["params"])}


@contextmanager
def _connection(write=False):
    try:
        if write:
            DB.parent.mkdir(parents=True, exist_ok=True)
        uri = DB.as_uri() + ("?mode=rwc" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS packs (slot TEXT PRIMARY KEY, payload TEXT, sha256 TEXT)"
                )
            yield db
    except sqlite3.Error as exc:
        raise ValueError(f"本地策略库不可用，{exc}") from exc


def _read(db, slot):
    row = db.execute("SELECT payload, sha256 FROM packs WHERE slot=?", (slot,)).fetchone()
    if row is None:
        if slot == "previous":
            raise ValueError("暂无可回退的策略")
        return None
    payload, digest = row
    if payload is None and digest is None:
        return None
    if not isinstance(payload, str) or _digest(payload) != digest:
        raise ValueError("本地策略内容校验失败")
    return _decode(payload)


def _store(db, slot, pack):
    payload = digest = None
    if pack is not None:
        payload = _encode(pack)
        digest = _digest(payload)
    db.execute("INSERT OR REPLACE INTO packs VALUES (?,?,?)", (slot, payload, digest))


def active_policy() -> tuple[str, dict]:
    """Read a consistent snapshot at a safe boundary. An unreadable pack raises ValueError."""
    if not DB.exists():
        return "baseline", {}
    with _connection() as db:
        pack = _read(db, "active")
    return (pack["id"], pack["params"]) if pack else ("baseline", {})


def activate(path, *, sha256=None):
    pack, payload = _load(path)
    digest = _digest(payload)
    if sha256 is not None and sha256.lower() != digest:
        raise ValueError("制品与预期 SHA-256 不符，未切换")
    checks = _checks(pack["params"])
    with _connection(write=True) as db:
        current = _read(db, "active")
        if current and current["id"] == pack["id"] and current != pack:
            raise ValueError("同一 id 已激活且内容不同，请分配新 id")
        if current != pack:
            _store(db, "previous", current)
            _store(db, "active", pack)
    return {
        "id": pack["id"],
        "params": pack["params"],
        "sha256": digest,
        "checks": checks,
    }


def rollback():
    if not DB.exists():
        raise ValueError("暂无可回退的策略")
    with _connection(write=True) as db:
        previous = _read(db, "previous")
        checks = _checks(previous["params"] if previous else {})
        _store(db, "previous", _read(db, "active"))
        _store(db, "active", previous)
    return {"id": previous["id"] if previous else "baseline", "checks": checks}
