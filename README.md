# brassplates.com

Static GitHub Pages site for scripture connections between Book of Mormon readings and
Come, Follow Me passages.

The homepage shows one day at a time, defaults to the current date, supports previous/next
day navigation, keeps the selected date in the URL for bookmarking, and includes a date
picker, official scripture links, and inline public-domain excerpts where available.
When the selected date has no entry, the reader uses
the same month and day from the closest available year in the four-year lesson cycle
(preferring the earlier year in a tie). The selected date stays the same, and the reader
labels the lesson's source year.

Append `#admin` to the URL to open the in-browser admin tools. Admin mode uses
`#admin/YYYYMMDD`, lets you edit only the selected date's own entry, merge pasted JSON that
replaces same-date entries, and submit the updated `cfm.json` through a GitHub pull request.

## Admin publishing

Admin mode requires a GitHub personal access token with read/write Contents and Pull requests
permissions for this repository. The token is stored in the browser's local storage and is used
only to create or update the editor's `entries/<GitHub username>` branch and its pull request to
`main`. Before publishing, the editor shows the exact added, updated, and removed entry JSON for
confirmation. Remove the token with the **Clear saved token** button when using a shared device.

Users listed in `DIRECT_PUSH_USERS` in `script.js` save directly to `main`; `jfunk42` is the
initial approved publisher. Add GitHub usernames to this list to approve additional direct
publishers (matching is case-insensitive). Everyone else continues to use a pull request.

## Content updates

Add or edit entries in `data/cfm.json`. Each entry should include:

- `date`
- `book_of_mormon_reference`
- `book_of_mormon_reference_url`
- `come_follow_me_reference`
- `come_follow_me_reference_url`
- `connecting_thought_text`
- Optional `youtube_clips` and `files` arrays. Items can include a numeric `order` (lower values
  appear first; unordered items follow ordered ones). YouTube clips require `url` and
  `description`, and must use a YouTube video URL that renders as a paused embedded preview.
  Files can use an existing URL or be uploaded through admin mode. Uploads are stored in
  `data/files/`, limited to 1 MB, and overwrite an existing file with the same name.
  File `title` and `description` values are optional; the filename is shown when no title is set.

### Import scripture excerpts

The importer reads each selected date's official URLs to find verse numbers, then copies
only those verses from the U.S. public-domain [Book of Mormon](https://www.gutenberg.org/ebooks/17)
and [King James Bible](https://www.gutenberg.org/ebooks/10) texts at Project Gutenberg:

```sh
python3 scripts/import_cfm_excerpts.py --date 2026-12-20 --dry-run
python3 scripts/import_cfm_excerpts.py --date 2026-12-20
```

Repeat `--date` to import several dates. Runs only change local data. The **PDS** link
jumps to the book heading in Gutenberg's online edition; the exact verses are shown
inline on Brass Plates. Unsupported passages
are reported and keep their official links; the importer does not fetch Doctrine and
Covenants, Pearl of Great Price, or modern documents. For a verified excerpt from another
public-domain edition, add `book_of_mormon_excerpt` or `come_follow_me_excerpt` with the
matching `reference` and `reference_url`, the `edition`, an HTTPS `source_url`, and `text`
(one numbered verse per line). Check the edition's reuse rights and verify its wording and
numbering before publishing. Excerpts are dropped when their reference or URL changes.

### Weekly alignment with Come, Follow Me

`scripts/align_cfm_week.py` uses Python's standard library and the Gemini API to check
Monday–Sunday weeks against the official
[2024 Book of Mormon manual](https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-book-of-mormon-2024?lang=eng),
[2025 Doctrine and Covenants manual](https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-doctrine-and-covenants-2025?lang=eng),
[2026 Old Testament manual](https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-old-testament-2026?lang=eng)
and
[2027 New Testament manual](https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-new-testament-2027?lang=eng).
It keeps correct entries, corrects mismatched scripture pairs and connecting thoughts,
and creates missing dates. Existing files, videos, and entries outside the week are preserved.
Cross-book reading ranges are supported; assigned introductory documents and proclamations
use paragraph selections checked against their official text and URL anchors.

Set `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) in the environment, or supply an environment
file stored **outside the repository**, such as `~/.config/gemini.env`:

```sh
# Preview an explicit week without modifying data/cfm.json.
python3 scripts/align_cfm_week.py --week 2026-12-07 --env-file ~/.config/gemini.env --dry-run

# Check and save next week's entries (the next Monday through Sunday).
python3 scripts/align_cfm_week.py --env-file ~/.config/gemini.env
```

`--week` accepts any date within the desired week. `--model` or `GEMINI_MODEL` overrides
the default `gemini-3.5-flash`. Both normal runs and previews call Gemini for the alignment
decisions and generation, then make a second Gemini call to verify the proposed entries
against the lesson and fetched scripture texts. It asks Gemini to correct a rejected
proposal once before giving up. These calls may incur API charges.
Unresolved verification failures or source/API errors leave the data file unchanged.
Successful runs update only the local JSON file; they do not publish to GitHub.

Run the offline regression tests, or a single test:

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s tests -k test_year_boundary_uses_next_year_manual -v
```

## Publish

1. Push this folder to the `brassplates.com` repository on GitHub.
2. Enable GitHub Pages with the included Actions workflow.
3. Point the `brassplates.com` domain at GitHub Pages when ready.
