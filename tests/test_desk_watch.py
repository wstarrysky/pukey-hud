"""Synthetic, read-only Desk observations. No live window, keys or real archive."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pukey import analysis, desktop, feed, pilot, runtime
from tests.test_drive import card, state
from tools import desk_watch, road99


def offer(**changes):
    return state(**dict(dict(phase="PlayDrinkToBoard", level=5, round=1, turn=3,
                            focus="NavButtonRight", cursor=None, reroll_cost=0,
                            hand=[card(2),card()], cups=[], deck=[1,1,5]), **changes))


def table(s, values=(None,5,None), **changes):
    cups = [dict(known=v is not None, alcohol=v, multiplier=1 if v is not None else None,
                 focus=False) for v in values]
    return dict(dict(s, phases=["SelectTrickCard"], deck=[], reroll_cost=None, cups=cups,
                     hand=[card(2)], focus="card:2", cursor=0), **changes)


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.card = road99.attack_card()
        self.advisor = desk_watch.Advisor(self.root,self.card)
        self.stop = self.root/"STOP"
        self.stop.write_text("keep", encoding="utf8")
        self.enterContext(patch.object(pilot, "STOP", self.stop))
        for module, fn in ((pilot, "run"),(pilot, "drive"),(desktop, "send_key"),
                           (desktop, "pointer"),(desktop, "capture"),(road99,"play")):
            self.enterContext(patch.object(module,fn,side_effect=AssertionError(fn)))

    def tearDown(self):
        self.assertEqual(self.stop.read_text(encoding="utf8"),"keep")

    def test_after_stop_use_actual_hand_and_prior_public_order(self):
        batch = self.root/"full02/l5-01"
        (batch/"reports").mkdir(parents=True)
        p = batch/".artifacts/battle/real1a"
        p.mkdir(parents=True)
        old = offer()
        req = dict(budget=2400, goal="advance", expected_pid=9, expected_round=1,
                   expected_level=5, calm_rank=4, blessing_rank=4, bell_rank=3)
        (batch/"reports/real1a.json").write_text(json.dumps(req))
        d = dict(action="accept")
        status = dict(stop="stopped", policy=self.card["params"], keys=1, last=d,
                      remaining_budget=1250, drinks=old["deck"])
        saved = table(old,(None,None,None),hand=old["hand"])
        (p/"event.json").write_text(json.dumps(dict(after=saved,decision=status)))
        (p/"events.jsonl").write_text(json.dumps(dict(pid=9,policy=status["policy"],decision=d,
                                              key="ok",drinks=old["deck"],before=old)))
        before={f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        current = table(old)
        item = self.advisor.describe(9,current)
        frame = item["frame"]
        ref = analysis.report(dict(current, **self.card["params"], goal="advance", calm_rank=4,
                                   blessing_rank=4, bell_rank=3),old["deck"],budget=1250)
        self.assertEqual(frame["decision"], ref["decision"])
        self.assertEqual(frame["options"], ref["options"])
        self.assertEqual(frame["state"]["budget"],1250)
        self.assertEqual(frame["state"]["known"],[None,5,None])
        self.assertEqual(len(frame["state"]["hand"]),1)
        self.assertEqual(item["hud"]["message"],frame["decision"]["title"])
        self.assertTrue(frame["observer"])
        self.assertFalse(set(frame)&{"key","battle_id","stop"})
        self.assertEqual(before,{f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()})
        other = self.advisor.describe(10,current)["frame"]["state"]
        self.assertEqual(other["drinks"],[])
        self.assertNotEqual(other["budget"],1250)

    def test_cards_cups_and_confirmation_change_but_cursor_motion_does_not_solve(self):
        old = offer()
        self.advisor.describe(1,old)
        self.assertIn("idle",self.advisor.describe(1,dict(old,phases=[])))
        s = table(old)
        with patch.object(analysis,"report",wraps=analysis.report) as solve:
            item = self.advisor.describe(1,s)
            self.assertEqual(item["frame"]["state"]["drinks"],[1,1,5])
            self.assertIsNone(self.advisor.describe(1,dict(s,cursor=None,focus=pilot.HAND_OK)))
            self.assertEqual(solve.call_count,1)
            self.assertIsNotNone(self.advisor.describe(1,table(old,(None,5,1))))
            self.assertEqual(solve.call_count,2)
        pick = table(old,(None,5,1),phases=["SelectGlassPlayer"],hand=[],focus=None,cursor=None)
        frame = self.advisor.describe(1,pick)["frame"]
        self.assertEqual(frame["state"]["forced"],pilot.PAIR)
        self.assertEqual(frame["decision"]["slots"],[0,2])
        fresh = table(old,turn=4)
        next_frame = self.advisor.describe(1,fresh)["frame"]
        self.assertIsNone(next_frame["state"]["forced"])
        self.assertEqual(next_frame["state"]["drinks"],[])

    def test_manual_inspection_target_and_visible_multiplier(self):
        old=offer()
        self.advisor.describe(7,old)
        play=table(old,(None,None,None),hand=old["hand"])
        self.advisor.describe(7,play)
        checking=dict(play,focus=None,cursor=None,targeting=pilot.TARGETS["查验"],hand=[card(2)])
        d=self.advisor.describe(7,checking)["frame"]["decision"]
        self.assertEqual((d["action"],d["card"]),("target","查验"))
        self.advisor.describe(7,table(old))
        boosted=table(old)
        boosted["cups"][1]["multiplier"]=3
        f=self.advisor.describe(7,boosted)["frame"]
        self.assertEqual(f["state"]["known"],[None,15,None])
        self.assertEqual(f["state"]["drinks"],[1,1,15])

    def test_no_guess_on_transition_and_no_carry_to_another_battle(self):
        old=offer()
        for transient in (dict(old,reroll_cost=None),dict(old,phases=["Cheer"]),
                          dict(old,player_bust=True),dict(old,deck=[])):
            self.assertIn("idle",self.advisor.describe(7,transient))
        for level in range(1,6):
            f=self.advisor.describe(7,table(old,level=level))["frame"]
            self.assertEqual(f["state"]["drinks"],[])
            self.assertIsNone(f["options"][0]["win"])
        with self.assertRaises(ValueError):
            self.advisor.describe(7,dict(old,cheat=True))

    def test_paid_order_once_and_rules_discard(self):
        old=offer(reroll_cost=60,coins=700)
        self.advisor.describe(7,old)
        f=self.advisor.describe(7,dict(old,coins=640))["frame"]
        self.assertEqual(f["state"]["budget"],2340)
        self.assertIsNone(self.advisor.describe(7,dict(old,coins=640)))
        rules=offer(phase="SuggestChangeRules",turn=4,deck=[],suggestion=6,reroll_cost=100)
        self.assertEqual(self.advisor.describe(7,rules)["frame"]["state"]["phase"],"rules")
        discard=state("DrawCard",level=5,round=1,turn=4,hand=[card(),card(3)],discard=1)
        result=self.advisor.describe(7,discard)["frame"]
        self.assertEqual(result["decision"]["action"],"discard")
        self.assertEqual(self.advisor.describe(7,dict(discard,marked=[0]))["frame"]["decision"]["action"],
                         "discard_ok")

    def test_idle_reconnect_heartbeat_and_rolling_feed_only(self):
        old=offer()
        first=Mock(pid=4)
        first.snapshot.side_effect=[old,old,OSError("closed")]
        second=Mock(pid=8)
        second.snapshot.return_value=old
        messages=[]
        stop=Mock()
        stop.is_set.side_effect=lambda:len(messages)>=5
        clock=iter(range(100))
        with patch.object(feed,"PATH",self.root/".local/panel.sqlite"), \
             patch.object(runtime,"Runtime",side_effect=[ValueError("no game"),first,second]), \
             patch.object(desk_watch.time,"monotonic",side_effect=lambda: next(clock)):
            desk_watch.watch(self.root,self.card,stop,messages.append)
            frames=feed.frames(0)
        first.close.assert_called_once()
        second.close.assert_called_once()
        self.assertIn("idle",messages[0])
        self.assertEqual(messages[1]["pid"],4)
        self.assertTrue(messages[2]["heartbeat"])
        self.assertIn("idle",messages[3])
        self.assertEqual(messages[4]["pid"],8)
        self.assertEqual(len(frames),4)
        self.assertTrue(all(f["observer"] and "key" not in f for f in frames))
        self.assertFalse((self.root/"decision.json").exists())
        self.assertFalse((self.root/"progress.json").exists())
        self.assertFalse((self.root/".local/battles").exists())
