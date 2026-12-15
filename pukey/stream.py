"""One JSON line per request and per response. No game input without --execute."""

import json
import sys
from contextlib import ExitStack

from .model import State
from .strategy import analyze


class Session:
    def __init__(self, execute=False):
        self.execute = execute
        self.game = None
        self.turn = None
        self.deck = []
        self.sent = set()
        self.observer = None

    def close(self):
        if self.game:
            self.game.close()
            self.game = None

    def observe(self):
        from .runtime import Runtime

        if self.game is None:
            self.game = Runtime()
        try:
            s = self.game.snapshot()
        except (OSError, ValueError):
            self.close()
            self.turn = None
            raise
        turn = (self.game.pid, s["level"], s["round"], s["turn"])
        if turn != self.turn:
            self.deck = []
            self.turn = turn
        if len(s["deck"]) == 3:
            self.deck = s["deck"]
        return s

    def describe(self, observation, req):
        from .analysis import report
        from .combo import policy_fields

        menu = self.deck or req.get("drinks", [])
        policy = {}
        if req.get("follow_strategy"):
            from .strategy_pack import active_policy

            version, policy = active_policy()
        context = {k: req[k] for k in ("goal", "calm_rank", "blessing_rank", "bell_rank") if k in req}
        frame = report({**observation, **policy, **policy_fields(req), **context,
                        "stimulant_used": req.get("stimulant_used", False)}, menu, budget=req.get("budget", 0))
        if req.get("follow_strategy"):
            frame["strategy_id"] = version
        if req.get("record") or req.get("publish"):
            from .archive import Observer

            if self.observer is None:
                self.observer = Observer()
            self.observer.capture(observation, menu, frame)
        if req.get("publish"):
            from .feed import emit

            emit(frame)
        return frame

    def dispatch(self, req):
        if not isinstance(req, dict) or req.get("mode", "fair") != "fair" or "cheat" in req:
            raise ValueError("需要常规模式 JSON 对象")
        op = req.get("op")
        if op == "analyze":
            return analyze(State.parse(req.get("state")), req.get("policy", "safe"))
        if op == "decide":
            from .analysis import explain

            return explain(req["state"], depth=req.get("depth"))["decision"]
        if op == "explain":
            from .analysis import explain

            return explain(req["state"], depth=req.get("depth"))
        if op == "live":
            return self.observe()
        if op == "next":
            return self.describe(self.observe(), req)
        if op == "key":
            from .desktop import KEYS, send_key
            from .pilot import STOP

            key = req.get("key")
            uid = req.get("id")
            if not self.execute or not isinstance(uid, str) or not uid or uid in self.sent:
                raise ValueError("发送按键需要 --execute 和本会话未使用的字符串 id")
            if key not in KEYS or STOP.exists():
                raise ValueError("未知按键或 STOP 已存在")
            s = self.observe()
            if (
                s["player_bust"]
                or s["opponent_bust"]
                or len(s["phases"]) != 1
                or s["phases"] != [req.get("phase")]
                or s["turn"] != req.get("turn")
                or s["phases"][0]
                not in (
                    "SelectGlassPlayer",
                    "SelectTrickCard",
                    "SuggestChangeRules",
                    "PlayDrinkToBoard",
                    "DrawCard",
                )
            ):
                raise ValueError("当前阶段或回合与请求不一致，已取消输入")
            self.sent.add(uid)
            send_key(key, expected_pid=self.game.pid)
            return {"sent": key, "turn": s["turn"], "phase": s["phases"][0]}
        raise ValueError("未知 op")


def stream(execute=False):
    with ExitStack() as stack:
        session = Session(execute)
        stack.callback(session.close)
        publishing = False
        for line in sys.stdin.buffer:
            tag = None
            try:
                req = json.loads(line.decode("utf-8-sig"))
                if isinstance(req, dict):
                    tag = req.get("id")
                if (
                    not publishing
                    and isinstance(req, dict)
                    and req.get("op") == "next"
                    and req.get("publish")
                ):
                    from .feed import publisher

                    stack.enter_context(publisher())
                    publishing = True
                data = session.dispatch(req)
                response = {"id": tag, "data": data}
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
                OSError,
                RuntimeError,
                ImportError,
                OverflowError,
            ) as exc:
                response = {"id": tag, "error": str(exc)}
            print(json.dumps(response, ensure_ascii=False), flush=True)
    raise SystemExit(0)
