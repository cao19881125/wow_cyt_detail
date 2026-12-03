import unittest
from datetime import datetime

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    EncounterEvent,
    MissEvent,
    PetOwnerEvent,
    ZoneEvent,
)
from wowlog.parser import parse_line, parse_timestamp

from tests import fixtures


class TimestampTest(unittest.TestCase):
    def test_parse_timestamp(self):
        value = parse_timestamp("12/1/2026 22:23:05.9268")
        expected = datetime(2026, 12, 1, 22, 23, 5, 926800).timestamp()
        self.assertAlmostEqual(value, expected, places=3)


class SpellDamageTest(unittest.TestCase):
    def test_normal_spell_damage(self):
        event = parse_line(fixtures.SPELL_DAMAGE_NORMAL)
        self.assertIsInstance(event, DamageEvent)
        self.assertEqual(event.source_guid, "Player-6750-07014C0E")
        self.assertEqual(event.source_name, "访岐-洪强-PvP-CN")
        self.assertEqual(event.target_guid, "Creature-0-7120-229-85018-9818-00010ECF22")
        self.assertIsNone(event.target_owner_guid)
        self.assertEqual(event.spell_id, 1280349)
        self.assertEqual(event.spell_name, "奉献")
        self.assertEqual(event.amount, 40)
        self.assertFalse(event.is_crit)
        self.assertEqual(event.school, 2)
        self.assertEqual(event.kind, "spell")

    def test_critical_spell_damage(self):
        event = parse_line(fixtures.SPELL_DAMAGE_CRIT)
        self.assertEqual(event.amount, 61)
        self.assertTrue(event.is_crit)

    def test_periodic_damage(self):
        event = parse_line(fixtures.SPELL_PERIODIC)
        self.assertEqual(event.amount, 127)
        self.assertEqual(event.kind, "periodic")

    def test_range_damage(self):
        event = parse_line(fixtures.RANGE_DAMAGE)
        self.assertEqual(event.amount, 217)
        self.assertEqual(event.kind, "range")

    def test_damage_shield(self):
        event = parse_line(fixtures.DAMAGE_SHIELD)
        self.assertEqual(event.amount, 23)
        self.assertEqual(event.kind, "shield")

    def test_pet_target_owner(self):
        event = parse_line(fixtures.SPELL_DAMAGE_PET_TARGET)
        self.assertEqual(event.target_guid, "Pet-0-7120-229-85018-416-02000BB124")
        self.assertEqual(event.target_owner_guid, "Player-6753-08EF0D7C")
        self.assertEqual(event.amount, 48)


class SwingTest(unittest.TestCase):
    def test_swing_damage_landed_critical(self):
        event = parse_line(fixtures.SWING_LANDED_CRIT)
        self.assertIsInstance(event, DamageEvent)
        self.assertEqual(event.amount, 298)
        self.assertTrue(event.is_crit)
        self.assertEqual(event.spell_id, 6603)
        self.assertEqual(event.spell_name, "自动攻击")
        self.assertEqual(event.kind, "swing")

    def test_pet_swing_owner(self):
        event = parse_line(fixtures.SWING_PET)
        self.assertIsInstance(event, PetOwnerEvent)
        self.assertEqual(event.pet_guid, "Pet-0-7120-229-85018-165189-03003697F6")
        self.assertEqual(event.owner_guid, "Player-6750-0955ABC5")


class CastAndMissTest(unittest.TestCase):
    def test_pet_cast_owner(self):
        event = parse_line(fixtures.CAST_PET)
        self.assertIsInstance(event, CastEvent)
        self.assertEqual(event.owner_guid, "Player-6750-0955ABC5")
        self.assertEqual(event.spell_id, 14920)

    def test_player_cast_has_no_owner(self):
        event = parse_line(fixtures.CAST_PLAYER)
        self.assertIsNone(event.owner_guid)

    def test_spell_missed(self):
        event = parse_line(fixtures.SPELL_MISSED)
        self.assertIsInstance(event, MissEvent)
        self.assertEqual(event.miss_type, "MISS")
        self.assertEqual(event.target_guid, "Creature-0-7120-229-85018-9817-00008ECF22")

    def test_swing_missed(self):
        event = parse_line(fixtures.SWING_MISSED)
        self.assertEqual(event.miss_type, "PARRY")
        self.assertEqual(event.spell_id, 6603)
        self.assertEqual(event.target_guid, "Player-6750-07014C0E")

    def test_spell_periodic_missed(self):
        event = parse_line(fixtures.SPELL_PERIODIC_MISSED)
        self.assertIsInstance(event, MissEvent)
        self.assertEqual(event.spell_id, 16102)
        self.assertEqual(event.miss_type, "ABSORB")

    def test_range_missed(self):
        event = parse_line(fixtures.RANGE_MISSED)
        self.assertIsInstance(event, MissEvent)
        self.assertEqual(event.spell_id, 75)
        self.assertEqual(event.miss_type, "EVADE")


class WorldEventTest(unittest.TestCase):
    def test_environmental_damage(self):
        event = parse_line(fixtures.ENVIRONMENTAL)
        self.assertEqual(event.kind, "environmental")
        self.assertEqual(event.target_guid, "Player-6754-09E0DD87")
        self.assertEqual(event.amount, 4)
        self.assertEqual(event.school, 1)

    def test_zone_instance(self):
        event = parse_line(fixtures.ZONE_INSTANCE)
        self.assertIsInstance(event, ZoneEvent)
        self.assertEqual(event.zone_id, 229)
        self.assertEqual(event.zone_name, "黑石塔")
        self.assertEqual(event.zone_type, 1)

    def test_zone_world(self):
        event = parse_line(fixtures.ZONE_WORLD)
        self.assertEqual(event.zone_type, 0)

    def test_combatant_info(self):
        event = parse_line(fixtures.COMBATANT)
        self.assertIsInstance(event, CombatantEvent)
        self.assertEqual(event.guid, "Player-6750-078B0802")
        self.assertEqual(event.spec_id, 1482)

    def test_combatant_info_without_spec_id(self):
        event = parse_line(
            "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0"
        )
        self.assertIsInstance(event, CombatantEvent)
        self.assertIsNone(event.spec_id)

    def test_encounter_start(self):
        event = parse_line(fixtures.ENCOUNTER_START)
        self.assertIsInstance(event, EncounterEvent)
        self.assertEqual(event.kind, "start")
        self.assertEqual(event.name, "烈焰卫士艾博希尔")

    def test_encounter_end_duration(self):
        event = parse_line(fixtures.ENCOUNTER_END)
        self.assertEqual(event.kind, "end")
        self.assertEqual(event.duration_ms, 17244)


class MalformedTest(unittest.TestCase):
    def test_garbage_line(self):
        self.assertIsNone(parse_line("garbage"))

    def test_unknown_event(self):
        self.assertIsNone(parse_line("12/1/2026 22:23:05.9268  FOO_EVENT,1,2"))

    def test_short_event(self):
        self.assertIsNone(parse_line("12/1/2026 22:23:05.9268  SPELL_DAMAGE,1,2"))
