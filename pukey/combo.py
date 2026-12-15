"""One-turn planning from public information. Only decision is executable now."""

from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from itertools import permutations
from typing import NamedTuple

from . import attack, campaign
from .economy import tax_cost
from .future import value as future_value
from .model import State
from .offer import evaluate as evaluate_offer
from .race import Reserve
from .strategy import OUTCOMES, SLOTS

# Fallback for offline examples. The live caller supplies effective thresholds.
BASE = {
    "查验": 1,
    "双杯双饮": 2,
    "冷静": 2,
    "恶魔的祝福": 10,
    "错乱之钟": 10,
    "碎杯破局": 2,
    "兴奋剂": 1,
    "天堂地狱": 2,
    "呕吐之吻": 0,
    "重置一饮": 2,
}

# Opportunity costs in utility points, charged only if the round continues.
CONTROL = 0.35
MATCH_WEIGHT = 0.35
CARRY_WEIGHT = 9
CARRY_FLOOR = 20
PAIR = "双杯双饮"
BLESS = "恶魔的祝福"
_COST = {
    PAIR: 1.25,
    "冷静": 4.0,
    "查验": 0.85,
    "碎杯破局": 2.5,
    "恶魔的祝福": 0.7,
    "错乱之钟": 0.45,
    "天堂地狱": 1.6,
    "兴奋剂": 0.35,
    "呕吐之吻": 3.0,
}
_FORCED = ("错乱之钟", "呕吐之吻")
_Worlds = tuple[tuple[int, int, int], ...]


@dataclass(frozen=True)
class _Board:
    # Keep multiplicities when a transformation makes different layouts equal.
    worlds: _Worlds
    visible: frozenset[int]
    player: int
    cap: int
    hand: tuple[str, ...]
    reserve: tuple[str, ...] = ()
    low_probability: float = 0.5
    match_weight: float = 0
    liver: int = 0
    stimulant: bool = False
    bell_upgrade: bool = False
    carry_weight: float = CARRY_WEIGHT
    carry_floor: int = CARRY_FLOOR
    hold_setup: bool = False
    mission: str = ""
    kiss_threshold: int | None = None
    calm_rank: int = 1
    blessing_rank: int = 1
    bell_rank: int = 0
    fog: bool = False
    boosts: tuple[tuple[int, ...], ...] = ((), (), ())

    def multiplier(self, rules):
        effective = self.player - 20 * (9 in rules)
        return min(self.blessing_rank + 1, 2 + sum(effective >= t for t in (22, 34, 46)))

    def bell_chance(self):
        if self.bell_rank:
            effective = self.player - 20 * self.fog
            grade = min(self.bell_rank - 1, sum(effective >= n for n in (22, 34)))
            return (.5, .7, .9)[grade]
        return 0.7 if self.bell_upgrade and self.player >= 19 else 0.5

    def change(self, slot: int, value: int, *, multiplier=None):
        worlds = tuple(w[:slot] + (value,) + w[slot + 1 :] for w in self.worlds)
        effects = self.boosts[slot] + (multiplier,) if multiplier is not None else ()
        return replace(self, worlds=worlds, visible=self.visible | {slot},
                       boosts=self.boosts[:slot] + (effects,) + self.boosts[slot+1:])

    def reveal(self, slot, value):
        worlds = tuple(w for w in self.worlds if w[slot] == value)
        return replace(self, worlds=worlds, visible=self.visible | {slot})

    def table(self):
        """Public posterior. Preserve multiplicities when an unknown drink is overwritten."""
        menus = Counter(tuple(sorted(w)) for w in self.worlds)
        columns = [set(column) for column in zip(*self.worlds)]
        return {
            "menus": [
                {"drinks": list(menu), "probability": n / len(self.worlds)}
                for menu, n in menus.most_common()
            ],
            "known": [self.worlds[0][i] if i in self.visible else None for i in SLOTS],
            "inferred": [
                next(iter(column)) if len(column) == 1 and i not in self.visible else None
                for i, column in enumerate(columns)
            ],
        }


class _Value(NamedTuple):
    win: float
    loss: float
    draw: float
    ongoing: float
    score: float
    player_after: float
    opponent_after: float
    player_strongest: float
    opponent_strongest: float
    player_worst: int
    opponent_floor: int
    forced_win: float
    safe_pressure: float
    response_adjustment: float
    pressure_adjustment: float
    match_win: float
    continuation_adjustment: float
    win_by_next: float
    cap_after: float
    carry_cost: float
    room_worst: int
    persistent_drop: float
    rule_drop: float
    rule_exposure: float
    cap_drop_probability: float
    cap_floor: int
    rule_cost: float


class _Deferred:
    """Render branch descriptions only for returned plans, including all alternatives."""

    __slots__ = ("_items", "_pending")

    def __init__(self, pending):
        self._pending = pending
        self._items = ()

    def __iter__(self):
        if self._pending is not None:
            self._items = tuple(self._pending)
            self._pending = None
        return iter(self._items)


@dataclass(frozen=True)
class _Plan:
    value: _Value
    slot: int | None
    card: str | None = None
    follow: tuple[str, ...] = ()
    branches: tuple[dict, ...] | _Deferred = ()
    spent: float = 0
    pair: tuple[int, int] | None = None
    secured: frozenset[int] = frozenset()
    hold: bool = False
    drink_slot: int | None = None
    last_sip: bool = False

    @property
    def title(self):
        if self.pair:
            cups = "".join("左中右"[i] for i in self.pair)
            return ("双杯双饮 · " if self.card else "选") + cups + "杯"
        cup = "" if self.slot is None else "左中右"[self.slot] + "杯"
        if self.card is None:
            return "选" + cup
        return "使用" + self.card + (" · " + cup if cup else "")

    def rank(self):
        # A different enumeration order must not break a tie between equal cups.
        return (
            round(self.value.score, 10),
            -round(self.value.loss, 10),
            -round(self.spent, 10),
        )

    def option(self):
        return {
            "action": "use" if self.card else "pick",
            "title": self.title,
            **({"last_sip": True} if self.last_sip else {}),
            **({"card": self.card} if self.card else {}),
            **({"slot": self.slot} if self.slot is not None else {}),
            **(
                {"slots": list(self.pair), "opponent_slot": 3 - sum(self.pair)} if self.pair else {}
            ),
            **self.value._asdict(),
            "score": self.rank()[0],
            "sequence": [self.title, *self.follow],
            "branches": list(self.branches),
            **({"boost_guaranteed": self.slot in self.secured} if self.card == BLESS else {}),
            **({"executable": False, "reason": "翻倍收益不能保证，且未改善当回合胜负，保留祝福。"}
               if self.hold else {}),
        }


def _reserve_for(held):
    return Reserve(
        min(2, held.count("查验")),
        min(2, held.count("冷静")),
        min(1, held.count(PAIR)),
        "碎杯破局" in held,
        "天堂地狱" in held,
    )


def _finish(
    state: State,
    rules: set[int],
    board: _Board,
    slot: int,
    effect=None,
    horizon=0,
    control=CONTROL,
    last_life=False,
    bell_result=None,
):
    """One fixed action for every compatible layout, including the rival's best reply.

    A clock's success is a chance event, not a cup the opponent may choose.
    A preference for the lower cup only applies to genuinely distinct replies.
    """
    outcomes = dict.fromkeys(OUTCOMES, 0)
    score = 0.0
    forecast = 0.0
    held = () if effect == "呕吐之吻" else board.hand + board.reserve
    resources = None
    aggressive = attack.enabled(board.match_weight)
    adjustment = by_next = 0.0
    worst, floor = 0, float("inf")
    locked = pressure = response = spread = 0.0
    own_total = rival_total = own_high = rival_high = 0
    next_reward = 0.0
    cap_total = 0.0
    exposure = affected = rule_cost = 0.0
    cap_floor = board.cap
    min_room = board.cap
    for cups in board.worlds:
        mine = cups[slot]
        others = cups[:slot] + cups[slot + 1 :]
        highest = max(cups)
        drank_high = mine == highest
        transfer = 0
        if effect == "碎杯破局":
            mine = 0
            drank_high = False
        elif effect == "呕吐之吻":
            transfer, mine = max(0, mine), min(0, mine)
        elif effect == PAIR:
            drank_high = highest in others
            mine, others = sum(others), (mine,)
        # 4-3 rematch T36: a Kiss on 9 against 1 still triggered rule 17.
        compared_drink = mine
        if board.liver and effect not in ("碎杯破局", "呕吐之吻") and mine > 0:
            mine = max(0, mine - board.liver)
        if "烂醉 Lv.1" in board.reserve and effect not in ("碎杯破局", "呕吐之吻"):
            mine += board.reserve.count("烂醉 Lv.1") * (2 if effect == PAIR else 1)
        player = max(0, board.player + mine)
        worst = max(worst, player)
        # Successful and failed clock branches need separate probability mass.
        groups = [others]
        if effect == "错乱之钟":
            groups.append((sum(others),) * len(others))
        for double, replies in enumerate(groups):
            if bell_result is not None and bool(double) != bell_result:
                continue
            branch_weight = 1
            if len(groups) > 1 and bell_result is None:
                branch_weight = board.bell_chance() if double else 1 - board.bell_chance()
            utilities = []
            expected = 0.0
            mixed = len(replies) == 2 and replies[0] != replies[1]
            minimum = float("inf")
            safe_group = True
            continued = 0
            for drink in replies:
                factor = 1
                if mixed:
                    factor = 2 * (
                        board.low_probability
                        if drink == min(replies)
                        else 1 - board.low_probability
                    )
                weight = branch_weight * factor
                # 4-1 T19: 3 versus 15+15 lowered the cap by 10 at
                # settlement. It was restored on returning to the bar.
                cap = max(1, board.cap - 10) if 17 in rules and compared_drink <= drink else board.cap
                room = cap - player
                safe_group = safe_group and room > 0
                cap_total += cap * weight
                cap_floor = min(cap_floor, cap)
                min_room = min(min_room, room)
                rival = max(0, state.opponent + (-drink if 13 in rules else drink) + transfer)
                if 14 in rules and state.opponent_max <= rival < state.opponent_max + 10:
                    rival = max(0, state.opponent_max - 6)
                minimum = min(minimum, rival)
                target = state.opponent_max - rival
                own_total += player * weight
                rival_total += rival * weight
                own_high += drank_high * weight
                rival_high += weight * (highest in others if double else drink == highest)
                if room <= 0:
                    outcome = "draw" if target <= 0 else "loss"
                    probability = 0.0
                    utility = -50 if target <= 0 else (-120 if last_life else -100)
                elif target <= 0:
                    probability = 1.0
                    outcome, utility = "win", 100
                else:
                    outcome = "ongoing"
                    # The liver is drawn AFTER drinking. Credit one future
                    # positive drink only, never save a bust on this turn.
                    protection = int(board.stimulant and effect not in ("碎杯破局", "呕吐之吻"))
                    utility = future_value(room + protection, target, horizon)
                    if resources is None and (not aggressive or target <= 9):
                        resources = _reserve_for(held)
                    if aggressive:
                        # Only post-settlement resources enter this estimate.
                        probability = attack.estimate(player, cap + protection, target, held)
                        finish = (resources.project(player, cap, target, board.low_probability, True)[1]
                                  if target <= 9 else 0.0)
                        correction = 90 * (2 * probability - 1) - utility
                        tempo = 0
                    else:
                        probability, finish = resources.project(
                            player, cap, target, board.low_probability, board.match_weight > 0
                        )
                        if protection:
                            guarded, _ = resources.project(
                                player, cap + 1, target, board.low_probability, board.match_weight > 0
                            )
                            probability = max(probability, guarded)
                        correction = board.match_weight * (45 * (2 * probability - 1) - utility)
                        tempo = board.match_weight * 8 * finish
                    by_next += weight * finish
                    adjustment += weight * (correction + tempo)
                    score += weight * tempo
                    utility += correction
                    continued += factor
                if cap < board.cap:
                    affected += weight
                    exposure += weight * (board.cap - cap) * (outcome in ("ongoing", "draw"))
                    if board.match_weight:
                        charge = campaign.rule_cost(
                            board.cap, cap, board.carry_weight, board.carry_floor,
                            outcome == "ongoing", outcome == "draw",
                        )
                        rule_cost += weight * charge
                        utility -= charge
                utilities.append(utility)
                expected += factor * utility
                forecast += weight * probability
                score += weight * utility
                outcomes[outcome] += weight
            weight = branch_weight
            if continued and board.mission in ("seek", "charge"):
                # This exact row is still playable. Its cups, player state
                # and continuation are correlated, even before a reveal.
                next_reward += weight * continued * campaign.next_bonus(
                    state, board, cups, slot, effect, player
                )
            floor = min(floor, minimum)
            if safe_group:
                locked += weight * len(replies) * (minimum >= state.opponent_max)
                pressure += (
                    weight
                    * len(replies)
                    * (
                        player <= state.player + 1
                        and minimum >= min(state.opponent_max, state.opponent + 5)
                    )
                )
            # Penalise an escape route even if the *average* cup looks attractive.
            response += weight * control * (len(replies) * min(utilities) - expected)
            # Favour guaranteed progress with little self-exposure. Bound the
            # incentive and never award it to a terminal outcome.
            gap = minimum - state.opponent - 2 * max(0, player - state.player)
            spread += weight * control * continued * max(-9, min(9, gap)) / 2
    count = sum(outcomes.values())
    value = (score + response + spread) / count
    # A calm lowers the cap beyond this opponent. Charge once per leaf,
    # including the winning branch, before combining reveal probabilities.
    carry = 0.0
    if board.match_weight and board.cap < state.player_max:
        carry = board.carry_weight * (state.player_max - board.cap) / state.player_max
        carry += max(0, board.carry_floor - board.cap) - max(0, board.carry_floor - state.player_max)
    setup = 0
    if board.hold_setup and outcomes["ongoing"] / count >= 1 - 1e-8:
        setup = min(max(0, 99 - value), attack.setup_value(state, held, floor, worst))
    value = _Value(
        *(n / count for n in outcomes.values()),
        value - carry + setup,
        own_total / count,
        rival_total / count,
        own_high / count,
        rival_high / count,
        worst,
        floor,
        locked / count,
        pressure / count,
        response / count,
        spread / count,
        forecast / count,
        adjustment / count + setup,
        (by_next + outcomes["win"]) / count,
        cap_total / count if 17 in rules else board.cap,
        carry,
        min_room,
        state.player_max - board.cap,
        board.cap - cap_total / count if 17 in rules else 0,
        exposure / count,
        1.0 if board.cap < state.player_max else affected / count,
        cap_floor,
        rule_cost / count,
    )
    if board.mission:
        return value._replace(score=value.score + campaign.bonus(
            state, board, effect, value, next_reward / count
        ))
    return value


def _prefix(card, slot, plan, cost):
    value = plan.value
    return _Plan(
        value._replace(score=value.score - cost * value.ongoing),
        slot,
        card,
        (plan.title, *plan.follow),
        plan.branches,
        plan.spent + 1,
        secured=plan.secured,
        drink_slot=plan.slot if not plan.card and not plan.pair else None,
    )


def _check_cases(board, index, rules):
    """Allocate mass by revealed position, then number, never by a hidden layout."""
    remaining = tuple(k for k in range(3) if k != index and k not in board.visible)
    effective = board.player - 20 * int(9 in rules)
    unlocked = min(board.calm_rank - 1, sum(effective >= t for t in (13, 25, 37)))
    p = 0.30 * unlocked if remaining else 0.0
    if board.mission != "marathon":
        p = 0.0
    per = p / len(remaining) if remaining else 0.0
    total = len(board.worlds)
    for v in sorted({w[index] for w in board.worlds}):
        seen = board.reveal(index, v)
        yield v, (1.0 - p) * len(seen.worlds) / total, seen
        if p:
            for k in remaining:
                for value in sorted({w[k] for w in seen.worlds}):
                    both = seen.reveal(k, value)
                    yield (v, k, value), per * len(both.worlds) / total, both


def _readout(card, slot, number, board):
    extra = isinstance(number, tuple)
    n = number[0] if extra else number
    primary = board.change(slot, n) if card == "天堂地狱" else board.reveal(slot, n)
    out = {
        "label": f"{'左中右'[slot]}杯 {n} 度",
        "revealed_slot": slot,
        "revealed_value": n,
    }
    if extra:
        _, k, v = number
        primary = primary.reveal(k, v)
        out.update(extra_slot=k, extra_value=v)
        out["label"] += f"，另见{'左中右'[k]}杯 {v} 度"
    out["table"] = primary.table()
    return out


def _observe(card, slot, cases, cost, board, describe=True):
    # The player sees the newly revealed number, never which hidden layout led to it.
    weights = [p for _, p, _ in cases]
    columns = zip(*(plan.value for _, _, plan in cases))
    if len(cases) == 2:
        # Same two products, same order, same sum as the generic path.
        p, q = weights
        value = _Value(*(sum((p * a, q * b)) for a, b in columns))
    else:
        value = _Value(*(sum(p * x for p, x in zip(weights, col)) for col in columns))
    value = value._replace(
        cap_floor=min(p.value.cap_floor for _, _, p in cases),
        player_worst=max(p.value.player_worst for _, _, p in cases),
        opponent_floor=min(p.value.opponent_floor for _, _, p in cases),
        # A calm may only be used after one of several public reveals.
        # Pair each outcome with its own cap before taking the minimum.
        room_worst=min(p.value.room_worst for _, _, p in cases),
    )
    branches = () if not describe else _Deferred(
        {
            **_readout(card, slot, number, board),
            "probability": probability,
            "next": " → ".join((plan.title, *plan.follow)),
            **(
                {"slots": list(plan.pair), "opponent_slot": 3 - sum(plan.pair)} if plan.pair else {}
            ),
            **{k: v for k, v in plan.value._asdict().items() if k != "score"},
            **({"branches": list(plan.branches)} if plan.branches else {}),
        }
        for number, probability, plan in cases
    )
    return _Plan(
        value._replace(score=value.score - cost * value.ongoing),
        slot,
        card,
        branches=branches,
        spent=1 + sum(p * plan.spent for _, p, plan in cases),
        secured=frozenset.intersection(*(p.secured for _, _, p in cases))
        - ({slot} if card == "天堂地狱" else set()),
    )


def _secured_boosts(state, rules, board, slot, effect):
    """Remove each factor at its play-time grade, even after a later calm."""
    def rival(drink):
        total = max(0, state.opponent + (-drink if 13 in rules else drink))
        if 14 in rules and state.opponent_max <= total < state.opponent_max + 10:
            return max(0, state.opponent_max - 6)
        return total

    def helps(i, cups, factor):
        value = cups[i]
        if value % factor or not value:
            return False
        if effect == PAIR and i == slot:
            return rival(value) > max(state.opponent, rival(value // factor))
        if (board.mission in ("marathon", "finish") and effect is None
                and i != slot and value > 0 and not {13, 14, 17}.intersection(rules)):
            # Two matching boosted drinks leave the rival no low reply.
            # Require both alternatives to be visible, so the proof survives
            # replanning after the first blessing has actually been used.
            other = 3 - i - slot
            remaining = state.opponent_max - rival(value)
            room = board.cap - board.player - cups[slot]
            if (other in board.visible and cups[other] == value
                    and cups[slot] < value // factor and room > 0
                    and (remaining <= 0 or remaining == 1 and room >= 3)):
                return rival(value) > rival(value // factor)
        # A normal pick, broken cup or failed bell leaves the opponent a choice.
        if effect == "碎杯破局" or (effect != PAIR and i != slot) or value >= 0:
            return False
        mine = sum(cups) - cups[slot] if effect == PAIR else value
        original = mine - value + value // factor
        if original > 0 and effect != "呕吐之吻":
            original = max(0, original - board.liver)
        return max(0, board.player + mine) < min(board.player, max(0, board.player + original))

    return frozenset(i for i in board.visible if board.boosts[i] and all(
        helps(i, cups, factor) for factor in board.boosts[i] for cups in board.worlds))


def _search(
    state, rules, thresholds, start, depth, forced, horizon, last_life, control, coins, budget,
    rescue_calm=False, projection=None, known_balance=True,
):
    @cache
    def hand_value(hand):
        if attack.enabled(start.match_weight):
            return 0  # Remaining cards are priced at settlement; actual tax still applies.
        values = []
        for name, count in Counter((*hand, *start.reserve)).items():
            price = _COST.get(name, 1)
            if name in ("查验", "冷静", PAIR, "碎杯破局"):
                price *= 1 - start.match_weight
            if name == "查验":
                room = start.cap - start.player
                if control and room <= 5:
                    price *= max(0.2, room / 10)
                values.extend([price] * min(count, 2))
                values.extend([price / 4] * max(0, count - 2))
            else:
                values.append(price)
                values.extend([price * 0.65] * (count - 1))
        return sum(sorted(values, reverse=True)[:5])

    # One solve, one fixed state, menu, rules, horizon, and active policy.
    # Preserve the original order and multiplicity of every directed layout.
    settlements = {} if projection is None else projection

    def settle(board, slot, effect):
        # Exact ordered (chosen, other, other) rows. Never sort replies,
        # merge identical worlds or change the floating-point summation.
        directed = tuple((w[slot], *w[:slot], *w[slot + 1:]) for w in board.worlds)
        key = (state.player, directed, board.player, board.cap, board.hand,
               board.reserve, board.stimulant, board.liver, effect)
        if key not in settlements:
            if projection is None and len(settlements) >= 1024:
                settlements.clear()
            settlements[key] = _finish(state, rules, board, slot, effect, horizon, control, last_life)
        return settlements[key]

    def secured(board, slot, effect):
        if BLESS not in start.hand:
            return frozenset()
        return _secured_boosts(state, rules, board, slot, effect)

    def describe_bell(board, plan):
        # Only the diagnostic displays need the two conditional utilities.
        # Ranking still uses both possibilities with the original probabilities.
        for success in (True, False):
            v = _finish(
                state, rules, board, plan.slot, "错乱之钟", horizon, control, last_life, success
            )
            yield {
                "label": "错乱成功" if success else "错乱失败",
                "probability": board.bell_chance() if success else 1 - board.bell_chance(),
                "next": plan.title + ("，梵喝剩下两杯" if success else "，梵喝其中一杯"),
                **{k: x for k, x in v._asdict().items() if k != "score"},
            }

    def bell_outcomes(board, plan):
        if projection is not None:
            return plan
        return replace(plan, branches=_Deferred(describe_bell(board, plan)))

    def survival(v, protect):
        # A draw retains the chance to retry. Do not let any resource cost
        # outweigh surviving, or avoiding a sure solo loss when trapped.
        risk = v.loss + v.draw
        terminal = risk >= 1 - 1e-9
        return protect and risk == 0, not terminal, -round(v.loss, 10) if terminal else 0

    def rank(plan):
        return *survival(plan.value, last_life or bool(start.mission)), *plan.rank()

    def ranked_moves(board, left):
        choices = list(moves(board, left))
        held = []
        if BLESS in board.hand:
            available = [p for p in choices if p.card != BLESS or p.slot in p.secured]
            risk = min(p.value.loss + p.value.draw for p in available)
            # A cold rescue can hide an equally safe route with no permanent
            # cap cost. Exclude uncertain ordering of comparison and passives.
            save_cap = (rescue_calm and risk == 0 and "冷静" in board.hand
                        and board.mission == "marathon" and 17 in rules
                        and rules <= {1, 2, 17} and not board.reserve
                        and not board.liver and not board.stimulant
                        and not any(p.value.loss + p.value.draw == 0
                                    and p.value.persistent_drop <= state.player_max - board.cap + 1e-9
                                    for p in available))
            win = max(p.value.win for p in available if p.value.loss + p.value.draw <= risk + 1e-9)
            for plan in choices:
                if plan.card != BLESS or plan.slot in plan.secured:
                    continue
                danger = plan.value.loss + plan.value.draw
                saves_calm = (save_cap and danger == 0 and plan.value.cap_floor >= board.cap
                              and plan.value.room_worst > 0 and plan.value.win >= win - 1e-9
                              and plan.value.persistent_drop <= state.player_max - board.cap + 1e-9
                              and plan.value.forced_win >= 1 - 1e-9
                              and plan.spent == 1
                              and all(0 < w[plan.slot] * board.multiplier(rules) < board.cap - board.player
                                      and all(state.opponent_max - state.opponent <= x
                                              < w[plan.slot] * board.multiplier(rules)
                                              for j, x in enumerate(w) if j != plan.slot)
                                      for w in board.worlds))
                if (saves_calm or danger < risk - 1e-9
                        or (danger <= risk + 1e-9 and plan.value.win > win + 1e-9)):
                    if saves_calm:
                        plan = replace(plan, secured=plan.secured | {plan.slot})
                    available.append(plan)
                else:
                    held.append(replace(plan, hold=True))
            choices = available
        if rescue_calm and "冷静" in board.hand:
            # Compare against the cap at this node, including after a reveal or
            # a first emergency calm. Never consume a second one unnecessarily.
            def preserves_cap(plan):
                v = plan.value
                # Temporary rule loss is independent of calm. Compare paying
                # now to waiting for a reveal and rescuing only if necessary.
                return plan.card != "冷静" if 17 in rules else v.cap_after >= board.cap - 1e-8

            baseline = min(
                (p.value.loss + p.value.draw for p in choices if preserves_cap(p)), default=1
            )

            def rescue_rank(plan):
                risk = plan.value.loss + plan.value.draw
                allowed = preserves_cap(plan) or risk < baseline - 1e-9
                if allowed and plan.card == "冷静" and board.mission in ("finish", "marathon"):
                    # Prefer a reveal that needs rescue in fewer branches when
                    # no response worsens safety or the finish.
                    v = plan.value
                    allowed = not any(
                        q.card != "冷静" and q.value.loss + q.value.draw <= risk
                        and q.value.loss <= v.loss and q.value.win >= v.win
                        and q.value.forced_win >= v.forced_win
                        and (q.value.room_worst >= min(v.room_worst, 5) or (
                            board.mission == "marathon" and q.card == "查验"
                            and q.value.cap_floor >= v.cap_floor and q.value.room_worst >= 4
                            and risk == 0
                        ) or (
                            board.mission == "marathon" and not rules and risk == 0
                            and q.card == "查验" and "错乱之钟" in board.hand
                            and q.value.win > v.win + 1e-9 and q.value.room_worst >= 3
                            and q.value.cap_floor >= v.cap_floor
                            and q.value.opponent_after >= v.opponent_after
                        ))
                        and q.value.opponent_floor >= v.opponent_floor
                        and q.value.rule_exposure <= v.rule_exposure
                        and q.value.persistent_drop < v.persistent_drop - 1e-8
                        for q in choices
                    )
                # Below the danger threshold, surviving with the same cap
                # outranks a marginally better short-term score.
                return allowed, risk == 0, *rank(plan)

            ordered = sorted(choices, key=rescue_rank, reverse=True)
        else:
            ordered = sorted(choices, key=rank, reverse=True)
        return finish_before_reserve(board, ordered) + held

    def finish_before_reserve(board, ordered):
        """Compare the same single drink in every public layout (challenge 56 T38)."""
        direct = ordered[0]
        if (board.mission != "marathon" or not board.hold_setup
                or direct.card or direct.pair or forced or BLESS not in board.hand
                or board.stimulant or board.liver or board.reserve
                or not rules <= {1, 2} or direct.value.win or not direct.value.ongoing):
            return ordered
        # Every surviving branch has only one point of room. Holding the
        # blessing cannot make the next positive drink safe.
        if any(board.cap - board.player - w[direct.slot] > 1 for w in board.worlds):
            return ordered
        immediate = []
        for p in ordered:
            if (p.card != BLESS or p.hold or p.drink_slot != direct.slot
                    or p.slot == direct.slot or p.value.win <= 0):
                continue
            a, b = direct.value, p.value
            if (b.loss > a.loss + 1e-9 or b.loss + b.draw > a.loss + a.draw + 1e-9
                    or b.cap_floor < a.cap_floor or b.opponent_floor < a.opponent_floor
                    or b.room_worst < a.room_worst or b.match_win + 1e-9 < a.match_win):
                continue
            raw = board.worlds[0][p.slot]
            if 0 < raw < state.opponent_max - state.opponent <= raw * board.multiplier(rules):
                immediate.append(p)
        if not immediate:
            return ordered
        chosen = max(immediate, key=lambda p: (p.value.win, -p.value.loss, rank(p)))
        return [replace(chosen, last_sip=True), *(p for p in ordered if p is not chosen)]

    @cache
    def best(board, left):
        if projection is None and forced is None and (not left or not board.hand):
            # Only three direct drinks. Each has zero cost and preserves cap.
            # A remaining calm still affects the safe-first ordering.
            prefer_safe = last_life or bool(start.mission) or (rescue_calm and "冷静" in board.hand)
            high = None
            for i in SLOTS:
                v = settle(board, i, None)
                key = (*survival(v, prefer_safe), round(v.score, 10), -round(v.loss, 10))
                if high is None or key > high:
                    high, value, slot = key, v, i
            return _Plan(value, slot, secured=secured(board, slot, None))
        if projection is None:
            return ranked_moves(board, left)[0]
        # Only for the ordinary refill views: no rules, tax or forced
        # moves. Original intoxication and blessing eligibility still matter.
        key = (state.player, BLESS in start.hand, board, left)
        if key not in projection:
            projection[key] = ranked_moves(board, left)[0]
        return projection[key]

    def pairs(board, cost, play):
        # Index the three allocations by the cup LEFT to the rival.
        # Outward-facing slots always identify the player's own cups.
        for spare in SLOTS:
            pair = tuple(i for i in SLOTS if i != spare)
            value = settle(board, spare, PAIR)
            yield _Plan(
                value._replace(score=value.score - cost * value.ongoing),
                None if play else pair[0],
                PAIR if play else None,
                spent=int(play),
                pair=pair,
                secured=secured(board, spare, PAIR),
            )

    def moves(board, left):
        if forced == PAIR:
            yield from pairs(board, 0, False)
            return
        safe = False
        for i in SLOTS:
            choice = _Plan(settle(board, i, forced), i, secured=secured(board, i, forced))
            # Root alternatives remain available to the report, reset and rescue audit.
            if (projection is not None or left < depth) and choice.value.loss + choice.value.draw == 0:
                safe = True
            yield bell_outcomes(board, choice) if forced == "错乱之钟" else choice
        if not left:
            return
        for card in _COST:
            if card not in board.hand or board.player < thresholds[card]:
                continue
            hand = list(board.hand)
            hand.remove(card)
            after = replace(board, hand=tuple(hand))
            cost = hand_value(board.hand)
            if card != "呕吐之吻":
                cost -= hand_value(after.hand)
            if 19 in rules:
                if known_balance and coins < 100 * (1 + len(start.hand) - len(board.hand)):
                    continue
                cost += tax_cost(coins, len(start.hand) - len(board.hand), budget=budget)
                if board.mission in ("finish", "marathon") and 13 not in rules:
                    fee = 100 * (3 if 2 in rules else 2 if 1 in rules else 1)
                    if coins - fee * (1 + len(start.hand) - len(board.hand)) < 350:
                        cost += 9
            if card == PAIR:
                yield from pairs(after, cost, True)
            elif card == "兴奋剂":
                if not board.stimulant and not board.liver:
                    yield _prefix(card, None, best(replace(after, stimulant=True), left - 1), cost)
            elif card in _FORCED:
                picks = (_Plan(settle(after, i, card), i, secured=secured(after, i, card)) for i in SLOTS)
                choice = max(picks, key=rank)
                if card == "错乱之钟":
                    choice = bell_outcomes(after, choice)
                yield _prefix(card, None, choice, cost)
            elif card == "冷静":
                # A safe direct pick preserves this cap, so rescue_rank
                # forbids calm. Blessing eligibility needs all alternatives.
                if (safe and rescue_calm
                        and (BLESS not in board.hand or not board.visible or board.player < thresholds[BLESS])):
                    continue
                relief, reduction = campaign.calm_effect(board.player, 9 in rules, board.calm_rank)
                if board.player > 3 and board.cap > reduction:
                    calm = replace(after, player=max(0, board.player - relief), cap=board.cap - reduction)
                    yield _prefix(card, None, best(calm, left - 1), cost)
            elif card == "碎杯破局":
                for i in SLOTS:
                    v = settle(after, i, card)
                    yield _Plan(v._replace(score=v.score - cost * v.ongoing), i, card, spent=1)
            elif card == "恶魔的祝福":
                for i in sorted(board.visible):
                    factor = board.multiplier(rules)
                    boosted = after.change(i, factor * board.worlds[0][i], multiplier=factor)
                    yield _prefix(card, i, best(boosted, left - 1), cost)
            elif card == "天堂地狱":
                for i in SLOTS:
                    cases = [(v, 0.5, best(after.change(i, v), left - 1)) for v in (-3, 9)]
                    yield _observe(card, i, cases, cost, after, projection is None)
            elif card == "查验":
                for i in SLOTS:
                    if i in board.visible:
                        continue
                    values = sorted({w[i] for w in board.worlds})
                    if len(values) == 1 and not ("恶魔的祝福" in hand and left > 1):
                        continue
                    cases = [
                        (v, p, best(seen, left - 1))
                        for v, p, seen in _check_cases(after, i, rules)
                    ]
                    yield _observe(card, i, cases, cost, after, projection is None)

    options = [best(start, depth)] if projection is not None else ranked_moves(start, depth)
    best.cache_clear()
    hand_value.cache_clear()
    if projection is None:
        settlements.clear()  # Release large tables before cyclic collection.
    return options


def _initial(data, transformed):
    known = data.get("known", [None] * 3)
    if transformed:
        if not isinstance(known, (tuple, list)) or len(known) != 3:
            raise ValueError("变化后的杯位需要已揭示的度数")
        if any(type(known[i]) is not int or abs(known[i]) > 999 for i in transformed):
            raise ValueError("变化后的杯位需要已揭示的度数")
        data["known"] = [None if i in transformed else known[i] for i in SLOTS]
    state = State.parse(data)
    worlds = tuple(
        cups
        for cups in sorted(set(permutations(state.drinks)))
        if all(v is None or v == cups[i] for i, v in enumerate(state.known))
    )
    visible = frozenset(i for i in SLOTS if state.known[i] is not None)
    board = _Board(worlds, visible, state.player, state.player_max, ())
    for i in transformed:
        board = board.change(i, known[i])
    return state, board


def _unknown(action):
    return {
        **action,
        **dict.fromkeys(_Value._fields),
        "sequence": [action["title"]],
        "branches": [],
    }


def _speculative(board):
    options = []
    for card in sorted(set(board.hand) - _COST.keys()):
        option = _unknown({"action": "use", "card": card, "title": card})
        option["reason"] = {
            "重置一饮": "重抽手牌的分布未知。",
        }.get(card, "未知效果，未纳入决策。")
        options.append({**option, "executable": False})
    return options


def policy_fields(source):
    limits = {"match_weight": 1, "low_probability": 1, "control": 1, "carry_weight": 50, "carry_floor": 30}
    settings = {k: source[k] for k in limits if k in source}
    for name, value in settings.items():
        if name == "carry_floor" and type(value) is not int:
            raise ValueError("carry_floor 需要整数")
        if type(value) not in (int, float) or not 0 <= value <= limits[name]:
            raise ValueError(f"{name} 需要 0 至 {limits[name]} 的数字")
    for name in ("rescue_calm", "attack", "hold_setup", "chain_reserve", "protect_combo"):
        if name in source:
            if type(source[name]) is not bool:
                raise ValueError(f"{name} 需要布尔值")
            settings[name] = source[name]
    return settings


def _pair_finish_depth(board, rules, gap):
    """A fixed flip can make the two non-target cups safe for a double drink."""
    if (rules not in ({1}, {2}) or board.mission != "marathon" or not board.hold_setup
            or board.reserve or board.liver or board.stimulant or board.player < 10
            or board.hand.count(BLESS) != 2 or PAIR not in board.hand
            or "天堂地狱" not in board.hand):
        return 0
    room = board.cap - board.player
    scale = board.multiplier(rules)
    targets = board.visible
    if not targets:
        # Even three identical cups need an actual reveal to enable blessing.
        # The extra reveal, if any, cannot change the allocation.
        if len(board.hand) != 5 or "查验" not in board.hand or len(set(board.worlds[0])) != 1:
            return 0
        targets = (0,)
    elif len(board.hand) != 4:
        return 0
    for target in targets:
        degree = board.worlds[0][target]
        if degree <= 9 or not degree * scale < gap <= degree * scale * scale:
            continue
        for flip in SLOTS:
            if flip == target:
                continue
            other = 3 - target - flip
            # Choose the same two positions across every public permutation.
            if all(w[target] == degree and w[flip] > 9 and w[other] > 0
                   and 9 + w[other] < room <= w[flip] + w[other] for w in board.worlds):
                return len(board.hand)
    return 0


def solve(raw: dict, depth: int = 3, *, _projection=None, auto_finish=False) -> dict:
    """Plan at most depth cards followed by a pick. Recompute after each action.

    Use tactics.decide fields and effective thresholds by name. For a publicly
    changed cup of unknown original value include its slot in transformed, its
    new number in known and keep the original drinks. For a known original,
    update drinks directly. forced identifies a card already played before pick.
    """
    if not isinstance(raw, dict):
        raise TypeError("需要局面 JSON 对象")
    if type(depth) is not int or not 0 <= depth <= 6:
        raise ValueError("depth 需要 0 至 6 的整数")
    policy_fields(raw)
    data = raw.copy()
    if "attack" in data:
        mode = data.pop("attack")
        with attack.use_attack(mode):
            return solve(data, depth, _projection=_projection, auto_finish=auto_finish)
    rescue_calm = data.pop("rescue_calm", True)
    stimulant = data.pop("stimulant_used", False)
    if type(stimulant) is not bool:
        raise ValueError("stimulant_used 需要布尔值")
    match_weight = data.pop("match_weight", 0)
    hold_setup = data.pop("hold_setup", False) and attack.enabled(match_weight)
    data.pop("chain_reserve", None)  # Only used in the discard phase.
    data.pop("protect_combo", None)  # Only used by the redraw comparison.
    low_probability = data.pop("low_probability", 0.5)
    budget = data.pop("budget", None)
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("budget 需要非负整数")
    horizon = data.pop("horizon", 0)
    if type(horizon) is not int or not 0 <= horizon <= 4:
        raise ValueError("horizon 需要 0 至 4 的整数")
    phase = data.pop("phase", "play")
    forced = data.pop("forced", None)
    transformed = data.pop("transformed", [])
    rules = data.pop("rules", [])
    cards = data.pop("cards", [])
    reserve = data.pop("reserve", [])
    bell_upgrade = data.pop("bell_upgrade", False)
    if type(bell_upgrade) is not bool:
        raise ValueError("bell_upgrade 需要布尔值")
    control = data.pop("control", CONTROL)
    if attack.enabled(match_weight):
        if not rescue_calm:
            raise ValueError("强进攻必须开启冷静救急保护")
        control = attack.CONTROL
    carry_weight = data.pop("carry_weight", CARRY_WEIGHT)
    carry_floor = data.pop("carry_floor", CARRY_FLOOR)
    lives = data.pop("lives", None)
    if lives is not None and (type(lives) is not int or lives < 0):
        raise ValueError("lives 应为非负整数")
    if not isinstance(reserve, list) or not all(isinstance(c, str) for c in reserve):
        raise ValueError("reserve 应为暂不可用的手牌列表")
    thresholds = data.pop("thresholds", {})
    cost = data.pop("reroll_cost", None)
    coins = data.pop("coins", 0)
    if phase not in ("offer", "play", "pick"):
        raise ValueError("phase 需要 offer、play 或 pick")
    if forced is not None and (phase != "pick" or forced not in (*_FORCED, PAIR)):
        raise ValueError("forced 仅适用于双杯双饮、错乱之钟或呕吐之吻后的选杯")
    if not isinstance(transformed, list) or any(
        type(i) is not int or i not in SLOTS for i in transformed
    ):
        raise ValueError("transformed 需要公开变化的杯位数组")
    if len(set(transformed)) != len(transformed) or (transformed and phase == "offer"):
        raise ValueError("transformed 只允许洗牌后不重复的杯位")
    if not isinstance(rules, list) or any(type(i) is not int or i < 0 for i in rules):
        raise ValueError("rules 需要非负整数数组")
    rules = set(rules)
    if not isinstance(cards, list) or any(not isinstance(c, str) or not c.strip() for c in cards):
        raise ValueError("cards 需要非空牌名组成的数组")
    if not isinstance(thresholds, dict) or any(
        not isinstance(c, str) or not c.strip() or type(n) is not int or n < 0
        for c, n in thresholds.items()
    ):
        raise ValueError("thresholds 需要牌名到有效醉酒度门槛的映射")
    if (
        type(coins) is not int
        or coins < 0
        or (cost is not None and (type(cost) is not int or cost < 0))
    ):
        raise ValueError("coins 和 reroll_cost 需要非负整数")

    mission = data.pop("mission", "")
    calm_rank = data.pop("calm_rank", 1)
    blessing_rank = data.pop("blessing_rank", 1)
    if type(blessing_rank) is not int or not 1 <= blessing_rank <= 4:
        raise ValueError("祝福等级须在 1 到 4 之间")
    bell_rank = data.pop("bell_rank", 0)
    if type(bell_rank) is not int or not 0 <= bell_rank <= 3:
        raise ValueError("钟的等级仅核验到三级，0 代表历史模型")
    if type(calm_rank) is not int or not 1 <= calm_rank <= 4:
        raise ValueError("冷静解锁等级须在 1 到 4 之间")
    kiss_threshold = data.pop("kiss_threshold", None)
    if mission and mission not in campaign.NAMES:
        raise ValueError("未知晋级目标")
    state, board = _initial(data, transformed)
    if state.inspect and "查验" not in cards:
        cards = [*cards, "查验"]
    state = replace(state, inspect=False)
    # The supplied hand is already playable. Use the ordinary requirement for
    # rechecking after calm, without overriding a currently enabled card.
    required = {}
    for c in cards:
        base = BASE.get(c, 0)
        if 9 in rules:
            base += 20
        elif c != PAIR:
            base = min(state.player, base)
        required[c] = thresholds.get(c, base)
    reserve = [*reserve, *(c for c in cards if state.player < required[c])]
    hand = tuple(sorted(c for c in cards if state.player >= required[c]))
    if phase == "pick":
        reserve.extend(hand)
        hand = ()
    board = replace(
        board,
        hand=hand,
        reserve=tuple(reserve),
        low_probability=low_probability,
        match_weight=match_weight,
        carry_weight=carry_weight,
        carry_floor=carry_floor,
        hold_setup=hold_setup,
        mission=mission,
        calm_rank=calm_rank,
        blessing_rank=blessing_rank,
        bell_rank=bell_rank,
        fog=9 in rules,
        kiss_threshold=kiss_threshold,
        liver=2 if "恶魔之肝" in reserve else int("恶魔之肝 Lv.1" in reserve),
        stimulant=stimulant,
        bell_upgrade=bell_upgrade,
    )

    def search(position, table, limit):
        return _search(
            position,
            rules,
            required,
            table,
            limit,
            forced,
            horizon,
            lives in (0, 1),
            control,
            coins,
            budget,
            rescue_calm, _projection, known_balance="coins" in raw,
        )

    def plan_turn(position, table):
        # Never expand a caller-specified limit or speculative refill search.
        if auto_finish and rescue_calm and not forced and _projection is None:
            limit = _pair_finish_depth(table, rules, position.opponent_max - position.opponent)
            if limit > depth:
                plans = search(position, table, limit)
                v = plans[0].value
                if (v.forced_win >= 1 - 1e-9 and v.loss + v.draw == 0
                        and v.room_worst > 0 and v.persistent_drop == 0):
                    return plans, limit
        return search(position, table, depth), depth

    if phase == "offer":

        def forecast(menu):
            shuffled = replace(state, drinks=tuple(menu), known=(None,) * 3)
            worlds = tuple(sorted(set(permutations(menu))))
            offered = replace(board, worlds=worlds, visible=frozenset())
            choices, limit = plan_turn(shuffled, offered)
            if sorted(menu) == sorted(state.drinks) == [1, 1, 1] and PAIR in hand:
                from .refill import compare

                candidates = [p.option() for p in choices]
                compare(candidates, shuffled, offered, rules, raw, depth)
                return candidates[0]
            option = choices[0].option()
            if limit > depth:
                option["finish_depth"] = limit
            return option

        return evaluate_offer(state, rules, lives, cost, forecast,
                              aggressive=attack.enabled(match_weight), hold_setup=hold_setup,
                              finish_ones=(board.mission == "marathon" and not rules and hold_setup
                                           and not board.reserve and not board.liver and not board.stimulant
                                           and board.multiplier(rules) < state.opponent_max - state.opponent <= 5
                                           and hand.count(BLESS) <= 1
                                           and set(hand) <= {"冷静", "查验", BLESS, "天堂地狱"}),
                              conserve=board.mission == "marathon" and lives == 0
                              and not board.reserve and set(hand) <= {"查验", "冷静"})

    plans, limit = plan_turn(state, board)
    if _projection is not None:
        return {"score": plans[0].rank()[0], "match_win": plans[0].value.match_win}
    options = [plan.option() for plan in plans]
    if limit > depth:
        options[0]["finish_depth"] = limit
    if phase == "play" and PAIR in hand and board.worlds[0] == (1, 1, 1):
        from .refill import compare

        compare(options, state, board, rules, raw, depth)
    for o in options:
        if o.get("card") == "恶魔的祝福":
            i = o["slot"]
            o["table"] = board.change(i, board.worlds[0][i] * board.multiplier(rules)).table()
    top = options[0]
    decision = {
        k: top[k] for k in ("action", "slot", "slots", "opponent_slot", "card", "title") if k in top
    }
    reason = f"本回合预计胜 {top['win']:.0%}，单独出局 {top['loss']:.0%}。"
    if "slots" in top:
        spare = top["opponent_slot"]
        remaining = {w[spare] for w in board.worlds}
        label = f"（{next(iter(remaining))} 度）" if len(remaining) == 1 else ""
        reason = f"留{'左中右'[spare]}杯{label}给梵。我方预计 {top['player_after']:.1f} 度，梵 {top['opponent_after']:.1f} 度。"
    elif len(top["sequence"]) > 1:
        reason += "下一步" + top["sequence"][1] + "。"
    elif forced == "错乱之钟":
        reason += f"先选定杯位，错乱成功率 {board.bell_chance():.0%}。"
    elif top["branches"]:
        reason += "揭示后按可见结果重算。"
    elif top.get("card") == "碎杯破局":
        reason += "砸杯后跳过我方饮酒。"
    else:
        reason += "兼顾双方剩余容量与保留手牌。"
    direct_best = next((o for o in options if o["action"] == "pick"), None)
    if direct_best and top.get("card") and "slots" not in top:
        if top["forced_win"] > direct_best["forced_win"] + 0.001:
            reason = (
                f"即使梵总选对她最有利的杯，本回合胜率仍有 {top['forced_win']:.0%}"
                f"（直接选杯 {direct_best['forced_win']:.0%}）。"
            )
        elif top["safe_pressure"] > direct_best["safe_pressure"] + 0.001:
            reason = (
                f"安全施压从 {direct_best['safe_pressure']:.0%} 提高到 {top['safe_pressure']:.0%}。"
                f"我方最高 {top['player_worst']} 度，梵最低 {top['opponent_floor']} 度。"
            )
        if top["card"] in ("查验", "天堂地狱") and "揭示" not in reason:
            reason += "揭示后按分支续招。"
    if top.get("card") == "错乱之钟":
        reason = f"{top['sequence'][1]}。错乱成功率 {board.bell_chance():.0%}，梵预计为 {top['opponent_after']:.1f} 度。"
    if top.get("card") == "兴奋剂":
        reason += "饮酒后才获得恶魔之肝，当前这杯仍按原伤害计算。"
    if top.get("card") == BLESS:
        if top.get("last_sip"):
            degree = board.worlds[0][top["slot"]]
            reason += (f"继续对局时仅余 1 度。把 {degree} 度放大到 {degree * board.multiplier(rules)} 度，"
                       "梵喝这杯就会出局。她也可能选另一杯，无法保证取胜。")
        elif 17 in rules and top["forced_win"] >= 1 - 1e-9 and top["cap_floor"] == board.cap:
            reason += "按当前倍率放大后可保证取胜，并避免梵的祝福扣上限。"
        else:
            reason += ("已核对所有分支，放大收益确定。" if top["boost_guaranteed"]
                       else "放大收益未必确定，但能提高当回合胜率或降低出局风险。")
    elif any(o.get("card") == BLESS and o.get("executable") is False for o in options):
        reason += "翻倍收益不能保证，保留祝福。"
    if match_weight and top["action"] == "pick" and top["ongoing"] > 0:
        alternative = next((o for o in options if o["action"] == "use"), None)
        if alternative:
            for metric, label in (("match_win", "整场估算"), ("win_by_next", "下轮结束前胜率")):
                if top[metric] - alternative[metric] > 0.005:
                    model = "强进攻模型" if attack.enabled(match_weight) and metric == "match_win" else "普通酒单模型"
                    reason = (
                        f"保留{alternative['card']}。{model}下，直接选杯的{label}为"
                        f" {top[metric]:.1%}，现在用牌为 {alternative[metric]:.1%}。"
                    )
                    break
    if rescue_calm and "冷静" in hand:
        reason += "冷静仅在能降低出局或平局风险时使用。"
    elif (lives in (0, 1) and not top.get("last_sip") and top["loss"] + top["draw"] == 0
          and any(o["score"] > top["score"] + 1e-8 for o in options)):
        reason += "处于保命阶段，优先选择不会出局或打平的路线。"
    if match_weight and "冷静" in hand:
        if top["carry_cost"]:
            reason += f"已计入跨场代价，预计上限降至 {top['cap_after']:.1f} 度。"
        else:
            reason += "这条路线无需消耗冷静。"
    if top["rule_drop"] > 1e-8:
        reason += (f"梵的祝福预计扣 {top['rule_drop']:.1f} 度，"
                   f"最差余量 {top['room_worst']} 度，平局重赛继承。")
    if limit > depth:
        reason += (f"已验证 {limit} 张连招。两次祝福放大同一杯，翻掉另一杯高度酒。"
                   f"即使翻到 9 度，双饮后我方最高 {top['player_worst']} 度。")
    decision["reason"] = reason
    if "refill" in top:
        draw = top["refill"]
        decision["reason"] = (
            f"三杯均为 1 度，双饮多喝 1 度。扣除双饮后，预计下轮手牌从 {draw['single'][2]:.1f} "
            f"增至 {draw['independent'][2]:.1f} 张。两组试算均支持补牌，抽牌结果不确定。"
        )
    assumptions = [
        "整场估算按各结算分支递推。普通酒单 1/1/5 和 1/5/5 各半，每回合 50% 补一张查验。忽略未来梵诡、换酒和收入，平局不算赢，未按实战校准。",
        f"未知排列等可能。梵自由二选一时按 {low_probability:.1%} 概率喝较低杯，另评估最不利的应对。",
        f"布局权重 {control:.0%}。对方能避开的收益按权重折减。继续时另计梵最少增量减我方正增量的两倍，限制在 ±9 度后每度 0.5 分再乘权重。",
        "安全施压指我方不出局且增加不超过 1 度，梵无论怎样选都至少增加 5 度或出局。强制获胜要求我方存活且梵没有安全杯。",
        f"评分为启发式效用。胜 100，负 −{120 if lives in (0, 1) else 100}，平 −50。继续时比较我方双倍余量与梵的余量，并扣除用牌成本。",
        "醉酒度为结算后期望。最高度按变化后的三杯计算，并列均算，跳过饮酒不算。",
    ]
    if attack.enabled(match_weight):
        assumptions[0] = "强进攻采用合成对局拟合的续局估值，计入剩余手牌。未经实战概率校准。"
        assumptions[4] = "本轮结算胜负和安全限制不变，继续分支按 90 ×（2 × 估计值 − 1）评分。"
        if hold_setup:
            assumptions.append("余量充足时保留最后一张查验和碎杯，查验配双饮、钟或祝福另加分。余量不足 11 度时取消留牌加分。")
        if "冷静" in hand:
            assumptions.append("计入上限的跨场代价，只有降低当前出局或平局风险才考虑使用。")
    elif match_weight:
        if "冷静" in hand:
            assumptions.append(
                f"冷静按已解锁 {calm_rank} 阶和出牌时醉意计算，脑雾抬高门槛。当前场按新上限递推，另按本回合损失比例乘 {carry_weight:g} 扣分，"
                f"低于 {carry_floor} 的新增缺口每度再扣 1 分。此分值是启发式估计，实际以游戏最新上限为准。"
            )
        assumptions.append(
            f"继续分支按 {match_weight:.0%} 权重计入整场模型。最多保留两张查验、两张冷静、一张双杯和一张碎杯，"
            "每轮最多冷静一次。下轮结束前可赢按优先速胜另算，含改酒配双杯的保守机会。"
            "仅在梵余量超过 100 时整场概率回退为查验模型。"
        )
    if lives in (0, 1):
        assumptions.append(
            "剩余蜡烛不超过一根，各分支优先选择可避免出局和平局的行动。单独出局代价增加 20 分。"
        )
    if not attack.enabled(match_weight) and control and "查验" in hand and state.player_max - state.player <= 5:
        assumptions.append(
            "余量不超过 5 度，查验的基础留牌成本降至两至五成，优先找出能免伤的分配。"
        )
    if phase == "play" and hand and not attack.enabled(match_weight):
        assumptions.append(
            "用牌成本取出牌前后的手牌价值差，含暂不可用的牌。按价值最高的五张估算留牌，"
            "第三张起的查验按 25% 计，其他重复牌按 65% 计。"
        )
    if 9 in rules:
        assumptions.append("脑雾使基础门槛提高 20 度。输入的有效门槛已包含加成。")
    if horizon:
        assumptions.append(
            f"额外前瞻 {horizon} 回合仅影响评分。未来酒单假设 1/1/5 和 1/5/5 各半，每轮有一次查验的机会为 50%，其余卡牌和梵诡不计。"
        )
    if "冷静" in hand and set(hand) - thresholds.keys():
        assumptions.append("冷静后按有效门槛复核。缺少门槛时参考基础牌面及脑雾限制。")
    if "恶魔的祝福" in hand:
        assumptions.append(f"祝福仅对明杯试算。已生效的倍率取实际值，当前按已解锁 {blessing_rank} 阶 ×{board.multiplier(rules)}，出牌后重算。逐分支核对对方必增或我方必减，不能保证时仅为当轮争胜或避险使用。")
    if PAIR in hand or forced == PAIR:
        assumptions.append(
            "双杯双饮立即结束出牌，枚举我方两杯，梵只能喝剩杯。按两杯合计后结算、最低为零估算。"
        )
    if "错乱之钟" in hand or forced == "错乱之钟":
        assumptions.append(
            f"错乱之钟按 {board.bell_chance():.0%} 机会喝两杯合计度数，选杯时未知成败。"
        )
    if "烂醉 Lv.1" in board.reserve:
        assumptions.append("宿醉生成烂醉，按每杯额外 1 度保守试算，双杯、负杯和多张叠加待核。")
    if board.liver:
        assumptions.append(
            f"恶魔之肝按正饮酒量合计减 {board.liver}，最低增量为零。多张只取最高值，双杯叠加未验证。"
        )
    if "refill" in top:
        assumptions.append(
            "按 13 个三杯 1 的单饮样本独立抽两次，并用 5 个其他酒单双饮净增 2 的样本交叉试算。"
            "下轮按两种普通混合酒单各半，不含未来规则变化。两种估计均偏好双饮才采用，取较低估计。"
        )
    if "兴奋剂" in hand or board.stimulant:
        assumptions.append(
            "兴奋剂按饮用杯数抽取恶魔之肝。本回合无新增减伤，继续对局时仅按未来一次减 1 估值。"
            "不预支多张叠加、升级和第二回合收益。已有肝牌或本回合已用时不重复打出。"
        )
    if "呕吐之吻" in hand or forced == "呕吐之吻":
        assumptions.append("呕吐之吻按正增量全部转给梵估算，并扣除失去其他手牌的成本。")
    if "天堂地狱" in hand:
        assumptions.append("天堂地狱按各半概率揭示 −3 或 9 度，不推断原杯的隐藏度数。")
    if 13 in rules:
        assumptions.append("恶魔谕令按梵减去所喝的度数计算。")
    if 14 in rules:
        assumptions.append("规则 14 按梵超出上限至少 10 度才出局，否则触顶后恢复到上限减 6。")
    if 19 in rules:
        assumptions.append(
            "诡计税按每张 100 枚估算。扣除最多 350 枚换规则预留后，剩余不超过 200 枚时每张扣 1.5 分，"
            "超过时按 200 除以余额的比例折减。未预测后续硬币收入。"
        )
    if 17 in rules:
        assumptions.append("梵的祝福按双饮合计，吻转出的正度数不计作我方饮酒。我方不高于梵时减 10，平局重赛继承，回酒吧后恢复。")
    other = sorted(rules - {9, 13, 14, 17, 19})
    if other:
        assumptions.append(f"规则 {other} 仅使用已反映在公开输入中的效果。")
    return {
        "decision": decision,
        "table": board.table(),
        "options": options,
        "speculative": _speculative(board),
        "assumptions": assumptions,
    }
