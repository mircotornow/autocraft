"""Declarative page-by-page layout plan schema compiled into a DesignCraft script."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from autocraft.schemas.content_bundle import ContentTable


class TextRun(BaseModel):
    """One or more paragraphs sharing a paragraph style inside a text frame."""

    text: str
    paragraph_style: str = "Body"
    character_style: str | None = None


class FrameSpec(BaseModel):
    """A single frame on a page (text, image, decorative shape, or table)."""

    id: str
    kind: Literal["text", "image", "shape", "table"]
    rect_mm: tuple[float, float, float, float] = Field(
        ...,
        description="Page-relative [x0, y0, x1, y1] in millimeters (may extend into bleed).",
    )
    # Visual styling
    fill_swatch: str | None = None
    fill_tint: float = Field(1.0, ge=0.0, le=1.0)
    stroke_swatch: str | None = None
    stroke_weight_pt: float = Field(0.0, ge=0.0)
    corner_radius_mm: float = Field(0.0, ge=0.0)
    # Text frame options
    columns: int = Field(1, ge=1, le=12)
    gutter_mm: float = Field(4.0, ge=0.0)
    inset_mm: float | tuple[float, float, float, float] = 0.0
    vertical_justification: Literal["top", "center", "bottom", "justify"] = "top"
    runs: list[TextRun] = Field(default_factory=list)
    thread_from_frame_id: str | None = Field(
        None,
        description="If set, threads this text frame as a continuation of an earlier frame ID.",
    )
    # Image frame options
    image_id: str | None = None
    image_path: str | None = Field(
        None,
        description="Optional direct path override if image is not referenced via content_bundle.",
    )
    fit_mode: Literal[
        "fillProportionally",
        "fitContentProportionally",
        "fitContentToFrame",
        "centerContent",
    ] = "fillProportionally"
    text_wrap_mm: float = Field(0.0, ge=0.0)
    # Table frame options
    table_data: ContentTable | None = None
    header_style: str | None = None
    cell_style: str | None = None


class PagePlan(BaseModel):
    """Declarative layout for one 1-based page."""

    page_number: int = Field(..., ge=1)
    parent: str | None = Field(
        "A-Parent",
        description="Parent/master page name (e.g. 'A-Parent'), or null for none (e.g. cover).",
    )
    archetype: str = ""
    frames: list[FrameSpec] = Field(default_factory=list)


class LayoutPlan(BaseModel):
    """Complete multi-page layout blueprint ready for compilation."""

    issue_title: str = "Gemeindebrief"
    total_pages: int = Field(..., ge=1)
    pages: list[PagePlan] = Field(default_factory=list)
    notes: str = ""

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> LayoutPlan:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
