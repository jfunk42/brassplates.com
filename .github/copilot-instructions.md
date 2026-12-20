# Repository guidance

## Local development and validation

The website is dependency-free static GitHub Pages: plain HTML, CSS, and browser
JavaScript, with no build step, package manifest, or configured linter. The Python
content-maintenance script and its offline tests also use only the standard library.

Run a local HTTP server from the repository root so the JSON fetch works:

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/`. Lightweight syntax checks, when Node.js and Python
are available:

```sh
node --check script.js
python3 -m json.tool data/cfm.json > /dev/null
python3 -m unittest discover -s tests -v
# Run one regression test:
python3 -m unittest discover -s tests -k test_year_boundary_uses_next_year_manual -v
```

For browser validation, use a date present in `data/cfm.json` (for example
`/#20260810`) as well as a missing date, previous/next navigation, the date picker,
and browser back/forward. Admin mode is `/#admin` or `/#admin/20260810`; check
editing, JSON merge, resource inputs, and the save-confirmation dialog for related
changes. Publishing is a real GitHub write, not a local preview.

## Architecture

- `index.html` defines both the daily reader and hidden admin UI. `script.js` is
  loaded as a classic script at the end of the body; `getElements()` maps its
  selectors to HTML IDs. Keep this DOM contract aligned when changing controls.
- `loadEntries()` fetches `./data/cfm.json` with caching disabled, normalizes every
  entry, rebuilds the shared state, attaches handlers, and renders the selected
  date. `state.entries` is the date-sorted working copy; `entriesByDate` and
  `availableDates` are derived through `rebuildEntriesState()`.
- `renderSelectedDate()` updates the reader and admin form together. Scripture
  links open in a new tab, and optional excerpts render as plain text with edition
  links. `scripts/import_cfm_excerpts.py` imports selected dates' public-domain
  Gutenberg passages; other editions require verified text. Discard excerpts
  when their references or URLs change. Optional resources render separately;
  YouTube videos use paused `youtube-nocookie.com` embeds.
- Admin edits and pasted JSON update in-memory entries through `upsertEntries()`.
  `publishedEntries` is the comparison baseline for the exact JSON review dialog;
  pending file uploads are held separately in a Map. Draft entries and uploads
  do not survive a reload.
- Publishing calls GitHub's REST API directly from the browser. It uploads
  referenced pending files, then writes the entire `data/cfm.json`. Approved
  `DIRECT_PUSH_USERS` publish to `main` (case-insensitive matching); others use
  `entries/<GitHub username>` and create or reuse an open PR targeting `main`.
  Preserve the confirmation step and the distinction between these paths.
- `.github/workflows/deploy-pages.yml` deploys the repository root unchanged on
  pushes to `main` or manual dispatch. Preserve `CNAME` and `.nojekyll`; there is
  no generated output directory.

## Weekly scripture alignment

Use `scripts/align_cfm_week.py` to maintain the daily data against the official
2024 Book of Mormon, 2025 Doctrine and Covenants, 2026 Old Testament, and 2027
New Testament Come, Follow Me manuals:

```sh
python3 scripts/align_cfm_week.py --week 2026-12-07 --env-file ~/.config/gemini.env --dry-run
python3 scripts/align_cfm_week.py --week 2026-12-07 --env-file ~/.config/gemini.env
```

- Without `--week`, it processes the next Monday through Sunday using local time.
  An explicit date selects its containing Monday-based week. Match the official
  lesson date range, not a calendar week number or the date's year alone: for
  example, December 28, 2026 uses the first lesson in the 2027 manual.
  The 2025 manual uses descriptive lesson slugs after the two-digit lesson number;
  preserve those official paths rather than constructing numeric-only URLs.
- All scripture interpretation, alignment decisions, and generated text must use
  Gemini, not another model or hardcoded replacement content. Credentials come
  from `GEMINI_API_KEY`/`GOOGLE_API_KEY` or `--env-file`; the default model is
  `gemini-3.5-flash`, overridable by `--model`/`GEMINI_MODEL`. Keep credential files
  outside the repository, which is uploaded as a whole by Pages.
- The script fetches the actual lesson and validates primary chapter ranges
  (including gaps), scripture URLs, and verse existence. Supporting cross-references
  do not expand the assignment. A single heading link can name multiple numbered
  books (for example, `1 and 2 Peter` or `1–3 John`); all named books are assigned.
  Cross-book Book of Mormon ranges include intermediate books and chapters.
  Assigned introductory documents and proclamations use official document
  URLs and paragraph selections, verified like scripture verse selections. Preserve
  `[pN]` IDs in fetched text so Gemini checks URL anchors, not visible paragraph counts.
  Holiday/introduction lessons without primary
  chapter headings use explicitly linked lesson passages.
- It makes a second Gemini request to review the entries against actual scripture
  texts before an atomic write, with one Gemini correction attempt if validation
  rejects a proposal. Corrections receive the previous proposal and available fetched
  scripture texts so valid passages can be retained. Canonical Book of Mormon URL prefixes come from the official
  scripture index, not inferred full book names. Preserve aligned entries, attachments,
  extra metadata, and dates outside the selected week. Missing dates receive
  empty resource arrays. Failures must leave the JSON untouched.
- `--dry-run` still calls Gemini and verifies the proposed content, but never
  writes. Runs change local data only; publishing remains a separate operation.
  Tests in `tests/test_align_cfm_week.py` mock Gemini and HTTP, requiring no key.

## Data and behavior conventions

- `data/cfm.json` is an array keyed logically by unique `YYYY-MM-DD` dates. Each
  entry requires `date`, `book_of_mormon_reference`,
  `book_of_mormon_reference_url`, `come_follow_me_reference`,
  `come_follow_me_reference_url`, and `connecting_thought_text`. Reference and
  resource URLs must be absolute. Keep entries date-sorted and JSON formatted
  with two-space indentation and a trailing newline, matching the publisher.
- Reuse `normalizeEntry()` and `normalizeResources()` for content entering state.
  Missing `youtube_clips` and `files` normalize to empty arrays. A pasted merge
  replaces whole same-date entries rather than merging individual fields, and
  duplicate dates within the pasted array are rejected.
- Resource `order` is optional and numeric: lower values first, then unordered
  items, preserving input order for ties. YouTube clips require a description
  and supported video URL. Files have optional titles/descriptions; legacy
  description-only file metadata is promoted to a title by normalization.
- Uploads are limited to 1 MB, saved under `data/files/`, and overwrite matching
  filenames. `getUploadedFileUrl()` builds absolute production-domain URLs with
  encoded filenames; uploads are published only if referenced by an entry.
- Dates use local calendar time, including local-midnight parsing and
  `setDate()` arithmetic. The reader defaults to today, not the nearest entry;
  navigation advances calendar days even when entries are missing.
- Canonical URLs use `#YYYYMMDD` for the reader and `#admin/YYYYMMDD` for admin.
  Today's reader URL has no hash. Legacy `?date=YYYY-MM-DD` is accepted and
  canonicalized. Keep history updates and `popstate`/`hashchange` handling
  consistent with `setSelectedDate()` and the URL helpers.
- The admin PAT is stored only in browser local storage under
  `brassplates.githubPat`; clearing it uses `clearSavedGitHubPat()`. As described
  in the README, publishing needs Contents and Pull requests read/write access.
  Do not embed a token in source or use a real token for automated UI checks.
- Build dynamic content with DOM creation and `textContent`, as existing
  renderers do. Admin feedback uses `setAdminStatus()` and `setGitHubStatus()`;
  GitHub failures carry status information through `GitHubApiError`.
- Styling uses shared custom properties in `styles.css` and a 640px mobile
  breakpoint. JavaScript controls visibility with `hidden` and error classes.
  Analytics is optional: use `trackAnalyticsEvent()` so interactions still work
  when `window.gtag` is unavailable.
