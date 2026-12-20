"""Subprocess wrapper around DesignCraft's headless CLI (`designcraft-cli`)."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autocraft.schemas.preflight_report import (
    FontIssue,
    OversetStory,
    PreflightIssue,
    VerificationReport,
)

DEFAULT_DESIGNCRAFT_CLI = "/Applications/DesignCraft.app/Contents/MacOS/designcraft-cli"


class DesignCraftError(RuntimeError):
    """Raised when designcraft-cli exits with a non-zero status or script step failure."""

    def __init__(
        self,
        message: str,
        *,
        returncode: int = 1,
        stdout: str = "",
        stderr: str = "",
        failed_index: int | None = None,
        failed_command: str | None = None,
    ) -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.failed_index = failed_index
        self.failed_command = failed_command


@dataclass
class ScriptExecutionResult:
    """Structured result from `designcraft-cli script`."""

    completed: int
    results: list[Any]
    raw_stdout: str
    raw_stderr: str


class DesignCraftCLI:
    """Wrapper for headless DesignCraft operations."""

    def __init__(self, binary: str | Path | None = None) -> None:
        resolved = binary or os.environ.get("DESIGNCRAFT_CLI") or DEFAULT_DESIGNCRAFT_CLI
        self.binary = Path(resolved)
        if not self.binary.exists():
            raise FileNotFoundError(
                f"designcraft-cli not found at {self.binary}. "
                "Install DesignCraft.app or set DESIGNCRAFT_CLI."
            )

    def _run(self, args: list[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.binary), *args],
            input=input_text,
            text=True,
            capture_output=True,
            check=False,
        )

    def run_script(
        self,
        steps: list[dict[str, Any]],
        *,
        input_file: Path | None = None,
        save_path: Path | None = None,
        export_paths: list[Path] | None = None,
        keep_going: bool = False,
    ) -> ScriptExecutionResult:
        """Execute a JSON command script via `designcraft-cli script`."""
        args = ["script"]
        if input_file is not None:
            args.extend(["--in", str(input_file)])
        if save_path is not None:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            args.extend(["--save", str(save_path)])
        for exp in export_paths or []:
            exp.parent.mkdir(parents=True, exist_ok=True)
            args.extend(["--export", str(exp)])
        if keep_going:
            args.append("--keep-going")
        args.append("-")

        payload = json.dumps(steps, ensure_ascii=False)
        proc = self._run(args, input_text=payload)

        parsed: dict[str, Any] = {}
        if proc.stdout.strip():
            try:
                parsed = json.loads(proc.stdout)
            except json.JSONDecodeError:
                parsed = {}

        if proc.returncode != 0:
            failed_idx = parsed.get("failedIndex")
            failed_cmd = parsed.get("failedCommand")
            err_msg = parsed.get("error") or proc.stderr.strip() or proc.stdout.strip()
            detail = f"designcraft-cli script failed (exit {proc.returncode})"
            if failed_idx is not None:
                detail += f" at step {failed_idx} ({failed_cmd})"
            detail += f": {err_msg}"
            raise DesignCraftError(
                detail,
                returncode=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                failed_index=failed_idx,
                failed_command=failed_cmd,
            )

        return ScriptExecutionResult(
            completed=int(parsed.get("completed", len(steps))),
            results=list(parsed.get("results", [])),
            raw_stdout=proc.stdout,
            raw_stderr=proc.stderr,
        )

    def inspect_document(self, doc_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
        """Run document.inspect, preflight.run, and font.list on a .designcraft document."""
        res = self.run_script(
            [
                {"command": "document.inspect", "params": {}},
                {"command": "preflight.run", "params": {"minPpi": 150}},
                {"command": "font.list", "params": {}},
            ],
            input_file=doc_path,
        )
        inspect_data = res.results[0] if len(res.results) > 0 and isinstance(res.results[0], dict) else {}
        preflight_raw = res.results[1] if len(res.results) > 1 else []
        if isinstance(preflight_raw, dict):
            preflight_issues = preflight_raw.get("issues", [])
        elif isinstance(preflight_raw, list):
            preflight_issues = preflight_raw
        else:
            preflight_issues = []
        fonts_raw = res.results[2] if len(res.results) > 2 and isinstance(res.results[2], list) else []
        return inspect_data, preflight_issues, fonts_raw

    def render_all_pages(self, doc_path: Path, out_dir: Path, *, scale: float = 1.5) -> list[Path]:
        """Render every page of a .designcraft document to PNG."""
        out_dir.mkdir(parents=True, exist_ok=True)
        proc = self._run(
            [
                "run",
                "--in",
                str(doc_path),
                "--scale",
                str(scale),
                "--all-pages",
                str(out_dir),
            ]
        )
        if proc.returncode != 0:
            raise DesignCraftError(
                f"render_all_pages failed (exit {proc.returncode}): {proc.stderr.strip()}",
                returncode=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
            )
        return sorted(out_dir.glob("*.png"))

    def validate_pdf(self, pdf_path: Path) -> tuple[bool, str]:
        """Run DesignCraft's built-in PDF/X validator."""
        proc = self._run(["validate-pdf", str(pdf_path)])
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, output

    def verify_document(
        self,
        doc_path: Path,
        *,
        pdf_path: Path | None = None,
        render_dir: Path | None = None,
        scale: float = 1.5,
    ) -> VerificationReport:
        """Run full preflight, overset detection, font check, PDF validation, and PNG render."""
        inspect_data, preflight_raw, fonts_raw = self.inspect_document(doc_path)

        # Map story IDs to frame IDs and 1-based page numbers
        story_frames: dict[int, list[int]] = {}
        story_pages: dict[int, list[int]] = {}
        for spread in inspect_data.get("spreads", []):
            spread_pages = spread.get("pages", [])
            for item in spread.get("items", []):
                story_id = item.get("story")
                if story_id is None:
                    continue
                story_frames.setdefault(story_id, []).append(item["id"])
                bounds = item.get("bounds", [0, 0, 0, 0])
                cx = (bounds[0] + bounds[2]) / 2.0
                matched_page = None
                for pg in spread_pages:
                    pb = pg.get("bounds", [0, 0, 0, 0])
                    if pb[0] <= cx <= pb[2]:
                        matched_page = int(pg.get("index", 0)) + 1
                        break
                if matched_page is None and spread_pages:
                    matched_page = int(spread_pages[0].get("index", 0)) + 1
                if matched_page is not None:
                    pages_list = story_pages.setdefault(story_id, [])
                    if matched_page not in pages_list:
                        pages_list.append(matched_page)

        overset_stories: list[OversetStory] = []
        for st in inspect_data.get("stories", []):
            if st.get("overset"):
                sid = int(st["id"])
                overset_stories.append(
                    OversetStory(
                        story_id=sid,
                        frame_ids=story_frames.get(sid, []),
                        pages=sorted(story_pages.get(sid, [])),
                        preview=str(st.get("preview", st.get("text", "")))[:120],
                    )
                )

        preflight_issues = [
            PreflightIssue(
                severity=str(issue.get("severity", "warning")),
                kind=str(issue.get("kind", "")),
                message=str(issue.get("message", "")),
                item=issue.get("item"),
                page=issue.get("page"),
            )
            for issue in preflight_raw
            if isinstance(issue, dict)
        ]

        font_issues = [
            FontIssue(
                family=str(f.get("family", "")),
                style=str(f.get("style", "")),
                match_status=str(f.get("matchStatus", "")),
                resolved_family=f.get("resolvedFamily"),
                missing=bool(f.get("missing", False)),
            )
            for f in fonts_raw
            if isinstance(f, dict) and (f.get("missing") or f.get("matchStatus") != "exact")
        ]

        pdf_valid: bool | None = None
        pdf_validation_output = ""
        if pdf_path is not None and pdf_path.exists():
            pdf_valid, pdf_validation_output = self.validate_pdf(pdf_path)

        rendered_paths: list[str] = []
        if render_dir is not None:
            rendered = self.render_all_pages(doc_path, render_dir, scale=scale)
            rendered_paths = [str(p) for p in rendered]

        has_preflight_errors = any(i.severity.lower() == "error" for i in preflight_issues)
        passed = (
            len(overset_stories) == 0
            and not has_preflight_errors
            and (pdf_valid is not False)
        )

        return VerificationReport(
            designcraft_path=str(doc_path),
            pdf_path=str(pdf_path) if pdf_path else None,
            page_count=int(inspect_data.get("pageCount", 0)),
            overset_stories=overset_stories,
            preflight_issues=preflight_issues,
            font_issues=font_issues,
            pdf_valid=pdf_valid,
            pdf_validation_output=pdf_validation_output,
            rendered_pages=rendered_paths,
            passed=passed,
        )
