import tempfile
import unittest
from pathlib import Path

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    EncounterEvent,
    MissEvent,
    PetOwnerEvent,
    ZoneEvent,
)
from wowlog.parser import parse_timestamp
from wowlog.report import Fight, PlayerNotFoundError, Report, ReportBuilder, build_report
from wowlog.roster import Roster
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


def damage(
    ts: float,
    source: str = "Player-1",
    name: str = "我-服务器",
    amount: int = 10,
    spell_id: int = 1,
    spell_name: str = "火球术",
    target: str = "Creature-1",
    crit: bool = False,
) -> DamageEvent:
    return DamageEvent(
        timestamp=ts,
        source_guid=source,
        source_name=name,
        source_owner_guid=None,
        target_guid=target,
        target_name="怪",
        target_owner_guid=None,
        spell_id=spell_id,
        spell_name=spell_name,
        amount=amount,
        is_crit=crit,
        school=4,
        kind="spell",
    )


def instance_roster(*guids: str) -> Roster:
    roster = Roster(None)
    roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
    for guid in guids:
        roster.update(CombatantEvent(0.0, guid))
    return roster


class BuilderTest(unittest.TestCase):
    def test_boss_gap_stays_one_fight(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, amount=10))
        builder.check_timeout(107.0)
        builder.handle(damage(107.0, amount=20))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        fight = report.fights[0]
        self.assertEqual(fight.kind, "boss")
        self.assertEqual(fight.stat.total, 30)
        self.assertAlmostEqual(fight.duration, 10.0)

    def test_trash_splits_after_silence(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(damage(100.0, amount=10))
        builder.check_timeout(107.0)
        builder.handle(damage(107.0, amount=20))
        builder.finish()
        report = builder.build("log.txt")
        self.assertEqual([fight.kind for fight in report.fights], ["trash", "trash"])
        self.assertEqual([fight.stat.total for fight in report.fights], [10, 20])

    def test_outdoor_damage_is_ignored(self):
        roster = Roster("我-服务器")
        roster.update(ZoneEvent(0.0, 0, "灼热峡谷", 0))
        builder = ReportBuilder(roster)
        builder.handle(damage(100.0))
        builder.finish()
        self.assertEqual(builder.build("log.txt").fights, [])

    def test_empty_boss_is_dropped(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        self.assertEqual(builder.build("log.txt").fights, [])

    def test_zone_change_closes_boss_at_last_damage(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(105.0, amount=10))
        roster.update(ZoneEvent(130.0, 0, "灼热峡谷", 0))
        builder.handle(ZoneEvent(130.0, 0, "灼热峡谷", 0))
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        self.assertEqual(report.fights[0].end_time, 105.0)

    def test_pet_damage_merges_into_owner(self):
        roster = instance_roster("Player-1")
        roster.update(PetOwnerEvent(0.0, "Pet-1", "Player-1"))
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, source="Pet-1", name="豹", amount=10))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        actor = report.fights[0].stat.actors[0]
        self.assertEqual(actor.guid, "Player-1")
        self.assertIn("火球术（豹）", {spell.spell_name for spell in actor.spells.values()})

    def test_build_report_reads_log_file(self):
        lines = [
            '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1',
            "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0",
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            '12/1/2026 22:23:08.0000  SPELL_DAMAGE,Player-1,"我-服务器",0x512,0x80000000,Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,0000000000000000,100,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,500,0,-1,4,0,0,0,nil,nil,nil,ST',
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = build_report(str(path), instance_roster("Player-1"))
        self.assertEqual(report.file_name, "log.txt")
        self.assertEqual(report.fights[0].stat.total, 500)

    def test_build_report_uses_display_file_name(self):
        lines = [
            '12/1/2026 22:23:05.0000  ZONE_CHANGE,229,"黑石塔",1',
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-1,0",
            spell_damage_line("12/1/2026 22:23:06.0000", "Player-1", "我-服务器", 10),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "temp-name.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = build_report(
                str(path), instance_roster("Player-1"), file_name="原始日志.txt"
            )
        self.assertEqual(report.file_name, "原始日志.txt")

    def test_boss_missing_end_closes_at_next_start(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领一", None))
        builder.handle(damage(105.0, amount=10))
        builder.handle(EncounterEvent(200.0, "start", 2, "首领二", None))
        builder.handle(damage(205.0, amount=20))
        builder.handle(EncounterEvent(210.0, "end", 2, "首领二", 5000))
        report = builder.build("log.txt")
        self.assertEqual([fight.kind for fight in report.fights], ["boss", "boss"])
        self.assertEqual([fight.fight_id for fight in report.fights], [1, 2])
        self.assertEqual(report.fights[0].end_time, 105.0)
        self.assertEqual(report.fights[0].stat.total, 10)
        self.assertEqual(report.fights[1].stat.total, 20)

    def test_boss_missing_end_at_eof_uses_last_damage(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(105.0, amount=10))
        builder.finish()
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        self.assertEqual(report.fights[0].end_time, 105.0)

    def test_encounter_start_closes_trash_fight(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(damage(100.0, amount=10))
        builder.handle(EncounterEvent(103.0, "start", 1, "首领", None))
        builder.handle(damage(104.0, amount=20))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 7000))
        report = builder.build("log.txt")
        self.assertEqual([fight.kind for fight in report.fights], ["trash", "boss"])
        self.assertEqual([fight.stat.total for fight in report.fights], [10, 20])

    def test_zero_damage_boss_does_not_consume_id(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "空首领", None))
        builder.handle(EncounterEvent(110.0, "start", 2, "首领", None))
        builder.handle(damage(111.0, amount=10))
        builder.handle(EncounterEvent(120.0, "end", 2, "首领", 9000))
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        self.assertEqual(report.fights[0].fight_id, 1)

    def test_encounter_start_outdoors_produces_no_fight(self):
        roster = Roster("我-服务器")
        roster.update(ZoneEvent(0.0, 0, "灼热峡谷", 0))
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "世界首领", None))
        builder.handle(damage(101.0))
        builder.finish()
        self.assertEqual(builder.build("log.txt").fights, [])

    def test_trash_duration_spans_first_to_last_damage(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(damage(100.0, amount=10))
        builder.handle(damage(103.0, amount=20))
        builder.finish()
        fight = builder.build("log.txt").fights[0]
        self.assertEqual(fight.start_time, 100.0)
        self.assertEqual(fight.end_time, 103.0)

    def test_cast_or_miss_does_not_start_or_extend_fight(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(CastEvent(100.0, "Player-1", "我-服务器", None, 1, "技能"))
        builder.handle(MissEvent(101.0, "Player-1", "我-服务器", "Creature-1", 1, "技能", "MISS"))
        builder.finish()
        self.assertEqual(builder.build("log.txt").fights, [])
        builder.handle(damage(200.0, amount=10))
        builder.handle(CastEvent(210.0, "Player-1", "我-服务器", None, 1, "技能"))
        builder.finish()
        fight = builder.build("log.txt").fights[0]
        self.assertEqual(fight.start_time, 200.0)
        self.assertEqual(fight.end_time, 200.0)


def spell_damage_line(ts: str, guid: str, name: str, amount: int) -> str:
    return (
        f'{ts}  SPELL_DAMAGE,{guid},"{name}",0x512,0x80000000,Creature-1,"怪",'
        '0xa48,0x80000000,133,"火球术",0x4,Creature-1,0000000000000000,'
        f'100,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,{amount},0,-1,4,0,0,0,nil,nil,nil,ST'
    )


class ZoneChangeTest(unittest.TestCase):
    def test_instance_to_instance_zone_change_keeps_boss_party_damage(self):
        last_damage = "12/1/2026 22:23:09.0000"
        lines = [
            '12/1/2026 22:23:05.0000  ZONE_CHANGE,229,"黑石塔",1',
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-1,0",
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-2,0",
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-3,0",
            '12/1/2026 22:23:06.0000  ENCOUNTER_START,1,"首领",1,5,229',
            spell_damage_line("12/1/2026 22:23:07.0000", "Player-1", "我-服务器", 40),
            spell_damage_line("12/1/2026 22:23:08.0000", "Player-2", "队友二", 40),
            spell_damage_line(last_damage, "Player-3", "队友三", 40),
            '12/1/2026 22:23:10.0000  ZONE_CHANGE,230,"黑石深渊",1',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = build_report(str(path), Roster("我-服务器"))
        self.assertEqual(len(report.fights), 1)
        fight = report.fights[0]
        self.assertEqual(fight.stat.total, 120)
        self.assertEqual(
            sorted(actor.guid for actor in fight.stat.actors),
            ["Player-1", "Player-2", "Player-3"],
        )
        self.assertEqual(fight.end_time, parse_timestamp(last_damage))

    def test_instance_to_instance_zone_change_keeps_trash_party_damage(self):
        lines = [
            '12/1/2026 22:23:05.0000  ZONE_CHANGE,229,"黑石塔",1',
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-1,0",
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-2,0",
            "12/1/2026 22:23:05.5000  COMBATANT_INFO,Player-3,0",
            spell_damage_line("12/1/2026 22:23:06.0000", "Player-1", "我-服务器", 40),
            spell_damage_line("12/1/2026 22:23:07.0000", "Player-2", "队友二", 40),
            spell_damage_line("12/1/2026 22:23:08.0000", "Player-3", "队友三", 40),
            '12/1/2026 22:23:09.0000  ZONE_CHANGE,230,"黑石深渊",1',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = build_report(str(path), Roster("我-服务器"))
        self.assertEqual(len(report.fights), 1)
        fight = report.fights[0]
        self.assertEqual(fight.kind, "trash")
        self.assertEqual(fight.stat.total, 120)
        self.assertEqual(
            sorted(actor.guid for actor in fight.stat.actors),
            ["Player-1", "Player-2", "Player-3"],
        )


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


class AggregationTest(unittest.TestCase):
    def _two_boss_report(self) -> Report:
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)

        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(CastEvent(100.5, "Player-1", "我-服务器", None, 1, "火球术"))
        builder.handle(damage(101.0, amount=100))
        builder.handle(damage(102.0, amount=50, crit=True))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))

        builder.handle(EncounterEvent(200.0, "start", 2, "首领", None))
        builder.handle(CastEvent(200.5, "Player-1", "我-服务器", None, 1, "火球术"))
        builder.handle(damage(201.0, amount=300))
        builder.handle(EncounterEvent(205.0, "end", 2, "首领", 5000))

        return builder.build("log.txt")

    def test_boss_summary_merges_fights_and_computes_dps(self):
        report = self._two_boss_report()
        summary = report.summary("boss")
        self.assertEqual(summary.total, 450)
        self.assertAlmostEqual(summary.duration, 15.0)
        self.assertEqual(len(summary.players), 1)
        player = summary.players[0]
        self.assertEqual(player.total, 450)
        self.assertAlmostEqual(player.share, 1.0)
        self.assertAlmostEqual(player.dps, 30.0)

    def test_detail_computes_spell_columns(self):
        report = self._two_boss_report()
        detail = report.detail("boss", "Player-1")
        self.assertEqual(detail.player.name, "我-服务器")
        self.assertAlmostEqual(detail.duration, 15.0)
        self.assertEqual(len(detail.spells), 1)
        spell = detail.spells[0]
        self.assertEqual(spell.total, 450)
        self.assertEqual(spell.casts, 2)
        self.assertAlmostEqual(spell.avg_cast, 225.0)
        self.assertEqual(spell.hits, 3)
        self.assertAlmostEqual(spell.avg_hit, 150.0)
        self.assertAlmostEqual(spell.crit_pct, 100.0 / 3.0)
        self.assertAlmostEqual(spell.share, 1.0)
        self.assertAlmostEqual(spell.dps, 30.0)
        self.assertEqual(spell.crit_total, 50)
        self.assertEqual(spell.normal.total, 400)
        self.assertEqual(spell.normal.min_hit, 100)
        self.assertEqual(spell.normal.max_hit, 300)
        self.assertAlmostEqual(spell.normal.avg_hit, 200.0)
        self.assertAlmostEqual(spell.normal.pct, 400.0 / 450.0 * 100.0)
        self.assertEqual(spell.crit.total, 50)
        self.assertEqual(spell.crit.min_hit, 50)
        self.assertEqual(spell.crit.max_hit, 50)
        self.assertAlmostEqual(spell.crit.avg_hit, 50.0)
        self.assertAlmostEqual(spell.crit.pct, 50.0 / 450.0 * 100.0)
        self.assertEqual(spell.misses, 0)
        self.assertIsNone(spell.miss_pct)
        self.assertEqual(spell.miss_breakdown, [])

    def test_single_fight_scope_only_contains_that_fight(self):
        report = self._two_boss_report()
        summary = report.summary("fight:2")
        self.assertEqual(summary.total, 300)
        self.assertAlmostEqual(summary.duration, 5.0)
        detail = report.detail("fight:2", "Player-1")
        self.assertAlmostEqual(detail.duration, 5.0)
        self.assertEqual(detail.spells[0].hits, 1)

    def test_all_scope_includes_trash(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(damage(50.0, amount=30))
        builder.check_timeout(60.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, amount=100))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        self.assertEqual(report.summary("all").total, 130)
        self.assertEqual(report.summary("boss").total, 100)

    def test_missing_player_raises_recognizable_error(self):
        report = self._two_boss_report()
        with self.assertRaisesRegex(LookupError, "找不到玩家"):
            report.detail("boss", "Player-404")

    def _multi_player_report(self, with_miss: bool = False) -> Report:
        roster = instance_roster("Player-1", "Player-2")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(
            damage(
                101.0,
                source="Player-1",
                name="我-服务器",
                amount=100,
                spell_id=1,
                spell_name="火球术",
            )
        )
        builder.handle(
            damage(
                102.0,
                source="Player-1",
                name="我-服务器",
                amount=100,
                spell_id=1,
                spell_name="火球术",
                crit=True,
            )
        )
        builder.handle(
            damage(
                103.0,
                source="Player-1",
                name="我-服务器",
                amount=100,
                spell_id=2,
                spell_name="暗言术",
            )
        )
        builder.handle(CastEvent(103.5, "Player-1", "我-服务器", None, 2, "暗言术"))
        builder.handle(
            damage(
                104.0,
                source="Player-2",
                name="队友",
                amount=100,
                spell_id=1,
                spell_name="火球术",
            )
        )
        builder.handle(CastEvent(104.5, "Player-2", "队友", None, 1, "火球术"))
        if with_miss:
            builder.handle(
                MissEvent(105.0, "Player-1", "我-服务器", "Creature-1", 3, "寒冰箭", "MISS")
            )
        builder.handle(EncounterEvent(200.0, "end", 1, "首领", 100000))
        return builder.build("log.txt")

    def test_summary_shares_ordering_and_dps(self):
        report = self._multi_player_report()
        summary = report.summary("boss")
        self.assertEqual(summary.total, 400)
        self.assertAlmostEqual(summary.duration, 100.0)
        self.assertEqual(
            [player.guid for player in summary.players], ["Player-1", "Player-2"]
        )
        self.assertEqual(
            [player.name for player in summary.players], ["我-服务器", "队友"]
        )
        self.assertAlmostEqual(summary.players[0].share, 0.75)
        self.assertAlmostEqual(summary.players[1].share, 0.25)
        self.assertAlmostEqual(summary.players[0].dps, 3.0)
        self.assertAlmostEqual(summary.players[1].dps, 1.0)

    def test_detail_spell_shares_ordering_and_zero_cast(self):
        report = self._multi_player_report()
        detail = report.detail("boss", "Player-1")
        self.assertEqual([spell.name for spell in detail.spells], ["火球术", "暗言术"])
        fireball, shadow = detail.spells
        self.assertEqual(fireball.total, 200)
        self.assertAlmostEqual(fireball.share, 2.0 / 3.0)
        self.assertEqual(fireball.casts, 0)
        self.assertIsNone(fireball.avg_cast)
        self.assertEqual(fireball.hits, 2)
        self.assertAlmostEqual(fireball.avg_hit, 100.0)
        self.assertAlmostEqual(fireball.crit_pct, 50.0)
        self.assertEqual(shadow.total, 100)
        self.assertAlmostEqual(shadow.share, 1.0 / 3.0)
        self.assertEqual(shadow.casts, 1)
        self.assertAlmostEqual(shadow.avg_cast, 100.0)

    def test_zero_hit_spell_row_has_none_metrics(self):
        report = self._multi_player_report(with_miss=True)
        detail = report.detail("boss", "Player-1")
        self.assertEqual(
            [spell.name for spell in detail.spells], ["火球术", "暗言术", "寒冰箭"]
        )
        miss = detail.spells[-1]
        self.assertEqual(miss.total, 0)
        self.assertAlmostEqual(miss.share, 0.0)
        self.assertEqual(miss.casts, 0)
        self.assertEqual(miss.hits, 0)
        self.assertIsNone(miss.avg_cast)
        self.assertIsNone(miss.avg_hit)
        self.assertIsNone(miss.crit_pct)
        self.assertAlmostEqual(miss.dps, 0.0)
        self.assertEqual(miss.misses, 1)
        self.assertAlmostEqual(miss.miss_pct, 100.0)
        self.assertEqual(
            [(item.kind, item.label, item.count) for item in miss.miss_breakdown],
            [("MISS", "未命中", 1)],
        )

    def test_detail_miss_breakdown_covers_all_types(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(
            damage(101.0, amount=100, spell_id=3, spell_name="寒冰箭")
        )
        miss_types = ["MISS", "DODGE", "PARRY", "BLOCK", "DEFLECT", "ABSORB"]
        for offset, miss_type in enumerate(miss_types, start=1):
            builder.handle(
                MissEvent(
                    101.0 + offset,
                    "Player-1",
                    "我-服务器",
                    "Creature-1",
                    3,
                    "寒冰箭",
                    miss_type,
                )
            )
        builder.handle(EncounterEvent(120.0, "end", 1, "首领", 20000))
        report = builder.build("log.txt")
        spell = report.detail("boss", "Player-1").spells[0]
        self.assertEqual(spell.misses, 6)
        self.assertAlmostEqual(spell.miss_pct, 6.0 / 7.0 * 100.0)
        labels = {item.kind: item.label for item in spell.miss_breakdown}
        self.assertEqual(
            labels,
            {
                "MISS": "未命中",
                "DODGE": "躲闪",
                "PARRY": "招架",
                "BLOCK": "格挡",
                "DEFLECT": "偏斜",
                "ABSORB": "吸收",
            },
        )

    def test_combatant_spec_sets_class_color_and_display_name(self):
        roster = instance_roster("Player-1")
        roster.update(CombatantEvent(99.0, "Player-1", 1487))
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, name="米凯拉-之剑-PvP-CN"))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        player = report.summary("boss").players[0]
        self.assertEqual(player.name, "米凯拉-之剑")
        self.assertEqual(player.class_name, "PRIEST")
        self.assertEqual(player.color, "#FFFFFF")
        detail_player = report.detail("boss", "Player-1").player
        self.assertEqual(detail_player.class_name, "PRIEST")
        self.assertEqual(detail_player.color, "#FFFFFF")

    def test_empty_report_summary_and_missing_detail(self):
        report = Report("log.txt", [])
        summary = report.summary("all")
        self.assertEqual(summary.total, 0)
        self.assertAlmostEqual(summary.duration, 0.0)
        self.assertEqual(summary.players, [])
        with self.assertRaises(PlayerNotFoundError):
            report.detail("all", "nope")

    def test_aggregate_cache_survives_result_mutation(self):
        report = self._two_boss_report()
        first = report.summary("boss")
        self.assertEqual(len(first.players), 1)
        first.players.clear()
        second = report.summary("boss")
        self.assertEqual(len(second.players), 1)
        self.assertEqual(second.players[0].guid, "Player-1")

    def test_pet_spell_merges_across_boss_fights(self):
        roster = instance_roster("Player-1")
        roster.update(PetOwnerEvent(0.0, "Pet-1", "Player-1"))
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, source="Pet-1", name="豹", amount=40))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        builder.handle(EncounterEvent(200.0, "start", 2, "首领", None))
        builder.handle(damage(201.0, source="Pet-1", name="豹", amount=60))
        builder.handle(EncounterEvent(205.0, "end", 2, "首领", 5000))
        report = builder.build("log.txt")
        detail = report.detail("boss", "Player-1")
        self.assertEqual(len(detail.spells), 1)
        spell = detail.spells[0]
        self.assertEqual(spell.name, "火球术（豹）")
        self.assertEqual(spell.total, 100)
        self.assertEqual(spell.hits, 2)
