from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .classes import class_color
from .misses import miss_label
from .model import CastEvent, DamageEvent, EncounterEvent, Event, MissEvent, ZoneEvent
from .parser import parse_line
from .render import format_duration
from .roster import Roster
from .session import Session
from .stats import ActorStat, SessionStat, SpellStat


@dataclass
class Fight:
    fight_id: int | None
    kind: str
    name: str
    zone_name: str
    start_time: float
    end_time: float
    stat: SessionStat

    @property
    def duration(self) -> float:
        return max(self.end_time - self.start_time, 0.001)


@dataclass
class PlayerSummary:
    guid: str
    name: str
    total: int
    share: float
    dps: float
    class_name: str | None = None
    color: str | None = None


@dataclass
class Summary:
    scope_id: str
    scope_label: str
    duration: float
    total: int
    players: list[PlayerSummary]


@dataclass
class MissRow:
    kind: str
    label: str
    count: int
    pct: float | None


@dataclass
class DamageBreakdown:
    total: int
    pct: float
    min_hit: int | None
    max_hit: int | None
    avg_hit: float | None


@dataclass
class SpellRow:
    spell_id: int
    name: str
    total: int
    share: float
    casts: int
    avg_cast: float | None
    hits: int
    avg_hit: float | None
    crit_pct: float | None
    dps: float
    crit_total: int = 0
    normal: DamageBreakdown | None = None
    crit: DamageBreakdown | None = None
    misses: int = 0
    miss_pct: float | None = None
    miss_breakdown: list[MissRow] = field(default_factory=list)


@dataclass
class PlayerDetail:
    player: PlayerSummary
    duration: float
    spells: list[SpellRow]


class PlayerNotFoundError(LookupError):
    pass


def _unknown_scope(scope_id: str) -> ValueError:
    return ValueError(f"未知统计范围：{scope_id}")


class Report:
    def __init__(
        self,
        file_name: str,
        fights: list[Fight],
        player_classes: dict[str, str] | None = None,
    ) -> None:
        self.file_name = file_name
        self.fights = list(fights)
        self.boss_fights = [fight for fight in self.fights if fight.kind == "boss"]
        self._player_classes = dict(player_classes or {})
        self._validate_boss_fights()
        self._scope_labels: dict[str, str] = {}
        self._scope_options = self._build_scope_options()
        self._aggregate_cache: dict[str, tuple[list[ActorStat], int, float]] = {}

    @property
    def player_classes(self) -> dict[str, str]:
        return dict(self._player_classes)

    def select(self, boss_ids: set[int], include_trash: bool) -> "Report":
        """按选中的首领战和是否包含小怪战生成新报告。"""
        fights = [
            fight
            for fight in self.fights
            if (fight.kind == "boss" and fight.fight_id in boss_ids)
            or (fight.kind != "boss" and include_trash)
        ]
        return Report(self.file_name, fights, self._player_classes)

    def _validate_boss_fights(self) -> None:
        seen: set[int] = set()
        for fight in self.boss_fights:
            if fight.fight_id is None:
                raise ValueError(f"BOSS 战编号缺失：{fight.name}")
            if fight.fight_id in seen:
                raise ValueError(f"BOSS 战编号重复：{fight.fight_id}")
            seen.add(fight.fight_id)

    def scope_options(self) -> list[dict[str, str]]:
        return [dict(option) for option in self._scope_options]

    def _build_scope_options(self) -> list[dict[str, str]]:
        self._scope_labels["all"] = "全部战斗"
        self._scope_labels["boss"] = "所有BOSS"
        options = [
            {"id": "all", "label": "全部战斗", "kind": "all"},
            {"id": "boss", "label": "所有BOSS", "kind": "boss"},
        ]
        zones = {fight.zone_name for fight in self.boss_fights if fight.zone_name}
        show_zone = len(zones) > 1
        totals = Counter(fight.name for fight in self.boss_fights)
        seen: Counter[str] = Counter()
        for fight in self.boss_fights:
            seen[fight.name] += 1
            duration = format_duration(fight.duration)
            prefix = f"{fight.zone_name} · " if show_zone and fight.zone_name else ""
            if totals[fight.name] > 1:
                label = f"{prefix}{fight.name}（第 {seen[fight.name]} 次，{duration}）"
            else:
                label = f"{prefix}{fight.name}（{duration}）"
            scope_id = f"fight:{fight.fight_id}"
            options.append({"id": scope_id, "label": label, "kind": "fight"})
            self._scope_labels[scope_id] = label
        return options

    def _select_fights(self, scope_id: str) -> list[Fight]:
        if scope_id == "all":
            return list(self.fights)
        if scope_id == "boss":
            return list(self.boss_fights)
        if scope_id.startswith("fight:"):
            raw = scope_id.partition(":")[2]
            try:
                fight_id = int(raw)
            except ValueError as error:
                raise _unknown_scope(scope_id) from error
            for fight in self.boss_fights:
                if fight.fight_id == fight_id:
                    return [fight]
        raise _unknown_scope(scope_id)

    def scope_label(self, scope_id: str) -> str:
        try:
            return self._scope_labels[scope_id]
        except KeyError as error:
            raise _unknown_scope(scope_id) from error

    def _aggregate(self, scope_id: str) -> tuple[list[ActorStat], int, float]:
        cached = self._aggregate_cache.get(scope_id)
        if cached is not None:
            return cached
        fights = self._select_fights(scope_id)
        duration = sum(fight.duration for fight in fights)
        merged: dict[str, ActorStat] = {}
        for fight in fights:
            for actor in fight.stat.actors:
                target = merged.get(actor.guid)
                if target is None:
                    target = ActorStat(guid=actor.guid, name=actor.name)
                    merged[actor.guid] = target
                elif actor.name:
                    target.name = actor.name
                if target.class_name is None:
                    target.class_name = actor.class_name
                target.total += actor.total
                for key, spell in actor.spells.items():
                    existing = target.spells.get(key)
                    if existing is None:
                        existing = SpellStat(
                            spell_id=spell.spell_id,
                            spell_name=spell.spell_name,
                        )
                        target.spells[key] = existing
                    existing.merge(spell)
        actors = sorted(merged.values(), key=lambda item: item.total, reverse=True)
        total = sum(actor.total for actor in actors)
        result = (actors, total, duration)
        self._aggregate_cache[scope_id] = result
        return result

    def _player_summary(
        self, actor: ActorStat, total: int, duration: float
    ) -> PlayerSummary:
        class_name = self._player_classes.get(actor.guid) or actor.class_name
        return PlayerSummary(
            guid=actor.guid,
            name=actor.name,
            total=actor.total,
            share=actor.total / total if total else 0.0,
            dps=actor.total / duration if duration else 0.0,
            class_name=class_name,
            color=class_color(class_name),
        )

    def summary(self, scope_id: str) -> Summary:
        actors, total, duration = self._aggregate(scope_id)
        return Summary(
            scope_id=scope_id,
            scope_label=self.scope_label(scope_id),
            duration=duration,
            total=total,
            players=[
                self._player_summary(actor, total, duration) for actor in actors
            ],
        )

    def detail(self, scope_id: str, player_guid: str) -> PlayerDetail:
        actors, total, duration = self._aggregate(scope_id)
        actor = next((item for item in actors if item.guid == player_guid), None)
        if actor is None:
            raise PlayerNotFoundError(f"该范围内找不到玩家：{player_guid}")
        player = self._player_summary(actor, total, duration)
        spells: list[SpellRow] = []
        for spell in sorted(
            actor.spells.values(), key=lambda item: item.total, reverse=True
        ):
            hits = spell.hits
            casts = spell.casts
            miss_total = sum(spell.misses.values())
            attempts = hits + miss_total
            spell_total = spell.total
            normal = DamageBreakdown(
                total=spell.normal_total,
                pct=spell.normal_total / spell_total * 100 if spell_total else 0.0,
                min_hit=spell.normal_min_hit,
                max_hit=spell.normal_max_hit if spell.normal_hits else None,
                avg_hit=(
                    spell.normal_total / spell.normal_hits
                    if spell.normal_hits
                    else None
                ),
            )
            crit = DamageBreakdown(
                total=spell.crit_total,
                pct=spell.crit_total / spell_total * 100 if spell_total else 0.0,
                min_hit=spell.crit_min_hit,
                max_hit=spell.crit_max_hit if spell.crit_hits else None,
                avg_hit=(
                    spell.crit_total / spell.crit_hits if spell.crit_hits else None
                ),
            )
            spells.append(
                SpellRow(
                    spell_id=spell.spell_id,
                    name=spell.spell_name,
                    total=spell.total,
                    share=spell.total / actor.total if actor.total else 0.0,
                    casts=casts,
                    avg_cast=spell.total / casts if casts else None,
                    hits=hits,
                    avg_hit=spell.total / hits if hits else None,
                    crit_pct=spell.crits / hits * 100 if hits else None,
                    dps=spell.total / duration if duration else 0.0,
                    crit_total=spell.crit_total,
                    normal=normal,
                    crit=crit,
                    misses=miss_total,
                    miss_pct=(
                        miss_total / attempts * 100
                        if miss_total and attempts
                        else None
                    ),
                    miss_breakdown=[
                        MissRow(
                            kind=kind,
                            label=miss_label(kind),
                            count=count,
                            pct=count / attempts * 100 if attempts else None,
                        )
                        for kind, count in spell.misses.most_common()
                    ],
                )
            )
        return PlayerDetail(player=player, duration=duration, spells=spells)


class ReportBuilder:
    """把事件流切分为 BOSS 战与小怪战。

    重要调用顺序：``build_report`` 必须为 ``ZoneEvent`` 先调用
    ``handle`` 再调用 ``roster.update``，否则换区会先清空成员表，
    导致结束战斗时丢失队友伤害。其他事件的 ``roster.update`` 必须
    先于 ``handle``，以便伤害/施法/未命中能看到最新名单。
    """

    def __init__(self, roster: Roster, silence_seconds: float = 5.0) -> None:
        self.roster = roster
        self.silence_seconds = silence_seconds
        self.fights: list[Fight] = []
        self.current: Session | None = None
        self.current_kind: str | None = None
        self.current_zone = ""
        self.current_encounter_name = ""
        self._boss_counter = 0

    def handle(self, event: Event) -> None:
        if isinstance(event, ZoneEvent):
            self._finish_current(None)
            self.current_zone = event.zone_name
            return
        if isinstance(event, EncounterEvent):
            if event.kind == "start":
                self._finish_current(None)
                self._start_boss(event.name, event.timestamp)
            else:
                self._finish_current(event.timestamp)
            return
        if isinstance(event, DamageEvent):
            if self.current is None:
                if not self.roster.in_instance:
                    return
                session = Session(self.roster, self.silence_seconds)
                session.handle(event)
                if not session.active:
                    return
                self.current = session
                self.current_kind = "trash"
                self.current_zone = self.roster.zone_name
            else:
                self.current.handle(event)
            return
        if isinstance(event, (CastEvent, MissEvent)):
            if self.current is not None:
                self.current.handle(event)

    def check_timeout(self, now: float) -> None:
        if self.current is None or self.current_kind == "boss":
            return
        stat = self.current.check_timeout(now)
        if stat is None:
            return
        kind = self.current_kind
        zone = self.current_zone
        self.current = None
        self.current_kind = None
        self._append(stat, kind, zone, "小怪战斗")

    def finish(self) -> None:
        self._finish_current(None)

    def build(self, file_name: str) -> Report:
        return Report(Path(file_name).name, self.fights, self.roster.player_classes)

    def _start_boss(self, name: str, timestamp: float) -> None:
        if not self.roster.in_instance:
            return
        session = Session(self.roster, self.silence_seconds)
        session.start_encounter(name, timestamp)
        self.current = session
        self.current_kind = "boss"
        self.current_zone = self.roster.zone_name
        self.current_encounter_name = name

    def _finish_current(self, end_time: float | None) -> None:
        if self.current is None:
            return
        session = self.current
        kind = self.current_kind
        zone = self.current_zone
        name = self.current_encounter_name if kind == "boss" else "小怪战斗"
        if kind == "boss":
            actual_end = (
                end_time
                if end_time is not None
                else max(session.last_damage_time, session.start_time)
            )
            stat = session.finish_encounter(actual_end)
        else:
            stat = session.end(session.last_damage_time)
        self.current = None
        self.current_kind = None
        self.current_encounter_name = ""
        if stat is None:
            return
        self._append(stat, kind, zone, name)

    def _append(self, stat: SessionStat, kind: str | None, zone: str, name: str) -> None:
        if stat.total <= 0:
            return
        fight_id = None
        if kind == "boss":
            self._boss_counter += 1
            fight_id = self._boss_counter
        self.fights.append(
            Fight(
                fight_id,
                kind or "trash",
                name,
                zone,
                stat.start_time,
                stat.end_time,
                stat,
            )
        )


def build_report(
    path: str,
    roster: Roster,
    silence_seconds: float = 5.0,
    file_name: str | None = None,
) -> Report:
    builder = ReportBuilder(roster, silence_seconds)
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            event = parse_line(line)
            if event is None:
                continue
            builder.check_timeout(event.timestamp)
            if isinstance(event, ZoneEvent):
                # 先结束当前战斗再更新名单，避免换区清空成员表后丢失队友伤害。
                builder.handle(event)
                roster.update(event)
            else:
                roster.update(event)
                builder.handle(event)
    builder.finish()
    return builder.build(file_name or path)
