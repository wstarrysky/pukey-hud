"""Play or audit one numbered story/challenge battle, retaining panel and HUD data."""
import argparse
import json
from contextlib import closing
from pathlib import Path

from pukey import pilot, strategy_pack
from pukey.runtime import Runtime
from tools import streak
from tools.desk_engine import _bind

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / ".artifacts" / "road99"


def attack_card():
    return json.loads((PROJECT / "desktop/cards/attack.json").read_bytes())["strategy"]


def batch(level, attempt):
    if level not in (4, 5) or not 1 <= attempt <= 999:
        raise ValueError("关卡或批次无效")
    return ROOT / f"l{level}-{attempt:02d}"


def prepare_resume(root, pid, n, snapshot, *, explicit=True):
    """Compute a fresh request, without creating any files or operating the game."""
    from tools import takeover

    reports = root / "reports"
    battles = root / ".artifacts/battle"
    previous = max(battles.glob(f"real{n}[a-z]"), default=None)
    streak.check(previous and (previous / "event.json").is_file(), "本场无完整断点")
    request = json.loads((reports / f"real{n}a.json").read_bytes())
    request["resume_safe_pick"] = explicit
    status = json.loads((previous / "event.json").read_bytes())["decision"]
    with _bind(streak, BATTLES=battles):
        if explicit:
            takeover.stable(snapshot)
            if status["stop"] == "stopped" and snapshot["phases"] in (["SelectTrickCard"], ["SelectGlassPlayer"]):
                return request, status, takeover.replan(previous, request, status, snapshot, pid)
        try:
            continuation = streak.require_recovery(
                n, pid, request, previous.name, status, snapshot, manual=True)
        except ValueError:
            if not explicit:
                raise
            continuation = takeover.replan(previous, request, status, snapshot, pid)
    return request, status, continuation


def play(pid, level, number, attempt=1, budget=500, calm_rank=1, blessing_rank=1, bell_rank=0,
         *, resume=False, resume_safe_pick=False):
    root = batch(level, attempt)
    if not 0 <= budget <= 2500 or not 1 <= number <= 99:
        raise ValueError("预算或场次无效")
    with closing(Runtime()) as game:
        snapshot = pilot._read(game)
        streak.check(game.pid == pid and (resume or streak.confirmed_offer(
            snapshot, number, level)), "请核对进程、关卡和首轮酒单")
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (root / "examples").mkdir(exist_ok=True)
    data = attack_card()
    card = strategy_pack._decode(strategy_pack._encode(data))
    card_path = reports / f"card-{number}.json"
    # The pre-send check may abort after the request is written but before
    # pilot creates a segment. There is no prior input to replay in that case.
    join = resume and resume_safe_pick and not any(
        (root / ".artifacts/battle").glob(f"real{number}[a-z]"))
    if join:
        from tools.takeover import boundary
        boundary(snapshot)
        streak.check(not (reports / f"fair-{number}.jsonl").exists()
                     and not (reports / f"timing-{number}.json").exists(), "该段已封存")
        resume = False
    if resume or (join and card_path.exists()):
        streak.check(json.loads(card_path.read_bytes()) == card, "断点策略卡已变")
    else:
        with card_path.open("x", encoding="utf8") as f:
            json.dump(card, f, ensure_ascii=False)

    def segment(n, request):
        if "takeover_previous" in request and "expected_round" in request:
            # A fresh join can start after the policy's usual offer-time load.
            request.update(card["params"])
        if resume_safe_pick:
            request["resume_safe_pick"] = True
        request.update(goal="advance", hud=str(PROJECT / ".local/turns.sqlite"), limit=1200,
                       calm_rank=calm_rank, blessing_rank=blessing_rank, bell_rank=bell_rank, protect_retry=True)
        if "expected_round" in request:
            request["budget"] = budget
        name = request["id"]
        report_path = reports / f"{name}.json"
        if report_path.exists() and not (root / ".artifacts/battle" / name).exists():
            # The pre-send read can reject a request before its first event.
            # Preserve the rejected request without blocking the next attempt.
            from uuid import uuid4
            report_path.rename(reports / f"rejected-{name}-{uuid4().hex}.json")
        with report_path.open("x", encoding="utf8") as f:
            json.dump(request, f, ensure_ascii=False)
        streak.log("start", level=level, round=n, run=name)
        result = pilot.run(request)["decision"]
        streak.log("stop", level=level, round=n, run=name, stop=result["stop"],
                   outcome=result["outcome"], remaining=result["remaining_budget"],
                   engine=result["engine_id"])
        return result

    with (
        _bind(pilot, ROOT=root),
        _bind(streak, ROOT=root, OUTPUT=reports, BATTLES=root / ".artifacts/battle",
              segment_run=segment),
        _bind(strategy_pack, active_policy=lambda: (card["id"], card["params"].copy())),
    ):
        if resume:
            request, status, continuation = prepare_resume(root, pid, number, snapshot, explicit=resume_safe_pick)
            streak.check(status.get("policy") == card["params"] and request["budget"] == budget
                         and request["expected_level"] == level and request["goal"] == "advance"
                         and (request["calm_rank"], request["blessing_rank"], request["bell_rank"])
                         == (calm_rank, blessing_rank, bell_rank), "断点配置不一致")
            if "takeover_previous" in continuation:
                streak.log("takeover", round=number, turn=snapshot["turn"], run=continuation["id"],
                           remaining=continuation["budget"], partial=continuation["takeover_partial"])
            return streak.drive_segments(number, pid, level, request, continuation)
        if join:
            return streak.play(number, pid, level, from_win=False, takeover=snapshot)
        return streak.play(number, pid, level, from_win=False)


def audit(root=ROOT):
    """Count only confirmed results. Never fill gaps by assuming a win."""
    records = {}
    for path in sorted(root.glob("l[45]-*/reports/loop.jsonl")):
        for line in path.read_bytes().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("event") != "archive" or e.get("outcome") not in {"win", "draw", "loss"}:
                continue
            records[e["id"]] = {k: e[k] for k in (
                "level", "round", "turns", "frames", "outcome", "player", "opponent"
            )}
    return list(records.values())


def progress(root=ROOT):
    """Only count skipped rounds confirmed by entry, never gaps in the replays."""
    rows = [r for r in audit(root) if r["level"] == 5]
    wins = {r["round"] for r in rows if r["outcome"] == "win"}
    skipped = set()
    path = root / "challenge.jsonl"
    if path.exists():
        for line in path.read_bytes().splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("event") == "skip":
                start, end = entry["number"], entry["entered"]
                if not 1 <= start < end <= 99 or end - start not in (5, 10):
                    raise ValueError("跳场跨度不符合规则")
                skipped.update(range(start, end))
    missing = set(range(1, 100)) - wins - skipped
    return {
        "completed": 99 in wins and not missing,
        "won": sorted(wins),
        "skipped": sorted(skipped - wins),
        "next_unverified": min(missing, default=None),
        "attempts": len(rows),
        "draws": sum(r["outcome"] == "draw" for r in rows),
        "losses": sum(r["outcome"] == "loss" for r in rows),
        "turns": sum(r["turns"] for r in rows),
        "frames": sum(r["frames"] for r in rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest="command")
    actions.add_parser("audit")
    actions.add_parser("progress")
    start = actions.add_parser("play")
    start.add_argument("--pid", type=int, required=True)
    start.add_argument("--level", type=int, choices=(4, 5), required=True)
    start.add_argument("--number", type=int, required=True)
    start.add_argument("--attempt", type=int, default=1)
    start.add_argument("--budget", type=int, default=500)
    start.add_argument("--calm-rank", type=int, choices=range(1, 5), default=1)
    start.add_argument("--blessing-rank", type=int, choices=range(1, 5), default=1)
    start.add_argument("--bell-rank", type=int, choices=range(4), default=0)
    args = vars(parser.parse_args())
    command = args.pop("command")
    result = {"audit": audit, "progress": progress, "play": play}[command](**args)
    print(json.dumps(result, ensure_ascii=False))
