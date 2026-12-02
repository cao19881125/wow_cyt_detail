from __future__ import annotations

import json
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .report import PlayerDetail, PlayerNotFoundError, Report, Summary

STATIC_DIR = Path(__file__).resolve().parent / "web"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def _player_json(player) -> dict:
    return {
        "guid": player.guid,
        "name": player.name,
        "total": player.total,
        "share": player.share,
        "dps": player.dps,
    }


def _summary_json(summary: Summary) -> dict:
    return {
        "scope_id": summary.scope_id,
        "scope_label": summary.scope_label,
        "duration": summary.duration,
        "total": summary.total,
        "players": [_player_json(player) for player in summary.players],
    }


def _detail_json(detail: PlayerDetail) -> dict:
    return {
        "player": _player_json(detail.player),
        "duration": detail.duration,
        "spells": [
            {
                "spell_id": spell.spell_id,
                "name": spell.name,
                "total": spell.total,
                "share": spell.share,
                "casts": spell.casts,
                "avg_cast": spell.avg_cast,
                "hits": spell.hits,
                "avg_hit": spell.avg_hit,
                "crit_pct": spell.crit_pct,
                "dps": spell.dps,
            }
            for spell in detail.spells
        ],
    }


class ReportRequestHandler(BaseHTTPRequestHandler):
    server: ReportHTTPServer

    def do_GET(self) -> None:
        try:
            self._route_get()
        except ConnectionError:
            pass
        except Exception as error:
            try:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": f"服务器内部错误：{error}"},
                )
            except OSError:
                pass

    def _route_get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/report":
            self._send_json(
                HTTPStatus.OK,
                {
                    "file": self.server.report.file_name,
                    "fight_count": len(self.server.report.fights),
                    "boss_count": len(self.server.report.boss_fights),
                    "scopes": self.server.report.scope_options(),
                },
            )
            return

        if parsed.path == "/api/summary":
            scope = self._query_value(parsed, "scope", "all")
            try:
                summary = self.server.report.summary(scope)
            except ValueError as error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            self._send_json(HTTPStatus.OK, _summary_json(summary))
            return

        if parsed.path == "/api/detail":
            scope = self._query_value(parsed, "scope", "all")
            player = self._query_value(parsed, "player", None)
            if not player:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "缺少 player 参数"}
                )
                return
            try:
                detail = self.server.report.detail(scope, player)
            except ValueError as error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            except PlayerNotFoundError as error:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(error)})
                return
            self._send_json(HTTPStatus.OK, _detail_json(detail))
            return

        static = STATIC_FILES.get(parsed.path)
        if static is not None:
            self._send_static(*static)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到"})

    def _query_value(self, parsed, name: str, default: str | None) -> str | None:
        values = parse_qs(parsed.query).get(name)
        return values[0] if values else default

    def _send_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            return

    def _send_static(self, filename: str, content_type: str) -> None:
        path = STATIC_DIR / filename
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到"})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            return

    def log_message(self, format: str, *args) -> None:
        pass


class ReportHTTPServer(ThreadingHTTPServer):
    # Windows 的 SO_REUSEADDR 允许抢占仍在监听的端口，会让端口冲突被静默忽略，
    # 因此仅在非 Windows 平台启用地址复用。
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False

    def __init__(self, address, report: Report) -> None:
        super().__init__(address, ReportRequestHandler)
        self.report = report


def serve(report: Report, port: int = 8765, open_browser: bool = True) -> int:
    if not 1 <= port <= 65535:
        print("--port 必须在 1 到 65535 之间", file=sys.stderr)
        return 2
    try:
        server = ReportHTTPServer(("127.0.0.1", port), report)
    except OSError as error:
        print(f"无法启动本地服务：{error}", file=sys.stderr)
        return 2

    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"报告已生成：{url}", flush=True)
    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
