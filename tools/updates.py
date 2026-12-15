"""Opt-in release lookup. No local files, authentication, downloads or installation."""
import json
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.github.com/repos/wstarrysky/pukey-hud/releases"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _fetch(path):
    request = Request(API + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "PUKEY-Desk",
    })
    with build_opener(NoRedirect).open(request, timeout=6) as response:
        data = response.read(262145)
    if len(data) > 262144:
        raise ValueError("更新信息过长")
    return json.loads(data)


def _version(value):
    if not isinstance(value, str) or not re.fullmatch(r"v?[0-9]{1,6}(?:\.[0-9]{1,6}){2}", value):
        raise ValueError("版本格式无法识别")
    return tuple(map(int, value.lstrip("v").split(".")))


def check_release(current):
    try:
        here = _version(current)
        try:
            release = _fetch("/latest")
        except HTTPError as exc:
            if exc.code != 404:
                raise
            # GitHub also returns 404 for an inaccessible repository.
            listing = _fetch("?per_page=1")
            if isinstance(listing, list) and (not listing or listing[0].get("prerelease")):
                return "尚未发布正式版"
            return "无法确认最新版本，请查看发行记录"
        tag = release["tag_name"]
        if release.get("draft") or release.get("prerelease"):
            return "尚未发布正式版"
        if _version(tag) > here:
            return "发现新版本 v" + tag.lstrip("v") + "，请查看发行记录"
        return "已是最新版本"
    except HTTPError as exc:
        if exc.code in (403, 429):
            return "GitHub 暂时限制访问，请稍后重试"
        return "无法获取发行信息，请稍后重试"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "检查失败，请检查网络或查看发行记录"
