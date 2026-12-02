# WoW 战斗日志伤害统计（控制台版）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 开发一个仅依赖 Python 标准库的控制台程序，实时解析《魔兽世界》战斗日志，按「副本内全队 / 野外仅本人」统计输出伤害，并展示玩家排行与技能明细。

**Architecture:** 采用单向数据流：`logtail` 增量读行 → `parser` 解析为类型化事件 → `roster` 维护区域与「自己人」名单 → `session` 按「伤害造成/受到 + 5 秒静默」分段 → `stats` 聚合 → `render` 输出。核心模块不依赖输出方式，为后续 Qt 浮动窗预留快照接口。

**Tech Stack:** Python 3.13，仅标准库（`csv`、`dataclasses`、`unittest`、`argparse`、`pathlib`、`unicodedata`）。

---

## 执行前须知

- 项目目录：`D:\work\code\wow_cyt_detail`
- 当前目录不是 git 仓库。Task 0 会执行 `git init`；如果不想使用 git，可跳过 Task 0 以及每个任务最后的「Commit」步骤，其余步骤不受影响。
- Windows 下统一使用 `python` 命令；在项目根目录执行。
- 所有测试命令均为：`python -m unittest discover -s tests -t . -v`
- 日志样本路径（只用于验证，不写进测试）：
  - 组队副本：`D:/game/World of Warcraft/_forever_/Logs/WoWCombatLog-120126_222305.txt`
  - 野外 + 黑石深渊组队：`D:/game/World of Warcraft/_forever_/Logs/WoWCombatLog-112226_155341.txt`（不含 `马-桂芸-PvP-CN`）

---

### Task 0: 项目脚手架与版本控制

**Files:**
- Create: `.gitignore`
- Create: `wowlog/__init__.py`
- Create: `tests/__init__.py`
- Create: `config.example.json`

- [ ] **Step 1: 初始化 git 仓库**

Run:
```bash
git init
```

Expected: `Initialized empty Git repository in D:/work/code/wow_cyt_detail/.git/`

- [ ] **Step 2: 创建脚手架文件**

`.gitignore`：
```gitignore
__pycache__/
*.pyc
config.json
replay_out.txt
```

`wowlog/__init__.py`：
```python
"""WoW 战斗日志伤害统计。"""
```

`tests/__init__.py`：
```python

```

`config.example.json`：
```json
{
  "logdir": "D:\\game\\World of Warcraft\\_forever_\\Logs",
  "player_name": "角色名-服务器名",
  "silence_seconds": 5.0,
  "refresh_interval": 0.5
}
```

- [ ] **Step 3: 首次提交**

```bash
git add .gitignore wowlog/__init__.py tests/__init__.py config.example.json docs
git commit -m "chore: scaffold wowlog project" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

Expected: 提交成功。

---

### Task 1: 数据模型与日志解析器

**Files:**
- Create: `wowlog/model.py`
- Create: `wowlog/parser.py`
- Create: `tests/fixtures.py`
- Create: `tests/test_parser.py`

- [ ] **Step 1: 写失败测试**

`tests/fixtures.py`（真实日志行，`csv` 会去掉引号）：

```python
ZONE_INSTANCE = '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1'
ZONE_WORLD = '12/1/2026 22:41:55.0958  ZONE_CHANGE,0,"灼热峡谷",0'

SPELL_DAMAGE_NORMAL = '12/1/2026 22:23:37.1518  SPELL_DAMAGE,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,Creature-0-7120-229-85018-9818-00010ECF22,"黑手召唤师",0xa48,0x80000000,1280349,"奉献",0x2,Creature-0-7120-229-85018-9818-00010ECF22,0000000000000000,19601,19641,425,0,2888,0,0,0,0,2434,2434,0,124.87,-334.52,0,4.6949,60,40,40,-1,2,0,0,0,nil,nil,nil,AOE'
SPELL_DAMAGE_CRIT = '12/1/2026 22:23:37.1518  SPELL_DAMAGE,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,1280349,"奉献",0x2,Creature-0-7120-229-85018-9817-00010ECF22,0000000000000000,19580,19641,425,0,2888,0,0,0,0,2434,2434,0,130.43,-340.07,0,1.3891,60,61,40,-1,2,0,0,0,1,nil,nil,AOE'
SPELL_PERIODIC = '12/1/2026 22:23:48.3378  SPELL_PERIODIC_DAMAGE,Player-6753-08EF0D7C,"饼干-碎碎-PvP-CN",0x514,0x80000000,Creature-0-7120-229-85018-9817-00008ECF22,"黑手恐法师",0xa48,0x80000000,11668,"献祭",0x4,Creature-0-7120-229-85018-9817-00008ECF22,0000000000000000,13919,19053,212,0,2844,0,0,0,0,2005,2369,0,131.79,-330.70,0,1.7641,59,127,126,-1,4,0,0,0,nil,nil,nil,ST'
RANGE_DAMAGE = '12/1/2026 22:23:52.4398  RANGE_DAMAGE,Player-6750-0955ABC5,"兽-豆包-PvP-CN",0x514,0x80000000,Creature-0-7120-229-85018-9817-00008ECF22,"黑手恐法师",0x10a48,0x80000000,75,"自动射击",0x1,Creature-0-7120-229-85018-9817-00008ECF22,0000000000000000,9296,19053,212,0,2844,0,0,0,0,2026,2369,0,131.50,-329.99,0,1.9627,59,217,331,-1,1,0,0,0,nil,nil,nil,ST'
DAMAGE_SHIELD = '12/1/2026 22:23:40.4908  DAMAGE_SHIELD,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,10301,"惩罚光环",0x2,Creature-0-7120-229-85018-9817-00010ECF22,0000000000000000,19208,19641,425,0,2888,0,0,0,0,2434,2434,0,132.16,-331.32,0,2.0406,60,23,22,-1,2,0,0,0,nil,nil,nil,AOE'
SWING_LANDED_CRIT = '12/1/2026 22:23:40.7788  SWING_DAMAGE_LANDED,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,0000000000000000,18396,19641,425,0,2888,0,0,0,0,2434,2434,0,132.16,-331.32,0,2.0406,60,298,227,-1,1,0,0,0,1,nil,nil'
SWING_PET = '12/1/2026 22:23:46.5248  SWING_DAMAGE,Pet-0-7120-229-85018-165189-03003697F6,"豹",0x1114,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,Pet-0-7120-229-85018-165189-03003697F6,Player-6750-0955ABC5,3851,3851,353,0,4327,0,0,0,2,85,100,0,134.66,-330.85,0,3.0887,54,72,111,-1,1,0,0,0,nil,nil,nil'
CAST_PET = '12/1/2026 22:23:46.5078  SPELL_CAST_SUCCESS,Pet-0-7120-229-85018-165189-03003697F6,"豹",0x1114,0x80000000,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,14920,"低吼",0x1,Pet-0-7120-229-85018-165189-03003697F6,Player-6750-0955ABC5,3851,3851,353,0,4327,0,0,0,2,100,100,15,134.66,-330.85,0,3.0887,54'
CAST_PLAYER = '12/1/2026 22:23:08.4868  SPELL_CAST_SUCCESS,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,20217,"王者祝福",0x2,Player-6750-07014C0E,0000000000000000,4641,4361,1086,43,6629,0,0,0,0,3977,3977,121,81.76,-281.59,0,4.5649,60'
SPELL_MISSED = '12/1/2026 22:23:46.0168  SPELL_MISSED,Player-6750-0955ABC5,"兽-豆包-PvP-CN",0x514,0x80000000,Creature-0-7120-229-85018-9817-00008ECF22,"黑手恐法师",0xa48,0x80000000,14266,"猛禽一击",0x1,MISS,nil,ST'
SWING_MISSED = '12/1/2026 22:23:44.4558  SWING_MISSED,Creature-0-7120-229-85018-9817-00010ECF22,"黑手恐法师",0xa48,0x80000000,Player-6750-07014C0E,"访岐-洪强-PvP-CN",0x512,0x80000000,PARRY,nil'
ENVIRONMENTAL = '12/1/2026 22:47:28.5538  ENVIRONMENTAL_DAMAGE,0000000000000000,nil,0x80000000,0x80000000,Player-6754-09E0DD87,"霸者挥戈-星河倒卷东流-PvP-CN",0x512,0x80000000,Player-6754-09E0DD87,0000000000000000,6389,6393,1543,0,4429,0,0,0,1,526,1000,0,147.20,-405.96,0,5.9625,61,Falling,4,4,0,1,0,0,0,nil,nil,nil'
COMBATANT = '12/1/2026 22:31:13.2718  COMBATANT_INFO,Player-6750-078B0802,0,49,53,231,392,240,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1013,1482,[(105762,130491,1),(105763,130492,5)],(0,0,0,0),[],1,0,0,0'
ENCOUNTER_START = '12/1/2026 22:31:13.2718  ENCOUNTER_START,3062,"烈焰卫士艾博希尔",1,5,229'
ENCOUNTER_END = '12/1/2026 22:31:30.5068  ENCOUNTER_END,3062,"烈焰卫士艾博希尔",1,5,1,17244'
```

`tests/test_parser.py`：

```python
import unittest
from datetime import datetime

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
    EncounterEvent,
    MissEvent,
    PetOwnerEvent,
    ZoneEvent,
)
from wowlog.parser import parse_line, parse_timestamp

from tests import fixtures


class TimestampTest(unittest.TestCase):
    def test_parse_timestamp(self):
        value = parse_timestamp("12/1/2026 22:23:05.9268")
        expected = datetime(2026, 12, 1, 22, 23, 5, 926800).timestamp()
        self.assertAlmostEqual(value, expected, places=3)


class SpellDamageTest(unittest.TestCase):
    def test_normal_spell_damage(self):
        event = parse_line(fixtures.SPELL_DAMAGE_NORMAL)
        self.assertIsInstance(event, DamageEvent)
        self.assertEqual(event.source_guid, "Player-6750-07014C0E")
        self.assertEqual(event.source_name, "访岐-洪强-PvP-CN")
        self.assertEqual(event.target_guid, "Creature-0-7120-229-85018-9818-00010ECF22")
        self.assertIsNone(event.target_owner_guid)
        self.assertEqual(event.spell_id, 1280349)
        self.assertEqual(event.spell_name, "奉献")
        self.assertEqual(event.amount, 40)
        self.assertFalse(event.is_crit)
        self.assertEqual(event.school, 2)
        self.assertEqual(event.kind, "spell")

    def test_critical_spell_damage(self):
        event = parse_line(fixtures.SPELL_DAMAGE_CRIT)
        self.assertEqual(event.amount, 61)
        self.assertTrue(event.is_crit)

    def test_periodic_damage(self):
        event = parse_line(fixtures.SPELL_PERIODIC)
        self.assertEqual(event.amount, 127)
        self.assertEqual(event.kind, "periodic")

    def test_range_damage(self):
        event = parse_line(fixtures.RANGE_DAMAGE)
        self.assertEqual(event.amount, 217)
        self.assertEqual(event.kind, "range")

    def test_damage_shield(self):
        event = parse_line(fixtures.DAMAGE_SHIELD)
        self.assertEqual(event.amount, 23)
        self.assertEqual(event.kind, "shield")


class SwingTest(unittest.TestCase):
    def test_swing_damage_landed_critical(self):
        event = parse_line(fixtures.SWING_LANDED_CRIT)
        self.assertIsInstance(event, DamageEvent)
        self.assertEqual(event.amount, 298)
        self.assertTrue(event.is_crit)
        self.assertEqual(event.spell_id, 6603)
        self.assertEqual(event.spell_name, "自动攻击")
        self.assertEqual(event.kind, "swing")

    def test_pet_swing_owner(self):
        event = parse_line(fixtures.SWING_PET)
        self.assertIsInstance(event, PetOwnerEvent)
        self.assertEqual(event.pet_guid, "Pet-0-7120-229-85018-165189-03003697F6")
        self.assertEqual(event.owner_guid, "Player-6750-0955ABC5")


class CastAndMissTest(unittest.TestCase):
    def test_pet_cast_owner(self):
        event = parse_line(fixtures.CAST_PET)
        self.assertIsInstance(event, CastEvent)
        self.assertEqual(event.owner_guid, "Player-6750-0955ABC5")
        self.assertEqual(event.spell_id, 14920)

    def test_player_cast_has_no_owner(self):
        event = parse_line(fixtures.CAST_PLAYER)
        self.assertIsNone(event.owner_guid)

    def test_spell_missed(self):
        event = parse_line(fixtures.SPELL_MISSED)
        self.assertIsInstance(event, MissEvent)
        self.assertEqual(event.miss_type, "MISS")
        self.assertEqual(event.target_guid, "Creature-0-7120-229-85018-9817-00008ECF22")

    def test_swing_missed(self):
        event = parse_line(fixtures.SWING_MISSED)
        self.assertEqual(event.miss_type, "PARRY")
        self.assertEqual(event.spell_id, 6603)


class WorldEventTest(unittest.TestCase):
    def test_environmental_damage(self):
        event = parse_line(fixtures.ENVIRONMENTAL)
        self.assertEqual(event.kind, "environmental")
        self.assertEqual(event.target_guid, "Player-6754-09E0DD87")

    def test_zone_instance(self):
        event = parse_line(fixtures.ZONE_INSTANCE)
        self.assertIsInstance(event, ZoneEvent)
        self.assertEqual(event.zone_id, 229)
        self.assertEqual(event.zone_name, "黑石塔")
        self.assertEqual(event.zone_type, 1)

    def test_zone_world(self):
        event = parse_line(fixtures.ZONE_WORLD)
        self.assertEqual(event.zone_type, 0)

    def test_combatant_info(self):
        event = parse_line(fixtures.COMBATANT)
        self.assertIsInstance(event, CombatantEvent)
        self.assertEqual(event.guid, "Player-6750-078B0802")

    def test_encounter_start(self):
        event = parse_line(fixtures.ENCOUNTER_START)
        self.assertIsInstance(event, EncounterEvent)
        self.assertEqual(event.kind, "start")
        self.assertEqual(event.name, "烈焰卫士艾博希尔")

    def test_encounter_end_duration(self):
        event = parse_line(fixtures.ENCOUNTER_END)
        self.assertEqual(event.kind, "end")
        self.assertEqual(event.duration_ms, 17244)


class MalformedTest(unittest.TestCase):
    def test_garbage_line(self):
        self.assertIsNone(parse_line("garbage"))

    def test_unknown_event(self):
        self.assertIsNone(parse_line("12/1/2026 22:23:05.9268  FOO_EVENT,1,2"))

    def test_short_event(self):
        self.assertIsNone(parse_line("12/1/2026 22:23:05.9268  SPELL_DAMAGE,1,2"))
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest discover -s tests -t . -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.model'`。

- [ ] **Step 3: 实现 `model.py`**

```python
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
```

- [ ] **Step 4: 实现 `parser.py`**

```python
from __future__ import annotations

import csv
import re
from datetime import datetime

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


def parse_line(line: str) -> Event | None:
    line = line.rstrip("\n")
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

        if sub_event == "SPELL_MISSED":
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
                amount=0,
                is_crit=False,
                school=0,
                kind="environmental",
            )

        if sub_event == "COMBATANT_INFO":
            if len(fields) < 2:
                return None
            return CombatantEvent(timestamp=timestamp, guid=fields[1])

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
```

- [ ] **Step 5: 运行测试，确认通过**

Run:
```bash
python -m unittest discover -s tests -t . -v
```

Expected: 全部通过（约 20 个测试）。

- [ ] **Step 6: Commit**

```bash
git add wowlog/model.py wowlog/parser.py tests/fixtures.py tests/test_parser.py
git commit -m "feat: parse combat log events" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 2: 区域状态与「自己人」名单

**Files:**
- Create: `wowlog/roster.py`
- Create: `tests/test_roster.py`

- [ ] **Step 1: 写失败测试**

`tests/test_roster.py`：

```python
import unittest

from wowlog.model import (
    CastEvent,
    CombatantEvent,
    DamageEvent,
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
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_roster -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.roster'`。

- [ ] **Step 3: 实现 `roster.py`**

```python
from __future__ import annotations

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
        self.self_guid: str | None = None

    def update(self, event) -> None:
        if isinstance(event, ZoneEvent):
            self._update_zone(event)
            return
        if isinstance(event, CombatantEvent):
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
                self._add_candidate(event.source_guid)
                self._add_candidate(event.target_guid)
            return
        if isinstance(event, MissEvent):
            self._learn_name(event.source_guid, event.source_name)
            self._learn_self(event.source_guid, event.source_name)
            if self.in_instance:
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

    def _add_candidate(self, guid: str | None) -> None:
        owner = self.owner_of(guid)
        if owner and owner.startswith("Player-"):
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
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_roster -v
```

Expected: 全部通过。

- [ ] **Step 5: Commit**

```bash
git add wowlog/roster.py tests/test_roster.py
git commit -m "feat: track zone and group roster" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 3: 伤害 / 施法 / 未命中聚合

**Files:**
- Create: `wowlog/stats.py`
- Create: `tests/test_stats.py`

- [ ] **Step 1: 写失败测试**

`tests/test_stats.py`：

```python
import unittest

from wowlog.model import CastEvent, DamageEvent, MissEvent
from wowlog.stats import StatsAccumulator, build_session_stat


def damage(spell_id=1, spell_name="火球术", amount=100, crit=False,
           source="Player-1", name="我-服务器", kind="spell"):
    return DamageEvent(
        timestamp=0.0,
        source_guid=source,
        source_name=name,
        source_owner_guid=None,
        target_guid="Creature-1",
        target_name="怪",
        target_owner_guid=None,
        spell_id=spell_id,
        spell_name=spell_name,
        amount=amount,
        is_crit=crit,
        school=4,
        kind=kind,
    )


class StatsTest(unittest.TestCase):
    def test_damage_aggregation(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(amount=100))
        acc.add_damage(damage(amount=200, crit=True))
        acc.add_damage(damage(spell_id=2, spell_name="冰锥术", amount=50))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 100.0, 110.0, "测试战斗")
        self.assertEqual(stat.total, 350)
        self.assertEqual(len(stat.actors), 1)
        actor = stat.actors[0]
        self.assertEqual(actor.total, 350)
        fireball = next(s for s in actor.spells.values() if s.spell_id == 1)
        self.assertEqual(fireball.total, 300)
        self.assertEqual(fireball.hits, 2)
        self.assertEqual(fireball.crits, 1)
        self.assertEqual(fireball.crit_total, 200)
        self.assertEqual(fireball.max_hit, 200)
        self.assertEqual(fireball.min_hit, 100)

    def test_cast_and_miss(self):
        acc = StatsAccumulator()
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 1, "火球术"))
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 1, "火球术"))
        acc.add_miss(MissEvent(0.0, "Player-1", "我-服务器", "Creature-1", 1, "火球术", "MISS"))
        acc.add_miss(MissEvent(0.0, "Player-1", "我-服务器", "Creature-1", 1, "火球术", "DODGE"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.casts, 2)
        self.assertEqual(spell.misses["MISS"], 1)
        self.assertEqual(spell.misses["DODGE"], 1)

    def test_pet_damage_merges_into_owner(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Player-1", name="主人-服务器", amount=100))
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        stat = build_session_stat(
            acc, {"Player-1"}, {"Pet-1": "Player-1"}, {}, 0.0, 10.0, "测试"
        )
        self.assertEqual(stat.total, 150)
        self.assertEqual(len(stat.actors), 1)
        names = {s.spell_name for s in stat.actors[0].spells.values()}
        self.assertIn("火球术", names)
        self.assertIn("火球术（豹）", names)

    def test_pet_only_uses_player_name(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Pet-1", name="豹", amount=50))
        stat = build_session_stat(
            acc,
            {"Player-1"},
            {"Pet-1": "Player-1"},
            {"Player-1": "主人-服务器"},
            0.0,
            10.0,
            "测试",
        )
        self.assertEqual(stat.actors[0].name, "主人-服务器")

    def test_non_member_filtered(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(source="Player-2", name="路人", amount=999))
        acc.add_damage(damage(source="Player-1", name="我-服务器", amount=10))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.total, 10)
        self.assertEqual(stat.actors[0].name, "我-服务器")

    def test_swing_spell(self):
        acc = StatsAccumulator()
        acc.add_damage(damage(spell_id=6603, spell_name="自动攻击", amount=42, kind="swing"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        spell = next(iter(stat.actors[0].spells.values()))
        self.assertEqual(spell.spell_id, 6603)
        self.assertEqual(spell.total, 42)

    def test_cast_only_spell_not_reported(self):
        acc = StatsAccumulator()
        acc.add_cast(CastEvent(0.0, "Player-1", "我-服务器", None, 2, "王者祝福"))
        stat = build_session_stat(acc, {"Player-1"}, {}, {}, 0.0, 10.0, "测试")
        self.assertEqual(stat.actors, [])
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_stats -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.stats'`。

- [ ] **Step 3: 实现 `stats.py`**

```python
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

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
    misses: Counter = field(default_factory=Counter)

    def add_damage(self, amount: int, is_crit: bool) -> None:
        self.total += amount
        self.hits += 1
        if is_crit:
            self.crits += 1
            self.crit_total += amount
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
) -> SessionStat:
    merged: dict[str, ActorStat] = {}
    for raw in accumulator.actors.values():
        owner = pet_owner.get(raw.guid, raw.guid)
        if owner not in member_guids:
            continue
        actor = merged.get(owner)
        if actor is None:
            fallback = raw.name if raw.guid == owner else owner
            actor = ActorStat(guid=owner, name=player_names.get(owner, fallback))
            merged[owner] = actor
        if raw.guid == owner:
            actor.name = raw.name or actor.name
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

    for actor in merged.values():
        for key in list(actor.spells):
            spell = actor.spells[key]
            if spell.total == 0 and spell.hits == 0 and not spell.misses:
                del actor.spells[key]

    actors = [
        actor for actor in merged.values() if actor.total > 0 or actor.spells
    ]
    actors.sort(key=lambda item: item.total, reverse=True)
    total = sum(actor.total for actor in actors)
    return SessionStat(
        name=name,
        start_time=start_time,
        end_time=end_time,
        actors=actors,
        total=total,
    )
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_stats -v
```

Expected: 全部通过。

- [ ] **Step 5: Commit**

```bash
git add wowlog/stats.py tests/test_stats.py
git commit -m "feat: aggregate damage, casts and misses" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 4: 战斗分段

**Files:**
- Create: `wowlog/session.py`
- Create: `tests/test_session.py`

- [ ] **Step 1: 写失败测试**

`tests/test_session.py`：

```python
import unittest

from wowlog.model import CastEvent, CombatantEvent, DamageEvent, ZoneEvent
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
        from wowlog.model import PetOwnerEvent
        roster.update(PetOwnerEvent(0.0, "Pet-1", "Player-1"))
        session = Session(roster, silence_seconds=5.0)
        session.handle(damage(100.0, "Pet-1", source_name="豹"))
        self.assertTrue(session.active)
        stat = session.check_timeout(105.0)
        self.assertEqual(stat.total, 10)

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
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_session -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.session'`。

- [ ] **Step 3: 实现 `session.py`**

```python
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
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_session -v
```

Expected: 全部通过。

- [ ] **Step 5: Commit**

```bash
git add wowlog/session.py tests/test_session.py
git commit -m "feat: segment fights by damage and 5s silence" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 5: 控制台渲染

**Files:**
- Create: `wowlog/render.py`
- Create: `tests/test_render.py`

- [ ] **Step 1: 写失败测试**

`tests/test_render.py`：

```python
import unittest

from wowlog.render import display_width, format_duration, format_number, render_live, render_report
from wowlog.stats import ActorStat, SessionStat, SpellStat


def make_stat() -> SessionStat:
    spell = SpellStat(1, "火球术", total=300, hits=2, casts=3, crits=1,
                      crit_total=200, max_hit=200, min_hit=100)
    spell.misses["MISS"] = 1
    actor = ActorStat(guid="Player-1", name="我-服务器", total=300)
    actor.spells[(1, "火球术")] = spell
    return SessionStat(name="测试战斗", start_time=100.0, end_time=110.0,
                       actors=[actor], total=300)


class RenderTest(unittest.TestCase):
    def test_format_number(self):
        self.assertEqual(format_number(1234567), "1,234,567")

    def test_format_duration(self):
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3665), "1:01:05")

    def test_display_width(self):
        self.assertEqual(display_width("abc"), 3)
        self.assertEqual(display_width("中文"), 4)

    def test_render_live(self):
        lines = render_live(make_stat())
        text = "\n".join(lines)
        self.assertIn("测试战斗", text)
        self.assertIn("我-服务器", text)
        self.assertIn("300", text)

    def test_render_report(self):
        lines = render_report(make_stat())
        text = "\n".join(lines)
        self.assertIn("战斗结束", text)
        self.assertIn("火球术", text)
        self.assertIn("50.0%", text)
        self.assertIn("MISS:1", text)
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_render -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.render'`。

- [ ] **Step 3: 实现 `render.py`**

```python
from __future__ import annotations

import os
import unicodedata

from .stats import SessionStat


def display_width(text: str) -> int:
    width = 0
    for char in text:
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return width


def pad(text: str, width: int, align: str = "left") -> str:
    gap = max(width - display_width(text), 0)
    if align == "right":
        return " " * gap + text
    return text + " " * gap


def format_number(value: int) -> str:
    return f"{value:,}"


def format_duration(seconds: float) -> str:
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _actor_rows(stat: SessionStat) -> list[str]:
    rows = []
    for index, actor in enumerate(stat.actors, 1):
        dps = actor.total / stat.duration if stat.duration else 0
        share = actor.total / stat.total * 100 if stat.total else 0
        rows.append(
            f"{pad(str(index), 3)} {pad(actor.name, 24)} "
            f"{pad(format_number(actor.total), 12, 'right')} "
            f"{pad(format_number(int(dps)), 10, 'right')} "
            f"{pad(f'{share:.1f}%', 7, 'right')}"
        )
    return rows


def _ranking_header() -> str:
    return (
        f"{pad('#', 3)} {pad('玩家', 24)} {pad('总伤害', 12, 'right')} "
        f"{pad('DPS', 10, 'right')} {pad('占比', 7, 'right')}"
    )


def render_live(stat: SessionStat) -> list[str]:
    lines = [f"=== {stat.name}  {format_duration(stat.duration)} ===", _ranking_header()]
    lines.extend(_actor_rows(stat))
    return lines


def render_report(stat: SessionStat) -> list[str]:
    lines = [
        f"===== 战斗结束：{stat.name}（{format_duration(stat.duration)}）=====",
        "",
        "【玩家排行】",
        _ranking_header(),
    ]
    lines.extend(_actor_rows(stat))
    lines.extend(["", "【技能明细】"])

    for actor in stat.actors:
        lines.append(f"-- {actor.name} --")
        lines.append(
            f"{pad('技能', 24)} {pad('伤害', 10, 'right')} {pad('占比', 7, 'right')} "
            f"{pad('施法', 5, 'right')} {pad('命中', 5, 'right')} {pad('暴击', 5, 'right')} "
            f"{pad('暴击率', 7, 'right')} {pad('平均', 8, 'right')} "
            f"{pad('最大', 8, 'right')} {pad('最小', 8, 'right')}  未命中"
        )
        for spell in sorted(actor.spells.values(), key=lambda item: item.total, reverse=True):
            hits = spell.hits
            average = spell.total / hits if hits else 0
            crit_rate = spell.crits / hits * 100 if hits else 0
            share = spell.total / actor.total * 100 if actor.total else 0
            misses = " ".join(f"{key}:{value}" for key, value in spell.misses.items()) or "-"
            minimum = spell.min_hit if spell.min_hit is not None else 0
            lines.append(
                f"{pad(spell.spell_name, 24)} {pad(format_number(spell.total), 10, 'right')} "
                f"{pad(f'{share:.1f}%', 7, 'right')} {pad(str(spell.casts), 5, 'right')} "
                f"{pad(str(hits), 5, 'right')} {pad(str(spell.crits), 5, 'right')} "
                f"{pad(f'{crit_rate:.1f}%', 7, 'right')} {pad(format_number(int(average)), 8, 'right')} "
                f"{pad(format_number(spell.max_hit), 8, 'right')} "
                f"{pad(format_number(minimum), 8, 'right')}  {misses}"
            )
        lines.append("")
    return lines


class LiveRenderer:
    def __init__(self) -> None:
        os.system("")

    def draw(self, lines: list[str]) -> None:
        output = ["\x1b[H"]
        for line in lines:
            output.append(line + "\x1b[K\n")
        output.append("\x1b[J")
        print("".join(output), end="", flush=True)

    def clear(self) -> None:
        print("\x1b[H\x1b[J", end="", flush=True)
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_render -v
```

Expected: 全部通过。

- [ ] **Step 5: Commit**

```bash
git add wowlog/render.py tests/test_render.py
git commit -m "feat: render live panel and fight report" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 6: 日志尾随

**Files:**
- Create: `wowlog/logtail.py`
- Create: `tests/test_logtail.py`

- [ ] **Step 1: 写失败测试**

`tests/test_logtail.py`：

```python
import os
import tempfile
import unittest
from pathlib import Path

from wowlog.logtail import LogTail


class LogTailTest(unittest.TestCase):
    def test_partial_line_is_buffered(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"first\nsec")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["first"])
            path.write_bytes(b"first\nsecond\n")
            self.assertEqual(tail.read_new_lines(), ["second"])

    def test_switches_to_newer_file(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "WoWCombatLog-010126_000000.txt"
            first.write_bytes(b"old\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["old"])
            second = Path(directory) / "WoWCombatLog-010126_000001.txt"
            second.write_bytes(b"new\n")
            now = os.path.getmtime(first)
            os.utime(second, (now + 10, now + 10))
            self.assertEqual(tail.read_new_lines(), ["new"])

    def test_truncated_file_restarts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"one\ntwo\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["one", "two"])
            path.write_bytes(b"x\n")
            self.assertEqual(tail.read_new_lines(), ["x"])

    def test_scan_existing_then_follow(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\nb\n")
            tail = LogTail(directory)
            self.assertEqual(tail.scan_existing(), ["a", "b"])
            with path.open("ab") as handle:
                handle.write(b"c\n")
            self.assertEqual(tail.read_new_lines(), ["c"])

    def test_scan_existing_keeps_partial_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\npar")
            tail = LogTail(directory)
            self.assertEqual(tail.scan_existing(), ["a"])
            with path.open("ab") as handle:
                handle.write(b"tial\n")
            self.assertEqual(tail.read_new_lines(), ["partial"])
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_logtail -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.logtail'`。

- [ ] **Step 3: 实现 `logtail.py`**

```python
from __future__ import annotations

from pathlib import Path


class LogTail:
    def __init__(self, logdir: str, pattern: str = "WoWCombatLog-*.txt") -> None:
        self.logdir = Path(logdir)
        self.pattern = pattern
        self.path: Path | None = None
        self.offset = 0
        self._buffer = b""

    def find_latest(self) -> Path | None:
        try:
            files = list(self.logdir.glob(self.pattern))
        except OSError:
            return None
        if not files:
            return None

        def key(item: Path):
            try:
                return (item.stat().st_mtime, item.name)
            except OSError:
                return (0.0, item.name)

        return max(files, key=key)

    def _switch_if_needed(self) -> None:
        latest = self.find_latest()
        if latest is None:
            return
        if self.path is None or latest != self.path:
            self.path = latest
            self.offset = 0
            self._buffer = b""

    def read_new_lines(self) -> list[str]:
        self._switch_if_needed()
        if self.path is None:
            return []
        try:
            size = self.path.stat().st_size
        except OSError:
            return []
        if size < self.offset:
            self.offset = 0
            self._buffer = b""
        if size == self.offset:
            return []
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
                self.offset = handle.tell()
        except OSError:
            return []
        data = self._buffer + chunk
        parts = data.split(b"\n")
        self._buffer = parts.pop()
        return [
            part.decode("utf-8", errors="replace").rstrip("\r")
            for part in parts
            if part
        ]

    def scan_existing(self) -> list[str]:
        self._switch_if_needed()
        if self.path is None:
            return []
        try:
            data = self.path.read_bytes()
        except OSError:
            return []
        self.offset = len(data)
        last_newline = data.rfind(b"\n")
        if last_newline == -1:
            self._buffer = data
            return []
        self._buffer = data[last_newline + 1:]
        body = data[:last_newline]
        parts = body.split(b"\n") if body else []
        return [
            part.decode("utf-8", errors="replace").rstrip("\r")
            for part in parts
            if part
        ]
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_logtail -v
```

Expected: 全部通过。

- [ ] **Step 5: Commit**

```bash
git add wowlog/logtail.py tests/test_logtail.py
git commit -m "feat: tail and scan combat log files" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 7: 配置、回放入口与 `python -m wowlog`

**Files:**
- Create: `wowlog/main.py`
- Create: `wowlog/__main__.py`
- Create: `tests/test_main.py`

- [ ] **Step 1: 写失败测试**

`tests/test_main.py`：

```python
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from wowlog.main import Config, load_config, run_replay


class ConfigTest(unittest.TestCase):
    def test_load_missing_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load_config(Path(directory) / "config.json")
            self.assertEqual(config.silence_seconds, 5.0)

    def test_load_config_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                '{"player_name": "我-服务器", "silence_seconds": 3.0}',
                encoding="utf-8",
            )
            config = load_config(path)
            self.assertEqual(config.player_name, "我-服务器")
            self.assertEqual(config.silence_seconds, 3.0)


class ReplayTest(unittest.TestCase):
    def test_replay_reports_fight(self):
        lines = [
            "12/1/2026 22:23:05.9268  ZONE_CHANGE,229,\"黑石塔\",1",
            "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0",
            "12/1/2026 22:23:07.0000  SPELL_DAMAGE,Player-1,\"我-服务器\",0x512,0x80000000,Creature-1,\"怪\",0xa48,0x80000000,133,\"火球术\",0x4,Creature-1,0000000000000000,100,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,500,0,-1,4,0,0,0,nil,nil,nil,ST",
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "log.txt"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                run_replay(str(path), Config(silence_seconds=5.0))
            output = buffer.getvalue()
            self.assertIn("战斗结束", output)
            self.assertIn("我-服务器", output)
            self.assertIn("500", output)
```

- [ ] **Step 2: 运行测试，确认失败**

Run:
```bash
python -m unittest tests.test_main -v
```

Expected: `ModuleNotFoundError: No module named 'wowlog.main'`。

- [ ] **Step 3: 实现 `main.py`**

```python
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .logtail import LogTail
from .parser import parse_line
from .render import LiveRenderer, render_live, render_report
from .roster import Roster
from .session import Session

DEFAULT_LOGDIR = r"D:\game\World of Warcraft\_forever_\Logs"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


@dataclass
class Config:
    logdir: str = DEFAULT_LOGDIR
    player_name: str | None = None
    silence_seconds: float = 5.0
    refresh_interval: float = 0.5


def load_config(path: Path) -> Config:
    config = Config()
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        config.logdir = data.get("logdir", config.logdir)
        config.player_name = data.get("player_name", config.player_name)
        config.silence_seconds = float(data.get("silence_seconds", config.silence_seconds))
        config.refresh_interval = float(data.get("refresh_interval", config.refresh_interval))
    return config


def run_replay(path: str, config: Config) -> None:
    roster = Roster(config.player_name)
    session = Session(roster, config.silence_seconds)
    counts: Counter = Counter()
    last_timestamp = 0.0

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            event = parse_line(line)
            if event is None:
                continue
            counts[type(event).__name__] += 1
            report = session.check_timeout(event.timestamp)
            if report is not None:
                print("\n".join(render_report(report)))
                print()
            roster.update(event)
            session.handle(event)
            last_timestamp = event.timestamp

    if session.active:
        report = session.end(last_timestamp + config.silence_seconds)
        print("\n".join(render_report(report)))
        print()

    print("事件统计：")
    for name, count in sorted(counts.items()):
        print(f"  {name}: {count}")


def run_live(config: Config) -> None:
    roster = Roster(config.player_name)
    session = Session(roster, config.silence_seconds)
    tail = LogTail(config.logdir)
    renderer = LiveRenderer()

    for line in tail.scan_existing():
        event = parse_line(line)
        if event is not None:
            roster.update(event)

    if not roster.in_instance and not config.player_name:
        print('请在 config.json 配置 player_name，例如："角色名-服务器名"')
    else:
        print("已启动，等待战斗...")

    last_draw = 0.0
    try:
        while True:
            for line in tail.read_new_lines():
                event = parse_line(line)
                if event is None:
                    continue
                report = session.check_timeout(event.timestamp)
                if report is not None:
                    renderer.clear()
                    print("\n".join(render_report(report)))
                    print()
                roster.update(event)
                session.handle(event)

            now = time.time()
            report = session.check_timeout(now)
            if report is not None:
                renderer.clear()
                print("\n".join(render_report(report)))
                print()
                last_draw = 0.0

            if session.active and now - last_draw >= config.refresh_interval:
                renderer.draw(render_live(session.preview()))
                last_draw = now

            time.sleep(0.1)
    except KeyboardInterrupt:
        if session.active:
            report = session.end(time.time())
            renderer.clear()
            print("\n".join(render_report(report)))
            print()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="wowlog", description="WoW 战斗日志伤害统计")
    parser.add_argument("--replay", help="离线回放指定日志文件")
    parser.add_argument("--logdir", help="日志目录")
    parser.add_argument("--silence-seconds", type=float, dest="silence_seconds")
    parser.add_argument("--refresh-interval", type=float, dest="refresh_interval")
    parser.add_argument("--player", help="野外识别本人用的日志显示名")
    args = parser.parse_args(argv)

    config = load_config(CONFIG_PATH)
    if args.logdir:
        config.logdir = args.logdir
    if args.silence_seconds is not None:
        config.silence_seconds = args.silence_seconds
    if args.refresh_interval is not None:
        config.refresh_interval = args.refresh_interval
    if args.player:
        config.player_name = args.player

    if args.replay:
        run_replay(args.replay, config)
    else:
        run_live(config)
    return 0
```

`wowlog/__main__.py`：

```python
from .main import main

raise SystemExit(main())
```

- [ ] **Step 4: 运行测试，确认通过**

Run:
```bash
python -m unittest tests.test_main -v
```

Expected: 全部通过。

- [ ] **Step 5: 全量测试**

Run:
```bash
python -m unittest discover -s tests -t . -v
```

Expected: 全部通过。

- [ ] **Step 6: Commit**

```bash
git add wowlog/main.py wowlog/__main__.py tests/test_main.py
git commit -m "feat: add replay and live entry point" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 8: 真实日志验证工具

**Files:**
- Create: `tools/__init__.py`
- Create: `tools/validate_sample.py`

- [ ] **Step 1: 创建验证脚本**

`tools/__init__.py`：
```python

```

`tools/validate_sample.py`：

```python
from __future__ import annotations

import argparse
import collections
import sys

from wowlog.model import CombatantEvent, DamageEvent, ZoneEvent
from wowlog.parser import parse_line


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("logfile")
    args = parser.parse_args()

    counts = collections.Counter()
    sources = collections.Counter()
    names = {}
    combatants = set()
    zones = []

    with open(args.logfile, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            event = parse_line(line)
            if event is None:
                continue
            counts[type(event).__name__] += 1
            if isinstance(event, ZoneEvent):
                zones.append((event.zone_type, event.zone_name))
            elif isinstance(event, CombatantEvent):
                combatants.add(event.guid)
            elif isinstance(event, DamageEvent) and event.kind != "environmental":
                if event.source_guid.startswith(("Player-", "Pet-")):
                    names[event.source_guid] = event.source_name
                    sources[event.source_guid] += event.amount

    print("事件统计：")
    for name, count in sorted(counts.items()):
        print(f"  {name}: {count}")
    print(f"\nCOMBATANT_INFO 人数: {len(combatants)}")
    print("最后的区域状态:", zones[-5:])
    print("\n玩家/宠物伤害来源 Top 20（原始，不按名单过滤）：")
    for guid, amount in sources.most_common(20):
        print(f"  {amount:12,d}  {names.get(guid, '?')}  {guid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: 运行脚本验证组队副本日志**

Run:
```bash
python -m tools.validate_sample "D:/game/World of Warcraft/_forever_/Logs/WoWCombatLog-120126_222305.txt"
```

Expected:
- `COMBATANT_INFO 人数: 11`
- 顶部伤害来源包含 `爱-小满-PvP-CN`、`马-桂芸-PvP-CN`、`Za-Second-PvP-CN` 等
- 事件统计包含 `DamageEvent` 约 5.5 万、`CastEvent` 约 1.4 万

- [ ] **Step 3: 用回放检查副本报告**

Run:
```bash
python -m wowlog --replay "D:/game/World of Warcraft/_forever_/Logs/WoWCombatLog-120126_222305.txt" --player "马-桂芸-PvP-CN" --silence-seconds 5 > replay_out.txt
```

打开 `replay_out.txt`，确认：

- 第一次黑石塔首领战（烈焰卫士艾博希尔）的玩家排行有 10 人
- 排行包含 `Za-Second-PvP-CN`、`米凯拉-之剑-PvP-CN`、`马-桂芸-PvP-CN`
- 野外时段不会出现名单外玩家

- [ ] **Step 4: 用回放检查野外只统计本人**

Run:
```bash
python -m wowlog --replay "D:/game/World of Warcraft/_forever_/Logs/WoWCombatLog-112226_155341.txt" --player "米凯拉-之剑-PvP-CN" --silence-seconds 5 > replay_world.txt
```

Expected: 该文件不含 `马-桂芸-PvP-CN`，需用文件内实际角色（如 `米凯拉-之剑-PvP-CN`）。野外战斗只出现配置的本人（或其宠物），不出现其他玩家；黑石深渊副本时段按 4 人小队统计。

- [ ] **Step 5: Commit**

```bash
git add tools/__init__.py tools/validate_sample.py
git commit -m "chore: add sample log validation tool" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 9: 实时模式手工验收

**Files:**
- Modify: `wowlog/main.py`（仅在验收发现问题时修改）

- [ ] **Step 1: 启动实时模式**

Run:
```bash
python -m wowlog --player "马-桂芸-PvP-CN"
```

Expected: 控制台显示 `已启动，等待战斗...`。

- [ ] **Step 2: 进游戏验证**

在游戏中执行：

1. 确认战斗记录已开启（`/combatlog`，或已经处于记录状态）。
2. 去野外打一只怪，观察控制台：
   - 出现实时排行，只有本人（和宝宝）
   - 停止输出约 5 秒后，打印战斗结束报告
3. 进入副本（如黑石塔），打第一波小怪：
   - 控制台出现队友排行（进本首波按副本内玩家识别）
4. 打第一个首领：
   - `COMBATANT_INFO` 到达后，名单变为确认的队友
   - 战斗结束报告包含全队
5. 退出副本，再打一只野外怪：
   - 报告恢复为只统计本人

- [ ] **Step 3: 记录问题并修复**

如果出现以下情况，记录日志行并修复：

- 实时面板没有刷新：检查 `refresh_interval` 与终端是否支持 ANSI
- 战斗未结束：检查系统时间与日志时间是否一致（相差 5 秒以上会提前/延后结束）
- 队友未显示：检查是否在副本内、`COMBATANT_INFO` 是否已经出现

修复后重跑全量测试：
```bash
python -m unittest discover -s tests -t . -v
```

- [ ] **Step 4: Commit（如有修改）**

```bash
git add wowlog/main.py
git commit -m "fix: live mode adjustments from manual test" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 10: 文档与收尾

**Files:**
- Create: `README.md`

- [ ] **Step 1: 写 README**

`README.md`：

````markdown
# WoW 战斗日志伤害统计

解析《魔兽世界》客户端写出的战斗日志，统计输出伤害。

## 功能

- 副本/团本：自动统计全队（含宠物）的伤害
- 野外：只统计本人（含宠物）
- 玩家排行：总伤害、DPS、占比
- 技能明细：伤害、占比、施法、命中、暴击、暴击率、平均/最大/最小、未命中类型
- 控制台实时刷新 + 战斗结束报告

## 环境

- Windows
- Python 3.13（仅标准库）

## 使用

1. 复制 `config.example.json` 为 `config.json`。

2. 编辑 `config.json`，至少填写：

   ```json
   {
     "player_name": "你的角色名-服务器名"
   }
   ```

   `player_name` 必须与战斗日志中的显示名一致（包含服务器后缀），用于野外识别本人。

3. 确保游戏内已开启战斗记录：`/combatlog`。

4. 启动：

   ```bash
   python -m wowlog
   ```

## 离线回放

```bash
python -m wowlog --replay "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-xxxx.txt"
```

## 参数

| 参数 | 说明 |
|------|------|
| `--logdir` | 日志目录，默认 `D:\game\World of Warcraft\_forever_\Logs` |
| `--player` | 野外识别本人用的日志显示名 |
| `--silence-seconds` | 战斗结束静默秒数，默认 5 |
| `--refresh-interval` | 实时面板刷新间隔，默认 0.5 秒 |
| `--replay` | 离线回放指定日志文件 |

## 战斗分段规则

- 开始：名单内任一成员/宠物造成或受到伤害
- 结束：名单内所有成员/宠物连续 5 秒没有造成或受到伤害
- 施法、治疗、光环不延长战斗

## 说明

- 副本名单来自首领战开始时的 `COMBATANT_INFO`；进本后第一波小怪按「副本内所有玩家」识别
- 野外没有名单事件，所以只统计配置的本人
- 宠物伤害会合并到主人名下
````

- [ ] **Step 2: 最终全量测试**

Run:
```bash
python -m unittest discover -s tests -t . -v
```

Expected: 全部通过。

- [ ] **Step 3: 最终提交**

```bash
git add README.md wowlog tests tools config.example.json .gitignore
git commit -m "docs: add usage and configuration guide" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

## 自检与覆盖对照

- 统计范围（副本全队 / 野外本人）：Task 2、Task 4
- 战斗开始/结束（造成或受到伤害 + 5 秒静默）：Task 4
- 伤害/施法/未命中聚合：Task 3
- 宠物合并：Task 2（归属）、Task 3（合并）
- 实时面板与结束报告：Task 5、Task 7、Task 9
- 日志跟随与启动状态扫描：Task 6、Task 7
- 字段标定与样本验证：Task 1、Task 8
- UI 扩展预留：核心模块不依赖输出；`Session.preview()` 提供快照
