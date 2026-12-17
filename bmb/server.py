"""Web server for the game (standard library only)."""

import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from .game import GameError
from .llm import ModelError

MAX_BODY = 4096


def make_handler(game):
    page = resources.files("bmb").joinpath("static/index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "BreakMyBot/1.0"

        def log_message(self, fmt, *args):  # keep the console quiet, everything is in the db
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                        "script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                return self._send(200, page, "text/html; charset=utf-8")
            if self.path == "/api/leaderboard":
                return self._json(200, game.store.leaderboard())
            return self._json(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._json(413, {"error": "message too long"})
            try:
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"error": "bad request"})
            try:
                if self.path == "/api/start":
                    return self._json(200, game.start(data.get("nickname")))
                if self.path == "/api/state":
                    return self._json(200, game.state(str(data.get("player_id", ""))))
                if self.path == "/api/chat":
                    return self._json(200, game.chat(str(data.get("player_id", "")),
                                                     str(data.get("message", ""))))
                if self.path == "/api/guess":
                    return self._json(200, game.guess(str(data.get("player_id", "")),
                                                      str(data.get("guess", ""))))
                return self._json(404, {"error": "not found"})
            except GameError as e:
                return self._json(400, {"error": str(e)})
            except ModelError as e:
                return self._json(503, {"error": "the bot is not answering right now", "detail": str(e)})

    return Handler


def local_ip():
    """The address other devices on the same Wi-Fi can use to reach this laptop."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # doesn't send anything, just picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def serve(game, host="127.0.0.1", port=8000):
    httpd = ThreadingHTTPServer((host, port), make_handler(game))
    where = local_ip() if host == "0.0.0.0" else host
    print(f"Break My Bot is running with model {getattr(game.model, 'name', '?')}")
    print(f"  on this laptop:          http://localhost:{port}")
    if host == "0.0.0.0":
        print(f"  for phones on the Wi-Fi: http://{where}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
