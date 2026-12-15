"""Export one complete public pilot replay by run folder. Does not touch the game."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from pukey import analysis, archive


def verify(path, battle):
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    level, number, outcome = (battle[k] for k in ("level", "round", "outcome"))
    if len(rows) < 2 or outcome not in {"win", "loss", "draw", "paused"}:
        raise ValueError("对局未归档或结果未知")
    turns = []
    for row in rows:
        s = row["before"]
        if archive._public(s, level, number) != s or "cheat" in row:
            raise ValueError("非公开数据或局次不一致")
        turns.append(s["turn"])
    if any(row.get("key") != "ok" or not row.get("decision") for row in rows[:-1]):
        raise ValueError("存在未确认操作")
    if turns != sorted(turns) or set(turns) != set(range(1, turns[-1] + 1)):
        raise ValueError("回合不连续")
    end = rows[-1]
    if outcome == "paused":
        if end.get("stop") != "paused" or s["player_bust"] or s["opponent_bust"]:
            raise ValueError("暂停状态不一致")
    else:
        actual = {
            (False, True): "win",
            (True, False): "loss",
            (True, True): "draw",
        }.get((s["player_bust"], s["opponent_bust"]))
        if (
            end.get("stop") != "settlement"
            or end.get("outcome") != outcome
            or actual != outcome
        ):
            raise ValueError("结算结果不一致")
    check = analysis.replay(path)
    return dict(
        battle,
        turns=turns[-1],
        frames=check["frames"],
        compared=check["compared"],
        changed=len(check["changed"]),
        player=[s["player"], s["player_max"]],
        opponent=[s["opponent"], s["opponent_max"]],
    )


def export(folder, output):
    with closing(archive._open()) as db:
        run = db.execute(
            "SELECT battle FROM runs WHERE folder=?", (str(folder.resolve()),)
        ).fetchone()
    battle = next((b for b in archive.battles() if run and b["id"] == run[0]), None)
    if not battle:
        raise ValueError("找不到已归档的实战记录")
    source = archive.resolve(battle["id"])
    data = source.read_bytes()
    report = verify(source, battle)
    if data != source.read_bytes():
        raise ValueError("归档已更新，请重试")
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.exists():
        with output.open("xb") as handle:
            handle.write(data)
    elif output.read_bytes() != data:
        raise FileExistsError(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="例如 .artifacts/battle/real5a")
    parser.add_argument("output", type=Path, help="公开回放 .jsonl 文件路径")
    args = parser.parse_args()
    print(json.dumps(export(args.folder, args.output), ensure_ascii=False))
