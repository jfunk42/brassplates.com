#!/usr/bin/env python3
"""Import selected public-domain Bible and Book of Mormon verses into daily entries."""

import argparse
import re
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

if __package__:
    from .align_cfm_week import AlignmentError, BOM_BOOKS, ROOT, iso_date, read_entries, write_entries
else:
    from align_cfm_week import AlignmentError, BOM_BOOKS, ROOT, iso_date, read_entries, write_entries


SOURCES = {
    "bofm": (17, "Book of Mormon"),
    "ot": (10, "King James Version"),
    "nt": (10, "King James Version"),
}
PASSAGES = ("book_of_mormon", "come_follow_me")
CHAPTER_PATH = re.compile(r"/study/scriptures/(bofm|ot|nt)/([a-z0-9-]+)/([1-9][0-9]*)")
VERSE_RANGE = re.compile(r"p?([1-9][0-9]*)(?:-p?([1-9][0-9]*))?")
VERSE_MARKER = re.compile(r"(?<!\S)([1-9][0-9]*):([1-9][0-9]*)\s+")
BOM_CHAPTER = re.compile(r"(.+) Chapter ([1-9][0-9]*)")
BOM_SLUGS = dict(BOM_BOOKS)
BOM_SINGLE_CHAPTERS = {
    "THE BOOK OF ENOS": "Enos", "THE BOOK OF JAROM": "Jarom",
    "THE BOOK OF OMNI": "Omni", "THE WORDS OF MORMON": "Words of Mormon",
    "FOURTH NEPHI": "4 Nephi",
}
SLUG_ALIASES = {("bofm", "moroni"): "moro", ("ot", "ecc"): "eccl"}

BIBLE_HEADINGS = {
    heading: (collection, slug)
    for collection, books in {
        "ot": """gen|The First Book of Moses: Called Genesis
ex|The Second Book of Moses: Called Exodus
lev|The Third Book of Moses: Called Leviticus
num|The Fourth Book of Moses: Called Numbers
deut|The Fifth Book of Moses: Called Deuteronomy
josh|The Book of Joshua
judg|The Book of Judges
ruth|The Book of Ruth
1-sam|The First Book of Samuel
2-sam|The Second Book of Samuel
1-kgs|The First Book of the Kings
2-kgs|The Second Book of the Kings
1-chr|The First Book of the Chronicles
2-chr|The Second Book of the Chronicles
ezra|Ezra
neh|The Book of Nehemiah
esth|The Book of Esther
job|The Book of Job
ps|The Book of Psalms
prov|The Proverbs
eccl|Ecclesiastes
song|The Song of Solomon
isa|The Book of the Prophet Isaiah
jer|The Book of the Prophet Jeremiah
lam|The Lamentations of Jeremiah
ezek|The Book of the Prophet Ezekiel
dan|The Book of Daniel
hosea|Hosea
joel|Joel
amos|Amos
obad|Obadiah
jonah|Jonah
micah|Micah
nahum|Nahum
hab|Habakkuk
zeph|Zephaniah
hag|Haggai
zech|Zechariah
mal|Malachi""",
        "nt": """matt|The Gospel According to Saint Matthew
mark|The Gospel According to Saint Mark
luke|The Gospel According to Saint Luke
john|The Gospel According to Saint John
acts|The Acts of the Apostles
rom|The Epistle of Paul the Apostle to the Romans
1-cor|The First Epistle of Paul the Apostle to the Corinthians
2-cor|The Second Epistle of Paul the Apostle to the Corinthians
gal|The Epistle of Paul the Apostle to the Galatians
eph|The Epistle of Paul the Apostle to the Ephesians
philip|The Epistle of Paul the Apostle to the Philippians
col|The Epistle of Paul the Apostle to the Colossians
1-thes|The First Epistle of Paul the Apostle to the Thessalonians
2-thes|The Second Epistle of Paul the Apostle to the Thessalonians
1-tim|The First Epistle of Paul the Apostle to Timothy
2-tim|The Second Epistle of Paul the Apostle to Timothy
titus|The Epistle of Paul the Apostle to Titus
philem|The Epistle of Paul the Apostle to Philemon
heb|The Epistle of Paul the Apostle to the Hebrews
james|The General Epistle of James
1-pet|The First Epistle General of Peter
2-pet|The Second General Epistle of Peter
1-jn|The First Epistle General of John
2-jn|The Second Epistle General of John
3-jn|The Third Epistle General of John
jude|The General Epistle of Jude
rev|The Revelation of Saint John the Divine""",
    }.items()
    for slug, heading in (line.split("|", 1) for line in books.splitlines())
}
GUTENBERG_BOOK_ANCHORS = {
    **{("bofm", slug): f"link2H_4_{number:04d}" for number, (_, slug) in enumerate(BOM_BOOKS, 1)},
    **{book: heading.replace(":", "").replace(" ", "_") for heading, book in BIBLE_HEADINGS.items()},
}


def parse_verses(text, ebook):
    body = re.search(
        r"(?ms)^\*\*\* START OF THE PROJECT GUTENBERG EBOOK [^\n]+\n(.*?)"
        r"^\*\*\* END OF THE PROJECT GUTENBERG EBOOK ",
        text,
    )
    if not body:
        raise AlignmentError(f"Could not locate the text of Gutenberg ebook #{ebook}.")

    verses = {}
    book = None
    expected_chapter = None
    last_key = None
    content = body[1]
    if ebook == 10:
        content = re.sub(r"\n\n(?:Otherwise|Commonly) Called:\n\n[^\n]+\n", "\n", content)
    for paragraph in re.split(r"\n[ \t]*\n", content):
        paragraph = paragraph.strip()
        if ebook == 10 and paragraph in BIBLE_HEADINGS:
            book = BIBLE_HEADINGS[paragraph]
            last_key = None
            continue
        if ebook == 10 and paragraph == "***":
            book = last_key = None
            continue
        if ebook == 17:
            heading = BOM_CHAPTER.fullmatch(paragraph)
            if heading and heading[1] in BOM_SLUGS:
                book, expected_chapter = ("bofm", BOM_SLUGS[heading[1]]), int(heading[2])
                continue
            if paragraph in BOM_SINGLE_CHAPTERS:
                book, expected_chapter = ("bofm", BOM_SLUGS[BOM_SINGLE_CHAPTERS[paragraph]]), 1
                continue
            if book == ("bofm", "4-ne"):
                paragraph = paragraph.removeprefix("4 Nephi ")
        if book is None or not paragraph or (ebook == 17 and not VERSE_MARKER.match(paragraph)):
            continue
        # Some KJV paragraphs carry two verse markers, including Malachi 4:5-6.
        markers = list(VERSE_MARKER.finditer(paragraph))
        if ebook == 10 and last_key and not VERSE_MARKER.match(paragraph):
            continuation = paragraph[:markers[0].start()] if markers else paragraph
            verses[last_key] += " " + " ".join(continuation.split())
        for marker, next_marker in zip(markers, markers[1:] + [None]):
            chapter, verse = map(int, marker.groups())
            key = (*book, chapter, verse)
            value = " ".join(paragraph[marker.end():next_marker.start() if next_marker else None].split())
            if not value or key in verses or (expected_chapter is not None and chapter != expected_chapter):
                raise AlignmentError(f"Unexpected verse {book[1]} {chapter}:{verse} in ebook #{ebook}.")
            verses[key] = value
            last_key = key
    if not verses:
        raise AlignmentError(f"No verses found in Gutenberg ebook #{ebook}.")
    return verses


def load_verses(ebook):
    url = f"https://www.gutenberg.org/cache/epub/{ebook}/pg{ebook}.txt"
    with urlopen(url, timeout=30) as response:
        text = response.read().decode("utf-8-sig")
    return parse_verses(text.replace("\r\n", "\n"), ebook)


def get_source_url(ebook, collection, book):
    anchor = GUTENBERG_BOOK_ANCHORS[collection, book]
    return f"https://www.gutenberg.org/cache/epub/{ebook}/pg{ebook}-images.html#{anchor}"


def get_selection(url):
    parsed = urlsplit(url)
    path = CHAPTER_PATH.fullmatch(parsed.path)
    query = parse_qs(parsed.query, keep_blank_values=True)
    if (parsed.scheme != "https" or parsed.netloc != "www.churchofjesuschrist.org"
            or not path or query.get("lang") not in (None, ["eng"])):
        return None
    selections = query.get("id", [parsed.fragment])
    if len(selections) != 1:
        raise AlignmentError(f"Conflicting verse selection: {url}")
    numbers = []
    for interval in selections[0].split(","):
        match = VERSE_RANGE.fullmatch(interval)
        if not match:
            return None
        start, end = int(match[1]), int(match[2] or match[1])
        if end < start or end - start > 200:
            raise AlignmentError(f"Invalid verse range: {url}")
        numbers.extend(range(start, end + 1))
    if numbers != sorted(set(numbers)) or (
        parsed.fragment and parsed.fragment != f"p{numbers[0]}"
    ):
        raise AlignmentError(f"Conflicting verse selection: {url}")
    book = SLUG_ALIASES.get((path[1], path[2]), path[2])
    return path[1], book, int(path[3]), numbers


def import_excerpts(entries, dates):
    selected = [entry for entry in entries if entry["date"] in dates]
    if missing := dates - {entry["date"] for entry in selected}:
        raise AlignmentError(f"No stored entries for: {', '.join(sorted(missing))}.")
    volumes = {}
    imported = 0
    for entry in selected:
        for passage in PASSAGES:
            reference = entry[f"{passage}_reference"]
            url = entry[f"{passage}_reference_url"]
            selection = get_selection(url)
            if selection is None:
                print(f"{entry['date']}: skipped {reference} (no supported verse source/selection)")
                continue
            collection, book, chapter, numbers = selection
            ebook, edition = SOURCES[collection]
            if ebook not in volumes:
                volumes[ebook] = load_verses(ebook)
            verses = volumes[ebook]
            lines = []
            for number in numbers:
                key = (collection, book, chapter, number)
                if key not in verses:
                    raise AlignmentError(f"Verse not found in {edition}: {book} {chapter}:{number}.")
                lines.append(f"{number} {verses[key]}")
            entry[f"{passage}_excerpt"] = {
                "reference": reference,
                "reference_url": url,
                "edition": edition,
                "source_url": get_source_url(ebook, collection, book),
                "text": "\n".join(lines),
            }
            imported += 1
            print(f"{entry['date']}: {reference} ({edition}; {len(lines)} verses)")
    return imported


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=iso_date, action="append", required=True,
                        help="Entry date in YYYY-MM-DD format; repeat to import more dates.")
    parser.add_argument("--data-file", type=Path, default=ROOT / "data/cfm.json")
    parser.add_argument("--dry-run", action="store_true", help="Resolve the verses without writing.")
    args = parser.parse_args(argv)
    try:
        original, entries = read_entries(args.data_file)
        count = import_excerpts(entries, {date.isoformat() for date in args.date})
        if not count:
            raise AlignmentError("No supported passages found.")
        if args.dry_run:
            print(f"Verified {count} excerpts; no file written.")
        else:
            write_entries(args.data_file, original, entries)
            print(f"Saved {count} excerpts to {args.data_file}.")
    except (AlignmentError, KeyError, OSError, URLError, ValueError) as error:
        parser.exit(1, f"Import failed: {error}\n")


if __name__ == "__main__":
    main()
