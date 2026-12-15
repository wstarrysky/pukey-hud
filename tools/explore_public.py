"""Read only the active exploration player's view and visible interaction prompt.

Run from the repository root:
    python -m tools.explore_public --pid <PID>
    python -m tools.explore_public --pid <PID> --target -351.97 29.61
    python -m tools.explore_public --pid <PID> --mark 盔甲 --seen 查看
    python -m tools.explore_public --pid <PID> --waypoint 吧台
    python -m tools.explore_public --list

Targets must be user-observed waypoints. Distances are game units in the XY
plane. No pathfinding, item enumeration, reward lookup, game writes or input.
"""

import argparse
import json
import math
import struct
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pukey.runtime import Runtime, ptr, u32

CONTROLLER = "BP_PlayerController_MainGame_C"
PLAYER = "BP_Player_Search_C"
CAMERA = "BP_GameplayCameraPlayerCameraManager_C"
BUTTON = "WB_InteractInputButton_C"
SEARCH = "WB_SearchMode_C"
PROGRESS = "BCS_PlayerProgressSubsystem"
LOG = Path(__file__).resolve().parents[1] / ".local/explore-public.jsonl"
LANDMARKS = (
    "留声机",
    "盔甲",
    "墙镜",
    "左画",
    "右画",
    "吧台",
    "笔记",
    "里间门",
    "厕所门",
)
# These are player positions independently matched to the screen after 3-52.
# No game-world object or reward addresses are stored.
OBSERVED = (
    {
        "level": 3,
        "name": "留声机",
        "xyz": [-351.97, 29.61, 96.15],
        "yaw": -68.54,
        "pitch": 0.12,
        "verb": "查看",
        "source": "screen-3-52",
    },
    {
        "level": 3,
        "name": "吧台",
        "xyz": [-26.19, -41.55, 96.15],
        "yaw": -68.54,
        "pitch": 0.12,
        "verb": "交谈",
        "source": "screen-3-52",
    },
)


def _wrap(angle):
    return (angle + 180) % 360 - 180


def guidance(x, y, yaw, target):
    """Turn right for positive yaw. Projections describe W and D, not key counts."""
    dx, dy = target[0] - x, target[1] - y
    if not all(math.isfinite(v) and abs(v) <= 1_000_000 for v in (dx, dy, yaw)):
        raise ValueError("目标坐标无效")
    a = math.radians(yaw)
    return {
        "distance": round(math.hypot(dx, dy), 2),
        "forward": round(dx * math.cos(a) + dy * math.sin(a), 2),
        "right": round(dy * math.cos(a) - dx * math.sin(a), 2),
        "turn_right_deg": round(_wrap(math.degrees(math.atan2(dy, dx)) - yaw), 2)
        if dx or dy
        else None,
    }


def waypoints(path=LOG):
    points = {(row["level"], row["name"]): row for row in OBSERVED}
    if path.exists():
        with path.open(encoding="utf8") as stream:
            for i, line in enumerate(stream, 1):
                row = json.loads(line)
                if not (
                    isinstance(row, dict)
                    and row.get("name") in LANDMARKS
                    and type(row.get("level")) is int
                    and 1 <= row["level"] <= 5
                    and row.get("verb") in ("交谈", "查看")
                    and isinstance(row.get("xyz"), list)
                    and len(row["xyz"]) == 3
                    and all(
                        type(n) in (int, float) and abs(n) < 1e6
                        for n in [*row["xyz"], row.get("yaw"), row.get("pitch")]
                    )
                ):
                    raise ValueError(f"第 {i} 行站位记录无效")
                points[row["level"], row["name"]] = row
    return points


def register(first, second, name, seen, path=LOG):
    if name not in LANDMARKS or seen not in ("查看", "交谈"):
        raise ValueError("需要指定已高亮的地标和现场动作")
    if (name == "吧台") != (seen == "交谈"):
        raise ValueError("地标与动作不一致")
    if any(
        s["mode"] != "fair"
        or not s["prompt_visible"]
        or s["prompt_verb"] not in (None, seen)
        for s in (first, second)
    ):
        raise ValueError("没有持续可见的匹配交互提示")
    if (
        first["pid"] != second["pid"]
        or first["level"] != second["level"]
        or first["round"] != second["round"]
        or first["prompt_verb"] != second["prompt_verb"]
        or math.dist(first["xyz"], second["xyz"]) > 2
        or abs(_wrap(first["yaw"] - second["yaw"])) > 3
        or abs(first["pitch"] - second["pitch"]) > 3
    ):
        raise ValueError("场景或姿态变化，未记录")
    row = {k: second[k] for k in ("level", "round", "xyz", "yaw", "pitch")}
    row.update(
        name=name,
        verb=seen,
        utc=datetime.now(timezone.utc).isoformat(),
        source="screen+verb" if second["prompt_verb"] else "screen",
    )
    line = json.dumps(row, ensure_ascii=False, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as stream:
        stream.write(line + "\n")
    return row


def locate(state, points, name=None):
    """Only correlate prompts with previously visited player positions."""
    x, y, z = state["xyz"]
    if name:
        row = points.get((state["level"], name))
        if not row:
            raise ValueError("此关卡还没有对应的玩家实测站位")
        state["waypoint"] = row
        state["target"] = guidance(x, y, state["yaw"], row["xyz"])
    candidates = []
    if state["prompt_visible"] and state["prompt_verb"]:
        for (level, place), row in points.items():
            if (
                level == state["level"]
                and state["prompt_verb"] == row["verb"]
                and math.dist((x, y, z), row["xyz"]) <= 18
                and abs(_wrap(state["yaw"] - row["yaw"])) <= 20
                and abs(state["pitch"] - row["pitch"]) <= 20
            ):
                candidates.append(place)
    state["nearby_hint"] = candidates[0] if len(candidates) == 1 else None
    return state


class Explore(Runtime):
    def _identify(self, obj, index):
        head = self.read(obj, 40)
        if u32(head, 12) != index or u32(head, 8) & 0x8030:
            return None
        name = self.name(u32(head, 24))
        if (
            name
            in (
                CONTROLLER,
                PLAYER,
                CAMERA,
                BUTTON,
                SEARCH,
                PROGRESS,
                "BCS_MainGameSubsystem",
            )
            or name.startswith("GA_MainGameState_")
        ) and self.label(ptr(head, 16)) == name:
            return name, obj
        return None

    def _visible(self, widget):
        return self.read(widget + 221, 1)[0] in (0, 3, 4) and (
            0.8 <= struct.unpack("<f", self.read(widget + 224, 4))[0] <= 1
        )

    def _prompt(self, button):
        if not self._visible(button) or self.read(button + 856, 1) != b"\x01":
            return None
        node = text = self.at(button, 832)
        if not text or self.at(text, 32) != self.at(button, 704):
            return None
        for expected in ("TextBlock", "HorizontalBox", "Overlay", "CanvasPanel"):
            if (
                not node
                or self.label(self.at(node, 16)) != expected
                or not self._visible(node)
            ):
                return None
            if expected != "CanvasPanel":
                slot = self.at(node, 48)
                if not slot or self.at(slot, 48) != node:
                    return None
                node = self.at(slot, 40)
        return text

    def _verb(self, button, text):
        """Only inspect the on-screen action, never its associated target.

        The game's visible Chinese '交谈' has Japanese source text '話す'.
        Unknown localizations and unrecognized layouts return no label.
        """
        if not text:
            return None
        try:
            ref = self.at(text, 416)
            entry = self.at(self.at(ref, 24), 24)
            data, size, capacity = struct.unpack("<Qii", self.read(entry + 16, 16))
            if not 2 <= size <= capacity <= 16:
                return None
            source = self.read(data, size * 2).decode("utf-16-le")
            if (
                not source.endswith("\0")
                or self._prompt(button) != text
                or self.at(text, 416) != ref
            ):
                return None
            return {
                "話す": "交谈",
                "交谈": "交谈",
                "查看": "查看",
                "調べる": "查看",
            }.get(source[:-1])
        except (OSError, ValueError, struct.error):
            return None

    def observe(self, target=None):
        objects = list(self.objects())

        def one(name):
            matches = [v for n, v in objects if n == name]
            if len(matches) != 1:
                raise ValueError("没有唯一可验证的探索场景")
            return matches[0]

        director = self.at(one("BCS_MainGameSubsystem"), 168)
        if any(
            name.startswith("GA_MainGameState_")
            and self.at(obj, 32) == director
            and self.read(obj + 904, 2) == b"\x01\x00"
            for name, obj in objects
        ):
            raise ValueError("对局期间关闭探索定位")
        controller, player, camera = one(CONTROLLER), one(PLAYER), one(CAMERA)
        cap = self.at(player, 440)
        if not (
            self.at(controller, 744) == self.at(controller, 848) == player
            and self.at(player, 728) == controller
            and self.at(controller, 864) == camera
            and self.at(camera, 832) == player
            and self.label(cap) == "CollisionCylinder"
            and self.label(self.at(cap, 16)) == "CapsuleComponent"
            and self.at(cap, 32) == player
            and self._visible(one(SEARCH))
        ):
            raise ValueError("当前并非可核对的玩家探索视角")
        x, y, z = struct.unpack("<3d", self.read(cap + 328, 24))
        px, py, pz, pitch, yaw, roll = struct.unpack(
            "<6d", self.read(camera + 5600, 48)
        )
        cp, cy, _ = struct.unpack("<3d", self.read(controller + 800, 24))
        if not (
            all(math.isfinite(v) and abs(v) < 1e6 for v in (x, y, z, px, py, pz))
            and math.hypot(x - px, y - py) < 10
            and 65 < pz - z < 115
            and abs(pitch) <= 90
            and abs(roll) < 10
            and abs(yaw) <= 360
            and abs(_wrap(cp - pitch)) < 5
            and abs(_wrap(cy - yaw)) < 5
        ):
            raise ValueError("镜头切换或玩家姿态不稳定")
        button = one(BUTTON)
        text = self._prompt(button)
        progress = one(PROGRESS)
        level, number = self.number(progress, 412), self.number(progress, 628) + 1
        if not 1 <= level <= 5 or number <= 0:
            raise ValueError("无法核对公开关卡")
        result = {
            "mode": "fair",
            "pid": self.pid,
            "level": level,
            "round": number,
            "xyz": [round(t, 2) for t in (x, y, z)],
            "yaw": round(_wrap(yaw), 2),
            "pitch": round(pitch, 2),
            "prompt_visible": bool(text),
            "prompt_verb": self._verb(button, text),
        }
        if target:
            result["target"] = guidance(x, y, yaw, target)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--target", type=float, nargs=2, metavar=("X", "Y"))
    commands.add_argument("--waypoint", choices=LANDMARKS)
    commands.add_argument("--mark", choices=LANDMARKS)
    commands.add_argument("--list", action="store_true")
    parser.add_argument("--seen", choices=("查看", "交谈"))
    args = parser.parse_args()
    if bool(args.mark) != bool(args.seen):
        parser.error("--mark 与 --seen 应同时使用")
    try:
        points = waypoints()
        if args.list:
            print(
                json.dumps(list(points.values()), ensure_ascii=False, allow_nan=False)
            )
            return
        if not args.pid:
            parser.error("实时观察需要 --pid")
        with closing(Explore()) as game:
            if game.pid != args.pid:
                raise ValueError("目标游戏进程号已变化")
            state = game.observe(args.target)
            if args.mark:
                time.sleep(0.16)
                second = game.observe()
                row = register(state, second, args.mark, args.seen)
                second["recorded"] = row
                points[row["level"], row["name"]] = row
                state = second
            result = locate(state, points, args.waypoint)
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, struct.error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
