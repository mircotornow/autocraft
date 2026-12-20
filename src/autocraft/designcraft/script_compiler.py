"""Deterministic compiler from DocumentSettings + StyleProfile + LayoutPlan to DesignCraft script."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from autocraft.designcraft.geometry import mm_to_pt, page_to_spread_rect
from autocraft.schemas.content_bundle import ContentBundle
from autocraft.schemas.document_settings import DocumentSettings
from autocraft.schemas.layout_plan import FrameSpec, LayoutPlan
from autocraft.schemas.style_profile import StyleProfile, TypographyStyle


def _hex_to_cmyk(hex_color: str) -> dict[str, float]:
    """Convert #RRGGBB to DesignCraft CMYK percentages (0..100)."""
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    k = 1.0 - max(r, g, b)
    if k >= 1.0 - 1e-9:
        return {"c": 0.0, "m": 0.0, "y": 0.0, "k": 100.0}
    c = (1.0 - r - k) / (1.0 - k)
    m = (1.0 - g - k) / (1.0 - k)
    y = (1.0 - b - k) / (1.0 - k)
    return {
        "c": round(c * 100.0, 1),
        "m": round(m * 100.0, 1),
        "y": round(y * 100.0, 1),
        "k": round(k * 100.0, 1),
    }


def _char_attrs(style: TypographyStyle) -> dict[str, Any]:
    chars: dict[str, Any] = {
        "fontFamily": style.font_family,
        "fontStyle": style.font_style,
        "size": style.size_pt,
        "fill": style.fill_swatch,
    }
    if style.leading_pt is not None:
        chars["leading"] = {"kind": "points", "value": style.leading_pt}
    else:
        chars["leading"] = {"kind": "auto"}
    if style.tracking != 0.0:
        chars["tracking"] = style.tracking
    return chars


def _para_attrs(style: TypographyStyle) -> dict[str, Any]:
    para: dict[str, Any] = {
        "align": style.align,
        "spaceBefore": style.space_before_pt,
        "spaceAfter": style.space_after_pt,
        "hyphenate": style.hyphenate,
    }
    if style.first_line_indent_pt != 0.0:
        para["firstLineIndent"] = style.first_line_indent_pt
    return para


def _resolve_image_path(frame: FrameSpec, content: ContentBundle | None) -> str:
    if frame.image_path:
        return str(Path(frame.image_path).resolve())
    if frame.image_id and content is not None:
        asset = content.image_by_id(frame.image_id)
        if asset is not None:
            return str(Path(asset.path).resolve())
    raise ValueError(
        f"Image frame {frame.id!r} requires a valid image_path or image_id present in content_bundle."
    )


def validate_layout_plan(
    settings: DocumentSettings,
    style: StyleProfile,
    plan: LayoutPlan,
    content: ContentBundle | None = None,
) -> list[str]:
    """Validate LayoutPlan against DocumentSettings, StyleProfile, and ContentBundle."""
    errors = settings.validate_page_count(plan.total_pages)

    seen_pages: set[int] = set()
    seen_frame_ids: set[str] = set()
    known_styles = {s.name for s in style.styles} | {"[Basic Paragraph]", "[No Paragraph Style]", "[None]"}
    known_swatches = {s.name for s in style.swatches} | {"[Black]", "[Paper]", "[None]", "[Registration]"}

    for page in plan.pages:
        if page.page_number > plan.total_pages:
            errors.append(
                f"Page {page.page_number} exceeds total_pages ({plan.total_pages})."
            )
        if page.page_number in seen_pages:
            errors.append(f"Duplicate PagePlan for page {page.page_number}.")
        seen_pages.add(page.page_number)

        for frame in page.frames:
            if frame.id in seen_frame_ids:
                errors.append(f"Duplicate frame id {frame.id!r} on page {page.page_number}.")
            seen_frame_ids.add(frame.id)

            x0, y0, x1, y1 = frame.rect_mm
            if x1 <= x0 or y1 <= y0:
                errors.append(
                    f"Frame {frame.id!r} on page {page.page_number} has invalid rect_mm {frame.rect_mm}."
                )
            if x0 < -settings.bleed_mm - 1.0 or x1 > settings.page_width_mm + settings.bleed_mm + 1.0:
                errors.append(
                    f"Frame {frame.id!r} on page {page.page_number} X bounds [{x0}, {x1}] exceed page+bleed."
                )
            if y0 < -settings.bleed_mm - 1.0 or y1 > settings.page_height_mm + settings.bleed_mm + 1.0:
                errors.append(
                    f"Frame {frame.id!r} on page {page.page_number} Y bounds [{y0}, {y1}] exceed page+bleed."
                )

            if frame.fill_swatch and frame.fill_swatch not in known_swatches:
                errors.append(
                    f"Frame {frame.id!r} references unknown fill_swatch {frame.fill_swatch!r}."
                )
            if frame.stroke_swatch and frame.stroke_swatch not in known_swatches:
                errors.append(
                    f"Frame {frame.id!r} references unknown stroke_swatch {frame.stroke_swatch!r}."
                )

            if frame.kind == "image":
                try:
                    img_path = Path(_resolve_image_path(frame, content))
                    if not img_path.exists():
                        errors.append(f"Image frame {frame.id!r} file not found: {img_path}")
                except ValueError as exc:
                    errors.append(str(exc))

            if frame.kind == "text":
                for run in frame.runs:
                    if run.paragraph_style not in known_styles:
                        errors.append(
                            f"Frame {frame.id!r} references unknown paragraph_style {run.paragraph_style!r}."
                        )
                    if run.character_style and run.character_style not in known_styles:
                        errors.append(
                            f"Frame {frame.id!r} references unknown character_style {run.character_style!r}."
                        )
                if frame.thread_from_frame_id and frame.thread_from_frame_id not in seen_frame_ids:
                    errors.append(
                        f"Frame {frame.id!r} threads from {frame.thread_from_frame_id!r}, "
                        "which has not appeared on an earlier frame/page."
                    )

    return errors


def compile_layout_script(
    settings: DocumentSettings,
    style: StyleProfile,
    plan: LayoutPlan,
    content: ContentBundle | None = None,
    *,
    pdf_export_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Compile settings, style profile, and layout plan into DesignCraft script steps."""
    steps: list[dict[str, Any]] = []

    def emit(command: str, params: dict[str, Any]) -> int:
        idx = len(steps)
        steps.append({"command": command, "params": params})
        return idx

    margins = settings.default_margins_mm or style.grid.margins_mm

    # 1. Create document
    emit(
        "file.new",
        {
            "title": plan.issue_title,
            "intent": settings.intent,
            "units": "millimeters",
            "width": mm_to_pt(settings.page_width_mm),
            "height": mm_to_pt(settings.page_height_mm),
            "pages": plan.total_pages,
            "startPage": 1,
            "facingPages": settings.facing_pages,
            "columns": style.grid.columns,
            "gutter": mm_to_pt(style.grid.gutter_mm),
            "margins": {
                "top": mm_to_pt(margins.top),
                "bottom": mm_to_pt(margins.bottom),
                "inside": mm_to_pt(margins.inside),
                "outside": mm_to_pt(margins.outside),
            },
            "bleed": mm_to_pt(settings.bleed_mm),
            "primaryTextFrame": False,
        },
    )

    # 2. Register color swatches (CMYK for print intent to satisfy PDF/X-4, hex for web)
    for swatch in style.swatches:
        color_val: Any = _hex_to_cmyk(swatch.hex) if settings.intent == "print" else swatch.hex
        emit("swatch.create", {"name": swatch.name, "color": color_val})

    # 3. Register character styles first, then paragraph styles
    for tstyle in style.styles:
        if tstyle.kind == "character":
            params: dict[str, Any] = {
                "name": tstyle.name,
                "chars": _char_attrs(tstyle),
            }
            if tstyle.based_on:
                params["basedOn"] = tstyle.based_on
            emit("style.character.create", params)

    for tstyle in style.styles:
        if tstyle.kind == "paragraph":
            params = {
                "name": tstyle.name,
                "para": _para_attrs(tstyle),
                "chars": _char_attrs(tstyle),
            }
            if tstyle.based_on:
                params["basedOn"] = tstyle.based_on
            emit("style.paragraph.create", params)

    # 4. Populate default A-Parent master elements (if any)
    for master in style.masters:
        if master.prefix != "A":
            continue
        for elem in master.elements:
            sides = ["left", "right"] if (elem.side == "both" and settings.facing_pages) else [elem.side]
            for side in sides:
                x_offset_mm = settings.page_width_mm if (side == "right" and settings.facing_pages) else 0.0
                x0, y0, x1, y1 = elem.rect_mm
                rect_pt = [
                    mm_to_pt(x0 + x_offset_mm),
                    mm_to_pt(y0),
                    mm_to_pt(x1 + x_offset_mm),
                    mm_to_pt(y1),
                ]
                parent_spread = {"kind": "parent", "index": 0}
                if elem.kind == "shape":
                    f_step = emit(
                        "frame.create",
                        {"spread": parent_spread, "rect": rect_pt, "content": "unassigned"},
                    )
                    if elem.fill_swatch:
                        emit(
                            "object.fill",
                            {"ids": [f"${f_step}.id"], "swatch": elem.fill_swatch, "tint": elem.fill_tint},
                        )
                    if elem.stroke_swatch and elem.stroke_weight_pt > 0:
                        emit(
                            "object.stroke",
                            {
                                "ids": [f"${f_step}.id"],
                                "swatch": elem.stroke_swatch,
                                "weight": elem.stroke_weight_pt,
                            },
                        )
                elif elem.kind == "text" and elem.text:
                    f_step = emit(
                        "frame.create",
                        {
                            "spread": parent_spread,
                            "rect": rect_pt,
                            "content": "text",
                            "text": elem.text,
                        },
                    )
                    if elem.paragraph_style:
                        byte_len = len(elem.text.encode("utf-8"))
                        emit("text.select", {"story": f"${f_step}.story", "anchor": 0, "focus": byte_len})
                        emit("style.paragraph.apply", {"name": elem.paragraph_style, "clearOverrides": True})

    # 5. Apply page parents (e.g. clear A-Parent on cover / back cover when parent is None)
    for page in sorted(plan.pages, key=lambda p: p.page_number):
        if page.parent != "A-Parent":
            emit(
                "layout.pages.applyParent",
                {"pages": [page.page_number - 1], "parent": page.parent},
            )

    # 6. Create frames per page in z-order: shapes -> images -> text -> tables
    frame_step_by_id: dict[str, int] = {}
    z_order = {"shape": 0, "image": 1, "text": 2, "table": 3}

    for page in sorted(plan.pages, key=lambda p: p.page_number):
        page_idx = page.page_number - 1
        ordered_frames = sorted(page.frames, key=lambda f: z_order.get(f.kind, 9))

        for frame in ordered_frames:
            spread_idx, rect_pt = page_to_spread_rect(
                page_idx,
                frame.rect_mm,
                settings.page_width_mm,
                settings.facing_pages,
            )

            if frame.kind == "shape":
                f_step = emit(
                    "frame.create",
                    {"spread": spread_idx, "rect": rect_pt, "content": "unassigned"},
                )
                frame_step_by_id[frame.id] = f_step
                _emit_frame_visuals(emit, f_step, frame)

            elif frame.kind == "image":
                img_path = _resolve_image_path(frame, content)
                f_step = emit(
                    "frame.create",
                    {"spread": spread_idx, "rect": rect_pt, "content": "graphic"},
                )
                frame_step_by_id[frame.id] = f_step
                _emit_frame_visuals(emit, f_step, frame)
                emit(
                    "file.place",
                    {"path": img_path, "frame": f"${f_step}.id", "embed": True},
                )
                emit(
                    "object.fit",
                    {"mode": frame.fit_mode, "ids": [f"${f_step}.id"]},
                )
                if frame.text_wrap_mm > 0:
                    emit(
                        "object.textWrap",
                        {
                            "mode": "boundingBox",
                            "offset": mm_to_pt(frame.text_wrap_mm),
                            "ids": [f"${f_step}.id"],
                        },
                    )

            elif frame.kind == "text":
                f_step = emit(
                    "frame.create",
                    {"spread": spread_idx, "rect": rect_pt, "content": "text"},
                )
                frame_step_by_id[frame.id] = f_step
                _emit_frame_visuals(emit, f_step, frame)
                _emit_text_frame_options(emit, f_step, frame)

                if frame.thread_from_frame_id:
                    prev_step = frame_step_by_id[frame.thread_from_frame_id]
                    emit(
                        "text.thread",
                        {"from": f"${prev_step}.id", "to": f"${f_step}.id"},
                    )
                elif frame.runs:
                    full_text = "\n".join(r.text for r in frame.runs)
                    emit("story.setText", {"story": f"${f_step}.story", "text": full_text})
                    byte_offset = 0
                    for run_idx, run in enumerate(frame.runs):
                        run_bytes = len(run.text.encode("utf-8"))
                        if run_bytes > 0:
                            emit(
                                "text.select",
                                {
                                    "story": f"${f_step}.story",
                                    "anchor": byte_offset,
                                    "focus": byte_offset + run_bytes,
                                },
                            )
                            emit(
                                "style.paragraph.apply",
                                {"name": run.paragraph_style, "clearOverrides": True},
                            )
                            if run.character_style:
                                emit(
                                    "style.character.apply",
                                    {"name": run.character_style, "clearOverrides": False},
                                )
                        byte_offset += run_bytes
                        if run_idx < len(frame.runs) - 1:
                            byte_offset += 1  # '\n' is 1 UTF-8 byte

            elif frame.kind == "table" and frame.table_data is not None:
                f_step = emit(
                    "frame.create",
                    {"spread": spread_idx, "rect": rect_pt, "content": "text"},
                )
                frame_step_by_id[frame.id] = f_step
                _emit_frame_visuals(emit, f_step, frame)

                rows_text: list[str] = []
                if frame.table_data.headers:
                    rows_text.append("\t".join(frame.table_data.headers))
                for row in frame.table_data.rows:
                    rows_text.append("\t".join(row))
                raw_table = "\n".join(rows_text)
                if raw_table:
                    emit("story.setText", {"story": f"${f_step}.story", "text": raw_table})
                    emit(
                        "text.select",
                        {
                            "story": f"${f_step}.story",
                            "anchor": 0,
                            "focus": len(raw_table.encode("utf-8")),
                        },
                    )
                    emit(
                        "table.convertFromText",
                        {
                            "columnSeparator": "tab",
                            "rowSeparator": "paragraph",
                            "width": round(rect_pt[2] - rect_pt[0], 4),
                        },
                    )

    # 7. Optional PDF export with explicit print standard & bleed
    if pdf_export_path is not None:
        pdf_export_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_params: dict[str, Any] = {
            "path": str(pdf_export_path.resolve()),
            "bleed": settings.bleed_mm > 0,
            "title": plan.issue_title,
        }
        if settings.pdf_standard == "PDF/X-4":
            pdf_params["standard"] = "x4"
            pdf_params["output"] = {"conversion": "destination"}
        emit("file.exportPdf", pdf_params)

    return steps


def _emit_frame_visuals(emit: Any, frame_step: int, frame: FrameSpec) -> None:
    if frame.fill_swatch:
        emit(
            "object.fill",
            {
                "ids": [f"${frame_step}.id"],
                "swatch": frame.fill_swatch,
                "tint": frame.fill_tint,
            },
        )
    if frame.stroke_swatch and frame.stroke_weight_pt > 0:
        emit(
            "object.stroke",
            {
                "ids": [f"${frame_step}.id"],
                "swatch": frame.stroke_swatch,
                "weight": frame.stroke_weight_pt,
            },
        )
    if frame.corner_radius_mm > 0:
        emit(
            "object.cornerOptions",
            {
                "ids": [f"${frame_step}.id"],
                "shape": "rounded",
                "size": mm_to_pt(frame.corner_radius_mm),
            },
        )


def _emit_text_frame_options(emit: Any, frame_step: int, frame: FrameSpec) -> None:
    opts: dict[str, Any] = {}
    if frame.columns > 1:
        opts["columns"] = frame.columns
        opts["gutter"] = mm_to_pt(frame.gutter_mm)
    if isinstance(frame.inset_mm, tuple):
        opts["inset"] = [mm_to_pt(v) for v in frame.inset_mm]
    elif frame.inset_mm > 0:
        opts["inset"] = mm_to_pt(frame.inset_mm)
    if frame.vertical_justification != "top":
        opts["verticalJustification"] = frame.vertical_justification
    if opts:
        opts["ids"] = [f"${frame_step}.id"]
        emit("object.textFrameOptions", opts)
