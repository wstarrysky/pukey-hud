"""Validate the published schema and hidden-cup masking without accessing the game."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

CARDS = "查验 双杯双饮 冷静 恶魔的祝福 错乱之钟 碎杯破局 兴奋剂 天堂地狱 呕吐之吻 重置一饮".split()
TARGETS = ["GA_SkillEffect_SelectGlass_" + name + "_C" for name in
           ("CheckGlassAlcohol", "ChangeDrinkByCoinflip", "MultiplyAlcohol", "RemoveGlass")]
PHASES = ("BustBartender BustBoth BustPlayer Cheer DrawCard PlayDrinkToBoard SelectGlassPlayer "
          "SelectTrickCard SelectedGlassBoth SuggestChangeRules").split()
ACTIONS = "accept discard discard_ok flip mulligan pick target use".split()
RULES = {1, 2, 3, 4, 6, 7, 8, 9, 11, 12, 13, 14, 15, 17, 19}
DEGREES = {-3, 1, 2, 3, 5, 9, 10, 15, 18, 76, 77}


def check(condition, hint):
    if not condition:
        raise ValueError(hint)


def number(v, lo, hi):
    check(type(v) is int and lo <= v <= hi, "integer out of bounds")
    return v


def boolean(v):
    check(type(v) is bool, "not boolean")
    return v


def tag(v, allowed):
    check(type(v) is str and v in allowed, "unknown label")
    return v


def code(v, allowed):
    check(type(v) is int and v in allowed, "unrecognized game value")
    return v


def many(seq, lengths, clean):
    check(type(seq) is list and len(seq) in lengths, "unexpected list length")
    return [clean(item) for item in seq]


def drinks(seq):
    return many(seq, (0, 3), lambda v: code(v, DEGREES))


def cup(c):
    if not boolean(c["known"]):
        return {"known": False, "alcohol": None, "multiplier": None}
    multiple = c.get("multiplier")
    check(multiple is None or (type(multiple) in (int, float) and multiple in (1, 2, 3, 4, 5, 9)),
          "invalid multiplier")
    return {"known": True, "alcohol": code(c["alcohol"], DEGREES), "multiplier": multiple}


def card(c):
    return {"id": code(c["id"], {*range(1, 11), 101, 102, 103, 104, 201}),
            "required": number(c["required"], 0, 99), "selectable": boolean(c["selectable"]),
            "sealed": boolean(c["sealed"])}


def board(s):
    check(type(s) is dict and "cheat" not in s, "invalid public state")
    result = {"mode": tag(s["mode"], ("fair",)), "level": number(s["level"], 3, 5),
              "round": number(s["round"], 1, 69), "turn": number(s["turn"], 1, 99),
              "player": number(s["player"], 0, 99), "player_max": number(s["player_max"], 1, 99),
              "opponent": number(s["opponent"], 0, 300),
              "opponent_max": number(s["opponent_max"], 1, 300),
              "lives": number(s["lives"], 0, 3), "coins": number(s["coins"], 0, 999),
              "gauge": number(s["gauge"], 0, 3),
              "rules": many(s["rules"], range(3), lambda v: code(v, RULES)),
              "phases": many(s["phases"], (1, 3), lambda v: tag(v, PHASES)),
              "targeting": None if s["targeting"] is None else tag(s["targeting"], TARGETS),
              "deck": drinks(s["deck"]), "hand": many(s["hand"], range(12), card),
              "cups": many(s["cups"], (0, 3), cup),
              "marked": many(s["marked"], range(4), lambda v: number(v, 0, 10))}
    for key in ("player_bust", "opponent_bust"):
        result[key] = boolean(s[key])
    for key in ("suggestion", "partner"):
        result[key] = None if s[key] is None else code(s[key], RULES)
    for key, high in (("reroll_cost", 999), ("discard", 3)):
        result[key] = None if s[key] is None else number(s[key], 0, high)
    return result


def sanitize(row):
    check("cheat" not in row and row.get("mode", "fair") == "fair", "nonpublic input")
    before = board(row["before"])
    out = {"before": before}
    if row.get("manual") is True:
        out["manual"] = True
    if "stop" in row:
        actual = {(True, True): "draw", (True, False): "loss", (False, True): "win"}
        outcome = actual.get((before["player_bust"], before["opponent_bust"]))
        check(row["stop"] == "settlement" and outcome and row["outcome"] == outcome,
              "invalid settlement")
        return dict(out, stop="settlement", outcome=outcome)
    d = row["decision"]
    choice = {"action": tag(d["action"], ACTIONS)}
    if "card" in d:
        choice["card"] = tag(d["card"], CARDS)
    for key, hi in (("index", 10), ("slot", 2)):
        if key in d:
            choice[key] = number(d[key], 0, hi)
    if "slots" in d:
        choice["slots"] = many(d["slots"], (2,), lambda x: number(x, 0, 2))
        check(len(set(choice["slots"])) == 2, "duplicate slot")
    if "pair_step" in d:
        choice["pair_step"] = number(d["pair_step"], 2, 2)
    out.update(decision=choice, key=tag(row["key"], ("ok",)), drinks=drinks(row["drinks"]),
               budget=number(row["budget"], 0, 2400), paid=boolean(row["paid"]),
               forced=None if row["forced"] is None else tag(row["forced"], ("双杯双饮", "呕吐之吻", "错乱之钟")),
               transformed=many(row["transformed"], range(4), lambda x: number(x, 0, 2)))
    for key in ("calm_rank", "blessing_rank", "bell_rank"):
        if key in row:
            out[key] = number(row[key], 1, 3 if key == "bell_rank" else 4)
    for key in ("reset_used", "stimulant_used", "kiss_used"):
        if key in row:
            out[key] = boolean(row[key])
    if "goal" in row:
        out["goal"] = tag(row["goal"], ("advance", "kiss"))
    return out



def validate(folder):
    expected = set()
    hashes = set()
    for split in ("train", "validation"):
        counts = Counter()
        stages = set()
        for path in sorted((folder / split).glob("*.jsonl")):
            rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
            cleaned = [sanitize(row) for row in rows]
            check(cleaned == rows, "extra keys or unmasked cups")
            check(rows and rows[-1].get("stop") == "settlement" and
                  all(r.get("key") == "ok" for r in rows[:-1]), "unfinished game")
            stage = {(r["before"]["level"], r["before"]["round"]) for r in rows}
            check(len(stage) == 1 and not stage & expected, "overlapping or inconsistent stage")
            stages.update(stage)
            turns = [r["before"]["turn"] for r in rows]
            check(turns == sorted(turns) and set(turns) == set(range(1,turns[-1]+1)), "missing turn")
            digest = sha256(json.dumps(rows,sort_keys=True).encode()).digest()
            check(digest not in hashes, "duplicated game")
            hashes.add(digest)
            counts.update({"games":1,"rows":len(rows),"turns":turns[-1],rows[-1]["outcome"]:1,
                           "manual":sum(r.get("manual",False) for r in rows),
                           "unknown_cups":sum(not c["known"] for r in rows for c in r["before"]["cups"])})
        check(counts["games"] > 0, "empty split")
        expected.update(stages)
        print(split, dict(counts))


if __name__ == "__main__":
    validate(Path(__file__).resolve().parents[1] / "dataset")
