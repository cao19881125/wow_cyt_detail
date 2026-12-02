import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from wowlog.report import Fight, Report
from wowlog.stats import ActorStat, SessionStat, SpellStat
from wowlog.web_server import ReportHTTPServer


def sample_report() -> Report:
    spell = SpellStat(
        spell_id=1,
        spell_name="火球术",
        total=100,
        hits=2,
        casts=1,
        crits=1,
    )
    actor = ActorStat("Player-1", "我-服务器", total=100)
    actor.spells[(1, "火球术")] = spell
    stat = SessionStat("首领", 0.0, 10.0, [actor], 100)
    fight = Fight(1, "boss", "首领", "黑石塔", 0.0, 10.0, stat)
    return Report("log.txt", [fight])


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
        with urlopen(self.base + path) as response:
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
            urlopen(self.base + "/api/summary?scope=nope")
        self.assertEqual(caught.exception.code, 400)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("未知统计范围", payload["error"])

    def test_unknown_player_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/detail?scope=boss&player=Player-404")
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
            urlopen(self.base + "/missing")
        self.assertEqual(caught.exception.code, 404)
