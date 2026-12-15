"""Offline pilot timing. Each run has its own monotonic clock.

python -m tools.action_timing .artifacts/battle/real5a .artifacts/battle/real5b --output report.json
"""

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

from pukey.archive import _read

PRE = (
    "observe_ms",
    "ready_ms",
    "after_ready_ms",
    "menu_ms",
    "after_menu_ms",
    "memory_ready_ms",
    "input_guard_ms",
    "after_memory_ms",
    "decide_ms",
    "check_ms",
    "log_ms",
    "retry_observe_ms",
    "retry_decide_ms",
    "focus_wait_ms",
    "desktop_busy_ms",
)
POST = ("send_ms", "publish_ms")


def _rows(path):
    # An active pilot can be part way through its last append. A damaged
    # interior record must not silently shift the seq used for a timing join.
    with path.open("rb") as source:
        for i, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"):
                    return
                raise ValueError(f"{path.name} 第 {i} 行损坏") from None
            if not isinstance(row, dict):
                raise TypeError(f"{path.name} 第 {i} 行不是记录")
            yield row


def _ms(n):
    if n is None:
        return None
    if type(n) not in (float, int) or not math.isfinite(n) or n < 0:
        raise ValueError("计时必须为有限非负数")
    return round(n, 3)


def segment(folder):
    """Project public fields only. A pending intent has no confirmed send time."""
    folder = Path(folder)
    times, end = {}, {}
    timing = folder / "timing.jsonl"
    if timing.is_file():
        for t in _rows(timing):
            if "stop" in t:
                end = {
                    k: t.get(k)
                    for k in ("stop", "utc", "elapsed_ms", "observe_ms", "ready_ms")
                }
                continue
            seq = t["seq"]
            if seq in times:
                raise ValueError(f"{folder.name} 重复计时序号 {seq}")
            times[seq] = t
    if not end:
        end = {"stop": (_read(folder).get("decision") or {}).get("stop")}

    steps = []
    events = folder / "events.jsonl"
    if not events.exists() and not times and end.get("stop"):
        return {"run": folder.name, "end": end, "steps": steps}
    if not events.exists() and not times and not end.get("stop") and folder.is_dir():
        return {
            "run": folder.name,
            "end": {"stop": "no_input_recorded"},
            "steps": steps,
        }
    for i, event in enumerate(_rows(events), 1):
        s, d = event["before"], event["decision"]
        if s.get("mode", "fair") != "fair" or "cheat" in s or "cheat" in event:
            raise ValueError("只支持常规对局")
        seq = event.get("seq", i)
        if type(seq) is not int or seq < 1 or (steps and seq <= steps[-1]["seq"]):
            raise ValueError(f"{folder.name} 第 {i} 行操作序号异常")
        t = times.get(seq)
        phase = event.get("state", {}).get("phase") or "+".join(s.get("phases", []))
        row = {
            "seq": seq,
            "turn": s["turn"],
            "phase": phase,
            "action": d["action"],
            "title": d["title"],
            "key": event["key"],
            "card": d.get("card"),
            "slot": d.get("slot"),
            "pair_step": d.get("pair_step"),
            "probe": bool(event.get("probe")),
            "retry": event.get("retry", 0),
        }
        if d["action"] == "pick" and "slots" in d:
            row["pair_step"] = d.get("pair_step") or 1
        if t is not None:
            if any(t[k] != row[k] for k in ("turn", "phase", "action", "key")):
                raise ValueError(f"{folder.name} 第 {seq} 条计时与操作不符")
            row.update(
                clock="send",
                elapsed_ms=_ms(t["elapsed_ms"]),
                utc=t.get("utc"),
                reason=t.get("reason"),
                input_status=t.get("input_status"),
                plan_reused=t.get("plan_reused"),
                pacing=t.get("pacing"),
                fast_hand=t.get("fast_hand"),
                fast_hand_fallback=t.get("fast_hand_fallback"),
                nav_guard_ms=_ms(t.get("nav_guard_ms")),
                observe_start_ms=_ms(t.get("observe_start_ms")),
            )
            row.update({k: _ms(t.get(k)) for k in PRE + POST})
            if row["memory_ready_ms"] is not None and row["observe_ms"] is not None:
                row["after_memory_ms"] = _ms(row["observe_ms"] - row["memory_ready_ms"])
            if row["menu_ms"] is not None and row["observe_ms"] is not None:
                row["after_menu_ms"] = _ms(row["observe_ms"] - row["menu_ms"])
            if "strategy_id" in t:
                row["strategy_id"] = t["strategy_id"]
            if "engine_id" in t:
                row["engine_id"] = t["engine_id"]
            # The focus might only be available on a later planning cycle.
            row["first_receipt_ms"] = _first_receipt(t)
            if "skipped" in t:
                skipped = t["skipped"]
                row["skipped_cycles"] = len(skipped)
                for name, field in (
                    ("retry_observe_ms", "observe_ms"),
                    ("retry_decide_ms", "decide_ms"),
                    ("desktop_busy_ms", "idle_ms"),
                ):
                    row[name] = round(sum(_ms(c.get(field, 0)) for c in skipped), 3)
                if type(row["plan_reused"]) is bool:
                    row["focus_wait_ms"] = round(sum(_ms(c.get("focus_wait_ms", 0)) for c in skipped), 3)
            if row["ready_ms"] is not None and row["observe_ms"] is not None:
                row["after_ready_ms"] = _ms(row["observe_ms"] - row["ready_ms"])
        else:
            legacy = "seq" not in event and "elapsed" in event
            row.update(
                clock="legacy" if legacy else "pending",
                utc=event.get("utc"),
                elapsed_ms=_ms(event["elapsed"] * 1000) if legacy else None,
            )
            if not legacy and "elapsed" in event:
                row["intent_ms"] = _ms(event["elapsed"] * 1000)
        row["gap_ms"] = None
        if steps and row["elapsed_ms"] is not None:
            p = steps[-1]
            if p["seq"] + 1 == seq and p["clock"] == row["clock"]:
                row["gap_ms"] = _ms(row["elapsed_ms"] - p["elapsed_ms"])
        steps.append(row)
    return {"run": folder.name, "end": end, "steps": steps}


def _stats(values):
    xs = sorted(x for x in values if x is not None)
    if not xs:
        return None
    return {
        "n": len(xs),
        "sum": round(sum(xs), 3),
        "p50": round(median(xs), 3),
        "p95": xs[math.ceil(len(xs) * 0.95) - 1],
        "max": xs[-1],
    }


def _metrics(data, fields):
    return {k: m for k in fields if (m := _stats(r.get(k) for r in data)) is not None}


def _group(row):
    # A navigation step towards the card and actually playing the card differ.
    return (
        row["phase"],
        row["action"],
        row["card"],
        row["pair_step"],
        "ok" if row["key"] == "ok" else "nav",
    )


def continuity(segments):
    """Use wall-clock timestamps only for explicitly separate restart gaps."""
    gaps = []
    previous = None
    stops = {
        "no_decision",
        "no_focus",
        "waiting_for_input",
        "unknown_phase",
        "settlement_pending",
    }
    pauses = keys = 0
    activity = Counter()
    for seg in segments:
        if seg["end"].get("stop") == "no_input_recorded":
            continue
        steps = seg["steps"]
        keys += sum(s["clock"] != "pending" for s in steps)
        activity.update(s["input_status"] for s in steps if s.get("input_status"))
        if previous and steps and steps[0]["clock"] == "send":
            last = previous["end"]
            if last.get("utc") and last.get("stop") in stops and steps[0].get("utc"):
                begin = datetime.fromisoformat(steps[0]["utc"])
                end = datetime.fromisoformat(last["utc"])
                gap = (
                    _ms((begin - end).total_seconds() * 1000 - steps[0]["elapsed_ms"])
                    if (
                        begin.tzinfo
                        and end.tzinfo
                        and (begin - end).total_seconds() * 1000
                        >= steps[0]["elapsed_ms"]
                    )
                    else None
                )
                if gap is not None:
                    gaps.append(
                        {
                            "from": previous["run"],
                            "to": seg["run"],
                            "reason": last["stop"],
                            "ms": gap,
                        }
                    )
        pauses += int(seg["end"].get("stop") in stops)
        previous = seg
    return {
        "unplanned_stops": pauses,
        "stops_per_100_keys": round(100 * pauses / keys, 3) if keys else None,
        "input_status": dict(activity),
        "resume_gaps": gaps,
        "resume_gap_ms": _stats(g["ms"] for g in gaps),
    }


def _first_receipt(t):
    """Segment-local time of first acknowledgement, estimated on older logs."""
    if t.get("skipped"):
        first = t["skipped"][0]
        if first.get("elapsed_ms") is None or first.get("ready_ms") is None:
            return None
        return round(_ms(first["elapsed_ms"]) + _ms(first["ready_ms"]), 3)
    if t.get("ready_ms") is None:
        return None
    start = t.get("observe_start_ms")
    if start is None:
        fields = ("observe_ms", "decide_ms", "input_guard_ms", "check_ms", "log_ms")
        if any(t.get(k) is None for k in fields):
            return None
        start = t["elapsed_ms"] - sum(t[k] for k in fields)
    return round(start + _ms(t["ready_ms"]), 3)


def pacing_summary(segments):
    """Measure one logical target from its first OK, not from the last retry."""
    groups = defaultdict(list)
    incomplete = Counter()
    hand = []
    fallback = 0
    versions = Counter()
    retries = Counter()
    for seg in segments:
        steps = seg["steps"]
        fallback += any(s.get("fast_hand_fallback") for s in steps)
        for i, first in enumerate(steps):
            if first["clock"] != "send":
                continue
            versions[first.get("pacing") or "legacy"] += 1
            if first.get("reason") in ("retry_direction", "retry_pair", "verify_target", "verify_pick"):
                retries[first["reason"]] += 1
            if first.get("fast_hand"):
                hand.append(first["send_ms"])
            if (first["action"] != "target" or first["key"] != "ok"
                    or first.get("reason") == "verify_target"):
                continue
            card = first["card"] or "unknown"
            for j in range(i + 1, len(steps)):
                row = steps[j]
                if (row["clock"] != "send" or row["gap_ms"] is None
                        or row["seq"] != first["seq"] + j - i):
                    incomplete[card] += 1
                    break
                if row.get("reason") == "verify_target":
                    if any(row[k] != first[k] for k in ("card", "slot", "turn", "action", "key")):
                        incomplete[card] += 1
                        break
                    continue
                start = first["elapsed_ms"]
                receipt = row.get("first_receipt_ms")
                groups[card].append({
                    "response_ms": _ms(receipt - start) if receipt is not None and start <= receipt <= row["elapsed_ms"] else None,
                    "next_input_ms": _ms(row["elapsed_ms"] - start),
                    "repeats": j - i - 1,
                })
                break
            else:
                incomplete[card] += 1
    return {
        "versions": dict(versions),
        "retries": dict(retries),
        "fast_hand_ms": _stats(hand),
        "fallback_runs": fallback,
        "targets": {
            k: {"count": len(v), "repeats": sum(r["repeats"] for r in v),
                **_metrics(v, ("response_ms", "next_input_ms"))}
            for k, v in groups.items()
        },
        "incomplete_targets": dict(incomplete),
    }


def summarize(segments):
    groups = defaultdict(list)
    keys, gaps = [], []
    for seg in segments:
        keys.extend(seg["steps"])
        for p, cur in zip(seg["steps"], seg["steps"][1:]):
            if cur["gap_ms"] is None:
                continue
            # Between two sends lie the prior send/publish and this step's
            # observe/decision/check/log. Missing loops remain unattributed.
            sample = {k: p.get(k) for k in POST}
            sample.update({k: cur.get(k) for k in PRE})
            sample.update(
                run=seg["run"],
                seq=p["seq"],
                turn=p["turn"],
                title=p["title"],
                next_title=cur["title"],
                gap_ms=cur["gap_ms"],
            )
            groups[_group(p)].append(sample)
            gaps.append(sample)

    buckets = []
    for (phase, action, card, pair, key), values in groups.items():
        metrics = _metrics(values, ("gap_ms",) + PRE + POST)
        buckets.append(
            dict(
                phase=phase,
                action=action,
                card=card,
                pair_step=pair,
                key=key,
                **metrics,
            )
        )
    buckets.sort(key=lambda b: b["gap_ms"]["sum"], reverse=True)
    longest = sorted(gaps, key=lambda r: r["gap_ms"], reverse=True)[:10]
    notes = []
    if buckets:
        b = buckets[0]
        notes.append(
            f"累计间隔最大的是 {b['phase']} / {b['action']} / {b['card'] or b['key']}，"
            f"共 {b['gap_ms']['n']} 次，可按分段和序号检查后续操作。"
        )
    if any(r["clock"] == "legacy" for r in keys):
        notes.append(
            "旧日志只能测量记录按键前的间隔，无法分离游戏响应、人工干预和程序开销。"
        )
    stages = _metrics(keys, PRE + POST)
    plans = Counter(r["plan_reused"] for r in keys if type(r.get("plan_reused")) is bool)
    delays = [b for b in buckets if "after_ready_ms" in b]
    if delays:
        top = max(delays, key=lambda b: b["after_ready_ms"]["sum"])
        cost = top["after_ready_ms"]
        notes.append(
            f"首次响应后累计等候最长的是 {top['phase']} / {top['action']} / "
            f"{top['card'] or top['key']}，{cost['n']} 次共 {cost['sum']} ms。"
            "先回放检查焦点是否稳定，不能把这段时间全部视为可省略。"
        )
    if stages:
        notes.append(
            "首次响应、报价就绪和内存就绪均在观察区间内，不能重复累加。input_guard_ms 是计算后额外等待。"
            "前序循环如有记录，另列重复观察、决策与等待用户操作的时间。"
        )
    return {
        "continuity": continuity(segments),
        "pacing": pacing_summary(segments),
        "runs": [
            {"run": s["run"], "steps": len(s["steps"]), "end": s["end"]}
            for s in segments
        ],
        "steps": len(keys),
        "timed_steps": sum(r["clock"] == "send" for r in keys),
        "pending_steps": sum(r["clock"] == "pending" for r in keys),
        "plan_steps": {"measured": sum(plans.values()), "reused": plans[True]},
        "gap_ms": _stats(g["gap_ms"] for g in gaps),
        "per_step_ms": stages,
        "by_previous": buckets,
        "longest": longest,
        "notes": notes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, help="保存摘要及每段完整按键时间线")
    args = parser.parse_args()
    try:
        runs = [segment(folder) for folder in args.folders]
        summary = summarize(runs)
        if args.output:
            protected = {
                p.resolve() / name
                for p in args.folders
                for name in ("events.jsonl", "timing.jsonl", "event.json")
            }
            if args.output.resolve() in protected:
                parser.error("输出不得覆盖原始日志")
            args.output.parent.mkdir(exist_ok=True, parents=True)
            args.output.write_text(
                json.dumps(
                    {"summary": summary, "segments": runs},
                    ensure_ascii=False,
                    allow_nan=False,
                    indent=2,
                ),
                encoding="utf8",
            )
        else:
            print(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2))
    except (KeyError, TypeError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
