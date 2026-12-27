const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const script = readFileSync(join(__dirname, "../script.js"), "utf8");
const { normalizeEntry, renderScriptureExcerpt } = runInNewContext(
  `${script}\n({ normalizeEntry, renderScriptureExcerpt });`,
  { document: { querySelector: () => null }, fetch: () => new Promise(() => {}), URL }
);

const reference = "3 Nephi 25:5";
const referenceUrl = "https://www.churchofjesuschrist.org/study/scriptures/bofm/3-ne/25?id=p5#p5";
const excerpt = {
  reference,
  reference_url: referenceUrl,
  edition: "Example edition",
  source_url: "https://example.com/edition",
  text: "5 Example text.",
};
const entry = {
  date: "2026-12-20",
  book_of_mormon_reference: reference,
  book_of_mormon_reference_url: referenceUrl,
  book_of_mormon_excerpt: excerpt,
  come_follow_me_reference: "Malachi 4:5",
  come_follow_me_reference_url: "https://www.churchofjesuschrist.org/study/scriptures/ot/mal/4?id=p5#p5",
  connecting_thought_text: "Example thought.",
};

test("normalization preserves only valid excerpts that match the reference and URL", () => {
  assert.equal(normalizeEntry(entry).book_of_mormon_excerpt.text, excerpt.text);
  assert.equal(normalizeEntry({ ...entry, book_of_mormon_reference: "3 Nephi 25:6" }).book_of_mormon_excerpt, undefined);
  assert.equal(normalizeEntry({
    ...entry, book_of_mormon_reference_url: referenceUrl.replace("id=p5#p5", "id=p6#p6"),
  }).book_of_mormon_excerpt, undefined);
  assert.throws(() => normalizeEntry({
    ...entry, book_of_mormon_excerpt: { ...excerpt, source_url: "javascript:alert(1)" },
  }), /absolute HTTPS URL/);
});

test("changing to a passage without an excerpt clears the previously displayed text and link", () => {
  const source = {
    setAttribute(name, value) { this[name] = value; },
    removeAttribute(name) { delete this[name]; },
  };
  const quotation = {};
  const container = { querySelector: (selector) => selector === "a" ? source : quotation };
  renderScriptureExcerpt(container, excerpt);
  assert.equal(container.hidden, false);
  assert.equal(quotation.textContent, excerpt.text);
  assert.equal(source.href, excerpt.source_url);
  assert.equal(source.title, "Public domain source for Example edition");
  assert.equal(source["aria-label"], source.title);
  renderScriptureExcerpt(container, undefined);
  assert.equal(container.hidden, true);
  assert.equal(quotation.textContent, "");
  assert.equal(source.href, undefined);
  assert.equal(source.title, undefined);
  assert.equal(source["aria-label"], undefined);
});

test("returning to the bare reader URL renders today's date", () => {
  const location = new URL("https://brassplates.com/#20240103");
  const renderedDates = [];
  const { syncSelectedDateFromUrl, today } = runInNewContext(`${script}
    renderSelectedDate = () => renderedDates.push(state.selectedDate);
    getTodayIsoDate = () => "2026-12-26";
    ({ syncSelectedDateFromUrl, today: getTodayIsoDate() });
  `, {
    document: { querySelector: () => null },
    fetch: () => new Promise(() => {}),
    window: { location },
    renderedDates,
    URL,
  });

  syncSelectedDateFromUrl();
  location.hash = "";
  syncSelectedDateFromUrl();
  syncSelectedDateFromUrl();
  assert.deepEqual(renderedDates, ["2024-01-03", today]);
});

test("navigation recovers missing excerpts from a newer dataset without reloading or changing dates", async () => {
  const later = { ...entry, date: "2026-12-21" };
  const stale = [entry, later].map(({ book_of_mormon_excerpt, ...reading }) => reading);
  const rendered = [];
  let finishFetch;
  let requests = 0;
  const reader = runInNewContext(`${script.replace(/\nloadEntries\(\);\s*$/, "")}
    renderSelectedDate = () => {
      const entry = getReaderEntry(state.selectedDate);
      recordRender(state.selectedDate, entry.book_of_mormon_excerpt?.text);
    };
    ({ applyDownloadedEntries, setSelectedDate });
  `, {
    URL,
    recordRender: (date, text) => rendered.push([date, text]),
    window: {},
    fetch() {
      requests += 1;
      return new Promise((resolve) => { finishFetch = resolve; });
    },
  });

  reader.applyDownloadedEntries(stale.map((reading) => normalizeEntry(reading)));
  reader.setSelectedDate(entry.date, { skipHistory: true });
  reader.setSelectedDate(later.date, { skipHistory: true });
  assert.equal(requests, 1);
  finishFetch({ ok: true, json: async () => [entry, later] });
  await new Promise(setImmediate);

  assert.deepEqual(rendered, [
    [entry.date, undefined],
    [later.date, undefined],
    [later.date, excerpt.text],
  ]);
  reader.setSelectedDate(entry.date, { skipHistory: true });
  assert.deepEqual(rendered.at(-1), [entry.date, excerpt.text]);
  assert.equal(requests, 1);
});

test("publishing uses object metadata to get the SHA without inline dataset content", async () => {
  const requests = [];
  const update = runInNewContext(`${script}\nupdateEntriesFile`, {
    document: { querySelector: () => null },
    async fetch(url, options) {
      if (url === "./data/cfm.json") {
        return new Promise(() => {});
      }
      requests.push(options);
      return { ok: true, json: async () => ({ sha: "dataset-sha", encoding: "none", content: "" }) };
    },
    TextEncoder,
    window: { btoa },
  });

  await update("test-token", "main");
  assert.equal(requests[0].headers.Accept, "application/vnd.github.object+json");
  assert.equal(requests[1].method, "PUT");
  assert.equal(JSON.parse(requests[1].body).sha, "dataset-sha");
});
