from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .report import Fight, Report
from .stats import ActorStat, SessionStat, SpellStat

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
)
"""


def _serialize_spell(spell: SpellStat) -> dict:
    return {
        "spell_id": spell.spell_id,
        "spell_name": spell.spell_name,
        "total": spell.total,
        "hits": spell.hits,
        "casts": spell.casts,
        "crits": spell.crits,
        "crit_total": spell.crit_total,
        "max_hit": spell.max_hit,
        "min_hit": spell.min_hit,
        "normal_total": spell.normal_total,
        "normal_hits": spell.normal_hits,
        "normal_max_hit": spell.normal_max_hit,
        "normal_min_hit": spell.normal_min_hit,
        "crit_hits": spell.crit_hits,
        "crit_max_hit": spell.crit_max_hit,
        "crit_min_hit": spell.crit_min_hit,
        "misses": dict(spell.misses),
    }


def _serialize_actor(actor: ActorStat) -> dict:
    return {
        "guid": actor.guid,
        "name": actor.name,
        "total": actor.total,
        "class_name": actor.class_name,
        "spells": [
            [spell_id, spell_name, _serialize_spell(spell)]
            for (spell_id, spell_name), spell in actor.spells.items()
        ],
    }


def _serialize_session(stat: SessionStat) -> dict:
    return {
        "name": stat.name,
        "start_time": stat.start_time,
        "end_time": stat.end_time,
        "total": stat.total,
        "actors": [_serialize_actor(actor) for actor in stat.actors],
    }


def _serialize_fight(fight: Fight) -> dict:
    return {
        "fight_id": fight.fight_id,
        "kind": fight.kind,
        "name": fight.name,
        "zone_name": fight.zone_name,
        "start_time": fight.start_time,
        "end_time": fight.end_time,
        "stat": _serialize_session(fight.stat),
    }


def _serialize_report(report: Report) -> dict:
    return {
        "version": 1,
        "file_name": report.file_name,
        "player_classes": report.player_classes,
        "fights": [_serialize_fight(fight) for fight in report.fights],
    }


def _deserialize_spell(data: dict) -> SpellStat:
    return SpellStat(
        spell_id=int(data["spell_id"]),
        spell_name=data["spell_name"],
        total=int(data.get("total", 0)),
        hits=int(data.get("hits", 0)),
        casts=int(data.get("casts", 0)),
        crits=int(data.get("crits", 0)),
        crit_total=int(data.get("crit_total", 0)),
        max_hit=int(data.get("max_hit", 0)),
        min_hit=data.get("min_hit"),
        normal_total=int(data.get("normal_total", 0)),
        normal_hits=int(data.get("normal_hits", 0)),
        normal_max_hit=int(data.get("normal_max_hit", 0)),
        normal_min_hit=data.get("normal_min_hit"),
        crit_hits=int(data.get("crit_hits", 0)),
        crit_max_hit=int(data.get("crit_max_hit", 0)),
        crit_min_hit=data.get("crit_min_hit"),
        misses=Counter(data.get("misses", {})),
    )


def _deserialize_actor(data: dict) -> ActorStat:
    spells = {
        (int(entry[0]), entry[1]): _deserialize_spell(entry[2])
        for entry in data.get("spells", [])
    }
    return ActorStat(
        guid=data["guid"],
        name=data["name"],
        total=int(data.get("total", 0)),
        spells=spells,
        class_name=data.get("class_name"),
    )


def _deserialize_session(data: dict) -> SessionStat:
    return SessionStat(
        name=data["name"],
        start_time=float(data["start_time"]),
        end_time=float(data["end_time"]),
        actors=[_deserialize_actor(actor) for actor in data.get("actors", [])],
        total=int(data.get("total", 0)),
    )


def _deserialize_fight(data: dict) -> Fight:
    return Fight(
        fight_id=data.get("fight_id"),
        kind=data.get("kind", "trash"),
        name=data.get("name", ""),
        zone_name=data.get("zone_name", ""),
        start_time=float(data["start_time"]),
        end_time=float(data["end_time"]),
        stat=_deserialize_session(data["stat"]),
    )


def deserialize_report(data: dict) -> Report:
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("不支持的历史战斗记录格式")
    return Report(
        data.get("file_name", ""),
        [_deserialize_fight(fight) for fight in data.get("fights", [])],
        data.get("player_classes", {}),
    )


class HistoryStore:
    """SQLite 持久化：一条记录对应一次导入的完整报告。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None
        if path is None:
            target = ":memory:"
        else:
            db_path = Path(path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            target = str(db_path)
        self._conn = sqlite3.connect(
            target, check_same_thread=False, timeout=10
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(SCHEMA)
            self._conn.commit()

    def save(self, report: Report, name: str) -> dict:
        record_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        payload = json.dumps(
            _serialize_report(report), ensure_ascii=False, separators=(",", ":")
        )
        with self._lock:
            assert self._conn is not None
            self._conn.execute(
                "INSERT INTO records (id, name, created_at, payload) VALUES (?, ?, ?, ?)",
                (record_id, name, created_at, payload),
            )
            self._conn.commit()
        return {"id": record_id, "name": name, "created_at": created_at}

    def list(self) -> list[dict]:
        with self._lock:
            assert self._conn is not None
            rows = self._conn.execute(
                "SELECT id, name, created_at FROM records "
                "ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def load(self, record_id: str) -> tuple[dict, Report] | None:
        with self._lock:
            assert self._conn is not None
            row = self._conn.execute(
                "SELECT id, name, created_at, payload FROM records WHERE id = ?",
                (record_id,),
            ).fetchone()
        if row is None:
            return None
        report = deserialize_report(json.loads(row["payload"]))
        record = {
            "id": row["id"],
            "name": row["name"],
            "created_at": row["created_at"],
        }
        return record, report

    def delete(self, record_id: str) -> bool:
        with self._lock:
            assert self._conn is not None
            cursor = self._conn.execute(
                "DELETE FROM records WHERE id = ?", (record_id,)
            )
            self._conn.commit()
            return cursor.rowcount > 0

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
