from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .render import format_duration
from .stats import SessionStat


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


@dataclass
class Summary:
    scope_id: str
    scope_label: str
    duration: float
    total: int
    players: list[PlayerSummary]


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
    def __init__(self, file_name: str, fights: list[Fight]) -> None:
        self.file_name = file_name
        self.fights = list(fights)
        self.boss_fights = [fight for fight in self.fights if fight.kind == "boss"]
        self._validate_boss_fights()
        self._scope_labels: dict[str, str] = {}
        self._scope_options = self._build_scope_options()
        self._aggregate_cache: dict[str, tuple[list, int, float]] = {}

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
