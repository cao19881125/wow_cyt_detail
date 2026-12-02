from __future__ import annotations

from .model import (
    CastEvent,
    DamageEvent,
    EncounterEvent,
    MissEvent,
    ZoneEvent,
)
from .roster import Roster
from .stats import SessionStat, StatsAccumulator, build_session_stat


class Session:
    def __init__(self, roster: Roster, silence_seconds: float = 5.0) -> None:
        self.roster = roster
        self.silence_seconds = silence_seconds
        self.active = False
        self.instance_session = False
        self.start_time = 0.0
        self.last_damage_time = 0.0
        self.name = "野外战斗"
        self.stats = StatsAccumulator()
        self.member_guids: set[str] = set()
        self.pet_owner: dict[str, str] = {}
        self.player_names: dict[str, str] = {}
        self._pending_name: str | None = None

    def handle(self, event) -> None:
        if isinstance(event, ZoneEvent):
            self._pending_name = None
            return

        if isinstance(event, EncounterEvent):
            if event.kind == "start":
                self._pending_name = event.name
                if self.active:
                    self.name = event.name
            return

        if isinstance(event, DamageEvent):
            if not self._is_involved(event):
                return
            if not self.active:
                self._begin(event.timestamp)
            if event.timestamp > self.last_damage_time:
                self.last_damage_time = event.timestamp
            self._refresh_members()
            if self._should_accumulate(event.source_guid):
                self.stats.add_damage(event)
            return

        if isinstance(event, CastEvent):
            if not self.active:
                return
            self._refresh_members()
            if self._should_accumulate(event.source_guid):
                self.stats.add_cast(event)
            return

        if isinstance(event, MissEvent):
            if not self.active:
                return
            self._refresh_members()
            if self._should_accumulate(event.source_guid):
                self.stats.add_miss(event)

    def _begin(self, timestamp: float) -> None:
        self.active = True
        self.instance_session = self.roster.in_instance
        self.start_time = timestamp
        self.last_damage_time = timestamp
        self.stats = StatsAccumulator()
        self.member_guids = set()
        self.pet_owner = {}
        self.player_names = {}
        if self._pending_name:
            self.name = self._pending_name
            self._pending_name = None
        else:
            self.name = "副本战斗" if self.roster.in_instance else "野外战斗"
        self._refresh_members()

    def _is_involved(self, event: DamageEvent) -> bool:
        if event.kind == "environmental":
            return self.roster.is_member_actor(event.target_guid, event.target_owner_guid)
        return (
            self.roster.is_member_actor(event.source_guid, event.source_owner_guid)
            or self.roster.is_member_actor(event.target_guid, event.target_owner_guid)
        )

    def _should_accumulate(self, source_guid: str) -> bool:
        if self.roster.in_instance:
            return source_guid.startswith(("Player-", "Pet-")) or self.roster.is_member_actor(source_guid)
        return self.roster.is_member_actor(source_guid)

    def _refresh_members(self) -> None:
        if self.roster.in_instance:
            current = self.roster.current_members()
            if current:
                self.member_guids = set(current)
        elif not self.instance_session:
            current = self.roster.current_members()
            if current:
                self.member_guids = set(current)
        self.pet_owner.update(self.roster.pet_owner)
        self.player_names.update(self.roster.player_names)

    def preview(self) -> SessionStat:
        self._refresh_members()
        return build_session_stat(
            self.stats,
            set(self.member_guids),
            dict(self.pet_owner),
            dict(self.player_names),
            self.start_time,
            max(self.last_damage_time, self.start_time),
            self.name,
        )

    def check_timeout(self, now: float) -> SessionStat | None:
        if not self.active:
            return None
        if now - self.last_damage_time < self.silence_seconds:
            return None
        return self.end(now)

    def end(self, now: float) -> SessionStat | None:
        if not self.active:
            return None
        self._refresh_members()
        stat = build_session_stat(
            self.stats,
            set(self.member_guids),
            dict(self.pet_owner),
            dict(self.player_names),
            self.start_time,
            self.last_damage_time,
            self.name,
        )
        self.active = False
        self.stats = StatsAccumulator()
        self._pending_name = None
        return stat
