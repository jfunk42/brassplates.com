import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import import_cfm_excerpts as importer


def source(body):
    return (
        f"*** START OF THE PROJECT GUTENBERG EBOOK FIXTURE ***\n{body}\n"
        "*** END OF THE PROJECT GUTENBERG EBOOK FIXTURE ***"
    )


class ExcerptImportTests(unittest.TestCase):
    def test_bible_continuations_and_inline_verse_markers(self):
        verses = importer.parse_verses(source(
            "The First Book of Samuel\n\nOtherwise Called:\n\nThe First Book of the Kings"
            "\n\n1:1 Samuel.\n\nThe First Book of the Kings\n\n1:1 Kings."
            "\n\nContinued here. 1:2 Next verse.\n\n***\n\nThe New Testament"
        ), 10)
        self.assertEqual(verses, {
            ("ot", "1-sam", 1, 1): "Samuel.",
            ("ot", "1-kgs", 1, 1): "Kings. Continued here.",
            ("ot", "1-kgs", 1, 2): "Next verse.",
        })

    def test_book_of_mormon_chapters_and_single_chapter_entries(self):
        verses = importer.parse_verses(source(
            " THE BOOK OF ENOS\n THE BOOK OF JAROM\n\n1 Nephi Chapter 1\n\n1:1 In Nephi."
            "\n\n THE BOOK OF ENOS\n\n1:1 In Enos.\n\n FOURTH NEPHI\n\n4 Nephi 1:1 In 4 Nephi."
        ), 17)
        self.assertEqual(verses, {
            ("bofm", "1-ne", 1, 1): "In Nephi.",
            ("bofm", "enos", 1, 1): "In Enos.",
            ("bofm", "4-ne", 1, 1): "In 4 Nephi.",
        })

    def test_bible_source_links_use_gutenberg_book_headings(self):
        self.assertEqual(
            importer.get_source_url(10, "ot", "gen"),
            "https://www.gutenberg.org/cache/epub/10/pg10-images.html#The_First_Book_of_Moses_Called_Genesis",
        )

    def test_writes_only_selected_excerpts_and_leaves_data_unchanged_on_failure(self):
        date = "2026-12-20"
        base = "https://www.churchofjesuschrist.org/study/scriptures/"
        record = {
            "date": date,
            "book_of_mormon_reference": "3 Nephi 25:1, 3",
            "book_of_mormon_reference_url": f"{base}bofm/3-ne/25?lang=eng&id=p1,p3#p1",
            "come_follow_me_reference": "Doctrine and Covenants 1:2",
            "come_follow_me_reference_url": f"{base}dc-testament/dc/1?lang=eng&id=p2#p2",
            "files": [{"title": "Keep"}],
        }
        other = {**record, "date": "2026-12-21"}
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            path = Path(directory) / "cfm.json"
            path.write_text(json.dumps([record, other]), encoding="utf-8")
            original = path.read_bytes()
            args = ["--date", date, "--data-file", str(path)]
            with patch.object(importer, "load_verses", return_value={
                ("bofm", "3-ne", 25, 1): "First.",
                ("bofm", "3-ne", 25, 3): "Third.",
            }) as load:
                importer.main([*args, "--dry-run"])
                self.assertEqual(path.read_bytes(), original)
                importer.main(args)
                self.assertEqual(load.call_count, 2)
            updated, unchanged = json.loads(path.read_bytes())
            excerpt = updated.pop("book_of_mormon_excerpt")
            self.assertEqual(excerpt["text"], "1 First.\n3 Third.")
            self.assertEqual(excerpt["reference_url"], record["book_of_mormon_reference_url"])
            self.assertEqual(
                excerpt["source_url"],
                "https://www.gutenberg.org/cache/epub/17/pg17-images.html#link2H_4_0011",
            )
            self.assertEqual(updated, record)
            self.assertEqual(unchanged, other)
            saved = path.read_bytes()
            with (patch.object(importer, "load_verses", return_value={}),
                  contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit)):
                importer.main(args)
            self.assertEqual(path.read_bytes(), saved)
