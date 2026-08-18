/*
 * tests.js — runs docs/cases.json against the JS implementation.
 * The same fixture is run by tests/test_normalize_timestamps.py, which is what
 * keeps the Python and JS behaviour in step.
 */
import { convert, normalizeLine, processText } from "./normalize.js";

export function runCases(data) {
  const results = [];
  const check = (group, name, expected, got, extra = true) =>
    results.push({ group, name, expected, got, pass: Object.is(expected, got) && extra });

  for (const c of data.token_cases) {
    const bare = c.allow_bare_seconds === true;
    check(
      "token",
      `convert(${JSON.stringify(c.token)}${bare ? ", bareSeconds" : ""})`,
      c.expected,
      convert(c.token, bare)
    );
  }

  for (const c of data.line_cases) {
    const opts = { all: c.opts?.all ?? false, tidy: c.opts?.tidy ?? true };
    const suffix = [c.opts?.all ? "--all" : null, c.opts?.tidy === false ? "--no-tidy" : null]
      .filter(Boolean).join(" ");
    const r = normalizeLine(c.line, opts);
    const suspiciousOk = c.suspicious === undefined || r.suspicious === c.suspicious;
    check("line", `${JSON.stringify(c.line)}${suffix ? " [" + suffix + "]" : ""}`, c.expected, r.line, suspiciousOk);
  }

  // Structural behaviour the fixture cannot express as single lines.
  const crlf = "[00:00:01.000 - 00:00:02.000] A: hi  \r\n[00:02.000 - 00:03.000] B: yo\r\n";
  check("text", "CRLF and trailing spaces preserved",
    "[00:01.000 - 00:02.000] A: hi  \r\n[00:02.000 - 00:03.000] B: yo\r\n",
    processText(crlf).text);

  const bom = "﻿# Start: 00:00:00.000\n";
  check("text", "UTF-8 BOM preserved", "﻿# Start: 00:00.000\n", processText(bom).text);

  const once = processText("# Start: 00:00:00.000\n[00:00:00.000 - 00:01.000] A: hi\n");
  const twice = processText(once.text);
  check("text", "idempotent on a second pass", once.text, twice.text, twice.count === 0);

  const counted = processText("# Start: 00:00:00.000\n[00:00:00.000 - 00:01.000] A: hi\n[99:99.999 - 00:02.000] B: bad\n");
  check("text", "counts rewrites and flags bad clock values", "2 rewritten, warn line 3",
    `${counted.count} rewritten, warn line ${counted.warnings[0]?.lineno}`);

  return results;
}

export async function loadAndRun(url = "cases.json") {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error(`could not load ${url}: HTTP ${response.status}`);
  return runCases(await response.json());
}
