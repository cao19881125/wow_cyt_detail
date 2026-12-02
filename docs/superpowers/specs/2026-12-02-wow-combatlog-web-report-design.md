# 战斗日志网页回放分析 — 设计文档

日期：2026-12-02
状态：设计已确认，待实现

## 1. 目标

在现有命令行伤害统计程序之上，增加一个本地网页报告，用于**离线回放分析**一份 WoW 战斗日志。界面参考 Warcraft Logs 的 Damage Done 页面：

- 按玩家汇总伤害排名，显示伤害、占比、DPS。
- 点击玩家查看该玩家的逐技能统计。
- 支持三个统计范围：全部副本战斗、所有 BOSS 战、单场 BOSS 战。
- 不包含野外战斗。
- 实时统计和游戏内悬浮窗不在本次范围内，后续单独实现。

## 2. 非目标

- 不做实时刷新、WebSocket 或日志跟随。
- 不做伤害承受、治疗、增益/减益覆盖率、战斗日志上传等 WCL 其他模块。
- 不做账号、远程访问、权限管理。服务只监听 `127.0.0.1`。
- 不引入第三方 Python 包、Node.js、前端构建工具或 CDN 资源。
- 不实现 Parse%、Active%、Uptime% 列。

## 3. 用户使用方式

```bash
python -m wowlog --web "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-120126_222305.txt"
```

可选参数：

- `--player "角色名-服务器名"`：沿用现有野外本人识别配置；网页报告只用它辅助副本成员识别。
- `--port 8765`：本地服务端口，默认 `8765`。
- `--no-browser`：启动服务但不自动打开浏览器。

行为：

1. 校验日志文件存在。
2. 完整解析日志，构建报告。
3. 启动 HTTP 服务，绑定 `127.0.0.1`。
4. 打印 `报告已生成：http://127.0.0.1:8765/`。
5. 自动打开默认浏览器。
6. 按 `Ctrl+C` 停止服务。

解析期间打印 `正在解析日志...`。日志中没有副本战斗时，网页显示空状态，不报错。

## 4. 战斗划分

只分析副本内战斗。野外战斗不进入报告。

### 4.1 BOSS 战

以日志事件为边界：

- `ENCOUNTER_START`：开始一场 BOSS 战，开始时间为该事件时间，名称为事件中的 BOSS 名。
- `ENCOUNTER_END`：结束当前 BOSS 战，结束时间为该事件时间。

BOSS 战进行中，5 秒无伤害规则**不生效**，避免转阶段、跑位、剧情导致战斗被切分。

以下情况作为兜底结束当前 BOSS 战：

- 收到下一场 `ENCOUNTER_START`（上一场缺少 `ENCOUNTER_END`）。
- 收到 `ZONE_CHANGE` 离开副本。
- 日志文件结束。

兜底结束时，如果缺少 `ENCOUNTER_END`，用最后一次伤害时间作为结束时间；如果整场没有任何伤害，则丢弃。

### 4.2 小怪战

使用现有规则：

- 副本内任意成员或其宠物造成伤害、或成员受到伤害时开始。
- 范围内最后一场伤害之后 5 秒无伤害时结束。
- 战斗时长 = 第一次伤害到最后一次伤害。
- 如果小怪战进行中遇到 `ENCOUNTER_START`，先结束小怪战，再开始 BOSS 战。

### 4.3 其他规则

- 战斗开始时不在副本内，则整场丢弃。
- 战斗内没有造成任何伤害（`total == 0`）时丢弃。
- 施法、未命中事件不开始战斗，也不延长小怪战；它们在战斗开始后计入对应技能。
- 成员识别、宠物归属、名字学习继续使用现有 `Roster` 与 `Session` 逻辑。

## 5. 统计范围

报告提供三个范围：

| ID | 显示名 | 内容 |
|---|---|---|
| `all` | 全部战斗 | 日志中所有副本战斗，含 BOSS 与小怪 |
| `boss` | 所有BOSS | 所有 BOSS 战汇总，跨多次副本行程也合并 |
| `fight:<n>` | 单场BOSS | 第 `n` 场 BOSS 战，`n` 从 1 开始，按时间顺序 |

单场 BOSS 下拉项显示：

- 唯一 BOSS 名：`烈焰卫士艾博希尔（00:46）`
- 同名 BOSS 重复出现：`达基萨斯将军（第 2 次，00:50）`
- 日志跨多个副本时加副本名前缀：`黑石塔 · 达基萨斯将军（第 2 次，00:50）`

小怪战不可单独选择，只计入 `all`。

## 6. 统计口径

### 6.1 玩家汇总

- 玩家与自己的宠物合并为同一行。
- 宠物技能显示为 `技能名（宠物名）`，与现有控制台一致。
- 玩家总伤害 = 范围内该玩家所有伤害事件之和。
- 玩家占比 = 玩家总伤害 / 范围内所有玩家总伤害。
- 玩家 DPS = 玩家总伤害 / 范围内战斗时长之和。
- 战斗时长：
  - BOSS 战：`ENCOUNTER_END` 时间 - `ENCOUNTER_START` 时间。
  - 小怪战：最后一次伤害时间 - 第一次伤害时间。
  - 汇总范围：各场战斗时长相加。
- 只显示有伤害或有技能记录的角色；零伤害且无技能记录的角色不出现。

### 6.2 技能明细

| 列 | 计算方式 |
|---|---|
| 技能 | 技能名；宠物技能带 `（宠物名）` 后缀 |
| 伤害 | 该技能总伤害 |
| 占比 | 该技能伤害 / 该玩家总伤害 |
| Casts | `SPELL_CAST_SUCCESS` 次数（含宠物） |
| Avg Cast | 技能伤害 / Casts；Casts 为 0 显示 `-` |
| Hits | 造成伤害的次数（含暴击、普通命中） |
| Avg Hit | 技能伤害 / Hits；Hits 为 0 显示 `-` |
| Crit % | 暴击次数 / Hits × 100；Hits 为 0 显示 `-` |
| DPS | 技能伤害 / 范围总时长 |

技能按伤害降序。未命中类型保留在数据层，但本版不展示。

### 6.3 数字格式

前端统一格式化：

- 伤害：`亿` / `百万` / `万` / `千`，保留适当小数；鼠标悬停显示精确整数。
- DPS：一位小数。
- 占比、Crit %：两位小数。
- 时长：`mm:ss`；超过一小时为 `h:mm:ss`。

## 7. 页面设计

### 7.1 整体风格

- 深色 WCL 风格：深灰背景、深色表格行、紫色/多色伤害条。
- 无外部字体、图片或 CDN。
- 主内容最大宽度约 1200px；窄屏表格允许横向滚动。
- 中文界面。

### 7.2 顶部栏

- 标题：`战斗日志伤害分析`
- 副标题：日志文件名。
- 范围切换：
  - `全部战斗` 按钮
  - `所有BOSS` 按钮
  - `单场BOSS` 下拉框
- 当前范围高亮。

### 7.3 排名页

摘要卡片：

- 总伤害
- 总时长
- 参战人数

排名表列：

| # | 玩家 | 伤害 | 占比 | DPS |
|---|---|---|---|---|

- 玩家列带颜色标识。
- 伤害列内显示进度条，条宽按当前范围最高伤害归一化。
- 行可点击，进入玩家技能明细。
- 表格按伤害降序。

### 7.4 玩家技能明细页

- 顶部返回按钮 `← 返回排名`。
- 玩家名、总伤害、占比、DPS。
- 技能表列：

| 技能 | 伤害 | 占比 | Casts | Avg Cast | Hits | Avg Hit | Crit % | DPS |
|---|---|---|---|---|---|---|---|---|

- 表格底部显示合计行。
- 切换范围或点击返回时回到排名页。

### 7.5 状态处理

- 加载中：显示 `加载中...`。
- 接口失败：显示 `加载失败：<原因>`，保留范围切换可用。
- 无副本战斗：显示 `未找到副本战斗`。
- 点击不存在的玩家：显示错误并返回排名页。

## 8. 数据模型

新增 `wowlog/report.py`。

```python
@dataclass
class Fight:
    fight_id: int | None        # 仅 BOSS 战有，1 开始
    kind: str                   # "boss" | "trash"
    name: str                   # BOSS 名或 "小怪战斗"
    zone_name: str
    start_time: float
    end_time: float
    stat: SessionStat

    @property
    def duration(self) -> float:
        return max(self.end_time - self.start_time, 0.001)

@dataclass
class Report:
    file_name: str
    fights: list[Fight]         # 全部副本战斗，按时间顺序
    boss_fights: list[Fight]    # BOSS 战子集

    def scope_options(self) -> list[dict]: ...
    def summary(self, scope_id: str) -> Summary: ...
    def detail(self, scope_id: str, player_guid: str) -> PlayerDetail: ...
```

汇总对象：

```python
@dataclass
class PlayerSummary:
    guid: str
    name: str
    total: int
    share: float      # 0..1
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
    share: float      # 占该玩家总伤害，0..1
    casts: int
    avg_cast: float | None
    hits: int
    avg_hit: float | None
    crit_pct: float | None   # 0..100
    dps: float

@dataclass
class PlayerDetail:
    player: PlayerSummary
    duration: float
    spells: list[SpellRow]
```

## 9. HTTP 接口

所有接口只监听本机，返回 UTF-8 JSON。

### 9.1 `GET /api/report`

```json
{
  "file": "WoWCombatLog-120126_222305.txt",
  "fight_count": 42,
  "boss_count": 15,
  "scopes": [
    {"id": "all", "label": "全部战斗", "kind": "all"},
    {"id": "boss", "label": "所有BOSS", "kind": "boss"},
    {"id": "fight:1", "label": "烈焰卫士艾博希尔（00:46）", "kind": "fight"}
  ]
}
```

### 9.2 `GET /api/summary?scope=<id>`

```json
{
  "scope_id": "boss",
  "scope_label": "所有BOSS",
  "duration": 1234.5,
  "total": 1234567,
  "players": [
    {
      "guid": "Player-6746-0835DEE1",
      "name": "米凯拉之剑",
      "total": 1361914,
      "share": 0.163,
      "dps": 562.1
    }
  ]
}
```

### 9.3 `GET /api/detail?scope=<id>&player=<guid>`

```json
{
  "player": {
    "guid": "Player-6746-0835DEE1",
    "name": "米凯拉之剑",
    "total": 1361914,
    "share": 0.163,
    "dps": 562.1
  },
  "duration": 1234.5,
  "spells": [
    {
      "spell_id": 34914,
      "name": "吸血鬼之触",
      "total": 475368,
      "share": 0.349,
      "casts": 308,
      "avg_cast": 1543.4,
      "hits": 1718,
      "avg_hit": 276.7,
      "crit_pct": 9.7,
      "dps": 385.1
    }
  ]
}
```

错误响应：

- 未知范围：HTTP 400，`{"error": "未知统计范围：..."}`
- 玩家不存在：HTTP 404，`{"error": "该范围内找不到玩家：..."}`
- 路径不存在：HTTP 404。

### 9.4 静态资源

- `GET /` → `index.html`
- `GET /app.js` → `app.js`
- `GET /style.css` → `style.css`

只映射这三个固定文件，不接受任意文件路径参数，避免目录穿越。

## 10. 代码结构

| 文件 | 职责 |
|---|---|
| `wowlog/report.py` | `ReportBuilder`、`Report`、战斗划分、汇总、玩家明细、范围标签 |
| `wowlog/session.py` | 增加显式 BOSS 战开始/结束能力；BOSS 战期间禁用 5 秒超时 |
| `wowlog/web_server.py` | `ThreadingHTTPServer`、路由、JSON 序列化、静态文件 |
| `wowlog/web/index.html` | 页面骨架 |
| `wowlog/web/style.css` | 深色表格样式 |
| `wowlog/web/app.js` | 请求接口、渲染排名与技能明细、范围切换、数字格式化 |
| `wowlog/main.py` | 新增 `--web`、`--port`、`--no-browser` |
| `tests/test_report.py` | 战斗划分、汇总、明细、范围标签测试 |
| `tests/test_web.py` | 接口与静态资源测试 |
| `README.md` | 网页回放用法 |

## 11. 解析流程

伪代码：

```python
roster = Roster(config.player_name)
builder = ReportBuilder(roster, config.silence_seconds)
last_timestamp = 0.0

for line in file:
    event = parse_line(line)
    if event is None:
        continue
    builder.check_timeout(event.timestamp)
    roster.update(event)
    builder.handle(event)
    last_timestamp = event.timestamp

builder.finish(last_timestamp)
report = builder.build(file_name)
```

`ReportBuilder` 内部：

- 当前没有战斗时，伤害事件交给新的小怪 `Session`，按现有规则自动开始。
- `ENCOUNTER_START`：结束当前小怪战（若有），新建 `Session` 并调用 `start_encounter(name, timestamp)`。
- `ENCOUNTER_END`：调用 `finish_encounter(timestamp)`，追加战斗。
- `ZONE_CHANGE`、下一场 `ENCOUNTER_START`、`finish()`：兜底结束当前战斗。
- `check_timeout(now)`：仅对非 BOSS 战调用 `Session.check_timeout(now)`。

BOSS 战期间 `Session.check_timeout` 返回 `None`，不会因空档结束。

## 12. 错误处理

- 日志文件不存在：退出码 2，中文错误信息。
- 日志无法读取：退出码 2，中文错误信息。
- 端口被占用：退出码 2，提示更换 `--port`。
- 端口不在 1–65535：退出码 2。
- `--web` 与 `--replay` 同时使用：退出码 2。
- 解析过程中无法识别的事件行：跳过，不中断。
- 单场 BOSS 没有任何伤害：不加入范围列表。
- 前端接口错误：页面显示错误，不白屏。

## 13. 测试计划

### 13.1 `tests/test_report.py`

使用合成事件构造 `Roster` 与 `ReportBuilder`：

1. BOSS 战中两次伤害间隔 7 秒，仍为一场战斗。
2. 小怪战两次伤害间隔 7 秒，切分为两场。
3. 野外伤害不产生战斗。
4. 两场 BOSS 战汇总：总伤害、总时长、玩家 DPS、技能合并正确。
5. 同名 BOSS 第二次出现时标签带“第 2 次”。
6. 宠物伤害合并到主人，技能名带宠物后缀。
7. 零伤害 BOSS 战被丢弃。
8. 单场范围只包含对应的 BOSS 战。
9. 玩家技能明细的 Casts / Avg Cast / Hits / Avg Hit / Crit% / DPS 计算正确。
10. 范围内不存在的玩家抛出可识别错误。

### 13.2 `tests/test_web.py`

用合成报告启动端口为 0 的测试服务器，通过 `urllib` 请求：

1. `/api/report` 返回范围列表。
2. `/api/summary?scope=boss` 返回正确的玩家排名。
3. `/api/detail?scope=boss&player=...` 返回技能明细。
4. 未知范围返回 400。
5. 不存在的玩家返回 404。
6. `/`、`/app.js`、`/style.css` 返回 200 和正确 Content-Type。
7. 未知路径返回 404。

### 13.3 真实日志验证

用现有 46 MB 黑石塔日志：

```bash
python -m wowlog --web "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-120126_222305.txt" --player "米凯拉-之剑-PvP-CN" --no-browser
```

通过接口或页面核对：

- 两场达基萨斯将军分别可见，时间分别约 00:46、00:50。
- 单场 BOSS 总伤害与当前控制台回放结果一致；若因 BOSS 边界改为 `ENCOUNTER_START/END` 产生少量差异，记录并解释。
- 米凯拉技能明细的伤害、Casts、Hits、Crit% 与现有聚合结果一致。
- 野外战斗不出现在任何范围中。

## 14. 验证命令

```bash
python -m pytest -q
python -m wowlog --web "<日志路径>" --no-browser --port 8765
curl "http://127.0.0.1:8765/api/report"
curl "http://127.0.0.1:8765/api/summary?scope=boss"
```

浏览器手动检查：

- 全部 / 所有BOSS / 单场BOSS 切换正常。
- 排名点击玩家进入明细，返回正常。
- 伤害条、数字格式、中文显示正常。
- 窄窗口表格可横向滚动。
