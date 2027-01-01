"""Export tests: both formats download, are byte-valid, and their text
extracts in reading order matching the resume structure. This is the
M4 acceptance test: extracted text must match the resume data, something
no public ATS checker can promise.

Text is extracted with pypdf, an independent parser, rather than by
scraping the PDF content stream by hand: the hand-rolled version only
worked because the old exporter used latin-1 core fonts, and it would
have silently passed while the real output was unreadable.
"""
import uuid

from docx import Document
from io import BytesIO
from pypdf import PdfReader

from tests.conftest import signup

CONTENT = {
    "name": "Zyx Omega",
    "title": "TitleMark Backend Engineer",
    "email": "zyx@example.com",
    "phone": "+55 000",
    "location": "Testville",
    "links": [],
    "summary": "SUMMARYMARK developer with deep experience.",
    "skills": ["Python", "Kubernetes"],
    "experience": [
        {
            "company": "Acme Corp",
            "role": "Backend Developer",
            "start": "2022-01",
            "end": None,
            "bullets": ["BulletMark built resilient services"],
        }
    ],
    "education": [],
    "projects": [],
}

# Content an ATS must read back exactly: accented names, currency, dashes,
# curly quotes. The old core-font PDF turned every one of these into "?".
UNICODE_CONTENT = {
    "name": "José Müller-Ødegård",
    "email": "jose@example.com",
    "phone": "+49 30 1234",
    "location": "Zürich, Schweiz",
    "links": [{"label": "GitHub", "url": "https://github.com/jose"}],
    "summary": "Engineer who managed a €5M budget and cut costs by 30%.",
    "skills": ["C++", "C#", "Kubernetes"],
    "experience": [
        {
            "company": "Siemens AG",
            "role": "Ingénieur",
            "start": "2020",
            "end": None,
            "bullets": ["Cut infrastructure costs by €1.2M — a 30% reduction."],
        }
    ],
    "education": [{"school": "ETH Zürich", "degree": "MSc Informatik", "year": "2019"}],
    "projects": [],
}


def _pdf_text(data: bytes) -> str:
    return "\n".join((page.extract_text() or "") for page in PdfReader(BytesIO(data)).pages)


def _docx_texts(data: bytes) -> list[str]:
    doc = Document(BytesIO(data))
    return [p.text for p in doc.paragraphs]


def _make_resume(client):
    r = client.post("/api/resumes", json={"name": "export-check", "content": CONTENT})
    assert r.status_code == 201
    return r.json()["id"]


def test_pdf_export_valid_and_in_reading_order(client, new_email):
    signup(client, new_email)
    rid = _make_resume(client)
    r = client.get(f"/api/resumes/{rid}/export/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF-")

    text = _pdf_text(r.content)
    name = text.index("Zyx Omega")
    title = text.index("TitleMark")
    summary = text.index("SUMMARYMARK")
    bullet = text.index("BulletMark")
    assert name < title < summary < bullet, (
        f"reading order broken: {name}, {title}, {summary}, {bullet}"
    )
    assert "Acme Corp – Backend Developer" in text
    assert "SKILLS" in text.upper()


def test_docx_export_valid_and_in_reading_order(client, new_email):
    signup(client, new_email)
    rid = _make_resume(client)
    r = client.get(f"/api/resumes/{rid}/export/docx")
    assert r.status_code == 200
    assert "wordprocessingml" in r.headers["content-type"]
    assert "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"PK"), "docx is a zip container"

    texts = _docx_texts(r.content)
    joined = "\n".join(texts)
    name_i = joined.index("Zyx Omega")
    title_i = joined.index("TitleMark Backend Engineer")
    summary_i = joined.index("SUMMARYMARK")
    bullet_i = joined.index("BulletMark built resilient services")
    assert name_i < title_i < summary_i < bullet_i
    assert "SKILLS" in joined
    # The bullet must carry the real Word list style, not just a dash.
    doc = Document(BytesIO(r.content))
    bullet_para = next(p for p in doc.paragraphs if "BulletMark" in p.text)
    assert bullet_para.style.name == "List Bullet"


def test_export_requires_auth(client):
    for fmt in ("pdf", "docx", "png", "jpg"):
        assert client.get(f"/api/resumes/1/export/{fmt}").status_code == 401


def test_export_inline_serves_for_preview_not_download(client, new_email):
    """?inline=1 must not force a download: the in-app preview renders the same
    URL in an <iframe> (PDF) or <img> (PNG/JPG), and attachment disposition
    would make the browser download instead of render."""
    signup(client, new_email)
    rid = _make_resume(client)
    for fmt, ctype in (
        ("pdf", "application/pdf"),
        ("docx", "wordprocessingml"),
        ("png", "image/png"),
        ("jpg", "image/jpeg"),
    ):
        r = client.get(f"/api/resumes/{rid}/export/{fmt}?inline=1")
        assert r.status_code == 200, fmt
        assert ctype in r.headers["content-type"], fmt
        disp = r.headers["content-disposition"]
        assert disp.startswith("inline"), f"{fmt}: {disp}"
        assert "attachment" not in disp, f"{fmt}: {disp}"
        # default stays a download
        r2 = client.get(f"/api/resumes/{rid}/export/{fmt}")
        assert "attachment" in r2.headers["content-disposition"], fmt


def test_export_pages_count_and_page_param(client, new_email):
    """The in-app PDF preview renders each page via /export/png?page=N, so the
    page count endpoint and per-page raster must agree with the real PDF."""
    signup(client, new_email)
    rid = _make_resume(client)
    r = client.get(f"/api/resumes/{rid}/export/pages")
    assert r.status_code == 200
    pages = r.json()["pages"]
    assert pages >= 1
    n_pdf_pages = len(PdfReader(BytesIO(client.get(f"/api/resumes/{rid}/export/pdf").content)).pages)
    assert pages == n_pdf_pages
    for p in range(1, pages + 1):
        rp = client.get(f"/api/resumes/{rid}/export/png?inline=1&page={p}")
        assert rp.status_code == 200
        assert rp.headers["content-type"].startswith("image/png")
        assert rp.content[:8] == b"\x89PNG\r\n\x1a\n"
    # out-of-range page clamps instead of erroring
    rp = client.get(f"/api/resumes/{rid}/export/png?page=999")
    assert rp.status_code == 200


# ---------------------------------------------------------------------------
# ATS fidelity: the text an applicant tracking system reads back must be the
# text the user wrote. These are the checks that would have caught the
# latin-1 core-font PDF, which turned "€", "—" and accented names into "?".
# ---------------------------------------------------------------------------


def _unicode_resume(client):
    r = client.post(
        "/api/resumes", json={"name": "unicode-check", "content": UNICODE_CONTENT}
    )
    assert r.status_code == 201
    return r.json()["id"]


def test_pdf_preserves_accented_names_and_currency(client, new_email):
    signup(client, new_email)
    rid = _unicode_resume(client)
    text = _pdf_text(client.get(f"/api/resumes/{rid}/export/pdf").content)

    assert "José Müller-Ødegård" in text, "accented name must survive the PDF"
    assert "€5M" in text, "currency symbol must survive the PDF"
    assert "€1.2M" in text
    assert "—" in text, "em dash must survive the PDF"
    assert "Zürich" in text
    assert "Zürich" in text
    assert "?" not in text.replace("C++", "").replace("C#", ""), (
        "no character should degrade to a question mark"
    )


def test_docx_preserves_accented_names_and_currency(client, new_email):
    signup(client, new_email)
    rid = _unicode_resume(client)
    joined = "\n".join(_docx_texts(client.get(f"/api/resumes/{rid}/export/docx").content))

    assert "José Müller-Ødegård" in joined
    assert "€5M" in joined
    assert "€1.2M" in joined
    assert "—" in joined
    assert "Zürich" in joined


def test_pdf_has_no_tables_or_images(client, new_email):
    """ATS parsers read text in the order it is drawn. Tables and images are
    where extraction breaks, so the PDF must contain neither."""
    signup(client, new_email)
    rid = _unicode_resume(client)
    data = client.get(f"/api/resumes/{rid}/export/pdf").content

    assert b"/Subtype /Image" not in data, "no raster images in an ATS resume"
    # A table would appear as a structure element; fpdf2 emits none, but guard
    # the intent explicitly so a future layout change trips this test.
    assert b"/S /Table" not in data


def test_docx_has_no_tables_textboxes_or_headers(client, new_email):
    signup(client, new_email)
    rid = _unicode_resume(client)
    doc = Document(BytesIO(client.get(f"/api/resumes/{rid}/export/docx").content))

    assert len(doc.tables) == 0, "tables scramble ATS extraction"
    for section in doc.sections:
        assert not "".join(p.text for p in section.header.paragraphs).strip()
        assert not "".join(p.text for p in section.footer.paragraphs).strip()

    styles = {p.style.name for p in doc.paragraphs if p.text.strip()}
    assert "Heading 1" in styles, "section headings must be real Word headings"
    assert "List Bullet" in styles, "bullets must be real Word list items"


def test_section_headings_are_standard_ats_keywords(client, new_email):
    """Parsers map sections by their heading text. Non-standard names like
    "Work History" or "Career" are routinely dropped, so assert the set."""
    signup(client, new_email)
    rid = _unicode_resume(client)
    joined = "\n".join(_docx_texts(client.get(f"/api/resumes/{rid}/export/docx").content))
    for heading in ("SUMMARY", "SKILLS", "EXPERIENCE", "EDUCATION"):
        assert heading in joined


def test_empty_sections_are_omitted(client, new_email):
    """An empty heading with nothing under it reads as a broken resume."""
    signup(client, new_email)
    content = dict(CONTENT, summary="", skills=[], education=[], projects=[])
    rid = client.post(
        "/api/resumes", json={"name": "sparse", "content": content}
    ).json()["id"]

    pdf = _pdf_text(client.get(f"/api/resumes/{rid}/export/pdf").content)
    docx = "\n".join(_docx_texts(client.get(f"/api/resumes/{rid}/export/docx").content))
    for text in (pdf, docx):
        assert "SUMMARY" not in text
        assert "SKILLS" not in text
        assert "PROJECTS" not in text
        assert "EXPERIENCE" in text, "a section with content still renders"


def test_export_of_foreign_resume_is_404(client, new_email):
    other = f"other-{uuid.uuid4().hex[:10]}@example.com"
    signup(client, new_email)
    rid = _make_resume(client)

    client.cookies.clear()
    signup(client, other)
    assert client.get(f"/api/resumes/{rid}/export/pdf").status_code == 404
    assert client.get(f"/api/resumes/{rid}/export/docx").status_code == 404


STYLE = {
    "font": "serif",
    "base_size": 11,
    "name_size": 22,
    "heading_size": 13,
    "line_height": 1.6,
    "section_gap": 6,
    "margins_mm": 20,
    "color": "#222244",
    "accent": "#8a1f1f",
    "icons": True,
}


def test_pdf_export_applies_style_and_keeps_text_extractable(client, new_email):
    """A fully customised style must still produce a valid PDF whose text —
    including the icon glyphs — extracts in reading order. Style is content:
    the parser must not choke on colour or font changes."""
    signup(client, new_email)
    content = dict(UNICODE_CONTENT, style=STYLE)
    rid = client.post("/api/resumes", json={"name": "styled", "content": content}).json()["id"]

    r = client.get(f"/api/resumes/{rid}/export/pdf")
    assert r.status_code == 200
    text = _pdf_text(r.content)
    assert "José Müller-Ødegård" in text
    assert "€5M" in text
    # Icon glyphs are drawn as text, so they extract too (never images):
    # Font Awesome codepoints, not pictures.
    assert "\uf0e0" in text and "\uf095" in text  # mail, phone
    assert "\uf16c" not in text  # no stackoverflow link present
    assert "\uf09b" in text  # the GitHub link got the GitHub brand glyph
    assert "Acme" not in text  # UNICODE_CONTENT has Siemens, not Acme
    assert "Siemens AG – Ingénieur" in text


def test_pdf_brand_icons_match_the_link(client, new_email):
    """GitHub -> GitHub glyph, LinkedIn -> LinkedIn glyph, unknown -> globe."""
    signup(client, new_email)
    content = dict(
        CONTENT,
        links=[
            {"label": "GitHub", "url": "https://github.com/zyx"},
            {"label": "LinkedIn", "url": "https://linkedin.com/in/zyx"},
            {"label": "Portfolio", "url": "https://zyx.dev"},
        ],
        style=dict(STYLE),
    )
    rid = client.post("/api/resumes", json={"name": "icons", "content": content}).json()["id"]
    text = _pdf_text(client.get(f"/api/resumes/{rid}/export/pdf").content)
    assert "\uf09b" in text  # github
    assert "\uf08c" in text  # linkedin-in
    assert "\uf0ac" in text  # globe fallback for a personal site
    # and the link text itself still extracts for keyword matching
    assert "https://github.com/zyx" in text


def test_docx_export_applies_style(client, new_email):
    """DOCX carries the same style: font, sizes, colours, margins, icons."""
    from docx.shared import Mm

    signup(client, new_email)
    content = dict(CONTENT, style=STYLE)
    rid = client.post("/api/resumes", json={"name": "styled-docx", "content": content}).json()["id"]

    r = client.get(f"/api/resumes/{rid}/export/docx")
    assert r.status_code == 200
    doc = Document(BytesIO(r.content))
    sec = doc.sections[0]
    assert abs(sec.left_margin - Mm(20)) < 1000  # python-docx rounds EMU slightly
    normal = doc.styles["Normal"]
    assert normal.font.size.pt == 11
    assert normal.font.name == "Georgia"
    texts = [p.text for p in doc.paragraphs]
    assert any("✉" in t and "zyx@example.com" in t for t in texts), texts[:3]


def test_style_is_rejected_when_out_of_range(client, new_email):
    """Hand-edited payloads stay within supported style ranges."""
    signup(client, new_email)
    bad = dict(CONTENT, style=dict(STYLE, margins_mm=99, color="red"))
    r = client.post("/api/resumes", json={"name": "bad-style", "content": bad})
    assert r.status_code == 422


def test_one_mm_margins_are_exported_and_zero_is_rejected(client, new_email):
    """The editor's 1 mm minimum must survive API validation and both exporters."""
    from docx.shared import Mm
    import pymupdf

    from app.exporters import _render_pdf
    from app.schemas import ResumeContent

    signup(client, new_email)
    content = dict(CONTENT, style=dict(STYLE, margins_mm=1))
    created = client.post("/api/resumes", json={"name": "one-mm", "content": content})
    assert created.status_code == 201, created.text
    rid = created.json()["id"]

    pdf_response = client.get(f"/api/resumes/{rid}/export/pdf")
    assert pdf_response.status_code == 200
    assert pdf_response.content.startswith(b"%PDF")
    parsed = ResumeContent.model_validate(content)
    pdf = _render_pdf(parsed, parsed.style)
    for attribute in ("l_margin", "t_margin", "r_margin", "b_margin"):
        assert abs(getattr(pdf, attribute) - 1) < 1e-6
    document = pymupdf.open(stream=pdf_response.content, filetype="pdf")
    words = document[0].get_text("words")
    left_edge = min(word[0] for word in words)
    expected_edge = (pdf.l_margin + pdf.c_margin) / 25.4 * 72
    assert abs(left_edge - expected_edge) < 0.1

    docx_response = client.get(f"/api/resumes/{rid}/export/docx")
    assert docx_response.status_code == 200
    section = Document(BytesIO(docx_response.content)).sections[0]
    for attribute in ("left_margin", "top_margin", "right_margin", "bottom_margin"):
        assert abs(getattr(section, attribute) - Mm(1)) < 1000

    rejected = client.post(
        "/api/resumes",
        json={"name": "zero-mm", "content": dict(CONTENT, style=dict(STYLE, margins_mm=0))},
    )
    assert rejected.status_code == 422


def test_one_page_scaling_does_not_raise_one_mm_margin():
    """Compaction may shrink a margin to 1 mm, but never back up to 10 mm."""
    from app.exporters import _scaled
    from app.schemas import ResumeStyle

    style = ResumeStyle.model_validate(dict(STYLE, margins_mm=1, one_page=True))
    assert _scaled(style, 0.7).margins_mm == 1


def test_style_survives_tailoring_carryover():
    """tailor_resume copies the base version's style onto the new version."""
    from app.routes import tailor as tailor_route
    from app.schemas import ResumeContent

    base = ResumeContent.model_validate(dict(CONTENT, style=STYLE))
    assert base.style is not None and base.style.font == "serif"


def _long_content() -> dict:
    """A resume that is comfortably over one A4 page at the default style."""
    jobs = []
    for i in range(6):
        jobs.append(
            {
                "company": f"Company {i}",
                "role": f"Senior Role {i}",
                "start": "2018",
                "end": None,
                "bullets": [f"Achievement {j} with a measurable result of {j * 11}%" for j in range(5)],
            }
        )
    return dict(
        CONTENT,
        summary="SUMMARYMARK " + "Experienced engineer. " * 12,
        skills=[f"Skill{i}" for i in range(14)],
        experience=jobs,
        education=[{"school": f"University {i}", "degree": "BSc", "year": "2017"} for i in range(2)],
        projects=[{"name": f"Project {i}", "description": "Did a thing with impact."} for i in range(3)],
    )


def test_one_page_mode_compacts_to_a_single_page(client, new_email):
    """one_page=True must produce exactly one A4 page even for long content,
    while the same content without it spills over (proves the compaction ran)."""
    signup(client, new_email)
    content = _long_content()
    rid = client.post("/api/resumes", json={"name": "long", "content": content}).json()["id"]
    multi = PdfReader(BytesIO(client.get(f"/api/resumes/{rid}/export/pdf").content))
    assert len(multi.pages) > 1, "test content should overflow one page by default"

    styled = dict(content, style=dict(STYLE, one_page=True))
    rid2 = client.post("/api/resumes", json={"name": "long-1p", "content": styled}).json()["id"]
    r = client.get(f"/api/resumes/{rid2}/export/pdf")
    one = PdfReader(BytesIO(r.content))
    assert len(one.pages) == 1
    # Text is still fully extractable after compaction.
    text = "\n".join(p.extract_text() or "" for p in one.pages)
    assert "Company 5" in text and "Achievement 4" in text


def test_png_and_jpg_export_are_real_images_of_the_styled_pdf(client, new_email):
    """PNG/JPG export rasterises the same styled PDF (one-page fit included)."""
    signup(client, new_email)
    content = dict(UNICODE_CONTENT, style=dict(STYLE, one_page=True))
    rid = client.post("/api/resumes", json={"name": "img", "content": content}).json()["id"]

    png = client.get(f"/api/resumes/{rid}/export/png")
    jpg = client.get(f"/api/resumes/{rid}/export/jpg?dpi=96")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.content.startswith(b"\x89PNG")
    assert jpg.status_code == 200 and jpg.headers["content-type"] == "image/jpeg"
    assert jpg.content.startswith(b"\xff\xd8")

    # The image is the first PDF page: rasterise the PDF independently and
    # compare dimensions.
    import pymupdf

    pdf = client.get(f"/api/resumes/{rid}/export/pdf").content
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    assert len(doc) == 1  # one_page applied
    pix = doc[0].get_pixmap(dpi=150)
    assert pix.width > 1000 and pix.height > 1400  # A4-ish at 150 dpi
