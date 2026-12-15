"""Sequential fair challenge matches with verified between-match checkpoints."""
import argparse
from pathlib import Path

from tools.road99 import batch, play
from tools.road_lobby import Lobby, record
from tools.streak import check

ADVANCE = ("无名", "怠惰", "傲慢", "贪婪")
GRAM = [(-296, 8)]
PAINTINGS = (("左画", (-244, 25)), ("右画", (317, 22)))
ARMOR = [(450, 8), (450, -302), (291, -302)]
RETURN = [(450, -302), (450, 8)]


def purchase(name, desc, coins, number):
    if coins < 50:
        return False
    if "仅限" in desc:
        return (name == "守财奴之魂" and coins <= 880
                or coins >= 100 and name == "醉鬼之魂"
                or coins >= 250 and name in ("受祝福之魂", "拒绝之魂"))
    return (name.endswith("之魂") and "".join(desc.split()) == "“醉酒度上限”+5。"
            or ("之魂" in name and "酒诡卡" in desc and "得到强化" in desc)
            or any(name.startswith(t + "之魂") for t in ADVANCE))


def visit(g, path, rank, *, site, wall=False):
    labels = g.inspect(path, heading=90 if wall else -90)
    if not labels:
        record("no_offer", number=g.n, site=site)
        return rank
    name = labels[0]
    before = g.status()
    if wall:
        # Include drink-pool unlocks and temporary buffs at these two sites.
        buy = before["coins"] >= 50 and len(labels) >= 2 and "之魂" in name
    else:
        buy = purchase(name, "".join(labels[1:]), before["coins"], g.n)
    record("offer", number=g.n, labels=labels, buy=buy, rank=rank, site=site)
    g.soul(name if buy else None, site=site)
    if buy and name.startswith("无名之魂"):
        rank = max(rank, {"Ⅰ": 2, "Ⅱ": 3, "Ⅲ": 4}.get(name[-1], rank))
    return rank


def advance(g, rank, route, skip=0):
    if route in ("gram", "both", "all"):
        rank = visit(g, GRAM, rank, site="留声机")
    if route == "all":
        g.walk([PAINTINGS[0][1]])
        g.face_wall(90)
        for site, point in PAINTINGS:
            rank = visit(g, [point], rank, site=site, wall=True)
        g.face_wall(-90)
    elif route in ("gram", "both"):
        g.walk([(0, 8)])
    if route in ("both", "all"):
        rank = visit(g, ARMOR, rank, site="盔甲")
        g.walk(RETURN)
    g.bar()
    status = g.enter(skip)
    record("enter", rank=rank, **status)
    return rank


def run(pid, number, through, rank, route, step, attempt, budget, blessing_rank=1, bell_rank=0, skip=0):
    check(1 <= number <= through <= 99 and 1 <= rank <= 4, "场次或等级无效")
    check(not skip or (step in ("lobby", "bar") and skip in (5, 10)
                       and number + skip <= through), "仅能从酒吧跳至本批次内的场次")
    base = attempt
    while number <= through:
        if step == "victory":
            with Lobby(pid, number) as g:
                print(g.finish(), flush=True)
            number += 1
            attempt = base
            step = "lobby"
            if number > through:
                return
        folder = batch(5, attempt)
        if step != "continue":
            check(not (Path(folder) / "reports" / f"card-{number+skip}.json").exists(), "本场已有记录")
        if step in ("lobby", "bar"):
            with Lobby(pid, number) as g:
                check(not g.state()["phases"], "对局中不得探索")
                if step == "bar":
                    record("enter", rank=rank, **g.enter(skip))
                else:
                    rank = advance(g, rank, route, skip)
                number = g.n
                skip = 0
        info = play(pid, 5, number, attempt, budget, rank, blessing_rank, bell_rank)
        if info["outcome"] == "draw" and attempt - base < 4:
            attempt += 1
            check(not (batch(5, attempt) / "reports" / f"card-{number}.json").exists(), "重赛已有记录")
            with Lobby(pid, number) as g:
                g.rematch()
            step = "offer"
            continue
        if info["outcome"] != "win" or number == 99:
            return
        step = "victory"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--number", type=int, required=True)
    parser.add_argument("--through", type=int, required=True)
    parser.add_argument("--attempt", type=int, default=1)
    parser.add_argument("--budget", type=int, default=2400)
    parser.add_argument("--rank", type=int, required=True)
    parser.add_argument("--blessing-rank", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--bell-rank", type=int, choices=range(4), default=0)
    parser.add_argument("--route", choices=("both", "gram", "bar"), default="both")
    parser.add_argument("--step", choices=("offer", "lobby", "victory", "bar"), default="offer")
    parser.add_argument("--skip", type=int, choices=(0, 5, 10), default=0,
                        help="仅本次入座花游戏币跳过指定场数")
    run(**vars(parser.parse_args()))
