import ctypes as c
import struct
from ctypes import wintypes as w
from pathlib import Path

GAME = Path(
    r"PUKEY_GODDESS_SHOT_TRICK\Binaries\Win64\PUKEY_GODDESS_SHOT_TRICK-Win64-Shipping.exe"
)


def card_requirement(cid, base, cap):
    # Kiss Lv.1 displays 45 at cap 49 (3-54) and 34 at cap 38 (4-3).
    # Both observations agree with a four-point window below the cap.
    if cid == 9 and base == 0:
        return max(0, cap - 4)
    return base


def u32(buf, p=0):
    return struct.unpack_from("<I", buf, p)[0]


def ptr(buf, p=0):
    return struct.unpack_from("<Q", buf, p)[0]


class Runtime:
    def __init__(self, *, allow_minimized=False):
        from .desktop import game_window

        # A standalone panel has no worker-provided absolute installation path.
        # Resolve and verify the same executable as desktop challenge mode.
        image = GAME
        if not image.is_absolute():
            from tools.desk_engine import _image
            image = _image(allow_minimized=True) if allow_minimized else _image()
        user, game = game_window(allow_minimized=True) if allow_minimized else game_window()
        pid = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(game), c.byref(pid))
        self.pid = pid.value
        api = c.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.restype = w.HANDLE
        api.ReadProcessMemory.argtypes = [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.c_void_p]
        self.api = api
        self.handle = w.HANDLE(api.OpenProcess(0x410, False, pid))
        if not self.handle:
            raise c.WinError(c.get_last_error())
        try:
            path = c.create_unicode_buffer(2048)
            if (
                not api.QueryFullProcessImageNameW(
                    self.handle, 0, path, c.byref(w.DWORD(len(path)))
                )
                or Path(path.value) != image
            ):
                raise ValueError("游戏路径不匹配")
            module = w.HMODULE()
            if not api.K32EnumProcessModules(
                self.handle, c.byref(module), c.sizeof(module), c.byref(w.DWORD())
            ):
                raise c.WinError(c.get_last_error())
            self.base = module.value
            pe = self.read(self.base, 2048)
            self.names = {}
            self._pages = {}
            self._matches = {}
            if u32(pe, u32(pe, 60) + 8) != 0xE5534AB5 or image.stat().st_size != 151385088:
                raise ValueError("游戏版本不匹配")
        except Exception:
            self.close()
            raise

    def close(self):
        self.api.CloseHandle(self.handle)

    def read(self, addr, n):
        if not 65536 <= addr < 0x800000000000 or not 0 < n < 6000000:
            raise ValueError("无效游戏对象")
        buf = c.create_string_buffer(n)
        if not self.api.ReadProcessMemory(self.handle, addr, buf, n, None):
            raise c.WinError(c.get_last_error())
        return buf.raw

    def at(self, a, offset=0):
        return ptr(self.read(a + offset, 8))

    def number(self, a, offset=0):
        return struct.unpack("<i", self.read(a + offset, 4))[0]

    def array(self, a, offset):
        start, count, cap = struct.unpack("<Qii", self.read(a + offset, 16))
        if not 0 <= count <= cap <= 512:
            raise ValueError("局面数组长度异常")
        return list(struct.unpack("<" + "Q" * count, self.read(start, count * 8))) if count else []

    def name(self, index):
        if index not in self.names:
            if index >> 16 > 256:
                return ""
            addr = self.at(self.base + 0x884FB10, 8 * (index >> 16)) + (index & 65535) * 2
            h = int.from_bytes(self.read(addr, 2), "little")
            self.names[index] = (
                self.read(addr + 2, h >> 6).decode("ascii", "ignore")
                if not h & 1 and h >> 6
                else ""
            )
        return self.names[index]

    def label(self, obj):
        return self.name(self.number(obj, 24)) if obj else None

    def _identify(self, obj, index):
        head = self.read(obj, 40)
        if u32(head, 12) != index or u32(head, 8) & 0x8030:
            return None
        name = self.name(u32(head, 24))
        if (
            name.startswith(
                (
                    "GA_MainGameState_",
                    "BCS_MainGameSubsystem",
                    "BCS_PlayerProgressSubsystem",
                    "GA_SkillEffect_SelectGlass_",
                    "WB_CoinFlip_C",
                )
            )
            and self.label(ptr(head, 16)) == name
        ):
            return name, obj
        return None

    def invalidate_objects(self):
        self._pages.clear()
        self._matches.clear()

    def objects(self, *, refresh=False):
        """Cache class membership, never turn values. Recheck active object headers every poll."""
        header = self.read(self.base + 0x891DB00, 24)
        length = u32(header, 8)
        if not 0 < length < 300000:
            raise ValueError("游戏对象表长度异常")
        if refresh:
            self.invalidate_objects()
        pages = {}
        for chunk, start in enumerate(range(0, length, 65536)):
            rows = self.read(self.at(ptr(header), 8 * chunk), min(length - start, 65536) * 24)
            for offset in range(0, len(rows), 24 * 256):
                first = start + offset // 24
                page = rows[offset : offset + 24 * 256]
                prior = self._pages.get(first, b"")
                pages[first] = page
                if page == prior:
                    continue
                for i in range(0, len(page), 24):
                    if page[i : i + 24] == prior[i : i + 24]:
                        continue
                    index = first + i // 24
                    self._matches.pop(index, None)
                    obj = ptr(page, i + 8)
                    if not obj:
                        continue
                    try:
                        match = self._identify(obj, index)
                    except (ValueError, OSError):
                        pages.pop(first, None)
                        continue
                    if match:
                        self._matches[index] = match
        self._pages = pages
        for index, match in tuple(self._matches.items()):
            if index >= length or self._identify(match[1], index) != match:
                self._matches.pop(index, None)
                self._pages.pop(index // 256 * 256, None)
                continue
            yield match

    def cup(self, glass, *, cheat=False):
        revealed = self.read(glass + 749, 1) == b"\x01"
        drink = self.at(glass, 736) if cheat or revealed else None
        return {
            "alcohol": self.number(drink, 76) if drink else None,
            "multiplier": struct.unpack("<f", self.read(glass + 744, 4))[0] if drink else None,
            "known": revealed,
            "focus": bool(self.read(glass + 748, 1)[0]),
        }

    def snapshot(self, *, cheat=False, refresh=False):
        objects = list(self.objects(refresh=refresh))
        main, progress = [
            next((a for n, a in objects if n == k), None)
            for k in ("BCS_MainGameSubsystem", "BCS_PlayerProgressSubsystem")
        ]
        if not main or not progress:
            raise ValueError("请先进入对局")
        director = self.at(main, 168)
        phases = {
            n[17:-2]: a
            for n, a in objects
            if n.startswith("GA_MainGameState_")
            and self.at(a, 32) == director
            and self.read(a + 904, 2) == b"\x01\x00"
        }
        stats = {}
        for key, p in [("player", 176), ("opponent", 184)]:
            status = self.at(self.at(main, p), 832)
            if self.label(status) != "DrinkerStatus":
                raise ValueError("角色状态无效")
            stats[key] = self.number(status, 292)
            stats[key + "_max"] = self.number(status, 300)
            stats[key + "_bust"] = bool(self.read(status + 288, 1)[0])
        offer = phases.get("PlayDrinkToBoard")
        menu = self.at(offer, 1248) if offer else None
        rules = phases.get("SuggestChangeRules")
        if rules:
            menu = self.at(rules, 1240)
        play = phases.get("SelectTrickCard")
        targeting = next(
            (
                n
                for n, a in objects
                if n.startswith("GA_SkillEffect_SelectGlass_")
                and self.read(a + 904, 2) == b"\x01\x00"
            ),
            None,
        )
        coin = bool(targeting and "Coinflip" in targeting) and any(
            n == "WB_CoinFlip_C" and self.read(a + 221, 1)[0] not in (1, 2) for n, a in objects
        )
        if play:
            menu = self.at(play, 1256)
        discard = None
        draw = phases.get("DrawCard")
        if draw:
            widget = self.at(draw, 1232)
            if widget and self.read(widget + 1384, 1)[0]:
                menu = widget
                discard = self.at(menu, 1392)
        nav = self.at(menu, 856) if menu else None
        focus = self.label(nav)
        if focus == "Card" and self.label(self.at(nav, 16)) == "WB_MainGame_SkillCard_C":
            skill = self.at(nav, 2360)
            if skill and (cheat or not self.read(skill + 305, 1)[0]):
                focus = f"card:{self.number(skill, 52)}"
        deck = self.array(main, 200) if offer else []
        glasses = self.array(self.at(main, 488), 784)
        cups = []
        for g in sorted(
            glasses, key=lambda g: struct.unpack("<d", self.read(self.at(g, 848) + 328, 8))[0]
        ):
            cups.append(self.cup(g, cheat=cheat))
        hand = []
        held = self.array(discard, 56) if discard else self.array(progress, 768)
        focused = self.at(nav, 2360) if nav and self.label(nav) == "Card" else None
        # The overflow menu may focus the widget itself instead of its Card
        # child (4-1 turn 7). Require the exact live hand object, not just ID.
        if discard and focus == "WB_MainGame_SkillCard_C" and self.label(self.at(nav, 16)) == focus:
            widget_card = self.at(nav, 2360)
            if widget_card in held and (cheat or not self.read(widget_card + 305, 1)[0]):
                focused = widget_card
                focus = f"card:{self.number(focused, 52)}"
        selected = self.array(discard, 72) if discard else []
        for card in held:
            if not cheat and self.read(card + 305, 1)[0]:
                hand.append(None)
                continue
            cid = self.number(card, 52)
            hand.append(
                {
                    "id": cid,
                    "required": card_requirement(cid, self.number(card, 132), stats["player_max"]),
                    "selectable": bool(self.read(card + 161, 1)[0]),
                    "sealed": bool(self.read(card + 304, 1)[0]),
                }
            )
        return dict(
            mode="cheat" if cheat else "fair",
            **stats,
            phases=list(phases),
            focus=focus,
            level=self.number(progress, 412),
            round=self.number(progress, 628) + 1,
            turn=self.number(main, 892) + 1,
            coins=self.number(progress, 568),
            lives=self.number(progress, 580),
            gauge=self.number(main, 1584),
            rules=[self.number(c, 52) for c in self.array(main, 696)],
            suggestion=self.number(self.at(rules, 1232), 52)
            if rules and menu and self.at(rules, 1232)
            else None,
            partner=self.number(self.at(main, 1672), 52)
            if rules and menu and self.at(main, 1672)
            else None,
            discard=self.number(discard, 88) if discard else None,
            marked=[i for i, c in enumerate(held) if c in selected],
            cursor=held.index(focused) if focused in held else None,
            reroll_cost=self.number(menu, 1924) if (offer or rules) and menu else None,
            deck=sorted(self.number(t, 76) for t in deck),
            cups=cups,
            hand=hand,
            targeting=targeting,
            coin=coin,
        )
