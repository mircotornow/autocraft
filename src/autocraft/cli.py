"""Typer CLI for autocraft."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from autocraft.designcraft.cli_runner import DesignCraftCLI, DesignCraftError
from autocraft.designcraft.script_compiler import compile_layout_script, validate_layout_plan
from autocraft.extractors.content_ingest import ingest_content
from autocraft.extractors.pdf_style import extract_style_from_pdfs
from autocraft.schemas.content_bundle import ContentBundle
from autocraft.schemas.document_settings import PRESETS, DocumentSettings, get_preset
from autocraft.schemas.layout_plan import LayoutPlan
from autocraft.schemas.style_profile import StyleProfile

app = typer.Typer(
    name="autocraft",
    help="Automated page-layout toolkit powered by DesignCraft.",
    no_args_is_help=True,
)
console = Console()


@app.command("presets")
def list_presets() -> None:
    """List available Step 0 finished-document presets."""
    table = Table(title="Document Settings Presets")
    table.add_column("Preset", style="cyan", no_wrap=True)
    table.add_column("Size (mm)")
    table.add_column("Facing")
    table.add_column("Page Multiple")
    table.add_column("Bleed (mm)")
    table.add_column("PDF Standard")
    for name, s in PRESETS.items():
        table.add_row(
            name,
            f"{s.page_width_mm:g} × {s.page_height_mm:g}",
            "yes" if s.facing_pages else "no",
            str(s.page_count_multiple),
            f"{s.bleed_mm:g}",
            s.pdf_standard,
        )
    console.print(table)


@app.command("init")
def init_settings(
    preset: Annotated[str, typer.Option("--preset", "-p", help="Preset name (see `autocraft presets`).")] = "a5-booklet",
    out: Annotated[Path, typer.Option("--out", "-o", help="Output path for document_settings.json.")] = Path("project/document_settings.json"),
    width_mm: Annotated[float | None, typer.Option("--width-mm", help="Override page width in mm.")] = None,
    height_mm: Annotated[float | None, typer.Option("--height-mm", help="Override page height in mm.")] = None,
    facing_pages: Annotated[bool | None, typer.Option("--facing-pages/--single-pages", help="Facing spreads vs single pages.")] = None,
    page_multiple: Annotated[int | None, typer.Option("--page-multiple", help="Page count multiple (4 for booklets).")] = None,
    bleed_mm: Annotated[float | None, typer.Option("--bleed-mm", help="Bleed in mm.")] = None,
    min_pages: Annotated[int | None, typer.Option("--min-pages", help="Optional minimum page count.")] = None,
    max_pages: Annotated[int | None, typer.Option("--max-pages", help="Optional maximum page count.")] = None,
) -> None:
    """Step 0: Create document_settings.json for the finished publication."""
    try:
        settings = get_preset(preset)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=2)

    updates: dict[str, object] = {}
    if width_mm is not None:
        updates["page_width_mm"] = width_mm
    if height_mm is not None:
        updates["page_height_mm"] = height_mm
    if facing_pages is not None:
        updates["facing_pages"] = facing_pages
    if page_multiple is not None:
        updates["page_count_multiple"] = page_multiple
    if bleed_mm is not None:
        updates["bleed_mm"] = bleed_mm
    if min_pages is not None:
        updates["min_pages"] = min_pages
    if max_pages is not None:
        updates["max_pages"] = max_pages

    if updates:
        settings = DocumentSettings.model_validate({**settings.model_dump(), **updates})

    settings.save(out)
    console.print(
        f"[green]Wrote[/green] {out} "
        f"(preset={settings.preset}, {settings.page_width_mm:g}×{settings.page_height_mm:g} mm, "
        f"multiple={settings.page_count_multiple}, bleed={settings.bleed_mm:g} mm)"
    )


@app.command("analyze-style")
def analyze_style(
    ref_pdfs: Annotated[list[Path], typer.Argument(help="One or more reference layout PDF files.")],
    settings_path: Annotated[Path, typer.Option("--settings", "-s", help="Path to document_settings.json.")],
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Output directory for style_profile.json & PNG renders.")] = Path("project/style"),
    max_renders: Annotated[int, typer.Option("--max-renders", help="Max reference pages rendered per PDF.")] = 8,
) -> None:
    """Step 1: Extract typography, colors, grid, and reference PNGs from previous layout PDFs."""
    settings = DocumentSettings.load(settings_path)
    renders_dir = out_dir / "style_refs"
    profile = extract_style_from_pdfs(
        ref_pdfs,
        settings,
        render_dir=renders_dir,
        max_renders_per_pdf=max_renders,
    )
    out_json = out_dir / "style_profile.json"
    profile.save(out_json)
    console.print(
        f"[green]Wrote[/green] {out_json} "
        f"({len(profile.swatches)} swatches, {len(profile.styles)} styles, "
        f"{profile.grid.columns} cols, {len(profile.reference_renders)} reference PNGs)"
    )


@app.command("ingest")
def ingest(
    source: Annotated[Path, typer.Argument(help="Un-layouted draft PDF OR folder of .docx/.md/.txt + images.")],
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Output directory for content_bundle.json & assets/.")] = Path("project/content"),
) -> None:
    """Step 2: Ingest new issue content (draft PDF or folder) into content_bundle.json + assets/."""
    bundle = ingest_content(source, out_dir)
    out_json = out_dir / "content_bundle.json"
    bundle.save(out_json)
    console.print(
        f"[green]Wrote[/green] {out_json} "
        f"({len(bundle.sections)} sections, {len(bundle.images)} images)"
    )


@app.command("validate-plan")
def validate_plan_cmd(
    settings_path: Annotated[Path, typer.Option("--settings", "-s")],
    style_path: Annotated[Path, typer.Option("--style")],
    plan_path: Annotated[Path, typer.Option("--plan")],
    content_path: Annotated[Path | None, typer.Option("--content")] = None,
) -> None:
    """Validate layout_plan.json against document_settings, style_profile, and content_bundle."""
    settings = DocumentSettings.load(settings_path)
    style = StyleProfile.load(style_path)
    plan = LayoutPlan.load(plan_path)
    content = ContentBundle.load(content_path) if content_path else None

    errors = validate_layout_plan(settings, style, plan, content)
    if errors:
        console.print("[red]LayoutPlan validation failed:[/red]")
        for err in errors:
            console.print(f"  - {err}")
        raise typer.Exit(code=1)
    console.print(
        f"[green]Valid[/green] LayoutPlan ({plan.total_pages} pages, "
        f"{sum(len(p.frames) for p in plan.pages)} frames)."
    )


@app.command("build")
def build_cmd(
    settings_path: Annotated[Path, typer.Option("--settings", "-s")],
    style_path: Annotated[Path, typer.Option("--style")],
    plan_path: Annotated[Path, typer.Option("--plan")],
    content_path: Annotated[Path | None, typer.Option("--content")] = None,
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o")] = Path("project/build"),
    name: Annotated[str, typer.Option("--name", help="Output base filename (without extension).")] = "issue",
    skip_pdf: Annotated[bool, typer.Option("--skip-pdf", help="Only build .designcraft without exporting PDF.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Compile designcraft_script.json without invoking designcraft-cli.")] = False,
) -> None:
    """Step 4: Compile layout_plan.json and build editable .designcraft + print-ready .pdf."""
    settings = DocumentSettings.load(settings_path)
    style = StyleProfile.load(style_path)
    plan = LayoutPlan.load(plan_path)
    content = ContentBundle.load(content_path) if content_path else None

    errors = validate_layout_plan(settings, style, plan, content)
    if errors:
        console.print("[red]LayoutPlan validation failed:[/red]")
        for err in errors:
            console.print(f"  - {err}")
        raise typer.Exit(code=1)

    out_dir.mkdir(parents=True, exist_ok=True)
    dc_path = out_dir / f"{name}.designcraft"
    pdf_path = None if skip_pdf else (out_dir / f"{name}.pdf")
    script_path = out_dir / "designcraft_script.json"

    steps = compile_layout_script(
        settings,
        style,
        plan,
        content,
        pdf_export_path=pdf_path,
    )
    script_path.write_text(json.dumps(steps, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    console.print(f"[green]Compiled[/green] {len(steps)} DesignCraft steps -> {script_path}")

    if dry_run:
        return

    cli = DesignCraftCLI()
    try:
        res = cli.run_script(steps, save_path=dc_path)
    except DesignCraftError as exc:
        console.print(f"[red]DesignCraft build failed:[/red] {exc}")
        raise typer.Exit(code=1)

    console.print(f"[green]Built[/green] {dc_path} ({res.completed} steps executed)")
    if pdf_path and pdf_path.exists():
        console.print(f"[green]Exported[/green] {pdf_path}")


@app.command("verify")
def verify_cmd(
    designcraft_path: Annotated[Path, typer.Argument(help="Built .designcraft file to verify.")],
    pdf_path: Annotated[Path | None, typer.Option("--pdf", help="Optional exported PDF to validate.")] = None,
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Directory for verification_report.json & page PNGs.")] = Path("project/qa"),
    scale: Annotated[float, typer.Option("--scale", help="Raster scale for rendered page PNGs.")] = 1.5,
) -> None:
    """Step 5: Run preflight, overset detection, font check, PDF/X validation, and PNG page renders."""
    cli = DesignCraftCLI()
    renders_dir = out_dir / "renders"
    report = cli.verify_document(
        designcraft_path,
        pdf_path=pdf_path,
        render_dir=renders_dir,
        scale=scale,
    )
    report_path = out_dir / "verification_report.json"
    report.save(report_path)

    status = "[green]PASSED[/green]" if report.passed else "[red]ISSUES FOUND[/red]"
    console.print(
        f"Verification {status}: {report.page_count} pages, "
        f"{len(report.overset_stories)} overset stories, "
        f"{len(report.preflight_issues)} preflight issues, "
        f"{len(report.font_issues)} font warnings, "
        f"PDF valid={report.pdf_valid}, "
        f"{len(report.rendered_pages)} PNGs -> {report_path}"
    )
    if not report.passed:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
