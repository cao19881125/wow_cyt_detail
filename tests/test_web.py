import contextlib
import http.client
import io
import json
import socket
import tempfile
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
        crit_total=60,
        normal_total=40,
        normal_hits=1,
        normal_max_hit=40,
        normal_min_hit=40,
        crit_hits=1,
        crit_max_hit=60,
        crit_min_hit=60,
    )
    spell.misses.update({"MISS": 2, "DODGE": 1})
    zero = SpellStat(spell_id=2, spell_name="标记", total=0, hits=0, casts=0, crits=0)
    actor = ActorStat("Player-1", "我-服务器", total=100, class_name="PRIEST")
    actor.spells[(1, "火球术")] = spell
    actor.spells[(2, "标记")] = zero
    stat = SessionStat("首领", 0.0, 10.0, [actor], 100)
    fight = Fight(1, "boss", "首领", "黑石塔", 0.0, 10.0, stat)
    return Report("log.txt", [fight], {"Player-1": "PRIEST"})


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

SECOND_LOG = (
    '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1\n'
    "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0\n"
    '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"二号首领",1,5,229\n'
    '12/1/2026 22:23:08.0000  SPELL_DAMAGE,Player-1,"我-服务器",0x512,0x80000000,'
    'Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,'
    "0000000000000000,100,100," + ",".join(["0"] * 15) + ",900,0,-1,4,0,0,0,nil,nil,nil,ST\n"
    '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"二号首领",1,5,1,9000\n'
).encode("utf-8")


def log_damage(timestamp: str, amount: int) -> str:
    return (
        f"{timestamp}  SPELL_DAMAGE,Player-1,\"我-服务器\",0x512,0x80000000,"
        'Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,'
        "0000000000000000,100,100,"
        + ",".join(["0"] * 15)
        + f",{amount},0,-1,4,0,0,0,nil,nil,nil,ST\n"
    )


MULTI_LOG = (
    '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1\n'
    "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0\n"
    + log_damage("12/1/2026 22:23:07.0000", 300)
    + log_damage("12/1/2026 22:23:11.0000", 100)
    + '12/1/2026 22:23:20.0000  ENCOUNTER_START,1,"首领一",1,5,229\n'
    + log_damage("12/1/2026 22:23:21.0000", 500)
    + '12/1/2026 22:23:24.0000  ENCOUNTER_END,1,"首领一",1,5,1,3000\n'
    + '12/1/2026 22:23:30.0000  ENCOUNTER_START,2,"首领二",1,5,229\n'
    + log_damage("12/1/2026 22:23:31.0000", 700)
    + '12/1/2026 22:23:34.0000  ENCOUNTER_END,2,"首领二",1,5,1,3000\n'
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


def post_json(base: str, path: str, payload: dict):
    body = json.dumps(payload).encode("utf-8")
    request = Request(
        f"{base}{path}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def import_fights(
    base: str, bosses, include_trash: bool = True, name: str | None = None
):
    payload = {"bosses": bosses, "include_trash": include_trash}
    if name is not None:
        payload["name"] = name
    return post_json(base, "/api/import", payload)


def raw_post(port: int, path: str, headers, body: bytes = b""):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.putrequest("POST", path)
        for header, value in headers:
            connection.putheader(header, value)
        connection.endheaders()
        if body:
            connection.send(body)
        response = connection.getresponse()
        data = response.read()
        return response.status, json.loads(data.decode("utf-8"))
    finally:
        connection.close()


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
        self.assertEqual(payload["players"][0]["class_name"], "PRIEST")
        self.assertEqual(payload["players"][0]["color"], "#FFFFFF")

    def test_detail_endpoint(self):
        status, _, body = self._get("/api/detail?scope=boss&player=Player-1")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["player"]["guid"], "Player-1")
        self.assertEqual(payload["spells"][0]["name"], "火球术")
        self.assertEqual(payload["spells"][0]["casts"], 1)
        self.assertEqual(payload["spells"][0]["hits"], 2)
        self.assertAlmostEqual(payload["spells"][0]["crit_pct"], 50.0)
        self.assertEqual(payload["spells"][0]["crit_total"], 60)
        self.assertEqual(
            payload["spells"][0]["normal"],
            {
                "total": 40,
                "pct": 40.0,
                "min_hit": 40,
                "max_hit": 40,
                "avg_hit": 40.0,
            },
        )
        self.assertEqual(
            payload["spells"][0]["crit"],
            {
                "total": 60,
                "pct": 60.0,
                "min_hit": 60,
                "max_hit": 60,
                "avg_hit": 60.0,
            },
        )
        self.assertEqual(payload["spells"][0]["misses"], 3)
        self.assertAlmostEqual(payload["spells"][0]["miss_pct"], 60.0)
        self.assertEqual(
            [
                (item["kind"], item["label"], item["count"])
                for item in payload["spells"][0]["miss_breakdown"]
            ],
            [("MISS", "未命中", 2), ("DODGE", "躲闪", 1)],
        )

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

    def test_page_has_log_picker(self):
        _, _, body = self._get("/")
        text = body.decode("utf-8")
        self.assertIn('id="pick-file"', text)
        self.assertIn('id="log-file"', text)
        self.assertIn('id="damage-tooltip"', text)
        self.assertIn('type="button"', text)
        self.assertIn('accept=".txt,text/plain"', text)
        self.assertIn("hidden", text)

    def test_app_js_uploads_log(self):
        _, _, body = self._get("/app.js")
        text = body.decode("utf-8")
        self.assertIn("/api/upload", text)
        self.assertIn('"POST"', text)
        self.assertIn("application/octet-stream", text)
        self.assertIn("encodeURIComponent(file.name)", text)
        self.assertIn("pick-file", text)
        self.assertIn("log-file", text)

    def test_app_js_uses_class_color_and_miss_column(self):
        _, _, body = self._get("/app.js")
        text = body.decode("utf-8")
        self.assertIn("player.color", text)
        self.assertIn("miss_breakdown", text)
        self.assertIn(">Miss<", text)
        self.assertIn("crit_total", text)
        self.assertIn("bar-normal", text)
        self.assertIn("bar-crit", text)
        self.assertIn("普通伤害", text)
        self.assertIn("暴击伤害", text)
        self.assertIn("wireSpellTooltips", text)
        self.assertIn("damage-tooltip", text)

    def test_app_js_reports_upload_progress(self):
        _, _, body = self._get("/app.js")
        text = body.decode("utf-8")
        self.assertIn("XMLHttpRequest", text)
        self.assertIn('upload.addEventListener("progress"', text)
        self.assertIn("upload-progress", text)
        _, _, css = self._get("/style.css")
        css_text = css.decode("utf-8")
        self.assertIn(".upload-progress", css_text)
        self.assertIn(".bar-normal", css_text)
        self.assertIn(".bar-crit", css_text)
        self.assertIn(".damage-tooltip", css_text)

    def test_app_js_has_fight_selection_table(self):
        _, _, body = self._get("/app.js")
        text = body.decode("utf-8")
        self.assertIn("renderFightSelection", text)
        self.assertIn("select-all-fights", text)
        self.assertIn("fight-checkbox", text)
        self.assertIn("import-fights", text)
        self.assertIn("/api/import", text)
        self.assertIn("战斗时间（北京时间）", text)
        _, _, css = self._get("/style.css")
        css_text = css.decode("utf-8")
        self.assertIn(".fight-select-actions", css_text)
        self.assertIn(".import-btn", css_text)

    def test_page_has_history_controls(self):
        _, _, body = self._get("/")
        text = body.decode("utf-8")
        self.assertIn('id="history-select"', text)
        self.assertIn('id="delete-record"', text)
        self.assertIn('id="delete-confirm"', text)
        self.assertIn('id="confirm-delete"', text)
        _, _, js = self._get("/app.js")
        js_text = js.decode("utf-8")
        self.assertIn("loadHistoryRecord", js_text)
        self.assertIn("/api/history/load", js_text)
        self.assertIn("/api/history/delete", js_text)
        self.assertIn("deleteCurrentRecord", js_text)
        self.assertIn("suggested_name", js_text)
        self.assertIn("record-name", js_text)
        _, _, css = self._get("/style.css")
        css_text = css.decode("utf-8")
        self.assertIn(".history-select-label", css_text)
        self.assertIn(".confirm-overlay", css_text)

    def test_history_endpoint_is_empty(self):
        with urlopen(self.base + "/api/history", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertEqual(payload, {"records": []})

    def test_zero_fight_report_is_served(self):
        server = ReportHTTPServer(("127.0.0.1", 0), Report("empty.txt", []))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base + "/api/report", timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload["file"], "empty.txt")
            self.assertEqual(payload["fight_count"], 0)
            self.assertEqual(payload["boss_count"], 0)
            self.assertTrue(payload["scopes"])
            self.assertEqual(
                [scope["id"] for scope in payload["scopes"]], ["all", "boss"]
            )
            with urlopen(base + "/api/summary?scope=all", timeout=5) as response:
                summary = json.loads(response.read().decode("utf-8"))
            self.assertEqual(summary["total"], 0)
            self.assertEqual(summary["players"], [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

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

    def test_server_suppresses_connection_errors(self):
        server = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        try:
            stderr = io.StringIO()
            try:
                raise ConnectionResetError()
            except ConnectionResetError:
                with contextlib.redirect_stderr(stderr):
                    server.handle_error(None, ("127.0.0.1", 0))
            self.assertEqual(stderr.getvalue(), "")
        finally:
            server.server_close()

    def test_serve_prints_started_message_without_report(self):
        stdout = io.StringIO()
        with (
            mock.patch.object(ReportHTTPServer, "serve_forever", lambda self: None),
            mock.patch("wowlog.web_server.webbrowser.open"),
            contextlib.redirect_stdout(stdout),
        ):
            exit_code = serve(report=None, port=free_port(), open_browser=False)
        self.assertEqual(exit_code, 0)
        self.assertIn("服务已启动", stdout.getvalue())

    def test_serve_prints_generated_message_with_report(self):
        stdout = io.StringIO()
        with (
            mock.patch.object(ReportHTTPServer, "serve_forever", lambda self: None),
            mock.patch("wowlog.web_server.webbrowser.open"),
            contextlib.redirect_stdout(stdout),
        ):
            exit_code = serve(sample_report(), port=free_port(), open_browser=False)
        self.assertEqual(exit_code, 0)
        self.assertIn("报告已生成", stdout.getvalue())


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
            {
                "file": None,
                "fight_count": 0,
                "boss_count": 0,
                "scopes": [],
                "record": None,
            },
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

    def test_upload_then_select_and_import(self):
        status, selection = upload(self.base, "日志.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(selection["file"], "日志.txt")
        self.assertEqual(selection["boss_count"], 1)
        boss = selection["bosses"][0]
        self.assertEqual(boss["fight_id"], 1)
        self.assertEqual(boss["name"], "首领")
        self.assertRegex(
            boss["start_text"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"
        )
        self.assertAlmostEqual(boss["duration"], 3.0)
        self.assertEqual(selection["trash"]["fight_count"], 0)

        # 上传后只生成待导入报告，当前报告仍为空。
        with urlopen(self.base + "/api/report", timeout=5) as response:
            report = json.loads(response.read().decode("utf-8"))
        self.assertIsNone(report["file"])
        with urlopen(self.base + "/api/pending", timeout=5) as response:
            pending = json.loads(response.read().decode("utf-8"))
        self.assertEqual(pending["pending"]["file"], "日志.txt")
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/summary?scope=boss", timeout=5)
        self.assertEqual(caught.exception.code, 409)

        status, report = import_fights(self.base, [1])
        self.assertEqual(status, 200)
        self.assertEqual(report["file"], "日志.txt")
        self.assertEqual(report["boss_count"], 1)
        self.assertEqual(
            [scope["label"] for scope in report["scopes"][2:]], ["首领（00:03）"]
        )

        with urlopen(self.base + "/api/summary?scope=boss", timeout=5) as response:
            summary = json.loads(response.read().decode("utf-8"))
        self.assertEqual(summary["total"], 500)

        detail_url = f"{self.base}/api/detail?scope=boss&player=Player-1"
        with urlopen(detail_url, timeout=5) as response:
            detail = json.loads(response.read().decode("utf-8"))
        self.assertEqual(detail["spells"][0]["name"], "火球术")

        with urlopen(self.base + "/api/pending", timeout=5) as response:
            pending = json.loads(response.read().decode("utf-8"))
        self.assertIsNone(pending["pending"])

        self.assertEqual(len(self.loaded_paths), 1)
        self.assertFalse(Path(self.loaded_paths[0]).exists())

    def test_import_can_select_subset_and_toggle_trash(self):
        status, selection = upload(self.base, "multi.txt", MULTI_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(
            [(boss["fight_id"], boss["name"]) for boss in selection["bosses"]],
            [(1, "首领一"), (2, "首领二")],
        )
        self.assertEqual(selection["trash"]["fight_count"], 1)
        self.assertAlmostEqual(selection["trash"]["duration"], 4.0)

        status, report = import_fights(self.base, [2], include_trash=False)
        self.assertEqual(status, 200)
        self.assertEqual(report["boss_count"], 1)
        self.assertEqual(report["fight_count"], 1)
        self.assertEqual(
            [scope["id"] for scope in report["scopes"]], ["all", "boss", "fight:2"]
        )
        with urlopen(self.base + "/api/summary?scope=all", timeout=5) as response:
            self.assertEqual(json.loads(response.read())["total"], 700)

        status, _ = upload(self.base, "multi.txt", MULTI_LOG)
        self.assertEqual(status, 200)
        status, report = import_fights(self.base, [1], include_trash=True)
        self.assertEqual(status, 200)
        self.assertEqual(report["fight_count"], 2)
        with urlopen(self.base + "/api/summary?scope=all", timeout=5) as response:
            self.assertEqual(json.loads(response.read())["total"], 900)
        with urlopen(self.base + "/api/summary?scope=boss", timeout=5) as response:
            self.assertEqual(json.loads(response.read())["total"], 500)

    def test_import_saves_and_loads_history(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        status, report = import_fights(self.base, [1], name="自定义战斗")
        self.assertEqual(status, 200)
        record = report["record"]
        self.assertEqual(record["name"], "自定义战斗")
        self.assertTrue(record["id"])

        with urlopen(self.base + "/api/history", timeout=5) as response:
            records = json.loads(response.read().decode("utf-8"))["records"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], record["id"])
        self.assertEqual(records[0]["name"], "自定义战斗")

        status, loaded = post_json(
            self.base, "/api/history/load", {"id": record["id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(loaded["record"]["id"], record["id"])
        self.assertEqual(loaded["fight_count"], 1)
        with urlopen(self.base + "/api/summary?scope=all", timeout=5) as response:
            self.assertEqual(json.loads(response.read())["total"], 500)

        upload(self.base, "日志.txt", UPLOAD_LOG)
        status, second = import_fights(self.base, [1], name="自定义战斗")
        self.assertEqual(status, 200)
        self.assertNotEqual(second["record"]["id"], record["id"])
        with urlopen(self.base + "/api/history", timeout=5) as response:
            self.assertEqual(
                len(json.loads(response.read().decode("utf-8"))["records"]), 2
            )

    def test_import_default_name_uses_zone_and_time(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        status, report = import_fights(self.base, [1], name="")
        self.assertEqual(status, 200)
        self.assertRegex(
            report["record"]["name"],
            r"^黑石塔 \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$",
        )

    def test_delete_history_record_clears_current_view(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        _, report = import_fights(self.base, [1])
        record_id = report["record"]["id"]

        status, payload = post_json(
            self.base, "/api/history/delete", {"id": record_id}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["deleted"])
        with urlopen(self.base + "/api/report", timeout=5) as response:
            current = json.loads(response.read().decode("utf-8"))
        self.assertIsNone(current["file"])
        self.assertIsNone(current["record"])
        with urlopen(self.base + "/api/history", timeout=5) as response:
            self.assertEqual(
                json.loads(response.read().decode("utf-8"))["records"], []
            )
        with self.assertRaises(HTTPError) as caught:
            post_json(self.base, "/api/history/load", {"id": record_id})
        self.assertEqual(caught.exception.code, 404)

    def test_history_persists_across_server_restart(self):
        def loader(path: str, file_name: str):
            return build_report(path, Roster("我-服务器"), file_name=file_name)

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "history.db"
            first = ReportHTTPServer(
                ("127.0.0.1", 0), None, loader=loader, history_path=db_path
            )
            first_thread = threading.Thread(
                target=first.serve_forever, daemon=True
            )
            first_thread.start()
            first_base = f"http://127.0.0.1:{first.server_port}"
            try:
                upload(first_base, "日志.txt", UPLOAD_LOG)
                _, report = import_fights(
                    first_base, [1], name="持久化测试"
                )
                record_id = report["record"]["id"]
            finally:
                first.shutdown()
                first.server_close()
                first_thread.join(timeout=2)

            second = ReportHTTPServer(
                ("127.0.0.1", 0), None, history_path=db_path
            )
            second_thread = threading.Thread(
                target=second.serve_forever, daemon=True
            )
            second_thread.start()
            second_base = f"http://127.0.0.1:{second.server_port}"
            try:
                with urlopen(
                    second_base + "/api/history", timeout=5
                ) as response:
                    records = json.loads(response.read().decode("utf-8"))[
                        "records"
                    ]
                self.assertEqual(records[0]["name"], "持久化测试")
                status, loaded = post_json(
                    second_base, "/api/history/load", {"id": record_id}
                )
                self.assertEqual(status, 200)
                self.assertEqual(loaded["record"]["name"], "持久化测试")
                with urlopen(
                    second_base + "/api/summary?scope=all", timeout=5
                ) as response:
                    self.assertEqual(
                        json.loads(response.read())["total"], 500
                    )
            finally:
                second.shutdown()
                second.server_close()
                second_thread.join(timeout=2)

    def test_import_requires_pending(self):
        with self.assertRaises(HTTPError) as caught:
            import_fights(self.base, [1])
        self.assertEqual(caught.exception.code, 409)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("请先上传", payload["error"])

    def test_import_rejects_unknown_boss_id(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        with self.assertRaises(HTTPError) as caught:
            import_fights(self.base, [99])
        self.assertEqual(caught.exception.code, 400)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("未知的首领战", payload["error"])

    def test_import_requires_json_content_type(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        status, payload = raw_post(
            self.server.server_port,
            "/api/import",
            [
                ("Content-Type", "text/plain"),
                ("Content-Length", "2"),
            ],
            b"{}",
        )
        self.assertEqual(status, 415)
        self.assertIn("application/json", payload["error"])

    def test_import_invalid_json_returns_400(self):
        upload(self.base, "日志.txt", UPLOAD_LOG)
        status, payload = raw_post(
            self.server.server_port,
            "/api/import",
            [
                ("Content-Type", "application/json"),
                ("Content-Length", "1"),
            ],
            b"{",
        )
        self.assertEqual(status, 400)
        self.assertIn("JSON", payload["error"])

    def test_second_upload_replaces_pending_until_import(self):
        status, first = upload(self.base, "one.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(first["file"], "one.txt")
        status, _ = import_fights(self.base, [1])
        self.assertEqual(status, 200)

        status, second = upload(self.base, "two.txt", SECOND_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(second["file"], "two.txt")
        with urlopen(self.base + "/api/report", timeout=5) as response:
            report = json.loads(response.read().decode("utf-8"))
        self.assertEqual(report["file"], "one.txt")

        status, report = import_fights(self.base, [1])
        self.assertEqual(status, 200)
        self.assertEqual(report["file"], "two.txt")
        with urlopen(self.base + "/api/summary?scope=all", timeout=5) as response:
            summary = json.loads(response.read().decode("utf-8"))
        self.assertEqual(summary["total"], 900)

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

    def test_oversized_upload_delivers_413_with_large_body(self):
        # 回归测试：顺序客户端在写完远超旧 8 MB 上限的请求体后仍须收到 413。
        body = b"x" * (12 * 1024 * 1024)
        with patch("wowlog.web_server.MAX_UPLOAD_BYTES", 1024):
            with self.assertRaises(HTTPError) as caught:
                upload(self.base, "big.txt", body)
        self.assertEqual(caught.exception.code, 413)

    def test_missing_content_length_returns_411(self):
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

    def test_invalid_content_length_returns_400(self):
        for value in ("abc", "0", "-5"):
            status, payload = raw_post(
                self.server.server_port,
                "/api/upload?name=x.txt",
                [
                    ("Content-Type", "application/octet-stream"),
                    ("Content-Length", value),
                ],
            )
            self.assertEqual(status, 400, value)
            self.assertIn("Content-Length", payload["error"])

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)

    def test_upload_requires_octet_stream_content_type(self):
        status, payload = raw_post(
            self.server.server_port,
            "/api/upload?name=x.txt",
            [
                ("Content-Type", "text/plain"),
                ("Content-Length", str(len(UPLOAD_LOG))),
            ],
            UPLOAD_LOG,
        )
        self.assertEqual(status, 415)
        self.assertIn("application/octet-stream", payload["error"])

        status, payload = raw_post(
            self.server.server_port,
            "/api/upload?name=x.txt",
            [("Content-Length", str(len(UPLOAD_LOG)))],
            UPLOAD_LOG,
        )
        self.assertEqual(status, 415)

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)

    def test_upload_accepts_octet_stream_with_parameters(self):
        status, payload = raw_post(
            self.server.server_port,
            "/api/upload?name=param.txt",
            [
                ("Content-Type", "Application/Octet-Stream; charset=binary"),
                ("Content-Length", str(len(UPLOAD_LOG))),
            ],
            UPLOAD_LOG,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "param.txt")

    def test_short_body_returns_400(self):
        request = (
            b"POST /api/upload?name=short.txt HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/octet-stream\r\n"
            b"Content-Length: 1000\r\n\r\n"
            b"0123456789"
        )
        with socket.create_connection(
            ("127.0.0.1", self.server.server_port), timeout=5
        ) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            data = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk

        header, _, body = data.partition(b"\r\n\r\n")
        self.assertIn(b" 400 ", header)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["error"], "上传内容不完整")

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)

    def test_upload_filename_is_sanitized(self):
        status, payload = upload(self.base, "..\\..\\evil.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "evil.txt")

        status, payload = upload(self.base, "../../evil.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "evil.txt")

    def test_parse_failure_returns_400_and_server_stays_up(self):
        def broken_loader(path: str, file_name: str):
            raise OSError("bad log")

        self.server.loader = broken_loader
        with self.assertRaises(HTTPError) as caught:
            upload(self.base, "bad.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 400)

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)

    def test_parse_failure_removes_temp_file(self):
        deleted = threading.Event()
        original_unlink = Path.unlink

        def unlink_spy(path_obj, *args, **kwargs):
            try:
                return original_unlink(path_obj, *args, **kwargs)
            finally:
                deleted.set()

        def broken_loader(path: str, file_name: str):
            raise OSError("bad log")

        with tempfile.TemporaryDirectory() as directory:
            with (
                patch("wowlog.web_server.tempfile.tempdir", directory),
                patch.object(Path, "unlink", unlink_spy),
            ):
                self.server.loader = broken_loader
                with self.assertRaises(HTTPError) as caught:
                    upload(self.base, "bad.txt", b"not a log")
                self.assertEqual(caught.exception.code, 400)
                self.assertTrue(deleted.wait(timeout=5))
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_failed_second_upload_preserves_report(self):
        status, _ = upload(self.base, "first.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        status, _ = import_fights(self.base, [1])
        self.assertEqual(status, 200)

        def failing_loader(path: str, file_name: str):
            raise ValueError("bad log")

        self.server.loader = failing_loader
        with self.assertRaises(HTTPError) as caught:
            upload(self.base, "second.txt", b"bad bytes")
        self.assertEqual(caught.exception.code, 400)

        with urlopen(self.base + "/api/report", timeout=5) as response:
            report = json.loads(response.read().decode("utf-8"))
        self.assertEqual(report["file"], "first.txt")
        with urlopen(self.base + "/api/summary?scope=all", timeout=5) as response:
            summary = json.loads(response.read().decode("utf-8"))
        self.assertEqual(summary["total"], 500)
        with urlopen(self.base + "/api/pending", timeout=5) as response:
            pending = json.loads(response.read().decode("utf-8"))
        self.assertIsNone(pending["pending"])

    def test_loader_returning_invalid_report_returns_500(self):
        self.server.loader = lambda path, file_name: {"file": "fake"}
        with self.assertRaises(HTTPError) as caught:
            upload(self.base, "x.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 500)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("无效报告", payload["error"])
        self.assertIsNone(self.server.report)

    def test_report_endpoint_does_not_block_during_upload(self):
        self.server.report = sample_report()
        started = threading.Event()
        release = threading.Event()
        real_loader = self.server.loader

        def blocking_loader(path: str, file_name: str):
            started.set()
            release.wait(timeout=5)
            return real_loader(path, file_name)

        self.server.loader = blocking_loader
        result = {}

        def run_upload():
            try:
                result["value"] = upload(self.base, "new.txt", UPLOAD_LOG)
            except Exception as error:  # pragma: no cover - surfaced via assertion
                result["error"] = error

        worker = threading.Thread(target=run_upload, daemon=True)
        worker.start()
        try:
            self.assertTrue(started.wait(timeout=5))
            with urlopen(self.base + "/api/report", timeout=5) as response:
                report = json.loads(response.read().decode("utf-8"))
            self.assertEqual(report["file"], "log.txt")
        finally:
            release.set()
            worker.join(timeout=5)

        self.assertFalse(worker.is_alive())
        self.assertNotIn("error", result)
        status, payload = result["value"]
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "new.txt")
