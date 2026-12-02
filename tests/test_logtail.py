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

    def test_empty_file_returns_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), [])
            self.assertEqual(tail.scan_existing(), [])
            self.assertEqual(tail.read_new_lines(), [])

    def test_missing_directory_returns_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            tail = LogTail(Path(directory) / "missing")
            self.assertIsNone(tail.find_latest())
            self.assertEqual(tail.read_new_lines(), [])
            self.assertEqual(tail.scan_existing(), [])

    def test_bom_prefixed_first_line_is_stripped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"\xef\xbb\xbffirst\nsecond\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["first", "second"])

    def test_blank_crlf_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"one\r\n\r\n\ntwo\r\n\r\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["one", "two"])

    def test_utf8_character_split_across_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            data = "first\ncafé\n".encode("utf-8")
            split = data.index("é".encode("utf-8")) + 1
            path.write_bytes(data[:split])
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["first"])
            with path.open("ab") as handle:
                handle.write(data[split:])
            self.assertEqual(tail.read_new_lines(), ["café"])

    def test_file_disappearing_mid_poll_returns_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["a"])
            path.unlink()
            self.assertEqual(tail.read_new_lines(), [])

    def test_rotation_drains_old_file_and_buffered_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "WoWCombatLog-010126_000000.txt"
            first.write_bytes(b"old1\nold2\npar")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["old1", "old2"])
            with first.open("ab") as handle:
                handle.write(b"tial\nunread\n")

            second = Path(directory) / "WoWCombatLog-010126_000001.txt"
            second.write_bytes(b"new\n")
            now = os.path.getmtime(first)
            os.utime(second, (now - 10, now - 10))

            self.assertEqual(
                tail.read_new_lines(), ["partial", "unread", "new"]
            )
            self.assertEqual(tail.path, second)

    def test_never_switches_back_to_consumed_file(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "WoWCombatLog-010126_000000.txt"
            first.write_bytes(b"old\n")
            tail = LogTail(directory)
            self.assertEqual(tail.read_new_lines(), ["old"])

            second = Path(directory) / "WoWCombatLog-010126_000001.txt"
            second.write_bytes(b"new\n")
            now = os.path.getmtime(first)
            os.utime(second, (now - 10, now - 10))
            self.assertEqual(tail.read_new_lines(), ["new"])
            self.assertEqual(tail.path, second)

            os.utime(first, (now + 100, now + 100))
            with first.open("ab") as handle:
                handle.write(b"replayed\n")
            self.assertEqual(tail.read_new_lines(), [])
            self.assertEqual(tail.path, second)

            with second.open("ab") as handle:
                handle.write(b"more\n")
            self.assertEqual(tail.read_new_lines(), ["more"])

    def test_scan_existing_twice_does_not_reemit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000.txt"
            path.write_bytes(b"a\nb\n")
            tail = LogTail(directory)
            self.assertEqual(tail.scan_existing(), ["a", "b"])
            self.assertEqual(tail.scan_existing(), [])
            with path.open("ab") as handle:
                handle.write(b"c\n")
            self.assertEqual(tail.read_new_lines(), ["c"])

    def test_find_latest_uses_timestamp_across_year_rollover(self):
        with tempfile.TemporaryDirectory() as directory:
            old = Path(directory) / "WoWCombatLog-123125_235959.txt"
            old.write_bytes(b"old\n")
            new = Path(directory) / "WoWCombatLog-010126_000000.txt"
            new.write_bytes(b"new\n")
            now = os.path.getmtime(old)
            os.utime(new, (now - 10, now - 10))
            tail = LogTail(directory)
            self.assertEqual(tail.find_latest(), new)

    def test_find_latest_tolerates_suffix_after_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "WoWCombatLog-010126_000000-extra.txt"
            path.write_bytes(b"a\n")
            tail = LogTail(directory)
            self.assertEqual(tail.find_latest(), path)

    def test_find_latest_falls_back_without_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom.txt"
            path.write_bytes(b"a\n")
            tail = LogTail(directory, pattern="*.txt")
            self.assertEqual(tail.find_latest(), path)
            self.assertEqual(tail.read_new_lines(), ["a"])
