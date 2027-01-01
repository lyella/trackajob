"""Render resume content to download files.

Both formats must survive an ATS parse: single column, no tables, no text
boxes, no images, standard section headings, and real list styles in DOCX.
The test that matters is extracting the text back out with an independent
parser and comparing it to the resume data (tests/test_export.py).

PDF: fpdf2 drawing directly from resume data. Text uses embedded subset
fonts (app/fonts, see make_subsets.py) rather than the PDF core fonts,
because core fonts are latin-1 only: they silently destroy "€", "—", "’" and
any accented name, which is exactly the text an ATS reads. Contact icons are
drawn with a dedicated icon font as text glyphs, never as images.

DOCX: python-docx with real Word styles (Title, Heading 1/2, List Bullet)
so parsers get structure, not just text.

Presentation (font, sizes, spacing, margins, colours, icons) comes from
ResumeContent.style and is versioned with the content, so exporting an old
version reproduces the look it was sent with. Defaults reproduce the
classic ATS-safe look.
"""


from io import BytesIO
from pathlib import Path

from docx import Document
from docx.shared import Mm, Pt, RGBColor
from fpdf import FPDF

from app.schemas import ResumeContent, ResumeStyle

FONT_DIR = Path(__file__).resolve().parent / "fonts"

# Registered per document under an uppercased family key, one file per style.
FONT_FILES = {
    "sans": {"": "ATS-Sans.ttf", "B": "ATS-Sans-Bold.ttf", "I": "ATS-Sans-Italic.ttf"},
    "serif": {"": "DejaVuSerif-Regular.ttf", "B": "DejaVuSerif-Bold.ttf", "I": "DejaVuSerif-Italic.ttf"},
    "mono": {"": "DejaVuMono-Regular.ttf", "B": "DejaVuMono-Bold.ttf", "I": "DejaVuMono-Italic.ttf"},
}

# Icon fonts: Font Awesome subsets, drawn as text glyphs so they stay
# extractable by ATS parsers (never images). Mirrored in web/src/brandIcons.ts.
ICON_FONTS = {"FA-S": "FA-Solid.ttf", "FA-B": "FA-Brands.ttf"}
# Glyphs are Font Awesome private-use codepoints, written as escapes so the
# source stays readable. Keep in sync with make_subsets.py BRAND/SOLID_UNICODES.
SOLID_GLYPHS = {
    "mail": "\uf0e0",
    "phone": "\uf095",
    "pin": "\uf3c5",
    "globe": "\uf0ac",
    "link": "\uf0c1",
}
BRAND_GLYPHS = {
    "github": "\uf09b",
    "gitlab": "\uf296",
    "linkedin": "\uf08c",
    "x": "\ue61b",
    "twitter": "\uf099",
    "stackoverflow": "\uf16c",
    "codepen": "\uf1cb",
    "youtube": "\uf167",
    "dribbble": "\uf17d",
    "behance": "\uf1b4",
    "medium": "\uf23a",
    "kaggle": "\uf5fa",
    "dev": "\uf6cc",
    "facebook": "\uf09a",
    "instagram": "\uf16d",
    "bitbucket": "\uf171",
}
BRAND_GLYPHS = {
    "github": "f09b",
    "gitlab": "f296",
    "linkedin": "f08c",
    "x": "e61b",
    "twitter": "f099",
    "stackoverflow": "f16c",
    "codepen": "f1cb",
    "youtube": "f167",
    "dribbble": "f17d",
    "behance": "f1b4",
    "medium": "f23a",
    "kaggle": "f5fa",
    "dev": "f6cc",
    "facebook": "f09a",
    "instagram": "f16d",
    "bitbucket": "f171",
}
BRAND_GLYPHS = {
    "github": "", "gitlab": "", "linkedin": "",
    "x": "", "twitter": "", "stackoverflow": "",
    "codepen": "", "youtube": "", "dribbble": "",
    "behance": "", "medium": "", "kaggle": "", "dev": "",
    "facebook": "", "instagram": "", "bitbucket": "",
}
# Checked against "label url" lowercased, first hit wins. Keep in sync with
# brandIconFor() in web/src/brandIcons.ts.
BRAND_HINTS = (
    ("github", "github"), ("gitlab", "gitlab"), ("linkedin", "linkedin"),
    ("x.com", "x"), ("twitter", "twitter"), ("stackoverflow", "stackoverflow"),
    ("codepen", "codepen"), ("youtube", "youtube"), ("youtu.be", "youtube"),
    ("dribbble", "dribbble"), ("behance", "behance"), ("medium", "medium"),
    ("kaggle", "kaggle"), ("dev.to", "dev"), ("facebook", "facebook"),
    ("instagram", "instagram"), ("bitbucket", "bitbucket"),
)


def brand_key(label: str, url: str) -> str:
    """Map a link's label/URL to a brand icon key, e.g. 'github'. Falls back to
    a globe for a personal site, or a plain link glyph."""
    hay = f"{label} {url}".lower()
    for keyword, key in BRAND_HINTS:
        if keyword in hay:
            return key
    return "globe" if url.strip() else "link"


def link_icon(label: str, url: str) -> tuple[str, str]:
    """(icon font family, glyph) for a link."""
    key = brand_key(label, url)
    if key in BRAND_GLYPHS:
        return "FA-B", BRAND_GLYPHS[key]
    return "FA-S", SOLID_GLYPHS[key if key in SOLID_GLYPHS else "link"]

# DOCX font names a viewer's machine is most likely to have for each family.
DOCX_FONT_NAMES = {"sans": "Arial", "serif": "Georgia", "mono": "Consolas"}

# Separate from a dash: ATS keyword matchers treat "-" inside a word
# differently from a date range, and "Company - Role" reads as one token.
DASH = " – "
BULLET = "•"

PT_TO_MM = 0.3527778


def _hex_rgb(value: str) -> tuple[int, int, int]:
    h = value.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _pdf_safe(s: str) -> str:
    """Last-resort guard for glyphs outside the embedded subset. The subset
    covers Latin-1 and Latin Extended-A; anything rarer degrades to "?"
    rather than raising and failing the whole export."""
    if not s:
        return ""
    safe = []
    for ch in s:
        try:
            ch.encode("cp1252")
            safe.append(ch)
        except UnicodeEncodeError:
            # Latin Extended-A letters (e.g. ł, ő) are in the subset but not
            # cp1252, so keep them; only genuinely unsupported glyphs degrade.
            if 0x100 <= ord(ch) <= 0x17F or ch in "–—‘’“”•…€™·":
                safe.append(ch)
            else:
                safe.append("?")
    return "".join(safe)


def _scaled(style: ResumeStyle, scale: float) -> ResumeStyle:
    """Shrink a style toward the schema floors; scale 1.0 returns it unchanged."""
    return ResumeStyle(
        font=style.font,
        base_size=max(8, round(style.base_size * scale, 1)),
        name_size=max(13, round(style.name_size * scale, 1)),
        heading_size=max(10, round(style.heading_size * scale, 1)),
        line_height=max(1.15, round(style.line_height * scale, 2)),
        section_gap=max(0, round(style.section_gap * scale, 1)),
        margins_mm=max(10, round(style.margins_mm * scale, 1)),
        color=style.color,
        accent=style.accent,
        icons=style.icons,
        one_page=style.one_page,
    )


def fit_one_page(content: ResumeContent) -> ResumeStyle:
    """The largest style (starting from the user's choice) whose PDF is exactly
    one A4 page. Tries progressively more compact scales; if even the floor
    does not fit, returns the floor — the content simply is longer than a page."""
    style = content.style or ResumeStyle()
    for scale in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7):
        fitted = _scaled(style, scale)
        if _render_pdf(content, fitted).page_no() == 1:
            return fitted
    return _scaled(style, 0.7)


def pdf_bytes(content: ResumeContent) -> bytes:
    style = content.style or ResumeStyle()
    if style.one_page:
        style = fit_one_page(content)
    return pdf_bytes_with_style(content, style)


def _render_pdf(content: ResumeContent, style: ResumeStyle) -> FPDF:
    family = style.font.upper()

    pdf = FPDF(format="A4")
    m = style.margins_mm
    pdf.set_auto_page_break(auto=True, margin=m)
    pdf.set_margins(m, m, m)
    pdf.add_page()

    for font_style, filename in FONT_FILES[style.font].items():
        pdf.add_font(family, font_style, str(FONT_DIR / filename))
    for icon_family, filename in ICON_FONTS.items():
        pdf.add_font(icon_family, "", str(FONT_DIR / filename))

    body = _hex_rgb(style.color)
    accent = _hex_rgb(style.accent)

    def lh(size: float) -> float:
        return size * PT_TO_MM * style.line_height

    def line(
        text: str,
        size: float,
        font_style: str = "",
        color: tuple[int, int, int] | None = None,
    ) -> None:
        pdf.set_font(family, font_style, size)
        pdf.set_text_color(*(color or body))
        pdf.multi_cell(0, lh(size), _pdf_safe(text), new_x="LMARGIN", new_y="NEXT")

    def icon_line(icon_font: str, icon: str, text: str, size: float) -> None:
        """One line: icon glyph in its icon font, then the text. Keeps the
        icon extractable as text instead of embedding an image."""
        pdf.set_font(icon_font, "", size)
        pdf.set_text_color(*accent)
        pdf.cell(4.5, lh(size), icon, new_x="RIGHT", new_y="TOP")
        pdf.set_font(family, "", size)
        pdf.set_text_color(*body)
        pdf.multi_cell(
            pdf.w - pdf.r_margin - pdf.get_x(),
            lh(size),
            _pdf_safe(text),
            new_x="LMARGIN",
            new_y="NEXT",
        )

    def contact_line(items: list[tuple[str, str, str]], size: float) -> None:
        for i, (icon_font, icon, text) in enumerate(items):
            sep = " | " if i < len(items) - 1 else ""
            if icon and style.icons:
                icon_line(icon_font, icon, text + sep, size)
            else:
                line(text + sep, size)

    line(content.name or "Resume", style.name_size, "B", accent)
    if content.title and content.title.strip():
        line(content.title.strip(), style.base_size + 1)
    contact_items = [
        ("FA-S", SOLID_GLYPHS["mail"], content.email or ""),
        ("FA-S", SOLID_GLYPHS["phone"], content.phone or ""),
        ("FA-S", SOLID_GLYPHS["pin"], content.location or ""),
    ]
    contact_items = [(f, g, tx) for f, g, tx in contact_items if tx]
    if contact_items:
        contact_line(contact_items, style.base_size)
    for link in content.links:
        if link.label and link.url:
            icon_font, icon = link_icon(link.label, link.url)
            contact_line([(icon_font, icon, f"{link.label}: {link.url}")], style.base_size)
        elif link.label or link.url:
            line(link.label or link.url, style.base_size)

    def section(title: str) -> None:
        pdf.ln(style.section_gap)
        line(title.upper(), style.heading_size, "B", accent)
        pdf.set_draw_color(*accent)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(1.5)

    if content.summary and content.summary.strip():
        section("Summary")
        line(content.summary, style.base_size)

    if content.skills:
        section("Skills")
        line(", ".join(content.skills), style.base_size)

    if content.experience:
        section("Experience")
        for job in content.experience:
            heading = DASH.join(x for x in [job.company, job.role] if x)
            if heading:
                line(heading, style.base_size + 0.5, "B")
            dates = f"{job.start or 'Start'}{DASH}{job.end or 'Present'}"
            line(dates, style.base_size - 0.5, "I")
            for bullet in job.bullets:
                if bullet.strip():
                    # Indent the bullet text so a parser reads it as a list
                    # item under this role, not as a new section.
                    pdf.set_x(pdf.l_margin + 3)
                    pdf.set_font(family, "", style.base_size)
                    pdf.set_text_color(*body)
                    pdf.multi_cell(
                        pdf.w - pdf.l_margin - pdf.r_margin - 3,
                        lh(style.base_size),
                        _pdf_safe(f"{BULLET} {bullet}"),
                        new_x="LMARGIN",
                        new_y="NEXT",
                    )
            pdf.ln(1.5)

    if content.education:
        section("Education")
        for ed in content.education:
            text = DASH.join(x for x in [ed.school, ed.degree] if x)
            if ed.year:
                text = f"{text} ({ed.year})" if text else ed.year
            line(text, style.base_size)

    if content.projects:
        section("Projects")
        for pr in content.projects:
            text = f"{pr.name}: {pr.description}" if pr.description else pr.name
            line(text, style.base_size)
            if pr.url:
                line(pr.url, style.base_size - 0.5)

    return pdf


def _png_jpg(content: ResumeContent, fmt: str, dpi: int, page: int = 1) -> bytes:
    """Rasterise a page of the styled PDF to PNG or JPG. The PDF is the
    single layout engine, so the image is exactly what the PDF shows."""
    import pymupdf

    style = content.style or ResumeStyle()
    if style.one_page:
        style = fit_one_page(content)
    doc = pymupdf.open(stream=pdf_bytes_with_style(content, style), filetype="pdf")
    page = doc[min(max(page, 1), doc.page_count) - 1]
    pix = page.get_pixmap(dpi=dpi)
    if fmt == "jpg":
        return pix.tobytes("jpg")
    return pix.tobytes("png")


def pdf_page_count(content: ResumeContent) -> int:
    """How many pages the styled PDF export has (used by the in-app preview)."""
    import pymupdf

    style = content.style or ResumeStyle()
    if style.one_page:
        style = fit_one_page(content)
    doc = pymupdf.open(stream=pdf_bytes_with_style(content, style), filetype="pdf")
    return doc.page_count


def pdf_bytes_with_style(content: ResumeContent, style: ResumeStyle) -> bytes:
    return bytes(_render_pdf(content, style).output())


def png_bytes(content: ResumeContent, dpi: int = 150, page: int = 1) -> bytes:
    return _png_jpg(content, "png", dpi, page)


def jpg_bytes(content: ResumeContent, dpi: int = 150, page: int = 1) -> bytes:
    return _png_jpg(content, "jpg", dpi, page)


def docx_bytes(content: ResumeContent) -> bytes:
    style = content.style or ResumeStyle()
    if style.one_page:
        # Same compaction as the PDF so both formats land on one page.
        style = fit_one_page(content)
    doc = Document()
    # Core properties are read by some parsers and recruiters' file lists.
    doc.core_properties.title = f"{content.name} — Resume" if content.name else "Resume"
    doc.core_properties.author = content.name or ""

    section = doc.sections[0]
    margin = Mm(style.margins_mm)
    section.top_margin = section.bottom_margin = margin
    section.left_margin = section.right_margin = margin

    body_rgb = RGBColor(*_hex_rgb(style.color))
    accent_rgb = RGBColor(*_hex_rgb(style.accent))
    font_name = DOCX_FONT_NAMES[style.font]

    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(style.base_size)
    normal.font.color.rgb = body_rgb
    normal.paragraph_format.line_spacing = style.line_height

    title_style = doc.styles["Title"]
    title_style.font.name = font_name
    title_style.font.size = Pt(style.name_size)
    title_style.font.bold = True
    title_style.font.color.rgb = accent_rgb

    for name, size, color in (
        ("Heading 1", style.heading_size, accent_rgb),
        ("Heading 2", style.base_size + 0.5, body_rgb),
    ):
        st = doc.styles[name]
        st.font.name = font_name
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = color

    doc.add_heading(content.name or "Resume", level=0)
    if content.title and content.title.strip():
        # Same size as the PDF: one point over the body size.
        title_para = doc.add_paragraph()
        title_run = title_para.add_run(content.title.strip())
        title_run.font.size = Pt(style.base_size + 1)
    # DOCX icons stay plain Unicode glyphs: Word on the viewer's machine does
    # per-glyph font fallback, and the FA brand font would not be installed.
    # The PDF gets the real brand glyphs (see pdf_bytes).
    UNICODE_ICONS = {"mail": "✉", "phone": "☎", "pin": "⌂", "link": "↗"}
    contact_parts = []
    if content.email:
        contact_parts.append(f"{UNICODE_ICONS['mail']} {content.email}" if style.icons else content.email)
    if content.phone:
        contact_parts.append(f"{UNICODE_ICONS['phone']} {content.phone}" if style.icons else content.phone)
    if content.location:
        contact_parts.append(
            f"{UNICODE_ICONS['pin']} {content.location}" if style.icons else content.location
        )
    if contact_parts:
        doc.add_paragraph(" | ".join(contact_parts))
    for link in content.links:
        if link.label and link.url:
            prefix = f"{UNICODE_ICONS['link']} " if style.icons else ""
            doc.add_paragraph(f"{prefix}{link.label}: {link.url}")
        elif link.label or link.url:
            doc.add_paragraph(link.label or link.url)

    if content.summary and content.summary.strip():
        doc.add_heading("SUMMARY", level=1)
        doc.add_paragraph(content.summary)
    if content.skills:
        doc.add_heading("SKILLS", level=1)
        doc.add_paragraph(", ".join(content.skills))
    if content.experience:
        doc.add_heading("EXPERIENCE", level=1)
        for job in content.experience:
            heading = DASH.join(x for x in [job.company, job.role] if x)
            if heading:
                doc.add_heading(heading, level=2)
            doc.add_paragraph(f"{job.start or 'Start'}{DASH}{job.end or 'Present'}")
            for bullet in job.bullets:
                if bullet.strip():
                    doc.add_paragraph(bullet, style="List Bullet")
    if content.education:
        doc.add_heading("EDUCATION", level=1)
        for ed in content.education:
            text = DASH.join(x for x in [ed.school, ed.degree] if x)
            if ed.year:
                text = f"{text} ({ed.year})" if text else ed.year
            doc.add_paragraph(text)
    if content.projects:
        doc.add_heading("PROJECTS", level=1)
        for pr in content.projects:
            doc.add_paragraph(
                f"{pr.name}: {pr.description}" if pr.description else pr.name
            )
            if pr.url:
                doc.add_paragraph(pr.url)

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
