"""Synthetic snapshots only. The probe cannot launch a worker or produce input."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tests.test_drive import state
from tools import desk_challenge as desk, fair99, road_lobby, takeover


def menu(active, selected=None, labels=None):
    return {"stable": True, "active": active, "focus": {"text": selected} if selected else None,
            "widgets": [{"widget": active, "texts": labels or []}] if active else []}


def line():
    return dict(menu(None), widgets=[{"widget": "WB_SharedDialogue_C", "texts": ["继续"]}])


class LobbyTakeoverTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(fair99, "ROOT", self.root))
        self.enterContext(patch.object(road_lobby, "ROOT", self.root / desk.SERIES))
        self.enterContext(patch.object(road_lobby, "STOP", self.root / "STOP"))
        self.enterContext(patch.object(desk.time, "sleep"))
        self.enterContext(patch.object(desk, "_image"))
        self.game = Mock(pid=9)
        self.enterContext(patch.object(desk.runtime, "Runtime", return_value=self.game))
        self.read = self.enterContext(patch.object(desk.pilot, "_read"))
        self.ui = Mock(pid=9)
        self.enterContext(patch.object(road_lobby, "Visible", return_value=self.ui))
        self.explore = Mock(pid=9)
        self.enterContext(patch.object(road_lobby, "Explore", return_value=self.explore))
        for module, name in [(desk.desktop,"send_key"), (road_lobby,"send_key"), (fair99,"run"),
                             (desk.road99,"play"), (road_lobby,"record"), (desk,"_write")]:
            self.enterContext(patch.object(module, name, side_effect=AssertionError(name)))
        self.lobby = state(level=5, round=1, turn=1, coins=122, phases=[], focus=None, cups=[])
        self.win = dict(self.lobby, round=31, opponent_bust=True, phases=["Cheer","BustBartender"])

    def probe(self, snapshot, view):
        self.read.return_value = snapshot
        self.ui.stable.return_value = view
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = desk.resume_probe(self.root)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        return result

    def receipt(self, record, series=desk.SERIES):
        folder = self.root / series
        folder.mkdir(exist_ok=True)
        (folder/"challenge.jsonl").write_text(json.dumps(record)+"\n", encoding="utf8")

    def test_manual_victory_same_branch_no_phantom_win_or_second_upgrade(self):
        self.assertEqual(self.probe(self.win, line())["step"], "victory")
        self.assertEqual(list(self.root.iterdir()), [])
        name = "joined-00003-32"
        self.receipt(dict(number=31, event="victory_dialogue"), name)
        self.assertEqual(desk._series_for(self.root, self.win, 9), name)
        self.assertEqual(fair99.progress(name)["won"], [])
        ok = menu("WB_LevelUpOk_C", "OK")
        self.assertEqual(self.probe(self.win, ok)["step"], "victory")
        self.receipt(dict(number=31, event="confirming", confirmation="upgrade"), name)
        for v in [ok, line()]:
            self.assertTrue(self.probe(self.win, v)["waiting"])
        self.assertTrue(self.probe(dict(self.win, round=99), ok)["waiting"])

    def test_transition_and_unknown_win_screen_only_wait(self):
        self.read.return_value = self.win
        for error in desk.TRANSITIONS:
            self.ui.stable.side_effect = ValueError(error)
            result = desk.resume_probe(self.root)
            self.assertEqual((result["pid"], result["waiting"]), (9, True))
        self.ui.stable.side_effect = None
        for v in [menu("Other", "OK"), menu("WB_LevelUpOk_C"), menu(None), dict(line(), stable=False)]:
            self.assertTrue(self.probe(self.win, v)["waiting"])
        self.read.side_effect=[self.win,self.win,self.lobby]
        self.assertTrue(self.probe(self.win, line())["waiting"])

    def test_verified_menu_and_no_second_entry(self):
        bar = menu("WB_ChoiseSimple_C", "返回", ["挑战下一轮", "返回"])
        self.assertEqual(self.probe(self.lobby, bar)["step"], "bar")
        for v in [menu("WB_Title_C","挑战下一轮",["挑战下一轮"]),menu("WB_ChoiseSimple_C","返回",["挑战下一轮"]),
                  menu("WB_ChoiseSimple_C","挑战下一轮",["挑战下一轮","挑战下一轮"]),
                  dict(bar,widgets=bar["widgets"]*2),dict(menu(None),widgets=menu("WB_Title_C")["widgets"])]:
            self.assertTrue(self.probe(self.lobby, v)["waiting"])
        self.receipt(dict(event="confirming", confirmation="enter", number=1))
        self.assertTrue(self.probe(self.lobby, bar)["waiting"])
        self.assertTrue(self.probe(self.lobby, menu(None))["waiting"])
        self.assertTrue(self.probe(dict(self.lobby,level=3), bar)["waiting"])

    def test_exact_charge_required_for_residual_purchase(self):
        receipt = dict(number=1,event="soul",site="右画",coins_before=172,coins=122,soul="色欲之魂Ⅱ")
        for v in [line(), menu(desk.RESULTS[0],"OK"), menu(desk.RESULTS[1])]:
            for change in [dict(coins_before=173),dict(coins=120),dict(number=2),dict(event="offer"),
                           dict(site="未知"),dict(event="declined")]:
                self.receipt(dict(receipt, **change))
                self.assertTrue(self.probe(self.lobby,v)["waiting"])
            self.receipt(receipt)
            self.assertEqual(self.probe(self.lobby,v)["step"], "wall_return")

    def test_fresh_gram_quote_needs_site_and_no_unresolved_offer(self):
        active = menu("WB_Choise_C", "不喝", ["喝下", "不喝"])
        active["widgets"].append({"widget": "WB_CommonDialogue_ForSearch_C", "texts": ["怠惰之魂", "提示"]})
        pos = dict(level=5,round=1,xyz=[-296,8,96],yaw=-90)
        self.explore.observe.return_value = dict(pos, yaw=90)
        self.assertTrue(self.probe(self.lobby,active)["waiting"])
        self.explore.observe.return_value = pos
        self.assertEqual(self.probe(self.lobby,active)["step"], "lobby")
        self.receipt(dict(event="offer",number=1,site="留声机",buy=True))
        self.assertTrue(self.probe(self.lobby,active)["waiting"])

    def test_worker_rechecks_and_records_only_one_shot_confirmations(self):
        # Directly exercise only the guard, with both the parent key and the ledger mocked.
        g = object.__new__(desk.QuickLobby)
        g.n = 31
        g.state = Mock(return_value=self.win)
        g.visible = Mock()
        g._confirming = "upgrade"
        with patch.object(road_lobby.Lobby, "key") as send, patch.object(road_lobby,"record") as record:
            g._last_view = g.visible.return_value = line()
            g.key("ok")
            record.assert_not_called()
            g._last_view = g.visible.return_value = menu("WB_LevelUpOk_C", "OK")
            g.key("ok")
            record.assert_called_once_with("confirming",number=31,confirmation="upgrade")
            self.receipt(dict(number=31,event="confirming",confirmation="upgrade"))
            with self.assertRaises(takeover.WaitForBoard):
                g.key("ok")
            g._confirming = "enter"
            g.state.return_value = dict(self.lobby,round=31)
            g._last_view = g.visible.return_value = menu("WB_ChoiseSimple_C","返回",["挑战下一轮","返回"])
            with self.assertRaises(ValueError):
                g.key("ok")
            g._last_view = g.visible.return_value = menu("WB_ChoiseSimple_C","挑战下一轮",["挑战下一轮","返回"])
            g.key("ok")
            self.assertEqual(record.call_args.kwargs,dict(number=31,confirmation="enter"))
            self.assertEqual(send.call_count,3)
