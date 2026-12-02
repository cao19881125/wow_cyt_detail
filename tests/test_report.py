import unittest

from wowlog.report import Fight, Report
from wowlog.stats import SessionStat


def empty_stat(name: str = "战斗") -> SessionStat:
    return SessionStat(name=name, start_time=0.0, end_time=10.0, actors=[], total=0)


def boss(fight_id: int, name: str, zone: str, start: float, end: float) -> Fight:
    return Fight(fight_id, "boss", name, zone, start, end, empty_stat(name))


class ScopeTest(unittest.TestCase):
    def test_scope_options_include_all_boss_and_single_fights(self):
        report = Report(
            "log.txt",
            [
                boss(1, "烈焰卫士艾博希尔", "黑石塔", 0, 46),
                boss(2, "达基萨斯将军", "黑石塔", 100, 146),
                boss(3, "达基萨斯将军", "黑石塔", 200, 250),
            ],
        )
        options = report.scope_options()
        ids = [option["id"] for option in options]
        self.assertEqual(ids, ["all", "boss", "fight:1", "fight:2", "fight:3"])
        self.assertEqual(options[2]["label"], "烈焰卫士艾博希尔（00:46）")
        self.assertEqual(options[3]["label"], "达基萨斯将军（第 1 次，00:46）")
        self.assertEqual(options[4]["label"], "达基萨斯将军（第 2 次，00:50）")

    def test_scope_options_prefix_zone_when_multiple_zones(self):
        report = Report(
            "log.txt",
            [
                boss(1, "首领", "黑石塔", 0, 10),
                boss(2, "首领", "黑石深渊", 20, 30),
            ],
        )
        options = report.scope_options()
        self.assertEqual(options[2]["label"], "黑石塔 · 首领（第 1 次，00:10）")
        self.assertEqual(options[3]["label"], "黑石深渊 · 首领（第 2 次，00:10）")

    def test_select_fights_filters_by_scope(self):
        first = boss(1, "首领一", "黑石塔", 0, 10)
        second = boss(2, "首领二", "黑石塔", 20, 30)
        trash = Fight(None, "trash", "小怪战斗", "黑石塔", 40, 50, empty_stat("小怪战斗"))
        report = Report("log.txt", [first, trash, second])
        self.assertEqual(report._select_fights("all"), [first, trash, second])
        self.assertEqual(report._select_fights("boss"), [first, second])
        self.assertEqual(report._select_fights("fight:2"), [second])

    def test_unknown_scope_raises_value_error(self):
        report = Report("log.txt", [])
        with self.assertRaisesRegex(ValueError, "未知统计范围"):
            report._select_fights("fight:99")
        with self.assertRaisesRegex(ValueError, "未知统计范围"):
            report._select_fights("nope")

    def test_select_fights_returns_copies(self):
        first = boss(1, "首领一", "黑石塔", 0, 10)
        trash = Fight(None, "trash", "小怪战斗", "黑石塔", 40, 50, empty_stat("小怪战斗"))
        report = Report("log.txt", [first, trash])
        all_fights = report._select_fights("all")
        all_fights.clear()
        self.assertEqual(report.fights, [first, trash])
        boss_fights = report._select_fights("boss")
        boss_fights.append(trash)
        self.assertEqual(report.boss_fights, [first])

    def test_scope_options_results_are_copies(self):
        report = Report("log.txt", [boss(1, "首领", "黑石塔", 0, 10)])
        options = report.scope_options()
        options[2]["label"] = "篡改"
        self.assertEqual(report.scope_options()[2]["label"], "首领（00:10）")


class ValidationTest(unittest.TestCase):
    def test_boss_fight_without_id_rejected(self):
        report_fights = [
            Fight(None, "boss", "首领", "黑石塔", 0, 10, empty_stat("首领")),
        ]
        with self.assertRaisesRegex(ValueError, "BOSS 战编号缺失"):
            Report("log.txt", report_fights)

    def test_duplicate_boss_fight_ids_rejected(self):
        report_fights = [
            boss(1, "首领一", "黑石塔", 0, 10),
            boss(1, "首领二", "黑石塔", 20, 30),
        ]
        with self.assertRaisesRegex(ValueError, "BOSS 战编号重复"):
            Report("log.txt", report_fights)


class ScopeLabelTest(unittest.TestCase):
    def test_scope_label_for_known_scopes(self):
        report = Report("log.txt", [boss(1, "首领", "黑石塔", 0, 10)])
        self.assertEqual(report.scope_label("all"), "全部战斗")
        self.assertEqual(report.scope_label("boss"), "所有BOSS")
        self.assertEqual(report.scope_label("fight:1"), "首领（00:10）")

    def test_scope_label_unknown_raises(self):
        report = Report("log.txt", [])
        with self.assertRaisesRegex(ValueError, "未知统计范围"):
            report.scope_label("fight:99")
