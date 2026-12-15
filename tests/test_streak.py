import unittest
from copy import deepcopy
from unittest.mock import patch

from pukey.pilot import HAND_OK
from tests.test_drive import card, end, state
from tools import streak


class StreakTests(unittest.TestCase):
    def single_log(self):
        # real48a: opening OK, then alternating focus probes, no drink OK.
        s = state(
            "SelectGlassPlayer",
            level=3,
            round=48,
            turn=11,
            lives=3,
            focus=None,
            cursor=None,
        )
        s["cups"][0]["focus"] = False
        original = {**s, "phases": ["SelectTrickCard"], "focus": HAND_OK}
        plan = {"action": "pick", "slot": 0}
        row = {
            "run": "real48a",
            "pid": 9,
            "budget": 220,
            "decision": plan,
            "drinks": [1, 1, 5],
            "policy": {"attack": True, "rescue_calm": True},
            "engine_id": "v4",
            "strategy_id": "v4",
            "reset_used": True,
            "stimulant_used": False,
            "forced": None,
            "transformed": [],
        }
        events = [
            {**row, "seq": 1, "before": original, "key": "ok"},
            {**row, "seq": 2, "before": s, "key": "left", "verify_single": True},
            {**row, "seq": 3, "before": s, "key": "right", "verify_single": True},
        ]
        status = {
            "stop": "waiting_for_input",
            "remaining_budget": 220,
            "keys": 3,
            "last": plan,
            **{k: row[k] for k in ("drinks", "policy", "engine_id", "strategy_id")},
        }
        timing = {
            "end": {"stop": status["stop"]},
            "steps": [
                {
                    "seq": i,
                    "clock": "send",
                    "reason": "recover_focus" if i == 3 else None,
                }
                for i in (1, 2, 3)
            ],
        }
        saved = {"action": "drive", "decision": deepcopy(status), "after": deepcopy(s)}
        initial = {
            "id": "real48a",
            "expected_pid": 9,
            "expected_round": 48,
            "budget": 500,
        }
        self.enterContext(patch.object(streak, "STOP")).exists.return_value = False
        self.enterContext(patch.object(streak.archive, "_events", return_value=events))
        self.enterContext(patch.object(streak.archive, "_read", return_value=saved))
        self.enterContext(patch.object(streak, "segment", return_value=timing))
        return (48, 9, initial, "real48a", status, deepcopy(s)), events, timing

    def test_single_navigation_rechecks_exact_public_state_without_extra_input(self):
        args, _, _ = self.single_log()
        with (
            patch.object(streak, "_resume_selection") as pair,
            patch.object(streak, "send_key") as key,
        ):
            req = streak.recovery(*args)
        pair.assert_not_called()
        key.assert_not_called()
        self.assertEqual(
            (req["id"], req["expected_pid"], req["budget"]), ("real48b", 9, 220)
        )
        self.assertEqual(req["drinks"], [1, 1, 5])
        self.assertTrue(req["reset_used"] and req["attack"] and req["rescue_calm"])
        self.assertEqual(req["expected_resume_state"], args[-1])
        self.assertEqual(req["expected_resume_slot"], args[-2]["last"]["slot"])
        args[-1]["cups"][0]["focus"] = True
        self.assertFalse(req["expected_resume_state"]["cups"][0]["focus"])
        self.assertTrue(
            {"expected_round", "forced", "resume_pair", "resume_target"}.isdisjoint(req)
        )

    def test_challenge_bell_after_flip_requires_a_consumed_card_and_no_drink_ok(self):
        args, events, timing = self.single_log()
        initial, status, s = args[2], args[-2], args[-1]
        initial.update(expected_level=5, resume_safe_pick=True, verify_target_focus=True, bell_rank=3)
        s.update(level=5, player=21, player_max=55, opponent=37, opponent_max=46, rules=[4])
        s["cups"][0].update(known=True, alcohol=-3, multiplier=1.0)
        s["cups"][1]["focus"] = True
        status["drinks"] = [-3, 5, 5]
        for e in events:
            e.update(before=deepcopy(s), bell_rank=3, prior_flip=True, forced="错乱之钟",
                     drinks=status["drinks"], options=[dict(action="pick", slot=0, loss=0, draw=0)])
        events[0].update(forced=None, decision=dict(action="use", card="错乱之钟"))
        events[0]["before"].update(phases=["SelectTrickCard"], cursor=0, focus="card:5",
                                   hand=[card(5, required=10), *s["hand"]])
        streak.archive._read.return_value.update(after=deepcopy(s), decision=deepcopy(status))
        req = streak.recovery(*args)
        self.assertEqual((req["forced"], req["bell_slot"], req["turn"]), ("错乱之钟", 0, 11))
        self.assertEqual(req["expected_checkpoint"], s)
        for i, changed in [(0, {"decision": dict(action="pick", slot=0)}),
                           (1, {"forced": None}), (2, {"key": "ok"}), (2, {"prior_flip": False}),
                           (2, {"bell_rank": 1}), (1, {"budget": 1}), (2, {"options": []})]:
            with self.subTest(i=i, changed=changed), patch.dict(events[i], changed):
                self.assertIsNone(streak.recovery(*args))
        with patch.dict(events[0]["before"], hand=[card(5)]):
            self.assertIsNone(streak.recovery(*args))
        with patch.dict(timing["steps"][-1], clock="pending"):
            self.assertIsNone(streak.recovery(*args))

    def test_single_navigation_rejects_ambiguous_or_stale_logs(self):
        args, events, timing = self.single_log()
        for change in (
            {"key": "ok"},
            {"forced": "双杯双饮"},
            {"forced": "错乱之钟"},
            {"transformed": [1]},
            {"strategy_id": "other"},
            {"engine_id": "old"},
            {"reset_used": False},
            {"budget": 0},
            {"drinks": [1, 5, 5]},
            {"verify_single": False},
            {"decision": {"action": "pick", "slot": 1, "pair_step": 2}},
            {"before": {**events[1]["before"], "coins": 100}},
        ):
            with self.subTest(change=change), patch.dict(events[1], change):
                self.assertIsNone(streak.recovery(*args))
        for change in ({"round": 47}, {"player": 9}, {"rules": [12]}, {"coin": True}):
            self.assertIsNone(streak.recovery(*args[:-1], {**args[-1], **change}))
        with patch.dict(timing["steps"][-1], {"clock": "pending"}):
            self.assertIsNone(streak.recovery(*args))
        with patch.dict(events[0], {"key": "right"}):
            self.assertIsNone(streak.recovery(*args))
        with patch.dict(events[-1], {"key": "ok"}):
            self.assertIsNone(streak.recovery(*args))
        self.assertIsNone(streak.recovery(*args[:3], "real48f", *args[4:]))

    def test_resume_message_distinguishes_pending_input_from_sent_confirm(self):
        args, events, timing = self.single_log()
        for row, step in zip(events, timing["steps"]):
            step.update(turn=args[-1]["turn"], action="pick", key=row["key"])
        with patch.object(streak, "send_key") as send:
            self.assertEqual(streak.require_recovery(*args), streak.recovery(*args))
            for manual in (False, True):
                with self.assertRaisesRegex(ValueError, "公开局面已变化"):
                    streak.require_recovery(*args[:-1], dict(args[-1], coins=0), manual=manual)
                with self.assertRaisesRegex(ValueError, "游戏进程已更换"):
                    streak.require_recovery(args[0], 99, *args[2:], manual=manual)
                with patch.dict(events[-1], key="ok"), patch.dict(timing["steps"][-1], key="ok"):
                    with self.assertRaisesRegex(ValueError, "选杯确认键已发送"):
                        streak.require_recovery(*args, manual=manual)
                    with patch.dict(timing["steps"][-1], clock="pending"):
                        with self.assertRaisesRegex(ValueError, "缺少本回合按键发送记录"):
                            streak.require_recovery(*args, manual=manual)
            send.assert_not_called()

    def test_resume_fixes_policy_and_budget_and_rejects_changed_turn(self):
        s = state("SelectGlassPlayer", level=3, round=24, turn=9, lives=3)
        entry = {
            "pid": 9,
            "before": s,
            "key": "left",
            "budget": 220,
            "reset_used": True,
            "decision": {"action": "pick", "slots": [0, 1]},
        }
        status = {
            "stop": "waiting_for_input",
            "policy": {"attack": True},
            "remaining_budget": 220,
            "drinks": [3, 3, 15],
        }
        initial = {
            "expected_round": 24,
            "expected_pid": 9,
            "id": "real24a",
            "budget": 500,
        }
        with (
            patch.object(streak, "STOP") as stop,
            patch.object(streak, "_resume_selection") as validate,
            patch.object(streak.archive, "_events", return_value=[entry]),
        ):
            stop.exists.return_value = False
            req = streak.recovery(24, 9, initial, "real24a", status, s)
            self.assertEqual(
                (req["id"], req["resume_pair"], req["budget"]),
                ("real24b", "real24a", 220),
            )
            self.assertTrue(req["reset_used"] and req["attack"])
            for change in (
                {"turn": 10},
                {"round": 23},
                {"mode": "cheat"},
                {"phases": ["PlayDrinkToBoard"]},
            ):
                self.assertIsNone(
                    streak.recovery(24, 9, initial, "real24a", status, {**s, **change})
                )
            stop.exists.return_value = True
            self.assertIsNone(streak.recovery(24, 9, initial, "real24a", status, s))
            validate.assert_called_once()

    def test_only_immediate_successor_may_start(self):
        win = end(level=3, round=22, lives=3)
        self.assertEqual(streak.transition(win, 23), "won")
        for other in (
            dict(win, level=2),
            dict(win, round=21),
            dict(win, player_bust=True),
            dict(win, mode="cheat"),
            dict(win, lives=0),
        ):
            with self.assertRaises(ValueError):
                streak.transition(other, 23)
        offer = state(
            "PlayDrinkToBoard",
            level=3,
            round=23,
            turn=1,
            lives=3,
            focus="NavButtonRight",
            deck=[1, 1, 5],
            reroll_cost=0,
        )
        self.assertEqual(streak.transition(offer, 23), "ready")
        for other in (
            dict(offer, turn=2),
            dict(offer, deck=[]),
            dict(offer, focus=None),
            dict(offer, phases=["SelectGlassPlayer"]),
            dict(offer, reroll_cost=None),
        ):
            self.assertEqual(streak.transition(other, 23), "wait")

    def test_end_bound_and_pause(self):
        for status, expected in (("win", [23, 24]), ("paused", [23]), ("loss", [23])):
            with (
                patch(
                    "sys.argv",
                    ["streak", "--first", "23", "--last", "24", "--pid", "7"],
                ),
                patch.object(
                    streak.archive,
                    "battles",
                    return_value=[
                        {"round": 22, "level": 3, "outcome": "win", "id": "a" * 32}
                    ],
                ),
                patch.object(streak, "play", return_value={"outcome": status}) as play,
            ):
                streak.main()
                self.assertEqual(
                    [call.args[0] for call in play.call_args_list], expected
                )
