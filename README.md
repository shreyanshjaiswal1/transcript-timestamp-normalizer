# transcript-timestamp-normalizer

[![tests](https://github.com/shreyanshjaiswal1/transcript-timestamp-normalizer/actions/workflows/tests.yml/badge.svg)](https://github.com/shreyanshjaiswal1/transcript-timestamp-normalizer/actions/workflows/tests.yml)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Web version](https://img.shields.io/badge/web%20version-live-brightgreen.svg)](https://shreyanshjaiswal1.github.io/transcript-timestamp-normalizer/)

Rewrite mixed transcript timestamps into a single consistent **`MM:SS.mmm`** format.

Transcript files often end up with a mix of `HH:MM:SS.mmm` and `MM:SS.mmm` stamps, stray
spaces inside the brackets, comma decimals, or en dashes as the range separator. This is a
single-file Python script (standard library only, no dependencies) that cleans all of that up
without touching the transcript text itself.

```text
[00:00:00.000 - 00:01.000] Speaker A: Hello?          ->  [00:00.000 - 00:01.000] Speaker A: Hello?
[01:36.400 - 01:39.700 ]So how much is the budget?    ->  [01:36.400 - 01:39.700] So how much is the budget?
# Start: 00:00:00.000                                 ->  # Start: 00:00.000
```

## Use it in your browser — no install

**→ [shreyanshjaiswal1.github.io/transcript-timestamp-normalizer](https://shreyanshjaiswal1.github.io/transcript-timestamp-normalizer/)**

Drop a transcript in, get the normalized version out, copy or download it. The page is static and
does all the work locally in JavaScript — **your transcript is never uploaded anywhere**, which
matters because transcripts usually contain names, numbers and other personal data. It works
offline once loaded, and there is a
[browser test suite](https://shreyanshjaiswal1.github.io/transcript-timestamp-normalizer/tests.html)
you can run yourself to see exactly how the rules behave.

Use the CLI below instead when you want to batch a folder, script it in a pipeline, or run it in CI.

## Requirements

Python 3.8+ (the type hints use `from __future__ import annotations`, so no newer runtime is
needed). No third-party packages.

## Install

```bash
git clone https://github.com/shreyanshjaiswal1/transcript-timestamp-normalizer.git
cd transcript-timestamp-normalizer
python3 normalize_timestamps.py --help
```

Or just download the one file — `normalize_timestamps.py` is self-contained.

## Usage

```bash
python3 normalize_timestamps.py transcript.txt              # writes transcript_mmss.txt
python3 normalize_timestamps.py transcript.txt --check      # dry run, prints a unified diff
python3 normalize_timestamps.py transcript.txt -i --backup  # edit in place, keep transcript.txt.bak
python3 normalize_timestamps.py transcript.txt -o out.txt   # explicit output path
python3 normalize_timestamps.py folder/ -r -i               # every .txt under folder/, recursively
python3 normalize_timestamps.py a.txt b.txt c.txt -i        # batch
```

### Options

| Flag | What it does |
| --- | --- |
| `-i`, `--in-place` | Overwrite the input file |
| `-o`, `--output FILE` | Write to a specific path (single input only) |
| `--suffix SUFFIX` | Suffix for generated files (default `_mmss`) |
| `--backup` | With `-i`, keep the original as `*.bak` |
| `--check` | Dry run: print a unified diff and a change count, write nothing |
| `--all` | Rewrite *every* timestamp in a line, not just the leading `[...]` block |
| `--no-tidy` | Leave spacing around the timestamp block untouched |
| `-r`, `--recursive` | Recurse into folders |
| `--strip-bom` | Drop the UTF-8 BOM (it is preserved by default) |

Exit code is `0` on success, `1` if an input path was missing or the arguments were invalid.

## How timestamps are parsed

| Input | Read as | Output |
| --- | --- | --- |
| `01:23:45.678` (3 parts) | `H:MM:SS.mmm` | `83:45.678` |
| `05:27.700` (2 parts) | `MM:SS.mmm` | `05:27.700` |
| `7.5` (1 part, inside `[...]`) | bare seconds | `00:07.500` |
| `1:24:00,5` | comma decimal separator | `84:00.500` |
| `00:02.000 – 00:03.200` | en dash / em dash range | `00:02.000 - 00:03.200` |

* Milliseconds are padded or rounded to exactly 3 digits (`.5` -> `.500`, `.84` -> `.840`).
* **Minutes are never wrapped at 60** — an hour-long recording becomes `83:45.678`, not `23:45.678`,
  so stamps stay monotonically increasing and sortable.
* Values that cannot be a real clock time (`99:99.999`, seconds >= 60) are left untouched and
  reported on stderr, so nothing is silently mangled.

## What it does *not* touch

By default only two things are rewritten: the **leading `[...]` block** of a line and the
`# Start:` / `# End:` / `# Duration:` / `# Offset:` header lines. Everything else survives
verbatim — inline tags like `[overlap]`, `[FILLER]`, `[long gap]`, entity markup such as
`<PERSON>`, `<ORG>`, `<MONEY>`, counts like `ID:2`, and times mentioned in speech ("call me at
5:30"). Pass `--all` if you actually do want every timestamp-looking token in the file rewritten.

File details are preserved too: a UTF-8 BOM stays a BOM, CRLF line endings stay CRLF, and files
that are not valid UTF-8 fall back to cp1252 then latin-1 rather than failing.

## Example

`samples/sample_transcript.txt` is a small synthetic transcript with every messy case in it:

```bash
python3 normalize_timestamps.py samples/sample_transcript.txt --check
```

## Repository layout

| Path | What it is |
| --- | --- |
| `normalize_timestamps.py` | The CLI. Single file, standard library only. |
| `docs/` | The web version served by GitHub Pages (`index.html`, `normalize.js`). |
| `docs/cases.json` | Shared test fixture — run by **both** implementations. |
| `tests/` | Python `unittest` suite plus a Node runner for the JS port. |
| `samples/` | A synthetic transcript containing every messy case. |

## Tests

```bash
python3 -m unittest discover -s tests -v   # Python implementation
node tests/run_js_tests.mjs                # web implementation
```

Standard library `unittest` — no pytest, no npm packages. Both commands run the same
`docs/cases.json` fixture, so a rule changed on one side without the other fails the build; CI runs
Python 3.9/3.11/3.13 and Node 20 on every push. In a browser you can open
[`docs/tests.html`](https://shreyanshjaiswal1.github.io/transcript-timestamp-normalizer/tests.html)
to run the same fixture live.

## License

MIT — see [LICENSE](LICENSE).
