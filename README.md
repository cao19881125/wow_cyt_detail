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

## 网页回放分析

```bash
python -m wowlog --web
```

- 启动后点击页面顶部的「选择日志文件」，选中战斗日志后自动开始解析。
- 解析完成后报告显示在页面上；之后仍可再次点击该按钮切换其他日志，新报告会替换当前报告。
- 启动时不再需要指定日志路径。

也可以直接在启动时指定日志路径（仍然支持）：

```bash
python -m wowlog --web "D:\game\World of Warcraft\_forever_\Logs\WoWCombatLog-xxxx.txt"
```

- 启动时带路径：程序先解析整份日志，再启动本地网页服务。
- 默认自动打开浏览器，可用 `--no-browser` 关闭；按 `Ctrl+C` 停止服务。
- 页面提供「全部战斗」「所有BOSS」「单场BOSS」三个范围。
- 只统计副本内的 BOSS 和小怪，野外战斗不进入网页报告。
- 点击玩家可查看逐技能明细。
- 服务只监听 `127.0.0.1`，不对外网开放。
- 页面选择的日志只在本机上传，不会保存日志，解析完成后立即删除临时文件；单个文件上限 512 MB。

`--player` 只用于野外识别本人，网页报告只统计副本，通常不需要。

可选参数（`--port`、`--no-browser` 行为不变）：

```bash
python -m wowlog --web --port 9000 --no-browser
```

## 参数

| 参数 | 说明 |
|------|------|
| `--logdir` | 日志目录，默认 `D:\game\World of Warcraft\_forever_\Logs` |
| `--player` | 野外识别本人用的日志显示名 |
| `--silence-seconds` | 战斗结束静默秒数，默认 5 |
| `--refresh-interval` | 实时面板刷新间隔，默认 0.5 秒 |
| `--replay` | 离线回放指定日志文件 |
| `--web` | 启动网页报告；可选指定日志路径，省略则在网页中选择日志文件 |
| `--port` | 网页服务端口，默认 8765 |
| `--no-browser` | 启动网页服务时不自动打开浏览器 |

## 战斗分段规则

- 开始：名单内任一成员/宠物造成或受到伤害
- 结束：名单内所有成员/宠物连续 5 秒没有造成或受到伤害
- 施法、治疗、光环不延长战斗
- 网页报告中的 BOSS 战使用 `ENCOUNTER_START` / `ENCOUNTER_END` 作为边界；小怪战仍使用 5 秒静默规则。

## 说明

- 副本名单来自首领战开始时的 `COMBATANT_INFO`；进本后第一波小怪按「副本内所有玩家」识别
- 野外没有名单事件，所以只统计配置的本人
- 宠物伤害会合并到主人名下
