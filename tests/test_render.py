import unittest

from wowlog.render import display_width, format_duration, format_number, render_live, render_report
from wowlog.stats import ActorStat, SessionStat, SpellStat


def make_stat() -> SessionStat:
    spell = SpellStat(1, "火球术", total=300, hits=2, casts=3, crits=1,
                      crit_total=200, max_hit=200, min_hit=100)
    spell.misses["MISS"] = 1
    actor = ActorStat(guid="Player-1", name="我-服务器", total=300)
    actor.spells[(1, "火球术")] = spell
    return SessionStat(name="测试战斗", start_time=100.0, end_time=110.0,
                       actors=[actor], total=300)


class RenderTest(unittest.TestCase):
    def test_format_number(self):
        self.assertEqual(format_number(1234567), "1,234,567")

    def test_format_duration(self):
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3665), "1:01:05")

    def test_display_width(self):
        self.assertEqual(display_width("abc"), 3)
        self.assertEqual(display_width("中文"), 4)

    def test_render_live(self):
        lines = render_live(make_stat())
        text = "\n".join(lines)
        self.assertIn("测试战斗", text)
        self.assertIn("我-服务器", text)
        self.assertIn("300", text)

    def test_render_report(self):
        lines = render_report(make_stat())
        text = "\n".join(lines)
        self.assertIn("战斗结束", text)
        self.assertIn("火球术", text)
        self.assertIn("50.0%", text)
        self.assertIn("MISS:1", text)
