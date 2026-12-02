import contextlib
import io
import json
import socket
import threading
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from wowlog.report import Fight, Report, build_report
from wowlog.roster import Roster
from wowlog.stats import ActorStat, SessionStat, SpellStat
from wowlog.web_server import ReportHTTPServer, serve


def sample_report() -> Report:
    spell = SpellStat(
        spell_id=1,
        spell_name="火球术",
        total=100,
        hits=2,
        casts=1,
        crits=1,
    )
    zero = SpellStat(spell_id=2, spell_name="标记", total=0, hits=0, casts=0, crits=0)
    actor = ActorStat("Player-1", "我-服务器", total=100)
    actor.spells[(1, "火球术")] = spell
    actor.spells[(2, "标记")] = zero
    stat = SessionStat("首领", 0.0, 10.0, [actor], 100)
    fight = Fight(1, "boss", "首领", "黑石塔", 0.0, 10.0, stat)
    return Report("log.txt", [fight])


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


UPLOAD_LOG = (
    '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1\n'
    "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0\n"
    '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229\n'
    '12/1/2026 22:23:08.0000  SPELL_DAMAGE,Player-1,"我-服务器",0x512,0x80000000,'
    'Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,'
    "0000000000000000,100,100," + ",".join(["0"] * 15) + ",500,0,-1,4,0,0,0,nil,nil,nil,ST\n"
    '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000\n'
).encode("utf-8")


def upload(base: str, name: str, body: bytes):
    request = Request(
        f"{base}/api/upload?name={quote(name)}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/octet-stream"},
    )
    with urlopen(request, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


class WebServerTest(unittest.TestCase):
    def setUp(self):
        self.server = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _get(self, path: str):
        with urlopen(self.base + path, timeout=5) as response:
            return (
                response.status,
                response.headers.get_content_type(),
                response.read(),
            )

    def test_report_endpoint_lists_scopes(self):
        status, content_type, body = self._get("/api/report")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "application/json")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["file"], "log.txt")
        self.assertEqual(payload["fight_count"], 1)
        self.assertEqual(payload["boss_count"], 1)
        self.assertEqual([scope["id"] for scope in payload["scopes"]], ["all", "boss", "fight:1"])

    def test_summary_endpoint(self):
        status, _, body = self._get("/api/summary?scope=boss")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["total"], 100)
        self.assertAlmostEqual(payload["duration"], 10.0)
        self.assertEqual(payload["players"][0]["name"], "我-服务器")
        self.assertAlmostEqual(payload["players"][0]["dps"], 10.0)

    def test_detail_endpoint(self):
        status, _, body = self._get("/api/detail?scope=boss&player=Player-1")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["player"]["guid"], "Player-1")
        self.assertEqual(payload["spells"][0]["name"], "火球术")
        self.assertEqual(payload["spells"][0]["casts"], 1)
        self.assertEqual(payload["spells"][0]["hits"], 2)
        self.assertAlmostEqual(payload["spells"][0]["crit_pct"], 50.0)

    def test_unknown_scope_returns_400(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/summary?scope=nope", timeout=5)
        self.assertEqual(caught.exception.code, 400)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("未知统计范围", payload["error"])

    def test_unknown_player_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/detail?scope=boss&player=Player-404", timeout=5)
        self.assertEqual(caught.exception.code, 404)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("找不到玩家", payload["error"])

    def test_static_files_are_served(self):
        status, content_type, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html")
        self.assertIn("战斗日志伤害分析", body.decode("utf-8"))

        status, content_type, body = self._get("/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/javascript")
        self.assertIn("selectScope", body.decode("utf-8"))

        status, content_type, _ = self._get("/style.css")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/css")

    def test_unknown_path_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/missing", timeout=5)
        self.assertEqual(caught.exception.code, 404)

    def test_detail_null_fields_for_zero_count_spell(self):
        status, _, body = self._get("/api/detail?scope=boss&player=Player-1")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        spell = payload["spells"][-1]
        self.assertEqual(spell["name"], "标记")
        self.assertIsNone(spell["avg_cast"])
        self.assertIsNone(spell["avg_hit"])
        self.assertIsNone(spell["crit_pct"])

    def test_serve_returns_2_when_port_in_use(self):
        first = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        try:
            err = io.StringIO()
            with patch.object(
                ReportHTTPServer, "serve_forever", side_effect=AssertionError("should not serve")
            ):
                with contextlib.redirect_stderr(err):
                    code = serve(sample_report(), port=first.server_port, open_browser=False)
            self.assertEqual(code, 2)
            self.assertIn("无法启动本地服务", err.getvalue())
        finally:
            first.server_close()

    def test_serve_rejects_out_of_range_port(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            exit_code = serve(sample_report(), port=70000, open_browser=False)
        self.assertEqual(exit_code, 2)
        self.assertIn("--port", stderr.getvalue())

    def test_internal_error_returns_500_json(self):
        with patch.object(Report, "summary", side_effect=RuntimeError("boom")):
            with self.assertRaises(HTTPError) as caught:
                urlopen(self.base + "/api/summary?scope=all", timeout=5)
        self.assertEqual(caught.exception.code, 500)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("服务器内部错误", payload["error"])

    def test_serve_browser_option(self):
        with (
            mock.patch.object(ReportHTTPServer, "serve_forever", lambda self: None),
            mock.patch("wowlog.web_server.webbrowser.open") as browser_open,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            first = serve(sample_report(), port=free_port(), open_browser=False)
            self.assertEqual(first, 0)
            browser_open.assert_not_called()

            second = serve(sample_report(), port=free_port(), open_browser=True)
            self.assertEqual(second, 0)
            browser_open.assert_called_once()


class EmptyReportTest(unittest.TestCase):
    def setUp(self):
        self.server = ReportHTTPServer(("127.0.0.1", 0), None)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_report_endpoint_is_empty(self):
        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)
            payload = json.loads(response.read().decode("utf-8"))
        self.assertEqual(
            payload,
            {"file": None, "fight_count": 0, "boss_count": 0, "scopes": []},
        )

    def test_summary_requires_file(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/summary?scope=all", timeout=5)
        self.assertEqual(caught.exception.code, 409)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("请先选择日志文件", payload["error"])

    def test_detail_requires_file(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/detail?scope=all&player=x", timeout=5)
        self.assertEqual(caught.exception.code, 409)


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.loaded_paths = []

        def loader(path: str, file_name: str):
            self.loaded_paths.append(path)
            return build_report(path, Roster("我-服务器"), file_name=file_name)

        self.server = ReportHTTPServer(("127.0.0.1", 0), None, loader=loader)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_upload_then_summary_and_detail(self):
        status, payload = upload(self.base, "日志.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "日志.txt")
        self.assertEqual(payload["boss_count"], 1)

        with urlopen(self.base + "/api/summary?scope=boss", timeout=5) as response:
            summary = json.loads(response.read().decode("utf-8"))
        self.assertEqual(summary["total"], 500)

        detail_url = f"{self.base}/api/detail?scope=boss&player=Player-1"
        with urlopen(detail_url, timeout=5) as response:
            detail = json.loads(response.read().decode("utf-8"))
        self.assertEqual(detail["spells"][0]["name"], "火球术")

        self.assertEqual(len(self.loaded_paths), 1)
        self.assertFalse(Path(self.loaded_paths[0]).exists())

    def test_second_upload_replaces_report(self):
        upload(self.base, "one.txt", UPLOAD_LOG)
        status, payload = upload(self.base, "two.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "two.txt")

    def test_upload_without_loader_returns_400(self):
        server = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with self.assertRaises(HTTPError) as caught:
                upload(base, "x.txt", UPLOAD_LOG)
            self.assertEqual(caught.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_oversized_upload_returns_413(self):
        with patch("wowlog.web_server.MAX_UPLOAD_BYTES", 10):
            with self.assertRaises(HTTPError) as caught:
                upload(self.base, "big.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 413)

    def test_missing_content_length_returns_411(self):
        import http.client

        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=5
        )
        try:
            connection.putrequest("POST", "/api/upload?name=x.txt")
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 411)
        finally:
            connection.close()

    def test_parse_failure_returns_400_and_server_stays_up(self):
        def broken_loader(path: str, file_name: str):
            raise OSError("bad log")

        self.server.loader = broken_loader
        with self.assertRaises(HTTPError) as caught:
            upload(self.base, "bad.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 400)

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)
