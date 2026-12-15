"""Offline verification of the desktop challenge handoff and movement gates."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pukey import archive, desktop, pilot
from tools import desk_challenge as desk
from tests.test_drive import state
from tools import desk_engine, fair99, road_lobby, streak


class DeskChallengeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(road_lobby, "STOP", self.root / "STOP"))
        self.enterContext(patch.object(road_lobby, "ROOT", self.root))
        self.window = self.enterContext(patch.object(desktop, "game_window"))
        self.window.return_value = (Mock(), 8)
        self.window.return_value[0].MapVirtualKeyW.return_value = 17

    def test_viewport_transition_retries_without_sending_input(self):
        g = Mock()
        ready = {"stable": True}
        g.ui.stable.side_effect = [ValueError("视口正在切换"), ValueError("界面挂载已变化"), ready]
        with patch.object(desk.time, "sleep"):
            self.assertIs(desk.QuickLobby.visible(g), ready)
        g.key.assert_not_called()

    def test_paid_prompt_must_not_confirm_an_unrelated_ok(self):
        g = Mock()
        first = {"active": desk.RESULTS[0], "stable": True, "focus": None}
        g.until.return_value = first
        g.visible.return_value = {"active": "Other", "stable": True, "focus": {"text": "OK"}}
        with self.assertRaisesRegex(ValueError, "购买结果页已变化"):
            desk.QuickLobby.finish_purchase(g, first)
        g.key.assert_called_once_with("down", .13)

    def test_wall_return_finishes_paid_result_with_no_second_purchase(self):
        g = Mock()
        view = {"active": desk.RESULTS[0], "stable": True, "focus": {"text": "OK"}}
        desk.QuickLobby.before_wall_return(g, {"event": "soul"}, view)
        g.finish_purchase.assert_called_once_with(view)
        g.key.assert_not_called()
        with self.assertRaisesRegex(ValueError, "采购断点"):
            fair99.FairLobby.before_wall_return(g, {"event": "declined"}, view)

    def victory_lobby(self):
        g = Mock(n=31)
        g.state.return_value = state("BustBartender", opponent_bust=True, level=5, round=31)
        g.status.return_value = {"round": 32, "phases": []}
        self.enterContext(patch.object(road_lobby.time, "sleep"))
        self.enterContext(patch.object(road_lobby, "_read", return_value=dict(level=5, **g.status.return_value)))
        self.enterContext(patch.object(road_lobby, "record"))
        return g

    def test_victory_advances_repeated_dialogue_and_long_sequence(self):
        g = self.victory_lobby()
        lines = ["同一行", "同一行", "不同页", "同一行", "四", "五", "六", "七", "八"]
        views = [dict(stable=True, active=None, focus=None,
                      widgets=[dict(widget="WB_SharedDialogue_C", texts=[line])]) for line in lines]
        upgrade = dict(stable=True, active="WB_LevelUpOk_C", focus={"text": "OK"})
        g.visible.side_effect = [v for v in [*views, upgrade] for _ in range(2)]
        road_lobby._read.side_effect = [g.state.return_value, road_lobby._read.return_value]
        self.assertEqual(road_lobby.Lobby.finish(g)["round"], 32)
        self.assertEqual(g.key.call_count, len(lines) + 1)
        self.assertEqual(g.key.call_args_list[1].args, ("ok", 2.2))
        self.assertEqual(g.key.call_args_list[-1].args, ("ok", 4.2))
        self.assertEqual(road_lobby.record.call_args.args, ("victory",))
        self.assertEqual(road_lobby.record.call_args.kwargs["number"], 31)

    def test_victory_never_confirms_unverified_menu_or_repeats_upgrade(self):
        g = self.victory_lobby()
        line = dict(stable=True, active=None, focus=None,
                    widgets=[dict(widget="WB_SharedDialogue_C", texts=["继续"])])
        other = dict(stable=True, active="WB_Choise_C", focus={"text": "OK"})
        upgrade = dict(stable=True, active="WB_LevelUpOk_C", focus={"text": "OK"})
        g.visible.side_effect = [line, other, other, upgrade, upgrade]
        road_lobby._read.return_value = dict(level=5, round=33, phases=[])
        with self.assertRaisesRegex(ValueError, "进度异常"):
            road_lobby.Lobby.finish(g)
        g.key.assert_called_once_with("ok", 4.2)
        road_lobby.record.assert_not_called()
        g.visible.side_effect = None
        g.visible.return_value = line
        g.key.reset_mock()
        with self.assertRaisesRegex(ValueError, "已停止重试"):
            road_lobby.Lobby.finish(g)
        self.assertEqual(g.key.call_count, 5)
        g.n = 99
        with self.assertRaisesRegex(ValueError, "保留最终结算"):
            road_lobby.Lobby.finish(g)
        self.assertEqual(g.key.call_count, 5)

    def test_draw_to_rule_quote_ignores_only_transient_default_level(self):
        mixed = state(level=1, round=17, phases=["DrawCard", "SuggestChangeRules"], cups=[])
        quote = dict(mixed, level=5, phases=["SuggestChangeRules"], suggestion=1,
                     reroll_cost=100, focus="NavButtonLeft")
        clock = Mock()
        clock.monotonic.side_effect = (i / 10 for i in range(100))
        with patch.object(pilot, "time", clock), patch.object(pilot, "STOP", self.root / "STOP"), patch.object(
                pilot, "_read", side_effect=[mixed] + [quote] * 40):
            self.assertEqual(pilot._observe(Mock(), (5, 17), None), (quote, None))
        self.assertIn(((.04,), {}), clock.sleep.call_args_list)
        for changed in (dict(mixed, round=18), dict(mixed, phases=["DrawCard"])):
            with patch.object(pilot, "STOP", self.root / "STOP"), patch.object(
                    pilot, "_read", return_value=changed):
                self.assertEqual(pilot._observe(Mock(), (5, 17), None), (changed, "round_changed"))

    def test_resume_draw_to_quote_checks_receipt_and_public_board(self):
        seat = state("SelectGlassPlayer", level=5, round=17)
        mixed = dict(seat, level=1, phases=["DrawCard", "SuggestChangeRules"], cups=[])
        quote = dict(mixed, level=5, phases=["SuggestChangeRules"], suggestion=1,
                     reroll_cost=100, focus="NavButtonLeft")
        pick = dict(action="pick", slot=0)
        status = dict(stop="round_changed", keys=1, last=pick, policy={}, drinks=0,
                      remaining_budget=200)
        receipt = dict(pid=12, key="ok", before=seat, decision=pick, budget=200, policy={})
        saved = dict(before=seat, after=mixed, decision=status)
        initial = dict(expected_pid=12, expected_level=5, expected_round=17,
                       budget=300, resume_safe_pick=True)
        with patch.object(streak, "STOP", self.root / "STOP"), patch.object(
                archive, "_events", return_value=[receipt]), patch.object(
                archive, "_read", return_value=saved):
            def resume(s):
                return streak.recovery(17, 12, initial, "real17d", status, s)

            self.assertTrue(archive._continues(self.root, quote))
            req = resume(quote)
            self.assertEqual((req["id"], req["expected_checkpoint"], req["budget"]),
                             ("real17e", quote, 200))
            for change in (dict(coins=10), dict(turn=13), dict(hand=[]), dict(opponent=30),
                           dict(level=1), dict(phases=["DrawCard"]), dict(reroll_cost=None),
                           dict(reroll_cost=-1), dict(suggestion=None)):
                board = dict(quote, **change)
                self.assertFalse(archive._continues(self.root, board))
                self.assertIsNone(resume(board))
            receipt["budget"] -= 1
            self.assertIsNone(resume(quote))

    def test_walk_key_up_is_guaranteed_on_error(self):
        with self.assertRaisesRegex(ValueError, "abort"):
            desktop.send_key("up", hold=Mock(side_effect=ValueError("abort")))
        calls = self.window.return_value[0].PostMessageW.call_args_list
        self.assertEqual([x.args[1] for x in calls], [256, 257])
        with self.assertRaises(ValueError):
            desktop.send_key("ok", hold=Mock())

    def test_activation_requires_uncovered_game_and_no_drag(self):
        u = self.window.return_value[0]
        g = Mock(n=6, pid=12)
        g.state.return_value = {"phases": []}
        g.visible.return_value = {"active": None}
        u.GetAsyncKeyState.return_value = 0
        u.GetForegroundWindow.return_value = 9
        u.WindowFromPoint.return_value = 9
        self.assertFalse(desk.QuickLobby.activate_lobby(g, u, 8))
        u.WindowFromPoint.return_value = 8
        u.GetAsyncKeyState.return_value = 0x8000
        self.assertFalse(desk.QuickLobby.activate_lobby(g, u, 8))
        u.SetCursorPos.assert_not_called()
        u.GetAsyncKeyState.return_value = 0
        u.WindowFromPoint.side_effect = [8, 9]
        self.assertFalse(desk.QuickLobby.activate_lobby(g, u, 8))
        u.mouse_event.assert_not_called()

    def test_walk_holds_until_reaching_target_then_releases(self):
        g = Mock(n=6, pid=12)
        g.visible.return_value = {"active": None}
        g.state.return_value = {"phases": []}
        g.explore.observe.side_effect = [
            {"level": 5, "round": 6, "yaw": -90, "xyz": [x, 0, 96]}
            for x in (0, 60, 93, 97, 97, 97)]
        with patch.object(desktop, "send_key", side_effect=lambda *a, **kw: kw["hold"]()) as key:
            self.assertEqual(desk.QuickLobby.walk(g, [(100, 0)])["xyz"][0], 97)
            self.assertEqual(key.call_count, 1)
            self.assertEqual(key.call_args.args, ("right",))

    def test_resume_checks_receipt_before_movement(self):
        g = Mock(n=6)
        g.visible.return_value = {"active": None}
        g.state.return_value = {"coins": 488, "phases": []}
        g.explore.observe.return_value = {"xyz": [318, 23, 96]}
        g.inspect.return_value = []
        g.enter.return_value = {"round": 6}
        path = self.root / "challenge.jsonl"
        receipt = {"event": "soul", "number": 6, "site": "右画", "coins_before": 538,
                   "coins": 488, "soul": "色欲之魂Ⅱ"}
        for changed in ({"coins": 490}, {"site": "左画"}, {"number": 5}, {"event": "offer"}):
            path.write_text(json.dumps({**receipt, **changed}) + "\n", encoding="utf8")
            with self.assertRaises(ValueError):
                fair99.FairLobby.return_from_wall(g)
        g.face_wall.assert_not_called()
        path.write_text(json.dumps(receipt)+"\n", encoding="utf8")
        with patch("tools.challenge_run.record"):
            fair99.FairLobby.return_from_wall(g)
        g.face_wall.assert_called_once_with(-90)
        g.soul.assert_not_called()
        g.enter.assert_called_once_with()

    def offer(self, labels, selected="不喝"):
        return {"stable": True, "active": "WB_Choise_C",
                "widgets": [{"widget": "WB_CommonDialogue_ForSearch_C", "texts": labels},
                            {"widget": "WB_Choise_C", "texts": ["不喝", "喝下"]}],
                "focus": {"text": selected}}

    def test_resume_active_gram_offer_focused_drink(self):
        g = Mock(n=15)
        labels = ["傲慢之魂Ⅴ", "下一轮出现概率提升"]
        g.visible.return_value = self.offer(labels, "喝下")
        g.explore.observe.return_value = {"level": 5, "round": 15, "yaw": -90, "xyz": [-295, 8, 96]}
        g.state.side_effect = [{"phases": []}, {"coins": 999}, {"coins": 999}, {"coins": 949}]
        self.assertEqual(desk.QuickLobby.inspect(g, [(-296, 8)]), labels)
        g.walk.assert_not_called()
        g.until.side_effect = [{"active": desk.RESULTS[0], "stable": True},
                               {"active": desk.RESULTS[0], "stable": True, "focus": {"text": "OK"}}, {"active": None}]
        g.finish_purchase.side_effect = lambda view: desk.QuickLobby.finish_purchase(g, view)
        desk.QuickLobby.soul(g, labels[0], site="留声机")
        self.assertEqual([c.args[0] for c in g.key.call_args_list], ["ok", "ok"])
        with self.assertRaises(ValueError):
            desk.QuickLobby.soul(g, labels[0], site="留声机")
        self.assertEqual(g.key.call_count, 2)

    def test_wrong_site_or_stale_focus_never_confirms(self):
        labels = ["傲慢之魂Ⅴ", "说明"]
        g = Mock(n=15, pending_offer=labels)
        g.state.return_value = {"phases": []}
        g.visible.return_value = self.offer(labels, "喝下")
        g.explore.observe.return_value = {"level": 5, "round": 15, "yaw": 90, "xyz": [-244, 25, 96]}
        with self.assertRaises(ValueError):
            desk.QuickLobby.inspect(g, [(-296, 8)])
        g.pending_offer = labels
        g.visible.side_effect = [self.offer(labels, "喝下"), self.offer(labels)]
        g.state.return_value = {"coins": 999}
        with self.assertRaises(ValueError):
            desk.QuickLobby.soul(g, labels[0])
        g.key.assert_not_called()
        self.assertIsNone(desk._offer_labels(self.offer(["确认退出", "返回标题"])))

    def test_decline_even_when_drink_initially_focused(self):
        labels = ["测试之魂", "说明"]
        g = Mock(n=15, pending_offer=labels)
        g.visible.return_value = self.offer(labels, "喝下")
        g.state.return_value = {"coins": 999}
        g.until.side_effect = [self.offer(labels), {"active": None}]
        desk.QuickLobby.soul(g, None, site="留声机")
        self.assertEqual([c.args[0] for c in g.key.call_args_list], ["left", "ok"])

    def test_no_duplicate_purchase_on_delayed_debit(self):
        g = Mock(n=6)
        labels = ["愤怒之魂Ⅱ", "碎杯破局强化"]
        g.pending_offer = labels
        v = self.offer(labels)
        g.visible.return_value = v
        g.until.side_effect = [dict(v, focus={"text": "喝下"}), {"active": desk.RESULTS[0], "stable": True},
                               {"active": desk.RESULTS[0], "stable": True, "focus": {"text": "OK"}}, {"active": None}]
        g.state.side_effect = [{"coins": i} for i in (488, 488, 488, 488, 438)]
        g.finish_purchase.side_effect = lambda view: desk.QuickLobby.finish_purchase(g, view)
        desk.QuickLobby.soul(g, labels[0], site="盔甲")
        self.assertEqual([c.args[0] for c in g.key.call_args_list], ["right", "ok", "ok"])
        item = json.loads((self.root / "challenge.jsonl").read_bytes())
        self.assertEqual((item["coins_before"], item["coins"]), (488, 438))

    def test_stop_precedes_any_game_access(self):
        (self.root / "STOP").touch()
        with self.assertRaisesRegex(ValueError, "STOP"):
            desk_engine.dispatch("challenge", self.root, {"pid": 1, "round": 6, "step": "wall_return",
                                                         "card": {}, "budget": 2400})
        self.window.assert_not_called()

    def test_lost_check_focus_requires_unchanged_public_snapshot(self):
        from pukey import pilot, archive
        prior = state(level=5, round=17, focus=None, cursor=None, targeting=pilot.TARGETS["查验"])
        lost = dict(prior, cups=[dict(c, focus=False) for c in prior["cups"]])
        target = {"action":"target", "slot":0, "card":"查验"}
        menu = [1,1,5]
        evt = {"key":"ok", "pid":99, "verify_target":True, "before":prior,
               "decision":target, "drinks":menu, "budget":2400}
        saved = {"decision":{"stop":"waiting_for_input"},"after":lost}
        req = {"expected_pid":99, "resume_safe_pick":True, "verify_target_focus":True,
               "resume_target":"real17a"}
        with patch.object(archive, "_events", return_value=[evt]), patch.object(archive, "_read", return_value=saved):
            def attempt(s, r=req):
                return pilot._resume_selection(self.root/"real17b", r, s, menu, 2400)[0]
            self.assertEqual(pilot.choose_key(lost, attempt(lost)), "left")
            for change in ({"coins":1}, {"turn":1}, {"targeting":None}, {"hand":[]}):
                with self.assertRaises(ValueError):
                    attempt(dict(lost, **change))
            for change in ({"expected_pid":88}, {"verify_target_focus":False}):
                with self.assertRaises(ValueError):
                    attempt(lost, dict(req, **change))

    def test_navigation_only_segments_trace_only_original_unconsumed_target(self):
        from pukey import pilot, archive
        prior = state(level=5, round=17)
        active = dict(prior, hand=[], focus=None, cursor=None, targeting=pilot.TARGETS["查验"])
        target = {"action":"target", "slot":0, "card":"查验"}
        nav = {"key":"left", "before":active, "decision":target, "pid":99,
               "drinks":[1,1,5], "budget":2400}
        use = dict(nav, key="ok", before=prior, decision=dict(target, action="use"))
        req = {"expected_pid":99, "resume_safe_pick":True, "verify_target_focus":True}
        for run in ("real17a","real17b"):
            (self.root/run).mkdir()
            (self.root/run/"event.json").touch()
        saved = {"decision":{"stop":"waiting_for_input"},"after":active}
        for change in ({}, {"key":"ok"}, {"budget":2300}, {"pid":91},
                       {"decision":dict(target,slot=1)}, {"before":dict(active,coins=100)}):
            with self.subTest(change=change), patch.object(archive, "_read", return_value=saved), \
                    patch.object(archive,"_events",side_effect=[[dict(nav, **change)],[use,nav]]):
                result=pilot._trace_target_use(self.root/"real17c",[nav],req,active,target)
                self.assertEqual(result, None if change else use)

    def test_same_turn_retry_limited_to_verified_check(self):
        from pukey import pilot
        s=state(level=5,targeting=pilot.TARGETS["查验"])
        req={"expected_level":5, "resume_safe_pick":True, "verify_target_focus":True}
        status={"stop":"waiting_for_input","last":{"action":"target","card":"查验"}}
        self.assertTrue(streak._retry_target(status,s,req))
        for change in ({"coin":True},{"targeting":None},{"level":3}):
            self.assertFalse(streak._retry_target(status,dict(s,**change),req))
        self.assertFalse(streak._retry_target(dict(status,last={"action":"pick"}),s,req))
        self.assertFalse(streak._retry_target(dict(status,stop="stopped"),s,req))

    def test_driver_rechecks_each_automatic_restart_then_archives_once(self):
        from pukey import pilot
        s = state(level=5, round=17, targeting=pilot.TARGETS["查验"])
        req = {"expected_level":5, "resume_safe_pick":True, "verify_target_focus":True}
        status = {"stop":"waiting_for_input", "last":{"action":"target","card":"查验"}}
        with (patch.object(streak, "STOP", self.root/"STOP"),
              patch.object(streak, "segment_run", side_effect=[status,status,{"stop":"settlement"}]) as drive,
              patch.object(streak,"Runtime",return_value=Mock(pid=88)),
              patch.object(streak, "_read",return_value=s),
              patch.object(streak,"recovery",side_effect=[{"id":"real17c"},{"id":"real17d"}]) as recover,
              patch.object(streak,"save",return_value="win") as save,
              patch.object(streak,"log") as log, patch("time.sleep")):
            self.assertEqual(streak.drive_segments(17,88,5,req,{"id":"real17b"}),"win")
            self.assertEqual([x.args[1]["id"] for x in drive.call_args_list],["real17b","real17c","real17d"])
            self.assertEqual(recover.call_count,2)
            log.assert_called_once_with("refocus", round=17,turn=s["turn"],attempt=2)
            save.assert_called_once_with(17,5)

    def test_hud_shows_only_matching_decision_probabilities(self):
        frame = {"state": {"player": 1, "phase": "pick", "drinks": [1, 5, 5]},
                 "decision": {"action": "pick", "slot": 0},
                 "options": [{"action": "pick", "slot": 0, "win": .5, "loss": 0}]}
        self.assertEqual(desk.hud_fields(frame), {**frame["state"], "win": .5, "loss": 0})
        frame["decision"]["slot"] = 1
        self.assertEqual(desk.hud_fields(frame), frame["state"])
        frame["decision"] = None
        self.assertEqual(desk.hud_fields(frame), frame["state"])

    def test_native_decision_path_replaces_old_frame_and_clears_on_settlement(self):
        path = self.root / "decision.json"
        frame = {"state": {"phase": "play", "turn": 2}, "source": "live",
                 "options": [{"title": "查验", "branches": [{"label": "5 度", "probability": .5}]}]}
        desk.publish_path(self.root, frame)
        self.assertEqual(json.loads(path.read_bytes()), frame)
        desk.publish_path(self.root, dict(frame, source="replay", options=[]))
        desk.publish_path(self.root, dict(frame, cheat={}))
        self.assertEqual(json.loads(path.read_bytes()), frame)
        end = {"state": {"phase": "settlement"}, "source": "live", "stop": "settlement", "options": []}
        desk.publish_path(self.root, end)
        self.assertEqual(json.loads(path.read_bytes()), end)

    def test_safe_pick_only_restarts_with_navigation(self):
        s = state("SelectGlassPlayer", level=5, round=8, lives=0, focus=None)
        before = dict(s, cups=[dict(c) for c in s["cups"]])
        s["cups"][0]["focus"] = False
        d = {"action": "pick", "slot": 0}
        status = {"stop": "waiting_for_input", "last": d, "drinks": [1, 1, 5], "keys": 1, "policy": {}}
        last = {"before": before, "decision": d, "key": "ok", "verify_single": True,
                "drinks": status["drinks"], "policy": {}, "options": [{**d, "loss": 0, "draw": 0}]}
        record = {"decision": status, "after": s, "action": "drive"}
        with patch.object(streak.archive, "_read", return_value=record):
            self.assertTrue(streak._stalled_pick(self.root, [last], status, s))
            for change in ({"forced": "双杯双饮"}, {"paid": True}, {"options": [{**d, "loss": .5, "draw": 0}]},
                           {"drinks": [1, 5, 5]}, {"before": dict(before, coins=0)}):
                self.assertFalse(streak._stalled_pick(self.root, [{**last, **change}], status, s))
            self.assertFalse(streak._stalled_pick(self.root, [last], status, before))

    def test_explicit_stop_retains_budget_and_refuses_pending_ok(self):
        source = self.root / "real8a"
        initial = {"expected_round": 8, "expected_pid": 9, "resume_safe_pick": True, "budget": 500}
        s = state(level=5, round=8)
        status = {"stop": "stopped", "policy": {}, "remaining_budget": 310, "drinks": [1, 1, 5]}
        event = {"before": s, "pid": 9, "policy": {}, "key": "right"}
        with (patch.object(streak, "STOP", self.root / "STOP"),
              patch.object(streak.archive, "_read", return_value={"decision": status, "after": s}),
              patch.object(streak.archive, "_events", return_value=[event])):
            request = streak.manual_checkpoint(source, initial, status, s, 9)
            self.assertEqual((request["id"], request["budget"]), ("real8b", 310))
            self.assertNotIn("expected_round", request)
            self.assertIsNone(streak.manual_checkpoint(source, initial, status, dict(s, coins=0), 9))
            self.assertIsNone(streak.manual_checkpoint(source, initial, status, s, 10))
            event["key"] = "ok"
            self.assertIsNone(streak.manual_checkpoint(source, initial, status, s, 9))
