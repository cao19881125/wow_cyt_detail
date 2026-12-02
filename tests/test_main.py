import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wowlog.main import (
    Config,
    _log_clock,
    load_config,
    main,
    run_live,
    run_replay,
)

ZONE_INSTANCE = '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1'
ZONE_WORLD = '12/1/2026 22:23:05.9268  ZONE_CHANGE,0,"灼热峡谷",0'
COMBATANT = "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0"


def _damage(timestamp: str, amount: int) -> str:
    fields = [
        "SPELL_DAMAGE",
        "Player-1",
        "我-服务器",
        "0x512",
        "0x80000000",
        "Creature-1",
        "怪",
        "0xa48",
        "0x80000000",
        "133",
        "火球术",
        "0x4",
        "Creature-1",
        "0000000000000000",
        "100",
        "100",
        *(["0"] * 15),
        str(amount),
        "0",
        "-1",
        "4",
        "0",
        "0",
        "0",
        "nil",
        "nil",
        "nil",
        "ST",
    ]
    return f"{timestamp}  {','.join(fields)}"


class ConfigTest(unittest.TestCase):
    def test_load_missing_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load_config(Path(directory) / "config.json")
            self.assertEqual(config.silence_seconds, 5.0)

    def test_load_config_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                '{"player_name": "我-服务器", "silence_seconds": 3.0}',
                encoding="utf-8",
            )
            config = load_config(path)
            self.assertEqual(config.player_name, "我-服务器")
            self.assertEqual(config.silence_seconds, 3.0)

    def test_load_invalid_json_raises_value_error_with_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "配置文件"):
                load_config(path)

    def test_load_non_object_json_raises_value_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_load_rejects_wrong_typed_number(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"silence_seconds": "abc"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "silence_seconds"):
                load_config(path)

    def test_load_rejects_non_positive_interval(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"refresh_interval": 0}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "refresh_interval"):
                load_config(path)

    def test_load_rejects_nan_number(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"silence_seconds": NaN}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "silence_seconds"):
                load_config(path)

    def test_load_rejects_undecodable_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_bytes(b"\xff\xfe\x00\x00")
            with self.assertRaisesRegex(ValueError, "配置文件"):
                load_config(path)

    def test_load_strips_logdir_whitespace(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"logdir": "  D:/logs  "}', encoding="utf-8")
            config = load_config(path)
            self.assertEqual(config.logdir, "D:/logs")

    def test_main_reports_bad_config_to_stderr(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("{not json", encoding="utf-8")
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main([])
            self.assertEqual(code, 2)
            self.assertIn("配置文件", err.getvalue())


class ReplayTest(unittest.TestCase):
    def test_replay_reports_fight(self):
        lines = [
            "12/1/2026 22:23:05.9268  ZONE_CHANGE,229,\"黑石塔\",1",
            "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0",
            "12/1/2026 22:23:07.0000  SPELL_DAMAGE,Player-1,\"我-服务器\",0x512,0x80000000,Creature-1,\"怪\",0xa48,0x80000000,133,\"火球术\",0x4,Creature-1,0000000000000000,100,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,500,0,-1,4,0,0,0,nil,nil,nil,ST",
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                run_replay(str(path), Config(silence_seconds=5.0))
            output = buffer.getvalue()
            self.assertIn("战斗结束", output)
            self.assertIn("我-服务器", output)
            self.assertIn("500", output)

    def test_replay_two_fights_with_long_gap(self):
        lines = [
            ZONE_INSTANCE,
            COMBATANT,
            _damage("12/1/2026 22:23:07.0000", 500),
            COMBATANT.replace("22:23:06.0000", "22:23:20.0000"),
            _damage("12/1/2026 22:23:21.0000", 700),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                run_replay(str(path), Config(silence_seconds=5.0))
            self.assertEqual(buffer.getvalue().count("战斗结束"), 2)

    def test_replay_accepts_utf8_bom(self):
        lines = [ZONE_INSTANCE, COMBATANT, _damage("12/1/2026 22:23:07.0000", 500)]
        data = ("\n".join(lines) + "\n").encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_bytes(b"\xef\xbb\xbf" + data)
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                run_replay(str(path), Config(silence_seconds=5.0))
            output = buffer.getvalue()
            self.assertIn("战斗结束", output)
            self.assertIn("我-服务器", output)


class MainTest(unittest.TestCase):
    def test_replay_missing_file_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "does-not-exist.txt"
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--replay", str(missing)])
            self.assertEqual(code, 2)
            self.assertIn("找不到日志文件", err.getvalue())

    def test_player_option_identifies_self_in_world_replay(self):
        lines = [ZONE_WORLD, _damage("12/1/2026 22:23:07.0000", 500)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(buffer):
                    code = main(["--player", "我-服务器", "--replay", str(path)])
            self.assertEqual(code, 0)
            output = buffer.getvalue()
            self.assertIn("战斗结束", output)
            self.assertIn("我-服务器", output)


    def test_cli_nan_silence_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(
                            ["--silence-seconds", "nan", "--replay", str(missing)]
                        )
            self.assertEqual(code, 2)
            self.assertIn("--silence-seconds", err.getvalue())

    def test_cli_nan_refresh_returns_2(self):
        lines = [ZONE_INSTANCE, COMBATANT, _damage("12/1/2026 22:23:07.0000", 500)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(
                            ["--refresh-interval", "nan", "--replay", str(path)]
                        )
            self.assertEqual(code, 2)
            self.assertIn("--refresh-interval", err.getvalue())

    def test_replay_allows_zero_refresh_interval(self):
        lines = [ZONE_INSTANCE, COMBATANT, _damage("12/1/2026 22:23:07.0000", 500)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(buffer):
                    code = main(
                        ["--refresh-interval", "0", "--replay", str(path)]
                    )
            self.assertEqual(code, 0)
            self.assertIn("战斗结束", buffer.getvalue())

    def test_empty_logdir_option_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.time.sleep", side_effect=KeyboardInterrupt):
                    with contextlib.redirect_stdout(io.StringIO()):
                        with contextlib.redirect_stderr(err):
                            code = main(["--logdir", ""])
            self.assertEqual(code, 2)
            self.assertIn("--logdir", err.getvalue())


class LogClockTest(unittest.TestCase):
    def test_no_event_returns_zero(self):
        self.assertEqual(_log_clock(0.0, 0.0, 123.0), 0.0)

    def test_compensates_wall_clock_lag(self):
        self.assertEqual(_log_clock(100.0, 110.0, 112.0), 102.0)

    def test_clamps_negative_elapsed_time(self):
        self.assertEqual(_log_clock(100.0, 110.0, 105.0), 100.0)


class LiveTest(unittest.TestCase):
    def test_missing_log_directory_returns_2_without_hanging(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing"
            err = io.StringIO()
            with patch("wowlog.main.time.sleep", side_effect=KeyboardInterrupt):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = run_live(Config(logdir=str(missing)))
            self.assertEqual(code, 2)
            self.assertIn("日志目录不存在", err.getvalue())


class WebCommandTest(unittest.TestCase):
    def test_web_without_file_starts_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=0) as serve_mock:
                    with contextlib.redirect_stdout(buffer):
                        code = main(["--web", "--no-browser"])
            self.assertEqual(code, 0)
            self.assertIn("请在网页中选择日志文件", buffer.getvalue())
            self.assertNotIn("正在解析日志", buffer.getvalue())
            self.assertIsNone(serve_mock.call_args.args[0])
            self.assertTrue(callable(serve_mock.call_args.kwargs["loader"]))
            self.assertFalse(serve_mock.call_args.kwargs["open_browser"])

    def test_replay_and_bare_web_conflict_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch(
                    "wowlog.main.serve",
                    side_effect=AssertionError("serve must not run"),
                ):
                    with contextlib.redirect_stdout(io.StringIO()):
                        with contextlib.redirect_stderr(err):
                            code = main(["--replay", "a.txt", "--web"])
            self.assertEqual(code, 2)
            self.assertIn("不能同时", err.getvalue())

    def test_replay_and_web_conflict_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--replay", "a.txt", "--web", "b.txt"])
            self.assertEqual(code, 2)
            self.assertIn("不能同时", err.getvalue())

    def test_web_missing_file_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--web", str(missing)])
            self.assertEqual(code, 2)
            self.assertIn("找不到日志文件", err.getvalue())

    def test_web_invalid_port_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--web", str(path), "--port", "70000"])
            self.assertEqual(code, 2)
            self.assertIn("--port", err.getvalue())

    def test_web_parses_log_and_calls_serve(self):
        lines = [
            ZONE_INSTANCE,
            COMBATANT,
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            _damage("12/1/2026 22:23:08.0000", 500),
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=0) as serve_mock:
                    with contextlib.redirect_stdout(buffer):
                        code = main(
                            ["--web", str(path), "--port", "9000", "--no-browser"]
                        )
            self.assertEqual(code, 0)
            self.assertIn("正在解析日志", buffer.getvalue())
            serve_mock.assert_called_once()
            report = serve_mock.call_args.args[0]
            self.assertEqual(report.file_name, "log.txt")
            self.assertEqual(len(report.boss_fights), 1)
            self.assertEqual(serve_mock.call_args.kwargs["port"], 9000)
            self.assertFalse(serve_mock.call_args.kwargs["open_browser"])
            self.assertTrue(callable(serve_mock.call_args.kwargs["loader"]))

    def test_web_loader_builds_report_from_upload(self):
        lines = [
            ZONE_INSTANCE,
            COMBATANT,
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            _damage("12/1/2026 22:23:08.0000", 500),
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "uploaded.txt"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=0) as serve_mock:
                    with contextlib.redirect_stdout(io.StringIO()):
                        code = main(["--web", "--no-browser"])
            self.assertEqual(code, 0)
            loader = serve_mock.call_args.kwargs["loader"]
            report = loader(str(log_path), "上传日志.txt")
            self.assertEqual(report.file_name, "上传日志.txt")
            self.assertEqual(len(report.boss_fights), 1)

    def test_web_loader_uses_fresh_roster_per_call(self):
        fight_log = [
            ZONE_INSTANCE,
            COMBATANT,
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            _damage("12/1/2026 22:23:08.0000", 500),
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        # 无任何 ZONE_CHANGE：共享 Roster 会保留 A 的 in_instance 状态并凭空生成小怪战斗，
        # 只有每次新建 Roster 才会因不在副本中而忽略这条伤害。
        damage_only_log = [_damage("12/1/2026 22:23:08.0000", 500)]
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.txt"
            first.write_text("\n".join(fight_log) + "\n", encoding="utf-8")
            second = Path(directory) / "second.txt"
            second.write_text("\n".join(damage_only_log) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=0) as serve_mock:
                    with contextlib.redirect_stdout(io.StringIO()):
                        main(["--web", "--no-browser"])
            loader = serve_mock.call_args.kwargs["loader"]
            report_a = loader(str(first), "first.txt")
            report_b = loader(str(second), "second.txt")
            self.assertTrue(report_a.fights)
            self.assertEqual(report_a.file_name, "first.txt")
            self.assertEqual(report_b.fights, [])
            self.assertEqual(report_b.boss_fights, [])
            self.assertEqual(report_b.file_name, "second.txt")
            self.assertEqual(len(report_b.scope_options()), 2)

    def test_web_without_file_propagates_serve_code(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=2):
                    with contextlib.redirect_stdout(io.StringIO()):
                        code = main(["--web", "--no-browser"])
            self.assertEqual(code, 2)

    def test_web_unreadable_file_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch(
                    "wowlog.main.build_report",
                    side_effect=PermissionError("denied"),
                ):
                    with contextlib.redirect_stdout(buffer):
                        with contextlib.redirect_stderr(err):
                            code = main(["--web", str(path), "--no-browser"])
            self.assertEqual(code, 2)
            self.assertIn("无法读取日志文件", err.getvalue())
            self.assertIn("正在解析日志", buffer.getvalue())

    def test_web_serve_nonzero_code_propagates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=2):
                    with contextlib.redirect_stdout(io.StringIO()):
                        code = main(["--web", str(path), "--no-browser"])
            self.assertEqual(code, 2)

    def test_web_port_boundaries_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            for port in ("1", "65535"):
                with patch("wowlog.main.CONFIG_PATH", config_path):
                    with patch("wowlog.main.serve", return_value=0):
                        with contextlib.redirect_stdout(io.StringIO()):
                            code = main(
                                ["--web", str(path), "--port", port, "--no-browser"]
                            )
                self.assertEqual(code, 0)
