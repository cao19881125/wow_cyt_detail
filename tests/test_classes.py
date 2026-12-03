import unittest

from wowlog.classes import (
    class_color,
    class_from_spec_id,
    class_label,
    display_player_name,
)


class ClassMappingTest(unittest.TestCase):
    def test_forever_class_spec_ids(self):
        expected = {
            1482: "MAGE",
            1484: "DRUID",
            1485: "HUNTER",
            1486: "PALADIN",
            1487: "PRIEST",
            1488: "ROGUE",
            1489: "SHAMAN",
            1490: "WARLOCK",
            1491: "WARRIOR",
        }
        for spec_id, class_name in expected.items():
            self.assertEqual(class_from_spec_id(spec_id), class_name)

    def test_retail_spec_ids(self):
        self.assertEqual(class_from_spec_id(258), "PRIEST")
        self.assertEqual(class_from_spec_id(64), "MAGE")
        self.assertIsNone(class_from_spec_id(999999))
        self.assertIsNone(class_from_spec_id(None))

    def test_standard_class_colors(self):
        self.assertEqual(class_color("WARRIOR"), "#C69B6D")
        self.assertEqual(class_color("PRIEST"), "#FFFFFF")
        self.assertEqual(class_color("MAGE"), "#3FC7EB")
        self.assertIsNone(class_color(None))
        self.assertIsNone(class_color("UNKNOWN"))

    def test_chinese_class_labels(self):
        self.assertEqual(class_label("PRIEST"), "牧师")
        self.assertEqual(class_label("DEMONHUNTER"), "恶魔猎手")
        self.assertEqual(class_label("UNKNOWN"), "UNKNOWN")


class DisplayNameTest(unittest.TestCase):
    def test_strips_only_cn_realm_suffix(self):
        self.assertEqual(display_player_name("米凯拉-之剑-PvP-CN"), "米凯拉-之剑")
        self.assertEqual(display_player_name("Za-Second-PvP-CN"), "Za-Second")
        self.assertEqual(display_player_name("某人-服务器-PvE-CN"), "某人-服务器")

    def test_keeps_name_without_cn_realm_suffix(self):
        self.assertEqual(display_player_name("我-服务器"), "我-服务器")
        self.assertEqual(display_player_name("米凯拉"), "米凯拉")
        self.assertEqual(display_player_name(""), "")
