import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pukey.desktop import send_key
from pukey.pilot import baseline_plan, choose_key, drive


def card(cid=1, **changes):
    return {"id": cid, "required": 1, "selectable": True, "sealed": False, **changes}


def state(phase="SelectTrickCard", **changes):
    return {
        "mode": "fair",
        "level": 3,
        "round": 4,
        "turn": 12,
        "phases": [phase],
        "player": 5,
        "player_max": 26,
        "player_bust": False,
        "opponent": 51,
        "opponent_max": 78,
        "opponent_bust": False,
        "lives": 1,
        "rules": [],
        "coins": 769,
        "reroll_cost": None,
        "suggestion": None,
        "partner": None,
        "deck": [],
        "hand": [card()],
        "focus": "card:1",
        "cursor": 0,
        "discard": None,
        "marked": [],
        "coin": False,
        "targeting": None,
        "gauge": 0,
        "cups": [{"known": False, "alcohol": None, "focus": i == 0} for i in range(3)],
        **changes,
    }


class CursorTest(unittest.TestCase):
    def test_game_process_change_prevents_delivery(self):
        user = Mock()
        with (
            patch("pukey.desktop.game_window", return_value=(user, 5)),
            self.assertRaises(ValueError),
        ):
            send_key("ok", expected_pid=123)
        user.PostMessageW.assert_not_called()

    def test_no_guessing_cursor_or_card(self):
        action = {"action": "use", "card": "查验", "slot": 0}
        self.assertEqual(choose_key(state(), action), "ok")
        for s in [
            state(cursor=None),
            state(focus="card:8"),
            state(hand=[None]),
            state(hand=[card(sealed=True)]),
            state(hand=[card(selectable=False)]),
            state(hand=[card(required=6)]),
            state(rules=[9]),
        ]:
            with self.subTest(s=s):
                self.assertIsNone(choose_key(s, action))

    def test_duplicate_cards_require_playable_copy(self):
        action = {"action": "use", "card": "查验", "slot": 0}
        self.assertEqual(choose_key(state(hand=[card(sealed=True), card()]), action), "right")
        self.assertEqual(choose_key(state(hand=[card(), card()], cursor=1), action), "ok")

    def test_discard_keeps_valuable_cards_and_skips_hidden_or_marked(self):
        s = state(
            "DrawCard",
            discard=2,
            marked=[1],
            hand=[None, card(2), card(3), card(6), card(), card(8), card(8)],
        )
        self.assertEqual(baseline_plan(s, [])["index"], 5)


class Table:
    """Each key advances one screen. A list simulates animation before the next screen."""

    def __init__(self, *screens):
        self.screens = iter(screens)
        self.keys = []
        self.advance()

    def advance(self):
        rows = next(self.screens)
        self.rows = list(rows) if isinstance(rows, list) else [rows]

    def snapshot(self):
        return self.rows.pop(0) if len(self.rows) > 1 else self.rows[0]

    def send(self, key, **kwargs):
        self.keys.append(key)
        self.advance()


def rule(**changes):
    return state(
        "SuggestChangeRules",
        **{
            "suggestion": 13,
            "reroll_cost": 200,
            "cursor": None,
            "focus": "NavButtonLeft",
            "cups": [],
            **changes,
        },
    )


def end(**changes):
    return state("BustBartender", opponent=80, opponent_bust=True, **changes)


class DriveTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.stop = self.folder / "STOP"
        self.now = 0
        self.frames = []

    def play(self, table, **settings):
        def sleep(dt):
            self.now += dt

        modules = {
            "pukey.feed": SimpleNamespace(emit=self.frames.append),
        }
        with (
            patch.dict("sys.modules", modules),
            patch("pukey.pilot.STOP", self.stop),
            patch("pukey.desktop.send_key", table.send),
            patch("pukey.pilot.time", SimpleNamespace(sleep=sleep, monotonic=lambda: self.now)),
        ):
            return drive(table, self.folder, {"drinks": [1, 5, 5], **settings})

    def test_bell_checkpoint_requires_left_focus_and_preserves_grade_when_paused(self):
        s = state("SelectGlassPlayer", level=5, round=17, turn=9, player=21, player_max=55,
                  opponent=37, opponent_max=46, lives=2, rules=[4], hand=[card(), card()],
                  cursor=None, focus=None)
        s["cups"][0].update(known=True, alcohol=-3, multiplier=1.0, focus=False)
        for cup in s["cups"][1:]:
            cup["multiplier"] = None
        s["cups"][1]["focus"] = True
        req = dict(drinks=[-3, 5, 5], forced="错乱之钟", turn=9, bell_slot=0, bell_rank=3,
                   expected_checkpoint=s, goal="advance", prior_flip=True, verify_target_focus=True)
        left = dict(s, cups=[dict(c, focus=i == 0) for i, c in enumerate(s["cups"])])
        table = Table(s, left, end(level=5, round=17, turn=9, opponent_max=46))
        self.assertEqual(self.play(table, **req)["stop"], "settlement")
        self.assertEqual(table.keys, ["left", "ok"])
        stale = Table(s)
        result = self.play(stale, **dict(req, bell_slot=2))
        self.assertEqual((result["stop"], stale.keys), ("waiting_for_input", []))
        self.assertEqual(self.frames[-1]["options"][0]["win"], .5)

    def test_double_drink_waits_for_both_distinct_picks(self):
        play = state(player=7, opponent=11, focus="card:2", hand=[card(2, required=2)])
        play["cups"][0].update(known=True, alcohol=9, focus=False)
        play["cups"][1].update(focus=True)
        pick = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)
        for removed in (False, True):
            cups = [
                dict(c, focus=i == 2)
                for i, c in enumerate(pick["cups"])
                if not (removed and i == 1)
            ]
            table = Table(play, pick, [pick] * 8 + [dict(pick, cups=cups)], end())
            result = self.play(table, drinks=[-3, -3, 9])
            self.assertEqual(result["stop"], "settlement")
            self.assertEqual(table.keys, ["ok", "ok", "ok"])
            self.assertEqual(self.frames[-3]["decision"]["slots"], [1, 2])
            self.assertEqual(self.frames[-2]["decision"]["slot"], 1 if removed else 2)
            self.assertEqual(self.frames[-2]["decision"]["pair_step"], 2)

    def test_pair_moves_once_if_first_cup_still_has_focus(self):
        for high, low in ((5, 1), (9, -3)):
            with self.subTest(high=high):
                play = state(player=7, opponent=50, focus="card:2", hand=[card(2, required=2)])
                play["cups"][0].update(known=True, alcohol=high)
                left = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)
                middle = dict(
                    left, cups=[dict(c, focus=i == 1) for i, c in enumerate(left["cups"])]
                )
                right = dict(left, cups=[dict(c, focus=i == 2) for i, c in enumerate(left["cups"])])
                table = Table(play, left, middle, middle, right, end())
                result = self.play(table, drinks=[low, low, high])
                self.assertEqual(result["stop"], "settlement")
                self.assertEqual(table.keys, ["ok", "right", "ok", "right", "ok"])
                log = (self.folder / "events.jsonl").read_text(encoding="utf8")
                events = [json.loads(line) for line in log.splitlines()[-5:]]
                self.assertLess(events[2]["elapsed"] - events[1]["elapsed"], 0.07)
                self.assertLess(events[4]["elapsed"] - events[2]["elapsed"], 2)
                self.assertEqual(events[4]["decision"]["slot"], 2)
                self.assertEqual(events[4]["decision"]["opponent_slot"], 0)

    def test_pair_never_reconfirms_stuck_or_unstable_cursor(self):
        play = state(player=7, opponent=11, focus="card:2", hand=[card(2, required=2)])
        play["cups"][0].update(known=True, alcohol=9, focus=False)
        play["cups"][1].update(focus=True)
        pick = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)
        right = dict(pick, cups=[dict(c, focus=i == 2) for i, c in enumerate(pick["cups"])])
        wrong = dict(pick, cups=[dict(c, focus=i == 0) for i, c in enumerate(pick["cups"])])
        two = dict(pick, cups=[dict(c, focus=i > 0) for i, c in enumerate(pick["cups"])])
        for screen in (
            wrong,
            two,
            [right, right, right, pick],
            dict(right, focus="PauseMenu"),
        ):
            stuck = Table(play, pick, pick, screen)
            self.assertEqual(self.play(stuck, drinks=[-3, -3, 9])["stop"], "waiting_for_input")
            self.assertEqual(stuck.keys, ["ok", "ok", "right"])
        ignored = Table(play, pick, pick, pick, pick, right, end())
        self.assertEqual(self.play(ignored, drinks=[-3, -3, 9])["stop"], "settlement")
        self.assertEqual(ignored.keys, ["ok", "ok", "right", "right", "right", "ok"])
        stuck = Table(play, pick, pick, *([pick] * 6))
        self.assertEqual(self.play(stuck, drinks=[-3, -3, 9])["stop"], "waiting_for_input")
        self.assertEqual(stuck.keys, ["ok", "ok"] + ["right"] * 6)
        second = Table(play, pick, pick, right, right)
        self.assertEqual(self.play(second, drinks=[-3, -3, 9])["stop"], "waiting_for_input")
        self.assertEqual(second.keys, ["ok", "ok", "right", "ok"])

    def test_pair_can_return_from_status_button_without_blind_confirmation(self):
        play = state(player=7, opponent=11, focus="card:2", hand=[card(2, required=2)])
        play["cups"][0].update(known=True, alcohol=9, focus=False)
        play["cups"][1].update(focus=True)
        pick = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)
        lost = dict(pick, cups=[dict(c, focus=False) for c in pick["cups"]])
        right = dict(pick, cups=[dict(c, focus=i == 2) for i, c in enumerate(pick["cups"])])
        for focus, stop in ((right, "settlement"), (lost, "waiting_for_input")):
            table = Table(play, pick, pick, lost, lost, focus, end() if focus is right else lost)
            self.assertEqual(self.play(table, drinks=[-3, -3, 9])["stop"], stop)
            self.assertEqual(table.keys, ["ok", "ok", "right", "right", "left"]
                             + (["ok"] if focus is right else ["right"]))

    def test_pair_recovers_lost_focus_via_direction_only(self):
        play = state(player=9, opponent=76, focus="card:2", hand=[card(2, required=2)])
        for c in play["cups"][:2]:
            c.update(known=True, alcohol=1)
        pick = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)

        def focused(slot):
            return dict(pick, cups=[dict(c, focus=i == slot) for i, c in enumerate(pick["cups"])])

        lost = focused(None)
        table = Table(play, pick, pick, lost, focused(2), focused(1), end())
        result = self.play(table, drinks=[1, 1, 5])
        self.assertEqual(result["stop"], "settlement")
        self.assertEqual(table.keys, ["ok", "ok", "right", "right", "left", "ok"])
        log = (self.folder / "events.jsonl").read_text(encoding="utf8")
        events = [json.loads(line) for line in log.splitlines()]
        self.assertLess(events[3]["elapsed"] - events[2]["elapsed"], 0.12)
        self.assertLess(events[-1]["elapsed"] - events[1]["elapsed"], 0.4)
        self.assertEqual(events[-1]["decision"]["slot"], 1)
        times = [json.loads(line) for line in (self.folder / "timing.jsonl").read_text(
            encoding="utf8"
        ).splitlines()]
        self.assertEqual(times[-1]["stop"], "settlement")
        self.assertEqual([t["key"] for t in times[:-1]], table.keys)
        self.assertEqual([t["seq"] for t in times[:-1]], list(range(1, len(table.keys) + 1)))
        for row, stamp in zip(events, times):
            self.assertEqual(stamp["seq"], row["seq"])
            self.assertTrue(stamp["utc"].endswith("+00:00"))
            self.assertAlmostEqual(stamp["elapsed_ms"], row["elapsed"] * 1000, delta=1)
            for field in ("send_ms", "observe_ms", "publish_ms", "decide_ms", "check_ms", "log_ms"):
                self.assertGreaterEqual(stamp[field], 0)
        stuck = Table(play, pick, pick, lost, lost)
        self.assertEqual(self.play(stuck, drinks=[1, 1, 5])["stop"], "waiting_for_input")
        self.assertEqual(stuck.keys, ["ok", "ok", "right", "right"])

    def test_last_life_pause_preempts_pending_second_cup(self):
        play = state(player=23, opponent=68, focus="card:2", hand=[card(2, required=2)])
        play["cups"][0].update(known=True, alcohol=9, focus=False)
        play["cups"][1].update(focus=True)
        pick = dict(play, phases=["SelectGlassPlayer"], hand=[], cursor=None, focus=None)
        cups = [dict(c, focus=i == 2) for i, c in enumerate(pick["cups"])]
        table = Table(play, pick, dict(pick, cups=cups, player=25))
        result = self.play(table, drinks=[1, 1, 9])
        self.assertEqual(table.keys, ["ok", "ok"])
        self.assertEqual(result["stop"], "certain_loss")
        self.assertEqual(result["forced"], "双杯双饮")

    def test_resume_pair_checks_the_original_plan_and_current_focus(self):
        from pukey.pilot import _resume_selection

        before = state("SelectGlassPlayer", focus=None, cursor=None, hand=[])
        after = dict(before, cups=[dict(c, focus=i == 1) for i, c in enumerate(before["cups"])])
        plan = {"action": "pick", "slots": [0, 1], "slot": 0, "opponent_slot": 2}
        menu = [1, 1, 5]
        first = {"before": before, "key": "ok", "decision": plan, "drinks": menu, "budget": 100}
        move = dict(first, key="right", decision=dict(plan, slot=1, pair_step=2))
        previous = self.folder / "previous"
        previous.mkdir()
        (previous / "events.jsonl").write_text(
            json.dumps(first) + "\n" + json.dumps(move), encoding="utf8"
        )
        (previous / "event.json").write_text(
            json.dumps({"decision": {"stop": "waiting_for_input"}}), encoding="utf8"
        )
        request = {"resume_pair": previous.name}
        current = self.folder / "current"
        self.assertEqual(_resume_selection(current, request, after, menu, 100)[1], plan)
        for invalid in (before, dict(after, turn=16), dict(after, player=19)):
            with self.assertRaises(ValueError):
                _resume_selection(current, request, invalid, menu, 100)

    def run_archived(self, table, published, **settings):
        from pukey import archive, feed, pilot

        table.close = lambda: None
        self.enterContext(patch.object(archive, "ROOT", self.folder / "archive"))

        def advance(dt):
            self.now += dt

        with (
            patch.object(pilot, "ROOT", self.folder),
            patch.object(pilot, "STOP", self.stop),
            patch.object(pilot, "time", SimpleNamespace(sleep=advance, monotonic=lambda: self.now)),
            patch.object(feed, "PATH", self.folder / "panel.sqlite"),
            patch.object(feed, "emit", side_effect=published),
            patch("pukey.runtime.Runtime", return_value=table),
            patch("pukey.desktop.send_key", table.send),
        ):
            return pilot.run({"id": "offline", "action": "drive", "screenshots": False, **settings})

    def test_driver_saves_replay_before_announcing_settlement(self):
        from pukey import archive
        from pukey.panel_server import replay_view

        table = Table(state("SelectGlassPlayer", cursor=None, focus=None, hand=[]), end())
        settled = []

        def published(frame):
            if frame.get("stop") == "settlement":
                self.assertEqual(frame["battle_id"], archive.battles()[0]["id"])
                settled.append(replay_view({"battle": frame["battle_id"], "collect": True}))

        self.run_archived(table, published, drinks=[1, 5, 5])
        self.assertEqual(len(settled), 1)
        self.assertEqual(
            [f["state"]["phase"] for f in settled[0]["timeline"]], ["pick", "settlement"]
        )

    def test_offer_to_settlement_with_inspection_and_forced_pick(self):
        first = state(
            player=21,
            opponent=73,
            hand=[card(), card(4, required=10), card(5, required=10), card(6, required=25)],
        )
        offer = dict(
            first,
            phases=["PlayDrinkToBoard"],
            focus="NavButtonRight",
            cursor=None,
            cups=[],
            deck=[1, 5, 5],
            reroll_cost=30,
        )
        target = dict(
            first,
            focus=None,
            cursor=None,
            targeting="GA_SkillEffect_SelectGlass_CheckGlassAlcohol_C",
        )
        seen = dict(
            first,
            hand=first["hand"][1:],
            focus="card:4",
            cups=[dict(first["cups"][0], known=True, alcohol=5), *first["cups"][1:]],
        )
        clock = dict(seen, focus="card:5", cursor=1)
        pick = dict(
            seen, phases=["SelectGlassPlayer"], hand=[card(4), card(6)], focus=None, cursor=None
        )
        middle = dict(pick, cups=[dict(c, focus=i == 1) for i, c in enumerate(pick["cups"])])
        table = Table(offer, first, target, seen, clock, pick, middle, end(player=22))
        result = self.play(table, drinks=[])
        self.assertEqual(result["outcome"], "win")
        self.assertEqual(table.keys, ["ok", "ok", "ok", "right", "ok", "right", "ok"])
        self.assertEqual(self.frames[-2]["state"]["forced"], "错乱之钟")
        self.assertEqual(self.frames[-2]["options"][0]["win"], 0.5)
        self.assertEqual(self.frames[-1]["stop"], "settlement")

    def test_no_double_confirmation_even_when_gauge_changes(self):
        table = Table(rule(), rule(gauge=1))
        result = self.play(table, budget=600)
        self.assertEqual(table.keys, ["ok"])
        self.assertEqual(result["stop"], "waiting_for_input")
        self.assertEqual(result["remaining_budget"], 400)

    def test_wait_for_full_offer_after_long_cheer(self):
        pick = state("SelectGlassPlayer", focus=None, cursor=None)
        cheer = dict(pick, phases=["Cheer", "SelectedGlassBoth"], cups=[])
        loading = state(
            "PlayDrinkToBoard", turn=13, deck=[1, 1, 1, 1, 5], cups=[], focus=None, cursor=None
        )
        ready = dict(loading, deck=[1, 1, 5], focus="NavButtonRight", reroll_cost=0)
        table = Table(pick, [cheer] * 100 + [loading] * 30 + [ready], end(turn=13))
        self.assertEqual(self.play(table)["stop"], "settlement")
        self.assertEqual(table.keys, ["ok", "ok"])
        self.assertEqual(self.frames[1]["state"]["drinks"], [1, 1, 5])

    def test_do_not_confirm_transient_drink_menu(self):
        offer = state(
            "PlayDrinkToBoard",
            deck=[5, 5, 5],
            cups=[],
            focus="NavButtonLeft",
            cursor=None,
            hand=[],
            reroll_cost=0,
        )
        transient = dict(offer, deck=[1, 1, 1])
        ready = dict(offer, deck=[1, 1, 5])
        table = Table(offer, [transient] * 6 + [ready], dict(ready, focus="NavButtonRight"), end())
        self.assertEqual(self.play(table)["stop"], "settlement")
        self.assertEqual(table.keys, ["ok", "right", "ok"])

    def test_free_refresh_before_skipping_paid_drink_change(self):
        offer = state(
            "PlayDrinkToBoard",
            player=25,
            lives=2,
            cursor=None,
            cups=[],
            deck=[5, 5, 5],
            hand=[],
            reroll_cost=0,
            focus="NavButtonLeft",
        )
        paid = dict(offer, reroll_cost=30)
        table = Table(offer, paid, dict(paid, focus="NavButtonRight"), end())
        result = self.play(table, budget=600)
        self.assertEqual(table.keys, ["ok", "right", "ok"])
        self.assertEqual(result["spent"], 0)

        free = dict(offer, lives=1)
        table = Table(free, dict(free, reroll_cost=30))
        result = self.play(table, budget=600, limit=1)
        self.assertEqual(table.keys, ["ok"])
        self.assertEqual(result["stop"], "certain_loss")
        self.assertEqual(result["spent"], 0)

    def test_rule_confirm_cancelled_when_modal_replaces_focus(self):
        current = rule()
        table = Table([current] * 3 + [dict(current, focus="PauseMenu")])
        self.assertEqual(self.play(table, budget=200)["stop"], "no_focus")
        self.assertEqual(table.keys, [])

    def test_same_free_offer_probes_focus_and_rechecks_price(self):
        left = state(
            "PlayDrinkToBoard",
            deck=[5, 5, 5],
            cups=[],
            focus="NavButtonLeft",
            cursor=None,
            hand=[],
            reroll_cost=0,
        )
        right = dict(left, focus="NavButtonRight")
        table = Table(left, left, dict(right, reroll_cost=30), end())
        self.assertEqual(self.play(table, budget=500)["spent"], 0)
        self.assertEqual(table.keys, ["ok", "right", "ok"])
        self.assertEqual(self.frames[-2]["decision"]["action"], "accept")
        table = Table(left, left, right, left, left)
        self.assertEqual(self.play(table)["stop"], "waiting_for_input")
        self.assertEqual(table.keys, ["ok", "right", "left", "ok"])

    def test_wait_for_visible_discard_after_draw_then_confirm_once(self):
        drawing = state("DrawCard", cursor=None, focus=None, cups=[])
        choose = dict(drawing, cursor=0, focus="card:2", discard=1, hand=[card(2), card()])
        marked = dict(choose, marked=[0])
        table = Table(
            [drawing] * 4 + [choose],
            [choose] * 4 + [marked],
            dict(marked, cursor=1, focus="card:1"),
            dict(marked, cursor=None, focus="WB_ChoiseHandItem_Right"),
            end(),
        )
        self.assertEqual(self.play(table)["stop"], "settlement")
        self.assertEqual(table.keys, ["ok", "right", "right", "ok"])

    def test_after_forcing_card_wait_for_pick_not_another_card(self):
        s = state(focus="card:5", hand=[card(5)], player=15, opponent=72)
        s["cups"][0].update(known=True, alcohol=1)
        transitional = dict(s, focus="WB_ChoiseHandItem_Right", cursor=None, hand=[])
        pick = dict(transitional, phases=["SelectGlassPlayer"], focus=None)
        table = Table(s, [transitional] * 6 + [pick], end())
        self.assertEqual(self.play(table)["stop"], "settlement")
        self.assertEqual(table.keys, ["ok", "ok"])
        self.assertEqual(self.frames[1]["state"]["forced"], "错乱之钟")

    def test_new_round_stops_before_sending_a_key(self):
        table = Table([rule(), rule(round=5)])
        self.assertEqual(self.play(table)["stop"], "round_changed")
        self.assertEqual(table.keys, [])

    def test_unconfirmed_bust_never_assumes_result(self):
        table = Table(end(phases=["Cheer", "SelectedGlassBoth"]))
        result = self.play(table)
        self.assertEqual(result["stop"], "settlement_pending")
        self.assertIsNone(result["outcome"])
        self.assertEqual(table.keys, [])

    def test_terminal_phase_has_time_to_settle_after_long_cheer(self):
        pick = state("SelectGlassPlayer", focus=None, cursor=None)
        cheer = dict(pick, phases=["Cheer", "SelectedGlassBoth"], cups=[])
        settled = end(phases=[*cheer["phases"], "BustBartender"], cups=[], player=9)
        table = Table(pick, [cheer] * 85 + [settled])
        result = self.play(table)
        self.assertGreater(self.now, 12)
        self.assertEqual(result["stop"], "settlement")
        self.assertEqual(result["outcome"], "win")
        self.assertEqual(table.keys, ["ok"])

    def test_no_payment_when_budget_too_low(self):
        table = Table(rule(), rule(focus="NavButtonRight"), end())
        result = self.play(table, budget=199)
        self.assertEqual(table.keys, ["right", "ok"])
        self.assertEqual(result["spent"], 0)
        self.assertEqual(self.frames[1]["decision"]["action"], "accept")

    def test_no_second_paid_reroll_and_wait_for_settlement(self):
        paid = rule(coins=569)
        partial = end(phases=["Cheer", "SelectedGlassBoth"])
        table = Table(
            rule(), paid, dict(paid, focus="NavButtonRight"), [partial] * 5 + [end(player=20)]
        )
        result = self.play(table, budget=600)
        self.assertEqual(table.keys, ["ok", "right", "ok"])
        self.assertEqual(result["spent"], 200)
        self.assertEqual(result["after"]["player"], 20)
        self.assertEqual(result["outcome"], "win")
        self.assertEqual(self.frames[-1]["stop"], "settlement")

    def test_wait_for_reveal_before_second_target(self):
        target = state(
            hand=[card()],
            focus=None,
            cursor=None,
            targeting="GA_SkillEffect_SelectGlass_CheckGlassAlcohol_C",
        )
        revealed = state()
        revealed["cups"][0].update(known=True, alcohol=5)
        second = dict(
            target, hand=[], cups=[dict(c, focus=i == 1) for i, c in enumerate(revealed["cups"])]
        )
        picked = state("SelectGlassPlayer", hand=[], focus=None, cursor=None)
        picked["cups"][0].update(known=True, alcohol=5, focus=False)
        picked["cups"][1].update(known=True, alcohol=5)
        picked["cups"][2].update(focus=True, alcohol=999)
        table = Table(
            state(hand=[card(), card()]), target, [target] * 6 + [revealed], second, picked, end()
        )
        result = self.play(table)
        self.assertEqual(result["stop"], "settlement")
        self.assertEqual(table.keys, ["ok"] * 5)
        log = (self.folder / "events.jsonl").read_text(encoding="utf8")
        rows = [json.loads(line) for line in log.splitlines()]
        self.assertEqual([r["decision"]["slot"] for r in rows], [0, 0, 1, 1, 2])
        self.assertIsNone(rows[-1]["before"]["cups"][2]["alcohol"])
        pick = rows[-1]["options"][0]
        self.assertEqual(pick["ongoing"], 1)

    def test_coin_transform_known_or_ambiguous(self):
        for deck, expected, transformed in [
            ([5, 5, 5], [-3, 5, 5], []),
            ([5, 5, 9], [5, 5, 9], [0]),
        ]:
            with self.subTest(deck=deck):
                target = state(
                    hand=[],
                    focus=None,
                    cursor=None,
                    targeting="GA_SkillEffect_SelectGlass_ChangeDrinkByCoinflip_C",
                )
                reveal = state("SelectGlassPlayer", hand=[], focus=None, cursor=None)
                reveal["cups"][0].update(known=True, alcohol=-3)
                table = Table(
                    state(hand=[card(8)], focus="card:8"),
                    target,
                    dict(target, coin=True),
                    reveal,
                    end(),
                )
                result = self.play(table, drinks=deck)
                self.assertEqual(table.keys, ["ok"] * 4)
                self.assertEqual(result["drinks"], expected)
                self.assertEqual(self.frames[-2]["state"].get("transformed", []), transformed)

    def test_no_key_on_unknown_or_missing_focus(self):
        for s in (state("Menu"), state(cursor=None), state(targeting="unknown")):
            with self.subTest(s=s):
                table = Table(s)
                result = self.play(table)
                self.assertEqual(result["keys"], 0)
                self.assertIn(result["stop"], ("unknown_phase", "no_focus", "no_decision"))

    def test_stop_file_preempts_send(self):
        from pukey.analysis import report

        def stop(s, deck, budget=None, **kwargs):
            self.stop.touch()
            return report(s, deck, budget, **kwargs)

        table = Table(rule())
        with patch("pukey.analysis.report", stop):
            self.assertEqual(self.play(table)["stop"], "stopped")
        self.assertEqual(table.keys, [])
