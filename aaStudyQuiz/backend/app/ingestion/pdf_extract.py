"""
PDF ingestion for lecture slides, study guides, and other AA school
materials. Extraction is per-page (via pypdf), and chunking preserves
page numbers as locators - so a generated question's citation can say
"page 12" rather than a meaningless chunk index, which matters directly
for Constitution II (every item must be traceable back to its source).
"""
import re

from pypdf import PdfReader

from app.ingestion.chunk_and_embed import chunk_text

# Class-logistics slide headings, not clinical content - a slide whose
# heading is one of these has nothing gradable on it (confirmed against a
# real generated question: a "Learning Objectives" slide that just listed
# topic names got turned into "which structure is explicitly listed as a
# component..." - a trivia-about-the-slide question, not medical knowledge).
#
# Deliberately NOT included despite seeming administrative: "overview" and
# "questions"/"quiz" - both showed up in the real corpus as a mid-slide
# subheading immediately followed by genuine clinical content (an "Overview"
# subheading over real Duchenne muscular dystrophy prognosis facts; a
# "QUESTIONS:" slide of real physiology self-check questions), unlike
# "objectives"/"agenda"/"references" which were reliably content-free.
_ADMIN_HEADINGS = {
    "learning objectives",
    "objectives",
    "agenda",
    "outline",
    "housekeeping",
    "disclosures",
    "financial disclosures",
    "acknowledgements",
    "acknowledgments",
    "references",
    "course schedule",
    "syllabus",
    "office hours",
}

# Survey/eval tools embedded verbatim in decks (e.g. a course-eval link
# pasted into slide 3 of nearly every lecture) - no clinical content ever.
_SURVEY_LINK_PATTERN = re.compile(
    r"forms\.office\.com|surveymonkey\.com|qualtrics\.com|forms\.gle|docs\.google\.com/forms", re.IGNORECASE
)

# A title-slide heuristic: page 1, short, AND showing an author-byline
# signal (a name credited with "by", an academic credential, or an email).
# Length/position alone isn't enough - a non-slide-deck PDF (a one-page
# study guide, an article) can legitimately have real content on a short
# page 1, so this only fires with actual title-slide evidence.
_TITLE_SLIDE_MAX_CHARS = 200
_BYLINE_SIGNAL_PATTERN = re.compile(r"\bby\s+[A-Z]|\S+@\S+\.\w+|\b(CAA|CRNA|PhD|MHSc|MSN)\b", re.IGNORECASE)


def is_administrative_page(text: str, page_number: int) -> bool:
    """
    True for class-logistics slides (agendas, objectives, references,
    survey links, title slides) that shouldn't be chunked/embedded/used to
    ground a question - see module docstring for the real example that
    motivated this.
    """
    stripped = text.strip()
    if not stripped:
        return False

    if _SURVEY_LINK_PATTERN.search(stripped):
        return True

    # Not just line 1: pypdf splits a slide's visual header into several
    # extracted lines (e.g. a "REVIEW CONTENT SLIDES 2-12" section-divider
    # label sits above the actual "Learning Objectives" heading on the same
    # slide), so the admin heading is often the 2nd-4th line, not the 1st.
    for line in stripped.splitlines()[:5]:
        if line.strip().lower().rstrip(":") in _ADMIN_HEADINGS:
            return True

    if page_number == 1 and len(stripped) < _TITLE_SLIDE_MAX_CHARS and _BYLINE_SIGNAL_PATTERN.search(stripped):
        return True

    return False


def extract_pages(pdf_path: str) -> list[tuple[int, str]]:
    """Returns a list of (1-indexed page number, extracted text)."""
    reader = PdfReader(pdf_path)
    return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]


def pages_to_located_chunks(
    pages: list[tuple[int, str]], max_chars: int = 1500, overlap_chars: int = 200
) -> list[tuple[str, str]]:
    """
    Turns (page_number, page_text) pairs into (locator, chunk_text) pairs.
    A page short enough to fit in one chunk gets locator "page N"; a page
    that needs splitting gets "page N, part 1", "page N, part 2", etc., so
    the locator always stays meaningful for citation purposes. Class-
    logistics pages (see is_administrative_page) are skipped entirely -
    they're never worth chunking/embedding, let alone grounding a question.
    """
    located_chunks: list[tuple[str, str]] = []
    for page_number, page_text in pages:
        if is_administrative_page(page_text, page_number):
            continue
        chunks = chunk_text(page_text, max_chars=max_chars, overlap_chars=overlap_chars)
        if not chunks:
            continue
        if len(chunks) == 1:
            located_chunks.append((f"page {page_number}", chunks[0]))
        else:
            for i, chunk in enumerate(chunks):
                located_chunks.append((f"page {page_number}, part {i + 1}", chunk))
    return located_chunks
