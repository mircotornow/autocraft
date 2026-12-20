"""Verification and preflight report schema produced by `autocraft verify`."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field


class OversetStory(BaseModel):
    """A story that overflows its text frame(s)."""

    story_id: int
    frame_ids: list[int] = Field(default_factory=list)
    pages: list[int] = Field(default_factory=list)
    preview: str = ""


class PreflightIssue(BaseModel):
    """One issue reported by DesignCraft's preflight.run."""

    severity: str = "warning"
    kind: str = ""
    message: str = ""
    item: int | None = None
    page: int | None = None


class FontIssue(BaseModel):
    """A missing or substituted font reported by DesignCraft's font.list."""

    family: str
    style: str = ""
    match_status: str = ""
    resolved_family: str | None = None
    missing: bool = False


class VerificationReport(BaseModel):
    """Aggregated QA report for a built .designcraft document and exported PDF."""

    designcraft_path: str
    pdf_path: str | None = None
    page_count: int = 0
    overset_stories: list[OversetStory] = Field(default_factory=list)
    preflight_issues: list[PreflightIssue] = Field(default_factory=list)
    font_issues: list[FontIssue] = Field(default_factory=list)
    pdf_valid: bool | None = None
    pdf_validation_output: str = ""
    rendered_pages: list[str] = Field(default_factory=list)
    passed: bool = False

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> VerificationReport:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
