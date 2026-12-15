"""Local fair replays, independent of the panel's rolling event feed."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / ".local" / "battles"
SAMPLES = {
    "2": PROJECT / "examples" / "fair-battle-2.json",
    "1": PROJECT / "examples" / "fair-battle.json",
}


def _open():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "index.sqlite")
    db.execute("CREATE TABLE IF NOT EXISTS runs(folder TEXT PRIMARY KEY, battle TEXT NOT NULL)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS completed("
        "battle TEXT PRIMARY KEY, level INTEGER, round INTEGER, outcome TEXT)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS takeovers("
               "battle TEXT PRIMARY KEY, pid INTEGER, gaps TEXT NOT NULL)")
    return db


def battles() -> list[dict]:
    """List saved replays. The legacy 'completed' index also holds resumable snapshots."""
    with closing(_open()) as db:
        results = [
            {
                "id": uid,
                "label": f"第 {number + 2} 场 · {level}-{round_no}" + (" · 含人工空窗" if partial else ""),
                **({"incomplete": True} if partial else {}),
                "level": level,
                "round": round_no,
                "outcome": outcome,
            }
            for number, uid, level, round_no, outcome, partial in db.execute(
                "SELECT c.rowid,c.*,t.gaps!='[]' FROM completed c "
                "LEFT JOIN takeovers t ON t.battle=c.battle ORDER BY c.rowid DESC"
            )
            if (ROOT / f"{uid}.jsonl").is_file()
        ]
    return results + [
        {"id": "2", "label": "第二战", "level": 3, "round": 5, "outcome": "win"},
        {"id": "1", "label": "首战", "level": 3, "round": 4, "outcome": "win"},
    ]


def resolve(battle_id: str) -> Path:
    if isinstance(battle_id, str):
        if battle_id in SAMPLES:
            return SAMPLES[battle_id]
        if re.fullmatch("[0-9a-f]{32}", battle_id):
            with closing(_open()) as db:
                known = db.execute(
                    "SELECT 1 FROM completed WHERE battle=?", (battle_id,)
                ).fetchone()
            file = ROOT / f"{battle_id}.jsonl"
            if known and file.is_file() and file.resolve().parent == ROOT.resolve():
                return file
    raise ValueError("找不到这场对局")


def _read(folder):
    try:
        data = json.loads((folder / "event.json").read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _events(folder):
    path = folder / "events.jsonl"
    if path.is_file():
        with path.open(encoding="utf-8-sig") as rows:
            for line in rows:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue  # An interrupted write may leave a partial final line.
                if isinstance(event, dict):
                    yield event


def _draw_to_rules(log, before):
    """Verify a fresh rule quote against a transient, overlapping challenge frame."""
    last = log.get("after") or {}
    entry = log.get("before") or {}
    if (entry.get("level") != 5 or entry.get("round") != before.get("round")
            or last.get("level") != 1 or last.get("phases") != ["DrawCard", "SuggestChangeRules"]
            or last.get("suggestion") is not None or last.get("reroll_cost") is not None
            or before.get("mode") != "fair" or "cheat" in before
            or before.get("level") != 5 or before.get("phases") != ["SuggestChangeRules"]
            or before.get("focus") not in ("NavButtonLeft", "NavButtonRight")
            or not before.get("suggestion") or type(before.get("reroll_cost")) is not int
            or before["reroll_cost"] < 0
            or before.get("coin") or before.get("targeting") or before.get("discard")
            or before.get("player_bust") or before.get("opponent_bust")):
        return False
    fields = ("level", "phases", "focus", "suggestion", "partner", "reroll_cost")
    return before == {**last, **{k: before.get(k) for k in fields}}


def _continues(folder, before):
    log = _read(folder)
    if (log.get("decision") or {}).get("stop") == "round_changed":
        return _draw_to_rules(log, before)
    if (log.get("decision") or {}).get("stop") == "settlement":
        return False
    last = log.get("after")
    if not last:
        # Crash before writing event.json. Recover from the last logged input.
        for event in _events(folder):
            last = event.get("before")
    if (
        not last
        or last.get("mode") != "fair"
        or last.get("player_bust")
        or last.get("opponent_bust")
    ):
        return False
    if any(before.get(k) != last.get(k) for k in ("level", "round", "lives")):
        return False
    if (
        before["turn"] == 1
        and before.get("phases") == ["PlayDrinkToBoard"]
        and (
            last.get("phases") != before["phases"]
            or any(last.get(k) != before.get(k) for k in ("player", "opponent", "coins"))
        )
    ):
        return False
    return last["turn"] <= before["turn"] <= last["turn"] + 1


def session_id(folder: Path, before: dict) -> str:
    """Register one drive/auto invocation, linking only to the previous open game."""
    if before.get("mode") != "fair" or "cheat" in before:
        raise ValueError("只能归档常规对局")
    folder = folder.resolve()
    with closing(_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        known = db.execute("SELECT battle FROM runs WHERE folder=?", (str(folder),)).fetchone()
        if known:
            return known[0]
        # A rejected resume can register its folder before the first input.
        # Don't let an empty attempt sever the previous open replay.
        previous = next((
            row for row in db.execute("SELECT folder,battle FROM runs ORDER BY rowid DESC")
            if (Path(row[0]) / "event.json").exists() or (Path(row[0]) / "events.jsonl").exists()
        ), None)
        uid = uuid4().hex
        if previous:
            last, old_id = Path(previous[0]), previous[1]
            done = db.execute(
                "SELECT 1 FROM completed WHERE battle=? AND outcome!='paused'", (old_id,)
            ).fetchone()
            if not done and last.parent == folder.parent and _continues(last, before):
                uid = old_id
        db.execute("INSERT INTO runs VALUES (?,?)", (str(folder), uid))
        return uid


def _takeover_segment(folder, pid, location, following):
    """Read a closed local segment strictly, including receipts for logged key intents."""
    def read_rows(name):
        file = folder / name
        if not file.exists():
            return []
        if file.resolve().parent != folder:
            raise ValueError("接管记录路径不匹配")
        return [json.loads(line) for line in file.read_text(encoding="utf-8-sig").splitlines()]

    if (folder / "event.json").resolve().parent != folder:
        raise ValueError("接管停止记录路径不匹配")
    log = _read(folder)
    status = log.get("decision") or {}
    rows = read_rows("events.jsonl")
    if (log.get("action") not in ("drive", "auto")
            or status.get("stop") not in ("stopped", "limit", "waiting_for_input", "no_decision",
                                          "certain_loss", "risk_review", "no_focus", "round_changed")
            or type(status.get("keys")) is not int or status["keys"] != len(rows)
            or status.get("last") != (rows[-1]["decision"] if rows else None)
            or (not rows and status["stop"] not in ("stopped", "waiting_for_input"))):
        raise ValueError("接管历史缺少可信的停止记录")
    times = read_rows("timing.jsonl")
    empty_wait = not rows and status["stop"] == "waiting_for_input"
    if empty_wait:
        # A changed checkpoint can stop drive before its first key. Require the
        # terminal timer as independent evidence, never infer silence from a missing file.
        timer = times[0] if len(times) == 1 and isinstance(times[0], dict) else {}
        if ("last" not in status or type(status.get("spent")) is not int or status["spent"] != 0
                or timer.get("stop") != "waiting_for_input"
                or set(timer) - {"stop", "utc", "elapsed_ms", "observe_ms", "ready_ms", "menu_ms", "skipped"}
                or not isinstance(timer.get("skipped"), list)
                or any(type(timer.get(k)) not in (int, float) or not 0 <= timer[k] < float("inf")
                       for k in ("elapsed_ms", "observe_ms"))):
            raise ValueError("零按键等待缺少完整的停止回执")
    if (folder / "timing.jsonl").exists():
        if len(times) != len(rows) + 1 or times[-1].get("stop") != status["stop"]:
            raise ValueError("接管历史缺少发送记录")
    for seq, row in enumerate(rows, 1):
        if (row.get("seq") != seq or row.get("run") != folder.name or "cheat" in row
                or type(row.get("pid")) is not int or row["pid"] <= 0
                or (pid is not None and row["pid"] != pid)):
            raise ValueError("接管历史进程或操作顺序不一致")
        pid = row["pid"]
        if times:
            sent = times[seq-1]
            if (sent.get("seq") != seq or sent.get("turn") != row["before"]["turn"]
                    or sent.get("key") != row["key"] or sent.get("action") != row["decision"]["action"]
                    or type(sent.get("send_ms")) not in (int, float)):
                raise ValueError("接管历史无法核对按键发送记录")
    start, end = log.get("before"), log.get("after")
    if status["stop"] == "round_changed":
        if not _draw_to_rules(log, following):
            raise ValueError("无法核实跨阶段的规则报价")
        end = following
    states = [start, *(e["before"] for e in rows), end]
    for s in states:
        if (not isinstance(s, dict) or "cheat" in s or s.get("mode") != "fair"
                or s.get("player_bust") or s.get("opponent_bust")
                or type(s.get("turn")) is not int or s["turn"] < 1
                or tuple(s.get(k) for k in ("level", "round", "lives")) != location):
            raise ValueError("接管历史对局或生命不一致")
    if any(b["turn"]-a["turn"] not in (0, 1) for a, b in zip(states, states[1:])):
        raise ValueError("历史段内回合不连续")
    return start, end, pid, empty_wait


def link_takeover(folder: Path, before: dict, previous: Path | None, *, partial=True) -> str:
    """Link verified local copies in suffix order. Do not edit original paused archives."""
    folder = folder.resolve(strict=True)
    location = tuple(before.get(k) for k in ("level", "round", "lives"))
    level, number, lives = location
    pid = before.get("pid")
    if (type(partial) is not bool or before.get("mode") != "fair" or "cheat" in before
            or any(type(v) is not int for v in location) or lives < 0
            or type(before.get("turn")) is not int or before["turn"] < 1
            or before.get("player_bust") or before.get("opponent_bust")
            or (pid is not None and (type(pid) is not int or pid <= 0))
            or not re.fullmatch(f"real{number}[a-z]", folder.name) or any(folder.iterdir())):
        raise ValueError("接管目录或局面无效")
    prefix = f"real{number}"
    prior = [folder.with_name(prefix+chr(i)) for i in range(ord("a"), ord(folder.name[-1]))]
    if (previous is None and (prior or not partial)
            or previous is not None and (not prior or previous.resolve(strict=True) != prior[-1])
            or any(p.resolve() != p or not p.is_dir() for p in prior)
            or any(p.name > folder.name for p in folder.parent.glob(prefix+"[a-z]"))):
        raise ValueError("接管缺少连续的本地分段")

    def stable(s):
        return {k: v for k, v in s.items() if k not in ("pid", "focus", "cursor", "cups")} | {
            "cups": [{k: v for k, v in c.items() if k != "focus"} for c in s.get("cups", [])]
        }

    with closing(_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM runs WHERE folder=?", (str(folder),)).fetchone():
            raise ValueError("接管目录已登记")
        uid, gaps, last = None, [], None
        for i, path in enumerate(prior):
            existing = db.execute(
                "SELECT r.battle,c.outcome,c.level,c.round,t.pid,t.gaps FROM runs r "
                "LEFT JOIN completed c ON c.battle=r.battle LEFT JOIN takeovers t ON t.battle=r.battle "
                "WHERE r.folder=?", (str(path),)
            ).fetchone()
            if existing:
                old, outcome, stage, seat, old_pid, old_gaps = existing
                if outcome is not None and (outcome != "paused" or (stage, seat) != (level, number)):
                    raise ValueError("不能合并已结算或其他关卡的记录")
                if old_gaps is not None:
                    if (pid and old_pid and old_pid != pid) or (uid and uid != old):
                        raise ValueError("已有接管会话不匹配")
                    uid, pid = old, old_pid or pid
                    for gap in json.loads(old_gaps):
                        if gap not in gaps:
                            gaps.append(gap)
            following = (_read(prior[i+1]).get("before") if i+1 < len(prior)
                         else {k: v for k, v in before.items() if k != "pid"})
            start, end, pid, empty_wait = _takeover_segment(path, pid, location, following)
            if last and start["turn"] < last["turn"]:
                raise ValueError("历史段之间发生回合倒退")
            if (not last and start["turn"] > 1) or (last and stable(last) != stable(start)):
                gap = {"after_turn": last["turn"] if last else None, "before_turn": start["turn"]}
                if gap not in gaps:
                    gaps.append(gap)
            if empty_wait and stable(start) != stable(end):
                gap = {"after_turn": start["turn"], "before_turn": end["turn"]}
                if gap not in gaps:
                    gaps.append(gap)
            last = end
        if last and before["turn"] < last["turn"]:
            raise ValueError("接管回合已倒退")
        if not partial and (not last or stable(last) != stable(before)):
            raise ValueError("连续接管前后局面不一致")
        if partial:
            gaps.append({"after_turn": last["turn"] if last else None, "before_turn": before["turn"]})
        uid = uid or uuid4().hex
        db.execute("INSERT INTO takeovers VALUES (?,?,?) ON CONFLICT(battle) "
                   "DO UPDATE SET gaps=excluded.gaps", (uid, pid, json.dumps(gaps)))
        for path in [*prior, folder]:
            db.execute("INSERT INTO runs VALUES (?,?) ON CONFLICT(folder) "
                       "DO UPDATE SET battle=excluded.battle", (str(path), uid))
    return uid


def _public(s, level, round_no):
    if not isinstance(s, dict) or s.get("mode") != "fair" or "cheat" in s:
        return None
    if (s.get("level"), s.get("round")) != (level, round_no):
        return None
    if any(c.get("known") is not True and c.get("alcohol") is not None for c in s.get("cups", [])):
        return None
    allowed = (
        "mode level round turn player player_max opponent opponent_max player_bust opponent_bust "
        "lives coins rules gauge phases targeting focus reroll_cost deck hand marked discard "
        "suggestion partner"
    )
    public = {k: s[k] for k in allowed.split() if k in s}
    public["cups"] = [
        {"known": True, "alcohol": c["alcohol"], "multiplier": c.get("multiplier")}
        if c.get("known") is True
        else {"known": False, "alcohol": None}
        for c in s.get("cups", [])
    ]
    return public


def _confirmed(folders, level, round_no):
    for folder in folders:
        for row in _events(folder):
            if row.get("key") != "ok" or row.get("mode", "fair") != "fair" or "cheat" in row:
                continue
            before = _public(row.get("before"), level, round_no)
            decision = row.get("decision")
            if before and isinstance(decision, dict) and decision.get("action"):
                yield {
                    **{
                        k: row[k]
                        for k in (
                            "drinks", "budget", "paid", "forced", "transformed", "policy",
                            "partial_table", "takeover_untracked_pick",
                            "goal", "kiss_used", "calm_rank", "blessing_rank", "bell_rank",
                            "seq", "run", "utc", "elapsed", "strategy_id", "engine_id", "reset_used", "stimulant_used",
                        )
                        if k in row
                    },
                    "before": before,
                    "decision": {
                        k: decision[k]
                        for k in ("action", "title", "index", "slot", "slots", "card", "pair_step")
                        if k in decision
                    },
                    "key": "ok",
                }


def finalize(folder: Path, *, paused=False) -> str | None:
    """Save settlement or an explicit pause, reusing the same replay on resume."""
    folder = folder.resolve()
    log = _read(folder)
    end, decision = log.get("after"), log.get("decision") or {}
    stop = decision.get("stop")
    if (
        not end
        or not log.get("before")
        or stop not in ("settlement", "stopped", "limit", "certain_loss")
    ):
        return None
    if stop == "limit" and not paused:
        return None
    level, round_no = log["before"]["level"], log["before"]["round"]
    after = _public(end, level, round_no)
    if not after or log["before"].get("mode") != "fair":
        return None
    paused = stop != "settlement"
    outcome = "paused" if paused else decision.get("outcome") or "unknown"
    with closing(_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        run = db.execute("SELECT battle FROM runs WHERE folder=?", (str(folder),)).fetchone()
        if not run:
            return None
        uid = run[0]
        if db.execute(
            "SELECT 1 FROM completed WHERE battle=? AND outcome!='paused'", (uid,)
        ).fetchone():
            return uid
        folders = [
            Path(row[0])
            for row in db.execute("SELECT folder FROM runs WHERE battle=? ORDER BY rowid", (uid,))
        ]
        takeover = db.execute("SELECT gaps FROM takeovers WHERE battle=?", (uid,)).fetchone()
        gaps = json.loads(takeover[0]) if takeover else []
        if takeover:
            # A copied segment a can have a later rowid than an already indexed b.
            folders.sort(key=lambda item: item.name)
        if not folders or folders[-1] != folder:
            return None
        rows = list(_confirmed(folders, level, round_no))
        if not rows and stop != "certain_loss" and not gaps:
            return None
        if paused:
            snapshot = {
                "before": after,
                "stop": "paused",
                "drinks": decision.get("drinks", []),
                "budget": decision.get("remaining_budget"),
                "policy": decision.get("policy", {}),
            }
            if stop == "certain_loss":
                snapshot.update(
                    pause_reason=decision.get("reason"),
                    forced=decision.get("forced"),
                    transformed=decision.get("transformed", []),
                )
            rows.append(snapshot)
        else:
            rows.append({"before": after, "stop": "settlement", "outcome": outcome})
        if gaps:
            rows[-1].update(incomplete=True, gaps=gaps)
        _store(db, uid, level, round_no, outcome, rows)
    return uid


def _store(db, uid, level, round_no, outcome, rows):
    tmp = ROOT / f"{uid}.tmp"
    try:
        with tmp.open("w", encoding="utf8") as file:
            for row in rows:
                file.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        tmp.replace(ROOT / f"{uid}.jsonl")
    finally:
        tmp.unlink(missing_ok=True)
    db.execute(
        "INSERT INTO completed VALUES (?,?,?,?) ON CONFLICT(battle) DO UPDATE SET outcome=excluded.outcome",
        (uid, level, round_no, outcome),
    )


class Observer:
    """Record read-only panel snapshots separately from actual confirmed inputs."""

    def __init__(self):
        self.match = None
        self.rows = []
        self.last_turn = 0
        self.start_index = 0

    def capture(self, snapshot, menu, frame):
        level, number = current = snapshot["level"], snapshot["round"]
        turn = snapshot["turn"]
        phase = frame["state"]["phase"]
        if current != self.match or turn < self.last_turn:
            self.rows = []
            self.match = current
        self.last_turn = turn
        if phase not in ("offer", "play", "pick", "rules", "discard", "settlement"):
            return
        public = _public(snapshot, level, number)
        if not public:
            return
        public.pop("focus", None)
        if phase != "settlement":
            if not frame.get("decision"):
                return
            if not self.rows:
                with closing(_open()) as db:
                    self.start_index = db.execute(
                        "SELECT coalesce(max(rowid),0) FROM completed"
                    ).fetchone()[0]
            row = {
                "before": public,
                "drinks": menu,
                "budget": frame["state"].get("budget"),
                "observed": True,
            }
            if not self.rows or row != self.rows[-1]:
                self.rows.append(row)
            return
        if not self.rows or not (snapshot["player_bust"] or snapshot["opponent_bust"]):
            return
        # Do not publish a transient hit before both drink results are settled.
        if not any(p.startswith(("Bust", "GameOver", "Ending")) for p in snapshot["phases"]):
            return
        outcome = (
            ("draw" if snapshot["opponent_bust"] else "loss") if snapshot["player_bust"] else "win"
        )
        rows, self.rows = self.rows, []
        with closing(_open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute(
                "SELECT battle FROM completed WHERE rowid>? AND level=? AND round=? AND outcome!='paused' ORDER BY rowid DESC LIMIT 1",
                (self.start_index, level, number),
            ).fetchone()
            if saved:
                uid = saved[0]
            else:
                # The active driver archives the full trajectory on settlement.
                # An observing panel must not replace that trajectory with samples.
                running = db.execute(
                    "SELECT folder FROM runs WHERE battle NOT IN (SELECT battle FROM completed WHERE outcome!='paused') ORDER BY rowid DESC LIMIT 1"
                ).fetchone()
                if running:
                    folder = Path(running[0])
                    if not (folder / "event.json").exists():
                        first = next(_events(folder), {}).get("before", {})
                        if (first.get("level"), first.get("round")) == current:
                            return
                uid = uuid4().hex
                rows.append({"before": public, "stop": "settlement", "outcome": outcome})
                _store(db, uid, level, number, outcome, rows)
        frame.update(stop="settlement", outcome=outcome, battle_id=uid)
