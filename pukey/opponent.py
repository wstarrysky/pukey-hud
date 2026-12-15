"""Fit a two-cup choice model from settled public observations only."""

import json
import math
from collections.abc import Iterable
from hashlib import sha256
from itertools import permutations
from pathlib import Path

from .model import State

PRIOR = 8


def _read(path):
    text = path.read_text(encoding="utf-8-sig")
    rows = (
        [json.loads(line) for line in text.splitlines() if line.strip()]
        if path.suffix.lower() == ".jsonl"
        else json.loads(text)
    )
    if not isinstance(rows, list) or not rows:
        raise ValueError("需要非空的对局回放")
    for row in rows:
        s = row.get("before", row)
        if any(x.get("mode", "fair") != "fair" or "cheat" in x for x in (row, s)):
            raise ValueError("对手校准只接受常规公开回放")
        if "before" in row and s.get("mode") != "fair":
            raise ValueError("缺少常规模式标记")
        for c in s.get("cups", []):
            if c.get("known") is not True and (
                c.get("alcohol") is not None or c.get("multiplier") is not None
            ):
                raise ValueError("回放含未公开杯位数据")
    return rows


def _result(rows, i):
    row = rows[i]
    if "before" not in row:
        return row.get("player_after"), row.get("opponent_after")
    if i + 1 >= len(rows):
        return None
    s = row["before"]
    end = rows[i + 1].get("before", {})
    if any(end.get(k) != s.get(k) for k in ("level", "round", "player_max", "opponent_max")):
        return None
    if end.get("turn") == s["turn"]:
        if (
            end.get("phases") not in (["DrawCard"], ["SuggestChangeRules"])
            and rows[i + 1].get("stop") != "settlement"
        ):
            return None
    elif end.get("turn") != s["turn"] + 1 or end.get("phases") != ["PlayDrinkToBoard"]:
        return None
    return end.get("player"), end.get("opponent")


def _choice(row, slot, result):
    s = row.get("before", row)
    if (
        not result
        or any(type(n) is not int for n in result)
        or type(slot) is not int
        or slot not in range(3)
    ):
        return None
    if "forced" not in row or row["forced"] is not None or row.get("transformed") != []:
        return None
    if s.get("forced") or s.get("transformed") or not set(s["rules"]) <= {2, 9, 11, 12, 19}:
        return None
    if any(not c or c.get("id") in (101, 102) or (c.get("name") or "").startswith("恶魔之肝") for c in s["hand"]):
        return None
    if "before" in row:
        cups = s["cups"]
        if len(cups) != 3 or any(c.get("multiplier") not in (None, 1) for c in cups):
            return None
        known = [c.get("alcohol") if c.get("known") is True else None for c in cups]
    else:
        known = row["known"]
    board = State.parse(
        {
            **{k: s[k] for k in ("player", "opponent", "player_max", "opponent_max")},
            "drinks": row["drinks"],
            "known": known,
        }
    )
    player_after, rival_after = result
    mine = {
        layout[slot]
        for layout in permutations(board.drinks)
        if all(v is None or v == layout[j] for j, v in enumerate(board.known))
        and max(0, board.player + layout[slot]) == player_after
    }
    if len(mine) != 1 or player_after >= board.player_max:
        return None
    left = list(board.drinks)
    left.remove(mine.pop())
    low, high = sorted(max(0, board.opponent + drink) for drink in left)
    if low == high or low >= board.opponent_max or rival_after not in (low, high):
        return None
    return rival_after == low


def _turns(rows):
    picks = {}
    excluded = set()
    for i, row in enumerate(rows):
        s = row.get("before", row)
        d = row.get("decision") or row
        turn = s["turn"]
        if (
            row.get("forced")
            or row.get("transformed")
            or (d.get("action") == "use" and d.get("card") not in ("查验", "冷静"))
        ):
            excluded.add(turn)
        if d.get("action") != "pick":
            continue
        if "before" in row:
            if row.get("key") != "ok" or s["phases"] != ["SelectGlassPlayer"]:
                continue
        elif row.get("phase", "pick") != "pick":
            continue
        if turn in picks or d.get("slots") or row.get("observed"):
            excluded.add(turn)
        picks[turn] = i, d.get("slot")

    choices = {}
    for turn, (i, slot) in picks.items():
        if turn not in excluded:
            choice = _choice(rows[i], slot, _result(rows, i))
            if choice is not None:
                choices[turn] = choice
    return choices


def fit(paths: Iterable[Path], *, validation: Iterable[Path] = ()) -> dict:
    """Train on explicit public replays. Held-out games never update the estimate."""
    seen = set()

    def count(files):
        samples = low = 0
        sources = []
        for path in files:
            rows = _read(Path(path))
            digest = sha256(json.dumps(rows, sort_keys=True).encode()).digest()
            if digest in seen:
                raise ValueError("训练集和验证集不可重复使用同一对局")
            seen.add(digest)
            choices = _turns(rows)
            samples += len(choices)
            low += sum(choices.values())
            sources.append(
                {
                    "name": Path(path).name,
                    "turns": list(choices),
                    "low_count": sum(choices.values()),
                }
            )
        return {"samples": samples, "low_count": low, "sources": sources}

    train = count(paths)
    p = (train["low_count"] + PRIOR) / (train["samples"] + 2 * PRIOR)
    model = {**train, "low_probability": p, "prior_samples": 2 * PRIOR}
    heldout = count(validation)
    if heldout["sources"]:
        n, low = heldout["samples"], heldout["low_count"]
        heldout["log_loss"] = -(low * math.log(p) + (n - low) * math.log1p(-p)) / n if n else None
        heldout["random_log_loss"] = math.log(2) if n else None
        model["validation"] = heldout
    return model
