import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from wowlog.main import Config, load_config, run_replay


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
