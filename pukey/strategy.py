from collections import Counter
from itertools import permutations

from .model import State

SLOTS = range(3)
OUTCOMES = ("win", "loss", "draw", "ongoing")


def _picks(state: State, layouts: list[tuple[int, ...]]) -> list[Counter]:
    picks = [Counter() for _ in SLOTS]
    for cups in layouts:
        for slot, counts in enumerate(picks):
            after = max(0, state.player + cups[slot])
            bust = after >= state.player_max
            for other in SLOTS:
                if other == slot:
                    continue
                opponent_bust = state.opponent + cups[other] >= state.opponent_max
                if bust:
                    outcome = "draw" if opponent_bust else "loss"
                else:
                    outcome = "win" if opponent_bust else "ongoing"
                counts[outcome] += 1
                counts["increase"] += after - state.player
    return picks


def analyze(state: State, policy: str = "safe") -> dict:
    if policy not in ("safe", "bold", "left"):
        raise ValueError(f"未知策略 {policy}")

    def score(counts):
        win, loss, increase = counts["win"], counts["loss"], counts["increase"]
        return (win, -loss, -increase) if policy == "bold" else (-loss, win, -increase)

    layouts = [
        cups
        for cups in permutations(state.drinks)
        if all(value is None or cups[i] == value for i, value in enumerate(state.known))
    ]
    picks = _picks(state, layouts)
    best = picks[0] if policy == "left" else max(picks, key=score)
    ties = [0] if policy == "left" else [i for i in SLOTS if score(picks[i]) == score(best)]
    action = "pick"
    reason = {
        "safe": "优先降低本回合单独出局的风险",
        "bold": "优先提高本回合直接获胜的概率",
        "left": "对照策略固定选左杯",
    }[policy]
    if len(ties) > 1:
        reason = "这些杯位在当前策略下等价"

    hidden = [i for i in SLOTS if state.known[i] is None]
    if state.inspect and policy != "left" and len(hidden) >= 2:
        by_reveal = {}
        for cups in layouts:
            by_reveal.setdefault(cups[hidden[0]], []).append(cups)
        inspected = Counter()
        for group in by_reveal.values():
            inspected.update(max(_picks(state, group), key=score))
        if score(inspected) > score(best):
            best, ties, action = inspected, hidden, "inspect"
            reason = "查验一杯后，填入度数并取消查验，再选杯"

    def probabilities(counts):
        return {key: counts[key] / (2 * len(layouts)) for key in OUTCOMES}

    positions = "或".join("左中右"[i] for i in ties)
    if action == "inspect":
        title = "先查验任一未知杯"
    elif len(ties) == 3:
        title = "任选一杯"
    else:
        title = f"选{positions}杯"
    if (
        policy != "left"
        and action == "pick"
        and len(ties) == 1
        and all(p["win"] == best["win"] and p["loss"] == best["loss"] for p in picks)
    ):
        reason = "胜负概率相同，预计饮后醉酒度更低"
    return {
        "action": action,
        "slot": ties[0],
        "ties": ties,
        "title": title,
        "reason": reason,
        **probabilities(best),
        "options": [{"slot": i, **probabilities(picks[i])} for i in SLOTS],
    }
