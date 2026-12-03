import tempfile
import unittest
from collections import Counter
from pathlib import Path

from wowlog.history import HistoryStore
from wowlog.report import Fight, Report
from wowlog.stats import ActorStat, SessionStat, SpellStat


def sample_report() -> Report:
    spell = SpellStat(
        spell_id=1,
        spell_name="火球术",
        total=300,
        hits=3,
        casts=2,
        crits=1,
        crit_total=150,
        normal_total=150,
        normal_hits=2,
        normal_max_hit=100,
        normal_min_hit=50,
        crit_hits=1,
        crit_max_hit=150,
        crit_min_hit=150,
        misses=Counter({"MISS": 1, "DODGE": 2}),
    )
    actor = ActorStat(
        guid="Player-1",
        name="米凯拉-之剑",
        total=300,
        spells={(1, "火球术"): spell},
        class_name="PRIEST",
    )
    stat = SessionStat("首领", 100.0, 110.0, [actor], 300)
    fight = Fight(1, "boss", "首领", "黑石塔", 100.0, 110.0, stat)
    return Report("log.txt", [fight], {"Player-1": "PRIEST"})


class HistoryStoreTest(unittest.TestCase):
    def test_save_list_load_and_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            store = HistoryStore(Path(directory) / "history.db")
            try:
                record = store.save(sample_report(), "黑石塔测试")
                self.assertIn("id", record)
                self.assertEqual(record["name"], "黑石塔测试")
                self.assertEqual(store.list()[0]["id"], record["id"])

                loaded = store.load(record["id"])
                self.assertIsNotNone(loaded)
                loaded_record, report = loaded
                self.assertEqual(loaded_record["name"], "黑石塔测试")
                self.assertEqual(report.file_name, "log.txt")
                summary = report.summary("boss")
                self.assertEqual(summary.total, 300)
                self.assertEqual(summary.players[0].class_name, "PRIEST")
                self.assertEqual(summary.players[0].color, "#FFFFFF")
                detail = report.detail("boss", "Player-1")
                spell = detail.spells[0]
                self.assertEqual(spell.misses, 3)
                self.assertEqual(spell.normal.total, 150)
                self.assertEqual(spell.normal.min_hit, 50)
                self.assertEqual(spell.normal.max_hit, 100)
                self.assertEqual(spell.crit.total, 150)
                self.assertEqual(spell.crit.avg_hit, 150.0)
                miss = spell.miss_breakdown[0]
                self.assertEqual(miss.kind, "DODGE")
                self.assertEqual(miss.label, "躲闪")
                self.assertEqual(miss.count, 2)
                self.assertAlmostEqual(miss.pct, 2.0 / 6.0 * 100.0)

                self.assertTrue(store.delete(record["id"]))
                self.assertIsNone(store.load(record["id"]))
                self.assertEqual(store.list(), [])
            finally:
                store.close()

    def test_duplicate_names_and_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            first = HistoryStore(path)
            try:
                one = first.save(sample_report(), "同名战斗")
                two = first.save(sample_report(), "同名战斗")
                self.assertNotEqual(one["id"], two["id"])
                self.assertEqual([r["name"] for r in first.list()], ["同名战斗", "同名战斗"])
            finally:
                first.close()

            second = HistoryStore(path)
            try:
                self.assertEqual(len(second.list()), 2)
                loaded = second.load(one["id"])
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded[1].summary("all").total, 300)
            finally:
                second.close()
