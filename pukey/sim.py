"""Paired offline duels. Only a public observation crosses the policy boundary."""

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from random import Random

from .combo import BASE, CONTROL, PAIR, policy_fields, solve
from .tactics import decide

_LIMIT = 30
_HAND = 4
_POOL = ("查验",) * 8 + (
    "冷静",
    "恶魔的祝福",
    "错乱之钟",
    "碎杯破局",
    "天堂地狱",
    "呕吐之吻",
)
_FORCED = ("错乱之钟", "呕吐之吻", PAIR)


@dataclass(frozen=True)
class _Deal:
    menu: tuple[int, ...]
    rules: tuple[int, ...]
    draw: str | None
    layout: tuple[int, ...]
    rival_index: int
    double: bool
    flips: tuple[int, ...]


def _deal(rng, scenarios):
    menu, rules = rng.choice(scenarios)
    return _Deal(
        menu,
        rules,
        rng.choice(_POOL),
        tuple(rng.sample(menu, 3)),
        rng.randrange(2),
        bool(rng.randrange(2)),
        tuple(rng.choice((-3, 9)) for _ in range(_HAND)),
    )


@dataclass
class _Match:
    player: int = 1
    cap: int = 26
    opponent: int = 1
    coins: int = 940
    hand: list[str] = field(default_factory=lambda: ["查验", "查验"])
    used: Counter = field(default_factory=Counter)
    turns: int = 0
    multi: int = 0
    discarded: int = 0
    liver_turns: int = 0

    def outcome(self):
        if self.player >= self.cap:
            return "draws" if self.opponent >= 78 else "losses"
        if self.opponent >= 78:
            return "wins"
        if self.turns >= _LIMIT:
            return "timeouts"
        return None


def _baseline(view):
    raw = {
        k: v for k, v in view.items() if k not in ("rules", "thresholds", "forced", "transformed")
    }
    changed = view["transformed"]
    if changed:
        # V1 requires an exact menu. Approximate the removed value from public data.
        unknown = list(view["drinks"])
        for i, value in enumerate(view["known"]):
            if i not in changed and value is not None:
                unknown.remove(value)
        for _ in changed:
            unknown.pop(len(unknown) // 2)
        raw["drinks"] = sorted(unknown + [v for v in view["known"] if v is not None])
    action = decide(raw)
    if action.get("card") == "恶魔的祝福" and raw["known"][action["slot"]] is None:
        raw["cards"] = [c for c in raw["cards"] if c != "恶魔的祝福"]
        return decide(raw)
    return action


def _settle(match, deal, cups, slot, effect, defensive=False):
    mine = cups[slot]
    others = cups[:slot] + cups[slot + 1 :]
    drink = others[deal.rival_index]
    transfer = 0
    if effect == PAIR:
        # For this effect slot denotes the one cup left to the other player.
        mine, drink = sum(others), mine
    elif effect == "碎杯破局":
        mine = 0
    elif effect == "错乱之钟" and deal.double:
        drink = sum(others)
    elif effect == "呕吐之吻" and mine > 0:
        transfer, mine = mine, 0
    if match.liver_turns and mine > 0 and effect != "呕吐之吻":
        mine = max(0, mine - 1)
    match.player = max(0, match.player + mine)

    def rival_after(d):
        value = max(0, match.opponent + (-d if 13 in deal.rules else d) + transfer)
        return 72 if 14 in deal.rules and 78 <= value < 88 else value

    if defensive and effect != PAIR and not (effect == "错乱之钟" and deal.double):
        drink = min(others, key=rival_after)
    match.opponent = rival_after(drink)
    return {
        "mine": mine,
        "rival": drink,
        "transfer": transfer,
        "player": match.player,
        "player_max": match.cap,
        "opponent": match.opponent,
        "coins": match.coins,
    }


def _turn(
    match,
    deal,
    depth,
    trace=None,
    *,
    kiss="normal",
    horizon=0,
    keep=None,
    allow_pair=True,
    lives=None,
    control=CONTROL,
    defensive=False,
    opening=None,
    match_weight=0,
    policy=None,
):
    match.turns += 1
    draw = "查验" if kiss == "replace" and deal.draw == "呕吐之吻" else deal.draw
    if draw is not None:
        match.hand.append(draw)
    if keep:
        n = len(match.hand)
        keep(match)
        match.discarded += n - len(match.hand)
    elif len(match.hand) > _HAND:
        match.hand.pop(0)
        match.discarded += 1

    cups = list(deal.layout)
    menu = list(deal.menu)
    known = list(opening[0]) if opening else [None] * 3
    transformed = []
    forced = None
    flips = iter(deal.flips)
    required = {c: BASE[c] + (20 if 9 in deal.rules else 0) for c in match.hand}
    count = 0
    stimulant = False
    if trace is not None:
        steps = []
        trace.append(
            {
                "turn": match.turns,
                "hand": match.hand.copy(),
                "draw": draw,
                "steps": steps,
            }
        )

    while True:
        playable = (
            []
            if forced
            else [
                c for c in match.hand if required[c] <= match.player and (allow_pair or c != PAIR)
            ]
        )
        view = {
            "player": match.player,
            "player_max": match.cap,
            "opponent": match.opponent,
            "opponent_max": 78,
            "drinks": menu.copy(),
            "known": known.copy(),
            "cards": playable,
            "thresholds": {c: required[c] for c in playable},
            "rules": list(deal.rules),
            "coins": match.coins,
            "phase": "pick" if forced else "play",
            "forced": forced,
            "transformed": transformed.copy(),
        }
        if depth is not None:
            view["match_weight"] = match_weight
            view["horizon"] = horizon
            view["control"] = control
            if policy is not None:
                view.update(policy_fields(policy))
            if keep:
                view["reserve"] = [c for c in match.hand if c not in playable]
            if match.liver_turns:
                view.setdefault("reserve", []).append("恶魔之肝 Lv.1")
            if stimulant:
                view["stimulant_used"] = True
            if lives is not None:
                view["lives"] = lives
        if opening and not count:
            move = opening[1]
        else:
            move = _baseline(view) if depth is None else solve(view, depth)["decision"]
        if trace is not None:
            steps.append({"public": view, "move": move})
        slot = move.get("slot")
        card = move.get("card")
        if move["action"] == "pick":
            if forced == PAIR:
                slot = move["opponent_slot"]
                if sorted([*move["slots"], slot]) != [0, 1, 2]:
                    raise ValueError("双杯分配须覆盖三个不同杯位")
            break
        if move["action"] != "use" or card not in playable:
            raise ValueError(f"不可执行的模拟动作 {move}")
        match.hand.remove(card)
        match.used[card] += 1
        count += 1
        if 19 in deal.rules:
            match.coins = max(0, match.coins - 100)
        if card == "碎杯破局":
            forced = card
            break
        if card in _FORCED:
            forced = card
            if card == "呕吐之吻":
                match.discarded += len(match.hand)
                match.hand.clear()
        elif card == "兴奋剂":
            stimulant = True
        elif card == "冷静":
            match.player = max(0, match.player - 8)
            match.cap -= 3
        elif card == "查验":
            if known[slot] is not None:
                raise ValueError("只能查验未揭示的杯子")
            known[slot] = cups[slot]
        elif card in ("天堂地狱", "恶魔的祝福"):
            old = known[slot]
            if card == "恶魔的祝福" and old is None:
                raise ValueError("只能加倍已揭示的杯子")
            value = next(flips) if card == "天堂地狱" else old * 2
            if old is None:
                transformed.append(slot)
            elif slot not in transformed:
                menu.remove(old)
                menu.append(value)
                menu.sort()
            cups[slot] = known[slot] = value
        else:
            raise ValueError(f"未建模的卡牌 {card}")

    match.multi += count >= 2
    effect = None if kiss == "fail" and forced == "呕吐之吻" else forced
    after = _settle(match, deal, cups, slot, effect, defensive)
    match.liver_turns = max(0, match.liver_turns - 1)
    if stimulant and forced not in ("碎杯破局", "呕吐之吻"):
        match.liver_turns = 2
    if trace is not None:
        trace[-1]["after"] = after


def _summary(matches):
    usage = Counter()
    outcomes = Counter()
    for m in matches:
        usage.update(m.used)
        outcomes[m.outcome()] += 1
    games = len(matches)
    remaining = sum(len(m.hand) for m in matches)
    coins = sum(m.coins for m in matches)
    turns = sum(m.turns for m in matches)
    return {
        **{k: outcomes[k] for k in ("wins", "losses", "draws", "timeouts")},
        "win_rate": outcomes["wins"] / games,
        "turns": turns,
        "mean_turns": turns / games,
        "cards_used": usage.total(),
        "card_usage": dict(usage),
        "multi_card_turns": sum(m.multi for m in matches),
        "cards_discarded": sum(m.discarded for m in matches),
        "cards_remaining": remaining,
        "mean_cards_remaining": remaining / games,
        "coins_spent": 940 * games - coins,
        "coins_remaining": coins,
        "mean_coins_remaining": coins / games,
    }


def simulate(games: int, seed: int, depth: int, *, kiss="normal", horizon=0) -> dict:
    """Compare tactics and combo on identical pre-drawn random events per turn."""
    if type(games) is not int or not 1 <= games <= 10000:
        raise ValueError("games 需要 1 至 10000 的整数")
    if type(seed) is not int:
        raise ValueError("seed 需要整数")
    if type(depth) is not int or not 0 <= depth <= 3:
        raise ValueError("模拟 depth 需要 0 至 3 的整数")
    if (
        kiss not in ("normal", "fail", "replace")
        or type(horizon) is not int
        or not 0 <= horizon <= 4
    ):
        raise ValueError("kiss 应为 normal、fail 或 replace，horizon 应为 0 到 4")
    source = Path(__file__).resolve().parents[1] / "examples" / "fair-battle.json"
    rows = json.loads(source.read_text(encoding="utf-8"))
    scenarios = [(tuple(sorted(r["drinks"])), tuple(r["rules"])) for r in rows]
    rng = Random(seed)
    v1, v2 = [], []
    sample = {"v1": [], "v2": []}
    for game in range(games):
        deals = [_deal(rng, scenarios) for _ in range(_LIMIT)]
        for name, group, limit in (("v1", v1, None), ("v2", v2, depth)):
            match = _Match()
            group.append(match)
            for deal in deals:
                trace = sample[name] if not game and match.turns < 7 else None
                _turn(match, deal, limit, trace, kiss=kiss, horizon=horizon)
                if match.outcome():
                    break
            if not game:
                sample[name] = sample[name][-3:]

    a, b = _summary(v1), _summary(v2)
    both = sum(x.outcome() == y.outcome() == "wins" for x, y in zip(v1, v2))
    return {
        "games": games,
        "seed": seed,
        "depth": depth,
        "kiss": kiss,
        "horizon": horizon,
        "v1": a,
        "v2": b,
        "paired": {
            "both_win": both,
            "v1_only_wins": a["wins"] - both,
            "v2_only_wins": b["wins"] - both,
            "neither_win": games - a["wins"] - b["wins"] + both,
            "win_rate_delta": (b["wins"] - a["wins"]) / games,
        },
        "sample": sample,
        "assumptions": [
            "离线合成对局。胜率分母包含平局和超时，不能外推实机胜率。",
            f"每回合从 fair-battle.json 的 {len(rows)} 组公开酒单与规则中有放回抽样。双方共用每回合的随机事件。",
            f"起始 1/26 对 1/78，最多 {_LIMIT} 回合。两张查验起手，每回合抽一张，超出 {_HAND} 张弃最旧牌。",
            "酒单均匀洗牌，梵随机选剩余一杯。错乱之钟和天堂地狱的两种结果各半。",
            {
                "normal": "呕吐之吻转移正增量并弃光余牌。",
                "fail": "压力测试中呕吐之吻消耗手牌但转移失效。",
                "replace": "两版均把抽到的呕吐之吻替换为查验。",
            }[kiss],
            "规则 9 提高门槛 20 度，13 反转梵的饮酒增量，14 要求超限至少 10 度，19 每张牌扣 100 硬币。初始 940，不换酒、不换规则、无收入。",
            "每步重算。V1 用公开候选的中位数近似被替换的暗杯，祝福不能指向暗杯时重选。V2 按 depth 搜索。",
            "sample 记录首组第 5 至 7 回合的公开观察、实际动作和结算。提前结束时取末三回合。详见 docs/sim.md。",
        ],
    }
