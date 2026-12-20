"""Normalized content bundle schema ingested from draft PDF or document folder."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class IssueMetadata(BaseModel):
    """High-level metadata for the issue being laid out."""

    title: str = ""
    issue_label: str = ""
    organization: str = ""
    subtitle: str = ""


class AssetImage(BaseModel):
    """Extracted or provided image asset."""

    id: str
    path: str
    width_px: int = Field(..., gt=0)
    height_px: int = Field(..., gt=0)
    aspect_ratio: float = Field(..., gt=0)
    caption: str = ""
    source_page: int | None = None


class ContentTable(BaseModel):
    """Structured table (e.g., Gottesdienste / Termine schedule)."""

    caption: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class ContentSection(BaseModel):
    """Logical editorial unit (article, editorial, calendar, info box, etc.)."""

    id: str
    kind: Literal[
        "cover",
        "editorial",
        "article",
        "calendar",
        "announcements",
        "contacts",
        "box",
        "other",
    ] = "article"
    title: str = ""
    subtitle: str = ""
    author: str = ""
    paragraphs: list[str] = Field(default_factory=list)
    tables: list[ContentTable] = Field(default_factory=list)
    image_ids: list[str] = Field(default_factory=list)
    source_file: str = ""
    source_pages: list[int] = Field(default_factory=list)
    char_count: int = 0


class ContentBundle(BaseModel):
    """Complete normalized content package for a new issue."""

    source_path: str
    source_type: Literal["pdf", "folder"]
    metadata: IssueMetadata = Field(default_factory=IssueMetadata)
    sections: list[ContentSection] = Field(default_factory=list)
    images: list[AssetImage] = Field(default_factory=list)

    def image_by_id(self, image_id: str) -> AssetImage | None:
        for img in self.images:
            if img.id == image_id:
                return img
        return None

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ContentBundle:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
