"""Step 0: Finished document settings and format presets."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class MarginsMM(BaseModel):
    """Page margins in millimeters."""

    top: float = Field(14.0, ge=0)
    bottom: float = Field(16.0, ge=0)
    inside: float = Field(14.0, ge=0)
    outside: float = Field(12.0, ge=0)


class DocumentSettings(BaseModel):
    """Target specifications for the finished document (Step 0)."""

    preset: Literal["a5-booklet", "a4-booklet", "a4-magazine", "a4-single", "custom"] = (
        "a5-booklet"
    )
    page_width_mm: float = Field(148.0, gt=0)
    page_height_mm: float = Field(210.0, gt=0)
    orientation: Literal["portrait", "landscape"] = "portrait"
    facing_pages: bool = True
    page_count_multiple: int = Field(
        4,
        ge=1,
        description="Total page count must be a multiple of this value (4 for saddle-stitched booklets).",
    )
    min_pages: int | None = Field(None, ge=1)
    max_pages: int | None = Field(None, ge=1)
    bleed_mm: float = Field(3.0, ge=0)
    intent: Literal["print", "web"] = "print"
    pdf_standard: Literal["PDF/X-4", "standard"] = "PDF/X-4"
    default_margins_mm: MarginsMM | None = Field(
        None,
        description="Optional explicit margins. When None, margins are inferred from reference PDFs.",
    )
    fonts_dir: str | None = Field(
        None,
        description="Optional directory of custom .ttf/.otf font files to load into DesignCraft.",
    )

    @model_validator(mode="after")
    def _validate_page_bounds(self) -> DocumentSettings:
        if (
            self.min_pages is not None
            and self.max_pages is not None
            and self.min_pages > self.max_pages
        ):
            raise ValueError("min_pages must be <= max_pages")
        if self.orientation == "landscape" and self.page_width_mm < self.page_height_mm or self.orientation == "portrait" and self.page_width_mm > self.page_height_mm:
            self.page_width_mm, self.page_height_mm = self.page_height_mm, self.page_width_mm
        return self

    def validate_page_count(self, total_pages: int) -> list[str]:
        """Return validation error messages if total_pages violates settings."""
        errors: list[str] = []
        if total_pages < 1:
            errors.append("total_pages must be at least 1.")
        if total_pages % self.page_count_multiple != 0:
            errors.append(
                f"total_pages ({total_pages}) must be a multiple of {self.page_count_multiple} "
                f"(preset: {self.preset})."
            )
        if self.min_pages is not None and total_pages < self.min_pages:
            errors.append(f"total_pages ({total_pages}) is below min_pages ({self.min_pages}).")
        if self.max_pages is not None and total_pages > self.max_pages:
            errors.append(f"total_pages ({total_pages}) exceeds max_pages ({self.max_pages}).")
        return errors

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> DocumentSettings:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))


PRESETS: dict[str, DocumentSettings] = {
    "a5-booklet": DocumentSettings(
        preset="a5-booklet",
        page_width_mm=148.0,
        page_height_mm=210.0,
        orientation="portrait",
        facing_pages=True,
        page_count_multiple=4,
        bleed_mm=3.0,
        intent="print",
        pdf_standard="PDF/X-4",
    ),
    "a4-booklet": DocumentSettings(
        preset="a4-booklet",
        page_width_mm=210.0,
        page_height_mm=297.0,
        orientation="portrait",
        facing_pages=True,
        page_count_multiple=4,
        bleed_mm=3.0,
        intent="print",
        pdf_standard="PDF/X-4",
    ),
    "a4-magazine": DocumentSettings(
        preset="a4-magazine",
        page_width_mm=210.0,
        page_height_mm=297.0,
        orientation="portrait",
        facing_pages=True,
        page_count_multiple=2,
        bleed_mm=3.0,
        intent="print",
        pdf_standard="PDF/X-4",
    ),
    "a4-single": DocumentSettings(
        preset="a4-single",
        page_width_mm=210.0,
        page_height_mm=297.0,
        orientation="portrait",
        facing_pages=False,
        page_count_multiple=1,
        bleed_mm=3.0,
        intent="print",
        pdf_standard="PDF/X-4",
    ),
    "custom": DocumentSettings(
        preset="custom",
        page_width_mm=148.0,
        page_height_mm=210.0,
        orientation="portrait",
        facing_pages=True,
        page_count_multiple=1,
        bleed_mm=3.0,
        intent="print",
        pdf_standard="PDF/X-4",
    ),
}


def get_preset(name: str) -> DocumentSettings:
    """Return a fresh copy of a named DocumentSettings preset."""
    if name not in PRESETS:
        valid = ", ".join(sorted(PRESETS.keys()))
        raise ValueError(f"Unknown preset {name!r}. Valid presets: {valid}")
    return PRESETS[name].model_copy(deep=True)
