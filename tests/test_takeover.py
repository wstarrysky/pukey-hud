import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pukey import analysis, pilot
from tests.test_drive import card, state
from tools import desk_challenge as desk, takeover, fair99, road99


class TakeoverTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(fair99, "ROOT", self.root))
        self.src = self.root / "real6b"
        self.src.mkdir()
        self.initial = dict(expected_level=5, expected_round=6, expected_pid=8, budget=2400,
                            resume_safe_pick=True)
        self.old = state("Cheer", level=5, round=6, turn=8, focus=None, cups=[])
        self.new = dict(self.old, phases=["PlayDrinkToBoard"], rules=[], deck=[5,5,5],
                        turn=9, coins=809, reroll_cost=0, focus="NavButtonLeft")
        self.status = dict(stop="stopped", policy={}, keys=1, remaining_budget=1590,
                           last=dict(action="pick", slot=0), drinks=[1,1,5])
        self.event = dict(pid=8, policy={}, key="ok", decision=self.status["last"],
                          before=dict(self.old, phases=["SelectGlassPlayer"]))

    def plan(self, now):
        saved = dict(after=self.old, decision=self.status)
        (self.src / "event.json").write_text(json.dumps(saved))
        (self.src / "events.jsonl").write_text(json.dumps(self.event))
        return takeover.replan(self.src, self.initial, self.status, now, 8)

    def test_new_turn_does_not_reissue_old_pick_or_reset_allowance(self):
        for turn in [9, 13]:
            now = dict(self.new, turn=turn)
            req = self.plan(now)
            self.assertEqual((req["id"], req["drinks"], req["budget"]), ("real6c",[5,5,5],1590))
            self.assertTrue(req["takeover_partial"])
            self.assertEqual(req["expected_checkpoint"], now)
            self.assertNotIn("expected_round",req)
            self.assertFalse(req["reset_used"] or req["stimulant_used"])
        self.assertTrue(self.plan(dict(self.new,reroll_cost=60))["takeover_paid"])
        rule = dict(self.new, phases=["SuggestChangeRules"], suggestion=4, deck=[], reroll_cost=100)
        self.assertEqual(self.plan(rule)["drinks"], [])

    def test_only_focus_changed(self):
        self.old = self.new
        self.event.update(before=self.old, key="right", decision=dict(action="accept"))
        self.status["last"] = self.event["decision"]
        req = self.plan(dict(self.new, focus="NavButtonRight"))
        self.assertFalse(req["takeover_partial"])

    def accept(self, hand, menu=(1, 1, 5)):
        self.old = dict(self.new, deck=list(menu), hand=hand, focus="NavButtonRight",
                        reroll_cost=60, coins=895)
        self.status.update(last=dict(action="accept"), drinks=list(menu))
        self.event.update(before=dict(self.old, coins=870), key="ok", decision=self.status["last"],
                          drinks=list(menu))

    def table(self, hand, values=(None, 5, 1), **changes):
        return dict(dict(self.old, phases=["SelectTrickCard"], hand=hand, deck=[], reroll_cost=None,
                         cups=[dict(alcohol=v, known=v is not None, multiplier=1 if v else None,
                                    focus=False) for v in values], cursor=0, focus=f"card:{hand[0]['id']}"),
                    **changes)

    def test_offer_confirmed_then_manual_checks_rebase_from_public_hand(self):
        hand = [card(10), card(3), card(5), card(5), card(102, selectable=False), card(), card()]
        self.accept(hand)
        # Offer animation positions are obsolete. Recover only the multiset.
        self.old["cups"] = self.table(hand, (5,1,1))["cups"]
        for values in ((None,5,1), (1,None,5), (None,1,None), (1,5,1)):
            with self.subTest(values=values):
                s = self.table(hand[:-1], values, focus="card:102", cursor=4)
                req = self.plan(s)
                self.assertEqual(req["expected_checkpoint"], s)
                self.assertEqual((req["drinks"],req["budget"]), ([1,1,5],1590))
                self.assertTrue(req["takeover_partial"])
                self.assertFalse(req["reset_used"] or req["stimulant_used"])
                report = analysis.report(s, req["drinks"])
                self.assertEqual(report["state"]["known"], list(values))
                self.assertIn(report["decision"]["action"], ("use", "pick"))
                self.assertIn(pilot.choose_key(s, report["decision"]), ("left", "right"))

    def test_income_does_not_prove_that_accept_finished(self):
        self.accept([card()])
        for coins in (870,895,999):
            with self.assertRaisesRegex(takeover.WaitForBoard,"已确认接受"):
                self.plan(dict(self.old, coins=coins, focus="NavButtonLeft"))

    def test_no_stale_menu_after_manual_move_or_different_turn(self):
        hand = [card(3),card()]
        self.accept(hand)
        for s in (self.table(hand, (5,5,None)), self.table(hand, turn=self.old["turn"]+1),
                  self.table([card(4)], (None,1,5)), self.table(hand, rules=[4])):
            self.assertEqual(self.plan(s)["drinks"], [])
        self.assertEqual(self.plan(self.table(hand,(5,5,1)))["drinks"], [1,5,5])

    def test_missing_offer_only_in_explicit_handoff_and_no_fake_probabilities(self):
        self.accept([card()])
        s = self.table([card()], (None,None,None), round=41)
        self.assertEqual(takeover.boundary(s), "SelectTrickCard")
        self.assertIsNone(analysis.report(s)["decision"])
        frame = analysis.report(dict(s,partial_table=True))
        self.assertEqual(frame["decision"]["card"], "查验")
        self.assertIsNone(frame["options"][0]["win"])
        self.assertEqual(frame["state"]["drinks"], [])
        self.assertIsNone(analysis.partial_table_action(dict(s,rules=[19])))
        self.assertEqual(analysis.partial_table_action(self.table([card()]))["slot"],2)

    def test_no_old_session_pick_with_too_little_room(self):
        s = state("SelectGlassPlayer", level=5, player=16, player_max=26, focus=None, cursor=None)
        with self.assertRaises(takeover.WaitForBoard):
            takeover.boundary(s)
        ready = dict(s, player=15)
        ctx = takeover.table_context(ready)
        self.assertTrue(ctx["takeover_untracked_pick"])
        self.assertEqual(analysis.partial_table_action(dict(ready, **ctx))["action"], "pick")
        with self.assertRaises(takeover.WaitForBoard):
            takeover.boundary(dict(ready, rules=[6]))
        with self.assertRaises(takeover.WaitForBoard):
            takeover.boundary(dict(ready, cups=s["cups"][:2]))

    def test_same_turn_card_consumed_reconstruct_clock_and_pending_check(self):
        hand = [card(3),card(5),card()]
        self.accept(hand)
        pick = self.table([card(3)], phases=["SelectGlassPlayer"], focus=None, cursor=None)
        req = self.plan(pick)
        self.assertEqual((req["forced"],req["turn"]), ("错乱之钟",pick["turn"]))
        target = self.table(hand[:-1], (None,None,None), targeting=pilot.TARGETS["查验"],
                            focus=None,cursor=None)
        self.assertEqual(self.plan(target)["drinks"], [1,1,5])
        self.assertEqual(pilot._target(target,None)["action"], "target")
        self.event.update(before=target,decision=dict(action="target",slot=0,card="查验"))
        self.status.update(last=self.event["decision"])
        with self.assertRaisesRegex(takeover.WaitForBoard,"已确认目标"):
            self.plan(dict(target,coins=700))

    def test_committed_blessing_and_coin_only_continue_the_next_step(self):
        for cid, name in ((4,"恶魔的祝福"),(8,"天堂地狱")):
            self.accept([card(cid),card()])
            self.old = self.table([card(cid),card()])
            d = dict(action="use",card=name,slot=1)
            self.event.update(before=self.old,decision=d)
            self.status.update(last=d)
            target = dict(self.old,hand=[card()],targeting=pilot.TARGETS[name],cursor=None,focus=None)
            req = self.plan(target)
            next_step = pilot._target(target,req["takeover_target"])
            self.assertEqual((next_step["action"],next_step["slot"]), ("target",1))
            if cid == 8:
                target["cups"][1]["focus"] = True
                self.event.update(before=target,decision=next_step)
                self.status.update(last=next_step)
                coin = dict(target,coin=True)
                pending = self.plan(coin)["takeover_target"]
                flip = pilot._target(coin,pending)
                self.assertEqual(flip["action"], "flip")
                self.event.update(before=coin,decision=flip)
                self.status.update(last=flip)
                with self.assertRaises(takeover.WaitForBoard):
                    self.plan(coin)

    def test_current_retry_uses_latest_trial_without_overwriting_terminal_records(self):
        self.assertEqual(desk._attempt(self.root, 7),1)
        for trial in (1,2,3):
            path = self.root / f"l5-{trial:02d}"
            (path/"reports").mkdir(parents=True)
            (path/"reports/card-7.json").write_text("{}")
            self.assertEqual(desk._attempt(self.root,7),trial)
            (path/"partial").mkdir()
            (path/"partial/fair-battle-7.jsonl").write_text("{}")
            self.assertEqual(desk._attempt(self.root,7),trial+1)

    def test_pair_resume_only_navigates_to_distinct_original_second_cup(self):
        pick = state("SelectGlassPlayer", level=5, round=6, turn=8, focus=None, cursor=None, hand=[])
        d = dict(action="pick",slot=0,slots=[0,2],opponent_slot=1,title="选左右杯")
        self.event.update(seq=1,run="real6b",before=pick,forced=pilot.PAIR,decision=d,
                          drinks=[1,1,5],budget=1590,transformed=[])
        self.status.update(last=d)
        saved = dict(action="drive",before=pick,after=pick,decision=self.status)
        (self.src/"event.json").write_text(json.dumps(saved))
        (self.src/"events.jsonl").write_text(json.dumps(self.event))
        with self.assertRaises(takeover.WaitForBoard):
            takeover.replan(self.src,self.initial,self.status,pick,8)
        (self.src/"timing.jsonl").write_text(json.dumps(dict(seq=1,turn=8,key="ok",action="pick",send_ms=40))
                                              +'\n'+json.dumps(dict(stop="stopped")))
        req = takeover.replan(self.src,self.initial,self.status,pick,8)
        second = pilot.second_cup(pick,req["takeover_second"],{"options":[]})
        self.assertEqual((second["slot"],second["pair_step"],pilot.choose_key(pick,second)), (2,2,"right"))
        with self.assertRaises(takeover.WaitForBoard):
            takeover.replan(self.src,self.initial,self.status,dict(pick,coins=60),8)

    def test_worker_reprobes_a_moving_table_only_before_driving(self):
        stop = self.root/"STOP"
        with (patch.object(desk,"_resolve",side_effect=[takeover.WaitForBoard("过渡"),
                (self.new,"full02","continue")]) as resolve,patch.object(desk.time,"sleep"),
              patch.object(desk.desktop,"send_key") as send):
            self.assertEqual(desk._ready_at_start(self.root, Mock(), 6, stop),("full02","continue"))
            self.assertEqual(resolve.call_count,2)
            stop.touch()
            self.assertIsNone(desk._ready_at_start(self.root, Mock(), 6, stop))
            self.assertEqual(resolve.call_count,2)
            send.assert_not_called()

    def test_reject_ambiguous_input(self):
        for change in [dict(level=4), dict(round=7), dict(turn=7), dict(coin=True),
                       dict(lives=0), dict(reroll_cost=None), dict(player_bust=True),
                       dict(targeting="unknown"), dict(deck=[]), dict(phases=["Cheer"])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.plan(dict(self.new, **change))
        self.event["before"] = self.old = self.new
        with self.assertRaises(takeover.WaitForBoard):
            self.plan(dict(self.new, focus="NavButtonRight"))

    def test_manual_start_has_no_unearned_wins(self):
        game = Mock(pid=8)
        with patch.object(desk.pilot, "_read", return_value=self.new), patch.object(desk.time, "sleep"):
            _, series, step = desk._resolve(self.root,game)
        self.assertEqual(step, "continue")
        info = fair99.progress(series)
        self.assertEqual((info["won"], info["next_unverified"],info["completed"]), ([],6,False))
        self.assertEqual(fair99.progress("full02")["next_unverified"],1)

    def test_waiting_probe_never_drives(self):
        with patch.object(desk, "_image"), patch.object(desk.runtime,"Runtime",return_value=Mock(pid=8)), \
             patch.object(desk.pilot,"_read",return_value=self.old), patch.object(desk.time,"sleep"), \
             patch.object(road99,"play") as play, patch.object(desk.desktop,"send_key") as send:
            result = desk.resume_probe(self.root)
            self.assertTrue(result["waiting"])
            self.assertEqual(result["pid"],8)
            play.assert_not_called()
            send.assert_not_called()
