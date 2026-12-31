"""
T027-extension: PDF ingestion for lecture slides/study guides. Two things
tested here:
  1. pages_to_located_chunks - pure function, tested against fake page data
  2. extract_pages - real pypdf usage, tested against a real PDF generated
     on the fly with reportlab (dev-only dependency) so we're not just
     trusting that the pypdf call is spelled correctly.
"""
import io

import pytest
from reportlab.pdfgen import canvas

from app.ingestion.pdf_extract import extract_pages, is_administrative_page, pages_to_located_chunks


def test_pages_to_located_chunks_short_page_is_one_chunk():
    # page 2, not 1: a short page-1 needs a byline signal to count as a
    # title slide (see is_administrative_page tests) - this is testing
    # chunking, not admin-page detection, so page 2 keeps them independent.
    pages = [(2, "Propofol induction dose is 1.5-2.5 mg/kg IV.")]
    chunks = pages_to_located_chunks(pages, max_chars=1000, overlap_chars=100)

    assert len(chunks) == 1
    locator, text = chunks[0]
    assert locator == "page 2"
    assert "Propofol" in text


def test_pages_to_located_chunks_long_page_gets_part_suffix():
    long_text = "Sentence about anesthesia. " * 100  # ~2800 chars
    pages = [(3, long_text)]
    chunks = pages_to_located_chunks(pages, max_chars=500, overlap_chars=50)

    assert len(chunks) > 1
    for locator, _ in chunks:
        assert locator.startswith("page 3")
    assert chunks[0][0] == "page 3, part 1"


def test_pages_to_located_chunks_multiple_pages_preserve_page_numbers():
    pages = [(1, "First page content."), (2, "Second page content.")]
    chunks = pages_to_located_chunks(pages, max_chars=1000, overlap_chars=100)

    locators = [locator for locator, _ in chunks]
    assert locators == ["page 1", "page 2"]


def test_empty_pages_yields_no_chunks():
    assert pages_to_located_chunks([], max_chars=1000, overlap_chars=100) == []


def test_pages_to_located_chunks_skips_administrative_pages():
    pages = [
        (1, "CARDIOVASCULAR SYSTEM\nAn Anatomy Overview\nBy Amanda Esposito, CAA\n"),
        (2, "CARDIAC ANATOMY, BLOOD FLOW\n- Irregular, conical shape.\n- Apex is the blunt point.\n"),
        (3, "CARDIOVASCULAR REVIEW QUIZ\nhttps://forms.office.com/Pages/ResponsePage.aspx?id=abc123\n"),
    ]
    chunks = pages_to_located_chunks(pages, max_chars=1000, overlap_chars=100)

    locators = [locator for locator, _ in chunks]
    assert locators == ["page 2"]  # title slide (1) and survey link (3) both dropped


# Real examples below are drawn from an actual ingested deck (MCW Fall 2024
# Human Anatomy\Cardiovascular System Pt 1.pdf) where a buried "Learning
# Objectives" slide got turned into a trivia-about-the-slide question -
# see pdf_extract.py's module docstring.
@pytest.mark.parametrize(
    "page_number,text,expected",
    [
        (1, "CARDIOVASCULAR SYSTEM \nPART1: HEART AND \nPULMONARY CIRCUIT \nAn Anatomy Overview\nBy Amanda Esposito\n", True),
        (2, "REVIEW \nCONTENT \nSLIDES 2 -12\nLearning Objectives\nReview the structures of the \ncardiovascular system:\n", True),
        (3, "CARDIOVASCULAR \nREVIEW QUIZ\nhttps://forms.office.com/\nPages/ResponsePage.asp", True),
        (13, "ANESTHESIA AND NEW \nCONTENT\nLearning Objectives\n Compare microanatomy of heart, vessels", True),
        (35, 'REFERENCES\n"Nervous System." Encyclopaedia Britannica', True),
        (4, "CARDIAC \nANATOMY, BLOOD \nFLOW\n-Irregular, conical. Shape.\n- Apex of the heart the blunt", False),
        (9, "Adrenal Anatomy and Functions\nRest atop kidneys. Release corticosteroids and catecholamines\n", False),
        (1, "Propofol induction dose is 1.5-2.5 mg/kg IV.", False),  # no byline signal - real page-1 content
        (1, "", False),
        # "Overview" and "Questions" as a mid-slide subheading over real
        # content, not a topic list - deliberately excluded from
        # _ADMIN_HEADINGS, see its comment.
        (9, "Duchenne Muscular Dystrophy\nOverview\n- Prognosis\no Symptoms generally emerge between 2 and 5", False),
        (34, "QUESTIONS:\n1. For a K+-only permeable membrane, which direction would K+ flow at +20 mV?", False),
    ],
)
def test_is_administrative_page(page_number, text, expected):
    assert is_administrative_page(text, page_number) is expected


def _make_test_pdf(page_texts: list[str]) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    for text in page_texts:
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buffer.getvalue()


def test_extract_pages_reads_real_pdf(tmp_path):
    pdf_bytes = _make_test_pdf(["Slide one: airway management basics.", "Slide two: propofol dosing."])
    pdf_path = tmp_path / "test_deck.pdf"
    pdf_path.write_bytes(pdf_bytes)

    pages = extract_pages(str(pdf_path))

    assert len(pages) == 2
    assert pages[0][0] == 1
    assert "airway management" in pages[0][1]
    assert pages[1][0] == 2
    assert "propofol dosing" in pages[1][1]
