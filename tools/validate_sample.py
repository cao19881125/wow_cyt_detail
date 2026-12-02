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
