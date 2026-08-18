/*
 * Node runner for the JS implementation — same fixture as the Python suite.
 *   node tests/run_js_tests.mjs
 * In a browser, open docs/tests.html instead.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { runCases } from "../docs/tests.js";

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const data = JSON.parse(readFileSync(join(repoRoot, "docs", "cases.json"), "utf8"));

const results = runCases(data);
const failed = results.filter((r) => !r.pass);

for (const f of failed) {
  console.error(`FAIL [${f.group}] ${f.name}`);
  console.error(`  expected: ${JSON.stringify(f.expected)}`);
  console.error(`  got:      ${JSON.stringify(f.got)}`);
}
console.log(`${results.length - failed.length}/${results.length} JS cases passed`);
process.exit(failed.length ? 1 : 0);
