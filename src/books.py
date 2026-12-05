CHAPTER_COUNTS = {
    "genesis": 50, "exodus": 40, "leviticus": 27, "numbers": 36, "deuteronomy": 34,
    "joshua": 24, "judges": 21, "ruth": 4, "1samuel": 31, "2samuel": 24,
    "1kings": 22, "2kings": 25, "1chronicles": 29, "2chronicles": 36, "ezra": 10,
    "nehemiah": 13, "esther": 10, "job": 42, "psalms": 150, "proverbs": 31,
    "ecclesiastes": 12, "songofsolomon": 8, "isaiah": 66, "jeremiah": 52, "lamentations": 5,
    "ezekiel": 48, "daniel": 12, "hosea": 14, "joel": 3, "amos": 9,
    "obadiah": 1, "jonah": 4, "micah": 7, "nahum": 3, "habakkuk": 3,
    "zephaniah": 3, "haggai": 2, "zechariah": 14, "malachi": 4, "matthew": 28,
    "mark": 16, "luke": 24, "john": 21, "acts": 28, "romans": 16,
    "1corinthians": 16, "2corinthians": 13, "galatians": 6, "ephesians": 6, "philippians": 4,
    "colossians": 4, "1thessalonians": 5, "2thessalonians": 3, "1timothy": 6, "2timothy": 4,
    "titus": 3, "philemon": 1, "hebrews": 13, "james": 5, "1peter": 5,
    "2peter": 3, "1john": 5, "2john": 1, "3john": 1, "jude": 1,
    "revelation": 22,
}

VERSE_COUNTS = {
    "genesis":        [31, 25, 24, 26, 32, 22, 24, 22, 29, 32, 32, 20, 18, 24, 21, 16, 27, 33, 38, 18, 34, 24, 20, 67, 34, 35, 46, 22, 35, 43, 55, 32, 20, 31, 29, 43, 36, 30, 23, 23, 57, 38, 34, 34, 28, 34, 31, 22, 33, 26],
    "exodus":         [22, 25, 22, 31, 23, 30, 25, 32, 35, 29, 10, 51, 22, 31, 27, 36, 16, 27, 25, 26, 36, 31, 33, 18, 40, 37, 21, 43, 46, 38, 18, 35, 23, 35, 35, 38, 29, 31, 43, 38],
    "leviticus":      [17, 16, 17, 35, 19, 30, 38, 36, 24, 20, 47, 8, 59, 57, 33, 34, 16, 30, 37, 27, 24, 33, 44, 23, 55, 46, 34],
    "numbers":        [54, 34, 51, 49, 31, 27, 89, 26, 23, 36, 35, 16, 33, 45, 41, 50, 13, 32, 22, 29, 35, 41, 30, 25, 18, 65, 23, 31, 40, 16, 54, 42, 56, 29, 34, 13],
    "deuteronomy":    [46, 37, 29, 49, 33, 25, 26, 20, 29, 22, 32, 32, 18, 29, 23, 22, 20, 22, 21, 20, 23, 30, 25, 22, 19, 19, 26, 68, 29, 20, 30, 52, 29, 12],
    "joshua":         [18, 24, 17, 24, 15, 27, 26, 35, 27, 43, 23, 24, 33, 15, 63, 10, 18, 28, 51, 9, 45, 34, 16, 33],
    "judges":         [36, 23, 31, 24, 31, 40, 25, 35, 57, 18, 40, 15, 25, 20, 20, 31, 13, 31, 30, 48, 25],
    "ruth":           [22, 23, 18, 22],
    "1samuel":        [28, 36, 21, 22, 12, 21, 17, 22, 27, 27, 15, 25, 23, 52, 35, 23, 58, 30, 24, 42, 15, 23, 29, 22, 44, 25, 12, 25, 11, 31, 13],
    "2samuel":        [27, 32, 39, 12, 25, 23, 29, 18, 13, 19, 27, 31, 39, 33, 37, 23, 29, 33, 43, 26, 22, 51, 39, 25],
    "1kings":         [53, 46, 28, 34, 18, 38, 51, 66, 28, 29, 43, 33, 34, 31, 34, 34, 24, 46, 21, 42, 29, 53],
    "2kings":         [18, 25, 27, 44, 27, 33, 20, 29, 37, 36, 21, 21, 25, 22, 38, 20, 41, 37, 37, 21, 26, 20, 37, 20, 30],
    "1chronicles":    [54, 55, 24, 43, 26, 81, 40, 40, 44, 14, 47, 40, 14, 17, 29, 43, 27, 17, 19, 8, 30, 19, 32, 31, 31, 32, 34, 21, 30],
    "2chronicles":    [17, 18, 17, 22, 14, 42, 22, 18, 31, 19, 23, 16, 22, 15, 19, 14, 19, 34, 11, 37, 20, 12, 21, 27, 28, 23, 9, 27, 36, 27, 21, 33, 25, 33, 27, 23],
    "ezra":           [11, 70, 13, 24, 17, 22, 28, 36, 15, 44],
    "nehemiah":       [11, 20, 32, 23, 19, 19, 73, 18, 38, 39, 36, 47, 31],
    "esther":         [22, 23, 15, 17, 14, 14, 10, 17, 32, 3],
    "job":            [22, 13, 26, 21, 27, 30, 21, 22, 35, 22, 20, 25, 28, 22, 35, 22, 16, 21, 29, 29, 34, 30, 17, 25, 6, 14, 23, 28, 25, 31, 40, 22, 33, 37, 16, 33, 24, 41, 30, 24, 34, 17],
    "psalms":         [6, 12, 8, 8, 12, 10, 17, 9, 20, 18, 7, 8, 6, 7, 5, 11, 15, 50, 14, 9, 13, 31, 6, 10, 22, 12, 14, 9, 11, 12, 24, 11, 22, 22, 28, 12, 40, 22, 13, 17, 13, 11, 5, 26, 17, 11, 9, 14, 20, 23, 19, 9, 6, 7, 23, 13, 11, 11, 17, 12, 8, 12, 11, 10, 13, 20, 7, 35, 36, 5, 24, 20, 28, 23, 10, 12, 20, 72, 13, 19, 16, 8, 18, 12, 13, 17, 7, 18, 52, 17, 16, 15, 5, 23, 11, 13, 12, 9, 9, 5, 8, 28, 22, 35, 45, 48, 43, 13, 31, 7, 10, 10, 9, 8, 18, 19, 2, 29, 176, 7, 8, 9, 4, 8, 5, 6, 5, 6, 8, 8, 3, 21, 13, 3, 14, 15, 18, 24, 13, 10, 7, 12, 15, 21, 10, 20, 14, 9, 6],
    "proverbs":       [33, 22, 35, 27, 23, 35, 27, 36, 18, 32, 31, 28, 25, 35, 33, 33, 28, 24, 29, 30, 31, 29, 35, 34, 28, 28, 27, 28, 27, 33, 31],
    "ecclesiastes":   [18, 26, 22, 16, 20, 12, 29, 17, 18, 20, 10, 14],
    "songofsolomon":  [17, 17, 11, 16, 16, 13, 13, 14],
    "isaiah":         [31, 22, 26, 6, 30, 13, 25, 22, 21, 34, 16, 6, 22, 32, 9, 14, 14, 7, 25, 6, 17, 25, 18, 23, 12, 21, 13, 29, 24, 33, 9, 20, 24, 17, 10, 22, 38, 22, 8, 31, 29, 25, 28, 28, 25, 13, 15, 22, 26, 11, 23, 15, 12, 17, 13, 12, 21, 14, 21, 22, 11, 12, 19, 12, 25, 24],
    "jeremiah":       [19, 37, 25, 31, 31, 30, 34, 22, 26, 25, 23, 17, 27, 22, 21, 21, 27, 23, 15, 18, 14, 30, 40, 10, 38, 24, 22, 17, 32, 24, 40, 44, 26, 22, 19, 32, 21, 28, 18, 16, 18, 22, 13, 30, 5, 28, 7, 47, 39, 46, 64, 34],
    "lamentations":   [22, 22, 66, 22, 22],
    "ezekiel":        [28, 10, 27, 17, 17, 14, 27, 18, 11, 22, 25, 28, 23, 23, 8, 63, 24, 32, 14, 49, 32, 31, 49, 27, 17, 21, 36, 26, 21, 26, 18, 32, 33, 31, 15, 38, 28, 23, 29, 49, 26, 20, 27, 31, 25, 24, 23, 35],
    "daniel":         [21, 49, 30, 37, 31, 28, 28, 27, 27, 21, 45, 13],
    "hosea":          [11, 23, 5, 19, 15, 11, 16, 14, 17, 15, 12, 14, 16, 9],
    "joel":           [20, 32, 21],
    "amos":           [15, 16, 15, 13, 27, 14, 17, 14, 15],
    "obadiah":        [21],
    "jonah":          [17, 10, 10, 11],
    "micah":          [16, 13, 12, 13, 15, 16, 20],
    "nahum":          [15, 13, 19],
    "habakkuk":       [17, 20, 19],
    "zephaniah":      [18, 15, 20],
    "haggai":         [15, 23],
    "zechariah":      [21, 13, 10, 14, 11, 15, 14, 23, 17, 12, 17, 14, 9, 21],
    "malachi":        [14, 17, 18, 6],
    "matthew":        [25, 23, 17, 25, 48, 34, 29, 34, 38, 42, 30, 50, 58, 36, 39, 28, 27, 35, 30, 34, 46, 46, 39, 51, 46, 75, 66, 20],
    "mark":           [45, 28, 35, 41, 43, 56, 37, 38, 50, 52, 33, 44, 37, 72, 47, 20],
    "luke":           [80, 52, 38, 44, 39, 49, 50, 56, 62, 42, 54, 59, 35, 35, 32, 31, 37, 43, 48, 47, 38, 71, 56, 53],
    "john":           [51, 25, 36, 54, 47, 71, 53, 59, 41, 42, 57, 50, 38, 31, 27, 33, 26, 40, 42, 31, 25],
    "acts":           [26, 47, 26, 37, 42, 15, 60, 40, 43, 48, 30, 25, 52, 28, 41, 40, 34, 28, 41, 38, 40, 30, 35, 27, 27, 32, 44, 31],
    "romans":         [32, 29, 31, 25, 21, 23, 25, 39, 33, 21, 36, 21, 14, 23, 33, 27],
    "1corinthians":   [31, 16, 23, 21, 13, 20, 40, 13, 27, 33, 34, 31, 13, 40, 58, 24],
    "2corinthians":   [24, 17, 18, 18, 21, 18, 16, 24, 15, 18, 33, 21, 14],
    "galatians":      [24, 21, 29, 31, 26, 18],
    "ephesians":      [23, 22, 21, 32, 33, 24],
    "philippians":    [30, 30, 21, 23],
    "colossians":     [29, 23, 25, 18],
    "1thessalonians": [10, 20, 13, 18, 28],
    "2thessalonians": [12, 17, 18],
    "1timothy":       [20, 15, 16, 16, 25, 21],
    "2timothy":       [18, 26, 17, 22],
    "titus":          [16, 15, 15],
    "philemon":       [25],
    "hebrews":        [14, 18, 19, 16, 14, 20, 28, 13, 28, 39, 40, 29, 25],
    "james":          [27, 26, 18, 17, 20],
    "1peter":         [25, 25, 22, 19, 14],
    "2peter":         [21, 22, 18],
    "1john":          [10, 29, 24, 21, 21],
    "2john":          [13],
    "3john":          [14],
    "jude":           [25],
    "revelation":     [20, 29, 22, 11, 14, 17, 17, 13, 21, 11, 19, 17, 18, 20, 8, 21, 18, 24, 21, 15, 27, 21],
}

BOOK_IDS = {
    "kjv": {
        # KJV bible.db was ingested using WEB-style book IDs
        "genesis": "gen", "exodus": "exo", "leviticus": "lev", "numbers": "num", "deuteronomy": "deu",
        "joshua": "jos", "judges": "jdg", "ruth": "rut", "1samuel": "1sa", "2samuel": "2sa",
        "1kings": "1ki", "2kings": "2ki", "1chronicles": "1ch", "2chronicles": "2ch", "ezra": "ezr",
        "nehemiah": "neh", "esther": "est", "job": "job", "psalms": "psa", "proverbs": "pro",
        "ecclesiastes": "ecc", "songofsolomon": "sng", "isaiah": "isa", "jeremiah": "jer", "lamentations": "lam",
        "ezekiel": "ezk", "daniel": "dan", "hosea": "hos", "joel": "jol", "amos": "amo",
        "obadiah": "oba", "jonah": "jon", "micah": "mic", "nahum": "nam", "habakkuk": "hab",
        "zephaniah": "zep", "haggai": "hag", "zechariah": "zec", "malachi": "mal", "matthew": "mat",
        "mark": "mrk", "luke": "luk", "john": "jhn", "acts": "act", "romans": "rom",
        "1corinthians": "1co", "2corinthians": "2co", "galatians": "gal", "ephesians": "eph", "philippians": "php",
        "colossians": "col", "1thessalonians": "1th", "2thessalonians": "2th", "1timothy": "1ti", "2timothy": "2ti",
        "titus": "tit", "philemon": "phm", "hebrews": "heb", "james": "jas", "1peter": "1pe",
        "2peter": "2pe", "1john": "1jn", "2john": "2jn", "3john": "3jn", "jude": "jud",
        "revelation": "rev",
    },
    "web": {
        "genesis": "gen", "exodus": "exo", "leviticus": "lev", "numbers": "num", "deuteronomy": "deu",
        "joshua": "jos", "judges": "jdg", "ruth": "rut", "1samuel": "1sa", "2samuel": "2sa",
        "1kings": "1ki", "2kings": "2ki", "1chronicles": "1ch", "2chronicles": "2ch", "ezra": "ezr",
        "nehemiah": "neh", "esther": "est", "job": "job", "psalms": "psa", "proverbs": "pro",
        "ecclesiastes": "ecc", "songofsolomon": "sng", "isaiah": "isa", "jeremiah": "jer", "lamentations": "lam",
        "ezekiel": "ezk", "daniel": "dan", "hosea": "hos", "joel": "jol", "amos": "amo",
        "obadiah": "oba", "jonah": "jon", "micah": "mic", "nahum": "nam", "habakkuk": "hab",
        "zephaniah": "zep", "haggai": "hag", "zechariah": "zec", "malachi": "mal", "matthew": "mat",
        "mark": "mrk", "luke": "luk", "john": "jhn", "acts": "act", "romans": "rom",
        "1corinthians": "1co", "2corinthians": "2co", "galatians": "gal", "ephesians": "eph", "philippians": "php",
        "colossians": "col", "1thessalonians": "1th", "2thessalonians": "2th", "1timothy": "1ti", "2timothy": "2ti",
        "titus": "tit", "philemon": "phm", "hebrews": "heb", "james": "jas", "1peter": "1pe",
        "2peter": "2pe", "1john": "1jn", "2john": "2jn", "3john": "3jn", "jude": "jud",
        "revelation": "rev",
    },
}


def get_verse_counts(version: str) -> dict:
    """Return {book_id: [verse_count_per_chapter]} for a given Bible version."""
    id_map = BOOK_IDS.get(version, BOOK_IDS["kjv"])
    return {book_id: VERSE_COUNTS[canonical] for canonical, book_id in id_map.items()}


def get_chapter_counts(version: str) -> dict:
    """Return {book_id: chapter_count} for a given Bible version."""
    id_map = BOOK_IDS.get(version, BOOK_IDS["kjv"])
    return {book_id: CHAPTER_COUNTS[canonical] for canonical, book_id in id_map.items()}


def get_books(version: str) -> list:
    """Return ordered list of book IDs for a given Bible version."""
    id_map = BOOK_IDS.get(version, BOOK_IDS["kjv"])
    return list(id_map.values())


SPOKEN_BOOK_NAMES = {
    "genesis": "Genesis",
    "exodus": "Exodus",
    "leviticus": "Leviticus",
    "numbers": "Numbers",
    "deuteronomy": "Deuteronomy",
    "joshua": "Joshua",
    "judges": "Judges",
    "ruth": "Ruth",
    "1samuel": "First Samuel",
    "2samuel": "Second Samuel",
    "1kings": "First Kings",
    "2kings": "Second Kings",
    "1chronicles": "First Chronicles",
    "2chronicles": "Second Chronicles",
    "ezra": "Ezra",
    "nehemiah": "Nehemiah",
    "esther": "Esther",
    "job": "Job",
    "psalms": "Psalm",
    "proverbs": "Proverbs",
    "ecclesiastes": "Ecclesiastes",
    "songofsolomon": "Song of Solomon",
    "isaiah": "Isaiah",
    "jeremiah": "Jeremiah",
    "lamentations": "Lamentations",
    "ezekiel": "Ezekiel",
    "daniel": "Daniel",
    "hosea": "Hosea",
    "joel": "Joel",
    "amos": "Amos",
    "obadiah": "Obadiah",
    "jonah": "Jonah",
    "micah": "Micah",
    "nahum": "Nahum",
    "habakkuk": "Habakkuk",
    "zephaniah": "Zephaniah",
    "haggai": "Haggai",
    "zechariah": "Zechariah",
    "malachi": "Malachi",
    "matthew": "Matthew",
    "mark": "Mark",
    "luke": "Luke",
    "john": "John",
    "acts": "Acts",
    "romans": "Romans",
    "1corinthians": "First Corinthians",
    "2corinthians": "Second Corinthians",
    "galatians": "Galatians",
    "ephesians": "Ephesians",
    "philippians": "Philippians",
    "colossians": "Colossians",
    "1thessalonians": "First Thessalonians",
    "2thessalonians": "Second Thessalonians",
    "1timothy": "First Timothy",
    "2timothy": "Second Timothy",
    "titus": "Titus",
    "philemon": "Philemon",
    "hebrews": "Hebrews",
    "james": "James",
    "1peter": "First Peter",
    "2peter": "Second Peter",
    "1john": "First John",
    "2john": "Second John",
    "3john": "Third John",
    "jude": "Jude",
    "revelation": "Revelation",
}


def get_spoken_book_title(book_id_or_name: str, version: str = "web") -> str:
    """
    Resolve a book ID or name to its spoken title.
    Ensures numbered books are spoken as 'First Peter', 'Third John', etc.
    """
    clean = book_id_or_name.lower().replace(" ", "")

    # Direct match in canonical spoken names
    if clean in SPOKEN_BOOK_NAMES:
        return SPOKEN_BOOK_NAMES[clean]

    # Look up via version book ID map
    for ver in (version, "web", "kjv"):
        id_map = BOOK_IDS.get(ver, {})
        for canonical, b_id in id_map.items():
            if b_id.lower() == clean or canonical == clean:
                return SPOKEN_BOOK_NAMES.get(canonical, canonical.title())

    return book_id_or_name.title()


def format_chapter_announcement(book_id: str, chapter_num: int, version: str = "web") -> str:
    """
    Format standard spoken chapter announcement.
    e.g.:
      '1pe', 1 -> 'First Peter, Chapter 1.'
      '3jn', 1 -> 'Third John, Chapter 1.'
      'psa', 23 -> 'Psalm 23.'
    """
    spoken_title = get_spoken_book_title(book_id, version=version)
    if spoken_title == "Psalm":
        return f"Psalm {chapter_num}."
    return f"{spoken_title}, Chapter {chapter_num}."
