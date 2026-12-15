from collections import Counter
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class State:
    player: int
    player_max: int
    opponent: int
    opponent_max: int
    drinks: tuple[int, int, int]
    known: tuple[int | None, int | None, int | None] = (None, None, None)
    inspect: bool = False

    @classmethod
    def parse(cls, raw: dict) -> "State":
        if not isinstance(raw, dict):
            raise TypeError("需要局面 JSON 对象")
        extras = raw.keys() - cls.__dataclass_fields__.keys()
        if extras:
            raise ValueError("未知字段 " + ", ".join(sorted(extras)))
        for key in ("player", "opponent"):
            now, cap = raw.get(key), raw.get(key + "_max")
            if type(now) is not int or type(cap) is not int or not 0 <= now < cap <= 999:
                raise ValueError(f"{key} 需要整数，0 ≤ 当前值 < 上限 ≤ 999")
        drinks = raw.get("drinks")
        known = raw.get("known", [None] * 3)
        for name, values in (("drinks", drinks), ("known", known)):
            if not isinstance(values, (list, tuple)) or len(values) != 3:
                raise ValueError(f"{name} 需要左、中、右三个值")
            for value in values:
                if value is None and name == "known":
                    continue
                if type(value) is not int or not -999 <= value <= 999:
                    raise ValueError(f"{name} 中的度数需要是 -999 至 999 的整数")
        if Counter(v for v in known if v is not None) - Counter(drinks):
            raise ValueError("已知杯位与候选酒的度数或数量不符")
        if type(raw.get("inspect", False)) is not bool:
            raise ValueError("inspect 只能为 true 或 false")
        return cls(**{**raw, "drinks": tuple(drinks), "known": tuple(known)})

    def to_dict(self):
        return asdict(self)
