# 战斗日志网页回放分析 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为现有 WoW 战斗日志解析器增加一个本地网页报告，按 WCL 风格展示玩家伤害排名和逐技能明细。

**Architecture:** 解析日志时用 `ReportBuilder` 把事件划分为 BOSS 战（`ENCOUNTER_START/END` 边界）和小怪战（5 秒静默边界），排除野外战斗。`Report` 负责按范围汇总。`web_server.py` 提供本机 JSON 接口和三份静态文件，前端用原生 HTML/CSS/JS 渲染。

**Tech Stack:** Python 3.13 标准库（`http.server`、`json`、`urllib`），原生 HTML/CSS/JavaScript，`unittest`。

---

## 文件结构

- 修改 `wowlog/session.py`：增加显式 BOSS 战开始/结束。
- 新建 `wowlog/report.py`：`Fight`、`Report`、`ReportBuilder`、汇总与明细。
- 新建 `wowlog/web_server.py`：本地 HTTP 服务与 JSON 接口。
- 新建 `wowlog/web/index.html`、`wowlog/web/style.css`、`wowlog/web/app.js`。
- 修改 `wowlog/main.py`：新增 `--web`、`--port`、`--no-browser`。
- 新建 `tests/test_report.py`、`tests/test_web.py`；修改 `tests/test_session.py`、`tests/test_main.py`。
- 修改 `README.md`。

---

### Task 1: Session 显式 BOSS 战模式

**Files:**
- Modify: `wowlog/session.py`
- Test: `tests/test_session.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_session.py` 的 `SessionTest` 类末尾加入：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_session.py -v`
Expected: FAIL，`Session` 没有 `start_encounter`。

- [ ] **Step 3: 实现 BOSS 战模式**

在 `wowlog/session.py` 的 `__init__` 中，`self._pending_name = None` 后加入：

```python
        self.is_encounter = False
```

在 `_begin` 的 `self.active = True` 后加入：

```python
        self.is_encounter = False
```

把 `check_timeout` 改为：

```python
    def check_timeout(self, now: float) -> SessionStat | None:
        if not self.active:
            return None
        if self.is_encounter:
            return None
        if now - self.last_damage_time < self.silence_seconds:
            return None
        return self.end(now)
```

在 `preview` 前加入：

```python
    def start_encounter(self, name: str, timestamp: float) -> None:
        if self.active:
            raise RuntimeError("session already active")
        self._begin(timestamp)
        self.is_encounter = True
        self.name = name

    def finish_encounter(self, timestamp: float) -> SessionStat | None:
        return self._finish(timestamp)
```

用下面的方法替换现有 `end` 方法：

```python
    def end(self, now: float) -> SessionStat | None:
        return self._finish(self.last_damage_time)

    def _finish(self, end_time: float) -> SessionStat | None:
        if not self.active:
            return None
        self._refresh_members()
        stat = build_session_stat(
            self.stats,
            set(self.member_guids),
            dict(self.pet_owner),
            dict(self.player_names),
            self.start_time,
            max(end_time, self.start_time),
            self.name,
        )
        self.active = False
        self.is_encounter = False
        self.stats = StatsAccumulator()
        self._pending_name = None
        return stat
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_session.py -v`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add wowlog/session.py tests/test_session.py
git commit -m "feat: support explicit encounter boundaries in sessions

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 2: Report 数据模型与范围选择

**Files:**
- Create: `wowlog/report.py`
- Test: `tests/test_report.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_report.py`：

```python
import unittest

from wowlog.report import Fight, Report
from wowlog.stats import SessionStat


def empty_stat(name: str = "战斗") -> SessionStat:
    return SessionStat(name=name, start_time=0.0, end_time=10.0, actors=[], total=0)


def boss(fight_id: int, name: str, zone: str, start: float, end: float) -> Fight:
    return Fight(fight_id, "boss", name, zone, start, end, empty_stat(name))


class ScopeTest(unittest.TestCase):
    def test_scope_options_include_all_boss_and_single_fights(self):
        report = Report(
            "log.txt",
            [
                boss(1, "烈焰卫士艾博希尔", "黑石塔", 0, 46),
                boss(2, "达基萨斯将军", "黑石塔", 100, 146),
                boss(3, "达基萨斯将军", "黑石塔", 200, 250),
            ],
        )
        options = report.scope_options()
        ids = [option["id"] for option in options]
        self.assertEqual(ids, ["all", "boss", "fight:1", "fight:2", "fight:3"])
        self.assertEqual(options[2]["label"], "烈焰卫士艾博希尔（00:46）")
        self.assertEqual(options[3]["label"], "达基萨斯将军（第 1 次，00:46）")
        self.assertEqual(options[4]["label"], "达基萨斯将军（第 2 次，00:50）")

    def test_scope_options_prefix_zone_when_multiple_zones(self):
        report = Report(
            "log.txt",
            [
                boss(1, "首领", "黑石塔", 0, 10),
                boss(2, "首领", "黑石深渊", 20, 30),
            ],
        )
        options = report.scope_options()
        self.assertEqual(options[2]["label"], "黑石塔 · 首领（第 1 次，00:10）")
        self.assertEqual(options[3]["label"], "黑石深渊 · 首领（第 2 次，00:10）")

    def test_select_fights_filters_by_scope(self):
        first = boss(1, "首领一", "黑石塔", 0, 10)
        second = boss(2, "首领二", "黑石塔", 20, 30)
        trash = Fight(None, "trash", "小怪战斗", "黑石塔", 40, 50, empty_stat("小怪战斗"))
        report = Report("log.txt", [first, trash, second])
        self.assertEqual(report._select_fights("all"), [first, trash, second])
        self.assertEqual(report._select_fights("boss"), [first, second])
        self.assertEqual(report._select_fights("fight:2"), [second])

    def test_unknown_scope_raises_value_error(self):
        report = Report("log.txt", [])
        with self.assertRaisesRegex(ValueError, "未知统计范围"):
            report._select_fights("fight:99")
        with self.assertRaisesRegex(ValueError, "未知统计范围"):
            report._select_fights("nope")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_report.py -v`
Expected: FAIL，`ModuleNotFoundError: wowlog.report`。

- [ ] **Step 3: 创建数据模型与范围选择**

新建 `wowlog/report.py`：

```python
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


class Report:
    def __init__(self, file_name: str, fights: list[Fight]) -> None:
        self.file_name = file_name
        self.fights = list(fights)
        self.boss_fights = [fight for fight in self.fights if fight.kind == "boss"]
        self._scope_labels: dict[str, str] = {}
        self._scope_options = self._build_scope_options()
        self._aggregate_cache: dict[str, tuple[list, int, float]] = {}

    def scope_options(self) -> list[dict]:
        return [dict(option) for option in self._scope_options]

    def _build_scope_options(self) -> list[dict]:
        self._scope_labels["all"] = "全部战斗"
        self._scope_labels["boss"] = "所有BOSS"
        options = [
            {"id": "all", "label": "全部战斗", "kind": "all"},
            {"id": "boss", "label": "所有BOSS", "kind": "boss"},
        ]
        zones = {fight.zone_name for fight in self.boss_fights if fight.zone_name}
        show_zone = len(zones) > 1
        totals = Counter(fight.name for fight in self.boss_fights)
        seen: Counter = Counter()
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
            return self.fights
        if scope_id == "boss":
            return self.boss_fights
        if scope_id.startswith("fight:"):
            raw = scope_id.partition(":")[2]
            try:
                fight_id = int(raw)
            except ValueError as error:
                raise ValueError(f"未知统计范围：{scope_id}") from error
            for fight in self.boss_fights:
                if fight.fight_id == fight_id:
                    return [fight]
        raise ValueError(f"未知统计范围：{scope_id}")

    def scope_label(self, scope_id: str) -> str:
        try:
            return self._scope_labels[scope_id]
        except KeyError as error:
            raise ValueError(f"未知统计范围：{scope_id}") from error
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_report.py -v`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add wowlog/report.py tests/test_report.py
git commit -m "feat: add report model and scope selection

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 3: ReportBuilder 战斗划分

**Files:**
- Modify: `wowlog/report.py`
- Test: `tests/test_report.py`

- [ ] **Step 1: 写失败测试**

把 `tests/test_report.py` 的导入改为：

```python
import tempfile
import unittest
from pathlib import Path

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    EncounterEvent,
    PetOwnerEvent,
    ZoneEvent,
)
from wowlog.report import Fight, Report, ReportBuilder, build_report
from wowlog.roster import Roster
from wowlog.stats import SessionStat
```

在 `ScopeTest` 后加入：

```python
def damage(
    ts: float,
    source: str = "Player-1",
    name: str = "我-服务器",
    amount: int = 10,
    spell_id: int = 1,
    spell_name: str = "火球术",
    target: str = "Creature-1",
    crit: bool = False,
) -> DamageEvent:
    return DamageEvent(
        timestamp=ts,
        source_guid=source,
        source_name=name,
        source_owner_guid=None,
        target_guid=target,
        target_name="怪",
        target_owner_guid=None,
        spell_id=spell_id,
        spell_name=spell_name,
        amount=amount,
        is_crit=crit,
        school=4,
        kind="spell",
    )


def instance_roster(*guids: str) -> Roster:
    roster = Roster(None)
    roster.update(ZoneEvent(0.0, 229, "黑石塔", 1))
    for guid in guids:
        roster.update(CombatantEvent(0.0, guid))
    return roster


class BuilderTest(unittest.TestCase):
    def test_boss_gap_stays_one_fight(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.check_timeout(99.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, amount=10))
        builder.check_timeout(200.0)
        builder.handle(damage(107.0, amount=20))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        fight = report.fights[0]
        self.assertEqual(fight.kind, "boss")
        self.assertEqual(fight.stat.total, 30)
        self.assertAlmostEqual(fight.duration, 10.0)

    def test_trash_splits_after_silence(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(damage(100.0, amount=10))
        builder.check_timeout(107.0)
        builder.handle(damage(107.0, amount=20))
        builder.finish(120.0)
        report = builder.build("log.txt")
        self.assertEqual([fight.kind for fight in report.fights], ["trash", "trash"])
        self.assertEqual([fight.stat.total for fight in report.fights], [10, 20])

    def test_outdoor_damage_is_ignored(self):
        roster = Roster("我-服务器")
        roster.update(ZoneEvent(0.0, 0, "灼热峡谷", 0))
        builder = ReportBuilder(roster)
        builder.handle(damage(100.0))
        builder.finish(120.0)
        self.assertEqual(builder.build("log.txt").fights, [])

    def test_empty_boss_is_dropped(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        self.assertEqual(builder.build("log.txt").fights, [])

    def test_zone_change_closes_boss_at_last_damage(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(105.0, amount=10))
        roster.update(ZoneEvent(130.0, 0, "灼热峡谷", 0))
        builder.handle(ZoneEvent(130.0, 0, "灼热峡谷", 0))
        report = builder.build("log.txt")
        self.assertEqual(len(report.fights), 1)
        self.assertEqual(report.fights[0].end_time, 105.0)

    def test_pet_damage_merges_into_owner(self):
        roster = instance_roster("Player-1")
        roster.update(PetOwnerEvent(0.0, "Pet-1", "Player-1"))
        builder = ReportBuilder(roster)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, source="Pet-1", name="豹", amount=10))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        actor = report.fights[0].stat.actors[0]
        self.assertEqual(actor.guid, "Player-1")
        self.assertIn("火球术（豹）", {spell.spell_name for spell in actor.spells.values()})

    def test_build_report_reads_log_file(self):
        lines = [
            '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1',
            "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0",
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            '12/1/2026 22:23:08.0000  SPELL_DAMAGE,Player-1,"我-服务器",0x512,0x80000000,Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,0000000000000000,100,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,500,0,-1,4,0,0,0,nil,nil,nil,ST',
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = build_report(str(path), instance_roster("Player-1"))
        self.assertEqual(report.file_name, "log.txt")
        self.assertEqual(report.fights[0].stat.total, 500)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_report.py -v`
Expected: FAIL，`ImportError: cannot import name 'ReportBuilder'`。

- [ ] **Step 3: 实现 ReportBuilder**

在 `wowlog/report.py` 顶部导入改为：

```python
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .model import CastEvent, DamageEvent, EncounterEvent, MissEvent, ZoneEvent
from .parser import parse_line
from .render import format_duration
from .roster import Roster
from .session import Session
from .stats import ActorStat, SessionStat, SpellStat
```

在 `Report` 类后加入：

```python
class ReportBuilder:
    def __init__(self, roster: Roster, silence_seconds: float = 5.0) -> None:
        self.roster = roster
        self.silence_seconds = silence_seconds
        self.fights: list[Fight] = []
        self.current: Session | None = None
        self.current_kind: str | None = None
        self.current_zone = ""
        self.current_encounter_name = ""
        self._boss_counter = 0

    def handle(self, event) -> None:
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

    def finish(self, _now: float = 0.0) -> None:
        self._finish_current(None)

    def build(self, file_name: str) -> Report:
        return Report(Path(file_name).name, self.fights)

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
            stat = session.end(0.0)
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


def build_report(path: str, roster: Roster, silence_seconds: float = 5.0) -> Report:
    builder = ReportBuilder(roster, silence_seconds)
    last_timestamp = 0.0
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            event = parse_line(line)
            if event is None:
                continue
            builder.check_timeout(event.timestamp)
            roster.update(event)
            builder.handle(event)
            last_timestamp = event.timestamp
    builder.finish(last_timestamp)
    return builder.build(path)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_report.py -v`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add wowlog/report.py tests/test_report.py
git commit -m "feat: segment boss and trash fights for reports

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 4: 范围汇总与玩家技能明细

**Files:**
- Modify: `wowlog/report.py`
- Test: `tests/test_report.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_report.py` 的 `BuilderTest` 后加入：

```python
class AggregationTest(unittest.TestCase):
    def _two_boss_report(self) -> Report:
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)

        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(CastEvent(100.5, "Player-1", "我-服务器", None, 1, "火球术"))
        builder.handle(damage(101.0, amount=100))
        builder.handle(damage(102.0, amount=50, crit=True))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))

        builder.handle(EncounterEvent(200.0, "start", 2, "首领", None))
        builder.handle(CastEvent(200.5, "Player-1", "我-服务器", None, 1, "火球术"))
        builder.handle(damage(201.0, amount=300))
        builder.handle(EncounterEvent(205.0, "end", 2, "首领", 5000))

        return builder.build("log.txt")

    def test_boss_summary_merges_fights_and_computes_dps(self):
        report = self._two_boss_report()
        summary = report.summary("boss")
        self.assertEqual(summary.total, 450)
        self.assertAlmostEqual(summary.duration, 15.0)
        self.assertEqual(len(summary.players), 1)
        player = summary.players[0]
        self.assertEqual(player.total, 450)
        self.assertAlmostEqual(player.share, 1.0)
        self.assertAlmostEqual(player.dps, 30.0)

    def test_detail_computes_spell_columns(self):
        report = self._two_boss_report()
        detail = report.detail("boss", "Player-1")
        self.assertEqual(detail.player.name, "我-服务器")
        self.assertAlmostEqual(detail.duration, 15.0)
        self.assertEqual(len(detail.spells), 1)
        spell = detail.spells[0]
        self.assertEqual(spell.total, 450)
        self.assertEqual(spell.casts, 2)
        self.assertAlmostEqual(spell.avg_cast, 225.0)
        self.assertEqual(spell.hits, 3)
        self.assertAlmostEqual(spell.avg_hit, 150.0)
        self.assertAlmostEqual(spell.crit_pct, 100.0 / 3.0)
        self.assertAlmostEqual(spell.share, 1.0)
        self.assertAlmostEqual(spell.dps, 30.0)

    def test_single_fight_scope_only_contains_that_fight(self):
        report = self._two_boss_report()
        summary = report.summary("fight:2")
        self.assertEqual(summary.total, 300)
        self.assertAlmostEqual(summary.duration, 5.0)
        detail = report.detail("fight:2", "Player-1")
        self.assertAlmostEqual(detail.duration, 5.0)
        self.assertEqual(detail.spells[0].hits, 1)

    def test_all_scope_includes_trash(self):
        roster = instance_roster("Player-1")
        builder = ReportBuilder(roster, silence_seconds=5.0)
        builder.handle(damage(50.0, amount=30))
        builder.check_timeout(60.0)
        builder.handle(EncounterEvent(100.0, "start", 1, "首领", None))
        builder.handle(damage(101.0, amount=100))
        builder.handle(EncounterEvent(110.0, "end", 1, "首领", 10000))
        report = builder.build("log.txt")
        self.assertEqual(report.summary("all").total, 130)
        self.assertEqual(report.summary("boss").total, 100)

    def test_missing_player_raises_recognizable_error(self):
        report = self._two_boss_report()
        with self.assertRaisesRegex(LookupError, "找不到玩家"):
            report.detail("boss", "Player-404")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_report.py -v`
Expected: FAIL，`AttributeError: 'Report' object has no attribute 'summary'`。

- [ ] **Step 3: 实现汇总与明细**

在 `wowlog/report.py` 的 `Report` 类中，`scope_label` 方法后加入：

```python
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
        return PlayerSummary(
            guid=actor.guid,
            name=actor.name,
            total=actor.total,
            share=actor.total / total if total else 0.0,
            dps=actor.total / duration if duration else 0.0,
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
                )
            )
        return PlayerDetail(player=player, duration=duration, spells=spells)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_report.py -v`
Expected: PASS。

- [ ] **Step 5: 运行全部现有测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add wowlog/report.py tests/test_report.py
git commit -m "feat: aggregate report summaries and spell details

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 5: 前端静态页面

**Files:**
- Create: `wowlog/web/index.html`
- Create: `wowlog/web/style.css`
- Create: `wowlog/web/app.js`

- [ ] **Step 1: 创建 `wowlog/web/index.html`**

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>战斗日志伤害分析</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <div class="app">
    <header class="topbar">
      <div class="title-block">
        <h1>战斗日志伤害分析</h1>
        <p id="file-name" class="subtitle"></p>
      </div>
      <div class="scope-controls">
        <div class="scope-buttons">
          <button type="button" class="scope-btn" data-scope="all">全部战斗</button>
          <button type="button" class="scope-btn" data-scope="boss">所有BOSS</button>
        </div>
        <label class="fight-select-label">
          单场BOSS
          <select id="fight-select">
            <option value="">选择一场...</option>
          </select>
        </label>
      </div>
    </header>

    <main id="content">
      <div class="state">加载中...</div>
    </main>
  </div>
  <script src="/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: 创建 `wowlog/web/style.css`**

```css
:root {
  --bg: #111115;
  --panel: #1b1b21;
  --panel-alt: #202027;
  --border: #2f2f39;
  --text: #e8e8ef;
  --muted: #9a9aa8;
  --accent: #a970ff;
  --danger: #ff7b7b;
  --row-hover: #262630;
}

* {
  box-sizing: border-box;
}

html,
body {
  margin: 0;
  min-height: 100%;
  background: var(--bg);
  color: var(--text);
  font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
  font-size: 14px;
}

button,
select {
  font: inherit;
}

.app {
  max-width: 1240px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}

.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.title-block h1 {
  margin: 0;
  font-size: 24px;
  letter-spacing: 0.04em;
}

.subtitle {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
  word-break: break-all;
}

.scope-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.scope-buttons {
  display: flex;
  border: 1px solid var(--border);
  border-radius: 6px;
  overflow: hidden;
}

.scope-btn {
  border: 0;
  padding: 8px 16px;
  background: var(--panel);
  color: var(--muted);
  cursor: pointer;
}

.scope-btn + .scope-btn {
  border-left: 1px solid var(--border);
}

.scope-btn:hover {
  color: var(--text);
  background: var(--panel-alt);
}

.scope-btn.active {
  background: var(--accent);
  color: #120a1c;
  font-weight: 600;
}

.fight-select-label {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}

.fight-select-label select {
  max-width: 320px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--panel);
  color: var(--text);
}

.summary-cards {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.card {
  min-width: 180px;
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
}

.card span {
  display: block;
  margin-bottom: 6px;
  color: var(--muted);
  font-size: 12px;
}

.card strong {
  font-size: 20px;
  font-variant-numeric: tabular-nums;
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
}

.data-table {
  width: 100%;
  min-width: 860px;
  border-collapse: collapse;
}

.data-table th,
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  vertical-align: middle;
}

.data-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--panel-alt);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.03em;
}

.data-table tbody tr {
  background: var(--panel);
}

.data-table tbody tr:nth-child(even) {
  background: #19191f;
}

.data-table tbody tr.player-row {
  cursor: pointer;
}

.data-table tbody tr.player-row:hover {
  background: var(--row-hover);
}

.data-table tfoot td {
  border-top: 1px solid var(--border);
  background: var(--panel-alt);
  font-weight: 600;
}

.rank {
  width: 48px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.player-name {
  font-weight: 600;
  white-space: nowrap;
}

.amount-cell {
  position: relative;
  min-width: 280px;
  overflow: hidden;
}

.amount-cell .bar-track {
  position: absolute;
  top: 6px;
  right: 0;
  bottom: 6px;
  left: 0;
  background: rgba(255, 255, 255, 0.035);
}

.amount-cell .bar {
  height: 100%;
  opacity: 0.55;
}

.amount-text {
  position: relative;
  z-index: 1;
  padding-left: 2px;
  font-variant-numeric: tabular-nums;
}

.num {
  text-align: right !important;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.spell-name {
  white-space: nowrap;
}

.back-btn {
  margin-bottom: 16px;
  padding: 8px 14px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--panel);
  color: var(--text);
  cursor: pointer;
}

.back-btn:hover {
  background: var(--panel-alt);
}

.detail-head h2 {
  margin: 0 0 12px;
  font-size: 22px;
}

.state {
  padding: 48px 16px;
  border: 1px dashed var(--border);
  border-radius: 8px;
  color: var(--muted);
  text-align: center;
}

.state.error {
  color: var(--danger);
  border-color: #553333;
}

.empty {
  color: var(--muted);
  text-align: center !important;
}

@media (max-width: 720px) {
  .app {
    padding: 16px 10px 32px;
  }

  .topbar {
    align-items: flex-start;
    flex-direction: column;
  }

  .fight-select-label {
    align-items: flex-start;
    flex-direction: column;
  }

  .fight-select-label select {
    max-width: 100%;
    width: 100%;
  }
}
```

- [ ] **Step 3: 创建 `wowlog/web/app.js`**

```javascript
const PALETTE = [
  "#a970ff",
  "#7cc36b",
  "#f06292",
  "#4fc3f7",
  "#ffb74d",
  "#9ccc65",
  "#ba68c8",
  "#4db6ac",
  "#e57373",
  "#ffd54f",
  "#64b5f6",
  "#ff8a65",
];

const state = {
  report: null,
  scope: "all",
  summary: null,
  requestId: 0,
};

const content = document.getElementById("content");
const fileName = document.getElementById("file-name");
const scopeButtons = Array.from(document.querySelectorAll(".scope-btn"));
const fightSelect = document.getElementById("fight-select");

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => {
    const replacements = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    };
    return replacements[char];
  });
}

async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  const text = await response.text();
  let data;
  try {
    data = JSON.parse(text);
  } catch (error) {
    throw new Error(`HTTP ${response.status}`);
  }
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function formatAmount(value) {
  const number = Number(value) || 0;
  const absolute = Math.abs(number);
  if (absolute >= 1e8) return `${(number / 1e8).toFixed(2)}亿`;
  if (absolute >= 1e6) return `${(number / 1e6).toFixed(2)}百万`;
  if (absolute >= 1e4) return `${(number / 1e4).toFixed(1)}万`;
  if (absolute >= 1e3) return `${(number / 1e3).toFixed(1)}千`;
  return Math.round(number).toLocaleString("zh-CN");
}

function formatDps(value) {
  return (Number(value) || 0).toFixed(1);
}

function formatPct(value) {
  return `${((Number(value) || 0) * 100).toFixed(2)}%`;
}

function formatCrit(value) {
  return value === null || value === undefined ? "-" : `${Number(value).toFixed(1)}%`;
}

function formatAvg(value) {
  return value === null || value === undefined ? "-" : formatAmount(value);
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function showError(error) {
  content.innerHTML = `<div class="state error">加载失败：${escapeHtml(error.message || error)}</div>`;
}

function showEmpty(message) {
  content.innerHTML = `<div class="state">${escapeHtml(message)}</div>`;
}

function updateScopeUi() {
  for (const button of scopeButtons) {
    button.classList.toggle("active", button.dataset.scope === state.scope);
  }
  fightSelect.value = state.scope.startsWith("fight:") ? state.scope : "";
}

function buildScopeControls() {
  const fightScopes = state.report.scopes.filter((scope) => scope.kind === "fight");
  for (const scope of fightScopes) {
    const option = document.createElement("option");
    option.value = scope.id;
    option.textContent = scope.label;
    fightSelect.appendChild(option);
  }
  for (const button of scopeButtons) {
    button.addEventListener("click", () => selectScope(button.dataset.scope));
  }
  fightSelect.addEventListener("change", () => {
    if (fightSelect.value) selectScope(fightSelect.value);
  });
}

async function selectScope(scope) {
  state.scope = scope;
  state.summary = null;
  updateScopeUi();
  const requestId = ++state.requestId;
  content.innerHTML = '<div class="state">加载中...</div>';
  try {
    const summary = await getJson(`/api/summary?scope=${encodeURIComponent(scope)}`);
    if (requestId !== state.requestId) return;
    state.summary = summary;
    renderSummary(summary);
  } catch (error) {
    if (requestId !== state.requestId) return;
    showError(error);
  }
}

function renderSummary(summary) {
  const maxTotal = summary.players.reduce(
    (maximum, player) => Math.max(maximum, player.total),
    1,
  );
  const rows = summary.players
    .map((player, index) => {
      const color = PALETTE[index % PALETTE.length];
      const width = Math.max(0, Math.min(100, (player.total / maxTotal) * 100));
      return `
        <tr class="player-row" data-guid="${escapeHtml(player.guid)}">
          <td class="rank">${index + 1}</td>
          <td class="player-name" style="color:${color}">${escapeHtml(player.name)}</td>
          <td class="amount-cell">
            <div class="bar-track"><div class="bar" style="width:${width}%;background:${color}"></div></div>
            <span class="amount-text" title="${player.total}">${formatAmount(player.total)}</span>
          </td>
          <td class="num">${formatPct(player.share)}</td>
          <td class="num">${formatDps(player.dps)}</td>
        </tr>`;
    })
    .join("");

  content.innerHTML = `
    <section class="summary-cards">
      <div class="card"><span>总伤害</span><strong>${formatAmount(summary.total)}</strong></div>
      <div class="card"><span>总时长</span><strong>${formatDuration(summary.duration)}</strong></div>
      <div class="card"><span>参战人数</span><strong>${summary.players.length}</strong></div>
    </section>
    <div class="table-wrap">
      <table class="data-table ranking-table">
        <thead>
          <tr><th>#</th><th>玩家</th><th class="amount-cell">伤害</th><th class="num">占比</th><th class="num">DPS</th></tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="5" class="empty">该范围内没有伤害记录</td></tr>'}
        </tbody>
      </table>
    </div>`;

  for (const row of content.querySelectorAll(".player-row")) {
    row.addEventListener("click", () => openPlayer(row.dataset.guid));
  }
}

async function openPlayer(guid) {
  const requestId = ++state.requestId;
  content.innerHTML = '<div class="state">加载中...</div>';
  try {
    const detail = await getJson(
      `/api/detail?scope=${encodeURIComponent(state.scope)}&player=${encodeURIComponent(guid)}`,
    );
    if (requestId !== state.requestId) return;
    renderDetail(detail);
  } catch (error) {
    if (requestId !== state.requestId) return;
    showError(error);
  }
}

function renderDetail(detail) {
  const player = detail.player;
  const rows = detail.spells
    .map(
      (spell) => `
        <tr>
          <td class="spell-name">${escapeHtml(spell.name)}</td>
          <td class="num" title="${spell.total}">${formatAmount(spell.total)}</td>
          <td class="num">${formatPct(spell.share)}</td>
          <td class="num">${spell.casts}</td>
          <td class="num">${formatAvg(spell.avg_cast)}</td>
          <td class="num">${spell.hits}</td>
          <td class="num">${formatAvg(spell.avg_hit)}</td>
          <td class="num">${formatCrit(spell.crit_pct)}</td>
          <td class="num">${formatDps(spell.dps)}</td>
        </tr>`,
    )
    .join("");

  content.innerHTML = `
    <button type="button" class="back-btn" id="back-btn">← 返回排名</button>
    <section class="detail-head">
      <h2>${escapeHtml(player.name)}</h2>
      <div class="summary-cards">
        <div class="card"><span>总伤害</span><strong>${formatAmount(player.total)}</strong></div>
        <div class="card"><span>占比</span><strong>${formatPct(player.share)}</strong></div>
        <div class="card"><span>DPS</span><strong>${formatDps(player.dps)}</strong></div>
      </div>
    </section>
    <div class="table-wrap">
      <table class="data-table spell-table">
        <thead>
          <tr>
            <th>技能</th><th class="num">伤害</th><th class="num">占比</th>
            <th class="num">Casts</th><th class="num">Avg Cast</th>
            <th class="num">Hits</th><th class="num">Avg Hit</th>
            <th class="num">Crit %</th><th class="num">DPS</th>
          </tr>
        </thead>
        <tbody>
          ${rows || '<tr><td colspan="9" class="empty">没有技能伤害记录</td></tr>'}
        </tbody>
        <tfoot>
          <tr class="total-row">
            <td>合计</td>
            <td class="num">${formatAmount(player.total)}</td>
            <td class="num">100.00%</td>
            <td class="num"></td><td class="num"></td><td class="num"></td>
            <td class="num"></td><td class="num"></td>
            <td class="num">${formatDps(player.dps)}</td>
          </tr>
        </tfoot>
      </table>
    </div>`;

  document.getElementById("back-btn").addEventListener("click", () => {
    if (state.summary) {
      renderSummary(state.summary);
    } else {
      selectScope(state.scope);
    }
  });
}

async function init() {
  try {
    state.report = await getJson("/api/report");
    fileName.textContent = state.report.file;
    buildScopeControls();
    if (state.report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    await selectScope("all");
  } catch (error) {
    showError(error);
  }
}

init();
```

- [ ] **Step 4: 检查文件是否存在**

Run: `ls wowlog/web`
Expected: `app.js  index.html  style.css`。

- [ ] **Step 5: 提交**

```bash
git add wowlog/web/index.html wowlog/web/style.css wowlog/web/app.js
git commit -m "feat: add web report frontend

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 6: 本地 HTTP 服务与 JSON 接口

**Files:**
- Create: `wowlog/web_server.py`
- Test: `tests/test_web.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_web.py`：

```python
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from wowlog.report import Fight, Report
from wowlog.stats import ActorStat, SessionStat, SpellStat
from wowlog.web_server import ReportHTTPServer


def sample_report() -> Report:
    spell = SpellStat(
        spell_id=1,
        spell_name="火球术",
        total=100,
        hits=2,
        casts=1,
        crits=1,
    )
    actor = ActorStat("Player-1", "我-服务器", total=100)
    actor.spells[(1, "火球术")] = spell
    stat = SessionStat("首领", 0.0, 10.0, [actor], 100)
    fight = Fight(1, "boss", "首领", "黑石塔", 0.0, 10.0, stat)
    return Report("log.txt", [fight])


class WebServerTest(unittest.TestCase):
    def setUp(self):
        self.server = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _get(self, path: str):
        with urlopen(self.base + path) as response:
            return (
                response.status,
                response.headers.get_content_type(),
                response.read(),
            )

    def test_report_endpoint_lists_scopes(self):
        status, content_type, body = self._get("/api/report")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "application/json")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["file"], "log.txt")
        self.assertEqual(payload["fight_count"], 1)
        self.assertEqual(payload["boss_count"], 1)
        self.assertEqual([scope["id"] for scope in payload["scopes"]], ["all", "boss", "fight:1"])

    def test_summary_endpoint(self):
        status, _, body = self._get("/api/summary?scope=boss")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["total"], 100)
        self.assertAlmostEqual(payload["duration"], 10.0)
        self.assertEqual(payload["players"][0]["name"], "我-服务器")
        self.assertAlmostEqual(payload["players"][0]["dps"], 10.0)

    def test_detail_endpoint(self):
        status, _, body = self._get("/api/detail?scope=boss&player=Player-1")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["player"]["guid"], "Player-1")
        self.assertEqual(payload["spells"][0]["name"], "火球术")
        self.assertEqual(payload["spells"][0]["casts"], 1)
        self.assertEqual(payload["spells"][0]["hits"], 2)
        self.assertAlmostEqual(payload["spells"][0]["crit_pct"], 50.0)

    def test_unknown_scope_returns_400(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/summary?scope=nope")
        self.assertEqual(caught.exception.code, 400)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("未知统计范围", payload["error"])

    def test_unknown_player_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/detail?scope=boss&player=Player-404")
        self.assertEqual(caught.exception.code, 404)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("找不到玩家", payload["error"])

    def test_static_files_are_served(self):
        status, content_type, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html")
        self.assertIn("战斗日志伤害分析", body.decode("utf-8"))

        status, content_type, body = self._get("/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/javascript")
        self.assertIn("selectScope", body.decode("utf-8"))

        status, content_type, _ = self._get("/style.css")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/css")

    def test_unknown_path_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/missing")
        self.assertEqual(caught.exception.code, 404)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_web.py -v`
Expected: FAIL，`ModuleNotFoundError: wowlog.web_server`。

- [ ] **Step 3: 实现 HTTP 服务**

新建 `wowlog/web_server.py`：

```python
from __future__ import annotations

import json
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .report import PlayerDetail, PlayerNotFoundError, Report, Summary

STATIC_DIR = Path(__file__).resolve().parent / "web"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def _player_json(player) -> dict:
    return {
        "guid": player.guid,
        "name": player.name,
        "total": player.total,
        "share": player.share,
        "dps": player.dps,
    }


def _summary_json(summary: Summary) -> dict:
    return {
        "scope_id": summary.scope_id,
        "scope_label": summary.scope_label,
        "duration": summary.duration,
        "total": summary.total,
        "players": [_player_json(player) for player in summary.players],
    }


def _detail_json(detail: PlayerDetail) -> dict:
    return {
        "player": _player_json(detail.player),
        "duration": detail.duration,
        "spells": [
            {
                "spell_id": spell.spell_id,
                "name": spell.name,
                "total": spell.total,
                "share": spell.share,
                "casts": spell.casts,
                "avg_cast": spell.avg_cast,
                "hits": spell.hits,
                "avg_hit": spell.avg_hit,
                "crit_pct": spell.crit_pct,
                "dps": spell.dps,
            }
            for spell in detail.spells
        ],
    }


class ReportRequestHandler(BaseHTTPRequestHandler):
    server: ReportHTTPServer

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/report":
            self._send_json(
                HTTPStatus.OK,
                {
                    "file": self.server.report.file_name,
                    "fight_count": len(self.server.report.fights),
                    "boss_count": len(self.server.report.boss_fights),
                    "scopes": self.server.report.scope_options(),
                },
            )
            return

        if parsed.path == "/api/summary":
            scope = self._query_value(parsed, "scope", "all")
            try:
                summary = self.server.report.summary(scope)
            except ValueError as error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            self._send_json(HTTPStatus.OK, _summary_json(summary))
            return

        if parsed.path == "/api/detail":
            scope = self._query_value(parsed, "scope", "all")
            player = self._query_value(parsed, "player", None)
            if not player:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "缺少 player 参数"}
                )
                return
            try:
                detail = self.server.report.detail(scope, player)
            except ValueError as error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            except PlayerNotFoundError as error:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(error)})
                return
            self._send_json(HTTPStatus.OK, _detail_json(detail))
            return

        static = STATIC_FILES.get(parsed.path)
        if static is not None:
            self._send_static(*static)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到"})

    def _query_value(self, parsed, name: str, default: str | None) -> str | None:
        values = parse_qs(parsed.query).get(name)
        return values[0] if values else default

    def _send_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, filename: str, content_type: str) -> None:
        path = STATIC_DIR / filename
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到"})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


class ReportHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, report: Report) -> None:
        super().__init__(address, ReportRequestHandler)
        self.report = report


def serve(report: Report, port: int = 8765, open_browser: bool = True) -> int:
    try:
        server = ReportHTTPServer(("127.0.0.1", port), report)
    except OSError as error:
        print(f"无法启动本地服务：{error}", file=sys.stderr)
        return 2

    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"报告已生成：{url}", flush=True)
    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_web.py -v`
Expected: PASS。

- [ ] **Step 5: 运行全部测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add wowlog/web_server.py tests/test_web.py
git commit -m "feat: serve web report over local HTTP

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 7: CLI `--web` 入口

**Files:**
- Modify: `wowlog/main.py`
- Test: `tests/test_main.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_main.py` 的 `LiveTest` 后加入：

```python
class WebCommandTest(unittest.TestCase):
    def test_replay_and_web_conflict_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--replay", "a.txt", "--web", "b.txt"])
            self.assertEqual(code, 2)
            self.assertIn("不能同时", err.getvalue())

    def test_web_missing_file_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--web", str(missing)])
            self.assertEqual(code, 2)
            self.assertIn("找不到日志文件", err.getvalue())

    def test_web_invalid_port_returns_2(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            err = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(err):
                        code = main(["--web", str(path), "--port", "70000"])
            self.assertEqual(code, 2)
            self.assertIn("--port", err.getvalue())

    def test_web_parses_log_and_calls_serve(self):
        lines = [
            ZONE_INSTANCE,
            COMBATANT,
            '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229',
            _damage("12/1/2026 22:23:08.0000", 500),
            '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000',
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config_path = Path(directory) / "absent.json"
            buffer = io.StringIO()
            with patch("wowlog.main.CONFIG_PATH", config_path):
                with patch("wowlog.main.serve", return_value=0) as serve_mock:
                    with contextlib.redirect_stdout(buffer):
                        code = main(
                            ["--web", str(path), "--port", "9000", "--no-browser"]
                        )
            self.assertEqual(code, 0)
            self.assertIn("正在解析日志", buffer.getvalue())
            serve_mock.assert_called_once()
            report = serve_mock.call_args.args[0]
            self.assertEqual(report.file_name, "log.txt")
            self.assertEqual(len(report.boss_fights), 1)
            self.assertEqual(serve_mock.call_args.kwargs["port"], 9000)
            self.assertFalse(serve_mock.call_args.kwargs["open_browser"])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_main.py::WebCommandTest -v`
Expected: FAIL，`unrecognized arguments: --web`。

- [ ] **Step 3: 实现 `run_web` 与参数**

在 `wowlog/main.py` 的导入区加入：

```python
from .report import build_report
from .web_server import serve
```

在 `run_replay` 函数后加入：

```python
def run_web(
    path: str,
    config: Config,
    port: int = 8765,
    open_browser: bool = True,
) -> int:
    print("正在解析日志...", flush=True)
    roster = Roster(config.player_name)
    try:
        report = build_report(path, roster, config.silence_seconds)
    except OSError as error:
        print(f"无法读取日志文件：{path}（{error}）", file=sys.stderr)
        return 2
    return serve(report, port=port, open_browser=open_browser)
```

在 `main` 的 `argparse` 参数定义中加入：

```python
    parser.add_argument("--web", metavar="LOGFILE", help="解析日志并启动网页报告")
    parser.add_argument("--port", type=int, default=8765, help="网页服务端口，默认 8765")
    parser.add_argument(
        "--no-browser", action="store_true", help="启动网页服务时不自动打开浏览器"
    )
```

在 `main` 中，`if args.replay:` 之前加入：

```python
    if args.replay and args.web:
        print("--replay 和 --web 不能同时使用", file=sys.stderr)
        return 2

    if args.web:
        if not Path(args.web).is_file():
            print(f"找不到日志文件：{args.web}", file=sys.stderr)
            return 2
        if not 1 <= args.port <= 65535:
            print("--port 必须在 1 到 65535 之间", file=sys.stderr)
            return 2
        return run_web(args.web, config, args.port, not args.no_browser)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_main.py -v`
Expected: PASS。

- [ ] **Step 5: 运行全部测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add wowlog/main.py tests/test_main.py
git commit -m "feat: add --web command for replay reports

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 8: README 与真实日志验证

**Files:**
- Modify: `README.md`

- [ ] **Step 1: 更新 README**

在 `## 离线回放` 后加入：

````markdown
## 网页回放分析

```bash
python -m wowlog --web "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-xxxx.txt" --player "你的角色名-服务器名"
```

- 程序先解析整份日志，再启动本地网页服务并自动打开浏览器。
- 页面提供「全部战斗」「所有BOSS」「单场BOSS」三个范围。
- 只统计副本内的 BOSS 和小怪，野外战斗不进入网页报告。
- 点击玩家可查看逐技能明细。
- 服务只监听 `127.0.0.1`，不对外网开放。

可选参数：

```bash
python -m wowlog --web "日志路径" --port 8765 --no-browser
```
````

在参数表中加入：

```markdown
| `--web` | 解析指定日志并启动网页报告 |
| `--port` | 网页服务端口，默认 8765 |
| `--no-browser` | 启动网页服务时不自动打开浏览器 |
```

在 `## 战斗分段规则` 中补充：

```markdown
网页报告中的 BOSS 战使用 `ENCOUNTER_START` / `ENCOUNTER_END` 作为边界；小怪战仍使用 5 秒静默规则。
```

- [ ] **Step 2: 用真实日志启动网页服务**

Run:

```bash
python -m wowlog --web "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-120126_222305.txt" --player "米凯拉-之剑-PvP-CN" --no-browser --port 8765
```

Expected: 打印 `正在解析日志...`，随后打印 `报告已生成：http://127.0.0.1:8765/`，进程保持运行。

- [ ] **Step 3: 检查报告接口**

在另一个终端运行：

```bash
curl "http://127.0.0.1:8765/api/report"
```

检查：

- `boss_count` 为 15。
- `scopes` 中存在两场「达基萨斯将军」，分别带「第 1 次」「第 2 次」。
- 所有单场范围都是 BOSS，不含小怪。

```bash
curl "http://127.0.0.1:8765/api/summary?scope=boss"
```

检查：

- 玩家只有副本成员，没有野外路人。
- 总伤害等于各玩家伤害之和。
- DPS 与总伤害 / 总时长一致。

- [ ] **Step 4: 检查单场 BOSS 与米凯拉明细**

从 `/api/report` 的 `scopes` 中找到达基萨斯将军第 2 场的 `fight:N`，运行：

```bash
curl "http://127.0.0.1:8765/api/summary?scope=fight:N"
curl "http://127.0.0.1:8765/api/detail?scope=fight:N&player=Player-6746-0835DEE1"
```

检查：

- 第 2 场总伤害接近 173,568；如果与旧控制台结果不同，差异应来自 BOSS 战改用 `ENCOUNTER_START/END` 边界，而不是数据丢失。
- 米凯拉总伤害接近 28,241，技能明细包含 吸血鬼之触、暗言术：痛、精神鞭笞等。
- 技能伤害之和等于玩家总伤害。
- Casts / Hits / Crit% 与本地日志回放一致。

- [ ] **Step 5: 浏览器手动检查**

打开 `http://127.0.0.1:8765/`：

- 「全部战斗」「所有BOSS」「单场BOSS」切换正常。
- 排名表按伤害降序，伤害条和百分比正常。
- 点击玩家进入技能明细，点击「返回排名」恢复。
- 数字使用万/百万格式，悬停显示精确值。
- 窄窗口表格可横向滚动。

- [ ] **Step 6: 停止服务并提交**

按 `Ctrl+C` 停止服务。

```bash
git add README.md
git commit -m "docs: document web replay report

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

## 计划自检

- [ ] 所有 spec 要求都有对应任务：BOSS/小怪划分（Task 3）、三个范围（Task 2）、统计公式（Task 4）、页面（Task 5）、接口（Task 6）、CLI（Task 7）、真实日志验证（Task 8）。
- [ ] 没有 TBD/TODO/占位符。
- [ ] 类型和函数名在任务间一致：`ReportBuilder`、`Report`、`Fight`、`summary`、`detail`、`scope_options`、`serve`。
- [ ] 每个任务都有测试、验证命令和提交步骤。
