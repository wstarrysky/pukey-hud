"""Build only synthetic public test inputs. Run python -B create-fixtures.py.

These are independent puzzles, never a recorded session. Line numbers are
1-based compatibility slots for pukey.strategy_pack._checks. Blank padding
must be skipped before JSON decoding by the release staging script.
"""
import json
import sys
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent


def puzzle(phase, player, drinks=(), *, cards=(), known=(), cost=None, suggestion=None):
    menu = list(drinks)
    cups = [{"known": False} for _ in menu] if phase.startswith("Select") else []
    for index, value in known:
        cups[index] = {"known": True, "alcohol": value}
    state = {
        "mode": "fair", "phases": [phase],
        "player": player, "player_max": 20, "player_bust": False,
        "opponent": 10, "opponent_max": 30, "opponent_bust": False,
        "lives": 2, "coins": 500, "rules": [],
        "hand": [{"id": card, "required": threshold, "selectable": True, "sealed": False}
                 for card, threshold in cards],
        "cups": cups, "deck": menu if phase == "PlayDrinkToBoard" else [],
        "reroll_cost": cost, "suggestion": suggestion,
    }
    return {"before": state, "drinks": menu, "budget": 500, "paid": False}


def fixtures():
    play, pick = "SelectTrickCard", "SelectGlassPlayer"
    calm, stimulant = (3, 2), (7, 1)
    return {
        # At 10/20 all choices are safe. At 18/20 the same menu requires calm.
        6: {140: puzzle(play, 10, (5, 5, 5), cards=[calm])},
        7: {
            14: puzzle("SuggestChangeRules", 17, suggestion=2, cost=100),
            18: puzzle("PlayDrinkToBoard", 17, (5, 5, 5), cost=0),
            22: puzzle(pick, 17, (5, 5, 5)),  # Last life, no escape.
        },
        8: {
            24: puzzle(pick, 17, (1, 5, 5), known=[(1, 1)]),
            70: puzzle(play, 16, (1, 5, 5), cards=[calm, stimulant], known=[(2, 1)]),
            130: puzzle(play, 16, (1, 1, 5), cards=[calm], known=[(0, 5)]),
        },
    }


def verify(paths):
    # Give the unmodified worker its expected examples/ layout locally.
    sys.path.insert(0, str(SOURCE))
    from pukey import strategy_pack
    from tools.desk_engine import dispatch

    with TemporaryDirectory(dir=HERE) as stage, patch.object(strategy_pack, "ROOT", Path(stage)):
        examples = Path(stage) / "examples"
        examples.mkdir()
        for path in paths:
            copyfile(path, examples / path.name)
        print("baseline", strategy_pack._checks({}))
        for path in sorted((SOURCE / "desktop/cards").glob("*.json")):
            card = json.loads(path.read_text(encoding="utf-8-sig"))
            for entry in [card, *card.get("rules", [])]:
                result = dispatch("verify", Path(stage), entry["strategy"])
                print(path.name, result["id"], len(result["checks"]), "checks passed")


if __name__ == "__main__":
    files = []
    for number, rows in fixtures().items():
        path = HERE / f"fair-battle-{number}.jsonl"
        lines = [json.dumps(rows[i], separators=(",", ":")) if i in rows else ""
                 for i in range(1, max(rows) + 1)]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        files.append(path)
    verify(files)
