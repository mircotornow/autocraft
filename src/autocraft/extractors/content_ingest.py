"""Dual-mode content ingestor: extracts text, tables, and images from a draft PDF or a folder."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

import docx
import pymupdf as fitz
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

from autocraft.schemas.content_bundle import (
    AssetImage,
    ContentBundle,
    ContentSection,
    ContentTable,
    IssueMetadata,
)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
MIN_IMAGE_DIM_PX = 80


def _guess_section_kind(title: str, text: str, idx: int) -> str:
    combined = f"{title} {text[:200]}".lower()
    if any(w in combined for w in ("grußwort", "vorwort", "editorial", "liebe gemeinde", "inhaltsverzeichnis")):
        return "editorial"
    if idx == 0 and any(w in combined for w in ("gemeindebrief", "ausgabe", "titel", "jahrgang")):
        return "cover"
    if any(w in combined for w in ("gottesdienst", "termine", "kalender", "veranstaltungen", "monatsspruch")):
        return "calendar"
    if any(w in combined for w in ("kontakt", "impressum", "pfarramt", "gemeindebüro", "ansprechpartner")):
        return "contacts"
    if any(w in combined for w in ("freud und leid", "taufen", "trauungen", "bestattungen", "geburtstage")):
        return "announcements"
    return "article"


def _ingest_pdf(pdf_path: Path, assets_dir: Path) -> ContentBundle:
    assets_dir.mkdir(parents=True, exist_ok=True)
    images: list[AssetImage] = []
    seen_hashes: dict[str, str] = {}
    sections: list[ContentSection] = []
    current_title = ""
    current_paragraphs: list[str] = []
    current_tables: list[ContentTable] = []
    current_images: list[str] = []
    current_pages: list[int] = []

    def flush_section() -> None:
        nonlocal current_title, current_paragraphs, current_tables, current_images, current_pages
        if not (current_title or current_paragraphs or current_tables or current_images):
            return
        idx = len(sections)
        full_text = "\n".join(current_paragraphs)
        kind = _guess_section_kind(current_title, full_text, idx)
        sections.append(
            ContentSection(
                id=f"sec_{idx + 1:02d}",
                kind=kind,  # type: ignore[arg-type]
                title=current_title or f"Section {idx + 1}",
                paragraphs=list(current_paragraphs),
                tables=list(current_tables),
                image_ids=list(current_images),
                source_file=str(pdf_path),
                source_pages=sorted(set(current_pages)),
                char_count=len(current_title) + sum(len(p) for p in current_paragraphs),
            )
        )
        current_title = ""
        current_paragraphs = []
        current_tables = []
        current_images = []
        current_pages = []

    with fitz.open(pdf_path) as doc:
        # First pass: estimate body font size across document to spot headings reliably
        size_counts: dict[float, int] = {}
        for page in doc:
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        txt = span.get("text", "").strip()
                        if txt:
                            sz = round(float(span.get("size", 10.0)), 1)
                            size_counts[sz] = size_counts.get(sz, 0) + len(txt)
        body_size = max(size_counts, key=size_counts.get) if size_counts else 10.0

        for page_idx, page in enumerate(doc):
            page_num = page_idx + 1
            page_img_ids: list[str] = []

            # Extract embedded raster images
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                try:
                    extracted = doc.extract_image(xref)
                except (RuntimeError, ValueError) as exc:
                    logger.debug("Skipping unreadable image xref=%s: %s", xref, exc)
                    continue
                img_bytes: bytes = extracted.get("image", b"")
                w = int(extracted.get("width", 0))
                h = int(extracted.get("height", 0))
                ext = str(extracted.get("ext", "png")).lower()
                if not img_bytes or w < MIN_IMAGE_DIM_PX or h < MIN_IMAGE_DIM_PX:
                    continue
                digest = hashlib.sha256(img_bytes).hexdigest()
                if digest in seen_hashes:
                    img_id = seen_hashes[digest]
                else:
                    img_id = f"img_{len(images) + 1:03d}"
                    out_file = assets_dir / f"{img_id}.{ext}"
                    out_file.write_bytes(img_bytes)
                    seen_hashes[digest] = img_id
                    images.append(
                        AssetImage(
                            id=img_id,
                            path=str(out_file),
                            width_px=w,
                            height_px=h,
                            aspect_ratio=round(w / h, 3),
                            source_page=page_num,
                        )
                    )
                if img_id not in page_img_ids:
                    page_img_ids.append(img_id)

            # Extract tables if present
            try:
                found_tables = page.find_tables()
                for tbl in found_tables.tables:
                    raw_rows = tbl.extract()
                    cleaned = [
                        [str(cell or "").strip() for cell in row]
                        for row in raw_rows
                        if any(str(cell or "").strip() for cell in row)
                    ]
                    if len(cleaned) >= 2:
                        current_tables.append(
                            ContentTable(headers=cleaned[0], rows=cleaned[1:])
                        )
                        current_pages.append(page_num)
            except (RuntimeError, ValueError, AttributeError) as exc:
                logger.debug("Table extraction skipped on page %s: %s", page_num, exc)

            # Extract text blocks in reading order
            page_dict: dict[str, Any] = page.get_text("dict")
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                lines_text: list[str] = []
                max_span_size = 0.0
                for line in block.get("lines", []):
                    line_str = "".join(str(s.get("text", "")) for s in line.get("spans", [])).strip()
                    if line_str:
                        lines_text.append(line_str)
                        for s in line.get("spans", []):
                            if str(s.get("text", "")).strip():
                                max_span_size = max(max_span_size, float(s.get("size", 0.0)))
                block_text = " ".join(lines_text).strip()
                if not block_text:
                    continue

                is_heading = max_span_size >= body_size + 2.5 and len(block_text) <= 140
                if is_heading:
                    flush_section()
                    current_title = block_text
                    current_pages.append(page_num)
                else:
                    current_paragraphs.append(block_text)
                    current_pages.append(page_num)

            for img_id in page_img_ids:
                if img_id not in current_images:
                    current_images.append(img_id)
                current_pages.append(page_num)

        flush_section()

    title = sections[0].title if sections else pdf_path.stem
    return ContentBundle(
        source_path=str(pdf_path),
        source_type="pdf",
        metadata=IssueMetadata(title=title),
        sections=sections,
        images=images,
    )


def _ingest_markdown_or_text(file_path: Path, start_idx: int) -> list[ContentSection]:
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    sections: list[ContentSection] = []
    cur_title = file_path.stem.replace("_", " ").replace("-", " ").title()
    cur_paras: list[str] = []

    def flush() -> None:
        nonlocal cur_paras
        if not cur_paras and not cur_title:
            return
        idx = start_idx + len(sections)
        text = "\n".join(cur_paras)
        sections.append(
            ContentSection(
                id=f"sec_{idx + 1:02d}",
                kind=_guess_section_kind(cur_title, text, idx),  # type: ignore[arg-type]
                title=cur_title,
                paragraphs=list(cur_paras),
                source_file=str(file_path),
                char_count=len(cur_title) + sum(len(p) for p in cur_paras),
            )
        )
        cur_paras = []

    for chunk in re.split(r"\n\s*\n", raw):
        chunk = chunk.strip()
        if not chunk:
            continue
        if chunk.startswith("#"):
            if cur_paras:
                flush()
            cur_title = chunk.lstrip("#").strip()
        else:
            cur_paras.append(" ".join(line.strip() for line in chunk.splitlines()))
    flush()
    return sections


def _ingest_docx(file_path: Path, start_idx: int) -> list[ContentSection]:
    document = docx.Document(str(file_path))
    sections: list[ContentSection] = []
    cur_title = file_path.stem.replace("_", " ").replace("-", " ").title()
    cur_paras: list[str] = []
    cur_tables: list[ContentTable] = []

    for tbl in document.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2:
            cur_tables.append(ContentTable(headers=rows[0], rows=rows[1:]))

    def flush() -> None:
        nonlocal cur_paras, cur_tables
        if not cur_paras and not cur_tables:
            return
        idx = start_idx + len(sections)
        text = "\n".join(cur_paras)
        sections.append(
            ContentSection(
                id=f"sec_{idx + 1:02d}",
                kind=_guess_section_kind(cur_title, text, idx),  # type: ignore[arg-type]
                title=cur_title,
                paragraphs=list(cur_paras),
                tables=list(cur_tables),
                source_file=str(file_path),
                char_count=len(cur_title) + sum(len(p) for p in cur_paras),
            )
        )
        cur_paras = []
        cur_tables = []

    for para in document.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if "heading" in style_name or "title" in style_name:
            if cur_paras:
                flush()
            cur_title = txt
        else:
            cur_paras.append(txt)
    flush()
    return sections


def _ingest_folder(folder_path: Path, assets_dir: Path) -> ContentBundle:
    assets_dir.mkdir(parents=True, exist_ok=True)
    sections: list[ContentSection] = []
    images: list[AssetImage] = []

    for path in sorted(folder_path.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        ext = path.suffix.lower()
        if ext in (".md", ".txt"):
            sections.extend(_ingest_markdown_or_text(path, len(sections)))
        elif ext == ".docx":
            sections.extend(_ingest_docx(path, len(sections)))
        elif ext in IMAGE_EXTENSIONS:
            try:
                with Image.open(path) as im:
                    w, h = im.size
            except (OSError, UnidentifiedImageError) as exc:
                logger.debug("Skipping unreadable image %s: %s", path, exc)
                continue
            if w < MIN_IMAGE_DIM_PX or h < MIN_IMAGE_DIM_PX:
                continue
            img_id = f"img_{len(images) + 1:03d}"
            images.append(
                AssetImage(
                    id=img_id,
                    path=str(path.resolve()),
                    width_px=w,
                    height_px=h,
                    aspect_ratio=round(w / h, 3),
                    caption=path.stem.replace("_", " ").replace("-", " "),
                )
            )

    title = sections[0].title if sections else folder_path.name
    return ContentBundle(
        source_path=str(folder_path),
        source_type="folder",
        metadata=IssueMetadata(title=title),
        sections=sections,
        images=images,
    )


def ingest_content(source: Path, out_dir: Path) -> ContentBundle:
    """Ingest either an un-layouted PDF or a folder of documents + images."""
    if not source.exists():
        raise FileNotFoundError(f"Content source not found: {source}")
    assets_dir = out_dir / "assets"
    if source.is_file() and source.suffix.lower() == ".pdf":
        return _ingest_pdf(source, assets_dir)
    if source.is_dir():
        return _ingest_folder(source, assets_dir)
    raise ValueError(f"Unsupported content source: {source} (expected a .pdf file or a directory)")
