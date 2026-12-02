import unittest

from wowlog.model import CastEvent, CombatantEvent, DamageEvent, MissEvent, PetOwnerEvent, ZoneEvent
from wowlog.roster import Roster
from wowlog.session import Session


def instance_roster(*guids: str) -> Roster:
    roster = Roster(None)
    roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
    for guid in guids:
        roster.update(CombatantEvent(0.0, guid))
    return roster


def open_roster(name: str) -> Roster:
    roster = Roster(name)
    roster.update(ZoneEvent(0.0, 0, "野外", 0))
    return roster


def damage(ts: float, source: str, target: str = "Creature-1", amount: int = 10,
           source_name: str = "来源", target_name: str = "目标") -> DamageEvent:
    return DamageEvent(
        timestamp=ts,
        source_guid=source,
        source_name=source_name,
        source_owner_guid=None,
        target_guid=target,
        target_name=target_name,
        target_owner_guid=None,
        spell_id=1,
        spell_name="技能",
        amount=amount,
        is_crit=False,
        school=1,
        kind="spell",
    )


class SessionTest(unittest.TestCase):
    def test_damage_starts_and_silence_ends(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Player-1"))
        self.assertTrue(session.active)
        self.assertIsNone(session.check_timeout(104.9))
        stat = session.check_timeout(105.0)
        self.assertIsNotNone(stat)
        self.assertFalse(session.active)
        self.assertEqual(stat.total, 10)

    def test_cast_does_not_start_fight(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.handle(CastEvent(100.0, "Player-1", "来源", None, 1, "技能"))
        self.assertFalse(session.active)

    def test_cast_does_not_extend_fight(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Player-1"))
        session.handle(CastEvent(104.0, "Player-1", "来源", None, 1, "技能"))
        self.assertIsNotNone(session.check_timeout(105.0))

    def test_non_member_damage_ignored(self):
        roster = open_roster("我-服务器")
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Player-2", source_name="路人"))
        self.assertFalse(session.active)

    def test_taking_damage_starts_open_world_fight(self):
        roster = open_roster("我-服务器")
        session = Session(roster, silence_seconds=5.0)
        event = damage(100.0, "Creature-1", target="Player-1", target_name="我-服务器")
        roster.update(event)
        session.handle(event)
        self.assertTrue(session.active)
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.actors, [])

    def test_pet_damage_counts_for_owner(self):
        roster = instance_roster("Player-1")
        roster.update(CombatantEvent(0.0, "Player-1"))
        roster.update(PetOwnerEvent(0.0, "Pet-1", "Player-1"))
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Pet-1", source_name="豹"))
        self.assertTrue(session.active)
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.total, 10)

    def test_instance_session_ignores_player_vs_player_damage_before_combatant_info(self):
        roster = Roster(None)
        roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
        session = Session(roster, silence_seconds=5.0)
        first = damage(100.0, "Player-1")
        roster.update(first)
        session.handle(first)
        self.assertTrue(session.active)
        cross = damage(101.0, "Player-2", target="Player-1", amount=34)
        roster.update(cross)
        session.handle(cross)
        stat = session.check_timeout(106.0)
        self.assertIsNotNone(stat)
        self.assertEqual(stat.total, 10)
        self.assertFalse(any(actor.guid == "Player-2" for actor in stat.actors))

    def test_instance_session_ignores_pet_vs_player_damage_before_combatant_info(self):
        roster = Roster(None)
        roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
        session = Session(roster, silence_seconds=5.0)
        first = damage(100.0, "Player-1")
        roster.update(first)
        session.handle(first)
        roster.update(PetOwnerEvent(100.5, "Pet-2", "Player-2"))
        cross = damage(101.0, "Pet-2", target="Player-1", amount=34)
        roster.update(cross)
        session.handle(cross)
        stat = session.check_timeout(106.0)
        self.assertEqual(stat.total, 10)
        self.assertFalse(any(actor.guid in ("Player-2", "Pet-2") for actor in stat.actors))

    def test_instance_session_ignores_outsider_miss_before_combatant_info(self):
        roster = Roster(None)
        roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
        session = Session(roster, silence_seconds=5.0)
        first = damage(100.0, "Player-1")
        roster.update(first)
        session.handle(first)
        miss = MissEvent(
            timestamp=101.0,
            source_guid="Player-2",
            source_name="路人",
            target_guid="Player-1",
            spell_id=1,
            spell_name="技能",
            miss_type="MISS",
        )
        roster.update(miss)
        session.handle(miss)
        stat = session.check_timeout(106.0)
        self.assertEqual(stat.total, 10)
        self.assertFalse(any(actor.guid == "Player-2" for actor in stat.actors))

    def test_instance_taking_damage_from_creature_starts_fight_before_combatant_info(self):
        roster = Roster(None)
        roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
        session = Session(roster, silence_seconds=5.0)
        incoming = damage(100.0, "Creature-1", target="Player-1", amount=5)
        roster.update(incoming)
        session.handle(incoming)
        self.assertTrue(session.active)
        hit = damage(101.0, "Player-1", amount=10)
        roster.update(hit)
        session.handle(hit)
        stat = session.check_timeout(106.0)
        self.assertEqual(stat.total, 10)
        self.assertEqual([actor.guid for actor in stat.actors], ["Player-1"])

    def test_instance_session_counts_pet_of_candidate(self):
        roster = Roster(None)
        roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
        session = Session(roster, silence_seconds=5.0)
        first = damage(100.0, "Player-1")
        roster.update(first)
        session.handle(first)
        roster.update(PetOwnerEvent(100.5, "Pet-1", "Player-1"))
        pet_hit = damage(101.0, "Pet-1", amount=7)
        roster.update(pet_hit)
        session.handle(pet_hit)
        stat = session.check_timeout(106.0)
        self.assertEqual(stat.total, 17)

    def test_report_keeps_members_after_leaving_instance(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Player-1"))
        roster.update(ZoneEvent(101.0, 0, "灼热峡谷", 0))
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.total, 10)
        self.assertEqual(stat.actors[0].guid, "Player-1")

    def test_encounter_name_is_used(self):
        from wowlog.model import EncounterEvent
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.handle(EncounterEvent(99.0, "start", 3062, "烈焰卫士艾博希尔", None))
        session.handle(damage(100.0, "Player-1"))
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.name, "烈焰卫士艾博希尔")

    def test_zone_change_clears_pending_encounter_name(self):
        from wowlog.model import EncounterEvent, ZoneEvent
        roster = open_roster("我-服务器")
        session = Session(roster, silence_seconds=5.0)
        session.handle(EncounterEvent(99.0, "start", 3062, "旧首领", None))
        session.handle(ZoneEvent(99.5, 0, "野外", 0))
        event = damage(100.0, "Creature-1", target="Player-1", target_name="我-服务器")
        roster.update(event)
        session.handle(event)
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.name, "野外战斗")

    def test_encounter_ignores_silence_timeout(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.start_encounter("首领", 100.0)
        session.handle(damage(101.0, "Player-1"))
        self.assertIsNone(session.check_timeout(500.0))
        self.assertTrue(session.active)

    def test_finish_encounter_uses_explicit_end_time(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.start_encounter("首领", 100.0)
        session.handle(damage(101.0, "Player-1"))
        stat = session.finish_encounter(110.0)
        self.assertIsNotNone(stat)
        self.assertEqual(stat.start_time, 100.0)
        self.assertEqual(stat.end_time, 110.0)
        self.assertEqual(stat.duration, 10.0)
        self.assertFalse(session.active)
        self.assertIsNone(session.check_timeout(500.0))

    def test_start_encounter_rejects_active_session(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.start_encounter("首领", 100.0)
        with self.assertRaises(RuntimeError):
            session.start_encounter("另一个首领", 101.0)

    def test_normal_fight_can_start_after_encounter(self):
        roster = instance_roster("Player-1")
        session = Session(roster, silence_seconds=5.0)
        session.start_encounter("首领", 100.0)
        session.handle(damage(101.0, "Player-1"))
        session.finish_encounter(110.0)
        session.handle(damage(200.0, "Player-1"))
        stat = session.check_timeout(205.0)
        self.assertIsNotNone(stat)
        self.assertEqual(stat.total, 10)
