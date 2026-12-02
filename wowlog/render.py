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


def truncate(text: str, width: int) -> str:
    if display_width(text) <= width:
        return text
    out = []
    used = 0
    for char in text:
        char_width = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if used + char_width > width - 1:
            break
        out.append(char)
        used += char_width
    return "".join(out) + "…"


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
        dps = actor.total / max(stat.duration, 1.0)
        share = actor.total / stat.total * 100 if stat.total else 0
        rows.append(
            f"{pad(str(index), 3)} {pad(truncate(actor.name, 24), 24)} "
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
                f"{pad(truncate(spell.spell_name, 24), 24)} {pad(format_number(spell.total), 10, 'right')} "
                f"{pad(f'{share:.1f}%', 7, 'right')} {pad(str(spell.casts), 5, 'right')} "
                f"{pad(str(hits), 5, 'right')} {pad(str(spell.crits), 5, 'right')} "
                f"{pad(f'{crit_rate:.1f}%', 7, 'right')} {pad(format_number(int(average)), 8, 'right')} "
                f"{pad(format_number(spell.max_hit), 8, 'right')} "
                f"{pad(format_number(minimum), 8, 'right')}  {pad(misses, 6)}"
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
