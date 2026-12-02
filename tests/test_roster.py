import unittest

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    MissEvent,
    PetOwnerEvent,
    ZoneEvent,
)
from wowlog.roster import Roster


def zone(zone_type: int, zone_id: int = 229) -> ZoneEvent:
    return ZoneEvent(timestamp=0.0, zone_id=zone_id, zone_name="测试区域", zone_type=zone_type)


def damage(source_guid: str, source_name: str, target_guid: str = "Creature-1",
           target_name: str = "怪", source_owner: str | None = None,
           target_owner: str | None = None) -> DamageEvent:
    return DamageEvent(
        timestamp=0.0,
        source_guid=source_guid,
        source_name=source_name,
        source_owner_guid=source_owner,
        target_guid=target_guid,
        target_name=target_name,
        target_owner_guid=target_owner,
        spell_id=1,
        spell_name="技能",
        amount=10,
        is_crit=False,
        school=1,
        kind="spell",
    )


class RosterTest(unittest.TestCase):
    def test_open_world_only_self(self):
        roster = Roster("我-服务器")
        roster.update(zone(0))
        roster.update(damage("Player-1", "我-服务器"))
        roster.update(damage("Player-2", "路人-服务器"))
        self.assertEqual(roster.self_guid, "Player-1")
        self.assertTrue(roster.is_member_actor("Player-1"))
        self.assertFalse(roster.is_member_actor("Player-2"))
        self.assertEqual(roster.current_members(), {"Player-1"})

    def test_self_learned_when_only_taking_damage(self):
        roster = Roster("我-服务器")
        roster.update(zone(0))
        roster.update(damage("Creature-1", "怪", target_guid="Player-1", target_name="我-服务器"))
        self.assertEqual(roster.self_guid, "Player-1")
        self.assertTrue(roster.is_member_actor("Player-1"))

    def test_instance_candidates_before_combatant_info(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(damage("Player-1", "队友"))
        self.assertTrue(roster.is_member_actor("Player-1"))

    def test_combatant_info_is_authoritative(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(damage("Player-1", "旧队友"))
        roster.update(CombatantEvent(timestamp=0.0, guid="Player-2"))
        self.assertTrue(roster.is_member_actor("Player-2"))
        self.assertFalse(roster.is_member_actor("Player-1"))
        self.assertEqual(roster.current_members(), {"Player-2"})

    def test_pet_owner_from_cast(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(CombatantEvent(timestamp=0.0, guid="Player-1"))
        roster.update(
            CastEvent(
                timestamp=0.0,
                source_guid="Pet-1",
                source_name="豹",
                owner_guid="Player-1",
                spell_id=1,
                spell_name="技能",
            )
        )
        self.assertTrue(roster.is_member_actor("Pet-1"))

    def test_pet_owner_from_swing(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(CombatantEvent(timestamp=0.0, guid="Player-1"))
        roster.update(PetOwnerEvent(timestamp=0.0, pet_guid="Pet-1", owner_guid="Player-1"))
        self.assertTrue(roster.is_member_actor("Pet-1"))

    def test_leaving_instance_clears_members(self):
        roster = Roster("我-服务器")
        roster.update(zone(1))
        roster.update(CombatantEvent(timestamp=0.0, guid="Player-2"))
        roster.update(zone(0))
        self.assertFalse(roster.is_member_actor("Player-2"))

    def test_player_vs_player_damage_adds_no_candidates(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(
            damage(
                "Player-1",
                "路人",
                target_guid="Player-2",
                target_name="队友",
            )
        )
        self.assertFalse(roster.is_member_actor("Player-1"))
        self.assertFalse(roster.is_member_actor("Player-2"))

    def test_creature_damage_on_player_adds_candidate(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(damage("Creature-1", "怪", target_guid="Player-1", target_name="队友"))
        self.assertTrue(roster.is_member_actor("Player-1"))

    def test_creature_damage_on_pet_adds_owner(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(
            damage(
                "Creature-1",
                "怪",
                target_guid="Pet-1",
                target_name="豹",
                target_owner="Player-1",
            )
        )
        self.assertTrue(roster.is_member_actor("Pet-1"))

    def test_miss_on_player_adds_no_candidate(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(
            MissEvent(
                timestamp=0.0,
                source_guid="Player-1",
                source_name="路人",
                target_guid="Player-2",
                spell_id=1,
                spell_name="技能",
                miss_type="MISS",
            )
        )
        self.assertFalse(roster.is_member_actor("Player-1"))

        roster.update(
            MissEvent(
                timestamp=0.0,
                source_guid="Player-3",
                source_name="队友",
                target_guid="Creature-1",
                spell_id=1,
                spell_name="技能",
                miss_type="MISS",
            )
        )
        self.assertTrue(roster.is_member_actor("Player-3"))

    def test_pet_target_owner_from_event(self):
        roster = Roster(None)
        roster.update(zone(1))
        roster.update(CombatantEvent(timestamp=0.0, guid="Player-1"))
        roster.update(
            damage(
                "Creature-1",
                "怪",
                target_guid="Pet-1",
                target_name="豹",
                target_owner="Player-1",
            )
        )
        self.assertTrue(roster.is_member_actor("Pet-1"))
