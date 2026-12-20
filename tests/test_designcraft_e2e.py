"""End-to-end integration test executing real headless DesignCraft (`designcraft-cli`)."""

from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from autocraft.cli import app
from autocraft.designcraft.cli_runner import DEFAULT_DESIGNCRAFT_CLI, DesignCraftCLI
from autocraft.designcraft.script_compiler import compile_layout_script, validate_layout_plan
from autocraft.schemas.content_bundle import AssetImage, ContentBundle, ContentTable
from autocraft.schemas.document_settings import get_preset
from autocraft.schemas.layout_plan import FrameSpec, LayoutPlan, PagePlan, TextRun
from autocraft.schemas.style_profile import (
    ColorSwatch,
    MasterElement,
    MasterPageSpec,
    PageGrid,
    StyleProfile,
    TypographyStyle,
)

pytestmark = pytest.mark.skipif(
    not Path(DEFAULT_DESIGNCRAFT_CLI).exists(),
    reason="DesignCraft.app not installed",
)


def test_real_designcraft_4page_a5_booklet_e2e(tmp_path: Path) -> None:
    # 1. Create a real hero photo asset (300+ DPI at A5 width)
    hero_path = tmp_path / "hero.png"
    Image.new("RGB", (1800, 1200), (48, 102, 150)).save(hero_path)

    settings = get_preset("a5-booklet")
    style = StyleProfile(
        grid=PageGrid(columns=2, gutter_mm=5.0),
        swatches=[
            ColorSwatch(name="Primary", hex="#1F4E79", role="primary"),
            ColorSwatch(name="Accent", hex="#C55A11", role="accent"),
            ColorSwatch(name="Tint", hex="#EBF2F7", role="background_tint"),
        ],
        styles=[
            TypographyStyle(
                name="CoverTitle",
                font_family="Helvetica Neue",
                font_style="Bold",
                size_pt=24.0,
                leading_pt=28.0,
                fill_swatch="[Paper]",
                hyphenate=False,
            ),
            TypographyStyle(
                name="Heading 1",
                font_family="Helvetica Neue",
                font_style="Bold",
                size_pt=14.0,
                leading_pt=17.0,
                space_after_pt=5.0,
                fill_swatch="Primary",
                hyphenate=False,
            ),
            TypographyStyle(
                name="Body",
                font_family="Helvetica Neue",
                font_style="Regular",
                size_pt=9.5,
                leading_pt=12.5,
                space_after_pt=4.0,
                fill_swatch="[Black]",
                hyphenate=True,
            ),
            TypographyStyle(
                name="Footer",
                font_family="Helvetica Neue",
                font_style="Regular",
                size_pt=7.5,
                leading_pt=9.5,
                align="center",
                fill_swatch="[Black]",
                hyphenate=False,
            ),
        ],
        masters=[
            MasterPageSpec(
                prefix="A",
                name="Parent",
                elements=[
                    MasterElement(
                        kind="shape",
                        side="both",
                        rect_mm=(12.0, 10.0, 136.0, 11.0),
                        fill_swatch="Primary",
                    ),
                    MasterElement(
                        kind="text",
                        side="both",
                        rect_mm=(12.0, 198.0, 136.0, 205.0),
                        text="Gemeindebrief · Ausgabe Herbst",
                        paragraph_style="Footer",
                    ),
                ],
            )
        ],
    )

    content = ContentBundle(
        source_path=str(tmp_path),
        source_type="folder",
        images=[
            AssetImage(
                id="img_001",
                path=str(hero_path),
                width_px=1800,
                height_px=1200,
                aspect_ratio=1.5,
            )
        ],
    )

    plan = LayoutPlan(
        issue_title="Gemeindebrief Herbst Test",
        total_pages=4,
        pages=[
            PagePlan(
                page_number=1,
                parent=None,
                archetype="cover",
                frames=[
                    FrameSpec(
                        id="cover_band",
                        kind="shape",
                        rect_mm=(-3.0, -3.0, 151.0, 52.0),
                        fill_swatch="Primary",
                    ),
                    FrameSpec(
                        id="cover_title",
                        kind="text",
                        rect_mm=(14.0, 14.0, 134.0, 44.0),
                        runs=[TextRun(text="Gemeindebrief", paragraph_style="CoverTitle")],
                    ),
                    FrameSpec(
                        id="cover_photo",
                        kind="image",
                        rect_mm=(14.0, 62.0, 134.0, 142.0),
                        image_id="img_001",
                        fit_mode="fillProportionally",
                    ),
                    FrameSpec(
                        id="cover_teaser",
                        kind="text",
                        rect_mm=(14.0, 150.0, 134.0, 192.0),
                        fill_swatch="Tint",
                        inset_mm=4.0,
                        runs=[
                            TextRun(text="Themen dieser Ausgabe", paragraph_style="Heading 1"),
                            TextRun(
                                text="Grußwort zum Herbst · Erntedankfest · Alle Gottesdienste & Termine",
                                paragraph_style="Body",
                            ),
                        ],
                    ),
                ],
            ),
            PagePlan(
                page_number=2,
                parent="A-Parent",
                archetype="editorial",
                frames=[
                    FrameSpec(
                        id="editorial_body",
                        kind="text",
                        rect_mm=(14.0, 18.0, 134.0, 188.0),
                        runs=[
                            TextRun(text="Grußwort", paragraph_style="Heading 1"),
                            TextRun(
                                text="Liebe Gemeinde, herzlich willkommen zur neuen Ausgabe unseres Gemeindebriefs! "
                                "Mit bunten Blättern und kühleren Abenden beginnt der Herbst — eine Zeit der Dankbarkeit.",
                                paragraph_style="Body",
                            ),
                            TextRun(
                                text="Wir freuen uns auf viele Begegnungen bei unseren Gottesdiensten, Konzerten und Gemeindekreisen.",
                                paragraph_style="Body",
                            ),
                        ],
                    )
                ],
            ),
            PagePlan(
                page_number=3,
                parent="A-Parent",
                archetype="calendar_table",
                frames=[
                    FrameSpec(
                        id="cal_heading",
                        kind="text",
                        rect_mm=(14.0, 18.0, 134.0, 32.0),
                        runs=[TextRun(text="Gottesdienste & Termine", paragraph_style="Heading 1")],
                    ),
                    FrameSpec(
                        id="cal_table",
                        kind="table",
                        rect_mm=(14.0, 36.0, 134.0, 120.0),
                        table_data=ContentTable(
                            headers=["Datum", "Uhrzeit", "Gottesdienst"],
                            rows=[
                                ["06.10.", "10:00", "Erntedankfest mit Chor"],
                                ["13.10.", "10:00", "Familiengottesdienst"],
                                ["20.10.", "10:00", "Predigtgottesdienst"],
                            ],
                        ),
                    ),
                ],
            ),
            PagePlan(
                page_number=4,
                parent="A-Parent",
                archetype="back_cover",
                frames=[
                    FrameSpec(
                        id="contacts_box",
                        kind="text",
                        rect_mm=(14.0, 18.0, 134.0, 120.0),
                        fill_swatch="Tint",
                        inset_mm=5.0,
                        runs=[
                            TextRun(text="Kontakt & Pfarramt", paragraph_style="Heading 1"),
                            TextRun(
                                text="Gemeindebüro: Di & Do 09:00–12:00 Uhr\nTelefon: 01234 / 56789",
                                paragraph_style="Body",
                            ),
                        ],
                    )
                ],
            ),
        ],
    )

    assert validate_layout_plan(settings, style, plan, content) == []

    dc_out = tmp_path / "build" / "test_issue.designcraft"
    pdf_out = tmp_path / "build" / "test_issue.pdf"
    steps = compile_layout_script(settings, style, plan, content, pdf_export_path=pdf_out)
    assert len(steps) > 15

    cli = DesignCraftCLI()
    exec_res = cli.run_script(steps, save_path=dc_out)
    assert exec_res.completed == len(steps)
    assert dc_out.exists() and dc_out.stat().st_size > 1000
    assert pdf_out.exists() and pdf_out.stat().st_size > 1000

    report = cli.verify_document(dc_out, pdf_path=pdf_out, render_dir=tmp_path / "qa" / "renders")
    assert report.page_count == 4
    assert report.overset_stories == []
    assert report.pdf_valid is True
    assert len(report.rendered_pages) == 4
    assert report.passed is True


def test_cli_init_and_presets(tmp_path: Path) -> None:
    runner = CliRunner()
    res_presets = runner.invoke(app, ["presets"])
    assert res_presets.exit_code == 0
    assert "a5-booklet" in res_presets.stdout

    out_settings = tmp_path / "document_settings.json"
    res_init = runner.invoke(app, ["init", "--preset", "a5-booklet", "--out", str(out_settings)])
    assert res_init.exit_code == 0
    assert out_settings.exists()
