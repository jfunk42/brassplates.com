const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const script = readFileSync(join(__dirname, "../script.js"), "utf8");

function makeLookup(dates) {
  const context = {
    document: { querySelector: () => null },
    fetch: () => new Promise(() => {}),
  };
  const { rebuildEntriesState, getReaderEntry } = runInNewContext(
    `${script}\n({ rebuildEntriesState, getReaderEntry });`,
    context
  );
  rebuildEntriesState(dates.map((date) => ({ date })));
  return (date) => getReaderEntry(date)?.date;
}

test("an exact date wins over other entries in its lesson cycle", () => {
  const lookup = makeLookup(["2024-01-01", "2028-01-01", "2032-01-01"]);
  assert.equal(lookup("2028-01-01"), "2028-01-01");
});

test("missing dates use the closest matching cycle, favoring the past in a tie", () => {
  const lookup = makeLookup(["2032-01-01", "2027-01-01", "2024-01-01", "2028-01-02"]);
  assert.equal(lookup("2028-01-01"), "2024-01-01");
  assert.equal(lookup("2036-01-01"), "2032-01-01");
  assert.equal(lookup("2016-01-01"), "2024-01-01");
});

test("no matching day stays empty, including February 29 without a leap-day lesson", () => {
  const lookup = makeLookup(["2024-02-28", "2024-03-01", "2025-03-01"]);
  assert.equal(lookup("2028-02-29"), undefined);
  assert.equal(lookup("2030-03-01"), undefined);
  assert.equal(makeLookup(["2024-02-29"])("2028-02-29"), "2024-02-29");
});
