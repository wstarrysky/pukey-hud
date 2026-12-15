"""Play one continuous 1–99 series. Never starts a new save or tips to skip.

    python -m tools.fair99 --series full01 --progress
    python -m tools.fair99 --series full01 --pid 123 --number 1 --through 99 --step offer

Start each new challenge with a new series name. Keep that name across
processes. Use --attempt 2 (or higher) for a fresh retry of a recorded round.
The dashboard receives the usual independent replay IDs. The evidence and
progress ledger live under .artifacts/fair99/<series>/, outside road99.
"""
import argparse
import json
import re
import sqlite3
from contextlib import closing, contextmanager

from tools import challenge_run, road99, road_lobby
from tools.desk_engine import _bind
from tools.streak import check

ROOT = road99.PROJECT / ".artifacts" / "fair99"


def series_root(series):
    check(isinstance(series, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", series)
          and not re.fullmatch(r"con|nul|prn|aux|(?:com|lpt)[0-9]", series), "无效的全实打系列名")
    path = ROOT / series
    check(path.resolve().parent == ROOT.resolve() and not path.is_symlink(), "系列目录不允许重定向")
    return path


def _purchases(root):
    """Keep only receipts. Early records named the site on the preceding offer."""
    path = root / "challenge.jsonl"
    if not path.exists():
        return
    previous = {}
    for row in path.read_bytes().splitlines():
        e = json.loads(row)
        check(e.get("event") != "skip", "全实打系列包含跳场记录，不能继续")
        if (e.get("event") == "soul" and "coins_before" in e and "coins" in e
                and e["coins_before"] - e["coins"] == 50):
            site = e.get("site")
            if (not site and previous.get("event") == "offer" and previous.get("buy")
                    and previous.get("number") == e["number"]
                    and previous.get("labels", [])[:1] == [e["soul"]]):
                site = previous.get("site")
            yield e["number"], site or "未标注", e["soul"]
        previous = e


def _grades(receipts):
    levels = {"无名": 1, "贪婪": 1, "怠惰": 1}
    for _, _, name in receipts:
        for kind, current in levels.items():
            if name.startswith(kind + "之魂") and name[-1] in "ⅠⅡⅢⅣ":
                grade = "ⅠⅡⅢⅣ".index(name[-1]) + 1 + (kind == "无名")
                levels[kind] = min(3 if kind == "怠惰" else 4, max(current, grade))
    return levels


def progress(series):
    root = series_root(series)
    receipts = list(_purchases(root))
    grades = _grades(receipts)
    wall = [{"round": n, "site": site, "soul": name} for n, site, name in receipts
            if site in ("左画", "右画")]
    result = road99.progress(root)
    wins = result["won"]
    entry = re.fullmatch(r"joined-\d{5}-(\d{2})", series)
    first = int(entry[1]) if entry else 1
    check(1 <= first <= 99 and wins == list(range(first, first + len(wins)))
          and first + len(wins) <= 100, "缺少连续胜局归档")
    if entry:
        result.update(first=first, next_unverified=first + len(wins) if first + len(wins) <= 99 else None,
                      completed=False)
    return dict(result, series=series, grades=grades, root=str(root),
                purchases=len(receipts), wall_purchases=wall, wall_cost=50 * len(wall))


class FairLobby(road_lobby.Lobby):
    def return_from_wall(self):
        """Resume from a confirmed visit without paying for the same buff twice."""
        receipts = [json.loads(line) for line in (road_lobby.ROOT / "challenge.jsonl").read_bytes().splitlines()]
        last = receipts[-1] if receipts else {}
        site = last.get("site")
        check(last.get("number") == self.n and site in ("留声机", "左画", "右画", "盔甲")
              and last.get("event") in ("soul", "no_offer", "declined"), "未确认采购断点")
        pos = self.explore.observe()
        x, y = pos["xyz"][:2]
        near = {"留声机": -310 <= x <= -222 and -10 <= y <= 48,
                "左画": abs(x+244) <= 18 and abs(y-25) <= 18,
                "右画": abs(x-317) <= 14 and abs(y-22) <= 14,
                "盔甲": abs(x-291) <= 18 and abs(y+302) <= 18}
        check(near[site] and not self.state()["phases"],
              "当前站位或菜单与采购断点不符")
        if last["event"] == "soul":
            check(last["coins_before"] - last["coins"] == 50 and self.state()["coins"] == last["coins"],
                  "采购扣款与余额不匹配")
        self.before_wall_return(last, self.visible())
        rank = _grades(_purchases(road_lobby.ROOT))["无名"]
        if site in ("留声机", "左画"):
            self.face_wall(90)
            for name, point in challenge_run.PAINTINGS:
                if name != site:
                    rank = challenge_run.visit(self, [point], rank, site=name, wall=True)
        self.face_wall(-90)
        if site != "盔甲":
            rank = challenge_run.visit(self, challenge_run.ARMOR, rank, site="盔甲")
        self.walk(challenge_run.RETURN)
        self.bar()
        road_lobby.record("enter", rank=rank, **self.enter())

    def before_wall_return(self, receipt, view):
        check(not view["active"] and not road_lobby.dialogue(view),
              "当前菜单与采购断点不符")

    def menu(self, name):
        check(name == "挑战下一轮", "只允许挑战下一轮")
        return super().menu(name)

    def enter(self, skip=0):
        check(skip == 0, "全实打禁止跳场")
        return super().enter(0)


@contextmanager
def scope(series):
    """Process-local bindings for one CLI worker, including manual recovery."""
    root = series_root(series)
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "driver.sqlite", timeout=0)) as db:
        # Automatic release even if a driver process terminates mid-battle.
        db.execute("BEGIN IMMEDIATE")
        with (_bind(road99, ROOT=root), _bind(road_lobby, ROOT=root),
              _bind(challenge_run, Lobby=FairLobby)):
            yield root


def _check_unused(number, attempt):
    folder = road99.batch(5, attempt)
    reports = folder / "reports"
    check(not any((reports / filename).exists() for filename in (
        f"card-{number}.json", f"timing-{number}.json", f"fair-{number}.jsonl"
    )) and not (folder / "examples" / f"fair-battle-{number}.jsonl").exists()
          and not any((folder / ".artifacts" / "battle").glob(f"real{number}[a-z]"))
          and not any(reports.glob(f"real{number}[a-z].json")),
          f"第 {number} 场已有记录，重试请使用新的 --attempt")


def run(series, pid, number, through=99, step="offer", route="all", attempt=1,
        budget=2400, rank=1, blessing_rank=1, bell_rank=1):
    check(1 <= number <= through <= 99 and 1 <= attempt <= 999
          and 0 <= budget <= 2500 and pid > 0, "场次、批次、进程或预算无效")
    check(step in ("offer", "lobby", "victory", "bar", "wall_return", "continue")
          and route in ("all", "both", "gram", "bar"),
          "未知的起始步骤或路线")
    check(1 <= rank <= 4 and 1 <= blessing_rank <= 4 and 1 <= bell_rank <= 3, "卡牌等级无效")
    with scope(series):
        first = number + (step == "victory")
        check(progress(series)["next_unverified"] == first, "必须从未通关的第一场开始，禁止跳场或重复计胜")
        for n in range(first + (step == "continue"), through + 1):
            _check_unused(n, attempt)

        def play(pid, level, n, trial, budget, rank, blessing_rank, bell_rank):
            status = progress(series)
            check(level == 5 and status["next_unverified"] == n, "缺少前一场的胜利记录")
            resume = step == "continue" and n == number and trial == attempt
            if not resume:
                _check_unused(n, trial)
            else:
                check(not any((road99.batch(5, trial) / sub / f"fair-battle-{n}.jsonl").exists()
                              for sub in ("examples", "partial")),
                      "此场已归档，不能重复驾驶")
            grades = status["grades"]
            return road99.play(pid, level, n, trial, budget, max(rank, grades["无名"]),
                               max(blessing_rank, grades["贪婪"]), max(bell_rank, grades["怠惰"]),
                               **({"resume": True} if resume else {}))

        if step == "wall_return":
            with FairLobby(pid, number) as lobby:
                lobby.return_from_wall()
            step = "offer"
        with _bind(challenge_run, play=play):
            challenge_run.run(pid, number, through, rank, route, step, attempt, budget,
                              blessing_rank, bell_rank, skip=0)
    return progress(series)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--series", required=True)
    p.add_argument("--progress", action="store_true")
    p.add_argument("--pid", type=int)
    p.add_argument("--number", type=int)
    p.add_argument("--through", type=int, default=99)
    p.add_argument("--step", choices=("offer", "lobby", "victory", "bar", "wall_return"), default="offer")
    p.add_argument("--route", choices=("all", "both", "gram", "bar"), default="all")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--budget", type=int, default=2400)
    p.add_argument("--rank", type=int, default=1)
    p.add_argument("--blessing-rank", type=int, default=1)
    p.add_argument("--bell-rank", type=int, default=1)
    args = vars(p.parse_args(argv))
    if args.pop("progress"):
        result = progress(args["series"])
    else:
        if args["pid"] is None or args["number"] is None:
            p.error("实打需要 --pid 和 --number")
        result = run(**args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
