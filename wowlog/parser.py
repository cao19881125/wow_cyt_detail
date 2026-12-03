from __future__ import annotations

import csv
import re
from datetime import datetime

from .classes import SPEC_CLASSES
from .model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    EncounterEvent,
    Event,
    MissEvent,
    PetOwnerEvent,
    ZoneEvent,
)

SPELL_LIKE = {
    "SPELL_DAMAGE": "spell",
    "SPELL_PERIODIC_DAMAGE": "periodic",
    "RANGE_DAMAGE": "range",
    "DAMAGE_SHIELD": "shield",
}

MISS_LIKE = {
    "SPELL_MISSED",
    "SPELL_PERIODIC_MISSED",
    "SPELL_BUILDING_MISSED",
    "RANGE_MISSED",
    "DAMAGE_SHIELD_MISSED",
}

TS_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4}) (\d{2}):(\d{2}):(\d{2})\.(\d+)$")
ZERO_GUIDS = {"", "0", "nil", "0000000000000000"}


def parse_timestamp(text: str) -> float:
    match = TS_RE.match(text)
    if match is None:
        raise ValueError(f"bad timestamp: {text!r}")
    month, day, year, hour, minute, second, fraction = match.groups()
    microsecond = int(fraction.ljust(6, "0")[:6])
    return datetime(
        int(year), int(month), int(day), int(hour), int(minute), int(second), microsecond
    ).timestamp()


def split_fields(payload: str) -> list[str]:
    return next(csv.reader([payload]))


def normalize_guid(value: str) -> str | None:
    value = value.strip()
    if value in ZERO_GUIDS:
        return None
    return value


def _combatant_spec_id(fields: list[str]) -> int | None:
    # 12.x 及 WoW Forever 在索引 25；10.x/11.x 没有索引 7 的新字段，专精在 24。
    for index in (25, 24):
        if len(fields) <= index:
            continue
        raw = fields[index].strip()
        if not raw.isdigit():
            continue
        value = int(raw)
        if value in SPEC_CLASSES:
            return value
    return None


def parse_line(line: str) -> Event | None:
    line = line.rstrip("\r\n")
    if not line:
        return None
    timestamp_text, sep, payload = line.partition("  ")
    if not sep:
        return None
    try:
        timestamp = parse_timestamp(timestamp_text)
        fields = split_fields(payload)
    except (ValueError, csv.Error):
        return None
    if not fields:
        return None

    sub_event = fields[0]
    try:
        if sub_event in SPELL_LIKE:
            if len(fields) < 39:
                return None
            return DamageEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                source_owner_guid=None,
                target_guid=fields[5],
                target_name=fields[6],
                target_owner_guid=normalize_guid(fields[13]),
                spell_id=int(fields[9]),
                spell_name=fields[10],
                amount=int(fields[31]),
                is_crit=fields[38] == "1",
                school=int(fields[34]),
                kind=SPELL_LIKE[sub_event],
            )

        if sub_event == "SWING_DAMAGE_LANDED":
            if len(fields) < 36:
                return None
            return DamageEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                source_owner_guid=None,
                target_guid=fields[5],
                target_name=fields[6],
                target_owner_guid=normalize_guid(fields[10]),
                spell_id=6603,
                spell_name="自动攻击",
                amount=int(fields[28]),
                is_crit=fields[35] == "1",
                school=int(fields[31]),
                kind="swing",
            )

        if sub_event == "SWING_DAMAGE":
            if len(fields) < 11 or not fields[1].startswith("Pet-"):
                return None
            owner = normalize_guid(fields[10])
            if owner is None:
                return None
            return PetOwnerEvent(timestamp=timestamp, pet_guid=fields[1], owner_guid=owner)

        if sub_event == "SPELL_CAST_SUCCESS":
            if len(fields) < 14:
                return None
            return CastEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                owner_guid=normalize_guid(fields[13]),
                spell_id=int(fields[9]),
                spell_name=fields[10],
            )

        if sub_event in MISS_LIKE:
            if len(fields) < 13:
                return None
            return MissEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                target_guid=fields[5],
                spell_id=int(fields[9]),
                spell_name=fields[10],
                miss_type=fields[12],
            )

        if sub_event == "SWING_MISSED":
            if len(fields) < 10:
                return None
            return MissEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                target_guid=fields[5],
                spell_id=6603,
                spell_name="自动攻击",
                miss_type=fields[9],
            )

        if sub_event == "ENVIRONMENTAL_DAMAGE":
            if len(fields) < 29:
                return None
            return DamageEvent(
                timestamp=timestamp,
                source_guid=fields[1],
                source_name=fields[2],
                source_owner_guid=None,
                target_guid=fields[5],
                target_name=fields[6],
                target_owner_guid=normalize_guid(fields[10]),
                spell_id=0,
                spell_name=fields[28],
                amount=int(fields[29]),
                is_crit=False,
                school=int(fields[32]),
                kind="environmental",
            )

        if sub_event == "COMBATANT_INFO":
            if len(fields) < 2:
                return None
            return CombatantEvent(
                timestamp=timestamp,
                guid=fields[1],
                spec_id=_combatant_spec_id(fields),
            )

        if sub_event == "ZONE_CHANGE":
            if len(fields) < 4:
                return None
            return ZoneEvent(
                timestamp=timestamp,
                zone_id=int(fields[1]),
                zone_name=fields[2],
                zone_type=int(fields[3]),
            )

        if sub_event == "ENCOUNTER_START":
            if len(fields) < 3:
                return None
            return EncounterEvent(
                timestamp=timestamp,
                kind="start",
                encounter_id=int(fields[1]),
                name=fields[2],
                duration_ms=None,
            )

        if sub_event == "ENCOUNTER_END":
            if len(fields) < 7:
                return None
            return EncounterEvent(
                timestamp=timestamp,
                kind="end",
                encounter_id=int(fields[1]),
                name=fields[2],
                duration_ms=int(fields[6]),
            )
    except (ValueError, IndexError):
        return None
    return None
