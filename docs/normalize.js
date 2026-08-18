/*
 * normalize.js — browser port of normalize_timestamps.py
 *
 * The parsing/formatting rules here MUST match the Python implementation.
 * tests/cases.json is the shared fixture both sides run, so a divergence
 * fails either `python -m unittest` or docs/tests.html.
 */

const NUM = String.raw`\d{1,4}(?:[:.,]\d{1,6}){0,3}`;

const BRACKET_RE = /^([ \t]*)\[([^\]\n]*)\]([\s\S]*)$/;
const BRACKET_BODY_RE = new RegExp(String.raw`^\s*(${NUM})\s*(?:[-–—]\s*(${NUM})\s*)?$`);
const HEADER_RE = new RegExp(
  String.raw`^([ \t]*#[ \t]*(?:Start|End|Duration|Offset|Begin|Stop)[ \t]*:[ \t]*)(${NUM})([ \t]*)$`,
  "i"
);
const ANY_TS_RE = /(?<![\d.,:])\d{1,4}:\d{1,4}(?::\d{1,2})?(?:[.,]\d{1,6})?(?![\d.,:])/g;

/** Round half to even, matching Python's round(). */
function roundHalfEven(x) {
  const floor = Math.floor(x);
  const diff = x - floor;
  if (diff > 0.5) return floor + 1;
  if (diff < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

/** Value of a timestamp token in seconds, or null if it is not a timestamp. */
export function parseTs(token, allowBareSeconds = false) {
  const parts = token.trim().replace(/,/g, ".").split(":");
  if (parts.length > 3 || parts.some((p) => p === "")) return null;

  const nums = [];
  for (const p of parts) {
    if (!/^\d+(?:\.\d+)?$/.test(p)) return null;
    nums.push({ value: Number(p), fractional: p.includes(".") });
  }
  // Only the last part may carry a fraction.
  if (nums.slice(0, -1).some((n) => n.fractional)) return null;

  let h = 0, m = 0, s;
  if (parts.length === 3) {
    [h, m, s] = nums.map((n) => n.value);
  } else if (parts.length === 2) {
    [m, s] = nums.map((n) => n.value);
  } else {
    if (!allowBareSeconds) return null;
    s = nums[0].value;
  }

  if (m >= 60 && parts.length === 3) return null; // 01:75:00 is not a sane clock time
  if (s >= 60) return null;
  return h * 3600 + m * 60 + s;
}

/** Format seconds as MM:SS.mmm — minutes are never wrapped at 60. */
export function fmtTs(seconds) {
  const totalMs = roundHalfEven(seconds * 1000);
  const minutes = Math.floor(totalMs / 60000);
  const remMs = totalMs % 60000;
  const secs = Math.floor(remMs / 1000);
  const ms = remMs % 1000;
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(ms).padStart(3, "0")}`;
}

export function convert(token, allowBareSeconds = false) {
  const secs = parseTs(token, allowBareSeconds);
  return secs === null ? null : fmtTs(secs);
}

/** Returns { line, count, suspicious }. */
export function normalizeLine(line, { all = false, tidy = true } = {}) {
  if (all) {
    let count = 0;
    const out = line.replace(ANY_TS_RE, (match) => {
      const converted = convert(match);
      if (converted === null) return match;
      if (converted !== match) count += 1;
      return converted;
    });
    return { line: out, count, suspicious: false };
  }

  const header = HEADER_RE.exec(line);
  if (header) {
    const [, pre, ts, post] = header;
    const out = convert(ts);
    if (out === null) return { line, count: 0, suspicious: true };
    return { line: `${pre}${out}${post}`, count: out !== ts ? 1 : 0, suspicious: false };
  }

  const bracket = BRACKET_RE.exec(line);
  if (!bracket) return { line, count: 0, suspicious: false };
  const [, indent, body] = bracket;
  let rest = bracket[3];

  const parsed = BRACKET_BODY_RE.exec(body);
  if (!parsed) {
    // Not a timestamp block ("[overlap] ...") — only complain if it really looks like one.
    const suspicious = /\d/.test(body) && (body.includes(":") || body.includes("-"));
    return { line, count: 0, suspicious };
  }

  const rawA = parsed[1];
  const rawB = parsed[2];
  const a = convert(rawA, true);
  const b = rawB ? convert(rawB, true) : null;
  if (a === null || (rawB && b === null)) return { line, count: 0, suspicious: true };

  const stamp = b ? `${a} - ${b}` : a;
  if (tidy && rest && ![" ", "\t", ":"].includes(rest[0])) rest = " " + rest;

  let count = a !== rawA.trim() ? 1 : 0;
  if (rawB && b !== rawB.trim()) count += 1;
  return { line: `${indent}[${stamp}]${rest}`, count, suspicious: false };
}

/** Returns { text, count, warnings: [{lineno, snippet}], changedLines: [{lineno, before, after}] }. */
export function processText(text, opts = {}) {
  const hasBom = text.charCodeAt(0) === 0xfeff;
  if (hasBom) text = text.slice(1);

  const segments = text.split(/(\r\n|\n|\r)/);
  const out = [];
  const warnings = [];
  const changedLines = [];
  let count = 0;
  let lineno = 0;

  for (let i = 0; i < segments.length; i += 2) {
    const raw = segments[i];
    const eol = segments[i + 1] ?? "";
    if (raw === "" && eol === "" && i > 0) break; // trailing empty split artifact
    lineno += 1;
    const result = normalizeLine(raw, opts);
    if (result.suspicious) warnings.push({ lineno, snippet: raw.slice(0, 80) });
    if (result.line !== raw) changedLines.push({ lineno, before: raw, after: result.line });
    count += result.count;
    out.push(result.line + eol);
  }

  return { text: (hasBom ? "﻿" : "") + out.join(""), count, warnings, changedLines, hasBom };
}
