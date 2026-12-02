from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_TIMESTAMP_RE = re.compile(r"^WoWCombatLog-(\d{6})_(\d{6})")


class LogTail:
    def __init__(self, logdir: str, pattern: str = "WoWCombatLog-*.txt") -> None:
        self.logdir = Path(logdir)
        self.pattern = pattern
        self.path: Path | None = None
        self.offset = 0
        self._buffer = b""
        self._scanned = False
        self._consumed: set[Path] = set()

    def _timestamp_for(self, path: Path) -> datetime | None:
        match = _TIMESTAMP_RE.match(path.name)
        if match is None:
            return None
        try:
            return datetime.strptime(
                f"{match.group(1)}_{match.group(2)}", "%m%d%y_%H%M%S"
            )
        except ValueError:
            return None

    def _mtime_for(self, path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    def find_latest(self) -> Path | None:
        try:
            files = list(self.logdir.glob(self.pattern))
        except OSError:
            return None
        if not files:
            return None

        timestamped = []
        for item in files:
            timestamp = self._timestamp_for(item)
            if timestamp is not None:
                timestamped.append((timestamp, item))
        if timestamped:
            return max(timestamped, key=lambda pair: (pair[0], pair[1].name))[1]

        return max(
            files,
            key=lambda item: (self._mtime_for(item), item.name),
        )

    def _select(self, path: Path) -> None:
        self.path = path
        self.offset = 0
        self._buffer = b""
        self._scanned = False

    def _is_newer(self, candidate: Path) -> bool:
        if self.path is None:
            return True
        candidate_timestamp = self._timestamp_for(candidate)
        current_timestamp = self._timestamp_for(self.path)
        if candidate_timestamp is not None and current_timestamp is not None:
            return candidate_timestamp > current_timestamp
        if candidate_timestamp is not None:
            return True
        if current_timestamp is not None:
            return False
        return (self._mtime_for(candidate), candidate.name) > (
            self._mtime_for(self.path),
            self.path.name,
        )

    def _switch_if_needed(self) -> list[str]:
        latest = self.find_latest()
        if latest is None:
            return []
        if self.path is None:
            if latest not in self._consumed:
                self._select(latest)
            return []
        if latest == self.path or latest in self._consumed:
            return []
        if not self._is_newer(latest):
            return []

        lines = self._read_current()
        self._consumed.add(self.path)
        self._select(latest)
        return lines

    @staticmethod
    def _decode_lines(parts: list[bytes]) -> list[str]:
        lines = []
        for part in parts:
            line = part.decode("utf-8", errors="replace").rstrip("\r").lstrip("\ufeff")
            if line:
                lines.append(line)
        return lines

    def _read_current(self) -> list[str]:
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
        return self._decode_lines(parts)

    def read_new_lines(self) -> list[str]:
        lines = self._switch_if_needed()
        return lines + self._read_current()

    def scan_existing(self) -> list[str]:
        lines = self._switch_if_needed()
        if self.path is None or self._scanned:
            return lines
        try:
            data = self.path.read_bytes()
        except OSError:
            return lines
        self.offset = len(data)
        last_newline = data.rfind(b"\n")
        if last_newline == -1:
            self._buffer = data
            self._scanned = True
            return lines
        self._buffer = data[last_newline + 1:]
        body = data[:last_newline]
        parts = body.split(b"\n") if body else []
        self._scanned = True
        return lines + self._decode_lines(parts)
