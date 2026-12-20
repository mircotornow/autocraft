"""Visual design system schema extracted from reference layouts."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from autocraft.schemas.document_settings import MarginsMM


class PageGrid(BaseModel):
    """Margin and column structure of the page."""

    margins_mm: MarginsMM = Field(default_factory=MarginsMM)
    columns: int = Field(2, ge=1, le=12)
    gutter_mm: float = Field(5.0, ge=0)


class ColorSwatch(BaseModel):
    """Named color swatch to register in DesignCraft."""

    name: str
    hex: str = Field(..., pattern=r"^#[0-9A-Fa-f]{6}$")
    role: Literal["primary", "accent", "background_tint", "text", "muted", "neutral"] = "accent"


class TypographyStyle(BaseModel):
    """Named paragraph or character style."""

    name: str
    kind: Literal["paragraph", "character"] = "paragraph"
    font_family: str = "Helvetica Neue"
    font_style: str = "Regular"
    size_pt: float = Field(10.0, gt=0)
    leading_pt: float | None = Field(None, gt=0)
    tracking: float = 0.0
    align: Literal["left", "center", "right", "justify", "justifyLeft"] = "left"
    space_before_pt: float = Field(0.0, ge=0)
    space_after_pt: float = Field(4.0, ge=0)
    first_line_indent_pt: float = 0.0
    fill_swatch: str = "[Black]"
    hyphenate: bool = True
    based_on: str | None = None


class FontMapping(BaseModel):
    """Mapping from a font detected in a reference PDF to a local DesignCraft font."""

    source_font: str
    resolved_family: str
    resolved_style: str = "Regular"
    status: Literal["exact", "fallback", "custom"] = "exact"


class MasterElement(BaseModel):
    """Recurring header, footer, folio, or accent bar placed on a parent/master page."""

    kind: Literal["text", "shape"] = "text"
    side: Literal["left", "right", "both"] = "both"
    rect_mm: tuple[float, float, float, float]
    text: str | None = None
    paragraph_style: str | None = None
    fill_swatch: str | None = None
    fill_tint: float = Field(1.0, ge=0.0, le=1.0)
    stroke_swatch: str | None = None
    stroke_weight_pt: float = Field(0.0, ge=0.0)


class MasterPageSpec(BaseModel):
    """Master / parent page definition (e.g. A-Parent)."""

    prefix: str = "A"
    name: str = "Parent"
    elements: list[MasterElement] = Field(default_factory=list)


class PageArchetype(BaseModel):
    """Reusable page layout pattern discovered from reference issues."""

    name: str
    description: str
    example_pages: list[int] = Field(default_factory=list)
    recommended_for: list[str] = Field(default_factory=list)


class StyleProfile(BaseModel):
    """Complete extracted visual design system for a publication."""

    source_files: list[str] = Field(default_factory=list)
    reference_page_width_mm: float | None = None
    reference_page_height_mm: float | None = None
    reference_renders: list[str] = Field(default_factory=list)
    grid: PageGrid = Field(default_factory=PageGrid)
    swatches: list[ColorSwatch] = Field(default_factory=list)
    styles: list[TypographyStyle] = Field(default_factory=list)
    font_mappings: list[FontMapping] = Field(default_factory=list)
    masters: list[MasterPageSpec] = Field(default_factory=list)
    archetypes: list[PageArchetype] = Field(default_factory=list)
    notes: str = ""

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> StyleProfile:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
