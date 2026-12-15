import json
import select
import sqlite3
import threading
import time
import webbrowser
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import archive, feed
from .analysis import explain, replay
from .feed import emit, frames
from .stream import Session

STATIC = Path(__file__).with_name("panel")
EXAMPLES = STATIC.parents[1] / "examples"
FILES = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/art/tavern.jpg": ("art/tavern.jpg", "image/jpeg"),
}
KNOWLEDGE = {
    "/knowledge/index.html": ("knowledge/index.html", "text/html"),
    "/knowledge/network.js": ("knowledge/network.js", "text/javascript"),
    "/knowledge/network.css": ("knowledge/network.css", "text/css"),
    "/knowledge/astra-results/rule-graph.js": ("knowledge/astra-results/rule-graph.js", "text/javascript"),
}
GRAPH_CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "connect-src 'none'; img-src data:; frame-ancestors 'self'; base-uri 'none'; "
    "form-action 'none'; sandbox allow-scripts"
)


def demo():
    raw = json.loads((EXAMPLES / "combo.json").read_text(encoding="utf-8"))
    return [
        {**explain(x), "source": "demo"}
        for x in (
            {**raw, "turn": 8, "player": 12, "opponent": 56, "cards": ["冷静", "查验", "错乱之钟"]},
            raw,
        )
    ]


def replay_view(payload, *, library=archive):
    if not isinstance(payload, dict):
        raise TypeError("请选择一场对局")
    battle = str(payload.get("battle", 1))
    collect = payload.get("collect", False)
    if type(collect) is not bool:
        raise ValueError("collect 需要布尔值")
    if collect and battle == "demo":
        return {"id": 2, "timeline": [dict(f, id=i) for i, f in enumerate(demo(), 1)]}
    if collect and battle == "setups":
        samples = json.loads((EXAMPLES / "setups.json").read_text(encoding="utf8"))
        return {
            "id": 1,
            "timeline": [
                {**explain(s), "id": i, "source": "demo", "label": s["label"]}
                for i, s in enumerate(samples, 1)
            ],
        }
    result = replay(library.resolve(battle), publish=not collect, collect=collect)
    if collect:
        rows = result["timeline"]
        response = {"timeline": rows}
    else:
        ids = result["ids"]
        batch = set(ids)
        rows = [f for f in frames(ids[0] - 1) if f["id"] in batch]
        response = {"ids": ids}
    if not rows:
        raise ValueError("本场没有可用的回放记录")
    focus = rows[-1]
    for row in rows:
        state = row["state"]
        if state["phase"] != "play":
            continue
        if (battle == "1" and state["turn"] == 12) or (
            battle == "2" and state["turn"] == 4 and state["known"][0] == 9
        ):
            focus = row
            break
    return {**response, "id": focus["id"]}


class PanelServer(ThreadingHTTPServer):
    def __init__(self, port, *, library=archive, external_live=False):
        self.library = library
        # The desktop driver and watcher already publish to this feed. Multiple
        # tabs must not start another game reader or archive observed positions.
        self.session = None if external_live else Session()
        self.lock = threading.Lock()
        self.closing = threading.Event()
        self.streams = threading.Condition()
        self.clients = {}
        self.last_live = None
        self.next_read = 0
        self.driver_until = 0
        super().__init__(("127.0.0.1", port), Handler)

    def auto_read(self, db, after):
        if self.session is None:
            return
        # One sampler for all browser tabs. Do not solve, archive or publish
        # the same observation on every tick.
        with self.lock:
            now = time.monotonic()
            if now < max(self.next_read, self.driver_until):
                return
            self.next_read = now + 0.010
            snapshot = self.session.observe()
            if snapshot == self.last_live:
                return
            frame = self.session.describe(snapshot, {"record": True, "follow_strategy": True})
            # A driver may have published while this snapshot was being solved.
            if not feed.payloads(db, after, limit=1):
                emit(frame)
                self.last_live = snapshot

    def shutdown(self):
        self.closing.set()
        super().shutdown()

    @contextmanager
    def streaming(self, live):
        with self.streams:
            if self.closing.is_set():
                raise ConnectionAbortedError
            # Returning from a replay must show the current game again, even
            # when no player has moved since automatic observation stopped.
            if live and not any(self.clients.values()):
                self.last_live = None
            self.clients[threading.current_thread()] = live
        try:
            yield
        finally:
            with self.streams:
                del self.clients[threading.current_thread()]
                self.streams.notify_all()

    def server_close(self):
        self.closing.set()
        super().server_close()
        with self.streams:
            self.streams.wait_for(lambda: not self.clients, timeout=2)
        with self.lock:
            if self.session is not None:
                self.session.close()


class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def reply(self, data, status=200, mime="application/json", *, graph=False):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            GRAPH_CSP if graph else
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return (
            self.headers.get("Host") == host
            and self.headers.get("Origin", "http://" + host) == "http://" + host
        )

    def _send_frames(self, batch):
        # feed.emit writes single-line JSON objects. Preserve those bytes on
        # the hot path instead of decoding and re-encoding each decision tree.
        uid = batch[-1][0]
        rows = ",".join(payload[:-1] + ',"id":' + str(i) + "}" for i, payload in batch)
        self.wfile.write((f"id: {uid}\ndata: " + '{"frames":[' + rows + "]}\n\n").encode())

    def _stream(self, query):
        args = parse_qs(query)
        try:
            after = int(self.headers.get("Last-Event-ID") or args.get("after", ["0"])[0])
            if not 0 <= after < 2**63:
                raise ValueError
        except ValueError:
            return self.reply({"error": "无效帧号"}, 400)
        live = self.server.session is not None and args.get("live") == ["1"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(2)
        try:
            with (
                self.server.streaming(live),
                feed.subscribe() as (db, signal),
                feed.publisher() if live else nullcontext(),
            ):
                self.wfile.write(b": ready\n\n")
                self._listen(db, signal, after, live)
        except (ConnectionError, TimeoutError):
            pass
        except (ValueError, RuntimeError, OSError, ImportError, sqlite3.Error) as exc:
            try:
                payload = json.dumps({"error": str(exc)}, ensure_ascii=False)
                self.wfile.write(f"data: {payload}\n\n".encode())
            except OSError:
                pass

    def _listen(self, db, signal, after, live):
        server = self.server
        heartbeat = renewed = time.monotonic()
        check = self.fast_until = 0
        version = None
        self._prioritize(feed.payloads(db, 0, limit=1))
        while not server.closing.is_set():
            now = time.monotonic()
            if now >= check:
                # Catch up after dropped notifications or pre-SSE writers.
                latest = db.execute("PRAGMA data_version").fetchone()[0]
                if version != latest:
                    version = latest
                    batch = feed.payloads(db, after)
                    if batch:
                        after = batch[-1][0]
                        self._send_frames(batch)
                        self._prioritize(batch)
                        heartbeat = now
                check = 0 if now < self.fast_until else now + 0.25
            if now - renewed >= 120:
                feed.renew(db, signal)
                renewed = now
            if now - heartbeat >= 10:
                self.wfile.write(b": heartbeat\n\n")
                heartbeat = now
            if live:
                server.auto_read(db, after)
            delay = 0.010 if live and now >= server.driver_until else 0.25
            if now < self.fast_until:
                # On Windows select(2 ms) can sleep a whole 15.6 ms timer tick.
                # Only legacy writers need short polling bursts.
                time.sleep(0.002)
                delay = 0
            ready, _, _ = select.select([signal, self.connection], [], [], delay)
            if self.connection in ready:
                return
            if signal in ready:
                signal.recv(1)
                check = 0

    def _prioritize(self, batch):
        for _, payload in reversed(batch):
            if '"battle_id"' not in payload and '"key"' not in payload:
                continue
            frame = json.loads(payload)
            if frame.get("source") == "live" and (frame.get("battle_id") or frame.get("key")):
                age = time.time() - frame.get("published_ms", time.time() * 1000) / 1000
                hold = 2 if frame.get("stop") else 50
                self.server.driver_until = time.monotonic() + max(0, hold - age)
                self.fast_until = time.monotonic() + 10 if "published_ms" not in frame else 0
                break

    def do_GET(self):
        if not self.allowed():
            return self.reply({"error": "仅限本地"}, 403)
        url = urlsplit(self.path)
        if url.path in KNOWLEDGE:
            file, mime = KNOWLEDGE[url.path]
            try:
                data = (STATIC / file).read_bytes()
            except FileNotFoundError:
                return self.reply("知识图谱制品尚未安装".encode(), 404, "text/plain", graph=True)
            return self.reply(data, mime=mime, graph=True)
        if url.path in FILES:
            file, mime = FILES[url.path]
            data = (STATIC / file).read_bytes()
            if url.path == "/" and self.server.session is None:
                data = data.replace(b"<html ", b"<html data-desktop-feed ", 1)
            return self.reply(data, mime=mime)
        if url.path == "/api/events":
            return self._stream(url.query)
        if url.path == "/api/battles":
            try:
                return self.reply({"battles": self.server.library.battles()})
            except (OSError, ValueError) as exc:
                return self.reply({"error": str(exc)}, 400)
        if url.path == "/api/frames":
            try:
                after = int(parse_qs(url.query).get("after", ["0"])[0])
                return self.reply({"frames": frames(after)})
            except (ValueError, OverflowError):
                return self.reply({"error": "无效帧号"}, 400)
        self.reply({"error": "页面不存在"}, 404)

    def do_POST(self):
        if not self.allowed() or self.headers.get_content_type() != "application/json":
            return self.reply({"error": "仅接受本站 JSON 请求"}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 32768:
                raise ValueError("请求长度超出范围")
            payload = json.loads(self.rfile.read(length))
            if self.path == "/api/replay":
                return self.reply(replay_view(payload, library=self.server.library))
            if self.path == "/api/analyze":
                if (
                    not isinstance(payload, dict)
                    or not isinstance(payload.get("depth", 3), int)
                    or not 0 <= payload.get("depth", 3) <= 4
                ):
                    raise ValueError("试算深度限 0 到 4 张")
                frame = explain(payload)
            elif self.path == "/api/live":
                if self.server.session is None:
                    return self.reply({"error": "桌面助手已负责读取局面，请使用跟随最新"}, 409)
                with self.server.lock:
                    frame = self.server.session.dispatch({"op": "next", "record": True, "follow_strategy": True})
            else:
                return self.reply({"error": "操作不存在"}, 404)
            self.reply({"frame": emit(frame)})
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            ImportError,
            RuntimeError,
            AttributeError,
            IndexError,
        ) as exc:
            self.reply({"error": str(exc)}, 400)


def create(port=0):
    server = PanelServer(port)
    if not frames():
        for frame in demo():
            emit(frame)
    return server


def serve(port=0, launch=True):
    with create(port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(json.dumps({"panel": url}), flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    raise SystemExit(0)
