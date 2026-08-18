"""Tests for normalize_timestamps — standard library unittest, no dependencies."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import normalize_timestamps as nt  # noqa: E402


class TestParseAndFormat(unittest.TestCase):
    def test_three_part_is_hours(self):
        self.assertEqual(nt.parse_ts("01:23:45.678"), 5025.678)

    def test_two_part_is_minutes(self):
        self.assertEqual(nt.parse_ts("05:27.700"), 327.7)

    def test_bare_seconds_need_opt_in(self):
        self.assertIsNone(nt.parse_ts("7.5"))
        self.assertEqual(nt.parse_ts("7.5", allow_bare_seconds=True), 7.5)

    def test_comma_decimal(self):
        self.assertEqual(nt.parse_ts("00:01,5"), 1.5)

    def test_rejects_impossible_clock(self):
        self.assertIsNone(nt.parse_ts("99:99.999"))   # seconds >= 60
        self.assertIsNone(nt.parse_ts("01:75:00"))    # minutes >= 60 in H:MM:SS
        self.assertIsNone(nt.parse_ts("1:2:3:4"))     # too many parts
        self.assertIsNone(nt.parse_ts("abc"))
        self.assertIsNone(nt.parse_ts("00::01"))

    def test_minutes_do_not_wrap(self):
        self.assertEqual(nt.fmt_ts(5025.678), "83:45.678")

    def test_millisecond_padding_and_rounding(self):
        self.assertEqual(nt.convert("00:00.5"), "00:00.500")
        self.assertEqual(nt.convert("00:00.84"), "00:00.840")
        self.assertEqual(nt.convert("00:01.0004"), "00:01.000")
        self.assertEqual(nt.convert("00:01.9996"), "00:02.000")

    def test_round_trip_of_already_normal_value(self):
        self.assertEqual(nt.convert("05:27.700"), "05:27.700")


class TestNormalizeLine(unittest.TestCase):
    def norm(self, line, **kw):
        return nt.normalize_line(line, **kw)[0]

    def test_leading_bracket_range(self):
        self.assertEqual(
            self.norm("[00:00:00.000 - 00:01.000] Speaker A: Hello?"),
            "[00:00.000 - 00:01.000] Speaker A: Hello?",
        )

    def test_header_lines(self):
        self.assertEqual(self.norm("# Start: 00:00:00.000"), "# Start: 00:00.000")
        self.assertEqual(self.norm("# End: 00:05:27.700"), "# End: 05:27.700")
        self.assertEqual(self.norm("# Duration: 05:27.700"), "# Duration: 05:27.700")

    def test_tidies_spacing_around_block(self):
        self.assertEqual(
            self.norm("[01:36.400 - 01:39.700 ]So how much?"),
            "[01:36.400 - 01:39.700] So how much?",
        )
        self.assertEqual(
            self.norm("[02:03.350 - 02:05.150 ]: [background noise]"),
            "[02:03.350 - 02:05.150]: [background noise]",
        )

    def test_no_tidy_keeps_text_spacing(self):
        self.assertEqual(
            self.norm("[01:36.400 - 01:39.700 ]So how much?", tidy=False),
            "[01:36.400 - 01:39.700]So how much?",
        )

    def test_en_dash_and_missing_spaces(self):
        self.assertEqual(self.norm("[00:02.000 – 00:03.200] B: hi"), "[00:02.000 - 00:03.200] B: hi")
        self.assertEqual(self.norm("[00:00:00.000-00:01.000]A: hi"), "[00:00.000 - 00:01.000] A: hi")

    def test_single_timestamp_block(self):
        self.assertEqual(self.norm("[00:01:02.500] A: hi"), "[01:02.500] A: hi")
        self.assertEqual(self.norm("[01:01:02.500] A: hi"), "[61:02.500] A: hi")

    def test_bare_seconds_inside_block(self):
        self.assertEqual(self.norm("[7.5 - 12] B: hi"), "[00:07.500 - 00:12.000] B: hi")

    def test_inline_tags_and_speech_times_untouched(self):
        for line in (
            "[overlap] not a timestamp line",
            "Call me at 5:30 tomorrow about ID:2 and MONEY:5.",
            "[FILLER] uh [/FILLER] plain text",
            "",
        ):
            self.assertEqual(self.norm(line), line)

    def test_impossible_clock_left_alone_and_flagged(self):
        line = "[99:99.999 - 00:01.000] A: bad"
        new, count, suspicious = nt.normalize_line(line)
        self.assertEqual(new, line)
        self.assertEqual(count, 0)
        self.assertTrue(suspicious)

    def test_all_mode_rewrites_inline_timestamps(self):
        self.assertEqual(
            self.norm("Mentioned at 01:02:03.400 mid-sentence.", do_all=True),
            "Mentioned at 62:03.400 mid-sentence.",
        )


class TestProcessText(unittest.TestCase):
    def test_counts_and_warnings(self):
        text = (
            "# Start: 00:00:00.000\n"
            "[00:00:00.000 - 00:01.000] A: hi\n"
            "[99:99.999 - 00:02.000] B: bad\n"
        )
        out, count, warnings = nt.process_text(text)
        self.assertEqual(count, 2)
        self.assertEqual([w[0] for w in warnings], [3])
        self.assertIn("[00:00.000 - 00:01.000] A: hi", out)

    def test_preserves_crlf_and_trailing_whitespace(self):
        text = "[00:00:01.000 - 00:00:02.000] A: hi  \r\n[00:02.000 - 00:03.000] B: yo\r\n"
        out, _, _ = nt.process_text(text)
        self.assertEqual(
            out, "[00:01.000 - 00:02.000] A: hi  \r\n[00:02.000 - 00:03.000] B: yo\r\n"
        )

    def test_idempotent(self):
        text = "# Start: 00:00:00.000\n[00:00:00.000 - 00:01.000] A: hi\n"
        once, _, _ = nt.process_text(text)
        twice, count, _ = nt.process_text(once)
        self.assertEqual(once, twice)
        self.assertEqual(count, 0)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    @staticmethod
    def run_cli(argv):
        """Invoke the CLI, swallowing its progress output."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            return nt.main(argv)

    def write(self, name, text, bom=False):
        p = self.dir / name
        p.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
        return p

    def test_default_output_suffix(self):
        src = self.write("t.txt", "[00:00:00.000 - 00:01.000] A: hi\n")
        self.assertEqual(self.run_cli([str(src)]), 0)
        out = self.dir / "t_mmss.txt"
        self.assertTrue(out.exists())
        self.assertEqual(out.read_text(), "[00:00.000 - 00:01.000] A: hi\n")

    def test_in_place_with_backup(self):
        src = self.write("t.txt", "[00:00:00.000 - 00:01.000] A: hi\n")
        self.run_cli([str(src), "-i", "--backup"])
        self.assertEqual(src.read_text(), "[00:00.000 - 00:01.000] A: hi\n")
        self.assertEqual(
            (self.dir / "t.txt.bak").read_text(), "[00:00:00.000 - 00:01.000] A: hi\n"
        )

    def test_check_writes_nothing(self):
        original = "[00:00:00.000 - 00:01.000] A: hi\n"
        src = self.write("t.txt", original)
        self.run_cli([str(src), "--check"])
        self.assertEqual(src.read_text(), original)
        self.assertFalse((self.dir / "t_mmss.txt").exists())

    def test_bom_preserved_and_strippable(self):
        src = self.write("t.txt", "[00:00:00.000 - 00:01.000] A: hi\n", bom=True)
        self.run_cli([str(src), "-o", str(self.dir / "kept.txt")])
        self.assertTrue((self.dir / "kept.txt").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.run_cli([str(src), "-o", str(self.dir / "stripped.txt"), "--strip-bom"])
        self.assertFalse((self.dir / "stripped.txt").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_folder_input(self):
        self.write("a.txt", "[00:00:00.000 - 00:01.000] A: hi\n")
        self.write("b.txt", "[00:00:02.000 - 00:03.000] B: yo\n")
        self.assertEqual(self.run_cli([str(self.dir), "-i"]), 0)
        self.assertEqual((self.dir / "a.txt").read_text(), "[00:00.000 - 00:01.000] A: hi\n")
        self.assertEqual((self.dir / "b.txt").read_text(), "[00:02.000 - 00:03.000] B: yo\n")

    def test_missing_file_is_an_error(self):
        self.assertEqual(self.run_cli([str(self.dir / "nope.txt")]), 1)

    def test_output_with_multiple_inputs_rejected(self):
        a = self.write("a.txt", "[00:01.000 - 00:02.000] A: hi\n")
        b = self.write("b.txt", "[00:02.000 - 00:03.000] B: yo\n")
        self.assertEqual(self.run_cli([str(a), str(b), "-o", str(self.dir / "x.txt")]), 1)


class TestSharedFixture(unittest.TestCase):
    """Run docs/cases.json — the same fixture docs/tests.html runs in the browser.

    This is what keeps normalize_timestamps.py and docs/normalize.js in step: a rule
    changed on one side without the other fails here (or on the JS test page).
    """

    @classmethod
    def setUpClass(cls):
        fixture = Path(__file__).resolve().parent.parent / "docs" / "cases.json"
        cls.data = json.loads(fixture.read_text(encoding="utf-8"))

    def test_token_cases(self):
        for case in self.data["token_cases"]:
            bare = case.get("allow_bare_seconds", False)
            with self.subTest(token=case["token"], bare=bare):
                self.assertEqual(nt.convert(case["token"], bare), case["expected"])

    def test_line_cases(self):
        for case in self.data["line_cases"]:
            opts = case.get("opts", {})
            kwargs = {"do_all": opts.get("all", False), "tidy": opts.get("tidy", True)}
            with self.subTest(line=case["line"], **kwargs):
                new, _, suspicious = nt.normalize_line(case["line"], **kwargs)
                self.assertEqual(new, case["expected"])
                if "suspicious" in case:
                    self.assertEqual(suspicious, case["suspicious"])

    def test_fixture_is_not_empty(self):
        self.assertGreaterEqual(len(self.data["token_cases"]), 10)
        self.assertGreaterEqual(len(self.data["line_cases"]), 10)


if __name__ == "__main__":
    unittest.main()
