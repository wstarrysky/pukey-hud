"""Passive advice for Desk. No key input, resume, STOP or archive writes."""

import json
import sqlite3
import sys
import threading
import time
from collections import Counter

from pukey import analysis, archive, feed, pilot, runtime
from tools import desk_challenge, fair99, road99, takeover
from tools.desk_engine import _bind


def _checkpoint(root, pid, s):
    """Borrow only verifiable public context from a paused challenge."""
    if s["level"] != 5:
        return {}, {}
    with _bind(fair99, ROOT=root):
        series = root / desk_challenge._series_for(root, s, pid)
    n = s["round"]
    batch = series / f"l5-{desk_challenge._attempt(series, n):02d}"
    path = batch / "reports" / f"real{n}a.json"
    if not path.is_file():
        return {}, {}
    init = json.loads(path.read_bytes())
    if (init.get("expected_pid"), init.get("expected_level"), init.get("expected_round")) != (pid, 5, n):
        return {}, {}
    profile = {k: init[k] for k in ("calm_rank", "blessing_rank", "bell_rank") if k in init}
    folder = max((batch / ".artifacts/battle").glob(f"real{n}[a-z]"), default=None)
    log = archive._read(folder) if folder else {}
    saved, status = log.get("after") or {}, log.get("decision") or {}
    if (saved.get("mode") != "fair" or "cheat" in saved or saved.get("lives") != s["lives"]
            or saved.get("turn", 9999) > s["turn"] or status.get("outcome")):
        return profile, {}
    remaining = status.get("remaining_budget")
    if type(remaining) is int and 0 <= remaining <= 2400:
        profile["budget"] = remaining
    if saved["turn"] != s["turn"]:
        return profile, {}
    try:
        # prepare_resume only computes a plan. No launch arguments or intent
        # to press keys can flow from this plan to the observer.
        req = road99.prepare_resume(batch, pid, n, s)[2]
    except (ValueError, OSError, KeyError, TypeError):
        return profile, {}
    fields = ("drinks", "forced", "reset_used", "stimulant_used", "takeover_transformed",
              "takeover_target", "takeover_paid", "takeover_second", "takeover_untracked_pick")
    return profile, {k: req[k] for k in fields if k in req}


def _target(s, pending, prior):
    """The user may have used a different card from the recommended one."""
    effect = s["targeting"]
    for choice in (pending, *(prior or {}).get("options", [])):
        if (not choice or pilot.TARGETS.get(choice.get("card")) != effect
                or choice.get("slot") not in range(3)):
            continue
        d = pilot._target(s, choice)
        if d and pilot.choose_key(s, d):
            if d["action"] == "target":
                d["title"] = f"{d['card']} · {'左中右'[d['slot']]}杯"
            return d
    if effect == pilot.TARGETS["查验"]:
        d = pilot._target(s, None)
        if d:
            d["title"] = f"查验 · {'左中右'[d['slot']]}杯"
        return d
    return None


class Advisor:
    """Cache public facts within one game, seat and turn. Ignore cursor-only motion."""

    def __init__(self, root, card):
        self.root = root
        self.card = card
        self.battle = self.turn = self.signature = None
        self.previous = self.frame = None

    def _begin(self, pid, s, battle):
        initial = {}
        if self.battle != battle or self.turn is None or s["turn"] < self.turn:
            self.battle = battle
            try:
                profile, initial = _checkpoint(self.root, pid, s)
            except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                # A missing or changing archive must not block fresh advice.
                profile = {}
            self.budget = profile.pop("budget", 2400 if s["level"] == 5 else 0)
            self.settings = {**self.card["params"], **profile, "observer": True,
                             "goal": "advance" if s["level"] == 5 else "standard"}
        self.turn = s["turn"]
        self.previous = self.frame = None
        self.deck = list(initial.get("drinks", []))
        self.transformed = list(initial.get("takeover_transformed", []))
        self.forced = initial.get("forced")
        self.pending = initial.get("takeover_target")
        self.second = initial.get("takeover_second")
        self.paid = initial.get("takeover_paid", False)
        self.flags = {k: initial.get(k, False) for k in
                      ("reset_used", "stimulant_used", "takeover_untracked_pick")}

    def _changes(self, s, phase):
        prev = self.previous
        if phase == "PlayDrinkToBoard":
            self.deck = list(s["deck"])
            self.transformed = []
            self.forced = self.second = self.pending = None
        if prev is not None:
            cost = prev.get("reroll_cost")
            if (phase in ("PlayDrinkToBoard", "SuggestChangeRules") and s["phases"] == prev["phases"]
                    and cost and s["coins"] == prev["coins"] - cost):
                self.budget = max(0, self.budget - cost)
                self.paid = True
        if phase not in ("SelectTrickCard", "SelectGlassPlayer") or len(s["cups"]) != 3:
            return
        if prev is not None and prev["phases"][0] in ("PlayDrinkToBoard", "SelectTrickCard"):
            removed = takeover._removed(prev["hand"], s["hand"])
            if removed is None:
                self.flags["reset_used"] = True
            else:
                self.flags["reset_used"] |= 10 in removed
                self.flags["stimulant_used"] |= 7 in removed
                forced = [pilot.CARDS[i] for i in removed if i in (2, 5, 9)]
                if phase == "SelectGlassPlayer" and len(forced) == 1:
                    self.forced = forced[0]
            if (len(prev["cups"]) == 3 and prev["phases"] == ["SelectTrickCard"]
                    and (prev.get("targeting") == pilot.TARGETS["天堂地狱"] or 8 in (removed or []))):
                for i, c in enumerate(s["cups"]):
                    if (self.deck and c["known"] and c["alcohol"] in (-3, 9)
                            and c["alcohol"] != prev["cups"][i]["alcohol"]):
                        self.deck = pilot._transform(prev, self.deck, i, c["alcohol"], self.transformed)
        if phase == "SelectGlassPlayer" and not prev and not self.forced and not self.deck:
            self.flags["takeover_untracked_pick"] = True
        visible = [c["alcohol"] for i, c in enumerate(s["cups"]) if c["known"] and i not in self.transformed]
        if all(c["known"] for c in s["cups"]):
            self.deck = sorted(c["alcohol"] for c in s["cups"])
            self.transformed = []
        elif (Counter(visible) - Counter(self.deck)
              or any(not s["cups"][i]["known"] for i in self.transformed)):
            self.deck = []
            self.transformed = []

    def describe(self, pid, s):
        if s.get("mode") != "fair" or "cheat" in s:
            raise ValueError("只读建议只使用公开局面")
        battle = (pid, s["level"], s["round"], s["lives"])
        if not pilot._memory_ready(s) or s["level"] not in range(1, 6) or s["turn"] < 1:
            self.signature = None
            # The game can briefly expose no phase between an offer and the
            # hand. Suppress the recommendation but retain the same-turn menu.
            if s["player_bust"] or s["opponent_bust"] or self.battle != battle:
                self.battle = None
            return {"idle": "等待进入对局" if not s["phases"] else "等待下一次决策"}
        phase = s["phases"][0]
        signature = (pid, takeover._unfocused(s))
        if signature == self.signature:
            return None
        if self.battle != battle or self.turn != s["turn"]:
            self._begin(pid, s, battle)
        self._changes(s, phase)
        view = pilot._view(s, self.transformed, self.forced)
        view.update(self.settings, **self.flags)
        if not self.deck:
            view["partial_table"] = True
        frame = analysis.report(view, self.deck, budget=self.budget, paid=self.paid)
        if s.get("targeting"):
            d = _target(s, self.pending, self.frame)
            if d:
                self.pending = d
                frame.update(decision=d, options=[{**analysis._unknown(d["action"], d["title"]), **d}])
        else:
            self.pending = None
        if self.second and phase == "SelectGlassPlayer":
            frame["decision"] = pilot.second_cup(s, self.second, frame)
        self.signature, self.previous, self.frame = signature, s, frame
        if not frame.get("decision"):
            return {"idle": "等待目标或更多公开信息"}
        frame.update(source="live", observer=True, strategy_id=self.card["id"])
        hud = dict(round=s["round"], turn=s["turn"], message=frame["decision"]["title"],
                   **desk_challenge.hud_fields(frame))
        return {"pid": pid, "frame": frame, "hud": hud}


def _publish(data):
    # Only the disposable panel ring. Never write to decision.json, progress,
    # the training set, the action log or the driver's stop marker.
    frame = data.get("frame")
    if frame is None:
        frame = dict(source="live", observer=True, state={"phase": "wait"},
                     observation_message=data["idle"], decision=None, options=[], factors=[], assumptions=[])
    try:
        feed.emit(frame)
    except (OSError, sqlite3.Error):
        pass  # A locked panel must not disable native advice.


def watch(root, card, stop, send):
    game = advisor = current = None
    last_sent = 0
    try:
        while not stop.is_set():
            delay = .12
            try:
                if game is None:
                    game = runtime.Runtime(allow_minimized=True)
                    advisor = Advisor(root, card)
                snapshot = pilot._read(game)
                new = advisor.describe(game.pid, snapshot)
                if not snapshot["phases"]:
                    delay = .5
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
                if game is not None:
                    game.close()
                    game = None
                    delay = .45
                else:
                    delay = 1.5
                reason = "等待游戏启动或进入对局"
                if "版本" in str(exc):
                    reason = "游戏版本未通过核验"
                new = {"idle": reason}
            if stop.is_set():
                break
            if new and (not new.get("idle") or new != current):
                current = new
                send({"ok": True, **current})
                last_sent = time.monotonic()
                _publish(current)
            elif current and time.monotonic() - last_sent >= 1:
                ping = current if "idle" in current else {"pid": current["pid"], "heartbeat": True}
                send({"ok": True, **ping})
                last_sent = time.monotonic()
            stop.wait(delay)
    finally:
        if game is not None:
            game.close()


def serve(root, card):
    stop = threading.Event()

    def disconnected():
        try:
            sys.stdin.buffer.read(1)
        finally:
            stop.set()

    def send(message):
        data = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        sys.stdout.buffer.write(data.encode("utf8") + b"\n")
        sys.stdout.buffer.flush()

    threading.Thread(target=disconnected, daemon=True).start()
    with _bind(feed, PATH=root / ".local/panel.sqlite"):
        watch(root, card, stop, send)
