#!/usr/bin/env python3
"""
normalize_timestamps.py — rewrite transcript timestamps into MM:SS.mmm

Handles the mixed formats found in transcript files, e.g.

    [00:00:00.000 - 00:01.000] Speaker A: Hello?      ->  [00:00.000 - 00:01.000] Speaker A: Hello?
    [01:36.400 - 01:39.700 ]So how much ...           ->  [01:36.400 - 01:39.700] So how much ...
    # Start: 00:00:00.000                             ->  # Start: 00:00.000

Parsing rules
    H:MM:SS[.mmm]   -> hours:minutes:seconds   (3 parts)
    MM:SS[.mmm]     -> minutes:seconds         (2 parts)
    SS[.mmm]        -> seconds                 (1 part, inside [...] only)
    ',' is accepted as the decimal separator; ms are padded/rounded to 3 digits.
    Minutes are never wrapped: 01:23:45.678 -> 83:45.678

By default only the leading [...] block of a line and the `# Start/End/Duration/Offset:`
headers are touched, so text such as "[overlap]", "ID:2" or "5:30 pm" inside a turn is
left alone. Use --all to rewrite every timestamp anywhere in the file.

Usage
    python3 normalize_timestamps.py transcript.txt                 # -> transcript_mmss.txt
    python3 normalize_timestamps.py transcript.txt -i --backup     # edit in place, keep .bak
    python3 normalize_timestamps.py *.txt -i                       # batch
    python3 normalize_timestamps.py folder/ -r -i                  # every .txt under folder/
    python3 normalize_timestamps.py transcript.txt --check         # dry run, show the diff
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# One timestamp-ish token: digits separated by ':' with an optional .mmm / ,mmm tail.
_NUM = r"\d{1,4}(?:[:.,]\d{1,6}){0,3}"
# Leading "[ ... ]" block of a line.
BRACKET_RE = re.compile(r"^([ \t]*)\[([^\]\n]*)\](.*)$", re.DOTALL)
# Contents of that block: a single timestamp or "a - b" (hyphen, en dash or em dash).
BRACKET_BODY_RE = re.compile(
    rf"^\s*(?P<a>{_NUM})\s*(?:[-–—]\s*(?P<b>{_NUM})\s*)?$"
)
# "# Start: 00:00:00.000" style header lines.
HEADER_RE = re.compile(
    rf"^(?P<pre>[ \t]*#[ \t]*(?:Start|End|Duration|Offset|Begin|Stop)[ \t]*:[ \t]*)"
    rf"(?P<ts>{_NUM})(?P<post>[ \t]*)$",
    re.IGNORECASE,
)
# --all mode: any hh:mm:ss.mmm / mm:ss.mmm token not glued to other digits.
ANY_TS_RE = re.compile(r"(?<![\d.,:])\d{1,4}:\d{1,4}(?::\d{1,2})?(?:[.,]\d{1,6})?(?![\d.,:])")


def parse_ts(token: str, allow_bare_seconds: bool = False) -> float | None:
    """Return the token's value in seconds, or None if it is not a timestamp."""
    token = token.strip().replace(",", ".")
    parts = token.split(":")
    if len(parts) > 3 or not all(parts):
        return None

    try:
        nums = [float(p) if "." in p else int(p) for p in parts]
    except ValueError:
        return None
    if any(isinstance(n, float) for n in nums[:-1]):  # only the last part may be fractional
        return None

    if len(parts) == 3:
        h, m, s = nums
    elif len(parts) == 2:
        h, (m, s) = 0, nums
    else:
        if not allow_bare_seconds:
            return None
        h, m, s = 0, 0, nums[0]

    if m >= 60 and len(parts) == 3:  # 01:75:00 is not a sane clock time
        return None
    if s >= 60:
        return None
    return h * 3600 + m * 60 + s


def fmt_ts(seconds: float) -> str:
    """Format seconds as MM:SS.mmm (minutes are not wrapped at 60)."""
    total_ms = int(round(seconds * 1000))
    minutes, rem_ms = divmod(total_ms, 60_000)
    secs, ms = divmod(rem_ms, 1000)
    return f"{minutes:02d}:{secs:02d}.{ms:03d}"


def convert(token: str, allow_bare_seconds: bool = False) -> str | None:
    secs = parse_ts(token, allow_bare_seconds)
    return None if secs is None else fmt_ts(secs)


def normalize_line(line: str, do_all: bool = False, tidy: bool = True) -> tuple[str, int, bool]:
    """Return (new_line, timestamps_rewritten, looked_like_a_timestamp_but_failed)."""
    if do_all:
        count = 0

        def sub(m: re.Match) -> str:
            nonlocal count
            out = convert(m.group(0))
            if out is None:
                return m.group(0)
            count += out != m.group(0)
            return out

        return ANY_TS_RE.sub(sub, line), count, False

    header = HEADER_RE.match(line)
    if header:
        out = convert(header["ts"])
        if out is None:
            return line, 0, True
        new = f"{header['pre']}{out}{header['post']}"
        return new, int(out != header["ts"]), False

    bracket = BRACKET_RE.match(line)
    if not bracket:
        return line, 0, False
    indent, body, rest = bracket.groups()

    parsed = BRACKET_BODY_RE.match(body)
    if not parsed:
        # Not a timestamp block ("[overlap] ...") — only complain if it really looks like one.
        suspicious = bool(re.search(r"\d", body)) and (":" in body or "-" in body)
        return line, 0, suspicious

    a = convert(parsed["a"], allow_bare_seconds=True)
    b = convert(parsed["b"], allow_bare_seconds=True) if parsed["b"] else None
    if a is None or (parsed["b"] and b is None):
        return line, 0, True

    stamp = f"{a} - {b}" if b else a
    if tidy and rest and rest[0] not in " \t:":
        rest = " " + rest  # "...700 ]So how much" -> "...700] So how much"
    new = f"{indent}[{stamp}]{rest}"
    changed = (a != parsed["a"].strip()) + bool(parsed["b"] and b != parsed["b"].strip())
    return new, changed, False


def process_text(text: str, do_all: bool = False, tidy: bool = True):
    out_lines, total, warnings = [], 0, []
    for lineno, line in enumerate(text.splitlines(keepends=True), 1):
        stripped = line.rstrip("\r\n")
        eol = line[len(stripped):]
        new, n, suspicious = normalize_line(stripped, do_all=do_all, tidy=tidy)
        if suspicious:
            warnings.append((lineno, stripped[:80]))
        out_lines.append(new + eol)
        total += n
    return "".join(out_lines), total, warnings


def read_text(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    if has_bom:
        raw = raw[3:]
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), has_bom
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), has_bom


def write_text(path: Path, text: str, bom: bool) -> None:
    data = text.encode("utf-8")
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)


def collect_paths(inputs: list[str], recursive: bool) -> list[Path]:
    paths: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            paths.extend(sorted(p.rglob("*.txt") if recursive else p.glob("*.txt")))
        else:
            paths.append(p)
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Rewrite transcript timestamps to MM:SS.mmm",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example: python3 normalize_timestamps.py transcript.txt -i --backup",
    )
    ap.add_argument("paths", nargs="+", help=".txt files and/or folders")
    ap.add_argument("-i", "--in-place", action="store_true", help="overwrite the input file")
    ap.add_argument("-o", "--output", help="write to this file (single input only)")
    ap.add_argument("--suffix", default="_mmss", help="suffix for new files (default: _mmss)")
    ap.add_argument("--backup", action="store_true", help="with -i, keep the original as *.bak")
    ap.add_argument("--check", action="store_true", help="dry run: report/diff, write nothing")
    ap.add_argument("--all", dest="do_all", action="store_true",
                    help="rewrite every timestamp in the line, not just the leading [...] block")
    ap.add_argument("--no-tidy", dest="tidy", action="store_false",
                    help="do not fix spacing around the timestamp block")
    ap.add_argument("-r", "--recursive", action="store_true", help="recurse into folders")
    ap.add_argument("--strip-bom", action="store_true", help="drop the UTF-8 BOM (kept by default)")
    args = ap.parse_args(argv)

    paths = collect_paths(args.paths, args.recursive)
    if not paths:
        print("no input files found", file=sys.stderr)
        return 1
    if args.output and len(paths) > 1:
        print("-o/--output works with a single input file only", file=sys.stderr)
        return 1

    exit_code = 0
    for path in paths:
        if not path.is_file():
            print(f"!! {path}: not found", file=sys.stderr)
            exit_code = 1
            continue

        text, bom = read_text(path)
        new_text, count, warnings = process_text(text, do_all=args.do_all, tidy=args.tidy)

        for lineno, snippet in warnings:
            print(f"!! {path}:{lineno}: could not parse timestamp -> {snippet}", file=sys.stderr)

        if args.check:
            import difflib
            diff = list(difflib.unified_diff(
                text.splitlines(), new_text.splitlines(),
                fromfile=f"{path} (before)", tofile=f"{path} (after)", lineterm="", n=0))
            print("\n".join(diff) if diff else f"== {path}: already MM:SS.mmm")
            print(f"-- {path}: {count} timestamp(s) would change")
            continue

        if new_text == text:
            print(f"== {path}: nothing to change")
            continue

        if args.in_place:
            if args.backup:
                write_text(path.with_suffix(path.suffix + ".bak"), text, bom)
            target = path
        elif args.output:
            target = Path(args.output)
        else:
            target = path.with_name(f"{path.stem}{args.suffix}{path.suffix or '.txt'}")

        write_text(target, new_text, bom and not args.strip_bom)
        print(f"-> {target}: {count} timestamp(s) rewritten")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
