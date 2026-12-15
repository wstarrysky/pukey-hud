"""Observe live public game dialogue, menu captions and visible focus. No input.

python -m tools.visible_prompts --pid <PID>
python -m tools.visible_prompts --pid <PID> --watch 15

Only accepts the build and window checked by Runtime. No OCR or asset strings.
A stable observation means two matching UMG snapshots, not permission to press a key.
Outputs reflect attached, visible widgets; transitions, overlays, unrecognized
text formats, rich text and image-only buttons can leave results incomplete.
"""

import argparse
import json
import math
import re
import struct
import time
from contextlib import closing

from pukey.runtime import Runtime, ptr, u32

VIEWPORT = "GameViewportSubsystem"
CONTROLLER = "BP_PlayerController_MainGame_C"
TEXT_KINDS = ("TextBlock", "BCS_FitTextBlock")
PANELS = frozenset(
    (
        "SizeBox",
        "Button",
        "UINavButtonBase",
        "Overlay",
        "Border",
        "ScaleBox",
        "HorizontalBox",
        "VerticalBox",
        "CanvasPanel",
        "SafeZone",
        "WidgetSwitcher",
        "GridPanel",
        "UniformGridPanel",
        "NamedSlot",
        "WrapBox",
        "RetainerBox",
        "InvalidationBox",
    )
)
# Only UI controls; skip all card, bottle, glass, reward and image contents.
SKIP = re.compile(
    r"SkillCard|Bottle|GlassLabel|GlassIcon|DrinkItem|CardImage|RewardItem|PlayerAnimation|Board_Back|Tooltip",
    re.IGNORECASE,
)
ALLOWED = re.compile(
    r"Dialogue|Choise|Choice|SearchMode|ApproachMessage|InteractInput|Result|Win|Lost|GameOver|Ending|BeforeStart|Menu|Button|Confirm|Option|Select|After|Continue|LevelUp|Summary|Title|Message|Dialog|Notice|RoundEnd|Retry|Decision",
    re.IGNORECASE,
)


def selected_label(rows, focus):
    """Resolve only an exact widget relationship or a known hand-button pair."""
    if not focus:
        return None
    direct = [t for t, owner_chain, _ in rows if focus[0] in owner_chain]
    if not direct:
        hand = {"NavButtonRight": "Right", "NavButtonLeft": "Left"}.get(focus[1])
        direct = [
            t
            for t, _, name in rows
            if hand and name in (f"TextBox_{hand}", f"TextBox_UseCoin_{hand}_00")
        ]
    return direct[0] if len(set(direct)) == 1 else None


class Visible(Runtime):
    def _identify(self, obj, index):
        head = self.read(obj, 40)
        if u32(head, 12) != index or u32(head, 8) & 0x8030:
            return None
        name = self.name(u32(head, 24))
        if name in (VIEWPORT, CONTROLLER) and self.label(ptr(head, 16)) == name:
            return name, obj
        return None

    def _roots(self, viewport):
        # Active viewport map: sparse slots with UObject id and serial number.
        raw = self.read(viewport + 96, 48)
        data, count, cap = struct.unpack_from("<Qii", raw)
        if (
            not 0 <= count <= cap <= 128
            or ptr(raw, 32)
            or u32(raw, 40) != count
            or u32(raw, 44) != 128
        ):
            raise ValueError("视口挂载表不可核验")
        table = self.read(self.base + 0x891DB00, 24)
        roots = []
        for i in range(count):
            if not raw[16 + i // 8] & (1 << (i % 8)):
                continue
            index, serial = struct.unpack("<II", self.read(data + 120 * i, 8))
            if not serial or index >= u32(table, 8):
                raise ValueError("界面挂载已变化")
            chunk = self.at(ptr(table), 8 * (index // 65536))
            row = self.read(chunk + 24 * (index % 65536), 24)
            if serial != u32(row, 16):
                raise ValueError("界面对象已替换")
            widget = ptr(row, 8)
            header = self.read(widget, 40)
            if u32(header, 12) != index or u32(header, 8) & 0x8030:
                raise ValueError("界面对象已失效")
            roots.append(widget)
        if raw != self.read(viewport + 96, 48):
            raise ValueError("视口正在切换")
        return roots

    def _visible(self, node, kind):
        if self.read(node + 221, 1)[0] not in (0, 3, 4):
            return False
        sx, sy = struct.unpack("<2d", self.read(node + 160, 16))
        if not all(0.01 <= abs(scale) <= 100 for scale in (sx, sy)):
            return False
        checks = [224]
        if kind.startswith("WB_"):
            checks.append(444)
        if kind in ("Button", "UINavButtonBase"):
            checks.append(1324)  # Button.ColorAndOpacity.A multiplies the child.
        if kind in TEXT_KINDS and self.read(node + 464, 1) == b"\x00":
            checks.append(460)
        for off in checks:
            opacity = struct.unpack("<f", self.read(node + off, 4))[0]
            if not 0.95 <= opacity <= 1.01:
                return False
        return True

    def _string(self, addr):
        start, n, cap = struct.unpack("<Qii", self.read(addr, 16))
        if not 2 <= n <= cap <= 1024:
            return None
        buf = self.read(start, 2 * n)
        if not buf.endswith(b"\0\0"):
            return None
        value = buf[:-2].decode("utf-16-le").strip()
        if not value or any(
            not c.isprintable() and c not in "\n\r\u3000" for c in value
        ):
            return None
        return value

    def _label(self, node):
        # Dynamic dialogue is localized inline. For static table entries take
        # only the active zh-Hans display, never the fallback source string.
        ref = self.at(node, 416)
        if not ref:
            return None
        # Distinguish formatted numbers (same flag 21) from localized text.
        text_type = self.at(ref) - self.base
        if text_type == 0x6942860 and self.number(ref, 16) == 0:
            text = self._string(ref + 32)
        elif text_type == 0x6943218 and self.number(ref, 16) == 21:
            loc = self.at(self.at(ref, 24), 40)
            text = self._string(loc + 8)
        else:
            return None
        if self.at(node, 416) != ref:
            raise ValueError("可见文字已更新")
        return text

    def _walk(self, node, parents=()):
        if not node:
            return
        if node in parents or len(parents) > 40:
            raise ValueError("界面层级不可核验")
        kind = self.label(self.at(node, 16)) or ""
        if SKIP.search(kind) or not (
            kind in PANELS or kind in TEXT_KINDS or kind.startswith("WB_")
        ):
            return
        if not self._visible(node, kind):
            return
        chain = parents + (node,)
        if kind in TEXT_KINDS:
            name = self.label(node)
            if (
                not name
                or "Size" in name
                or "Dummy" in name
                or "NeedValue" in name
                or (name.startswith("TextBox_UseCoin") and name.endswith("_01"))
            ):
                return
            if text := self._label(node):
                yield text, chain, name
        elif kind.startswith("WB_"):
            tree = self.at(node, 704)
            if (
                not tree
                or self.at(tree, 32) != node
                or self.label(tree) != "WidgetTree"
            ):
                return
            child = self.at(tree, 48)
            if child and self.at(child, 32) == tree:
                yield from self._walk(child, chain)
        else:
            slots = self.array(node, 376)
            if kind == "WidgetSwitcher":
                active = self.number(node, 400)
                if not 0 <= active < len(slots):
                    return
                slots = [slots[active]]
            for slot in slots:
                if slot and self.at(slot, 40) == node:
                    child = self.at(slot, 48)
                    if child and self.at(child, 48) == slot:
                        yield from self._walk(child, chain)

    def observe(self):
        objects = list(self.objects())
        vp = [w for n, w in objects if n == VIEWPORT]
        controllers = [w for n, w in objects if n == CONTROLLER]
        if len(vp) != 1 or len(controllers) > 1:
            raise ValueError("没有唯一游戏视口")
        roots = self._roots(vp[0])
        nav = self.at(controllers[0], 2032) if controllers else None
        if nav and (
            self.label(self.at(nav, 16)) != "UINavPCComponent"
            or self.at(nav, 32) != controllers[0]
        ):
            raise ValueError("不能核实活动菜单")
        active = self.at(nav, 192) if nav else None
        sub = self.at(nav, 200) if nav else None
        result = {
            "pid": self.pid,
            "mode": "fair",
            "widgets": [],
            "active": None,
            "focus": None,
        }
        for root in roots:
            kind = self.label(self.at(root, 16)) or ""
            if (
                not kind.startswith("WB_")
                or SKIP.search(kind)
                or not self._visible(root, kind)
            ):
                continue
            if not ALLOWED.search(kind) and root != active:
                continue
            # A modal menu can leave an older menu attached underneath.
            # Do not report any inactive menu beneath a current one.
            if (
                active in roots
                and root != active
                and re.search(
                    r"Choise|Choice|BeforeStart|Menu|Confirm|Option|Title|Decision",
                    kind,
                )
            ):
                continue
            rows = list(self._walk(root))
            item = {"widget": kind, "texts": [t for t, _, _ in rows]}
            if active and (
                active == root or any(active in chain for _, chain, _ in rows)
            ):
                current = (
                    sub if sub and any(sub in chain for _, chain, _ in rows) else active
                )
                focus = self.at(current, 856)
                result["active"] = kind
                if focus and self.at(current, 1048) == nav:
                    control = None
                    if any(focus in chain for _, chain, _ in rows):
                        control = self.label(focus)
                    elif kind == "WB_Choise_C" and current == root:
                        if self.at(current, 1384) == focus:
                            control = "NavButtonLeft"
                        elif self.at(current, 1392) == focus:
                            control = "NavButtonRight"
                    text = selected_label(rows, (focus, control))
                    if text:
                        result["focus"] = {
                            "widget": kind,
                            "control": control,
                            "text": text,
                        }
                if self.at(current, 856) != focus:
                    raise ValueError("焦点正在切换")
            if rows or root == active:
                result["widgets"].append(item)
        if roots != self._roots(vp[0]) or (
            nav and (self.at(nav, 192) != active or self.at(nav, 200) != sub)
        ):
            raise ValueError("界面正在切换")
        return result

    def stable(self, delay=0.12):
        first = self.observe()
        time.sleep(delay)
        second = self.observe()
        if first != second:
            return {
                "pid": self.pid,
                "mode": "fair",
                "stable": False,
                "active": None,
                "focus": None,
                "widgets": [],
            }
        return {**second, "stable": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--interval", type=float, default=0.12)
    parser.add_argument(
        "--watch", type=int, default=0, help="持续观察秒数，最多 120 秒，仅输出变化"
    )
    args = parser.parse_args()
    if not math.isfinite(args.interval) or not 0.06 <= args.interval <= 1:
        parser.error("核验间隔应为 0.06 到 1 秒")
    if not 0 <= args.watch <= 120:
        parser.error("持续观察应为 0 到 120 秒")
    try:
        with closing(Visible()) as reader:
            if reader.pid != args.pid:
                raise ValueError("游戏窗口进程变化")
            until = time.monotonic() + args.watch
            last = None
            while True:
                try:
                    row = reader.stable(args.interval)
                except (ValueError, OSError, struct.error) as err:
                    if not args.watch:
                        raise
                    row = {
                        "pid": reader.pid,
                        "mode": "fair",
                        "stable": False,
                        "active": None,
                        "focus": None,
                        "widgets": [],
                        "error": str(err),
                    }
                if row != last:
                    print(json.dumps(row, ensure_ascii=False), flush=True)
                    last = row
                if time.monotonic() >= until:
                    break
                time.sleep(args.interval)
    except (OSError, ValueError, struct.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
