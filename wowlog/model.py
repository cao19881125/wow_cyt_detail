from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class DamageEvent:
    timestamp: float
    source_guid: str
    source_name: str
    source_owner_guid: str | None
    target_guid: str
    target_name: str
    target_owner_guid: str | None
    spell_id: int
    spell_name: str
    amount: int
    is_crit: bool
    school: int
    kind: str


@dataclass(slots=True)
class CastEvent:
    timestamp: float
    source_guid: str
    source_name: str
    owner_guid: str | None
    spell_id: int
    spell_name: str


@dataclass(slots=True)
class MissEvent:
    timestamp: float
    source_guid: str
    source_name: str
    target_guid: str
    spell_id: int
    spell_name: str
    miss_type: str


@dataclass(slots=True)
class PetOwnerEvent:
    timestamp: float
    pet_guid: str
    owner_guid: str


@dataclass(slots=True)
class CombatantEvent:
    timestamp: float
    guid: str
    spec_id: int | None = None


@dataclass(slots=True)
class ZoneEvent:
    timestamp: float
    zone_id: int
    zone_name: str
    zone_type: int


@dataclass(slots=True)
class EncounterEvent:
    timestamp: float
    kind: str
    encounter_id: int
    name: str
    duration_ms: int | None


Event = (
    DamageEvent
    | CastEvent
    | MissEvent
    | PetOwnerEvent
    | CombatantEvent
    | ZoneEvent
    | EncounterEvent
)
