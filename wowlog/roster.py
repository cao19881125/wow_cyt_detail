from __future__ import annotations

from .classes import class_from_spec_id
from .model import CastEvent, CombatantEvent, DamageEvent, MissEvent, PetOwnerEvent, ZoneEvent


class Roster:
    """维护当前区域与「自己人」名单。"""

    def __init__(self, player_name: str | None = None) -> None:
        self.player_name = player_name
        self.in_instance = False
        self.zone_id = 0
        self.zone_name = ""
        self.members: set[str] = set()
        self.candidates: set[str] = set()
        self.pet_owner: dict[str, str] = {}
        self.player_names: dict[str, str] = {}
        self.player_classes: dict[str, str] = {}
        self.self_guid: str | None = None

    def update(self, event) -> None:
        if isinstance(event, ZoneEvent):
            self._update_zone(event)
            return
        if isinstance(event, CombatantEvent):
            class_name = class_from_spec_id(event.spec_id)
            if class_name:
                self.player_classes[event.guid] = class_name
            if self.in_instance:
                self.members.add(event.guid)
            return
        if isinstance(event, PetOwnerEvent):
            self.pet_owner[event.pet_guid] = event.owner_guid
            return
        if isinstance(event, CastEvent):
            if event.owner_guid and event.source_guid.startswith("Pet-"):
                self.pet_owner[event.source_guid] = event.owner_guid
            self._learn_name(event.source_guid, event.source_name)
            self._learn_self(event.source_guid, event.source_name)
            if self.in_instance:
                self._add_candidate(event.source_guid)
            return
        if isinstance(event, DamageEvent):
            if event.source_owner_guid and event.source_guid.startswith("Pet-"):
                self.pet_owner[event.source_guid] = event.source_owner_guid
            if event.target_owner_guid:
                self.pet_owner[event.target_guid] = event.target_owner_guid
            self._learn_name(event.source_guid, event.source_name)
            self._learn_name(event.target_guid, event.target_name)
            self._learn_self(event.source_guid, event.source_name)
            self._learn_self(event.target_guid, event.target_name)
            if self.in_instance:
                # 只从「参与副本」的互动推断成员：玩家互相伤害可能跨越
                # 野外/副本边界，不能据此把任何一方当成副本成员。
                if not self._is_player_side(event.target_guid):
                    self._add_candidate(event.source_guid)
                if not self._is_player_side(event.source_guid):
                    self._add_candidate(event.target_guid)
            return
        if isinstance(event, MissEvent):
            self._learn_name(event.source_guid, event.source_name)
            self._learn_self(event.source_guid, event.source_name)
            if self.in_instance and not self._is_player_side(event.target_guid):
                self._add_candidate(event.source_guid)

    def _update_zone(self, event: ZoneEvent) -> None:
        if event.zone_type == 1:
            if not self.in_instance or event.zone_id != self.zone_id:
                self.members.clear()
                self.candidates.clear()
            self.in_instance = True
        else:
            self.in_instance = False
            self.members.clear()
            self.candidates.clear()
        self.zone_id = event.zone_id
        self.zone_name = event.zone_name

    def _is_player_side(self, guid: str | None) -> bool:
        owner = self.owner_of(guid)
        return bool(owner and owner.startswith("Player-"))

    def _add_candidate(self, guid: str | None) -> None:
        if self._is_player_side(guid):
            owner = self.owner_of(guid)
            if owner:
                self.candidates.add(owner)

    def _learn_name(self, guid: str | None, name: str | None) -> None:
        if guid and name and guid.startswith("Player-"):
            self.player_names[guid] = name

    def _learn_self(self, guid: str | None, name: str | None) -> None:
        if self.player_name and guid and guid.startswith("Player-") and name == self.player_name:
            self.self_guid = guid

    def owner_of(self, guid: str | None) -> str | None:
        if not guid:
            return None
        return self.pet_owner.get(guid, guid)

    def is_member_guid(self, player_guid: str | None) -> bool:
        if not player_guid:
            return False
        if self.in_instance:
            if self.members:
                return player_guid in self.members or player_guid == self.self_guid
            return player_guid in self.candidates or player_guid == self.self_guid
        return player_guid == self.self_guid

    def is_member_actor(self, guid: str | None, owner_guid: str | None = None) -> bool:
        if not guid:
            return False
        owner = owner_guid or self.owner_of(guid)
        return self.is_member_guid(owner)

    def current_members(self) -> set[str]:
        if self.in_instance:
            base = set(self.members) if self.members else set(self.candidates)
        else:
            base = set()
        if self.self_guid:
            base.add(self.self_guid)
        return base
