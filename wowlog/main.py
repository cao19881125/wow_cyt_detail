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
