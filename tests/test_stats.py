import unittest

from wowlog.model import CastEvent, DamageEvent, MissEvent
from wowlog.stats import StatsAccumulator, build_session_stat


def damage(spell_id=1, spell_name="火球术", amount=100, crit=False,
           source="Player-1", name="我-服务器", kind="spell"):
    return DamageEvent(
        timestamp=0.0,
        source_guid=source,
        source_name=name,
        source_owner_guid=None,
        target_guid="Creature-1",
        target_name="怪",
        target_owner_guid=None,
        spell_id=spell_id,
        spell_name=spell_name,
        amount=amount,
        is_crit=crit,
        school=4,
        kind=kind,
    )


class StatsTest(unittest.TestCase):
    def test_damage_aggregation(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(amount=100))
        acc.add_damage(damage(amount=200, crit=True))
        acc.add_damage(damage(spell_id=2, spell_name="冰锥术", amount=50))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 100.0, 110.0, "测试战斗")
        self.assertEqual(stat.name, "测试战斗")
        self.assertEqual(stat.total, 350)
        self.assertEqual(len(stat.actors), 1)
        actor = stat.actors[0]
        self.assertEqual(actor.total, 350)
        fireball = next(s for s in actor.spells.values() if s.spell_id == 1)
        self.assertEqual(fireball.total, 300)
        self.assertEqual(fireball.hits, 2)
        self.assertEqual(fireball.crits, 1)
        self.assertEqual(fireball.crit_total, 200)
        self.assertEqual(fireball.max_hit, 200)
        self.assertEqual(fireball.min_hit, 100)

    def test_cast_and_miss(self):
        acc = StatsAccumulator()
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 1, "火球术"))
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 1, "火球术"))
        acc.add_miss(MissEvent(0.0, "Player-1", "我-服务器", "Creature-1", 1, "火球术", "MISS"))
        acc.add_miss(MissEvent(0.0, "Player-1", "我-服务器", "Creature-1", 1, "火球术", "DODGE"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.casts, 2)
        self.assertEqual(spell.misses["MISS"], 1)
        self.assertEqual(spell.misses["DODGE"], 1)

    def test_pet_damage_merges_into_owner(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Player-1", name="主人-服务器", amount=100))
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        stat = build_session_stat(
            acc, {"Player-1"}, {"Pet-1": "Player-1"}, {}, 0.0, 10.0, "测试"
        )
        self.assertEqual(stat.total, 150)
        self.assertEqual(len(stat.actors), 1)
        names = {s.spell_name for s in stat.actors[0].spells.values()}
        self.assertIn("火球术", names)
        self.assertIn("火球术（豹）", names)

    def test_pet_only_uses_player_name(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        stat = build_session_stat(
            acc,
            {"Player-1"},
            {"Pet-1": "Player-1"},
            {"Player-1": "主人-服务器"},
            0.0,
            10.0,
            "测试",
        )
        self.assertEqual(stat.actors[0].name, "主人-服务器")

    def test_non_member_filtered(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Player-2", name="路人", amount=999))
        acc.add_damage(damage(source="Player-1", name="我-服务器", amount=10))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.total, 10)
        self.assertEqual(stat.actors[0].name, "我-服务器")

    def test_swing_spell(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(spell_id=6603, spell_name="自动攻击", amount=42, kind="swing"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.spell_id, 6603)
        self.assertEqual(spell.total, 42)

    def test_cast_only_player_kept_as_participant(self):
        acc = StatsAccumulator()
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 2, "王者祝福"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(len(stat.actors), 1)
        self.assertEqual(stat.actors[0].name, "我-服务器")
        self.assertEqual(stat.actors[0].total, 0)
        self.assertEqual(stat.actors[0].spells, {})

    def test_environmental_damage_skipped(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(kind="environmental"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.actors, [])
        self.assertEqual(stat.total, 0)

    def test_zero_damage_counts_as_hit(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(amount=0))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.total, 0)
        self.assertEqual(spell.hits, 1)
        self.assertEqual(spell.min_hit, 0)

    def test_zero_damage_member_included_as_participant(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(amount=100))
        stat = build_session_stat(
            acc,
            {"Player-1", "Player-2"},
            {},
            {"Player-2": "安安-的饕餮袈裟-PvP-CN"},
            0.0,
            10.0,
            "测试",
            player_classes={"Player-2": "DRUID"},
        )
        self.assertEqual(
            [(actor.guid, actor.name, actor.total) for actor in stat.actors],
            [("Player-1", "我-服务器", 100), ("Player-2", "安安-的饕餮袈裟", 0)],
        )
        self.assertEqual(stat.actors[1].class_name, "DRUID")
        self.assertEqual(stat.total, 100)

    def test_empty_accumulator(self):
        stat = build_session_stat(StatsAccumulator(), {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.actors, [])
        self.assertEqual(stat.total, 0)
        self.assertEqual(stat.duration, 10.0)

    def test_duplicate_pet_spell_names(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        acc.add_damage(damage(source="Pet-2", name="狼", amount=30))
        stat = build_session_stat(
            acc,
            {"Player-1"},
            {"Pet-1": "Player-1", "Pet-2": "Player-1"},
            {"Player-1": "主人-服务器"},
            0.0,
            10.0,
            "测试",
        )
        names = {s.spell_name for s in stat.actors[0].spells.values()}
        self.assertEqual(names, {"火球术（豹）", "火球术（狼）"})
        self.assertEqual(stat.actors[0].total, 80)

    def test_pet_only_missing_player_name(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        stat = build_session_stat(acc, {"Player-1"}, {"Pet-1": "Player-1"}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.actors[0].name, "未知玩家")

    def test_miss_only_spell_kept(self):
        acc = StatsAccumulator()
        acc.add_miss(MissEvent(0.0, "Player-1", "我-服务器", "Creature-1", 1, "火球术", "MISS"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.total, 0)
        self.assertEqual(spell.hits, 0)
        self.assertIsNone(spell.min_hit)
        self.assertEqual(spell.misses["MISS"], 1)
