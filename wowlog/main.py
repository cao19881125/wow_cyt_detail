from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .logtail import LogTail
from .parser import parse_line
from .render import LiveRenderer, render_live, render_report
from .report import build_report
from .roster import Roster
from .session import Session
from .stats import SessionStat
from .web_server import serve

if TYPE_CHECKING:
    from .report import Report

DEFAULT_LOGDIR = r"D:\game\World of Warcraft\_forever_\Logs"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"
HISTORY_PATH = Path(__file__).resolve().parent.parent / "history.db"


@dataclass
class Config:
    logdir: str = DEFAULT_LOGDIR
    player_name: str | None = None
    silence_seconds: float = 5.0
    refresh_interval: float = 0.5


def _positive_number(data: dict, key: str, default: float) -> float:
    raw = data.get(key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(f"配置项 {key} 必须是数字：{raw!r}") from error
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"配置项 {key} 必须大于 0：{value}")
    return value


def load_config(path: Path) -> Config:
    config = Config()
    if not path.exists():
        return config

    try:
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text)
    except OSError as error:
        raise ValueError(f"无法读取配置文件：{path}（{error}）") from error
    except UnicodeDecodeError as error:
        raise ValueError(f"配置文件编码错误：{path}（{error}）") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"配置文件格式错误：{path}（{error}）") from error

    if not isinstance(data, dict):
        raise ValueError(f"配置文件内容必须是 JSON 对象：{path}")

    logdir = data.get("logdir", config.logdir)
    if not isinstance(logdir, str) or not logdir.strip():
        raise ValueError(f"配置项 logdir 必须是非空字符串：{logdir!r}")
    config.logdir = logdir.strip()

    player_name = data.get("player_name", config.player_name)
    if player_name is not None and not isinstance(player_name, str):
        raise ValueError(f"配置项 player_name 必须是字符串或 null：{player_name!r}")
    config.player_name = player_name

    config.silence_seconds = _positive_number(
        data, "silence_seconds", config.silence_seconds
    )
    config.refresh_interval = _positive_number(
        data, "refresh_interval", config.refresh_interval
    )
    return config


def _print_report(report: SessionStat) -> None:
    print("\n".join(render_report(report)))
    print()


def run_replay(path: str, config: Config) -> None:
    roster = Roster(config.player_name)
    session = Session(roster, config.silence_seconds)
    counts: Counter = Counter()
    last_timestamp = 0.0

    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            event = parse_line(line)
            if event is None:
                continue
            counts[type(event).__name__] += 1
            report = session.check_timeout(event.timestamp)
            if report is not None:
                _print_report(report)
            roster.update(event)
            session.handle(event)
            last_timestamp = event.timestamp

    if session.active:
        # Session.end 以最后一次伤害时间作为结束时间，无需额外加上静默时长。
        _print_report(session.end(last_timestamp))

    print("事件统计：")
    for name, count in sorted(counts.items()):
        print(f"  {name}: {count}")


def run_web(
    path: str | None,
    config: Config,
    port: int = 8765,
    open_browser: bool = True,
) -> int:
    def loader(log_path: str, file_name: str) -> Report:
        roster = Roster(config.player_name)
        return build_report(
            log_path, roster, config.silence_seconds, file_name=file_name
        )

    report: Report | None = None
    if path is not None:
        print("正在解析日志...", flush=True)
        try:
            report = loader(path, path)
        except OSError as error:
            print(f"无法读取日志文件：{path}（{error}）", file=sys.stderr)
            return 2
    else:
        print("请在网页中选择日志文件", flush=True)
    return serve(
        report,
        port=port,
        open_browser=open_browser,
        loader=loader,
        history_path=HISTORY_PATH,
    )


def _emit_report(renderer: LiveRenderer, report: SessionStat) -> None:
    renderer.clear()
    print("\n".join(render_report(report)))
    print()


def _log_clock(last_event_ts: float, last_event_wall: float, now: float) -> float:
    if not last_event_wall:
        return 0.0
    return last_event_ts + max(0.0, now - last_event_wall)


def run_live(config: Config) -> int:
    if not Path(config.logdir).is_dir():
        print(f"日志目录不存在：{config.logdir}", file=sys.stderr)
        return 2

    roster = Roster(config.player_name)
    session = Session(roster, config.silence_seconds)
    tail = LogTail(config.logdir)
    renderer = LiveRenderer()

    try:
        print("正在扫描历史日志...", flush=True)
        for line in tail.scan_existing():
            event = parse_line(line)
            if event is not None:
                roster.update(event)

        if tail.path is None:
            print("未找到 WoWCombatLog-*.txt，将等待新文件", flush=True)
        elif not roster.in_instance and not config.player_name:
            print('请在 config.json 配置 player_name，例如："角色名-服务器名"', flush=True)
        else:
            print("已启动，等待战斗...", flush=True)

        last_draw = 0.0
        last_event_ts = 0.0
        last_event_wall = 0.0
        while True:
            for line in tail.read_new_lines():
                event = parse_line(line)
                if event is None:
                    continue
                report = session.check_timeout(event.timestamp)
                if report is not None:
                    _emit_report(renderer, report)
                    last_draw = 0.0
                roster.update(event)
                session.handle(event)
                last_event_ts = event.timestamp
                last_event_wall = time.time()

            now = time.time()
            # 用「最后一次日志事件时间 + 之后流逝的真实时间」推进日志时钟，
            # 避免日志写入落后于墙钟时把战斗提前判定为结束。
            log_now = _log_clock(last_event_ts, last_event_wall, now)
            report = session.check_timeout(log_now)
            if report is not None:
                _emit_report(renderer, report)
                last_draw = 0.0

            if session.active and now - last_draw >= config.refresh_interval:
                renderer.draw(render_live(session.preview()))
                last_draw = now

            time.sleep(0.1)
    except KeyboardInterrupt:
        if session.active:
            _emit_report(renderer, session.end(time.time()))
        return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="wowlog", description="WoW 战斗日志伤害统计")
    parser.add_argument("--replay", help="离线回放指定日志文件")
    parser.add_argument("--logdir", help="日志目录")
    parser.add_argument("--silence-seconds", type=float, dest="silence_seconds")
    parser.add_argument("--refresh-interval", type=float, dest="refresh_interval")
    parser.add_argument("--player", help="野外识别本人用的日志显示名")
    parser.add_argument(
        "--web",
        nargs="?",
        const="",
        metavar="LOGFILE",
        help="启动网页报告；可选指定日志路径，省略则在网页中选择日志文件",
    )
    parser.add_argument("--port", type=int, default=8765, help="网页服务端口，默认 8765")
    parser.add_argument(
        "--no-browser", action="store_true", help="启动网页服务时不自动打开浏览器"
    )
    args = parser.parse_args(argv)

    try:
        config = load_config(CONFIG_PATH)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2

    if args.logdir is not None:
        if not args.logdir.strip():
            print("--logdir 不能为空", file=sys.stderr)
            return 2
        config.logdir = args.logdir.strip()
    if args.silence_seconds is not None:
        config.silence_seconds = args.silence_seconds
    if args.refresh_interval is not None:
        config.refresh_interval = args.refresh_interval
    if args.player:
        config.player_name = args.player

    if not math.isfinite(config.silence_seconds) or config.silence_seconds <= 0:
        print("--silence-seconds 必须是大于 0 的有限数字", file=sys.stderr)
        return 2
    if not math.isfinite(config.refresh_interval):
        print("--refresh-interval 必须是有限数字", file=sys.stderr)
        return 2

    if args.replay and args.web is not None:
        print("--replay 和 --web 不能同时使用", file=sys.stderr)
        return 2

    if args.web is not None:
        if args.web and not Path(args.web).is_file():
            print(f"找不到日志文件：{args.web}", file=sys.stderr)
            return 2
        if not 1 <= args.port <= 65535:
            print("--port 必须在 1 到 65535 之间", file=sys.stderr)
            return 2
        return run_web(args.web or None, config, args.port, not args.no_browser)

    if args.replay:
        if not Path(args.replay).is_file():
            print(f"找不到日志文件：{args.replay}", file=sys.stderr)
            return 2
        run_replay(args.replay, config)
        return 0

    if config.refresh_interval <= 0:
        print("--refresh-interval 必须大于 0", file=sys.stderr)
        return 2

    return run_live(config)
