"""Only synthetic segments and a disposable index. No game or keyboard access."""
import json
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pukey import archive
from tests.test_drive import state
from tools import export_battle, train_local


def offer(turn):
    return state("PlayDrinkToBoard", level=5, round=70, turn=turn, focus="NavButtonRight",
                 cursor=None, cups=[], deck=[1, 1, 5], reroll_cost=0)


class TakeoverArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        binding = patch.object(archive, "ROOT", self.root / "index")
        binding.start()
        self.addCleanup(binding.stop)

    def new(self, suffix):
        p = self.root / "battle" / ("real70"+suffix)
        p.mkdir(parents=True)
        return p

    def write(self, p, turn, *, done=False, empty=False, pid=7):
        s = offer(turn)
        end = dict(s, phases=["SelectedGlassBoth", "Cheer", "BustBartender"],
                   opponent=78, opponent_bust=True, deck=[], focus=None) if done else s
        plan = {"action": "accept", "title": "接受"}
        if not empty:
            event = dict(before=s, seq=1, pid=pid, run=p.name, drinks=s["deck"],
                         key="ok", decision=plan, budget=150, paid=False, forced=None, transformed=[])
            (p / "events.jsonl").write_text(json.dumps(event)+"\n", encoding="utf8")
        status = dict(keys=int(not empty), last=None if empty else plan,
                      stop="settlement" if done else "stopped", outcome="win" if done else None)
        (p / "event.json").write_text(json.dumps(dict(before=s, after=end, action="drive",
                                                       decision=status)), encoding="utf8")
        timing = [] if empty else [dict(seq=1, turn=turn, key="ok", action="accept", send_ms=22)]
        timing.append({"stop":status["stop"]})
        (p / "timing.jsonl").write_text("".join(json.dumps(v)+"\n" for v in timing), encoding="utf8")

    def export(self, folder, uid):
        dest = self.root / "result" / "match.jsonl"
        report = export_battle.export(folder, dest)
        self.assertEqual(report["id"], uid)
        self.assertEqual(report["outcome"], "win")
        self.assertEqual(archive.resolve(uid).read_bytes(), dest.read_bytes())
        return report, dest

    def test_moved_split_pauses_kept_and_gap_survives_ordinary_resume(self):
        a, b, c = map(self.new, "abc")
        self.write(a, 1)
        self.write(b, 1)
        # a has an obsolete absolute path and b already has a different rowid.
        with closing(archive._open()) as db, db:
            for path, old in ((self.root/"absent"/a.name, "a"*32), (b, "b"*32)):
                db.execute("INSERT INTO runs VALUES (?,?)", (str(path), old))
                db.execute("INSERT INTO completed VALUES (?,5,70,'paused')", (old,))
                (archive.ROOT / (old+".jsonl")).write_bytes(b"original")
        uid = archive.link_takeover(c, dict(offer(4), pid=7), b)
        self.write(c, 4)
        self.assertEqual(archive.finalize(c), uid)
        self.assertTrue(json.loads(archive.resolve(uid).read_bytes().splitlines()[-1])["incomplete"])
        d = self.new("d")
        self.assertEqual(archive.session_id(d, offer(4)), uid)
        self.write(d, 4, done=True)
        self.assertEqual(archive.finalize(d), uid)
        report, dest = self.export(d, uid)
        self.assertEqual(report["gaps"], [{"after_turn":1, "before_turn":4}])
        rows = [json.loads(line) for line in dest.read_bytes().splitlines()]
        self.assertEqual([r.get("run") for r in rows], [p.name for p in [a,b,c,d]]+[None])
        self.assertEqual([r["before"]["turn"] for r in rows], [1,1,4,4,4])
        for old in ["a"*32, "b"*32]:
            self.assertEqual(archive.resolve(old).read_bytes(), b"original")
        with self.assertRaisesRegex(ValueError, "人工空窗"):
            train_local.collect(dest.parent)

    def test_late_start_empty_attempt_and_second_takeover(self):
        a = self.new("a")
        uid = archive.link_takeover(a, dict(offer(2), pid=7), None)
        self.write(a, 2, empty=True)
        self.assertEqual(archive.finalize(a), uid)
        info = export_battle.export(a, self.root / "first-pause.jsonl")
        self.assertTrue(info["incomplete"])
        self.assertEqual((info["frames"], info["outcome"]), (1, "paused"))
        b = self.new("b")
        self.assertEqual(archive.link_takeover(b, dict(offer(5), pid=7), a), uid)
        self.write(b, 5, done=True)
        archive.finalize(b)
        report, dest = self.export(b, uid)
        self.assertEqual(report["frames"], 2)
        self.assertEqual(report["gaps"], [{"after_turn":None, "before_turn":2},
                                          {"after_turn":2, "before_turn":5}])
        with self.assertRaises(ValueError):
            train_local.collect(dest.parent)

    def test_exact_migration_no_gap_and_no_rewrite_of_settled_run(self):
        a,b = map(self.new, "ab")
        self.write(a, 1)
        uid = archive.link_takeover(b, dict(offer(1), pid=7), a, partial=False)
        self.write(b, 1, done=True)
        archive.finalize(b)
        report, dest = self.export(b, uid)
        self.assertNotIn("gaps", report)
        self.assertEqual(train_local.collect(dest.parent), [dest])
        with self.assertRaises(ValueError):
            archive.link_takeover(self.new("c"), dict(offer(2), pid=7), b)
        self.assertEqual(archive.resolve(uid).read_bytes(), dest.read_bytes())

    def test_unverified_history_is_not_registered(self):
        a,b = map(self.new, "ab")
        self.write(a, 1)
        for change, partial in [({"lives":2},True), ({"pid":9},True), ({"player":9},False),
                                ({"player_bust":True},True), ({"round":69},True)]:
            with self.assertRaises(ValueError):
                archive.link_takeover(b, {**offer(1), "pid":7, **change}, a, partial=partial)
        (a/"timing.jsonl").write_text('{"stop":"stopped"}\n', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "发送记录"):
            archive.link_takeover(b, dict(offer(2), pid=7), a)
        with closing(archive._open()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],0)

    def test_incomplete_marker_cannot_hide_an_unrelated_gap(self):
        a = self.new("a")
        uid = archive.link_takeover(a, dict(offer(5), pid=7), None)
        self.write(a, 5, done=True)
        archive.finalize(a)
        path = archive.resolve(uid)
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        rows[-1]["gaps"][0]["before_turn"] = 2
        bad = self.root / "broken.jsonl"
        bad.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "回合不连续"):
            export_battle.verify(bad, archive.battles()[0])

    def test_contiguous_turn_numbers_still_mark_manual_gap(self):
        a,b = map(self.new, "ab")
        self.write(a, 1)
        uid = archive.link_takeover(b, dict(offer(2), pid=7), a)
        self.write(b, 2, done=True)
        archive.finalize(b)
        info, dest = self.export(b, uid)
        self.assertTrue(info["incomplete"])
        with self.assertRaises(ValueError):
            train_local.collect(dest.parent)

    def test_partial_first_turn_without_prior_segment(self):
        a = self.new("a")
        with self.assertRaises(ValueError):
            archive.link_takeover(a, dict(offer(1), pid=7), None, partial=False)
        uid = archive.link_takeover(a, dict(offer(1), pid=7), None, partial=True)
        self.write(a, 1, done=True)
        archive.finalize(a)
        info, dest = self.export(a, uid)
        self.assertEqual(info["gaps"], [{"after_turn": None, "before_turn": 1}])
        with self.assertRaisesRegex(ValueError, "人工空窗"):
            train_local.collect(dest.parent)

    def waiting(self, folder, start, end):
        status = dict(stop="waiting_for_input", keys=0, last=None, spent=0,
                      remaining_budget=150, outcome=None)
        record = dict(action="drive", before=offer(start), after=offer(end), decision=status)
        timer = dict(stop=status["stop"], elapsed_ms=144.1, observe_ms=128.0,
                     ready_ms=20, menu_ms=20, skipped=[])
        (folder/"event.json").write_text(json.dumps(record), encoding="utf8")
        (folder/"timing.jsonl").write_text(json.dumps(timer)+"\n", encoding="utf8")
        return record, timer

    def test_verified_wait_during_second_takeover_records_no_action(self):
        a = self.new("a")
        uid = archive.link_takeover(a, dict(offer(2), pid=7), None)
        self.write(a, 2)
        archive.finalize(a)
        b = self.new("b")
        self.assertEqual(archive.link_takeover(b, dict(offer(4), pid=7), a), uid)
        self.waiting(b, 4, 5)
        c = self.new("c")
        self.assertEqual(archive.link_takeover(c, dict(offer(5), pid=7), b, partial=False), uid)
        self.write(c, 5, done=True)
        archive.finalize(c)
        info, dest = self.export(c, uid)
        self.assertEqual(info["gaps"], [{"after_turn": None, "before_turn": 2},
                                       {"after_turn": 2, "before_turn": 4},
                                       {"after_turn": 4, "before_turn": 5}])
        actions = [json.loads(r)["run"] for r in dest.read_bytes().splitlines()[:-1]]
        self.assertEqual(actions, [a.name, c.name])

    def test_empty_wait_needs_both_complete_receipts(self):
        a, b = map(self.new, "ab")
        event, timer = self.waiting(a, 1, 1)
        def attempt():
            return archive.link_takeover(b, dict(offer(2), pid=7), a)
        (a/"timing.jsonl").unlink()
        with self.assertRaises(ValueError):
            attempt()
        for records in ([], [timer, timer], [{"stop": "waiting_for_input"}],
                        [dict(timer, stop="stopped")], [dict(timer, seq=1, key="ok")],
                        [dict(timer, send_ms=1)], [dict(timer, elapsed_ms=-1)]):
            (a/"timing.jsonl").write_text("".join(json.dumps(r)+"\n" for r in records), encoding="utf8")
            with self.subTest(records=records), self.assertRaises(ValueError):
                attempt()
        self.waiting(a, 1, 1)
        for diff in (dict(last={"action":"accept"}), dict(spent=10), dict(keys=1), dict(keys=False),
                     dict(stop="no_decision"), dict(stop="no_focus")):
            altered = dict(event, decision={**event["decision"], **diff})
            (a/"event.json").write_text(json.dumps(altered), encoding="utf8")
            with self.subTest(diff=diff), self.assertRaises(ValueError):
                attempt()
        self.waiting(a, 1, 1)
        (a/"events.jsonl").write_text('{"decision":{"action":"accept"},"key":"ok"}\n', encoding="utf8")
        with self.assertRaises(ValueError):
            attempt()
        with closing(archive._open()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0], 0)
