from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .history import HistoryStore
from .report import PlayerDetail, PlayerNotFoundError, Report, Summary

STATIC_DIR = Path(__file__).resolve().parent / "web"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}

MAX_UPLOAD_BYTES = 512 * 1024 * 1024
MAX_IMPORT_BYTES = 1024 * 1024
DRAIN_TIMEOUT_SECONDS = 10.0
UPLOAD_CHUNK = 64 * 1024
BEIJING_TZ = timezone(timedelta(hours=8))


def _beijing_time(timestamp: float) -> str:
    # 日志时间按本地墙钟解析；中文服日志即北京时间（UTC+8，无夏令时）。
    return datetime.fromtimestamp(timestamp, BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _default_record_name(report: Report) -> str:
    fight = next((item for item in report.fights if item.kind == "boss"), None)
    if fight is None and report.fights:
        fight = report.fights[0]
    if fight is None:
        return f"未知区域 {datetime.now(BEIJING_TZ).strftime('%Y-%m-%d %H:%M:%S')}"
    zone = fight.zone_name or "未知区域"
    return f"{zone} {_beijing_time(fight.start_time)}"


def _selection_payload(report: Report) -> dict:
    trash = [fight for fight in report.fights if fight.kind != "boss"]
    return {
        "file": report.file_name,
        "fight_count": len(report.fights),
        "boss_count": len(report.boss_fights),
        "suggested_name": _default_record_name(report),
        "bosses": [
            {
                "fight_id": fight.fight_id,
                "name": fight.name,
                "start_text": _beijing_time(fight.start_time),
                "duration": fight.duration,
            }
            for fight in report.boss_fights
        ],
        "trash": {
            "fight_count": len(trash),
            "duration": sum(fight.duration for fight in trash),
        },
    }


class _IncompleteUpload(Exception):
    pass


def _player_json(player) -> dict:
    return {
        "guid": player.guid,
        "name": player.name,
        "total": player.total,
        "share": player.share,
        "dps": player.dps,
        "class_name": player.class_name,
        "color": player.color,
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
                "crit_total": spell.crit_total,
                "normal": (
                    {
                        "total": spell.normal.total,
                        "pct": spell.normal.pct,
                        "min_hit": spell.normal.min_hit,
                        "max_hit": spell.normal.max_hit,
                        "avg_hit": spell.normal.avg_hit,
                    }
                    if spell.normal is not None
                    else None
                ),
                "crit": (
                    {
                        "total": spell.crit.total,
                        "pct": spell.crit.pct,
                        "min_hit": spell.crit.min_hit,
                        "max_hit": spell.crit.max_hit,
                        "avg_hit": spell.crit.avg_hit,
                    }
                    if spell.crit is not None
                    else None
                ),
                "misses": spell.misses,
                "miss_pct": spell.miss_pct,
                "miss_breakdown": [
                    {
                        "kind": item.kind,
                        "label": item.label,
                        "count": item.count,
                        "pct": item.pct,
                    }
                    for item in spell.miss_breakdown
                ],
            }
            for spell in detail.spells
        ],
    }


class ReportRequestHandler(BaseHTTPRequestHandler):
    server: ReportHTTPServer

    def do_GET(self) -> None:
        self._dispatch(self._route_get)

    def do_POST(self) -> None:
        self._dispatch(self._route_post)

    def _dispatch(self, route) -> None:
        try:
            route()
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

    def _report_payload_for(self, report: Report | None) -> dict:
        if report is None:
            return {
                "file": None,
                "fight_count": 0,
                "boss_count": 0,
                "scopes": [],
                "record": self.server.current_record,
            }
        return {
            "file": report.file_name,
            "fight_count": len(report.fights),
            "boss_count": len(report.boss_fights),
            "scopes": report.scope_options(),
            "record": self.server.current_record,
        }

    def _report_payload(self) -> dict:
        return self._report_payload_for(self.server.report)

    def _route_get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/report":
            self._send_json(HTTPStatus.OK, self._report_payload())
            return

        if parsed.path == "/api/pending":
            pending = self.server.pending_report
            self._send_json(
                HTTPStatus.OK,
                {"pending": _selection_payload(pending) if pending else None},
            )
            return

        if parsed.path == "/api/history":
            self._send_json(
                HTTPStatus.OK, {"records": self.server.history.list()}
            )
            return

        if parsed.path in ("/api/summary", "/api/detail"):
            if self.server.report is None:
                self._send_json(
                    HTTPStatus.CONFLICT, {"error": "请先选择日志文件"}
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

    def _route_post(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/upload":
            self._handle_upload(parsed)
            return
        if parsed.path == "/api/import":
            self._handle_import()
            return
        if parsed.path == "/api/history/load":
            self._handle_history_load()
            return
        if parsed.path == "/api/history/delete":
            self._handle_history_delete()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到"})

    def _accepts_octet_stream(self) -> bool:
        raw = self.headers.get("Content-Type", "")
        media_type = raw.split(";", 1)[0].strip().lower()
        return media_type == "application/octet-stream"

    def _discard_body(self, length: int) -> bool:
        deadline = time.monotonic() + DRAIN_TIMEOUT_SECONDS
        remaining = length
        while remaining > 0:
            if time.monotonic() > deadline:
                self.close_connection = True
                return False
            chunk = self.rfile.read(min(UPLOAD_CHUNK, remaining))
            if not chunk:
                self.close_connection = True
                return False
            remaining -= len(chunk)
        return True

    def _handle_upload(self, parsed) -> None:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self.close_connection = True
            self._send_json(
                HTTPStatus.LENGTH_REQUIRED,
                {"error": "缺少 Content-Length"},
                close=True,
            )
            return
        raw_length = raw_length.strip()
        if not (raw_length.isascii() and raw_length.isdigit()):
            # 无法解析的声明长度无法安全排空请求体，直接关闭连接。
            self.close_connection = True
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Content-Length 无效"},
                close=True,
            )
            return
        length = int(raw_length)
        if length <= 0:
            self.close_connection = True
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Content-Length 无效"},
                close=True,
            )
            return

        if self.server.loader is None:
            # 先响应再排空：客户端能立即读到错误，继续发送请求体也不会被 RST 打断。
            self.close_connection = True
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "当前服务未配置日志加载器"},
                close=True,
            )
            self._discard_body(length)
            return

        if not self._accepts_octet_stream():
            # 拒绝跨站简单表单式 POST；先响应再排空，避免客户端收不到 415。
            self.close_connection = True
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "Content-Type 必须为 application/octet-stream"},
                close=True,
            )
            self._discard_body(length)
            return

        if length > MAX_UPLOAD_BYTES:
            # 先响应再排空，顺序客户端可在写完请求体后仍读到 413。
            self.close_connection = True
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "日志文件过大，最大 512 MB"},
                close=True,
            )
            self._discard_body(length)
            return

        raw_name = self._query_value(parsed, "name", "") or ""
        name = Path(raw_name.replace("\\", "/")).name or "uploaded.txt"

        temp_path: Path | None = None
        try:
            try:
                with tempfile.NamedTemporaryFile(
                    delete=False, suffix=".txt"
                ) as handle:
                    temp_path = Path(handle.name)
                    remaining = length
                    while remaining > 0:
                        chunk = self.rfile.read(min(UPLOAD_CHUNK, remaining))
                        if not chunk:
                            raise _IncompleteUpload
                        handle.write(chunk)
                        remaining -= len(chunk)
            except ConnectionError:
                raise
            except _IncompleteUpload:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "上传内容不完整"}
                )
                return
            except OSError as error:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": f"无法保存上传内容：{error}"},
                )
                return

            try:
                with self.server.load_lock:
                    report = self.server.loader(str(temp_path), name)
                    if not isinstance(report, Report):
                        self._send_json(
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                            {"error": "服务器内部错误：日志加载器返回了无效报告"},
                        )
                        return
                    self.server.pending_report = report
            except (ValueError, OSError) as error:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": f"无法解析日志：{error}"}
                )
                return

            self._send_json(HTTPStatus.OK, _selection_payload(report))
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _read_json_body(self) -> dict | None:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self.close_connection = True
            self._send_json(
                HTTPStatus.LENGTH_REQUIRED,
                {"error": "缺少 Content-Length"},
                close=True,
            )
            return None
        raw_length = raw_length.strip()
        if not (raw_length.isascii() and raw_length.isdigit()):
            self.close_connection = True
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Content-Length 无效"},
                close=True,
            )
            return None
        length = int(raw_length)
        if length <= 0:
            self.close_connection = True
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Content-Length 无效"},
                close=True,
            )
            return None
        if length > MAX_IMPORT_BYTES:
            self.close_connection = True
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "请求参数过大"},
                close=True,
            )
            return None

        body = self.rfile.read(length)
        if len(body) != length:
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "请求参数不完整"}
            )
            return None

        media_type = (
            self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        )
        if media_type != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "Content-Type 必须为 application/json"},
            )
            return None

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "请求参数不是有效的 JSON"}
            )
            return None
        if not isinstance(payload, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "请求参数格式错误"}
            )
            return None
        return payload

    def _handle_import(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return

        bosses = payload.get("bosses", [])
        if not isinstance(bosses, list) or any(
            isinstance(item, bool) or not isinstance(item, int) for item in bosses
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "bosses 必须是战斗编号列表"}
            )
            return
        include_trash = payload.get("include_trash", True)
        if not isinstance(include_trash, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "include_trash 必须是布尔值"}
            )
            return
        name = payload.get("name", "")
        if name is None:
            name = ""
        if not isinstance(name, str):
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "name 必须是字符串"}
            )
            return
        name = name.strip()
        if len(name) > 200:
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "战斗记录名称过长"}
            )
            return

        selected_ids = set(bosses)
        with self.server.load_lock:
            pending = self.server.pending_report
            if pending is None:
                self._send_json(
                    HTTPStatus.CONFLICT, {"error": "请先上传日志文件"}
                )
                return
            known_ids = {fight.fight_id for fight in pending.boss_fights}
            if not selected_ids <= known_ids:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "包含未知的首领战编号"}
                )
                return
            report = pending.select(selected_ids, include_trash)
            record = self.server.history.save(
                report, name or _default_record_name(report)
            )
            self.server.report = report
            self.server.pending_report = None
            self.server.current_record = record

        self._send_json(HTTPStatus.OK, self._report_payload_for(report))

    def _handle_history_load(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        record_id = payload.get("id")
        if not isinstance(record_id, str) or not record_id:
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "缺少历史战斗记录编号"}
            )
            return
        loaded = self.server.history.load(record_id)
        if loaded is None:
            self._send_json(
                HTTPStatus.NOT_FOUND, {"error": "历史战斗记录不存在"}
            )
            return
        record, report = loaded
        with self.server.load_lock:
            self.server.report = report
            self.server.pending_report = None
            self.server.current_record = record
        self._send_json(HTTPStatus.OK, self._report_payload_for(report))

    def _handle_history_delete(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        record_id = payload.get("id")
        if not isinstance(record_id, str) or not record_id:
            self._send_json(
                HTTPStatus.BAD_REQUEST, {"error": "缺少历史战斗记录编号"}
            )
            return
        if not self.server.history.delete(record_id):
            self._send_json(
                HTTPStatus.NOT_FOUND, {"error": "历史战斗记录不存在"}
            )
            return
        with self.server.load_lock:
            current = self.server.current_record
            if current is not None and current.get("id") == record_id:
                self.server.report = None
                self.server.current_record = None
        self._send_json(HTTPStatus.OK, {"deleted": True})

    def _query_value(self, parsed, name: str, default: str | None) -> str | None:
        values = parse_qs(parsed.query).get(name)
        return values[0] if values else default

    def _send_json(
        self, status: HTTPStatus, payload: dict, close: bool = False
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if close:
            self.send_header("Connection", "close")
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

    def __init__(
        self,
        address,
        report: Report | None = None,
        loader=None,
        history_path=None,
    ) -> None:
        # 必须在 super().__init__ 之前创建：bind 失败时 socketserver 会调用
        # server_close()，那里需要关闭历史数据库连接。
        self.history = HistoryStore(history_path)
        super().__init__(address, ReportRequestHandler)
        self.report = report
        self.pending_report: Report | None = None
        self.current_record: dict | None = None
        self.loader = loader
        self.load_lock = threading.Lock()

    def handle_error(self, request, client_address) -> None:
        # 客户端中途断开（浏览器取消、连接重置）不是服务端错误，静默忽略。
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)

    def server_close(self) -> None:
        super().server_close()
        self.history.close()


def serve(
    report: Report | None = None,
    port: int = 8765,
    open_browser: bool = True,
    loader=None,
    history_path=None,
) -> int:
    if not 1 <= port <= 65535:
        print("--port 必须在 1 到 65535 之间", file=sys.stderr)
        return 2
    try:
        server = ReportHTTPServer(
            ("127.0.0.1", port), report, loader, history_path
        )
    except OSError as error:
        print(f"无法启动本地服务：{error}", file=sys.stderr)
        return 2

    url = f"http://127.0.0.1:{server.server_port}/"
    if report is None:
        print(f"服务已启动：{url}", flush=True)
    else:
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
