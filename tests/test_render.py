import contextlib
import io
import unittest

from wowlog.render import (
    LiveRenderer,
    display_width,
    format_duration,
    format_number,
    pad,
    render_live,
    render_report,
    truncate,
)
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

    def test_pad(self):
        self.assertEqual(pad("a", 3), "a  ")
        self.assertEqual(pad("a", 3, "right"), "  a")

    def test_truncate(self):
        long_name = "霸者挥戈-星河倒卷东流-PvP-CN"
        self.assertTrue(long_name != truncate(long_name, 24))
        self.assertLessEqual(display_width(truncate(long_name, 24)), 24)
        self.assertTrue(truncate(long_name, 24).endswith("…"))
        self.assertEqual(truncate("abc", 24), "abc")

    def test_rows_stay_aligned_with_long_names(self):
        spell = SpellStat(1, "奥术飞弹（很长的宠物名字）", total=300, hits=2, casts=2)
        actor = ActorStat(guid="Player-1", name="霸者挥戈-星河倒卷东流-PvP-CN", total=300)
        actor.spells[(1, spell.spell_name)] = spell
        stat = SessionStat("测试", 100.0, 110.0, [actor], 300)

        lines = render_report(stat)

        rank_header_index = next(i for i, line in enumerate(lines) if "总伤害" in line)
        rank_width = display_width(lines[rank_header_index])
        rank_index = rank_header_index + 1
        while rank_index < len(lines) and lines[rank_index]:
            self.assertEqual(display_width(lines[rank_index]), rank_width)
            rank_index += 1

        detail_header_index = next(
            i for i, line in enumerate(lines) if "技能" in line and "未命中" in line
        )
        detail_width = display_width(lines[detail_header_index])
        detail_index = detail_header_index + 1
        while detail_index < len(lines) and lines[detail_index]:
            self.assertEqual(display_width(lines[detail_index]), detail_width)
            detail_index += 1

    def test_short_fight_dps_not_inflated(self):
        stat = SessionStat(
            name="一击",
            start_time=100.0,
            end_time=100.0,
            actors=[ActorStat("Player-1", "我-服务器", total=5000, spells={})],
            total=5000,
        )
        text = "\n".join(render_live(stat))
        self.assertIn("5,000", text)
        self.assertNotIn("5,000,000", text)

    def test_empty_session_renders(self):
        stat = SessionStat("空", 0.0, 0.0, [], 0)
        self.assertTrue(render_live(stat))
        self.assertTrue(render_report(stat))

    def test_live_renderer_draw_and_clear(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            renderer = LiveRenderer()
            renderer.draw(["x"])
            renderer.clear()
        output = buffer.getvalue()
        self.assertIn("\x1b[H", output)
        self.assertIn("\x1b[J", output)
        self.assertIn("x", output)

    def test_min_hit_none_and_misses_dash(self):
        spell = SpellStat(2, "寒冰箭", total=0, hits=0, casts=1)
        actor = ActorStat(guid="Player-1", name="宠物", total=0, spells={(2, "寒冰箭"): spell})
        stat = SessionStat("未命中", 100.0, 110.0, [actor], 0)
        text = "\n".join(render_report(stat))
        self.assertNotIn("None", text)
        self.assertNotIn("{}", text)
        self.assertIn("-", text)
