from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .classes import display_player_name
from .model import CastEvent, DamageEvent, MissEvent


@dataclass
class SpellStat:
    spell_id: int
    spell_name: str
    total: int = 0
    hits: int = 0
    casts: int = 0
    crits: int = 0
    crit_total: int = 0
    max_hit: int = 0
    min_hit: int | None = None
    normal_total: int = 0
    normal_hits: int = 0
    normal_max_hit: int = 0
    normal_min_hit: int | None = None
    crit_hits: int = 0
    crit_max_hit: int = 0
    crit_min_hit: int | None = None
    misses: Counter = field(default_factory=Counter)

    def add_damage(self, amount: int, is_crit: bool) -> None:
        self.total += amount
        self.hits += 1
        if is_crit:
            self.crits += 1
            self.crit_total += amount
            self.crit_hits += 1
            self.crit_max_hit = max(self.crit_max_hit, amount)
            if self.crit_min_hit is None or amount < self.crit_min_hit:
                self.crit_min_hit = amount
        else:
            self.normal_total += amount
            self.normal_hits += 1
            self.normal_max_hit = max(self.normal_max_hit, amount)
            if self.normal_min_hit is None or amount < self.normal_min_hit:
                self.normal_min_hit = amount
        if amount > self.max_hit:
            self.max_hit = amount
        if self.min_hit is None or amount < self.min_hit:
            self.min_hit = amount

    def add_cast(self) -> None:
        self.casts += 1

    def add_miss(self, miss_type: str) -> None:
        self.misses[miss_type] += 1

    def merge(self, other: "SpellStat") -> None:
        self.total += other.total
        self.hits += other.hits
        self.casts += other.casts
        self.crits += other.crits
        self.crit_total += other.crit_total
        self.max_hit = max(self.max_hit, other.max_hit)
        if other.min_hit is not None:
            if self.min_hit is None:
                self.min_hit = other.min_hit
            else:
                self.min_hit = min(self.min_hit, other.min_hit)
        self.normal_total += other.normal_total
        self.normal_hits += other.normal_hits
        self.normal_max_hit = max(self.normal_max_hit, other.normal_max_hit)
        if other.normal_min_hit is not None:
            if self.normal_min_hit is None:
                self.normal_min_hit = other.normal_min_hit
            else:
                self.normal_min_hit = min(self.normal_min_hit, other.normal_min_hit)
        self.crit_hits += other.crit_hits
        self.crit_max_hit = max(self.crit_max_hit, other.crit_max_hit)
        if other.crit_min_hit is not None:
            if self.crit_min_hit is None:
                self.crit_min_hit = other.crit_min_hit
            else:
                self.crit_min_hit = min(self.crit_min_hit, other.crit_min_hit)
        self.misses.update(other.misses)


@dataclass
class RawActor:
    guid: str
    name: str
    total: int = 0
    spells: dict[int, SpellStat] = field(default_factory=dict)


@dataclass
class ActorStat:
    guid: str
    name: str
    total: int = 0
    spells: dict[tuple[int, str], SpellStat] = field(default_factory=dict)
    class_name: str | None = None


@dataclass
class SessionStat:
    name: str
    start_time: float
    end_time: float
    actors: list[ActorStat]
    total: int

    @property
    def duration(self) -> float:
        return max(self.end_time - self.start_time, 0.001)


class StatsAccumulator:
    def __init__(self) -> None:
        self.actors: dict[str, RawActor] = {}

    def _actor(self, guid: str, name: str) -> RawActor:
        actor = self.actors.get(guid)
        if actor is None:
            actor = RawActor(guid=guid, name=name)
            self.actors[guid] = actor
        elif name and not actor.name:
            actor.name = name
        return actor

    def _spell(self, actor: RawActor, spell_id: int, spell_name: str) -> SpellStat:
        stat = actor.spells.get(spell_id)
        if stat is None:
            stat = SpellStat(spell_id=spell_id, spell_name=spell_name)
            actor.spells[spell_id] = stat
        return stat

    def add_damage(self, event: DamageEvent) -> None:
        if event.kind == "environmental":
            return
        actor = self._actor(event.source_guid, event.source_name)
        stat = self._spell(actor, event.spell_id, event.spell_name)
        stat.add_damage(event.amount, event.is_crit)
        actor.total += event.amount

    def add_cast(self, event: CastEvent) -> None:
        actor = self._actor(event.source_guid, event.source_name)
        self._spell(actor, event.spell_id, event.spell_name).add_cast()

    def add_miss(self, event: MissEvent) -> None:
        actor = self._actor(event.source_guid, event.source_name)
        self._spell(actor, event.spell_id, event.spell_name).add_miss(event.miss_type)


def build_session_stat(
    accumulator: StatsAccumulator,
    member_guids: set[str],
    pet_owner: dict[str, str],
    player_names: dict[str, str],
    start_time: float,
    end_time: float,
    name: str,
    player_classes: dict[str, str] | None = None,
) -> SessionStat:
    merged: dict[str, ActorStat] = {}
    for raw in accumulator.actors.values():
        owner = pet_owner.get(raw.guid, raw.guid)
        if owner not in member_guids:
            continue
        actor = merged.get(owner)
        if actor is None:
            raw_name = (
                display_player_name(raw.name)
                if raw.guid == owner and raw.name
                else ""
            )
            owner_name = display_player_name(player_names.get(owner, ""))
            actor_name = raw_name or owner_name or "未知玩家"
            actor = ActorStat(
                guid=owner,
                name=actor_name,
                class_name=(player_classes or {}).get(owner),
            )
            merged[owner] = actor
        if raw.guid == owner and raw.name:
            actor.name = display_player_name(raw.name)
        for spell in raw.spells.values():
            display_name = (
                spell.spell_name if raw.guid == owner else f"{spell.spell_name}（{raw.name}）"
            )
            key = (spell.spell_id, display_name)
            target = actor.spells.get(key)
            if target is None:
                target = SpellStat(spell.spell_id, display_name)
                actor.spells[key] = target
            target.merge(spell)
        actor.total += raw.total

    if merged:
        # 即使成员没有造成伤害（例如纯治疗），也要作为参战者出现在报告里。
        for guid in member_guids:
            owner = pet_owner.get(guid, guid)
            if owner in merged:
                continue
            merged[owner] = ActorStat(
                guid=owner,
                name=display_player_name(player_names.get(owner, ""))
                or "未知玩家",
                class_name=(player_classes or {}).get(owner),
            )

    for actor in merged.values():
        for key in list(actor.spells):
            spell = actor.spells[key]
            if spell.total == 0 and spell.hits == 0 and not spell.misses:
                del actor.spells[key]

    actors = list(merged.values())
    actors.sort(key=lambda item: (-item.total, item.name))
    total = sum(actor.total for actor in actors)
    return SessionStat(
        name=name,
        start_time=start_time,
        end_time=end_time,
        actors=actors,
        total=total,
    )
