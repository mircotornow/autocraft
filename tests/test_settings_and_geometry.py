"""Unit tests for Step 0 DocumentSettings and DesignCraft coordinate geometry."""

from pathlib import Path

import pytest

from autocraft.designcraft.geometry import (
    mm_to_pt,
    page_to_spread_index,
    page_to_spread_rect,
    pt_to_mm,
)
from autocraft.schemas.document_settings import DocumentSettings, get_preset


def test_presets_and_page_multiple_validation(tmp_path: Path) -> None:
    a5 = get_preset("a5-booklet")
    assert a5.page_width_mm == 148.0
    assert a5.page_height_mm == 210.0
    assert a5.facing_pages is True
    assert a5.page_count_multiple == 4
    assert a5.validate_page_count(12) == []
    assert len(a5.validate_page_count(10)) == 1

    saved = tmp_path / "settings.json"
    a5.save(saved)
    reloaded = DocumentSettings.load(saved)
    assert reloaded == a5

    with pytest.raises(ValueError, match="Unknown preset"):
        get_preset("does-not-exist")


def test_orientation_normalization() -> None:
    s = DocumentSettings(
        preset="custom",
        page_width_mm=148.0,
        page_height_mm=210.0,
        orientation="landscape",
    )
    assert s.page_width_mm == 210.0
    assert s.page_height_mm == 148.0


def test_mm_pt_roundtrip() -> None:
    assert abs(mm_to_pt(25.4) - 72.0) < 0.01
    assert abs(pt_to_mm(72.0) - 25.4) < 0.01


def test_facing_pages_spread_mapping() -> None:
    # Page 1 (idx 0, cover): spread 0, single page -> offset 0
    assert page_to_spread_index(0, facing_pages=True) == (0, False)
    # Page 2 (idx 1, inside front): spread 1, left -> offset 0
    assert page_to_spread_index(1, facing_pages=True) == (1, False)
    # Page 3 (idx 2): spread 1, right -> offset page_width
    assert page_to_spread_index(2, facing_pages=True) == (1, True)
    # Page 4 (idx 3, back cover): spread 2, left -> offset 0
    assert page_to_spread_index(3, facing_pages=True) == (2, False)

    spread_idx, rect = page_to_spread_rect(2, (10.0, 20.0, 100.0, 80.0), 148.0, facing_pages=True)
    assert spread_idx == 1
    assert abs(rect[0] - mm_to_pt(158.0)) < 0.01
    assert abs(rect[2] - mm_to_pt(248.0)) < 0.01

    # Single-page mode: page k -> spread k, offset 0
    spread_idx_s, rect_s = page_to_spread_rect(2, (10.0, 20.0, 100.0, 80.0), 148.0, facing_pages=False)
    assert spread_idx_s == 2
    assert abs(rect_s[0] - mm_to_pt(10.0)) < 0.01
