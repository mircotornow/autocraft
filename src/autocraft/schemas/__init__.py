"""Core Pydantic data schemas for autocraft."""

from autocraft.schemas.content_bundle import (
    AssetImage,
    ContentBundle,
    ContentSection,
    ContentTable,
    IssueMetadata,
)
from autocraft.schemas.document_settings import (
    PRESETS,
    DocumentSettings,
    MarginsMM,
    get_preset,
)
from autocraft.schemas.layout_plan import (
    FrameSpec,
    LayoutPlan,
    PagePlan,
    TextRun,
)
from autocraft.schemas.preflight_report import (
    FontIssue,
    OversetStory,
    PreflightIssue,
    VerificationReport,
)
from autocraft.schemas.style_profile import (
    ColorSwatch,
    FontMapping,
    MasterElement,
    MasterPageSpec,
    PageArchetype,
    PageGrid,
    StyleProfile,
    TypographyStyle,
)

__all__ = [
    "PRESETS",
    "AssetImage",
    "ColorSwatch",
    "ContentBundle",
    "ContentSection",
    "ContentTable",
    "DocumentSettings",
    "FontIssue",
    "FontMapping",
    "FrameSpec",
    "IssueMetadata",
    "LayoutPlan",
    "MarginsMM",
    "MasterElement",
    "MasterPageSpec",
    "OversetStory",
    "PageArchetype",
    "PageGrid",
    "PagePlan",
    "PreflightIssue",
    "StyleProfile",
    "TextRun",
    "TypographyStyle",
    "VerificationReport",
    "get_preset",
]
