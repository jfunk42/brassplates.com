import copy
import datetime as dt
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import align_cfm_week as align


MONDAY = dt.date(2026, 12, 7)
LESSON_HTML = """
<nav><h1>Navigation is not the reading</h1></nav>
<article>
  <h1><a href="/study/scriptures/ot/hag/1?lang=eng">Haggai 1–2</a>;
  <a href="/study/scriptures/ot/zech/1?lang=eng">Zechariah 1–4</a>;
  <a href="/study/scriptures/ot/zech/7?lang=eng">7–14</a></h1>
  <p>Lesson context and <a href="/study/scriptures/nt/acts/2?lang=eng">cross-reference</a>.</p>
  <script>Do not include script text.</script>
</article>
"""


def lesson():
    return align.Lesson(
        MONDAY, MONDAY + dt.timedelta(days=6),
        f"{align.MANUALS[2026]}/50?lang=eng", "December 7–13 Haggai; Zechariah",
        align.Page(LESSON_HTML, article_only=True),
    )


def entry(date, chapter="ot/hag/1"):
    return {
        "date": date,
        "book_of_mormon_reference": "Mosiah 18:10",
        "book_of_mormon_reference_url": (
            f"{align.CHURCH}/study/scriptures/bofm/mosiah/18?lang=eng&id=10#p10"
        ),
        "come_follow_me_reference": "Haggai 1:5",
        "come_follow_me_reference_url": (
            f"{align.CHURCH}/study/scriptures/{chapter}?lang=eng&id=5#p5"
        ),
        "connecting_thought_text": "An existing thought.",
        "youtube_clips": [],
        "files": [],
    }


def plan(existing=None):
    existing = {item["date"]: item for item in existing or []}
    days = []
    for offset in range(7):
        date = (MONDAY + dt.timedelta(days=offset)).isoformat()
        item = existing.get(date, entry(date))
        days.append({
            "date": date,
            "action": "keep" if date in existing else "add",
            "reason": "Fixture verdict, not a real Gemini evaluation.",
            "entry": {field: item[field] for field in align.FIELDS},
        })
    return {"days": days}


class DateAndSourceTests(unittest.TestCase):
    def test_week_starts_monday_and_defaults_to_next_week(self):
        self.assertEqual(align.week_start(dt.date(2026, 12, 13)), MONDAY)
        self.assertEqual(align.week_start(MONDAY), MONDAY)
        with patch.object(align.dt, "date", wraps=dt.date) as date:
            date.today.return_value = MONDAY
            self.assertEqual(align.week_start(), dt.date(2026, 12, 14))

    def test_year_boundary_uses_next_year_manual(self):
        title = "December 28–January 3: Matthew 1; Luke 1"
        index = f'<a href="{align.MANUALS[2027]}/01?lang=eng">{title}</a>'
        with patch.object(align, "fetch_html", side_effect=["", index, LESSON_HTML]) as fetch:
            result = align.load_lesson(dt.date(2026, 12, 28))
        self.assertEqual(result.monday, dt.date(2026, 12, 28))
        self.assertEqual(result.sunday, dt.date(2027, 1, 3))
        self.assertIn("new-testament-2027/01", result.url)
        self.assertEqual(fetch.call_count, 3)

    def test_missing_lesson_fails_instead_of_guessing(self):
        with patch.object(align, "fetch_html", return_value="<html>No lessons</html>"):
            with self.assertRaisesRegex(align.AlignmentError, "found 0"):
                align.load_lesson(MONDAY)

    def test_historical_manuals_and_descriptive_lesson_slugs(self):
        for monday, year, slug, title in (
            (dt.date(2024, 1, 1), 2024, "01", "January 1–7 Introductory Pages"),
            (dt.date(2024, 12, 30), 2025, "01-the-restoration",
             "December 30–January 5 The Restoration"),
            (dt.date(2025, 1, 6), 2025, "02-doctrine-and-covenants-1",
             "January 6–12 Doctrine and Covenants 1"),
        ):
            url = f"{align.MANUALS[year]}/{slug}?lang=eng"
            index = f'<a href="{url}">{title}</a>'

            def fetch(source):
                if source == url:
                    return LESSON_HTML
                return index if source == f"{align.MANUALS[year]}?lang=eng" else ""

            with self.subTest(monday=monday), patch.object(align, "fetch_html", side_effect=fetch):
                result = align.load_lesson(monday)
                self.assertEqual(result.url, url)
                self.assertEqual(result.sunday, monday + dt.timedelta(days=6))

    def test_article_excludes_navigation_and_scripts(self):
        page = lesson().page
        self.assertEqual(page.heading, "Haggai 1–2; Zechariah 1–4; 7–14")
        self.assertNotIn("Navigation", page.text)
        self.assertNotIn("script text", page.text)
        self.assertEqual(len(page.heading_links), 3)

    def test_scripture_text_preserves_official_paragraph_ids(self):
        page = align.Page(
            '<article><h1>A title</h1><p id="p4">Selected text.</p>'
            '<p id="p8">Later text.</p></article>', article_only=True,
        )
        self.assertIn("[p4] Selected text.", page.text)
        self.assertIn("[p8] Later text.", page.text)

    def test_toc_keeps_date_separate_from_numbered_book_names(self):
        page = align.Page(
            '<a href="/lesson"><p>June 29–July 5</p><p>1 Kings 12–13</p></a>'
        )
        self.assertEqual(
            align.lesson_dates(page.links[0].text, 2026),
            (dt.date(2026, 6, 29), dt.date(2026, 7, 5)),
        )

    def test_primary_ranges_exclude_gaps_and_cross_references(self):
        for path, expected in (
            ("ot/hag/2", True), ("ot/hag/3", False),
            ("ot/zech/4", True), ("ot/zech/5", False),
            ("ot/zech/6", False), ("ot/zech/7", True),
            ("ot/zech/14", True), ("ot/zech/15", False), ("nt/acts/2", False),
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    align.within_reading(f"{align.CHURCH}/study/scriptures/{path}", lesson()),
                    expected,
                )

    def test_whole_book_and_holiday_lessons(self):
        whole_book = align.Page(
            '<article><h1><a href="/study/scriptures/ot/mal/1">Malachi</a></h1></article>',
            article_only=True,
        )
        holiday = align.Page(
            '<article><h1>Christmas</h1><a href="/study/scriptures/nt/luke/2">Luke 2</a></article>',
            article_only=True,
        )
        for page, path in ((whole_book, "ot/mal/4"), (holiday, "nt/luke/2")):
            source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
            self.assertTrue(align.within_reading(f"{align.CHURCH}/study/scriptures/{path}", source))
            self.assertFalse(align.within_reading(f"{align.CHURCH}/study/scriptures/nt/acts/2", source))

    def test_cross_book_assignments_include_intermediate_books_and_chapters(self):
        for heading, included, excluded in (
            ("Enos–Words of Mormon", ("enos/1", "jarom/1", "omni/1", "w-of-m/1"),
             ("jacob/7", "mosiah/1")),
            ("Mosiah 29–Alma 4", ("mosiah/29", "alma/1", "alma/4"),
             ("mosiah/28", "alma/5")),
            ("3 Nephi 27–4 Nephi", ("3-ne/27", "3-ne/28", "3-ne/30", "4-ne/1"),
             ("3-ne/26", "morm/1")),
        ):
            page = align.Page(f"<article><h1>{heading}</h1></article>", article_only=True)
            source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
            for paths, expected in ((included, True), (excluded, False)):
                for path in paths:
                    with self.subTest(heading=heading, path=path):
                        self.assertEqual(align.within_reading(
                            f"{align.CHURCH}/study/scriptures/bofm/{path}", source
                        ), expected)

    def test_assigned_proclamation_supports_verified_paragraphs(self):
        path = ("/study/scriptures/the-family-a-proclamation-to-the-world/"
                "the-family-a-proclamation-to-the-world")
        page = align.Page(
            f'<article><h1><a href="{path}">The Family: A Proclamation to the World'
            '</a></h1></article>', article_only=True,
        )
        source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
        url = f"{align.CHURCH}{path}?lang=eng&id=1#p1"
        self.assertTrue(align.within_reading(url, source))
        self.assertFalse(align.within_reading(url, lesson()))
        proposed = entry(MONDAY.isoformat())
        proposed["come_follow_me_reference_url"] = url
        with patch.object(align, "fetch_html", return_value=(
            '<article><p id="p1">One</p><p id="p10">Ten</p></article>'
        )):
            self.assertEqual(len(align.scripture_context([proposed], source)), 2)
            proposed["come_follow_me_reference_url"] = url.replace("id=1#p1", "id=2#p2")
            with self.assertRaisesRegex(align.VerificationError, "nonexistent verses"):
                align.scripture_context([proposed], source)

    def test_introductory_documents_and_linked_chapters(self):
        prefix = "/study/scriptures/bofm/"
        page = align.Page(
            f'<article><h1><a href="{prefix}bofm-title">Introductory Pages</a></h1>'
            f'<a href="{prefix}three">Three Witnesses</a>'
            f'<a href="{prefix}1-ne/1">1 Nephi 1</a></article>', article_only=True,
        )
        source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
        for path in ("bofm-title", "three", "1-ne/1"):
            self.assertTrue(align.within_reading(f"{align.CHURCH}{prefix}{path}", source))
        self.assertFalse(align.within_reading(f"{align.CHURCH}{prefix}eight", source))
        self.assertFalse(align.within_reading(f"{align.CHURCH}{prefix}three", lesson()))
        with patch.object(align, "fetch_html", return_value=(
            f'<article><a href="{prefix}three">Witnesses</a>'
            f'<a href="{prefix}1-ne/1">1 Nephi</a></article>'
        )):
            self.assertEqual(align.load_bom_books(), [f"{prefix}1-ne"])

    def test_restoration_proclamation_uses_its_linked_canonical_path(self):
        path = ("/study/scriptures/the-restoration-of-the-fulness-of-the-gospel-of-jesus-christ/"
                "a-bicentennial-proclamation-to-the-world")
        page = align.Page(
            '<article><h1>The Restoration</h1>'
            f'<a href="{path}">Restoration proclamation</a></article>', article_only=True,
        )
        source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
        self.assertTrue(align.within_reading(f"{align.CHURCH}{path}", source))
        with self.assertRaises(align.VerificationError):
            align.scripture_path(f"{align.CHURCH}/study/scriptures/history{path}")

    def test_book_of_mormon_url_prefixes_come_from_the_official_index(self):
        html = (
            '<article><a href="/study/scriptures/bofm/moro/10">Moroni 10</a>'
            '<a href="/study/scriptures/bofm/moro/1">Moroni 1</a>'
            '<a href="/study/scriptures/nt/acts/2">Acts 2</a></article>'
        )
        with patch.object(align, "fetch_html", return_value=html):
            self.assertEqual(align.load_bom_books(), ["/study/scriptures/bofm/moro"])

    def test_grouped_numbered_books_assign_all_named_books(self):
        for heading, slug, paths, excluded in (
            ("1 and 2 Thessalonians", "1-thes", ("1-thes/5", "2-thes/3"), "3-thes/1"),
            ("1 and 2 Peter", "1-pet", ("1-pet/5", "2-pet/3"), "3-pet/1"),
            ("1–3 John", "1-jn", ("1-jn/5", "2-jn/1", "3-jn/1"), "4-jn/1"),
        ):
            page = align.Page(
                f'<article><h1><a href="/study/scriptures/nt/{slug}/1">{heading}</a></h1></article>',
                article_only=True,
            )
            source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
            for path in paths:
                with self.subTest(heading=heading, path=path):
                    self.assertTrue(align.within_reading(
                        f"{align.CHURCH}/study/scriptures/nt/{path}", source
                    ))
            self.assertFalse(align.within_reading(
                f"{align.CHURCH}/study/scriptures/nt/{excluded}", source
            ))

    def test_split_numbered_book_heading_does_not_limit_first_book_to_chapter_one(self):
        page = align.Page(
            '<article><h1><a href="/study/scriptures/nt/1-tim/1">1</a> and '
            '<a href="/study/scriptures/nt/2-tim/1">2 Timothy</a></h1></article>',
            article_only=True,
        )
        source = align.Lesson(MONDAY, MONDAY + dt.timedelta(days=6), "", "", page)
        self.assertTrue(align.within_reading(
            f"{align.CHURCH}/study/scriptures/nt/1-tim/6", source
        ))
        self.assertFalse(align.within_reading(
            f"{align.CHURCH}/study/scriptures/nt/1-cor/6", source
        ))


class PlanTests(unittest.TestCase):
    def test_update_and_add_preserve_resources_and_other_dates(self):
        previous = entry("2026-12-07", "nt/acts/2")
        previous["files"] = [{"url": "https://example.com/notes.pdf", "title": "Notes"}]
        previous["youtube_clips"] = [{"url": "https://youtu.be/example", "description": "Clip"}]
        previous["custom_metadata"] = {"preserve": True}
        outside = entry("2026-12-06")
        existing = [outside, previous]
        unchanged = copy.deepcopy(existing)
        proposed = plan()
        proposed["days"][0]["action"] = "update"
        result, changes = align.apply_plan(proposed, existing, lesson())
        self.assertEqual(existing, unchanged)
        self.assertEqual(len(result), 8)
        self.assertEqual(result[0], outside)
        self.assertEqual(result[1]["files"], previous["files"])
        self.assertEqual(result[1]["youtube_clips"], previous["youtube_clips"])
        self.assertEqual(result[1]["custom_metadata"], {"preserve": True})
        self.assertIn("/ot/hag/1?", result[1]["come_follow_me_reference_url"])
        self.assertEqual(result[2]["files"], [])
        self.assertEqual(len(changes), 7)

    def test_aligned_entries_are_unchanged(self):
        existing = [entry((MONDAY + dt.timedelta(days=i)).isoformat()) for i in range(7)]
        result, changes = align.apply_plan(plan(existing), existing, lesson())
        self.assertEqual(result, existing)
        self.assertEqual(changes, [])

    def test_changing_one_reference_discards_only_its_excerpt(self):
        existing = entry("2026-12-07")
        existing["book_of_mormon_excerpt"] = {"text": "Keep this."}
        existing["come_follow_me_excerpt"] = {"text": "Discard this."}
        proposed = plan([existing])
        day = proposed["days"][0]
        day["action"] = "update"
        day["entry"]["come_follow_me_reference"] = "Haggai 1:6"
        day["entry"]["come_follow_me_reference_url"] = day["entry"]["come_follow_me_reference_url"].replace(
            "id=5#p5", "id=6#p6"
        )
        updated, _ = align.apply_plan(proposed, [existing], lesson())
        self.assertEqual(updated[0]["book_of_mormon_excerpt"], existing["book_of_mormon_excerpt"])
        self.assertNotIn("come_follow_me_excerpt", updated[0])

    def test_invalid_plans_fail_before_updating(self):
        missing = plan()
        missing["days"].pop()
        duplicate = plan()
        duplicate["days"][-1] = duplicate["days"][0]
        outside = plan()
        outside["days"][0]["date"] = "2026-12-14"
        bad_range = plan()
        bad_range["days"][0]["entry"]["come_follow_me_reference_url"] = (
            f"{align.CHURCH}/study/scriptures/ot/zech/5?lang=eng&id=5#p5"
        )
        bad_bom = plan()
        bad_bom["days"][0]["entry"]["book_of_mormon_reference_url"] = (
            f"{align.CHURCH}/study/scriptures/nt/acts/2?lang=eng&id=10#p10"
        )
        bad_action = plan()
        bad_action["days"][0]["action"] = "update"
        blank = plan()
        blank["days"][0]["entry"]["connecting_thought_text"] = ""
        for invalid in (missing, duplicate, outside, bad_range, bad_bom, bad_action, blank):
            with self.subTest(invalid=invalid):
                with self.assertRaises(align.AlignmentError):
                    align.apply_plan(invalid, [], lesson())

    def test_keep_must_not_change_existing_content(self):
        existing = [entry("2026-12-07")]
        proposed = plan(existing)
        proposed["days"][0]["entry"]["connecting_thought_text"] = "Changed."
        with self.assertRaisesRegex(align.AlignmentError, "kept entry"):
            align.apply_plan(proposed, existing, lesson())

    def test_scripture_urls_must_use_the_official_host(self):
        for host in ("evil.example", "www.churchofjesuschrist.org.evil.example"):
            with self.assertRaises(align.VerificationError):
                align.scripture_path(f"https://{host}/study/scriptures/ot/hag/1")


class VerificationAndWriteTests(unittest.TestCase):
    def test_nonexistent_scripture_verses_are_rejected(self):
        html = '<article><h2>Chapter</h2><p id="p5">Five</p><p id="p10">Ten</p></article>'
        with patch.object(align, "fetch_html", return_value=html):
            self.assertEqual(len(align.scripture_context([entry("2026-12-07")], lesson())), 2)
            invalid = entry("2026-12-07")
            invalid["come_follow_me_reference_url"] = invalid["come_follow_me_reference_url"].replace(
                "id=5#p5", "id=5-6#p5"
            )
            with self.assertRaisesRegex(align.AlignmentError, "nonexistent verses"):
                align.scripture_context([invalid], lesson())

    def test_duplicate_existing_dates_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cfm.json"
            path.write_text(json.dumps([entry("2026-12-07")] * 2))
            with self.assertRaisesRegex(align.AlignmentError, "duplicate"):
                align.read_entries(path)

    def test_atomic_write_checks_for_concurrent_edits_and_preserves_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cfm.json"
            path.write_bytes(b"[]\n")
            path.chmod(0o640)
            align.write_entries(path, b"[]\n", [entry("2026-12-07")])
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertTrue(path.read_bytes().endswith(b"\n"))
            saved = path.read_bytes()
            with self.assertRaisesRegex(align.AlignmentError, "changed during"):
                align.write_entries(path, b"[]\n", [])
            self.assertEqual(path.read_bytes(), saved)
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["cfm.json"])

    def test_failed_gemini_review_never_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cfm.json"
            path.write_bytes(b"[]\n")
            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
                patch.object(align, "load_lesson", return_value=lesson()),
                patch.object(align, "load_bom_books", return_value=["/study/scriptures/bofm/mosiah"]),
                patch.object(align, "scripture_context", return_value={}),
                patch.object(align.Gemini, "generate", side_effect=[
                    plan(), {"valid": False, "issues": ["Incorrect connecting thought."]},
                    plan(), {"valid": False, "issues": ["Still incorrect."]},
                ]),
                patch("sys.stdout", new_callable=io.StringIO),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                code = align.main(["--week", "2026-12-07", "--data-file", str(path)])
            self.assertEqual(code, 1)
            self.assertEqual(path.read_bytes(), b"[]\n")

    def test_successful_run_writes_and_dry_run_does_not(self):
        for dry_run in (False, True):
            with self.subTest(dry_run=dry_run), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "cfm.json"
                path.write_bytes(b"[]\n")
                with (
                    patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
                    patch.object(align, "load_lesson", return_value=lesson()),
                    patch.object(align, "load_bom_books", return_value=["/study/scriptures/bofm/mosiah"]),
                    patch.object(align, "scripture_context", return_value={}),
                    patch.object(align.Gemini, "generate", side_effect=[
                        plan(), {"valid": True, "issues": []},
                    ]),
                    patch("sys.stdout", new_callable=io.StringIO),
                ):
                    args = ["--week", "2026-12-07", "--data-file", str(path)]
                    code = align.main(args + (["--dry-run"] if dry_run else []))
                self.assertEqual(code, 0)
                self.assertEqual(len(json.loads(path.read_text())), 0 if dry_run else 7)

    def test_rejected_plan_is_corrected_by_gemini_before_writing(self):
        rejected = plan()
        rejected["days"][0]["entry"]["come_follow_me_reference_url"] = (
            f"{align.CHURCH}/study/scriptures/ot/zech/5?lang=eng&id=5#p5"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cfm.json"
            path.write_bytes(b"[]\n")
            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
                patch.object(align, "load_lesson", return_value=lesson()),
                patch.object(align, "load_bom_books", return_value=["/study/scriptures/bofm/mosiah"]),
                patch.object(align, "scripture_context", return_value={}),
                patch.object(align.Gemini, "generate", side_effect=[
                    rejected, plan(), {"valid": True, "issues": []},
                ]) as generate,
                patch("sys.stdout", new_callable=io.StringIO),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                code = align.main(["--week", "2026-12-07", "--data-file", str(path)])
            self.assertEqual(code, 0)
            self.assertEqual(len(json.loads(path.read_text())), 7)
            self.assertIn("outside the weekly reading", generate.call_args_list[1].args[0])

    def test_review_correction_receives_previous_proposal_and_actual_texts(self):
        texts = {"official-document": "[p6] The actual selected paragraph."}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cfm.json"
            path.write_bytes(b"[]\n")
            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
                patch.object(align, "load_lesson", return_value=lesson()),
                patch.object(align, "load_bom_books", return_value=["/study/scriptures/bofm/mosiah"]),
                patch.object(align, "scripture_context", return_value=texts),
                patch.object(align.Gemini, "generate", side_effect=[
                    plan(), {"valid": False, "issues": ["Wrong paragraph."]},
                    plan(), {"valid": True, "issues": []},
                ]) as generate,
                patch("sys.stdout", new_callable=io.StringIO),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                code = align.main(["--week", "2026-12-07", "--data-file", str(path)])
            self.assertEqual(code, 0)
            correction = generate.call_args_list[2].args[0]
            self.assertIn("[p6] The actual selected paragraph.", correction)
            self.assertIn('"previous_proposal"', correction)
            self.assertIn("Wrong paragraph.", correction)

    def test_env_file_is_read_as_data_not_shell_code(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gemini.env"
            path.write_text('export GEMINI_API_KEY="test-value" # comment\nGEMINI_MODEL=gemini-3.5-flash-lite\n')
            self.assertEqual(align.load_env_file(path)["GEMINI_API_KEY"], "test-value")
            path.write_text('GEMINI_API_KEY="$(echo never-execute)"\n')
            self.assertEqual(align.load_env_file(path)["GEMINI_API_KEY"], "$(echo never-execute)")

    def test_gemini_rejects_truncated_output_and_redacts_api_errors(self):
        response = io.BytesIO(json.dumps({
            "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}],
        }).encode())
        with patch.object(align, "urlopen", return_value=response):
            with self.assertRaisesRegex(align.AlignmentError, "complete"):
                align.Gemini("test-key", "gemini-3.5-flash-lite").generate("prompt", align.PLAN_SCHEMA)
        failure = HTTPError("https://example.com", 400, "Bad request", {}, io.BytesIO(b"test-key"))
        with patch.object(align, "urlopen", side_effect=failure):
            with self.assertRaises(align.AlignmentError) as raised:
                align.Gemini("test-key", "gemini-3.5-flash-lite").generate("prompt", align.PLAN_SCHEMA)
        self.assertNotIn("test-key", str(raised.exception))
        self.assertIn("[REDACTED]", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
