# WoW 战斗日志伤害统计（控制台版）设计文档

- 日期：2026-12-02
- 状态：待实现
- 目标平台：Windows，Python 3.13（仅标准库，无第三方依赖）

## 1. 目标与范围

### 1.1 目标

开发一个独立程序，实时读取《魔兽世界》客户端写出的战斗日志文件，统计**玩家输出伤害**，并在控制台展示：

- 玩家伤害排行：总伤害、DPS、占比
- 每个玩家的技能明细：
  - 总伤害、占比
  - 施法次数、命中次数
  - 暴击次数、暴击率
  - 平均伤害、最大伤害、最小伤害
  - MISS / 闪避 / 招架 / 格挡 / 抵抗 次数

### 1.2 范围（本期只做这些）

- 只统计「伤害输出」（Damage Done）
- 统计对象：
  - 副本/团本内：本人所在小队/团队的全体成员（含他们的宠物/守护者）
  - 野外：只统计本人（含本人宠物/守护者）
- 只维护当前这一场战斗，不做历史归档
- 宠物/守护者伤害合并到主人名下
- 控制台输出（先不做图形界面）

### 1.3 明确不做

- 治疗、承伤、可规避伤害、敌方承伤
- 打断、驱散、死亡、资源
- 目标分布、双玩家对比
- 历史战斗列表、数据持久化
- 图形界面 / 游戏内悬浮窗

### 1.4 为什么不用插件

实测在 12.0 客户端（`Interface: 120000`）上：

- `COMBAT_LOG_EVENT_UNFILTERED` 对插件不可用（注册后无任何事件）
- `C_DamageMeter` API 只暴露聚合值（`totalAmount`、`amountPerSecond` 等），没有命中/暴击/最大最小值
- `PLAYER_REGEN_DISABLED/ENABLED` 可用，但不足以做逐跳统计

而客户端写出的战斗日志（`Logs/WoWCombatLog-*.txt`）包含完整数据，因此改为外部程序解析日志。

## 2. 数据源

### 2.1 日志文件

- 目录：`D:\game\World of Warcraft\_forever_\Logs`（可通过命令行参数覆盖）
- 文件名：`WoWCombatLog-<MMDDYY>_<HHMMSS>.txt`
- 每次开启记录会创建新文件；程序需自动发现最新文件并跟随切换
- 编码：UTF-8，无 BOM
- 行格式：`<日期> <时间>  <CSV 事件>`，时间与事件之间是两个空格
- 头部首行：`COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,1,BUILD_VERSION,1.60.1,PROJECT_ID,18`

### 2.2 前提条件

游戏内必须开启战斗记录（`/combatlog` 或通过 `LoggingCombat(true)`）。程序检测到长时间无新数据时，在界面提示用户开启记录。

### 2.3 实测数据规模

样本日志 `WoWCombatLog-112226_155341.txt`：53.8 MB，约 20 万行，约 2 小时战斗。Python 逐行解析可满足实时需求。

## 3. 日志字段标定结果

以下字段位置均通过样本日志实测确认（方法：同一目标连续两次「剩余血量差」与候选伤害字段精确相等；暴击标志通过伤害均值比约 1.9 倍验证）。

### 3.1 通用前缀

CSV 拆分后：

| 下标 | 含义 |
|------|------|
| 0 | subEvent（事件类型） |
| 1 | sourceGUID |
| 2 | sourceName |
| 3 | sourceFlags（十六进制） |
| 4 | sourceRaidFlags |
| 5 | destGUID |
| 6 | destName |
| 7 | destFlags |
| 8 | destRaidFlags |
| 9 | spellID（法术事件） |
| 10 | spellName（法术事件） |
| 11 | spellSchool（十六进制，法术事件） |

注意：文件中不含 `hideCaster` 字段，与 `CombatLogGetCurrentEventInfo()` 返回值下标不同，必须以文件实测为准。

### 3.2 SPELL_DAMAGE（41 或 42 个字段）

| 下标 | 含义 | 说明 |
|------|------|------|
| 12 | destGUID（重复） | 描述对象 |
| 13 | dest 的 ownerGUID | 0 表示无主人；目标为宠物时为主人玩家 GUID |
| 14 | 目标剩余血量（本次伤害后） | |
| 15 | 目标最大血量 | |
| 16–25 | 目标属性块 | 同一目标恒定，统计不使用 |
| 26 | x | |
| 27 | y | |
| 28 | mapID | |
| 29 | facing | |
| 30 | 目标等级 | |
| **31** | **本次伤害** | 已用血量差验证 |
| 32 | 未知（疑似被吸收/抵抗部分） | 里程碑 1 专项标定 |
| 33 | 常量 -1 | |
| 34 | 伤害学派（十进制：1 物理、2 神圣、16 冰霜…） | |
| **38** | **暴击标志** | `1` = 暴击（`nil` = 否） |
| 41 | 伤害类型 | `ST` 单体 / `AOE` 范围 |

### 3.3 SPELL_PERIODIC_DAMAGE / RANGE_DAMAGE

假定布局与 `SPELL_DAMAGE` 相同。里程碑 1 用样本日志验证，若有差异单独标定。

### 3.4 SWING_DAMAGE_LANDED（38 个字段，近战实际伤害）

| 下标 | 含义 |
|------|------|
| 9 | destGUID（重复；描述对象为防御方） |
| 10 | dest 的 ownerGUID |
| 11 | 目标剩余血量（本次后） |
| 12 | 目标最大血量 |
| 13–22 | 目标属性块 |
| 23–26 | x, y, mapID, facing |
| 27 | 目标等级 |
| **28** | **本次伤害** |
| 29 | 未知 |
| 30 | 常量 -1 |
| 31 | 学派（1 = 物理） |
| **35** | **暴击标志** |
| 36 | 疑似 glancing 标志 |
| 37 | 疑似 crushing 标志 |

`SWING_DAMAGE`（无 `_LANDED` 后缀）为未减免信息，**不用于统计**，否则会与 `SWING_DAMAGE_LANDED` 重复计数。

### 3.5 SPELL_CAST_SUCCESS（31 个字段）

| 下标 | 含义 |
|------|------|
| 9 | spellID |
| 12 | 施法者 GUID |
| 13 | 施法者的 ownerGUID（宠物施法时为主人） |
| 26–30 | x, y, mapID, facing, 等级 |

用于统计施法次数，以及建立「宠物 → 主人」映射。

### 3.6 SPELL_MISSED（15–18 个字段）

| 下标 | 含义 |
|------|------|
| 12 | missType：`MISS` / `DODGE` / `PARRY` / `BLOCK` / `RESIST` / `ABSORB` / `IMMUNE` / `REFLECT` / `EVADE` |
| 13–14 | 附加标志 / `ST` 或 `AOE`（具体含义里程碑 1 标定） |
| 15+ | 部分类型附带数值（如 BLOCK 的格挡量、ABSORB 的吸收量），里程碑 1 标定 |

`SWING_MISSED` 的 missType 位置需在里程碑 1 用样本验证（暂按与 `SPELL_MISSED` 相近处理）。本期只依赖 missType 本身，不依赖附加数值。

### 3.7 SPELL_ABSORBED

| 下标 | 含义 |
|------|------|
| 9 | 吸收盾拥有者 GUID |
| 13 | 吸收技能 ID |
| 16 | 被吸收量 |
| 17 | 原始伤害量 |

本期不统计吸收，仅记录格式供后续扩展。

### 3.8 战斗分段事件

- `ENCOUNTER_START,<encounterID>,<name>,<difficulty>,<groupSize>,<instanceID>`
- `ENCOUNTER_END,<encounterID>,<name>,<difficulty>,<groupSize>,<status>,<durationMs>`
- `ZONE_CHANGE,<zoneID>,<zoneName>,<instanceType>`
- `UNIT_DIED,...`（可用于结束判断，本期可选）

### 3.9 宠物/守护者归属

- 宠物 GUID 以 `Pet-` 开头（如 `Pet-0-7121-0-41356-165189-01001A5DD2`）
- 从以下事件学习「宠物 GUID → 主人 GUID」：
  - `SPELL_CAST_SUCCESS` 第 13 字段（宠物施法时为拥有者 GUID）
  - `SWING_DAMAGE` 第 10 字段（宠物近战时为拥有者 GUID）
  - `DAMAGE_SPLIT` 第 12/13 字段（分裂/链接伤害的宠物与主人）
  - `SPELL_SUMMON` 的 source 玩家与 dest 召唤物（用于树人、水元素等守护者）
- 受到伤害时，目标宠物/守护者的主人可直接从事件字段读取：
  - `SPELL_DAMAGE` / `SPELL_PERIODIC_DAMAGE` / `RANGE_DAMAGE` 第 13 字段
  - `SWING_DAMAGE_LANDED` 第 10 字段
- 未知主人的宠物：本期忽略，不单独展示（避免误统计路人宠物）

### 3.10 编码注意

- 文件为 UTF-8；Windows 控制台输出需 `sys.stdout.reconfigure(encoding='utf-8', errors='replace')`
- `COMBATANT_INFO` 内部含未加引号的括号与逗号，标准 CSV 拆分会被打散；本期只取第 1 字段（玩家 GUID），不解析其余内容，因此不受影响

## 4. 架构

### 4.1 模块

```
wowlog/
├── __init__.py
├── __main__.py  # 支持 python -m wowlog
├── logtail.py   # 日志文件发现与增量读取
├── parser.py    # 原始行 → 类型化事件
├── model.py     # 数据结构定义
├── roster.py    # 区域状态与「自己人」名单判定
├── stats.py     # 伤害 / 施法 / 未命中聚合
├── session.py   # 战斗分段与生命周期
├── render.py    # 控制台输出
└── main.py      # 参数解析与主循环
```

职责边界：

- `logtail.py`：只负责「从哪里读、读到哪」，不解析内容
- `parser.py`：只负责「一行文本 → 事件对象」，不做统计
- `roster.py`：只负责「当前是副本还是野外、名单里有哪些 GUID」，不解析日志、不做统计
- `stats.py`：只负责「事件 → 聚合数据」，不关心名单来源与输出
- `session.py`：负责战斗开始/结束判定、驱动名单更新、stats 重置与报告输出
- `render.py`：只负责展示

### 4.2 数据流

```
日志文件
  → logtail（增量行）
  → parser（Event）
  → roster（更新区域与名单）
  → session（判定所属战斗）
  → stats（累加）
  → render（实时面板 / 结束报告）
```

### 4.3 运行模式

- `python -m wowlog --replay <日志文件>`：离线回放，输出事件计数与统计校验信息
- `python -m wowlog`：实时模式，默认读取日志目录下最新文件
- 可选参数：`--logdir`、`--silence-seconds`、`--refresh-interval`、`--player "<日志显示名>"`
- 配置文件 `config.json`（与程序同目录，可选）：
  - `player_name`：野外模式识别本人用，值为日志中的完整显示名（如 `马-桂芸-PvP-CN`）
  - `logdir`、`silence_seconds`、`refresh_interval`：对应命令行参数的默认值
  - 命令行参数优先于配置文件

## 5. 数据模型

### 5.1 事件类型

```python
@dataclass
class DamageEvent:
    timestamp: float
    source_guid: str
    source_name: str
    source_owner_guid: str | None   # 宠物/守护者时有主人
    spell_id: int
    spell_name: str
    amount: int
    is_crit: bool
    is_periodic: bool
    is_ranged: bool
    is_swing: bool
    target_guid: str
    target_owner_guid: str | None   # 用于判断「自己人受到伤害」
    school: int

@dataclass
class CastEvent:
    timestamp: float
    source_guid: str
    source_name: str
    spell_id: int
    spell_name: str
    owner_guid: str | None

@dataclass
class MissEvent:
    timestamp: float
    source_guid: str
    source_name: str
    spell_id: int
    spell_name: str
    miss_type: str
    target_guid: str

@dataclass
class EncounterEvent:
    kind: str          # "start" | "end"
    encounter_id: int
    name: str
    duration_ms: int | None
    timestamp: float

@dataclass
class CombatantEvent:
    timestamp: float
    guid: str

@dataclass
class ZoneEvent:
    timestamp: float
    zone_id: int
    zone_name: str
    zone_type: int     # 1 = 副本/团本实例，0 = 野外
```

### 5.2 统计结构（字段对齐 Details!）

```python
class SpellStat:
    spell_id: int
    spell_name: str
    total: int          # 总伤害
    hits: int           # 命中次数（counter）
    casts: int          # 施法次数（successful_casted）
    crits: int          # 暴击次数（c_amt）
    crit_total: int     # 暴击总伤害（c_total）
    max_hit: int
    min_hit: int
    misses: dict[str, int]   # {"MISS": n, "DODGE": n, ...}

class ActorStat:
    guid: str
    name: str
    owner_guid: str | None   # 宠物时指向主人
    total: int
    spells: dict[int, SpellStat]

class SessionStat:
    start_time: float
    end_time: float | None
    actors: dict[str, ActorStat]   # key 为实际归属者 GUID
```

### 5.3 派生指标

- 占比：`spell.total / actor.total`
- 平均伤害：`total / hits`
- 暴击率：`crits / hits`
- DPS：`total / 战斗时长`
- 排行占比：`actor.total / session.total`

## 6. 统计范围与聚合规则

### 6.0 名单判定（自己人）

「自己人」= 本人 + 本人所在小队/团队成员 + 这些人的宠物/守护者。判定规则：

- **副本/团本内**（`ZONE_CHANGE` 的类型字段为 `1`，样本中黑石塔、黑石深渊均如此）：
  - 名单来自 `COMBATANT_INFO`：每次 `ENCOUNTER_START` 时，客户端会为团体内每名成员输出一条 `COMBATANT_INFO`，**包含本人**（样本实测：第一段副本 10 条 = 实际 10 人；第二段 5 条 = 实际 5 人）
  - 同一副本内新出现的 `COMBATANT_INFO` 会并入当前名单，以支持中途换人/加入
  - 首次 `COMBATANT_INFO` 之前（进本后的第一波小怪）：名单暂取「本副本内所有造成或受到伤害的玩家」；该私服副本为队伍独占，样本中副本内没有路人
  - 区域切换/离开副本（`ZONE_CHANGE` 到非实例区域）时清空副本名单；再次进本重新收集
- **野外**：
  - 名单只有本人（含本人宠物/守护者）
  - 本人识别依靠配置文件 `player_name`（日志显示名，如 `马-桂芸-PvP-CN`）
  - 未配置时程序列出当前日志中出现过的玩家名并提示配置；野外不统计任何人的伤害，避免误把路人算进去
- **未知区域**（程序启动时日志里没有可用的 `ZONE_CHANGE`）：先按野外处理，直到出现 `ZONE_CHANGE` 或 `COMBATANT_INFO`
- 副本内对「名单成员 + 尚未确认的候选玩家」累加统计，渲染与战斗分段只使用名单内成员；名单后续扩大时（例如首次 `COMBATANT_INFO` 到达）之前已统计的队友数据不会丢失
- 野外只累加本人数据，不统计路人

### 6.1 伤害计入

- 计入事件：`SPELL_DAMAGE`、`SPELL_PERIODIC_DAMAGE`、`RANGE_DAMAGE`、`SWING_DAMAGE_LANDED`、`DAMAGE_SHIELD`
- 只计入名单内成员（或其宠物/守护者）作为 source 的事件；敌方 `Creature-` source 一律忽略
- `DAMAGE_SHIELD`（荆棘/惩罚光环等）属于输出，字段布局与伤害数值在里程碑 1 标定
- `DAMAGE_SPLIT` 是伤害在主人/宠物之间的转移，不重复计入输出
- 「受到伤害」只用于战斗分段，不计入输出统计；用于分段的受到伤害事件包括上述事件以及 `ENVIRONMENTAL_DAMAGE`
- `SWING_DAMAGE_LANDED` 使用合成技能 ID（如 6603）与名称「自动攻击」
- 伤害为 0 的事件：计入命中次数（与 Details 的 counter 语义一致），里程碑 1 用样本核对

### 6.2 施法次数

- 来自 `SPELL_CAST_SUCCESS`，只统计名单内成员（或其宠物），按 (归属者 GUID, spellID) 累加
- 自动射击（RANGE_DAMAGE）同样有施法事件，正常计数

### 6.3 未命中

- 来自 `SPELL_MISSED` / `SWING_MISSED`，只统计名单内成员（或其宠物），按 (归属者 GUID, spellID, missType) 计数
- `IMMUNE` / `REFLECT` / `EVADE` 单独归类展示，不并入 MISS

### 6.4 宠物合并

- 解析出宠物事件后，先查「宠物 → 主人」映射
- 命中主人时，将伤害/施法/未命中累加到主人名下，并在技能名后附加宠物名（如「撕咬（豹）」）
- 未命中主人时，作为独立 actor 展示，名称使用宠物名

### 6.5 战斗分段

- 判定依据只有「伤害」：名单内任一成员/宠物 **造成伤害** 或 **受到伤害**
- 开始：当前无战斗时，收到第一条满足上述条件的伤害事件
- 结束：名单内所有成员/宠物连续 `--silence-seconds`（默认 5 秒）没有造成或受到伤害
- 施法、治疗、光环、未命中等事件不延长战斗时间
- `ENCOUNTER_START` 只用于更新名单和给战斗命名，不改变起止时间
- `ENCOUNTER_END` 不立即结束战斗，仍按 5 秒静默规则
- 结束动作：计算战斗时长、打印完整报告、清空统计，进入待机
- 同一时刻只维护一场战斗

## 7. 控制台渲染

### 7.1 实时面板（战斗中）

每 `--refresh-interval`（默认 0.5 秒）原地重绘：

```
=== 对 审讯官格斯塔恩 战斗  00:42 ===
#  玩家              总伤害      DPS      占比
1  向恶势力-摇头      152,340    3,627    38.2%
2  江南天青色         120,118    2,860    30.1%
...
```

- 使用 ANSI 光标归位与清行实现原地刷新
- Windows 下通过 `os.system("")` 启用虚拟终端序列
- 副本/团本内显示名单内全体成员；野外只显示本人
- 无数据或未开启战斗记录时显示提示
- 野外未配置 `player_name` 时显示「请在 config.json 配置角色显示名」的提示

### 7.2 结束报告

战斗结束后打印一次完整报告：

```
===== 战斗结束：审讯官格斯塔恩（00:42）=====

【玩家排行】
#  玩家              总伤害      DPS      占比
...

【技能明细】
-- 向恶势力-摇头 --
技能            伤害     占比     施法  命中  暴击  暴击率  平均    最大    最小  未命中
奥术射击       45,230   29.7%    120   118   35    29.7%   383     890     210   MISS:2
自动射击       38,112   25.0%    200   196   41    20.9%   194     420     120   -
...

-- 江南天青色 --
...
```

- 数字使用千分位
- 百分比保留 1 位小数
- 未命中按类型以 `MISS:2 DODGE:1` 形式展示

## 8. 日志读取实现要点

### 8.1 文件发现

- 扫描 `--logdir` 下所有 `WoWCombatLog-*.txt`，按文件修改时间取最新
- 记录当前文件路径与读取偏移；若出现更新的文件，切换到新文件并从 0 开始读
- 若当前文件被截断（大小小于偏移），从 0 重新读
- **启动时先快速扫一遍当前文件**（只看 `ZONE_CHANGE`、`ENCOUNTER_START`、`COMBATANT_INFO`，其余行跳过），恢复「当前所在区域 + 副本名单」状态，再从文件末尾开始跟随；否则程序在副本内启动时会不知道自己是队友还是路人
- 扫描 50 MB 日志预计 1 秒左右，可接受；文件超过 200 MB 时只从最近一次 `ZONE_CHANGE` 前后开始扫描

### 8.2 增量读取

- 以二进制追加模式打开，循环读取新增内容
- 只处理以 `\n` 结尾的完整行，末尾半行保留到下次
- 按 UTF-8 解码，`errors="replace"`

### 8.3 实时延迟测量

- 记录每条事件的内嵌时间戳与本机收到时间
- 在 `--replay` 与实时模式分别统计延迟分布（中位数、最大）
- 若实时延迟中位数超过 5 秒，在界面提示

### 8.4 性能

- 单行解析使用 `str.split(",")` + 必要的引号处理；避免正则
- 实时模式每秒事件量小，无需特殊优化
- 回放模式要求 20 万行在数秒内完成

## 9. 校验与测试

### 9.1 里程碑 1 的字段标定

用样本日志写临时校验脚本（不进入产品代码），确认：

- `SPELL_PERIODIC_DAMAGE`、`RANGE_DAMAGE` 与 `SPELL_DAMAGE` 字段一致
- `DAMAGE_SHIELD` 的伤害字段与暴击字段位置
- `ENVIRONMENTAL_DAMAGE` 的 dest 字段与伤害字段位置（仅用于战斗分段）
- `SWING_MISSED` 的 missType 下标
- 「伤害字段」与「连续同目标血量差」一致率（目标 > 99%）
- 暴击标志与伤害倍率关系
- 过量伤害 / 吸收量字段是否存在

### 9.2 单元测试（unittest）

- `parser`：各事件类型的样本行 → 期望字段
- `roster`：区域切换、COMBATANT_INFO 合并、野外仅本人、未配置玩家名
- `stats`：构造事件序列 → 期望聚合结果
- `session`：伤害起止的 5 秒静默分段、施法不延长战斗
- `logtail`：增量读取、半行、文件切换、启动状态扫描

### 9.3 端到端校验

- 用 `WoWCombatLog-120126_222305.txt`（组队黑石塔）回放，校验：
  - 第一段副本名单 10 人、第二段 5 人，与对应 `COMBATANT_INFO` 完全一致
  - 副本战斗的伤害来源不包含路人（进本瞬间的野外伤害已通过成员推断排除）
  - 各玩家总伤害、技能次数与游戏内统计核对
- 用 `WoWCombatLog-112226_155341.txt`（野外 + 两段黑石深渊组队）回放，校验：
  - 野外模式下仅统计配置的本人（该文件不含 `马-桂芸-PvP-CN`，用文件内实际角色如 `米凯拉-之剑-PvP-CN` 验证）
  - 其他玩家不会进入野外排行；副本时段按 4 人小队统计
- 与游戏内战斗记录核对（用户在实际战斗中截图对比）

## 10. 里程碑

1. **解析与回放校验**：logtail + parser + 回放模式；输出事件计数、字段一致性报告
2. **名单与聚合**：ZONE_CHANGE/COMBATANT_INFO 名单状态 + stats + 玩家伤害排行；回放模式下验证副本名单
3. **技能明细与分段**：SpellStat 全字段 + 按新规则（伤害=起止依据）的战斗分段 + 结束报告
4. **实时模式**：tail 实时读取 + 启动状态扫描 + 原地刷新面板 + 延迟测量
5. **收尾**：宠物归属完善、野外本人配置、边界事件处理、文档

## 11. 风险与待定项

| 风险 | 应对 |
|------|------|
| `RANGE_DAMAGE` / `SPELL_PERIODIC_DAMAGE` 字段与 `SPELL_DAMAGE` 不同 | 里程碑 1 用样本验证并按需单独标定 |
| 过量伤害、格挡量、吸收量字段位置未知 | 里程碑 1 专项标定；本期展示可后置 |
| `SWING_MISSED` 布局与法术版本不同 | 里程碑 1 验证 |
| 私服日志格式与官方不同（已确认有额外 GUID/属性块字段） | 所有下标集中在 `parser.py` 一张映射表中，便于修正 |
| 玩家未开启 `/combatlog` | 界面提示；后续可评估用一行插件自动开启 |
| 客户端可能改变日志格式 | 版本号写入日志，解析失败时打印原始行便于排查 |
| 副本首波小怪早于首次 `COMBATANT_INFO` | 暂按「本副本内所有玩家」统计；样本副本中无路人，误差可忽略 |
| 私服副本可能同图存在其他队伍 | 以 `COMBATANT_INFO` 名单为准合并；首波小怪阶段可能混入极少量路人伤害 |
| 野外未配置 `player_name` | 程序提示配置并暂不统计他人；不猜角色名 |
| 副本中途换人/离队 | 每次 `ENCOUNTER_START` 合并新 `COMBATANT_INFO` 成员；已累加数据保留 |

## 12. 后续 UI 扩展预留（本期不实现）

后续需要在游戏画面上叠加一个可缩小的浮动窗口，架构上已预留，本期实现时遵守以下约束：

### 12.1 分层约束

- `parser` / `stats` / `session` 不得依赖任何输出方式（不 print、不依赖 `render.py`）
- `session` 对外提供只读快照：`snapshot() -> SessionStat`（或等价的深拷贝/只读视图），供任意 renderer 消费
- 控制台 `render.py` 只是其中一个 renderer；后续新增 `ui/` 模块实现浮动窗 renderer，二者可并存（命令行 + UI 同时运行）
- 刷新方式由 renderer 自己决定（控制台 0.5 秒重绘；UI 可用 Qt 定时器），核心逻辑提供同样的快照接口

### 12.2 UI 技术选型建议

- 推荐 PySide6（Qt）：无边框窗口、置顶、半透明、缩放、鼠标穿透（`WindowTransparentForInput` / Win32 `WS_EX_TRANSPARENT`）都有现成支持
- 这会引入第三方依赖，与「本期仅标准库」不冲突：本期不装，UI 阶段再引入
- 备选 tkinter（标准库）：可做置顶无边框窗口，但半透明、DPI、鼠标穿透、绘制效果较弱
- UI 阶段需要处理：始终置顶 `WS_EX_TOPMOST`、不抢游戏焦点（`WS_EX_NOACTIVATE`）、可拖拽、可缩小为标题条、记住窗口位置

### 12.3 游戏侧前提

- 魔兽世界必须运行在「窗口化」或「窗口化（全屏）」模式；独占全屏下任何置顶窗口都无法覆盖游戏画面
- 这是客户端显示模式限制，与程序实现无关，需要在使用说明中写明

### 12.4 本期需要做到的

- 所有解析、聚合代码不打印内容到 stdout（日志调试输出除外）
- `SessionStat` 及子结构可安全被 UI 线程定时读取（核心在单线程内更新，UI 只读快照；如后续跨线程，用队列传递事件或加锁）

