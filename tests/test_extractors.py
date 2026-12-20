"""Tests for PDF style extraction and dual-mode (PDF & folder) content ingestion."""

from pathlib import Path

import docx
import pymupdf as fitz
from PIL import Image

from autocraft.extractors.content_ingest import ingest_content
from autocraft.extractors.pdf_style import extract_style_from_pdfs
from autocraft.schemas.document_settings import get_preset


def _make_sample_png(path: Path, size: tuple[int, int] = (320, 200), color: tuple[int, int, int] = (40, 100, 160)) -> Path:
    img = Image.new("RGB", size, color)
    img.save(path)
    return path


def _make_synthetic_reference_pdf(pdf_path: Path, img_path: Path) -> Path:
    """Create a 4-page A5 synthetic Gemeindebrief reference PDF."""
    doc = fitz.open()
    w, h = 419.53, 595.28  # A5 in pt
    accent_rgb = (0x1F / 255.0, 0x4E / 255.0, 0x79 / 255.0)

    for page_num in range(4):
        page = doc.new_page(width=w, height=h)
        # Accent header bar
        page.draw_rect(fitz.Rect(36, 28, w - 36, 36), fill=accent_rgb, color=accent_rgb)
        # Heading
        page.insert_text((36, 62), f"Gemeindebrief Artikel {page_num + 1}", fontsize=16, color=accent_rgb)
        # Two-column body text
        col_text = (
            "Liebe Gemeinde, wir laden herzlich ein zu unseren Gottesdiensten und "
            "Veranstaltungen im kommenden Quartal. Alle Termine finden Sie im Innenteil."
        )
        page.insert_textbox(fitz.Rect(36, 80, 198, 360), col_text * 3, fontsize=9.5, color=(0, 0, 0))
        page.insert_textbox(fitz.Rect(216, 80, 383, 360), col_text * 3, fontsize=9.5, color=(0, 0, 0))
        if page_num == 0:
            page.insert_image(fitz.Rect(36, 380, 383, 540), filename=str(img_path))

    doc.save(pdf_path)
    doc.close()
    return pdf_path


def test_pdf_style_extraction(tmp_path: Path) -> None:
    img_path = _make_sample_png(tmp_path / "photo.png")
    ref_pdf = _make_synthetic_reference_pdf(tmp_path / "ref_issue.pdf", img_path)
    settings = get_preset("a5-booklet")

    renders_dir = tmp_path / "style_refs"
    profile = extract_style_from_pdfs([ref_pdf], settings, render_dir=renders_dir)

    assert profile.reference_page_width_mm is not None
    assert abs(profile.reference_page_width_mm - 148.0) < 0.5
    assert abs((profile.reference_page_height_mm or 0) - 210.0) < 0.5
    assert profile.grid.columns == 2
    assert any(s.hex.upper() == "#1F4E79" for s in profile.swatches)
    style_names = {s.name for s in profile.styles}
    assert {"Body", "Heading 1", "Heading 2", "Caption", "Footer"}.issubset(style_names)
    assert len(profile.reference_renders) == 4


def test_ingest_draft_pdf(tmp_path: Path) -> None:
    img_path = _make_sample_png(tmp_path / "hero.png", size=(400, 260))
    draft_pdf = _make_synthetic_reference_pdf(tmp_path / "draft.pdf", img_path)

    bundle = ingest_content(draft_pdf, tmp_path / "content_out")
    assert bundle.source_type == "pdf"
    assert len(bundle.sections) >= 4
    assert len(bundle.images) == 1
    assert bundle.images[0].width_px == 400
    assert Path(bundle.images[0].path).exists()


def test_ingest_folder_docx_md_images(tmp_path: Path) -> None:
    src = tmp_path / "new_issue"
    src.mkdir()

    # Markdown editorial
    (src / "01_grusswort.md").write_text(
        "# Grußwort zum Herbst\n\nLiebe Gemeinde, herzlich willkommen zur neuen Ausgabe.\n",
        encoding="utf-8",
    )

    # Word document with heading, paragraph, and Termine table
    d = docx.Document()
    d.add_heading("Gottesdienste & Termine", level=1)
    d.add_paragraph("Alle Sonntagsgottesdienste beginnen um 10:00 Uhr.")
    tbl = d.add_table(rows=3, cols=2)
    tbl.rows[0].cells[0].text = "Datum"
    tbl.rows[0].cells[1].text = "Veranstaltung"
    tbl.rows[1].cells[0].text = "06.10."
    tbl.rows[1].cells[1].text = "Erntedankfest"
    tbl.rows[2].cells[0].text = "13.10."
    tbl.rows[2].cells[1].text = "Familiengottesdienst"
    d.save(src / "02_termine.docx")

    # Image asset
    _make_sample_png(src / "kirche_herbst.png", size=(600, 400))

    bundle = ingest_content(src, tmp_path / "content_folder_out")
    assert bundle.source_type == "folder"
    assert len(bundle.sections) == 2
    assert bundle.sections[0].kind == "editorial"
    assert bundle.sections[1].kind == "calendar"
    assert len(bundle.sections[1].tables) == 1
    assert bundle.sections[1].tables[0].headers == ["Datum", "Veranstaltung"]
    assert len(bundle.images) == 1
    assert bundle.images[0].width_px == 600
