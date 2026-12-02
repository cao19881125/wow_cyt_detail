import os
import tempfile
import unittest
from pathlib import Path

from wowlog.logtail import LogTail


class LogTailTest(unittest.TestCase):
    def test_partial_line_is_buffered(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"first\nsec")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["first"])
            path.write_bytes(b"first\nsecond\n")
            self.assertEqual(tail.read_new_lines(), ["second"])

    def test_switches_to_newer_file(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "WoWCombatLog-010126_000000.txt"
            first.write_bytes(b"old\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["old"])
            second = Path(directory) / "WoWCombatLog-010126_000001.txt"
            second.write_bytes(b"new\n")
            now = os.path.getmtime(first)
            os.utime(second, (now + 10, now + 10))
            self.assertEqual(tail.read_new_lines(), ["new"])

    def test_truncated_file_restarts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"one\ntwo\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["one", "two"])
            path.write_bytes(b"x\n")
            self.assertEqual(tail.read_new_lines(), ["x"])

    def test_scan_existing_then_follow(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\nb\n")
            tail = LogTail(directory)
            self.assertEqual(tail.scan_existing(), ["a", "b"])
            with path.open("ab") as handle:
                handle.write(b"c\n")
            self.assertEqual(tail.read_new_lines(), ["c"])

    def test_scan_existing_keeps_partial_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\npar")
            tail = LogTail(directory)
            self.assertEqual(tail.scan_existing(), ["a"])
            with path.open("ab") as handle:
                handle.write(b"tial\n")
            self.assertEqual(tail.read_new_lines(), ["partial"])
