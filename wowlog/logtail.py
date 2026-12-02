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
