"""Extract visual design system (margins, columns, fonts, colors, page renders) from reference PDFs."""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf as fitz

from autocraft.designcraft.geometry import pt_to_mm
from autocraft.schemas.document_settings import DocumentSettings, MarginsMM
from autocraft.schemas.style_profile import (
    ColorSwatch,
    FontMapping,
    PageArchetype,
    PageGrid,
    StyleProfile,
    TypographyStyle,
)

_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")


def _clean_font_name(raw_font: str) -> tuple[str, str]:
    """Strip PDF subset prefix and split into (family, style)."""
    name = _SUBSET_PREFIX_RE.sub("", raw_font).strip()
    lower = name.lower()
    style = "Regular"
    if "bolditalic" in lower or ("bold" in lower and ("italic" in lower or "oblique" in lower)):
        style = "Bold Italic"
    elif "bold" in lower or "semibold" in lower or "demi" in lower:
        style = "Bold"
    elif "italic" in lower or "oblique" in lower:
        style = "Italic"
    elif "light" in lower:
        style = "Light"
    elif "medium" in lower:
        style = "Medium"

    # Strip trailing style suffix after '-' or ','
    family = re.split(r"[-,]", name, maxsplit=1)[0].strip()
    # Map common PDF base-14 aliases to macOS-friendly families
    alias_map = {
        "Helvetica": "Helvetica Neue",
        "Times": "Times New Roman",
        "Courier": "Courier New",
    }
    family = alias_map.get(family, family or "Helvetica Neue")
    return family, style


def _int_color_to_hex(color_int: int) -> str:
    r = (color_int >> 16) & 0xFF
    g = (color_int >> 8) & 0xFF
    b = color_int & 0xFF
    return f"#{r:02X}{g:02X}{b:02X}"


def _rgb_float_to_hex(rgb: tuple[float, ...]) -> str | None:
    if len(rgb) == 3:
        r, g, b = (max(0, min(255, round(c * 255))) for c in rgb)
        return f"#{r:02X}{g:02X}{b:02X}"
    return None


def _is_neutral_hex(hex_color: str) -> bool:
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    _, s, v = colorsys.rgb_to_hsv(r, g, b)
    # Near-black, near-white, or low-saturation gray
    return s < 0.12 or v < 0.12 or (v > 0.94 and s < 0.18)


def _infer_columns(block_xs: list[tuple[float, float]], page_width_pt: float) -> int:
    """Estimate column count (1, 2, or 3) from text block horizontal spans."""
    if not block_xs or page_width_pt <= 0:
        return 2
    narrow_blocks = [
        (x0, x1)
        for x0, x1 in block_xs
        if 0.18 * page_width_pt <= (x1 - x0) <= 0.52 * page_width_pt
    ]
    if len(narrow_blocks) < 2:
        return 1
    left_count = sum(1 for x0, x1 in narrow_blocks if (x0 + x1) / 2 < 0.45 * page_width_pt)
    right_count = sum(1 for x0, x1 in narrow_blocks if (x0 + x1) / 2 > 0.55 * page_width_pt)
    mid_count = sum(
        1 for x0, x1 in narrow_blocks if 0.36 * page_width_pt <= (x0 + x1) / 2 <= 0.64 * page_width_pt
    )
    if left_count >= 1 and right_count >= 1 and mid_count >= 1:
        narrow_third = sum(1 for x0, x1 in narrow_blocks if (x1 - x0) <= 0.34 * page_width_pt)
        if narrow_third >= 3:
            return 3
    if left_count >= 1 and right_count >= 1:
        return 2
    return 1


def extract_style_from_pdfs(
    pdf_paths: list[Path],
    settings: DocumentSettings,
    *,
    render_dir: Path | None = None,
    max_renders_per_pdf: int = 8,
    render_dpi: int = 130,
) -> StyleProfile:
    """Analyze one or more reference PDFs and produce a StyleProfile + optional PNG renders."""
    if not pdf_paths:
        raise ValueError("At least one reference PDF path is required.")

    span_weights: Counter[tuple[str, str, float, str]] = Counter()
    accent_colors: Counter[str] = Counter()
    margins_top: list[float] = []
    margins_bottom: list[float] = []
    margins_left: list[float] = []
    margins_right: list[float] = []
    block_xs: list[tuple[float, float]] = []
    ref_widths_pt: list[float] = []
    ref_heights_pt: list[float] = []
    rendered_files: list[str] = []

    if render_dir is not None:
        render_dir.mkdir(parents=True, exist_ok=True)

    for pdf_idx, pdf_path in enumerate(pdf_paths, start=1):
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            # Pick representative pages to render (cover, inside pages, calendar/mid, back cover)
            if total_pages <= max_renders_per_pdf:
                pages_to_render = set(range(total_pages))
            else:
                step = max(1, total_pages // max_renders_per_pdf)
                pages_to_render = set(range(0, total_pages, step))
                pages_to_render.add(0)
                pages_to_render.add(total_pages - 1)

            for page_idx, page in enumerate(doc):
                rect = page.rect
                pw, ph = rect.width, rect.height
                ref_widths_pt.append(pw)
                ref_heights_pt.append(ph)

                if render_dir is not None and page_idx in pages_to_render:
                    pix = page.get_pixmap(dpi=render_dpi)
                    out_png = render_dir / f"ref{pdf_idx}_page_{page_idx + 1:02d}.png"
                    pix.save(str(out_png))
                    rendered_files.append(str(out_png))

                # Extract vector colors (accent bars, boxes, rules)
                for drawing in page.get_drawings():
                    for key in ("fill", "color"):
                        val = drawing.get(key)
                        if isinstance(val, (tuple, list)):
                            hex_c = _rgb_float_to_hex(tuple(val))
                            if hex_c and not _is_neutral_hex(hex_c):
                                accent_colors[hex_c] += 2

                # Extract text spans & block geometry
                page_dict: dict[str, Any] = page.get_text("dict")
                for block in page_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    bx0, by0, bx1, by1 = block["bbox"]
                    # Filter tiny marginal artifacts
                    if bx1 - bx0 > 15 and by1 - by0 > 8:
                        if bx0 > 5:
                            margins_left.append(bx0)
                        if pw - bx1 > 5:
                            margins_right.append(pw - bx1)
                        if by0 > 5:
                            margins_top.append(by0)
                        if ph - by1 > 5:
                            margins_bottom.append(ph - by1)
                        block_xs.append((bx0, bx1))

                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            txt = span.get("text", "").strip()
                            if not txt:
                                continue
                            family, style = _clean_font_name(str(span.get("font", "")))
                            size_pt = round(float(span.get("size", 10.0)) * 2) / 2.0
                            hex_c = _int_color_to_hex(int(span.get("color", 0)))
                            span_weights[(family, style, size_pt, hex_c)] += len(txt)
                            if not _is_neutral_hex(hex_c):
                                accent_colors[hex_c] += max(1, len(txt) // 4)

    ref_w_pt = sorted(ref_widths_pt)[len(ref_widths_pt) // 2] if ref_widths_pt else 419.53
    ref_h_pt = sorted(ref_heights_pt)[len(ref_heights_pt) // 2] if ref_heights_pt else 595.28

    # Infer margins (10th percentile of observed text bounds, clamped sensibly)
    def _p10_mm(values: list[float], default_mm: float) -> float:
        if not values:
            return default_mm
        s = sorted(values)
        val_mm = pt_to_mm(s[max(0, int(len(s) * 0.10))])
        return round(max(8.0, min(30.0, val_mm)), 1)

    if settings.default_margins_mm is not None:
        margins = settings.default_margins_mm
    else:
        margins = MarginsMM(
            top=_p10_mm(margins_top, 14.0),
            bottom=_p10_mm(margins_bottom, 16.0),
            inside=_p10_mm(margins_left, 14.0),
            outside=_p10_mm(margins_right, 12.0),
        )

    columns = _infer_columns(block_xs, ref_w_pt)

    # Build swatches from top non-neutral colors
    swatches: list[ColorSwatch] = []
    top_accents = [c for c, _ in accent_colors.most_common(4)]
    roles = ["primary", "accent", "background_tint", "muted"]
    names = ["Primary", "Accent", "Tint", "Muted"]
    for idx, hex_c in enumerate(top_accents):
        swatches.append(ColorSwatch(name=names[idx], hex=hex_c, role=roles[idx]))  # type: ignore[arg-type]
    if not swatches:
        swatches.append(ColorSwatch(name="Primary", hex="#1F4E79", role="primary"))
        swatches.append(ColorSwatch(name="Accent", hex="#C55A11", role="accent"))

    primary_swatch_name = swatches[0].name
    hex_to_swatch = {s.hex: s.name for s in swatches}

    # Determine body font (highest total character weight) and headings (larger sizes)
    styles: list[TypographyStyle] = []
    font_mappings: list[FontMapping] = []
    seen_fonts: set[tuple[str, str]] = set()

    if span_weights:
        body_key, _ = span_weights.most_common(1)[0]
        body_family, body_style, body_size, _ = body_key
    else:
        body_family, body_style, body_size = "Helvetica Neue", "Regular", 9.5

    body_size = max(7.5, min(13.0, body_size))
    seen_fonts.add((body_family, body_style))

    styles.append(
        TypographyStyle(
            name="Body",
            font_family=body_family,
            font_style=body_style,
            size_pt=body_size,
            leading_pt=round(body_size * 1.32, 1),
            align="left",
            space_after_pt=4.0,
            fill_swatch="[Black]",
            hyphenate=True,
        )
    )

    # Find distinct larger sizes for Heading 1 & Heading 2
    larger_spans = [
        (key, weight)
        for key, weight in span_weights.most_common(20)
        if key[2] >= body_size + 2.0
    ]
    larger_spans.sort(key=lambda item: item[0][2], reverse=True)

    h1_key = larger_spans[0][0] if larger_spans else (body_family, "Bold", round(body_size * 1.9, 1), swatches[0].hex)
    h2_candidates = [k for k, _ in larger_spans if k[2] <= h1_key[2] - 1.5]
    h2_key = h2_candidates[0] if h2_candidates else (body_family, "Bold", round(body_size * 1.35, 1), swatches[0].hex)

    for style_name, key, default_space_before, default_space_after in [
        ("Heading 1", h1_key, 0.0, 6.0),
        ("Heading 2", h2_key, 6.0, 3.0),
    ]:
        fam, st, sz, hx = key
        seen_fonts.add((fam, st))
        fill = hex_to_swatch.get(hx, primary_swatch_name if not _is_neutral_hex(hx) else "[Black]")
        styles.append(
            TypographyStyle(
                name=style_name,
                font_family=fam,
                font_style=st,
                size_pt=sz,
                leading_pt=round(sz * 1.18, 1),
                align="left",
                space_before_pt=default_space_before,
                space_after_pt=default_space_after,
                fill_swatch=fill,
                hyphenate=False,
            )
        )

    # Add Caption and Footer utility styles
    styles.append(
        TypographyStyle(
            name="Caption",
            font_family=body_family,
            font_style="Italic",
            size_pt=max(7.0, round(body_size - 1.5, 1)),
            leading_pt=round(max(7.0, body_size - 1.5) * 1.25, 1),
            align="left",
            space_before_pt=2.0,
            space_after_pt=4.0,
            fill_swatch="[Black]",
            hyphenate=False,
        )
    )
    styles.append(
        TypographyStyle(
            name="Footer",
            font_family=body_family,
            font_style="Regular",
            size_pt=max(7.0, round(body_size - 2.0, 1)),
            leading_pt=round(max(7.0, body_size - 2.0) * 1.2, 1),
            align="center",
            space_after_pt=0.0,
            fill_swatch="[Black]",
            hyphenate=False,
        )
    )

    for fam, st in sorted(seen_fonts):
        font_mappings.append(
            FontMapping(source_font=f"{fam} {st}".strip(), resolved_family=fam, resolved_style=st)
        )

    archetypes = [
        PageArchetype(
            name="cover",
            description="Title banner, issue date, hero photo, and teaser highlights (no A-Parent header/footer).",
            example_pages=[1],
            recommended_for=["cover"],
        ),
        PageArchetype(
            name="editorial",
            description="Greeting/editorial letter with optional portrait photo and table of contents box.",
            example_pages=[2],
            recommended_for=["editorial"],
        ),
        PageArchetype(
            name="article_2col",
            description=f"{columns}-column article page with Heading 1, body copy, and optional photo.",
            recommended_for=["article"],
        ),
        PageArchetype(
            name="calendar_table",
            description="Structured dates / Gottesdienste & Termine schedule table.",
            recommended_for=["calendar"],
        ),
        PageArchetype(
            name="back_cover",
            description="Parish contacts, office hours, Impressum, and quick-reference info boxes.",
            recommended_for=["contacts", "announcements"],
        ),
    ]

    return StyleProfile(
        source_files=[str(p) for p in pdf_paths],
        reference_page_width_mm=round(pt_to_mm(ref_w_pt), 1),
        reference_page_height_mm=round(pt_to_mm(ref_h_pt), 1),
        reference_renders=rendered_files,
        grid=PageGrid(margins_mm=margins, columns=columns, gutter_mm=5.0),
        swatches=swatches,
        styles=styles,
        font_mappings=font_mappings,
        archetypes=archetypes,
        notes=(
            f"Extracted from {len(pdf_paths)} reference PDF(s). "
            f"Target document preset: {settings.preset} "
            f"({settings.page_width_mm}x{settings.page_height_mm} mm)."
        ),
    )
